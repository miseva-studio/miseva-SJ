"""剧本分段 / 镜头衔接 / 单镜生成路由。"""
import asyncio
import json
import re
import time

from fastapi import APIRouter, HTTPException, Request

from .. import comfy, config as cfg, db, kb_sync, llm, plan_store, seg_archive, skill_engine, stale, writing_spec
from ..aspect_util import resolve_opts_aspect
from ..common import _chk_cancel, _is_cancelled, _llm_done, _llm_fail, _llm_task, add_asset, create_task, extract_json, normalize_prompt_sections, translate_prompt_cn, update_task
from ..rules import _rules
from ..preset_engine import compose_prompt_context, check_text, shot_check_ctx, record_usage, score_prompt, apply_overrides, get_model_profile, project_model
from .images import _run_image_task

router = APIRouter()


def _seg_ensure():
    db.execute("CREATE TABLE IF NOT EXISTS script_segments (id TEXT PRIMARY KEY, project_id TEXT, script_id TEXT, idx INTEGER, title TEXT, content TEXT, duration INTEGER, status TEXT, created_at INTEGER)")


def _trans_all_segments(pid):
    """按集返回当前段落 id 列表（按 idx / rowid 排序）。"""
    rows = db.query("SELECT id, script_id FROM script_segments WHERE project_id=? ORDER BY script_id, idx, rowid", (pid,)) or []
    out = {}
    for r in rows:
        sid = r.get("script_id") or ""
        out.setdefault(sid, []).append(r.get("id"))
    return out


def _trans_load(pid):
    """读取并规范化镜头衔接状态；旧版全项目 confirmed 惰性迁移为按集确认快照。"""
    key = "transitions_" + (pid or "")
    d = db.get_setting(key, {}) or {}
    if not isinstance(d, dict):
        d = {}
    if not d.get("per_script"):
        cur = _trans_all_segments(pid)
        cs = {}
        if d.get("confirmed"):
            now_t = db.now()
            for sid_, ids_ in cur.items():
                if ids_:
                    cs[sid_] = {"ids": list(ids_), "at": now_t}
        d["confirmed_by_script"] = cs
        d["per_script"] = True
        db.set_setting(key, d)
    if not isinstance(d.get("confirmed_by_script"), dict):
        d["confirmed_by_script"] = {}
    return d


def _trans_public(pid, d):
    """对外的镜头衔接状态：confirmed 为全项目兼容字段（需要确认的集全部已确认），confirmed_scripts 为按集状态。"""
    cur = _trans_all_segments(pid)
    cs = d.get("confirmed_by_script") or {}
    eff = {}
    for sid_, ids_ in cur.items():
        rec = cs.get(sid_)
        eff[sid_] = bool(isinstance(rec, dict) and rec.get("ids") == list(ids_))
    need = [sid_ for sid_, ids_ in cur.items() if len(ids_) > 1]
    return {
        "links": d.get("links") or {},
        "confirmed": bool(need) and all(eff.get(sid_) for sid_ in need),
        "confirmed_scripts": eff,
        "auto": bool(d.get("auto")),
        "mode": d.get("mode") or "",
    }


def _trans_persist(pid, d):
    pub = _trans_public(pid, d)
    d["confirmed"] = pub["confirmed"]
    d["per_script"] = True
    db.set_setting("transitions_" + (pid or ""), d)
    return pub


def _trans_set_confirm(pid, d, script_id, val):
    """按集写入 / 清除确认快照；script_id 为空时按旧接口语义作用于全部集。"""
    cs = d.setdefault("confirmed_by_script", {})
    if script_id:
        if val:
            ids = _trans_all_segments(pid).get(script_id) or []
            if ids:
                cs[script_id] = {"ids": list(ids), "at": db.now()}
            else:
                cs.pop(script_id, None)
        else:
            cs.pop(script_id, None)
        return
    if val:
        cur = _trans_all_segments(pid)
        now_t = db.now()
        cs.clear()
        for sid_, ids_ in cur.items():
            if ids_:
                cs[sid_] = {"ids": list(ids_), "at": now_t}
    else:
        cs.clear()


def _seg_prune_transitions(pid, reset_confirmed=True, remove_ids=None, script_id=None):
    """段落变化后清理失效的镜头衔接记录；按集确认：只重置受影响集的确认，不影响其它集。"""
    try:
        d = _trans_load(pid)
        links = d.get("links") or {}
        ids = {r["id"] for r in (db.query("SELECT id FROM script_segments WHERE project_id=?", (pid,)) or [])}
        links = {k: v for k, v in links.items() if k in ids}
        for k in (remove_ids or []):
            links.pop(k, None)
        d["links"] = links
        if reset_confirmed:
            cs = d.setdefault("confirmed_by_script", {})
            if script_id:
                cs.pop(script_id, None)
            else:
                # 未指定集：只清掉快照已失效的确认，其它集保持不变
                cur = _trans_all_segments(pid)
                for sid_ in list(cs.keys()):
                    rec = cs.get(sid_)
                    if sid_ not in cur or not isinstance(rec, dict) or rec.get("ids") != list(cur.get(sid_) or []):
                        cs.pop(sid_, None)
        _trans_persist(pid, d)
    except Exception:
        pass


def _seg_duration(text: str, dur_min: int = 4, dur_max: int = 15) -> int:
    """分段时长估算：台词 4 字/秒 + 多说话人每人 0.5s + 1s 留白；无台词按动作叙事密度估算。范围默认 4~15s。"""
    import math as _m
    t = str(text or "")
    n_all = len(re.sub(r"\s+", "", t))
    dlg_chars = 0
    speakers = set()
    for raw in t.split("\n"):
        ln = raw.strip()
        if not ln:
            continue
        m = re.match(r"^([^（(\s：:]{1,12})(?:[（(][^）)]*[）)])?\s*[：:]\s*(.+)$", ln)
        if m and m.group(1) not in ("场景", "时间", "地点", "人物", "景别", "画面", "镜头"):
            speakers.add(m.group(1))
            body = m.group(2)
            dlg_chars += len(re.findall(r"[\u4e00-\u9fff]", body))
        else:
            qs = re.findall(r"[“\"]([^”\"]{2,120})[”\"]", ln)
            for q in qs:
                dlg_chars += len(re.findall(r"[\u4e00-\u9fff]", q))
            if qs and not speakers:
                speakers.add("_inline")
    if dlg_chars >= 4:
        sec = dlg_chars / 4.0 + max(0, len(speakers) - 1) * 0.5 + 1.0
    else:
        sec = max(float(dur_min), n_all / 16.0)
    d = int(_m.ceil(sec - 1e-6))
    return max(int(dur_min), min(int(dur_max), d))


def _parse_dur_sec(v):
    return writing_spec.parse_duration_sec(v)


def _h3_multishot_rule(dur):
    return writing_spec.multishot_rule(dur)


def _seg_title_rule(text, i):
    lines = [l.strip() for l in (text or "").split("\n") if l.strip()]
    first = lines[0] if lines else ""
    if first.startswith("场景"):
        parts = re.split(r"[｜|]", first)
        loc = parts[1].strip() if len(parts) > 1 else ""
        if loc and len(loc) <= 12:
            return loc
    m = re.match(r"^[^（(：:\s]{1,10}[（(]([^）)]{1,16})[）)][：:]?\s*(.*)$", first)
    if m:
        act = m.group(1).strip()
        said = m.group(2).strip()
        if act and not any(k in act for k in ("声音", "画外", "旁白", "内心", "心声")):
            cut = re.split(r"[，。！？；;：:]", act)[0].strip()
            if cut:
                return cut[:12]
        if said:
            cut = re.split(r"[，。！？；;：:]", re.sub(r"^[△▲\s]+", "", said))[0].strip()
            if cut:
                return cut[:12]
    m2 = re.match(r"^[^：:\s]{1,10}[：:]\s*(.+)$", first)
    if m2:
        cut = re.split(r"[，。！？；;：:]", re.sub(r"^[△▲\s]+", "", m2.group(1)))[0].strip()
        if cut:
            return cut[:12]
    t = re.sub(r"^[△▲\-\s【】\[\]]+", "", first)
    t = re.sub(r"^场景\s*\d+\s*[｜|]\s*", "", t)
    cut = re.split(r"[，。！？；;：:｜|\s]", t)[0].strip()
    return (cut or ("片段 %d" % i))[:12]


def _seg_line_speaker(line: str) -> str:
    m = re.match(r"^([^（(\s：:]{1,12})[（(：:]", line or "")
    if m and m.group(1) not in ("场景", "画面", "镜头"):
        return m.group(1)
    return ""


def _seg_line_end_sentence(line: str) -> bool:
    return bool(re.search(r"[。！？!?…][”\"]?\s*$", line or ""))


def _plan_dur_rng(script_id="", pid=""):
    from .. import prompt_format as _pfmt_rng
    r = _pfmt_rng.plan_duration_range(pid, script_id)
    return r if r else (4, 15)


def _seg_build(content: str, dur_min: int = 4, dur_max: int = 15):
    """按场景 / 说话人 / 完整句边界切分（不再按 80 字硬切半句）；单块时长目标落在 dur_min~dur_max 内。"""
    lines = [l.strip() for l in (content or "").replace("\r", "").split("\n")]
    blocks, buf = [], []

    def flush():
        if not buf:
            return
        text = "\n".join(buf).strip()
        buf.clear()
        if text:
            blocks.append(text)

    for l in lines:
        if not l:
            continue
        if re.match(r"^#{1,4}\s*第\s*\d+\s*集", l):
            continue
        if re.match(r"^第\s*\d+\s*集\s*[：:]\s*第\s*\d+\s*集\s*$", l):
            continue
        is_scene = bool(re.match(r"^场景\s*\d+", l))
        if is_scene and buf:
            flush()
        if not buf:
            buf.append(l)
            continue
        # 加入当前行后估算块时长，决定是否在本句/本说话人边界收口
        cand = "\n".join(buf + [l])
        est_sec = _seg_duration(cand, dur_min, dur_max + 8)
        cur_spk = _seg_line_speaker(buf[-1])
        new_spk = _seg_line_speaker(l)
        prev_sent = _seg_line_end_sentence(buf[-1])
        speaker_switch = bool(cur_spk and new_spk and cur_spk != new_spk)
        at_boundary = prev_sent or speaker_switch or re.match(r"^[△▲\-]", l) is not None
        if est_sec > (dur_max + 4) and at_boundary:
            # 已明显超工作流常规时长且当前在句末/换说话人边界：先收口上一段，避免超长台词硬塞进一段
            flush()
            buf.append(l)
        elif est_sec >= (dur_max - 2) and _seg_line_end_sentence(l) and len(buf) >= 1:
            # 当前行以句号结尾且块时长已接近上限：包含本完整句后收口
            buf.append(l)
            flush()
            continue
        else:
            buf.append(l)
            continue
    flush()
    out = []
    for i, b in enumerate(blocks, 1):
        out.append({"id": str(i), "idx": i, "title": _seg_title_rule(b, i), "content": b, "duration": _seg_duration(b, dur_min, dur_max)})
    if int(dur_max) > int(dur_min) and len(out) > 1:
        _dm = assign_segment_durations(out, int(dur_min), int(dur_max))
        for _item in out:
            if str(_item.get("id")) in _dm:
                _item["duration"] = int(_dm[str(_item["id"])])
        for _item in out:
            _item.pop("id", None)
    return out


def _seg_llm_cfg():
    return llm.resolve_purpose_llm("storyboard")


SEG_TITLE_SYS = ("你是短剧剪辑师。下面给出按顺序切好的剧情片段（编号、场景、正文摘要）。"
                 "请为每段起一个 4-12 字的中文短标题：体现该段发生的事、动作、情绪或地点，具体、有画面感；"
                 "不要用「某某（声音）」「某某（闭眼」这种格式，不要人物名加括号，不要编号，不要句末标点。"
                 "严格只输出 JSON：{\"titles\":{\"编号\":\"标题\"}}，必须覆盖全部编号。")


async def _seg_llm_titles(items, provider, model, sys_extra=""):
    results = {}
    batches = [items[i:i + 50] for i in range(0, len(items), 50)]
    sem = asyncio.Semaphore(6)

    async def one(batch):
        lines = []
        for it in batch:
            scene = _trans_scene(it.get("content") or "")
            c = re.sub(r"\s+", " ", it.get("content") or "")[:75]
            lines.append("[%s] 场景:%s｜%s" % (it["key"], scene or "未标注", c))
        msg = "请为以下片段起标题：\n" + "\n".join(lines)
        async with sem:
            for attempt in range(2):
                try:
                    text = await llm.chat_once(provider, model, [{"role": "system", "content": SEG_TITLE_SYS + (sys_extra or "")},
                                                                 {"role": "user", "content": msg if attempt == 0 else msg + "\n\n只输出合法 JSON，不要任何解释。"}],
                                               temperature=0.3, max_tokens=1800)
                    data = extract_json(text)
                    obj = data.get("titles") or {}
                    res = {}
                    for k, v in obj.items():
                        title = re.sub(r"[\r\n\"“”]", "", str(v)).strip().strip("，。！？…:：、 ")
                        if title:
                            res[str(k).strip().strip("[]")] = title[:14]
                    if res:
                        return res
                except Exception:
                    continue
        return {}

    outs = await asyncio.gather(*[one(b) for b in batches]) if batches else []
    for d in outs:
        results.update(d)
    return results


@router.post("/api/scripts/{sid}/segments/generate")
async def gen_segments(sid: str, req: Request):
    _seg_ensure()
    sc = db.one("SELECT * FROM scripts WHERE id=?", (sid,))
    if not sc:
        raise HTTPException(404, "剧本不存在")
    if not (sc.get("content") or "").strip():
        raise HTTPException(400, "剧本正文为空，无法分段")
    _tid_seg = _llm_task(sc["project_id"], "segments", "剧本分段：" + (sc.get("title") or "")[:26], {"script_id": sid})
    segs = _seg_build(sc["content"], *_plan_dur_rng("", sc.get("project_id") or ""))
    if not segs:
        _llm_fail(_tid_seg, "没有可分段的剧情内容")
        raise HTTPException(400, "没有可分段的剧情内容")
    mode = "rule"
    provider, model = _seg_llm_cfg()
    if provider and model:
        try:
            items = [{"key": str(sg["idx"]), "content": sg["content"]} for sg in segs]
            _ctx_seg = compose_prompt_context("segments", script=sc)
            tm = await _seg_llm_titles(items, provider, model, _ctx_seg["text"])
            n = 0
            for sg in segs:
                t = tm.get(str(sg["idx"]))
                if t:
                    sg["title"] = t
                    n += 1
            if n:
                mode = "llm(%d/%d)" % (n, len(segs))
        except Exception:
            pass
    _chk_cancel(_tid_seg)
    seg_archive.snapshot(sid, "重新解析剧本", "重新解析本集段落前自动存档", pid=sc.get("project_id") or "")
    db.execute("DELETE FROM script_segments WHERE script_id=?", (sid,))
    now_i = int(time.time())
    for sg in segs:
        db.execute("INSERT INTO script_segments(id,project_id,script_id,idx,title,content,duration,status,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                   (db.uid(), sc["project_id"], sid, sg["idx"], str(sg["title"])[:20], sg["content"], sg["duration"], "待制作", now_i))
    _llm_done(_tid_seg, {"count": len(segs), "titles": mode, "episode": sc.get("title")})
    _seg_shot_sync(sc["project_id"])
    _seg_prune_transitions(sc["project_id"], True, script_id=sid)
    return {"count": len(segs), "titles": mode, "segments": db.query("SELECT * FROM script_segments WHERE script_id=? ORDER BY idx", (sid,))}


@router.post("/api/projects/{pid}/segments/generate-all")
async def gen_all_segments(pid: str, req: Request):
    _seg_ensure()
    try:
        b = await req.json()
    except Exception:
        b = {}
    force = bool(b.get("force"))
    _tid_sa = _llm_task(pid, "segments_all", "一键全部分段" + ("（重分覆盖）" if force else ""), {"force": force})
    scripts = db.query("SELECT * FROM scripts WHERE project_id=? ORDER BY created_at, rowid", (pid,))
    plan = []
    for sc in scripts:
        if not (sc.get("content") or "").strip():
            continue
        if not force:
            cnt = db.one("SELECT COUNT(*) n FROM script_segments WHERE script_id=?", (sc["id"],))["n"]
            if cnt:
                continue
        segs = _seg_build(sc["content"], *_plan_dur_rng("", sc.get("project_id") or ""))
        if segs:
            plan.append((sc, segs))
    if not plan:
        _llm_done(_tid_sa, {"episodes": 0, "count": 0, "note": "没有需要分段的剧集"})
        return {"episodes": 0, "count": 0, "titles": "rule", "note": "没有需要分段的剧集"}
    mode = "rule"
    provider, model = _seg_llm_cfg()
    if provider and model:
        try:
            items = []
            for sc, segs in plan:
                for sg in segs:
                    items.append({"key": sc["id"] + ":" + str(sg["idx"]), "content": sg["content"]})
            _ctx_seg_all = compose_prompt_context("segments")
            tm = await _seg_llm_titles(items, provider, model, _ctx_seg_all["text"])
            n = 0
            for sc, segs in plan:
                for sg in segs:
                    t = tm.get(sc["id"] + ":" + str(sg["idx"]))
                    if t:
                        sg["title"] = t
                        n += 1
            if n:
                mode = "llm(%d/%d)" % (n, len(items))
        except Exception:
            pass
    _chk_cancel(_tid_sa)
    now_i = int(time.time())
    total = 0
    for sc, segs in plan:
        seg_archive.snapshot(sc["id"], "一键全部分段", "一键全部分段（重分覆盖）前自动存档", pid=pid)
        db.execute("DELETE FROM script_segments WHERE script_id=?", (sc["id"],))
        for sg in segs:
            db.execute("INSERT INTO script_segments(id,project_id,script_id,idx,title,content,duration,status,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                       (db.uid(), pid, sc["id"], sg["idx"], str(sg["title"])[:20], sg["content"], sg["duration"], "待制作", now_i))
            total += 1
    _llm_done(_tid_sa, {"episodes": len(plan), "count": total, "titles": mode})
    _seg_shot_sync(pid)
    _seg_prune_transitions(pid, True)
    return {"episodes": len(plan), "count": total, "titles": mode}


def _seg_shot_ensure():
    try:
        db.execute("ALTER TABLE shots ADD COLUMN segment_id TEXT DEFAULT ''")
    except Exception:
        pass


def _seg_shot_sync(pid):
    """分段后每段自动对应一个分镜：补齐缺失、同步标题/顺序/时长/正文、清理孤儿。
    所有写入合并为单个事务（一次提交），避免循环内逐条 commit 放大磁盘同步。"""
    _seg_shot_ensure()
    try:
        segs = db.query("SELECT * FROM script_segments WHERE project_id=? ORDER BY script_id, idx", (pid,))
        olds = db.query("SELECT * FROM shots WHERE project_id=? AND segment_id != ''", (pid,))
        have = {r["segment_id"]: r for r in olds}
        try:
            tables = {r["name"] for r in (db.query("SELECT name FROM sqlite_master WHERE type='table'") or [])}
        except Exception:
            tables = set()
        has_versions = "shot_prompt_versions" in tables
        has_takes = "shot_takes" in tables
        now = db.now()
        ops = []
        seg_ids = set()
        for sg in segs:
            gid = sg["id"]
            seg_ids.add(gid)
            dur = str(sg.get("duration") or "")
            desc = sg.get("content") or ""
            if gid not in have:
                ops.append((
                    "INSERT INTO shots(id,project_id,script_id,segment_id,idx,title,scene,shot_size,duration,description,dialogue,camera,prompt,status,created_at) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (db.uid(), pid, sg.get("script_id") or "", gid, sg.get("idx") or 0, sg.get("title") or "",
                     "", "分段镜头", dur, desc, "", "", "", "idle", now)))
            else:
                sh = have[gid]
                if not (sh.get("prompt") or "").strip():
                    ops.append(("UPDATE shots SET idx=?, title=?, duration=?, description=? WHERE id=?",
                                (sg.get("idx") or 0, sg.get("title") or "", dur, desc, sh["id"])))
                else:
                    ops.append(("UPDATE shots SET idx=?, title=?, duration=? WHERE id=?",
                                (sg.get("idx") or 0, sg.get("title") or "", dur, sh["id"])))
                try:
                    _sp_existing = json.loads(sh.get("params") or "{}") or {}
                    if not isinstance(_sp_existing, dict):
                        _sp_existing = {}
                except Exception:
                    _sp_existing = {}
                if str(_sp_existing.get("duration") or "") != str(dur):
                    _sp_existing["duration"] = str(dur)
                    ops.append(("UPDATE shots SET params=? WHERE id=?", (json.dumps(_sp_existing, ensure_ascii=False), sh["id"])))
        orphan_ids = [r["id"] for r in olds if r["segment_id"] not in seg_ids]
        if ops or orphan_ids:
            with db.tx() as c:
                for sql, args in ops:
                    try:
                        c.execute(sql, args)
                    except Exception:
                        pass
                for sid in orphan_ids:
                    if has_versions:
                        try:
                            c.execute("DELETE FROM shot_prompt_versions WHERE shot_id=?", (sid,))
                        except Exception:
                            pass
                    if has_takes:
                        try:
                            c.execute("DELETE FROM shot_takes WHERE shot_id=?", (sid,))
                        except Exception:
                            pass
                    try:
                        c.execute("DELETE FROM shots WHERE id=?", (sid,))
                    except Exception:
                        pass
    except Exception:
        pass
    try:
        kb_sync.sync_storyboard(pid)
    except Exception:
        pass


@router.get("/api/projects/{pid}/segments")
def list_segments(pid: str):
    return db.query("SELECT * FROM script_segments WHERE project_id=? ORDER BY script_id, idx", (pid,))


@router.post("/api/scripts/{sid}/segments")
async def add_segment(sid: str, req: Request):
    _seg_ensure()
    sc = db.one("SELECT * FROM scripts WHERE id=?", (sid,))
    if not sc:
        raise HTTPException(404, "剧本不存在")
    b = await req.json()
    content = (b.get("content") or "").strip()
    if not content:
        raise HTTPException(400, "请填写片段内容")
    mx = db.one("SELECT COALESCE(MAX(idx), 0) n FROM script_segments WHERE script_id=?", (sid,))["n"]
    # after_id：插入到指定段之后（否则追加到末尾）；后续段落 idx 依次 +1
    after_id = str(b.get("after_id") or "").strip()
    new_idx = mx + 1
    if after_id:
        ref = db.one("SELECT * FROM script_segments WHERE id=? AND script_id=?", (after_id, sid))
        if ref:
            new_idx = int(ref.get("idx") or 0) + 1
            try:
                db.execute("UPDATE script_segments SET idx=idx+1 WHERE script_id=? AND idx>=?", (sid, new_idx))
            except Exception:
                pass
    gid = db.uid()
    title = (b.get("title") or "").strip() or ("片段 %d" % (mx + 1))
    dur = int(b.get("duration") or 0) or _seg_duration(content)
    db.execute("INSERT INTO script_segments(id,project_id,script_id,idx,title,content,duration,status,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
               (gid, sc["project_id"], sid, new_idx, title[:30], content, max(3, min(30, dur)), "待制作", int(time.time())))
    _seg_shot_sync(sc["project_id"])
    _seg_prune_transitions(sc["project_id"], True, script_id=sid)
    return db.one("SELECT * FROM script_segments WHERE id=?", (gid,))


@router.patch("/api/segments/{gid}")
async def update_segment(gid: str, req: Request):
    _seg_ensure()
    b = await req.json()
    old = db.one("SELECT * FROM script_segments WHERE id=?", (gid,)) or {}
    allowed = ("title", "content", "duration", "status", "idx")
    sets = [f"{k}=?" for k in allowed if k in b]
    if sets:
        db.execute(f"UPDATE script_segments SET {','.join(sets)} WHERE id=?", tuple(b[k] for k in allowed if k in b) + (gid,))
    row = db.one("SELECT * FROM script_segments WHERE id=?", (gid,))
    if row:
        try:
            _seg_shot_sync(row["project_id"])
        except Exception:
            pass
        if any(k in b for k in ("title", "content", "idx")):
            try:
                _seg_prune_transitions(row["project_id"], True, script_id=row.get("script_id") or "")
            except Exception:
                pass
        if any(k in b and str(b.get(k) if k != "duration" else b.get(k) or "") != str(old.get(k) if k != "duration" else old.get(k) or "") for k in ("title", "content", "duration")):
            try:
                stale.mark_segment_stale(gid, "本段剧本已修改，请重新生成提示词")
            except Exception:
                pass
    return row


@router.delete("/api/segments/{gid}")
def delete_segment(gid: str):
    _seg_ensure()
    _seg_shot_ensure()
    row = db.one("SELECT script_id, project_id FROM script_segments WHERE id=?", (gid,))
    sg_t = db.one("SELECT title FROM script_segments WHERE id=?", (gid,)) or {}
    if row:
        seg_archive.snapshot(row.get("script_id") or "", "删除段", "删除本段前自动存档", title=sg_t.get("title") or "", pid=row.get("project_id") or "")
    db.execute("DELETE FROM script_segments WHERE id=?", (gid,))
    try:
        db.execute("DELETE FROM shot_prompt_versions WHERE shot_id IN (SELECT id FROM shots WHERE segment_id=?)", (gid,))
    except Exception:
        pass
    try:
        db.execute("DELETE FROM shot_takes WHERE shot_id IN (SELECT id FROM shots WHERE segment_id=?)", (gid,))
    except Exception:
        pass
    try:
        db.execute("DELETE FROM shots WHERE segment_id=?", (gid,))
    except Exception:
        pass
    if row:
        rest = db.query("SELECT id FROM script_segments WHERE script_id=? ORDER BY idx", (row["script_id"],))
        for i, r in enumerate(rest, 1):
            db.execute("UPDATE script_segments SET idx=? WHERE id=?", (i, r["id"]))
        try:
            _seg_prune_transitions(row.get("project_id") or "", True, [gid], script_id=row.get("script_id") or "")
        except Exception:
            pass
        try:
            kb_sync.sync_storyboard(row.get("project_id") or "")
        except Exception:
            pass
    return {"ok": True}


@router.post("/api/segments/{gid}/duplicate")
async def duplicate_segment(gid: str):
    """复制本段（插在原段后面）：保留正文/标题/镜头参数/资产槽/提示词；不复制锁稿、审核与已出片版本。"""
    _seg_ensure()
    _seg_shot_ensure()
    sg = db.one("SELECT * FROM script_segments WHERE id=?", (gid,))
    if not sg:
        raise HTTPException(404, "段落不存在")
    script_id = sg.get("script_id") or ""
    rows = db.query("SELECT * FROM script_segments WHERE script_id=? ORDER BY idx, rowid", (script_id,)) or []
    pos = next((i for i, r in enumerate(rows) if r["id"] == gid), len(rows) - 1)
    for r in rows[pos + 1:]:
        db.execute("UPDATE script_segments SET idx=? WHERE id=?", ((r.get("idx") or 0) + 1, r["id"]))
    new_id = db.uid()
    base_title = (sg.get("title") or "段落").strip()
    title = ((base_title[:16] + "（副本）")[:30])
    db.execute("INSERT INTO script_segments(id,project_id,script_id,idx,title,content,duration,status,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
               (new_id, sg.get("project_id") or "", script_id, (sg.get("idx") or (pos + 1)) + 1, title,
                sg.get("content") or "", sg.get("duration") or 5, "待制作", int(time.time())))
    _seg_shot_sync(sg.get("project_id") or "")
    old_sh = db.one("SELECT * FROM shots WHERE segment_id=?", (gid,))
    new_sh = db.one("SELECT * FROM shots WHERE segment_id=?", (new_id,))
    if old_sh and new_sh:
        p = db.jload(old_sh.get("params"), {}) or {}
        p.pop("lockedPrompt", None)
        p["review"] = ""
        p["reviewAt"] = 0
        p.pop("chosenTakeId", None)
        db.execute("UPDATE shots SET params=?, slots=?, prompt=?, prompt_cn=?, prompt_locked=0, prompt_stale='' WHERE id=?",
                   (json.dumps(p, ensure_ascii=False), old_sh.get("slots") or "{}", old_sh.get("prompt") or "", old_sh.get("prompt_cn") or "", new_sh["id"]))
        if str(old_sh.get("prompt") or "").strip():
            stale.mark_prompt_stale(new_sh["id"], "由复制段生成，请核对提示词")
    try:
        _seg_prune_transitions(sg.get("project_id") or "", True, script_id=sg.get("script_id") or "")
    except Exception:
        pass
    return {"ok": True, "segment_id": new_id}


@router.post("/api/segments/{gid}/split")
async def split_segment(gid: str, req: Request):
    """按字符位置拆分本段：前半保留在本段，后半新建为「本段（续）」。"""
    _seg_ensure()
    _seg_shot_ensure()
    sg = db.one("SELECT * FROM script_segments WHERE id=?", (gid,))
    if not sg:
        raise HTTPException(404, "段落不存在")
    b = {}
    try:
        b = await req.json()
    except Exception:
        pass
    content = str(sg.get("content") or "")
    if len(content.strip()) < 6:
        raise HTTPException(400, "本段内容太短，无法拆分")
    try:
        off = int((b or {}).get("offset") or 0)
    except Exception:
        off = 0
    if off <= 0 or off >= len(content):
        off = len(content) // 2
    before = content[:off].rstrip()
    after = content[off:].lstrip()
    if not before or not after:
        raise HTTPException(400, "拆分点太靠前或靠后，请调整拆分位置")
    script_id = sg.get("script_id") or ""
    seg_archive.snapshot(script_id, "拆分段落", "拆分本段前自动存档", title=sg.get("title") or "", pid=sg.get("project_id") or "")
    rows = db.query("SELECT * FROM script_segments WHERE script_id=? ORDER BY idx, rowid", (script_id,)) or []
    pos = next((i for i, r in enumerate(rows) if r["id"] == gid), 0)
    for r in rows[pos + 1:]:
        db.execute("UPDATE script_segments SET idx=? WHERE id=?", ((r.get("idx") or 0) + 1, r["id"]))
    d1 = _seg_duration(before)
    d2 = _seg_duration(after)
    db.execute("UPDATE script_segments SET content=?, duration=? WHERE id=?", (before, d1, gid))
    new_id = db.uid()
    base_title = (sg.get("title") or "段落").strip()
    new_title = ((base_title[:14] + "（续）")[:30])
    db.execute("INSERT INTO script_segments(id,project_id,script_id,idx,title,content,duration,status,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
               (new_id, sg.get("project_id") or "", script_id, (sg.get("idx") or pos + 1) + 1, new_title, after, d2, "待制作", int(time.time())))
    _seg_shot_sync(sg.get("project_id") or "")
    stale.mark_segment_stale(gid, "本段已拆分，请重新生成提示词")
    stale.mark_segment_stale(new_id, "本段由拆分生成，请生成提示词")
    try:
        _seg_prune_transitions(sg.get("project_id") or "", True, script_id=script_id)
    except Exception:
        pass
    return {"ok": True, "segment_id": gid, "new_segment_id": new_id}


@router.post("/api/segments/{gid}/merge-next")
async def merge_segment_next(gid: str, req: Request):
    """把本段与紧接着的下一段合并（正文相加、时长相加）；下一段及其分镜/历史版本/视频版本删除。"""
    _seg_ensure()
    _seg_shot_ensure()
    sg = db.one("SELECT * FROM script_segments WHERE id=?", (gid,))
    if not sg:
        raise HTTPException(404, "段落不存在")
    script_id = sg.get("script_id") or ""
    rows = db.query("SELECT * FROM script_segments WHERE script_id=? ORDER BY idx, rowid", (script_id,)) or []
    pos = next((i for i, r in enumerate(rows) if r["id"] == gid), -1)
    if pos < 0 or pos >= len(rows) - 1:
        raise HTTPException(400, "本段后面没有可合并的下一段")
    nxt = rows[pos + 1]
    seg_archive.snapshot(script_id, "合并段落", "合并下一段前自动存档", title=sg.get("title") or "", pid=sg.get("project_id") or "")
    b = {}
    try:
        b = await req.json()
    except Exception:
        pass
    title = str((b or {}).get("title") or sg.get("title") or "段落")[:30]
    content = (str(sg.get("content") or "").rstrip() + "\n" + str(nxt.get("content") or "").lstrip()).strip()
    dur = _seg_duration(content)
    db.execute("UPDATE script_segments SET title=?, content=?, duration=? WHERE id=?", (title, content, dur, gid))
    nid = nxt["id"]
    try:
        db.execute("DELETE FROM shot_prompt_versions WHERE shot_id IN (SELECT id FROM shots WHERE segment_id=?)", (nid,))
    except Exception:
        pass
    try:
        db.execute("DELETE FROM shot_takes WHERE shot_id IN (SELECT id FROM shots WHERE segment_id=?)", (nid,))
    except Exception:
        pass
    try:
        db.execute("DELETE FROM shots WHERE segment_id=?", (nid,))
    except Exception:
        pass
    db.execute("DELETE FROM script_segments WHERE id=?", (nid,))
    rest = db.query("SELECT id FROM script_segments WHERE script_id=? ORDER BY idx, rowid", (script_id,)) or []
    for i, r in enumerate(rest, 1):
        db.execute("UPDATE script_segments SET idx=? WHERE id=?", (i, r["id"]))
    _seg_shot_sync(sg.get("project_id") or "")
    stale.mark_segment_stale(gid, "本段已合并下一段，请重新生成提示词")
    try:
        _seg_prune_transitions(sg.get("project_id") or "", True, script_id=script_id)
        kb_sync.sync_storyboard(sg.get("project_id") or "")
    except Exception:
        pass
    return {"ok": True, "segment_id": gid}


@router.post("/api/segments/{gid}/move")
async def move_segment(gid: str, req: Request):
    """上移/下移本段：dir=-1 上移，dir=1 下移。"""
    _seg_ensure()
    _seg_shot_ensure()
    sg = db.one("SELECT * FROM script_segments WHERE id=?", (gid,))
    if not sg:
        raise HTTPException(404, "段落不存在")
    b = {}
    try:
        b = await req.json()
    except Exception:
        pass
    try:
        direction = int((b or {}).get("dir") or 0)
    except Exception:
        direction = 0
    if direction not in (-1, 1):
        raise HTTPException(400, "dir 只能是 -1（上移）或 1（下移）")
    rows = db.query("SELECT * FROM script_segments WHERE script_id=? ORDER BY idx, rowid", (sg.get("script_id") or "",)) or []
    ids = [r["id"] for r in rows]
    if gid not in ids:
        raise HTTPException(404, "段落不存在")
    i = ids.index(gid)
    j = i + direction
    if j < 0 or j >= len(ids):
        raise HTTPException(400, "已经在最前/最后，无法移动")
    ids[i], ids[j] = ids[j], ids[i]
    now_i = int(time.time())
    for k, sid_ in enumerate(ids, 1):
        db.execute("UPDATE script_segments SET idx=? WHERE id=?", (k, sid_))
    _seg_shot_sync(sg.get("project_id") or "")
    try:
        _seg_prune_transitions(sg.get("project_id") or "", True, script_id=sg.get("script_id") or "")
    except Exception:
        pass
    return {"ok": True, "segment_id": gid, "moved": direction}


@router.get("/api/projects/{pid}/transitions")
def get_transitions(pid: str):
    d = _trans_load(pid)
    return _trans_public(pid, d)


@router.post("/api/projects/{pid}/transitions")
async def save_transitions(pid: str, req: Request):
    b = await req.json()
    d = _trans_load(pid)
    sid = str(b.get("script_id") or "").strip()
    if "links" in b:
        incoming = b.get("links") or {}
        if sid:
            # 只合并指定集范围内的衔接，避免把其它集未确认的草稿写进正式方案
            scope_ids = set(_trans_all_segments(pid).get(sid) or [])
            merged_links = dict(d.get("links") or {})
            for k, v in incoming.items():
                if k in scope_ids:
                    merged_links[k] = v
            d["links"] = merged_links
        else:
            d["links"] = incoming
    if "confirmed" in b:
        _trans_set_confirm(pid, d, sid, bool(b.get("confirmed")))
    if "auto" in b:
        d["auto"] = bool(b.get("auto"))
    return _trans_persist(pid, d)


def _trans_scene(text):
    m = re.search(r"场景\s*\d+\s*[｜|]\s*([^\n｜|]+)", text or "")
    return m.group(1).strip() if m else ""


def _auto_links_rule(rows):
    links = {}
    prev = None
    for st in rows:
        if prev is None or prev.get("script_id") != st.get("script_id"):
            prev = st
            continue
        _, _, is_text = _trans_rule_one(prev, st)
        links[st["id"]] = is_text
        prev = st
    return links


def _trans_rule_one(prev, st):
    scene = _trans_scene(st.get("content") or "")
    title = st.get("title") or ""
    body = (st.get("content") or "").lstrip()
    if ("空镜" in title) or ("空镜" in body[:20]):
        return "空镜", "段标题/内容为空镜", None
    if body.startswith("（旁白）") or body.startswith("(旁白") or ("时间" in title) or ("转场" in title) or ("字幕" in title):
        t = "文字承接"
    else:
        t = "硬切"
    return t, "", t


async def _auto_links_llm(rows, provider, model, rule_links):
    script_order, groups = [], {}
    for r in rows:
        sid = r.get("script_id")
        if sid not in groups:
            groups[sid] = []
            script_order.append(sid)
        groups[sid].append(r)
    all_lines, idx_map, first_idx = [], {}, set()
    gi = 0
    for sid in script_order:
        last_scene = ""
        for i, r in enumerate(groups[sid]):
            if i == 0:
                first_idx.add(gi)
            idx_map[gi] = r
            content_raw = r.get("content") or ""
            sc = _trans_scene(content_raw)
            if sc:
                last_scene = sc
            content = re.sub(r"\s+", " ", content_raw)[:90]
            scene_tag = last_scene or (r.get("title") or "")[:8] or "未知"
            all_lines.append("[%d]%s 场景:%s 标题:%s｜%s" % (gi, "首段" if i == 0 else "判定", scene_tag, (r.get("title") or "")[:14], content))
            gi += 1
    sys_prompt = ("你是短剧剪辑师，判断相邻两段间的镜头衔接方式。类型只能是："
                  "硬切（同一场景、同一时间，动作或对白直接连续）、"
                  "文字承接（场景/地点变化、时间跳跃、换场，或用旁白/字幕卡过渡）、"
                  "空镜（下一段是环境/空镜/过渡景物镜头）、"
                  "尾帧承接（下一段画面从上一段最后一帧动作连续接上，如同一动作/坠落/奔跑延续）。"
                  "判断要点：优先比较两段的「场景」标签，场景不同基本选文字承接（除非是空镜）；同场景内如果只是新的对白/动作选硬切；"
                  "如果内容明显是上一段动作的直接延续选尾帧承接。不要一律硬切。"
                  "只输出 JSON：{\"links\":{\"编号\":\"类型\"}}，仅列带「判定」的编号，不要任何解释。")
    batch_size = 50
    msgs_list = []
    for bi in range(0, len(all_lines), batch_size):
        chunk = all_lines[bi:bi + batch_size]
        ctx = all_lines[max(0, bi - 1):bi] if bi > 0 else []
        msgs_list.append("为带「判定」的段逐条判定与它上一段的衔接方式：\n" + "\n".join((["[上文参考] " + ctx[-1]] if ctx else []) + chunk))
    sem = asyncio.Semaphore(6)

    async def run_one(msg):
        async with sem:
            last_err = ""
            for attempt in range(3):
                try:
                    text = await llm.chat_once(provider, model, [{"role": "system", "content": sys_prompt}, {"role": "user", "content": msg if attempt == 0 else (msg + "\n\n注意：上次回复不是合法 JSON。请严格只输出一个 JSON 对象 {\"links\":{...}}，不要任何其他文字。")}], temperature=0.1 if attempt == 0 else 0.0, max_tokens=2000)
                    if not (text or "").strip():
                        raise ValueError("empty response")
                    data = extract_json(text)
                    obj = data.get("links") or {}
                    out = {}
                    for k, v in obj.items():
                        try:
                            gi_k = int(str(k).strip().strip("[]"))
                        except Exception:
                            continue
                        row = idx_map.get(gi_k)
                        if not row or gi_k in first_idx:
                            continue
                        t = str(v).strip()
                        if t in ("硬切", "文字承接", "空镜", "尾帧承接", "待处理"):
                            out[row["id"]] = t
                    if not out and obj:
                        print("[trans_llm] sample:", list(obj.items())[:3], "idx_keys:", list(idx_map.keys())[:3])
                    print("[trans_llm] attempt=%d parsed=%d accepted=%d" % (attempt + 1, len(obj), len(out)))
                    if out:
                        return out
                    last_err = "empty links"
                except Exception as e:
                    last_err = type(e).__name__ + ": " + str(e)[:120] + " | head=" + repr(str(locals().get('text', ''))[:120])
            print("[trans_llm] chunk failed:", last_err)
            return {}

    results = await asyncio.gather(*[run_one(m) for m in msgs_list]) if msgs_list else []
    links = {}
    for d in results:
        links.update(d)
    return links


@router.post("/api/projects/{pid}/transitions/auto")
async def auto_transitions(pid: str, req: Request):
    _seg_ensure()
    try:
        b = await req.json()
    except Exception:
        b = {}
    segs = db.query("SELECT * FROM script_segments WHERE project_id=? ORDER BY script_id, idx", (pid,))
    rows = segs if segs else db.query("SELECT * FROM shots WHERE project_id=? ORDER BY script_id, idx", (pid,))
    if b.get("script_id"):
        rows = [r for r in rows if r.get("script_id") == b.get("script_id")]
    _tid_tr = _llm_task(pid, "transitions", "镜头衔接判定" + ("（单集）" if b.get("script_id") else "（全项目）"), {"script_id": b.get("script_id") or "", "count": len(rows)}) if b.get("mode", "llm") == "llm" else ""
    links = _auto_links_rule(rows)
    mode_used = "rule"
    note = ""
    if b.get("mode", "llm") == "llm" and rows:
        provider, model = llm.resolve_purpose_llm("storyboard")
        if not provider or not model:
            note = "未配置写作模型，已用规则判定"
        else:
            try:
                llm_links = await _auto_links_llm(rows, provider, model, links)
                if llm_links:
                    links.update(llm_links)
                    mode_used = "llm"
                    note = "已由大模型判定 %d 个镜头衔接（模型：%s）" % (len(llm_links), model)
                else:
                    note = "大模型未返回有效判定，已回退规则判定"
            except Exception as e:
                note = "大模型判定失败，已回退规则判定：" + str(e)[:120]
    _chk_cancel(_tid_tr)
    valid_ids = {r["id"] for r in rows}
    d = _trans_load(pid)
    # 草稿判定：只把本次判定结果作为 draft_links 返回给前端预览，绝不覆盖正式已保存 links、绝不清除已确认状态
    draft_only = {k: v for k, v in links.items() if k in valid_ids}
    d["auto"] = True
    d["mode"] = mode_used
    pub = _trans_persist(pid, d)
    pub["draft_links"] = draft_only
    pub["draft_script_id"] = str(b.get("script_id") or "")
    if _tid_tr:
        if mode_used == "llm":
            _llm_done(_tid_tr, {"count": len(links), "mode": mode_used, "note": note})
        else:
            _llm_fail(_tid_tr, note or "大模型未返回有效判定")
    pub["note"] = note
    return pub


_PG_CN_SYS = (
    "你是影视提示词翻译。把给定的英文 H3 视频提示词忠实翻译成简体中文：\n"
    "1) 保留原有字段名、字段顺序与英文冒号（subject_definitions / summary / retention_analysis / detailed_description / integrated_multimodal_description / overall_soundscape / non_diegetic_music）；字段名保持英文原样，冒号后的正文译成中文；\n"
    "2) 原样保留所有标签与编号：<Subject N>、<Picture N>、<Audio N>、<Video N>、[Shot N]、At MM:SS.mmm 时间码、(S1)、(S2)、<d>[Chinese] …</d>（<d> 内的对白原文不翻译）、[reference generation]；\n"
    "3) 保留 retention_analysis 里的英文状态值（fully_preserved / partially_preserved / attribute_transfer / weak_reference / fully_copy / partially_copy / reference）；\n"
    "4) 只输出中文译文正文，不要解释、不要 Markdown 代码块、不要增删字段；non_diegetic_music 没有内容（N/A、None、No non-diegetic music.、无背景音乐 等）统一写成两行「non_diegetic_music:」换行「N/A」，不要译成句子；其他字段不要留 N/A、None 等占位符。"
)


async def _pg_translate_cn(text, provider, model):
    """把提示词译成中文对照（保留字段、标签与对白原文）；本地模型不翻译时自动改用在线写作模型。失败返回空串。"""
    return await translate_prompt_cn(text, provider, model)


@router.post("/api/shots/{sid}/prompt/generate")
async def shot_prompt_generate(sid: str, req: Request):
    """导演台：根据本段剧本/镜头信息 + 已选资产卡 + 画风设置，生成 H3 英文镜头提示词并保存。"""
    s = db.one("SELECT * FROM shots WHERE id=?", (sid,))
    if not s:
        raise HTTPException(404, "镜头不存在")
    b = {}
    try:
        b = await req.json()
    except Exception:
        pass
    _override = b.get("preset_override")
    if _override is None and not b.get("model"):
        try:
            _override = json.loads(s.get("params") or "{}").get("presetOverride")
        except Exception:
            _override = None
    dry_run = bool(b.get("dry_run"))
    if not dry_run:
        from . import review as _rv_ed
        _rv_ed.assert_shot_editable(sid)
    if not dry_run and s.get("prompt_locked"):
        raise HTTPException(400, "提示词已锁定，请先解除锁定再重新生成")
    _rules_pg, _pg_model = apply_overrides(_rules(), _override if isinstance(_override, (list, dict)) else None, b.get("model") or project_model(s.get("project_id")) or None)
    _auto_fix = b.get("auto_fix", True) is not False
    instruction = (b.get("instruction") or "").strip()[:2000]
    style_scope = (b.get("style_scope") or "EP").strip()
    style_note = (b.get("style_note") or "").strip()[:1500]
    asset_ids = b.get("asset_ids") if isinstance(b.get("asset_ids"), list) else []
    seg = db.one("SELECT * FROM script_segments WHERE id=?", (s.get("segment_id") or "",)) or {}
    sc = db.one("SELECT title, content FROM scripts WHERE id=?", (s.get("script_id") or "",)) or {}
    proj = db.one("SELECT name FROM projects WHERE id=?", (s.get("project_id") or "",)) or {}
    plan_pg = plan_store.effective(s.get("project_id") or "", s.get("script_id") or "")
    _fmt_pg = str(b.get("format") or plan_pg.get("format") or "ref2va").strip().lower()
    if _fmt_pg in ("flf", "firstlast", "first_last", "fl2va"):
        _fmt_pg = "fl2va"
    if _fmt_pg not in ("t2va", "i2va", "fl2va", "ref2va"):
        _fmt_pg = "ref2va"
    _plan_act = {"none": "不加动作指导", "auto": "按段落剧情自动判断动作强度", "R1": "R1 写实克制（动作幅度小、真实自然）", "R2": "R2 商业高燃（动作有冲击力与节奏）", "R3": "R3 玄幻大招（夸张特效与爆发力）"}.get(str(plan_pg.get("action") or "none").strip(), "")
    _plan_seam = {"auto": "智能衔接（相邻镜头注意动作/空间连续）", "hard": "全部硬切", "custom": "自定义衔接（按段落需要选择）"}.get(str(plan_pg.get("seam") or "auto").strip(), "")
    _plan_pstyle = {"auto": "按镜头自动匹配写法", "keyword": "关键句写法描述", "custom": "使用自定义写法", "import": "导入或建立写法"}.get(str(plan_pg.get("promptStyle") or "auto").strip(), "")
    _plan_lang = {"zh": "中文普通话", "en": "英语", "ja": "日语", "ko": "韩语", "yue": "粤语", "inherit": "沿用原文语言"}.get(str(plan_pg.get("language") or "inherit").strip(), "")
    _plan_work = {"domestic": "国内剧", "overseas": "海外剧", "narration": "解说故事类", "other": "其他"}.get(str(plan_pg.get("workType") or "").strip(), "")
    _plan_aspect = str(plan_pg.get("aspect") or (plan_pg.get("aspects") or [""])[0] or "").strip()
    _plan_style = str(plan_pg.get("styleNote") or "").strip()
    if _plan_style and _plan_style not in (style_note or ""):
        style_note = ((style_note + "；") if style_note else "") + _plan_style
    _plan_pref = []
    if _plan_work:
        _plan_pref.append("作品类型：" + _plan_work)
    if _plan_lang and _plan_lang != "沿用原文语言":
        _plan_pref.append("对白语言：" + _plan_lang + "（原文已有对白保持原语言）")
    if str(plan_pg.get("region") or "").strip():
        _plan_pref.append("发行地区：" + str(plan_pg.get("region")).strip())
    if _plan_aspect:
        _plan_pref.append("画幅比例：" + _plan_aspect)
    if _plan_act:
        _plan_pref.append("动作强度：" + _plan_act)
    if _plan_seam:
        _plan_pref.append("镜头衔接：" + _plan_seam)
    if _plan_pstyle:
        _plan_pref.append("提示词写法：" + _plan_pstyle + (("（" + str(plan_pg.get("promptNote") or "").strip() + "）") if str(plan_pg.get("promptNote") or "").strip() else ""))
    _plan_pref_txt = ("项目创作方案偏好（来自「创作方案」页，必须在提示词中体现）：\n- " + "\n- ".join(_plan_pref) + "\n\n") if _plan_pref else ""
    # 导演台按本段场景、人物状态与场合智能选择角色造型变体（用户未手动锁定时自动匹配并落库，确保提示词与参考图同源）
    try:
        from .. import asset_variants as _av_smart_pg
        await _av_smart_pg.smart_bind_shot_variants(s, seg_text=str((seg or {}).get("content") or ""))
        s = db.one("SELECT * FROM shots WHERE id=?", (sid,)) or s
    except Exception:
        pass
    # 本段槽位 → 参考标签（与导演台一致：只有已就绪的素材才占编号）
    _pg_slots = db.jload(s.get("slots"), {}) or {}
    if not isinstance(_pg_slots, dict):
        _pg_slots = {}
    _asset_cache = {}

    def _pg_asset(_id):
        if _id not in _asset_cache:
            _row_a = db.one("SELECT id,name,kind,prompt,meta,path FROM assets WHERE id=?", (_id,)) or None
            if _row_a:
                try:
                    from .. import asset_variants as _av_spg
                    _row_a = _av_spg.apply_variant_to_asset(s, _row_a)
                except Exception:
                    pass
            _asset_cache[_id] = _row_a
        return _asset_cache[_id]

    # 同物道具槽位去重（如「智能手机」与「手机」同时绑定图3图4导致两个手机主体）：保留一张主卡并写回 DB，使参考图与提示词 <Picture N> 严格一致
    try:
        from .. import physics_guard as _pg_dedup
        _clean_img_pg, _chg_pg, _rem_pg = _pg_dedup.dedup_prop_ids(list(_pg_slots.get("img") or []), lambda x: _pg_asset(x))
        if _chg_pg:
            _pg_slots["img"] = _clean_img_pg
            db.execute("UPDATE shots SET slots=? WHERE id=?", (json.dumps(_pg_slots, ensure_ascii=False), sid))
            s["slots"] = json.dumps(_pg_slots, ensure_ascii=False)
    except Exception:
        pass

    _slot_ids = []
    for _k in ("img", "aud", "vid"):
        for _x in (_pg_slots.get(_k) or []):
            if _x and _x not in _slot_ids:
                _slot_ids.append(_x)
    _ref_tag = {}
    _ref_cnt = {"img": 0, "aud": 0, "vid": 0}
    _ref_name = {"img": "Picture", "aud": "Audio", "vid": "Video"}
    _spg_p_pre = json.loads(s.get("params") or "{}") or {}
    if not isinstance(_spg_p_pre, dict):
        _spg_p_pre = {}
    _wid_early = str(b.get("workflowId") or _spg_p_pre.get("workflowId") or "").strip()
    _early_cap_img = None
    if _wid_early:
        try:
            from .. import workflows as _wf_m0
            _e0, _ = _wf_m0.load_entry(_wid_early)
            if _e0 and _e0.get("use") == "video":
                _im0 = (_e0.get("mapping") or {}).get("images")
                _early_cap_img = len(_im0) if isinstance(_im0, list) else None
        except Exception:
            _early_cap_img = None
    _img_slot_ord = 0
    for _k in ("img", "aud", "vid"):
        for _x in (_pg_slots.get(_k) or []):
            if not _x:
                continue
            _a = _pg_asset(_x)
            if not _a:
                continue
            _mk = str(_a.get("kind") or "").upper()
            if not str(_a.get("path") or "").strip():
                continue
            if _k == "img":
                _img_slot_ord += 1
                if _early_cap_img is not None and _img_slot_ord > _early_cap_img:
                    continue  # 超出图槽容量的图不分配 <Picture N>，防止提示词引用不存在的图
            _ref_cnt[_k] += 1
            _ref_tag[_x] = "<%s %d>" % (_ref_name[_k], _ref_cnt[_k])
    assets = []
    _seen_pg = set()
    for _x in _slot_ids:
        _a = _pg_asset(_x)
        if _a:
            _a["_ref"] = _ref_tag.get(_x, "")
            assets.append(_a)
            _seen_pg.add(_x)
    for aid in asset_ids[:15]:
        if aid in _seen_pg:
            continue
        a = dict(_pg_asset(aid)) if _pg_asset(aid) else None
        if a:
            a["_ref"] = ""
            assets.append(a)
            _seen_pg.add(aid)
    provider, model = llm.resolve_purpose_llm("optimize" if instruction else "vprompt")
    if not provider or not model:
        raise HTTPException(400, "请先在「接口配置 → 写作与分镜」配置大模型")
    _pg_title = (s.get("title") or seg.get("title") or ("第%s段" % (s.get("idx") or ""))).strip()
    _tid_pg = _llm_task(s.get("project_id"), "shot_prompt",
                        ("定向修正提示词：" if instruction else "生成本段提示词：") + _pg_title[:30],
                        {"shot_id": sid})
    scope_label = {"EP": "跟随整集统一画风", "SCN": "跟随本场景画风", "PRJ": "跟随项目统一画风"}.get(style_scope, style_scope)
    # 按当前本地工作流推导提示词格式（单一事实源：工作流图槽 + 首尾帧 + 模型族）
    _spg_p = json.loads(s.get("params") or "{}") or {}
    if not isinstance(_spg_p, dict):
        _spg_p = {}
    if isinstance(b.get("params"), dict):
        _spg_p.update(b.get("params") or {})
    _wid_pg = str(b.get("workflowId") or _spg_p.get("workflowId") or "").strip()
    from .. import workflows as _wf_mod, prompt_format as _pfmt
    _e_pg, _ = _wf_mod.load_entry(_wid_pg) if _wid_pg else (None, None)
    _is_local_wf = bool(_e_pg and _e_pg.get("use") == "video" and str(_spg_p.get("endpoint") or "local") != "cloud")
    _vsl_pg = {}
    for _kk in ("img", "aud", "vid"):
        _arr_v = []
        for _aid_v in _pg_slots.get(_kk) or []:
            if _aid_v and _pg_asset(_aid_v) and str((_pg_asset(_aid_v) or {}).get("path") or "").strip():
                _arr_v.append(_aid_v)
        _vsl_pg[_kk] = _arr_v
    if _is_local_wf:
        _fmt_d = _pfmt.derive_format(_wid_pg, _e_pg, params=_spg_p, slots=_vsl_pg,
                                     shot_duration=_spg_p.get("duration") or s.get("duration") or seg.get("duration"),
                                     default_unet=_spg_p.get("unetFile") or "")
    else:
        # 非本地工作流（云端/未选工作流）按显式格式参数兜底
        _ck = {"ref2va": "h3_ref2va", "t2va": "h3_t2va", "i2va": "h3_fl2va", "fl2va": "h3_fl2va", "flf": "h3_flf"}.get(_fmt_pg, "h3_ref2va")
        _pm0 = str(b.get("model") or project_model(s.get("project_id")) or "h3")
        _mp0 = get_model_profile(_pm0)
        if _mp0 and _mp0.get("id") != "h3" and _mp0.get("kind") != "image":
            _ck = "freeform"
        _dur0 = _pfmt.derive_format(_wid_pg or "x", {"durationMin": None, "durationMax": None, "mapping": {}}, params=_spg_p, slots=_vsl_pg, shot_duration=s.get("duration") or seg.get("duration"))["dur_sec"]
        _fmt_d = {"kind": _ck, "prompt_model": ("h3" if _ck != "freeform" else (_mp0.get("id") if _mp0 else "ltx25")), "dur_sec": _dur0, "img_cap": None, "is_h3": _ck != "freeform"}
    kind_pg = _fmt_d["kind"]
    _non_h3 = (kind_pg == "freeform")
    _pg_model = _fmt_d["prompt_model"]
    _mp = get_model_profile(_pg_model) or {"id": _pg_model, "name": _pg_model, "format": ""}
    _dur_pg = _fmt_d["dur_sec"]
    _rules_pg, _ = apply_overrides(_rules(), _override if isinstance(_override, (list, dict)) else None, _pg_model)
    _img_cap = _fmt_d.get("img_cap") if _is_local_wf else None

    def _pg_asset_full_text(a):
        try:
            _m = db.jload(a.get("meta"), {}) or {}
            if not isinstance(_m, dict):
                _m = {}
        except Exception:
            _m = {}
        _desc = " ".join(str(_m.get("desc") or "").split()).strip()[:500]
        _pr = " ".join(str(a.get("prompt") or "").split()).strip()[:1100]
        if _desc and _desc in _pr:
            return "外观要点：" + _desc + "；完整描述：" + _pr
        if _desc:
            return "外观要点：" + _desc + ("；补充描述：" + _pr if _pr else "")
        return _pr or "（无外观文字描述）"

    def _filter_pg_issues(lst, kind_v):
        out_v = []
        for x in lst or []:
            _cid = str(x.get("id") or "").lower()
            if kind_v != "h3_ref2va" and _cid in ("h6",):
                continue
            if kind_v == "freeform" and _cid in ("h1", "h5"):
                continue
            out_v.append(x)
        return out_v

    _asset_lines = []
    if _non_h3:
        _in_imgs, _ref_only = [], []
        _ord_in = 0
        for a in assets:
            _row = "%s｜%s｜%s" % (a.get("kind") or "素材", a.get("name") or "", _pg_asset_full_text(a))
            if str(a.get("kind") or "").lower() in ("image", "图片", "角色", "场景", "道具", "分镜") or str(a.get("path") or "").lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
                if _img_cap is not None and _ord_in < int(_img_cap) and a.get("_ref"):
                    _ord_in += 1
                    if _img_cap == 1:
                        _in_imgs.append(_row + "（本图就是传给模型的首帧图：开场画面必须与该图的景别、构图、人物姿态和服装完全一致，在此基础上推进动作）")
                    else:
                        _in_imgs.append(_row + ("（作为第 %d 张输入图片传给模型）" % _ord_in))
                elif _img_cap is not None and _ord_in < int(_img_cap) and str(a.get("kind") or "").lower() in ("image", "图片", "角色", "场景", "道具"):
                    # 有 path 但无 _ref（一般不会发生），保守归文字参考
                    _ref_only.append(_row)
                else:
                    _ref_only.append(_row + "（这张不会作为图片传给模型，如需出现在画面中，必须把它的外观、材质、颜色细节自然写进正文描述）")
            else:
                _ref_only.append(_row)
        if _in_imgs:
            _asset_lines.append("【实际作为图片输入模型的素材（模型能直接看到）】\n" + "\n".join("- " + x for x in _in_imgs))
        if _ref_only:
            _asset_lines.append("【仅作文字外观参考的素材（不会作为图片传给模型；若画面需要，必须用文字写准其外观细节，且不得虚构参考图标签）】\n" + "\n".join("- " + x for x in _ref_only))
        asset_txt = "\n\n".join(_asset_lines) or "（未选资产卡素材）"
    else:
        for a in assets:
            _tag_s = a.get("_ref") or ""
            _extra_note = ""
            if _tag_s.startswith("<Picture ") and _img_cap is not None:
                if _img_cap == 1:
                    _extra_note = "（本图作为图生视频的首帧输入，开场第 0 帧与 <Picture 1> 一致）"
                else:
                    _extra_note = "（作为参考图传入模型）"
            elif _tag_s.startswith("<Picture "):
                pass
            _suffix = ("" if _tag_s else ("（无生成文件/超出图槽容量，仅占位文字参考，正文不要给它分配 <Picture> 标签）" if str(a.get("path") or "").strip() else "（未生成文件，仅作设定参考）"))
            _asset_lines.append(((_tag_s + "｜") if _tag_s else "- ") + "%s｜%s｜%s" % (a.get("kind") or "素材", a.get("name") or "", _pg_asset_full_text(a)) + _extra_note + _suffix)
        asset_txt = "\n".join(_asset_lines) or "（未选资产卡素材）"

    _img_roster_pg = []
    for a in assets:
        _tg_i = str(a.get("_ref") or "")
        _m_pi = re.match(r"<Picture\s+(\d+)>", _tg_i, re.I)
        if _m_pi:
            _img_roster_pg.append({"n": int(_m_pi.group(1)), "id": a.get("id"), "name": a.get("name") or "", "kind": a.get("kind") or ""})
    _img_roster_pg.sort(key=lambda x: x["n"])
    _roster_lines_pg = []
    for _r in _img_roster_pg:
        _aa = next((x for x in assets if x.get("id") == _r["id"]), None) or {}
        _roster_lines_pg.append("Picture %d＝%s（%s）" % (_r["n"], _r["name"], str(_aa.get("kind") or "参考图")))
    for _a in assets:
        _tg_a = str(_a.get("_ref") or "")
        if _tg_a.startswith("<Audio") or _tg_a.startswith("<Video"):
            _roster_lines_pg.append(_tg_a.replace("<", "").replace(">", "") + "＝" + str(_a.get("name") or ""))
    _roster_txt_pg = "；\n".join(_roster_lines_pg) if _roster_lines_pg else "（本段未绑定已生成图片的参考素材，按文字描述立 Subject，不要虚构 Picture 编号）"
    sys, _model_for_compose, _use_sk = _pfmt.build_system_and_ctx_contract(kind_pg, _pg_model, _mp, _dur_pg, roster_text=_roster_txt_pg)
    _ctx_pg = compose_prompt_context("prompt", rules=_rules_pg, shot=s, script=sc, model=_model_for_compose, extra={"text": instruction, "script_id": s.get("script_id") or "", "pid": s.get("project_id") or ""})
    _ctx_txt_pg = _ctx_pg.get("text") or ""
    _ctx_lim_pg = 3000 if _non_h3 else 4600
    if len(_ctx_txt_pg) > _ctx_lim_pg:
        _ti_pg = _ctx_txt_pg.rfind("【目标模型适配】")
        _tk_pg = _ctx_txt_pg[_ti_pg:] if _ti_pg >= 0 else ""
        _hk_pg = _ctx_txt_pg[:_ti_pg] if _ti_pg >= 0 else _ctx_txt_pg
        _ctx_txt_pg = _hk_pg[:_ctx_lim_pg] + "\n……（次要规则按预算精简）\n" + _tk_pg
    sys = sys + _ctx_txt_pg
    try:
        from .. import physics_guard as _pg_sys_spg
        sys = sys + _pg_sys_spg.PHYSICS_WRITING_RULE
    except Exception:
        pass
    _sk_user_pg = _ctx_pg.get("user_text") or ""
    _sk_pg = skill_engine.prepare("prompt", s.get("project_id"), ((seg.get("content") or s.get("description") or "")[:800] + " " + instruction)) if _use_sk else None
    if _sk_pg and _use_sk:
        sys = sys + "\n\n" + _sk_pg["text"]
    _ms_rule = _h3_multishot_rule(_dur_pg) if kind_pg in ("h3_t2va", "h3_fl2va", "h3_flf", "h3_ref2va") else ""
    if _ms_rule and kind_pg != "h3_fl2va":
        sys = sys + "\n\n" + _ms_rule
    _lang_zh = str((_mp or {}).get("lang") or "") == "zh" and _non_h3
    user_txt = (
        f"项目：{proj.get('name') or '未命名项目'}\n剧集：{sc.get('title') or '未命名'}\n"
        f"段落 {seg.get('idx') or ''}：{seg.get('title') or s.get('title') or ''}\n"
        f"段落正文（稿件）：\n{(seg.get('content') or s.get('description') or '')[:1400]}\n\n"
        f"镜头信息：景别 {s.get('shot_size') or '—'}；时长 {_dur_pg} 秒（出片目标时长以此为准）；场景 {s.get('scene') or '—'}；画面 {s.get('description') or '—'}；台词 {s.get('dialogue') or '—'}；运镜 {s.get('camera') or '—'}\n\n"
        f"画风：{scope_label}" + (f"（{style_note}）" if style_note else "") + "\n"
        + (f"生成格式：{kind_pg}\n" if not _non_h3 else "")
        + _plan_pref_txt
        + ((_sk_user_pg + "\n\n") if (_sk_user_pg and _use_sk) else "")
        + (f"本段素材参考（本模型不使用任何 <Picture> 标签，严禁在正文写参考标签）：\n{asset_txt}\n\n" if _non_h3
           else (f"已选资产卡素材（带 <Picture N>/<Audio N>/<Video N> 的是本段实际投喂的参考素材，编号只能使用下列真实存在的编号）：\n{asset_txt}\n\n"))
    )
    if (s.get("prompt") or "").strip():
        _old_pg = s.get("prompt") or ""
        if _non_h3:
            user_txt += f"旧提示词（仅作剧情与画面信息参考，必须按本模型自由格式彻底重写，不要保留其中任何 H3 栏名或 <Picture> 标签）：\n{_old_pg[:1500]}\n\n"
        elif kind_pg == "h3_ref2va" and "subject_definitions:" in _old_pg:
            user_txt += f"当前已有提示词（保留原有剧情与对白，按本次要求更新并保持六段结构）：\n{_old_pg[:4000]}\n\n"
        elif kind_pg != "h3_ref2va" and "integrated_multimodal_description:" in _old_pg:
            user_txt += f"当前已有三栏提示词（保留剧情与对白，按本格式契约更新）：\n{_old_pg[:4000]}\n\n"
        else:
            user_txt += f"当前已有其它格式提示词（仅作剧情参考，必须按本次要求的字段结构重写，不要保留旧字段名）：\n{_old_pg[:2000]}\n\n"
    if instruction:
        user_txt += f"本次定向修正指令：{instruction}\n\n"
    if _non_h3:
        user_txt += f"请直接输出符合上方模型契约的{'中文' if _lang_zh else '英文'}连续提示词正文（不要任何栏名、标签或解释）："
    elif kind_pg == "h3_ref2va":
        user_txt += ("特别提醒：上面列出的每一个 <Picture K> 都必须在 subject_definitions 的某个 <Subject N> 定义行内出现（形如 \"<Subject 1> is ... from <Picture 1>, ...\"），"
                     "并且在 detailed_description 的 [Shot 1] 叙述中点名对应的 <Subject N>；<Picture K> 的编号 K 必须与素材清单严格一致。\n")
        user_txt += "请直接输出 H3 Ref2VA 六段式提示词正文（subject_definitions / summary / retention_analysis / detailed_description / overall_soundscape / non_diegetic_music，顺序固定、栏名各起一行加英文冒号）："
    else:
        user_txt += "请直接输出 H3 三栏提示词正文（integrated_multimodal_description / overall_soundscape / non_diegetic_music，栏名各起一行加英文冒号）："
    try:
        out = await llm.chat_once(provider, model, [{"role": "system", "content": sys}, {"role": "user", "content": user_txt}], temperature=0.5, max_tokens=8192, thinking="off")
        if not str(out or "").strip():
            out = await llm.chat_once(provider, model, [{"role": "system", "content": sys}, {"role": "user", "content": user_txt}], temperature=0.45, max_tokens=8192, thinking="off")
    except Exception as e:
        _llm_fail(_tid_pg, f"生成提示词失败：{str(e)[:200]}")
        raise HTTPException(502, f"生成提示词失败：{str(e)[:200]}")
    out = _pfmt.finalize_prompt(kind_pg, out, _dur_pg, len(_img_roster_pg), len(_vsl_pg.get("aud") or []), len(_vsl_pg.get("vid") or []))
    if not out:
        _llm_fail(_tid_pg, "模型没有返回提示词")
        raise HTTPException(502, "模型没有返回提示词正文（可能是思考过程占满输出额度，请重试或更换写作接口）")
    out = writing_spec.clip_prompt(out)
    if not _non_h3:
        out = normalize_prompt_sections(out)
    if kind_pg == "h3_ref2va":
        out = _pfmt.ensure_h3_references(out, _img_roster_pg)
    _pg_issues = _filter_pg_issues(check_text(rules=_rules_pg, scope="prompt", text=out, ctx=shot_check_ctx(s)), kind_pg)
    _exist_codes = {x.get("code") for x in _pg_issues}
    for _fi in _pfmt.check_format_issues(kind_pg, out, _dur_pg, _img_cap, len(_vsl_pg.get("img") or []), len(_vsl_pg.get("aud") or []), len(_vsl_pg.get("vid") or [])):
        if _fi.get("code") not in _exist_codes:
            _pg_issues.append(_fi)
            _exist_codes.add(_fi.get("code"))
    _afix = None
    if _auto_fix and any(x.get("level") == "error" for x in _pg_issues):
        try:
            _fix_sys = (
                "你是短剧视频提示词医生。下面提示词被检查判为错误，请只修正这些错误，严格保持本格式契约要求的结构与写法，只输出修正后的提示词正文，不要解释。\n"
                "需要修正的问题：\n" + "\n".join("- %s %s" % (x.get("code"), x.get("message")) for x in _pg_issues if x.get("level") == "error")
            ) + "\n\n" + sys[:6000]
            _fixed = await llm.chat_once(provider, model, [{"role": "system", "content": _fix_sys}, {"role": "user", "content": out}], temperature=0.2, max_tokens=12000, thinking="off")
            _fixed = _pfmt.finalize_prompt(kind_pg, _fixed, _dur_pg, len(_img_roster_pg), len(_vsl_pg.get("aud") or []), len(_vsl_pg.get("vid") or []))
            _fixed = writing_spec.clip_prompt(_fixed)
            if not _non_h3 and _fixed:
                _fixed = normalize_prompt_sections(_fixed)
            if kind_pg == "h3_ref2va" and _fixed:
                _fixed = _pfmt.ensure_h3_references(_fixed, _img_roster_pg)
            if _fixed and len(_fixed) >= 20:
                _new_issues = _filter_pg_issues(check_text(rules=_rules_pg, scope="prompt", text=_fixed, ctx=shot_check_ctx(s)), kind_pg) + [x for x in _pfmt.check_format_issues(kind_pg, _fixed, _dur_pg, _img_cap, len(_img_roster_pg), len(_vsl_pg.get("aud") or []), len(_vsl_pg.get("vid") or [])) if x.get("level") == "error"]
                _e0 = len([x for x in _pg_issues if x.get("level") == "error"])
                _e1 = len([x for x in _new_issues if x.get("level") == "error"])
                if _e1 <= _e0:
                    out = _fixed; _pg_issues = _new_issues; _afix = {"attempted": True, "improved": _e1 < _e0}
        except Exception:
            _afix = {"attempted": True, "improved": False}
    if kind_pg == "h3_ref2va":
        out = _pfmt.ensure_h3_references(out, _img_roster_pg)
        # 同步刷新最终 issues 列表，避免已补上的引用仍显示旧告警
        _pg_issues = _filter_pg_issues(check_text(rules=_rules_pg, scope="prompt", text=out, ctx=shot_check_ctx(s)), kind_pg)
        _exist_codes2 = {x.get("code") for x in _pg_issues}
        for _fi in _pfmt.check_format_issues(kind_pg, out, _dur_pg, _img_cap, len(_img_roster_pg), len(_vsl_pg.get("aud") or []), len(_vsl_pg.get("vid") or [])):
            if _fi.get("code") not in _exist_codes2:
                _pg_issues.append(_fi)
                _exist_codes2.add(_fi.get("code"))
    _quality = score_prompt(out, _pg_issues)
    if dry_run:
        _llm_done(_tid_pg, {"shot_id": sid, "chars": len(out), "dry_run": True})
        return {"prompt": out, "shot": s, "compose": _ctx_pg["trace"], "issues": _pg_issues, "quality": _quality, "auto_fix": _afix, "dry_run": True, "skills": _ctx_pg["trace"].get("skills")}
    old_p = (s.get("prompt") or "").strip()
    try:
        if old_p and old_p != out:
            db.execute("CREATE TABLE IF NOT EXISTS shot_prompt_versions(id TEXT PRIMARY KEY, shot_id TEXT, prompt TEXT DEFAULT '', source TEXT DEFAULT '', created_at INTEGER)")
            db.execute("INSERT INTO shot_prompt_versions(id,shot_id,prompt,source,created_at) VALUES(?,?,?,?,?)",
                       (db.uid(), sid, old_p, "generate", db.now()))
            rows = db.query("SELECT id FROM shot_prompt_versions WHERE shot_id=? ORDER BY created_at DESC, rowid DESC", (sid,)) or []
            for r in rows[30:]:
                db.execute("DELETE FROM shot_prompt_versions WHERE id=?", (r["id"],))
    except Exception:
        pass
    if _non_h3:
        _cn_pg = ""
        try:
            _raw_cn = await llm.chat_once(provider, model, [{"role": "system", "content": "你是影视提示词翻译。把给定的英文视频提示词完整、忠实翻译成简体中文（引号内的对白原文若已是中文则保留原文，不要翻译英文引号标记；不添加任何字段名、标题或解释，保持自然语言段落）。"}, {"role": "user", "content": out[:6000]}], temperature=0.2, max_tokens=6000, thinking="off")
            _cn_pg = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", (_raw_cn or "").strip()).strip()[:8000]
        except Exception:
            _cn_pg = ""
    else:
        _cn_pg = await _pg_translate_cn(out, provider, model)
    db.execute("UPDATE shots SET prompt=?, prompt_cn=? WHERE id=?", (out, _cn_pg, sid))
    try:
        from .. import write_skills as _wsk_mod
        _sf = db.one("SELECT params FROM shots WHERE id=?", (sid,)) or {}
        _sp = json.loads(_sf.get("params") or "{}")
        if not isinstance(_sp, dict):
            _sp = {}
        _sk_trace = _ctx_pg["trace"].get("skills") or {}
        _sp["skillReceipt"] = _wsk_mod.receipt({"sent": _sk_trace.get("sent") or [], "skipped": _sk_trace.get("skipped") or []})
        db.execute("UPDATE shots SET params=? WHERE id=?", (json.dumps(_sp, ensure_ascii=False), sid))
    except Exception:
        pass
    try:
        stale.clear_prompt_stale(sid)
        if str(out) != str(old_p) and stale.has_takes(sid):
            stale.mark_video_stale(sid, "提示词已更新，现有视频需重新生成")
    except Exception:
        pass
    shot = db.one("SELECT * FROM shots WHERE id=?", (sid,))
    try:
        kb_sync.sync_storyboard(s.get("project_id") or "", s.get("script_id") or "")
    except Exception:
        pass
    _llm_done(_tid_pg, {"shot_id": sid, "chars": len(out), "cn_chars": len(_cn_pg)})
    record_usage(_ctx_pg["trace"], _quality, _pg_issues)
    return {"prompt": out, "prompt_cn": _cn_pg, "shot": shot, "compose": _ctx_pg["trace"], "issues": _pg_issues, "quality": _quality, "auto_fix": _afix, "skills": _ctx_pg["trace"].get("skills")}

@router.post("/api/shots/{sid}/prompt/translate")
async def shot_prompt_translate(sid: str, req: Request):
    """导演台：把英文镜头提示词翻译成中文对照。"""
    s = db.one("SELECT * FROM shots WHERE id=?", (sid,))
    if not s:
        raise HTTPException(404, "镜头不存在")
    b = {}
    try:
        b = await req.json()
    except Exception:
        pass
    text = (b.get("prompt") or s.get("prompt") or "").strip()[:6000]
    if not text:
        raise HTTPException(400, "没有可翻译的提示词")
    provider, model = llm.resolve_purpose_llm("translate")
    if not provider or not model:
        raise HTTPException(400, "请先在「接口配置 → 写作与分镜」配置大模型")
    _tid_pt = _llm_task(s.get("project_id"), "prompt_translate",
                        "生成中文对照：" + (s.get("title") or ("第%s段" % (s.get("idx") or ""))).strip()[:30],
                        {"shot_id": sid})
    try:
        out = await _pg_translate_cn(text, provider, model)
    except Exception as e:
        out = ""
        _llm_fail(_tid_pt, f"生成中文对照失败：{str(e)[:200]}")
        raise HTTPException(502, f"生成中文对照失败：{str(e)[:200]}")
    if not out:
        _llm_fail(_tid_pt, "生成中文对照失败：模型没有返回中文译文")
        raise HTTPException(502, "生成中文对照失败：模型没有返回中文译文")
    try:
        db.execute("UPDATE shots SET prompt_cn=? WHERE id=?", (writing_spec.clip_prompt(out), sid))
    except Exception:
        pass
    _llm_done(_tid_pt, {"shot_id": sid, "chars": len(out)})
    return {"text": writing_spec.clip_prompt(out)}


@router.post("/api/shots/{sid}/generate")
async def shot_image(sid: str, req: Request):
    from . import review as _rv_ed
    _rv_ed.assert_shot_editable(sid)
    s = db.one("SELECT * FROM shots WHERE id=?", (sid,))
    if not s:
        raise HTTPException(404, "镜头不存在")
    b = {}
    try:
        b = await req.json()
    except Exception:
        pass
    prompt = str(b.get("prompt") if b.get("prompt") is not None else (s.get("prompt") or "")).strip()
    if not prompt:
        raise HTTPException(400, "画面提示词为空，请先生成或填写提示词后再生成画面")
    gen_opts = resolve_opts_aspect({**b, "shot_id": sid}, s.get("project_id") or "", s.get("script_id") or "")
    tid = create_task(s["project_id"], "image", {"prompt": prompt, "shot_id": sid, **gen_opts})
    db.execute("UPDATE shots SET status=? WHERE id=?", ("generating", sid))

    async def runner():
        await _run_image_task(tid, s["project_id"], prompt, gen_opts)
        t = db.one("SELECT * FROM tasks WHERE id=?", (tid,))
        res = db.jload(t["result"], {}) if t else {}
        if t and t["status"] == "done" and res.get("asset_id"):
            db.execute("UPDATE shots SET status=?, asset_id=? WHERE id=?", ("done", res["asset_id"], sid))
        else:
            db.execute("UPDATE shots SET status=? WHERE id=?", ("failed", sid))

    asyncio.create_task(runner())
    return {"task_id": tid}


# ---- 批量操作 ----
class _BatchReq:
    """供批量接口内部调用单条路由时使用的最小 Request 替身。"""
    def __init__(self, body=None):
        self._body = body or {}

    async def json(self):
        return self._body


def _batch_shots(sid, b):
    shots = db.query("SELECT * FROM shots WHERE script_id=? ORDER BY idx, rowid", (sid,)) or []
    ids = b.get("shot_ids") if isinstance(b.get("shot_ids"), list) else None
    if ids is not None:
        want = {str(x) for x in ids}
        shots = [s for s in shots if s.get("id") in want]
    return shots


@router.post("/api/scripts/{sid}/batch/prompt-generate")
async def batch_prompt_generate(sid: str, req: Request):
    """批量生成提示词（后台任务）：默认只处理没有提示词或提示词待更新且未锁定的段。"""
    b = {}
    try:
        b = await req.json()
    except Exception:
        pass
    sc = db.one("SELECT * FROM scripts WHERE id=?", (sid,))
    if not sc:
        raise HTTPException(404, "剧本不存在")
    shots = _batch_shots(sid, b or {})
    scope = str((b or {}).get("scope") or "need")
    todo = []
    from . import review as _rv_ed
    for s in shots:
        if s.get("prompt_locked") or _rv_ed.is_shot_accepted(s.get("id")):
            continue
        has_p = bool((s.get("prompt") or "").strip())
        stale_flag = bool(s.get("prompt_stale"))
        if scope == "stale":
            if not stale_flag:
                continue
        elif scope == "missing":
            if has_p:
                continue
        else:
            if has_p and not stale_flag:
                continue
        todo.append(s["id"])
    if not todo:
        return {"count": 0, "task_id": "", "shot_ids": [], "note": "没有需要生成提示词的段（已锁定或已是最新）"}
    pid = sc.get("project_id") or ""
    tid = _llm_task(pid, "shot_prompt", "批量生成提示词 · %d 段" % len(todo), {"script_id": sid, "batch": True, "count": len(todo)})

    async def runner():
        ok = 0
        fail = 0
        errs = []
        total = len(todo)
        for i, sid2 in enumerate(todo, 1):
            if _is_cancelled(tid):
                break
            try:
                await shot_prompt_generate(sid2, _BatchReq({}))
                ok += 1
            except HTTPException as e:
                if e.status_code == 499:
                    break
                fail += 1
                errs.append(str(e.detail)[:100])
            except Exception as e:
                fail += 1
                errs.append(str(e)[:100])
            try:
                update_task(tid, progress=min(99, int(i * 100 / total)))
            except Exception:
                pass
        if _is_cancelled(tid):
            _llm_fail(tid, "已手动停止")
        else:
            _llm_done(tid, {"ok": ok, "fail": fail, "count": total, "errors": errs[:5]})

    asyncio.get_running_loop().create_task(runner())
    return {"count": len(todo), "task_id": tid, "shot_ids": todo}


@router.post("/api/scripts/{sid}/batch/review")
async def batch_review(sid: str, req: Request):
    """批量审核：state=accepted|pending|rework；accepted 只对已采用成片的段生效。"""
    b = {}
    try:
        b = await req.json()
    except Exception:
        pass
    state = str((b or {}).get("state") or "").strip().lower()
    if state not in ("accepted", "pending", "rework"):
        raise HTTPException(400, "state 必须是 accepted / pending / rework")
    shots = _batch_shots(sid, b or {})
    done = 0
    skipped = 0
    from . import review as _rv_ed
    for s in shots:
        if _rv_ed.is_shot_accepted(s.get("id")):
            skipped += 1
            continue
        p = db.jload(s.get("params"), {}) or {}
        if not isinstance(p, dict):
            p = {}
        cur_state = str(p.get("review") or "pending")
        if state == "accepted" and not p.get("chosenTakeId"):
            skipped += 1
            continue
        if cur_state == state and not (state == "accepted" and not p.get("reviewAt")):
            continue
        p["review"] = state
        p["reviewAt"] = int(time.time() * 1000) if state == "accepted" else 0
        if state == "accepted":
            _tid = str(p.get("chosenTakeId") or "")
            if not _tid:
                _tr = db.query("SELECT id FROM shot_takes WHERE shot_id=? AND chosen=1 ORDER BY updated_at DESC LIMIT 1", (s["id"],)) or []
                _tid = str((_tr[0] if _tr else {}).get("id") or "")
            p["reviewedTakeId"] = _tid
            p["reviewedAt"] = p["reviewAt"]
            p["reworkReason"] = ""
        else:
            if state == "pending":
                p["reviewedTakeId"] = ""
                p["reviewedAt"] = 0
            p["reworkReason"] = ""
        db.execute("UPDATE shots SET params=? WHERE id=?", (json.dumps(p, ensure_ascii=False), s["id"]))
        done += 1
    return {"ok": True, "updated": done, "skipped": skipped}


@router.post("/api/scripts/{sid}/batch/video-generate")
async def batch_video_generate(sid: str, req: Request):
    """批量出片：对本集已有提示词、尚未采用成片且不在生成中的段提交视频生成（一次最多 12 段；云端会计费）。"""
    b = {}
    try:
        b = await req.json()
    except Exception:
        pass
    b = b or {}
    from .director import takes_generate
    sc = db.one("SELECT * FROM scripts WHERE id=?", (sid,))
    if not sc:
        raise HTTPException(404, "剧本不存在")
    shots = _batch_shots(sid, b)
    only_failed = bool(b.get("only_failed"))
    force = bool(b.get("force"))
    limit = max(1, min(12, int(b.get("limit") or 12)))
    targets = []
    skipped = 0
    for s in shots:
        p = db.jload(s.get("params"), {}) or {}
        if not isinstance(p, dict):
            p = {}
        if not (s.get("prompt") or "").strip():
            skipped += 1
            continue
        if p.get("chosenTakeId") and not force:
            skipped += 1
            continue
        if s.get("status") == "generating":
            skipped += 1
            continue
        if only_failed and s.get("status") != "failed":
            skipped += 1
            continue
        targets.append(s)
    overflow = max(0, len(targets) - limit)
    targets = targets[:limit]
    created = []
    errors = []
    for s in targets:
        try:
            r = await takes_generate(s["id"], _BatchReq({"count": 1, "endpoint": b.get("endpoint"), "workflowId": b.get("workflowId")}))
            items = r.get("items") or []
            created.append({"shot_id": s["id"], "take_id": (items[0].get("id") if items else ""), "task_id": ((r.get("task_ids") or [""])[0])})
        except HTTPException as e:
            errors.append({"shot_id": s["id"], "error": str(e.detail)[:120]})
        except Exception as e:
            errors.append({"shot_id": s["id"], "error": str(e)[:120]})
    try:
        kb_sync.sync_storyboard(sc.get("project_id") or "", sid)
    except Exception:
        pass
    return {"ok": True, "count": len(created), "items": created, "errors": errors[:8], "skipped": skipped + overflow, "overflow": overflow}


# ---- 旧段落存档 ----
@router.get("/api/projects/{pid}/segment-archives")
def list_segment_archives(pid: str, script_id: str = ""):
    return {"items": seg_archive.list_archives(pid, script_id or "")}


@router.post("/api/scripts/{sid}/segment-archives")
async def create_segment_archive(sid: str, req: Request):
    b = {}
    try:
        b = await req.json()
    except Exception:
        pass
    sc = db.one("SELECT * FROM scripts WHERE id=?", (sid,))
    if not sc:
        raise HTTPException(404, "剧本不存在")
    aid = seg_archive.snapshot(sid, "手动存档", str((b or {}).get("note") or "手动保存当前段落快照")[:80], pid=sc.get("project_id") or "")
    if not aid:
        raise HTTPException(400, "本集还没有段落，无法存档")
    return {"ok": True, "id": aid}


@router.post("/api/segment-archives/{aid}/restore")
def restore_segment_archive(aid: str):
    r, err = seg_archive.restore(aid)
    if err:
        raise HTTPException(404 if "不存在" in err else 400, err)
    return r


@router.delete("/api/segment-archives/{aid}")
def delete_segment_archive(aid: str):
    seg_archive.delete(aid)
    return {"ok": True}


@router.post("/api/projects/{pid}/segments/sync-plan-duration")
async def api_sync_plan_duration(pid: str, req: Request):
    b = {}
    try:
        b = await req.json()
    except Exception:
        pass
    sid_f = str((b or {}).get("script_id") or "")
    res = sync_project_duration(pid, sid_f)
    return res


def assign_segment_durations(segs: list, dur_min: int, dur_max: int) -> dict:
    """区间模式按各段内容（台词字数、旁白、动作叙事量）在 [dur_min, dur_max] 内自动分配最合适秒数：
    先估每段内容时长需求 raw（台词 3.8 字/秒 + 动作 9 字/秒），再用 P15~P85 分位映射拉开到整个区间，避免所有段都挤在下限。"""
    import math as _m
    lo, hi = int(dur_min), int(dur_max)
    out = {}
    if not segs:
        return out
    raws = []
    for sg in segs:
        t = str(sg.get("content") or "")
        t_clean = re.sub(r"——本集完——|---+", " ", t)
        n_all = len(re.sub(r"[\s△■●▲【】\[\]｜|]+", "", t_clean))
        dlg_chars = 0
        speakers = set()
        for raw in t_clean.split("\n"):
            ln = raw.strip()
            if not ln:
                continue
            m = re.match(r"^([^（(\s：:]{1,12})(?:[（(][^）)]*[）)])?\s*[：:]\s*(.+)$", ln)
            if m and m.group(1) not in ("场景", "时间", "地点", "人物", "景别", "画面", "镜头"):
                speakers.add(m.group(1))
                dlg_chars += len(re.findall(r"[\u4e00-\u9fff]", m.group(2)))
            else:
                if ln.startswith("（旁白）") or ln.startswith("(旁白)"):
                    dlg_chars += len(re.findall(r"[\u4e00-\u9fff]", ln))
                for q in re.findall(r"[“\"]([^”\"]{2,120})[”\"]", ln):
                    dlg_chars += len(re.findall(r"[\u4e00-\u9fff]", q))
                    if len(re.findall(r"[\u4e00-\u9fff]", q)) >= 6 and "_inline" not in speakers:
                        speakers.add("_inline")
        act_chars = max(0, n_all - dlg_chars)
        raw_i = dlg_chars / 3.8 + act_chars / 9.0 + max(0, len(speakers) - 1) * 0.4
        raws.append((sg["id"], raw_i))
    if hi <= lo:
        for sid, _ in raws:
            out[sid] = lo
        return out
    vals = sorted(v for _, v in raws)
    n = len(vals)
    def _pct(p):
        if n <= 1:
            return vals[0]
        pos = p * (n - 1)
        i0 = int(_m.floor(pos))
        i1 = min(n - 1, i0 + 1)
        return vals[i0] + (vals[i1] - vals[i0]) * (pos - i0)
    p_lo, p_hi = _pct(0.15), _pct(0.85)
    if p_hi - p_lo < 0.8:
        p_lo, p_hi = vals[0], vals[-1]
    span = max(0.8, p_hi - p_lo)
    for sid, rv in raws:
        norm = max(0.0, min(1.0, (rv - p_lo) / span)) ** 1.3
        d = int(round(lo + norm * (hi - lo)))
        out[sid] = max(lo, min(hi, d))
    return out


def sync_project_duration(pid: str, script_id: str = "", skip_done: bool = False):
    """按创作方案 output.duration（固定值或区间）重算分段时长，并同步 shots.duration / params.duration / 提示词英文总时长秒数。"""
    from .. import prompt_format as _pfmt
    rng = _pfmt.plan_duration_range(pid, script_id)
    if not rng:
        return {"ok": False, "reason": "创作方案中未设置合法的单段时长（可填如 15 或 10-15）", "segmentsUpdated": 0}
    lo, hi = rng
    q = "SELECT * FROM script_segments WHERE project_id=?" + (" AND script_id=?" if script_id else "") + " ORDER BY script_id, idx"
    args = (pid, script_id) if script_id else (pid,)
    segs = db.query(q, args) or []
    _dur_map = assign_segment_durations(segs, lo, hi)
    n_seg, n_shot, n_prompt, skipped_lock, skipped_done = 0, 0, 0, 0, 0
    for sg in segs:
        content = sg.get("content") or ""
        new_d = int(_dur_map.get(sg["id"]) or _seg_duration(content, lo, hi))
        _seg_has_done = False
        try:
            for _sh0 in (db.query("SELECT id, duration FROM shots WHERE segment_id=?", (sg["id"],)) or []):
                if db.one("SELECT id FROM shot_takes WHERE shot_id=? AND status='done' AND chosen=1 LIMIT 1", (_sh0["id"],)):
                    _seg_has_done = True
                    new_d = int(_sh0.get("duration") or new_d)
                    break
        except Exception:
            pass
        if new_d != int(sg.get("duration") or 0):
            db.execute("UPDATE script_segments SET duration=? WHERE id=?", (new_d, sg["id"]))
            n_seg += 1
        dur_str = str(new_d)
        shots_l = db.query("SELECT id, duration, prompt, params, prompt_locked FROM shots WHERE segment_id=?", (sg["id"],)) or []
        for sh in shots_l:
            # 已出片且被采用的段落保持与成片一致的时长，避免改区间后音画错位
            try:
                _done_tk = db.one("SELECT id FROM shot_takes WHERE shot_id=? AND status='done' AND chosen=1 LIMIT 1", (sh["id"],))
            except Exception:
                _done_tk = None
            try:
                _cur_sh_d = int(float(sh.get("duration") or 0))
            except Exception:
                _cur_sh_d = 0
            sh_d = _cur_sh_d if (_done_tk and _cur_sh_d > 0) else int(new_d)
            if _done_tk:
                skipped_done += 1
            sh_dur_str = str(sh_d)
            try:
                p_dict = json.loads(sh.get("params") or "{}") or {}
                if not isinstance(p_dict, dict):
                    p_dict = {}
            except Exception:
                p_dict = {}
            _p_dur_old = str(p_dict.get("duration") or "")
            p_dict["duration"] = sh_dur_str
            old_p = str(sh.get("prompt") or "")
            new_p = old_p
            if old_p and not sh.get("prompt_locked"):
                if not _done_tk and sh_d != _cur_sh_d:
                    new_p = _pfmt.fix_false_weak_reference(_pfmt.retime_prompt_durations(old_p, sh_d, old_dur_hint=_cur_sh_d))
            elif old_p and sh.get("prompt_locked") and (not _done_tk) and sh_d != _cur_sh_d:
                skipped_lock += 1
            if sh_d != _cur_sh_d or new_p != old_p or _p_dur_old != sh_dur_str:
                db.execute("UPDATE shots SET duration=?, params=?, prompt=? WHERE id=?", (sh_d, json.dumps(p_dict, ensure_ascii=False), new_p, sh["id"]))
                n_shot += 1
            if new_p != old_p:
                n_prompt += 1
                try:
                    db.execute("CREATE TABLE IF NOT EXISTS shot_prompt_versions(id TEXT PRIMARY KEY, shot_id TEXT, prompt TEXT DEFAULT '', source TEXT DEFAULT '', created_at INTEGER)")
                    db.execute("INSERT INTO shot_prompt_versions(id,shot_id,prompt,source,created_at) VALUES(?,?,?,?,?)",
                               (db.uid(), sh["id"], old_p, "plan-duration-sync", db.now()))
                except Exception:
                    pass
    return {"ok": True, "range": [lo, hi], "segmentsUpdated": n_seg, "shotsUpdated": n_shot, "promptsUpdated": n_prompt, "skippedLockedPrompts": skipped_lock, "skippedDoneSegments": skipped_done}

