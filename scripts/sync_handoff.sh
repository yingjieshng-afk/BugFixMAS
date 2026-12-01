#!/usr/bin/env bash
# =============================================================================
# BugFixMAS 单向交接快照导出脚本（本地源码/文档 -> handoff/snapshots/）
#
# 设计铁律：
#   1. 严格单向（Local -> handoff/），绝不反向覆盖源码本体；
#   2. 严禁导出 .git、.env/密钥、虚拟环境、node_modules、缓存、数据集及大模型权重；
#   3. 禁用符号链接解引用（--no-links），防止将软链指向的 .env 或 dataset/ 漏入同步盘；
#   4. 单文件默认硬上限 2M（可通过 HANDOFF_MAX_SIZE 调整）；
#   5. 可选支持 --gdrive-dest 将 handoff/ 这一层单向推送至 Google Drive（WSL 盘符或 rclone）。
#
# 用法示例：
#   ./scripts/sync_handoff.sh src/evolution/ docs/two_stage_execution_plan_v2.md
#   ./scripts/sync_handoff.sh --preset review
#   ./scripts/sync_handoff.sh --dry-run src/evaluation/
#   ./scripts/sync_handoff.sh --clean
#   ./scripts/sync_handoff.sh --preset review --gdrive-dest "/mnt/g/My Drive/BugFixMAS_handoff"
#   ./scripts/sync_handoff.sh --preset review --gdrive-dest "gdrive:BugFixMAS_handoff"
# =============================================================================
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
HANDOFF_DIR="${PROJECT_ROOT}/handoff"
SNAPSHOT_DIR="${HANDOFF_DIR}/snapshots"
INBOX_DIR="${HANDOFF_DIR}/inbox"
OUTBOX_DIR="${HANDOFF_DIR}/outbox"
PLANS_DIR="${HANDOFF_DIR}/plans"
MAX_SIZE="${HANDOFF_MAX_SIZE:-2M}"

DRY_RUN=0
CLEAN_ONLY=0
RESET_SNAPSHOTS=0
PRESET=""
GDRIVE_DEST=""
PULL_INBOX_SRC=""
TARGETS=()

usage() {
  cat <<'EOF'
用法: ./scripts/sync_handoff.sh [选项] [相对路径1 相对路径2 ...]

选项:
  --preset review          一键导出核心源码与最新实验/方案文档快照
  --reset                  导出前先清空 handoff/snapshots/ 旧快照
  --clean                  清空 handoff/snapshots/ 与 handoff/outbox/ 临时交换区后退出
  --dry-run                仅预览将同步的文件，不写入磁盘
  --max-size <SIZE>        覆盖单文件大小上限（默认 2M）
  --gdrive-dest <DEST>     可选：单向推送 handoff/（保护 inbox/ 不被覆盖删除）至网盘挂载路径或 rclone 远端
  --pull-inbox <SRC>       可选：仅从网盘 <SRC>/inbox/ 单向拉取云端方案到本地 handoff/inbox/
  -h, --help               显示本帮助
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --preset)
      PRESET="${2:-}"
      shift 2
      ;;
    --reset)
      RESET_SNAPSHOTS=1
      shift
      ;;
    --clean)
      CLEAN_ONLY=1
      shift
      ;;
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    --max-size)
      MAX_SIZE="${2:-2M}"
      shift 2
      ;;
    --gdrive-dest)
      GDRIVE_DEST="${2:-}"
      shift 2
      ;;
    --pull-inbox)
      PULL_INBOX_SRC="${2:-}"
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    -*)
      echo "[ERROR] 未知选项: $1" >&2
      usage >&2
      exit 1
      ;;
    *)
      TARGETS+=("$1")
      shift
      ;;
  esac
done

mkdir -p "${SNAPSHOT_DIR}" "${INBOX_DIR}" "${OUTBOX_DIR}" "${PLANS_DIR}"

if [[ -n "${PULL_INBOX_SRC}" ]]; then
  if [[ "${PULL_INBOX_SRC}" == *:* ]]; then
    if ! command -v rclone >/dev/null 2>&1; then
      echo "[ERROR] 检测到 rclone 远端 (${PULL_INBOX_SRC})，但本机未安装 rclone。" >&2
      exit 1
    fi
    RCLONE_PULL=(--copy-links=false "--max-size=${MAX_SIZE}")
    [[ "${DRY_RUN}" -eq 1 ]] && RCLONE_PULL+=(--dry-run)
    echo "[PULL] rclone 单向拉取 ${PULL_INBOX_SRC}/inbox -> ${INBOX_DIR} ..."
    rclone copy "${PULL_INBOX_SRC%/}/inbox" "${INBOX_DIR}" "${RCLONE_PULL[@]}"
  else
    SRC_INBOX="${PULL_INBOX_SRC%/}/inbox"
    if [[ ! -d "${SRC_INBOX}" ]]; then
      echo "[WARN] 远端 inbox 目录不存在: ${SRC_INBOX}，已自动跳过。" >&2
      exit 0
    fi
    PULL_RSYNC=(-av --no-links "--max-size=${MAX_SIZE}" --exclude=".git/" --exclude=".env*")
    [[ "${DRY_RUN}" -eq 1 ]] && PULL_RSYNC+=(--dry-run)
    echo "[PULL] rsync 单向拉取 ${SRC_INBOX}/ -> ${INBOX_DIR}/ ..."
    rsync "${PULL_RSYNC[@]}" "${SRC_INBOX}/" "${INBOX_DIR}/"
  fi
  echo "[OK] 云端方案已单向拉取至 handoff/inbox/（源码本体零触碰）。"
  exit 0
fi

if [[ "${CLEAN_ONLY}" -eq 1 ]]; then
  if [[ "${DRY_RUN}" -eq 1 ]]; then
    echo "[DRY-RUN] 将清理 ${SNAPSHOT_DIR}/* 与 ${OUTBOX_DIR}/*"
  else
    rm -rf "${SNAPSHOT_DIR:?}"/* "${OUTBOX_DIR:?}"/*
    echo "[OK] 已清理临时交接区 handoff/snapshots/ 与 handoff/outbox/（保留 README.md、inbox/ 与 plans/）"
  fi
  exit 0
fi

if [[ "${PRESET}" == "review" ]]; then
  TARGETS+=(
    "src"
    "configs"
    "docs/two_stage_execution_plan_v2.md"
    "docs/results/phase9_breakthroughs/phase9_final_report.md"
    "docs/results/phase9_breakthroughs/phase9_stats_recheck.md"
  )
elif [[ -n "${PRESET}" ]]; then
  echo "[ERROR] 不支持的 preset: ${PRESET}（目前支持: review）" >&2
  exit 1
fi

if [[ ${#TARGETS[@]} -eq 0 ]]; then
  echo "[ERROR] 请指定至少一个待导出的项目内相对路径，或使用 --preset review / --clean。" >&2
  usage >&2
  exit 1
fi

if ! command -v rsync >/dev/null 2>&1; then
  echo "[ERROR] 未检测到 rsync，请先安装: sudo apt-get install -y rsync" >&2
  exit 1
fi

# 严格校验目标路径：必须位于项目根内、非敏感目录、非软链指向外部密钥/数据集
VALID_TARGETS=()
for raw in "${TARGETS[@]}"; do
  rel="${raw#./}"
  rel="${rel%/}"
  if [[ "${rel}" == /* || "${rel}" == *".."* ]]; then
    echo "[ERROR] 拒绝越界或绝对路径: ${raw}（请传入项目根相对路径）" >&2
    exit 1
  fi
  case "${rel}" in
    .git|.git/*|.env|.env.*|dataset|dataset/*|datasets|datasets/*|outputs|outputs/*|backups|backups/*|handoff|handoff/*|node_modules|node_modules/*|.venv|.venv/*|venv|venv/*|.lazy_envs|.lazy_envs/*)
      echo "[ERROR] 禁止导出受隔离目录或敏感文件: ${rel}" >&2
      exit 1
      ;;
  esac
  if [[ ! -e "${PROJECT_ROOT}/${rel}" ]]; then
    echo "[WARN] 路径不存在，已跳过: ${rel}" >&2
    continue
  fi
  if [[ -L "${PROJECT_ROOT}/${rel}" ]]; then
    echo "[ERROR] 禁止直接导出符号链接（防止泄漏外部密钥或重型数据集）: ${rel}" >&2
    exit 1
  fi
  VALID_TARGETS+=("${rel}")
done

if [[ ${#VALID_TARGETS[@]} -eq 0 ]]; then
  echo "[ERROR] 没有可导出的有效路径。" >&2
  exit 1
fi

if [[ "${RESET_SNAPSHOTS}" -eq 1 && "${DRY_RUN}" -eq 0 ]]; then
  rm -rf "${SNAPSHOT_DIR:?}"/*
fi

RSYNC_ARGS=(
  -avR
  --no-links
  --prune-empty-dirs
  "--max-size=${MAX_SIZE}"
  # 1. 版本控制与密钥敏感文件（绝对禁止）
  --exclude=".git/"
  --exclude=".git"
  --exclude=".env"
  --exclude=".env.*"
  --exclude="*.key"
  --exclude="*.pem"
  --exclude="*secret*"
  # 2. 虚拟环境、依赖包与编译缓存
  --exclude=".venv/"
  --exclude="venv/"
  --exclude="env/"
  --exclude=".lazy_envs/"
  --exclude="conda/"
  --exclude="node_modules/"
  --exclude="__pycache__/"
  --exclude="*.py[cod]"
  --exclude=".pytest_cache/"
  --exclude=".hypothesis/"
  --exclude=".mypy_cache/"
  --exclude=".ruff_cache/"
  --exclude=".coverage"
  --exclude="htmlcov/"
  # 3. 重型数据集、实验缓存与归档包
  --exclude="/dataset/"
  --exclude="/datasets/"
  --exclude="/repos/"
  --exclude="/outputs/"
  --exclude="/output_paper/"
  --exclude="/logs/"
  --exclude="/backups/"
  --exclude="/fixtures/"
  --exclude="/handoff/"
  --exclude="*.log"
  --exclude="*.tar"
  --exclude="*.tar.gz"
  --exclude="*.tgz"
  --exclude="*.zip"
  --exclude="*.7z"
  --exclude="*.parquet"
  --exclude="*.sqlite"
  --exclude="*.db"
  # 4. 大模型权重与二进制大文件
  --exclude="*.pt"
  --exclude="*.pth"
  --exclude="*.bin"
  --exclude="*.safetensors"
  --exclude="*.gguf"
  --exclude="*.onnx"
  --exclude="*.ckpt"
  --exclude="*.h5"
  --exclude="*.pkl"
  --exclude="*.npy"
  --exclude="*.npz"
  # 5. 编辑器临时文件
  --exclude=".DS_Store"
  --exclude="*.swp"
  --exclude="*~"
)

if [[ "${DRY_RUN}" -eq 1 ]]; then
  RSYNC_ARGS+=(--dry-run)
fi

echo "[SYNC] 单向导出至 ${SNAPSHOT_DIR}（max-size=${MAX_SIZE}, dry-run=${DRY_RUN}）..."
(
  cd "${PROJECT_ROOT}"
  rsync "${RSYNC_ARGS[@]}" "${VALID_TARGETS[@]}" "${SNAPSHOT_DIR}/"
)

if [[ "${DRY_RUN}" -eq 0 ]]; then
  # 写入导出清单元数据，便于云端 Gemini App 快速定位快照版本与时间
  {
    echo "# Snapshot Manifest"
    echo "- Exported At (UTC): $(date -u '+%Y-%m-%dT%H:%M:%SZ')"
    echo "- Git Branch: $(git -C "${PROJECT_ROOT}" rev-parse --abbrev-ref HEAD 2>/dev/null || echo 'unknown')"
    echo "- Git Commit: $(git -C "${PROJECT_ROOT}" rev-parse --short HEAD 2>/dev/null || echo 'unknown')"
    echo "- Max File Size: ${MAX_SIZE}"
    echo "- Exported Targets: ${VALID_TARGETS[*]}"
  } > "${SNAPSHOT_DIR}/_SNAPSHOT_META.md"

  # 密钥安全复检（发现疑似密钥立即报错提示）
  if grep -rnE "sk-[A-Za-z0-9_-]{12,}|API_KEY\s*=\s*['\"]?[A-Za-z0-9_-]{10,}" "${SNAPSHOT_DIR}" >/dev/null 2>&1; then
    echo "[DANGER] 在 handoff/snapshots/ 检测到疑似 API Key！请立即检查并清理！" >&2
    exit 2
  fi

  FILE_COUNT="$(find "${SNAPSHOT_DIR}" -type f | wc -l | tr -d ' ')"
  TOTAL_SIZE="$(du -sh "${SNAPSHOT_DIR}" | awk '{print $1}')"
  echo "[OK] 导出完成：共 ${FILE_COUNT} 个文件，总计 ${TOTAL_SIZE}，密钥安全扫描 0 命中。"
fi

# 可选：仅将 handoff/ 这一层单向推送至 Google Drive（严格保护远端 inbox/ 不被覆盖删除！）
if [[ -n "${GDRIVE_DEST}" ]]; then
  if [[ "${GDRIVE_DEST}" == *:* ]]; then
    if ! command -v rclone >/dev/null 2>&1; then
      echo "[ERROR] 检测到 rclone 远端目标 (${GDRIVE_DEST})，但本机未安装 rclone。" >&2
      exit 1
    fi
    RCLONE_FLAGS=(--copy-links=false "--max-size=${MAX_SIZE}" --exclude "inbox/**")
    [[ "${DRY_RUN}" -eq 1 ]] && RCLONE_FLAGS+=(--dry-run)
    echo "[GDRIVE] rclone 单向推送 handoff/ (保护 inbox/) -> ${GDRIVE_DEST} ..."
    rclone sync "${HANDOFF_DIR}" "${GDRIVE_DEST}" "${RCLONE_FLAGS[@]}"
  else
    GDRIVE_RSYNC=(-av --delete --no-links "--max-size=${MAX_SIZE}" --exclude="inbox/")
    [[ "${DRY_RUN}" -eq 1 ]] && GDRIVE_RSYNC+=(--dry-run)
    mkdir -p "${GDRIVE_DEST}/inbox"
    echo "[GDRIVE] rsync 单向推送 handoff/ (保护 inbox/) -> ${GDRIVE_DEST} ..."
    rsync "${GDRIVE_RSYNC[@]}" "${HANDOFF_DIR}/" "${GDRIVE_DEST}/"
  fi
  echo "[OK] handoff/ 已单向同步至网盘目标: ${GDRIVE_DEST}（远端 inbox/ 已受保护）"
fi
