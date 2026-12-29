import fs from 'node:fs/promises';
import { constants } from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import { createRequire } from 'node:module';
import { pathToFileURL } from 'node:url';

export const SHEETS = ['关联的预制体', '多语言统计', '动态配置来源'];
export const HEADERS = [
  ['预制体名称', '工程相对路径', '所属界面／用途', '与功能的关联'],
  ['多语言总数（不含动态配置）', '多语言文本', '多语言所在的预制体', '多语言类型', '关联的原有多语言KEY', '应用位置'],
  ['数据表名称', '表内页签', '相关字段', '用途／读取说明'],
];
export const PENDING = '待确认项（不计入总数）';
export const APPLICATIONS = ['界面', '按钮', '飘字'];
export const LEGACY_APPLICATION_REASON = '旧数据未记录应用位置，尚未重新分析';
export const SOURCE_TYPES = { prefab: '预制体写死多语言KEY', code: '代码写死多语言KEY' };
export const CROSS_SOURCE_FILL = '#FCE4D6';
function fail(message) { throw new Error(message); }
function str(value, label, empty = false) {
  if (typeof value !== 'string' || (!empty && !value.trim())) fail(`${label} 必须是${empty ? '' : '非空'}字符串`);
  if (value.length > 32767) fail(`${label} 超过 Excel 单元格文本上限；请人工分解来源说明，不得截断`);
  return value;
}
function arr(value, label) { if (!Array.isArray(value)) fail(`${label} 必须是数组`); return value; }
function strings(value, label, required = false) {
  const result = [...new Set(arr(value, label).map(x => str(x, label)))];
  if (required && !result.length) fail(`${label} 不得为空`);
  return result;
}
function rel(value) {
  const p = str(value, '工程相对路径').replaceAll('\\', '/');
  if (/^(?:\/|[A-Za-z]:)/.test(p) || p.split('/').some(x => x === '..' || x === '.' || !x)) fail(`不是安全的工程相对路径：${p}`);
  return p;
}
function enabled(row) {
  if (row.commentedOut !== undefined && typeof row.commentedOut !== 'boolean') fail('commentedOut 必须为布尔值');
  if (row.commentedOut) { str(row.exclusionReason, '已注释功能排除依据'); return false; }
  return true;
}
function mergeList(a, b) { return [...new Set([...a, ...b])]; }
function applicationInfo(row) {
  const fields = ['applications', 'applicationEvidence', 'applicationUnknownReasons'];
  if (fields.every(f => !Object.hasOwn(row, f))) return { applications: [], applicationEvidence: [], applicationUnknownReasons: [LEGACY_APPLICATION_REASON] };
  const applications = strings(row.applications, '应用位置');
  if (applications.some(x => !APPLICATIONS.includes(x))) fail('应用位置只允许界面、按钮、飘字');
  const applicationEvidence = strings(row.applicationEvidence ?? [], '应用位置依据');
  const applicationUnknownReasons = strings(row.applicationUnknownReasons ?? [], '应用位置未确认原因');
  if (applications.length && !applicationEvidence.length) fail('已确认应用位置必须有分类依据');
  if (!applications.length && !applicationUnknownReasons.length) fail('应用位置留空必须说明未确认原因');
  return { applications: APPLICATIONS.filter(x => applications.includes(x)), applicationEvidence, applicationUnknownReasons };
}
function applicationNote(row) {
  return [
    ...(row.applicationEvidence.length ? ['应用位置依据：', ...row.applicationEvidence] : []),
    ...(row.applicationUnknownReasons.length ? ['未确认原因：', ...row.applicationUnknownReasons] : []),
  ].join('\n');
}
function mergeSources(a, b) {
  a.evidence = mergeList(a.evidence, b.evidence);
  if (a.prefabs) a.prefabs = mergeList(a.prefabs, b.prefabs);
  if (a.applications) {
    a.applications = APPLICATIONS.filter(x => a.applications.includes(x) || b.applications.includes(x));
    a.applicationEvidence = mergeList(a.applicationEvidence, b.applicationEvidence);
    a.applicationUnknownReasons = mergeList(a.applicationUnknownReasons, b.applicationUnknownReasons);
  }
}
export function normalize(input) {
  if (input.version !== 1) fail('仅支持数据契约 version: 1');
  const result = { feature: str(input.feature, 'feature'), prefabs: [], fixedKeys: [], literals: [], configs: [], pending: [] };
  const prefabMap = new Map();
  for (const row of arr(input.prefabs, 'prefabs').filter(enabled)) {
    const p = { name: str(row.name, '预制体名称'), path: rel(row.path), purpose: str(row.purpose, '预制体用途'), relation: str(row.relation, '预制体关联'), evidence: strings(row.evidence, '预制体证据', true) };
    const old = prefabMap.get(p.path.toLowerCase());
    if (old) {
      if (old.name !== p.name) fail(`同路径预制体名称冲突：${p.path}`);
      old.purpose = mergeList(old.purpose.split('\n'), p.purpose.split('\n')).join('\n');
      old.relation = mergeList(old.relation.split('\n'), p.relation.split('\n')).join('\n');
      mergeSources(old, p);
    } else { prefabMap.set(p.path.toLowerCase(), p); result.prefabs.push(p); }
  }
  function refs(row) {
    return [...new Set(arr(row.prefabs, '文本关联预制体').map(x => {
      const found = prefabMap.get(rel(x).toLowerCase());
      if (!found) fail(`文本关联预制体不在已确认清单内：${x}`);
      return found.path;
    }))];
  }
  const keys = new Map(), keyTexts = new Map();
  for (const row of arr(input.fixedKeys, 'fixedKeys').filter(enabled)) {
    if (typeof row.sourceType !== 'string' || !Object.hasOwn(SOURCE_TYPES, row.sourceType)) fail('固定 KEY 的 sourceType 必须为 prefab 或 code；旧数据须回查实际来源后补齐，不得根据关联预制体猜测');
    const k = { sourceType: row.sourceType, key: str(row.key, '固定 KEY'), text: str(row.text ?? '', '简体中文', true), prefabs: refs(row), evidence: strings(row.evidence, 'KEY 使用来源', true), languageEvidence: strings(row.languageEvidence ?? [], '语言表证据'), ...applicationInfo(row) };
    if (k.text && !k.languageEvidence.length) fail(`KEY ${k.key} 有中文但无语言表证据`);
    if (k.text) {
      if (keyTexts.has(k.key) && keyTexts.get(k.key) !== k.text) fail(`同 KEY 的简体中文冲突：${k.key}`);
      keyTexts.set(k.key, k.text);
    }
    const id = JSON.stringify([k.sourceType, k.key]);
    const old = keys.get(id);
    if (old) {
      if (old.text && k.text && old.text !== k.text) fail(`同 KEY 的简体中文冲突：${k.key}`);
      old.text ||= k.text;
      mergeSources(old, k); old.languageEvidence = mergeList(old.languageEvidence, k.languageEvidence);
    } else { keys.set(id, k); result.fixedKeys.push(k); }
  }
  const positions = new Map();
  for (const row of arr(input.literals, 'literals').filter(enabled)) {
    if (!['literal', 'expression'].includes(row.kind)) fail('写死文本 kind 必须为 literal 或 expression');
    if (row.key != null && row.key !== '') fail('写死文本不得补 KEY');
    const t = { position: str(row.position, '使用位置标识'), kind: row.kind, text: str(row.text, '写死文本'), prefabs: refs(row), evidence: strings(row.evidence, '文本来源', true), variables: strings(row.variables ?? [], '变量说明'), ...applicationInfo(row) };
    if (t.kind === 'expression' && !t.variables.length) fail(`拼接表达式缺少变量说明：${t.position}`);
    const old = positions.get(t.position);
    if (old) {
      if (old.text !== t.text || old.kind !== t.kind) fail(`同一使用位置内容冲突：${t.position}`);
      mergeSources(old, t); old.variables = mergeList(old.variables, t.variables);
    } else { positions.set(t.position, t); result.literals.push(t); }
  }
  const configs = new Map();
  for (const row of arr(input.configs, 'configs').filter(enabled)) {
    if (['key', 'keys', 'text', 'texts'].some(k => row[k] !== undefined)) fail('动态配置来源不得携带展开的 KEY 或文本');
    const c = { table: str(row.table, '数据表名称'), sheet: str(row.sheet ?? '', '表内页签', true), field: str(row.field, '语言字段'), usage: str(row.usage, '读取用途'), evidence: strings(row.evidence, '配置来源', true) };
    const id = JSON.stringify([c.table, c.sheet, c.field, c.usage]);
    if (configs.has(id)) mergeSources(configs.get(id), c);
    else { configs.set(id, c); result.configs.push(c); }
  }
  const pendingIds = new Set();
  for (const row of arr(input.pending, 'pending').filter(enabled)) {
    if (!['prefabs', 'texts', 'config'].includes(row.sheet)) fail('待确认 sheet 必须为 prefabs、texts 或 config');
    const p = { sheet: row.sheet, known: str(row.known, '已知来源／内容'), reason: str(row.reason, '未确认原因'), evidence: strings(row.evidence, '待确认来源', true) };
    const id = JSON.stringify(p);
    if (!pendingIds.has(id)) { pendingIds.add(id); result.pending.push(p); }
  }
  result.total = result.fixedKeys.length + result.literals.length;
  return result;
}
export function layout(input) {
  const n = normalize(input);
  const keySources = new Map();
  for (const k of n.fixedKeys) {
    if (!keySources.has(k.key)) keySources.set(k.key, new Set());
    keySources.get(k.key).add(k.sourceType);
  }
  const names = new Map();
  for (const p of n.prefabs) names.set(p.name, (names.get(p.name) ?? 0) + 1);
  const label = new Map(n.prefabs.map(p => [p.path, names.get(p.name) > 1 ? `${p.name}（${p.path}）` : p.name]));
  const annotations = r => ['来源：', ...r.evidence].join('\n');
  const entries = [
    n.prefabs.map(p => ({ values: [p.name, p.path, p.purpose, p.relation], noteCol: 3, note: annotations(p) })),
    [
      ...n.fixedKeys.map(k => {
        const languageNote = k.languageEvidence.length
          ? ['语言表依据：', ...k.languageEvidence]
          : ['未找到对应简体中文，保留 KEY 并正常计数。'];
        return {
          crossSource: keySources.get(k.key).size === 2,
          values: [null, k.text || null, k.prefabs.map(p => label.get(p)).join('\n') || null, SOURCE_TYPES[k.sourceType], k.key, k.applications.join('、') || null],
          applicationNote: applicationNote(k),
          noteCol: 1,
          note: [annotations(k), ...languageNote].join('\n'),
        };
      }),
      ...n.literals.map(t => ({ values: [null, t.text, t.prefabs.map(p => label.get(p)).join('\n') || null, '写死文本', null, t.applications.join('、') || null], applicationNote: applicationNote(t), noteCol: 1, note: [annotations(t), `使用位置：${t.position}`, ...(t.kind === 'expression' ? ['变量说明：', ...t.variables] : [])].join('\n') })),
    ],
    n.configs.map(c => ({ values: [c.table, c.sheet || null, c.field, c.usage], noteCol: 3, note: annotations(c) })),
  ];
  const plans = entries.map((rows, i) => {
    const pending = n.pending.filter(p => p.sheet === ['prefabs', 'texts', 'config'][i]);
    const formalEnd = Math.max(i === 1 ? 2 : 1, rows.length + 1);
    const markerRow = pending.length ? formalEnd + 2 : null;
    const pendingRows = pending.map(p => ({ values: i === 1 ? [null, p.known, null, null, null, null] : [p.known, null, null, p.reason], noteCol: i === 1 ? 1 : 3, note: `${annotations(p)}\n未确认原因：${p.reason}` }));
    const notes = [...rows.map((r, j) => ({ row: j + 2, col: r.noteCol, text: r.note })), ...pendingRows.map((r, j) => ({ row: markerRow + 1 + j, col: r.noteCol, text: r.note }))];
    if (i === 1) notes.push(...rows.map((r, j) => ({ row: j + 2, col: 5, text: r.applicationNote })));
    if (i === 1) notes.push({ row: 2, col: 0, text: `功能：${n.feature}\n总数＝预制体来源的唯一 KEY 数＋代码来源的唯一 KEY 数＋写死文本使用位置数。\n同 KEY 跨来源分两行、计 2 条；两行 B:F 浅橙色表示跨来源相同 KEY。\n静态工程统计，未进行运行时验证；动态配置未展开，待确认项不计数。` });
    notes.forEach(note => str(note.text, '单元格批注'));
    return { name: SHEETS[i], headers: HEADERS[i], rows: rows.map(r => r.values), orangeRows: rows.flatMap((r, j) => r.crossSource ? [j + 2] : []), formalEnd, markerRow, pendingRows: pendingRows.map(r => r.values), notes, end: markerRow ? markerRow + pendingRows.length : formalEnd };
  });
  return { normalized: n, sheets: plans };
}
export function timestamp(date = new Date()) {
  return new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23' }).format(date).replaceAll('-', '').replace(' ', '_').replaceAll(':', '');
}
function fileStem(name) {
  const s = name.replace(/[<>:"/\\|?*\x00-\x1f]/g, '_').replace(/[. ]+$/g, '');
  if (!s) fail('功能名称不能形成有效文件名');
  return s;
}
export function parseArgs(args) {
  const options = {};
  for (let i = 0; i < args.length; i += 2) {
    if (!args[i].startsWith('--') || args[i + 1] === undefined || args[i + 1].startsWith('--')) fail('参数格式：--参数 值');
    options[args[i].slice(2)] = args[i + 1];
  }
  return options;
}
export async function loadArtifact(modulesDir) {
  if (!modulesDir) fail('需通过 --modules-dir 提供 load_workspace_dependencies 返回的 Node.js packages 路径');
  const require = createRequire(path.join(path.dirname(path.resolve(modulesDir)), '__inventory_loader__.cjs'));
  return import(pathToFileURL(require.resolve('@oai/artifact-tool')).href);
}
const literal = value => typeof value === 'string' && value.startsWith('=') ? "'" + value : value;
export async function exportInventory(input, options = {}) {
  const plan = layout(input);
  const { Workbook, SpreadsheetFile } = await loadArtifact(options['modules-dir']);
  const wb = Workbook.create();
  const widths = [[28, 66, 38, 64], [30, 60, 42, 32, 34, 26], [34, 26, 34, 74]];
  for (let i = 0; i < plan.sheets.length; i++) {
    const p = plan.sheets[i]; const s = wb.worksheets.add(p.name);
    const last = String.fromCharCode(64 + p.headers.length);
    s.showGridLines = false;
    s.freezePanes.freezeRows(1);
    const all = s.getRange(`A1:${last}${p.end}`);
    all.setNumberFormat('@');
    all.format.font = { name: 'Microsoft YaHei', size: 11, color: '#182638' };
    all.format.wrapText = true;
    all.format.verticalAlignment = 'center';
    all.format.horizontalAlignment = 'left';
    s.getRange(`A1:${last}1`).values = [p.headers];
    if (p.rows.length) {
      s.getRange(`A2:${last}${p.rows.length + 1}`).values = p.rows.map(row => row.map(literal));
      const table = s.tables.add(`${i === 1 ? 'B' : 'A'}1:${last}${p.rows.length + 1}`, true, `Inventory${i + 1}`);
      table.showFilterButton = true;
      table.style = 'TableStyleMedium2';
    }
    for (const row of p.orangeRows) s.getRange(`B${row}:F${row}`).format.fill = CROSS_SOURCE_FILL;
    if (p.markerRow) {
      const marker = s.getRange(`A${p.markerRow}:${last}${p.markerRow}`);
      marker.format.fill = '#FFF0CF'; marker.format.font.bold = true;
      s.getRange(`${i === 1 ? 'B' : 'A'}${p.markerRow}`).values = [[PENDING]];
      s.getRange(`A${p.markerRow + 1}:${last}${p.end}`).values = p.pendingRows.map(r => r.map(literal));
    }
    for (const note of p.notes) wb.notes.add({ id: `${s.name}:${note.row}:${note.col}`, target: { cell: { sheetName: s.name, sheetId: s.sheetId, address: `${String.fromCharCode(65 + note.col)}${note.row}` } }, authorId: '', createdAt: '', body: { plainText: note.text } });
    for (let c = 0; c < widths[i].length; c++) s.getRangeByIndexes(0, c, p.end, 1).format.columnWidth = widths[i][c];
    // Set enough height for CJK / explicit line breaks; never cut source text to fit.
    const displayRows = [p.headers, ...p.rows];
    if (i === 1 && !p.rows.length) displayRows.push([0, null, null, null, null, null]);
    if (p.markerRow) {
      while (displayRows.length < p.markerRow - 1) displayRows.push([]);
      displayRows.push(i === 1 ? ['', PENDING] : [PENDING]); displayRows.push(...p.pendingRows);
    }
    displayRows.forEach((row, r) => {
      const lines = Math.max(1, ...row.map((v, c) => String(v ?? '').split('\n').reduce((sum, line) => sum + Math.max(1, Math.ceil([...line].reduce((n, ch) => n + (ch.charCodeAt(0) > 255 ? 2 : 1), 0) / Math.max(8, widths[i][c] - 3))), 0)));
      const height = Math.max(r === 0 ? 44 : 30, 19 * lines + 10);
      if (height > 409) fail(`内容太长，Excel 单行无法完整展示：${p.name} 第 ${r + 1} 行；请人工核查布局，不得截断`);
      s.getRange(`A${r + 1}:${last}${r + 1}`).format.rowHeight = height;
    });
    const header = s.getRange(`A1:${last}1`);
    header.format.fill = '#284966'; header.format.font = { name: 'Microsoft YaHei', size: 11, bold: true, color: '#FFFFFF' };
    header.format.horizontalAlignment = 'center';
    // Table creation may infer numeric formats; enforce text after table setup.
    all.setNumberFormat('@');
    if (i === 1) {
      s.getRange('A2').setNumberFormat('0');
      if (p.rows.length) s.getRange('A2').formulas = [[`=COUNTA(D2:D${p.rows.length + 1})`]];
      else s.getRange('A2').values = [[0]];
      s.getRange('A2').format.font.bold = true;
    }
  }
  wb.recalculate();
  const actual = wb.worksheets.getItem(SHEETS[1]).getRange('A2').values[0][0];
  if (actual !== plan.normalized.total) fail(`导出前计数不符：${actual} / ${plan.normalized.total}`);
  const outputDir = path.resolve(options['output-dir'] ?? 'D:/策划自建库/多语言');
  const workDir = options['preview-dir'] ? path.resolve(options['preview-dir']) : await fs.mkdtemp(path.join(os.tmpdir(), 'unity-localization-'));
  await fs.mkdir(workDir, { recursive: true });
  for (let i = 0; i < plan.sheets.length; i++) {
    const p = plan.sheets[i]; const last = String.fromCharCode(64 + p.headers.length);
    const preview = await wb.render({ sheetName: p.name, range: `A1:${last}${Math.min(p.end, 12)}`, scale: 1, format: 'png' });
    await fs.writeFile(path.join(workDir, `sheet-${i + 1}.png`), new Uint8Array(await preview.arrayBuffer()));
    if (p.markerRow && p.end > 12) {
      const pendingPreview = await wb.render({ sheetName: p.name, range: `A${p.markerRow}:${last}${Math.min(p.end, p.markerRow + 5)}`, scale: 1, format: 'png' });
      await fs.writeFile(path.join(workDir, `sheet-${i + 1}-pending.png`), new Uint8Array(await pendingPreview.arrayBuffer()));
    }
  }
  const temporary = path.join(workDir, 'inventory-staging.xlsx');
  const xlsx = await SpreadsheetFile.exportXlsx(wb); await xlsx.save(temporary);
  await fs.mkdir(outputDir, { recursive: true });
  for (let retry = 0; retry < 10; retry++) {
    const target = path.join(outputDir, `${fileStem(plan.normalized.feature)}_${timestamp()}.xlsx`);
    try { await fs.copyFile(temporary, target, constants.COPYFILE_EXCL); await fs.unlink(temporary); return { output: target, total: plan.normalized.total, pending: plan.normalized.pending.length, previews: workDir }; }
    catch (error) { if (error.code !== 'EEXIST') throw error; await new Promise(resolve => setTimeout(resolve, 1050)); }
  }
  fail('连续文件名冲突，未覆盖现有文件');
}
if (process.argv[1] && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href) {
  try {
    const options = parseArgs(process.argv.slice(2));
    if (!options.input) fail('用法：node export_inventory.mjs --input analysis.json --modules-dir <运行库目录> [--output-dir <目录>] [--preview-dir <临时目录>]');
    const input = JSON.parse((await fs.readFile(options.input, 'utf8')).replace(/^\uFEFF/, ''));
    console.log(JSON.stringify(await exportInventory(input, options), null, 2));
  } catch (error) { console.error(error.stack); process.exitCode = 1; }
}
