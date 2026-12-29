"""RE planning desk. Only build writes to the application directory."""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
from functools import lru_cache
import io
import json
import os
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[3]
CASE_HEADER = '用例编号 一级模块 子模块 用例名称 用例类型 前置条件 操作步骤 预期结果 测试结果 备注'.split()
RULE_SHEET = '功能规则与预制体'
VERSION = '2.6'
def build_id():
    src=ROOT/'Skill/re-planning-workbench'
    items=sorted(p for folder in (src,ROOT/'工作台') for p in folder.rglob('*')
                 if p.is_file() and p.suffix in ('.js','.css','.html','.py','.json','.md'))
    return VERSION+'-'+hashlib.sha256(b''.join(p.relative_to(ROOT).as_posix().encode()+hashlib.sha256(p.read_bytes()).digest() for p in items)).hexdigest()[:12]
BUILD_ID=build_id()
import desk_paths
import knowledge
SETTINGS=ROOT/'配置/工作台.json'
CFG=json.loads(SETTINGS.read_text(encoding='utf-8-sig'))
PROFILES=ROOT/'配置/功能档案.json'
SNAP=ROOT/'数据/current.json'
import threading
BUILD=threading.RLock()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def packed(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(',',':'))


def require(ok, message):
    if not ok:
        raise ValueError(message)


def rows(sheet):
    sheet.reset_dimensions()
    for line, row in enumerate(sheet.values, 1):
        data = ['' if c is None else str(c) for c in row]
        if any(data):
            yield line, data + [''] * max(0, 10-len(data))


def read_cases(book):
    it = rows(book['测试用例'])
    _, head = next(it, (None, []))
    if '用例编号' in head:
        off=head.index('用例编号')
        head=head[off:]
    else:off=0
    require(head[:10] == CASE_HEADER and not any(head[10:]), '用例表头与十列约定不符')
    cases = []
    seen = set()
    for n, r in it:
        r=r[off:]+['']*off
        require(re.fullmatch(r'TC\d+',r[0]) and r[0] not in seen, f'第 {n} 行编号缺失、重复或异常')
        require(all(r[i].strip() for i in (3,5,6,7)) and not any(r[10:]), f'第 {n} 行内容不完整或有额外列')
        seen.add(r[0])
        cases.append(dict(id=r[0], line=n, values=r[:8], rules=sorted(set(re.findall(r'R\d+',r[3]))),
                          status=r[8], note=r[9]))
    require(cases,'用例为空')
    return cases


def signature(cases):
    return sha(packed([r['values'] for r in cases]).encode())


def compare(left, right):
    require(len(left) == len(right),f'用例数量 {len(left)} / {len(right)} 不匹配，禁止合并')
    for a,b in zip(left,right):
        for i,(x,y) in enumerate(zip(a['values'],b['values'])):
            require(x==y,f"{a['id']} / {b['id']} 在 {CASE_HEADER[i]} 列不一致，禁止合并")
    return {'count':len(left),'caseDigest':signature(left),'match':True}



def parse_book(raw, role=''):
    book=load_workbook(io.BytesIO(raw), read_only=True, data_only=False, keep_links=False)
    info={'sheets':book.sheetnames,'kind':'表格'}
    try:
        if '测试用例' in book.sheetnames:
            cases=read_cases(book)
            is_result=any(c['status'] or c['note'] for c in cases)
            info.update(cases=cases,count=len(cases),digest=signature(cases),kind='执行结果' if is_result else '规则用例')
            if RULE_SHEET in book.sheetnames:
                rules,resources={},{}
                for n,r in rows(book[RULE_SHEET]):
                    a=next((i for i,x in enumerate(r[:3]) if re.fullmatch('[RP][0-9]+',x)),None)
                    if a is None:continue
                    v=(r[a:]+['']*10)[:10]
                    target=rules if v[0].startswith('R') else resources
                    require(v[0] not in target, '重复编号 '+v[0])
                    target[v[0]]=dict(id=v[0],line=n,values=v)
                info.update(rules=list(rules.values()),resources=list(resources.values()))
                gaps=[c['id'] for c in cases if not c['rules'] or not set(c['rules'])<=rules.keys()]
                if gaps:info['warning']='缺少有效规则引用：'+'、'.join(gaps)
        elif '预制体清单' in book.sheetnames:
            deps=[]
            for s in book:
                off=None
                for n,r in rows(s):
                    if '序号' in r:
                        off=r.index('序号')
                        continue
                    if off is None or not r[off].strip().isdigit():continue
                    v=(r[off:]+['']*8)[:8]
                    if v[2]:
                        deps.append(dict(line=n,sheet=s.title,values=v))
            require(deps,'未识别到预制体明细')
            info.update(deps=deps,kind='预制体')
        elif '多语言统计' in book.sheetnames or '聊天' in book.sheetnames:
            lang=[];dynamic=[]
            sheet='多语言统计' if '多语言统计' in book.sheetnames else '聊天'
            col=None
            for n,r in rows(book[sheet]):
                if '多语言类型' in r:
                    col=r.index('多语言类型')
                    continue
                if col is None or not r[col]:continue
                v=[r[4],r[6],r[5],r[3] or r[2],r[7]] if sheet=='聊天' else r[col-2:col+3]
                if v[0] or v[3]:lang.append(dict(line=n,sheet=sheet,values=v))
            if '动态配置来源' in book.sheetnames:
                for n,r in rows(book['动态配置来源']):
                    if n>1 and any(r[:4]):
                        dynamic.append(dict(line=n,sheet='动态配置来源',values=r[:4]))
            info.update(kind='多语言',lang=lang,dynamic=dynamic)
        elif '打点方案' in book.sheetnames:
            events=[]
            for n,r in rows(book['打点方案']):
                m=re.search(r'evt_[a-zA-Z0-9_]+',' '.join(r[:3]))
                if m:
                    events.append(dict(line=n,id=m[0],values=[x for x in r if x],fields=[],fieldRows=[]))
                elif events and re.fullmatch(r'[a-z][a-z0-9_]*',next((x for x in r if x),'')):
                    events[-1]['fields'].append([x for x in r if x])
                    events[-1]['fieldRows'].append(n)
            info.update(kind='埋点',events=events)
        return info
    finally:book.close()


def parse_doc(raw,path):
    if path.suffix.lower()=='.xlsx':return parse_book(raw)
    body=raw.decode('utf-8-sig')
    m=re.search(r'唯一基线为\s*' + chr(96) + r'([^' + chr(96) + r']+\.xlsx)' + chr(96) + r'.{0,160}?全部\s*(\d+)\s*条',body)
    return {'kind':'文档','headingRows':[dict(line=n,text=v[:160]) for n,v in enumerate(body.splitlines(),1) if re.match(r'^#{1,3} ',v)][:120],'headings':re.findall(r'^#{1,3} (.{1,120})',body,re.M)[:40],**({'claim':[m[1],int(m[2])]} if m else {})}


def plan_dir(cfg):
    # Production follows the workbench root. Isolated runtimes supply their own root.
    return Path(desk_paths.default(cfg,1))


def plan_feature(path):
    match=re.fullmatch(r'(.+)_策划案_\d{4}-\d{2}-\d{2}(?:_\d+_V\d+)?(?:_v\d+)?\.md',path.name,re.I)
    return match[1] if match else None


def allowed_source(path,cfg):
    if not path.is_file() or path.is_symlink():return False
    actual=path.resolve()
    if actual.parent.parent==Path(cfg['source']).resolve():return True
    folders=(plan_dir(cfg),desk_paths.root(cfg)/'策划案')
    return (actual.parent in folders and path.parent==actual.parent and bool(plan_feature(path))) or desk_paths.allowed(path,cfg)


def indexed_sources(cfg):
    root=Path(cfg['source']).resolve()
    for p in sources(root):
        name=p.relative_to(root).as_posix()
        yield p,name,owner(name,cfg)
    seen=set()
    for folder in dict.fromkeys((desk_paths.root(cfg)/'策划案',plan_dir(cfg))):
        if not folder.is_dir() or folder.resolve()!=folder:continue
        for p in sorted(folder.glob('*.md')):
            feature=plan_feature(p)
            if feature and allowed_source(p,cfg):
                key='工作台/策划案/'+p.name
                if key in seen:key='工作台/输出/策划案/'+p.name
                seen.add(key)
                yield p,key,feature


def sources(source):
    require(source.is_dir(),'资料目录缺失 '+str(source))
    for d in sorted(source.iterdir()):
        if d.name in ['_work','AI系统策划工作台'] or d.name.startswith('.') or not d.is_dir() or d.is_symlink() or d.is_junction():
            continue
        for p in sorted(d.iterdir()):
            if p.suffix.lower() in ['.md','.xlsx'] and not p.name.startswith(('~$','.')) and p.is_file() and not p.is_symlink():
                yield p


def health(cfg):
    base=Path(cfg['project'])
    kb=knowledge.probe(base)
    skills=[]
    for name in ['re-planning-workbench']+cfg['skills']:
        path=ROOT/'Skill'/name/'SKILL.md'
        skills.append(dict(id=name,path=str(path),ok=path.is_file()))
    return dict(knowledge=kb,kb=kb['message'],kbReady=kb['ready'], project=all((base/p).is_dir() for p in ['Assets','ProjectSettings']), skills=skills)



def valid_name(name):
    require(isinstance(name,str) and 1<=len(name)<=62 and name.strip()==name,'请填写 1 至 62 个字符的功能名')
    require(not re.search(r'[<>:"/\\|?*\x00-\x1f]',name) and not name.startswith('.') and not name.endswith('.') and
            not re.fullmatch(r'(con|prn|lpt[0-9]|com[0-9]|nul|aux)(\..*)?',name,re.I) and name not in ['_work','AI系统策划工作台'],'功能名不能使用路径、保留名称或特殊符号')
    return name


def owner(name,cfg):
    topic=name.split('/')[0]
    suffixes={m['suffix'] for m in cfg['modes'] if m['suffix']}|{'预制体检索'}
    for suffix in sorted(suffixes,key=len,reverse=True):
        if topic.endswith(suffix) and len(topic)>len(suffix):
            topic=topic[:-len(suffix)]
            break
    return cfg.get('aliases',{}).get(topic,topic)


def registry():
    return json.loads(PROFILES.read_text(encoding='utf-8-sig')) if PROFILES.is_file() else {}


def register(form):
    with BUILD:
        name=valid_name(form.get('feature'))
        current=snapshot()
        names=[f['name'] for f in current['features']]
        if form.get('create'):require(name not in names,'该功能已存在，请在功能设置中编辑')
        require(not any(v.casefold()==name.casefold() and v!=name for v in names),'已有同名功能，大小写不同')
        require(owner(name+'/x',CFG)==name,'该名称是已有入口别名或保留的导出目录名，请直接选对应功能或换用业务名称')
        entry=form.get('entry','')
        require(isinstance(entry,str) and len(entry)<=450,'入口过长')
        profiles=registry()
        links=form.get('links',[])
        require(isinstance(links,list) and all(isinstance(x,str) and x in {d['name'] for d in current['docs']} for x in links),'请选择现有资料')
        profiles[name]={'entry':entry.strip(),'links':list(dict.fromkeys(links)),'updated':int(dt.datetime.now().timestamp()*1000)}
        tmp=PROFILES.with_suffix('.tmp')
        tmp.write_text(json.dumps(profiles,ensure_ascii=False,indent=2),encoding='utf-8')
        os.replace(tmp,PROFILES)
        build(CFG)
        return {'feature':name}


def scan(cfg,db=None):
    docs=[];issues=[];hits=0
    profiles={**cfg.get('defaults',{}),**registry()}
    settings=desk_paths.load(cfg)
    for p,name,feature in desk_paths.extended(cfg,indexed_sources(cfg),settings):
        doc=dict(name=name,path=str(p),uri=p.as_uri(),feature=feature,hash='',state='已索引',kind='未识别',date='',modified=0)
        docs.append(doc)
        try:
            require(p.resolve()==p and not p.is_symlink(),'资料路径已经重定向')
            raw=p.read_bytes()
            digest=sha(raw)
            mtime=p.stat().st_mtime_ns
            doc.update(hash=digest,date=dt.datetime.fromtimestamp(mtime/1e9).strftime('%Y-%m-%d'),modified=mtime//1000000)
            # Key follows parser revision, independently of UI-only releases.
            key='2.2.2|evidence2|'+p.suffix+'|'+digest
            saved=db.execute('select body from cache where key=?',(key,)).fetchone() if db else None
            if saved:
                info=json.loads(saved[0]);hits+=1
            else:
                info=parse_doc(raw,p)
                if db:db.execute('insert or replace into cache values (?,?)',(key,packed(info)))
            doc.update(info)
            if doc['kind']=='规则用例' and (p.parent.name.endswith('自动化测试') or settings['files'].get(name,{}).get('mode')==8):doc['kind']='执行结果'
            if doc['kind']=='执行结果' and not any(c['status'] for c in doc['cases']):doc['warning']='结果列为空，不作为实测结论'
            if doc.get('warning'):
                doc['state']='待核对';issues.append(name+' · '+doc['warning'])
        except Exception as e:
            doc['state']='读取异常'
            issues.append(name+' · '+str(e))
    for d in docs:
        if d.get('claim'):
            f,num=d['claim']
            matched=[x for x in docs if x['feature']==d['feature'] and x['name'].split('/')[-1]==f]
            actual=matched[0].get('count') if len(matched)==1 else None
            if num!=actual:
                d['state']='历史冲突'
                issues.append(f"{d['name']} · 记录 {num} 条，同名文件 {actual if actual is not None else '无法定位'} 条，不合并")
    docs.sort(key=lambda d:(d['modified'],d['name']),reverse=True)
    features=[]
    for name in sorted({d['feature'] for d in docs}|set(profiles)|set(settings['features'])|set(settings['sources'])):
        profile=profiles.get(name,{})
        own=[d for d in docs if d['feature']==name]
        links=list(profile.get('links',[]))
        if name in settings['sources']:
            folder=Path(settings['sources'][name])
            links.extend(d['name'] for d in docs if d['feature']!=name and Path(d['path']).parent==folder and d['name'] not in links)
        entry=profile.get('entry')
        if entry is None:
            entry=next((x['values'][2].removesuffix('.prefab') for d in own for x in d.get('deps',[])[:1]),'')
        features.append(dict(name=name,entry=entry,links=links,count=len(own),updated=profile.get('updated',0),modified=max([d['modified'] for d in own]+[profile.get('updated',0)])))
    return dict(version=VERSION,build=BUILD_ID,isolated=bool(cfg.get('isolated')),time=dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S'),root=str(ROOT),
                source=cfg['source'],planDir=settings['defaults'].get('1',str(plan_dir(cfg))),paths=desk_paths.public(cfg,settings),features=features,docs=docs,issues=issues,cacheHits=hits,
                health=health(cfg),modes=cfg['modes'])


def file_version(path):
    info=path.stat()
    return (info.st_ino,info.st_mtime_ns,info.st_size)


@lru_cache(maxsize=1)
def _snapshot(path,version):
    return json.loads(path.read_bytes())


def snapshot():
    # Shared read-only index. Writers publish by atomic replace. Original files
    # are still checked independently on selection, execution and publication.
    return _snapshot(SNAP,file_version(SNAP))


def feature_docs(data,feature):
    f=next((v for v in data['features'] if v['name']==feature),None)
    require(f,'未登记该功能，请先新建或选择功能')
    return [d for d in data['docs'] if d['feature']==feature or d['name'] in f['links']]


def selected(feature,refs):
    docs=feature_docs(snapshot(),feature)
    require(isinstance(refs,list) and len(refs)<=30,'一次最多指定 30 份资料')
    out=[]
    for r in refs:
        d=next((x for x in docs if isinstance(r,dict) and x['name']==r.get('name') and x['hash']==r.get('hash')),None)
        require(d and d['hash'] and d['state']!='读取异常','资料不属于该功能或版本已变化，请刷新')
        path=Path(d['path'])
        require(allowed_source(path,CFG) and sha(path.read_bytes())==d['hash'],'来源文件已变化，请刷新并重选')
        out.append({'name':d['name'],'hash':d['hash'],'path':d['path'],'kind':d['kind']})
    return out



SECTIONS=('rules','cases','resources','lang','dynamic','deps','events')


def verify_source(d):
    p=Path(d['path'])
    try:
        if not p.is_file():return '已移除'
        if not allowed_source(p,CFG):return '位置异常'
        if sha(p.read_bytes())!=d['hash']:return '版本已变化'
        return '原件一致'
    except OSError:return '无法读取'


def evidence(data):
    snap=snapshot()
    wanted=data.get('features',[])
    query=data.get('query','')
    require(isinstance(query,str) and 0<len(query.strip())<=120,'请输入 1–120 字检索词')
    require(isinstance(wanted,list) and all(isinstance(n,str) and n in {x['name'] for x in snap['features']} for n in wanted),'请选择有效的功能')
    term=query.strip().casefold()
    matches=[]
    versions={}
    groups={}
    hits=0
    for d in snap['docs']:
        if (wanted and d['feature'] not in wanted) or not d['hash']:continue
        for r in d.get('rules',[]):
            versions.setdefault((d['feature'],r['id']),set()).add(tuple(r['values']))
    for d in snap['docs']:
        if (wanted and d['feature'] not in wanted) or not d['hash']:continue
        items=[]
        for key in SECTIONS:
            for i,r in enumerate(d.get(key,[])):
                values=[*r['values'],r.get('status',''),r.get('note','')]
                if key=='events':
                    for ln,cells in zip(r['fieldRows'],r['fields']):
                        field=' · '.join(cells)
                        at=field.casefold().find(term)
                        if at>=0:
                            items.append(dict(key=key,index=i,line=ln,sheet='打点方案',text=r['id']+' · '+field[max(0,at-50):at+130]))
                body=' · '.join(x.strip() for x in values if x.strip())
                pos=body.casefold().find(term)
                if pos<0:continue
                sheet=r.get('sheet') or ('测试用例' if key=='cases' else '打点方案' if key=='events' else RULE_SHEET)
                changed=key=='rules' and len(versions[(d['feature'],r['id'])])>1
                items.append(dict(key=key,index=i,line=r['line'],sheet=sheet,text=body[max(0,pos-60):pos+150],different=changed))
        for row in d.get('headingRows',[]):
            if term in row['text'].casefold():items.append(dict(key='heading',line=row['line'],sheet='正文',text=row['text']))
        if not items and term in d['name'].casefold():
            items.append(dict(key='file',sheet='文件名',line=None,text=d['name']))
        if not items:continue
        hits+=len(items)
        groups[d['feature']]=groups.get(d['feature'],0)+len(items)
        matches.append(dict(feature=d['feature'],name=d['name'],hash=d['hash'],state=d['state'],date=d['date'],
                            check=verify_source(d),count=len(items),items=items[:40]))
    return dict(total=hits,groups=groups,docs=matches,time=snap['time'])


def impact(docs,keyword):
    k=keyword.strip().casefold()
    require(k,'请提供变更对象或规则编号')
    for d in docs:
        if d['kind']!='规则用例':continue
        rules=[r for r in d['rules'] if k in packed(r['values']).casefold()]
        ids={r['id'] for r in rules}
        related=[{'case':c['id'],'line':c['line'],'type':'直接引用' if ids.intersection(c['rules']) else '文本命中'}
                for c in d['cases'] if ids.intersection(c['rules']) or k in packed(c['values']).casefold()]
        if rules or related:yield dict(source=d['name'],hash=d['hash'],rules=rules,cases=related)


def build(cfg=CFG,target=ROOT):
    with BUILD:
        out=target/'工作台.html'
        directory=target/'数据'
        directory.mkdir(parents=True,exist_ok=True)
        db=sqlite3.connect(directory/'catalog.sqlite',timeout=8)
        try:
            with db:
                db.executescript("""
                CREATE TABLE IF NOT EXISTS cache(key TEXT PRIMARY KEY,body TEXT);
                CREATE TABLE IF NOT EXISTS documents(path TEXT,hash TEXT,first_seen TEXT,last_seen TEXT,current INTEGER,metadata TEXT,PRIMARY KEY(path,hash));
                CREATE TABLE IF NOT EXISTS feature_docs(feature TEXT,path TEXT,hash TEXT,PRIMARY KEY(feature,path));
                CREATE TABLE IF NOT EXISTS case_links(path TEXT,hash TEXT,rule TEXT,case_id TEXT,PRIMARY KEY(path,hash,rule,case_id));
                """)
                db.execute('BEGIN IMMEDIATE')
                data=scan(cfg,db)
                db.execute('update documents set current=0')
                db.execute('delete from feature_docs')
                db.execute('delete from case_links')
                for f in data['features']:
                    db.executemany('insert into feature_docs values(?,?,?)',[(f['name'],d['path'],d['hash']) for d in feature_docs(data,f['name'])])
                for d in data['docs']:
                    meta={k:v for k,v in d.items() if k not in ('rules','cases','deps','lang','dynamic','resources','events')}
                    db.execute("""insert into documents values(?,?,?,?,1,?) on conflict(path,hash)
                    do update set current=1,last_seen=excluded.last_seen,metadata=excluded.metadata""",
                    (d['path'],d['hash'],data['time'],data['time'],packed(meta)))
                    db.executemany('insert into case_links values(?,?,?,?)',
                         [(d['path'],d['hash'],rid,c['id']) for c in d.get('cases',[]) for rid in c['rules']])
                template=(ROOT/'工作台/index.html').read_text(encoding='utf-8')
                template=template.replace('/* AUTHORING */',(ROOT/'工作台/authoring.js').read_text(encoding='utf8'))
                template=template.replace('/* DELIVERY */',(ROOT/'工作台/delivery.js').read_text(encoding='utf8'))
                template=template.replace('/* SETTINGS */',(ROOT/'工作台/settings.js').read_text(encoding='utf8'))
                template=template.replace('/* BULK */',(ROOT/'工作台/bulk.js').read_text(encoding='utf8'))
                template=template.replace('/* ORGANIZE */',(ROOT/'工作台/organize.js').read_text(encoding='utf8'))
                template=template.replace('/* LAYOUT */',(ROOT/'工作台/layout.css').read_text(encoding='utf8'))
                template=template.replace('/* KNOWLEDGE */',(ROOT/'工作台/knowledge.js').read_text(encoding='utf-8'))
                template=template.replace('/* CHAT_ATTACHMENTS */',(ROOT/'工作台/chat-attachments.js').read_text(encoding='utf-8'))
                template=template.replace('/* PLANNER_CHAT */',(ROOT/'工作台/planner-chat.js').read_text(encoding='utf-8'))
                template=template.replace('/* BRIEFS */',(ROOT/'工作台/briefs.js').read_text(encoding='utf-8'))
                template=template.replace('/* TASK_CENTER */',(ROOT/'工作台/task-center.js').read_text(encoding='utf-8'))
                template=template.replace('/* LIBRARY */',(ROOT/'工作台/library.js').read_text(encoding='utf-8'))
                require(template.count('@@SNAPSHOT@@')==1,'页面模板不完整')
                text=packed(data)
                (directory/'current.tmp').write_text(text,encoding='utf-8')
                (directory/'home.tmp').write_text(template.replace('@@SNAPSHOT@@',text.replace('<',r'\u003c')),encoding='utf-8')
                os.replace(directory/'current.tmp',directory/'current.json')
                os.replace(directory/'home.tmp',out)
        finally:db.close()
        print(packed(dict(home=str(out),features=len(data['features']),docs=len(data['docs']),
                          cached=data['cacheHits'],issues=data['issues'])))
        return out


def main():
    parser=argparse.ArgumentParser()
    p=parser.add_subparsers(dest='command',required=True)
    p.add_parser('build').add_argument('--open',action='store_true')
    p.add_parser('list')
    for name in ('query','impact'):
        q=p.add_parser(name)
        q.add_argument('keyword')
        q.add_argument('--feature',required=True)
        q.add_argument('--file',help='相对资料根的文件名')
    p.add_parser('compare').add_argument('files',nargs=2,type=Path)
    args=parser.parse_args()
    if args.command=='build':
        home=build()
        if args.open:os.startfile(str(home))
    elif args.command=='list':
        print(packed(snapshot()['features']))
    elif args.command=='compare':
        print(packed(compare(*(parse_book(f.read_bytes())['cases'] for f in args.files))))
    else:
        data=snapshot()
        docs=feature_docs(data,args.feature)
        if args.file:docs=[d for d in docs if d['name']==args.file]
        require(docs,'没有对应的已索引资料')
        print(packed({'feature':args.feature,'source':'历史快照','time':data['time']}))
        if args.command=='impact':
            for result in impact(docs,args.keyword):print(packed(result))
        else:
            for d in docs:
                key=args.keyword.casefold()
                meta={k:d[k] for k in ('name','hash','kind','state')}
                if key in packed(meta).casefold():print(packed(meta))
                for kind in ('rules','cases','resources','lang','dynamic','deps','events','headings'):
                    for row in d.get(kind,[]):
                        if key in packed(row).casefold():print(packed(dict(source=d['name'],kind=kind,row=row)))


if __name__=='__main__':
    try:main()
    except Exception as e:
        print('工作台错误：'+str(e),file=sys.stderr)
        sys.exit(1)
