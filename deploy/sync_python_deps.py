#!/usr/bin/env python3
"""当更新包中的 backend/requirements.txt 变化时，自动安装后端 Python 依赖。
用 requirements.txt 的 sha256 做幂等标记（存 data/ 下，升级解压不会覆盖）；
仅在依赖清单变化时才调用 pip，日常启动零开销、不阻塞后端拉起。
"""
import hashlib
import os
import subprocess
import sys

APP_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REQ = os.path.join(APP_ROOT, "backend", "requirements.txt")
STATE = os.path.join(APP_ROOT, "data", ".req_installed_sha256")


def main():
    if not os.path.isfile(REQ):
        print("sync_python_deps: no requirements.txt, skip")
        return
    raw = open(REQ, "rb").read()
    digest = hashlib.sha256(raw).hexdigest()
    old = ""
    if os.path.isfile(STATE):
        try:
            old = open(STATE, encoding="utf-8").read().strip()
        except Exception:
            old = ""
    if old == digest:
        print("sync_python_deps: unchanged, skip")
        return
    # 首次运行且无历史标记时，若已有 .req_bootstrapped 标记则安装；这里统一安装一次以确保对齐（pip 已满足包会很快跳过）
    cmd = [sys.executable, "-m", "pip", "install", "-i", "https://pypi.tuna.tsinghua.edu.cn/simple", "-r", REQ]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
        out = (r.stdout or "")[-1500:]
        if r.returncode == 0:
            os.makedirs(os.path.dirname(STATE), exist_ok=True)
            open(STATE, "w", encoding="utf-8").write(digest)
            print("sync_python_deps: installed ok")
        else:
            print("sync_python_deps: pip failed rc=%d\n%s" % (r.returncode, out))
    except Exception as e:
        print("sync_python_deps ERR:", type(e).__name__, str(e)[:200])


if __name__ == "__main__":
    main()
