"""创作方案（plan_<pid>）：项目默认 + 本集覆盖 + 版本历史（只读写 settings，不改表结构）。

向后兼容：原有的扁平字段全部保留；新增字段 visualBrief / promptBrief / episodeGuide / output。
内部字段（不出现在「方案正文」里）：version / versions / epOverrides / skillSettings / epSkillSettings。
"""
import copy

from . import db

MAX_VERSIONS = 12

FLAT_KEYS = (
    "mode", "source", "text", "idea", "promptText", "projectName",
    "workType", "aspect", "language", "region", "videoModel", "promptModel",
    "format", "aesthetic", "styleNote", "action", "seam", "promptStyle", "promptNote",
    "visualBrief", "promptBrief", "episodeGuide", "recipe",
)
STR_LIMITS = {
    "mode": 24, "source": 24, "workType": 32, "aspect": 16, "language": 24, "region": 60,
    "videoModel": 80, "promptModel": 80, "format": 24, "aesthetic": 120, "action": 24,
    "seam": 24, "promptStyle": 24,
    "styleNote": 2000, "promptNote": 2000, "visualBrief": 3000, "promptBrief": 2000, "episodeGuide": 4000,
    "promptText": 2000000, "text": 2000000, "idea": 20000, "projectName": 120,
}
INTERNAL_KEYS = ("version", "versions", "epOverrides", "skillSettings", "epSkillSettings")
# 本集可覆盖的字段（来自项目默认，按集覆盖）
EP_KEYS = (
    "workType", "aspect", "aspects", "language", "region", "videoModel", "promptModel",
    "format", "aesthetic", "styleNote", "visualBrief", "promptBrief", "episodeGuide",
    "action", "seam", "promptStyle", "promptNote", "output", "expertMap", "recipe",
)
# 会进入版本快照的字段（结构化方案）
VERSIONED_KEYS = EP_KEYS + ("seasonCount", "episodesPerSeason", "epWordMin", "epWordMax", "novelWordMin", "novelWordMax")

OUTPUT_KEYS = ("workflowId", "resolution", "duration", "steps", "seedMode", "seed", "note")

_RECIPE_DIMS = ("camera", "acting", "relation", "lighting", "composition")
_RECIPE_MODES = ("auto", "fixed", "off")
_RECIPE_LEVELS = ("restrained", "medium", "expressive")


def _clean_recipe(v):
    """写法配方五维：routing(auto/off) + dims{camera,acting,relation,lighting,composition: {mode,id,level?}}。"""
    if not isinstance(v, dict):
        return {}
    out = {"routing": "off" if str(v.get("routing") or "") == "off" else "auto", "dims": {}}
    dims = v.get("dims") if isinstance(v.get("dims"), dict) else {}
    for d in _RECIPE_DIMS:
        x = dims.get(d) if isinstance(dims.get(d), dict) else {}
        mode = str(x.get("mode") or "auto")
        if mode not in _RECIPE_MODES:
            mode = "auto"
        item = {"mode": mode}
        rid = str(x.get("id") or "").strip()
        if rid:
            item["id"] = rid[:64]
        if d == "acting":
            lv = str(x.get("level") or "").strip()
            if lv in _RECIPE_LEVELS:
                item["level"] = lv
        out["dims"][d] = item
    _all_auto = all((not item.get("id")) and item.get("mode") == "auto" for item in out["dims"].values())
    if out["routing"] == "auto" and _all_auto:
        return {}
    return out


def _clean_output(v):
    if not isinstance(v, dict):
        return {}
    out = {}
    for k in OUTPUT_KEYS:
        if k in v and v[k] is not None:
            out[k] = str(v[k])[:120]
    return out


def clean(body, keys=None):
    """校验并裁剪创作方案字段；未知键与内部键一律丢弃。"""
    out = {}
    for k, v in (body or {}).items():
        if keys is not None and k not in keys:
            continue
        if k in INTERNAL_KEYS:
            continue
        if k in ("epWordMin", "epWordMax", "novelWordMin", "novelWordMax"):
            if v is None or v == "":
                out[k] = 0
                continue
            try:
                n = int(float(v))
            except Exception:
                continue
            out[k] = max(0, min(100000, n))
            continue
        if k in ("seasonCount", "episodesPerSeason"):
            if v is None or v == "":
                continue
            try:
                n = int(float(v))
            except Exception:
                continue
            out[k] = max(1, min(50 if k == "seasonCount" else 500, n))
            continue
        if k in STR_LIMITS:
            if v is None:
                out[k] = ""
            elif isinstance(v, str):
                out[k] = v[:STR_LIMITS[k]]
            elif isinstance(v, (int, float, bool)):
                out[k] = str(v)[:STR_LIMITS[k]]
            continue
        if k == "aspects" and isinstance(v, list):
            out[k] = [str(x)[:16] for x in v][:12]
            continue
        if k == "expertMap" and isinstance(v, dict):
            out[k] = {str(kk)[:24]: str(vv)[:64] for kk, vv in v.items() if isinstance(kk, str) and isinstance(vv, (str, int))}
            continue
        if k == "output":
            out[k] = _clean_output(v)
            continue
        if k == "recipe":
            out[k] = _clean_recipe(v)
            continue
    return out


def load(pid):
    v = db.get_setting("plan_" + str(pid or ""), {}) or {}
    return v if isinstance(v, dict) else {}


def _base(raw):
    return {k: v for k, v in raw.items() if k not in INTERNAL_KEYS}


def _ep_map(raw):
    m = raw.get("epOverrides")
    return m if isinstance(m, dict) else {}


def effective(pid, script_id=""):
    """项目默认 + 指定集覆盖后的有效方案（供生成接口 / 预览 / 页面使用）。"""
    raw = load(pid)
    out = _base(raw)
    if script_id:
        ep = _ep_map(raw).get(str(script_id))
        if isinstance(ep, dict):
            out.update(ep)
    return out


def snapshot(raw):
    return {k: copy.deepcopy(raw.get(k)) for k in VERSIONED_KEYS if k in raw}


def save(pid, body, scope="project", script_id="", note="", force_version=False, make_version=True):
    raw = load(pid)
    pid = str(pid or "")
    if scope == "episode" and script_id:
        cleaned = clean(body, EP_KEYS)
        eps = dict(_ep_map(raw))
        cur = eps.get(script_id) if isinstance(eps.get(script_id), dict) else {}
        new = dict(cur)
        for k, v in cleaned.items():
            if k == "aesthetic":
                new[k] = v
                continue
            # 空值 = 取消本集覆盖，回到项目默认
            if v is None or v == "" or v == [] or v == {}:
                new.pop(k, None)
            else:
                new[k] = v
        changed = sorted(set(list(new.keys()) + list(cur.keys())))
        changed = [k for k in changed if str(new.get(k)) != str(cur.get(k))]
        if new:
            eps[script_id] = new
        else:
            eps.pop(script_id, None)
        raw["epOverrides"] = eps
        db.set_setting("plan_" + pid, raw)
        return {"ok": True, "scope": "episode", "script_id": script_id, "changed": changed,
                "plan": effective(pid, script_id), "base": _base(raw), "epOverride": new}
    cleaned = clean(body)
    diff = [k for k in cleaned if str(raw.get(k)) != str(cleaned.get(k))]
    structural = [k for k in diff if k in VERSIONED_KEYS]
    raw.update(cleaned)
    version = int(raw.get("version") or 0)
    if (structural and make_version) or force_version:
        version += 1
        vers = raw.get("versions") if isinstance(raw.get("versions"), list) else []
        vers.insert(0, {"version": version, "at": db.now(), "note": str(note or "")[:80],
                        "changed": structural, "state": snapshot(raw)})
        raw["versions"] = vers[:MAX_VERSIONS]
        raw["version"] = version
    db.set_setting("plan_" + pid, raw)
    return {"ok": True, "scope": "project", "changed": diff, "version": version, "plan": raw}


def clear_episode(pid, script_id):
    raw = load(pid)
    eps = dict(_ep_map(raw))
    had = eps.pop(str(script_id), None)
    raw["epOverrides"] = eps
    db.set_setting("plan_" + str(pid or ""), raw)
    return {"ok": True, "cleared": bool(had), "plan": effective(pid, script_id), "base": _base(raw)}


def versions(pid):
    raw = load(pid)
    out = []
    for v in (raw.get("versions") or []):
        if not isinstance(v, dict):
            continue
        out.append({"version": v.get("version"), "at": v.get("at"), "note": v.get("note") or "",
                    "changed": v.get("changed") or []})
    return {"current": int(raw.get("version") or 0), "versions": out, "max": MAX_VERSIONS}


def restore(pid, version):
    raw = load(pid)
    rec = None
    for v in (raw.get("versions") or []):
        if isinstance(v, dict) and str(v.get("version")) == str(version):
            rec = v
            break
    if not rec:
        return {"ok": False, "error": "版本不存在"}
    state = rec.get("state") if isinstance(rec.get("state"), dict) else {}
    for k in VERSIONED_KEYS:
        raw.pop(k, None)
    raw.update(copy.deepcopy(state))
    version_now = int(raw.get("version") or 0) + 1
    vers = raw.get("versions") if isinstance(raw.get("versions"), list) else []
    vers.insert(0, {"version": version_now, "at": db.now(), "note": "恢复自第 %s 版" % version,
                    "changed": list(VERSIONED_KEYS), "state": snapshot(raw)})
    raw["versions"] = vers[:MAX_VERSIONS]
    raw["version"] = version_now
    db.set_setting("plan_" + str(pid or ""), raw)
    return {"ok": True, "version": version_now, "plan": raw}


def word_limit(plan):
    """剧本单集字数区间硬约束（0 表示该端不限）：供 AGENT 续写、剧本医生、小说改编剧本共用。"""
    def _i(v):
        try:
            return max(0, min(100000, int(float(v or 0))))
        except Exception:
            return 0
    plan = plan or {}
    lo = _i(plan.get("epWordMin"))
    hi = _i(plan.get("epWordMax"))
    if lo and hi and lo > hi:
        lo, hi = hi, lo
    if lo and hi:
        s = (
            f"【每集剧本字数硬约束】本集剧本正文总字数必须严格控制在 {lo}～{hi} 字之间"
            f"（统计含场次画面动作描写与人物台词，不含首行集数标题行；严禁少于 {lo} 字、严禁超过 {hi} 字；"
            f"输出前自行核对字数，不足则补充有效冲突细节与张力台词，超出则精炼压缩，不得以省略号或空话凑数）。"
        )
    elif lo:
        s = f"【每集剧本字数硬约束】本集剧本正文不得少于 {lo} 字（含场次动作与台词，严禁低于 {lo} 字，输出前自行核对补足）。"
    elif hi:
        s = f"【每集剧本字数硬约束】本集剧本正文不得超过 {hi} 字（含场次动作与台词，严禁超过 {hi} 字，输出前自行精简核对）。"
    else:
        s = ""
    return {"min": lo, "max": hi, "text": s}


def novel_word_limit(plan):
    """小说单章字数区间硬约束（0 表示该端不限）：供剧本扩写小说、双向续写小说共用。"""
    def _i(v):
        try:
            return max(0, min(100000, int(float(v or 0))))
        except Exception:
            return 0
    plan = plan or {}
    lo = _i(plan.get("novelWordMin"))
    hi = _i(plan.get("novelWordMax"))
    if lo and hi and lo > hi:
        lo, hi = hi, lo
    if lo and hi:
        s = (
            f"【每章小说字数硬约束】本章小说正文总字数必须严格控制在 {lo}～{hi} 字之间"
            f"（不含标题行；严禁少于 {lo} 字、严禁超过 {hi} 字；输出前自行核对字数，不足则补充场景氛围、心理活动与动作细节，超出则精炼压缩，不得以空话凑数）。"
        )
    elif lo:
        s = f"【每章小说字数硬约束】本章小说正文不得少于 {lo} 字（严禁低于 {lo} 字，输出前自行核对补足）。"
    elif hi:
        s = f"【每章小说字数硬约束】本章小说正文不得超过 {hi} 字（严禁超过 {hi} 字，输出前自行精炼核对）。"
    else:
        s = ""
    return {"min": lo, "max": hi, "text": s}


def scale_info(pid):
    """全剧季数×每季集数规模规格：供创作方案、剧本医生与觅映助手规划下一集/下一季大纲使用。"""
    pid = str(pid or "")
    raw = load(pid) if pid else {}
    try:
        sc = max(1, min(50, int(float(raw.get("seasonCount") or 1))))
    except Exception:
        sc = 1
    try:
        eps = max(1, min(500, int(float(raw.get("episodesPerSeason") or 40))))
    except Exception:
        eps = 40
    total = sc * eps
    existing = 0
    if pid:
        try:
            existing = int((db.one("SELECT COUNT(*) AS n FROM scripts WHERE project_id=?", (pid,)) or {}).get("n") or 0)
        except Exception:
            existing = 0
    next_no = existing + 1
    next_season = (next_no - 1) // eps + 1
    next_in_season = (next_no - 1) % eps + 1
    ranges = []
    for s in range(1, sc + 1):
        a = (s - 1) * eps + 1
        b = s * eps
        ranges.append({"season": s, "start": a, "end": b, "label": f"第{s}季：全剧第{a}~{b}集"})
    boundary = (existing > 0 and existing % eps == 0)
    text = (
        f"【全剧季集规模规格】创作方案基础规格设定为：{sc} 季 × 每季 {eps} 集，全剧共规划 {total} 集"
        f"（各季区间：{'；'.join(r['label'] for r in ranges[:12])}{'…' if len(ranges) > 12 else ''}）。"
        f"当前项目已有剧本 {existing} 集，下一集为全剧第 {next_no} 集，属于第 {next_season} 季第 {next_in_season} 集"
        + ("（注意：上集恰好是本季末集，规划下一集时应开启新一季第 1 集，需承接上季末悬念并抛出本季开篇钩子）。" if boundary else "。")
        + " 当用户要求规划「下一集大纲」「下一季大纲」「分集大纲」时，必须严格按上述每季集数划分季与集：每满每季集数即进入下一季第 1 集，标题与集号清晰标注「第X季第Y集（全剧第Z集）」，不得混淆季集边界或擅自改变季数集数；若用户明确要求调整季集规格，先提示可到「创作方案 → 基础规格 → 季数与集数」修改。"
    )
    wl = word_limit(raw)
    nwl = novel_word_limit(raw)
    extra_text = (("\n" + wl["text"]) if wl["text"] else "") + (("\n" + nwl["text"]) if nwl["text"] else "")
    return {
        "seasonCount": sc, "episodesPerSeason": eps, "totalPlanned": total,
        "existingEpisodes": existing, "nextNo": next_no, "nextSeason": next_season,
        "nextInSeason": next_in_season, "seasonEndBoundary": boundary,
        "seasonRanges": ranges, "text": text + extra_text,
        "epWordMin": wl["min"], "epWordMax": wl["max"], "wordLimitText": wl["text"],
        "novelWordMin": nwl["min"], "novelWordMax": nwl["max"], "novelWordLimitText": nwl["text"],
    }
