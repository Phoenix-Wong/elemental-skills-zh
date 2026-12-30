#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILLS_DIR="${SCRIPT_DIR}/skills"
SKILL_NAMES=(design-principles project-goals empirical-research)

usage() {
  cat <<'EOF'
用法:
  bash install.sh [dsh|agents|claude|codex|gemini|all|project] [选项]

目标说明（默认 dsh）:
  dsh      安装到 ${DSH_HOME:-~/.dsh}/skills（DeepSeek Harness 用户级，Rank 400）
  agents   安装到 ${DSH_AGENTS_HOME:-~/.agents}/skills（通用 agentskills.io / DSH Rank 500）
  claude   安装到 ~/.claude/skills（Claude Code）
  codex    安装到 ~/.codex/skills（Codex）
  gemini   安装到 ~/.gemini/config/skills（Antigravity / Gemini）
  all      同时安装到以上全部 5 个全局目录
  project  安装到指定项目的 .agents/skills（配合 dsh --project 则装到 .dsh/skills，DSH Rank 100）

选项:
  --project <目录>      安装到指定项目目录（默认 .agents/skills；配合 dsh 装到 .dsh/skills）
  --bundled-dir <目录>  安装到指定目录（用于 DSH 镜像分发 Config.bundledSkillDir / customSkillDirs）
  --with-checker        同时复制 scripts/elemental_check.py 与 test_elemental_check.py 到项目目录
  --force               覆盖已存在的同名技能或脚本，不创建备份
  -h, --help            显示帮助
EOF
}

TARGET=""
PROJECT_DIR=""
BUNDLED_DIR=""
WITH_CHECKER=0
FORCE=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    dsh|agents|claude|codex|gemini|all|project)
      if [[ -n "$TARGET" ]]; then
        echo "错误：不能重复指定安装目标：$1" >&2
        exit 1
      fi
      TARGET="$1"
      shift
      ;;
    --project)
      [[ $# -ge 2 ]] || { echo "错误：--project 缺少目录参数" >&2; exit 1; }
      PROJECT_DIR="$2"
      shift 2
      ;;
    --bundled-dir)
      [[ $# -ge 2 ]] || { echo "错误：--bundled-dir 缺少目录参数" >&2; exit 1; }
      BUNDLED_DIR="$2"
      shift 2
      ;;
    --with-checker)
      WITH_CHECKER=1
      shift
      ;;
    --force)
      FORCE=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "错误：未知参数 $1" >&2
      usage >&2
      exit 1
      ;;
  esac
done

if [[ -n "$BUNDLED_DIR" && -n "$PROJECT_DIR" ]]; then
  echo "错误：--bundled-dir 与 --project 不能同时指定" >&2
  exit 1
fi

if [[ -z "$TARGET" ]]; then
  if [[ -n "$PROJECT_DIR" ]]; then
    TARGET="project"
  elif [[ -n "$BUNDLED_DIR" ]]; then
    TARGET="bundled"
  else
    TARGET="dsh"
  fi
fi

if [[ "$TARGET" == "project" && -z "$PROJECT_DIR" ]]; then
  echo "错误：目标为 project 时必须传 --project <目录>" >&2
  exit 1
fi

if [[ "$WITH_CHECKER" -eq 1 && -z "$PROJECT_DIR" ]]; then
  PROJECT_DIR="$(pwd)"
fi

DSH_HOME_DIR="${DSH_HOME:-${HOME}/.dsh}"
AGENTS_HOME_DIR="${DSH_AGENTS_HOME:-${HOME}/.agents}"

install_one_dir() {
  local dest_root="$1"
  mkdir -p "$dest_root"
  local ts
  ts="$(date +%Y%m%d%H%M%S)"
  for skill in "${SKILL_NAMES[@]}"; do
    local src="${SKILLS_DIR}/${skill}"
    local dst="${dest_root}/${skill}"
    if [[ -e "$dst" || -L "$dst" ]]; then
      if [[ "$FORCE" -eq 1 ]]; then
        rm -rf "$dst"
      else
        local bak="${dst}.bak.${ts}"
        mv "$dst" "$bak"
        echo "已备份原有目录: ${bak}"
      fi
    fi
    cp -R "$src" "$dst"
    echo "已安装技能: ${dst}"
  done
}

install_checker() {
  local proj_dir="$1"
  local scripts_dst="${proj_dir}/scripts"
  mkdir -p "$scripts_dst"
  local ts
  ts="$(date +%Y%m%d%H%M%S)"
  for f in elemental_check.py test_elemental_check.py; do
    local src="${SCRIPT_DIR}/scripts/${f}"
    local dst="${scripts_dst}/${f}"
    if [[ -e "$dst" || -L "$dst" ]]; then
      if [[ "$FORCE" -eq 1 ]]; then
        rm -f "$dst"
      else
        mv "$dst" "${dst}.bak.${ts}"
        echo "已备份原有脚本: ${dst}.bak.${ts}"
      fi
    fi
    cp "$src" "$dst"
  done
  chmod +x "${scripts_dst}/elemental_check.py"
  echo "已安装校验脚本与单测到: ${scripts_dst}"
}

if [[ -n "$BUNDLED_DIR" ]]; then
  install_one_dir "$BUNDLED_DIR"
elif [[ -n "$PROJECT_DIR" ]]; then
  mkdir -p "$PROJECT_DIR"
  case "$TARGET" in
    dsh)            install_one_dir "${PROJECT_DIR}/.dsh/skills" ;;
    project|agents) install_one_dir "${PROJECT_DIR}/.agents/skills" ;;
    claude)         install_one_dir "${PROJECT_DIR}/.claude/skills" ;;
    codex)          install_one_dir "${PROJECT_DIR}/.codex/skills" ;;
    gemini)         install_one_dir "${PROJECT_DIR}/.gemini/skills" ;;
    all)
      install_one_dir "${PROJECT_DIR}/.dsh/skills"
      install_one_dir "${PROJECT_DIR}/.agents/skills"
      install_one_dir "${PROJECT_DIR}/.claude/skills"
      install_one_dir "${PROJECT_DIR}/.codex/skills"
      ;;
  esac
else
  case "$TARGET" in
    dsh)    install_one_dir "${DSH_HOME_DIR}/skills" ;;
    agents) install_one_dir "${AGENTS_HOME_DIR}/skills" ;;
    claude) install_one_dir "${HOME}/.claude/skills" ;;
    codex)  install_one_dir "${HOME}/.codex/skills" ;;
    gemini) install_one_dir "${HOME}/.gemini/config/skills" ;;
    all)
      install_one_dir "${DSH_HOME_DIR}/skills"
      install_one_dir "${AGENTS_HOME_DIR}/skills"
      install_one_dir "${HOME}/.claude/skills"
      install_one_dir "${HOME}/.codex/skills"
      install_one_dir "${HOME}/.gemini/config/skills"
      ;;
  esac
fi

if [[ "$WITH_CHECKER" -eq 1 ]]; then
  install_checker "$PROJECT_DIR"
fi

echo "完成。DSH 支持热加载免重启；可运行: python3 \"${SCRIPT_DIR}/scripts/test_elemental_check.py\" -v 验证校验脚本。"
