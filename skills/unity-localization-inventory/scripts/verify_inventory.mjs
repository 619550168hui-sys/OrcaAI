import fs from 'node:fs/promises';
import path from 'node:path';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { pathToFileURL } from 'node:url';
import { layout, normalize, parseArgs, timestamp, PENDING, LEGACY_APPLICATION_REASON } from './export_inventory.mjs';

// Python standard-library OOXML inspection is independent of the authoring engine.
const CHECK_XLSX = String.raw`
import json, sys, zipfile, posixpath
import xml.etree.ElementTree as E
p = json.load(sys.stdin)
z = zipfile.ZipFile(sys.argv[1])
ns = {'m': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
rns = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
def xml(name): return E.fromstring(z.read(name))
def relations(name):
    folder, base = posixpath.split(name)
    rp = posixpath.join(folder, '_rels', base + '.rels')
    if rp not in z.namelist(): return {}
    return {e.attrib['Id']: (e.attrib['Type'], posixpath.normpath(posixpath.join(folder, e.attrib['Target'])) if not e.attrib['Target'].startswith('/') else e.attrib['Target'].lstrip('/')) for e in xml(rp)}
def text(node): return ''.join(node.itertext()) if node is not None else ''
strings = []
if 'xl/sharedStrings.xml' in z.namelist():
    strings = [''.join(x.itertext()) for x in xml('xl/sharedStrings.xml').findall('m:si', ns)]
styleRoot = xml('xl/styles.xml')
styles = styleRoot.find('m:cellXfs', ns)
fills = styleRoot.find('m:fills', ns)
def orange(cell):
    if cell is None: return False
    fill = fills[int(styles[int(cell.get('s', '0'))].get('fillId', '0'))]
    pattern = fill.find('m:patternFill', ns)
    fg = pattern.find('m:fgColor', ns) if pattern is not None else None
    return pattern is not None and pattern.get('patternType') == 'solid' and fg is not None and fg.get('rgb', '').upper() in ('FFFCE4D6', 'FCE4D6')
formatCodes = {'49': '@'}
for f in styleRoot.findall('m:numFmts/m:numFmt', ns): formatCodes[f.get('numFmtId')] = f.get('formatCode')
def value(cell):
    if cell is None: return None
    v = cell.find('m:v', ns); typ = cell.get('t')
    if typ == 'inlineStr': return text(cell.find('m:is', ns))
    if v is None or v.text is None: return None
    if typ == 's': return strings[int(v.text)]
    if typ in ('str', 'e'): return v.text
    return float(v.text)
def blank(v): return None if v == '' else v
wb = xml('xl/workbook.xml'); sheets = wb.find('m:sheets', ns); wr = relations('xl/workbook.xml')
assert [s.get('name') for s in sheets] == [s['name'] for s in p['sheets']], '页签名称或顺序不符'
checked = 0
orangeRows = []
for i, (sheet, expected) in enumerate(zip(sheets, p['sheets'])):
    sheetpath = wr[sheet.get(rns + 'id')][1]; root = xml(sheetpath)
    cells = {c.get('r'): c for c in root.findall('.//m:sheetData/m:row/m:c', ns)}
    allowed = {}
    def put(row, values):
        for col, v in enumerate(values): allowed[f'{chr(65+col)}{row}'] = v
    put(1, expected['headers'])
    for r, values in enumerate(expected['rows'], 2): put(r, values)
    if expected['markerRow']:
        allowed[('B' if i == 1 else 'A') + str(expected['markerRow'])] = p['marker']
        for r, values in enumerate(expected['pendingRows'], expected['markerRow'] + 1): put(r, values)
    if i == 1: allowed['A2'] = p['total']
    for addr, v in allowed.items():
        got = value(cells.get(addr))
        assert blank(got) == blank(v), f'{expected["name"]}!{addr}: {got!r} != {v!r}'
        if isinstance(v, str) and v:
            assert cells[addr].get('t') in ('s', 'inlineStr', 'str'), f'{addr} 原文被转为数字'
        checked += 1
    for addr, cell in cells.items():
        if addr not in allowed: assert blank(value(cell)) is None, f'出现额外明细：{addr}'
        formula = cell.find('m:f', ns)
        if i == 1 and addr == 'A2' and expected['rows']:
            assert formula is not None and formula.text.lstrip('=') == f'COUNTA(D2:D{len(expected["rows"])+1})', '计数范围错误'
        else: assert formula is None, f'原始文本变成公式：{addr}'
    if i == 1:
        assert value(cells.get('F1')) == '应用位置', '缺少第六列应用位置'
        sources = {}
        pairs = set()
        for r in range(2, len(expected['rows']) + 2):
            typ, key = value(cells.get(f'D{r}')), value(cells.get(f'E{r}'))
            assert typ in ('预制体写死多语言KEY', '代码写死多语言KEY', '写死文本'), '多语言类型非法'
            if typ != '写死文本':
                assert isinstance(key, str) and key, '固定 KEY 缺失'
                assert (typ, key) not in pairs, '来源类型内部存在重复 KEY'
                pairs.add((typ, key)); sources.setdefault(key, set()).add(typ)
            else: assert blank(key) is None, '写死文本不应带 KEY'
        orangeRows = [r for r in range(2, len(expected['rows']) + 2) if len(sources.get(value(cells.get(f'E{r}')), set())) == 2]
        assert orangeRows == expected['orangeRows'], '跨来源标注行与数据不符'
        for r in range(1, expected['end'] + 1):
            assert not orange(cells.get(f'A{r}')), 'A 列不应标橙'
            for col in 'BCDEF':
                assert orange(cells.get(f'{col}{r}')) == (r in orangeRows), f'橙色标注缺失或误标：{col}{r}'
        for r, values in enumerate(expected['rows'], 2):
            if values[4] is not None:
                cell = cells[f'E{r}']; fmt = styles[int(cell.get('s', '0'))].get('numFmtId')
                assert formatCodes.get(fmt) == '@', 'KEY 未设置文本格式'
    panes = root.findall('.//m:pane', ns)
    assert any(x.get('state') in ('frozen', 'frozenSplit') and float(x.get('ySplit', '0')) == 1 for x in panes), '未冻结表头'
    related = relations(sheetpath); notes = {}; tables = []
    for kind, target in related.values():
        if kind.endswith('/comments'):
            for note in xml(target).findall('.//m:comment', ns): notes[note.get('ref')] = text(note.find('m:text', ns))
        if kind.endswith('/table'): tables.append(xml(target))
    for note in expected['notes']:
        addr = f'{chr(65+note["col"])}{note["row"]}'
        assert notes.get(addr) == note['text'], f'批注缺失或不符：{expected["name"]}!{addr}'
    if i == 1:
        for r in range(2, len(expected['rows']) + 2):
            addr = f'F{r}'; application = value(cells.get(addr)); note = notes.get(addr, '')
            if blank(application) is None:
                assert '未确认原因：' in note and note.split('未确认原因：', 1)[1].strip(), f'空应用位置缺少原因：{addr}'
            else:
                categories = application.split('、')
                assert categories == [x for x in ['界面', '按钮', '飘字'] if x in categories], f'类别非法、重复或顺序错误：{addr}'
                assert '应用位置依据：' in note, f'类别缺少依据：{addr}'
    if expected['rows']:
        ref = f'{"B" if i == 1 else "A"}1:{chr(64+len(expected["headers"]))}{len(expected["rows"])+1}'
        assert len(tables) == 1 and tables[0].get('ref') == ref, '明细表范围错误'
        af = tables[0].find('m:autoFilter', ns)
        assert af is not None and af.get('ref') == ref, '筛选范围包含了待确认或缺失'
    else: assert not tables, '空明细不应生成虚假数据表'
print(json.dumps({'ok': True, 'sheets': len(p['sheets']), 'checkedCells': checked, 'total': p['total'], 'orangeRows': orangeRows}, ensure_ascii=False))
`;

export async function verifyInventory(input, xlsx, python) {
  if (!python) throw new Error('需 --python 指定 load_workspace_dependencies 返回的 Python 可执行文件');
  const p = layout(input);
  const result = spawnSync(python, ['-X', 'utf8', '-c', CHECK_XLSX, path.resolve(xlsx)], { input: JSON.stringify({ sheets: p.sheets, total: p.normalized.total, marker: PENDING }), encoding: 'utf8', maxBuffer: 4 * 1024 * 1024, windowsHide: true });
  if (result.error) throw result.error;
  if (result.status !== 0) throw new Error(`Excel 校验失败：${result.stderr || result.stdout}`);
  return JSON.parse(result.stdout);
}

export async function selfTest(directory) {
  const pf = (name, file) => ({ name, path: file, purpose: '测试界面', relation: '独立合成样例，非工程扫描', evidence: [`样例引用：${file}`] });
  const a = 'Assets/UIPrefabs/A.prefab', b = 'Assets/UIPrefabs/B.prefab';
  const k = (key, text, prefabs = []) => ({ sourceType: 'code', key, text, prefabs, evidence: ['样例固定语言调用'], languageEvidence: text ? ['样例 Y-语言表：简体中文列'] : [] });
  const l = (position, text, prefabs = [a]) => ({ position, text, prefabs, kind: 'literal', evidence: [`样例位置：${position}`] });
  const c = { table: '示例配置', sheet: '', field: 'Name', usage: '通过 LocName 展示名称，仅登记字段', evidence: ['样例读取链：config.Name → StringManager'] };
  const excluded = { commentedOut: true, exclusionReason: '合成样例明确标记已注释功能' };
  const fixture = { version: 1, feature: '多语言技能验收样例', prefabs: [pf('A', a), pf('B', b), pf('A', a)],
    fixedKeys: [k('00123', '相同中文', [a]), k('00123', '相同中文', [b]), k('OTHER', '相同中文'), k('MISSING', ''), k('未纳入', '旧功能', [a]), { ...k('UNUSED', '不展示'), ...excluded }],
    literals: [l('prefab:A:101:m_Text', '确定'), l('prefab:A:102:m_Text', '确定'), l('prefab:A:101:m_Text', '确定', [b]), l('code:C:10:5', 'Loading...'), { ...l('code:C:11:5', '"剩余" + count + "次"'), kind: 'expression', variables: ['count：剩余次数（样例含义）'] }, l('code:C:12:5', '=SUM(A1:A2)'), l('code:C:13:5', "'原文\n第二行"), { ...l('code:Old:1:1', '旧文本'), ...excluded }],
    configs: [c, { ...c }, { ...c, usage: '另一读取用途' }, { ...c, ...excluded }],
    pending: ['prefabs', 'texts', 'config'].map(sheet => ({ sheet, known: '已发现调用 BuildDynamic(value)', reason: '参数仅由运行时提供，无法静态确定', evidence: ['样例代码位置 Pending.cs:8'] })) };
  fixture.fixedKeys[4] = { ...fixture.fixedKeys[4], ...excluded };
  let count = 0; const check = (name, fn) => { fn(); count++; };
  const n = normalize(fixture);
  check('KEY 合并', () => assert.equal(n.fixedKeys.length, 3));
  check('合并预制体', () => assert.deepEqual(n.fixedKeys[0].prefabs, [a, b]));
  check('前导零', () => assert.equal(n.fixedKeys[0].key, '00123'));
  check('同中文不同 KEY', () => assert.equal(n.fixedKeys[1].text, n.fixedKeys[0].text));
  check('缺中文计数', () => assert.equal(n.fixedKeys[2].text, ''));
  check('同文案不同位置与同位置去重', () => assert.equal(n.literals.length, 6));
  check('英文原文', () => assert.equal(n.literals[2].text, 'Loading...'));
  check('表达式一条', () => assert.equal(n.literals.filter(x => x.kind === 'expression').length, 1));
  check('总数', () => assert.equal(n.total, 9));
  check('动态同用途去重', () => assert.equal(n.configs.length, 2));
  check('待确认保留', () => assert.equal(n.pending.length, 3));
  check('预制体路径去重', () => assert.equal(n.prefabs.length, 2));
  check('北京时间跨日', () => assert.equal(timestamp(new Date('2026-11-17T16:00:00Z')), '20261118_000000'));
  const mutate = fn => { const x = structuredClone(fixture); fn(x); return x; };
  check('同 KEY 中文冲突', () => assert.throws(() => normalize(mutate(x => x.fixedKeys[1].text = '冲突')), /中文冲突/));
  check('同位置文本冲突', () => assert.throws(() => normalize(mutate(x => x.literals[2].text = '冲突')), /位置内容冲突/));
  check('表达式批注必填', () => assert.throws(() => normalize(mutate(x => x.literals[4].variables = [])), /变量说明/));
  check('拒绝数值 KEY', () => assert.throws(() => normalize(mutate(x => x.fixedKeys[0].key = 123)), /字符串/));
  check('拒绝猜造预制体', () => assert.throws(() => normalize(mutate(x => x.fixedKeys[0].prefabs = ['Assets/X.prefab'])), /不在已确认/));
  check('写死文本不补 KEY', () => assert.throws(() => normalize(mutate(x => x.literals[0].key = '00123')), /不得补 KEY/));
  check('动态不展开', () => assert.throws(() => normalize(mutate(x => x.configs[0].keys = ['x'])), /不得携带/));
  check('不无据排除', () => assert.throws(() => normalize(mutate(x => delete x.literals[7].exclusionReason)), /排除依据/));
  const empty = { version: 1, feature: '空结果验收样例', prefabs: [], fixedKeys: [], literals: [], configs: [], pending: [] };
  check('空结果', () => assert.equal(normalize(empty).total, 0));
  check('空结果 A2 保留', () => assert.equal(layout(empty).sheets[1].formalEnd, 2));
  check('未知归属留空', () => assert.equal(layout(fixture).sheets[1].rows[1][2], null));
  check('同名不同路径', () => {
    const same = mutate(x => x.prefabs[1].name = 'A');
    assert.match(layout(same).sheets[1].rows[0][2], /Assets\/UIPrefabs\/B.prefab/);
  });
  check('未知枚举拒绝', () => assert.throws(() => normalize(mutate(x => x.pending[0].sheet = 'newSheet')), /待确认 sheet/));
  const legacy = structuredClone(fixture);
  legacy.feature = '旧数据应用位置兼容样例';
  const applications = (row, categories, reasons = []) => Object.assign(row, {
    applications: categories,
    applicationEvidence: [...new Set(categories)].map(category => `${category}：合成样例最终展示位置，来源 ${row.position ?? row.key}`),
    applicationUnknownReasons: reasons,
  });
  applications(fixture.fixedKeys[0], ['按钮', '界面', '按钮']);
  applications(fixture.fixedKeys[1], ['飘字']);
  applications(fixture.fixedKeys[2], [], ['OTHER 的调用仅传入公共文本接口，无法确认最终组件']);
  applications(fixture.fixedKeys[3], ['界面']);
  fixture.fixedKeys.push(applications(structuredClone(fixture.fixedKeys[0]), [], ['00123 的另一调用缺少最终显示对象']));
  applications(fixture.literals[0], ['按钮']);
  applications(fixture.literals[1], ['界面']);
  applications(fixture.literals[2], ['飘字']);
  applications(fixture.literals[3], [], ['Loading... 的共享调用缺少显示目标']);
  applications(fixture.literals[4], ['界面'], ['表达式还传入另一公共组件，最终显示位置不明']);
  applications(fixture.literals[5], ['按钮']);
  applications(fixture.literals[6], ['飘字']);
  const modern = normalize(fixture), modernLayout = layout(fixture).sheets[1];
  check('三类合并且排序去重', () => assert.deepEqual(modern.fixedKeys[0].applications, ['界面', '按钮', '飘字']));
  check('应用类别不增加计数', () => assert.equal(modern.total, 9));
  check('合并全部分类依据', () => assert.equal(modern.fixedKeys[0].applicationEvidence.length, 3));
  check('部分未知原因保留', () => assert.deepEqual(modern.fixedKeys[0].applicationUnknownReasons, ['00123 的另一调用缺少最终显示对象']));
  check('同位置分类合并', () => assert.deepEqual(modern.literals[0].applications, ['按钮', '飘字']));
  check('同文案不同位置各自分类', () => assert.deepEqual(modern.literals[1].applications, ['界面']));
  check('类别为空仍计数', () => assert.equal(modern.literals[2].applications.length, 0));
  check('固定第六列', () => assert.deepEqual(modernLayout.headers, ['多语言总数（不含动态配置）', '多语言文本', '多语言所在的预制体', '多语言类型', '关联的原有多语言KEY', '应用位置']));
  check('多类单元格', () => assert.equal(modernLayout.rows[0][5], '界面、按钮、飘字'));
  check('未知单元格留空', () => assert.equal(modernLayout.rows[1][5], null));
  check('未知原因位于 F 列批注', () => assert.match(modernLayout.notes.find(x => x.col === 5 && x.row === 3).text, /OTHER.*无法确认/));
  check('部分未知 F 列批注', () => assert.match(modernLayout.notes.find(x => x.col === 5 && x.row === 2).text, /另一调用缺少最终显示对象/));
  check('待确认区域六列', () => assert.equal(modernLayout.pendingRows[0].length, 6));
  check('空结果仍有六列表头', () => assert.equal(layout(empty).sheets[1].headers.length, 6));
  check('旧数据保留原计数', () => assert.equal(normalize(legacy).total, 9));
  check('旧数据类别不猜测', () => assert.equal(layout(legacy).sheets[1].rows[0][5], null));
  check('旧数据说明明确', () => assert.deepEqual(normalize(legacy).fixedKeys[0].applicationUnknownReasons, [LEGACY_APPLICATION_REASON]));
  check('拒绝第四类', () => assert.throws(() => normalize(mutate(x => x.fixedKeys[0].applications = ['TIPS'])), /只允许/));
  check('已知类别必须有依据', () => assert.throws(() => normalize(mutate(x => x.fixedKeys[0].applicationEvidence = [])), /必须有分类依据/));
  check('显式未知必须说明原因', () => assert.throws(() => normalize(mutate(x => x.fixedKeys[2].applicationUnknownReasons = [])), /必须说明未确认原因/));
  check('部分新字段不能误当旧数据', () => assert.throws(() => normalize(mutate(x => delete x.fixedKeys[0].applications)), /必须是数组/));
  check('缺来源类型拒绝猜测', () => assert.throws(() => normalize(mutate(x => delete x.fixedKeys[0].sourceType)), /须回查实际来源/));
  check('非法来源类型拒绝', () => assert.throws(() => normalize(mutate(x => x.fixedKeys[0].sourceType = 'other')), /sourceType/));
  check('拒绝可转为合法名称的数组来源类型', () => assert.throws(() => normalize(mutate(x => x.fixedKeys[0].sourceType = ['code'])), /sourceType/));
  check('不从预制体关联猜来源', () => assert.equal(normalize(fixture).fixedKeys[0].sourceType, 'code'));
  check('单来源重复不标橙', () => assert.deepEqual(layout(fixture).sheets[1].orangeRows, []));
  const prefabKey = applications({ ...k('00123', '相同中文', [a]), sourceType: 'prefab', evidence: ['样例 A.prefab:fileID=123:languageKey'] }, ['按钮']);
  fixture.fixedKeys.push(prefabKey, structuredClone(prefabKey));
  const split = normalize(fixture), splitLayout = layout(fixture).sheets[1];
  check('跨来源拆行且类型内部去重', () => assert.equal(split.fixedKeys.length, 4));
  check('跨来源计两条', () => assert.equal(split.total, 10));
  check('跨来源两行均标橙且同中文异KEY不标橙', () => assert.deepEqual(splitLayout.orangeRows, [2, 5]));
  check('两种类型名称', () => assert.deepEqual([splitLayout.rows[0][3], splitLayout.rows[3][3]], ['代码写死多语言KEY', '预制体写死多语言KEY']));
  check('来源与关联不串行', () => {
    assert.deepEqual(split.fixedKeys[3].evidence, prefabKey.evidence);
    assert.deepEqual(split.fixedKeys[3].prefabs, [a]);
    assert.deepEqual(split.fixedKeys[3].applications, ['按钮']);
    assert.deepEqual(split.fixedKeys[3].applicationUnknownReasons, []);
  });
  check('跨来源中文冲突也拒绝', () => assert.throws(() => normalize(mutate(x => x.fixedKeys.at(-1).text = '冲突')), /中文冲突/));
  check('大小写和前导零不同不跨来源匹配', () => {
    const exact = mutate(x => { x.fixedKeys = [k('00123', ''), { ...k('123', ''), sourceType: 'prefab' }, k('Key', ''), { ...k('key', ''), sourceType: 'prefab' }]; });
    assert.equal(normalize(exact).fixedKeys.length, 4);
    assert.deepEqual(layout(exact).sheets[1].orangeRows, []);
  });
  check('已排除来源不触发标橙', () => assert.deepEqual(layout(mutate(x => x.fixedKeys.filter(k => k.sourceType === 'prefab').forEach(k => Object.assign(k, excluded)))).sheets[1].orangeRows, []));
  check('跨来源缺中文也计数标橙', () => {
    const missing = mutate(x => x.fixedKeys = [k('X', ''), { ...k('X', ''), sourceType: 'prefab' }]);
    assert.equal(normalize(missing).fixedKeys.length, 2);
    assert.deepEqual(layout(missing).sheets[1].orangeRows, [2, 3]);
  });
  await fs.mkdir(directory, { recursive: true });
  await fs.writeFile(path.join(directory, 'fixture.json'), JSON.stringify(fixture, null, 2), 'utf8');
  await fs.writeFile(path.join(directory, 'empty.json'), JSON.stringify(empty, null, 2), 'utf8');
  await fs.writeFile(path.join(directory, 'legacy.json'), JSON.stringify(legacy, null, 2), 'utf8');
  return { ok: true, checks: count, fixture: path.join(directory, 'fixture.json'), empty: path.join(directory, 'empty.json'), legacy: path.join(directory, 'legacy.json') };
}

if (process.argv[1] && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href) {
  try {
    const options = parseArgs(process.argv.slice(2));
    if (options['self-test']) console.log(JSON.stringify(await selfTest(path.resolve(options['self-test'])), null, 2));
    else {
      if (!options.input || !options.xlsx) throw new Error('用法：--input analysis.json --xlsx result.xlsx --python <运行时 Python>；或 --self-test <临时目录>');
      const input = JSON.parse((await fs.readFile(options.input, 'utf8')).replace(/^\uFEFF/, ''));
      console.log(JSON.stringify(await verifyInventory(input, options.xlsx, options.python), null, 2));
    }
  } catch (error) { console.error(error.stack); process.exitCode = 1; }
}
