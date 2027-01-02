import asyncio, base64, json, os, time, uuid
import httpx

from . import db

# ComfyUI 实时预览（生成中的 latent 预览图 + 进度；由 _run 期间的 WebSocket 监听更新）
_LIVE = {"n": 0, "active": False, "image": "", "progress": 0, "progress_max": 0, "updated": 0.0, "node": ""}
_MON_TASK = None


def _live_clear():
    _LIVE["n"] = 0
    _LIVE["active"] = False
    _LIVE["image"] = ""
    _LIVE["progress"] = 0
    _LIVE["progress_max"] = 0
    _LIVE["node"] = ""


def _graph_kind_desc(g):
    kind, desc = "image", ""
    if not isinstance(g, dict):
        return kind, desc
    for _, nd in g.items():
        if not isinstance(nd, dict):
            continue
        ct = str(nd.get("class_type") or "").lower()
        ins = nd.get("inputs") or {}
        if any(k in ct for k in ("video", "h3", "minimax", "wan", "ltx")) and "vae" not in ct and "text" not in ct:
            kind = "video"
        elif any(k in ct for k in ("audio", "tts", "music", "song", "ace")) and kind != "video":
            kind = "audio"
        if not desc:
            for key in ("prompt", "text", "positive", "positive_prompt"):
                v = ins.get(key)
                if isinstance(v, str) and len(v.strip()) >= 4 and not v.strip().startswith("{"):
                    desc = v.strip()
                    break
    return kind, desc[:80]


async def _live_monitor_loop():
    """常驻监听 aistudio 客户端的 ComfyUI WebSocket（覆盖 workflows.py 提交的视频/图像/音频工作流）。"""
    import asyncio as _a
    try:
        import websockets
    except Exception:
        return
    while True:
        try:
            base = _base()
            url = (base.replace("https://", "wss://").replace("http://", "ws://")) + "/ws?clientId=aistudio"
            async with websockets.connect(url, max_size=16 * 1024 * 1024, open_timeout=5) as ws:
                while True:
                    try:
                        msg = await _a.wait_for(ws.recv(), timeout=15)
                    except _a.TimeoutError:
                        continue
                    try:
                        if isinstance(msg, (bytes, bytearray)):
                            if len(msg) > 8 and int.from_bytes(msg[:4], "big") == 1:
                                _LIVE["image"] = "data:image/jpeg;base64," + base64.b64encode(bytes(msg[4:])).decode("ascii")
                                _LIVE["active"] = True
                                _LIVE["updated"] = time.time()
                            continue
                        m = json.loads(msg)
                        tp = m.get("type")
                        d = m.get("data") or {}
                        if tp == "progress":
                            _LIVE["progress"] = int(d.get("value") or 0)
                            _LIVE["progress_max"] = int(d.get("max") or 0)
                            _LIVE["active"] = True
                            _LIVE["updated"] = time.time()
                        elif tp == "progress_state":
                            nodes = d.get("nodes") or {}
                            for _, nv in nodes.items():
                                if isinstance(nv, dict) and nv.get("max"):
                                    _LIVE["progress"] = int(nv.get("value") or 0)
                                    _LIVE["progress_max"] = int(nv.get("max") or 0)
                                    _LIVE["active"] = True
                                    _LIVE["updated"] = time.time()
                                    break
                        elif tp == "executing":
                            _LIVE["node"] = str(d.get("node") or "")
                            if d.get("node") is not None:
                                _LIVE["active"] = True
                            _LIVE["updated"] = time.time()
                        elif tp == "execution_start":
                            _LIVE["progress"] = 0
                            _LIVE["progress_max"] = 0
                            _LIVE["active"] = True
                            _LIVE["updated"] = time.time()
                    except Exception:
                        pass
        except Exception:
            pass
        try:
            await _a.sleep(3)
        except Exception:
            return


def start_live_monitor():
    import asyncio
    global _MON_TASK
    try:
        if _MON_TASK is None or _MON_TASK.done():
            _MON_TASK = asyncio.create_task(_live_monitor_loop())
    except Exception:
        pass


def live_state():
    # 始终以 ComfyUI 真实队列为兜底准绳：只要队列里有运行/排队任务就保持激活（覆盖 workflows.py 等所有提交路径）
    q_ok, running_n, pending_n, cur_item = False, 0, 0, None
    try:
        r = httpx.get(_base() + "/queue", timeout=1.0)
        if r.status_code == 200:
            q_ok = True
            j = r.json() or {}
            run_list = j.get("queue_running") or []
            pend_list = j.get("queue_pending") or []
            running_n, pending_n = len(run_list), len(pend_list)
            if run_list:
                cur_item = run_list[0]
            elif pend_list:
                cur_item = pend_list[0]
    except Exception:
        pass

    if q_ok:
        if running_n + pending_n <= 0:
            if time.time() - float(_LIVE.get("updated") or 0) > 6:
                _live_clear()
        else:
            _LIVE["active"] = True
            _LIVE["updated"] = time.time()

    active = bool(_LIVE.get("active"))
    kind, desc = "", ""
    if active and cur_item is not None:
        try:
            graph = cur_item[2] if len(cur_item) > 2 else {}
            kind, desc = _graph_kind_desc(graph)
        except Exception:
            pass
    return {"active": active, "image": _LIVE.get("image") or "",
            "progress": int(_LIVE.get("progress") or 0), "progress_max": int(_LIVE.get("progress_max") or 0),
            "node": _LIVE.get("node") or "", "kind": kind, "desc": desc,
            "running_count": running_n, "pending_count": pending_n,
            "updated": _LIVE.get("updated") or 0}


async def _ws_listen(client_id, stop_evt):
    """监听 ComfyUI WebSocket：type=1 二进制帧为预览图（4 字节头部 + JPEG），文本 progress 为进度。"""
    try:
        import websockets
        base = _base()
        url = (base.replace("https://", "wss://").replace("http://", "ws://")) + "/ws?clientId=" + client_id
        async with websockets.connect(url, max_size=16 * 1024 * 1024, open_timeout=5) as ws:
            while not stop_evt.is_set():
                try:
                    msg = await asyncio.wait_for(ws.recv(), timeout=0.4)
                except asyncio.TimeoutError:
                    continue
                if isinstance(msg, (bytes, bytearray)):
                    if len(msg) > 8 and int.from_bytes(msg[:4], "big") == 1:
                        _LIVE["image"] = "data:image/jpeg;base64," + base64.b64encode(bytes(msg[4:])).decode("ascii")
                        _LIVE["updated"] = time.time()
                else:
                    try:
                        m = json.loads(msg)
                        if m.get("type") == "progress":
                            d = m.get("data") or {}
                            _LIVE["progress"] = int(d.get("value") or 0)
                            _LIVE["progress_max"] = int(d.get("max") or 0)
                            _LIVE["updated"] = time.time()
                        elif m.get("type") == "executing" and (m.get("data") or {}).get("node") is None:
                            _LIVE["progress"] = _LIVE.get("progress_max") or _LIVE.get("progress") or 0
                        elif m.get("type") in ("execution_error", "execution_interrupted", "execution_success"):
                            # 任务出错 / 中断 / 完成：立即结束当前预览（后续有任务时重新累计）
                            if int(_LIVE.get("n") or 0) <= 1:
                                _live_clear()
                            else:
                                _LIVE["image"] = ""
                                _LIVE["progress"] = 0
                                _LIVE["progress_max"] = 0
                            _LIVE["updated"] = time.time()
                    except Exception:
                        pass
    except asyncio.CancelledError:
        raise
    except Exception:
        pass


def _cfg():
    return db.get_setting("comfyui", {}) or {}


def _base():
    return (_cfg().get("url") or "http://127.0.0.1:6008").rstrip("/")


def _checkpoint_workflow(ckpt, prompt, negative, width, height, steps, cfg_s, seed):
    return {
        "3": {"class_type": "KSampler", "inputs": {
            "seed": seed, "steps": steps, "cfg": cfg_s, "sampler_name": "euler", "scheduler": "simple",
            "denoise": 1, "model": ["4", 0], "positive": ["6", 0], "negative": ["7", 0], "latent_image": ["5", 0]}},
        "4": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": ckpt}},
        "5": {"class_type": "EmptyLatentImage", "inputs": {"width": width, "height": height, "batch_size": 1}},
        "6": {"class_type": "CLIPTextEncode", "inputs": {"text": prompt, "clip": ["4", 1]}},
        "7": {"class_type": "CLIPTextEncode", "inputs": {"text": negative, "clip": ["4", 1]}},
        "8": {"class_type": "VAEDecode", "inputs": {"samples": ["3", 0], "vae": ["4", 2]}},
        "9": {"class_type": "SaveImage", "inputs": {"filename_prefix": "aistudio", "images": ["8", 0]}},
    }


def _qwen_workflow(c, prompt, negative, width, height, steps, cfg_s, seed, image_name=None, denoise=1.0):
    wf = {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": c.get("unet"), "weight_dtype": "default"}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": c.get("clip"), "type": "qwen_image"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": c.get("vae")}},
        "4": {"class_type": "CLIPTextEncode", "inputs": {"text": prompt, "clip": ["2", 0]}},
        "5": {"class_type": "CLIPTextEncode", "inputs": {"text": negative or "", "clip": ["2", 0]}},
        "7": {"class_type": "KSampler", "inputs": {
            "seed": seed, "steps": steps, "cfg": cfg_s,
            "sampler_name": c.get("sampler") or "euler", "scheduler": c.get("scheduler") or "simple",
            "denoise": float(denoise), "model": ["1", 0], "positive": ["4", 0], "negative": ["5", 0]}},
        "8": {"class_type": "VAEDecode", "inputs": {"samples": ["7", 0], "vae": ["3", 0]}},
        "9": {"class_type": "SaveImage", "inputs": {"filename_prefix": "aistudio", "images": ["8", 0]}},
    }
    if image_name:
        # 图生图：LoadImage -> 缩放到目标尺寸 -> VAEEncode 作为 latent
        wf["11"] = {"class_type": "LoadImage", "inputs": {"image": image_name}}
        wf["12"] = {"class_type": "ImageScale", "inputs": {
            "image": ["11", 0], "upscale_method": "lanczos", "width": width, "height": height, "crop": "center"}}
        wf["13"] = {"class_type": "VAEEncode", "inputs": {"pixels": ["12", 0], "vae": ["3", 0]}}
        wf["7"]["inputs"]["latent_image"] = ["13", 0]
    else:
        wf["6"] = {"class_type": "EmptySD3LatentImage", "inputs": {"width": width, "height": height, "batch_size": 1}}
        wf["7"]["inputs"]["latent_image"] = ["6", 0]
    lora = (c.get("lora") or "").strip()
    if lora:
        wf["10"] = {"class_type": "LoraLoaderModelOnly", "inputs": {
            "model": ["1", 0], "lora_name": lora, "strength_model": float(c.get("lora_strength") or 1.0)}}
        wf["7"]["inputs"]["model"] = ["10", 0]
    return wf


def _remove_input(name):
    try:
        p = os.path.join(os.environ.get("COMFYUI_INPUT_DIR") or "/opt/ComfyUI/input", os.path.basename(name or ""))
        if name and os.path.isfile(p):
            os.remove(p)
    except Exception:
        pass


async def upload_image(data: bytes, filename: str):
    async with httpx.AsyncClient(timeout=60) as client:
        r = await client.post(_base() + "/upload/image", data={"overwrite": "true", "type": "input"},
                              files={"image": (filename, data, "application/octet-stream")})
        if r.status_code >= 400:
            raise RuntimeError(f"上传参考图失败: {r.text[:200]}")
        return r.json().get("name") or filename


async def _run(wf, kind="image", task_id=""):
    from . import dispatch as _dispatch
    token = await _dispatch.acquire(kind, task_id)
    client_id = "aistudio-" + uuid.uuid4().hex[:10]
    stop_evt = asyncio.Event()
    ws_task = asyncio.create_task(_ws_listen(client_id, stop_evt))
    _LIVE["n"] = int(_LIVE.get("n") or 0) + 1
    _LIVE["active"] = True
    _LIVE["image"] = ""
    _LIVE["progress"] = 0
    _LIVE["progress_max"] = 0
    _LIVE["updated"] = time.time()
    try:
        # 提交 ComfyUI 前主动释放本机模型显存，避免同时占用导致 OOM
        try:
            from . import config as _cfg
            async with httpx.AsyncClient(timeout=3) as _c:
                await _c.post(_cfg.LOCAL_AI_BASE + "/unload")
        except Exception:
            pass
        base = _base()
        async with httpx.AsyncClient(timeout=30) as client:
            r = await client.post(base + "/prompt", json={"prompt": wf, "client_id": client_id})
            if r.status_code >= 400:
                raise RuntimeError(f"ComfyUI 拒绝任务: {r.text[:300]}")
            pid = r.json().get("prompt_id")
        deadline = time.time() + 1200
        while time.time() < deadline:
            await asyncio.sleep(1.5)
            async with httpx.AsyncClient(timeout=30) as client:
                r = await client.get(f"{base}/history/{pid}")
                h = r.json() if r.status_code == 200 else {}
            if pid in h:
                entry = h[pid]
                if entry.get("status", {}).get("status_str") == "error":
                    raise RuntimeError("ComfyUI 执行失败（查看日志 /opt/aistudio/logs/comfy.log）")
                for node in (entry.get("outputs") or {}).values():
                    imgs = node.get("images") or []
                    if imgs:
                        im = imgs[0]
                        async with httpx.AsyncClient(timeout=60) as client:
                            rr = await client.get(base + "/view", params={
                                "filename": im.get("filename"), "subfolder": im.get("subfolder", ""), "type": im.get("type", "output")})
                            if rr.status_code == 200:
                                return rr.content
                        raise RuntimeError("ComfyUI 输出文件读取失败")
                raise RuntimeError("ComfyUI 任务完成但没有图片输出")
        raise RuntimeError("ComfyUI 生成超时")
    finally:
        stop_evt.set()
        try:
            ws_task.cancel()
        except Exception:
            pass
        _LIVE["n"] = max(0, int(_LIVE.get("n") or 0) - 1)
        _LIVE["active"] = _LIVE["n"] > 0
        if not _LIVE["active"]:
            _LIVE["image"] = ""
            _LIVE["progress"] = 0
            _LIVE["progress_max"] = 0
        await _dispatch.release(token)


def _pick_mode(c, model=None):
    """返回 (mode, cfg)：model 可显式覆盖本机模型（qwen / ckpt:<checkpoint 文件名>）。"""
    mode = c.get("mode") or "qwen_image"
    cc = dict(c)
    m = (model or "").strip()
    if m.startswith("ckpt:"):
        mode = "checkpoint"
        cc["checkpoint"] = m[5:].strip()
    elif m in ("qwen", "qwen_image"):
        mode = "qwen_image"
    return mode, cc


async def txt2img(prompt: str, negative: str = "", width: int = 1024, height: int = 1024,
                  steps: int | None = None, cfg: float | None = None, seed: int | None = None,
                  lora: str | None = None, model: str | None = None):
    c = _cfg()
    mode, c = _pick_mode(c, model)
    if mode == "checkpoint":
        if not c.get("checkpoint"):
            raise RuntimeError("未配置 ComfyUI 底模（checkpoint），请到 设置 → 本地模型 填写")
        wf = _checkpoint_workflow(c["checkpoint"], prompt, negative, width, height,
                                  int(steps or c.get("steps") or 30), float(cfg or c.get("cfg") or 7.0),
                                  int(seed if seed is not None else time.time()) % (2**31))
    else:
        cc = dict(c)
        if lora is not None:
            cc["lora"] = lora
        wf = _qwen_workflow(cc, prompt, negative, width, height,
                            int(steps or c.get("steps") or 30), float(cfg or cc.get("cfg") or 3.0),
                            int(seed if seed is not None else time.time()) % (2**31))
    return await _run(wf)


async def img2img(prompt: str, negative: str = "", image_bytes: bytes | None = None, filename: str = "ref.png",
                  width: int = 1024, height: int = 1024, steps: int | None = None, cfg: float | None = None,
                  seed: int | None = None, denoise: float = 0.65, lora: str | None = None, model: str | None = None):
    c = _cfg()
    if not image_bytes:
        raise RuntimeError("缺少参考图")
    image_name = await upload_image(image_bytes, filename)
    mode, cc = _pick_mode(c, model)
    if lora is not None:
        cc["lora"] = lora
    wf = _qwen_workflow(cc, prompt, negative, width, height,
                        int(steps or c.get("steps") or 30), float(cfg or c.get("cfg") or 3.0),
                        int(seed if seed is not None else time.time()) % (2**31),
                        image_name=image_name, denoise=denoise)
    try:
        return await _run(wf)
    finally:
        _remove_input(image_name)
