import asyncio, base64, copy, json, os, random, time
import httpx

from . import db
from .common import _CANCELLED

_TASK_PROMPTS = {}

PACK_DIR = os.environ.get("AISTUDIO_WORKFLOW_PACK", "/opt/aistudio/workflows/workflow-pack")
COMFY_MODELS = os.environ.get("COMFY_MODELS", "/opt/ComfyUI/models")

_objs = {"ts": 0, "classes": set(), "loading": False}

# catalog 结果缓存：47 个 workflow 的 graph 解析 + 模型校验很贵，且会阻塞事件循环
_catalog_cache = {"ts": 0.0, "data": None}
_CATALOG_TTL = 30.0
_catalog_lock = asyncio.Lock()

ASPECT_SIZES = {
    "1:1": (1024, 1024), "16:9": (1344, 768), "9:16": (768, 1344),
    "4:3": (1152, 896), "3:4": (896, 1152), "3:2": (1216, 832), "2:3": (832, 1216),
    "21:9": (1536, 640),
}


def _base():
    return ((db.get_setting("comfyui", {}) or {}).get("url") or "http://127.0.0.1:8188").rstrip("/")


async def _refresh_objs():
    """拉取 ComfyUI object_info（节点列表）。可能很慢（十几秒、十几 MB），不可阻塞页面请求。"""
    if _objs.get("loading"):
        return
    _objs["loading"] = True
    try:
        async with httpx.AsyncClient(timeout=90) as client:
            r = await client.get(_base() + "/object_info")
            if r.status_code == 200:
                _objs["classes"] = set(r.json().keys())
                _objs["ts"] = time.time()
    except Exception:
        pass
    finally:
        _objs["loading"] = False


async def warm():
    await _refresh_objs()
    try:
        await catalog()          # 预热 catalog 缓存，首次请求不再慢
    except Exception:
        pass


async def _object_classes(force=False):
    """节点列表缓存（600 秒）；过期时先用旧缓存立即返回并在后台刷新，首次无缓存最多等 15 秒。"""
    now = time.time()
    has = bool(_objs["classes"])
    if has and not force and now - _objs["ts"] < 600:
        return _objs["classes"]
    if has:
        # 旧缓存先返回，后台静默刷新（stale-while-revalidate）
        try:
            asyncio.create_task(_refresh_objs())
        except Exception:
            pass
        return _objs["classes"]
    # 从未缓存：发起拉取；若正在预热则最多等 3 秒，超时先返回空集合，不阻塞页面（warm() 会在后台预热 catalog）
    if not _objs.get("loading"):
        asyncio.create_task(_refresh_objs())
    deadline = time.time() + 3
    while _objs.get("loading") and time.time() < deadline:
        await asyncio.sleep(0.3)
    return _objs["classes"]


_model_idx = {"ts": 0.0, "names": set()}
_MODEL_IDX_TTL = 300.0


def _model_index():
    """模型文件名集合（TTL 缓存），避免每个 workflow 的每个模型都 os.walk 一遍模型目录。"""
    now = time.time()
    if _model_idx["names"] and now - _model_idx["ts"] < _MODEL_IDX_TTL:
        return _model_idx["names"]
    names = set()
    try:
        for _root, _dirs, files in os.walk(COMFY_MODELS):
            names.update(files)
    except Exception:
        pass
    _model_idx["names"] = names
    _model_idx["ts"] = now
    return names


def _model_exists(rel: str) -> bool:
    if not rel:
        return True
    p = os.path.join(COMFY_MODELS, rel)
    try:
        if os.path.exists(p):
            return True
    except Exception:
        pass
    return os.path.basename(rel) in _model_index()


def load_entry(wid: str):
    ep = os.path.join(PACK_DIR, wid, "entry.json")
    gp = os.path.join(PACK_DIR, wid, "graph.api.json")
    if not os.path.isfile(ep) or not os.path.isfile(gp):
        return None, None
    return json.load(open(ep, encoding="utf-8")), json.load(open(gp, encoding="utf-8"))


def graph_classes(g):
    return {n.get("class_type") for n in g.values() if isinstance(n, dict) and n.get("class_type")}


def comfy_classes_cached():
    return set(_objs.get("classes") or set())


def _sync_refresh_objs_once():
    """冷启动缓存为空时同步拉一次 ComfyUI /object_info（最多 3 秒），避免重启后短暂误判全部可运行。"""
    try:
        import urllib.request, json as _json
        with urllib.request.urlopen(_base() + "/object_info", timeout=8) as r:
            keys = set(_json.loads(r.read().decode("utf-8")).keys())
        if keys:
            _objs["classes"] = keys
            _objs["ts"] = time.time()
    except Exception:
        pass


def runnable_map():
    """同步返回 {wid: {runnable, missingNodes}}；基于当前缓存的 ComfyUI 节点类名（冷启动空缓存同步拉取）。"""
    have = _objs.get("classes") or set()
    res = {}
    if not os.path.isdir(PACK_DIR):
        return res
    for wid in sorted(os.listdir(PACK_DIR)):
        e, g = load_entry(wid)
        if not e or not g:
            continue
        classes = graph_classes(g)
        missing_nodes = sorted(c for c in classes if c not in have) if have else []
        res[wid] = {"runnable": not missing_nodes, "missingNodes": missing_nodes}
    return res


async def catalog():
    """工作流目录：结果 TTL 缓存 + 并发去重；构建放线程池，不阻塞事件循环。"""
    now = time.time()
    if _catalog_cache["data"] is not None and now - _catalog_cache["ts"] < _CATALOG_TTL:
        return _catalog_cache["data"]
    async with _catalog_lock:
        now = time.time()
        if _catalog_cache["data"] is not None and now - _catalog_cache["ts"] < _CATALOG_TTL:
            return _catalog_cache["data"]
        have = await _object_classes()
        data = await asyncio.to_thread(_build_catalog, have)
        _catalog_cache["data"] = data
        _catalog_cache["ts"] = time.time()
        return data


def _build_catalog(have):
    out = []
    if not os.path.isdir(PACK_DIR):
        return out
    for wid in sorted(os.listdir(PACK_DIR)):
        e, g = load_entry(wid)
        if not e or not g:
            continue
        classes = graph_classes(g)
        # 节点列表未知（ComfyUI 较慢/暂不可达）时不做缺失判定，避免全部显示不可用 / 可用数为 0
        missing_nodes = sorted(c for c in classes if c not in have) if have else []
        models = [m for m in (e.get("models") or []) if isinstance(m, str)]
        missing_models = sorted({m for m in models if not _model_exists(m)})
        req = e.get("required") or {}
        cat = e.get("category") or ""
        raw_use = e.get("use") or ""
        if raw_use == "image" or cat == "image":
            use = "image"
        elif raw_use == "video" or cat in ("video-generation", "motion-transfer"):
            use = "video"
        else:
            use = "audio"
        out.append({
            "id": wid,
            "name": e.get("name") or wid,
            "use": use,
            "category": cat,
            "description": e.get("description") or (e.get("catalog") or {}).get("desc") or "",
            "source": e.get("source") or {},
            "aspects": e.get("aspects") or {},
            "durationMin": e.get("durationMin"),
            "durationMax": e.get("durationMax"),
            "defaultSeconds": e.get("defaultSeconds"),
            "required": req,
            "runnable": not missing_nodes and not missing_models,
            "missingNodes": missing_nodes,
            "missingModels": missing_models,
            "nodeCount": len(classes),
        })
    order = {"image": 0, "video": 1, "audio": 2}
    out.sort(key=lambda x: (order.get(x["use"], 9), 0 if x["runnable"] else 1, x["name"]))
    return out


def _set_target(g, target, value):
    if not target or ":" not in target:
        return
    nid, field = target.split(":", 1)
    if nid in g:
        g[nid].setdefault("inputs", {})[field] = value


def _targets(mapping, key):
    v = mapping.get(key)
    if not v:
        return []
    return v if isinstance(v, list) else [v]


def _apply(g, e, params, uploaded, audios_up=None, videos_up=None):
    m = e.get("mapping") or {}
    # 导演台可选的模型 / 编码器 / 步数覆盖（未指定则保持工作流原值）
    try:
        unet = (params.get("unetFile") or "").strip()
        clip = (params.get("clipFile") or "").strip()
        steps = params.get("steps")
        _unet_nids = sorted(
            [nid for nid, n in g.items() if isinstance(n, dict) and (
                str(n.get("class_type", "")).lower() in ("unetloader", "unetloadergguf", "unetloaderggufadvanced", "hyperflowloader", "diffusionmodelloader")
            )],
            key=lambda x: int(x) if str(x).isdigit() else 10**9,
        )
        # 只覆盖主采样链第一个主模型加载节点，避免误改二采放大模型
        _u_set = set(_unet_nids[:1])
        _clip_nids = sorted(
            [nid for nid, n in g.items() if isinstance(n, dict) and "cliploader" in str(n.get("class_type", "")).lower().replace("_", "")],
            key=lambda x: int(x) if str(x).isdigit() else 10**9,
        )
        _c_set = set(_clip_nids[:1])
        _clow = (clip or "").lower()
        _new_ctype = ("ltxv" if "gemma" in _clow else ("minimax" if ("qwen3vl" in _clow or "h3" in _clow) else ("wan" if "umt5" in _clow else None)))
        for nid, node in g.items():
            if not isinstance(node, dict):
                continue
            ct = (node.get("class_type") or "").lower()
            ins = node.get("inputs") or {}
            if unet and nid in _u_set:
                for k in ("unet_name", "diffusion_model", "model_name"):
                    if k in ins:
                        ins[k] = unet
            if clip and nid in _c_set:
                for k in ("clip_name", "model_name"):
                    if k in ins:
                        ins[k] = clip
                if _new_ctype and "type" in ins:
                    ins["type"] = _new_ctype
            if steps not in (None, "") and "steps" in ins and isinstance(ins["steps"], (int, float)) and ("sampler" in ct or "scheduler" in ct or "t8" in ct):
                try:
                    ins["steps"] = int(steps)
                except Exception:
                    pass
        # 工作流专属参数覆盖（分辨率像素量 / 画幅枚举 / 二采倍率 / 低清比例 / 低清步数 / 参考图尺寸等）
        for item in params.get("graphSets") or []:
            if isinstance(item, dict) and item.get("target"):
                _set_target(g, item["target"], item.get("value"))
    except Exception:
        pass
    # prompt / negative
    if params.get("prompt"):
        for t in _targets(m, "prompt"):
            _set_target(g, t, params["prompt"])
    if params.get("negative"):
        for k in ("negative", "negative_prompt"):
            for t in _targets(m, k):
                _set_target(g, t, params["negative"])
    # seed
    seed = params.get("seed")
    if seed in (None, ""):
        seed = random.randint(0, 2**31 - 1)
    for t in _targets(m, "seed"):
        _set_target(g, t, int(seed))
    # aspect / width / height
    aspect = params.get("aspect") or ""
    w, h = ASPECT_SIZES.get(aspect, (1024, 1024))
    if params.get("width"):
        w = int(params["width"])
    if params.get("height"):
        h = int(params["height"])
    if aspect:
        aspects = e.get("aspects") or {}
        if m.get("aspect") and aspect in aspects:
            for t in _targets(m, "aspect"):
                _set_target(g, t, aspects[aspect])
        if m.get("width") and m.get("height") and aspect not in aspects:
            pass
    if m.get("width") and m.get("height"):
        wsc = float(e.get("lowresScale") or 1)
        ww2, hh2 = int(round(w * wsc)), int(round(h * wsc))
        if not m.get("aspect") or not aspect:
            for t in _targets(m, "width"):
                _set_target(g, t, ww2)
            for t in _targets(m, "height"):
                _set_target(g, t, hh2)
        elif aspects.get(aspect):
            for t in _targets(m, "width"):
                _set_target(g, t, ww2)
            for t in _targets(m, "height"):
                _set_target(g, t, hh2)
    # seconds / duration
    secs = params.get("seconds")
    if secs not in (None, ""):
        secs = float(secs)
        if e.get("secondsToFrames"):
            _fps = float(e["secondsToFrames"])
            _n8 = max(1, int(round((secs * _fps - 1.0) / 8.0)))
            secs = 8 * _n8 + 1
        elif secs == int(secs):
            secs = int(secs)
        for k in ("seconds", "duration"):
            for t in _targets(m, k):
                _set_target(g, t, secs)
    # reference images -> LoadImage nodes
    imgs = uploaded or []
    img_slots = _targets(m, "images")
    used_slots = 0
    for i, t in enumerate(img_slots):
        if i < len(imgs):
            _set_target(g, t, imgs[i])
            used_slots += 1
        else:
            nid = t.split(":", 1)[0]
            g.pop(nid, None)
    # reference audios -> LoadAudio nodes（零样本配音/参考音频）
    auds = audios_up or []
    aud_slots = _targets(m, "audios")
    for i, t in enumerate(aud_slots):
        if i < len(auds):
            _set_target(g, t, auds[i])
        else:
            nid = t.split(":", 1)[0]
            g.pop(nid, None)
    # reference videos -> LoadVideo（动作迁移 / 视频参考，如 VHS_LoadVideo.video）
    vids = videos_up or []
    vid_slots = _targets(m, "videos")
    for i, t in enumerate(vid_slots):
        if i < len(vids):
            _set_target(g, t, vids[i])
        else:
            nid = t.split(":", 1)[0]
            g.pop(nid, None)
    # prune dangling links（指向已删除的 LoadImage / LoadAudio / LoadVideo 等节点的引用）
    for _ in range(3):
        changed = False
        for nid, node in list(g.items()):
            ins = node.get("inputs") or {}
            for k, v in list(ins.items()):
                if isinstance(v, list) and len(v) == 2 and isinstance(v[0], str) and v[0] not in g:
                    del ins[k]
                    changed = True
        if not changed:
            break
    g = _bypass_sage_patches(g)
    return g


_SAGE_OK_CACHE = None


def _sage_patch_available():
    """与 KJNodes ltxv_nodes.py 完全一致地检测本机 sageattention 可用性（进程内只测一次）。"""
    global _SAGE_OK_CACHE
    if _SAGE_OK_CACHE is None:
        try:
            from sageattention.core import get_cuda_arch_versions
            _SAGE_OK_CACHE = bool(get_cuda_arch_versions())
        except Exception:
            _SAGE_OK_CACHE = False
    return _SAGE_OK_CACHE


def _bypass_sage_patches(g):
    """本机无可用 sageattention 时，把 KJNodes 实验性 SageAttentionPatch 节点做标准 MODEL 透传旁路，
    下游直接连接它的上游主模型，不改动工作流 JSON 原文件，画质逻辑不受影响。"""
    if _sage_patch_available():
        return g
    sids = [
        nid for nid, n in list(g.items())
        if isinstance(n, dict)
        and "SageAttentionPatch" in str(n.get("class_type") or "")
        and isinstance((n.get("inputs") or {}).get("model"), list)
        and len(n["inputs"]["model"]) == 2
    ]
    for nid in sids:
        if nid not in g:
            continue
        src = g[nid]["inputs"]["model"]
        sid_str = str(nid)
        for _k2, n2 in list(g.items()):
            if not isinstance(n2, dict):
                continue
            ins2 = n2.get("inputs") or {}
            for ik, iv in list(ins2.items()):
                if isinstance(iv, list) and len(iv) == 2 and str(iv[0]) == sid_str:
                    # 保留上游源节点 id 的原始字符串形态
                    ins2[ik] = [str(src[0]), src[1]]
        g.pop(nid, None)
    return g


async def _upload_image(data: bytes, filename: str):
    async with httpx.AsyncClient(timeout=60) as client:
        r = await client.post(_base() + "/upload/image", data={"overwrite": "true", "type": "input"},
                              files={"image": (filename, data, "application/octet-stream")})
        r.raise_for_status()
        return r.json().get("name") or filename


def _decode_images(project_id, images):
    """images: list of strings — /media/相对路径 或 data:image/...;base64,xxxx"""
    out = []
    if not images:
        return out
    if isinstance(images, str):
        images = [images]
    for i, s in enumerate(images):
        if not s:
            continue
        data = None
        ext = "png"
        if s.startswith("data:"):
            try:
                head, b64 = s.split(",", 1)
                ext = "jpg" if "jpeg" in head else "png"
                data = base64.b64decode(b64)
            except Exception:
                continue
        elif s.startswith("/media/"):
            # 仅允许读取素材目录内的真实文件（防路径穿越）
            try:
                base = os.path.realpath(os.path.join(db.DATA_DIR, "assets"))
                p = os.path.realpath(os.path.join(base, s[len("/media/"):]))
                ok = (p == base or p.startswith(base + os.sep)) and os.path.isfile(p)
            except Exception:
                ok, p = False, ""
            if ok:
                data = open(p, "rb").read()
                ext = os.path.splitext(p)[1].lstrip(".") or "png"
        if data:
            out.append((data, f"ai_{db.uid()}_{i}.{ext}", ext))
    return out


async def _upload_audio(data: bytes, filename: str):
    """上传参考音频到 ComfyUI input 目录（与前端上传音频一致，走 /upload/image 兼容接口）。"""
    async with httpx.AsyncClient(timeout=90) as client:
        r = await client.post(_base() + "/upload/image", data={"overwrite": "true", "type": "input"},
                              files={"image": (filename, data, "application/octet-stream")})
        r.raise_for_status()
        return r.json().get("name") or filename


def _decode_audios(project_id, audios):
    """audios: list of strings — /media/相对路径、素材库 asset id 或 data:audio/...;base64,xxxx"""
    out = []
    if not audios:
        return out
    if isinstance(audios, str):
        audios = [audios]
    for i, s in enumerate(audios):
        if not s or not isinstance(s, str):
            continue
        data = None
        ext = "mp3"
        if s.startswith("data:"):
            try:
                head, b64 = s.split(",", 1)
                ext = "wav" if "wav" in head else ("m4a" if "mp4" in head or "m4a" in head else "mp3")
                data = base64.b64decode(b64)
            except Exception:
                continue
        elif s.startswith("/media/"):
            try:
                base = os.path.realpath(os.path.join(db.DATA_DIR, "assets"))
                p = os.path.realpath(os.path.join(base, s[len("/media/"):]))
                ok = (p == base or p.startswith(base + os.sep)) and os.path.isfile(p)
            except Exception:
                ok, p = False, ""
            if ok:
                data = open(p, "rb").read()
                ext = os.path.splitext(p)[1].lstrip(".").lower() or "mp3"
        else:
            # 素材库 asset id
            try:
                a = db.one("SELECT path FROM assets WHERE id=?", (s,)) or {}
                rel = str(a.get("path") or "").strip()
                if rel:
                    base = os.path.realpath(os.path.join(db.DATA_DIR, "assets"))
                    p = os.path.realpath(os.path.join(base, rel))
                    if (p == base or p.startswith(base + os.sep)) and os.path.isfile(p):
                        data = open(p, "rb").read()
                        ext = os.path.splitext(p)[1].lstrip(".").lower() or "mp3"
            except Exception:
                pass
        if data:
            out.append((data, f"ai_aud_{db.uid()}_{i}.{ext}", ext))
    return out


def _decode_videos(project_id, videos):
    """videos: list of strings — /media/相对路径、素材库 asset id 或 data:video/...;base64,xxxx"""
    out = []
    if not videos:
        return out
    if isinstance(videos, str):
        videos = [videos]
    for i, s in enumerate(videos):
        if not s or not isinstance(s, str):
            continue
        data = None
        ext = "mp4"
        if s.startswith("data:"):
            try:
                head, b64 = s.split(",", 1)
                ext = "webm" if "webm" in head else ("mov" if "quicktime" in head else "mp4")
                data = base64.b64decode(b64)
            except Exception:
                continue
        elif s.startswith("/media/"):
            try:
                base = os.path.realpath(os.path.join(db.DATA_DIR, "assets"))
                p = os.path.realpath(os.path.join(base, s[len("/media/"):]))
                ok = (p == base or p.startswith(base + os.sep)) and os.path.isfile(p)
            except Exception:
                ok, p = False, ""
            if ok:
                data = open(p, "rb").read()
                ext = os.path.splitext(p)[1].lstrip(".").lower() or "mp4"
        else:
            # 素材库 asset id
            try:
                a = db.one("SELECT path FROM assets WHERE id=?", (s,)) or {}
                rel = str(a.get("path") or "").strip()
                if rel:
                    base = os.path.realpath(os.path.join(db.DATA_DIR, "assets"))
                    p = os.path.realpath(os.path.join(base, rel))
                    if (p == base or p.startswith(base + os.sep)) and os.path.isfile(p):
                        data = open(p, "rb").read()
                        ext = os.path.splitext(p)[1].lstrip(".").lower() or "mp4"
            except Exception:
                pass
        if data:
            out.append((data, f"ai_vid_{db.uid()}_{i}.{ext}", ext))
    return out


def _classify_outputs(outputs):
    """yield (kind, filename, subfolder, type)"""
    res = []
    for node_out in outputs.values():
        if not isinstance(node_out, dict):
            continue
        for key, lst in node_out.items():
            if not isinstance(lst, list):
                continue
            for item in lst:
                if not isinstance(item, dict) or "filename" not in item:
                    continue
                fn = item.get("filename", "")
                low = fn.lower()
                if key == "audio":
                    kind = "audio"
                elif key == "images":
                    _meta = (item.get("metadata") or {}) if isinstance(item, dict) else {}
                    _item_kind = str(_meta.get("kind") or item.get("kind") or "").lower()
                    kind = "video" if (_item_kind == "video" or low.endswith((".mp4", ".webm", ".mov", ".mkv")) or bool(item.get("animated"))) else "image"
                elif key == "video":
                    kind = "video"
                elif key == "gifs":
                    kind = "video" if low.endswith((".mp4", ".webm", ".mov")) else "image"
                else:
                    kind = "image" if low.endswith((".png", ".jpg", ".jpeg", ".webp")) else "video" if low.endswith((".mp4", ".webm")) else "audio"
                res.append((kind, fn, item.get("subfolder", ""), item.get("type", "output")))
    return res


async def _run_workflow_once(task_id, wid, project_id, params, raise_on_error=False):
    from . import main as appmain  # reuse task/asset helpers
    from . import dispatch as _dispatch
    token = None
    try:
        e, g = load_entry(wid)
        if not e or not g:
            raise RuntimeError("工作流不存在")
        g = copy.deepcopy(g)
        uploaded = []
        for data, fname, _ext in _decode_images(project_id, params.get("images")):
            uploaded.append(await _upload_image(data, fname))
        audios_up = []
        for data, fname, _ext in _decode_audios(project_id, params.get("audios")):
            audios_up.append(await _upload_audio(data, fname))
        videos_up = []
        for data, fname, _ext in _decode_videos(project_id, params.get("videos")):
            videos_up.append(await _upload_audio(data, fname))
        g = _apply(g, e, params, uploaded, audios_up, videos_up)
        # 工作流包 graph.api.json 顶层可能附带 _api_config 等参数面板元数据（无 class_type），
        # 它不是执行节点且不被任何节点引用，提交 ComfyUI /prompt 前必须剥掉，否则 missing_node_type 拒单。
        g = {k: v for k, v in g.items() if isinstance(v, dict) and v.get("class_type")}
        # 调度闸门：暂停派发 / 并发上限 / 优先级排队；拿到槽位后才真正提交给 ComfyUI
        token = await _dispatch.acquire(_dispatch.classify_workflow(wid, e), task_id)
        appmain.update_task(task_id, status="running", progress=15)
        base = _base()
        async with httpx.AsyncClient(timeout=30) as client:
            try:
                from . import config as _cfg
                async with httpx.AsyncClient(timeout=3) as _uc:
                    await _uc.post(_cfg.LOCAL_AI_BASE + "/unload")
            except Exception:
                pass
            r = await client.post(base + "/prompt", json={"prompt": g, "client_id": "aistudio"})
            if r.status_code >= 400:
                raise RuntimeError(f"ComfyUI 拒绝任务: {r.text[:300]}")
            pid = r.json().get("prompt_id")
            if task_id:
                _TASK_PROMPTS[task_id] = pid
        deadline = time.time() + 1800
        _last_db_prog = 15
        _poll_i = 0
        while time.time() < deadline:
            if task_id and task_id in _CANCELLED:
                raise asyncio.CancelledError("manual stop")
            await asyncio.sleep(2)
            _poll_i += 1
            if task_id and _poll_i % 2 == 1:
                try:
                    from . import comfy as _cfm
                    _rec_p = (_cfm._PROG_BY_PID or {}).get(pid) or {}
                    _pv_p, _mx_p = int(_rec_p.get("progress") or 0), int(_rec_p.get("max") or 0)
                    if _mx_p >= 2 and _pv_p >= 0:
                        _calc_p = int(18 + min(1.0, _pv_p / float(_mx_p)) * 70)
                    elif _rec_p.get("node"):
                        _calc_p = max(_last_db_prog, 17)
                    else:
                        _calc_p = _last_db_prog
                    if abs(_calc_p - _last_db_prog) >= 3:
                        _last_db_prog = _calc_p
                        appmain.update_task(task_id, progress=_calc_p)
                except Exception:
                    pass
            async with httpx.AsyncClient(timeout=30) as client:
                r = await client.get(f"{base}/history/{pid}")
                h = r.json() if r.status_code == 200 else {}
            if pid not in h:
                continue
            entry = h[pid]
            st = entry.get("status", {})
            if st.get("status_str") == "error":
                _msgs = st.get("messages") or []
                _errs = []
                for _m in _msgs:
                    if isinstance(_m, (list, tuple)) and len(_m) >= 2 and _m[0] == "execution_error" and isinstance(_m[1], dict):
                        _ed = _m[1]
                        _errs.append("%s: %s" % (_ed.get("node_type") or _ed.get("node_id") or "节点", str(_ed.get("exception_message") or _ed.get("exception_type") or "")[:240]))
                raise RuntimeError("ComfyUI 执行失败" + ("（" + "；".join(_errs[:2]) + "）" if _errs else "（看 comfy.log）"))
            outs = _classify_outputs(entry.get("outputs") or {})
            if not outs:
                raise RuntimeError("工作流完成但没有输出文件")
            assets = []
            async with httpx.AsyncClient(timeout=120) as client:
                for i, (kind, fn, sub, typ) in enumerate(outs):
                    rr = await client.get(base + "/view", params={"filename": fn, "subfolder": sub, "type": typ})
                    if rr.status_code != 200:
                        continue
                    ext = os.path.splitext(fn)[1].lstrip(".") or ("png" if kind == "image" else "mp4" if kind == "video" else "mp3")
                    rel = os.path.join(project_id or "common", f"{task_id}_{i}.{ext}")
                    full = os.path.join(appmain.ASSET_DIR, rel)
                    os.makedirs(os.path.dirname(full), exist_ok=True)
                    with open(full, "wb") as f:
                        f.write(rr.content)
                    aid = appmain.add_asset(project_id, kind, fn, rel, params.get("prompt") or "", {"workflow": wid, "task_id": task_id})
                    assets.append({"id": aid, "kind": kind, "url": "/media/" + rel})
            result = {"assets": assets}
            if any(a.get("kind") == "video" for a in assets):
                try:
                    appmain.update_task(task_id, progress=80)
                    from . import postproc
                    pp = await postproc.interpolate_assets(task_id, project_id, assets, params.get("prompt") or "")
                    if pp.get("assets"):
                        assets.extend(pp["assets"])
                        result["postproc"] = {"algo": pp.get("algo"), "x": pp.get("x")}
                    if pp.get("error"):
                        result["postproc_error"] = pp["error"]
                except Exception as ex:
                    result["postproc_error"] = str(ex)[:200]
            # 视频工坊后处理：成片超分（FlashVSR 2×） + 原生音频（静音去音轨）
            _st = params.get("studio") if isinstance(params.get("studio"), dict) else {}
            _up_opt = str(params.get("upscale") or _st.get("upscale") or "").strip().lower()
            _aud_mode = str(params.get("audioMode") or _st.get("audioMode") or "").strip().lower()
            try:
                from . import video_post as _vpost
                if _up_opt in ("2x", "2", "on", "true") and any(a.get("kind") == "video" and a.get("url") for a in assets):
                    appmain.update_task(task_id, progress=85)
                    base_video = next((a for a in assets if a.get("kind") == "video" and a.get("url")), None)
                    srcp = os.path.join(appmain.ASSET_DIR, base_video["url"].replace("/media/", "")) if base_video else ""
                    if srcp and os.path.isfile(srcp):
                        try:
                            up = await _vpost.upscale_video(srcp, base_url=_base(), task_id=task_id, scale=2)
                            ext = up.get("ext") or "mp4"
                            rel_u = os.path.join(project_id or "common", f"{task_id}_upscaled.{ext}")
                            full_u = os.path.join(appmain.ASSET_DIR, rel_u)
                            os.makedirs(os.path.dirname(full_u), exist_ok=True)
                            with open(full_u, "wb") as f:
                                f.write(up["content"])
                            aid_u = appmain.add_asset(project_id, "video", f"超分_2x_{task_id[:6]}.{ext}", rel_u, params.get("prompt") or "",
                                                      {"workflow": wid, "task_id": task_id, "upscaled": True, "source_asset": base_video.get("id"), "scale": 2, "engine": "SeedVR2-3B"})
                            assets.append({"id": aid_u, "kind": "video", "url": "/media/" + rel_u, "upscaled": True})
                            result["upscale"] = {"asset_id": aid_u, "url": "/media/" + rel_u, "scale": 2}
                        except Exception as ex:
                            result["upscale_error"] = str(ex)[:300]
                if _aud_mode in ("mute", "off", "none", "silent"):
                    for a in assets:
                        if a.get("kind") == "video" and a.get("url"):
                            fp = os.path.join(appmain.ASSET_DIR, a["url"].replace("/media/", ""))
                            if os.path.isfile(fp):
                                try:
                                    _vpost.strip_audio(fp)
                                except Exception:
                                    pass
            except Exception as ex:
                result["postproc2_error"] = str(ex)[:200]
            appmain.update_task(task_id, status="done", progress=100, result=json.dumps(result, ensure_ascii=False))
            if token:
                await _dispatch.release(token)
                token = None
            return
        raise RuntimeError("工作流执行超时")
    except asyncio.CancelledError:
        if token:
            await _dispatch.release(token)
            token = None
        raise
    except Exception as ex:
        if token:
            await _dispatch.release(token)
            token = None
        from . import main as appmain
        if task_id and task_id in _CANCELLED:
            appmain.update_task(task_id, status="cancelled", progress=100, error="已手动停止")
        else:
            appmain.update_task(task_id, status="failed", error=str(ex)[:500])
        if raise_on_error:
            raise
    finally:
        if task_id:
            _TASK_PROMPTS.pop(task_id, None)


_OOM_PATTERNS = ("out of memory", "allocation on device", "cuda oom", "torch.outofmemoryerror", "cuda out of memory")


def _is_oom_err(msg):
    low = str(msg or "").lower()
    return any(p in low for p in _OOM_PATTERNS)


def _oom_degrade_params(params, attempt):
    """OOM 自动省显存重试参数：保持时长 seconds 不变，仅降低采样像素量 megapixels 并将二采放大倍率降为 1.0。"""
    import copy as _cp
    p2 = _cp.deepcopy(params or {})
    factor = 0.62 if attempt == 1 else 0.42
    gs = p2.get("graphSets")
    if not isinstance(gs, list):
        gs = []
    gs = [dict(x) for x in gs if isinstance(x, dict) and x.get("target")]
    has_mp = False
    for item in gs:
        t = str(item.get("target") or "")
        if t.endswith(":megapixels"):
            try:
                cur = float(item.get("value") or 0.4)
            except Exception:
                cur = 0.4
            item["value"] = round(max(0.12, cur * factor), 3)
            has_mp = True
    # 若原 graphSets 没有 megapixels 项，从原图默认值补一项（通过 chain/entry 常见 ResolutionSelector 兜底）
    try:
        from . import model_catalog as _mc
        wid_m = str(p2.get("workflowId") or "")
        wm = (_mc.workflow_models().get(wid_m) or {}) if wid_m else {}
        chain = ((wm.get("resolution") or {}).get("chain") or {})
        ct = chain.get("target") if chain.get("kind") == "scale" else None
        if ct:
            found_ct = False
            for item in gs:
                if item.get("target") == ct:
                    item["value"] = 1.0
                    found_ct = True
            if not found_ct:
                gs.append({"target": ct, "value": 1.0})
        # 若原 graphSets 缺 megapixels 但有 resNode，补默认像素量再乘系数
        rn = (wm.get("resolution") or {}).get("resNode")
        if rn and not has_mp:
            gs.append({"target": "%s:megapixels" % rn, "value": round(0.4 * factor, 3)})
    except Exception:
        pass
    p2["graphSets"] = gs
    return p2


async def run_workflow(task_id, wid, project_id, params, raise_on_error=False):
    """外层包装：遇到 ComfyUI 显存 OOM 时自动卸载显存缓存、保持时长不变并降低清采样像素量重试（最多重试 2 次）。"""
    cur = dict(params or {})
    cur.setdefault("workflowId", wid)
    for attempt in range(3):
        if task_id and task_id in _CANCELLED:
            raise asyncio.CancelledError("manual stop")
        try:
            if attempt > 0:
                try:
                    async with httpx.AsyncClient(timeout=10) as _fc:
                        await _fc.post(_base() + "/free", json={"unload_models": True, "free_memory": True})
                except Exception:
                    pass
                try:
                    from . import config as _cfg
                    async with httpx.AsyncClient(timeout=5) as _uc:
                        await _uc.post(_cfg.LOCAL_AI_BASE + "/unload")
                except Exception:
                    pass
                try:
                    from . import main as _am
                    _am.update_task(task_id, status="running", progress=15)
                except Exception:
                    pass
            return await _run_workflow_once(task_id, wid, project_id, cur, raise_on_error=True)
        except asyncio.CancelledError:
            raise
        except Exception as ex:
            if attempt < 2 and _is_oom_err(str(ex)):
                cur = _oom_degrade_params(params, attempt + 1)
                if "workflowId" not in cur:
                    cur["workflowId"] = wid
                continue
            if raise_on_error:
                raise
            # raise_on_error=False 的调用方：内部 _run_workflow_once 已把任务标 failed，这里保持返回 None
            return None

