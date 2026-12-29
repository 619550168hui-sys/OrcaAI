"""Explicit, read-only diagnostics. Never probe write access by creating a file."""
from pathlib import Path
import os, shutil, sqlite3, hashlib
import desk_paths as paths


def digest(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()


def writable(p):
    if not os.access(p,os.W_OK) or not os.access(p,os.R_OK):return False
    if os.name!='nt':return bool(p.stat().st_mode & 0o222)
    import ctypes as c
    from ctypes import wintypes as w
    kernel=c.WinDLL('kernel32',use_last_error=True)
    fn=kernel.CreateFileW
    fn.argtypes=[w.LPCWSTR,w.DWORD,w.DWORD,c.c_void_p,w.DWORD,w.DWORD,w.HANDLE]
    fn.restype=w.HANDLE
    h=fn(str(p),7,7,None,3,0x02000000,None)
    if h in (None,c.c_void_p(-1).value):return False
    kernel.CloseHandle(w.HANDLE(h))
    return True


def inspect(cfg,snap,jobs,dbfile):
    rows=[]; issues=[]; products=[]; checked={}; byname={}
    prefs=paths.load(cfg)
    def issue(who,p,msg,action):
        issues.append(dict(who=who,path=str(p),problem=msg,preview=action))
    for i,m in enumerate(cfg['modes']):
        if m['format']=='text':continue
        groups={}
        pattern=prefs['defaults'].get(str(i),paths.default(cfg,i))
        for f in snap['features'] or [dict(name='示例')]:
            feature=f['name']
            own=prefs['features'].get(feature,{}).get(str(i))
            raw=own or pattern.replace(paths.TOKEN,feature)
            groups.setdefault((raw,bool(own)),[]).append(feature)
        if not any(not own for _,own in groups):groups[pattern.replace(paths.TOKEN,'新功能'),False]=[]
        for (raw,own),features in groups.items():
            row=dict(mode=i,title=m['name'],path=raw,own=own,features=features,free=None,status='可读写')
            rows.append(row)
            try:
                folder=paths.local_path(raw)
                paths.check_path(folder,cfg,True)
                parent=next(p for p in (folder,*folder.parents) if p.is_dir())
                row['free']=shutil.disk_usage(parent).free
                if not writable(parent):raise ValueError('只读或缺少读写权限')
                if not folder.is_dir():raise ValueError('缺目录')
                if row['free']<100*1024*1024:raise ValueError('可用空间不足 100 MiB')
            except (OSError,ValueError,RuntimeError,StopIteration) as e:
                row['status']=str(e) or '目录异常'
                issue(m['name'],raw,row['status'],'首次交付时创建，或在设置中改选现有目录' if str(e)=='缺目录' else '复核磁盘、权限和实际目录后单项调整')
    def check(who,value,expected):
        p=Path(value)
        try:
            if p not in checked:
                if not p.is_absolute() or p.resolve()!=p or p.is_symlink():raise ValueError('路径重定向')
                checked[p]=digest(p)
            actual=checked[p]
        except (OSError,ValueError,RuntimeError) as e:
            issue(who,p,'原件缺失、重定向或不可读','按原指纹找回同版原件，并在设置中预览单条重新定位')
            return ''
        if not expected:issue(who,p,'缺历史指纹','仅保存本次观察值，交付时版本待人工核对')
        elif actual!=expected:issue(who,p,'同名异版或内容已变','保留两版，禁止自动替换引用')
        byname.setdefault(p.name.casefold(),{}).setdefault(actual,set()).add(str(p))
        return actual
    index=set()
    try:
        db=sqlite3.connect(dbfile.resolve().as_uri()+'?mode=ro',uri=True)
        try:index=set(db.execute('select path,hash from documents where current=1'))
        finally:db.close()
    except sqlite3.Error:issue('索引',dbfile,'索引不可读','检查索引库后刷新资料')
    expected=set()
    for doc in snap['docs']:
        key=(doc['path'],doc['hash'])
        expected.add(key)
        check(doc['feature'],*key)
        if key not in index:issue(doc['feature'],key[0],'索引缺失或版本不同','核对原件后刷新资料')
    for path,_ in index-expected:issue('索引',path,'多余索引','核对快照版本后刷新资料')
    for j in jobs:
        jid=j['id']
        stage=j.get('staging')
        files=j.get('files',[]) or ([j['pendingFile']] if j.get('pendingFile') else [])
        if stage and (not Path(stage).is_dir() or Path(stage).resolve()!=Path(stage)):
            issue(jid,stage,'暂存目录缺失或重定向','保留任务并核对备份')
        for f in files:
            h=check(jid,f['path'],f.get('hash'))
            if (f['path'],h) not in index:issue(jid,f['path'],'成品未按当前指纹收录','核对交付记录与索引')
            matches=[]
            if stage and Path(stage).is_dir() and Path(stage).resolve()==Path(stage):
                try:
                    for x in Path(stage).glob('*'+Path(f['path']).suffix):
                        if x.is_file() and not x.is_symlink() and digest(x)==h:matches.append(str(x))
                except OSError:pass
            if len(matches)!=1:issue(jid,stage or '未记录','暂存原件不唯一或缺失','按任务号和指纹人工复核')
            products.append(dict(id=jid,path=f['path'],recorded=f.get('hash'),actual=h,stage=matches))
    for name,versions in byname.items():
        if len(versions)>1:
            issue(name,'、'.join(sorted(set.union(*versions.values()))),'同名异版','保留各自引用，禁止批量替换')
    return dict(rows=rows,issues=issues,products=products,features=len(snap['features']),indexed=len(index),
                verified=len(checked),batchAllowed=False)
