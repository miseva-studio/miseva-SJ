"""故事档案 ↔ 项目库「剧本档案/故事档案.md」双向关联。

- 故事档案生成/修改/续卷交接/体检后，自动同步到该项目专属项目库的「剧本档案」文件夹下「故事档案.md」。
- Markdown 固定 10 个顶层分类（与短剧工作室「故事档案」页签一致），左侧点分类、右侧看对应内容。
- 项目库中编辑「故事档案.md」保存后，按分类解析回写工作室 bible_<pid> 与 handoff_<pid>（仅更新文档中存在的分类节，缺失分类保留原数据，绝不误清空）。
"""
import json
import re

from . import db


SECTIONS = ["人物", "关系", "世界规则", "地点·道具", "伏笔", "所知", "事件", "连续性体检", "变更影响", "续卷交接"]
STRUCT_SECTIONS = ["人物", "关系", "世界规则", "地点·道具", "伏笔", "所知", "事件"]
_SEC_RE = re.compile(r"^##[ \t]+(" + "|".join(re.escape(s) for s in SECTIONS) + r")[ \t]*$", re.M)


def _cell(v, n=400):
    s = str(v if v is not None else "").replace("\r", " ").replace("\n", " ").strip()
    s = s.replace("｜", "/").replace("|", "/")
    return s[:n]


def _num(v):
    try:
        return max(0, min(999, int(float(v))))
    except Exception:
        return 0


def _bullet_lines(text):
    out = []
    for ln in str(text or "").replace("\r", "").split("\n"):
        t = ln.strip()
        if t.startswith("- "):
            body = t[2:].strip()
            if body and not body.startswith("（尚未") and not body.startswith("暂无续卷交接内容"):
                out.append(body)
    return out


def _parse_sections(content):
    content = str(content or "").replace("\r\n", "\n").replace("\r", "\n")
    ms = list(_SEC_RE.finditer(content))
    out = {}
    for i, m in enumerate(ms):
        name = m.group(1)
        end = ms[i + 1].start() if i + 1 < len(ms) else len(content)
        out[name] = content[m.end():end].strip("\n")
    return out


def render_bible_md(pid):
    from .routers import bible as bmod

    b = bmod._load(pid)
    secs = {}
    people_lines = []
    for p in b.get("people") or []:
        people_lines.append("- " + "｜".join([
            _cell(p.get("name"), 30), _cell(p.get("role"), 20), _cell(p.get("aliases"), 120),
            _cell(p.get("identity"), 200), _cell(p.get("state"), 160), _cell(p.get("note"), 400),
        ]))
    secs["人物"] = "\n".join(people_lines) or "- （暂无人物，可在右侧「编辑本分类」按 格式添加：每行一条，按顺序填写 姓名、定位、别名、身份、状态、备注，中间用全角竖线分隔）"

    rel_lines = []
    for r in b.get("relations") or []:
        rel_lines.append("- " + "｜".join([f"{_cell(r.get('a'), 30)} → {_cell(r.get('b'), 30)}", _cell(r.get("type"), 30), _cell(r.get("note"), 200)]))
    secs["关系"] = "\n".join(rel_lines) or "- （暂无关系，格式：每行一条，依次填写 甲方、关系类型、说明）"

    rule_lines = ["- " + _cell(r.get("text"), 300) for r in (b.get("worldRules") or []) if str(r.get("text") or "").strip()]
    secs["世界规则"] = "\n".join(rule_lines) or "- （暂无世界规则）"

    loc_lines = ["- " + "｜".join([_cell(x.get("name"), 40), _cell(x.get("note"), 200)]) for x in (b.get("locations") or [])]
    prop_lines = ["- " + "｜".join([_cell(x.get("name"), 40), _cell(x.get("note"), 200)]) for x in (b.get("props") or [])]
    secs["地点·道具"] = (
        "### 地点\n" + ("\n".join(loc_lines) or "- （暂无地点）")
        + "\n\n### 道具\n" + ("\n".join(prop_lines) or "- （暂无道具）")
    )

    th_lines = ["- " + "｜".join([
        _cell(t.get("title"), 80), ("已回收" if t.get("state") == "closed" else "未回收"),
        str(_num(t.get("episode"))), _cell(t.get("note"), 300),
    ]) for t in (b.get("threads") or [])]
    secs["伏笔"] = "\n".join(th_lines) or "- （暂无伏笔）"

    kn_lines = ["- " + "｜".join([
        _cell(k.get("who"), 30), ("观众" if k.get("kind") == "audience" else "人物"),
        _cell(k.get("topic"), 120), str(_num(k.get("episode"))),
    ]) for k in (b.get("knows") or [])]
    secs["所知"] = "\n".join(kn_lines) or "- （暂无知情记录）"

    ev_lines = ["- " + "｜".join([
        str(_num(e.get("episode"))), ("关键" if e.get("major") else "普通"), _cell(e.get("text"), 300),
    ]) for e in (b.get("events") or [])]
    secs["事件"] = "\n".join(ev_lines) or "- （暂无关键事件）"

    try:
        chk = bmod._check_bible(pid, b, 3)
    except Exception:
        chk = {"issues": [], "stats": {"total": 0, "error": 0, "warn": 0, "info": 0}}
    st = chk.get("stats") or {}
    lv_name = {"error": "错误", "warn": "提醒", "info": "提示"}
    clines = [f"（体检统计：共 {st.get('total', 0)} 条 · 错误 {st.get('error', 0)} · 提醒 {st.get('warn', 0)} · 提示 {st.get('info', 0)}；本分类由系统按档案与剧本自动汇总，保存档案时自动刷新）"]
    for it in (chk.get("issues") or [])[:60]:
        ep = it.get("episode") or 0
        pre = f"第{ep}集：" if ep else ""
        hint = f"（建议：{_cell(it.get('hint'), 120)}）" if it.get("hint") else ""
        clines.append(f"- [{lv_name.get(it.get('level'), '提示')}] {pre}{_cell(it.get('message'), 200)}{hint}")
    if not (chk.get("issues")):
        clines.append("- 未发现连续性风险，故事档案与现有剧本一致。")
    secs["连续性体检"] = "\n".join(clines)

    try:
        imp = db.get_setting(bmod.IMPACT_KEY + pid, None)
    except Exception:
        imp = None
    ilines = []
    if isinstance(imp, dict) and (imp.get("affected") or imp.get("affected_count")):
        aff = imp.get("affected") or []
        ilines.append(f"（变更影响统计：受影响镜头 {imp.get('affected_count', len(aff))} 个，其中已有提示词 {imp.get('with_prompt', 0)} 个、已锁稿 {imp.get('locked', 0)} 个；本分类为自动汇总）")
        for x in aff[:60]:
            ilines.append(f"- 第{x.get('episode') or '?'}集 · 镜头#{x.get('idx', 0)} {(_cell(x.get('title'), 40) or '')}：{'、'.join(x.get('reasons') or [])}")
    else:
        ilines.append("- 暂无待处理的变更影响（故事档案内容有改动时自动计算受影响的镜头与提示词）。")
    secs["变更影响"] = "\n".join(ilines)

    handoff = db.get_setting("handoff_" + pid, None)
    htxt = (handoff.get("text") if isinstance(handoff, dict) else "") or ""
    secs["续卷交接"] = htxt.strip() or "（尚未生成续卷交接内容。可在此分类点「编辑本分类」直接编写，或在工作室「故事档案 → 续卷交接」点击生成。）"

    head = [
        "# 故事档案",
        f"<!-- miseva-bible-linked pid={pid} -->",
        "",
        "> 本文件与短剧工作室「故事档案」双向关联：工作室生成或修改故事档案会自动同步到此文件；在此文件按分类编辑保存后，也会自动回写到工作室的故事档案。",
        "",
    ]
    parts = list(head)
    for s in SECTIONS:
        parts.append(f"## {s}\n\n{secs[s].strip()}\n")
    return "\n".join(parts).strip() + "\n"


def _strip_ids(b):
    out = {k: [] for k in ("people", "relations", "worldRules", "locations", "props", "threads", "knows", "events")}
    for k in out:
        for x in b.get(k) or []:
            y = {kk: vv for kk, vv in x.items() if kk != "id"}
            out[k].append(y)
    return json.dumps(out, ensure_ascii=False, sort_keys=True)


def parse_bible_md(pid, content):
    from .routers import bible as bmod

    smap = _parse_sections(content)
    old = bmod._load(pid)
    nb = {k: list(old.get(k) or []) for k in ("people", "relations", "worldRules", "locations", "props", "threads", "knows", "events")}

    def old_id(key, match_fn):
        for x in old.get(key) or []:
            if match_fn(x):
                return x.get("id")
        return ""

    touched = False
    if "人物" in smap:
        touched = True
        arr = []
        for body in _bullet_lines(smap["人物"]):
            ps = [p.strip() for p in body.split("｜")]
            ps += [""] * (6 - len(ps))
            name = ps[0][:30]
            if not name or name.startswith("（"):
                continue
            arr.append({"id": old_id("people", lambda x: x.get("name") == name) or db.uid(),
                        "name": name, "role": ps[1][:20], "aliases": ps[2][:120],
                        "identity": ps[3][:200], "state": ps[4][:160], "note": ps[5][:400]})
        nb["people"] = arr

    if "关系" in smap:
        touched = True
        arr = []
        for body in _bullet_lines(smap["关系"]):
            ps = [p.strip() for p in body.split("｜")]
            if len(ps) < 2 or ps[0].startswith("（"):
                continue
            ab = re.split(r"\s*(?:→|->|↔)\s*", ps[0], maxsplit=1)
            a = ab[0].strip()[:30]
            b_ = (ab[1].strip() if len(ab) > 1 else "")[:30]
            if not a:
                continue
            tp = ps[1][:30]
            nt = (ps[2] if len(ps) > 2 else "")[:200]
            arr.append({"id": old_id("relations", lambda x: x.get("a") == a and x.get("b") == b_) or db.uid(),
                        "a": a, "b": b_, "type": tp, "note": nt})
        nb["relations"] = arr

    if "世界规则" in smap:
        touched = True
        arr = []
        for body in _bullet_lines(smap["世界规则"]):
            tx = body[:300]
            if not tx or tx.startswith("（"):
                continue
            arr.append({"id": old_id("worldRules", lambda x: x.get("text") == tx) or db.uid(), "text": tx, "pinned": True})
        nb["worldRules"] = arr

    if "地点·道具" in smap:
        touched = True
        locs, props = [], []
        cur = "locations"
        for raw_ln in smap["地点·道具"].split("\n"):
            t = raw_ln.strip()
            if re.match(r"^###\s*道具", t):
                cur = "props"
                continue
            if re.match(r"^###\s*地点", t):
                cur = "locations"
                continue
            if not t.startswith("- "):
                continue
            body = t[2:].strip()
            if not body or body.startswith("（"):
                continue
            ps = [p.strip() for p in body.split("｜")]
            nm = ps[0][:40]
            nt = (ps[1] if len(ps) > 1 else "")[:200]
            if not nm:
                continue
            if cur == "props":
                props.append({"id": old_id("props", lambda x: x.get("name") == nm) or db.uid(), "name": nm, "note": nt})
            else:
                locs.append({"id": old_id("locations", lambda x: x.get("name") == nm) or db.uid(), "name": nm, "note": nt})
        nb["locations"] = locs
        nb["props"] = props

    if "伏笔" in smap:
        touched = True
        arr = []
        for body in _bullet_lines(smap["伏笔"]):
            ps = [p.strip() for p in body.split("｜")]
            if not ps[0] or ps[0].startswith("（"):
                continue
            arr.append({"id": old_id("threads", lambda x: x.get("title") == ps[0][:80]) or db.uid(),
                        "title": ps[0][:80],
                        "state": "closed" if (len(ps) > 1 and ps[1] in ("已回收", "closed")) else "open",
                        "episode": _num(ps[2]) if len(ps) > 2 else 0,
                        "note": (ps[3] if len(ps) > 3 else "")[:300]})
        nb["threads"] = arr

    if "所知" in smap:
        touched = True
        arr = []
        for body in _bullet_lines(smap["所知"]):
            ps = [p.strip() for p in body.split("｜")]
            if len(ps) < 3 or ps[2].startswith("（"):
                continue
            who = ps[0][:30] or "未标明"
            kind = "audience" if ps[1] == "观众" else "character"
            topic = ps[2][:120]
            if not topic:
                continue
            arr.append({"id": old_id("knows", lambda x: x.get("topic") == topic and x.get("who") == who) or db.uid(),
                        "who": who, "kind": kind, "topic": topic,
                        "episode": _num(ps[3]) if len(ps) > 3 else 0})
        nb["knows"] = arr

    if "事件" in smap:
        touched = True
        arr = []
        for body in _bullet_lines(smap["事件"]):
            ps = [p.strip() for p in body.split("｜")]
            if len(ps) < 3 or ps[2].startswith("（"):
                continue
            tx = ps[2][:300]
            if not tx:
                continue
            arr.append({"id": old_id("events", lambda x: x.get("text") == tx) or db.uid(),
                        "episode": _num(ps[0]), "text": tx, "major": ps[1] == "关键"})
        nb["events"] = arr

    htext = None
    if "续卷交接" in smap:
        raw_h = smap["续卷交接"].strip()
        if raw_h and not raw_h.startswith("（尚未生成续卷交接内容"):
            htext = raw_h

    if not touched:
        return None, htext
    return bmod._clean_bible(nb), htext


def _write_bible_doc_content(doc, content):
    from . import kb_sync

    if (doc.get("content") or "") == content:
        return
    kb_sync.save_version(doc, "bible-sync")
    t = int(db.now())
    name = doc.get("name") or "故事档案.md"
    db.execute(
        "UPDATE kb_docs SET content=?, size=?, chunks=?, status='就绪', updated_at=? WHERE id=?",
        (content, len(content.encode("utf-8")), kb_sync._chunks(content), t, doc["id"]),
    )


def sync_bible_to_kb(pid):
    from . import kb_sync

    pid = str(pid or "").strip()
    if not pid:
        return None
    if not db.one("SELECT id FROM projects WHERE id=?", (pid,)):
        return None
    kid = kb_sync.ensure_project_kb(pid)
    if not kid:
        return None
    md = render_bible_md(pid)
    ex = db.one("SELECT * FROM kb_docs WHERE kb_id=? AND kind='bible' ORDER BY updated_at DESC LIMIT 1", (kid,))
    if ex:
        # 已有文档：只更新内容，保留用户自己移动过的文件夹与改过的文件名，绝不重复建文档
        _write_bible_doc_content(ex, md)
        return ex["id"]
    fid = kb_sync._folder(kid, "剧本档案")
    did, _ = kb_sync._upsert_doc(kid, fid, "故事档案.md", md, project_id=pid, script_id="", kind="bible", source="bible-sync")
    return did


def sync_bible_doc_to_project(doc):
    from .routers import bible as bmod

    if not doc or (doc.get("kind") or "") != "bible":
        return False
    pid = (doc.get("project_id") or "").strip()
    if not pid:
        kb = db.one("SELECT project_id FROM kb_bases WHERE id=?", (doc.get("kb_id") or "",)) or {}
        pid = (kb.get("project_id") or "").strip()
    if not pid or not db.one("SELECT id FROM projects WHERE id=?", (pid,)):
        return False

    nb, htext = parse_bible_md(pid, doc.get("content") or "")
    if nb is not None and _strip_ids(nb) != _strip_ids(bmod._load(pid)):
        old = bmod._load(pid)
        saved = bmod._save(pid, nb)  # _save 内部已含同步回项目库
        try:
            bmod._record_change(pid, old, saved, by="kb-bible", note="项目库「故事档案.md」编辑同步")
        except Exception:
            pass

    if htext is not None:
        h_old = db.get_setting("handoff_" + pid, None)
        if not isinstance(h_old, dict):
            db.set_setting("handoff_" + pid, {"text": htext, "edited": True, "engine": "kb", "at": int(db.now())})
        elif (h_old.get("text") or "") != htext:
            h_old["text"] = htext
            h_old["edited"] = True
            db.set_setting("handoff_" + pid, h_old)

    # 最后按标准结构刷新一次项目库文档（体检/变更影响同步重算；幂等，不产生递归）
    sync_bible_to_kb(pid)
    return True
