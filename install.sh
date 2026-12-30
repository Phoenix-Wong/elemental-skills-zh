#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -P -- "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
SKILLS_DIR="${SCRIPT_DIR}/skills"
SCRIPTS_SRC_DIR="${SCRIPT_DIR}/scripts"
SKILL_NAMES=(design-principles project-goals empirical-research)
CHECKER_FILES=(elemental_check.py test_elemental_check.py)

usage() {
  cat <<'EOF'
用法:
  bash install.sh [dsh|agents|claude|codex|gemini|all|project] [选项]

目标说明（默认 dsh）:
  dsh      用户级安装到 ${DSH_HOME:-~/.dsh}/skills；配合 --project 时安装到 <项目>/.dsh/skills
  agents   用户级安装到 ${DSH_AGENTS_HOME:-~/.agents}/skills；配合 --project 时安装到 <项目>/.agents/skills
  claude   用户级安装到 ~/.claude/skills；配合 --project 时安装到 <项目>/.claude/skills
  codex    用户级安装到 ~/.codex/skills；配合 --project 时安装到 <项目>/.agents/skills
  gemini   用户级安装到 ~/.gemini/config/skills；配合 --project 时安装到 <项目>/.agents/skills
  all      全局安装到以上全部 5 个目录；配合 --project 时去重安装到 .dsh/skills、.agents/skills、.claude/skills
  project  项目级安装到 <项目>/.agents/skills（必须配合 --project <目录>）

选项:
  --project <目录>      安装到指定项目目录（未显式指定目标时默认 dsh -> .dsh/skills）
  --bundled-dir <目录>  安装到指定目录（用于 DSH 镜像分发，不能与 --project 或显式目标共用）
  --with-checker        额外复制校验脚本与单测到目标项目（未传 --project 时复制到当前目录 scripts/，不改变技能安装目标）
  --force               覆盖已存在的同名技能或脚本，不创建备份
  -h, --help            显示帮助
EOF
}

TARGET=""
TARGET_EXPLICIT=0
PROJECT_DIR=""
PROJECT_SET=0
BUNDLED_DIR=""
BUNDLED_SET=0
WITH_CHECKER=0
FORCE=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    dsh|agents|claude|codex|gemini|all|project)
      if [[ "$TARGET_EXPLICIT" -eq 1 ]]; then
        echo "错误：不能重复指定安装目标：$1" >&2
        exit 1
      fi
      TARGET="$1"
      TARGET_EXPLICIT=1
      shift
      ;;
    --project)
      [[ $# -ge 2 && -n "${2//[[:space:]]/}" ]] || { echo "错误：--project 缺少非空目录参数" >&2; exit 1; }
      PROJECT_DIR="$2"
      PROJECT_SET=1
      shift 2
      ;;
    --bundled-dir)
      [[ $# -ge 2 && -n "${2//[[:space:]]/}" ]] || { echo "错误：--bundled-dir 缺少非空目录参数" >&2; exit 1; }
      BUNDLED_DIR="$2"
      BUNDLED_SET=1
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

if [[ "$BUNDLED_SET" -eq 1 && "$PROJECT_SET" -eq 1 ]]; then
  echo "错误：--bundled-dir 与 --project 不能同时指定" >&2
  exit 1
fi

if [[ "$BUNDLED_SET" -eq 1 && "$TARGET_EXPLICIT" -eq 1 ]]; then
  echo "错误：--bundled-dir 不能与显式目标（${TARGET}）同时指定" >&2
  exit 1
fi

if [[ -z "$TARGET" ]]; then
  if [[ "$BUNDLED_SET" -eq 1 ]]; then
    TARGET="bundled"
  else
    TARGET="dsh"
  fi
fi

if [[ "$TARGET" == "project" && "$PROJECT_SET" -eq 0 ]]; then
  echo "错误：目标为 project 时必须传 --project <目录>" >&2
  exit 1
fi

CHECKER_DIR=""
if [[ "$WITH_CHECKER" -eq 1 ]]; then
  if [[ "$PROJECT_SET" -eq 1 ]]; then
    CHECKER_DIR="$PROJECT_DIR"
  else
    CHECKER_DIR="$(pwd -P)"
  fi
fi

# 规范化任意路径（支持尚未创建的尾部目录，解析已存在前缀中的符号链接）
canonicalize_path() {
  local raw="$1"
  local depth="${2:-0}"
  if [[ "$depth" -ge 32 ]]; then
    echo "错误：检测到循环符号链接或嵌套过深：${raw}" >&2
    return 1
  fi
  local abs
  if [[ "$raw" == /* ]]; then
    abs="$raw"
  else
    abs="$(pwd -P)/${raw}"
  fi

  # 剥离尾部不存在部分，尽量保留对已存在前缀符号链接的解析能力
  local cur="$abs"
  local suffix=""
  while [[ "$cur" != "/" && ! -e "$cur" && ! -L "$cur" ]]; do
    local base="${cur##*/}"
    cur="${cur%/*}"
    [[ -z "$cur" ]] && cur="/"
    if [[ -n "$base" && "$base" != "." ]]; then
      if [[ -z "$suffix" ]]; then
        suffix="$base"
      else
        suffix="${base}/${suffix}"
      fi
    fi
  done

  local resolved=""
  if [[ -d "$cur" ]]; then
    resolved="$(cd -P -- "$cur" && pwd -P)"
  elif [[ -L "$cur" ]]; then
    # 指向文件或悬空链接：解析父目录并尝试追踪链接目标（带深度上限）
    local pdir pbase link_target
    pdir="$(cd -P -- "$(dirname -- "$cur")" && pwd -P)"
    pbase="$(basename -- "$cur")"
    link_target="$(readlink -- "$cur" 2>/dev/null || true)"
    if [[ -n "$link_target" ]]; then
      if [[ "$link_target" == /* ]]; then
        if ! resolved="$(canonicalize_path "$link_target" $((depth + 1)))"; then
          return 1
        fi
      else
        if ! resolved="$(canonicalize_path "${pdir}/${link_target}" $((depth + 1)))"; then
          return 1
        fi
      fi
    else
      resolved="${pdir%/}/${pbase}"
    fi
  elif [[ -e "$cur" ]]; then
    local pdir pbase
    pdir="$(cd -P -- "$(dirname -- "$cur")" && pwd -P)"
    pbase="$(basename -- "$cur")"
    resolved="${pdir%/}/${pbase}"
  else
    resolved="$cur"
  fi

  # 合并尾部不存在的相对路径并规范化 . 与 ..（避免通配符展开）
  local combined="$resolved"
  if [[ -n "$suffix" ]]; then
    if [[ "$combined" == "/" ]]; then
      combined="/${suffix}"
    else
      combined="${combined}/${suffix}"
    fi
  fi

  local -a raw_parts=()
  IFS='/' read -r -a raw_parts <<< "$combined"
  local -a parts=()
  local seg
  for seg in "${raw_parts[@]+"${raw_parts[@]}"}"; do
    if [[ -z "$seg" || "$seg" == "." ]]; then
      continue
    elif [[ "$seg" == ".." ]]; then
      if [[ "${#parts[@]}" -gt 0 ]]; then
        unset 'parts[${#parts[@]}-1]'
        parts=("${parts[@]+"${parts[@]}"}")
      fi
    else
      parts+=("$seg")
    fi
  done

  if [[ "${#parts[@]}" -eq 0 ]]; then
    printf '/\n'
  else
    local out=""
    for seg in "${parts[@]}"; do
      out="${out}/${seg}"
    done
    printf '%s\n' "$out"
  fi
}

path_is_within() {
  local base="$1"
  local candidate="$2"
  if [[ "$base" == "/" ]]; then
    return 0
  fi
  [[ "$candidate" == "$base" || "$candidate" == "${base}/"* ]]
}

paths_overlap() {
  local a="$1"
  local b="$2"
  path_is_within "$a" "$b" || path_is_within "$b" "$a"
}

# 校验项目内相对路径的每一级组件，拒绝通过符号链接逃逸到项目根之外
assert_project_subpath_safe() {
  local proj_root_raw="$1"
  local rel_subpath="$2"
  local real_proj
  real_proj="$(canonicalize_path "$proj_root_raw")" || exit 1

  local cur="$proj_root_raw"
  local -a rel_parts=()
  IFS='/' read -r -a rel_parts <<< "$rel_subpath"
  local seg
  for seg in "${rel_parts[@]+"${rel_parts[@]}"}"; do
    [[ -z "$seg" || "$seg" == "." ]] && continue
    if [[ "$seg" == ".." ]]; then
      echo "错误：非法的相对路径片段（..）：${rel_subpath}" >&2
      exit 1
    fi
    cur="${cur%/}/${seg}"
    if [[ -L "$cur" ]]; then
      # 悬空链接或指向项目外的符号链接一律拒绝
      if [[ ! -e "$cur" ]]; then
        echo "错误：目标路径包含悬空符号链接，已拒绝写入：${cur}" >&2
        exit 1
      fi
      local resolved_cur
      resolved_cur="$(canonicalize_path "$cur")" || exit 1
      if ! path_is_within "$real_proj" "$resolved_cur"; then
        echo "错误：目标路径通过符号链接逃逸项目根目录，已拒绝写入：${cur} -> ${resolved_cur}" >&2
        exit 1
      fi
    elif [[ -e "$cur" ]]; then
      local resolved_cur
      resolved_cur="$(canonicalize_path "$cur")" || exit 1
      if ! path_is_within "$real_proj" "$resolved_cur"; then
        echo "错误：目标路径解析后位于项目根目录之外，已拒绝写入：${cur} -> ${resolved_cur}" >&2
        exit 1
      fi
    fi
  done
}

DSH_HOME_DIR="${DSH_HOME:-${HOME}/.dsh}"
AGENTS_HOME_DIR="${DSH_AGENTS_HOME:-${HOME}/.agents}"
REAL_SKILLS_DIR="$(canonicalize_path "$SKILLS_DIR")" || exit 1
REAL_SCRIPTS_SRC_DIR="$(canonicalize_path "$SCRIPTS_SRC_DIR")" || exit 1

# 1. 计算本次所有目标目录（去重）
SKILL_DEST_ROOTS=()
PROJECT_SKILL_RELS=()

if [[ "$BUNDLED_SET" -eq 1 ]]; then
  SKILL_DEST_ROOTS+=("$BUNDLED_DIR")
elif [[ "$PROJECT_SET" -eq 1 ]]; then
  case "$TARGET" in
    dsh)
      PROJECT_SKILL_RELS+=(".dsh/skills")
      ;;
    project|agents|codex|gemini)
      PROJECT_SKILL_RELS+=(".agents/skills")
      ;;
    claude)
      PROJECT_SKILL_RELS+=(".claude/skills")
      ;;
    all)
      PROJECT_SKILL_RELS+=(".dsh/skills" ".agents/skills" ".claude/skills")
      ;;
  esac
  for rel in "${PROJECT_SKILL_RELS[@]}"; do
    SKILL_DEST_ROOTS+=("${PROJECT_DIR%/}/${rel}")
  done
else
  case "$TARGET" in
    dsh)    SKILL_DEST_ROOTS+=("${DSH_HOME_DIR}/skills") ;;
    agents) SKILL_DEST_ROOTS+=("${AGENTS_HOME_DIR}/skills") ;;
    claude) SKILL_DEST_ROOTS+=("${HOME}/.claude/skills") ;;
    codex)  SKILL_DEST_ROOTS+=("${HOME}/.codex/skills") ;;
    gemini) SKILL_DEST_ROOTS+=("${HOME}/.gemini/config/skills") ;;
    all)
      SKILL_DEST_ROOTS+=(
        "${DSH_HOME_DIR}/skills"
        "${AGENTS_HOME_DIR}/skills"
        "${HOME}/.claude/skills"
        "${HOME}/.codex/skills"
        "${HOME}/.gemini/config/skills"
      )
      ;;
  esac
fi

# 2. 写入前统一预检：路径越界检查 + 源/目标重叠检查
if [[ "$PROJECT_SET" -eq 1 ]]; then
  for rel in "${PROJECT_SKILL_RELS[@]}"; do
    assert_project_subpath_safe "$PROJECT_DIR" "$rel"
    for skill in "${SKILL_NAMES[@]}"; do
      assert_project_subpath_safe "$PROJECT_DIR" "${rel}/${skill}"
    done
  done
fi

for dest_root in "${SKILL_DEST_ROOTS[@]}"; do
  real_dest_root="$(canonicalize_path "$dest_root")" || exit 1
  if paths_overlap "$REAL_SKILLS_DIR" "$real_dest_root"; then
    echo "错误：目标技能目录与源技能目录重叠，已拒绝执行：${dest_root}" >&2
    exit 1
  fi
  for skill in "${SKILL_NAMES[@]}"; do
    real_dst_skill="$(canonicalize_path "${dest_root%/}/${skill}")" || exit 1
    if paths_overlap "$REAL_SKILLS_DIR" "$real_dst_skill"; then
      echo "错误：目标技能路径与源技能目录重叠，已拒绝执行：${dest_root%/}/${skill}" >&2
      exit 1
    fi
  done
done

if [[ "$WITH_CHECKER" -eq 1 ]]; then
  assert_project_subpath_safe "$CHECKER_DIR" "scripts"
  for f in "${CHECKER_FILES[@]}"; do
    assert_project_subpath_safe "$CHECKER_DIR" "scripts/${f}"
  done
fi

# 3. 执行安装
install_one_dir() {
  local dest_root="$1"
  mkdir -p "$dest_root"
  local ts
  ts="$(date +%Y%m%d%H%M%S)"
  for skill in "${SKILL_NAMES[@]}"; do
    local src="${SKILLS_DIR}/${skill}"
    local dst="${dest_root%/}/${skill}"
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
  local scripts_dst="${proj_dir%/}/scripts"
  mkdir -p "$scripts_dst"
  local ts
  ts="$(date +%Y%m%d%H%M%S)"
  local copied=0
  for f in "${CHECKER_FILES[@]}"; do
    local src="${SCRIPTS_SRC_DIR}/${f}"
    local dst="${scripts_dst}/${f}"
    local real_src="${REAL_SCRIPTS_SRC_DIR}/${f}"
    local real_dst
    real_dst="$(canonicalize_path "$dst")" || exit 1
    if [[ "$real_src" == "$real_dst" ]] || { [[ -e "$dst" ]] && [[ "$src" -ef "$dst" ]]; }; then
      echo "源与目标为同一文件，已跳过: ${dst}"
      continue
    fi
    if [[ -e "$dst" || -L "$dst" ]]; then
      if [[ "$FORCE" -eq 1 ]]; then
        rm -f "$dst"
      else
        mv "$dst" "${dst}.bak.${ts}"
        echo "已备份原有脚本: ${dst}.bak.${ts}"
      fi
    fi
    cp "$src" "$dst"
    copied=1
  done
  if [[ "$copied" -eq 1 ]]; then
    chmod +x "${scripts_dst}/elemental_check.py"
    echo "已安装校验脚本与单测到: ${scripts_dst}"
  fi
}

if [[ "$PROJECT_SET" -eq 1 ]]; then
  mkdir -p "$PROJECT_DIR"
fi

for dest_root in "${SKILL_DEST_ROOTS[@]}"; do
  install_one_dir "$dest_root"
done

if [[ "$WITH_CHECKER" -eq 1 ]]; then
  install_checker "$CHECKER_DIR"
fi

echo "完成。DSH 支持热加载免重启；可运行: python3 \"${SCRIPT_DIR}/scripts/test_elemental_check.py\" -v 验证校验脚本。"
