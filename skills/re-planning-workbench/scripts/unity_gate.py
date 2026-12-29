"""Read-only MCP preflight and validation of plan-bound QA receipts."""
import asyncio
import json
from pathlib import Path
from openpyxl import load_workbook

def need(ok, reason):
    if not ok:
        raise ValueError(reason)

async def probe(read, project):
    sessions=await read('instances')
    items=sessions.get('instances',[])
    need(sessions.get('success') and len(items)==1 and items[0].get('id'),'需要唯一可识别的目标实例')
    info=(await read('project/info'))['data']
    need(info.get('projectRoot') and Path(info['projectRoot']).resolve()==Path(project).resolve(),'目标工程不符')
    state=(await read('editor/state'))['data']
    need(state.get('advice',{}).get('ready_for_tools') is True and state.get('staleness',{}).get('is_stale') is False,'编辑器未就绪或状态已过期')
    again=await read('instances')
    need([x.get('id') for x in again.get('instances',[])]==[items[0]['id']],'实例已变化')
    return {'instance':items[0]['id'],'project':info['projectRoot'],'unityVersion':info.get('unityVersion'),'editor':state}

async def live(project):
    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client
    async with streamablehttp_client('http://127.0.0.1:8080/mcp') as (rx,tx,_):
        async with ClientSession(rx,tx) as session:
            await session.initialize()
            async def read(name):
                result=await session.read_resource('mcpforunity://'+name)
                packet=json.loads(result.contents[0].text)
                need(packet.get('success') is True,'MCP 读取失败：'+name)
                return packet
            return await probe(read,project)

def preflight(project):
    return asyncio.run(asyncio.wait_for(live(project),10))

def check_window(binding,receipt,ids):
    need(all(binding.get(k) and receipt.get(k)==binding[k] for k in ('plan','entry','hash','instance','scope')),'窗口回执绑定不一致')
    need(binding.get('authorized') is True and receipt.get('compiled') is True,'缺执行授权或编译未通过')
    rows=receipt.get('rows',[])
    need([r.get('id') for r in rows]==ids and len(set(ids))==len(ids),'窗口行序或编号不符')
    need(all(r.get('enabled') is True and r.get('mapping') for r in rows),'存在禁用或缺映射用例')

def collect(source,dest,records,gm):
    need(not dest.exists() and source.resolve()!=dest.resolve(),'需另存独立结果')
    book=load_workbook(source)
    try:
        sheet=book['测试用例']
        need(sheet.max_column==10 and [c.value for c in sheet[1]]=='用例编号 一级模块 子模块 用例名称 用例类型 前置条件 操作步骤 预期结果 测试结果 备注'.split(),'结果须保留标准十列表头')
        ids=[str(sheet.cell(n,1).value) for n in range(2,sheet.max_row+1)]
        need(ids==[r.get('id') for r in records] and len(set(ids))==len(ids),'逐项记录与基线顺序不符')
        for n,row in enumerate(records,2):
            status=row['status']
            need(status in ('通过','失败','阻塞','未验证') and row.get('notes') and row.get('log'),'缺少状态、依据或日志')
            need(status not in ('通过','失败') or row.get('executed') is True,'未执行不能判定实测结果')
            for col,value in [(9,status),(10,row['notes']+' | '+row['log'])]:
                cell=sheet.cell(n,col);cell.value=value;cell.data_type='s'
        need('GM 执行日志' not in book.sheetnames,'基线已含 GM 记录，请核对版本')
        tab=book.create_sheet('GM 执行日志')
        fields=['time','caseId','purpose','command','scope','verification']
        tab.append(fields)
        for event in gm:
            need(all(event.get(k) for k in fields if k!='caseId') and event.get('caseId','') in ['',*ids],'GM 依据不全')
            tab.append([event.get(k,'') for k in fields])
            for cell in tab[tab.max_row]:cell.data_type='s'
        with dest.open('xb') as output:book.save(output)
    finally:book.close()

def replay(packet,source,dest):
    import hashlib
    binding=packet['binding']
    need(packet.get('mode')=='replay','仅支持隔离回放')
    need(hashlib.sha256(source.read_bytes()).hexdigest()==binding['hash'],'基线指纹已变化')
    book=load_workbook(source,read_only=True)
    try:ids=[str(row[0]) for row in list(book['测试用例'].values)[1:]]
    finally:book.close()
    check_window(binding,packet['window'],ids)
    collect(source,dest,packet['results'],packet['gm'])

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description='本机 Unity QA 证据回放（模拟数据不计实测）')
    for key in ['packet','source','output']:parser.add_argument(key,type=Path)
    args=parser.parse_args()
    replay(json.loads(args.packet.read_text(encoding='utf-8-sig')),args.source,args.output)
