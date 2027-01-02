import asyncio, base64, json, os, time, uuid
import httpx

from . import db

# ComfyUI 实时预览（生成中的 latent 预览图 + 进度；由 _run 期间的 WebSocket 监听更新）
_LIVE = {"n": 0, "active": False, "image": "", "progress": 0, "progress_max": 0, "updated": 0.0, "node": "", "prompt_id": ""}
_PROG_BY_PID = {}
_WS_STATS = {"connected": False, "last_msg": 0.0}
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
    """常驻监听 ComfyUI WebSocket：同时按 prompt_id 维护每个任务的实时渲染进度（步数、节点、阶段与预览图）。"""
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
                _WS_STATS["connected"] = True
                while True:
                    try:
                        msg = await _a.wait_for(ws.recv(), timeout=15)
                    except _a.TimeoutError:
                        continue
                    try:
                        _WS_STATS["last_msg"] = time.time()
                        if isinstance(msg, (bytes, bytearray)):
                            if len(msg) > 8 and int.from_bytes(msg[:4], "big") == 1:
                                _b64img = "data:image/jpeg;base64," + base64.b64encode(bytes(msg[4:])).decode("ascii")
                                _LIVE["image"] = _b64img
                                _LIVE["active"] = True
                                _LIVE["updated"] = time.time()
                                _cpid = _LIVE.get("prompt_id") or ""
                                if _cpid and _cpid in _PROG_BY_PID:
                                    _PROG_BY_PID[_cpid]["image"] = _b64img
                            continue
                        m = json.loads(msg)
                        tp = m.get("type")
                        d = m.get("data") or {}
                        _pid = str(d.get("prompt_id") or "") or str(_LIVE.get("prompt_id") or "")
                        if tp == "execution_start":
                            _pid = str(d.get("prompt_id") or "")
                            if _pid:
                                _LIVE["prompt_id"] = _pid
                                _PROG_BY_PID[_pid] = {"progress": 0, "max": 0, "node": "", "state": "running", "image": "", "updated": time.time()}
                        elif tp == "progress":
                            _LIVE["progress"] = int(d.get("value") or 0)
                            _LIVE["progress_max"] = int(d.get("max") or 0)
                            _LIVE["active"] = True
                            _LIVE["updated"] = time.time()
                            if _pid:
                                _r0 = _PROG_BY_PID.setdefault(_pid, {})
                                _r0.update({"progress": _LIVE["progress"], "max": _LIVE["progress_max"], "state": "running", "updated": time.time()})
                        elif tp == "progress_state":
                            nodes = d.get("nodes") or {}
                            for _, nv in nodes.items():
                                if isinstance(nv, dict) and nv.get("max") and int(nv.get("max") or 0) > 1:
                                    _LIVE["progress"] = int(nv.get("value") or 0)
                                    _LIVE["progress_max"] = int(nv.get("max") or 0)
                                    _LIVE["active"] = True
                                    _LIVE["updated"] = time.time()
                                    break
                            if _pid:
                                _r0 = _PROG_BY_PID.setdefault(_pid, {})
                                _r0.update({"progress": int(_LIVE.get("progress") or 0), "max": int(_LIVE.get("progress_max") or 0), "state": "running", "updated": time.time()})
                        elif tp == "executing":
                            _LIVE["node"] = str(d.get("node") or "")
                            if d.get("node") is not None:
                                _LIVE["active"] = True
                                if _pid:
                                    _LIVE["prompt_id"] = _pid
                                    _r0 = _PROG_BY_PID.setdefault(_pid, {})
                                    _old_node = _r0.get("node")
                                    _r0["node"] = str(d.get("node") or "")
                                    if _old_node != _r0["node"]:
                                        _r0["progress"] = 0
                                        _r0["max"] = 0
                                    _r0["state"] = "running"
                                    _r0["updated"] = time.time()
                            else:
                                if _pid and _pid in _PROG_BY_PID:
                                    _PROG_BY_PID[_pid]["state"] = "finishing"
                            _LIVE["updated"] = time.time()
                        elif tp in ("execution_success", "execution_error", "execution_interrupted"):
                            if _pid and _pid in _PROG_BY_PID:
                                _PROG_BY_PID[_pid]["state"] = "error" if tp in ("execution_error", "execution_interrupted") else "done"
                                _PROG_BY_PID[_pid]["image"] = ""
                                _PROG_BY_PID[_pid]["updated"] = time.time()
                            if _pid == _LIVE.get("prompt_id"):
                                _LIVE["image"] = ""
                        if len(_PROG_BY_PID) > 60:
                            _cut = time.time() - 180
                            for _k in list(_PROG_BY_PID.keys()):
                                if float(_PROG_BY_PID[_k].get("updated") or 0) < _cut:
                                    _PROG_BY_PID.pop(_k, None)
                    except Exception:
                        pass
        except Exception:
            pass
        _WS_STATS["connected"] = False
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


_STAGE_RULES = [
    (("ksampler", "samplercustom", "sampler", "sampling"), "采样渲染中"),
    (("checkpointloader", "unetloader", "vaeloader", "loraloader", "loader", "loadimage", "modelpatch", "modelload"), "加载模型与素材中"),
    (("textencode", "cliptextencode", "qwenimage21", "encode"), "编码提示词中"),
    (("vaedecode", "decode"), "解码生成画面中"),
    (("saveimage", "savevideo", "saveaudio", "vhs_", "preview", "output"), "保存输出文件中"),
    (("upscale", "seedvr", "flashvsr"), "超分放大处理中"),
    (("audio", "tts", "music"), "合成音频中"),
]


def _stage_for_class(ct: str) -> str:
    c = str(ct or "").lower()
    if not c:
        return "准备执行节点中"
    for keys, label in _STAGE_RULES:
        for k in keys:
            if k in c:
                return label
    return "执行模型节点中"


def live_state():
    q_ok, running_n, pending_n, cur_item = False, 0, 0, None
    run_list, pend_list = [], []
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

    task_progress = {}
    try:
        _run_pids = {}
        for _it in run_list:
            if isinstance(_it, (list, tuple)) and len(_it) > 2:
                _run_pids[str(_it[1])] = _it[2]
        _pend_pids = {}
        for _qi, _it in enumerate(pend_list):
            if isinstance(_it, (list, tuple)) and len(_it) > 1:
                _pend_pids[str(_it[1])] = _qi + 1
        _tmap = {}
        try:
            from . import workflows as _wfm
            _tmap = dict(_wfm._TASK_PROMPTS)
        except Exception:
            pass
        _rows = db.query("SELECT id, type, status, progress, payload FROM tasks WHERE status IN ('running','pending') ORDER BY created_at DESC LIMIT 40") or []
        _single_run_graph = next(iter(_run_pids.values())) if len(_run_pids) == 1 else None
        _single_run_pid = next(iter(_run_pids.keys())) if len(_run_pids) == 1 else None
        _run_tasks_cnt = sum(1 for r0 in _rows if r0.get("status") == "running")
        for _tr in _rows:
            _tid = str(_tr.get("id") or "")
            if not _tid:
                continue
            _st_db = str(_tr.get("status") or "")
            _tprog = int(_tr.get("progress") or 0)
            _tp_pl = db.jload(_tr.get("payload"), {}) or {}
            if _st_db == "pending":
                task_progress[_tid] = {"phase": "queue", "queue_pos": None, "pct": 0, "step": 0, "max_step": 0, "stage": "任务排队等待调度中", "image": ""}
                continue
            _pid = str(_tmap.get(_tid) or "")
            _entry = None
            if _pid and _pid in _pend_pids:
                _qpos = _pend_pids[_pid]
                task_progress[_tid] = {"phase": "queue", "queue_pos": _qpos, "pct": 0, "step": 0, "max_step": 0, "stage": f"渲染引擎排队中（第 {_qpos} 位）", "image": ""}
                continue
            if _pid and _pid in _run_pids:
                _entry = _run_pids[_pid]
            elif not _pid and _single_run_pid and _run_tasks_cnt == 1:
                _entry = _single_run_graph
            if _entry is not None:
                _eff_pid = _pid if _pid in _run_pids else (_single_run_pid or "")
                _rec = _PROG_BY_PID.get(_eff_pid) or {}
                _node_id = str(_rec.get("node") or (_LIVE.get("node") if _eff_pid == _LIVE.get("prompt_id") else "") or "")
                _ct = ""
                if isinstance(_entry, dict) and _node_id and isinstance(_entry.get(_node_id), dict):
                    _ct = str(_entry[_node_id].get("class_type") or "")
                _stage = _stage_for_class(_ct)
                _pv = int(_rec.get("progress") or 0)
                _pmx = int(_rec.get("max") or 0)
                _step, _mx = (_pv, _pmx) if _pmx >= 2 and _pv >= 0 else (0, 0)
                if _step:
                    _pct = max(22, min(92, int(25 + (_pv / max(1, _pmx)) * 65)))
                elif "解码" in _stage:
                    _pct = 94
                elif "保存" in _stage:
                    _pct = 97
                elif "加载" in _stage:
                    _pct = max(10, min(22, _tprog if 10 <= _tprog <= 22 else 14))
                elif "编码" in _stage:
                    _pct = 20
                else:
                    _pct = max(12, min(85, _tprog if 15 < _tprog < 90 else 16))
                _img = ""
                if _LIVE.get("image") and _LIVE.get("prompt_id") and _LIVE.get("prompt_id") == _eff_pid:
                    _img = _LIVE.get("image")
                elif _rec.get("image") and _rec.get("state") == "running":
                    _img = _rec.get("image")
                task_progress[_tid] = {"phase": "run", "queue_pos": 0, "pct": _pct, "step": _step, "max_step": _mx, "stage": _stage, "node_type": _ct[:40], "image": _img}
            else:
                _is_cloud = bool(_tp_pl.get("cloud") or _tp_pl.get("endpoint") == "cloud") if isinstance(_tp_pl, dict) else False
                if _tprog >= 75 or (not _pid and _tprog >= 20):
                    _pst = "视频后处理/超分/补帧中" if _tprog < 100 else "整理结果中"
                    task_progress[_tid] = {"phase": "post", "queue_pos": 0, "pct": max(_tprog, 85) if _tprog < 100 else 96, "step": 0, "max_step": 0, "stage": _pst, "image": ""}
                elif _is_cloud:
                    task_progress[_tid] = {"phase": "cloud", "queue_pos": 0, "pct": max(5, min(95, _tprog)), "step": 0, "max_step": 0, "stage": "云端模型渲染中", "image": ""}
                else:
                    task_progress[_tid] = {"phase": "submit", "queue_pos": 0, "pct": max(6, min(18, _tprog)), "step": 0, "max_step": 0, "stage": "提交渲染引擎与加载参数中", "image": ""}
    except Exception:
        pass

    return {"active": active, "image": _LIVE.get("image") or "",
            "progress": int(_LIVE.get("progress") or 0), "progress_max": int(_LIVE.get("progress_max") or 0),
            "node": _LIVE.get("node") or "", "kind": kind, "desc": desc,
            "running_count": running_n, "pending_count": pending_n,
            "ws_connected": bool(_WS_STATS.get("connected")),
            "task_progress": task_progress,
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
