"""RE planning desk: loopback HTTP surface. Run with pythonw from the launcher."""
import http.server
import gzip
from functools import lru_cache
import os
import secrets
import socket
import sys
import time
import threading
import urllib.request
import webbrowser
import json
from pathlib import Path
import tasks as t
import workbench as wb
import knowledge
import briefs
import planner_chat
import attachments
import recycle
import desk_paths
import desk_picker
import desk_audit

HOST='127.0.0.1'
PORT=17642
BASE=f'http://{HOST}:{PORT}'
TOKEN=secrets.token_urlsafe(32)
ROOT=wb.ROOT
LAST=time.monotonic()
STOP=threading.Event()


class LocalServer(http.server.ThreadingHTTPServer):
    allow_reuse_address=False
    def server_bind(self):
        if hasattr(socket,'SO_EXCLUSIVEADDRUSE'):
            self.socket.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
        super().server_bind()


@lru_cache(maxsize=4)
def representation(path,version,token,compressed):
    data=path.read_bytes()
    if token:
        data=data.replace(b'<head>',b'<head><meta name="desk" content="'+token.encode()+b'">',1)
    return gzip.compress(data,compresslevel=2) if compressed else data


class Desk(http.server.BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def setup(self):
        super().setup()
        self.connection.settimeout(12)

    def accepts_gzip(self):
        for part in self.headers.get('Accept-Encoding','').lower().split(','):
            coding,_,quality=part.strip().partition(';')
            if coding.strip()=='gzip':
                try:return not quality or float(quality.split('=')[-1])>0
                except ValueError:return False
        return False

    def resource(self,path,mime,token=''):
        zipped=self.accepts_gzip()
        return self.send(representation(path,wb.file_version(path),token,zipped),mime=mime,zipped=zipped)

    def send(self,data,status=200,mime='application/json; charset=utf-8',zipped=False):
        if isinstance(data,(dict,list)):data=wb.packed(data)
        if isinstance(data,str):data=data.encode()
        if not zipped and len(data)>4096 and self.accepts_gzip():
            data=gzip.compress(data,compresslevel=2)
            zipped=True
        self.send_response(status)
        if zipped:self.send_header('Content-Encoding','gzip')
        self.send_header('Vary','Accept-Encoding')
        self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('X-Frame-Options','DENY')
        self.send_header('Content-Security-Policy',"default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        try:self.wfile.write(data)
        except OSError:pass

    def local(self):
        return self.headers.get('Host')==f'{HOST}:{PORT}' and self.headers.get('Origin',BASE)==BASE

    def auth(self):
        return self.local() and self.headers.get('X-Desk')==TOKEN

    def do_GET(self):
        global LAST
        if not self.local():return self.send({},403)
        if self.path=='/health':return self.send({'app':'re-planner-desk','version':wb.VERSION,'build':wb.BUILD_ID})
        if self.path in ('/','/index.html'):
            LAST=time.monotonic()
            return self.resource(ROOT/'工作台.html','text/html; charset=utf-8',TOKEN)
        if not self.auth():return self.send({},403)
        LAST=time.monotonic()
        if self.path=='/recycle/state':return self.send(recycle.state())
        if self.path=='/recycle':return self.send(recycle.listing())
        if self.path=='/attachments/limits':return self.send(attachments.limits())
        if self.path=='/tracking/example':return self.send(json.loads((Path(__file__).parent/'tracking-example.json').read_text(encoding='utf8')))
        if self.path=='/jobs':return self.send({'jobs':t.jobs()})
        if self.path.startswith('/updates?since='):
            try:since=int(self.path.split('=',1)[1])
            except ValueError:return self.send({},400)
            return self.send(t.updates(since))
        if self.path=='/snapshot':return self.resource(wb.SNAP,'application/json; charset=utf-8')
        return self.send({},404)

    def do_POST(self):
        global LAST
        if not self.auth() or self.headers.get('Origin')!=BASE:
            return self.send({},403)
        try:
            n=int(self.headers.get('Content-Length','0'))
            if self.path=='/attachments/chunk':
                if self.headers.get_content_type()!='application/octet-stream':return self.send({},415)
                if not 0<n<=attachments.CHUNK:raise ValueError('附件分块过大')
                LAST=time.monotonic()
                raw=self.rfile.read(n)
                if len(raw)!=n:raise ValueError('上传中断，请重试')
                return self.send(attachments.put(self.headers.get('X-Thread'),self.headers.get('X-Upload'),
                                                 int(self.headers.get('X-Offset','-1')),raw))
            if self.headers.get_content_type()!='application/json':return self.send({},403)
            if not 0<n<=(8*1024*1024 if self.path=='/recycle/batch' else 130000):raise ValueError('请求大小超出范围')
            data=json.loads(self.rfile.read(n))
            if not isinstance(data,dict):raise ValueError('任务参数格式错误')
            LAST=time.monotonic()
            upload_routes={'/attachments/begin':attachments.begin,'/attachments/finish':attachments.finish,
                           '/attachments/preview':attachments.preview,'/attachments/discard':attachments.discard}
            if self.path in upload_routes:return self.send(upload_routes[self.path](data))
            if self.path=='/recycle/batch':return self.send(recycle.batch(data))
            if self.path=='/recycle':return self.send(recycle.change(data))
            if self.path in ('/chat/send','/chat/finalize','/briefs/save','/briefs/dispatch','/jobs','/feature','/draft'):
                with t.LOCK:
                    recycle.check_active(self.path,data)
                    with t.runs.submission(self.path,data) as prior:
                        if prior is not None:return self.send(prior,202)
                        return self.submit_local(data)
            return self.other_action(data)
        except (TypeError,ValueError) as e:
            return self.send({'error':str(e)},400)
        except Exception:
            return self.send({'error':'本地操作失败，请检查工作台目录和文件权限。'},500)

    def submit_local(self,data):
        if self.path in ('/chat/send','/chat/finalize'):
            if STOP.is_set():raise ValueError('服务正在停止')
            action=planner_chat.submit if self.path=='/chat/send' else planner_chat.finalize
            return self.send(action(data),202)
        if self.path=='/briefs/save':return self.send(briefs.save(data))
        if self.path=='/briefs/dispatch':
            if STOP.is_set():raise ValueError('服务正在停止')
            return self.send(briefs.dispatch(data),202)
        if self.path=='/jobs':
            if data.get('consent') is not True:raise ValueError('未确认发送本次资料')
            return self.send(t.submit(data),202)
        if self.path=='/draft':
            feature=wb.valid_name(data.get('feature'))
            body=data.get('body','')
            wb.require(isinstance(body,str) and 1<=len(body.strip())<=30000,'请检查草稿内容或缩短文字')
            with t.LOCK:
                wb.selected(feature,data.get('refs',[]))
                job=dict(feature=feature,kind=0,format='md',id=str(time.time_ns()))
                stage=t.folder(job)
                path=stage/(feature+'_本地评审_'+t.now()[:10]+'.md')
                with path.open('x',encoding='utf-8') as f:f.write('# '+feature+' · 本地评审草稿\n\n'+body+'\n')
                record=t.publish(stage,job)
                wb.build(t.CFG)
            return self.send(record)
        if self.path=='/feature':
            with t.LOCK:
                fresh=data.get('create') is True and any(r['kind']=='feature' and r['key']==data.get('feature') for r in recycle.omitted())
                result=wb.register(dict(data,create=False) if fresh else data)
                if fresh:t.db("delete from omitted where kind='feature' and item=?",data['feature'])
                return self.send(result)

    def other_action(self,data):
        if self.path=='/briefs/compare':
            import plan_review
            return self.send(plan_review.compare(data))
        if self.path=='/attachments/check':
            records=attachments.selected(data.get('thread'),[data.get('id')])
            attachments.verify(dict(chat=dict(id=data['thread']),attachments=records))
            return self.send(records[0])
        if self.path=='/delivery/audit':
            snap=wb.snapshot()
            return self.send(desk_audit.inspect(t.CFG,snap,t.jobs(),wb.SNAP.parent/'catalog.sqlite'))
        if self.path=='/delivery/repair':return self.send(t.delivery.repair(data))
        if self.path=='/delivery/dependencies':
            try:cli=t.codex_path()
            except Exception:cli=''
            import openpyxl
            return self.send(dict(cli=cli,excel=openpyxl.__version__,kb=wb.health(t.CFG)['kbReady'],
                                  unity='未验证 · 需本轮只读实例回执'))
        if self.path=='/settings/browse':return self.send(desk_picker.browse(data,t.CFG))
        if self.path=='/settings/paths':return self.send(desk_paths.configure(data))
        if self.path=='/briefs/list':return self.send(briefs.listing())
        if self.path=='/briefs/detail':return self.send(briefs.detail(data))
        if self.path=='/confirm-plan':
            if data.get('confirm') is not True:raise ValueError('请先确认计划')
            return self.send(t.confirm_plan(data.get('id')))
        if self.path=='/knowledge':
            return self.send(knowledge.probe(t.CFG['project']))
        if self.path=='/knowledge/setup':
            with t.LOCK:
                if data.get('confirm') is True:
                    wb.require(not any(j['state'] in t.LIVE for j in t.jobs()),'请等待任务结束后再配置')
                result=knowledge.setup(t.CFG['project'],data)
                if data.get('confirm') is True:wb.build(t.CFG)
                return self.send(result)
        if self.path=='/knowledge/lookup':
            return self.send(knowledge.lookup(t.CFG['project'],data))
        if self.path=='/evidence':return self.send(wb.evidence(data))
        if self.path=='/review':return self.send(t.review(data))
        if self.path=='/cancel':
            t.cancel(data.get('id'))
            return self.send({'ok':True})
        if self.path=='/open':
            if data.get('id'):
                j=next((j for j in t.jobs() if j['id']==data.get('id')),None)
                if not j or not j['files']:raise ValueError('结果文件未登记')
                file=j['files'][0]
            else:
                file=wb.selected(data.get('feature'),[data.get('doc')])[0]
            path=Path(file['path'])
            if path.suffix.lower() not in ('.xlsx','.md') or not t.checked_file(file):
                raise ValueError('文件已移动或发生变化，请重新核对')
            os.startfile(str(path))
            return self.send({'ok':True})
        if self.path=='/refresh':
            with t.LOCK:
                if any(j['state'] in t.LIVE for j in t.jobs()):raise ValueError('请等待任务完成后再刷新资料。')
                wb.build(t.CFG)
            return self.send({'ok':True})
        if self.path=='/stop':
            if any(j['state'] in t.LIVE for j in t.jobs()):raise ValueError('还有任务正在执行，请先取消或等待完成。')
            STOP.set()
            return self.send({'ok':True})
        return self.send({},404)


def alive():
    try:
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(BASE+'/health',timeout=1) as r:
            return json.load(r).get('app')=='re-planner-desk'
    except Exception:return False


def run():
    show='--open' in sys.argv
    if not alive():
        with LocalServer((HOST,PORT),Desk) as server:
            wb.build(t.CFG)
            t.init()
            server.timeout=1
            if show:webbrowser.open(BASE+'/#home')
            print('Ready '+BASE,flush=True)
            while not STOP.is_set():
                server.handle_request()
                if time.monotonic()-LAST>3600 and not any(j['state'] in t.LIVE for j in t.jobs()):break
    elif show:
        webbrowser.open(BASE+'/#home')


if __name__=='__main__':
    try:run()
    except Exception as e:
        if '--open' in sys.argv and os.name=='nt':
            import ctypes
            ctypes.windll.user32.MessageBoxW(0,'工作台启动失败，请核对目录、Python 与端口。\n'+str(e),'RE 策划工作台',16)
        else:raise
