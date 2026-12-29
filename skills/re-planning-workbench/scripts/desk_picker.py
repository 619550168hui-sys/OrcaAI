"""Open one Windows path picker on the local desktop, without changing settings."""
import os
from pathlib import Path
import subprocess
import threading
import desk_paths as paths

_busy = threading.Lock()
_DIALOG = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
[System.Windows.Forms.Application]::EnableVisualStyles()
$owner = New-Object System.Windows.Forms.Form
$owner.TopMost = $true
$owner.ShowInTaskbar = $false
$owner.Opacity = 0
$owner.StartPosition = 'CenterScreen'
$file = $env:DESK_PICK_MODE -eq 'file'
if ($file) {
    $dlg = New-Object System.Windows.Forms.OpenFileDialog
    $dlg.Title = '选择同一版本的资料文件'
    $dlg.Filter = $env:DESK_PICK_FILTER
    $dlg.CheckFileExists = $true
    $dlg.InitialDirectory = $env:DESK_PICK_START
    $dlg.RestoreDirectory = $true
} else {
    $dlg = New-Object System.Windows.Forms.FolderBrowserDialog
    $dlg.Description = if ($env:DESK_PICK_MODE -eq 'source') {'选择资料文件夹'} else {'选择交付文件夹'}
    $dlg.ShowNewFolderButton = $true
    $dlg.SelectedPath = $env:DESK_PICK_START
}
try {
    $owner.Show()
    $owner.Activate()
    if ($dlg.ShowDialog($owner) -eq [System.Windows.Forms.DialogResult]::OK) {
        $path = if ($file) {$dlg.FileName} else {$dlg.SelectedPath}
        [Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
        [Console]::Write($path)
    }
} finally {
    $dlg.Dispose()
    $owner.Dispose()
}
"""


def native(kind, start, extension):
    exe = Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe'
    filters = {'.md':'Markdown (*.md)|*.md', '.xlsx':'Excel (*.xlsx)|*.xlsx'}
    env = dict(os.environ, DESK_PICK_START=str(start), DESK_PICK_MODE=kind,
               DESK_PICK_FILTER=filters.get(extension,'Markdown / Excel|*.md;*.xlsx'))
    try:
        result = subprocess.run([str(exe),'-NoProfile','-NonInteractive','-STA','-WindowStyle','Hidden',
                                 '-Command',_DIALOG], env=env, capture_output=True, timeout=300,
                                creationflags=subprocess.CREATE_NO_WINDOW, check=True)
    except subprocess.TimeoutExpired:
        raise ValueError('选择窗口已超时，请重新浏览') from None
    except (OSError,subprocess.CalledProcessError):
        raise ValueError('无法打开 Windows 选择窗口，请重试或手动填写路径') from None
    return result.stdout.decode('utf-8-sig').strip()


def browse(data,cfg):
    kind = data.get('kind')
    value = data.get('value','')
    paths.need(os.name=='nt','本机浏览需要 Windows 桌面环境')
    paths.need(kind in ('file','source','output') and isinstance(value,str) and len(value)<=550,'请选择路径类型')
    paths.need(_busy.acquire(blocking=False),'已有选择窗口打开，请先完成选择或取消')
    try:
        start = paths.root(cfg)
        try:
            p = paths.local_path(value)
            if kind=='file':p=p.parent
            start = next((x for x in (p,*p.parents) if x.is_dir()),start)
        except (ValueError,OSError):
            pass
        ext = Path(str(data.get('name',''))).suffix.lower()
        selected = native(kind,start,ext)
        if not selected:return {'path':''}
        p = paths.local_path(selected)
        paths.need(p.is_file() and p.suffix.lower()==ext and ext in ('.md','.xlsx')
                   if kind=='file' else p.is_dir(),'请选择有效的本机文件或文件夹')
        return {'path':str(p)}
    finally:
        _busy.release()
