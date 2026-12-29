#requires -Version 7.0
[CmdletBinding()]
param(
    [string] $ProjectRoot = 'D:\RE\dev',
    [string] $SkillsRoot,
    [string] $RuntimeRoot,
    [switch] $Repair,
    [switch] $InstallUnityPackage,
    [switch] $StartServer,
    [switch] $RegisterCodex,
    [switch] $InstallQa
)
$ErrorActionPreference = 'Stop'
$bundle = Split-Path -Parent $PSScriptRoot
$packageName = 'com.coplaydev.unity-mcp'
$serviceUrl = 'http://127.0.0.1:8080'
$packageRelative = "assets/upstream/$packageName"
$serverRelative = 'assets/upstream/Server'
$skillRelative = 'assets/skills/unity-functional-test-cases'
$qaRelative = 'assets/qa/Core'
$verifiedDirectories = [Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)

function Assert-RegularPath([string] $Path) {
    $current = [IO.Path]::GetFullPath($Path)
    $directories = [Collections.Generic.List[string]]::new()
    while ($current -and -not $verifiedDirectories.Contains($current)) {
        $item = Get-Item -LiteralPath $current -Force -ErrorAction SilentlyContinue
        if ($item -and ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw "路径经由链接或联接点，需使用实际位置：$current"
        }
        if ($item -and $item.PSIsContainer) { $directories.Add($current) }
        $current = Split-Path -Parent $current
    }
    foreach ($directory in $directories) { $null = $verifiedDirectories.Add($directory) }
}

function Get-TreeState([string] $Relative, [string] $Target, [switch] $AllowLocalVersion) {
    Assert-RegularPath $Target
    $prefix = "$Relative/"
    $files = @($manifest.files | Where-Object { $_.path.StartsWith($prefix, [StringComparison]::Ordinal) })
    if ($files.Count -eq 0) { throw "包内缺少文件清单：$Relative" }
    $missing = [Collections.Generic.List[string]]::new()
    $different = [Collections.Generic.List[string]]::new()
    foreach ($file in $files) {
        $name = $file.path.Substring($prefix.Length)
        if ($name -match '(^/|\\|:|(^|/)\.\.?(/|$))') { throw "无效文件路径：$name" }
        $source = Join-Path $bundle $file.path
        $destination = Join-Path $Target $name
        Assert-RegularPath $destination
        if (-not (Test-Path -LiteralPath $destination -PathType Leaf)) {
            $missing.Add($name)
        } elseif (-not $AllowLocalVersion -and
            (Get-FileHash -LiteralPath $destination -Algorithm SHA256).Hash -ne $file.sha256) {
            $different.Add($name)
        }
        if (-not (Test-Path -LiteralPath $source -PathType Leaf) -or
            (Get-FileHash -LiteralPath $source -Algorithm SHA256).Hash -ne $file.sha256) {
            throw "包内资源缺失或损坏，请重新解压原始技能包：$source"
        }
    }
    [pscustomobject]@{ Missing = @($missing.ToArray()); Different = @($different.ToArray()) }
}

function Restore-Tree([string] $Relative, [string] $Target, [switch] $KeepCompleteLocalVersion) {
    $state = Get-TreeState $Relative $Target -AllowLocalVersion:$KeepCompleteLocalVersion
    if ($KeepCompleteLocalVersion -and $state.Missing.Count -gt 0) {
        $state = Get-TreeState $Relative $Target
    }
    if ($state.Different.Count -gt 0) {
        throw "检测到不同版本，保留现有文件。请核对 $Target 下的：$($state.Different -join '、')"
    }
    foreach ($name in $state.Missing) {
        $destination = Join-Path $Target $name
        $parent = Split-Path -Parent $destination
        [IO.Directory]::CreateDirectory($parent) | Out-Null
        $source = Join-Path $bundle "$Relative/$name"
        $temp = Join-Path $parent ('.re-qa-' + [guid]::NewGuid().ToString('N') + '.tmp')
        try {
            [IO.File]::Copy($source, $temp, $false)
            [IO.File]::Move($temp, $destination)
        } finally {
            if ([IO.File]::Exists($temp)) { [IO.File]::Delete($temp) }
        }
    }
    $state.Missing.Count
}

function Get-PortOpen {
    $client = [Net.Sockets.TcpClient]::new()
    try { $client.ConnectAsync('127.0.0.1', 8080).Wait(1000) -and $client.Connected }
    catch { $false }
    finally { $client.Dispose() }
}

function Find-Uv {
    $command = Get-Command uv -CommandType Application -ErrorAction SilentlyContinue
    if ($command) { return $command.Source }
    foreach ($candidate in @(
        (Join-Path $env:USERPROFILE '.local/bin/uv.exe'),
        (Join-Path $env:LOCALAPPDATA 'Microsoft/WinGet/Links/uv.exe')
    )) {
        if (Test-Path -LiteralPath $candidate -PathType Leaf) { return $candidate }
    }
}

function Find-UvOrInstall {
    $uv = Find-Uv
    if ($uv) { return $uv }
    $winget = Get-Command winget -CommandType Application -ErrorAction SilentlyContinue
    if (-not $winget) { throw '未找到 uv 或 Windows 包管理器。需要安装 Astral uv 后重试。' }
    & $winget.Source install --id astral-sh.uv --exact --source winget --scope user --disable-interactivity --accept-package-agreements --accept-source-agreements | Out-Host
    $uv = Find-Uv
    if (-not $uv) { throw 'uv 安装未完成或尚未进入 PATH。检查 WinGet 输出后重试。' }
    $uv
}

if (($InstallUnityPackage -or $StartServer -or $RegisterCodex -or $InstallQa) -and -not $Repair) {
    throw '部署选项需要 -Repair。'
}
if (-not $SkillsRoot) {
    $codexHome = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $env:USERPROFILE '.codex' }
    $SkillsRoot = Join-Path $codexHome 'skills'
}
if (-not $RuntimeRoot) { $RuntimeRoot = Join-Path $env:LOCALAPPDATA 'RE-QA' }
$ProjectRoot = [IO.Path]::GetFullPath($ProjectRoot)
Assert-RegularPath $ProjectRoot
$projectVersionFile = Join-Path $ProjectRoot 'ProjectSettings/ProjectVersion.txt'
$projectManifestFile = Join-Path $ProjectRoot 'Packages/manifest.json'
if (-not (Test-Path -LiteralPath $projectVersionFile -PathType Leaf) -or
    -not (Test-Path -LiteralPath $projectManifestFile -PathType Leaf) -or
    -not (Test-Path -LiteralPath (Join-Path $ProjectRoot 'Assets') -PathType Container)) {
    throw "目标不是完整的 Unity 工程：$ProjectRoot"
}
$manifest = Get-Content -LiteralPath (Join-Path $bundle 'assets/payload.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$projectManifest = Get-Content -LiteralPath $projectManifestFile -Raw -Encoding UTF8 | ConvertFrom-Json
$declared = $null -ne $projectManifest.dependencies.PSObject.Properties[$packageName]
$embedded = Join-Path $ProjectRoot "Packages/$packageName"
$embeddedPackage = Join-Path $embedded 'package.json'
$manualSkill = Join-Path $SkillsRoot 'unity-functional-test-cases'
$qaCore = Join-Path $ProjectRoot 'Assets/Editor/QA/Core'
$service = Join-Path $RuntimeRoot "unity-mcp-$($manifest.unityMcpRevision.Substring(0, 10))/Server"
$cache = Join-Path $ProjectRoot 'Library/PackageCache'
$cached = @(Get-ChildItem -LiteralPath $cache -Directory -Filter "$packageName@*" -ErrorAction SilentlyContinue |
    Where-Object { Test-Path -LiteralPath (Join-Path $_.FullName 'package.json') -PathType Leaf }).Count -gt 0

$skills = Get-TreeState $skillRelative $manualSkill -AllowLocalVersion
$qa = Get-TreeState $qaRelative $qaCore
$actions = [Collections.Generic.List[string]]::new()
if ($Repair) {
    $count = Restore-Tree $skillRelative $manualSkill -KeepCompleteLocalVersion
    if ($count) { $actions.Add("补齐人工用例技能 $count 个文件。") }
}
if ($InstallUnityPackage) {
    if ($declared -and -not (Test-Path -LiteralPath $embedded)) {
        $actions.Add('Unity 项目已声明 MCP 依赖，交给 Unity Package Manager 解析。')
    } elseif (Test-Path -LiteralPath $embeddedPackage) {
        $count = Restore-Tree $packageRelative $embedded -KeepCompleteLocalVersion
        if ($count) { $actions.Add("补齐嵌入 Unity MCP 包 $count 个文件。") }
    } else {
        $count = Restore-Tree $packageRelative $embedded
        if ($count) { $actions.Add('已放置嵌入 Unity MCP 包，等待 Unity 导入。') }
    }
}
if ($InstallQa) {
    $count = Restore-Tree $qaRelative $qaCore
    if ($count) { $actions.Add("补齐通用 QA 插件 $count 个文件。") }
}
if ($StartServer) {
    if (Get-PortOpen) {
        $actions.Add('8080 已有服务，保留现有进程并通过 MCP 核对。')
    } else {
        $uv = Find-UvOrInstall
        $null = Restore-Tree $serverRelative $service
        $env:UV_CACHE_DIR = Join-Path $RuntimeRoot 'uv-cache'
        $env:UV_PYTHON_INSTALL_DIR = Join-Path $RuntimeRoot 'python'
        $env:DISABLE_TELEMETRY = '1'
        $venv = Join-Path $service '.venv'
        $binary = Join-Path $venv 'Scripts/python.exe'
        if (-not (Test-Path -LiteralPath $binary -PathType Leaf)) {
            & $uv python install 3.12 | Out-Host
            if ($LASTEXITCODE -ne 0) { throw 'Python 3.12 安装失败。' }
            $python = & $uv python find --managed-python 3.12
            if ($LASTEXITCODE -ne 0 -or -not $python) { throw '未找到已安装的 Python 3.12。' }
            & $python -m venv $venv | Out-Host
            if ($LASTEXITCODE -ne 0) { throw 'Unity MCP 独立运行环境创建失败。' }
        }
        $requirements = Join-Path $service 'requirements.lock.txt'
        & $uv export --locked --no-dev --no-emit-project --project $service --output-file $requirements --quiet
        if ($LASTEXITCODE -ne 0) { throw 'Unity MCP 依赖锁读取失败。' }
        & $binary -m pip install --disable-pip-version-check --require-hashes --requirement $requirements | Out-Host
        if ($LASTEXITCODE -ne 0) { throw "Unity MCP 服务依赖安装失败（退出码 $LASTEXITCODE）。" }
        if (-not (Get-PortOpen)) {
            $logDir = Join-Path $RuntimeRoot 'logs'
            [IO.Directory]::CreateDirectory($logDir) | Out-Null
            $logName = 'mcp-' + [guid]::NewGuid().ToString('N')
            $start = @{
                FilePath = $binary
                ArgumentList = @('-B', '-m', 'main', '--transport', 'http', '--http-host', '127.0.0.1', '--http-port', '8080')
                WorkingDirectory = Join-Path $service 'src'
                WindowStyle = 'Hidden'
                PassThru = $true
                RedirectStandardOutput = (Join-Path $logDir "$logName.stdout.log")
                RedirectStandardError = (Join-Path $logDir "$logName.stderr.log")
            }
            $process = Start-Process @start
            $deadline = [DateTime]::UtcNow.AddSeconds(30)
            do {
                Start-Sleep -Milliseconds 500
                $process.Refresh()
                if ($process.HasExited) { throw "Unity MCP 服务启动失败，请查看 $logDir/$logName.stderr.log" }
                try { $health = Invoke-RestMethod "$serviceUrl/health" -TimeoutSec 2 }
                catch { $health = $null }
            } until ($health -or [DateTime]::UtcNow -ge $deadline)
            if (-not $health) { throw "Unity MCP 服务启动未确认，请查看 $logDir/$logName.stderr.log" }
            $actions.Add('本地 Unity MCP 服务已响应。下一步验证编辑器实例和工程绝对路径。')
        }
    }
}
if ($RegisterCodex) {
    $codex = Get-Command codex -CommandType Application -ErrorAction SilentlyContinue
    if (-not $codex) { throw '未找到 Codex 命令，需通过 Codex 的 MCP 设置完成注册。' }
    if (-not $env:CODEX_HOME) { $env:CODEX_HOME = Join-Path $env:USERPROFILE '.codex' }
    $raw = & $codex.Source mcp list --json
    if ($LASTEXITCODE -ne 0) { throw '无法读取 Codex MCP 登记。' }
    $existing = @($raw | ConvertFrom-Json | Where-Object { $_.name -ieq 'unityMCP' })
    if ($existing.Count -gt 0) {
        $actions.Add('Codex 已登记 Unity MCP。请用当前会话读取资源，确认地址和启用状态。')
    } else {
        & $codex.Source mcp add unityMCP --url "$serviceUrl/mcp" | Out-Host
        if ($LASTEXITCODE -ne 0) { throw '登记 Unity MCP 失败。' }
        $actions.Add('已登记 Unity MCP。若当前会话尚未加载，重开后验证连接。')
    }
}

if ($Repair) {
    $skills = Get-TreeState $skillRelative $manualSkill -AllowLocalVersion
    $qa = Get-TreeState $qaRelative $qaCore
}
[pscustomobject]@{
    projectRoot = $ProjectRoot
    editorVersion = (Get-Content -LiteralPath $projectVersionFile -TotalCount 1)
    manualSkill = $manualSkill
    manualSkillMissingFiles = $skills.Missing
    qaCoreMissingFiles = $qa.Missing
    qaCoreDifferentFiles = $qa.Different
    unityMcpDeclared = $declared
    unityMcpCached = $cached
    unityMcpEmbedded = (Test-Path -LiteralPath $embeddedPackage -PathType Leaf)
    serverPortOpen = (Get-PortOpen)
    uv = (Find-Uv)
    actions = @($actions.ToArray())
} | ConvertTo-Json -Depth 4
