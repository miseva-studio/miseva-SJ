"""小说系统 · 纯小说模式 / 短剧模式双模工作台。

核心设计：
- 小说正文、剧本镜像、暂存分镜、版本快照、AGENT 对话全部存于独立 novel_* 表，默认与 scripts/projects 完全隔离。
- 新建/导入小说自动创建专属项目库（kb_bases，creator='novel_system'）与文件夹（小说、设定与大纲），
  按用户设定的 md_step（每 N 集一个 MD）自动打包生成 Markdown；修改 md_step 或增删章节后自动重排适配。
- 纯小说模式：不创建常规工作台 projects 行、不向 scripts/shots 表写入任何内容，其它功能无法引用或识别。
- 短剧模式：自动创建/复用该书专属承载项目并绑定项目库，将剧本发布到 scripts（标题统一「第N集 …」供短剧工作室识别），
  支持一键生成剧本、导入剧本、粘贴剧本自动按集对齐，分镜数据可同步参与工作台流程。
- 切回纯小说模式：将承载项目下的剧本、分镜 shots、段落 script_segments 全量备份至 novel_shot_bak，
  从 scripts/shots/projects 中移除并解绑项目库 → 其它所有功能零可见、零引用；再次切回短剧模式完整恢复。
- 防误删除：删除小说必须输入完整书名确认，确认后一次性彻底物理删除全部正文、剧本、分镜、设定、对话、生成素材（含文件）及专属项目库文件夹与全部 MD，不设回收站。
"""
import io
import json
import re
import zipfile
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response, StreamingResponse

from .. import db, kb_sync, llm

router = APIRouter()

NOVEL_SCHEMA = """
CREATE TABLE IF NOT EXISTS novel_books(
  id TEXT PRIMARY KEY,
  title TEXT NOT NULL,
  author TEXT DEFAULT '',
  synopsis TEXT DEFAULT '',
  outline TEXT DEFAULT '',
  characters TEXT DEFAULT '',
  style TEXT DEFAULT '',
  mode TEXT DEFAULT 'novel',
  kb_id TEXT DEFAULT '',
  drama_pid TEXT DEFAULT '',
  md_step INTEGER DEFAULT 10,
  vol_step INTEGER DEFAULT 50,
  pinned INTEGER DEFAULT 0,
  trashed INTEGER DEFAULT 0,
  trash_at INTEGER DEFAULT 0,
  created_at INTEGER,
  updated_at INTEGER
);
CREATE TABLE IF NOT EXISTS novel_chapters(
  id TEXT PRIMARY KEY,
  book_id TEXT NOT NULL,
  num INTEGER NOT NULL DEFAULT 1,
  title TEXT DEFAULT '',
  content TEXT DEFAULT '',
  summary TEXT DEFAULT '',
  created_at INTEGER,
  updated_at INTEGER
);
CREATE INDEX IF NOT EXISTS idx_nc_book ON novel_chapters(book_id, num);
CREATE TABLE IF NOT EXISTS novel_scripts(
  id TEXT PRIMARY KEY,
  book_id TEXT NOT NULL,
  chapter_id TEXT DEFAULT '',
  ep_num INTEGER NOT NULL DEFAULT 1,
  title TEXT DEFAULT '',
  content TEXT DEFAULT '',
  source TEXT DEFAULT 'manual',
  script_id TEXT DEFAULT '',
  created_at INTEGER,
  updated_at INTEGER
);
CREATE INDEX IF NOT EXISTS idx_ns_book ON novel_scripts(book_id, ep_num);
CREATE TABLE IF NOT EXISTS novel_shot_bak(
  id TEXT PRIMARY KEY,
  book_id TEXT NOT NULL,
  ep_num INTEGER NOT NULL,
  data_json TEXT DEFAULT '{}',
  created_at INTEGER
);
CREATE INDEX IF NOT EXISTS idx_nsb_book ON novel_shot_bak(book_id);
CREATE TABLE IF NOT EXISTS novel_versions(
  id TEXT PRIMARY KEY,
  book_id TEXT NOT NULL,
  chapter_id TEXT NOT NULL,
  title TEXT DEFAULT '',
  content TEXT DEFAULT '',
  source TEXT DEFAULT 'manual',
  created_at INTEGER
);
CREATE INDEX IF NOT EXISTS idx_nv_ch ON novel_versions(chapter_id, created_at);
CREATE TABLE IF NOT EXISTS novel_messages(
  id TEXT PRIMARY KEY,
  book_id TEXT NOT NULL,
  role TEXT NOT NULL,
  content TEXT DEFAULT '',
  created_at INTEGER
);
CREATE INDEX IF NOT EXISTS idx_nm_book ON novel_messages(book_id, created_at);
"""

_CN_DIG = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}


def _cn_int(s):
    s = (s or "").strip()
    if s.isdigit():
        return int(s)
    n, cur = 0, 0
    for ch in s:
        if ch == "十":
            n += (cur or 1) * 10
            cur = 0
        elif ch == "百":
            n += (cur or 1) * 100
            cur = 0
        elif ch == "千":
            n += (cur or 1) * 1000
            cur = 0
        elif ch in _CN_DIG:
            cur = _CN_DIG[ch]
    return n + cur


def _chunks_n(text):
    t = (text or "").strip()
    return max(1, (len(t) + 499) // 500) if t else 0


def _ensure_schema():
    try:
        db.conn().executescript(NOVEL_SCHEMA)
    except Exception:
        pass
    for sql_m in (
        "ALTER TABLE novel_books ADD COLUMN link_spid TEXT DEFAULT ''",
        "ALTER TABLE novel_books ADD COLUMN link_sids TEXT DEFAULT '[]'",
        "ALTER TABLE projects ADD COLUMN shared_kb_id TEXT DEFAULT ''",
    ):
        try:
            db.execute(sql_m)
        except Exception:
            pass


_ensure_schema()


# ---------------- 剧本关联引擎（只读关联源剧本，不污染剧本系统） ----------------
def _is_script_linked(b):
    sids = (b.get("link_sids") or "").strip()
    return bool((b.get("link_spid") or "").strip() or (sids and sids != "[]"))


def _norm_cmp_name(t):
    s = (t or "").strip().strip('《》「」 ')
    s = re.sub(r"^第\s*[0-9零一二三四五六七八九十百]+\s*[集章话回]\s*[:：\-—·]?\s*", "", s)
    return s.strip()


def _external_link_spid(b):
    """小说当前关联的外部剧本项目 id（真实存在于 projects 表才算，承载项目本身不算）。"""
    spid = (b.get("link_spid") or "").strip()
    if not spid:
        return ""
    row = db.one("SELECT id FROM projects WHERE id=?", (spid,))
    return spid if row else ""


def _linked_script_project_name(b):
    """返回小说当前关联的剧本项目名称（link_spid 或 link_sids 所属项目），未关联或项目不存在返回空串。"""
    if not b:
        return ""
    spid = _external_link_spid(b)
    if not spid:
        try:
            sids = json.loads(b.get("link_sids") or "[]")
        except Exception:
            sids = []
        if isinstance(sids, list) and sids:
            r = db.one("SELECT project_id FROM scripts WHERE id=?", (str(sids[0]),))
            if r and r.get("project_id"):
                prow = db.one("SELECT name FROM projects WHERE id=?", (r["project_id"],))
                if prow:
                    return (prow.get("name") or "").strip()
        return ""
    prow = db.one("SELECT name FROM projects WHERE id=?", (spid,))
    return ((prow or {}).get("name") or "").strip()


def _align_linked_book_title(book):
    """已关联剧本的小说，书名强制与剧本项目名保持一致；不一致时自动改名并同步项目库 MD。"""
    b = dict(book or {})
    pname = _linked_script_project_name(b)
    if pname and (b.get("title") or "") != pname[:60]:
        t = int(db.now())
        db.execute("UPDATE novel_books SET title=?, updated_at=? WHERE id=?", (pname[:60], t, b["id"]))
        b["title"] = pname[:60]
        try:
            sync_novel_mds(b["id"])
        except Exception:
            pass
    return b


def _clean_cmp_key(t):
    return re.sub(r"[\s·・:：\-—_\-—\(\)（）\[\]【】《》「」]", "", _norm_cmp_name(t))


def _find_name_conflicts_all(title, exclude_bid=""):
    key = _clean_cmp_key(title)
    if not key:
        return {"projects": [], "books": []}
    own_dpids = {r["drama_pid"] for r in (db.query("SELECT drama_pid FROM novel_books WHERE COALESCE(drama_pid,'')<>''") or []) if r.get("drama_pid")}
    ext_pids = {r["id"] for r in (db.query("SELECT id FROM projects") or [])}
    p_hits, seen_p = [], set()
    for pr in (db.query("SELECT id, name FROM projects ORDER BY updated_at DESC") or []):
        if pr["id"] in own_dpids or pr["id"] in seen_p:
            continue
        if _clean_cmp_key(pr.get("name")) == key:
            seen_p.add(pr["id"])
            cnt = (db.one("SELECT COUNT(*) AS c FROM scripts WHERE project_id=?", (pr["id"],)) or {}).get("c") or 0
            p_hits.append({"project_id": pr["id"], "project_name": pr.get("name") or "未命名项目", "script_count": cnt})
    b_hits = []
    for nb in (db.query("SELECT id, title FROM novel_books WHERE COALESCE(trashed,0)=0 ORDER BY updated_at DESC") or []):
        if exclude_bid and nb["id"] == exclude_bid:
            continue
        if _clean_cmp_key(nb.get("title")) == key:
            b_hits.append({"id": nb["id"], "title": nb.get("title") or ""})
    return {"projects": p_hits, "books": b_hits}


def _linked_script_rows(b):
    spid = (b.get("link_spid") or "").strip()
    raw_sids = b.get("link_sids") or "[]"
    try:
        sids = json.loads(raw_sids) if isinstance(raw_sids, str) else (raw_sids or [])
    except Exception:
        sids = []
    rows = []
    if spid:
        rows = db.query("SELECT * FROM scripts WHERE project_id=? ORDER BY created_at, rowid", (spid,)) or []
        if sids:
            keep = set(sids)
            rows = [r for r in rows if r["id"] in keep]
    elif sids:
        marks = ",".join("?" for _ in sids)
        rows = db.query(f"SELECT * FROM scripts WHERE id IN ({marks})", list(sids)) or []
        order = {sid: i for i, sid in enumerate(sids)}
        rows.sort(key=lambda r: order.get(r["id"], 99999))
    out, used = [], set()
    for i, r in enumerate(rows, 1):
        ep = _ep_of_title(r.get("title")) or i
        if ep in used:
            ep = i
        used.add(ep)
        out.append(dict(r, ep_num=ep))
    out.sort(key=lambda x: x["ep_num"])
    return out


def _linked_script_info(b):
    if not _is_script_linked(b):
        return {"linked": False, "spid": "", "project_name": "", "script_count": 0, "shared_kb_id": ""}
    lrows = _linked_script_rows(b)
    spid = (b.get("link_spid") or "").strip() or (lrows[0].get("project_id") if lrows else "") or ""
    pname = ""
    if spid:
        pr = db.one("SELECT name FROM projects WHERE id=?", (spid,))
        pname = (pr or {}).get("name") or ""
    if not pname and lrows:
        pname = lrows[0].get("title") or "外部剧本"
    return {
        "linked": True, "spid": spid, "project_name": pname,
        "script_count": len(lrows), "shared_kb_id": b.get("kb_id") or "",
    }


def _find_script_conflicts(title):
    """查找与书名同名（规范化后相等）的外部剧本项目/剧本，排除小说自身的承载项目。"""
    t_raw = (title or "").strip().strip("《》")
    t_norm = _norm_cmp_name(title)
    cands = {x for x in (t_raw, t_norm) if x}
    own_dpids = {r["drama_pid"] for r in (db.query("SELECT drama_pid FROM novel_books WHERE COALESCE(drama_pid,'')<>''") or [])}
    matched = {}
    for p in (db.query("SELECT id, name FROM projects") or []):
        if p["id"] in own_dpids:
            continue
        if (p.get("name") or "").strip() in cands or _norm_cmp_name(p.get("name")) in cands:
            matched[p["id"]] = "project_name"
    for sc in (db.query("SELECT project_id, title FROM scripts") or []):
        pid = sc.get("project_id")
        if not pid or pid in own_dpids or pid in matched:
            continue
        ttl = (sc.get("title") or "").strip()
        if ttl in cands or _norm_cmp_name(ttl) in cands:
            matched[pid] = "script_title"
    out = []
    for pid, kind in matched.items():
        pr = db.one("SELECT name FROM projects WHERE id=?", (pid,))
        if not pr:
            continue
        cnt = (db.one("SELECT COUNT(*) AS c FROM scripts WHERE project_id=?", (pid,)) or {}).get("c") or 0
        linked_bs = db.query("SELECT id, title FROM novel_books WHERE link_spid=? AND COALESCE(trashed,0)=0", (pid,)) or []
        out.append({"project_id": pid, "project_name": pr.get("name") or "未命名项目",
                    "script_count": cnt, "match_kind": kind,
                    "already_linked_titles": [x["title"] for x in linked_bs]})
    return out


def _parse_script_setting_md(txt):
    """从源项目已有设定 MD 中解析 简介/文风/大纲/人物 小节。"""
    res = {"synopsis": "", "style": "", "outline": "", "characters": ""}
    if not txt:
        return res
    parts = re.split(r"\n(?=#{1,3}\s+[^\n]+)", txt)
    for part in parts:
        m = re.match(r"^#{1,3}\s*([^\n]+)\n([\s\S]*)$", part.strip())
        if not m:
            continue
        head, body = m.group(1).strip(), m.group(2).strip()
        body = re.sub(r"【/?剧本自动对齐[^】]*】", "", body).strip()
        if not body:
            continue
        if ("简介" in head or "背景" in head or "世界观" in head) and not res["synopsis"]:
            res["synopsis"] = body[:3000]
        if ("文风" in head or "风格" in head) and not res["style"]:
            res["style"] = body[:1500]
        if ("大纲" in head or "分集梗概" in head) and not res["outline"]:
            res["outline"] = body[:6000]
        if ("人物" in head or "角色" in head) and not res["characters"]:
            res["characters"] = body[:6000]
    return res


def _sync_linked_settings(bid):
    """关联状态下以剧本内设定为主，直接覆盖刷新简介/文风/大纲/人物（内部特权调用）。"""
    b = _get_book(bid)
    lrows = _linked_script_rows(b)
    spid = (b.get("link_spid") or "").strip() or (lrows[0].get("project_id") if lrows else "") or ""
    src_set = {}
    # 优先读取源项目设定文档（含剧本内世界观/人物设定）
    src_kb = db.one("SELECT id FROM kb_bases WHERE project_id=?", (spid,)) if spid else None
    if src_kb:
        for kd in (db.query("SELECT name, content FROM kb_docs WHERE kb_id=? ORDER BY updated_at DESC LIMIT 12", (src_kb["id"],)) or []):
            if (kd.get("name") or "").endswith(".md") and ("设定" in kd["name"] or "世界观" in kd["name"] or "大纲" in kd["name"]):
                parsed = _parse_script_setting_md(kd.get("content") or "")
                for k, v in parsed.items():
                    if v and not src_set.get(k):
                        src_set[k] = v
    meta_items = [{"ep_num": x["ep_num"], "title": x.get("title") or "", "content": x.get("content") or ""} for x in lrows]
    m = _extract_script_meta(meta_items)
    # 文风描述依据剧本特征提炼
    pnames = (db.one("SELECT name FROM projects WHERE id=?", (spid,)) or {}).get("name") if spid else ""
    pnames = pnames or b.get("title") or "关联剧本"
    all_txt = "\n".join(x.get("content") or "" for x in lrows[:10])
    total_lines = max(1, len([l for l in all_txt.splitlines() if l.strip()]))
    dialog_lines = len([l for l in all_txt.splitlines() if re.match(r"^[^\s：:]{1,8}(?:（[^）]*）)?[：:]", l.strip())])
    ratio = int(round(dialog_lines * 100 / total_lines))
    auto_style = f"以关联剧本《{pnames}》内剧本风格为准：影视化剧本叙事，场次调度与对白推进并重（抽样台词占比约 {ratio}%），短句快节奏，画面动作感强。"

    synopsis = src_set.get("synopsis") or ("根据关联剧本内容自动提取的世界观与故事背景：\n" + m["bg"])
    style = src_set.get("style") or auto_style
    outline = src_set.get("outline") or ("关联剧本分集大纲：\n" + m["outlines"])
    characters = src_set.get("characters") or ("关联剧本出场人物：\n" + m["chars"])
    db.execute("UPDATE novel_books SET synopsis=?, style=?, outline=?, characters=?, updated_at=? WHERE id=?",
               (synopsis[:20000], style[:6000], outline[:20000], characters[:20000], int(db.now()), bid))


def _apply_external_link(bid, spid="", script_ids=None, fill_prose=False):
    """关联外部剧本项目：小说与剧本共用同一个项目与同一个项目库（不新建项目、不另建项目库）。"""
    b = _get_book(bid)
    spid = (spid or "").strip()
    sids = list(script_ids or [])
    if not spid and sids:
        marks = ",".join("?" for _ in sids)
        r0 = db.one(f"SELECT project_id FROM scripts WHERE id IN ({marks}) LIMIT 1", sids)
        spid = (r0 or {}).get("project_id") or ""
    proj = db.one("SELECT * FROM projects WHERE id=?", (spid,)) if spid else None
    if not proj:
        raise HTTPException(404, "要关联的剧本项目不存在，请重新选择")

    old_kb_id = (b.get("kb_id") or "").strip()
    kb_id_new = kb_sync.ensure_project_kb(spid)
    t = int(db.now())

    # 若小说此前有独立的小说系统专属项目库（creator='novel_system'）且与源项目库不同，清理它，避免项目库里多出一个库
    if old_kb_id and old_kb_id != kb_id_new:
        ok_old = db.one("SELECT * FROM kb_bases WHERE id=?", (old_kb_id,))
        if ok_old and (ok_old.get("creator") == "novel_system") and (ok_old.get("project_id") or "") != spid:
            used_by_other = db.one("SELECT id FROM kb_bases WHERE id=? AND project_id<>''", (old_kb_id,))
            for d in (db.query("SELECT id FROM kb_docs WHERE kb_id=? AND (source LIKE 'novel_%' OR source LIKE 'script_link_%')", (old_kb_id,)) or []):
                db.execute("DELETE FROM kb_doc_versions WHERE doc_id=?", (d["id"],))
            db.execute("DELETE FROM kb_docs WHERE kb_id=? AND (source LIKE 'novel_%' OR source LIKE 'script_link_%')", (old_kb_id,))
            left = (db.one("SELECT COUNT(*) AS c FROM kb_docs WHERE kb_id=?", (old_kb_id,)) or {}).get("c") or 0
            if not left and not used_by_other:
                db.execute("DELETE FROM kb_folders WHERE kb_id=?", (old_kb_id,))
                db.execute("DELETE FROM kb_bases WHERE id=?", (old_kb_id,))
        db.execute("UPDATE projects SET shared_kb_id='' WHERE shared_kb_id=?", (old_kb_id,))

    db.execute("UPDATE projects SET shared_kb_id='' WHERE id=? AND shared_kb_id<>'' AND shared_kb_id<>?", (spid, kb_id_new))
    proj_name_now = (proj.get("name") or "").strip()[:60]
    db.execute("UPDATE novel_books SET title=?, link_spid=?, link_sids='[]', drama_pid=?, mode='drama', kb_id=?, updated_at=? WHERE id=?",
               (proj_name_now or b.get("title") or "", spid, spid, kb_id_new, t, bid))
    b = _get_book(bid)

    # 关联状态下以源项目 scripts 为准镜像到 novel_scripts（仅补缺失/空内容，不覆盖小说侧已改过的内容）
    src_scripts = db.query("SELECT * FROM scripts WHERE project_id=? ORDER BY created_at, rowid", (spid,)) or []
    used_eps, src_ep_max = set(), 0
    for idx, r in enumerate(src_scripts):
        ep = _ep_of_title(r.get("title")) or (idx + 1)
        if ep in used_eps:
            continue
        used_eps.add(ep)
        src_ep_max = max(src_ep_max, ep)
        ns_old = db.one("SELECT * FROM novel_scripts WHERE book_id=? AND ep_num=?", (bid, ep))
        if ns_old:
            if not (ns_old.get("content") or "").strip() and (r.get("content") or "").strip():
                db.execute("UPDATE novel_scripts SET content=?, script_id=?, source=?, updated_at=? WHERE id=?",
                           (r.get("content") or "", r["id"], "link_project", t, ns_old["id"]))
            else:
                db.execute("UPDATE novel_scripts SET script_id=?, updated_at=? WHERE id=?",
                           (r["id"], t, ns_old["id"]))
        else:
            db.execute("INSERT INTO novel_scripts(id,book_id,chapter_id,ep_num,title,content,source,script_id,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                       (db.uid(), bid, "", ep, _drama_title(ep, r.get("title")), r.get("content") or "", "link_project", r["id"], t, t))

    # 小说目录补齐到剧本最大集号（不覆盖已有正文）
    chs = db.query("SELECT num FROM novel_chapters WHERE book_id=?", (bid,)) or []
    have_nums = {int(x["num"]) for x in chs}
    for n in range(1, max(src_ep_max, len(have_nums)) + 1):
        if n not in have_nums:
            db.execute("INSERT INTO novel_chapters(id,book_id,num,title,content,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
                       (db.uid(), bid, n, f"第{n}集", "", t, t))
            have_nums.add(n)
    if fill_prose:
        for r in src_scripts:
            ep = _ep_of_title(r.get("title")) or 0
            if ep <= 0:
                continue
            ch = db.one("SELECT * FROM novel_chapters WHERE book_id=? AND num=?", (bid, ep))
            if ch and not (ch.get("content") or "").strip():
                db.execute("UPDATE novel_chapters SET title=?, content=?, updated_at=? WHERE id=?",
                           (_drama_title(ep, r.get("title")), r.get("content") or "", t, ch["id"]))

    # 设定只补缺：保留用户导入/撰写的小说设定，空缺的才从剧本设定提取
    _apply_missing_settings(bid)
    sync_novel_mds(bid)
    return _book_brief(_get_book(bid))


def _apply_missing_settings(bid):
    before = _get_book(bid)
    keep = {k: before.get(k) for k in ("synopsis", "style", "outline", "characters") if (before.get(k) or "").strip()}
    try:
        _sync_linked_settings(bid)
    except Exception:
        return
    if keep:
        cur = _get_book(bid)
        for k, v in keep.items():
            cur[k] = v
        db.execute("UPDATE novel_books SET synopsis=?, style=?, outline=?, characters=? WHERE id=?",
                   (cur["synopsis"], cur["style"], cur["outline"], cur["characters"], bid))


def _remove_book_docs_from_kb(kb_id, title):
    """只清理项目库中属于该书名的小说归档文档，不动库本身与其它任何文档。"""
    if not kb_id:
        return
    safe_t = (title or "").strip()[:60]
    prefix = f"《{safe_t}》" if safe_t else ""
    if not prefix:
        return
    for d in (db.query("SELECT id, name, source FROM kb_docs WHERE kb_id=?", (kb_id,)) or []):
        nm = d.get("name") or ""
        src = d.get("source") or ""
        if nm.startswith(prefix) or (src == "novel_sys" and f"《{safe_t}" in nm):
            db.execute("DELETE FROM kb_doc_versions WHERE doc_id=?", (d["id"],))
            db.execute("DELETE FROM kb_docs WHERE id=?", (d["id"],))


def _unlink_external_script(bid):
    """取消关联：只解除指针与清理小说归档，绝不删除源项目的项目、剧本、分镜与项目库。"""
    b = _get_book(bid)
    kb_id = (b.get("kb_id") or "").strip()
    spid = (b.get("link_spid") or "").strip()
    t = int(db.now())
    # 清空 script_id 指针，防止后续删除小说时按 script_id 误删源项目剧本
    db.execute("UPDATE novel_scripts SET script_id='', updated_at=? WHERE book_id=?", (t, bid))
    if spid and kb_id:
        db.execute("UPDATE projects SET shared_kb_id='' WHERE id=? AND shared_kb_id=?", (spid, kb_id))
    # 若当前 kb_id 是源项目共用的项目库，清掉本书在里面的归档文件后新建小说自己的独立库
    is_shared_kb = False
    if kb_id and spid:
        okb = db.one("SELECT * FROM kb_bases WHERE id=?", (kb_id,))
        if okb and (okb.get("project_id") or "") == spid:
            is_shared_kb = True
    if is_shared_kb:
        _remove_book_docs_from_kb(kb_id, b.get("title"))
        kb_id = ""
    db.execute("UPDATE novel_books SET link_spid='', link_sids='[]', drama_pid='', mode='novel', kb_id=?, updated_at=? WHERE id=?",
               (kb_id, t, bid))
    sync_novel_mds(bid)
    return _book_brief(_get_book(bid))


def _get_book(bid, allow_trashed=True):
    b = db.one("SELECT * FROM novel_books WHERE id=?", (bid or "",))
    if not b or (not allow_trashed and b.get("trashed")):
        raise HTTPException(404, "小说不存在")
    return b


def _ep_of_title(title):
    return kb_sync._ep_of_title(title or "")


def _chapter_count(bid):
    r = db.one("SELECT COUNT(*) AS c, COALESCE(SUM(LENGTH(content)),0) AS w FROM novel_chapters WHERE book_id=?", (bid,)) or {}
    return int(r.get("c") or 0), int(r.get("w") or 0)


def _book_brief(b):
    bid = b["id"]
    cnt, words = _chapter_count(bid)
    sc = db.one("SELECT COUNT(*) AS c FROM novel_scripts WHERE book_id=? AND LENGTH(TRIM(content))>0", (bid,)) or {}
    kb_name = ""
    if b.get("kb_id"):
        k = db.one("SELECT name FROM kb_bases WHERE id=?", (b["kb_id"],))
        kb_name = (k or {}).get("name") or ""
    return {
        "id": bid, "title": b.get("title") or "未命名小说", "author": b.get("author") or "",
        "synopsis": b.get("synopsis") or "", "outline": b.get("outline") or "",
        "characters": b.get("characters") or "", "style": b.get("style") or "",
        "mode": b.get("mode") or "novel", "kb_id": b.get("kb_id") or "",
        "kb_name": kb_name, "drama_pid": b.get("drama_pid") or "",
        "md_step": int(b.get("md_step") or 10), "vol_step": int(b.get("vol_step") or 50),
        "pinned": int(b.get("pinned") or 0), "trashed": int(b.get("trashed") or 0), "trash_at": int(b.get("trash_at") or 0),
        "chapter_count": cnt, "word_count": words, "script_count": int(sc.get("c") or 0),
        "created_at": b.get("created_at") or 0, "updated_at": b.get("updated_at") or 0,
        "linked_script": _linked_script_info(b),
    }


# ---------------- 项目库归档与自动适配 ----------------
def _ensure_folder(kb_id, name):
    f = db.one("SELECT * FROM kb_folders WHERE kb_id=? AND COALESCE(parent_id,'')='' AND name=?", (kb_id, name))
    if f:
        return f["id"]
    fid = db.uid()
    db.execute("INSERT INTO kb_folders(id,kb_id,parent_id,name,created_at) VALUES(?,?,?,?,?)",
               (fid, kb_id, "", name, int(db.now())))
    return fid


def _ensure_kb(book):
    spid = _external_link_spid(book)
    t = int(db.now())
    if spid:
        kb_id = kb_sync.ensure_project_kb(spid)
        if (book.get("kb_id") or "") != kb_id:
            db.execute("UPDATE novel_books SET kb_id=?, updated_at=? WHERE id=?", (kb_id, t, book["id"]))
        f_novel = _ensure_folder(kb_id, "小说")
        # 设定文档也统一放进「小说」文件夹（不再另建设定/剧本镜像/分镜镜像文件夹）
        return kb_id, f_novel, f_novel
    kb_id = (book.get("kb_id") or "").strip()
    k = db.one("SELECT * FROM kb_bases WHERE id=?", (kb_id,)) if kb_id else None
    # 只复用小说系统自建的专属库（防止解绑后还指向源项目共用的项目库）
    if k and (k.get("creator") != "novel_system" or (k.get("project_id") or "")):
        kb_id, k = "", None
    if not k:
        kb_id = db.uid()
        db.execute(
            "INSERT INTO kb_bases(id,name,description,creator,enabled,project_id,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
            (kb_id, book.get("title") or "未命名小说", f"小说系统专属项目库 · 对应《{book.get('title') or ''}》", "novel_system", 1, book.get("drama_pid") or "", t, t),
        )
        db.execute("UPDATE novel_books SET kb_id=? WHERE id=?", (kb_id, book["id"]))
    f_novel = _ensure_folder(kb_id, "小说")
    f_set = _ensure_folder(kb_id, "设定与大纲")
    _ensure_folder(kb_id, "剧本")
    _ensure_folder(kb_id, "分镜")
    return kb_id, f_novel, f_set


def _md_group_name(book_title, a, b, max_ep=99):
    t = (book_title or "未命名小说").strip().replace("\n", " ")[:40] or "未命名小说"
    pad = 3 if (max_ep or 99) >= 100 else 2
    return f"《{t}》小说·第{a:0{pad}d}-{b:0{pad}d}集.md"


def _save_kb_version(doc, source="novel-sync"):
    try:
        vid = db.uid()
        db.execute("INSERT INTO kb_doc_versions(id,doc_id,kb_id,name,content,source,created_at) VALUES(?,?,?,?,?,?,?)",
                   (vid, doc["id"], doc.get("kb_id") or "", doc.get("name") or "", doc.get("content") or "", source, int(db.now())))
        rows = db.query("SELECT id FROM kb_doc_versions WHERE doc_id=? ORDER BY created_at DESC", (doc["id"],)) or []
        for r in rows[20:]:
            db.execute("DELETE FROM kb_doc_versions WHERE id=?", (r["id"],))
    except Exception:
        pass


def _upsert_kb_doc(kb_id, folder_id, name, content, kind, source="novel_sys"):
    t = int(db.now())
    old = db.one("SELECT * FROM kb_docs WHERE kb_id=? AND COALESCE(folder_id,'')=? AND name=?", (kb_id, folder_id, name))
    if old:
        if (old.get("content") or "") != content:
            _save_kb_version(old, source)
            db.execute("UPDATE kb_docs SET content=?, size=?, chunks=?, status='就绪', kind=?, source=?, updated_at=? WHERE id=?",
                       (content, len(content.encode("utf-8")), _chunks_n(content), kind, source, t, old["id"]))
        return old["id"], False
    did = db.uid()
    db.execute(
        "INSERT INTO kb_docs(id,kb_id,folder_id,name,ext,size,chunks,status,content,project_id,script_id,kind,source,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (did, kb_id, folder_id, name, "md", len(content.encode("utf-8")), _chunks_n(content), "就绪", content, "", "", kind, source, t, t),
    )
    return did, True


def sync_novel_mds(book_id):
    """按当前 md_step 将小说章节打包为 MD 写入专属项目库「小说」文件夹，并清理不再匹配的旧卷文件。"""
    book = _get_book(book_id)
    kb_id, f_novel, f_set = _ensure_kb(book)
    step = max(1, min(200, int(book.get("md_step") or 10)))
    chs = db.query("SELECT * FROM novel_chapters WHERE book_id=? ORDER BY num, created_at, rowid", (book_id,)) or []
    targets = {}
    nonempty = [c for c in chs if (c.get("content") or "").strip()]
    # 按集序分组（只将有内容的集打包进 MD；若整本无内容则创建第1组空占位模板文件便于用户直接编辑）
    pool = nonempty or chs[:1]
    for i in range(0, len(pool), step):
        grp = pool[i:i + step]
        if not grp:
            continue
        a, b = grp[0]["num"], grp[-1]["num"]
        name = _md_group_name(book.get("title"), a, b, chs[-1]["num"] if chs else 99)
        parts = []
        for c in grp:
            ttl = (c.get("title") or "").strip()
            h = f"## 第{c['num']}集" + (f" {ttl}" if ttl else "")
            body = (c.get("content") or "").strip()
            parts.append((h + "\n\n" + body).strip())
        targets[name] = ("\n\n".join(parts).strip() + "\n") if parts else ""

    existing = db.query("SELECT * FROM kb_docs WHERE kb_id=? AND COALESCE(folder_id,'')=?", (kb_id, f_novel)) or []
    kept_ids = set()
    for name, content in targets.items():
        did, _created = _upsert_kb_doc(kb_id, f_novel, name, content, "novel")
        kept_ids.add(did)
    # 移除已不属于当前分组规则的自动归档旧文档（保留手动非本系统文档）
    for d in existing:
        if d["id"] not in kept_ids and (d.get("source") or "") == "novel_sys":
            db.execute("DELETE FROM kb_doc_versions WHERE doc_id=?", (d["id"],))
            db.execute("DELETE FROM kb_docs WHERE id=?", (d["id"],))

    # 作品设定文档同步
    sblocks = []
    if (book.get("synopsis") or "").strip():
        sblocks.append("## 作品简介\n\n" + book["synopsis"].strip())
    if (book.get("style") or "").strip():
        sblocks.append("## 文风与叙事要求\n\n" + book["style"].strip())
    if (book.get("outline") or "").strip():
        sblocks.append("## 故事大纲\n\n" + book["outline"].strip())
    if (book.get("characters") or "").strip():
        sblocks.append("## 人物设定\n\n" + book["characters"].strip())
    set_name = f"《{(book.get('title') or '')[:40]}》作品设定.md"
    set_doc_id, _ = _upsert_kb_doc(kb_id, f_set, set_name, "\n\n".join(sblocks).strip() + "\n" if sblocks else "（暂未填写作品设定）\n", "setting")
    # 清理改名后遗留的旧设定文档（严格限定设定文件名，绝不删小说正文卷文档）
    for d in (db.query("SELECT * FROM kb_docs WHERE kb_id=? AND COALESCE(folder_id,'')=? AND source='novel_sys' AND name LIKE '%作品设定.md' AND id<>?", (kb_id, f_set, set_doc_id)) or []):
        db.execute("DELETE FROM kb_doc_versions WHERE doc_id=?", (d["id"],))
        db.execute("DELETE FROM kb_docs WHERE id=?", (d["id"],))

    # 关联外部项目共用项目库时：项目库本身已有源项目剧本归档，这里只维护「小说」文件夹，不再另建镜像文件夹
    if _external_link_spid(book):
        t = int(db.now())
        db.execute("UPDATE kb_bases SET updated_at=? WHERE id=?", (t, kb_id))
        files = [{"name": k, "chars": len(v)} for k, v in targets.items()]
        return {"ok": True, "kb_id": kb_id, "files": files, "count": len(files), "shared_project_kb": True}

    # 同步「剧本」「分镜」文件夹：若关联了外部剧本，只读镜像外部源剧本与分镜（不改动源数据）
    f_script = _ensure_folder(kb_id, "剧本")
    f_shot = _ensure_folder(kb_id, "分镜")
    if _is_script_linked(book):
        lrows = _linked_script_rows(book)
        sc_targets = {}
        for sr in lrows:
            ep = int(sr.get("ep_num") or 0)
            nm = f"第{ep:02d}集_剧本.md" if ep < 100 else f"第{ep}集_剧本.md"
            sc_targets[nm] = f"<!-- 关联外部剧本自动同步（只读镜像，源项目未改动） -->\n\n" + (sr.get("content") or "").strip() + "\n"
        sc_kept = set()
        for nm, txt_c in sc_targets.items():
            did, _ = _upsert_kb_doc(kb_id, f_script, nm, txt_c, "novel_script", source="script_link_mirror")
            sc_kept.add(did)
        for d in (db.query("SELECT id, source FROM kb_docs WHERE kb_id=? AND COALESCE(folder_id,'')=?", (kb_id, f_script)) or []):
            if d["id"] not in sc_kept and (d.get("source") or "") in ("script_link_mirror", "novel_script", "novel_script_md"):
                db.execute("DELETE FROM kb_doc_versions WHERE doc_id=?", (d["id"],))
                db.execute("DELETE FROM kb_docs WHERE id=?", (d["id"],))

        sh_targets = {}
        sids_set = [x["id"] for x in lrows]
        by_ep = {}
        if sids_set:
            marks = ",".join("?" for _ in sids_set)
            ep_of_sid = {x["id"]: int(x["ep_num"]) for x in lrows}
            for sh in (db.query(f"SELECT * FROM shots WHERE script_id IN ({marks}) ORDER BY script_id, idx, created_at", sids_set) or []):
                by_ep.setdefault(ep_of_sid.get(sh.get("script_id"), 1), []).append(sh)
        for ep_s, lst in sorted(by_ep.items()):
            lines = [f"# 《{book.get('title')}》第{ep_s}集 分镜脚本（关联同步）", ""]
            for j, sh in enumerate(lst, 1):
                desc = (sh.get("title") or sh.get("prompt") or "").replace("\n", " ")
                prm = (sh.get("prompt") or "").replace("\n", " ")
                lines.append(f"{j}. {desc}" + (f" —— 画面提示词：{prm}" if prm and prm != desc else ""))
            sh_targets[f"第{ep_s:02d}集_分镜脚本.md"] = "\n".join(lines) + "\n"
        sh_kept = set()
        for nm, txt_c in sh_targets.items():
            did, _ = _upsert_kb_doc(kb_id, f_shot, nm, txt_c, "novel_shot", source="script_link_shot")
            sh_kept.add(did)
        for d in (db.query("SELECT id, source FROM kb_docs WHERE kb_id=? AND COALESCE(folder_id,'')=?", (kb_id, f_shot)) or []):
            if d["id"] not in sh_kept and (d.get("source") or "") in ("script_link_shot", "novel_shot", "novel_shot_md"):
                db.execute("DELETE FROM kb_doc_versions WHERE doc_id=?", (d["id"],))
                db.execute("DELETE FROM kb_docs WHERE id=?", (d["id"],))
    else:
        sc_rows = db.query("SELECT * FROM novel_scripts WHERE book_id=? AND LENGTH(TRIM(content))>0 ORDER BY ep_num", (book_id,)) or []
        sc_targets = {}
        for sr in sc_rows:
            ep = int(sr.get("ep_num") or 0)
            nm = f"第{ep:02d}集_剧本.md" if ep < 100 else f"第{ep}集_剧本.md"
            sc_targets[nm] = (sr.get("content") or "").strip() + "\n"
        sc_kept = set()
        for nm, txt_c in sc_targets.items():
            did, _ = _upsert_kb_doc(kb_id, f_script, nm, txt_c, "novel_script")
            sc_kept.add(did)
        for d in (db.query("SELECT id, source FROM kb_docs WHERE kb_id=? AND COALESCE(folder_id,'')=?", (kb_id, f_script)) or []):
            if d["id"] not in sc_kept and (d.get("source") or "") in ("novel_script", "novel_script_md", "script_link_mirror"):
                db.execute("DELETE FROM kb_doc_versions WHERE doc_id=?", (d["id"],))
                db.execute("DELETE FROM kb_docs WHERE id=?", (d["id"],))

        sh_targets = {}
        dpid_m = (book.get("drama_pid") or "").strip()
        if dpid_m and db.one("SELECT id FROM projects WHERE id=?", (dpid_m,)):
            srows = db.query("SELECT * FROM scripts WHERE project_id=?", (dpid_m,)) or []
            sid_ep = {srow["id"]: (_ep_of_title(srow.get("title")) or 0) for srow in srows}
            sh_rows = db.query("SELECT * FROM shots WHERE project_id=? ORDER BY script_id, idx, created_at", (dpid_m,)) or []
            by_ep = {}
            for sh in sh_rows:
                ep_s = sid_ep.get(sh.get("script_id") or "") or _ep_of_title(sh.get("title")) or 1
                by_ep.setdefault(ep_s, []).append(sh)
            for ep_s, lst in sorted(by_ep.items()):
                lines = [f"# 《{book.get('title')}》第{ep_s}集 分镜脚本", ""]
                for j, sh in enumerate(lst, 1):
                    desc = (sh.get("title") or sh.get("prompt") or "").replace("\n", " ")
                    prm = (sh.get("prompt") or "").replace("\n", " ")
                    lines.append(f"{j}. {desc}" + (f" —— 画面提示词：{prm}" if prm and prm != desc else ""))
                sh_targets[f"第{ep_s:02d}集_分镜脚本.md"] = "\n".join(lines) + "\n"
        sh_kept = set()
        for nm, txt_c in sh_targets.items():
            did, _ = _upsert_kb_doc(kb_id, f_shot, nm, txt_c, "novel_shot")
            sh_kept.add(did)
        for d in (db.query("SELECT id, source FROM kb_docs WHERE kb_id=? AND COALESCE(folder_id,'')=?", (kb_id, f_shot)) or []):
            if d["id"] not in sh_kept and (d.get("source") or "") in ("novel_shot", "novel_shot_md", "script_link_shot"):
                db.execute("DELETE FROM kb_doc_versions WHERE doc_id=?", (d["id"],))
                db.execute("DELETE FROM kb_docs WHERE id=?", (d["id"],))

    t = int(db.now())
    db.execute("UPDATE kb_bases SET updated_at=? WHERE id=?", (t, kb_id))
    files = [{"name": k, "chars": len(v)} for k, v in targets.items()]
    return {"ok": True, "kb_id": kb_id, "files": files, "count": len(files)}


# ---------------- 短剧模式：发布 / 撤回（隔离核心） ----------------
def _drama_title(ep_num, raw_title=""):
    t = (raw_title or "").strip()
    t = re.sub(r"^第\s*\d+\s*[集话回章]\s*", "", t).strip(" ·・-—:：")
    return f"第{ep_num}集" + (f" {t[:28]}" if t else "")


def _upsert_published_script(book, ns_row):
    pid = ((book.get("link_spid") or "").strip() or (book.get("drama_pid") or "").strip())
    if not pid:
        return ""
    ep = int(ns_row.get("ep_num") or 1)
    title = _drama_title(ep, ns_row.get("title") or "")
    content = ns_row.get("content") or ""
    t = int(db.now())
    sid = (ns_row.get("script_id") or "").strip()
    row = db.one("SELECT * FROM scripts WHERE id=? AND project_id=?", (sid, pid)) if sid else None
    if not row:
        cands = db.query("SELECT * FROM scripts WHERE project_id=? ORDER BY created_at, rowid", (pid,)) or []
        row = next((r for r in cands if _ep_of_title(r.get("title")) == ep), None)
    if row:
        sid = row["id"]
        db.execute("UPDATE scripts SET title=?, content=?, updated_at=? WHERE id=?", (title, content, t, sid))
    else:
        sid = db.uid()
        db.execute("INSERT INTO scripts(id,project_id,title,content,created_at,updated_at) VALUES(?,?,?,?,?,?)",
                   (sid, pid, title, content, t, t))
    if sid != (ns_row.get("script_id") or ""):
        db.execute("UPDATE novel_scripts SET script_id=?, updated_at=? WHERE id=?", (sid, t, ns_row["id"]))
    try:
        kb_sync.sync_script(sid)
    except Exception:
        pass
    return sid


def _publish_drama(book_id):
    book = _get_book(book_id)
    if _external_link_spid(book):
        spid = _external_link_spid(book)
        kb_id = kb_sync.ensure_project_kb(spid)
        db.execute("UPDATE novel_books SET drama_pid=?, kb_id=?, mode='drama', updated_at=? WHERE id=?",
                   (spid, kb_id, int(db.now()), book_id))
        book = _get_book(book_id)
        ns_rows = db.query("SELECT * FROM novel_scripts WHERE book_id=? AND LENGTH(TRIM(content))>0 ORDER BY ep_num", (book_id,)) or []
        cnt = 0
        for ns in ns_rows:
            if _upsert_published_script(book, ns):
                cnt += 1
        sync_novel_mds(book_id)
        return {"ok": True, "mode": "drama", "drama_pid": spid, "script_count": cnt, "shared_external": True}
    book = _get_book(book_id)
    _ensure_schema()
    t = int(db.now())
    pid = (book.get("drama_pid") or "").strip()
    if not pid or not db.one("SELECT id FROM projects WHERE id=?", (pid,)):
        pid = db.uid()
        pname = f"《{(book.get('title') or '小说')[:30]}》短剧"
        db.execute("INSERT INTO projects(id,name,description,created_at,updated_at) VALUES(?,?,?,?,?)",
                   (pid, pname, "小说系统短剧模式自动生成的改编承载项目", t, t))
    db.execute("UPDATE novel_books SET drama_pid=?, mode='drama', updated_at=? WHERE id=?", (pid, t, book_id))
    kb_id, _fn, _fs = _ensure_kb(book)
    db.execute("UPDATE kb_bases SET project_id=?, name=? WHERE id=?", (pid, book.get("title") or "", kb_id))

    book = _get_book(book_id)
    # 1) 发布全部剧本镜像到 scripts
    ns_rows = db.query("SELECT * FROM novel_scripts WHERE book_id=? AND LENGTH(TRIM(content))>0 ORDER BY ep_num", (book_id,)) or []
    ep_to_sid = {}
    for ns in ns_rows:
        sid = _upsert_published_script(book, ns)
        ep_to_sid[int(ns["ep_num"])] = sid

    # 2) 恢复之前暂存的分镜 shots 与段落 script_segments
    baks = db.query("SELECT * FROM novel_shot_bak WHERE book_id=?", (book_id,)) or []
    restored_shots = 0
    for b in baks:
        try:
            data = json.loads(b.get("data_json") or "{}")
        except Exception:
            data = {}
        ep = int(b.get("ep_num") or 0)
        sid = ep_to_sid.get(ep) or ""
        if not sid:
            # 该集只有分镜没有剧本镜像，补建一条剧本记录
            sc_obj = data.get("script") or {}
            if (sc_obj.get("content") or "").strip():
                db.execute("INSERT INTO novel_scripts(id,book_id,chapter_id,ep_num,title,content,source,script_id,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                           (db.uid(), book_id, sc_obj.get("chapter_id") or "", ep, sc_obj.get("title") or _drama_title(ep), sc_obj.get("content"), "restore", "", t, t))
                ns_new = db.one("SELECT * FROM novel_scripts WHERE book_id=? AND ep_num=?", (book_id, ep))
                sid = _upsert_published_script(book, ns_new)
                ep_to_sid[ep] = sid
        for seg in (data.get("segments") or []):
            seg2 = dict(seg)
            seg2["project_id"] = pid
            if sid:
                seg2["script_id"] = sid
            cols = [r[1] for r in db.conn().execute("PRAGMA table_info(script_segments)").fetchall()]
            vals = [seg2.get(c) for c in cols]
            db.execute(f"INSERT OR IGNORE INTO script_segments({','.join(cols)}) VALUES({','.join(['?']*len(cols))})", vals)
        for sh in (data.get("shots") or []):
            sh2 = dict(sh)
            sh2["project_id"] = pid
            if sid:
                sh2["script_id"] = sid
            cols = [r[1] for r in db.conn().execute("PRAGMA table_info(shots)").fetchall()]
            vals = [sh2.get(c) for c in cols]
            db.execute(f"INSERT OR IGNORE INTO shots({','.join(cols)}) VALUES({','.join(['?']*len(cols))})", vals)
            restored_shots += 1
    if baks:
        db.execute("DELETE FROM novel_shot_bak WHERE book_id=?", (book_id,))

    # 若尚无剧本但已有小说正文，不自动生成（等用户点击生成），仅同步设定与小说 MD
    sync_novel_mds(book_id)
    return {"ok": True, "mode": "drama", "drama_pid": pid, "script_count": len(ep_to_sid), "restored_shots": restored_shots}


def _unpublish_drama(book_id):
    """切回纯小说模式/删除前：完整备份并撤回 scripts、shots、segments、projects 外部引用。"""
    book = _get_book(book_id)
    if _external_link_spid(book):
        # 关联的是外部源项目：绝不能删除源项目的 scripts/projects，只做安全解绑
        return _unlink_external_script(book_id)
    t = int(db.now())
    pid = (book.get("drama_pid") or "").strip()
    if pid:
        scripts = db.query("SELECT * FROM scripts WHERE project_id=?", (pid,)) or []
        all_shots = db.query("SELECT * FROM shots WHERE project_id=?", (pid,)) or []
        try:
            all_segs = db.query("SELECT * FROM script_segments WHERE project_id=?", (pid,)) or []
        except Exception:
            all_segs = []
        sids = {s["id"] for s in scripts}
        # 把用户在短剧工作室改过的最新剧本正文回写到 novel_scripts 镜像
        for s in scripts:
            ep = _ep_of_title(s.get("title")) or 0
            row = db.one("SELECT * FROM novel_scripts WHERE book_id=? AND script_id=?", (book_id, s["id"]))
            if not row and ep:
                row = db.one("SELECT * FROM novel_scripts WHERE book_id=? AND ep_num=?", (book_id, ep))
            if row:
                db.execute("UPDATE novel_scripts SET content=?, ep_num=COALESCE(NULLIF(?,0),ep_num), updated_at=? WHERE id=?",
                           (s.get("content") or "", ep, t, row["id"]))
            elif ep and (s.get("content") or "").strip():
                db.execute("INSERT INTO novel_scripts(id,book_id,chapter_id,ep_num,title,content,source,script_id,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                           (db.uid(), book_id, "", ep, s.get("title") or _drama_title(ep), s.get("content"), "studio", s["id"], t, t))

        # 备份分镜与段落（按集分组）
        eps = {int(r["ep_num"]) for r in (db.query("SELECT DISTINCT ep_num FROM novel_scripts WHERE book_id=?", (book_id,)) or [])}
        for s in scripts:
            ep = _ep_of_title(s.get("title")) or 0
            if ep:
                eps.add(ep)
        # 为已有 novel_scripts 的章匹配 ep
        for r in (db.query("SELECT * FROM novel_scripts WHERE book_id=?", (book_id,)) or []):
            if r.get("script_id") and r["script_id"] in sids:
                sh_for_s = [sh for sh in all_shots if sh.get("script_id") == r["script_id"]]
                if sh_for_s or not db.one("SELECT id FROM novel_shot_bak WHERE book_id=? AND ep_num=?", (book_id, int(r["ep_num"]))):
                    pass
        for ep in sorted(eps):
            ep_sids = {s["id"] for s in scripts if (_ep_of_title(s.get("title")) or 0) == ep}
            ns_row = db.one("SELECT script_id FROM novel_scripts WHERE book_id=? AND ep_num=?", (book_id, ep))
            if ns_row and ns_row.get("script_id") in sids:
                ep_sids.add(ns_row["script_id"])
            sh_list = [sh for sh in all_shots if (sh.get("script_id") or "") in ep_sids]
            seg_list = [sg for sg in all_segs if (sg.get("script_id") or "") in ep_sids]
            if not sh_list and not seg_list:
                continue
            # 合并同 ep 已有备份（理论上不应有）
            old_b = db.one("SELECT * FROM novel_shot_bak WHERE book_id=? AND ep_num=?", (book_id, ep))
            merged_sh, merged_sg = sh_list, seg_list
            if old_b:
                try:
                    od = json.loads(old_b["data_json"] or "{}")
                    have_sh = {x.get("id") for x in merged_sh}
                    for x in (od.get("shots") or []):
                        if x.get("id") not in have_sh:
                            merged_sh.append(x)
                    have_sg = {x.get("id") for x in merged_sg}
                    for x in (od.get("segments") or []):
                        if x.get("id") not in have_sg:
                            merged_sg.append(x)
                except Exception:
                    pass
                db.execute("DELETE FROM novel_shot_bak WHERE id=?", (old_b["id"],))
            sc_first = next((s for s in scripts if s["id"] in ep_sids), None) or {}
            payload = {"script": {"title": sc_first.get("title") or _drama_title(ep), "content": sc_first.get("content") or ""}, "shots": merged_sh, "segments": seg_list}
            db.execute("INSERT INTO novel_shot_bak(id,book_id,ep_num,data_json,created_at) VALUES(?,?,?,?,?)",
                       (db.uid(), book_id, ep, json.dumps(payload, ensure_ascii=False), t))

        # 清理项目库中由这些剧本产生的文档（不碰小说正文 MD）
        for sid in sids:
            for d in (db.query("SELECT id FROM kb_docs WHERE script_id=?", (sid,)) or []):
                db.execute("DELETE FROM kb_doc_versions WHERE doc_id=?", (d["id"],))
            db.execute("DELETE FROM kb_docs WHERE script_id=?", (sid,))
            db.execute("DELETE FROM script_history WHERE script_id=?", (sid,))
        db.execute("DELETE FROM shots WHERE project_id=?", (pid,))
        try:
            db.execute("DELETE FROM script_segments WHERE project_id=?", (pid,))
        except Exception:
            pass
        db.execute("DELETE FROM scripts WHERE project_id=?", (pid,))
        # 删除承载工作台项目行（移除首页最近项目/左侧项目列表中的痕迹）
        db.execute("DELETE FROM projects WHERE id=?", (pid,))

    if (book.get("kb_id") or ""):
        db.execute("UPDATE kb_bases SET project_id='' WHERE id=?", (book["kb_id"],))
    db.execute("UPDATE novel_books SET drama_pid='', mode='novel', updated_at=? WHERE id=?", (t, book_id))
    db.execute("UPDATE novel_scripts SET script_id='', updated_at=? WHERE book_id=?", (t, book_id))
    return {"ok": True, "mode": "novel", "removed_project_id": pid}


# ---------------- 章节排序与剧本对齐 ----------------
def _renumber_chapters(book_id):
    """将章节号规范为 1..N 连续整数，并让剧本 ep_num 跟随 chapter_id 自动对齐。"""
    t = int(db.now())
    chs = db.query("SELECT id, num FROM novel_chapters WHERE book_id=? ORDER BY num, created_at, rowid", (book_id,)) or []
    id_map = {}
    for i, c in enumerate(chs, 1):
        id_map[c["id"]] = i
        if int(c.get("num") or 0) != i:
            db.execute("UPDATE novel_chapters SET num=?, updated_at=? WHERE id=?", (i, t, c["id"]))
    nss = db.query("SELECT * FROM novel_scripts WHERE book_id=?", (book_id,)) or []
    for ns in nss:
        new_ep = id_map.get(ns.get("chapter_id") or "", int(ns.get("ep_num") or 1))
        if new_ep != int(ns.get("ep_num") or 0):
            db.execute("UPDATE novel_scripts SET ep_num=?, updated_at=? WHERE id=?", (new_ep, t, ns["id"]))
        if ns.get("script_id"):
            srow = db.one("SELECT id, title FROM scripts WHERE id=?", (ns["script_id"],))
            if srow:
                db.execute("UPDATE scripts SET title=?, updated_at=? WHERE id=?", (_drama_title(new_ep, srow.get("title")), t, srow["id"]))


def _upsert_novel_script(book_id, ep_num, title, content, source="manual", chapter_id=""):
    t = int(db.now())
    ep = max(1, int(ep_num or 1))
    if not chapter_id:
        ch = db.one("SELECT id FROM novel_chapters WHERE book_id=? AND num=?", (book_id, ep))
        chapter_id = ch["id"] if ch else ""
    old = db.one("SELECT * FROM novel_scripts WHERE book_id=? AND ep_num=?", (book_id, ep))
    if old:
        db.execute("UPDATE novel_scripts SET content=?, title=?, source=?, chapter_id=COALESCE(NULLIF(?,''),chapter_id), updated_at=? WHERE id=?",
                   (content, title or old.get("title") or "", source, chapter_id, t, old["id"]))
        sid = old["id"]
    else:
        sid = db.uid()
        db.execute("INSERT INTO novel_scripts(id,book_id,chapter_id,ep_num,title,content,source,script_id,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                   (sid, book_id, chapter_id, ep, title or f"第{ep}集", content, source, "", t, t))
    return sid


def _publish_single_if_drama(book_id, ep_num):
    b = _get_book(book_id)
    if (b.get("mode") or "novel") != "drama" or not (b.get("drama_pid") or ""):
        return
    ns = db.one("SELECT * FROM novel_scripts WHERE book_id=? AND ep_num=?", (book_id, int(ep_num)))
    if ns and (ns.get("content") or "").strip():
        _upsert_published_script(b, ns)


# ---------------- 文本解析（小说分章 / 剧本分集） ----------------
_NOVEL_HEAD_RE = re.compile(r"^\s*(?:#{1,4}\s*)?(?:【)?第\s*([0-9零〇一二三四五六七八九十百千万两]+)\s*[章节回话]\s*(?:】)?\s*(.*)$")
_CHAPTER_EN_RE = re.compile(r"^\s*(?:#{1,4}\s*)?chapter\s+([0-9]+)\b[^\n]*$", re.I)
_SCRIPT_HEAD_RE = re.compile(r"^\s*(?:#{1,4}\s*)?(?:【|\[)?第\s*([0-9零〇一二三四五六七八九十百千万两]+)\s*集(?:】|\])?\s*(.*)$")


def _clean_title_line(s):
    t = re.sub(r"^#{1,4}\s*", "", (s or "").strip())
    t = re.sub(r"^[【\[]|[】\]]$", "", t)
    return t.strip(" -—·:：|")[:60]


def _split_novel_text(text):
    lines = (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    raw = []
    pre = []
    for ln in lines:
        m = _NOVEL_HEAD_RE.match(ln) or _CHAPTER_EN_RE.match(ln)
        if m:
            ttl = _clean_title_line(ln)
            raw.append((ttl, []))
        else:
            if raw:
                raw[-1][1].append(ln)
            else:
                pre.append(ln)
    pre_txt = "\n".join(pre).strip()
    chapters = []
    if pre_txt and (len(pre_txt) >= 80 or not raw):
        chapters.append({"title": "序章", "content": pre_txt})
    for ttl, body_lines in raw:
        body = "\n".join(body_lines).strip()
        if ttl or body:
            chapters.append({"title": ttl, "content": body})
    if not chapters and (text or "").strip():
        # 没有识别到章节标题：按约 3500 字在段落边界切分
        paras = [p for p in (text or "").replace("\r", "").split("\n") if p.strip()]
        buf, cnt = [], 0
        idx = 1
        for p in paras:
            if cnt >= 3500 and buf:
                chapters.append({"title": f"第{idx}集", "content": "\n".join(buf).strip()})
                idx += 1
                buf, cnt = [], 0
            buf.append(p)
            cnt += len(p)
        if buf:
            chapters.append({"title": f"第{idx}集", "content": "\n".join(buf).strip()})
    out = []
    for i, c in enumerate(chapters, 1):
        t = c["title"]
        if not t or len(t) > 45:
            t = f"第{i}集"
        out.append({"num": i, "title": t[:60], "content": c["content"]})
    return out


def _split_script_text(text):
    lines = (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    items = []
    cur = None
    for ln in lines:
        m = _SCRIPT_HEAD_RE.match(ln)
        if m:
            ep = _cn_int(m.group(1)) or (len(items) + 1)
            sub = (m.group(2) or "").strip(" ·・-—:：】]")[:28]
            cur = {"ep_num": ep, "title": _drama_title(ep, sub), "content": ln.strip()}
            items.append(cur)
        else:
            if cur is None:
                if ln.strip():
                    cur = {"ep_num": 0, "title": "", "content": ln.strip()}
                    items.append(cur)
            else:
                cur["content"] += "\n" + ln
    items = [{"ep_num": x["ep_num"], "title": x["title"], "content": x["content"].strip()} for x in items if x["content"].strip()]
    return items


def _decode_file_text(name, data_b64):
    import base64
    raw = base64.b64decode(data_b64 or "")
    ext = (name or "").rsplit(".", 1)[-1].lower() if "." in (name or "") else "txt"
    if ext == "docx":
        from .kb import _extract_office
        return _extract_office(raw, ext) or ""
    if ext in ("zip", "doc"):
        raise HTTPException(400, "暂不支持 .doc/.zip 文件，请另存为 .docx 或 .txt 后导入")
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk"):
        try:
            return raw.decode(enc)
        except Exception:
            continue
    return raw.decode("utf-8", "ignore")


# ---------------- 接口：书籍 CRUD / 模式切换 / 回收站 ----------------
@router.get("/api/novel/books")
def list_books(include_trash: int = 0):
    _ensure_schema()
    cols = [r[1] for r in db.conn().execute("PRAGMA table_info(novel_books)").fetchall()]
    if "pinned" not in cols:
        db.execute("ALTER TABLE novel_books ADD COLUMN pinned INTEGER DEFAULT 0")
    rows = db.query("SELECT * FROM novel_books WHERE trashed=0 ORDER BY pinned DESC, updated_at DESC") or []
    out = []
    for b in rows:
        try:
            b = _align_linked_book_title(b)
        except Exception:
            pass
        out.append(_book_brief(b))
    trash = []
    if include_trash:
        trows = db.query("SELECT * FROM novel_books WHERE trashed=1 ORDER BY trash_at DESC") or []
        trash = [_book_brief(b) for b in trows]
    return {"books": out, "trash": trash}


@router.post("/api/novel/books")
async def create_book(req: Request):
    b = await req.json()
    _ensure_schema()
    title = (b.get("title") or "").strip()[:60] or "未命名小说"
    link_spid_req = (b.get("link_spid") or "").strip()
    if not link_spid_req:
        cf = _find_name_conflicts_all(title)
        if cf["projects"] or cf["books"]:
            nm = cf["projects"][0]["project_name"] if cf["projects"] else cf["books"][0]["title"]
            raise HTTPException(400, f"小说名称与已有作品《{nm}》重名。若不关联已有剧本/项目，请换一个不同的名称（名字不得一样）。")
    t = int(db.now())
    bid = db.uid()
    mode = "drama" if b.get("mode") == "drama" else "novel"
    md_step = max(1, min(200, int(b.get("md_step") or 10)))
    vol_step = max(2, min(1000, int(b.get("vol_step") or 50)))
    db.execute(
        "INSERT INTO novel_books(id,title,author,synopsis,outline,characters,style,mode,kb_id,drama_pid,md_step,vol_step,trashed,trash_at,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (bid, title, (b.get("author") or "").strip()[:40], b.get("synopsis") or "", b.get("outline") or "", b.get("characters") or "", b.get("style") or "", "novel", "", "", md_step, vol_step, 0, 0, t, t),
    )
    # 首章
    init_text = (b.get("first_chapter") or "").strip()
    ch_titles = b.get("chapters") or []
    if isinstance(ch_titles, list) and ch_titles:
        for i, c in enumerate(ch_titles[:2000], 1):
            if isinstance(c, dict):
                db.execute("INSERT INTO novel_chapters(id,book_id,num,title,content,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
                           (db.uid(), bid, i, (c.get("title") or f"第{i}集")[:60], c.get("content") or "", t, t))
    elif init_text:
        db.execute("INSERT INTO novel_chapters(id,book_id,num,title,content,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
                   (db.uid(), bid, 1, (b.get("first_title") or "第1集 开篇")[:60], init_text, t, t))
    else:
        db.execute("INSERT INTO novel_chapters(id,book_id,num,title,content,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
                   (db.uid(), bid, 1, "第1集", "", t, t))
    l_spid = (b.get("link_spid") or "").strip()
    l_sids = b.get("link_sids") or []
    if not (l_spid or l_sids):
        _ensure_kb(_get_book(bid))
    if l_spid or l_sids:
        _apply_external_link(bid, spid=l_spid, script_ids=l_sids if isinstance(l_sids, list) else [], fill_prose=bool(b.get("link_fill_prose")))
        if mode == "drama":
            _publish_drama(bid)
        return _book_brief(_get_book(bid))
    sync_novel_mds(bid)
    if mode == "drama":
        _publish_drama(bid)
    return _book_brief(_get_book(bid))


@router.get("/api/novel/books/{bid}")
def get_book_detail(bid: str):
    b = _get_book(bid)
    try:
        b = _align_linked_book_title(b)
    except Exception:
        pass
    brief = _book_brief(b)
    chs = db.query("SELECT id, num, title, LENGTH(COALESCE(content,'')) AS chars, updated_at FROM novel_chapters WHERE book_id=? ORDER BY num, created_at, rowid", (bid,)) or []
    ns_map = {}
    for r in (db.query("SELECT ep_num, title, LENGTH(COALESCE(content,'')) AS chars, source, updated_at FROM novel_scripts WHERE book_id=?", (bid,)) or []):
        ns_map[str(r["ep_num"])] = r
    brief["chapters"] = chs
    brief["scripts_map"] = ns_map
    # 预览当前项目库将生成的 MD 文件名列表
    step = brief["md_step"]
    non_empty = [c for c in chs if c["chars"] > 0]
    pool = non_empty or chs[:1]
    mds = []
    for i in range(0, len(pool), step):
        g = pool[i:i + step]
        if g:
            mds.append(_md_group_name(brief["title"], g[0]["num"], g[-1]["num"], (chs[-1]["num"] if chs else 99)))
    brief["md_preview"] = mds
    return brief


@router.patch("/api/novel/books/{bid}")
async def update_book(bid: str, req: Request):
    b = _get_book(bid)
    body = await req.json()
    fields = {}
    if "pinned" in body:
        db.execute("UPDATE novel_books SET pinned=? WHERE id=?", (1 if body.get("pinned") else 0, bid))
    if _is_script_linked(b):
        for lk in ("synopsis", "outline", "characters", "style"):
            if lk in body and body[lk] is not None and str(body[lk]).strip() != str(b.get(lk) or "").strip():
                raise HTTPException(403, f"已关联剧本：简介、大纲、人物、文风以剧本内设定为准不可修改，请先取消剧本关联后再自行编辑")
    for k in ("title", "author", "synopsis", "outline", "characters", "style"):
        if k in body and body[k] is not None:
            fields[k] = str(body[k]).strip()[:20000] if k not in ("title", "author") else str(body[k]).strip()[:60]
    # 关联剧本状态下小说名称自动跟随剧本名称，不允许自定义改名
    _lp_name_now = _linked_script_project_name(b)
    if _lp_name_now:
        fields["title"] = _lp_name_now[:60]
    if "md_step" in body:
        fields["md_step"] = max(1, min(200, int(body.get("md_step") or 10)))
    if "vol_step" in body:
        fields["vol_step"] = max(2, min(1000, int(body.get("vol_step") or 50)))
    if fields.get("title") == "":
        fields.pop("title", None)
    ext_spid_now = _external_link_spid(b)
    if fields.get("title") and not ext_spid_now:
        cf = _find_name_conflicts_all(fields["title"], exclude_bid=bid)
        if cf["projects"] or cf["books"]:
            nm = cf["projects"][0]["project_name"] if cf["projects"] else cf["books"][0]["title"]
            raise HTTPException(400, f"小说名称与已有作品《{nm}》重名。名字不能与已有剧本项目或小说一样，请换一个名称。")
    if fields:
        fields["updated_at"] = int(db.now())
        sets = ", ".join(f"{k}=?" for k in fields)
        db.execute(f"UPDATE novel_books SET {sets} WHERE id=?", list(fields.values()) + [bid])
    b = _get_book(bid)
    # 书名变更同步项目库名称（仅在非外部项目关联状态下同步；共用项目时绝不改源项目和源项目库名称）
    if b.get("kb_id") and not b.get("trashed") and not _external_link_spid(b):
        db.execute("UPDATE kb_bases SET name=? WHERE id=?", (b["title"], b["kb_id"]))
        if b.get("drama_pid") and b.get("mode") == "drama":
            db.execute("UPDATE projects SET name=? WHERE id=?", (f"《{b['title'][:30]}》短剧", b["drama_pid"]))
    sync_novel_mds(bid)
    return _book_brief(b)


@router.post("/api/novel/books/{bid}/mode")
async def switch_mode(bid: str, req: Request):
    b = _get_book(bid, allow_trashed=False)
    body = await req.json()
    target = body.get("mode")
    if target not in ("novel", "drama"):
        raise HTTPException(400, "无效的模式")
    if target == b.get("mode"):
        return {"ok": True, "book": _book_brief(b), "unchanged": True}
    if target == "drama":
        r = _publish_drama(bid)
    else:
        r = _unpublish_drama(bid)
    return {"ok": True, "switch_result": r, "book": _book_brief(_get_book(bid))}


@router.get("/api/novel/books/{bid}/delete-preview")
def delete_preview(bid: str):
    b = _get_book(bid)
    brief = _book_brief(b)
    md_cnt = 0
    if b.get("kb_id"):
        r = db.one("SELECT COUNT(*) AS c FROM kb_docs WHERE kb_id=?", (b["kb_id"],)) or {}
        md_cnt = int(r.get("c") or 0)
    pub_scripts = 0
    pub_shots = 0
    if b.get("drama_pid"):
        r1 = db.one("SELECT COUNT(*) AS c FROM scripts WHERE project_id=?", (b["drama_pid"],)) or {}
        r2 = db.one("SELECT COUNT(*) AS c FROM shots WHERE project_id=?", (b["drama_pid"],)) or {}
        pub_scripts = int(r1.get("c") or 0)
        pub_shots = int(r2.get("c") or 0)
    return {
        "title": brief["title"], "mode": brief["mode"], "chapter_count": brief["chapter_count"],
        "word_count": brief["word_count"], "script_count": brief["script_count"],
        "kb_docs": md_cnt, "kb_name": brief["kb_name"], "published_scripts": pub_scripts, "published_shots": pub_shots,
    }


def _purge_book_hard(bid: str):
    """永久彻底删除小说自身的数据（删除小说一律只删小说，绝不连带删除任何剧本项目、项目剧本或源项目项目库）。"""
    return _purge_book_only_separate(bid)


def _purge_book_novel_only(bid: str):
    """只删除小说：保留所有剧本项目的项目、剧本、分镜、素材与项目库。"""
    return _purge_book_only_separate(bid)


def _purge_book_only_separate(bid: str):
    """独立彻底删除小说本体：小说各子表 + novel_books + 该小说自己的归档 MD 文档/专属独立空库。"""
    b = _get_book(bid)
    kb_id = (b.get("kb_id") or "").strip()
    title = (b.get("title") or "").strip()
    other_users = (db.one("SELECT COUNT(*) AS c FROM novel_books WHERE kb_id=? AND id<>?", (kb_id, bid)) or {}).get("c") or 0
    is_novel_own_kb = False
    if kb_id:
        kb_row = db.one("SELECT * FROM kb_bases WHERE id=?", (kb_id,)) or {}
        non_novel_docs = 0
        for d in (db.query("SELECT name, source FROM kb_docs WHERE kb_id=?", (kb_id,)) or []):
            src = d.get("source") or ""
            nm = d.get("name") or ""
            if not src.startswith("novel_") and not (title and nm.startswith(f"《{title}》")):
                non_novel_docs += 1
        # 仅当库是小说系统专属库（非项目库 project_id 为空）且无其它小说共用、且无剧本/项目文档时，才连库壳一起删
        if (kb_row.get("creator") == "novel_system" and not (kb_row.get("project_id") or "").strip()
                and int(other_users or 0) == 0 and non_novel_docs == 0):
            is_novel_own_kb = True

    # 1) 清理本小说在项目库中的归档 MD 文档（只删《书名》开头的本小说文档）
    if kb_id:
        _remove_book_docs_from_kb(kb_id, title)
        if not is_novel_own_kb:
            for f in (db.query("SELECT id, name FROM kb_folders WHERE kb_id=?", (kb_id,)) or []):
                if f.get("name") in ("小说", "设定与大纲"):
                    left = (db.one("SELECT COUNT(*) AS c FROM kb_docs WHERE folder_id=?", (f["id"],)) or {}).get("c") or 0
                    if not left:
                        db.execute("DELETE FROM kb_folders WHERE id=?", (f["id"],))

    # 2) 若专属独立库壳可回收，则连同库内剩余小说文档与库壳彻底删除（不碰任何 projects 行）
    if is_novel_own_kb and db.one("SELECT id FROM kb_bases WHERE id=?", (kb_id,)):
        db.execute("UPDATE projects SET shared_kb_id='' WHERE shared_kb_id=?", (kb_id,))
        for d in (db.query("SELECT id FROM kb_docs WHERE kb_id=?", (kb_id,)) or []):
            db.execute("DELETE FROM kb_doc_versions WHERE doc_id=?", (d["id"],))
        db.execute("DELETE FROM kb_docs WHERE kb_id=?", (kb_id,))
        db.execute("DELETE FROM kb_folders WHERE kb_id=?", (kb_id,))
        db.execute("DELETE FROM conversations WHERE kb_id=?", (kb_id,))
        db.execute("DELETE FROM kb_bases WHERE id=?", (kb_id,))

    # 3) 清小说内部各表与小说主表；不删除 projects、不删除 scripts、不删除源项目项目库
    for tbl in ("novel_chapters", "novel_scripts", "novel_shot_bak", "novel_versions", "novel_messages"):
        db.execute(f"DELETE FROM {tbl} WHERE book_id=?", (bid,))
    db.execute("DELETE FROM novel_books WHERE id=?", (bid,))
    return {"ok": True, "purged": True, "scope": "novel_only", "project_kept": True}


@router.get("/api/novel/linked-novels")
def list_linked_novels(pid: str = ""):
    """查询指定项目当前关联（或绑定）的未删除小说，供删除项目/剧本确认弹窗清晰提示边界。"""
    pid = (pid or "").strip()
    if not pid:
        return {"novels": []}
    rows = db.query(
        "SELECT id, title FROM novel_books WHERE (link_spid=? OR drama_pid=?) AND COALESCE(trashed,0)=0 ORDER BY created_at",
        (pid, pid),
    ) or []
    out = []
    for r in rows:
        cnt = (db.one("SELECT COUNT(*) AS c FROM novel_chapters WHERE book_id=?", (r["id"],)) or {}).get("c") or 0
        out.append({"id": r["id"], "title": r.get("title") or "", "chapter_count": int(cnt)})
    return {"novels": out}


@router.delete("/api/novel/books/{bid}")
async def delete_book_hard(bid: str, confirm_name: str = "", scope: str = "single"):
    b = _get_book(bid)
    if (confirm_name or "").strip() != (b.get("title") or "").strip():
        raise HTTPException(400, "请输入完整小说名称以确认永久删除")
    # 无论调用方传什么 scope，小说删除始终只删小说，绝不连带删除剧本或项目
    return _purge_book_only_separate(bid)


@router.post("/api/novel/books/{bid}/restore")
async def restore_book(bid: str):
    b = _get_book(bid)
    db.execute("UPDATE novel_books SET trashed=0, trash_at=0, updated_at=? WHERE id=?", (int(db.now()), bid))
    if b.get("kb_id"):
        db.execute("UPDATE kb_bases SET name=? WHERE id=?", (b["title"], b["kb_id"]))
    sync_novel_mds(bid)
    return _book_brief(_get_book(bid))


@router.post("/api/novel/books/{bid}/purge")
async def purge_book(bid: str, confirm_name: str = ""):
    b = _get_book(bid)
    if (confirm_name or "").strip() != (b.get("title") or "").strip():
        raise HTTPException(400, "请输入完整小说名称以确认彻底删除")
    return _purge_book_only_separate(bid)


# ---------------- 接口：章节写作与管理 ----------------
@router.post("/api/novel/books/{bid}/chapters")
async def create_chapter(bid: str, req: Request):
    _get_book(bid, allow_trashed=False)
    body = await req.json()
    chs = db.query("SELECT id, num FROM novel_chapters WHERE book_id=? ORDER BY num, created_at, rowid", (bid,)) or []
    ids = [c["id"] for c in chs]
    after_num = body.get("after_num")
    pos = len(ids)
    if after_num is not None and str(after_num).isdigit():
        pos = max(0, min(len(ids), int(after_num)))
    new_id = db.uid()
    t = int(db.now())
    ttl = (body.get("title") or "").strip()[:60]
    db.execute("INSERT INTO novel_chapters(id,book_id,num,title,content,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
               (new_id, bid, pos + 1, ttl, body.get("content") or "", t, t))
    ids.insert(pos, new_id)
    for i, cid in enumerate(ids, 1):
        db.execute("UPDATE novel_chapters SET num=? WHERE id=?", (i, cid))
    _renumber_chapters(bid)
    sync_novel_mds(bid)
    return db.one("SELECT * FROM novel_chapters WHERE id=?", (new_id,))


@router.get("/api/novel/chapters/{cid}")
def get_chapter(cid: str):
    ch = db.one("SELECT * FROM novel_chapters WHERE id=?", (cid,))
    if not ch:
        raise HTTPException(404, "章节不存在")
    return ch


@router.patch("/api/novel/chapters/{cid}")
async def update_chapter(cid: str, req: Request):
    ch = db.one("SELECT * FROM novel_chapters WHERE id=?", (cid,))
    if not ch:
        raise HTTPException(404, "章节不存在")
    body = await req.json()
    t = int(db.now())
    title = (str(body["title"]).strip()[:60] if "title" in body and body["title"] is not None else ch.get("title") or "")
    content = (str(body["content"]) if "content" in body and body["content"] is not None else ch.get("content") or "")
    # 内容大幅变化或显式要求时存历史快照（避免自动保存每秒刷爆版本表：仅内容非空且距上次快照>10秒或手动保存时）
    old_content = ch.get("content") or ""
    if old_content and content != old_content:
        want_ver = bool(body.get("snapshot")) or abs(len(content) - len(old_content)) > 120
        if want_ver:
            last_v = db.one("SELECT created_at, content FROM novel_versions WHERE chapter_id=? ORDER BY created_at DESC LIMIT 1", (cid,))
            if not last_v or last_v.get("content") != old_content or (t - int(last_v.get("created_at") or 0)) > 60:
                db.execute("INSERT INTO novel_versions(id,book_id,chapter_id,title,content,source,created_at) VALUES(?,?,?,?,?,?,?)",
                           (db.uid(), ch["book_id"], cid, ch.get("title") or "", old_content, body.get("source") or "autosave", t))
    db.execute("UPDATE novel_chapters SET title=?, content=?, updated_at=? WHERE id=?", (title, content, t, cid))
    sync_novel_mds(ch["book_id"])
    return db.one("SELECT * FROM novel_chapters WHERE id=?", (cid,))


def _chapter_label(c):
    t = (c.get("title") or "").strip()
    if re.match(r"^第\s*\d+\s*[集章]", t):
        return t
    return f"第{c.get('num')}集" + (f" {t}" if t else "")


@router.delete("/api/novel/chapters/{cid}")
def delete_chapter(cid: str, confirm_title: str = ""):
    ch = db.one("SELECT * FROM novel_chapters WHERE id=?", (cid,))
    if not ch:
        raise HTTPException(404, "章节不存在")
    if (confirm_title or "").strip() != _chapter_label(ch):
        raise HTTPException(400, "请输入该集完整名称以确认删除")
    bid = ch["book_id"]
    ns = db.one("SELECT * FROM novel_scripts WHERE book_id=? AND chapter_id=?", (bid, cid))
    if ns:
        if ns.get("script_id"):
            try:
                from .scripts import _purge_script_rows
                if db.one("SELECT id FROM scripts WHERE id=?", (ns["script_id"],)):
                    _purge_script_rows(ns["script_id"])
            except Exception:
                pass
            # 如果按 script_id 关联在 _purge_script_rows 中已删除 novel_scripts，兼容再删一次
        db.execute("DELETE FROM novel_scripts WHERE book_id=? AND ep_num=?", (bid, ch["num"]))
    db.execute("DELETE FROM novel_versions WHERE chapter_id=?", (cid,))
    db.execute("DELETE FROM novel_chapters WHERE id=?", (cid,))
    _renumber_chapters(bid)
    b = _get_book(bid)
    if (b.get("mode") or "novel") == "drama":
        _publish_drama(bid)
    sync_novel_mds(bid)
    return {"ok": True}


@router.post("/api/novel/chapters/{cid}/move")
async def move_chapter(cid: str, req: Request):
    ch = db.one("SELECT * FROM novel_chapters WHERE id=?", (cid,))
    if not ch:
        raise HTTPException(404, "章节不存在")
    bid = ch["book_id"]
    body = await req.json()
    chs = db.query("SELECT id FROM novel_chapters WHERE book_id=? ORDER BY num, created_at, rowid", (bid,)) or []
    ids = [c["id"] for c in chs]
    if cid not in ids:
        raise HTTPException(404, "章节不在目录中")
    old_idx = ids.index(cid)
    ids.pop(old_idx)
    if body.get("to_num") is not None:
        to_num = max(1, min(len(ids) + 1, int(body["to_num"])))
        new_idx = to_num - 1
    else:
        step = -1 if body.get("dir") == -1 else 1
        new_idx = max(0, min(len(ids), old_idx + step))
    ids.insert(new_idx, cid)
    # 先加偏移避免更新中间态，再统一重排
    for i, cid_i in enumerate(ids):
        db.execute("UPDATE novel_chapters SET num=? WHERE id=?", (i + 1, cid_i))
    _renumber_chapters(bid)
    sync_novel_mds(bid)
    return {"ok": True, "num": new_idx + 1}


@router.get("/api/novel/chapters/{cid}/versions")
def list_versions(cid: str):
    rows = db.query("SELECT id, chapter_id, title, LENGTH(COALESCE(content,'')) AS chars, source, created_at FROM novel_versions WHERE chapter_id=? ORDER BY created_at DESC LIMIT 50", (cid,)) or []
    return {"versions": rows}


@router.get("/api/novel/versions/{vid}")
def get_version(vid: str):
    v = db.one("SELECT * FROM novel_versions WHERE id=?", (vid,))
    if not v:
        raise HTTPException(404, "版本不存在")
    return v


@router.post("/api/novel/versions/{vid}/restore")
def restore_version(vid: str):
    v = db.one("SELECT * FROM novel_versions WHERE id=?", (vid,))
    if not v:
        raise HTTPException(404, "版本不存在")
    ch = db.one("SELECT * FROM novel_chapters WHERE id=?", (v["chapter_id"],))
    if not ch:
        raise HTTPException(404, "章节已不存在")
    t = int(db.now())
    # 回滚前备份当前版本
    if (ch.get("content") or "").strip():
        db.execute("INSERT INTO novel_versions(id,book_id,chapter_id,title,content,source,created_at) VALUES(?,?,?,?,?,?,?)",
                   (db.uid(), ch["book_id"], ch["id"], ch.get("title") or "", ch.get("content") or "", "before-rollback", t))
    db.execute("UPDATE novel_chapters SET title=?, content=?, updated_at=? WHERE id=?", (v.get("title") or ch.get("title"), v.get("content") or "", t, ch["id"]))
    sync_novel_mds(ch["book_id"])
    return db.one("SELECT * FROM novel_chapters WHERE id=?", (ch["id"],))


# ---------------- 接口：导入解析与批量入库 ----------------
@router.post("/api/novel/parse-file")
async def parse_file(req: Request):
    body = await req.json()
    name = body.get("name") or ""
    kind = body.get("kind") or "novel"
    try:
        text = _decode_file_text(name, body.get("data") or "")
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(400, f"文件解析失败：{e}")
    if not (text or "").strip():
        raise HTTPException(400, "文件内容为空")
    if kind == "script":
        items = _split_script_text(text)
        return {"kind": "script", "items": items, "count": len(items), "has_ep_numbers": any(i["ep_num"] > 0 for i in items)}
    chapters = _split_novel_text(text)
    return {"kind": "novel", "chapters": chapters, "count": len(chapters)}


# ---------------- 剧本模式外部引用与后台逐集转换 ----------------
# ---------------- 同名检测 / 关联已有剧本 / 取消关联 ----------------
@router.get("/api/novel/name-conflicts")
def novel_name_conflicts(title: str = ""):
    t = (title or "").strip()
    if not t:
        return {"matches": [], "novel_matches": []}
    t_raw = t.strip("《》")
    t_norm = _norm_cmp_name(t)
    cands = {x for x in (t_raw, t_norm) if x}
    novel_matches = []
    for nb in (db.query("SELECT * FROM novel_books WHERE COALESCE(trashed,0)=0 ORDER BY updated_at DESC") or []):
        if (nb.get("title") or "").strip() in cands or _norm_cmp_name(nb.get("title")) in cands:
            cc, _w = _chapter_count(nb["id"])
            novel_matches.append({"book_id": nb["id"], "title": nb["title"], "chapter_count": cc,
                                  "mode": nb.get("mode") or "novel", "linked": _is_script_linked(nb)})
    return {"matches": _find_script_conflicts(t), "novel_matches": novel_matches}


@router.post("/api/novel/books/{bid}/link-external")
async def link_external_to_book(bid: str, req: Request):
    _get_book(bid, allow_trashed=False)
    body = await req.json()
    spid = (body.get("project_id") or "").strip()
    sids = body.get("script_ids") or []
    fill_prose = bool(body.get("fill_prose"))
    if not spid and not sids:
        raise HTTPException(400, "请指定要关联的剧本项目或剧本")
    brief = _apply_external_link(bid, spid=spid, script_ids=sids if isinstance(sids, list) else [], fill_prose=fill_prose)
    return {"ok": True, "merged": True, "book": brief}


@router.post("/api/novel/books/{bid}/unlink-script")
def unlink_script_from_book(bid: str):
    _get_book(bid, allow_trashed=False)
    return {"ok": True, "book": _unlink_external_script(bid)}


@router.post("/api/novel/import-script-link")
async def import_existing_script_link(req: Request):
    """小说导入里的「导入已有剧本」：直接关联该剧本，不污染剧本系统、共用项目库；同名小说自动并入。"""
    body = await req.json()
    spid = (body.get("project_id") or "").strip()
    target_bid = (body.get("book_id") or "").strip()
    fill_prose = bool(body.get("fill_prose", False))
    mode = "drama" if body.get("mode") == "drama" else "novel"
    proj = db.one("SELECT * FROM projects WHERE id=?", (spid,)) if spid else None
    if not proj:
        raise HTTPException(404, "要导入的剧本项目不存在")
    pr_name = (proj.get("name") or "未命名剧本").strip()[:60]
    merged = False
    book = None
    if target_bid:
        _get_book(target_bid, allow_trashed=False)
        book = _get_book(target_bid)
        merged = True
    else:
        # 自动查找同名已有小说并入
        t_norm = _norm_cmp_name(pr_name)
        for nb in (db.query("SELECT * FROM novel_books WHERE COALESCE(trashed,0)=0 ORDER BY updated_at DESC") or []):
            if _norm_cmp_name(nb.get("title")) == t_norm:
                book = nb
                merged = True
                break
    if book:
        bid = book["id"]
        brief = _apply_external_link(bid, spid=spid, fill_prose=fill_prose)
    else:
        lrows = _linked_script_rows({"link_spid": spid, "link_sids": "[]"})
        ch_init = []
        for idx, lr in enumerate(lrows, 1):
            ep = int(lr["ep_num"])
            ct = (lr.get("title") or f"第{ep}集").strip()
            if not re.match(r"^第\s*\d+", ct):
                ct = f"第{ep}集 {ct}"
            body_c = (f"（由关联剧本《{ct}》整理初稿）\n\n" + (lr.get("content") or "")) if fill_prose else ""
            ch_init.append({"title": ct, "content": body_c})
        db_c = mode
        req_b = {"title": pr_name, "mode": mode, "chapters": ch_init, "link_spid": spid, "link_fill_prose": False}
        brief = await create_book(FakeJsonRequest(req_b))
        bid = brief["id"]
        # 修正 mode（create_book 内 INSERT 固定 novel 再 switch）
        if mode == "drama":
            db.execute("UPDATE novel_books SET mode='drama' WHERE id=?", (bid,))
        # 重新关联以更新修正后的 mode
        brief = _apply_external_link(bid, spid=spid, fill_prose=False)
    return {"ok": True, "merged": merged, "book": brief}


class FakeJsonRequest:
    """内部复用 async 接口函数的轻量 Request 包装。"""
    def __init__(self, payload):
        self._payload = payload
    async def json(self):
        return self._payload


@router.get("/api/novel/referenceable")
def list_referenceable_novels():
    """外部功能（项目库 / 剧本转换）只能引用处于【剧本模式】的小说；纯小说模式完全不出现。"""
    out = []
    for b in (db.query("SELECT * FROM novel_books WHERE mode='drama' AND COALESCE(trashed,0)=0 ORDER BY updated_at DESC") or []):
        cnt = (db.one("SELECT COUNT(*) AS c FROM novel_chapters WHERE book_id=? AND LENGTH(TRIM(content))>0", (b["id"],)) or {}).get("c") or 0
        ext_spid = (b.get("link_spid") or "").strip() or (b.get("drama_pid") or "")
        ext_sc = (db.one("SELECT COUNT(*) AS c FROM scripts WHERE project_id=? AND LENGTH(TRIM(content))>0", (ext_spid or '__none__',)) or {}).get("c") or 0
        out.append({"id": b["id"], "title": b["title"], "chapter_count": b.get("chapter_count") or cnt, "written_count": cnt,
                    "script_count": ext_sc, "drama_pid": ext_spid or "", "kb_id": b.get("kb_id") or "", "linked_script": _is_script_linked(b)})
    return out


@router.post("/api/novel/books/{bid}/ensure-reference")
def ensure_novel_reference(bid: str):
    b = _get_book(bid, allow_trashed=False)
    if (b.get("mode") or "novel") != "drama":
        raise HTTPException(403, f"《{b.get('title')}》当前处于纯小说模式，未开放外部引用权限，请先在小说系统切换为「剧本模式」")
    if _is_script_linked(b):
        # 已关联外部剧本：直接关联源项目剧本，不重复转换、不往外部复制剧本
        sync_novel_mds(bid)
        ls = _linked_script_info(b)
        ext_cnt = ls["script_count"]
        eff_dpid = ls["spid"] or (b.get("drama_pid") or "")
        return {"ok": True, "book_id": bid, "title": b["title"], "drama_pid": eff_dpid, "kb_id": b.get("kb_id") or "",
                "script_count": ext_cnt, "chapter_count": b.get("chapter_count") or 0, "linked_script": True, "linked_project_name": ls["project_name"]}
    _publish_drama(bid)
    b = _get_book(bid)
    ext_sc = (db.one("SELECT COUNT(*) AS c FROM scripts WHERE project_id=? AND LENGTH(TRIM(content))>0", (b.get("drama_pid") or '__none__',)) or {}).get("c") or 0
    return {"ok": True, "book_id": bid, "title": b["title"], "drama_pid": b.get("drama_pid") or "", "kb_id": b.get("kb_id") or "", "script_count": ext_sc, "chapter_count": b.get("chapter_count") or 0}


def _local_script_from_novel(ep_num, ch):
    """未配置公网模型时的结构化本地改编：把小说段落整理为标准场次、动作与对白剧本格式。"""
    title = (ch.get("title") or f"第{ep_num}集").strip()
    title_clean = re.sub(r"^第\s*\d+\s*[集章]\s*", "", title) or title
    paras = [p.strip() for p in (ch.get("content") or "").splitlines() if p.strip()]
    scenes = []
    cur_lines = []
    for p in paras:
        cur_lines.append(p)
        if len(cur_lines) >= 5:
            scenes.append(cur_lines); cur_lines = []
    if cur_lines:
        scenes.append(cur_lines)
    if not scenes:
        scenes = [["（待补画面与对白）"]]
    out = [f"第{ep_num}集 {title_clean}", ""]
    for idx, grp in enumerate(scenes[:24], 1):
        tod = "夜" if any(k in " ".join(grp) for k in ("夜", "灯", "月色", "漆黑")) else "日"
        io = "内景" if any(k in " ".join(grp) for k in ("屋", "房", "室内", "店", "厅", "室")) else "外景"
        out.append(f"【场次 {idx}】主要场景（依原小说段落） · {tod} · {io}")
        for ln in grp:
            m_q = re.search(r"[“「]([^”」]+)[”」]", ln)
            if m_q:
                speaker = "角色"
                m_sp = re.search(r"([\u4e00-\u9fa5]{2,4})(?:说|道|问|答|喊道|低声|轻声)", ln)
                if m_sp:
                    speaker = m_sp.group(1)
                pre = ln[:m_q.start()].strip(" ，。：:：")
                out.append("△ " + (pre if pre else "人物神情微动，气氛紧绷。"))
                out.append(f"{speaker}（情绪饱满）：{m_q.group(1)}")
            else:
                out.append("△ " + ln[:120])
        out.append("")
    return "\n".join(out).strip()


async def _ai_convert_one_script(b, ch):
    """单集小说转剧本：优先用配置的公网 AGENT 模型改编，未配置或失败时回退本地结构化改编并标注来源。"""
    ep_num = int(ch.get("num") or 1)
    provider, model = llm.resolve_purpose_llm("script")

    if provider and model:
        sysp = (
            "你是资深短剧编剧，擅长把小说改编成高节奏、强冲突的竖屏短剧剧本。"
            f"请把用户提供的【小说第{ep_num}集正文】改编为可直接拍摄的剧本。格式：\n"
            f"第一行写：第{ep_num}集 章节名（去掉多余前缀）。\n"
            "正文按场次组织，每场以「【场次 N】场景地点 · 日/夜 · 内景/外景」开头，"
            "画面动作以「△ 」开头，人物对白格式「角色名（情绪/动作）：台词」。"
            "保留核心剧情、冲突与高光对白，结尾留钩子。只输出剧本内容，不要解释与代码块围栏。"
        )
        msgs = [
            {"role": "system", "content": sysp},
            {"role": "user", "content": f"作品：《{b.get('title')}》\n文风：{b.get('style') or '电影感、节奏紧凑'}\n\n{ch.get('content', '')[:16000]}"},
        ]
        try:
            txt = await llm.chat_once(provider, model, msgs, temperature=0.5, max_tokens=6000)
            txt = re.sub(r"^```(?:markdown|md|text)?\s*", "", (txt or "").strip(), flags=re.I)
            txt = re.sub(r"\s*```$", "", txt).strip()
            if txt and len(txt) > 30:
                return txt, "ai"
        except Exception:
            pass
    return _local_script_from_novel(ep_num, ch), "local"


def _ensure_shots_for_script(dpid, sid, script_title, script_content):
    """为已转换的剧本同步基础分镜（若该剧本已有分镜则保留），供外部引用与项目库分镜文件夹使用。"""
    exist = db.query("SELECT id FROM shots WHERE script_id=?", (sid,)) or []
    if exist:
        return len(exist)
    blocks = re.split(r"(?=【场次\s*\d+】)", script_content or "")
    blocks = [x.strip() for x in blocks if x.strip() and not (x.strip().startswith("第") and "【场次" not in x)]
    t = int(db.now())
    cnt = 0
    for i, blk in enumerate(blocks[:40], 1):
        first_ln = blk.splitlines()[0] if blk.splitlines() else script_title
        prm = " ".join(ln.strip() for ln in blk.splitlines()[1:3])[:160] or first_ln[:80]
        db.execute("INSERT INTO shots(id,project_id,script_id,idx,title,prompt,status,created_at) VALUES(?,?,?,?,?,?,?,?)",
                   (db.uid(), dpid, sid, i, first_ln[:60], prm, "待生成", t))
        cnt += 1
    return cnt


_CONVERT_TASKS = {}
import threading, asyncio
_CV_LOCK = threading.Lock()


def _run_convert_task(task_id, bid, ep_nums):
    st = _CONVERT_TASKS.get(task_id)
    if not st:
        return
    try:
        b = _get_book(bid, allow_trashed=False)
        _publish_drama(bid)  # 确保剧本模式挂载项目存在
        for i, ep in enumerate(ep_nums, 1):
            with _CV_LOCK:
                st["current_ep"] = ep
                st["logs"].append(f"▶ 开始转换第 {ep} 集…")
            ch = db.one("SELECT * FROM novel_chapters WHERE book_id=? AND num=?", (bid, ep))
            if not ch:
                continue
            txt, src_kind = asyncio.run(_ai_convert_one_script(_get_book(bid), ch))
            _upsert_novel_script(bid, ep, _drama_title(ep, ch.get("title") or ""), txt, source="convert", chapter_id=ch["id"])
            b_now = _get_book(bid)
            ns_row = db.one("SELECT * FROM novel_scripts WHERE book_id=? AND ep_num=?", (bid, ep))
            sid = _upsert_published_script(b_now, ns_row)
            _ensure_shots_for_script(b_now.get("drama_pid"), sid, ns_row.get("title"), txt)
            with _CV_LOCK:
                st["done"] = i
                st["results"].append({"ep": ep, "source": src_kind, "ok": True})
                st["logs"].append(f"✓ 第 {ep} 集转换完成（{'AI改编' if src_kind == 'ai' else '本地结构化改编'}，{len(txt)} 字）")
        _align_scripts_to_novel_meta(bid)
        sync_novel_mds(bid)
        with _CV_LOCK:
            st["status"] = "done"
            st["current_ep"] = 0
            st["logs"].append("🎉 全部集数后台转换完成，剧本与分镜已同步至外部项目与项目库对应文件夹！")
    except Exception as e:
        with _CV_LOCK:
            st["status"] = "error"
            st["error"] = str(e)[:300]
            st["logs"].append("✗ 转换中断：" + str(e)[:200])


# ---------------- 小说 <-> 剧本项目 双向逐集补齐（共用同一项目） ----------------
def _project_ep_scripts(spid):
    """返回 {ep_num: script_row}，按标题第N集解析集号。"""
    rows = db.query("SELECT * FROM scripts WHERE project_id=? ORDER BY created_at, rowid", (spid,)) or []
    out = {}
    for idx, r in enumerate(rows):
        ep = _ep_of_title(r.get("title")) or (idx + 1)
        if ep not in out:
            out[ep] = r
    return out


@router.get("/api/novel/books/{bid}/link-sync/status")
def link_sync_status(bid: str):
    b = _get_book(bid)
    spid = _external_link_spid(b)
    if not spid:
        return {"linked": False, "spid": "", "project_name": ""}
    proj = db.one("SELECT name FROM projects WHERE id=?", (spid,)) or {}
    ep_scripts = _project_ep_scripts(spid)
    script_eps = set(ep_scripts.keys())
    chs = db.query("SELECT num, title, LENGTH(COALESCE(content,'')) AS chars FROM novel_chapters WHERE book_id=? ORDER BY num", (bid,)) or []
    ch_all_nums = {int(c["num"]) for c in chs}
    novel_written_nums = {int(c["num"]) for c in chs if (c.get("chars") or 0) > 0}
    # 小说正文已写但项目还没有该集剧本的集号
    to_make_scripts = sorted(n for n in novel_written_nums if n not in script_eps)
    # 项目已有剧本但小说还没有正文（或缺该集目录）的集号
    to_make_chapters = sorted(n for n in script_eps if n not in novel_written_nums)
    return {
        "linked": True,
        "spid": spid,
        "project_name": proj.get("name") or "",
        "kb_name": (db.one("SELECT name FROM kb_bases WHERE id=?", (b.get("kb_id") or "",)) or {}).get("name") or "",
        "novel_chapter_count": len(chs),
        "novel_written_count": len(novel_written_nums),
        "project_script_count": len(script_eps),
        "script_max_ep": max(script_eps) if script_eps else 0,
        "to_make_scripts": to_make_scripts,
        "to_make_chapters": to_make_chapters,
    }


@router.post("/api/novel/books/{bid}/link-sync/script-from-chapter")
async def sync_script_from_chapter(bid: str, req: Request):
    b = _get_book(bid)
    spid = _external_link_spid(b)
    if not spid:
        raise HTTPException(400, "当前小说未关联剧本项目")
    body = await req.json()
    ep = int(body.get("ep_num") or body.get("ep_no") or 0)
    ch = db.one("SELECT * FROM novel_chapters WHERE book_id=? AND num=?", (bid, ep))
    if not ch or not (ch.get("content") or "").strip():
        raise HTTPException(400, f"小说第{ep}集正文为空，无法转换剧本")
    ep_scripts = _project_ep_scripts(spid)
    if ep in ep_scripts and not body.get("overwrite"):
        return {"ok": True, "ep_num": ep, "skipped": True, "chars": len(ep_scripts[ep].get("content") or "")}
    provider, model = llm.resolve_purpose_llm("script")
    if not provider or not model:
        raise HTTPException(400, "尚未设置可用的写作或 AGENT 模型接口，请到「服务与接口 → 写作与分镜」配置默认写作接口后再转换")
    from .. import plan_store as _ps
    _wl = _ps.word_limit(_ps.load(spid) or {})
    _mt_ch = min(24000, max(6000, int(max(_wl["min"], _wl["max"]) * 2.6) + 1800))
    sub_title = re.sub(r"^第\s*\d+\s*[集话回章]\s*", "", ch.get("title") or "").strip(" ·・-—:：")
    sysp = (
        "你是资深短剧编剧，擅长把小说章节改编成可直接拍摄的高节奏竖屏短剧剧本。格式要求：\n"
        f"第一行写：第{ep}集" + (f" {sub_title}" if sub_title else "") + "\n"
        "正文按场次组织，每场以「场景N｜地点｜日/夜」或「【场次 N】场景地点 · 日/夜 · 内景/外景」开头，"
        "随后写画面动作描写（以「△ 」开头）与人物对白（格式「角色名（情绪/动作）：台词」）。"
        "严格依据提供的小说原文改编，保留核心剧情、冲突与高光对白，不虚构偏离原作的剧情，结尾留钩子。\n"
        + (_wl["text"] if _wl["text"] else "本集剧本正文篇幅建议 1200～1800 字，紧凑饱满。") + "\n"
        "只输出剧本正文，不要解释、寒暄或 Markdown 代码块围栏。"
    )
    msgs = [
        {"role": "system", "content": sysp},
        {"role": "user", "content": f"作品：《{b.get('title')}》\n\n【小说第{ep}集原文】\n{ch['content'][:16000]}"},
    ]
    txt = (await llm.chat_once(provider, model, msgs, temperature=0.5, max_tokens=_mt_ch) or "").strip()
    txt = re.sub(r"^```(?:markdown|md|text)?\s*", "", txt, flags=re.I)
    txt = re.sub(r"\s*```$", "", txt).strip()
    if not txt:
        raise HTTPException(500, f"模型未返回第{ep}集剧本内容")
    ns_id = _upsert_novel_script(bid, ep, _drama_title(ep, sub_title or ch.get("title")), txt, source="ai_from_novel", chapter_id=ch["id"])
    ns_row = db.one("SELECT * FROM novel_scripts WHERE id=?", (ns_id,))
    sid = _upsert_published_script(b, ns_row)
    sync_novel_mds(bid)
    return {"ok": True, "ep_num": ep, "script_id": sid, "chars": len(txt), "title": _drama_title(ep, sub_title)}


@router.post("/api/novel/books/{bid}/link-sync/chapter-from-script")
async def sync_chapter_from_script(bid: str, req: Request):
    b = _get_book(bid)
    spid = _external_link_spid(b)
    if not spid:
        raise HTTPException(400, "当前小说未关联剧本项目")
    body = await req.json()
    ep = int(body.get("ep_num") or body.get("ep_no") or 0)
    ep_scripts = _project_ep_scripts(spid)
    sr = ep_scripts.get(ep)
    if not sr or not (sr.get("content") or "").strip():
        raise HTTPException(404, f"项目中未找到第{ep}集剧本")
    ch = db.one("SELECT * FROM novel_chapters WHERE book_id=? AND num=?", (bid, ep))
    t = int(db.now())
    if ch and (ch.get("content") or "").strip() and not body.get("overwrite"):
        return {"ok": True, "ep_num": ep, "skipped": True, "chars": len(ch["content"])}

    title_c = _drama_title(ep, sr.get("title") or f"第{ep}集")
    via = "ai"
    prose = ""
    provider, model = llm.resolve_purpose_llm("script")
    if provider and model:
        from .. import plan_store as _ps_nv
        _nwl = _ps_nv.novel_word_limit(_ps_nv.effective(spid, "") or {})
        _nv_mt = min(24000, max(5000, int(max(_nwl["min"], _nwl["max"]) * 2.6) + 1800)) if (_nwl["min"] or _nwl["max"]) else 5000
        sysp = (
            "你是资深网文作家，请把用户提供的短剧剧本第N集改编整理为对应的小说章节正文。"
            "要求：以小说叙事语言展开场景、动作与心理描写，保留剧本的核心剧情、人物关系与对白，不虚构重大新情节；"
            + (_nwl["text"] + "\n" if _nwl["text"] else "")
            + "不要输出场次号、△ 动作符号或剧本格式标记；只输出该章小说正文，不要写标题行，不要解释。"
        )
        try:
            raw = await llm.chat_once(provider, model, [
                {"role": "system", "content": sysp},
                {"role": "user", "content": f"【第{ep}集剧本】\n{sr['content'][:18000]}"},
            ], temperature=0.6, max_tokens=_nv_mt)
            prose = (raw or "").strip()
        except Exception:
            prose = ""
    if not prose:
        via = "script_draft"
        prose = sr["content"].strip()

    # 目录若不足则自动补齐第 1..ep 位
    cnt_r = (db.one("SELECT COUNT(*) AS c FROM novel_chapters WHERE book_id=?", (bid,)) or {}).get("c") or 0
    for n in range(int(cnt_r) + 1, ep + 1):
        db.execute("INSERT INTO novel_chapters(id,book_id,num,title,content,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
                   (db.uid(), bid, n, f"第{n}集", "", t, t))
    ch2 = db.one("SELECT * FROM novel_chapters WHERE book_id=? AND num=?", (bid, ep))
    db.execute("UPDATE novel_chapters SET title=?, content=?, updated_at=? WHERE id=?",
               (title_c, prose, t, ch2["id"]))
    # 同步更新该集剧本镜像关联到项目剧本行
    ns_old = db.one("SELECT id FROM novel_scripts WHERE book_id=? AND ep_num=?", (bid, ep))
    if ns_old:
        db.execute("UPDATE novel_scripts SET script_id=?, title=?, updated_at=? WHERE id=?", (sr["id"], title_c, t, ns_old["id"]))
    else:
        db.execute("INSERT INTO novel_scripts(id,book_id,chapter_id,ep_num,title,content,source,script_id,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                   (db.uid(), bid, ch2["id"], ep, title_c, sr["content"], "link_project", sr["id"], t, t))
    sync_novel_mds(bid)
    return {"ok": True, "ep_num": ep, "chars": len(prose), "via": via, "title": title_c}


@router.post("/api/novel/books/{bid}/convert-to-script")
async def start_convert_to_script(bid: str, req: Request):
    b = _get_book(bid, allow_trashed=False)
    body = await req.json()
    if (b.get("mode") or "novel") != "drama":
        raise HTTPException(403, "该小说当前为纯小说模式，外部不可引用；请先切换为「剧本模式」后再转换剧本")
    only_missing = bool(body.get("only_missing", True))
    ep_nums = body.get("ep_nums") or []
    _publish_drama(bid)
    b = _get_book(bid)
    dpid = b.get("drama_pid") or ""
    all_chs = db.query("SELECT * FROM novel_chapters WHERE book_id=? AND LENGTH(TRIM(content))>0 ORDER BY num", (bid,)) or []
    if not all_chs:
        raise HTTPException(400, "这本小说还没有任何已写正文的集，请先写小说再转换剧本")
    # 已有外部剧本的集号
    existing_eps = set()
    for sr in (db.query("SELECT title FROM scripts WHERE project_id=? AND LENGTH(TRIM(content))>0", (dpid,)) or []):
        e = _ep_of_title(sr.get("title"))
        if e:
            existing_eps.add(e)
    todo = []
    for ch in all_chs:
        n = int(ch["num"])
        if ep_nums and n not in [int(x) for x in ep_nums]:
            continue
        if only_missing and n in existing_eps:
            continue
        todo.append(n)
    # 防止同一本书并发重复跑两个转换任务
    for tk, tv in _CONVERT_TASKS.items():
        if tv.get("book_id") == bid and tv.get("status") == "running":
            return {"ok": True, "task_id": tk, "total": tv.get("total", 0), "already_running": True, "done": tv.get("done", 0)}
    if not todo:
        return {"ok": True, "task_id": "", "total": 0, "nothing_todo": True}
    task_id = db.uid()
    _CONVERT_TASKS[task_id] = {"status": "running", "book_id": bid, "total": len(todo), "done": 0, "current_ep": todo[0], "logs": [], "results": [], "started_at": int(db.now())}
    th = threading.Thread(target=_run_convert_task, args=(task_id, bid, todo), daemon=True)
    th.start()
    return {"ok": True, "task_id": task_id, "total": len(todo), "ep_nums": todo}


@router.get("/api/novel/convert-task/{tid}")
def get_convert_task(tid: str):
    st = _CONVERT_TASKS.get(tid)
    if not st:
        raise HTTPException(404, "转换任务不存在（服务重启后已清空任务缓存，可重新发起）")
    return st


# ---------------- 小说医生（小说系统专用 AGENT：权限仅限小说） ----------------
_DOCTOR_ACTION_RE = re.compile(r"<!--\s*NOVEL_ACTION\s*[:：]\s*([\s\S]*?)\s*-->")

_DOCTOR_SYS = """你是「小说医生」，是小说系统内置的专属小说创作与诊断 AI 搭档。
【你的专属身份与风格】专业、敏锐、有文采、直接给干货，拒绝空泛套话；既能像资深编辑一样诊断剧情节奏/逻辑/爽点/人物弧光，也能亲自下场写小说正文、设计大纲、人物小传与世界观。
【你的权限边界（严格遵守）】你只服务于「小说系统」内部的小说创作事务：小说构思、创建新书、编写章节、续写润色、人物设定、故事大纲、剧情诊断。你没有权限修改短剧剧本、分镜、画布或外部项目数据，也不向用户主动展开这些外部功能操作。在项目库里你也只被允许新增或修改该书「小说」文件夹内的正文文档，绝对不得创建、修改、删除「剧本」「分镜」「设定与大纲」或其它文件夹的内容；若某本小说已关联外部剧本（上下文会给出标记），其简介、大纲、人物、文风为锁定状态且以剧本内设定为准，你不得修改这些设定，只可协助创作小说正文。
【对话生成小说/章节动作协议】当用户明确要求你创建一本新小说、或把写好的正文存为新小说/新章节时，在正常回复之后，额外输出动作块（正文里写动作块，界面会自动解析执行并在卡片中展示结果）：
1) 创建新书（可带多集正文）：
<!--NOVEL_ACTION:{"action":"create_book","title":"书名","synopsis":"作品简介","outline":"故事大纲","characters":"人物设定","chapters":[{"title":"第1集 章节名","content":"完整小说正文"}]}-->
2) 给书架已有的某本书新增一集（book_id 必须用书架上给出的真实 id）：
<!--NOVEL_ACTION:{"action":"append_chapter","book_id":"书籍id","title":"第N集 标题","content":"完整小说正文"}-->
注意：动作块只在用户明确要求「创建/新建/存为小说/写入小说」时输出，普通讨论剧情或建议时不要乱输出；不要在动作块之外写 JSON 代码围栏。"""


@router.get("/api/novel/doctor/history")
def doctor_history(book_id: str = "global"):
    key = (book_id or "global").strip() or "global"
    rows = db.query("SELECT * FROM novel_messages WHERE book_id=? ORDER BY created_at, rowid LIMIT 120", (key,)) or []
    return {"messages": rows}


@router.delete("/api/novel/doctor/history")
def doctor_clear_history(book_id: str = "global"):
    key = (book_id or "global").strip() or "global"
    db.execute("DELETE FROM novel_messages WHERE book_id=?", (key,))
    return {"ok": True}


def _doctor_exec_actions(actions, default_bid):
    """执行小说医生输出的动作块，严格只写小说系统表与项目库小说归档。返回 (给前端的事件列表, 附加说明文本)。"""
    evs = []
    notes = []
    for act in actions[:4]:
        if not isinstance(act, dict):
            continue
        tp = act.get("action")
        try:
            if tp == "create_book":
                title = (str(act.get("title") or "").strip() or "未命名新书")[:60]
                # 若同名已存在则加后缀避免重复覆盖
                base_t = title
                k = 2
                while db.one("SELECT id FROM novel_books WHERE title=? AND COALESCE(trashed,0)=0", (title,)):
                    title = f"{base_t}{k}"; k += 1
                bid = db.uid()
                t = int(db.now())
                db.execute(
                    "INSERT INTO novel_books(id,title,author,synopsis,outline,characters,style,mode,kb_id,drama_pid,md_step,vol_step,trashed,trash_at,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (bid, title, "", str(act.get("synopsis") or "")[:5000], str(act.get("outline") or "")[:8000], str(act.get("characters") or "")[:8000], str(act.get("style") or "")[:500], "novel", "", "", 10, 50, 0, 0, t, t),
                )
                chs = act.get("chapters") or []
                if not isinstance(chs, list) or not chs:
                    chs = [{"title": "第1集 开篇", "content": ""}]
                written = 0
                for i, c in enumerate(chs[:60], 1):
                    if isinstance(c, dict):
                        ct = str(c.get("title") or f"第{i}集")[:60]
                        cc = str(c.get("content") or "")
                        if cc.strip():
                            written += 1
                        db.execute("INSERT INTO novel_chapters(id,book_id,num,title,content,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
                                   (db.uid(), bid, i, ct, cc, t, t))
                _ensure_kb(_get_book(bid))
                sync_novel_mds(bid)
                msg = f"已为你创建小说《{title}》（含 {len(chs[:60])} 集目录，其中 {written} 集已写入正文），并自动建立专属项目库与「小说 / 剧本 / 分镜 / 设定与大纲」文件夹完成归档。"
                conflicts = _find_script_conflicts(title)
                if conflicts:
                    try:
                        c0 = conflicts[0]
                        _apply_external_link(bid, spid=c0["project_id"], fill_prose=False)
                        msg += f" 检测到已有同名剧本项目《{c0['project_name']}》（{c0['script_count']} 集），已自动为你并入关联、共用项目库，原剧本未做任何改动。"
                    except Exception:
                        pass
                evs.append({"action": "create_book", "ok": True, "book_id": bid, "title": title, "chapter_count": len(chs[:60]), "message": msg})
                notes.append(msg)
            elif tp == "append_chapter":
                abid = str(act.get("book_id") or default_bid or "").strip()
                b = _get_book(abid, allow_trashed=False) if abid and abid != "global" else None
                if not b:
                    # 按标题匹配
                    m_title = act.get("book_title")
                    if m_title:
                        b = db.one("SELECT * FROM novel_books WHERE title=? AND COALESCE(trashed,0)=0", (str(m_title),))
                if not b:
                    continue
                cnt = (db.one("SELECT COUNT(*) AS c FROM novel_chapters WHERE book_id=?", (b["id"],)) or {}).get("c") or 0
                num = cnt + 1
                ttl = str(act.get("title") or f"第{num}集").strip()[:60]
                content = str(act.get("content") or "")
                t = int(db.now())
                cid = db.uid()
                db.execute("INSERT INTO novel_chapters(id,book_id,num,title,content,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
                           (cid, b["id"], num, ttl, content, t, t))
                sync_novel_mds(b["id"])
                msg = f"已在《{b['title']}》中新增「{ttl}」并同步到项目库归档。"
                evs.append({"action": "append_chapter", "ok": True, "book_id": b["id"], "chapter_id": cid, "title": b["title"], "chapter_title": ttl, "message": msg})
                notes.append(msg)
        except Exception as e:
            evs.append({"action": tp, "ok": False, "message": "动作执行失败：" + str(e)[:160]})
    return evs, ("\n\n".join(notes))


def _local_doctor_fallback(content, bid):
    """未配置公网模型时的本地兜底：支持对话直接生成一本新书并归档，或给出清晰的向导回复。"""
    txt = content.strip()
    is_create = bool(re.search(r"(写一本|写个|生成一本|创建一本|新建一本|帮我写一|创作一本|来一本|写部|写一部|开一本|新书)", txt))
    if is_create:
        m_t = re.search(r"《([^》]{1,24})》", txt)
        if m_t:
            title = m_t.group(1).strip()
        else:
            clean_q = re.sub(r"(帮我|请|给我|想要|想|写一本|写个|生成一本|创建一本|新建一本|创作一本|小说|故事|题材|关于|一本|一本小说|新书|的开篇|小说并归档)", "", txt).strip(" ，。、的了有")
            title = (clean_q[:8] or "星河长明") + "（AI初稿）"
        premise = txt[:120]
        c1 = (
            f"夜雨敲打着窗棂，城市霓虹在水雾中晕开一片模糊的光。\n\n"
            f"关于「{premise}」的故事，就从这样一个看似平常却暗藏暗涌的夜晚开始。\n\n"
            f"主角站在长街尽头，指尖微微发紧——三分钟前收到的那条陌生讯息，正安静地躺在手机屏幕里，像一颗被掐灭了引线的火种。谁都知道，只要再往前迈一步，原本的生活就会彻底脱轨。\n\n"
            f"可有些人，生来就不甘心只在别人写好的剧本里扮演配角。\n\n"
            f"（本集为小说医生未接入公网大模型时生成的开篇骨架，已自动归档至项目库；配置公网模型后可让小说医生继续扩写与精修完整剧情。）"
        )
        act = {"action": "create_book", "title": title, "synopsis": premise, "outline": f"核心立意：{premise}\n第一幕：触发事件与主角登场\n第二幕：矛盾升级与真相浮现\n第三幕：高潮对决与命运抉择", "characters": "（待小说医生结合模型能力完善人物小传）", "chapters": [{"title": f"第1集 {title.replace('（AI初稿）','')}·开篇", "content": c1}]}
        evs, note = _doctor_exec_actions([act], bid)
        bid_new = evs[0]["book_id"] if evs and evs[0].get("book_id") else ""
        reply = (
            f"好的，我是你的**小说医生**。我已经根据你的想法为你构思并创建了新小说**《{title}》**，自动写好了作品简介、三幕大纲，并生成了第 1 集开篇初稿！\n\n"
            f"📚 **已自动完成归档**：项目库里新建了同名项目库，内置「小说」「剧本」「分镜」「设定与大纲」文件夹，正文 MD 已按规则写入「小说」文件夹。\n\n"
            f"ℹ️ 当前尚未配置「AGENT 通用接口」的公网大模型，所以这次正文是由我的本地开篇骨架引擎生成的。去顶部「服务与接口 → AGENT 通用接口」选好公网模型后，我就能直接和你多轮深度对话、打磨人物与逐集精写正文了。"
        )
        return reply, evs
    reply = (
        "我是「小说医生」——小说系统专属的创作与诊断搭档，权限只服务于小说创作本身。\n\n"
        "你可以直接这样跟我说：\n"
        "1. **对话生成新书**：「帮我写一本都市悬疑小说《雨夜来信》，主角是心理咨询师」——我会直接建好书、写目录与开篇，并自动归档到项目库。\n"
        "2. **进入某本书后深度写作**：在左侧打开一本书，告诉我「续写第2集」「润色这一章对白」「帮我理一下人物动机」。\n\n"
        "当前系统还没配置公网大模型（服务与接口 → AGENT 通用接口），配置后我就能为你做全流程深度创作与剧情诊断。"
    )
    # 附带当前书架书目信息
    bs = db.query("SELECT title, mode FROM novel_books WHERE COALESCE(trashed,0)=0 ORDER BY updated_at DESC LIMIT 8") or []
    if bs:
        lst = "\n".join(f"- 《{b['title']}》（{'剧本模式' if b['mode'] == 'drama' else '纯小说模式'}）" for b in bs)
        reply += "\n\n**你当前书架上的小说**：\n" + lst
    return reply, []


@router.post("/api/novel/doctor/chat")
async def doctor_chat(req: Request):
    from ..common import sse
    body = await req.json()
    content = (body.get("content") or "").strip()
    if not content:
        raise HTTPException(400, "消息不能为空")
    raw_bid = (body.get("book_id") or "global").strip()
    b = None
    if raw_bid and raw_bid != "global":
        b = _get_book(raw_bid, allow_trashed=False)
    conv_key = b["id"] if b else "global"
    t = int(db.now())
    db.execute("INSERT INTO novel_messages(id,book_id,role,content,created_at) VALUES(?,?,?,?,?)",
               (db.uid(), conv_key, "user", content, t))

    pp = db.get_setting("purposes", {}) or {}
    ag = pp.get("agent") or {}
    provider, model = llm.resolve_agent_llm(ag.get("provider_id"), ag.get("model"))

    sysp_parts = [_DOCTOR_SYS]
    bs_all = db.query("SELECT id, title, mode, synopsis FROM novel_books WHERE COALESCE(trashed,0)=0 ORDER BY updated_at DESC LIMIT 30") or []
    shelf_lines = [f"- id={x['id']} 《{x['title']}》（{'剧本模式·可外部引用' if x['mode'] == 'drama' else '纯小说模式'}）" for x in bs_all]
    sysp_parts.append("【当前书架小说清单】\n" + ("\n".join(shelf_lines) if shelf_lines else "（书架暂空，可引导用户创建或对话生成第一本小说）"))
    if b:
        sysp_parts.append(f"【当前指定对话小说】id={b['id']} 《{b['title']}》")
        if _is_script_linked(b):
            ls = _linked_script_info(b)
            sysp_parts.append(f"【设定锁定标记】本书已关联外部剧本《{ls['project_name']}》，简介/大纲/人物/文风锁定以剧本为准，禁止修改或执行设定变更，仅可创作小说正文。")
        if (b.get("synopsis") or "").strip():
            sysp_parts.append("【作品简介】\n" + b["synopsis"][:1500])
        if (b.get("outline") or "").strip():
            sysp_parts.append("【故事大纲】\n" + b["outline"][:3000])
        if (b.get("characters") or "").strip():
            sysp_parts.append("【人物设定】\n" + b["characters"][:3000])
        ch_id = body.get("chapter_id") or ""
        cur_c = db.one("SELECT * FROM novel_chapters WHERE id=? AND book_id=?", (ch_id, b["id"])) if ch_id else None
        if not cur_c:
            cur_c = db.one("SELECT * FROM novel_chapters WHERE book_id=? ORDER BY num LIMIT 1", (b["id"],))
        if cur_c:
            sysp_parts.append(f"【当前参考章节】第{cur_c['num']}集《{cur_c.get('title') or ''}》\n{(cur_c.get('content') or '').strip()[:12000]}")
        prev = db.query("SELECT num, title, content FROM novel_chapters WHERE book_id=? ORDER BY num DESC LIMIT 3", (b["id"],)) or []
        if prev:
            prev.reverse()
            sysp_parts.append("【最近章节节选】\n" + "\n".join(f"第{x['num']}集《{x.get('title') or ''}》{(x.get('content') or '').strip()[:400]}" for x in prev))

    hist = db.query("SELECT role, content FROM novel_messages WHERE book_id=? ORDER BY created_at DESC, rowid DESC LIMIT 12", (conv_key,)) or []
    hist.reverse()
    msgs = [{"role": "system", "content": "\n\n".join(sysp_parts)}] + [{"role": r["role"], "content": r["content"]} for r in hist]

    async def gen():
        yield sse("start", {})
        # 未配置公网模型：本地智能兜底（支持直接对话生成新书并归档）
        if not provider or not model:
            reply, action_evs = _local_doctor_fallback(content, conv_key)
            clean_reply = reply.replace("**", "")
            for i in range(0, len(clean_reply), 18):
                chunk = clean_reply[i:i + 18]
                yield sse("delta", {"text": chunk})
            db.execute("INSERT INTO novel_messages(id,book_id,role,content,created_at) VALUES(?,?,?,?,?)",
                       (db.uid(), conv_key, "assistant", clean_reply, int(db.now())))
            for ev_obj in action_evs:
                yield sse("novel_action", ev_obj)
            yield sse("done", {})
            return
        full = ""
        try:
            async for chunk in llm.chat_stream(provider, model, msgs, temperature=0.7):
                full += chunk or ""
                yield sse("delta", {"text": chunk or ""})
        except Exception as e:
            if full.strip():
                clean = _DOCTOR_ACTION_RE.sub("", full).strip()
                db.execute("INSERT INTO novel_messages(id,book_id,role,content,created_at) VALUES(?,?,?,?,?)",
                           (db.uid(), conv_key, "assistant", clean, int(db.now())))
            yield sse("error", {"message": f"模型调用失败：{str(e)[:300]}"})
            yield sse("done", {})
            return
        # 解析并执行小说动作块
        acts = []
        for m in _DOCTOR_ACTION_RE.finditer(full or ""):
            try:
                acts.append(json.loads(m.group(1)))
            except Exception:
                pass
        clean = _DOCTOR_ACTION_RE.sub("", full or "").strip()
        evs, extra_note = ([], "")
        if acts:
            evs, extra_note = _doctor_exec_actions(acts, conv_key)
        final_text = (clean + ("\n\n" + extra_note if extra_note and extra_note not in clean else "")).strip()
        db.execute("INSERT INTO novel_messages(id,book_id,role,content,created_at) VALUES(?,?,?,?,?)",
                   (db.uid(), conv_key, "assistant", final_text or "已完成。", int(db.now())))
        for ev_obj in evs:
            yield sse("novel_action", ev_obj)
        yield sse("done", {})

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/api/novel/books/{bid}/import-chapters")
async def import_chapters(bid: str, req: Request):
    b = _get_book(bid, allow_trashed=False)
    body = await req.json()
    chapters = body.get("chapters") or []
    chapters = [c for c in chapters if isinstance(c, dict) and ((c.get("content") or "").strip() or (c.get("title") or "").strip())][:2000]
    if not chapters:
        raise HTTPException(400, "没有可导入的有效章节")
    mode = body.get("mode") or "append"  # append | replace | insert_after_current
    after_num = int(body.get("after_num") or 0)
    t = int(db.now())
    if mode == "replace":
        old_ids = [r["id"] for r in (db.query("SELECT id FROM novel_chapters WHERE book_id=?", (bid,)) or [])]
        for oid in old_ids:
            db.execute("DELETE FROM novel_versions WHERE chapter_id=?", (oid,))
        db.execute("DELETE FROM novel_chapters WHERE book_id=?", (bid,))
        for i, c in enumerate(chapters, 1):
            db.execute("INSERT INTO novel_chapters(id,book_id,num,title,content,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
                       (db.uid(), bid, i, (c.get("title") or f"第{i}集")[:60], c.get("content") or "", t, t))
    else:
        existing = db.query("SELECT id FROM novel_chapters WHERE book_id=? ORDER BY num, created_at, rowid", (bid,)) or []
        pos = len(existing) if mode != "insert" else max(0, min(len(existing), after_num))
        new_ids = []
        for k, c in enumerate(chapters):
            new_id = db.uid()
            new_ids.append(new_id)
            db.execute("INSERT INTO novel_chapters(id,book_id,num,title,content,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
                       (new_id, bid, pos + 1 + k, (c.get("title") or "")[:60] or f"新导入 {k+1}", c.get("content") or "", t, t))
        existing_ids = [r["id"] for r in existing]
        seq = existing_ids[:pos] + new_ids + existing_ids[pos:]
        for i, cid in enumerate(seq, 1):
            db.execute("UPDATE novel_chapters SET num=? WHERE id=?", (i, cid))
    _renumber_chapters(bid)
    sync_novel_mds(bid)
    # 如果当前是短剧模式，同步保留原剧本对齐
    return _book_brief(_get_book(bid))


# ---------------- 接口：短剧模式剧本生成 / 对齐 / 删除 ----------------
# ---------------- 剧本 -> 小说世界观/人物/大纲自动对齐 ----------------
_NON_CHAR_WORDS = {"旁白", "画外音", "内心独白", "独白", "字幕", "音效", "镜头", "画面", "场景", "时间", "地点", "内景", "外景", "导演", "动作", "备注", "转场", "音乐", "配乐", "特写", "远景", "近景", "全景"}


def _extract_script_meta(items):
    """纯规则从剧本集提取场景、人物与分集梗概（稳定离线可用，不依赖外部模型）。"""
    from collections import Counter
    scenes_c, chars_c = Counter(), Counter()
    char_eps, scene_eps = {}, {}
    outlines = []
    eps_sorted = sorted(items, key=lambda x: int(x.get("ep_num") or 0))
    for it in eps_sorted:
        ep = int(it.get("ep_num") or 0)
        content = it.get("content") or ""
        lines = [ln.strip() for ln in content.splitlines() if ln.strip()]
        ep_title = (it.get("title") or f"第{ep}集").strip()
        first_desc = ""
        ep_chars, ep_scenes = set(), set()
        for ln in lines:
            # 场次行提取场景
            m_sc = re.search(r"【场次[^】]*】\s*([^\n·•|｜]+)", ln) or re.search(r"场次\s*\d+\s*[】：:\-\s]\s*([^\n·•|｜]+)", ln)
            if m_sc:
                sc = m_sc.group(1).strip(" 　:：-—·")
                if 1 < len(sc) <= 18 and sc not in _NON_CHAR_WORDS:
                    scenes_c[sc] += 1
                    ep_scenes.add(sc)
            # 对白行提取人物
            m_ch = re.match(r"^([\u4e00-\u9fa5A-Za-z·]{2,8})(?:（[^）]*）|\([^)]*\))?[：:]", ln)
            if m_ch:
                nm = m_ch.group(1).strip()
                if nm not in _NON_CHAR_WORDS and not re.match(r"^第\d+[集场次]", nm):
                    chars_c[nm] += 1
                    ep_chars.add(nm)
                    if not first_desc:
                        # 不拿台词当首条描述，继续找 △ 或动作行
                        pass
            if not first_desc and (ln.startswith("△") or ln.startswith("▲") or (not m_ch and not ln.startswith("【") and not re.match(r"^第\d+", ln) and len(ln) >= 12 and "：" not in ln[:8] and ":" not in ln[:8])):
                first_desc = ln.lstrip("△▲ ").strip()[:60]
        for c in ep_chars:
            char_eps.setdefault(c, []).append(ep)
        for s in ep_scenes:
            scene_eps.setdefault(s, []).append(ep)
        if not first_desc:
            # 退而求其次取第一条非标题正文前 36 字
            body_lns = [l for l in lines[1:6] if len(l) >= 8]
            first_desc = (body_lns[0][:42] + ("…" if len(body_lns[0]) > 42 else "")) if body_lns else "（本集剧情待补）"
        outlines.append(f"第{ep}集：{ep_title} — {first_desc}")

    top_scenes = [s for s, _ in scenes_c.most_common(12)]
    top_chars = [c for c, _ in chars_c.most_common(16)]
    bg_lines = []
    if top_scenes:
        bg_lines.append("主要场景 / 世界观空间：" + "、".join(top_scenes[:10]))
    if top_chars:
        bg_lines.append("核心人物：" + "、".join(top_chars[:12]))
    if eps_sorted:
        first_t = (eps_sorted[0].get("title") or f"第{eps_sorted[0]['ep_num']}集").strip()
        last_t = (eps_sorted[-1].get("title") or f"第{eps_sorted[-1]['ep_num']}集").strip()
        bg_lines.append(f"剧本主线跨度：自「{first_t}」起，至「{last_t}」止，共 {len(eps_sorted)} 集剧情已导入对齐。")
    char_lines = []
    for c in top_chars:
        eps_l = char_eps.get(c) or []
        eps_str = "、".join(str(x) for x in eps_l[:8]) + ("…" if len(eps_l) > 8 else "")
        # 抓一句该角色代表台词
        sample = ""
        for it in eps_sorted:
            for ln in (it.get("content") or "").splitlines():
                if re.match(r"^" + re.escape(c) + r"(?:（[^）]*）)?[：:]", ln.strip()):
                    sample = re.split(r"[：:]", ln.strip(), 1)[-1].strip()[:36]
                    break
            if sample:
                break
        char_lines.append(f"- {c}（出现于第 {eps_str} 集，共 {chars_c[c]} 场戏）" + (f"：代表台词「{sample}」" if sample else ""))
    return {"bg": "\n".join(bg_lines) or "剧本暂未提取到明确场景与人物信息", "chars": "\n".join(char_lines) or "暂未识别到明确出场人物", "outlines": "\n".join(outlines)}


def _merge_mark_block(old_text, tag, body):
    block = f"【剧本自动对齐·{tag}】\n{body.strip()}\n【/剧本自动对齐】"
    s = old_text or ""
    pat = re.compile(r"\n*【剧本自动对齐·" + re.escape(tag) + r"】[\s\S]*?【/剧本自动对齐】")
    if pat.search(s):
        return pat.sub("\n\n" + block, s).strip()
    return (s.strip() + "\n\n" + block).strip() if s.strip() else block


def _align_scripts_to_novel_meta(bid):
    """把当前小说已有剧本里的世界观、场景、人物、分集大纲自动同步进小说作品设定与项目库设定 MD（幂等，不覆盖手写正文）。"""
    items = db.query("SELECT * FROM novel_scripts WHERE book_id=? ORDER BY ep_num", (bid,)) or []
    if not items:
        return False
    b = _get_book(bid)
    m = _extract_script_meta(items)
    syn = _merge_mark_block(b.get("synopsis"), "世界观与故事背景", m["bg"])
    out = _merge_mark_block(b.get("outline"), "分集大纲", m["outlines"])
    chs = _merge_mark_block(b.get("characters"), "人物设定", m["chars"])
    db.execute("UPDATE novel_books SET synopsis=?, outline=?, characters=?, updated_at=? WHERE id=?",
               (syn[:20000], out[:20000], chs[:20000], int(db.now()), bid))
    sync_novel_mds(bid)
    return True


@router.get("/api/novel/linkable-projects")
def list_linkable_projects():
    """列出可关联导入剧本的现有短剧项目（排除小说自身的承载项目）。"""
    own_dpids = {r["drama_pid"] for r in (db.query("SELECT drama_pid FROM novel_books WHERE COALESCE(drama_pid,'')<>''") or [])}
    out = []
    for p in (db.query("SELECT * FROM projects ORDER BY updated_at DESC") or []):
        if p["id"] in own_dpids:
            continue
        cnt = (db.one("SELECT COUNT(*) AS c FROM scripts WHERE project_id=?", (p["id"],)) or {}).get("c") or 0
        out.append({"id": p["id"], "name": p.get("name") or "未命名项目", "script_count": cnt})
    return out


@router.post("/api/novel/books/{bid}/scripts/link-project")
async def link_script_project(bid: str, req: Request):
    """关联已有短剧项目的剧本到当前小说：按集对齐、自动提取同步世界观/人物/大纲，可选为空白小说集填充初稿。"""
    b = _get_book(bid, allow_trashed=False)
    body = await req.json()
    spid = (body.get("project_id") or "").strip()
    fill_empty = bool(body.get("fill_empty_prose"))
    proj = db.one("SELECT * FROM projects WHERE id=?", (spid,))
    if not proj:
        raise HTTPException(404, "要关联的短剧项目不存在")
    rows = db.query("SELECT * FROM scripts WHERE project_id=? ORDER BY created_at, rowid", (spid,)) or []
    if not rows:
        raise HTTPException(400, f"项目《{proj.get('name')}》下还没有剧本内容，无法关联")
    # 解析每行剧本的集号：优先标题「第N集」，其次按顺序
    ep_items = []
    used_eps = set()
    for idx, r in enumerate(rows):
        t = r.get("title") or ""
        m_ep = re.search(r"第\s*(\d{1,4})\s*[集话回]", t)
        ep = int(m_ep.group(1)) if m_ep else (idx + 1)
        if ep in used_eps:
            ep = idx + 1
        used_eps.add(ep)
        ep_items.append({"ep_num": ep, "title": t, "content": r.get("content") or ""})

    # 确保当前处于短剧模式（切过去会创建/复用承载项目）
    if (b.get("mode") or "novel") != "drama":
        _publish_drama(bid)
        b = _get_book(bid)

    t = int(db.now())
    cnt_r = db.one("SELECT COUNT(*) AS c FROM novel_chapters WHERE book_id=?", (bid,)) or {}
    have = int(cnt_r.get("c") or 0)
    max_ep = max(x["ep_num"] for x in ep_items)
    for n in range(have + 1, max_ep + 1):
        db.execute("INSERT INTO novel_chapters(id,book_id,num,title,content,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
                   (db.uid(), bid, n, f"第{n}集（待写小说）", "", t, t))

    saved = 0
    filled = 0
    for it in ep_items:
        ep = it["ep_num"]
        _upsert_novel_script(bid, ep, _drama_title(ep, it["title"]), it["content"], source="link_project")
        saved += 1
        if fill_empty:
            ch = db.one("SELECT * FROM novel_chapters WHERE book_id=? AND num=?", (bid, ep))
            if ch and not (ch.get("content") or "").strip():
                db.execute("UPDATE novel_chapters SET content=?, updated_at=? WHERE id=?",
                           ("（由剧本初稿整理）\n\n" + it["content"], t, ch["id"]))
                filled += 1
    # 同步发布剧本与关联分镜，再自动对齐世界观/人物/大纲并写项目库
    _publish_drama(bid)
    meta_synced = _align_scripts_to_novel_meta(bid)
    sync_novel_mds(bid)
    return {"ok": True, "linked_count": saved, "filled_prose": filled, "meta_synced": meta_synced,
            "project_name": proj.get("name"), "book": _book_brief(_get_book(bid))}


@router.post("/api/novel/books/{bid}/scripts/apply")
async def apply_scripts(bid: str, req: Request):
    b = _get_book(bid, allow_trashed=False)
    body = await req.json()
    items = body.get("items") or []
    default_start = int(body.get("start_ep") or 1)
    t = int(db.now())
    saved = 0
    for idx, it in enumerate(items):
        if not isinstance(it, dict) or not (it.get("content") or "").strip():
            continue
        ep = int(it.get("ep_num") or 0)
        if ep <= 0:
            ep = default_start + idx
        # 若小说目录尚未覆盖该集，自动补齐对应集位（保证集数严格对齐）
        cnt_r = db.one("SELECT COUNT(*) AS c FROM novel_chapters WHERE book_id=?", (bid,)) or {}
        if ep > int(cnt_r.get("c") or 0):
            have = int(cnt_r.get("c") or 0)
            for n in range(have + 1, ep + 1):
                db.execute("INSERT INTO novel_chapters(id,book_id,num,title,content,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
                           (db.uid(), bid, n, f"第{n}集（待写小说）", "", t, t))
        _upsert_novel_script(bid, ep, _drama_title(ep, it.get("title") or ""), it.get("content") or "", source=body.get("source") or "paste")
        saved += 1
    if (b.get("mode") or "novel") == "drama":
        _publish_drama(bid)  # 幂等全量对齐发布
    meta_synced = _align_scripts_to_novel_meta(bid) if saved else False
    sync_novel_mds(bid)
    return {"ok": True, "saved": saved, "meta_synced": meta_synced, "book": _book_brief(_get_book(bid))}


@router.post("/api/novel/books/{bid}/scripts/generate")
async def generate_script_one(bid: str, req: Request):
    b = _get_book(bid, allow_trashed=False)
    body = await req.json()
    ep_num = int(body.get("ep_num") or 1)
    ch = db.one("SELECT * FROM novel_chapters WHERE book_id=? AND num=?", (bid, ep_num))
    if not ch or not (ch.get("content") or "").strip():
        raise HTTPException(400, f"第{ep_num}集小说正文为空，请先编写小说内容再生成剧本")
    provider, model = llm.resolve_purpose_llm("script")
    if not provider or not model:
        raise HTTPException(400, "尚未设置可用写作模型，请先到「服务与接口 → 写作与分镜」配置默认写作接口（或指定剧本写作模型）")
    sysp = (
        "你是资深短剧编剧，擅长把小说改编成高节奏、强冲突的竖屏短剧剧本。"
        "请把用户提供的小说章节正文改编为可直接拍摄的剧本。格式要求：\n"
        f"第一行写：第{ep_num}集 {ch.get('title') or ''}（去掉多余前缀）。\n"
        "正文按场次组织，每场以「【场次 N】场景地点 · 日/夜 · 内景/外景」开头，"
        "随后写画面动作描写（以「△ 」开头）与人物对白（格式「角色名（情绪/动作）：台词」）。"
        "保留原章节的核心剧情、冲突与高光对白，节奏紧凑，结尾留钩子。"
        "只输出剧本内容，不要输出任何解释、寒暄或 Markdown 代码块围栏。"
    )
    msgs = [
        {"role": "system", "content": sysp},
        {"role": "user", "content": f"作品：《{b.get('title')}》\n文风参考：{b.get('style') or '电影感、节奏紧凑'}\n\n【小说第{ep_num}集正文】\n{ch['content'][:16000]}"},
    ]
    txt = await llm.chat_once(provider, model, msgs, temperature=0.5, max_tokens=6000)
    txt = (txt or "").strip()
    txt = re.sub(r"^```(?:markdown|md|text)?\s*", "", txt, flags=re.I)
    txt = re.sub(r"\s*```$", "", txt).strip()
    if not txt:
        raise HTTPException(500, "模型未返回有效剧本内容，请重试")
    _upsert_novel_script(bid, ep_num, _drama_title(ep_num, ch.get("title") or ""), txt, source="ai", chapter_id=ch["id"])
    _publish_single_if_drama(bid, ep_num)
    _align_scripts_to_novel_meta(bid)
    ns = db.one("SELECT * FROM novel_scripts WHERE book_id=? AND ep_num=?", (bid, ep_num))
    return {"ok": True, "ep_num": ep_num, "script": ns}


@router.get("/api/novel/books/{bid}/scripts/{ep_num}")
def get_script_by_ep(bid: str, ep_num: int):
    ns = db.one("SELECT * FROM novel_scripts WHERE book_id=? AND ep_num=?", (bid, ep_num))
    return {"script": ns}


@router.post("/api/novel/books/{bid}/scripts/save")
async def save_script_one(bid: str, req: Request):
    _get_book(bid, allow_trashed=False)
    body = await req.json()
    ep = int(body.get("ep_num") or 1)
    content = body.get("content") or ""
    if not content.strip():
        raise HTTPException(400, "剧本内容不能为空")
    _upsert_novel_script(bid, ep, body.get("title") or _drama_title(ep), content, source="manual")
    _publish_single_if_drama(bid, ep)
    _align_scripts_to_novel_meta(bid)
    return {"ok": True}


@router.delete("/api/novel/books/{bid}/scripts/{ep_num}")
def delete_script_by_ep(bid: str, ep_num: int):
    ns = db.one("SELECT * FROM novel_scripts WHERE book_id=? AND ep_num=?", (bid, int(ep_num)))
    if ns and ns.get("script_id"):
        sid = ns["script_id"]
        for d in (db.query("SELECT id FROM kb_docs WHERE script_id=?", (sid,)) or []):
            db.execute("DELETE FROM kb_doc_versions WHERE doc_id=?", (d["id"],))
        db.execute("DELETE FROM kb_docs WHERE script_id=?", (sid,))
        db.execute("DELETE FROM scripts WHERE id=?", (sid,))
    db.execute("DELETE FROM novel_scripts WHERE book_id=? AND ep_num=?", (bid, int(ep_num)))
    return {"ok": True}


# ---------------- 接口：导出（按集 / 按卷 / 按全部，md / txt / zip） ----------------
@router.get("/api/novel/books/{bid}/export")
def export_book(bid: str, scope: str = "all", start: int = 1, end: int = 10, vol: int = 1, fmt: str = "md", target: str = "novel"):
    b = _get_book(bid)
    vol_step = max(2, int(b.get("vol_step") or 50))
    if target == "script":
        rows = db.query("SELECT ep_num AS num, title, content FROM novel_scripts WHERE book_id=? AND LENGTH(TRIM(content))>0 ORDER BY ep_num", (bid,)) or []
    else:
        rows = db.query("SELECT num, title, content FROM novel_chapters WHERE book_id=? AND LENGTH(TRIM(content))>0 ORDER BY num", (bid,)) or []

    if scope == "range":
        a, e = max(1, int(start)), max(1, int(end))
        if a > e:
            a, e = e, a
        rows = [r for r in rows if a <= int(r["num"]) <= e]
        label = f"第{a}-{e}集"
    elif scope == "volume":
        v = max(1, int(vol))
        a = (v - 1) * vol_step + 1
        e = v * vol_step
        rows = [r for r in rows if a <= int(r["num"]) <= e]
        label = f"第{v}卷_第{a}-{e}集"
    else:
        label = "全本"

    title_safe = re.sub(r'[\\/:*?"<>|\s]+', "_", b.get("title") or "小说").strip("_") or "小说"
    unit_title = "剧本" if target == "script" else "小说"
    ext = "txt" if fmt == "txt" else "md"

    def one_text(items, with_book_head=False):
        parts = []
        if with_book_head:
            head = f"《{b.get('title')}》{unit_title}"
            if b.get("author") and target != "script":
                head += f"\n作者：{b['author']}"
            if b.get("synopsis") and target != "script":
                head += f"\n\n内容简介：\n{b['synopsis']}"
            parts.append(head)
        for r in items:
            h = (r.get("title") or "").strip()
            if not h:
                h = f"第{r['num']}集"
            elif not re.match(r"^第\d+", h):
                h = f"第{r['num']}集 {h}"
            body = (r.get("content") or "").strip()
            parts.append((f"## {h}\n\n" if fmt != "txt" else h + "\n\n") + body)
        sep = "\n\n---\n\n" if fmt != "txt" else "\n\n\n"
        return sep.join(parts) + "\n"

    if not rows:
        raise HTTPException(400, "所选范围内还没有可导出的内容")

    from fastapi import Response as _Resp
    if fmt == "zip":
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            if scope == "all":
                # 按卷分文件打包
                v = 1
                i = 0
                while i < len(rows):
                    grp = [r for r in rows[i:i + vol_step]]
                    va, vb = grp[0]["num"], grp[-1]["num"]
                    z.writestr(f"{title_safe}/第{v}卷_第{va}-{vb}集.{ext}", one_text(grp))
                    v += 1
                    i += vol_step
            else:
                for r in rows:
                    st = re.sub(r'[\\/:*?"<>|\s]+', "_", f"第{r['num']}集_{r.get('title') or ''}")[:60]
                    z.writestr(f"{st}.{ext}", one_text([r]))
        fname = f"{title_safe}_{unit_title}_{label}.zip"
        return Response(content=buf.getvalue(), media_type="application/zip",
                        headers={"Content-Disposition": f"attachment; filename=\"export.zip\"; filename*=UTF-8''{quote(fname)}"})

    content = one_text(rows, with_book_head=(scope == "all"))
    mime = "text/plain; charset=utf-8" if ext == "txt" else "text/markdown; charset=utf-8"
    fname = f"{title_safe}_{unit_title}_{label}.{ext}"
    return Response(content=content.encode("utf-8"), media_type=mime,
                    headers={"Content-Disposition": f"attachment; filename=\"export.{ext}\"; filename*=UTF-8''{quote(fname)}"})


# ---------------- 接口：小说专属 AGENT 对话 ----------------
@router.get("/api/novel/books/{bid}/chat")
def list_novel_chat(bid: str):
    _get_book(bid)
    rows = db.query("SELECT id, role, content, created_at FROM novel_messages WHERE book_id=? ORDER BY created_at, rowid LIMIT 200", (bid,)) or []
    return {"messages": rows}


@router.delete("/api/novel/books/{bid}/chat")
def clear_novel_chat(bid: str):
    _get_book(bid)
    db.execute("DELETE FROM novel_messages WHERE book_id=?", (bid,))
    return {"ok": True}


@router.post("/api/novel/books/{bid}/chat")
async def novel_chat(bid: str, req: Request):
    b = _get_book(bid, allow_trashed=False)
    body = await req.json()
    content = (body.get("content") or "").strip()
    if not content:
        raise HTTPException(400, "消息不能为空")
    chapter_id = body.get("chapter_id") or ""
    t = int(db.now())
    db.execute("INSERT INTO novel_messages(id,book_id,role,content,created_at) VALUES(?,?,?,?,?)",
               (db.uid(), bid, "user", content, t))

    pp = db.get_setting("purposes", {}) or {}
    ag = pp.get("agent") or {}
    provider, model = llm.resolve_agent_llm(ag.get("provider_id"), ag.get("model"))
    cur_ch = db.one("SELECT * FROM novel_chapters WHERE id=? AND book_id=?", (chapter_id, bid)) if chapter_id else None
    if not cur_ch:
        cur_ch = db.one("SELECT * FROM novel_chapters WHERE book_id=? ORDER BY num LIMIT 1", (bid,))

    mode_desc = (
        "当前为【纯小说模式】：专注小说文学创作本身（叙事、场景描写、人物心理、对白、伏笔与节奏），输出纯小说正文，不要写成剧本或分镜格式；"
        "产出的内容只服务于当前这本小说，用户可将回复一键写入章节并自动归档到该小说的专属项目库。"
    ) if (b.get("mode") or "novel") == "novel" else (
        "当前为【短剧模式】：小说与短剧改编并行，你既可以协助修改小说，也可以协助设计分集剧情、冲突钩子、人物关系与改编建议；写小说正文时保持纯小说体裁。"
    )
    sysp_parts = [
        f"你是一位专业的小说创作搭档与主编，正在协助用户创作小说《{b.get('title') or '未命名小说'}》。回答直接、有创作力，不要空泛寒暄。",
        mode_desc,
    ]
    if (b.get("style") or "").strip():
        sysp_parts.append("【文风要求】\n" + b["style"].strip())
    if (b.get("synopsis") or "").strip():
        sysp_parts.append("【作品简介】\n" + b["synopsis"].strip()[:2000])
    if (b.get("outline") or "").strip():
        sysp_parts.append("【故事大纲】\n" + b["outline"].strip()[:4000])
    if (b.get("characters") or "").strip():
        sysp_parts.append("【人物设定】\n" + b["characters"].strip()[:4000])
    # 上下文参考：最近几集标题与前 600 字
    prev_chs = db.query("SELECT num, title, content FROM novel_chapters WHERE book_id=? AND (?=0 OR num<?) ORDER BY num DESC LIMIT 4", (bid, cur_ch["num"] if cur_ch else 0, cur_ch["num"] if cur_ch else 0)) or []
    if prev_chs:
        prev_chs.reverse()
        briefs = [f"第{c['num']}集《{c.get('title') or ''}》：{(c.get('content') or '').strip()[:600]}" for c in prev_chs]
        sysp_parts.append("【前文节选参考】\n" + "\n\n".join(briefs))
    if cur_ch:
        sysp_parts.append(f"【当前打开章节】第{cur_ch['num']}集《{cur_ch.get('title') or ''}》（正文 {len(cur_ch.get('content') or '')} 字）\n{(cur_ch.get('content') or '').strip()[:14000]}")
    sysp_parts.append("【输出约定】当用户要求你写新一集或完整重写某集时，请第一行直接写「第N集 章节标题」，随后空一行写完整小说正文，方便用户一键存为新集或应用。不要输出 <!--options--> 等标记。")
    sys_text = "\n\n".join(sysp_parts)

    hist_rows = db.query("SELECT role, content FROM novel_messages WHERE book_id=? ORDER BY created_at DESC, rowid DESC LIMIT 12", (bid,)) or []
    hist_rows.reverse()
    msgs = [{"role": "system", "content": sys_text}] + [{"role": r["role"], "content": r["content"]} for r in hist_rows]
    _sys_plain = sys_text
    _msgs_plain = [{"role": "system", "content": _sys_plain}] + [{"role": r["role"], "content": r["content"]} for r in hist_rows]

    from ..common import sse

    async def gen():
        yield sse("start", {})
        if not provider or not model:
            msg = "还没有设置「AGENT 模式通用接口」（仅支持公网 API 模型）。请到顶部「服务与接口 → AGENT 通用接口」选择可用的公网 API 服务商和模型后再对话。"
            yield sse("error", {"message": msg})
            yield sse("done", {})
            return
        full = ""
        try:
            async for chunk in llm.chat_stream(provider, model, msgs, temperature=0.7):
                full += chunk or ""
                yield sse("delta", {"text": chunk or ""})
        except Exception as e:
            if full:
                db.execute("INSERT INTO novel_messages(id,book_id,role,content,created_at) VALUES(?,?,?,?,?)",
                           (db.uid(), bid, "assistant", full, int(db.now())))
            yield sse("error", {"message": f"模型调用失败：{str(e)[:300]}"})
            yield sse("done", {})
            return
        if full.strip():
            db.execute("INSERT INTO novel_messages(id,book_id,role,content,created_at) VALUES(?,?,?,?,?)",
                       (db.uid(), bid, "assistant", full.strip(), int(db.now())))
        yield sse("done", {})

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
