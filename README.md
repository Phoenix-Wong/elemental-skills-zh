# 中文版三技能离线安装包（elemental-skills-zh）

面向无外网内网环境的 Agent 决策闭环技能包与零依赖 Python 3 硬校验工具，原生适配 **DeepSeek Harness（DSH）**、Claude Code、Codex 与 Antigravity。

## 一、包内清单

- `skills/design-principles/`：设计原则技能（`SKILL.md` + `templates/PRINCIPLES.md`）
- `skills/project-goals/`：项目与子系统目标技能（`SKILL.md` + `templates/GOALS.md`）
- `skills/empirical-research/`：实证研究与反证挑战技能（`SKILL.md` + `templates/research-note.md`）
- `scripts/elemental_check.py`：单文件纯 Python 3 标准库校验与脚手架 CLI（零第三方依赖）
- `scripts/test_elemental_check.py`：19 组标准库单元测试
- `install.sh`：Linux / macOS / Git Bash 离线安装脚本（默认目标 `dsh`，支持 `$DSH_HOME`、`--bundled-dir`）
- `install.ps1`：Windows PowerShell 离线安装脚本（默认目标 `dsh`，支持 `$env:DSH_HOME`、`-BundledDir`）
- `LICENSE`：MIT 开源许可声明
- `MANIFEST.sha256`：离线包内文件 SHA-256 校验清单（仅在打包产物内）

## 二、内网完整性校验

解压离线包后先校验文件完整性（无需联网）：

```bash
# Linux
sha256sum -c MANIFEST.sha256

# macOS
shasum -a 256 -c MANIFEST.sha256
```

## 三、离线安装

### Linux / macOS / Git Bash

```bash
# 1. 仅安装到 DeepSeek Harness 用户级目录（${DSH_HOME:-~/.dsh}/skills，热加载免重启）
bash install.sh dsh

# 2. 全局安装到所有常见 Agent 目录（dsh / agents / claude / codex / gemini）
bash install.sh all

# 3. 安装到指定项目的 DSH 最高优先级目录（<项目>/.dsh/skills）并附带校验脚本
#    注：仅传 --project 未指定目标时默认 dsh（.dsh/skills）；project/agents/codex/gemini 统一装到 .agents/skills
bash install.sh dsh --project /path/to/your-repo --with-checker

# 4. 镜像或容器统一分发（对应 DSH Config.bundledSkillDir / customSkillDirs）
bash install.sh --bundled-dir /opt/dsh/bundled-skills
```

### Windows PowerShell（推荐用于内网 Windows DSH Web 工作站）

```powershell
# 1. 安装到 DeepSeek Harness 用户级目录（%DSH_HOME%\skills 或 %USERPROFILE%\.dsh\skills）
powershell -ExecutionPolicy Bypass -File .\install.ps1 -Target dsh

# 2. 全局安装到所有常见 Agent 目录
powershell -ExecutionPolicy Bypass -File .\install.ps1 -Target all

# 3. 安装到指定项目（.dsh\skills）并附带校验脚本
#    注：仅传 -ProjectDir 未指定 -Target 时默认 dsh（.dsh\skills）；project/agents/codex/gemini 统一装到 .agents\skills
powershell -ExecutionPolicy Bypass -File .\install.ps1 -Target dsh -ProjectDir C:\work\your-repo -WithChecker

# 4. 镜像或共享目录统一分发
powershell -ExecutionPolicy Bypass -File .\install.ps1 -BundledDir C:\dsh\bundled-skills
```

## 四、DeepSeek Harness（DSH）内网适配要点

1. **扫描优先级**：DSH 按 `<projectRoot>/.dsh/skills` (100) → `<projectRoot>/.agents/skills` (200) → `customSkillDirs` (300) → `$DSH_HOME/skills` (400) → `$DSH_AGENTS_HOME/skills` (500) → `bundledSkillDir` (600) 发现技能；同名高优先级覆盖低优先级，拷贝即热生效。
2. **`.git` 定位项目根**：DSH 通过向上查找 `.git` 确定 `<projectRoot>`。如果内网是解压无 `.git` 的源码包，请在项目根执行一次 `git init`，或将三技能安装到用户全局目录（`install.sh dsh`）。
3. **容器持久化与远程执行机（`execHosts`）**：单员工容器重建会清空非挂载目录，建议将 `$DSH_HOME/skills` 挂持久化卷、打入镜像用 `bundledSkillDir` 指向，或直接提交到仓库 `.dsh/skills`；跨远程执行机场景优先放项目级 `.dsh/skills`。
4. **Windows Python 命令与 UTF-8 编码**：Windows 常无 `python3` 别名，可改用 `python` 或 `py -3`；若控制台输出中文乱码，先执行 `$env:PYTHONUTF8 = "1"` 或 `chcp 65001`。
5. **严禁把技能或原则粘贴进 `AGENTS.md`**：DSH 对 `AGENTS.md` 链有 `maxBytes` 字节上限，超限会丢弃外层规则；保持三技能按需加载即可。
6. **裁剪版 Profile 检查**：确认 `cordis.patch.yml` 中未禁用 `@deepseek-ai/dsh-skill` 与 `@deepseek-ai/dsh-skill-filesystem`，且未将 `includeDefaultRoots` 设为 `false`。

## 五、内网自检、常用命令与重新打包

```bash
# 1. 运行内置 19 组单元测试（仅依赖 Python 3 标准库；Windows 可将 python3 替换为 python 或 py -3）
python3 scripts/test_elemental_check.py -v

# 2. 在目标项目初始化空白骨架（若已有根目录或 docs/ 下权威文件则自动保留不覆盖）
python3 scripts/elemental_check.py init /path/to/your-repo

# 3. 新建一份预填当前 P#/G# 编号的实证研究笔记
python3 scripts/elemental_check.py new-research "评估方案主题" /path/to/your-repo

# 4. 日常校验与正式 CI 严格门禁
python3 scripts/elemental_check.py check /path/to/your-repo
python3 scripts/elemental_check.py check --strict /path/to/your-repo

# 5. 一屏闭环健康度审计
python3 scripts/elemental_check.py audit /path/to/your-repo

# 6. 在本仓库重新生成 dist/ 下的离线压缩包与 SHA-256（仅本仓库源码模式）
python3 scripts/build_offline_bundle.py
```

## 六、推荐闭环用法

1. `/design-principles`：基于项目 ADR、架构文档与取舍访谈起草 5–9 条排他原则 → 经人工审批后落盘 `docs/PRINCIPLES.md`。
2. `/project-goals`：实测当前基线、定义项目与子系统指标和护栏 → 落盘 `docs/GOALS.md`。
3. `/empirical-research`：新需求或架构选型前按 6 级低成本阶梯证伪，并强制执行第 4 步反证挑战 → 落盘 `docs/research/YYYY-MM-DD-主题.md` 并运行 `elemental_check.py check --strict`。
