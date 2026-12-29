"""Local review and explicit cross-batch source selection. Never invokes a model."""
from pathlib import Path
import re
import workbench as w
import tasks as t
import briefs as b

need=w.require


def sources(brief,results,related):
    jobs={j['id']:j for j in related}
    options=[]
    for item in results:
        if item['kind'] not in (1,13) or item['state'] not in ('本版已生成','可沿用'):continue
        j=jobs[item['done']]
        if j['id']!=item['latest']:continue
        f=j['files'][0]
        options.append(dict(kind=j['kind'],id=j['id'],rev=j['brief']['rev'],hash=f['hash'],name=f['name']))
    return options


def bind(form,brief,modes):
    required={k for mode in modes for k in b.DEPEND.get(mode,()) if k not in modes}
    choices=form.get('sources',[])
    need(isinstance(choices,list) and all(isinstance(x,dict) and type(x.get('kind')) is int for x in choices),
         '请逐项选择上游版本')
    missing=required-{x['kind'] for x in choices}
    need(not missing,'请同批生成或手动补选上游版本与指纹：'+'、'.join(t.MODES[k][0] for k in sorted(missing)))
    need(len(choices)==len(required),'上游选择重复或超出本批范围')
    if not required:return {}
    valid=b.detail(dict(id=brief['id'],rev=brief['rev']))['sources']
    need(all(x in valid for x in choices),'上游版本、内容或复核已变化，请刷新后补选')
    return {x['kind']:x for x in choices}


def check_bound(job,rows):
    files=[]
    for x in job['brief'].get('sources',[]):
        parent=rows.get(x['id'])
        need(parent and parent.get('brief',{}).get('id')==job['brief']['id'] and parent['kind']==x['kind']
             and parent['brief']['rev']==x['rev'] and parent['state']=='completed' and parent['files']
             and parent['files'][0].get('hash')==x['hash'] and t.checked_file(parent['files'][0])
             and (not parent.get('reviews') or parent['reviews'][-1]['verdict']!='需修正'),
             '选定上游不可用或指纹已变化，请补选')
        need(all(t.checked_file(f) for f in parent.get('upstream',[])),'上游依赖已变化，需重新核对')
        t.verify_binding(parent)
        files.append(dict(type=parent['title'],name=x['name'],rev=x['rev'],id=x['id'],
                          path=parent['files'][0]['path'],hash=x['hash']))
    return files


def sections(body):
    parts=re.split(r'(?m)^##[ \t]+([^\n]+)\n',body.replace('\r','')+'\n')
    result={}
    for title,section in zip(parts[1::2],parts[2::2]):
        result.setdefault(title.strip(),[]).append(section.strip())
    return result


def analyze(before,after,oldbody,body):
    from planner_chat import HEADINGS
    old,now=sections(oldbody),sections(body)
    chapters=[];warnings=[];trace=[]
    for h in HEADINGS:
        a='\n'.join(old.get(h,[]));z='\n'.join(now.get(h,[]))
        if not z:warnings.append('缺失或空章节 · '+h)
        if len(now.get(h,[]))>1:warnings.append('重复章节 · '+h)
        chapters.append(dict(title=h,before=a,after=z,changed=a!=z))
    keys={r['key'] for r in after['rules']}
    parameters={}
    def scan(text,source):
        for key,value in re.findall(r'([\w\u4e00-\u9fff]{1,20})\s*(?:=|：|:|为)\s*(\d+(?:\.\d+)?(?:%|次|秒|分钟|天|钻石)?)',text):
            parameters.setdefault(key,{}).setdefault(value,set()).add(source)
    for r in after['rules']:
        key=r['key']
        pat=r'(?<![a-zA-Z0-9_.-])'+re.escape(key)+r'(?![a-zA-Z0-9_-]|\.[a-zA-Z0-9])'
        found=[x['title'] for x in chapters if re.search(pat,x['after'])]
        if '功能规则' not in found:warnings.append('规则未在功能规则章节落地 · '+key)
        if r.get('state')=='待确认' or '待确认' in r['body']:warnings.append('未决规则 · '+key)
        trace.append(dict(key=key,chapters=found,targets=r['targets'],state=r.get('state','未标注')))
        scan(r['body'],key)
    for x in chapters:
        scan(x['after'],x['title'])
        for key in sorted(set(re.findall(r'(?<![a-zA-Z0-9])R[0-9]+(?![a-zA-Z0-9])',x['after']))-keys):
            warnings.append('孤立编号 · '+key+' · '+x['title'])
    for name,values in parameters.items():
        if len(values)>1:warnings.append('参数可能矛盾 · '+name+' · '+'，'.join(v+'（'+'、'.join(sorted(k))+'）' for v,k in values.items()))
    for line in after['goal'].partition('待确认事项')[2].splitlines():
        if line.strip():warnings.append('未决事项 · '+line)
    for line in body.splitlines():
        if not line.startswith('#') and ('待确认' in line or '待定' in line):
            warnings.append('正文待核对 · '+line[:160])
    return dict(chapters=chapters,changes=b.changes(before,after),trace=trace,warnings=warnings)


def compare(form):
    with t.LOCK:
        rows={j['id']:j for j in t.jobs()}
        current=rows.get(form.get('id'))
        need(current and current.get('brief') and current['kind']==1,'请选择关联需求的策划案')
        bid=current['brief']['id']
        history={x['rev']:x for x in b.versions(bid)}
        def read(j):
            need(j and j['kind']==1 and j.get('brief',{}).get('id')==bid and j['feature']==current['feature']
                 and j['brief']['rev'] in history and j['state']=='completed' and j['files'],'策划案版本不匹配')
            f=j['files'][0]
            need(f.get('hash') and t.checked_file(f),'策划案已变化或缺失，请先核对原件')
            raw=Path(f['path']).read_bytes()
            need(w.sha(raw)==f['hash'],'读取时原件已变化')
            return history[j['brief']['rev']],raw.decode('utf-8-sig'),dict(id=j['id'],rev=j['brief']['rev'],name=f['name'],hash=f['hash'])
        new,body,right=read(current)
        old=left=None;prev=''
        if form.get('previous'):
            old,prev,left=read(rows.get(form['previous']))
            need(old['rev']<new['rev'],'请选择更早的同一需求版本')
        return dict(left=left,right=right,title=new['title'],**analyze(old,new,prev,body))
