"""Local path preferences. Explicit references, never a recursive disk scan."""
from pathlib import Path
import json
import os
import re
import sqlite3
import tempfile
import copy

ROOT=Path(__file__).resolve().parents[3]
TOKEN='{功能}'


def need(test,msg):
    if not test:raise ValueError(msg)


def root(cfg):
    return Path(cfg.get('workspaceRoot',ROOT)).resolve()


def settings_file(cfg):
    return root(cfg)/'配置'/'路径设置.json'


def load(cfg):
    path=settings_file(cfg)
    if not path.exists():return dict(defaults={},features={},sources={},files={})
    need(path.resolve()==path,'路径配置文件发生重定向')
    return json.loads(path.read_text(encoding='utf-8-sig'))


def write(cfg,prefs):
    dest=settings_file(cfg)
    need(dest.resolve()==dest,'路径配置文件发生重定向')
    dest.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.NamedTemporaryFile(dir=dest.parent,mode='w',encoding='utf8',delete=False) as f:
        json.dump(prefs,f,ensure_ascii=False,indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name,dest)


def default(cfg,kind):
    folder=cfg['modes'][kind].get('outputFolder')
    if folder:
        need(Path(folder).name==folder and folder not in ('.','..'),'默认交付目录须为单层文件夹')
        return str(root(cfg)/'输出'/folder)
    if kind==1:return str(root(cfg)/'策划案')
    return str(Path(cfg['source']).resolve()/(TOKEN+cfg['modes'][kind]['suffix']))


def output(cfg,feature,kind,prefs=None):
    if prefs is None:prefs=load(cfg)
    key=str(kind)
    local=prefs['features'].get(feature,{})
    value=local.get(key) or prefs['defaults'].get(key)
    if not value:value=default(cfg,kind)
    folder=local_path(value.replace(TOKEN,feature))
    check_path(folder,cfg,True)
    return folder


def public(cfg,prefs):
    return dict(defaults=prefs['defaults'],features=prefs['features'],sources=prefs['sources'],
                patterns={str(i):default(cfg,i) for i,m in enumerate(cfg['modes']) if m['format']!='text'})


def local_path(value):
    need(isinstance(value,str) and 0<len(value.strip())<=550,'请输入本机绝对路径')
    value=value.strip().strip('"')
    p=Path(value)
    need(p.is_absolute() and p.parent!=p and '..' not in p.parts and not p.drive.startswith('\\'),
         '请使用本机磁盘绝对路径，不支持根目录、网络共享或上级跳转')
    if os.name=='nt':
        import ctypes
        need(re.fullmatch('[A-Za-z]:',p.drive) and ctypes.windll.kernel32.GetDriveTypeW(p.anchor) in (2,3,6),
             '只支持本机磁盘')
    for part in p.parts[1:]:
        need(not re.search(r'[<>:"|?*\x00-\x1f]',part) and not part.endswith((' ','.')) and not Path(part).is_reserved(),
             '路径中含有无效或保留名称')
    return p


def check_path(p,cfg,output_dir=False):
    base=root(cfg)
    protected=[base/name for name in ('数据','配置','版本备份','工作台','Skill','测试')]
    if output_dir:protected.extend([Path(cfg['project']),Path(cfg['project']).parent/'data'])
    if os.name=='nt':
        protected.extend(Path(os.environ[key]) for key in ('SystemRoot','ProgramFiles','ProgramFiles(x86)') if os.environ.get(key))
    need(p not in (base,Path(cfg['source'])) and not any(p.is_relative_to(v) for v in protected),
         '请选择独立的资料或交付目录，避开工程源码、工作台内部目录和系统目录')
    need(not any(x.casefold() in ('_work','.git','.codex','.ssh','.aws') for x in p.parts),'不能选用暂存或私有配置目录')
    need(p.resolve()==p and not p.is_symlink() and not p.is_junction(),'路径经过了重定向，请直接填写实际路径')
    if output_dir:
        parent=next((v for v in (p,*p.parents) if v.exists()),None)
        need(parent and parent.is_dir() and os.access(parent,os.W_OK),'目录或其上级不可写，或目标是文件')


def folder_files(path):
    if not path.is_dir() or path.resolve()!=path:return []
    return [p for p in sorted(path.iterdir()) if p.suffix.lower() in ('.md','.xlsx') and
            not p.name.startswith(('.','~$')) and p.is_file() and not p.is_symlink()]


def extended(cfg,original,prefs):
    # Names identify a source across relocation. Files have only one index row.
    seen=set()
    for name,record in prefs['files'].items():
        path=Path(record['path'])
        if path in seen:continue
        seen.add(path)
        if not path.exists():
            yield path,name,record['feature']
        elif path.is_file() and path.resolve()==path:
            yield path,name,record['feature']
    for path,name,feature in original:
        if path not in seen and name not in prefs['files']:
            seen.add(path)
            yield path,name,feature
    for feature,folder in prefs['sources'].items():
        for path in folder_files(Path(folder)):
            name='功能资料/'+feature+'/'+path.name
            if path not in seen and name not in prefs['files']:
                seen.add(path)
                yield path,name,feature


def allowed(path,cfg):
    if path.suffix.lower() not in ('.md','.xlsx') or path.resolve()!=path:return False
    prefs=load(cfg)
    return any(Path(x['path'])==path for x in prefs['files'].values()) or any(
        Path(v)==path.parent for v in prefs['sources'].values())


def remember(cfg,job,record):
    """Index only the newly produced artifact, never its arbitrary siblings."""
    prefs=load(cfg)
    kind=job['kind']
    if not cfg['modes'][kind].get('outputFolder') and str(kind) not in prefs['defaults'] and str(kind) not in prefs['features'].get(job['feature'],{}):return
    path=Path(record['path'])
    name='独立交付/'+job['id']+'/'+path.name
    prefs['files'][name]=dict(feature=job['feature'],path=str(path),output=True,mode=kind,hash=record['hash'])
    write(cfg,prefs)


def rewrite(value,old,new,digest):
    changed=False
    if isinstance(value,dict):
        if value.get('path')==old and value.get('hash')==digest:
            value['path']=new
            changed=True
        for v in value.values():changed=rewrite(v,old,new,digest) or changed
    elif isinstance(value,list):
        for v in value:changed=rewrite(v,old,new,digest) or changed
    return changed


def relink(db,old,new,digest):
    changed=[]
    for table in ('jobs','briefs'):
        if not db.execute("select 1 from sqlite_master where type='table' and name=?",(table,)).fetchone():continue
        for rowid,raw in db.execute('select rowid,body from '+table).fetchall():
            body=json.loads(raw)
            if rewrite(body,old,new,digest):
                db.execute('update '+table+' set body=? where rowid=?',(json.dumps(body,ensure_ascii=False,separators=(',',':')),rowid))
                if table=='jobs':changed.append(body['id'])
    return changed

def preview(cfg,form,prefs,snap):
    import workbench as w
    from hashlib import sha256
    kind=form.get('kind')
    feature=form.get('feature','')
    reset=form.get('reset') is True
    value=form.get('value','')
    need(isinstance(feature,str) and isinstance(value,str),'路径参数无效')
    need((kind=='output' and not feature) or any(f['name']==feature for f in snap['features']),'未找到功能，请刷新')
    after=copy.deepcopy(prefs)
    info=dict(feature=feature,kind=kind,reset=reset)
    if kind=='output':
        mode=form.get('mode')
        need(type(mode) is int and 0<=mode<len(cfg['modes']) and cfg['modes'][mode]['format']!='text','工作类型无效')
        k=str(mode)
        original=default(cfg,mode)
        inherit=prefs['defaults'].get(k,original)
        previous=prefs['features'].get(feature,{}).get(k,inherit.replace(TOKEN,feature)) if feature else inherit
        if feature:w.valid_name(feature)
        section=after['features'].setdefault(feature,{}) if feature else after['defaults']
        if reset:
            need(k in section,'已使用默认设置')
            del section[k]
            if feature and not section:del after['features'][feature]
            dest=inherit.replace(TOKEN,feature) if feature else original
        else:
            need(not feature or TOKEN not in value,'独立目录请填写具体路径')
            dest=str(local_path(value))
            need(dest!=previous,'该目录已在使用，无需重复设置')
            section[k]=dest
        targets=[feature] if feature else [f['name'] for f in snap['features'] if k not in prefs['features'].get(f['name'],{})]
        for which in (targets if TOKEN in dest and targets else [feature or '新功能']):
            folder=local_path(dest.replace(TOKEN,which))
            check_path(folder,cfg,True)
        info.update(mode=mode,old=previous,new=dest,title=cfg['modes'][mode]['name'],
                    effect=('仅此功能' if feature else f'当前 {len(targets)} 个使用默认值的功能和后续新增功能')+
                    '的新交付使用此目录，不存在时在首次交付时创建。已有文件和版本保持原位。')
    elif kind=='source':
        old=prefs['sources'].get(feature,'')
        if reset:
            need(old,'没有附加目录')
            del after['sources'][feature]
            dest=''
            names=[]
        else:
            p=local_path(value)
            check_path(p,cfg)
            need(p.is_dir(),'引用目录不存在，请先核对路径')
            dest=str(p)
            names=[f.name for f in folder_files(p)]
            after['sources'][feature]=dest
        info.update(old=old,new=dest,title='附加资料目录',count=len(names),sample=names[:5],
            signature=sha256(w.packed(names).encode()).hexdigest(),
            effect=f'直接读取目录下 {len(names)} 份 Markdown 或 Excel。不会扫描子目录或自动提交给 AI。原有自动归档资料保留。'+
            ('旧目录将停止收录，依赖旧版的任务可能需重选资料。' if old else ''))
    elif kind=='file':
        name=form.get('name')
        doc=next((x for x in w.feature_docs(snap,feature) if x['name']==name),None)
        need(doc and not reset,'请选择已登记的引用文件')
        saved=prefs['files'].get(name,{})
        digest=doc['hash'] or saved.get('hash')
        need(digest,'缺少可验证的原件指纹，请恢复原件或添加资料目录')
        p=local_path(value)
        check_path(p,cfg)
        need(p.is_file() and p.suffix.lower() in ('.md','.xlsx') and p.suffix.lower()==Path(name).suffix.lower(),'请选择同格式的现有文件')
        need(p!=Path(doc['path']),'已在使用该文件')
        need(not any(Path(x['path'])==p and x['name']!=name for x in snap['docs']),'该位置已有独立索引，请通过功能设置关联此资料')
        need(w.sha(p.read_bytes())==digest,'内容与登记版本不同。请通过附加资料目录引入新版本，避免历史任务引用错误。')
        after['files'][name]={**saved,'feature':doc['feature'],'path':str(p),'hash':digest,'output':False}
        owners=[f['name'] for f in snap['features'] if f['name']==doc['feature'] or name in f['links']]
        info.update(old=doc['path'],new=str(p),name=name,title='文件引用',digest=digest,
                    effect='同步更新同一版本在资料索引、需求与任务中的引用，不移动文件。关联功能包括 '+'、'.join(owners))
    else:raise ValueError('未知设置类型')
    need(form.get('previous',info['old'])==info['old'],'路径已在其他页面修改，请刷新后重试')
    need(prefs!=after,'设置没有变化')
    info['stamp']=w.sha(w.packed([prefs,info,after]).encode())
    return info,after


def configure(form):
    import tasks as t
    import workbench as w
    with t.LOCK,w.BUILD:
        cfg=t.CFG
        prefs=load(cfg)
        snap=w.snapshot()
        info,after=preview(cfg,form,prefs,snap)
        if form.get('confirm') is not True:return info
        need(form.get('stamp')==info['stamp'],'设置或文件已变化，请重新预览')
        need(not any(j['state'] in t.LIVE for j in t.jobs()),'有任务正在执行，请等结束后再确认')
        changed=[]
        con=sqlite3.connect(t.DB,timeout=10)
        try:
            with con:
                if info['kind']=='file':
                    changed=relink(con,info['old'],info['new'],info['digest'])
                write(cfg,after)
                w.build(cfg)
                if info['kind']=='file':
                    actual=next((d for d in w.snapshot()['docs'] if d['name']==info['name']),None)
                    need(actual and actual['path']==info['new'] and actual['hash']==info['digest'],'引用复核失败，已撤销')
        except Exception:
            write(cfg,prefs)
            w.build(cfg)
            raise
        finally:con.close()
        for jid in changed:t.changed(jid)
        return dict(ok=True,updated=len(changed))
