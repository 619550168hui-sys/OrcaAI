"""Offline snapshot. Never restore in-place or launch the restored application."""
import datetime, hashlib, json, sqlite3, shutil
from pathlib import Path


def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()


def files(base):
    return sorted(p for p in base.rglob('*') if p.is_file() and '__pycache__' not in p.parts)


def manifest(base):
    return {p.relative_to(base).as_posix():sha(p) for p in files(base) if p!=base/'清单.json'}


def backup(src,dest,content=False):
    src=src.resolve()
    if dest.resolve()!=dest or not (src/'数据/tasks.sqlite').exists():raise ValueError('备份路径无效')
    if dest.is_relative_to(src) and not dest.is_relative_to(src/'版本备份'):
        raise ValueError('工程内仅允许写入版本备份子目录')
    dest.mkdir(parents=True,exist_ok=False)
    start=datetime.datetime.now().isoformat()
    dbs=[]
    try:
        for name in ('tasks','catalog'):
            p=src/'数据'/(name+'.sqlite')
            db=sqlite3.connect(p.as_uri()+'?mode=ro',uri=True)
            dbs.append(db)
            db.execute('begin')
            db.execute('select count(*) from sqlite_master').fetchone()
        jobs=[json.loads(r[0]) for r in dbs[0].execute('select body from jobs')]
        if any(j['state'] in ('running','queued','publishing','stopping') for j in jobs):
            raise ValueError('请暂停接单，等待任务完成')
        for key in ('Skill','配置','工作台','测试','数据/会话附件'):
            for p in files(src/key):
                if p.resolve()!=p:raise ValueError('源文件重定向')
                out=dest/p.relative_to(src)
                out.parent.mkdir(parents=True,exist_ok=True)
                shutil.copy2(p,out)
                if sha(p)!=sha(out):raise ValueError('复制期间发生变化')
        for key in ('AGENTS.md','启动工作台.cmd','workbench.cmd','工作台.html','数据/current.json'):
            if (src/key).is_file():
                (dest/key).parent.mkdir(parents=True,exist_ok=True)
                shutil.copy2(src/key,dest/key)
        (dest/'数据').mkdir(exist_ok=True)
        for db,name in zip(dbs,('tasks','catalog')):
            dst=sqlite3.connect(dest/'数据'/(name+'.sqlite'))
            try:
                db.backup(dst)
                if dst.execute('pragma integrity_check').fetchall()!=[('ok',)] or dst.execute('pragma foreign_key_check').fetchall():
                    raise ValueError('备份数据库校验失败')
            finally:dst.close()
        products=[]
        for j in jobs:
            for f in j.get('files',[]) or ([j['pendingFile']] if j.get('pendingFile') else []):
                p=Path(f['path'])
                h=sha(p) if p.is_file() and p.resolve()==p else None
                product=dict(id=j['id'],path=str(p),recorded=f.get('hash'),observed=h,copy=None)
                if content and h:
                    out=dest/'成品副本'/h/p.name
                    out.parent.mkdir(parents=True,exist_ok=True)
                    if not out.exists():shutil.copy2(p,out)
                    if sha(out)!=h:raise ValueError('交付指纹变化')
                    product['copy']=out.relative_to(dest).as_posix()
                products.append(product)
        meta=dict(cutoff=start,original=str(src),products=products,files=manifest(dest))
        (dest/'清单.json').write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding='utf8')
        return meta
    finally:
        for db in dbs:db.close()


def restore(src,out):
    if out.exists() or out.resolve()!=out or out.is_relative_to(src.resolve()):raise ValueError('仅可恢复到全新独立目录')
    data=json.loads((src/'清单.json').read_text(encoding='utf8'))
    if manifest(src)!=data['files'] or any(p.resolve()!=p for p in files(src)):raise ValueError('备份指纹不符')
    shutil.copytree(src,out)
    if manifest(out)!=data['files']:raise ValueError('恢复指纹不符')
    return data


if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser()
    p.add_argument('action',choices=['backup','restore'])
    p.add_argument('source',type=Path)
    p.add_argument('target',type=Path)
    p.add_argument('--content',action='store_true')
    a=p.parse_args()
    result=backup(a.source.absolute(),a.target.absolute(),a.content) if a.action=='backup' else restore(a.source.absolute(),a.target.absolute())
    print(result['cutoff'],len(result['files']),len(result['products']))
