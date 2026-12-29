"""Recoverable workspace actions and explicit permanent record removal."""
import json
import sqlite3
import time
import tasks as t
import workbench as w
import briefs

need=w.require


def listing():
    with t.LOCK:
        t.db('create table if not exists recycle(kind text, item text, body text not null, primary key(kind,item))')
        return [json.loads(row[0]) for row in t.db('select body from recycle order by rowid desc')]


def doc_id(d):
    return d['name']+'|'+d['hash']


def describe(kind,key,rows=None,brief_index=None):
    if rows is None:rows=t.jobs()
    active=[j for j in rows if j['state'] in t.LIVE]
    owner=''
    version=''
    if kind=='feature':
        snap=w.snapshot()
        f=next((x for x in snap['features'] if x['name']==key),None)
        need(f,'功能已变化，请刷新')
        related={doc_id(d) for d in snap['docs'] if d['feature']==key}
        need(not any(j['feature']==key or any(doc_id(d) in related for d in j.get('refs',[])) for j in active),'该功能或其资料有任务正在执行')
        version=w.sha(w.packed([f,sorted(related)]).encode())
        label=key
        note=f'同时隐藏归属此功能的 {len(related)} 份资料、相关任务和需求。其他功能的原件与关联关系保留。'
    elif kind=='doc':
        d=next((x for x in w.snapshot()['docs'] if doc_id(x)==key),None)
        need(d,'资料版本已变化，请刷新')
        need(not any(any(doc_id(r)==key for r in j.get('refs',[])) or any(r.get('path')==d['path'] for r in j.get('files',[])) for j in active),'资料正在使用')
        label=d['name']
        owner=d['feature']
        note='从资料目录和选材列表移除此版本。历史引用和交付记录保留，内容变化后的新版本可正常收录。'
    elif kind=='job':
        job=next((j for j in rows if j['id']==key),None)
        need(job,'任务不存在')
        need(job['state'] not in t.LIVE,'无法删除进行中的任务')
        need(not any(key in [j.get('plan'),j.get('manual'),j.get('retryOf'),*j.get('brief',{}).get('parents',[])] for j in active),'有正在执行的关联任务')
        label=job.get('title','历史任务')+' · '+job.get('created',key)
        owner=job['feature']
        note='仅移出任务中心。原对话、需求版本、验收依据与交付物保留。'
    elif kind=='thread':
        group=[j for j in rows if (j.get('chat') or j.get('origin') or {}).get('id')==key]
        turns=[j for j in group if j.get('chat')]
        need(turns,'对话不存在')
        need(not any(j['state'] in t.LIVE for j in group),'对话仍在处理')
        owner=group[0]['feature']
        label=next((j['outline']['title'] for j in turns if j.get('outline')),turns[-1]['request'][:50])
        note=f'移出整段对话和 {len(turns)} 轮讨论任务。附件随对话保留，正式需求和文件仍可单独查看。'
    elif kind=='brief':
        b=brief_index.get(key) if brief_index is not None else next((b for b in briefs.listing() if b['id']==key),None)
        need(b,'需求不存在')
        need(not any(j.get('brief',{}).get('id')==key for j in active),'该需求的交付任务仍在执行')
        owner=b['feature']
        label=b['title']+' · V'+str(b['rev'])
        note='从需求交付页移出此需求的全部版本。历史任务与交付物保留。'
    else:raise ValueError('不支持的删除类型')
    return dict(kind=kind,key=key,label=label,owner=owner,note=note,version=version)


def change(data):
    kind,key=data.get('kind'),data.get('key')
    need(isinstance(kind,str) and isinstance(key,str) and 0<len(key)<=4096,'缺少有效的记录标识')
    with t.LOCK:
        records=listing()
        need(not any(x['kind']==kind and x['key']==key for x in omitted()),'该记录已永久移除')
        old=next((r for r in records if r['kind']==kind and r['key']==key),None)
        if data.get('action')=='restore':
            need(old and data.get('stamp')==old['stamp'],'回收站已变化，请刷新')
            need(not any(x['kind']=='feature' and x['key']==old['owner'] for x in records),'请先恢复所属功能')
            if kind=='doc':
                need(any(doc_id(x)==key for x in w.snapshot()['docs']),'原件版本已变化或不在索引中，请恢复原件并刷新资料')
            t.db('delete from recycle where kind=? and item=?',kind,key)
        else:
            need(not old,'记录已在回收站中')
            item=describe(kind,key)
            # Bind the confirmation to the exact item and current revision.
            if kind=='thread':
                item['latest']=next(j['id'] for j in t.jobs() if j.get('chat',{}).get('id')==key)
            code=w.sha(w.packed(item).encode())
            if data.get('action')=='preview':return dict(item=item,code=code)
            need(data.get('action')=='delete' and data.get('code')==code,'记录已变化，请重新确认')
            item.update(removed=t.now(),stamp=str(time.time_ns()))
            t.db('insert into recycle values(?,?,?)',kind,key,w.packed(item))
        return listing()


def check_active(route,data):
    # A tab may still show an item removed by another tab.
    gone={(r['kind'],r['key']) for r in listing()}
    gone.update((r['kind'],r['key']) for r in omitted() if not (route=='/feature' and data.get('create') is True and r['kind']=='feature'))
    if not gone:return
    affected=[('feature',data.get('feature'))]
    if route in ('/briefs/save','/briefs/dispatch'):
        affected.append(('brief',data.get('id')))
    if route=='/chat/send':
        affected.append(('thread',data.get('id')))
    if route in ('/chat/finalize','/chat/send','/briefs/dispatch'):
        for j in t.jobs():
            sid=j.get('chat',{}).get('id')
            owner=j.get('origin',{}).get('id')
            if route=='/chat/finalize' and j['id']==data.get('turn'):
                affected.append(('thread',sid))
                affected.extend(('brief',x['brief']['id']) for x in t.jobs() if sid and x.get('origin',{}).get('id')==sid and x.get('brief'))
            if route=='/chat/send' and (sid or owner) and data.get('id') in (sid,owner):
                affected.append(('feature',j['feature']))
        if route=='/briefs/dispatch':
            affected.extend(('feature',x['feature']) for x in briefs.listing() if x['id']==data.get('id'))
    for kind,key in affected:
        if isinstance(key,str):need((kind,key) not in gone,'该记录已在回收站，请先恢复或刷新页面')


# The archive state is separate from the read-only source index. Omitted rows
# contain identifiers only, to prevent rescans recreating removed entries.
def omitted():
    with t.LOCK:
        t.db('create table if not exists omitted(kind text, item text, primary key(kind,item))')
        return [dict(kind=k,key=i) for k,i in t.db('select kind,item from omitted')]


def state():
    with t.LOCK:return dict(removed=listing(),omitted=omitted())


def selections(data):
    items=data.get('items')
    need(isinstance(items,list) and items,'请选择要操作的记录')
    result={}
    for x in items:
        need(isinstance(x,dict),'无效的选择')
        k,i=x.get('kind'),x.get('key')
        need(k in ('feature','doc','job','thread','brief') and isinstance(i,str) and 0<len(i)<=4096,'无效的记录标识')
        need((k,i) not in result,'选择中包含重复记录')
        result[k,i]=x.get('stamp')
    return result


def prepare(data):
    op=data.get('op')
    need(op in ('trash','restore','purge'),'无效操作')
    chosen=selections(data)
    archived={(x['kind'],x['key']):x for x in listing()}
    excluded={(x['kind'],x['key']) for x in omitted()}
    jobs=t.jobs()
    by_id={j['id']:j for j in jobs}
    threads={key for kind,key in chosen if kind=='thread'}
    snap=w.snapshot()
    versions={doc_id(d) for d in snap['docs']}
    brief_index={b['id']:b for b in briefs.listing()} if any(k=='brief' for k,_ in chosen) else {}
    summaries=[]
    for pair,stamp in chosen.items():
        kind,key=pair
        old=archived.get(pair)
        need(pair not in excluded,'该记录已被彻底删除，请刷新')
        if op=='trash':
            need(not old,'有记录已移到回收站，请刷新重选')
            row=describe(kind,key,jobs,brief_index)
            need(('feature',row['owner']) not in excluded,'所属功能已经移除')
            if kind=='thread':
                row['latest']=next(j['id'] for j in jobs if j.get('chat',{}).get('id')==key)
            if kind=='job':row['version']=w.sha(w.packed(by_id[key]).encode())
            summaries.append(row)
            continue
        need(old and old['stamp']==stamp,'回收站已变化，请刷新后重选')
        row=dict(old)
        parent=('feature',old['owner'])
        if op=='restore':
            need(parent not in archived or parent in chosen,'请同时选中所属功能，或先恢复功能')
            need(parent not in excluded,'所属功能已彻底删除，请先新建同名功能')
            if kind=='doc':need(key in versions,'原件已变化或不在索引中，请先恢复原件并刷新资料')
            if kind=='job':
                sid=by_id.get(key,{}).get('chat',{}).get('id')
                need(('thread',sid) not in archived or ('thread',sid) in chosen,'请先恢复对应对话，或与任务一起恢复')
            row['note']='恢复至原工作区'
        else:
            if kind=='doc':
                need(not any(j['state'] in t.LIVE and any(doc_id(d)==key for d in j.get('refs',[])) for j in jobs),'资料正在使用')
            if kind in ('thread','brief','job') or (kind=='feature' and any(f['name']==key for f in snap['features'])):
                current=describe(kind,key,jobs,brief_index)
                row['version']=current['version']
                if kind=='brief':need(current['label']==old['label'],'需求版本已变化，请恢复后核对')
            if kind=='feature':
                row['version']=w.sha(w.packed([row['version'],w.registry().get(key)]).encode())
                row['note']='删除本机档案及关联设置，同名来源不再自动建档。独立的需求、任务与资料保留，重新建档后可见。'
            elif kind=='doc':
                row['note']='移除该版本的工作区索引入口，重新扫描也不收录该版本。保留原文件。'
            elif kind=='job':
                job=by_id[key]
                row['version']=w.sha(w.packed(job).encode())
                row['note']='永久删除任务记录。独立的交付文件保留。'
                if job.get('chat') and job['chat']['id'] not in threads:
                    row['note']='永久删除任务中心记录和执行日志。原对话消息单独保留。'
            elif kind=='thread':
                turns=[j for j in jobs if j.get('chat',{}).get('id')==key]
                row['version']=w.sha(w.packed(turns).encode())
                row['note']=f'删除 {len(turns)} 轮消息、历史草案和对应讨论记录。独立归档的需求、文件及本机附件保留。'
            else:
                row['note']='删除该需求的全部版本。独立任务快照、原对话与交付文件保留。'
        summaries.append(row)
    if op=='purge':
        # No cascade from a folder or a single task to other selected objects.
        drop={j['id'] for j in jobs if j.get('chat',{}).get('id') in threads or
              (('job',j['id']) in chosen and not j.get('chat'))}
        for jid in drop:
            need(('job',jid) not in archived or ('job',jid) in chosen,'该对话的任务也在回收站，请与对话一同勾选')
        for j in jobs:
            if j['id'] in drop:continue
            refs={j.get('plan'),j.get('manual'),*j.get('brief',{}).get('parents',[])}
            need(not refs.intersection(drop),'有任务仍依赖选中的记录，请先处理下游任务或与上游一同删除')
    code=w.sha(w.packed([op,summaries]).encode())
    return summaries,code,jobs


def purge(con,selected,jobs):
    ids=lambda kind:{r['key'] for r in selected if r['kind']==kind}
    threads,requests,tasks=ids('thread'),ids('brief'),ids('job')
    omitted_keys=[(r['kind'],r['key']) for r in selected if r['kind'] in ('doc','feature')]
    if requests:
        con.executemany('delete from briefs where id=?',[(key,) for key in requests])
    for j in jobs:
        key=j['id']
        sid=j.get('chat',{}).get('id')
        if sid in threads or (key in tasks and not sid):
            con.execute('delete from jobs where id=?',(key,))
            con.execute("delete from omitted where kind='job' and item=?",(key,))
            continue
        modified=False
        if key in tasks and sid:
            # Discussion turns and task history previously shared one DB row.
            # Keep conversation fields, drop task-only telemetry irreversibly.
            for field in ('events','eventCount','reviews','usage','promptChars','cliMs','steps','started','ended'):
                j.pop(field,None)
            omitted_keys.append(('job',key))
            modified=True
        if j.get('origin',{}).get('id') in threads or j.get('brief',{}).get('id') in requests:
            j.pop('origin',None)
            if j.get('brief',{}).get('id') in requests:
                j['brief']['retired']=True
            modified=True
        if modified:con.execute('update jobs set body=? where id=?',(w.packed(j),key))
    con.executemany('insert or ignore into omitted values(?,?)',omitted_keys)


def batch(data):
    with t.LOCK,w.BUILD:
        items,code,jobs=prepare(data)
        if data.get('action')=='preview':return dict(items=items,code=code)
        need(data.get('action')=='commit' and data.get('code')==code,'预览已过期，请重新核对')
        op=data['op']
        if op=='purge':need(data.get('confirm')=='彻底删除','请输入“彻底删除”确认')
        feature_keys={x['key'] for x in items if x['kind']=='feature'}
        old_profiles=None
        con=sqlite3.connect(t.DB,timeout=10)
        try:
            with con:
                con.execute('begin immediate')
                if op=='trash':
                    for r in items:
                        r.update(removed=t.now(),stamp=str(time.time_ns()))
                    con.executemany('insert into recycle values(?,?,?)',[(r['kind'],r['key'],w.packed(r)) for r in items])
                else:
                    if op=='purge':purge(con,items,jobs)
                    con.executemany('delete from recycle where kind=? and item=?',[(r['kind'],r['key']) for r in items])
                    if op=='purge' and feature_keys:
                        profiles=w.registry()
                        if feature_keys.intersection(profiles):
                            raw=w.PROFILES.read_bytes()
                            for name in feature_keys:profiles.pop(name,None)
                            write_profiles(json.dumps(profiles,ensure_ascii=False,indent=2).encode('utf8'))
                            old_profiles=raw
        except Exception:
            if old_profiles is not None:write_profiles(old_profiles)
            raise
        finally:con.close()
        if op=='purge':
            t.changed('')
            t.CHANGES.clear()  # Older revision cursors must re-fetch after row deletion.
        return state()


def write_profiles(raw):
    tmp=w.PROFILES.with_suffix('.recycle.tmp')
    with tmp.open('xb') as out:out.write(raw)
    tmp.replace(w.PROFILES)
