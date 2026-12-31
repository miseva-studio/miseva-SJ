#!/usr/bin/env python3
"""按 deploy/comfy_plugins.json 自动补齐目标机缺失的 ComfyUI 插件节点。
策略：
- 仅当目标 custom_nodes/<dir> 完全不存在时才 git clone（绝不覆盖或改动已有插件）；
- clone 地址优先走 gh-proxy.com 加速前缀，失败后回退原始地址再试一次；
- clone 后若含 requirements.txt 则后台安装该插件依赖；
- 单插件失败只记录日志，不影响主程序启动。运行加文件锁防并发重复执行。
"""
import fcntl
import json
import os
import shutil
import subprocess
import sys

APP_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MANIFEST = os.path.join(APP_ROOT, "deploy", "comfy_plugins.json")


def _find_comfy_root():
    cands = []
    if os.environ.get("COMFY_DIR"):
        cands.append(os.environ["COMFY_DIR"])
    cands += ["/opt/ComfyUI", "/opt/ComfyUI-0.50.0", "/root/ComfyUI"]
    for c in cands:
        if os.path.isdir(os.path.join(c, "custom_nodes")):
            return c
    return "/opt/ComfyUI"


def _git_url_candidates(url):
    if url.startswith("https://github.com/"):
        return [
            "https://gh-proxy.com/" + url,
            "https://ghproxy.net/" + url,
            url,
        ]
    return [url]


def main():
    lock_path = "/tmp/.miseva_sync_plugins.lock"
    lf = open(lock_path, "w")
    try:
        fcntl.flock(lf, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except Exception:
        print("sync_comfy_plugins: another instance running, skip")
        return
    if not os.path.isfile(MANIFEST):
        print("sync_comfy_plugins: no manifest, skip")
        return
    try:
        items = json.loads(open(MANIFEST, encoding="utf-8").read()) or []
    except Exception as e:
        print("sync_comfy_plugins: bad manifest", e)
        return
    cn_root = os.path.join(_find_comfy_root(), "custom_nodes")
    os.makedirs(cn_root, exist_ok=True)
    for it in items:
        d = str(it.get("dir") or "").strip()
        url = str(it.get("url") or "").strip()
        if not d or "/" in d or d in (".", "..") or not url.startswith("https://"):
            continue
        dst = os.path.join(cn_root, d)
        if os.path.exists(dst):
            continue
        cloned = False
        for cu in _git_url_candidates(url):
            try:
                r = subprocess.run(["git", "clone", "--depth", "1", cu, dst], capture_output=True, text=True, timeout=120)
                if r.returncode == 0 and os.path.isdir(dst):
                    cloned = True
                    print(f"installed plugin {d} from {cu.split('/')[2]}", flush=True)
                    break
            except Exception as e:
                print(f"plugin {d} clone err {type(e).__name__}", flush=True)
            if os.path.exists(dst) and not os.path.isdir(os.path.join(dst, ".git")):
                shutil.rmtree(dst, ignore_errors=True)
        if not cloned:
            shutil.rmtree(dst, ignore_errors=True)
            print(f"plugin {d} clone FAILED, skipped", flush=True)
            continue
        req = os.path.join(dst, "requirements.txt")
        if os.path.isfile(req):
            try:
                subprocess.run([sys.executable, "-m", "pip", "install", "-i", "https://pypi.tuna.tsinghua.edu.cn/simple", "-r", req], capture_output=True, text=True, timeout=600)
                print(f"plugin {d} requirements installed", flush=True)
            except Exception as e:
                print(f"plugin {d} req err {e}", flush=True)


if __name__ == "__main__":
    main()
