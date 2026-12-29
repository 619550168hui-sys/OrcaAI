#!/usr/bin/env node
// Deterministic Excel layout; business analysis is authored before this script runs.
import fs from 'node:fs/promises';
import { constants } from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { spawnSync } from 'node:child_process';
import { randomUUID } from 'node:crypto';

const scriptDir = path.dirname(fileURLToPath(import.meta.url));
const allowed = new Set(['input', 'output', 'python', 'modules', 'previews']);
const options = {};
for (let i = 2; i < process.argv.length; i += 2) {
  const key = process.argv[i].replace(/^--/, '');
  if (!allowed.has(key) || !process.argv[i + 1] || options[key]) throw new Error(`无效参数：${process.argv[i]}`);
  options[key] = path.resolve(process.argv[i + 1]);
}
for (const key of allowed) if (!options[key]) throw new Error(`缺少 --${key}`);
if (path.extname(options.output).toLowerCase() !== '.xlsx') throw new Error('--output 必须是 .xlsx 文件');

function validate(extra = []) {
  const result = spawnSync(options.python, ['-X', 'utf8', path.join(scriptDir, 'validate_cases.py'), options.input, ...extra], { encoding: 'utf8', maxBuffer: 64 * 1024 * 1024, windowsHide: true });
  if (result.error) throw result.error;
  if (result.status !== 0) throw new Error(result.stderr.trim() || `校验器退出：${result.status}`);
  return JSON.parse(result.stdout);
}

async function resolvedFuture(location) {
  try { return await fs.realpath(location); }
  catch (error) {
    if (error.code !== 'ENOENT') throw error;
    return path.join(await resolvedFuture(path.dirname(location)), path.basename(location));
  }
}

const prepared = validate(['--prepare']);
const projectRoot = await fs.realpath(prepared.meta.project_root);
for (const target of [options.output, options.previews]) {
  const relative = path.relative(projectRoot, await resolvedFuture(target));
  if (!relative || (!relative.startsWith(`..${path.sep}`) && relative !== '..' && !path.isAbsolute(relative))) {
    throw new Error('产物与预览必须位于分析项目之外');
  }
}
// Resolve only the dependency root provided by load_workspace_dependencies.
const runtimeRequire = createRequire(path.join(path.dirname(options.modules), 'codex-skill-runtime.cjs'));
const { Workbook, SpreadsheetFile } = await import(pathToFileURL(runtimeRequire.resolve('@oai/artifact-tool')).href);
const workbook = Workbook.create();
const rulesSheet = workbook.worksheets.add('功能规则与预制体');
const casesSheet = workbook.worksheets.add('测试用例');
const font = 'Microsoft YaHei';
const ruleWidths = [105, 120, 260, 350, 210, 220, 350, 155, 240, 280, 220];
const caseWidths = [105, 120, 125, 270, 115, 280, 355, 410, 170, 210];
const letter = index => String.fromCharCode(65 + index);
const literal = value => typeof value === 'string' && value.startsWith('=') ? `'${value}` : value;
const units = value => [...String(value ?? '')].reduce((sum, c) => sum + (c.codePointAt(0) > 255 ? 2 : 1), 0);

function heightFor(row, widths) {
  const lineCount = Math.max(...row.map((value, i) => {
    const capacity = Math.max(1, Math.floor((widths[i] - 18) / 7.8));
    return String(value ?? '').split('\n').reduce((sum, line) => sum + Math.max(1, Math.ceil(units(line) / capacity)), 0);
  }));
  const pixels = Math.max(38, lineCount * 22 + 16);
  if (pixels > 540) throw new Error('内容超过单行可读高度，请拆分规则/用例或精简重复文字，不能截断内容');
  return pixels;
}

function styleSheet(sheet, widths, endRow) {
  sheet.showGridLines = false;
  const area = sheet.getRange(`A1:${letter(widths.length - 1)}${endRow}`);
  area.format.font = { name: font, size: 11, color: '#243247' };
  area.format.wrapText = true;
  area.format.verticalAlignment = 'top';
  area.setNumberFormat('@');
  widths.forEach((width, i) => { sheet.getRange(`${letter(i)}1:${letter(i)}${endRow}`).format.columnWidthPx = width; });
}

function writeRows(sheet, start, rows, widths) {
  if (!rows.length) return;
  sheet.getRange(`A${start}:${letter(widths.length - 1)}${start + rows.length - 1}`).values = rows.map(row => row.map(literal));
  rows.forEach((row, i) => { sheet.getRange(`A${start + i}:${letter(widths.length - 1)}${start + i}`).format.rowHeightPx = heightFor(row, widths); });
}

function addTable(sheet, start, headers, rows, widths, name) {
  const values = [headers, ...rows];
  if (rows.length === 0) values.push(Array(headers.length).fill(null));
  writeRows(sheet, start, values, widths);
  const end = start + values.length - 1;
  const table = sheet.tables.add(`A${start}:${letter(headers.length - 1)}${end}`, true, name);
  table.style = 'TableStyleMedium2';
  table.showFilterButton = true;
  const header = sheet.getRange(`A${start}:${letter(headers.length - 1)}${start}`);
  header.format.fill = '#304D70';
  header.format.font = { name: font, size: 11, bold: true, color: '#FFFFFF' };
  header.format.horizontalAlignment = 'center';
  header.format.verticalAlignment = 'center';
  return end;
}

const ruleHeaderRow = 7;
const ruleEnd = ruleHeaderRow + prepared.rule_rows.length;
const assetHeaderRow = ruleEnd + 4;
const assetEnd = assetHeaderRow + Math.max(1, prepared.asset_rows.length);
styleSheet(rulesSheet, ruleWidths, assetEnd);
styleSheet(casesSheet, caseWidths, Math.max(2, prepared.case_rows.length + 1));
rulesSheet.getRange('A2').values = [['分析概况']];
rulesSheet.getRange('A2').format.font = { name: font, size: 15, bold: true };
rulesSheet.getRange('A2:K2').format.rowHeightPx = 36;
const metadata = [
  ['功能名称', '', prepared.meta.feature, '', '分析日期', prepared.meta.date, '', '项目位置', prepared.meta.project_root, '', ''],
  ['分析入口', '', prepared.meta.entry_prefabs.join('\n'), '', '分析范围', prepared.meta.scope, '', '范围限制', prepared.meta.limitations.join('\n') || '本次未记录额外范围限制；结论为静态分析，未执行游戏测试。', '', ''],
];
writeRows(rulesSheet, 3, metadata, ruleWidths);
rulesSheet.getRange('A6').values = [['功能规则']];
rulesSheet.getRange('A6').format.font = { bold: true };
addTable(rulesSheet, ruleHeaderRow, prepared.rule_headers, prepared.rule_rows, ruleWidths, 'FunctionRules');
rulesSheet.getRange(`A${assetHeaderRow - 1}`).values = [['关联资源']];
rulesSheet.getRange(`A${assetHeaderRow - 1}`).format.font = { bold: true };
addTable(rulesSheet, assetHeaderRow, prepared.asset_headers, prepared.asset_rows, ruleWidths.slice(0, 10), 'RelatedAssets');
rulesSheet.freezePanes.freezeRows(ruleHeaderRow);
addTable(casesSheet, 1, prepared.case_headers, prepared.case_rows, caseWidths, 'TestCases');
casesSheet.freezePanes.freezeRows(1);
// Empty reviewer fields remain null, with no formulas or placeholder statuses.
if (prepared.case_rows.length) casesSheet.getRange(`I2:J${prepared.case_rows.length + 1}`).clear({ applyTo: 'contents' });

rulesSheet.getRange(`H${ruleHeaderRow + 1}:H${ruleEnd}`).conditionalFormats.add('containsText', { text: '推测', format: { fill: '#FFF2CE', font: { color: '#7A5200' } } });
rulesSheet.getRange(`H${ruleHeaderRow + 1}:H${ruleEnd}`).conditionalFormats.add('containsText', { text: '待确认', format: { fill: '#FDE8E7', font: { color: '#A12828' } } });
workbook.recalculate();
await fs.mkdir(options.previews, { recursive: true });
const inspection = await workbook.inspect({ kind: 'table', range: '测试用例!A1:J4', include: 'values,formulas', tableMaxRows: 4, tableMaxCols: 10, maxChars: 4000 });
await fs.writeFile(path.join(options.previews, 'inspection.ndjson'), inspection.ndjson, 'utf8');

const previewRequests = [
  { sheetName: rulesSheet.name, range: 'A2:D4', label: 'analysis-entry' },
  { sheetName: rulesSheet.name, range: 'E2:K4', label: 'analysis-scope' },
];
function previewTable(sheet, header, rows, segments, label, statusColumn) {
  const chunks = [[header, header + Math.min(rows.length, 3)]];
  if (rows.length > 3) chunks.push([header + Math.max(4, rows.length - 1), header + rows.length]);
  if (rows.length) {
    const longest = rows.reduce((best, row, i) => row.reduce((s, v) => s + units(v), 0) > rows[best].reduce((s, v) => s + units(v), 0) ? i : best, 0);
    const targets = new Set([header + longest + 1]);
    if (statusColumn !== undefined) {
      const seen = new Set();
      rows.forEach((row, i) => {
        const states = statusColumn === 7 && sheet === casesSheet ? String(row[7]).match(/推测·[高中低]|待确认/g) || ['已确认'] : [row[statusColumn]];
        for (const state of states) if (!seen.has(state)) { seen.add(state); targets.add(header + i + 1); }
      });
    }
    for (const target of targets) if (!chunks.some(([a, b]) => target >= a && target <= b)) chunks.push([target, target]);
  }
  for (const [start, end] of chunks) for (const [left, right] of segments) previewRequests.push({ sheetName: sheet.name, range: `${left}${start}:${right}${end}`, label: `${label}-${start}-${end}-${left}-${right}` });
}
previewTable(rulesSheet, ruleHeaderRow, prepared.rule_rows, [['A', 'F'], ['G', 'K']], 'rules', 7);
previewTable(rulesSheet, assetHeaderRow, prepared.asset_rows, [['A', 'F'], ['G', 'J']], 'assets', 1);
previewTable(casesSheet, 1, prepared.case_rows, [['A', 'F'], ['G', 'J']], 'cases', 7);
const previews = [];
for (const request of previewRequests) {
  const image = await workbook.render({ sheetName: request.sheetName, range: request.range, scale: 1.3, format: 'png' });
  const output = path.join(options.previews, `${request.label}.png`);
  await fs.writeFile(output, new Uint8Array(await image.arrayBuffer()));
  previews.push({ ...request, path: output });
}
await fs.writeFile(path.join(options.previews, 'preview-manifest.json'), JSON.stringify(previews, null, 2), 'utf8');
const temporaryXlsx = path.join(options.previews, `.export-${randomUUID()}.xlsx`);
await (await SpreadsheetFile.exportXlsx(workbook)).save(temporaryXlsx);
validate(['--xlsx', temporaryXlsx]);
await fs.mkdir(path.dirname(options.output), { recursive: true });
let output = options.output;
for (let version = 1; ; version++) {
  output = version === 1 ? options.output : options.output.replace(/\.xlsx$/i, `_v${version}.xlsx`);
  try { await fs.copyFile(temporaryXlsx, output, constants.COPYFILE_EXCL); break; }
  catch (error) { if (error.code !== 'EEXIST') throw error; }
}
await fs.unlink(temporaryXlsx);
console.log(JSON.stringify({ output, stats: prepared.stats, preview_manifest: path.join(options.previews, 'preview-manifest.json') }, null, 2));
