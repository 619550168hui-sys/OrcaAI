"""Read the RE Topic Map and its single authoritative machine layout."""
import hashlib
import re
from pathlib import Path

LAYOUT='.claude/repository-layout.local.md'
MAP='.claude/knowledge/client-knowledge-base-map.md'
START='agent/START.md'
OVERVIEW='project/overview.md'


def require(ok,msg):
    if not ok:raise ValueError(msg)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def read(path):
    require(path.is_file() and 0<path.stat().st_size<=8_000_000,'文件缺失、为空或超过 8 MB · '+path.name)
    raw=path.read_bytes()
    text=raw.decode('utf-8-sig')
    require(text.strip(),'空白文件 · '+path.name)
    return text,digest(raw)


def inside(base,rel):
    path=(base/rel).resolve()
    require(path.is_relative_to(base.resolve()),'引用超出所属目录')
    return path


def rows(text):
    for n,line in enumerate(text.splitlines(),1):
        line=line.strip()
        if line.startswith('|'):
            yield n,[s.strip().replace(chr(96),'') for s in line.strip('|').split('|')]


def topics(text):
    catalog={}
    for n,c in rows(text):
        if len(c)!=4 or not re.fullmatch(r'[\w/-]+\.md',c[1]):continue
        roots=[s.strip() for s in c[2].split('、') if s.strip().startswith('Assets/')]
        catalog[c[1]]=dict(topic=c[0],page=c[1],roots=roots,anchors=c[3],line=n,aliases=[])
    for _,c in rows(text):
        if len(c)!=3:continue
        for page in c[2].split(' / '):
            if page in catalog:catalog[page]['aliases'].extend(c[0].split(' / '))
    require(START in catalog and OVERVIEW in catalog,'主题映射缺少启动页或概览')
    return list(catalog.values())


def config_values(text):
    values={}
    for _,c in rows(text):
        if len(c)>=2 and c[0] in ('KNOWLEDGE_BASE','CLIENT_PROJECT'):
            require(c[0] not in values,'布局变量重复 · '+c[0])
            values[c[0]]=c[1]
    require(values.get('KNOWLEDGE_BASE'),'缺少 KNOWLEDGE_BASE')
    return values


def probe(project,candidate=None):
    base=Path(project).resolve()
    marker=base/LAYOUT
    status=dict(ready=False,layout=str(marker),exists=marker.exists(),topics=[],root='',checks=[],mapPath=str(base/MAP))
    checks=status['checks']
    step='主题映射'
    try:
        text,status['mapHash']=read(inside(base,MAP))
        status['topics']=topics(text)
        checks.append('主题映射 · '+str(len(status['topics']))+' 项')
        step='本机配置'
        if candidate is None:
            require(status['exists'],'缺少 repository-layout.local.md')
            values=config_values(read(inside(base,LAYOUT))[0])
            if values.get('CLIENT_PROJECT'):
                require(Path(values['CLIENT_PROJECT']).is_absolute() and Path(values['CLIENT_PROJECT']).resolve()==base,'CLIENT_PROJECT 与当前工程不一致')
            candidate=values['KNOWLEDGE_BASE']
            checks.append('工程布局')
        require(isinstance(candidate,str) and not any(x in candidate for x in ('|',chr(96),'\r','\n','\0')),'请输入本机绝对路径')
        path=Path(candidate.strip())
        require(path.is_absolute() and len(path.drive)==2 and path.name.casefold()=='knowledgebase-re','请选择本机 knowledgeBase-re 根目录')
        kb=path.resolve()
        require(kb.name.casefold()=='knowledgebase-re' and kb.is_dir(),'knowledgeBase-re 目录不存在或不可访问')
        status['root']=str(kb)
        step='启动入口'
        client=inside(kb,'tech/client')
        _,status['startHash']=read(inside(client,START))
        checks.append('启动页 START.md')
        step='项目概览'
        _,status['overviewHash']=read(inside(client,OVERVIEW))
        checks.append('项目概览 overview.md')
        for row in status['topics']:
            p=inside(client,row['page'])
            row['available']=p.is_file() and p.stat().st_size>0
        status.update(ready=True,message='知识库已连接 · 已核对启动页与概览')
    except (ValueError,OSError,RuntimeError) as exc:
        status['message']=step+' · '+str(exc)[:250]
    return status


def setup(project,data):
    base=Path(project).resolve()
    marker=base/LAYOUT
    require(not marker.exists() and not marker.is_symlink(),'本机布局已存在，不覆盖。请在原文件核对路径。')
    require(isinstance(data.get('root'),str) and data['root'].strip(),'请输入知识库根目录')
    result=probe(base,data['root'])
    require(result['ready'],result['message'])
    require((base/'.claude').resolve()==base/'.claude' and (base/'Assets').is_dir(),'请核对 RE 工程路径')
    ver=read(base/'ProjectSettings/ProjectVersion.txt')[0].splitlines()[0].split(':')[-1].strip()
    require(re.fullmatch(r'[\w.]+',ver),'无法识别本机 Unity 版本')
    template=read(Path(str(marker)+'.example'))[0]
    values={'KNOWLEDGE_BASE':result['root'],'CLIENT_PROJECT':str(base),'UNITY_VERSION':ver}
    lines=['# RE 本机仓库布局（勿提交）','','| 变量 | 值 | 说明 |','|---|---|---|']
    quote=chr(96)
    for _,c in rows(template):
        if len(c)<3:continue
        if c[0] in values:val=values[c[0]]
        elif c[1].startswith('Assets/') and inside(base,c[1]).is_dir():val=c[1]
        else:continue
        lines.append(f'| {quote}{c[0]}{quote} | {quote}{val}{quote} | {c[2]} |')
    preview='\n'.join(lines)+'\n'
    require(config_values(preview).get('CLIENT_PROJECT')==str(base),'工程布局模板不匹配')
    stamp=digest((preview+result['startHash']+result['overviewHash']+result['mapHash']).encode())
    if data.get('confirm') is True:
        require(data.get('stamp')==stamp,'配置或入口已变化，请重新校验')
        with marker.open('x',encoding='utf-8') as f:f.write(preview)
        return probe(base)
    return dict(stamp=stamp,preview=preview,path=str(marker))


def bind(project,page):
    status=probe(project)
    require(status['ready'],status['message'])
    topic=next((r for r in status['topics'] if r['page']==page),None)
    require(topic,'请先选择主题映射中的核查范围')
    client=inside(Path(status['root']),'tech/client')
    text,sha=read(inside(client,page))
    return {**topic,'hash':sha,'client':str(client),'mapHash':status['mapHash'],
            'startHash':status['startHash'],'overviewHash':status['overviewHash']},text


def lookup(project,data):
    binding,text=bind(project,data.get('page'))
    q=data.get('query','')
    require(isinstance(q,str) and 0<len(q.strip())<=120,'请输入 1–120 字检索词')
    q=q.strip().casefold()
    hits=[]
    def collect(body,source,name,sha):
        for n,s in enumerate(body.splitlines(),1):
            at=s.casefold().find(q)
            if at<0:continue
            hits.append(dict(source=source,name=name,line=n,hash=sha,body=s[max(0,at-85):at+150].strip()))
            if len(hits)>=100:break
    collect(text,'知识库',binding['page'],binding['hash'])
    base=Path(project).resolve()
    scanned=set()
    missing=[]
    limited=len(hits)>=100
    if data.get('code') is True:
        require(binding['roots'] and binding['page'].startswith(('features/','modules/')),'仅功能和模块主题支持限域代码核对')
        for rel in binding['roots']:
            if limited:break
            raw=Path(rel)
            require('..' not in raw.parts and '**' not in rel,'主题根不合法')
            p=inside(base,rel.rstrip('/')) if '*' not in rel else inside(base,raw.parent)
            files=p.glob(raw.name) if '*' in rel else p.rglob('*.cs') if p.is_dir() else [p]
            found=False
            for f in files:
                if len(scanned)>=180 or len(hits)>=100:
                    limited=True
                    break
                if not f.is_file() or f.suffix.lower()!='.cs':continue
                f=f.resolve()
                require(f.is_relative_to(base/'Assets') and f.is_relative_to(p),'代码文件超出映射范围')
                found=True
                if f in scanned:continue
                scanned.add(f)
                name=f.relative_to(base).as_posix()
                try:body,sha=read(f)
                except (OSError,ValueError):
                    missing.append(name)
                    continue
                collect(body,'当前代码',name,sha)
            if not found and not limited:missing.append(rel)
    return dict(hits=hits,scanned=len(scanned),missing=missing,limited=limited,topic=binding)
