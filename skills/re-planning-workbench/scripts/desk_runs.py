"""Persist request identity in the same transaction as each queued task."""
import contextlib, json, re, threading, time
import workbench as w

_local=threading.local()


@contextlib.contextmanager
def submission(route,data):
    import tasks as t
    key=data.get('submissionId')
    if key is None or route not in ('/jobs','/chat/send','/chat/finalize','/briefs/dispatch'):
        yield None
        return
    w.require(isinstance(key,str) and re.fullmatch('[a-zA-Z0-9-]{16,80}',key),'提交标识无效')
    fingerprint=w.sha((route+json.dumps(data,sort_keys=True,ensure_ascii=False)).encode())
    sample=data.get('acceptance','')
    w.require(isinstance(sample,str) and len(sample.strip())<=80,'验收样本编号最多 80 字')
    with t.LOCK:
        old=[j for j in reversed(t.jobs()) if j.get('submissionId')==key]
        if old:
            w.require(all(j['submissionHash']==fingerprint for j in old),'提交标识已用于其他内容，请刷新')
            w.require(len(old)==(len(data['kinds']) if route=='/briefs/dispatch' else 1),'原批次已移除部分记录，请核对任务中心')
            yield old if route=='/briefs/dispatch' else old[0]
            return
        _local.info=dict(submissionId=key,submissionHash=fingerprint,acceptance=sample.strip())
        try:yield None
        finally:_local.info=None


def enqueue(j):
    j.update(getattr(_local,'info',None) or {})
    j.update(build=w.BUILD_ID,queuedMs=time.time_ns()//1000000)
    j['workType']='讨论' if j.get('chat') else '成稿' if j['kind']==1 else j['title']
    if j.get('brief'):j['requirement']=dict(id=j['brief']['id'],rev=j['brief']['rev'])
    return j


def clock(job,data):
    if 'queuedMs' not in data:return
    now=time.time_ns()//1000000
    state=data['state']
    if state=='running':data.setdefault('startMs',now)
    if state=='publishing':data.setdefault('archiveMs',now)
    if state in ('queued','running','publishing','stopping') or job.get('metrics'):return
    start=data.get('startMs')
    pivot=data.get('archiveMs',now)
    data['metrics']=dict(queue=max(0,(start or now)-data['queuedMs']),execution=max(0,pivot-start) if start else None,
                         archive=max(0,now-pivot) if 'archiveMs' in data else (0 if start and data['format']=='text' else None),
                         total=max(0,now-data['queuedMs']))


def review_meta(job,data):
    import tasks as t
    reviewer=data.get('reviewer','')
    evidence=data.get('evidence','')
    previous=job.get('reviews',[])
    ident=data.get('acceptance',job.get('acceptance',''))
    w.require(all(isinstance(v,str) and len(v)<=n for v,n in ((reviewer,80),(evidence,500),(ident,80))),'请检查复核人、样本号与证据位置')
    ident=ident.strip()
    if job.get('acceptance'):w.require(job['acceptance']==ident,'不能更改任务验收样本')
    real=data.get('sign') is True
    if real:
        w.require(not t.CFG.get('isolated') and job.get('build')==w.BUILD_ID,'隔离或其他构建不能真实签收')
        w.require(ident and reviewer.strip() and evidence.strip(),'真实签收须填写样本编号、复核人与证据位置')
    order=max((r.get('seq',0) for j in t.jobs() for r in j.get('reviews',[])),default=0)+1
    return dict(build=job.get('build'),seq=order,reviewer=reviewer.strip(),evidence=evidence.strip(),
                acceptance=ident,real=real,case=next((r['case'] for r in reversed(previous) if r.get('case')),''))
