"""剧本 / 分镜路由：剧集 CRUD、查重、重新分集、一键拆镜、镜头编辑。"""
import asyncio
import difflib
import json
import os
import re
import time
from typing import Optional

from fastapi import APIRouter, HTTPException, Request

from .. import db, kb_sync, llm, plan_store, seg_archive, skill_engine, stale
from ..ep_split import split_episodes_by_headings
from ..common import _chk_cancel, _llm_done, _llm_fail, _llm_task, create_task, extract_json
from ..rules import _preset_prompt, _rules
from ..preset_engine import compose_prompt_context, check_text, shot_check_ctx

def _seg_ensure():
    try:
        db.execute("CREATE TABLE IF NOT EXISTS script_segments(id TEXT PRIMARY KEY, project_id TEXT, script_id TEXT, idx INTEGER, title TEXT DEFAULT '', duration INTEGER DEFAULT 0, content TEXT DEFAULT '', status TEXT DEFAULT '待制作', created_at INTEGER)")
    except Exception:
        pass


def _prompt_ver_ensure():
    try:
        db.execute("CREATE TABLE IF NOT EXISTS shot_prompt_versions(id TEXT PRIMARY KEY, shot_id TEXT, prompt TEXT DEFAULT '', source TEXT DEFAULT '', created_at INTEGER)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_spv_shot ON shot_prompt_versions(shot_id, created_at)")
    except Exception:
        pass


def _reset_project_transitions(pid, prune=True):
    """剧集/段落变化后清理失效的镜头衔接记录；按集确认：仅清理快照已失效的集，不影响其它集。"""
    try:
        from .segments import _trans_load, _trans_persist, _trans_all_segments
        d = _trans_load(pid)
        links = d.get("links") or {}
        if prune:
            ids = {r["id"] for r in (db.query("SELECT id FROM script_segments WHERE project_id=?", (pid,)) or [])}
            links = {k: v for k, v in links.items() if k in ids}
        d["links"] = links
        cur = _trans_all_segments(pid)
        cs = d.setdefault("confirmed_by_script", {})
        for sid_ in list(cs.keys()):
            rec = cs.get(sid_)
            if sid_ not in cur or not isinstance(rec, dict) or rec.get("ids") != list(cur.get(sid_) or []):
                cs.pop(sid_, None)
        _trans_persist(pid, d)
    except Exception:
        pass


def save_shot_prompt_version(shot_id, prompt, source="edit"):
    p = str(prompt or "").strip()
    if not shot_id or not p:
        return
    try:
        _prompt_ver_ensure()
        db.execute("INSERT INTO shot_prompt_versions(id,shot_id,prompt,source,created_at) VALUES(?,?,?,?,?)",
                   (db.uid(), shot_id, p, source or "edit", db.now()))
        rows = db.query("SELECT id FROM shot_prompt_versions WHERE shot_id=? ORDER BY created_at DESC, rowid DESC", (shot_id,)) or []
        for r in rows[30:]:
            db.execute("DELETE FROM shot_prompt_versions WHERE id=?", (r["id"],))
    except Exception:
        pass


router = APIRouter()


_CN_NUM = {"零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_EP_RE = re.compile(r"第\s*([0-9]+|[零一二两三四五六七八九十百千万]+)\s*[集话章节回]")


def _cn_to_int(s):
    s = (s or "").strip()
    if not s:
        return None
    if s.isdigit():
        return int(s)
    total, section, num = 0, 0, 0
    for ch in s:
        if ch in _CN_NUM:
            num = _CN_NUM[ch]
        elif ch == "十":
            section += (num or 1) * 10
            num = 0
        elif ch == "百":
            section += (num or 1) * 100
            num = 0
        elif ch == "千":
            section += (num or 1) * 1000
            num = 0
        elif ch == "万":
            total += (section + num) * 10000
            section, num = 0, 0
        else:
            return None
    return total + section + num


def _order_scripts(rows):
    """按「第 N 集」集号升序（与项目系统目录一致）；无集号的按创建顺序排后面。"""
    def num_of(r, i):
        m = _EP_RE.search(r.get("title") or "")
        if m:
            try:
                n = _cn_to_int(m.group(1))
                if n is not None:
                    return n
            except Exception:
                pass
        return i + 1

    indexed = [(num_of(r, i), i, r) for i, r in enumerate(rows or [])]
    indexed.sort(key=lambda x: (x[0], x[1]))
    return [x[2] for x in indexed]


@router.get("/api/projects/{pid}/scripts")
def list_scripts(pid: str, light: int = 0):
    if light:
        rows = db.query("SELECT id, project_id, title, created_at, updated_at, length(content) AS chars FROM scripts WHERE project_id=? ORDER BY created_at, rowid", (pid,)) or []
        for r in rows:
            r["content"] = ""
        return _order_scripts(rows)
    rows = db.query("SELECT * FROM scripts WHERE project_id=? ORDER BY created_at, rowid", (pid,)) or []
    return _order_scripts(rows)


@router.get("/api/scripts/{sid}")
def get_script(sid: str):
    r = db.one("SELECT * FROM scripts WHERE id=?", (sid,))
    if not r:
        raise HTTPException(404, "剧本不存在")
    return r



@router.get("/api/projects/{pid}/blueprint")
def get_project_blueprint(pid: str):
    """读取项目的季集大纲蓝图（制片总控台专用规划数据，独立于正式剧本正文）。"""
    v = db.get_setting("hub_blueprint_" + str(pid), {})
    return v if isinstance(v, dict) else {}


@router.post("/api/projects/{pid}/blueprint")
async def save_project_blueprint(pid: str, req: Request):
    """保存项目的季集大纲蓝图 JSON。"""
    b = await req.json()
    if not isinstance(b, dict):
        raise HTTPException(400, "蓝图格式必须为对象")
    clean = {
        "seasons": b.get("seasons") if isinstance(b.get("seasons"), dict) else {},
        "items": b.get("items") if isinstance(b.get("items"), list) else [],
        "inited": True,
        "updated_at": int(db.now()),
    }
    clean["items"] = clean["items"][:1000]
    db.set_setting("hub_blueprint_" + str(pid), clean)
    return clean


@router.post("/api/projects/{pid}/scripts/reorder")
async def reorder_scripts(pid: str, req: Request):
    """按指定 script_ids 顺序重排正式剧本：重排 created_at 保证列表顺序，并按新序号重拼「第N集」前缀。"""
    import re as _re
    b = await req.json()
    raw_ids = b.get("script_ids") if isinstance(b.get("script_ids"), list) else []
    want = []
    for x in raw_ids:
        sid = str(x or "").strip()
        if sid and sid not in want:
            want.append(sid)
    rows = db.query("SELECT id,title,content,created_at FROM scripts WHERE project_id=? ORDER BY created_at, rowid", (pid,)) or []
    by_id = {r["id"]: r for r in rows}
    ordered_ids = [sid for sid in want if sid in by_id]
    for r in rows:
        if r["id"] not in ordered_ids:
            ordered_ids.append(r["id"])
    if not ordered_ids:
        return []
    base = min(int(r.get("created_at") or 0) for r in rows)
    t_now = int(db.now())
    re_ep = _re.compile(r"^第\s*[0-9一二三四五六七八九十百千]+\s*[集话章]\s*[·\-—_.:：、\s]*")
    for idx, sid in enumerate(ordered_ids):
        r = by_id[sid]
        sub = re_ep.sub("", r.get("title") or "").strip()
        new_title = f"第{idx + 1}集" + ((" " + sub) if sub else "")
        new_created = (base if base > 0 else t_now - len(ordered_ids) * 10) + idx * 2
        db.execute("UPDATE scripts SET title=?, created_at=?, updated_at=? WHERE id=? AND project_id=?",
                   (new_title, new_created, t_now, sid, pid))
        try:
            kb_sync.sync_script(sid)
        except Exception:
            pass
    return db.query("SELECT * FROM scripts WHERE project_id=? ORDER BY created_at, rowid", (pid,)) or []


@router.post("/api/projects/{pid}/scripts")
async def create_script(pid: str, req: Request):
    b = await req.json()
    # fix-F7: 空内容不允许保存（旧行为会落一条 0 字剧本 → 项目库里多出一份 0 字节空壳 .md）
    if not str(b.get("content") or "").strip():
        raise HTTPException(400, "内容为空，不能保存")
    sid = db.uid()
    t = db.now()
    db.execute("INSERT INTO scripts(id,project_id,title,content,created_at,updated_at) VALUES(?,?,?,?,?,?)",
               (sid, pid, b.get("title") or "未命名剧本", b.get("content") or "", t, t))
    try:
        kb_sync.sync_script(sid)
    except Exception:
        pass
    return db.one("SELECT * FROM scripts WHERE id=?", (sid,))


@router.post("/api/projects/{pid}/scripts/bulk-import")
async def bulk_import_scripts(pid: str, req: Request):
    b = await req.json()
    if not db.one("SELECT id FROM projects WHERE id=?", (pid,)):
        raise HTTPException(404, "项目不存在")
    raw_eps = b.get("episodes") or []
    if not isinstance(raw_eps, list) or not raw_eps:
        raise HTTPException(400, "导入分集列表为空")
    if len(raw_eps) > 300:
        raise HTTPException(400, "单次最多导入 300 集，请分批导入")
    cleaned = []
    total_chars = 0
    for i, e in enumerate(raw_eps):
        if not isinstance(e, dict):
            continue
        c = str(e.get("content") or "").strip()
        if not c:
            continue
        total_chars += len(c)
        if total_chars > 600000:
            raise HTTPException(400, "导入正文总量过大（超过 60 万字），请分批导入")
        title = str(e.get("title") or "").strip() or f"第{i + 1}集"
        cleaned.append((title[:80], c))
    if not cleaned:
        raise HTTPException(400, "导入的分集正文均为空")
    out = []
    now_t = db.now()
    for title, content in cleaned:
        sid = db.uid()
        db.execute("INSERT INTO scripts(id,project_id,title,content,created_at,updated_at) VALUES(?,?,?,?,?,?)",
                   (sid, pid, title, content, now_t, now_t))
        try:
            kb_sync.sync_script(sid)
        except Exception:
            pass
        out.append(db.one("SELECT * FROM scripts WHERE id=?", (sid,)))
        now_t += 0.001  # 保证 created_at 微差保持插入顺序
    db.execute("UPDATE projects SET updated_at=? WHERE id=?", (db.now(), pid))
    return {"ok": True, "count": len(out), "scripts": out}


@router.get("/api/projects/{pid}/script-history")
def list_script_history(pid: str, script_id: Optional[str] = None):
    try:
        db.execute("CREATE TABLE IF NOT EXISTS script_history(id TEXT PRIMARY KEY, script_id TEXT, project_id TEXT, title TEXT, content TEXT, created_at INTEGER)")
    except Exception:
        pass
    if script_id:
        return db.query("SELECT * FROM script_history WHERE project_id=? AND script_id=? ORDER BY created_at DESC LIMIT 100", (pid, script_id))
    return db.query("SELECT * FROM script_history WHERE project_id=? ORDER BY created_at DESC LIMIT 100", (pid,))


@router.patch("/api/scripts/{sid}")
async def update_script(sid: str, req: Request):
    b = await req.json()
    cur = db.one("SELECT * FROM scripts WHERE id=?", (sid,))
    new_title = b.get("title") if b.get("title") is not None else ((cur or {}).get("title") or "")
    new_content = b.get("content") if b.get("content") is not None else ((cur or {}).get("content") or "")
    # fix-F7: 空内容不允许保存
    if not str(new_content or "").strip():
        raise HTTPException(400, "内容为空，不能保存")
    if cur and (cur.get("title") != new_title or (cur.get("content") or "") != (new_content or "")):
        try:
            db.execute("CREATE TABLE IF NOT EXISTS script_history(id TEXT PRIMARY KEY, script_id TEXT, project_id TEXT, title TEXT, content TEXT, created_at INTEGER)")
            db.execute("INSERT INTO script_history(id,script_id,project_id,title,content,created_at) VALUES(?,?,?,?,?,?)",
                       (db.uid(), sid, cur.get("project_id"), cur.get("title") or "", cur.get("content") or "", db.now()))
            old = db.query("SELECT id FROM script_history WHERE script_id=? ORDER BY created_at DESC", (sid,))
            for r in old[50:]:
                db.execute("DELETE FROM script_history WHERE id=?", (r["id"],))
        except Exception:
            pass
    db.execute("UPDATE scripts SET title=?, content=?, updated_at=? WHERE id=?", (new_title, new_content, db.now(), sid))
    if cur and (cur.get("title") != new_title or (cur.get("content") or "") != (new_content or "")):
        try:
            stale.mark_script_stale(sid, "剧本已更新，请核对并重新生成提示词")
        except Exception:
            pass
    try:
        kb_sync.sync_script(sid)
    except Exception:
        pass
    return db.one("SELECT * FROM scripts WHERE id=?", (sid,))


def _purge_script_rows(sid: str):
    """彻底删除剧本及其全部内容、分镜、生成素材（含磁盘文件）与关联文档。"""
    row = db.one("SELECT * FROM scripts WHERE id=?", (sid,)) or {}
    pid = row.get("project_id") or ""
    shot_rows = db.query("SELECT id, asset_id FROM shots WHERE script_id=?", (sid,)) or []
    shot_ids = [r["id"] for r in shot_rows]
    shot_id_set = set(shot_ids)
    # 收集与剧本/分镜直接关联的生成素材 id
    cand_asset_ids = set(r.get("asset_id") for r in shot_rows if r.get("asset_id"))
    try:
        for tr in (db.query("SELECT asset_id, file FROM shot_takes WHERE shot_id IN (SELECT id FROM shots WHERE script_id=?)", (sid,)) or []):
            if tr.get("asset_id"):
                cand_asset_ids.add(tr["asset_id"])
    except Exception:
        pass
    # 兼容 meta JSON 里标记了 script_id / shot_id 的素材
    asset_del_paths = []
    if pid:
        for ar in (db.query("SELECT id, path, meta FROM assets WHERE project_id=?", (pid,)) or []):
            hit = ar["id"] in cand_asset_ids
            if not hit and ar.get("meta"):
                try:
                    mj = json.loads(ar["meta"])
                    if mj.get("script_id") == sid or (mj.get("shot_id") and mj.get("shot_id") in shot_id_set):
                        hit = True
                except Exception:
                    pass
            if hit:
                cand_asset_ids.add(ar["id"])
                if ar.get("path"):
                    asset_del_paths.append(ar["path"])
    if cand_asset_ids:
        for aid in cand_asset_ids:
            r = db.one("SELECT path FROM assets WHERE id=?", (aid,)) or {}
            if r.get("path") and r["path"] not in asset_del_paths:
                asset_del_paths.append(r["path"])
            try:
                db.execute("DELETE FROM assets WHERE id=?", (aid,))
            except Exception:
                pass
    try:
        kb_sync.delete_script_docs(sid)
    except Exception:
        pass
    try:
        db.execute("DELETE FROM shot_prompt_versions WHERE shot_id IN (SELECT id FROM shots WHERE script_id=?)", (sid,))
    except Exception:
        pass
    try:
        db.execute("DELETE FROM shot_takes WHERE shot_id IN (SELECT id FROM shots WHERE script_id=?)", (sid,))
    except Exception:
        pass
    try:
        db.execute("DELETE FROM shot_keyframes WHERE shot_id IN (SELECT id FROM shots WHERE script_id=?)", (sid,))
    except Exception:
        pass
    db.execute("DELETE FROM shots WHERE script_id=?", (sid,))
    try:
        db.execute("DELETE FROM script_segments WHERE script_id=?", (sid,))
    except Exception:
        pass
    try:
        db.execute("DELETE FROM script_history WHERE script_id=?", (sid,))
    except Exception:
        pass
    db.execute("DELETE FROM scripts WHERE id=?", (sid,))
    # 删除已无其他引用的素材文件与临时分镜目录
    asset_root = os.path.join(db.DATA_DIR, "assets")
    for rel in set(asset_del_paths):
        try:
            other = (db.one("SELECT COUNT(*) AS n FROM assets WHERE path=?", (rel,)) or {}).get("n") or 0
        except Exception:
            other = 1
        try:
            other_takes = (db.one("SELECT COUNT(*) AS n FROM shot_takes WHERE file=?", (rel,)) or {}).get("n") or 0
        except Exception:
            other_takes = 0
        fp = os.path.join(asset_root, rel)
        if other == 0 and other_takes == 0 and rel and os.path.isfile(fp):
            try:
                os.remove(fp)
            except Exception:
                pass

    # 若属于小说系统承载项目，同步删除小说内对应剧本镜像，防止下次切模式复活
    try:
        for nb in (db.query("SELECT id FROM novel_books WHERE drama_pid=?", (pid,)) or []):
            db.execute("DELETE FROM novel_scripts WHERE book_id=? AND script_id=?", (nb["id"], sid))
    except Exception:
        pass
    if pid:
        try:
            _reset_project_transitions(pid, prune=True)
        except Exception:
            pass
        try:
            kb_sync.sync_storyboard(pid)
        except Exception:
            pass
    return {"ok": True}


@router.delete("/api/scripts/{sid}")
def delete_script(sid: str, confirm_name: str = ""):
    row = db.one("SELECT * FROM scripts WHERE id=?", (sid,))
    if not row:
        raise HTTPException(404, "剧本不存在")
    expected = (row.get("title") or "").strip() or "未命名"
    if (confirm_name or "").strip() != expected:
        raise HTTPException(400, "请输入完整剧本名称以确认删除")
    return _purge_script_rows(sid)


STORYBOARD_SYSTEM = """你是资深分镜师。把剧本拆成镜头，严格只输出 JSON，不要任何解释。
JSON 格式：
{"shots":[{"title":"分镜标题(<=10字)","scene":"场景","shot_size":"景别(特写/近景/中景/全景/远景)","duration":"时长如 3s",
"description":"画面描述，具体到人物位置、朝向、光线","dialogue":"台词，无则空字符串","camera":"运镜","prompt":"用于 AI 生图的英文提示词"}]}
每个镜头都要有画面感，描述要能直接拿去生图。"""


@router.post("/api/projects/{pid}/storyboard/generate")
async def gen_storyboard(pid: str, req: Request):
    b = await req.json()
    script = db.one("SELECT * FROM scripts WHERE id=?", (b.get("script_id"),))
    if not script:
        raise HTTPException(404, "剧本不存在")
    _tid_sb = _llm_task(pid, "storyboard", "一键解析剧本：" + (script.get("title") or "")[:30], {"script_id": script["id"]})
    provider, model = None, None
    pid_s = b.get("provider_id")
    model_s = b.get("model")
    if not pid_s:
        provider, model = llm.resolve_purpose_llm("storyboard")
    else:
        provider, model = llm.resolve_llm(pid_s, model_s)
    if not provider or not model:
        _llm_fail(_tid_sb, "未配置写作模型")
        raise HTTPException(400, "请先在「接口配置 → 写作与分镜」配置大模型")
    instruction = b.get("instruction") or "按剧情节奏拆分，每个镜头 2-5 秒，镜头数量按内容自适应。"
    _ctx_sb = compose_prompt_context("storyboard", script=script)
    _sk_sb = skill_engine.prepare("storyboard", pid, (script.get("title") or "") + " " + (script.get("content") or "")[:1500])
    _sys_sb = ((_rules().get("storyboard_prompt") or "").strip() or STORYBOARD_SYSTEM) + _ctx_sb["text"]
    if _sk_sb:
        _sys_sb += "\n\n" + _sk_sb["text"]
    msgs = [
        {"role": "system", "content": _sys_sb},
        {"role": "user", "content": f"剧本标题：{script['title']}\n\n{script['content']}\n\n分镜要求：{instruction}"},
    ]
    try:
        text = await skill_engine.run_once(provider, model, msgs, _sk_sb, temperature=0.4)
    except Exception as e:
        bk = db.get_setting("backup_llm", {}) or {}
        bk_p = llm.get_provider(bk.get("provider_id")) if bk.get("provider_id") else None
        bk_model = (bk.get("model") or (bk_p["models"][0] if bk_p and bk_p.get("models") else "")) if bk_p else ""
        if bk.get("enabled") and bk_p and bk_model:
            try:
                text = await skill_engine.run_once(bk_p, bk_model, msgs, _sk_sb, temperature=0.4)
            except Exception as e2:
                _llm_fail(_tid_sb, f"主接口 {str(e)[:100]}；备用接口 {str(e2)[:100]}")
                raise HTTPException(500, f"生成分镜失败：主接口 {str(e)[:100]}；备用接口 {str(e2)[:100]}")
        else:
            _llm_fail(_tid_sb, f"生成分镜失败：{e}")
            raise HTTPException(500, f"生成分镜失败：{e}")
    try:
        data = extract_json(text)
        shots = data.get("shots") or []
    except Exception as e:
        _llm_fail(_tid_sb, f"模型返回无法解析：{e}")
        raise HTTPException(500, f"生成分镜失败：模型返回无法解析（{e}）")
    if not shots:
        _llm_fail(_tid_sb, "模型没有返回分镜")
        raise HTTPException(500, "模型没有返回分镜")
    _chk_cancel(_tid_sb)
    try:
        db.execute("DELETE FROM shot_prompt_versions WHERE shot_id IN (SELECT id FROM shots WHERE script_id=?)", (script["id"],))
    except Exception:
        pass
    db.execute("DELETE FROM shots WHERE script_id=?", (script["id"],))
    for i, s in enumerate(shots, 1):
        db.execute(
            "INSERT INTO shots(id,project_id,script_id,idx,title,scene,shot_size,duration,description,dialogue,camera,prompt,created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (db.uid(), pid, script["id"], i, s.get("title", ""), s.get("scene", ""), s.get("shot_size", ""),
             s.get("duration", ""), s.get("description", ""), s.get("dialogue", ""), s.get("camera", ""), s.get("prompt", ""), db.now()))
    db.execute("UPDATE projects SET updated_at=? WHERE id=?", (db.now(), pid))
    try:
        kb_sync.sync_storyboard(pid, script["id"])
    except Exception:
        pass
    _llm_done(_tid_sb, {"count": len(shots), "episode": script.get("title")})
    return {"count": len(shots), "shots": db.query("SELECT * FROM shots WHERE script_id=? ORDER BY idx", (script["id"],)), "compose": _ctx_sb["trace"]}


@router.get("/api/projects/{pid}/shots")
def list_shots(pid: str, script_id: Optional[str] = None, segmented: int = 0):
    sql = "SELECT * FROM shots WHERE project_id=?"
    args = [pid]
    if script_id:
        sql += " AND script_id=?"
        args.append(script_id)
    if segmented:
        sql += " AND segment_id != '' AND segment_id IS NOT NULL"
    sql += " ORDER BY script_id, idx"
    return db.query(sql, tuple(args))


def _norm_script(s: str) -> str:
    return re.sub(r"[\s\u3000，。！？、；：,.!?;:\"'“”‘’（）()【】\[\]《》<>·—\-…~`@#%^&*+=|\\/]+", "", s or "")


@router.post("/api/projects/{pid}/scripts/check")
async def check_script(pid: str, req: Request):
    import difflib
    rules = _rules()
    b = await req.json()
    text = (b.get("content") or "").strip()
    cur_id = b.get("script_id") or ""
    nt = _norm_script(text)
    try:
        threshold = float(rules.get("duplicate_threshold", 0.72))
    except Exception:
        threshold = 0.72
    threshold = max(0.3, min(0.99, threshold))
    dups = []
    rows = db.query("SELECT id,title,content FROM scripts WHERE project_id=?", (pid,))
    for r in rows:
        if r["id"] == cur_id:
            continue
        nc = _norm_script(r.get("content") or "")
        if not nc or not nt:
            continue
        sm = difflib.SequenceMatcher(None, nt[:6000], nc[:6000], autojunk=False)
        ratio = sm.ratio()
        matched = sum(m.size for m in sm.get_matching_blocks())
        overlap = matched / max(1, min(len(nt), len(nc)))
        contained = (len(nc) >= 40 and nc in nt) or (len(nt) >= 40 and nt in nc)
        score = max(ratio, overlap, 1.0 if contained else 0.0)
        if score >= threshold:
            dups.append({"type": "duplicate", "script_id": r["id"], "title": r.get("title") or "", "similarity": round(score, 2), "contained": bool(contained)})
    try:
        min_len = int(rules.get("repeated_min_len", 20))
    except Exception:
        min_len = 20
    paras = [p.strip() for p in re.split(r"\n+", text) if len(p.strip()) >= max(6, min_len)] if rules.get("check_repeated", True) else []
    seen = set()
    repeated = 0
    samples = []
    for p in paras:
        k = _norm_script(p)
        if k in seen:
            repeated += 1
            if len(samples) < 3 and p[:40] not in samples:
                samples.append(p[:40])
        else:
            seen.add(k)
    check_issues = []
    try:
        _cur_title = b.get("title") or ""
        if not _cur_title and cur_id:
            _cr = db.one("SELECT title FROM scripts WHERE id=?", (cur_id,)) or {}
            _cur_title = _cr.get("title") or ""
        check_issues = check_text(rules=rules, scope="script", text=text, ctx={"scripts": rows, "script_id": cur_id, "cur_title": _cur_title})
    except Exception:
        check_issues = []
    return {"duplicates": dups, "issues": dups + check_issues, "check_issues": check_issues, "repeated": repeated, "repeated_samples": samples, "chars": len(text)}


RESPLIT_SYSTEM = """你是短剧剧本的分集整理助手。用户给出一份剧本（可能混有重复段落、重复分集，或分集标题不规范）。
请只做「分集切分与去重整理」，严禁缩写、概括或改写原文正文：
- 保留本段全部剧情、场景、动作与人物对白，正文长度以原文为准（原文多少字就保留多少字），绝不把多集剧情压缩成摘要；
- 若原文中已有明确的「第N集」分集标题，必须按原标题边界切分，一集标题对应一集，不要合并，也不要把单集正文压短；
- 若原文确实没有分集标记，才按剧情场景转换的自然节点切分。
严格只输出 JSON，不要任何解释，不要 markdown，格式：
{"episodes":[{"title":"第1集 简短标题","content":"这一集完整剧本原文"}]}"""


def _script_chunks(text: str, size: int = 9000):
    paras = re.split(r"\n+", text)
    chunks, cur, n = [], [], 0
    for p in paras:
        if n + len(p) > size and cur:
            chunks.append("\n".join(cur))
            cur, n = [], 0
        cur.append(p)
        n += len(p) + 1
    if cur:
        chunks.append("\n".join(cur))
    return chunks or [text]


_CN_NUM = "0-9一二三四五六七八九十百千零两"


def _split_by_headings(text: str):
    return split_episodes_by_headings(text)


@router.post("/api/projects/{pid}/scripts/resplit")
async def resplit_scripts(pid: str, req: Request):
    import difflib
    b = await req.json()
    content = (b.get("content") or "").strip()
    if not content:
        raise HTTPException(400, "剧本内容为空")
    _tid_rs = _llm_task(pid, "resplit", "重新分集", {"chars": len(content)})
    rules = _rules()
    strip_app = bool(b.get("strip_appendix", True))
    all_eps = (split_episodes_by_headings(content, strip_appendix=strip_app) if rules.get("split_headings", True) else [])
    mode = "headings" if len(all_eps) >= 2 else "ai"
    if mode == "ai":
        provider, model = llm.resolve_purpose_llm("script")
        if not provider or not model:
            _llm_fail(_tid_rs, "未配置写作模型")
            raise HTTPException(400, "请先在「接口配置 → 写作与分镜」配置写作模型（或给剧本加上「第N集」分集标题）")
        all_eps = []
        chunks = _script_chunks(content, 9000)
        sys_prompt = (rules.get("resplit_prompt") or "").strip() or RESPLIT_SYSTEM
        sys_prompt += compose_prompt_context("resplit", rules=rules, extra={"pid": pid, "text": content[:3000]})["text"]
        _sk_rs = skill_engine.prepare("resplit", pid, content[:2000])
        if _sk_rs:
            sys_prompt += "\n\n" + _sk_rs["text"]
        for ci, chunk in enumerate(chunks, 1):
            msgs = [
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": f"这是完整剧本的第 {ci}/{len(chunks)} 段。请只处理本段剧情并分集（去掉重复内容，如与上一段有重复请去掉重复部分），输出 JSON：\n\n{chunk}"},
            ]
            eps, last_err = [], ""
            for attempt in range(2):
                try:
                    text = await skill_engine.run_once(provider, model, msgs, _sk_rs, temperature=0.4, max_tokens=12000 if attempt == 0 else 10000)
                    data = extract_json(text)
                    eps = [e for e in (data.get("episodes") or []) if isinstance(e, dict) and (e.get("content") or "").strip()]
                    if eps:
                        break
                except Exception as e:
                    last_err = str(e)[:180]
                    eps = []
                    await asyncio.sleep(0.4)
            _chk_cancel(_tid_rs)
            if not eps:
                _llm_fail(_tid_rs, f"第 {ci}/{len(chunks)} 段：{last_err or '模型返回无法解析'}")
                raise HTTPException(500, f"重新分集失败（第 {ci}/{len(chunks)} 段）：{last_err or '模型返回无法解析'}")
            for e in eps:
                body = (e.get("content") or "").strip()
                nb = _norm_script(body)
                dup = False
                for oe in (all_eps[-4:] if rules.get("dedupe", True) else []):
                    no = _norm_script(oe["content"])
                    if nb and no and min(len(nb), len(no)) >= 40:
                        if nb in no or no in nb:
                            dup = True
                            break
                        if difflib.SequenceMatcher(None, nb[:3000], no[:3000], autojunk=False).ratio() > 0.8:
                            dup = True
                            break
                if not dup:
                    all_eps.append({"title": (e.get("title") or "").strip(), "content": body})
    if not all_eps:
        _llm_fail(_tid_rs, "模型没有返回分集内容")
        raise HTTPException(500, "模型没有返回分集内容")
    _chk_cancel(_tid_rs)
    old = db.query("SELECT id,title,content FROM scripts WHERE project_id=?", (pid,))
    for r in old:
        try:
            seg_archive.snapshot(r["id"], "重新分集前存档", "重新分集前自动存档旧剧本段落", title=r.get("title") or "", pid=pid)
        except Exception:
            pass
    try:
        _seg_ensure()
    except Exception:
        pass
    for r in old:
        try:
            db.execute("DELETE FROM shot_prompt_versions WHERE shot_id IN (SELECT id FROM shots WHERE script_id=?)", (r["id"],))
        except Exception:
            pass
        try:
            db.execute("DELETE FROM shot_takes WHERE shot_id IN (SELECT id FROM shots WHERE script_id=?)", (r["id"],))
        except Exception:
            pass
        db.execute("DELETE FROM shots WHERE script_id=?", (r["id"],))
        try:
            db.execute("DELETE FROM script_segments WHERE script_id=?", (r["id"],))
        except Exception:
            pass
        try:
            db.execute("DELETE FROM script_history WHERE script_id=?", (r["id"],))
        except Exception:
            pass
        try:
            kb_sync.delete_script_docs(r["id"])
        except Exception:
            pass
        db.execute("DELETE FROM scripts WHERE id=?", (r["id"],))
    out = []
    now_t = db.now()
    for i, e in enumerate(all_eps, 1):
        sid = db.uid()
        title = e.get("title") or ""
        if not re.match(r"^第\s*\d+\s*集", title):
            title = f"第{i}集 {title}".strip()
        db.execute("INSERT INTO scripts(id,project_id,title,content,created_at,updated_at) VALUES(?,?,?,?,?,?)",
                   (sid, pid, title[:80], e["content"], now_t, now_t))
        out.append(db.one("SELECT * FROM scripts WHERE id=?", (sid,)))
    db.execute("UPDATE projects SET updated_at=? WHERE id=?", (db.now(), pid))
    _reset_project_transitions(pid, prune=True)
    try:
        for s in out:
            kb_sync.sync_script(s["id"])
        kb_sync.sync_storyboard(pid)
    except Exception:
        pass
    _llm_done(_tid_rs, {"count": len(out), "mode": mode, "removed": len(old)})
    return {"count": len(out), "scripts": out, "removed": len(old), "mode": mode}


@router.patch("/api/shots/{sid}")
async def update_shot(sid: str, req: Request):
    from . import review as _rv_ed
    _rv_ed.assert_shot_editable(sid)
    b = await req.json()
    old = db.one("SELECT * FROM shots WHERE id=?", (sid,)) or {}
    allowed = ("title", "scene", "shot_size", "duration", "description", "dialogue", "camera", "prompt", "params", "slots", "prompt_cn", "prompt_locked", "idx")
    if "prompt" in b and str(b.get("prompt") or "") != str(old.get("prompt") or ""):
        save_shot_prompt_version(sid, old.get("prompt") or "", "edit")
    vals = []
    cols = []
    for k in allowed:
        if k in b:
            v = b[k]
            if k == "idx":
                try:
                    v = int(v)
                except Exception:
                    continue
            if k in ("params", "slots") and isinstance(v, (dict, list)):
                v = json.dumps(v, ensure_ascii=False)
            cols.append(k)
            vals.append(v)
    if cols:
        db.execute(f"UPDATE shots SET {','.join(c + '=?' for c in cols)} WHERE id=?", tuple(vals) + (sid,))
    try:
        if "prompt" in b and str(b.get("prompt") or "") != str(old.get("prompt") or ""):
            stale.clear_prompt_stale(sid)
            if stale.has_takes(sid):
                stale.mark_video_stale(sid, "提示词已更新，现有视频需重新生成")
        if "slots" in b:
            old_slots = str(old.get("slots") or "")
            new_slots = str(b.get("slots") or "")
            if new_slots != old_slots and str(old.get("prompt") or "").strip():
                stale.mark_slots_stale(sid, "资产卡素材已变更，请重新生成提示词匹配图片和顺序")
    except Exception:
        pass
    shot = db.one("SELECT * FROM shots WHERE id=?", (sid,))
    try:
        if shot:
            kb_sync.sync_storyboard(shot.get("project_id") or "", shot.get("script_id") or "")
    except Exception:
        pass
    return shot


@router.post("/api/scripts/{sid}/deliver/concat")
async def deliver_concat_episode(sid: str, req: Request):
    """串接本集成片：按段顺序拼接已采用视频版本（默认只串已通过审核的段）。"""
    b = {}
    try:
        b = await req.json()
    except Exception:
        pass
    sc = db.one("SELECT * FROM scripts WHERE id=?", (sid,))
    if not sc:
        raise HTTPException(404, "剧本不存在")
    from . import post as _post_mod
    gate = _post_mod.episode_review_gate(sid)
    if not gate["all_passed"]:
        if gate["total"] == 0:
            raise HTTPException(400, "请先完成上一步：本集还没有分段视频，无法串接成片")
        _nums = "、".join(str(u.get("idx")) for u in gate["unpassed"][:8])
        raise HTTPException(400, f"还有未通过的视频：第 {_nums}{' 等' if len(gate['unpassed']) > 8 else ''} {len(gate['unpassed'])} 段未通过审核（本集共 {gate['total']} 段，已通过 {gate['accepted']} 段）。请完成上一步，待当前集全部视频通过审核后再串接导出成片")
    b = dict(b or {}, only_accepted=True)
    only_accepted = (b or {}).get("only_accepted", True) is not False
    # shot_ids：按筛选只串接选中的段（保持整集顺序）；传空数组视为范围为空（避免误串整集）
    raw_ids = (b or {}).get("shot_ids")
    scoped = isinstance(raw_ids, list)
    scope_ids = []
    if scoped:
        seen = set()
        for x in raw_ids:
            x = str(x or "").strip()
            if x and x not in seen:
                seen.add(x); scope_ids.append(x)
        if not scope_ids:
            raise HTTPException(400, "筛选范围内没有段落：请调整筛选或选择「全部」")
    shots = db.query("SELECT * FROM shots WHERE script_id=? ORDER BY idx", (sid,)) or []
    if scoped:
        keep = set(scope_ids)
        shots = [sh for sh in shots if sh.get("id") in keep]
    vids = []
    skipped = []
    for sh in shots:
        p = db.jload(sh.get("params"), {}) or {}
        if only_accepted and p.get("review") != "accepted":
            skipped.append(sh.get("title") or sh.get("id"))
            continue
        take = None
        ch = str(p.get("chosenTakeId") or "")
        if ch:
            take = db.one("SELECT * FROM shot_takes WHERE id=? AND shot_id=?", (ch, sh.get("id")))
        if not take:
            take = db.one("SELECT * FROM shot_takes WHERE shot_id=? AND chosen=1 ORDER BY number DESC LIMIT 1", (sh.get("id"),))
        if not take or str(take.get("status") or "") != "done":
            skipped.append(sh.get("title") or sh.get("id"))
            continue
        url = str(take.get("url") or "").strip()
        if not url:
            f = str(take.get("file") or "").strip()
            if f:
                url = f if f.startswith("/media/") else ("/media/" + f)
        if url.startswith("/media/"):
            vids.append(url)
        else:
            skipped.append(sh.get("title") or sh.get("id"))
    if not vids:
        raise HTTPException(400, "没有可串接的成片：请先完成出片并在选片采用" + ("，且通过本段审核" if only_accepted else "") + ("（当前筛选范围）" if scoped else ""))
    pid = sc.get("project_id") or None
    tid = create_task(pid, "canvas", {"op": "deliver_concat", "script_id": sid, "count": len(vids), "scoped": scoped})
    name = str(sc.get("title") or "本集") + " · 成片串接.mp4"
    from .canvas import _run_concat
    asyncio.create_task(_run_concat(tid, pid, vids[:30], name))
    return {"task_id": tid, "count": len(vids), "skipped": len(skipped), "scoped": scoped,
            "shot_ids": scope_ids if scoped else []}


@router.get("/api/shots/{sid}/prompt/versions")
def shot_prompt_versions(sid: str):
    _prompt_ver_ensure()
    rows = db.query("SELECT id, shot_id, prompt, source, created_at FROM shot_prompt_versions WHERE shot_id=? ORDER BY created_at DESC, rowid DESC LIMIT 30", (sid,)) or []
    return rows


@router.post("/api/shots/{sid}/prompt/restore")
async def restore_shot_prompt(sid: str, req: Request):
    from . import review as _rv_ed
    _rv_ed.assert_shot_editable(sid)
    _prompt_ver_ensure()
    b = await req.json()
    vid = (b.get("version_id") or "").strip()
    row = db.one("SELECT * FROM shot_prompt_versions WHERE id=? AND shot_id=?", (vid, sid))
    if not row:
        raise HTTPException(404, "历史版本不存在")
    old = db.one("SELECT * FROM shots WHERE id=?", (sid,)) or {}
    if str(old.get("prompt") or "") != str(row.get("prompt") or ""):
        save_shot_prompt_version(sid, old.get("prompt") or "", "before-restore")
    db.execute("UPDATE shots SET prompt=?, prompt_cn='' WHERE id=?", (row.get("prompt") or "", sid))
    try:
        stale.clear_prompt_stale(sid)
        if stale.has_takes(sid):
            stale.mark_video_stale(sid, "提示词已恢复历史版本，现有视频需重新生成")
    except Exception:
        pass
    shot = db.one("SELECT id, project_id, script_id FROM shots WHERE id=?", (sid,))
    try:
        if shot:
            kb_sync.sync_storyboard(shot.get("project_id") or "", shot.get("script_id") or "")
    except Exception:
        pass
    return shot




# ---------------- 剧本续写中心（项目总控台 · 小说↔剧本双向规则） ----------------
def _seq_ep_of_title(t):
    m = re.search(r"第\s*(\d+)\s*[集话章]", t or "")
    return int(m.group(1)) if m else 0


def _seq_model():
    # 续写属剧本写作：严格 purposes.script 单独指定 → 默认写作接口 active_llm（不偷用 AGENT 接口）
    return llm.resolve_purpose_llm("script")


def _seq_plan_summary(pid):
    plan = db.get_setting("plan_" + pid, {}) or {}
    parts = []
    for k, v in plan.items():
        if str(k).startswith("_") or isinstance(v, (dict, list)) or v is None:
            continue
        sv = str(v).strip()
        if sv and len(sv) < 400 and k not in ("version", "createdAt", "updatedAt"):
            parts.append(f"{k}={sv}")
    return "；".join(parts)[:1400]


def _seq_find_book_for_project(pid, book_id=""):
    if book_id:
        b = db.one("SELECT * FROM novel_books WHERE id=? AND COALESCE(trashed,0)=0", (book_id,))
        if b:
            return b
    rows = db.query("SELECT * FROM novel_books WHERE link_spid=? AND COALESCE(trashed,0)=0 ORDER BY updated_at DESC, created_at DESC", (pid,)) or []
    if rows:
        return rows[0]
    rows2 = db.query("SELECT * FROM novel_books WHERE drama_pid=? AND COALESCE(trashed,0)=0 ORDER BY updated_at DESC, created_at DESC", (pid,)) or []
    return rows2[0] if rows2 else None


def _seq_bp_hint(pid, ep):
    try:
        bp = db.get_setting("hub_blueprint_" + pid, {}) or {}
        items = bp.get("items") if isinstance(bp.get("items"), list) else []
        for it in items:
            if not isinstance(it, dict):
                continue
            m = re.search(r"第\s*(\d+)\s*集", str(it.get("title") or ""))
            if m and int(m.group(1)) == ep:
                return (it.get("outline") or "", it.get("hook") or "")
        if 1 <= ep <= len(items) and isinstance(items[ep - 1], dict):
            it = items[ep - 1]
            return (it.get("outline") or "", it.get("hook") or "")
    except Exception:
        pass
    return ("", "")


@router.get("/api/projects/{pid}/sequel/status")
def get_project_sequel_status(pid: str, book_id: str = ""):
    if not db.one("SELECT id FROM projects WHERE id=?", (pid,)):
        raise HTTPException(404, "项目不存在")
    sc_rows = db.query("SELECT id, title, content, created_at FROM scripts WHERE project_id=? ORDER BY created_at, rowid", (pid,)) or []
    ep_scripts = {}
    for idx, r in enumerate(sc_rows):
        ep = _seq_ep_of_title(r.get("title")) or (idx + 1)
        if ep not in ep_scripts:
            ep_scripts[ep] = r
    script_eps = sorted(ep_scripts.keys())
    script_written = sum(1 for r in ep_scripts.values() if len((r.get("content") or "").strip()) > 0)

    candidates = db.query("SELECT id, title FROM novel_books WHERE (link_spid=? OR drama_pid=?) AND COALESCE(trashed,0)=0 ORDER BY updated_at DESC", (pid, pid)) or []
    b = _seq_find_book_for_project(pid, book_id)
    all_books = db.query("SELECT id, title, link_spid, drama_pid FROM novel_books WHERE COALESCE(trashed,0)=0 ORDER BY updated_at DESC LIMIT 100", ()) or []
    all_books_out = [{"id": x["id"], "title": x["title"], "linked_pid": x.get("link_spid") or x.get("drama_pid") or ""} for x in all_books]

    book_out = None
    novel_ch_count, novel_w_count, novel_max_w_num = 0, 0, 0
    to_make_scripts, to_make_chapters, detail_rows = [], [], []
    novel_map = {}
    if b:
        link_spid_ok = bool((b.get("link_spid") or "").strip() == pid)
        book_out = {"id": b["id"], "title": b.get("title") or "未命名小说", "mode": b.get("mode") or "novel", "link_spid_ok": link_spid_ok}
        chs = db.query("SELECT num, title, LENGTH(COALESCE(content,'')) AS chars FROM novel_chapters WHERE book_id=? ORDER BY num", (b["id"],)) or []
        novel_ch_count = len(chs)
        novel_map = {int(c["num"]): int(c.get("chars") or 0) for c in chs}
        novel_written_nums = sorted(n for n, chc in novel_map.items() if chc > 0)
        novel_w_count = len(novel_written_nums)
        novel_max_w_num = max(novel_written_nums) if novel_written_nums else 0
        # 剧本存在该集（非空或目录已建）但小说无正文的集号（按 link-sync 一致规则：剧本目录有的集号小说未写正文即需补小说）
        to_make_chapters = sorted(n for n in script_eps if novel_map.get(n, 0) <= 0)
        # 待写剧本：小说已写正文但项目 scripts 里完全没有该集号
        to_make_scripts = sorted(n for n in novel_written_nums if n not in ep_scripts)
        max_ep = max(script_eps + list(novel_map.keys()) + [0])
        for ep in range(max(1, max_ep - 29), max_ep + 1):
            detail_rows.append({"ep": ep, "script_chars": len((ep_scripts.get(ep, {}).get("content") or "").strip()), "novel_chars": novel_map.get(ep, 0)})

    plan_sum = _seq_plan_summary(pid)
    return {
        "linked": bool(b),
        "linked_project_name": (db.one("SELECT name FROM projects WHERE id=?", (pid,)) or {}).get("name") or "",
        "candidates": [{"id": c["id"], "title": c["title"]} for c in candidates],
        "all_books": all_books_out,
        "book": book_out,
        "script_count": len(script_eps),
        "script_written_count": script_written,
        "script_max_ep": max(script_eps) if script_eps else 0,
        "novel_chapter_count": novel_ch_count,
        "novel_written_count": novel_w_count,
        "novel_max_written_num": novel_max_w_num,
        "to_make_scripts": to_make_scripts,
        "to_make_chapters": to_make_chapters,
        "detail_rows": detail_rows,
        "plan_guide": {"summary": plan_sum[:220]},
    }


@router.post("/api/projects/{pid}/sequel/write-one")
async def sequel_write_one(pid: str, req: Request):
    body = await req.json()
    target = str(body.get("target") or "script").strip()
    if target not in ("script", "novel"):
        raise HTTPException(400, "target 必须是 script 或 novel")
    hint = str(body.get("hint") or "").strip()[:600]
    bid = str(body.get("book_id") or "").strip()
    pure_script = bool(body.get("pure_script"))
    if pure_script and target != "script":
        raise HTTPException(400, "纯剧本续写模式仅支持续写剧本 target=script")
    # 纯剧本模式彻底不读取关联小说设定：只按项目创作方案、蓝图与已有剧本续写
    b = None if pure_script else _seq_find_book_for_project(pid, bid)
    proj_name = (db.one("SELECT name FROM projects WHERE id=?", (pid,)) or {}).get("name") or "未命名短剧"

    provider, model = _seq_model()
    if not provider or not model:
        raise HTTPException(400, "尚未配置可用的写作/对话模型接口，请到「服务与接口」配置写作或默认接口后再续写")

    plan_sum = _seq_plan_summary(pid)
    _eff_plan = plan_store.effective(pid, "") or {}
    wl = plan_store.word_limit(_eff_plan)
    nwl = plan_store.novel_word_limit(_eff_plan)
    bp_out, bp_hook = "", ""

    if target == "script":
        sc_rows = db.query("SELECT id, title, content, created_at FROM scripts WHERE project_id=? ORDER BY created_at, rowid", (pid,)) or []
        ep_scripts = {}
        max_created = 0
        for idx, r in enumerate(sc_rows):
            ep = _seq_ep_of_title(r.get("title")) or (idx + 1)
            if ep not in ep_scripts:
                ep_scripts[ep] = r
            max_created = max(max_created, int(r.get("created_at") or 0))
        ep = max(ep_scripts.keys()) + 1 if ep_scripts else 1
        while ep in ep_scripts:
            ep += 1
        prev_r = ep_scripts.get(ep - 1)
        prev_txt = (prev_r.get("content") or "").strip()[-3000:] if prev_r else ""
        bp_out, bp_hook = _seq_bp_hint(pid, ep)

        sysp = (
            "你是资深短剧编剧，擅长写高节奏、强冲突、适合拍摄的短剧剧本。严格遵守以下格式：\n"
            f"第一行写：第{ep}集" + " 本集小标题（四字左右，精炼抓人）\n"
            "正文按场次组织，每场以「场景N｜地点｜日/夜」开头，随后写动作画面描写（每行以「△ 」开头）与人物对白（格式「角色名（情绪/动作）：台词」）。\n"
            "要求：承接上一集剧情自然推进，不重复已有剧情；严格遵循创作方案方向与文风；节奏紧凑、冲突密集、台词口语化有张力；结尾必须留一个强悬念钩子。\n"
            + (wl["text"] if wl["text"] else "本集剧本正文篇幅建议 1200～1800 字，内容充实、冲突饱满。") + "\n"
            "只输出剧本正文，不要写任何解释、前言或 Markdown 代码块围栏。"
        )
        user_msg = f"短剧项目：《{proj_name}》\n即将创作：第 {ep} 集\n"
        if plan_sum:
            user_msg += f"\n【创作方案方向】\n{plan_sum}\n"
        if b and (b.get("outline") or b.get("synopsis")):
            user_msg += f"\n【故事大纲与简介】\n{(b.get('outline') or '')[:1500]}\n{(b.get('synopsis') or '')[:600]}\n"
        if bp_out:
            user_msg += f"\n【本集蓝图大纲参考】\n剧情梗概：{bp_out}\n结尾钩子：{bp_hook}\n"
        if prev_txt:
            user_msg += f"\n【上一集剧本正文（末尾部分，紧接其后往下写）】\n{prev_txt}\n"
        if hint:
            user_msg += f"\n【用户本次指定方向】\n{hint}\n"

        mt_cap = min(24000, max(6000, int(max(wl["min"], wl["max"]) * 2.6) + 1800))
        txt = (await llm.chat_once(provider, model, [{"role": "system", "content": sysp}, {"role": "user", "content": user_msg}], temperature=0.75, max_tokens=mt_cap) or "").strip()
        txt = re.sub(r"^```(?:markdown|md|text)?\s*", "", txt, flags=re.I)
        txt = re.sub(r"\s*```$", "", txt).strip()
        if not txt:
            raise HTTPException(500, "模型未返回剧本正文，请重试")

        first_line = txt.split("\n", 1)[0].strip()
        m_sub = re.match(r"^第\s*\d+\s*[集话章]\s*[·\-—:：]?\s*(.*)$", first_line)
        sub = (m_sub.group(1).strip() if m_sub else "").strip("《》 ")
        if not sub:
            sub = re.sub(r"\s+", "", hint)[:10] or ""
        title = f"第{ep}集" + (f" {sub}" if sub else "")
        new_sid = db.uid()
        t_now = int(db.now())
        db.execute("INSERT INTO scripts(id, project_id, title, content, created_at, updated_at) VALUES(?,?,?,?,?,?)",
                   (new_sid, pid, title, txt, max_created + 2, t_now))
        try:
            kb_sync.sync_script(new_sid)
        except Exception:
            pass
        # 回写蓝图 script_id（若对应条目尚未落稿）
        try:
            bpk = "hub_blueprint_" + pid
            bp = db.get_setting(bpk, {}) or {}
            items = bp.get("items") if isinstance(bp.get("items"), list) else []
            if len(items) >= ep and isinstance(items[ep - 1], dict) and not items[ep - 1].get("script_id"):
                items[ep - 1]["script_id"] = new_sid
                bp["items"] = items
                db.set_setting(bpk, bp)
        except Exception:
            pass
        wt = (f"{wl['min']}~{wl['max']}" if (wl["min"] and wl["max"]) else (f"≥{wl['min']}" if wl["min"] else (f"≤{wl['max']}" if wl["max"] else "")))
        return {"ok": True, "target": "script", "ep_num": ep, "script_id": new_sid, "title": title, "chars": len(txt), "word_target": wt, "content": txt}

    else:
        # target == novel：需要一本小说
        if not b:
            raise HTTPException(400, "当前项目未关联小说，无法续写小说；请先关联一本小说")
        bid = b["id"]
        chs = db.query("SELECT id, num, title, content FROM novel_chapters WHERE book_id=? ORDER BY num, created_at, rowid", (bid,)) or []
        ch_map = {int(c["num"]): c for c in chs}
        max_num = max(list(ch_map.keys()) + [0])
        target_num = None
        for n in range(1, max_num + 1):
            if len((ch_map.get(n, {}).get("content") or "").strip()) == 0:
                target_num = n
                break
        if target_num is None:
            target_num = max_num + 1
        prev_txt = (ch_map.get(target_num - 1, {}).get("content") or "").strip()[-3500:]
        bp_out, bp_hook = _seq_bp_hint(pid, target_num)

        sysp = (
            "你是资深网文作家，擅长写画面感强、节奏紧凑、悬念迭起的短剧向网文小说。写作要求：\n"
            "用纯小说叙事语言展开场景、动作、心理与对话，严禁出现场次号、△ 动作符号、剧本角色冒号台词格式或 Markdown 标题；"
            f"本章对应故事第 {target_num} 集进度，承接上一章结尾自然往下写，严格遵循原有人设、世界观与文风，结尾留悬念；"
            + (nwl["text"] if nwl["text"] else "篇幅建议 1200～2000 字，内容饱满充实。") + "\n"
            "只输出该章小说正文，不要写标题行、不要任何解释说明。"
        )
        user_msg = f"小说：《{b.get('title') or ''}》\n即将创作第 {target_num} 章。\n"
        for label, key, lim in [("文风要求", "style", 500), ("人设设定", "characters", 1200), ("故事大纲", "outline", 1800), ("作品简介", "synopsis", 500)]:
            val = (b.get(key) or "").strip()
            if val:
                user_msg += f"\n【{label}】\n{val[:lim]}\n"
        if plan_sum:
            user_msg += f"\n【项目创作方案方向】\n{plan_sum}\n"
        if bp_out:
            user_msg += f"\n【本集剧情大纲参考】\n{bp_out}\n结尾钩子参考：{bp_hook}\n"
        if prev_txt:
            user_msg += f"\n【上一章正文末尾（紧接其后续写，不要重复）】\n{prev_txt}\n"
        if hint:
            user_msg += f"\n【用户本次指定方向】\n{hint}\n"

        _mt_nv = min(24000, max(5200, int(max(nwl["min"], nwl["max"]) * 2.6) + 1800)) if (nwl["min"] or nwl["max"]) else 5200
        prose = (await llm.chat_once(provider, model, [{"role": "system", "content": sysp}, {"role": "user", "content": user_msg}], temperature=0.8, max_tokens=_mt_nv) or "").strip()
        prose = re.sub(r"^```(?:markdown|md|text)?\s*", "", prose, flags=re.I)
        prose = re.sub(r"\s*```$", "", prose).strip()
        if not prose:
            raise HTTPException(500, "模型未返回小说正文，请重试")

        title = f"第{target_num}集" + (f" {hint[:10]}" if hint else "")
        old_row = ch_map.get(target_num)
        t_now = int(db.now())
        if old_row:
            cid = old_row["id"]
            db.execute("UPDATE novel_chapters SET title=?, content=?, updated_at=? WHERE id=?", (title, prose, t_now, cid))
        else:
            cid = db.uid()
            db.execute("INSERT INTO novel_chapters(id,book_id,num,title,content,summary,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
                       (cid, bid, target_num, title, prose, "", t_now, t_now))
        try:
            from .novel_system import sync_novel_mds
            sync_novel_mds(bid)
        except Exception:
            pass
        return {"ok": True, "target": "novel", "ep_num": target_num, "chapter_id": cid, "title": title, "chars": len(prose), "content": prose}
