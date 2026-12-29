import fs from 'node:fs/promises';
import { constants } from 'node:fs';
import { createHash, randomUUID } from 'node:crypto';
import { createRequire } from 'node:module';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

const [source, baselinePath, resultsPath, output, modules, gmLogPath] = process.argv.slice(2);
if (!modules || !source || !baselinePath || !resultsPath || !output) {
  throw new Error('Expected source XLSX, baseline JSON, results JSON, output XLSX, node_modules and optional GM log JSON.');
}
const readJson = async file => JSON.parse((await fs.readFile(file, 'utf8')).replace(/^\uFEFF/, ''));
const sourceBytes = await fs.readFile(source);
const baseline = await readJson(baselinePath);
const results = await readJson(resultsPath);
if (createHash('sha256').update(sourceBytes).digest('hex') !== baseline.sha256) {
  throw new Error('The source workbook does not match the baseline hash.');
}
if (!baseline.cases?.length || !Array.isArray(results) || results.length !== baseline.cases.length) {
  throw new Error('Results must cover each case in the baseline.');
}
const statuses = new Set(['通过', '失败', '阻塞', '未验证', '待确认']);
const usedIds = new Set();
let previousRow = 1;
for (const [index, entry] of baseline.cases.entries()) {
  const result = results[index];
  if (!Number.isInteger(entry.row) || entry.row <= previousRow || entry.row > 1048576 ||
      usedIds.has(entry.id) || result?.id !== entry.id || !statuses.has(result.status) ||
      typeof result.notes !== 'string' || !result.notes.trim() || result.notes.length > 32767 ||
      result.notes.startsWith('=')) {
    throw new Error('Invalid baseline row or result at index ' + index);
  }
  usedIds.add(entry.id);
  previousRow = entry.row;
}

const gmLog = gmLogPath ? await readJson(gmLogPath) : [];
const gmFields = ['time', 'caseId', 'purpose', 'command', 'scope', 'verification'];
if (!Array.isArray(gmLog) || gmLog.length > 1048575) {
  throw new Error('GM log must be an array that fits on one worksheet.');
}
const gmRows = gmLog.map((entry, index) => {
  const values = gmFields.map(field => entry?.[field]);
  if (values.some((value, field) =>
    typeof value !== 'string' || value.length > 32767 || value.trimStart().startsWith('=') ||
    (field !== 1 && !value.trim())) || (entry.caseId && !usedIds.has(entry.caseId))) {
    throw new Error('Invalid GM log entry at index ' + index);
  }
  return values;
});

const requireRuntime = createRequire(path.join(path.resolve(modules), '__re_qa__.cjs'));
const { FileBlob, SpreadsheetFile } = await import(
  pathToFileURL(requireRuntime.resolve('@oai/artifact-tool')).href
);
const workbook = await SpreadsheetFile.importXlsx(new FileBlob(sourceBytes));
const sheet = workbook.worksheets.getItem(baseline.sheet);
for (const [index, entry] of baseline.cases.entries()) {
  const row = entry.row;
  if (sheet.getRange('A' + row).values[0][0] !== entry.id ||
      sheet.getRange('D' + row).values[0][0] !== entry.title) {
    throw new Error('Workbook case does not match baseline at row ' + row);
  }
  const { status, notes } = results[index];
  const cells = sheet.getRange('I' + row + ':J' + row);
  cells.values = [[status, notes]];
  cells.format.wrapText = true;
  cells.format.verticalAlignment = 'top';
}
const gmSheetName = 'GM 执行日志';
const gmHeaders = ['执行时间', '关联用例', '用途', '实际指令与参数', '作用范围', '准备后核对'];
if (gmRows.length) {
  const gmSheet = workbook.worksheets.add(gmSheetName);
  const endRow = gmRows.length + 1;
  const logRange = gmSheet.getRange('A1:F' + endRow);
  logRange.values = [gmHeaders, ...gmRows];
  logRange.format.wrapText = true;
  logRange.format.verticalAlignment = 'top';
  [170, 100, 260, 290, 250, 300].forEach((width, index) => {
    const column = 'ABCDEF'[index];
    gmSheet.getRange(column + '1:' + column + endRow).format.columnWidthPx = width;
  });
  const header = gmSheet.getRange('A1:F1');
  header.format.fill = '#304D70';
  header.format.font.bold = true;
  header.format.font.color = '#FFFFFF';
}

const temporary = path.join(path.dirname(path.resolve(output)), '.re-qa-' + randomUUID() + '.xlsx');
try {
  await (await SpreadsheetFile.exportXlsx(workbook)).save(temporary);
  const saved = await SpreadsheetFile.importXlsx(await FileBlob.load(temporary));
  const savedSheet = saved.worksheets.getItem(baseline.sheet);
  for (const [index, entry] of baseline.cases.entries()) {
    const [status, notes] = savedSheet.getRange('I' + entry.row + ':J' + entry.row).values[0];
    if (status !== results[index].status || notes !== results[index].notes) {
      throw new Error('Saved values do not match for ' + entry.id);
    }
  }
  if (gmRows.length) {
    const savedGm = saved.worksheets.getItem(gmSheetName).getRange('A1:F' + (gmRows.length + 1)).values;
    for (const [index, row] of [gmHeaders, ...gmRows].entries()) {
      if (row.some((value, column) => (savedGm[index]?.[column] ?? '') !== value)) {
        throw new Error('Saved GM log values do not match at row ' + (index + 1));
      }
    }
  }
  await fs.copyFile(temporary, output, constants.COPYFILE_EXCL);
} finally {
  await fs.rm(temporary, { force: true });
  await fs.rm(temporary + '.inspect.ndjson', { force: true });
}
