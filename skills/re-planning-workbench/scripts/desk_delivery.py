"""Local recovery is restricted to the exact saved publication intent."""
import time
from pathlib import Path
import desk_paths as paths
import workbench as w


def mark(job,key):
    return {**job.get('delivery',{}),key:time.time_ns()//1000000}


def inspect(job,cfg):
    f=job.get('pendingFile')
    w.require(f and f.get('hash') and job.get('staging'),'缺少交付意图，请人工核对')
    p=Path(f['path'])
    stage=Path(job['staging'])
    folder=paths.output(cfg,job['feature'],job['kind'])
    w.require(p.parent==folder and p.name==f['name'] and p.suffix=='.'+job['format']
              and p.resolve()==p and not p.is_symlink() and stage==folder/'_work'/('工作台_'+job['id'])
              and stage.resolve()==stage,'路径或目录设置已变化，请人工核对')
    w.require(p.is_file() and w.sha(p.read_bytes())==f['hash'],'尚未落盘或文件已变，保留暂存件待人工核对')
    matches=[x for x in stage.glob('*'+p.suffix) if x.is_file() and x.resolve()==x and
             not x.name.startswith('~$') and w.sha(x.read_bytes())==f['hash']]
    w.require(len(matches)==1,'暂存件与成品无法唯一对应')
    prefs=paths.load(cfg)
    key='独立交付/'+job['id']+'/'+p.name
    entries=[(k,x) for k,x in prefs['files'].items() if k==key or Path(x['path'])==p]
    w.require(not entries or (len(entries)==1 and entries[0][0]==key and
              all(entries[0][1].get(k)==v for k,v in dict(hash=f['hash'],path=str(p),mode=job['kind'],feature=job['feature']).items())),
              '已有登记冲突，请人工核对')
    return dict(id=job['id'],path=str(p),hash=f['hash'],registered=bool(entries),stage=str(matches[0]))


def finish(job,confirm=False):
    import tasks as t
    with t.LOCK,w.BUILD:
        info=inspect(job,t.CFG)
        w.require(confirm or info['registered'],'已落盘未登记，请预览并确认补登记')
        if not info['registered']:paths.remember(t.CFG,job,job['pendingFile'])
        w.require(inspect(job,t.CFG)['registered'],'登记未完成')
        f=job['pendingFile']
        if 'landed' not in job.get('delivery',{}):job['delivery']=mark(job,'landed')
        t.save(job,delivery=mark(job,'registered') if 'registered' not in job.get('delivery',{}) else job['delivery'],event='已核实落盘和登记，准备刷新索引')
        if w.SNAP==paths.root(t.CFG)/'数据/current.json':
            w.build(t.CFG)
            w.require(indexed(f),'索引待刷新')
        t.save(job,state='completed',phase='已完成',files=[f],pendingFile=None,ended=t.now(),
               delivery=mark(job,'indexed') if indexed(f) else job['delivery'],
               event='核对交付指纹后恢复，不重发请求')
        return info


def indexed(f):
    return any(x['path']==f['path'] and x['hash']==f['hash'] for x in w.snapshot()['docs'])


def repair(data):
    import tasks as t
    with t.LOCK,w.BUILD:
        rows=t.jobs()
        j=next((j for j in rows if j['id']==data.get('id')),None)
        w.require(j and j.get('pendingFile') and j['state'] not in t.LIVE,'无待补登记记录')
        info=inspect(j,t.CFG)
        stamp=w.sha(w.packed(info).encode())
        if data.get('confirm') is not True:return dict(info,stamp=stamp)
        w.require(data.get('stamp')==stamp and not any(j['state'] in t.LIVE for j in rows),'记录已变化或任务未结束，请稍后重新预览')
        return finish(j,True)
