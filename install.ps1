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
$ScriptDir = (Resolve-Path -LiteralPath (Split-Path -Parent $MyInvocation.MyCommand.Path)).Path
$SkillsSrc = Join-Path $ScriptDir "skills"
$ScriptsSrc = Join-Path $ScriptDir "scripts"
$SkillNames = @("design-principles", "project-goals", "empirical-research")
$CheckerFiles = @("elemental_check.py", "test_elemental_check.py")

$TargetExplicit = $PSBoundParameters.ContainsKey("Target")
$ProjectBound = $PSBoundParameters.ContainsKey("ProjectDir")
$BundledBound = $PSBoundParameters.ContainsKey("BundledDir")

if ($ProjectBound -and [string]::IsNullOrWhiteSpace($ProjectDir)) {
    throw "-ProjectDir 不能为空"
}

if ($BundledBound -and [string]::IsNullOrWhiteSpace($BundledDir)) {
    throw "-BundledDir 不能为空"
}

if ($BundledBound -and $ProjectBound) {
    throw "-BundledDir 与 -ProjectDir 不能同时指定"
}

if ($BundledBound -and $TargetExplicit) {
    throw "-BundledDir 不能与显式 -Target（$Target）同时指定"
}

if ($Target -eq "project" -and -not $ProjectBound) {
    throw "目标为 project 时必须指定 -ProjectDir <项目目录>"
}

$CheckerDir = ""
if ($WithChecker) {
    $CheckerDir = if ($ProjectBound) { $ProjectDir } else { (Get-Location).Path }
}

$IsWin = ([System.Environment]::OSVersion.Platform -eq [System.PlatformID]::Win32NT)
$PathCmp = if ($IsWin) { [System.StringComparison]::OrdinalIgnoreCase } else { [System.StringComparison]::Ordinal }

function Get-FullNormalizedPath {
    param([string]$RawPath)
    if ([System.IO.Path]::IsPathRooted($RawPath)) {
        $full = [System.IO.Path]::GetFullPath($RawPath)
    } else {
        $full = [System.IO.Path]::GetFullPath((Join-Path (Get-Location).Path $RawPath))
    }
    $root = [System.IO.Path]::GetPathRoot($full)
    if ($full.Length -gt $root.Length) {
        $full = $full.TrimEnd('\', '/')
    }
    return $full
}

function Resolve-ReparseTarget {
    param([System.IO.FileSystemInfo]$Item)
    $raw = $Item.Target
    if ($null -eq $raw) {
        return $null
    }
    if ($raw -is [System.Array]) {
        if ($raw.Length -eq 0) { return $null }
        $raw = [string]$raw[0]
    } else {
        $raw = [string]$raw
    }
    if ([string]::IsNullOrWhiteSpace($raw)) {
        return $null
    }
    if ($raw.StartsWith("\??\")) {
        $raw = $raw.Substring(4)
    }
    if ([System.IO.Path]::IsPathRooted($raw)) {
        return (Get-FullNormalizedPath $raw)
    }
    $parent = [System.IO.Path]::GetDirectoryName($Item.FullName)
    if ([string]::IsNullOrEmpty($parent)) {
        $parent = [System.IO.Path]::GetPathRoot($Item.FullName)
    }
    return (Get-FullNormalizedPath ([System.IO.Path]::Combine($parent, $raw)))
}

function Test-IsRedirectReparsePoint {
    param([System.IO.FileSystemInfo]$Item)
    if (($Item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -eq 0) {
        return $false
    }
    # 仅处理实际发生路径重定向的 SymbolicLink / Junction（或含显式 Target 的链接），
    # 避免误拦 Windows OneDrive Files On-Demand 等云占位重解析点
    $linkType = $Item.PSObject.Properties["LinkType"]
    if ($null -ne $linkType -and $linkType.Value -in @("SymbolicLink", "Junction")) {
        return $true
    }
    $targetProp = $Item.PSObject.Properties["Target"]
    if ($null -ne $targetProp -and $null -ne $targetProp.Value) {
        $raw = $targetProp.Value
        if ($raw -is [System.Array]) {
            return ($raw.Length -gt 0 -and -not [string]::IsNullOrWhiteSpace([string]$raw[0]))
        }
        return (-not [string]::IsNullOrWhiteSpace([string]$raw))
    }
    return $false
}

function Resolve-CanonicalPath {
    param([string]$RawPath)
    $full = Get-FullNormalizedPath $RawPath
    $suffix = New-Object System.Collections.Generic.List[string]
    $cur = $full
    $root = [System.IO.Path]::GetPathRoot($full)

    while (-not (Test-Path -LiteralPath $cur) -and -not $cur.Equals($root, $PathCmp)) {
        $leaf = [System.IO.Path]::GetFileName($cur)
        if (-not [string]::IsNullOrEmpty($leaf)) {
            $suffix.Insert(0, $leaf)
        }
        $next = [System.IO.Path]::GetDirectoryName($cur)
        if ([string]::IsNullOrEmpty($next) -or $next.Equals($cur, $PathCmp)) {
            break
        }
        $cur = $next
    }

    if (Test-Path -LiteralPath $cur) {
        # 逐级解析已存在前缀上的符号链接 / Junction（放行非重定向云占位目录）
        $resolved = $root
        $rel = if ($cur.Length -gt $root.Length) { $cur.Substring($root.Length).TrimStart('\', '/') } else { "" }
        $parts = if ([string]::IsNullOrEmpty($rel)) { @() } else { $rel -split '[\\/]+' }
        $depth = 0
        $idx = 0
        while ($idx -lt $parts.Length) {
            $resolved = Join-Path $resolved $parts[$idx]
            if (Test-Path -LiteralPath $resolved) {
                $item = Get-Item -LiteralPath $resolved -Force
                if (Test-IsRedirectReparsePoint $item) {
                    $depth++
                    if ($depth -gt 32) {
                        throw "检测到循环符号链接或重解析点: $RawPath"
                    }
                    $target = Resolve-ReparseTarget $item
                    if ([string]::IsNullOrWhiteSpace($target)) {
                        throw "无法解析重解析点目标: $resolved"
                    }
                    $rest = @()
                    if ($idx + 1 -lt $parts.Length) {
                        $rest = $parts[($idx + 1)..($parts.Length - 1)]
                    }
                    $combined = $target
                    foreach ($r in $rest) {
                        $combined = Join-Path $combined $r
                    }
                    $fullNext = Get-FullNormalizedPath $combined
                    $resolved = [System.IO.Path]::GetPathRoot($fullNext)
                    $relNext = if ($fullNext.Length -gt $resolved.Length) { $fullNext.Substring($resolved.Length).TrimStart('\', '/') } else { "" }
                    $parts = if ([string]::IsNullOrEmpty($relNext)) { @() } else { $relNext -split '[\\/]+' }
                    $idx = 0
                    continue
                }
            }
            $idx++
        }
        $cur = Get-FullNormalizedPath $resolved
    }

    $result = $cur
    foreach ($s in $suffix) {
        $result = Join-Path $result $s
    }
    return (Get-FullNormalizedPath $result)
}

function Test-PathWithin {
    param([string]$Base, [string]$Candidate)
    $b = Get-FullNormalizedPath $Base
    $c = Get-FullNormalizedPath $Candidate
    if ($c.Equals($b, $PathCmp)) {
        return $true
    }
    $sep = [System.IO.Path]::DirectorySeparatorChar
    $prefix = if ($b.EndsWith($sep)) { $b } else { $b + $sep }
    return $c.StartsWith($prefix, $PathCmp)
}

function Test-PathsOverlap {
    param([string]$A, [string]$B)
    return (Test-PathWithin $A $B) -or (Test-PathWithin $B $A)
}

function Assert-ProjectSubpathSafe {
    param([string]$ProjRootRaw, [string]$RelSubpath)
    $realProj = Resolve-CanonicalPath $ProjRootRaw
    $cur = Get-FullNormalizedPath $ProjRootRaw
    $segments = $RelSubpath -split '[\\/]+' | Where-Object { -not [string]::IsNullOrWhiteSpace($_) }
    foreach ($seg in $segments) {
        if ($seg -eq "..") {
            throw "非法的相对路径片段（..）: $RelSubpath"
        }
        if ($seg -eq ".") { continue }
        $cur = Join-Path $cur $seg
        if (Test-Path -LiteralPath $cur) {
            $item = Get-Item -LiteralPath $cur -Force
            if (Test-IsRedirectReparsePoint $item) {
                $target = Resolve-ReparseTarget $item
                if ([string]::IsNullOrWhiteSpace($target) -or -not (Test-Path -LiteralPath $target)) {
                    throw "目标路径包含无效或悬空符号链接/重解析点，已拒绝写入: $cur"
                }
                $resolvedCur = Resolve-CanonicalPath $cur
                if (-not (Test-PathWithin $realProj $resolvedCur)) {
                    throw "目标路径通过符号链接/Junction 逃逸项目根目录，已拒绝写入: $cur -> $resolvedCur"
                }
            } else {
                $resolvedCur = Resolve-CanonicalPath $cur
                if (-not (Test-PathWithin $realProj $resolvedCur)) {
                    throw "目标路径解析后位于项目根目录之外，已拒绝写入: $cur -> $resolvedCur"
                }
            }
        } else {
            # 若存在悬空符号链接，Test-Path 可能返回 false，使用 Get-Item 兜底检测
            $dangling = Get-Item -LiteralPath $cur -Force -ErrorAction SilentlyContinue
            if ($null -ne $dangling -and (Test-IsRedirectReparsePoint $dangling)) {
                throw "目标路径包含悬空符号链接/重解析点，已拒绝写入: $cur"
            }
        }
    }
}

$DshHome = if (-not [string]::IsNullOrWhiteSpace($env:DSH_HOME)) { $env:DSH_HOME } else { Join-Path $HOME ".dsh" }
$AgentsHome = if (-not [string]::IsNullOrWhiteSpace($env:DSH_AGENTS_HOME)) { $env:DSH_AGENTS_HOME } else { Join-Path $HOME ".agents" }
$RealSkillsSrc = Resolve-CanonicalPath $SkillsSrc
$RealScriptsSrc = Resolve-CanonicalPath $ScriptsSrc

# 1. 计算所有目标技能目录（去重）
$SkillDestRoots = New-Object System.Collections.Generic.List[string]
$ProjectSkillRels = New-Object System.Collections.Generic.List[string]

if ($BundledBound) {
    $SkillDestRoots.Add($BundledDir)
} elseif ($ProjectBound) {
    switch ($Target) {
        "dsh"     { $ProjectSkillRels.Add((Join-Path ".dsh" "skills")) }
        "project" { $ProjectSkillRels.Add((Join-Path ".agents" "skills")) }
        "agents"  { $ProjectSkillRels.Add((Join-Path ".agents" "skills")) }
        "codex"   { $ProjectSkillRels.Add((Join-Path ".agents" "skills")) }
        "gemini"  { $ProjectSkillRels.Add((Join-Path ".agents" "skills")) }
        "claude"  { $ProjectSkillRels.Add((Join-Path ".claude" "skills")) }
        "all"     {
            $ProjectSkillRels.Add((Join-Path ".dsh" "skills"))
            $ProjectSkillRels.Add((Join-Path ".agents" "skills"))
            $ProjectSkillRels.Add((Join-Path ".claude" "skills"))
        }
    }
    foreach ($rel in $ProjectSkillRels) {
        $SkillDestRoots.Add((Join-Path $ProjectDir $rel))
    }
} else {
    $ClaudeSkills = Join-Path (Join-Path $HOME ".claude") "skills"
    $CodexSkills = Join-Path (Join-Path $HOME ".codex") "skills"
    $GeminiSkills = Join-Path (Join-Path (Join-Path $HOME ".gemini") "config") "skills"
    switch ($Target) {
        "dsh"    { $SkillDestRoots.Add((Join-Path $DshHome "skills")) }
        "agents" { $SkillDestRoots.Add((Join-Path $AgentsHome "skills")) }
        "claude" { $SkillDestRoots.Add($ClaudeSkills) }
        "codex"  { $SkillDestRoots.Add($CodexSkills) }
        "gemini" { $SkillDestRoots.Add($GeminiSkills) }
        "all"    {
            $SkillDestRoots.Add((Join-Path $DshHome "skills"))
            $SkillDestRoots.Add((Join-Path $AgentsHome "skills"))
            $SkillDestRoots.Add($ClaudeSkills)
            $SkillDestRoots.Add($CodexSkills)
            $SkillDestRoots.Add($GeminiSkills)
        }
    }
}

# 2. 写入前统一预检：越界检查 + 源/目标重叠检查
if ($ProjectBound) {
    foreach ($rel in $ProjectSkillRels) {
        Assert-ProjectSubpathSafe $ProjectDir $rel
        foreach ($skill in $SkillNames) {
            Assert-ProjectSubpathSafe $ProjectDir (Join-Path $rel $skill)
        }
    }
}

foreach ($destRoot in $SkillDestRoots) {
    $realDestRoot = Resolve-CanonicalPath $destRoot
    if (Test-PathsOverlap $RealSkillsSrc $realDestRoot) {
        throw "目标技能目录与源技能目录重叠，已拒绝执行: $destRoot"
    }
    foreach ($skill in $SkillNames) {
        $realDstSkill = Resolve-CanonicalPath (Join-Path $destRoot $skill)
        if (Test-PathsOverlap $RealSkillsSrc $realDstSkill) {
            throw "目标技能路径与源技能目录重叠，已拒绝执行: $(Join-Path $destRoot $skill)"
        }
    }
}

if ($WithChecker) {
    Assert-ProjectSubpathSafe $CheckerDir "scripts"
    foreach ($name in $CheckerFiles) {
        Assert-ProjectSubpathSafe $CheckerDir (Join-Path "scripts" $name)
    }
}

# 3. 执行安装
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
    $copied = $false
    foreach ($name in $CheckerFiles) {
        $src = Join-Path $ScriptsSrc $name
        $dst = Join-Path $scriptsDst $name
        $realSrc = Resolve-CanonicalPath $src
        $realDst = Resolve-CanonicalPath $dst
        if ($realSrc.Equals($realDst, $PathCmp)) {
            Write-Host "源与目标为同一文件，已跳过: $dst"
            continue
        }
        if (Test-Path -LiteralPath $dst) {
            if ($Force) {
                Remove-Item -LiteralPath $dst -Force
            } else {
                Move-Item -LiteralPath $dst -Destination "$dst.bak.$ts"
                Write-Host "已备份原有脚本: $dst.bak.$ts"
            }
        }
        Copy-Item -LiteralPath $src -Destination $dst
        $copied = $true
    }
    if ($copied) {
        Write-Host "已安装校验脚本与单测到: $scriptsDst"
    }
}

if ($ProjectBound) {
    New-Item -ItemType Directory -Force -Path $ProjectDir | Out-Null
}

foreach ($destRoot in $SkillDestRoots) {
    Install-SkillsToDir $destRoot
}

if ($WithChecker) {
    Install-CheckerScripts $CheckerDir
}

$pyCmd = if (Get-Command py -ErrorAction SilentlyContinue) { "py -3" } elseif (Get-Command python -ErrorAction SilentlyContinue) { "python" } else { "python3" }
Write-Host "完成。DSH 支持热加载免重启。"
Write-Host "自检命令（如控制台乱码请先执行 `$env:PYTHONUTF8=1）: $pyCmd scripts\test_elemental_check.py -v"
