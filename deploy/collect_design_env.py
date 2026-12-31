#!/usr/bin/env python3
"""发版前在设计实例上运行：把当前环境的模型软链、指定工作流目录、可靠来源的插件自动收进发布包。"""
import json
import os
import shutil
import subprocess

APP_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COMFY = "/opt/ComfyUI"


def collect_links():
    tsv = os.path.join(APP_ROOT, "deploy", "public-model-links.tsv")
    lines = open(tsv, encoding="utf-8").read().splitlines() if os.path.isfile(tsv) else []
    have = {ln.split("\t", 1)[0] for ln in lines if "\t" in ln}
    mroot = os.path.join(COMFY, "models")
    added = 0
    for cur, _dirs, files in os.walk(mroot, followlinks=False):
        for fn in files:
            p = os.path.join(cur, fn)
            if os.path.islink(p):
                real = os.path.realpath(p)
                rel = os.path.relpath(p, mroot)
                if real.startswith("/.autodl-model/") and rel not in have and os.path.exists(real):
                    lines.append(f"{rel}\t{real}")
                    have.add(rel)
                    added += 1
    open(tsv, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    return added, len(lines)


def collect_plugins():
    cn = os.path.join(COMFY, "custom_nodes")
    out = []
    for d in sorted(os.listdir(cn)):
        p = os.path.join(cn, d)
        if not os.path.isdir(p) or d == "__pycache__":
            continue
        try:
            r = subprocess.run(["git", "-C", p, "remote", "get-url", "origin"], capture_output=True, text=True, timeout=5)
            url = r.stdout.strip()
        except Exception:
            continue
        if not url.startswith("https://"):
            continue
        if "gh-proxy.com/" in url or "ghproxy.net/" in url or "ghproxy.com/" in url:
            url = "https://github.com/" + url.split("github.com/")[-1]
        # 排除指向 ComfyUI 主仓库的假 remote
        if url.endswith("/ComfyUI.git") or url.endswith("/ComfyUI"):
            continue
        if "github.com/" not in url:
            continue
        out.append({"dir": d, "url": url})
    mp = os.path.join(APP_ROOT, "deploy", "comfy_plugins.json")
    open(mp, "w", encoding="utf-8").write(json.dumps(out, ensure_ascii=False, indent=2) + "\n")
    return len(out)


def collect_workflows(subdirs=None):
    subdirs = subdirs or ["LTX-2.5"]
    src_root = os.path.join(COMFY, "user", "default", "workflows")
    n = 0
    for sub in subdirs:
        sdir = os.path.join(src_root, sub)
        if not os.path.isdir(sdir):
            continue
        ddir = os.path.join(APP_ROOT, "seed", "comfy_workflows", sub)
        os.makedirs(ddir, exist_ok=True)
        for fn in os.listdir(sdir):
            if fn.endswith(".json"):
                shutil.copy2(os.path.join(sdir, fn), os.path.join(ddir, fn))
                n += 1
    return n


if __name__ == "__main__":
    la, lt = collect_links()
    pc = collect_plugins()
    wc = collect_workflows()
    print(f"collected: +{la} new links (total {lt}), {pc} plugins, {wc} workflow files")
