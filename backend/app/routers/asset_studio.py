"""短剧工作室 · 制作素材：按集提取资产清单（LLM 素材清单分析）/ 优化资产卡提示词 / 按资产出图。"""
import asyncio
import json
import os
import re
import time

from fastapi import APIRouter, HTTPException, Request

from .. import assets_lib, comfy, config as cfg, db, kb_sync, llm, skill_engine
from ..aspect_util import norm_aspect, plan_aspect_of, dims_for_aspect
from ..common import _llm_done, _llm_fail, _llm_task, create_task, update_task
from ..rules import _rules
from ..preset_engine import asset_preset_hint, asset_detail_guide_block, compose_prompt_context, negative_prompts
from .. import prop_image_lib, preset_engine
from . import images as images_router

router = APIRouter()

ASSET_DIR = cfg.ASSET_DIR

TYPE_MAP = [
    (("人物", "角色", "人物素材", "人物卡"), "CHR"),
    (("场景", "环境", "地点"), "SCN"),
    (("道具", "物品", "物件"), "PRP"),
    (("视觉特效", "特效", "vfx", "氛围特效"), "VFX"),
    (("音色", "音色素材", "声音", "配音", "音频"), "AUD"),
]
KIND_LABEL = {"CHR": "人物", "SCN": "场景", "PRP": "道具", "VFX": "视觉特效", "AUD": "音色素材"}
DEFAULT_ASPECT = {"CHR": "3:4", "SCN": "16:9", "PRP": "1:1", "VFX": "16:9", "AUD": "1:1"}
ASPECT_SIZE = {"16:9": (1344, 768), "9:16": (768, 1344), "3:4": (960, 1280), "4:3": (1152, 864), "1:1": (1024, 1024), "21:9": (1536, 656)}

_GEN_SEM = asyncio.Semaphore(2)


def _pick_llm(keys):
    """按用途顺序取分析用的大模型（素材清单分析 → 写作 → 分镜 → AGENT → 默认）。"""
    pp = db.get_setting("purposes", {}) or {}
    for key in keys:
        sel = pp.get(key) or {}
        if sel.get("provider_id"):
            try:
                p, m = llm.resolve_llm(sel.get("provider_id"), sel.get("model"))
                if p and m:
                    return p, m
            except Exception:
                pass
    try:
        p, m = llm.resolve_llm()
        if p and m:
            return p, m
    except Exception:
        pass
    return None, None


def _parse_json(text):
    t = (text or "").strip()
    if not t:
        return None
    m = re.search(r"```(?:json)?\s*([\s\S]*?)```", t)
    if m:
        t = m.group(1).strip()
    try:
        return json.loads(t)
    except Exception:
        pass
    for a, b in (("{", "}"), ("[", "]")):
        i, j = t.find(a), t.rfind(b)
        if i >= 0 and j > i:
            try:
                return json.loads(t[i:j + 1])
            except Exception:
                pass
    return None


def _salvage_items(text):
    """输出被截断（推理模型耗尽 max_tokens）时，从残缺 JSON 中捞出已完整的对象条目。"""
    t = text or ""
    dec = json.JSONDecoder()
    out = []
    i = 0
    while True:
        j = t.find("{", i)
        if j < 0:
            break
        try:
            obj, end = dec.raw_decode(t, j)
        except Exception:
            i = j + 1
            continue
        if isinstance(obj, dict) and not any(isinstance(obj.get(k), list) for k in ("assets", "items", "list", "data")):
            out.append(obj)
        i = end
    return out

def _norm_kind(raw, name=""):
    r = str(raw or "").strip().lower()
    for keys, code in TYPE_MAP:
        for k in keys:
            if k.lower() in r:
                return code
    nm = str(name or "")
    if any(k in nm for k in ("音色", "配音", "声音")):
        return "AUD"
    if nm.endswith(("声", "音")):
        return "AUD"
    return "PRP"


def _clean_name(s):
    s = " ".join(str(s or "").split())
    return s[:40]


def _enrich_all(pid):
    rows = db.query("SELECT * FROM assets WHERE project_id=? ORDER BY created_at DESC", (pid,)) or []
    for r in rows:
        assets_lib.enrich_asset(r)
    return rows


def _save_meta(aid, meta):
    db.execute("UPDATE assets SET meta=? WHERE id=?", (json.dumps(meta or {}, ensure_ascii=False), aid))


# ---------------- 按集提取资产清单 ----------------
@router.post("/api/projects/{pid}/assets/extract")
async def extract_assets(pid: str, req: Request):
    b = await req.json()
    script_id = (b.get("script_id") or "").strip()
    script = db.one("SELECT * FROM scripts WHERE id=? AND project_id=?", (script_id, pid)) if script_id else None
    if not script:
        raise HTTPException(400, "请先选择当前集（剧本）")
    shots = db.query("SELECT * FROM shots WHERE script_id=? ORDER BY idx, rowid", (script_id,)) or []
    content = (script.get("content") or "").strip()
    if not content and not shots:
        raise HTTPException(400, "当前集还没有剧本正文或分镜，无法提取资产清单")
    provider, model = llm.resolve_purpose_llm("asset_list")
    if not provider or not model:
        raise HTTPException(400, "还没有配置「素材清单分析」接口：请到「接口配置 → 写作与分镜 → 按用途单独指定 → 素材清单分析」选择模型并保存")
    _tid_ex = _llm_task(pid, "asset_extract", "提取资产清单（当前集）：" + (script.get("title") or "").strip()[:30], {"script_id": script_id})

    shot_txt = ""
    if shots:
        parts = []
        for s in shots[:120]:
            parts.append(
                f"{s.get('idx')}. [{s.get('shot_size') or ''}] {s.get('title') or ''} {s.get('scene') or ''} "
                f"画面：{(s.get('description') or '')[:120]} 台词：{(s.get('dialogue') or '')[:60]}"
            )
        shot_txt = "\n".join(parts)

    sys_prompt = (
        "你是影视制片与美术统筹。请阅读本集剧本与分镜，提取本集需要制作的全部素材清单（人物、场景、道具、视觉特效、音色素材）。"
        "只输出 JSON，不要任何解释。JSON 格式：\n"
        '{"assets":[{"type":"人物|场景|道具|视觉特效|音色素材","name":"简洁名称","desc":"一句话说明（外貌/用途/材质/风格）",'
        '"prompt":"用于 AI 生图的精修中文提示词（必须 220-320 字，严禁只写一两句简短概括！按顺序写全七层细节：1主体核心结构精确特征 2材质纹理与工艺细节(微观肌理/光泽/磨损/工艺文字) 3光影塑造(主光方向/明暗过渡/高光与接触阴影) 4色彩与质感层次 5镜头光学参数(具体焦段mm数/景深/机位角度) 6构图与干净简洁背景关系 7画风与物理质感收尾)，一段连贯专业生图描述",'
        '"shots":[用到该素材的分镜序号整数数组，如 [1,3,5]]}]}\n'
        "规则：name 要简洁唯一（人物用角色名；场景用「地点+时间」如 出租屋清晨；道具用道具名；音色素材用「角色名音色」）；"
        "shots 必须填【本集分镜】中真正出现/需要该素材的镜号（对应分镜列表前面的数字 1、2、3…，可多个）；没提到分镜时按剧本正文推断；"
        "不要重复、不要输出镜头本身、不要输出画面里出现的小物件以外无关内容；总数不超过 40 项。"
        "【出图细节与适配硬纪律】："
        "①按类型区分背景与构图：人物=背景简洁干净衬托主体、写透五官骨相/发丝/服装织纹刺绣与气质；场景=严格无人空镜、写全空间纵深结构/陈设材质/光源介质与空气透视；道具=单件完整入画不裁切、背景为干净简洁浅色纯色背景、写透结构比例/材质肌理/工艺篆刻与使用痕迹，绝不写剧情环境陈设或手持人物；特效=深黑背景衬托、写透能量形态/内中外三层辉光/粒子层次与体积光。"
        "②提示词正文严禁写任何画幅比例数字（如16:9、1:1、3:4等），画幅由系统按创作方案自动控制；美学风格或局部色调预设只采纳其色彩倾向、影调光比与材质质感，禁止把其中的场景名词（如霓虹街道、雨夜、古堡等）强加到无关道具或人物背景。"
        "③多写具体物理细节，少堆空洞废词：「超清/高清/杰作/8k」类画质词全文最多出现1次；道具或器物若设定带有特定文字铭文，必须在提示词中写明文字内容、位置与字体，不要遗漏。"
        "④人物与道具去剧情化硬规则：人物(CHR)的 prompt 必须写【跨段落恒定外观】——骨相五官比例、发型发色、基础肤色、最常见的基础整洁常服（衣服完好干净、写明款式面料颜色）、均匀中性棚拍柔光与干净纯色背景；严禁把本集某一场戏的落魄、衣服破脏、酒意、伤痕淤青、疲惫神态或场景主光色温写进基础人物 prompt（单场特殊服装由造型变体承载）。道具(PRP)的 prompt 只写静态外观结构材质颜色与磨损痕迹，严禁写入正在震动、被人物拿在手里、在口袋中等剧情动作或存放位置。"
    )
    _r_ext = _rules()
    _ctx_ex = compose_prompt_context("asset_extract", rules=_r_ext, script=script, extra={"pid": pid, "script_id": script_id, "kinds": ["CHR", "SCN", "PRP", "VFX"], "text": (script.get("title") or "")}) 
    _ex_ids = {p.get("id") for p in (_ctx_ex.get("trace", {}).get("presets") or [])}
    sys_prompt = sys_prompt + _ctx_ex["text"] + asset_preset_hint(_r_ext, exclude_ids=_ex_ids, kinds=["CHR", "SCN", "PRP", "VFX"]) + asset_detail_guide_block(["CHR", "SCN", "PRP", "VFX"])
    _sk_ex = skill_engine.prepare("asset_extract", pid, (script.get("title") or "") + " " + content[:1500])
    if _sk_ex:
        sys_prompt += "\n\n" + _sk_ex["text"]
    user_prompt = f"剧本标题：{script.get('title') or ''}\n\n【剧本正文】\n{content[:12000]}\n"
    if shot_txt:
        user_prompt += f"\n【本集分镜（供参考）】\n{shot_txt[:6000]}\n"
    try:
        text = await skill_engine.run_once(
            provider, model,
            [{"role": "system", "content": sys_prompt}, {"role": "user", "content": user_prompt}],
            _sk_ex, temperature=0.3, max_tokens=16000,
        )
    except Exception as e:
        _llm_fail(_tid_ex, f"素材清单分析失败：{str(e)[:200]}")
        raise HTTPException(502, f"素材清单分析失败：{str(e)[:200]}")
    data = _parse_json(text)
    items = []
    if isinstance(data, dict):
        for k in ("assets", "items", "list", "data"):
            if isinstance(data.get(k), list):
                items = data[k]
                break
    elif isinstance(data, list):
        items = data
    if not items:
        # 推理模型可能把 max_tokens 耗在思考上导致 JSON 截断，捞出已完整的条目
        items = [it for it in _salvage_items(text) if it.get("name") or it.get("title")]
    if not items:
        _llm_fail(_tid_ex, "素材清单分析未返回可解析的 JSON（模型输出可能被截断）")
        raise HTTPException(502, "素材清单分析未返回可解析的 JSON（模型输出可能被截断），请重试或换一个模型")

    existing = db.query("SELECT * FROM assets WHERE project_id=?", (pid,)) or []
    by_key = {}
    for a in existing:
        by_key.setdefault((str(a.get("kind") or "").strip().upper(), _clean_name(a.get("name")).lower()), a)

    _idx_to_shot = {}
    for _s in (shots or []):
        try:
            _idx_to_shot[int(_s.get("idx") or 0)] = _s.get("id")
        except Exception:
            pass

    def _shots_used(it, name):
        """资产 → 本集用到它的镜头 id 列表：优先用模型给出的镜号，缺失时按名称在分镜文本里兜底匹配。"""
        out = []
        raw = it.get("shots") if isinstance(it.get("shots"), list) else (it.get("shot_ids") if isinstance(it.get("shot_ids"), list) else [])
        for v in raw:
            try:
                n = int(str(v).strip().lstrip("#").split(".")[0])
            except Exception:
                n = 0
            sid_ = _idx_to_shot.get(n)
            if sid_ and sid_ not in out:
                out.append(sid_)
        if not out:
            nm = _clean_name(name)
            keys = [k for k in re.split(r"[·•/,，、\s（）()]+", nm) if len(k) >= 2]
            full = str(name or "").strip()
            if len(full) >= 2 and full not in keys:
                keys.append(full)
            for _s in (shots or []):
                hay = " ".join(str(_s.get(k) or "") for k in ("title", "scene", "description", "dialogue", "camera"))
                if any(k in hay for k in keys):
                    out.append(_s.get("id"))
        return [x for x in out if x]

    added, updated = 0, 0
    seen = set()
    # 同物道具预索引（如手机类）：同一核心类别在项目中已有卡或本批多张卡时合并到同一 key
    _grp_existing = {}
    try:
        from .. import physics_guard as _pg0
        _grp_existing_row = {}
        for _r0 in db.query("SELECT id,name,kind,prompt FROM assets WHERE project_id=? AND kind='PRP'", (pid,)) or []:
            _g0 = _pg0.prop_group_of(_r0)
            if _g0:
                _grp_existing_row.setdefault(_g0, _r0)
        for _g0, _r0 in _grp_existing_row.items():
            _grp_existing[("PRP", _g0)] = _r0
    except Exception:
        pass
    now = int(db.now())
    ep_title = (script.get("title") or "").strip()[:40]
    for it in items[:60]:
        if not isinstance(it, dict):
            continue
        name = _clean_name(it.get("name") or it.get("title") or "")
        if not name:
            continue
        kind = _norm_kind(it.get("type") or it.get("kind"), name)
        _grp_key = None
        if kind == "PRP":
            try:
                from .. import physics_guard as _pg
                _g = _pg.prop_group_of({"kind": "PRP", "name": name, "prompt": it.get("prompt") or ""})
                if _g:
                    _grp_key = (kind, _g)
            except Exception:
                pass
        key = _grp_key or (kind, name.lower())
        if not _grp_key and key in seen:
            continue
        if _grp_key and key not in by_key and key in _grp_existing:
            _ex_old = _grp_existing[key]
            by_key[key] = {"id": _ex_old["id"], "kind": kind, "name": _ex_old.get("name") or name}
        seen.add(key)
        desc = " ".join(str(it.get("desc") or it.get("description") or "").split())[:300]
        prompt = " ".join(str(it.get("prompt") or "").split())[:1200] or (f"{name}，{desc}" if desc else name)
        aspect = plan_aspect_of(pid, script_id) or DEFAULT_ASPECT.get(kind, "1:1")
        shot_used = _shots_used(it, name)
        old = by_key.get(key)
        if old:
            meta = db.jload(old.get("meta"), {}) or {}
            meta.update({"desc": desc or meta.get("desc") or "", "ep": ep_title, "script_id": script_id, "kind_label": KIND_LABEL.get(kind, "")})
            if shot_used:
                meta["shots"] = list(dict.fromkeys(list(meta.get("shots") or []) + list(shot_used)))
            if not meta.get("aspect"):
                meta["aspect"] = aspect
            new_prompt = prompt if prompt and (not (old.get("prompt") or "").strip() or not meta.get("optimized")) else (old.get("prompt") or prompt)
            db.execute("UPDATE assets SET prompt=?, meta=? WHERE id=?", (new_prompt, json.dumps(meta, ensure_ascii=False), old["id"]))
            updated += 1
        else:
            aid = db.uid()
            meta = {
                "desc": desc, "ep": ep_title, "script_id": script_id, "kind_label": KIND_LABEL.get(kind, ""),
                "status": "pending", "version": "v1", "source": "extract", "aspect": aspect, "optimized": False,
                "shots": shot_used,
            }
            db.execute(
                "INSERT INTO assets(id,project_id,kind,name,path,prompt,meta,created_at) VALUES(?,?,?,?,?,?,?,?)",
                (aid, pid, kind, name, "", prompt, json.dumps(meta, ensure_ascii=False), now),
            )
            by_key[key] = {"id": aid, "kind": kind, "name": name}
            added += 1
    db.execute("UPDATE projects SET updated_at=? WHERE id=?", (now, pid))
    try:
        kb_sync.sync_assets(pid)
    except Exception:
        pass
    _all = _enrich_all(pid)
    _llm_done(_tid_ex, {"added": added, "updated": updated, "total": len(_all)})
    return {"ok": True, "added": added, "updated": updated, "parsed": len(items), "total": len(_all), "assets": _all}


# ---------------- 优化资产卡提示词 ----------------
_OPT_PROGRESS = {}

@router.get("/api/projects/{pid}/assets/optimize-progress")
async def get_optimize_progress(pid: str):
    p = _OPT_PROGRESS.get(pid) or {}
    return {"running": bool(p.get("running")), "total": int(p.get("total") or 0), "done": int(p.get("done") or 0),
            "cur_ids": list(p.get("cur_ids") or []), "pending_ids": list(p.get("pending_ids") or [])}

@router.post("/api/projects/{pid}/assets/optimize")
async def optimize_assets(pid: str, req: Request):
    b = await req.json()
    ids = [x for x in (b.get("ids") or []) if isinstance(x, str)]
    script_id = (b.get("script_id") or "").strip()
    rows = db.query("SELECT * FROM assets WHERE project_id=?", (pid,)) or []
    if ids:
        want = set(ids)
        targets = [a for a in rows if a["id"] in want]
    elif script_id:
        targets = []
        for a in rows:
            m = db.jload(a.get("meta"), {}) or {}
            if (m.get("script_id") or "") == script_id and (a.get("kind") or "").upper() in ("CHR", "SCN", "PRP", "VFX"):
                targets.append(a)
    else:
        targets = [a for a in rows if (a.get("kind") or "").upper() in ("CHR", "SCN", "PRP", "VFX")]
    targets = [a for a in targets if (a.get("kind") or "").upper() in ("CHR", "SCN", "PRP", "VFX")][:30]
    if not targets:
        raise HTTPException(400, "没有需要优化提示词的资产（人物 / 场景 / 道具 / 视觉特效）")
    if not script_id:
        _t_sids = {str((db.jload(x.get("meta"), {}) or {}).get("script_id") or "") for x in targets}
        _t_sids.discard("")
        if len(_t_sids) == 1:
            script_id = next(iter(_t_sids))
    script_row = db.one("SELECT * FROM scripts WHERE id=? AND project_id=?", (script_id, pid)) if script_id else None
    if script_row and not script_id:
        script_id = script_row.get("id") or ""
    _opt_kinds = sorted({(x.get("kind") or "CHR").upper() for x in targets})
    provider, model = llm.resolve_purpose_llm("optimize")
    if not provider or not model:
        raise HTTPException(400, "还没有可用的文本模型：请到「接口配置 → 写作与分镜」配置模型")
    _tid_opt = _llm_task(pid, "asset_optimize", "优化资产卡提示词：%d 项" % len(targets), {"count": len(targets)})

    updated = 0
    sys_prompt = (
        "你是资深 AI 影视美术指导与概念设计师，擅长写高细节、高完成度的专业生图提示词。请为每个资产写一段可直接用于出图的中文精修提示词（必须 220-320 字，严禁只有一两句话的概括）："
        "提示词必须连贯地按七层顺序写足物理细节：①主体核心结构与精确特征比例 → ②材质纹理与工艺细节（具体面料织纹/金属锻造或氧化肌理/石纹木纹/釉面/篆刻铭文内容与位置字体等） → ③光影塑造（具体主光方向与光比、明暗交界过渡、高光反射形态与底部接触阴影） → ④色彩与质感层次（固有色与冷暖受光变化） → ⑤镜头光学参数（具体焦段如85mm或100mm微距/光圈景深/机位角度） → ⑥构图与背景关系 → ⑦画风与细腻物理质感收尾。"
        "不要出现「参考」「如图」「保持」等字眼，不要解释；「超清/杰作/8k」类空洞词全文最多1次；提示词正文严禁写任何画幅比例数字（16:9、1:1、3:4等比例由系统按创作方案自动控制）。"
        "必须保持资产原有的身份与核心设定（人物年龄段/发型/服装主色、场景地点属性、道具功能）不变，只能补全和精修细节；"
        "不同资产类型只套用该类型适用的模板（人物用人物版式、场景用无人空间构图、道具用单品展示，绝不混用）。"
        "【分类细节适配硬纪律】：人物重点扩充五官骨相/皮肤次表面散射质感/发丝层次/服装织纹刺绣褶皱与人物布光，背景简洁干净衬托人物；场景严格无人空镜，扩充空间结构/陈设材质磨损/光影体积感与大气透视；道具扩充结构比例/材质微表面肌理/工艺雕刻铭文与边角磨损包浆，用单件完整入画、干净简洁浅色纯色背景与细腻棚拍主辅光，严禁混入人物手持、服装布料词或剧情场景环境光（如烛火侧光街巷背景）；视觉特效用纯黑深背景衬托，扩充能量几何形态/内中外三层辉光衰减/大小虚实粒子与介质体积光。若创作方案/美学预设偏冷调或特定色调，只取色彩倾向不破坏道具材质显色。"
        '只输出 JSON：{"items":[{"id":"资产id","prompt":"提示词"}]}'
    )
    _r_opt = _rules()
    _opt_hay = (script_row.get("title") or "") + " " + " ".join(f"{a.get('name') or ''} {(db.jload(a.get('meta'), {}) or {}).get('desc') or ''}" for a in targets)
    _ctx_opt = compose_prompt_context("asset_optimize", rules=_r_opt, script=script_row, extra={"pid": pid, "script_id": script_id, "kinds": _opt_kinds, "text": _opt_hay[:2500]})
    _opt_ids = {p.get("id") for p in (_ctx_opt.get("trace", {}).get("presets") or [])}
    try:
        preset_engine.record_usage(_ctx_opt.get("trace") or {})
    except Exception:
        pass
    sys_prompt = sys_prompt + _ctx_opt["text"] + asset_preset_hint(_r_opt, exclude_ids=_opt_ids, kinds=_opt_kinds) + asset_detail_guide_block(_opt_kinds)
    _sk_opt = skill_engine.prepare("asset_optimize", pid, " ".join(((a.get("name") or "") + " " + ((db.jload(a.get("meta"), {}) or {}).get("desc") or "")) for a in targets)[:1500])
    if _sk_opt:
        sys_prompt += "\n\n" + _sk_opt["text"]
    def _upd_opt_prog(done_n):
        _OPT_PROGRESS[pid] = {
            "running": True, "total": len(targets), "done": done_n,
            "cur_ids": [x["id"] for x in targets[done_n:done_n + 12]],
            "pending_ids": [x["id"] for x in targets[done_n + 12:]],
            "start": float((_OPT_PROGRESS.get(pid) or {}).get("start") or time.time()),
        }
    _upd_opt_prog(0)
    try:
        for i in range(0, len(targets), 12):
            batch = targets[i:i + 12]
            arr = []
            for a in batch:
                m = db.jload(a.get("meta"), {}) or {}
                arr.append({
                    "id": a["id"], "type": KIND_LABEL.get((a.get("kind") or "").upper(), a.get("kind") or ""),
                    "name": a.get("name") or "", "desc": m.get("desc") or "", "prompt": a.get("prompt") or "",
                })
            try:
                text = await skill_engine.run_once(
                    provider, model,
                    [{"role": "system", "content": sys_prompt}, {"role": "user", "content": ("【资产列表】\n" + json.dumps(arr, ensure_ascii=False)) + (("\n\n【本集剧本参考（仅用于核对人物外貌/服装/场景陈设细节，不要新增剧本外设定）】\n" + (script_row.get("content") or "")[:3500]) if script_row else "")}],
                    _sk_opt, temperature=0.4, max_tokens=16000,
                )
                data = _parse_json(text)
            except Exception as e:
                _llm_fail(_tid_opt, f"提示词优化失败：{str(e)[:200]}")
                raise HTTPException(502, f"提示词优化失败：{str(e)[:200]}")
            items = []
            if isinstance(data, dict):
                for k in ("items", "assets", "list", "data"):
                    if isinstance(data.get(k), list):
                        items = data[k]
                        break
            elif isinstance(data, list):
                items = data
            if not items:
                items = _salvage_items(text)
            byid = {a["id"]: a for a in batch}
            byname = {_clean_name(a.get("name")).lower(): a for a in batch}
            for it in items:
                if not isinstance(it, dict):
                    continue
                p = " ".join(str(it.get("prompt") or "").split())[:1200]
                if not p:
                    continue
                a = byid.get(str(it.get("id") or "")) or byname.get(_clean_name(it.get("name")).lower())
                if not a:
                    continue
                meta = db.jload(a.get("meta"), {}) or {}
                meta["optimized"] = True
                if it.get("desc"):
                    meta["desc"] = " ".join(str(it.get("desc") or "").split())[:300]
                db.execute("UPDATE assets SET prompt=?, meta=? WHERE id=?", (p, json.dumps(meta, ensure_ascii=False), a["id"]))
                updated += 1
        _upd_opt_prog(min(len(targets), i + 12))
    finally:
        _pd = dict(_OPT_PROGRESS.get(pid) or {})
        _pd.update({"running": False, "cur_ids": [], "pending_ids": [], "done": _pd.get("total", len(targets))})
        _OPT_PROGRESS[pid] = _pd
    if updated:
        try:
            kb_sync.sync_assets(pid)
        except Exception:
            pass
    _llm_done(_tid_opt, {"updated": updated, "targets": len(targets)})
    return {"ok": True, "updated": updated, "targets": len(targets)}


# ---------------- 编辑资产（名称 / 提示词 / 描述） ----------------
@router.patch("/api/assets/{aid}")
async def patch_asset(aid: str, req: Request):
    b = await req.json()
    a = db.one("SELECT * FROM assets WHERE id=?", (aid,))
    if not a:
        raise HTTPException(404, "资产不存在")
    meta = db.jload(a.get("meta"), {}) or {}
    name = (b.get("name", a.get("name")) or a.get("name") or "").strip()[:60] or a.get("name") or "未命名"
    prompt = b.get("prompt", a.get("prompt") or "")
    if prompt is not None:
        prompt = str(prompt)[:2000]
    if "desc" in b:
        meta["desc"] = str(b.get("desc") or "")[:400]
    if b.get("follow_plan"):
        meta.pop("manual_aspect", None)
        _pa = plan_aspect_of(a.get("project_id") or "", meta.get("script_id") or "")
        if _pa:
            meta["aspect"] = _pa
    if "aspect" in b and b.get("aspect") and norm_aspect(b.get("aspect")):
        meta["aspect"] = norm_aspect(b.get("aspect"))
        meta["manual_aspect"] = True
    if "locked" in b:
        meta["locked"] = bool(b.get("locked"))
    if "voice" in b:
        meta["voice"] = str(b.get("voice") or "")[:80]
    if "voiceId" in b:
        meta["voiceId"] = str(b.get("voiceId") or "")[:80]
    if "layout" in b:
        meta["layout"] = str(b.get("layout") or "")[:20]
    if "negative" in b:
        meta["negative"] = str(b.get("negative") or "")[:600]
    if "prop_image" in b:
        _pi = b.get("prop_image")
        _clean_pi = {}
        if isinstance(_pi, dict):
            if _pi.get("mode") in prop_image_lib.MODES:
                _clean_pi["mode"] = _pi["mode"]
            if _pi.get("ratio") in prop_image_lib.RATIOS:
                _clean_pi["ratio"] = _pi["ratio"]
            if _pi.get("view") in prop_image_lib.VIEWS:
                _clean_pi["view"] = _pi["view"]
        if _clean_pi:
            meta["propImage"] = _clean_pi
        else:
            meta.pop("propImage", None)
    if b.get("prop_follow_aspect"):
        meta.pop("manual_aspect", None)
    db.execute("UPDATE assets SET name=?, prompt=?, meta=? WHERE id=?", (name, prompt or "", json.dumps(meta, ensure_ascii=False), aid))
    try:
        _changed_card = (a.get("name") != name) or ((a.get("prompt") or "") != (prompt or "")) or ("desc" in b)
        if _changed_card:
            from .. import stale as _stale
            _stale.mark_asset_stale(aid, "资产卡设定已更新，请重新生成提示词")
    except Exception:
        pass
    row = db.one("SELECT * FROM assets WHERE id=?", (aid,))
    assets_lib.enrich_asset(row)
    try:
        kb_sync.sync_assets(a.get("project_id") or "")
    except Exception:
        pass
    return row


def _resolve_prop_card_template():
    """解析道具出图主体模板：优先用户已启用且含 {{description}} 的道具模板预设，其次预设库内置 PRP 模板，最后回退模块常量。
    返回 (template_text, used_preset_id, is_custom_enabled)。"""
    r = _rules() or {}
    all_p = preset_engine._all_presets(r)
    def _is_prop_tpl(p):
        if (p.get("cat") or "") != "资产卡模板":
            return False
        pr = str(p.get("prompt") or "")
        if "{{description}}" not in pr:
            return False
        tags = p.get("tags") or []
        nm = str(p.get("name") or "")
        lbls = preset_engine._preset_scope_labels(p)
        if "道具" in lbls:
            return True
        if any(t in ("道具", "PRP") for t in tags):
            return True
        return nm in ("PRP", "道具卡") or "道具" in nm
    # 1) 已启用或设为默认的自定义/覆盖模板
    for p in preset_engine.active_presets(r):
        if _is_prop_tpl(p):
            return str(p["prompt"]).strip(), p.get("id") or "", True
    # 2) 默认读取内置 PRP 模板（预设库可见的那条原版模板）
    for p in all_p:
        if p.get("builtin") and (p.get("cat") or "") == "资产卡模板" and (p.get("name") or "") == "PRP" and "{{description}}" in str(p.get("prompt") or ""):
            return str(p["prompt"]).strip(), p.get("id") or "", False
    return prop_image_lib.PRP_CARD_TEMPLATE, "", False


def _assemble_prop_card(a, meta, b=None):
    """道具出图前最终拼装：严格套用 propImageSpec 去尺寸/去佩戴/数量与排版规则 + cardSpec PRP 模板与负面词。
    只在出图前拼装，绝不修改素材卡原文 a['prompt'] 与 meta['desc']。"""
    b = b or {}
    name = str(a.get("name") or "").strip()
    raw_prompt = " ".join(str(a.get("prompt") or "").split()).strip()
    if not raw_prompt:
        desc0 = " ".join(str(meta.get("desc") or "").split()).strip()
        raw_prompt = f"{name}，{desc0}" if desc0 else name
    settings = {}
    mp = meta.get("propImage")
    if isinstance(mp, dict):
        settings.update(mp)
    bp = b.get("propImage")
    if isinstance(bp, dict):
        settings.update(bp)
    lookup_desc = str(meta.get("desc") or "").strip()
    tpl_text, used_tpl_id, custom_tpl_on = _resolve_prop_card_template()
    prop_info = prop_image_lib.prop_image_spec(name, raw_prompt, settings=settings, lookup_desc=lookup_desc)
    final_prompt = tpl_text.replace("{{description}}", prop_info["content"]) + "；" + prop_info["prompt"]
    prop_info["template_preset_id"] = used_tpl_id or ""
    prop_info["template_custom"] = bool(custom_tpl_on)
    # 画幅优先级：请求显式 aspect > 用户手动画幅 > 道具规则自动判定（细长16:9/普通1:1/配方预置/手动设置）
    if b.get("aspect") and norm_aspect(b.get("aspect")):
        aspect = norm_aspect(b.get("aspect"))
    elif meta.get("manual_aspect") and meta.get("aspect") and norm_aspect(meta.get("aspect")):
        aspect = norm_aspect(meta.get("aspect"))
    else:
        aspect = prop_info["ratio"]
    base_neg = str(b.get("negative") or meta.get("negative") or "").strip()
    if not base_neg:
        try:
            base_neg = negative_prompts(kind="PRP") or ""
        except Exception:
            base_neg = ""
    final_neg = prop_image_lib.build_prop_card_negative(prop_info["mode"], base_neg)
    # 按逗号分句去重保序，避免与全局负面预设重复堆叠
    seen, parts = set(), []
    for seg in final_neg.replace(",", "，").split("，"):
        t = seg.strip()
        if t and t not in seen:
            seen.add(t)
            parts.append(t)
    final_neg = "，".join(parts)
    return final_prompt, final_neg, aspect, prop_info


@router.get("/api/assets/{aid}/prop-card-preview")
async def preview_prop_card(aid: str):
    """只读预览道具实际出图提示词与自动判定的模式/视图/画幅，不触发图片生成。"""
    a = db.one("SELECT * FROM assets WHERE id=?", (aid,))
    if not a:
        raise HTTPException(404, "资产不存在")
    meta = db.jload(a.get("meta"), {}) or {}
    fp, fn, aspect, prop_info = _assemble_prop_card(a, meta)
    w, h = dims_for_aspect(aspect)
    return {"ok": True, "prompt": fp, "negative": fn, "aspect": aspect, "width": w, "height": h, "spec": prop_info,
            "template_preset_id": prop_info.get("template_preset_id") or "", "template_custom": bool(prop_info.get("template_custom")),
            "manual_settings": meta.get("propImage") or {}}


@router.post("/api/assets/{aid}/clear-image")
async def clear_asset_image(aid: str):
    """清空资产卡图片：卡片、名称与描述保留，只清掉图片文件引用（之后可重新生成或上传）。"""
    a = db.one("SELECT * FROM assets WHERE id=?", (aid,))
    if not a:
        raise HTTPException(404, "资产不存在")
    meta = db.jload(a.get("meta"), {}) or {}
    if meta.get("locked"):
        raise HTTPException(400, "这张资产卡已锁定（版本固定），请先到制作素材解除锁定后再清空")
    for k in ("width", "height", "model", "task_id", "error"):
        meta.pop(k, None)
    meta.update({"status": "pending", "generated": False, "cleared_at": db.now()})
    db.execute("UPDATE assets SET path='', meta=? WHERE id=?", (json.dumps(meta, ensure_ascii=False), aid))
    try:
        from .. import stale as _stale
        _stale.mark_asset_stale(aid, "资产卡图片已清空，请重新生成提示词")
    except Exception:
        pass
    row = db.one("SELECT * FROM assets WHERE id=?", (aid,))
    assets_lib.enrich_asset(row)
    try:
        kb_sync.sync_assets(a.get("project_id") or "")
    except Exception:
        pass
    return row


# ---------------- 为资产卡生成 / 重新生成图片 ----------------
async def _run_asset_image(tid, aid, pid, prompt, opts):
    asset = db.one("SELECT * FROM assets WHERE id=?", (aid,))
    meta = (db.jload(asset.get("meta"), {}) if asset else {}) or {}
    old_path = str((asset or {}).get("path") or "").strip()
    try:
        async with _GEN_SEM:
            update_task(tid, status="running", progress=10)
            w, h = images_router._calc_dims(opts)
            mode = opts.get("mode") or ""
            provider, model = llm.resolve_image(opts.get("provider_id"), opts.get("model"))
            comfy_cfg = db.get_setting("comfyui", {}) or {}
            use_api = mode == "api" or (mode != "local" and bool(provider and model))
            if use_api:
                if not provider or not model:
                    raise RuntimeError("未配置 API 图片模型：请到「接口配置 → 图片生成与编辑」配置图片接口，或启用本地 ComfyUI")
                img_bytes, ext = await images_router._api_image(provider, model, prompt, {**opts, "size": opts.get("size") or f"{w}x{h}"}, [])
                used = "api:" + str(model)
            else:
                if not comfy_cfg.get("enabled"):
                    raise RuntimeError("没有可用的出图通道：请在「接口配置 → 图片生成与编辑」配置 API 图片模型，或启用本地 ComfyUI")
                img_bytes = await comfy.txt2img(prompt, negative=opts.get("negative") or "", width=w, height=h)
                ext = "png"
                used = "comfyui"
            update_task(tid, progress=70)
            rel = os.path.join(pid or "common", f"asset_{aid}_{tid}.{ext}")
            full = os.path.join(ASSET_DIR, rel)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "wb") as f:
                f.write(img_bytes)
            fresh = db.one("SELECT meta FROM assets WHERE id=?", (aid,))
            meta = (db.jload(fresh.get("meta"), {}) if fresh else meta) or meta
            vers = list(meta.get("versions") or [])
            if old_path and old_path != rel:
                vers.insert(0, {"path": old_path, "model": meta.get("model") or "", "at": db.now()})
            meta["versions"] = vers[:6]
            meta.update({"status": "ready", "generated": True, "optimized": False, "task_id": tid, "model": used, "width": w, "height": h,
                         "generated_at": db.now(), "error": ""})
            db.execute("UPDATE assets SET path=?, meta=? WHERE id=?", (rel, json.dumps(meta, ensure_ascii=False), aid))
            try:
                from .. import stale as _stale
                _stale.mark_asset_stale(aid, "资产卡图片已更新，请重新生成提示词")
            except Exception:
                pass
            update_task(tid, status="done", progress=100, result=json.dumps({"asset_id": aid, "path": rel}, ensure_ascii=False))
            try:
                kb_sync.sync_assets(pid)
            except Exception:
                pass
    except Exception as e:
        try:
            fresh = db.one("SELECT meta FROM assets WHERE id=?", (aid,))
            meta = (db.jload(fresh.get("meta"), {}) if fresh else meta) or meta
            meta.update({"status": "failed", "error": str(e)[:300]})
            db.execute("UPDATE assets SET meta=? WHERE id=?", (json.dumps(meta, ensure_ascii=False), aid))
        except Exception:
            pass
        update_task(tid, status="failed", error=str(e)[:500])


@router.post("/api/assets/{aid}/switch-version")
async def switch_asset_version(aid: str, req: Request):
    """切换资产卡图片版本（从 meta.versions 里恢复一个历史版本为当前图）。"""
    b = await req.json()
    target = str((b or {}).get("path") or "").strip()
    a = db.one("SELECT * FROM assets WHERE id=?", (aid,))
    if not a:
        raise HTTPException(404, "资产不存在")
    meta = db.jload(a.get("meta"), {}) or {}
    if meta.get("locked"):
        raise HTTPException(400, "这张资产卡已锁定（版本固定），请先解除锁定再切换版本")
    vers = list(meta.get("versions") or [])
    entry = next((v for v in vers if isinstance(v, dict) and v.get("path") == target), None)
    if not entry:
        raise HTTPException(404, "该历史版本不存在")
    old_path = str(a.get("path") or "").strip()
    new_vers = [v for v in vers if not (isinstance(v, dict) and v.get("path") == target)]
    if old_path and old_path != target:
        new_vers.insert(0, {"path": old_path, "model": meta.get("model") or "", "at": db.now()})
    meta["versions"] = new_vers[:6]
    meta["model"] = entry.get("model") or meta.get("model") or ""
    meta["status"] = "ready"
    meta["generated"] = True
    meta["error"] = ""
    db.execute("UPDATE assets SET path=?, meta=? WHERE id=?", (target, json.dumps(meta, ensure_ascii=False), aid))
    try:
        from .. import stale as _stale
        _stale.mark_asset_stale(aid, "资产卡图片版本已切换，请重新生成提示词")
    except Exception:
        pass
    try:
        kb_sync.sync_assets(a.get("project_id") or "")
    except Exception:
        pass
    row = db.one("SELECT * FROM assets WHERE id=?", (aid,))
    assets_lib.enrich_asset(row)
    return row


@router.post("/api/assets/{aid}/variant")
async def create_asset_variant(aid: str):
    """基于现有资产卡创建叙事变体（独立资产行，沿用当前图片/描述/提示词，可单独修改）。"""
    a = db.one("SELECT * FROM assets WHERE id=?", (aid,))
    if not a:
        raise HTTPException(404, "资产不存在")
    meta = db.jload(a.get("meta"), {}) or {}
    base = str(a.get("name") or "未命名")
    n = 2
    try:
        cnt = db.one("SELECT COUNT(*) c FROM assets WHERE project_id=? AND name LIKE ?", (a.get("project_id") or "", base.split("·")[0].strip() + "%")) or {}
        n = int(cnt.get("c") or 1) + 1
    except Exception:
        pass
    new_meta = dict(meta)
    new_meta["variantOf"] = aid
    new_meta.pop("variants", None)
    nm = (base.split("·")[0].strip() or base) + " · 变体" + str(n)
    nid = db.uid()
    db.execute("INSERT INTO assets(id,project_id,kind,name,path,prompt,meta,created_at) VALUES(?,?,?,?,?,?,?,?)",
               (nid, a.get("project_id"), a.get("kind") or "CHR", nm[:60], a.get("path") or "", a.get("prompt") or "", json.dumps(new_meta, ensure_ascii=False), db.now()))
    try:
        kb_sync.sync_assets(a.get("project_id") or "")
    except Exception:
        pass
    row = db.one("SELECT * FROM assets WHERE id=?", (nid,))
    assets_lib.enrich_asset(row)
    return row


@router.post("/api/projects/{pid}/assets/{aid}/generate")
async def generate_asset_image(pid: str, aid: str, req: Request):
    b = await req.json()
    a = db.one("SELECT * FROM assets WHERE id=? AND project_id=?", (aid, pid))
    if not a:
        raise HTTPException(404, "资产不存在")
    meta = db.jload(a.get("meta"), {}) or {}
    if meta.get("locked"):
        raise HTTPException(400, "这张资产卡已锁定（版本固定），请先到制作素材解除锁定后再生成")
    prompt = " ".join(str(a.get("prompt") or "").split()).strip()
    if not prompt:
        desc = " ".join(str(meta.get("desc") or "").split()).strip()
        prompt = f"{a.get('name') or ''}，{desc}" if desc else (a.get("name") or "")
    if not prompt:
        raise HTTPException(400, "该资产还没有提示词，请先「提取资产清单」或编辑提示词")
    _layout = str(meta.get("layout") or "").strip()
    kind_u_pre = (a.get("kind") or "").upper()
    if kind_u_pre == "CHR":
        from .. import prompt_format as _pf_lay
        if _layout in ("半身像", "表情组", "多视图"):
            _lh = {"多视图": "character multi-view sheet with expressions and detail views",
                   "半身像": "character half-body portrait, upper body",
                   "表情组": "character expression sheet: happy / angry / sad / surprised"}.get(_layout, _layout)
            if _lh and _lh.lower() not in prompt.lower():
                prompt = prompt + "；版式要求：" + _lh
        else:
            # 角色母图默认统一标准四视图：左正面胸口以上胸像 + 右侧正/侧/背全身三视图（含用户选「三视图」「四视图」或未选版式时）
            if "四视图版式硬性要求" not in prompt:
                prompt = prompt + "，" + _pf_lay.CHR_FOUR_VIEW_PROMPT
    kind_u = (a.get("kind") or "").upper()
    plan_a = plan_aspect_of(pid, meta.get("script_id") or "")
    if b.get("aspect") and norm_aspect(b.get("aspect")):
        aspect = norm_aspect(b.get("aspect"))
    elif meta.get("manual_aspect") and meta.get("aspect"):
        aspect = norm_aspect(meta.get("aspect")) or plan_a or DEFAULT_ASPECT.get(kind_u, "16:9")
    else:
        aspect = plan_a or norm_aspect(meta.get("aspect")) or DEFAULT_ASPECT.get(kind_u, "16:9")
    w, h = dims_for_aspect(aspect)
    opts = {
        "width": w, "height": h, "size": f"{w}x{h}", "aspect": aspect, "mode": b.get("mode") or "",
        "provider_id": b.get("provider_id"), "model": b.get("model"), "negative": b.get("negative") or "",
    }
    if not opts.get("negative"):
        opts["negative"] = str(meta.get("negative") or "").strip()
    if not opts.get("negative"):
        try:
            opts["negative"] = negative_prompts(kind=kind_u)
        except Exception:
            pass
    if kind_u == "CHR":
        try:
            from .. import prompt_format as _pf_neg
            _fvn = _pf_neg.CHR_FOUR_VIEW_NEGATIVE
            if _fvn.lower() not in str(opts.get("negative") or "").lower():
                opts["negative"] = (str(opts.get("negative") or "") + (", " if opts.get("negative") else "") + _fvn).strip(", ")
        except Exception:
            pass
    _prop_spec_log = None
    if kind_u == "PRP" and not b.get("disable_prop_card"):
        # 道具出图执行参考机 propImageSpec + cardSpec PRP 规则：去尺寸防比例尺、去佩戴/人体防画人、套数量与四视图/主视图白底模板
        prompt, _prop_neg, aspect, _prop_info = _assemble_prop_card(a, meta, {**b, "negative": opts.get("negative") or b.get("negative") or ""})
        w, h = dims_for_aspect(aspect)
        opts.update({"width": w, "height": h, "size": f"{w}x{h}", "aspect": aspect, "negative": _prop_neg})
        _prop_spec_log = {"mode": _prop_info["mode"], "view": _prop_info["view"], "ratio": _prop_info["ratio"], "aspect": aspect,
                          "template_preset_id": _prop_info.get("template_preset_id") or "", "template_custom": bool(_prop_info.get("template_custom"))}
        meta["last_prop_spec"] = _prop_spec_log
        if _prop_info.get("template_preset_id"):
            try:
                preset_engine.record_usage({"presets": [{"id": _prop_info["template_preset_id"]}]})
            except Exception:
                pass
    meta["status"] = "generating"
    meta["error"] = ""
    meta["aspect"] = aspect
    _save_meta(aid, meta)
    _task_payload = {"asset_id": aid, "name": a.get("name") or "", "prompt": prompt[:80]}
    if _prop_spec_log is not None:
        _task_payload.update({"final_prompt": prompt, "prop_spec": _prop_spec_log})
    tid = create_task(pid, "image", _task_payload)
    asyncio.create_task(_run_asset_image(tid, aid, pid, prompt, opts))
    row = db.one("SELECT * FROM assets WHERE id=?", (aid,))
    assets_lib.enrich_asset(row)
    return {"ok": True, "task_id": tid, "asset": row}


# ---------------- 音色素材：云端 TTS 生成音色并绑定 / 解除绑定声音 ----------------
def _bind_voice_path(aid, rel, model_label=""):
    a = db.one("SELECT * FROM assets WHERE id=?", (aid,))
    if not a:
        raise HTTPException(404, "资产不存在")
    meta = db.jload(a.get("meta"), {}) or {}
    if meta.get("locked"):
        raise HTTPException(400, "这张音色卡已锁定，请先在「更多」或资产设置中解除锁定后再更换声音")
    old_path = str(a.get("path") or "").strip()
    if old_path and old_path != rel:
        vers = list(meta.get("versions") or [])
        vers.insert(0, {"path": old_path, "model": meta.get("model") or "", "at": db.now()})
        meta["versions"] = vers[:8]
    try:
        n = int(str(meta.get("version") or "v1").lstrip("vV")) + 1
    except Exception:
        n = 2
    meta["version"] = "v%d" % n
    meta["status"] = "ready"
    meta["generated"] = True
    meta["error"] = ""
    meta.pop("cleared_at", None)
    if model_label:
        meta["model"] = model_label
    db.execute("UPDATE assets SET path=?, meta=? WHERE id=?", (rel, json.dumps(meta, ensure_ascii=False), aid))
    row = db.one("SELECT * FROM assets WHERE id=?", (aid,))
    assets_lib.enrich_asset(row)
    try:
        kb_sync.sync_assets(a.get("project_id") or "")
    except Exception:
        pass
    return row


@router.post("/api/assets/{aid}/gen-voice")
async def gen_voice_for_asset(aid: str, req: Request):
    """音色素材卡生成声音：优先云端 TTS 接口（engine=cloud），或本机可运行的克隆配音工作流（engine=local，需参考人声）。"""
    b = await req.json()
    a = db.one("SELECT * FROM assets WHERE id=?", (aid,))
    if not a:
        raise HTTPException(404, "资产不存在")
    meta = db.jload(a.get("meta"), {}) or {}
    k = str(a.get("kind") or "").upper()
    if k not in ("AUD", "SND", "AUDIO", "VOICE", "VOICEOVER") and not str(a.get("path") or "").lower().endswith((".mp3", ".wav", ".m4a", ".flac", ".ogg")):
        raise HTTPException(400, "只有「音色素材」卡片支持一键生成音色声音")

    from .creator_studio import _load_decrypted_creds, _public_cfg, _tts_to_store
    engine = str((b or {}).get("engine") or "auto").strip().lower()
    cloud_ok = bool(_public_cfg().get("tts", {}).get("ready"))
    text = str((b or {}).get("text") or "").strip()[:300] or "这一段我记下了。不管结果怎样，我都会负责到底。你听，这就是我要的声音。"
    pid = a.get("project_id") or ""

    use_cloud = (engine == "cloud") or (engine == "auto" and cloud_ok)
    if use_cloud:
        if not cloud_ok:
            raise HTTPException(400, "云端语音合成（TTS）四项尚未配齐（需密钥、接口地址、模型、默认音色）。如本机配音工作流可用，可切换到「本机配音克隆生成」，或直接上传本地音色音频。")
        import asyncio as _asyncio
        try:
            res = await _asyncio.to_thread(_tts_to_store, text, _load_decrypted_creds("tts"), None)
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(400, "云端语音合成失败：" + str(e)[:300])
        rel = str(res.get("url") or "")
        if rel.startswith("/media/"):
            rel = rel[len("/media/"):]
        if not rel:
            raise HTTPException(500, "语音合成未返回有效音频地址")
        try:
            db.execute("DELETE FROM assets WHERE path=? AND id<>?", (rel, aid))
        except Exception:
            pass
        row = _bind_voice_path(aid, rel, model_label="云端TTS")
        meta2 = row.get("meta") or {}
        meta2["voice_dur"] = res.get("duration") or 0
        db.execute("UPDATE assets SET meta=? WHERE id=?", (json.dumps(meta2, ensure_ascii=False), aid))
        row["meta"] = meta2
        return row

    # 本机克隆配音工作流路径
    from .post import _tts_wf_items
    wfs = [w for w in (await _tts_wf_items()) if w.get("runnable")]
    if not wfs:
        raise HTTPException(400, "本机没有可运行的配音工作流（缺节点或模型），且云端 TTS 未配齐。你可以直接点「上传」绑定本地音色样本音频，或到「服务与接口」检查配音配置。")
    wid = str((b or {}).get("workflow_id") or "").strip()
    wf = next((w for w in wfs if w["id"] == wid), None) or next((w for w in wfs if w["id"] == "idxtts-clone"), wfs[0])
    wid = wf["id"]

    ref_url = str((b or {}).get("ref_url") or "").strip()
    if not ref_url and str(a.get("path") or "").strip():
        p0 = str(a.get("path")).strip()
        ref_url = p0 if p0.startswith("/media/") else ("/media/" + p0.lstrip("/"))
    if not ref_url.startswith("/media/"):
        raise HTTPException(400, "本机音色克隆需要一段参考人声（3~15 秒清晰人声）：请先在这张音色卡上传参考音频，或在弹窗里选择一段已有音色音频作为参考。")

    import time as _time
    tid = create_task(pid, "workflow", {"kind": "voice_asset_gen", "asset_id": aid, "workflow": wid, "prompt": text[:80]})
    t0 = _time.time()
    from .. import workflows as _wf_mod
    await _wf_mod.run_workflow(tid, wid, pid, {"prompt": text, "audios": [ref_url]})
    t = db.one("SELECT * FROM tasks WHERE id=?", (tid,)) or {}
    if str(t.get("status") or "") != "done":
        err = str(t.get("error") or "任务未完成")[:300]
        raise HTTPException(400, "本机配音工作流生成失败：" + err)
    try:
        res = json.loads(t.get("result") or "{}")
    except Exception:
        res = {}
    outs = res.get("assets") or []
    audio = next((x for x in outs if str(x.get("kind") or "").lower() in ("audio", "aud")), None)
    if not audio and outs:
        audio = outs[0]
    if not audio or not audio.get("id"):
        raise HTTPException(400, "配音工作流完成但未找到音频产出")
    ar = db.one("SELECT * FROM assets WHERE id=?", (audio.get("id"),))
    if not ar or not str(ar.get("path") or "").strip():
        raise HTTPException(400, "配音产出音频未成功落盘")
    rel = str(ar.get("path")).lstrip("/")
    if ar.get("id") != aid:
        # 清理 run_workflow 自动登记的游离音频资产行，把声音文件归属到当前音色卡
        try:
            db.execute("DELETE FROM assets WHERE id=? AND id<>?", (ar["id"], aid))
        except Exception:
            pass
    row = _bind_voice_path(aid, rel, model_label=wid)
    meta2 = row.get("meta") or {}
    meta2["voice_engine"] = "local"
    meta2["voice_workflow"] = wid
    meta2["elapsed"] = round(_time.time() - t0, 1)
    db.execute("UPDATE assets SET meta=? WHERE id=?", (json.dumps(meta2, ensure_ascii=False), aid))
    row["meta"] = meta2
    return row


@router.post("/api/assets/{aid}/unbind-audio")
async def unbind_voice_audio(aid: str):
    """解除音色素材卡当前绑定的声音文件（保留卡片、描述与历史版本，不删除物理文件）。"""
    a = db.one("SELECT * FROM assets WHERE id=?", (aid,))
    if not a:
        raise HTTPException(404, "资产不存在")
    meta = db.jload(a.get("meta"), {}) or {}
    if meta.get("locked"):
        raise HTTPException(400, "这张音色卡已锁定，请先解除锁定再操作")
    meta["status"] = "pending"
    meta["generated"] = False
    db.execute("UPDATE assets SET path='', meta=? WHERE id=?", (json.dumps(meta, ensure_ascii=False), aid))
    try:
        kb_sync.sync_assets(a.get("project_id") or "")
    except Exception:
        pass
    row = db.one("SELECT * FROM assets WHERE id=?", (aid,))
    assets_lib.enrich_asset(row)
    return row
