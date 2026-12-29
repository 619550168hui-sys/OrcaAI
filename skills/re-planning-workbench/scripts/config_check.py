"""Compare selected, fingerprinted XLSX sources locally using an explicit field map."""
from collections import defaultdict
from io import BytesIO
from pathlib import Path
import hashlib
import json
import re
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter


def require(condition, message):
    if not condition:
        raise ValueError(message)


def text(value):
    return json.dumps(value, ensure_ascii=False, default=str, separators=(',', ':'))


def cell_value(cell):
    if cell.data_type in ('f', 'e'):
        raise ValueError('公式缓存未经独立验证或单元格为错误值')
    value = cell.value
    if isinstance(value, int) and not isinstance(value, bool) and re.fullmatch('0+', cell.number_format or ''):
        return str(value).zfill(len(cell.number_format))
    return value


def read_sheet(raw, spec, label, tick):
    book = load_workbook(BytesIO(raw), read_only=True, data_only=False, keep_links=False)
    try:
        require(spec['sheet'] in book.sheetnames, label + ' 缺少页签 ' + spec['sheet'])
        sheet = book[spec['sheet']]
        sheet.reset_dimensions()
        header = spec.get('header', 1)
        require(type(header) is int and header > 0, '表头行必须是正整数')
        rows = iter(sheet.iter_rows(min_row=header))
        names = [c.value for c in next(rows, ())]
        columns = {}
        for field, source in spec['fields'].items():
            require(names.count(source) == 1, f'{label} {sheet.title} 第{header}行：字段缺失或重名 {source}')
            columns[field] = names.index(source)
        records = []
        for number, row in enumerate(rows, header + 1):
            if number % 128 == 0:
                tick()
            data = {}
            for field, index in columns.items():
                try:
                    data[field] = cell_value(row[index]) if index < len(row) else None
                except ValueError as error:
                    raise ValueError(f'{label} {sheet.title} 第{number}行 {field}：{error}') from error
            if any(v is not None for v in data.values()):
                records.append((number, data))
        return records
    finally:
        book.close()


def analyze(mapping, refs, compare, tick=lambda: None):
    require(isinstance(mapping, dict) and mapping.get('version') == 1, '需要 version=1 的映射模板')
    tables = mapping.get('tables')
    require(isinstance(tables, dict) and tables, '至少映射一张表')
    selected = {item['name']: item for item in refs}
    sources, results, changes = {}, [], []
    indexed = {}
    exceptions = mapping.get('exceptions', [])
    for name, conf in tables.items():
        versions = {}
        for version in (('old','new') if compare else ('new',)):
            tick()
            spec = conf[version]
            fields = spec['fields']
            keys = conf['key'] + [conf['channel']]
            require(bool(conf['key']) and all(f in fields for f in keys), f'{name} 缺少主键或渠道映射')
            if compare:
                require(set(fields) == set(conf['new']['fields']), f'{name} 两版逻辑字段不一致')
            ref = selected.get(spec['file'])
            require(ref and Path(ref['path']).suffix.lower() == '.xlsx', '请勾选模板引用的 Excel：' + spec['file'])
            if ref['name'] not in sources:
                raw = Path(ref['path']).read_bytes()
                require(hashlib.sha256(raw).hexdigest() == ref['hash'], '源表指纹已变更')
                sources[ref['name']] = raw
            group = defaultdict(list)
            for number, row in read_sheet(sources[ref['name']], spec, name + ' ' + version, tick):
                key = tuple(row[k] for k in keys)
                group[key].append((number, row))
            versions[version] = group
        indexed[name] = versions

    def issue(rule, table, row, field, key, detail, severity='错误'):
        spec = tables[table]['new']
        matches = [ex for ex in exceptions if all(ex.get(k) == v for k,v in
                   [('rule',rule),('table',table),('key',list(key)),('field',field)]) and ex.get('evidence')]
        if matches:
            severity = '有据例外'
            detail += '；依据：' + str(matches[0]['evidence'])
        results.append([severity,rule,table,spec['file'],spec['sheet'],row,field,text(key),detail])

    for name, versions in indexed.items():
        conf = tables[name]
        new = versions['new']
        keys = conf['key'] + [conf['channel']]
        sequences = defaultdict(list)
        for key, records in new.items():
            tick()
            number, row = records[0]
            if len(records) > 1 or any(v in (None,'') for v in key):
                issue('主键唯一',name,number,'+'.join(keys),key,'缺键或重复，涉及行 '+','.join(str(n) for n,_ in records))
                continue
            if conf.get('channels') and row[conf['channel']] not in conf['channels']:
                issue('渠道适用',name,number,conf['channel'],key,'不在渠道清单内')
            for link in conf.get('references',[]):
                target = link['table']
                values = tuple(row[f] for f in link['fields'])
                require(len(values) == len(tables[target]['key'])+1, '关联键须与目标主键及渠道一致')
                if len(indexed[target]['new'].get(values,[])) != 1:
                    issue('跨表引用',name,number,'+'.join(link['fields']),key,'目标缺失或不唯一：'+target+text(values))
            level = conf.get('sequence')
            if level:
                group = tuple(row[f] for f in level['group'])
                value = row[level['field']]
                if type(value) is not int:
                    issue('等级连续',name,number,level['field'],key,'等级不是整数','设计疑问')
                else:
                    sequences[group].append((value,number,key))
        for group, entries in sequences.items():
            previous = conf['sequence'].get('start',1)-1
            for value,number,key in sorted(entries,key=lambda r:(r[0],r[1])):
                if value != previous+1:
                    issue('等级连续',name,number,conf['sequence']['field'],key,
                          f'组 {text(group)}，预期 {previous+1}，实际 {value}','设计疑问')
                previous=value
        if compare:
            old = versions['old']
            for key in sorted(old.keys() | new.keys(),key=text):
                before,after=old.get(key,[]),new.get(key,[])
                if any(v in (None,'') for v in key) or max(len(before),len(after))>1:
                    kind='冲突'
                elif not before:kind='新增'
                elif not after:kind='删除'
                elif text(before[0][1])!=text(after[0][1]) and before[0][1]!=after[0][1]:kind='修改'
                else:continue
                changes.append([kind,name,text(key),text(before),text(after),
                                conf.get('impact',name),'补齐或消除键歧义后重跑' if kind=='冲突' else '核对关联表与版本后确认'])
    return results,changes


def export(path, mapping, refs, findings, changes, diff):
    book=Workbook()
    book.remove(book.active)
    pages=[
        ('核查结果',['分类','规则','表','源文件','页签','行','字段','复合键与渠道','说明'],findings),
        ('输入清单',['资料名','SHA-256'],[[r['name'],r['hash']] for r in refs]),
        ('映射模板',['参数','JSON'],[[k,text(v)] for k,v in mapping.items()])]
    if diff:
        pages.insert(0,('版本差异',['类型','表','主键与渠道','旧行及值','新行及值','影响范围','建议'],changes))
    for title,header,rows in pages:
        sheet=book.create_sheet(title)
        for values in [header,*rows]:
            sheet.append(values)
            for cell in sheet[sheet.max_row]:
                if isinstance(cell.value,str):
                    require(len(cell.value)<=32767,'单元格超长，请缩小字段范围')
                    cell.data_type='s'
        for cell in sheet[1]:
            cell.font=Font(bold=True,color='FFFFFF')
            cell.fill=PatternFill('solid',fgColor='284C64')
        sheet.freeze_panes='A2'
        sheet.auto_filter.ref=sheet.dimensions
        for i, col in enumerate(sheet.columns,1):
            sheet.column_dimensions[get_column_letter(i)].width=min(65,max(12,max(len(str(c.value or '')) for c in col)+3))
    book.save(path)
    book.close()
