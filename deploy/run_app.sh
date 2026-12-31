#!/usr/bin/env bash
set -e
PY="${AISTUDIO_PYTHON:-/root/miniconda3/bin/python}"
# 确保帧插值模型软链接存在（零下载、幂等），补帧后处理依赖
"$PY" /opt/aistudio/deploy/link_fi_models.py >/dev/null 2>&1 || true
python3 /opt/aistudio/deploy/link_models.py >/tmp/link_models.log 2>&1 || true
python3 /opt/aistudio/deploy/sync_seed_workflows.py >/tmp/sync_seed_workflows.log 2>&1 || true
exec "$PY" -m uvicorn app.main:app --host "${AISTUDIO_HOST:-0.0.0.0}" --port "${AISTUDIO_PORT:-6006}" --no-access-log --timeout-graceful-shutdown 8
