"""AI 音乐工作室 REST 接口（作词 / 曲风配器 / 作曲编曲 / AI 整曲 / 后期混音与导出）。"""
from __future__ import annotations

import asyncio
import json
import os
import time
import uuid

import numpy as np
import soundfile as sf
from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile

from .. import common, config, db
from .. import music_engine as me

router = APIRouter(prefix="/api/music", tags=["music-studio"])

_DRAFT_KEY = "music_studio_draft_v1"


def _pid_or_none(v) -> str | None:
    s = str(v or "").strip()
    return s or None


def _task_status_payload(tid: str) -> dict:
    row = db.one("SELECT id,status,progress,result,error FROM tasks WHERE id=?", (tid,))
    if not row:
        raise HTTPException(404, "任务不存在或已被清理")
    res = {}
    try:
        res = json.loads(row.get("result") or "{}")
    except Exception:
        res = {}
    audio = res.get("audio") if isinstance(res, dict) else None
    if not audio and isinstance(res, dict):
        for a in (res.get("assets") or []):
            if str(a.get("kind") or "").lower() in ("audio", "aud"):
                aid = a.get("id")
                ar = db.one("SELECT id,name,path FROM assets WHERE id=?", (aid,)) if aid else None
                if ar:
                    audio = {"id": ar["id"], "name": ar["name"], "path": ar["path"], "url": "/media/" + str(ar["path"]).lstrip("/")}
                    break
    return {
        "ok": True,
        "task_id": tid,
        "status": row.get("status"),
        "progress": int(row.get("progress") or 0),
        "error": row.get("error") or "",
        "result": res,
        "audio": audio,
    }


async def _run_watched_thread_job(tid: str, fn, on_success):
    """在线程池跑阻塞音频计算，同时在事件循环里安全更新进度。"""
    progress_state = {"pct": 5, "done": False, "value": None, "err": None}

    def cb(p):
        try:
            progress_state["pct"] = max(progress_state["pct"], min(95, int(p)))
        except Exception:
            pass

    def target():
        try:
            progress_state["value"] = fn(cb)
        except Exception as e:
            progress_state["err"] = e
        finally:
            progress_state["done"] = True

    t = asyncio.create_task(asyncio.to_thread(target))
    common.update_task(tid, status="running", progress=5)
    while not progress_state["done"]:
        common.update_task(tid, progress=int(progress_state["pct"]), status="running")
        await asyncio.sleep(0.25)
    await t
    if progress_state["err"] is not None:
        raise progress_state["err"]
    on_success(progress_state["value"])


async def _job_synth(tid: str, name: str, arr: dict, fmt: str):
    def work(cb):
        stereo = me.render_arrangement(arr, progress_cb=cb)
        return me.save_stereo_asset(stereo, me.SR, fmt=fmt, display_name=name, source="synth",
                                    prompt=str(arr.get("tags") or ""),
                                    extra_meta={"bpm": arr.get("bpm"), "genre": arr.get("genre"), "engine": "本机乐理合成"})
    try:
        await _run_watched_thread_job(tid, work, lambda asset: common.update_task(
            tid, status="done", progress=100, result=json.dumps({"ok": True, "audio": asset, "assets": [asset]}, ensure_ascii=False)))
    except Exception as e:
        common.update_task(tid, status="failed", progress=100, error=str(e)[:300])


async def _job_edit(tid: str, full: str, orig_name: str, asset_id: str, base_name: str, edits: dict, fmt: str):
    def work(cb):
        cb(8)
        y, sr = me.load_stereo(full)
        cb(18)
        out = me.apply_edits_to_stereo(y, sr, edits, progress_cb=cb)
        cb(92)
        return me.save_stereo_asset(out, sr, fmt=fmt, display_name=base_name, source="edit",
                                    prompt=f"基于 {orig_name} 后期制作",
                                    extra_meta={"parent_asset": asset_id, "edits": {k: v for k, v in edits.items() if v}})
    try:
        await _run_watched_thread_job(tid, work, lambda asset: common.update_task(
            tid, status="done", progress=100, result=json.dumps({"ok": True, "audio": asset, "assets": [asset]}, ensure_ascii=False)))
    except Exception as e:
        common.update_task(tid, status="failed", progress=100, error=str(e)[:300])


async def _job_mix(tid: str, name: str, mode: str, crossfade: float, master: dict, resolved: list, fmt: str):
    def work(cb):
        items = []
        for i, r in enumerate(resolved):
            y, _ = me.load_stereo(r["path"])
            items.append({**r, "y": y})
            cb(10 + int((i + 1) / len(resolved) * 45))
        out = me.render_mixdown_stereo(items, mode=mode, crossfade=crossfade, master=master)
        cb(92)
        return me.save_stereo_asset(out, me.SR, fmt=fmt, display_name=name, source="mix",
                                    prompt="多轨混音与拼接导出",
                                    extra_meta={"track_count": len(items), "mode": mode})
    try:
        await _run_watched_thread_job(tid, work, lambda asset: common.update_task(
            tid, status="done", progress=100, result=json.dumps({"ok": True, "audio": asset, "assets": [asset]}, ensure_ascii=False)))
    except Exception as e:
        common.update_task(tid, status="failed", progress=100, error=str(e)[:300])


# ---------------- 总览与草稿持久化 ----------------

@router.get("/overview")
async def music_overview():
    llms = []
    try:
        for c in await me.candidate_llms(None):
            llms.append({"label": c["label"], "model": c["model"], "provider_id": c["provider"].get("id") or ""})
    except Exception:
        pass
    engine = await me.ace_engine_status()
    return {
        "ok": True,
        "genres": me.GENRES,
        "genre_categories": me.GENRE_CATEGORIES,
        "instruments": me.INSTRUMENTS,
        "scales": [{"id": k, "name": v["name"], "intervals": v["intervals"]} for k, v in me.SCALES.items()],
        "chord_types": [{"suffix": k or "(大三)", "label": v["name"]} for k, v in me.CHORD_TYPES.items()],
        "progressions": me.PROGRESSIONS,
        "note_names": me.NOTE_NAMES,
        "llms": llms,
        "engines": [engine],
        "synth_engine": {"name": "本机乐理多轨合成引擎", "ready": True, "desc": "10 种物理建模乐器 + 曲式编曲 + 钢琴卷帘，零下载立即可用"},
        "midi_supported": True,
    }


@router.get("/draft")
async def get_draft():
    val = None
    try:
        val = db.get_setting(_DRAFT_KEY)
        if isinstance(val, str):
            val = json.loads(val)
    except Exception:
        try:
            r = db.one("SELECT value FROM settings WHERE key=?", (_DRAFT_KEY,))
            val = json.loads(r["value"]) if r and r.get("value") else None
        except Exception:
            val = None
    return {"ok": True, "draft": val}


@router.post("/draft")
async def save_draft(req: Request):
    b = await req.json()
    if not isinstance(b, dict):
        raise HTTPException(400, "草稿格式不正确")
    data = b.get("draft")
    if not isinstance(data, dict):
        raise HTTPException(400, "缺少 draft 对象")
    s = json.dumps(data, ensure_ascii=False)
    if len(s) > 2 * 1024 * 1024:
        raise HTTPException(400, "草稿过大（超过 2MB），请精简歌词或音符后再保存")
    try:
        db.set_setting(_DRAFT_KEY, data)
    except Exception:
        # 兼容 settings 表存字符串格式
        try:
            db.set_setting(_DRAFT_KEY, s)
        except Exception as e:
            raise HTTPException(500, f"草稿保存失败：{str(e)[:120]}")
    return {"ok": True, "saved_at": db.now()}


# ---------------- AI 作词与润色 ----------------

@router.post("/lyrics")
async def music_lyrics(req: Request):
    b = await req.json()
    if not isinstance(b, dict):
        raise HTTPException(400, "请求体必须是 JSON 对象")
    action = str(b.get("action") or "write").strip()
    text = str(b.get("text") or "").strip()
    theme = str(b.get("theme") or "").strip()
    if action in ("polish", "rhyme", "expand", "guofeng", "rap", "translate_en", "title") and not text:
        raise HTTPException(400, "请先输入或生成歌词，再使用 AI 修改功能")
    if action in ("write", "tags") and not (theme or text):
        raise HTTPException(400, "请先填写歌曲主题或粘贴参考歌词")
    try:
        res = await me.lyrics_ai(
            action=action,
            text=text,
            theme=theme,
            genre=str(b.get("genre") or "pop"),
            language=str(b.get("language") or "中文"),
            provider_id=b.get("provider_id") or None,
            rhyme_scheme=str(b.get("rhyme_scheme") or ""),
            extra=str(b.get("extra") or ""),
        )
        return res
    except Exception as e:
        raise HTTPException(502, str(e)[:240])


# ---------------- 作曲编曲草稿、旋律与离线合成 ----------------

@router.post("/arrangement/draft")
async def arrangement_draft(req: Request):
    b = await req.json()
    if not isinstance(b, dict):
        raise HTTPException(400, "请求体必须是 JSON 对象")
    genre = str(b.get("genre") or "pop")
    arr = me.make_arrangement(
        genre_id=genre,
        key=b.get("key") or None,
        scale=b.get("scale") or None,
        bpm=b.get("bpm"),
        progression_id=b.get("progression_id") or None,
        time_sig=b.get("time_sig") or 4,
        instruments=b.get("instruments"),
    )
    if b.get("name"):
        arr["name"] = str(b["name"])[:60]
    return {"ok": True, "arrangement": arr}


@router.post("/melody/generate")
async def melody_generate(req: Request):
    b = await req.json()
    if not isinstance(b, dict):
        raise HTTPException(400, "请求体必须是 JSON 对象")
    arr = b.get("arrangement")
    if not isinstance(arr, dict) or not arr.get("sections"):
        raise HTTPException(400, "请先加载曲式段落后再生成旋律")
    section_id = b.get("section_id") or None
    if section_id and not any(s.get("id") == section_id for s in arr["sections"]):
        raise HTTPException(400, "指定的段落不存在")
    melody = me.generate_melody(arr, section_id=section_id, seed=b.get("seed"))
    return {"ok": True, "melody": melody}


@router.post("/synth")
async def synth_render(req: Request):
    b = await req.json()
    if not isinstance(b, dict):
        raise HTTPException(400, "请求体必须是 JSON 对象")
    arr = b.get("arrangement")
    if not isinstance(arr, dict) or not isinstance(arr.get("sections"), list) or not arr["sections"]:
        raise HTTPException(400, "编曲段落为空，请先在「作曲编曲」添加至少一个段落")
    name = str(b.get("name") or "本机编曲作品").strip()[:60] or "本机编曲作品"
    fmt = str(b.get("format") or "mp3").lower()
    if fmt not in ("mp3", "wav", "flac"):
        fmt = "mp3"
    tid = common.create_task(_pid_or_none(b.get("project_id")), "music_synth", {"kind": "music_synth", "name": name})

    asyncio.create_task(_job_synth(tid, name, arr, fmt))
    return {"ok": True, "task_id": tid}


@router.post("/melody/preview")
async def melody_preview(req: Request):
    """快速试听某段钢琴卷帘旋律（返回短小音频资产，不入主曲库列表顶部标记 preview）。"""
    b = await req.json()
    if not isinstance(b, dict):
        raise HTTPException(400, "请求体必须是 JSON 对象")
    melody = b.get("melody")
    if not isinstance(melody, list) or not melody:
        raise HTTPException(400, "请先输入音符再试听")
    arr = {
        "bpm": int(b.get("bpm") or 96),
        "time_sig": 4,
        "key": b.get("key") or "C",
        "melody_inst": b.get("instrument") or "piano",
        "sections": [{"id": "pv", "name": "试听", "type": "verse", "bars": max(1, min(16, int(b.get("bars") or 4))), "tracks": [], "drums": 0, "chords": []}],
        "melody": [dict(n, sec="pv") for n in melody],
        "chords": [],
        "track_mix": {},
    }
    stereo = await asyncio.to_thread(me.render_arrangement, arr)
    asset = await asyncio.to_thread(me.save_stereo_asset, stereo, me.SR, "mp3",
                                    str(b.get("name") or "旋律试听")[:40], "preview", "", {"preview": True})
    return {"ok": True, "audio": asset}


# ---------------- AI 大模型整曲与模型权重管理 ----------------

@router.get("/models/status")
async def models_status():
    st = await me.ace_engine_status()
    return {"ok": True, "engine": st}


@router.post("/models/download")
async def models_download(req: Request):
    b = {}
    try:
        b = await req.json()
    except Exception:
        b = {}
    if b is None:
        b = {}
    target_root = str((b or {}).get("target_root") or "").strip() or None
    if target_root and (".." in target_root or not target_root.startswith("/")):
        raise HTTPException(400, "外置存储目录必须是绝对路径（例如 /root/autodl-tmp/models）")
    space = me.check_download_space(target_root)
    if not space["ok_space"]:
        raise HTTPException(400,
            f"目标位置磁盘可用空间不足（当前可用 {space['avail_gb']} GB，安装权重需至少 {space['required_gb']} GB）。"
            f"请填写挂载了大数据盘的外置目录（系统会自动下载到该目录并软链接到 ComfyUI 模型目录，不占系统盘）。")
    tid = common.create_task(None, "music_model_download", {"kind": "music_model_download", "target_root": target_root})
    asyncio.create_task(me.run_model_download_job(tid, target_root=target_root))
    return {"ok": True, "task_id": tid, "space": space}


@router.post("/ai-song")
async def ai_song_generate(req: Request):
    b = await req.json()
    if not isinstance(b, dict):
        raise HTTPException(400, "请求体必须是 JSON 对象")
    st = await me.ace_engine_status()
    if not st.get("runnable"):
        miss = ", ".join(st.get("missing_models") or st.get("missing_nodes") or [])[:200]
        raise HTTPException(400, f"ACE-Step 1.5 模型权重尚未就绪（缺少：{miss}），当前模型盘可用 {st.get('disk_avail_gb')} GB。可在右侧点击「下载模型权重」完成自动安装，或先用下方「本机编曲合成」立即出歌。")
    instrumental = bool(b.get("instrumental"))
    lyrics = str(b.get("lyrics") or "").strip()
    tags = str(b.get("tags") or "").strip()
    if not instrumental and not lyrics:
        raise HTTPException(400, "人声歌曲模式请先在第 1 步准备歌词，或开启「纯音乐（无人声）」开关")
    if not tags:
        tags = "pop, expressive melody, studio quality, high fidelity"
    seconds = int(max(10, min(240, float(b.get("seconds") or 60))))
    params = me.build_ace_params(
        lyrics=lyrics, tags=tags, seconds=seconds,
        bpm=int(b.get("bpm") or 92), key_scale=str(b.get("key_scale") or "A minor"),
        language=str(b.get("language") or "zh"), instrumental=instrumental, seed=(int(b.get("seed")) if str(b.get("seed") or "").strip().lstrip("-").isdigit() else None),
    )
    name = str(b.get("name") or "AI 整曲").strip()[:60] or "AI 整曲"
    tid = common.create_task(_pid_or_none(b.get("project_id")), "music_ai_song",
                             {"kind": "music_ai_song", "workflow": me.ACE_WORKFLOW_ID, "name": name, "prompt": tags[:80]})
    asyncio.create_task(me.run_ace_song_job(tid, name, params))
    return {"ok": True, "task_id": tid, "engine": "ACE-Step 1.5", "seconds": seconds}




@router.get("/local-engines")
async def local_engines_list():
    return await me.local_audio_engines_status()


@router.post("/local-audio")
async def local_audio_generate(req: Request):
    b = await req.json()
    if not isinstance(b, dict):
        raise HTTPException(400, "请求体必须是 JSON 对象")
    ekey = str(b.get("engine") or "sa3_music").strip()
    cfg = next((c for c in me.LOCAL_AUDIO_ENGINES if c["key"] == ekey), None)
    if not cfg:
        raise HTTPException(400, "未知的音频引擎类型")
    prompt = str(b.get("prompt") or "").strip()
    if not prompt:
        raise HTTPException(400, "请填写音乐风格描述或音效场景描述（也可一键同步上方曲风 Tags）")
    try:
        seconds = int(float(b.get("seconds") or cfg["default_seconds"]))
    except Exception:
        seconds = cfg["default_seconds"]
    seconds = max(cfg["min_seconds"], min(cfg["max_seconds"], seconds))
    seed = b.get("seed")
    if seed not in (None, ""):
        try:
            seed = int(seed)
            if seed < 0 or seed > 2**31 - 1:
                seed = seed % (2**31 - 1)
        except Exception:
            seed = None
    else:
        seed = None

    st = await me.local_audio_engines_status()
    cur_st = next((x for x in st.get("engines") or [] if x["key"] == ekey), None)
    if cur_st and not cur_st.get("exists"):
        raise HTTPException(400, f"{cfg['name']} 工作流未安装到工作流库，请先在「工作流库」确认音频工作流已同步")

    name = str(b.get("name") or "").strip()[:60]
    if not name:
        default_tag = '音效' if ekey == 'sa3_sfx' else ('长音频配乐' if ekey == 'sa3_medium' else 'AI 配乐')
        name = (str(b.get("fallback_name") or "").strip()[:30] or default_tag) + f"_{seconds}s"
    tid = common.create_task(_pid_or_none(b.get("project_id")), "music_local_audio",
                             {"kind": "music_local_audio", "workflow": cfg["wid"], "name": name, "prompt": prompt[:80]})
    asyncio.create_task(me.run_local_audio_job(tid, name, ekey, prompt, seconds, seed))
    return {"ok": True, "task_id": tid, "engine": cfg["name"], "seconds": seconds}


@router.get("/tasks/{task_id}")
async def music_task_status(task_id: str):
    return _task_status_payload(task_id)


# ---------------- 曲目库、波形与上传 ----------------

def _asset_dict_from_row(r: dict) -> dict | None:
    rel = str(r.get("path") or "").replace("\\", "/").lstrip("/")
    if not rel:
        return None
    full = os.path.join(config.ASSET_DIR, rel)
    meta = {}
    try:
        meta = json.loads(r.get("meta") or "{}")
    except Exception:
        meta = {}
    dur = meta.get("duration")
    if not dur and os.path.isfile(full):
        try:
            dur = round(float(sf.info(full).duration), 2)
            meta["duration"] = dur
            db.execute("UPDATE assets SET meta=? WHERE id=?", (json.dumps(meta, ensure_ascii=False), r["id"]))
        except Exception:
            try:
                d = me.load_stereo(full)[0]
                dur = round(len(d) / me.SR, 2)
            except Exception:
                dur = 0
    return {
        "id": r["id"], "name": r.get("name") or os.path.basename(rel), "path": rel,
        "url": "/media/" + rel, "duration": round(float(dur or 0), 2),
        "kind": r.get("kind") or "AUD", "source": meta.get("source") or "library",
        "meta": meta,
    }


@router.get("/tracks")
async def music_tracks(source: str = ""):
    rows = db.query("SELECT id,name,path,kind,meta,created_at FROM assets WHERE kind IN ('AUD','audio') ORDER BY created_at DESC LIMIT 150") or []
    out = []
    for r in rows:
        item = _asset_dict_from_row(r)
        if not item:
            continue
        if source and item.get("source") != source:
            continue
        if item.get("source") == "preview" and not source:
            # 预览试听小片段默认不淹没主曲目库，除非显式查询
            continue
        out.append(item)
    return {"ok": True, "items": out}


def _find_asset_file(asset_id: str) -> tuple[dict, str]:
    r = db.one("SELECT id,name,path,kind,meta FROM assets WHERE id=?", (asset_id,))
    if not r:
        raise HTTPException(404, "所选音频素材不存在，可能已被删除")
    full = os.path.join(config.ASSET_DIR, str(r.get("path") or ""))
    if not os.path.isfile(full):
        raise HTTPException(404, "音频文件已不在磁盘上")
    return r, full


@router.post("/upload")
async def music_upload(file: UploadFile = File(...), name: str = Form("")):
    raw = await file.read()
    if not raw:
        raise HTTPException(400, "上传文件为空")
    tmp_dir = os.path.join(config.DATA_DIR, "tmp_music_upload")
    os.makedirs(tmp_dir, exist_ok=True)
    ext = os.path.splitext(file.filename or "")[1].lower() or ".bin"
    tmp_p = os.path.join(tmp_dir, f"up_{uuid.uuid4().hex[:10]}{ext}")
    try:
        with open(tmp_p, "wb") as f:
            f.write(raw)
        stereo, sr = await asyncio.to_thread(me.load_stereo, tmp_p)
        disp = (name or os.path.splitext(file.filename or "上传音频")[0]).strip()[:60] or "上传音频"
        asset = await asyncio.to_thread(me.save_stereo_asset, stereo, sr, "mp3", disp, "upload", "用户上传音乐素材", {"original": file.filename})
        return {"ok": True, "asset": asset}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(400, f"音频解析失败（请上传常见 MP3/WAV/FLAC/M4A 格式）：{str(e)[:120]}")
    finally:
        try:
            os.remove(tmp_p)
        except OSError:
            pass


# ---------------- 后期剪辑与多轨混音导出 ----------------

@router.post("/edit")
async def music_edit(req: Request):
    b = await req.json()
    if not isinstance(b, dict):
        raise HTTPException(400, "请求体必须是 JSON 对象")
    asset_id = str(b.get("asset_id") or "").strip()
    if not asset_id:
        raise HTTPException(400, "请先选择要处理的音频")
    _row, full = _find_asset_file(asset_id)
    edits = b.get("edits")
    if not isinstance(edits, dict):
        raise HTTPException(400, "缺少 edits 后期参数对象")
    fmt = str(b.get("format") or "mp3").lower()
    if fmt not in ("mp3", "wav", "flac"):
        fmt = "mp3"
    base_name = str(b.get("name") or (_row.get("name") or "成品").rsplit(".", 1)[0] + "_后期版").strip()[:70]
    tid = common.create_task(_pid_or_none(b.get("project_id")), "music_edit", {"kind": "music_edit", "asset_id": asset_id, "name": base_name})

    asyncio.create_task(_job_edit(tid, full, _row.get("name") or "", asset_id, base_name, edits, fmt))
    return {"ok": True, "task_id": tid}


@router.post("/mixdown")
async def music_mixdown(req: Request):
    b = await req.json()
    if not isinstance(b, dict):
        raise HTTPException(400, "请求体必须是 JSON 对象")
    tracks = b.get("tracks")
    if not isinstance(tracks, list) or not tracks:
        raise HTTPException(400, "请至少添加一条混音音轨")
    if len(tracks) > 16:
        raise HTTPException(400, "单次混音音轨最多 16 条")
    mode = str(b.get("mode") or "overlay")
    if mode not in ("overlay", "concat"):
        mode = "overlay"
    fmt = str(b.get("format") or "mp3").lower()
    if fmt not in ("mp3", "wav", "flac"):
        fmt = "mp3"
    name = str(b.get("name") or "多轨混音成品").strip()[:70] or "多轨混音成品"
    crossfade = max(0.0, min(8.0, float(b.get("crossfade") if b.get("crossfade") is not None else 1.2)))
    master = b.get("master") if isinstance(b.get("master"), dict) else {}
    resolved = []
    for t in tracks:
        aid = str((t or {}).get("asset_id") or "")
        if not aid:
            raise HTTPException(400, "混音音轨缺少 asset_id")
        _r, full = _find_asset_file(aid)
        resolved.append({"path": full, "offset": float(t.get("offset") or 0), "gain_db": float(t.get("gain_db") or 0),
                         "pan": float(t.get("pan") or 0), "mute": bool(t.get("mute"))})

    tid = common.create_task(_pid_or_none(b.get("project_id")), "music_mixdown", {"kind": "music_mixdown", "mode": mode, "count": len(resolved), "name": name})

    asyncio.create_task(_job_mix(tid, name, mode, crossfade, master, resolved, fmt))
    return {"ok": True, "task_id": tid}


@router.post("/midi")
async def export_midi(req: Request):
    b = await req.json()
    if not isinstance(b, dict):
        raise HTTPException(400, "请求体必须是 JSON 对象")
    arr = b.get("arrangement")
    if not isinstance(arr, dict) or not isinstance(arr.get("melody"), list):
        raise HTTPException(400, "缺少编曲 arrangement（含 melody 音符列表）")
    data = me.build_midi_bytes(arr)
    out_dir = os.path.join(config.ASSET_DIR, "library", "MID")
    os.makedirs(out_dir, exist_ok=True)
    fname = f"midi_{time.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:5]}.mid"
    with open(os.path.join(out_dir, fname), "wb") as f:
        f.write(data)
    return {"ok": True, "url": "/media/library/MID/" + fname, "filename": fname, "bytes": len(data)}
