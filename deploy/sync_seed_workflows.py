#!/usr/bin/env python3
"""把更新包 seed/comfy_workflows/ 中随附的 ComfyUI 工作流补齐到本机 ComfyUI。
策略：只复制本机尚不存在的工作流文件，绝不覆盖用户本地已修改的同名工作流。
可重复执行（幂等），源或目标异常仅记录不阻断启动。
"""
import os
import shutil


def _find_comfy_root():
    cands = []
    env_c = os.environ.get("COMFY_DIR")
    if env_c:
        cands.append(env_c)
    cands += ["/opt/ComfyUI", "/opt/ComfyUI-0.50.0", "/root/ComfyUI"]
    for c in cands:
        if os.path.isdir(os.path.join(c, "models")) or os.path.isdir(os.path.join(c, "user")):
            return c
    return "/opt/ComfyUI"


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    app_root = os.path.dirname(here)
    seed_dir = os.path.join(app_root, "seed", "comfy_workflows")
    if not os.path.isdir(seed_dir):
        print("sync_seed_workflows: no seed dir, skip")
        return
    comfy = _find_comfy_root()
    wf_root = os.path.join(comfy, "user", "default", "workflows")
    copied = skipped = 0
    for cur, _dirs, files in os.walk(seed_dir):
        rel_dir = os.path.relpath(cur, seed_dir)
        dst_dir = wf_root if rel_dir == "." else os.path.join(wf_root, rel_dir)
        for fn in sorted(files):
            if not fn.endswith(".json"):
                continue
            dst = os.path.join(dst_dir, fn)
            if os.path.exists(dst):
                skipped += 1
                continue
            os.makedirs(dst_dir, exist_ok=True)
            try:
                shutil.copy2(os.path.join(cur, fn), dst)
                copied += 1
            except Exception as e:
                print("sync_seed_workflows ERR", fn, e)
    print(f"sync_seed_workflows: copied={copied} skipped={skipped} -> {wf_root}")


if __name__ == "__main__":
    main()

# 同步随更新包分发的系统工作流包（如 LTX-2.5）到本地工作流库；已存在的同名目录不覆盖，保留用户本地修改
PACK_SEED = os.environ.get("WORKFLOW_PACK_SEED_DIR", "/opt/aistudio/seed/workflow_pack")
PACK_DIR = os.environ.get("AISTUDIO_WORKFLOW_PACK", "/opt/aistudio/workflows/workflow-pack")
pack_added = []
if os.path.isdir(PACK_SEED):
    import shutil as _sh
    os.makedirs(PACK_DIR, exist_ok=True)
    for wid in sorted(os.listdir(PACK_SEED)):
        src_d = os.path.join(PACK_SEED, wid)
        dst_d = os.path.join(PACK_DIR, wid)
        if not os.path.isdir(src_d) or os.path.exists(dst_d):
            continue
        if not (os.path.isfile(os.path.join(src_d, "entry.json")) and os.path.isfile(os.path.join(src_d, "graph.api.json"))):
            continue
        _sh.copytree(src_d, dst_d)
        pack_added.append(wid)
print("seed workflow-pack added:", pack_added)
