"""Local tracking design and ordered, request-bound funnel analysis."""
import copy
import importlib.util
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

def need(ok,msg):
    if not ok:raise ValueError(msg)

def unique(items,key):
    result={}
    for item in items:
        name=item[key]
        need(isinstance(name,str) and name and name not in result,'标识为空或重复：'+str(name))
        result[name]=item
    return result

def design_checks(packet):
    old=unique(packet['before']['tracking_events'],'event_name')
    new=unique(packet['after']['tracking_events'],'event_name')
    findings=[]
    for event in sorted(old.keys()|new.keys()):
        if event not in old:findings.append(('新增事件',event,''))
        if event not in new:
            findings.append(('废弃事件',event,''));continue
        fields=unique(new[event]['fields'],'field')
        previous=unique(old.get(event,{}).get('fields',[]),'field')
        for name in sorted(previous.keys()|set(new[event].get('required',[]))):
            if name not in fields:findings.append(('漏参',event,name))
            elif name in previous and fields[name]['type']!=previous[name]['type']:findings.append(('类型变化',event,name))
        for k in ['goal','rule','trigger','metric']:
            if not new[event].get(k):findings.append(('关联缺失',event,k))
        if not new[event].get('metric_source'):findings.append(('缺指标来源',event,'metric_source'))
    return findings

def workbook(packet,path):
    generator=Path(__file__).resolve().parents[3]/'Skill/slg-tracking-dashboard/scripts/generate_excel.py'
    spec=importlib.util.spec_from_file_location('tracking_excel_generator',generator)
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
    findings=design_checks(packet)
    book,_,summary=mod.build_workbook(copy.deepcopy(packet['after']))
    try:
        info=book['说明'];info.append(['需求',packet['requirement']]);info.append(['事件','目标','规则','触发时机','指标','指标来源'])
        for e in packet['after']['tracking_events']:
            info.append([e.get(k,'') for k in ('event_name','goal','rule','trigger','metric','metric_source')])
        sheet=book['自检结果'];sheet.append(['版本对照','事件','字段'])
        for row in findings:sheet.append(row)
        for tab in book:
            for row in tab:
                for cell in row:
                    if cell.data_type=='f':cell.data_type='s'
        book.save(path)
    finally:book.close()
    return findings,summary

def funnel(packet):
    cfg=packet['cohort'];steps=cfg['steps'];need(isinstance(steps,list) and len(steps)>=2 and len(set(steps))==len(steps),'步骤须唯一且至少两个')
    start=date.fromisoformat(cfg['date']);hours=cfg['hours'];need(type(hours) is int and 0<hours<=168,'窗口须为 1–168 小时')
    need(cfg['timezone']=='+08:00','当前固定 UTC+08:00')
    tz=timezone(timedelta(hours=8));quality=Counter();events={};conflicts=set();seen_time={}
    for r in packet['rows']:
        if not isinstance(r,dict) or any(not isinstance(r.get(k),str) or not r[k].strip() for k in ('id','role','request','event','ts','group')):
            quality['缺字段']+=1;continue
        try:
            t=datetime.fromisoformat(r['ts']);need(t.tzinfo is not None,'需带时区');t=t.astimezone(tz)
        except ValueError:quality['无效时间']+=1;continue
        key=r['id'];item=(r['role'],r['request'],r['group'],t,r['event'])
        if key in events:
            quality['重复']+=1
            if events[key]!=item:conflicts.add(key)
            continue
        events[key]=item
        stream=item[:3]
        if stream in seen_time and t<seen_time[stream]:quality['输入乱序']+=1
        seen_time[stream]=max(t,seen_time.get(stream,t))
    quality['冲突事件ID']=len(conflicts)
    streams=defaultdict(list)
    for k,(role,request,group,t,event) in events.items():
        if k not in conflicts and group==cfg['group'] and event in steps:streams[(role,request)].append((t,event))
    users=[set() for step in steps]
    for (role,request),rows in streams.items():
        pos=0;anchor=None;last=None
        for t,event in sorted(rows):
            if pos==0:
                if event!=steps[0] or t.date()!=start:continue
                anchor=t
            elif event!=steps[pos] or t<=last or t-anchor>timedelta(hours=hours):continue
            if t.date()!=start:quality['跨日计入']+=1
            users[pos].add(role);pos+=1;last=t
            if pos==len(steps):break
    counts=[len(u) for u in users]
    return counts,dict(quality)

def review(packet):
    counts,q=funnel(packet);cfg=packet['cohort'];target=cfg['targetPct']
    need(type(target) in (float,int) and 0<=target<=100,'目标比例须在 0–100')
    pct=lambda a,b:f'{100*a/b:.2f}%' if b else '不适用（零分母）'
    lines=['# 漏斗复盘','',f"数据标记：{packet['label']}。原需求：{packet['requirement']}",
           f"口径：{cfg['date']}，UTC+08:00，分群 {cfg['group']}；从首个合格曝光起 {cfg['hours']} 小时内，同角色同请求按时间严格递增匹配。事件 ID 去重，每步按角色去重。",
           '', '| 步骤 | 人数 | 相对首步 | 相对上步 |','|---|---:|---:|---:|']
    for i,(step,n) in enumerate(zip(cfg['steps'],counts)):lines.append(f'| {step} | {n} | {pct(n,counts[0])} | {pct(n,counts[max(i-1,0)])} |')
    gap=f'{100*counts[-1]/counts[0]-target:+.2f} 个百分点' if counts[0] else '不适用（零分母）'
    lines+=['',f'目标 {target}% · 实际减目标 {gap}',f'数据质量：{q}。重复 ID 仅保留一次；冲突 ID 全部排除；乱序按事件时间排序；跨日仍按首步日期归属；缺字段行排除。',
            '覆盖限制：仅覆盖所选日期、分群和已提交记录；同一请求的同时间戳不推断先后。',
            '相关性：仅描述逐步人数与流失位置。','因果假设：步骤流失可能与入口流程或采集遗漏相关，待验证。',
            '验证与调整：先抽核同一请求链的缺报与时序，再对流程调整做分组对照。']
    return '\n'.join(lines)
