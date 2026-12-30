[CmdletBinding()]
param(
    [ValidateSet("dsh", "agents", "claude", "codex", "gemini", "all", "project")]
    [string]$Target = "dsh",
    [string]$ProjectDir = "",
    [string]$BundledDir = "",
    [switch]$WithChecker,
    [switch]$Force
)

$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$SkillsSrc = Join-Path $ScriptDir "skills"
$SkillNames = @("design-principles", "project-goals", "empirical-research")

if (-not [string]::IsNullOrWhiteSpace($BundledDir) -and -not [string]::IsNullOrWhiteSpace($ProjectDir)) {
    throw "-BundledDir 与 -ProjectDir 不能同时指定"
}

if ($Target -eq "project" -and [string]::IsNullOrWhiteSpace($ProjectDir)) {
    throw "目标为 project 时必须指定 -ProjectDir <项目目录>"
}

if ($WithChecker -and [string]::IsNullOrWhiteSpace($ProjectDir)) {
    $ProjectDir = (Get-Location).Path
}

$DshHome = if (-not [string]::IsNullOrWhiteSpace($env:DSH_HOME)) { $env:DSH_HOME } else { Join-Path $HOME ".dsh" }
$AgentsHome = if (-not [string]::IsNullOrWhiteSpace($env:DSH_AGENTS_HOME)) { $env:DSH_AGENTS_HOME } else { Join-Path $HOME ".agents" }

function Install-SkillsToDir {
    param([string]$DestRoot)
    New-Item -ItemType Directory -Force -Path $DestRoot | Out-Null
    $ts = Get-Date -Format "yyyyMMddHHmmss"
    foreach ($skill in $SkillNames) {
        $src = Join-Path $SkillsSrc $skill
        $dst = Join-Path $DestRoot $skill
        if (Test-Path -LiteralPath $dst) {
            if ($Force) {
                Remove-Item -LiteralPath $dst -Recurse -Force
            } else {
                $bak = "$dst.bak.$ts"
                Move-Item -LiteralPath $dst -Destination $bak
                Write-Host "已备份原有目录: $bak"
            }
        }
        Copy-Item -LiteralPath $src -Destination $dst -Recurse
        Write-Host "已安装技能: $dst"
    }
}

function Install-CheckerScripts {
    param([string]$ProjDir)
    $scriptsDst = Join-Path $ProjDir "scripts"
    New-Item -ItemType Directory -Force -Path $scriptsDst | Out-Null
    $ts = Get-Date -Format "yyyyMMddHHmmss"
    foreach ($name in @("elemental_check.py", "test_elemental_check.py")) {
        $src = Join-Path (Join-Path $ScriptDir "scripts") $name
        $dst = Join-Path $scriptsDst $name
        if (Test-Path -LiteralPath $dst) {
            if ($Force) {
                Remove-Item -LiteralPath $dst -Force
            } else {
                Move-Item -LiteralPath $dst -Destination "$dst.bak.$ts"
                Write-Host "已备份原有脚本: $dst.bak.$ts"
            }
        }
        Copy-Item -LiteralPath $src -Destination $dst
    }
    Write-Host "已安装校验脚本与单测到: $scriptsDst"
}

if (-not [string]::IsNullOrWhiteSpace($BundledDir)) {
    Install-SkillsToDir $BundledDir
} elseif (-not [string]::IsNullOrWhiteSpace($ProjectDir)) {
    New-Item -ItemType Directory -Force -Path $ProjectDir | Out-Null
    switch ($Target) {
        "dsh"     { Install-SkillsToDir (Join-Path $ProjectDir ".dsh\skills") }
        "project" { Install-SkillsToDir (Join-Path $ProjectDir ".agents\skills") }
        "agents"  { Install-SkillsToDir (Join-Path $ProjectDir ".agents\skills") }
        "claude"  { Install-SkillsToDir (Join-Path $ProjectDir ".claude\skills") }
        "codex"   { Install-SkillsToDir (Join-Path $ProjectDir ".codex\skills") }
        "gemini"  { Install-SkillsToDir (Join-Path $ProjectDir ".gemini\skills") }
        "all"     {
            Install-SkillsToDir (Join-Path $ProjectDir ".dsh\skills")
            Install-SkillsToDir (Join-Path $ProjectDir ".agents\skills")
            Install-SkillsToDir (Join-Path $ProjectDir ".claude\skills")
            Install-SkillsToDir (Join-Path $ProjectDir ".codex\skills")
        }
    }
} else {
    switch ($Target) {
        "dsh"    { Install-SkillsToDir (Join-Path $DshHome "skills") }
        "agents" { Install-SkillsToDir (Join-Path $AgentsHome "skills") }
        "claude" { Install-SkillsToDir (Join-Path $HOME ".claude\skills") }
        "codex"  { Install-SkillsToDir (Join-Path $HOME ".codex\skills") }
        "gemini" { Install-SkillsToDir (Join-Path $HOME ".gemini\config\skills") }
        "all"    {
            Install-SkillsToDir (Join-Path $DshHome "skills")
            Install-SkillsToDir (Join-Path $AgentsHome "skills")
            Install-SkillsToDir (Join-Path $HOME ".claude\skills")
            Install-SkillsToDir (Join-Path $HOME ".codex\skills")
            Install-SkillsToDir (Join-Path $HOME ".gemini\config\skills")
        }
    }
}

if ($WithChecker) {
    Install-CheckerScripts $ProjectDir
}

$pyCmd = if (Get-Command py -ErrorAction SilentlyContinue) { "py -3" } elseif (Get-Command python -ErrorAction SilentlyContinue) { "python" } else { "python3" }
Write-Host "完成。DSH 支持热加载免重启。"
Write-Host "自检命令（如控制台乱码请先执行 `$env:PYTHONUTF8=1）: $pyCmd scripts\test_elemental_check.py -v"
