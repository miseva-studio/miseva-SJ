# -*- coding: utf-8 -*-
"""角色造型变体（母版只存恒定骨相 + 基础默认服装；造型变体存独立外观提示词与专属参考图）：
- 不污染 assets 主表，角色在资产库里仍只显示一张主卡；
- 段落通过 shots.params.charVariants = {chr_asset_id: 'auto'|'base'|variant_id} 指定本段造型；
- 未指定（或 'auto'）时按段落剧本关键词自动推断：命中变体特征词则用变体，否则回退默认母版；
- _image_refs（出片参考图）与 shot_prompt_generate / prompt_fix（提示词外观描述）统一走 resolve_shot_chr，保证图文一致。
"""
import asyncio
import json
import os
import re
import time
import uuid

from fastapi import APIRouter, HTTPException, UploadFile, File

from . import comfy, config as cfg, db, llm
from .aspect_util import dims_for_aspect
from .common import create_task, update_task
from .preset_engine import negative_prompts

router = APIRouter(prefix="/api", tags=["角色造型变体"])

ASSET_DIR = cfg.ASSET_DIR
_TABLE_READY = False
_IMG_SEM = asyncio.Semaphore(1)


def ensure_table():
    global _TABLE_READY
    if _TABLE_READY:
        return
    db.execute(
        """CREATE TABLE IF NOT EXISTS asset_variants(
            id TEXT PRIMARY KEY,
            project_id TEXT,
            parent_id TEXT,
            label TEXT,
            prompt TEXT DEFAULT '',
            keywords TEXT DEFAULT '[]',
            image_path TEXT DEFAULT '',
            created_at INTEGER,
            updated_at INTEGER
        )"""
    )
    db.execute("CREATE INDEX IF NOT EXISTS idx_asset_variants_parent ON asset_variants(parent_id)")
    _TABLE_READY = True


def _row(r: dict) -> dict:
    if not r:
        return None
    kw = r.get("keywords")
    if isinstance(kw, str):
        try:
            kw = json.loads(kw or "[]")
        except Exception:
            kw = [x for x in re.split(r"[，,、\s]+", kw) if x]
    return {
        "id": r.get("id"),
        "project_id": r.get("project_id") or "",
        "parent_id": r.get("parent_id") or "",
        "label": r.get("label") or "造型变体",
        "prompt": r.get("prompt") or "",
        "keywords": kw or [],
        "image_path": r.get("image_path") or "",
        "imageUrl": ("/media/" + r.get("image_path")) if r.get("image_path") else "",
        "created_at": r.get("created_at"),
        "updated_at": r.get("updated_at"),
    }


def list_variants(aid: str):
    ensure_table()
    rows = db.query("SELECT * FROM asset_variants WHERE parent_id=? ORDER BY created_at ASC, rowid ASC", (aid,)) or []
    return [_row(r) for r in rows]


def get_variant(vid: str):
    ensure_table()
    return _row(db.one("SELECT * FROM asset_variants WHERE id=?", (vid,)))


def _shot_params(shot: dict) -> dict:
    p = shot.get("params") if isinstance(shot, dict) else {}
    if isinstance(p, str):
        try:
            p = json.loads(p or "{}")
        except Exception:
            p = {}
    return p or {}


def _seg_text_for_shot(shot: dict) -> str:
    parts = [str(shot.get("title") or ""), str(shot.get("description") or "")]
    sid = shot.get("segment_id") or ""
    if sid:
        try:
            seg = db.one("SELECT content FROM segments WHERE id=?", (sid,)) or {}
            parts.append(str(seg.get("content") or "")[:1500])
        except Exception:
            pass
    return "\n".join(parts)


def auto_pick_variant_id(shot: dict, variants: list, seg_text: str = "") -> str:
    """自动选变体：手动设置优先在调用方处理；这里按剧情关键词打分，非默认变体必须命中 >=2 个特征词（或单个长特征词）才压过母版，否则用 'base'（母版默认造型）。"""
    txt = seg_text or _seg_text_for_shot(shot)
    best_id = "base"
    best_score = 0.0
    for v in variants or []:
        kws = [str(k).strip() for k in (v.get("keywords") or []) if str(k).strip()]
        score = 0.0
        for kw in kws:
            if kw and kw in txt:
                # 3 字及以上的具体外观短语权重更高，单字/泛词需多个命中
                score += 3.0 if len(kw) >= 3 else 1.5
        if score >= 3.0 and score > best_score:
            best_score = score
            best_id = v["id"]
    return best_id


_GARMENT_KWS = [
    "西装", "皮衣", "皮夹克", "夹克", "风衣", "大衣", "羽绒服", "棉服", "礼服", "晚礼服", "婚纱", "西装裤",
    "衬衫", "T恤", "短袖", "长袖", "卫衣", "帽衫", "毛衣", "针织衫", "开衫", "背心", "马甲", "polo衫",
    "古装", "汉服", "长袍", "道袍", "僧袍", "侠客服", "锦衣", "龙袍", "盔甲", "战甲", "铠甲", "铠甲", "软甲",
    "制服", "警服", "军装", "校服", "白大褂", "医护服", "工装", "工作服", "围裙", "厨师服", "保安服",
    "睡衣", "睡袍", "家居服", "浴袍", "运动装", "运动服", "球服", "紧身衣", "骑行服", "潜水服", "西装",
    "牛仔裤", "西裤", "休闲裤", "短裤", "长裤", "工装裤", "阔腿裤", "紧身裤", "皮裤", "打底裤",
    "半身裙", "连衣裙", "短裙", "长裙", "百褶裙", "旗袍", "马面裙", "纱裙", "蓬蓬裙",
    "领带", "领结", "围巾", "手套", "墨镜", "眼镜", "帽子", "棒球帽", "鸭舌帽", "礼帽", "头盔", "皇冠", "发簪",
    "运动鞋", "皮鞋", "靴子", "马丁靴", "长靴", "短靴", "高跟鞋", "凉鞋", "拖鞋", "布鞋",
]
_STATE_KWS = [
    "落魄", "狼狈", "整洁", "挺括", "破旧", "破损", "脏污", "酒渍", "血迹", "染血", "受伤", "伤痕",
    "湿透", "淋雨", "干燥", "醉酒", "醉意", "微醺", "疲惫", "憔悴", "苍白", "红润", "冷峻", "凌厉",
    "温柔", "优雅", "端庄", "威严", "霸气", "痞气", "慵懒", "随性", "邋遢", "利落", "干练", "清爽",
]


def auto_keywords(label: str, prompt: str) -> list:
    txt = (str(label or "") + " " + str(prompt or ""))
    kws = []
    for w in _GARMENT_KWS + _STATE_KWS:
        if w in txt and w not in kws:
            kws.append(w)
    # 也保留 label 中的 2~6 字非泛词片段
    for part in re.split(r"[\s，,、/·\-—()（）]+", str(label or "")):
        p0 = part.strip()
        if 2 <= len(p0) <= 6 and p0 not in ("造型", "版本", "变体", "服装") and p0 not in kws:
            kws.insert(0, p0)
    return kws[:12]


def _ctx_hash(text: str) -> str:
    import hashlib
    return hashlib.md5(str(text or "").encode("utf-8", "ignore")).hexdigest()[:12]


async def smart_bind_shot_variants(shot: dict, seg_text: str = "") -> dict:
    """自动模式下按本段场景、人物状态与场合选造型变体：
    charVariants[aid] 保持 'auto'（用户可在导演台胶囊切回自动），智能挑选结果存 charVariantsAutoPick[aid] 并按剧情 hash 缓存，不重复调 LLM。
    """
    if not shot or not shot.get("id"):
        return {}
    p = _shot_params(shot)
    cv = dict(p.get("charVariants") or {})
    auto_pick = dict(p.get("charVariantsAutoPick") or {})
    auto_h = dict(p.get("charVariantsAutoHash") or {})
    slots = db.jload(shot.get("slots"), {}) if isinstance(shot.get("slots"), str) else (shot.get("slots") or {})
    img_ids = (slots or {}).get("img") or []
    seg_ct = seg_text or _seg_text_for_shot(shot)
    scene_txt = " ".join(str(x or "") for x in (shot.get("scene") or "", shot.get("title") or "", shot.get("description") or "")).strip()
    changed = False
    # 前序相邻段落已选造型（用于同场戏服装连贯参考）
    _prev_labels = []
    try:
        _seg_id_cur = shot.get("segment_id") or ""
        _sg_cur = db.one("SELECT idx, script_id FROM script_segments WHERE id=?", (_seg_id_cur,)) if _seg_id_cur else None
        if _sg_cur:
            _prev_shs = db.query(
                "SELECT sh.id, sh.params, sg.idx AS sidx FROM shots sh JOIN script_segments sg ON sh.segment_id=sg.id WHERE sg.script_id=? AND sg.idx < ? AND sg.idx >= ? ORDER BY sg.idx DESC, sh.rowid ASC LIMIT 8",
                (_sg_cur.get("script_id"), int(_sg_cur.get("idx") or 1), max(1, int(_sg_cur.get("idx") or 1) - 4))
            ) or []
        else:
            _prev_shs = []
    except Exception:
        _prev_shs = []
    _seen_prev = set()
    for _psh in _prev_shs:
        _pp = _shot_params(_psh)
        _pcv = _pp.get("charVariants") or {}
        _pap = _pp.get("charVariantsAutoPick") or {}
        for _k, _v0 in _pcv.items():
            if _k in _seen_prev:
                continue
            _vid_eff = _pap.get(_k) if (str(_v0 or "auto") in ("auto", "自动")) else _v0
            if not _vid_eff or _vid_eff == "base":
                continue
            _pv = get_variant(str(_vid_eff))
            if _pv:
                _prev_labels.append(str(_pv.get("label") or ""))
                _seen_prev.add(_k)
        if len(_prev_labels) >= 3:
            break
    _prev_ctx_txt = ("、".join(_prev_labels)) if _prev_labels else ""
    for aid in img_ids:
        if not aid:
            continue
        a = db.one("SELECT id,name,kind,prompt,path FROM assets WHERE id=?", (aid,))
        if not a or (a.get("kind") or "").upper() != "CHR":
            continue
        variants = list_variants(aid)
        if not variants:
            continue
        cur_sel = str(cv.get(aid) or "auto").strip() or "auto"
        if cur_sel not in ("auto", "自动"):
            continue  # 用户手动指定造型不动
        ch = _ctx_hash(seg_ct[:1200] + "|" + scene_txt)
        if auto_h.get(aid) == ch and auto_pick.get(aid):
            continue  # 剧情未变且已智能选过，直接用缓存
        cand_lines = [f"- id=base 名称=默认造型（常规基础服装，仅在剧情没有特殊场合/状态要求时使用）：{str(a.get('prompt') or '')[:120]}"]
        valid_ids = {"base"}
        for v in variants:
            valid_ids.add(v["id"])
            cand_lines.append(f"- id={v['id']} 名称={v['label']}（特征词：{', '.join(v.get('keywords') or [])[:60]}）：{str(v.get('prompt') or '')[:160]}")
        chosen_id = ""
        # 服装延续优先：本段未写换装或具体服装名时，沿用同剧前序最近段的已生效造型（即使切换镜头场景标题也不空中换装）
        try:
            _sg_cur2 = db.one("SELECT idx, script_id FROM script_segments WHERE id=?", (shot.get("segment_id"),)) if shot.get("segment_id") else None
            _change_pat = r"(换上|换穿|换了一身|换了套|脱下|穿上|披上一|更衣|身着|身穿|一袭|西装革履|礼服|婚纱|睡衣|家居服|白大褂|警服|军装|校服|汉服|古装|龙袍|皮衣|皮夹克|风衣|大衣|卫衣|夹克|运动服|围裙)"
            _has_change = bool(re.search(_change_pat, seg_ct))
            if _sg_cur2 and not _has_change and int(_sg_cur2.get("idx") or 1) > 1:
                _cand_prev_shs = db.query(
                    "SELECT sh.* FROM shots sh JOIN script_segments sg ON sh.segment_id=sg.id WHERE sg.script_id=? AND sg.idx < ? AND sg.idx >= ? ORDER BY sg.idx DESC, sh.rowid ASC LIMIT 30",
                    (_sg_cur2.get("script_id"), int(_sg_cur2["idx"]), max(1, int(_sg_cur2["idx"]) - 12))
                ) or []
                _done_prev = False
                for _psh in _cand_prev_shs:
                    _ps_params = _shot_params(_psh)
                    _ps_cv = (_ps_params.get("charVariants") or {}).get(aid)
                    if _ps_cv is None:
                        continue  # 该前序 shot 尚未确定造型绑定，继续往前找已确定绑定的段
                    _prev_ri = resolve_shot_chr(_psh, a)
                    _pvid = _prev_ri.get("variant_id") or "base"
                    if _pvid == "base" or any(v.get("id") == _pvid for v in variants):
                        chosen_id = _pvid
                        cv[aid] = "auto"
                        auto_pick[aid] = chosen_id
                        auto_h[aid] = ch
                        changed = True
                        _done_prev = True
                        break
                if _done_prev:
                    continue
        except Exception:
            pass
        try:
            pp = db.get_setting("purposes", {}) or {}
            prov_id, mod_id = None, None
            for k in ("vprompt", "optimize", "write", "storyboard"):
                sel_cfg = (pp.get(k) or {}) if isinstance(pp, dict) else {}
                if sel_cfg.get("provider_id"):
                    prov_id, mod_id = sel_cfg.get("provider_id"), sel_cfg.get("model")
                    break
            provider, model = llm.resolve_llm(prov_id, mod_id) if prov_id else llm.resolve_llm()
            if provider and model:
                u_txt = (
                    f"请为下面这一小段剧情里的角色「{a.get('name') or ''}」选择最合适的一套服装造型参考。\n"
                    f"【本段场景与人物处境】\n场景/标题：{scene_txt[:260]}\n剧情正文：{seg_ct[:1100]}\n\n"
                    "【候选造型】\n" + "\n".join(cand_lines) + "\n\n"
                    + (f"\n【前序段落该角色正在使用的造型】{_prev_ctx_txt}（若属于同一场连续剧情、正文未写换装或时间跳跃，应保持造型连贯优先延续它）\n" if _prev_ctx_txt else "\n") +
                    "判断依据：结合当前发生的场合（正式宴会/居家/打斗/职场/户外等）、人物当前身体与精神状态（狼狈/受伤/醉酒/精致/整洁等）、以及该段明确写到的服装描写来选择。"
                    "若正文明确写了穿某套服装或明确换装，优先选与正文服装一致的候选；同一场景连续剧情且未写换装时优先延续前序造型（如延续落魄/醉酒造型，不要突然换成干净整齐衣服）；若人物处于醉酒、落魄、狼狈等特殊状态，优先选对应状态造型。\n"
                    "只输出 JSON，不要解释：{\"variant_id\":\"此处填候选 id 之一\"}"
                )
                out = await asyncio.wait_for(
                    llm.chat_once(provider, model, [{"role": "system", "content": "你是影视造型指导，只输出一行 JSON。"}, {"role": "user", "content": u_txt}],
                                  temperature=0.0, max_tokens=80, thinking="off"),
                    timeout=25,
                )
                m_j = re.search(r"\{[\s\S]*?\}", str(out or ""))
                if m_j:
                    jj = json.loads(m_j.group(0))
                    cand_vid = str(jj.get("variant_id") or "").strip()
                    if cand_vid in valid_ids:
                        chosen_id = cand_vid
        except Exception:
            chosen_id = ""
        if not chosen_id:
            chosen_id = auto_pick_variant_id(shot, variants, seg_text=seg_ct + "\n" + scene_txt)
        cv[aid] = "auto"
        auto_pick[aid] = chosen_id
        auto_h[aid] = ch
        changed = True
    if changed:
        p["charVariants"] = cv
        p["charVariantsAutoPick"] = auto_pick
        p["charVariantsAutoHash"] = auto_h
        db.execute("UPDATE shots SET params=? WHERE id=?", (json.dumps(p, ensure_ascii=False), shot["id"]))
    return {k: v for k, v in auto_pick.items() if k in img_ids}


def resolve_shot_chr(shot: dict, asset_row: dict, seg_text: str = ""):
    """返回本段该 CHR 角色实际生效的造型信息：
    {selected, variant_id ('base' 或变体id), label, prompt, path(图片相对路径), imageUrl, is_variant}
    """
    a = dict(asset_row or {})
    base_info = {
        "selected": "auto",
        "variant_id": "base",
        "label": "默认造型",
        "prompt": str(a.get("prompt") or ""),
        "path": str(a.get("path") or ""),
        "imageUrl": ("/media/" + str(a.get("path") or "")) if a.get("path") else "",
        "is_variant": False,
    }
    if (a.get("kind") or "").upper() != "CHR" or not a.get("id"):
        return base_info
    try:
        variants = list_variants(a["id"])
    except Exception:
        variants = []
    _ps = _shot_params(shot)
    _raw_cv = (_ps.get("charVariants") or {}).get(a["id"])
    sel = str(_raw_cv or "auto").strip() or "auto"
    _is_auto_mode = sel in ("auto", "自动")
    vid = sel
    if _is_auto_mode:
        _auto_pick = str((_ps.get("charVariantsAutoPick") or {}).get(a["id"]) or "").strip()
        if _auto_pick and (_auto_pick == "base" or any(v.get("id") == _auto_pick for v in variants)):
            vid = _auto_pick
        else:
            vid = auto_pick_variant_id(shot, variants, seg_text=seg_text)
    base_info["selected"] = "auto" if _is_auto_mode else sel
    if vid == "base" or not variants:
        return base_info
    chosen = next((v for v in variants if v.get("id") == vid), None)
    if not chosen:
        base_info["selected"] = "auto" if _is_auto_mode else sel
        return base_info
    img_rel = chosen.get("image_path") or base_info["path"]
    return {
        "selected": "auto" if _is_auto_mode else sel,
        "variant_id": chosen["id"],
        "label": chosen["label"],
        "prompt": chosen.get("prompt") or base_info["prompt"],
        "path": img_rel,
        "imageUrl": ("/media/" + img_rel) if img_rel else "",
        "is_variant": True,
    }


def apply_variant_to_asset(shot: dict, asset_row: dict, seg_text: str = "") -> dict:
    """给 LLM 提示词构造用：若本段该 CHR 角色用了非 base 变体，返回替换了 prompt（和专属参考图 path）的资产字典副本。"""
    a = dict(asset_row or {})
    if (a.get("kind") or "").upper() != "CHR":
        return a
    info = resolve_shot_chr(shot, a, seg_text=seg_text)
    if info.get("variant_id") != "base" and info.get("prompt"):
        a["prompt"] = info["prompt"]
        if info.get("path"):
            a["path"] = info["path"]
        a["_variant_label"] = info["label"]
        a["_variant_id"] = info["variant_id"]
        # 同步替换 meta.desc，避免旧造型的「破脏/酒意」等剧情描述再次拼进提示词
        try:
            m = db.jload(a.get("meta"), {}) if isinstance(a.get("meta"), str) else dict(a.get("meta") or {})
            m = m if isinstance(m, dict) else {}
            m["desc"] = info["prompt"]
            a["meta"] = m
        except Exception:
            pass
    return a


def variant_path_override(shot: dict, aid: str) -> str:
    """给 _image_refs（出片参考图路径）用：返回本段该角色生效变体的参考图相对路径（base 或异常返回 ''）。"""
    try:
        if (aid or "") not in list((_shot_params(shot).get("charVariants") or {}).keys()) and not _has_variants(aid):
            return ""
        row = db.one("SELECT id,name,kind,prompt,path FROM assets WHERE id=?", (aid,))
        if not row or (row.get("kind") or "").upper() != "CHR":
            return ""
        info = resolve_shot_chr(shot, row)
        if info.get("variant_id") != "base" and info.get("path"):
            return info["path"]
    except Exception:
        pass
    return ""


def _has_variants(aid: str) -> bool:
    try:
        ensure_table()
        r = db.one("SELECT id FROM asset_variants WHERE parent_id=? LIMIT 1", (aid,))
        return bool(r)
    except Exception:
        return False


# ---------------- 变体专属参考图生成（复用本机 comfy.txt2img / API 出图） ----------------
async def _run_variant_image(tid: str, vid: str, aid: str, pid: str, prompt: str, opts: dict, user_prompt: str = "", ref_rel: str = ""):
    """生成造型变体参考图：优先用本机 Qwen 图编辑工作流（传母版参考图，保人脸换装）；失败回退 img2img / txt2img。"""
    import time as _t
    from .workflows import run_workflow as _run_wf
    err1 = ""
    ref_url = ("/media/" + ref_rel) if ref_rel and not ref_rel.startswith("/media/") else (ref_rel or "")
    try:
        async with _IMG_SEM:
            update_task(tid, status="running", progress=10)
            from . import prompt_format as _pf_cv
            edit_prompt = (
                "严格保持参考图中人物的脸部五官、脸型、骨相、肤色与人物身份完全不变（四个视图必须是同一个人的脸，不换人、不整容）；"
                "仅按照下面的造型要求改变人物的服装、配饰、布料新旧破损/污渍褶皱状态，以及造型要求中明确提到的发型或神态：\n"
                + (user_prompt or prompt) + "\n"
                + _pf_cv.CHR_FOUR_VIEW_PROMPT
            )
            wf_id = str(opts.get("workflow_id") or "cinecore-qwen-turbo-edit")
            params = {"prompt": edit_prompt, "images": [ref_url] if ref_url else [], "seed": int(_t.time()) % 2000000000}
            await _run_wf(tid, wf_id, pid, params, raise_on_error=True)
            trow = db.one("SELECT status, result FROM tasks WHERE id=?", (tid,)) or {}
            if trow.get("status") != "done":
                raise RuntimeError("编辑工作流未成功完成")
            res_j = db.jload(trow.get("result"), {}) or {}
            assets_out = res_j.get("assets") or []
            url0 = str((assets_out[0] or {}).get("url") or "") if assets_out else ""
            if not url0.startswith("/media/"):
                raise RuntimeError("编辑工作流未返回图片文件")
            rel = url0[len("/media/"):]
            now = int(time.time() * 1000)
            db.execute("UPDATE asset_variants SET image_path=?, updated_at=? WHERE id=?", (rel, now, vid))
            update_task(tid, status="done", progress=100, result=json.dumps({"variant_id": vid, "asset_id": aid, "path": rel, "model": wf_id, "keep_face": True}, ensure_ascii=False))
            return
    except asyncio.CancelledError:
        update_task(tid, status="cancelled", error="已手动停止")
        return
    except Exception as e:
        err1 = str(e)[:240]
    # 兜底：本机 img2img 以参考图为底中等重绘保脸，再不行 txt2img
    try:
        from . import config as _cfg2
        a = db.one("SELECT meta FROM assets WHERE id=?", (aid,)) or {}
        w, h = dims_for_aspect(opts.get("aspect") or "3:4")
        neg = opts.get("negative") or negative_prompts(kind="CHR")
        from . import prompt_format as _pf_fb
        if _pf_fb.CHR_FOUR_VIEW_PROMPT not in prompt:
            prompt = prompt + "，" + _pf_fb.CHR_FOUR_VIEW_PROMPT
        img_bytes = None
        if ref_rel:
            fp = os.path.join(str(_cfg2.ASSET_DIR), ref_rel)
            if os.path.isfile(fp):
                with open(fp, "rb") as f:
                    raw_b = f.read()
                img_bytes = await comfy.img2img(prompt, negative=neg, image_bytes=raw_b, width=w, height=h, denoise=0.58)
        if not img_bytes:
            img_bytes = await comfy.txt2img(prompt, negative=neg, width=w, height=h)
        rel = os.path.join(pid or "common", f"chrvar_{aid}_{vid}_{int(time.time())}.png")
        full = os.path.join(str(ASSET_DIR), rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "wb") as f:
            f.write(img_bytes)
        now = int(time.time() * 1000)
        db.execute("UPDATE asset_variants SET image_path=?, updated_at=? WHERE id=?", (rel, now, vid))
        update_task(tid, status="done", progress=100, result=json.dumps({"variant_id": vid, "asset_id": aid, "path": rel, "fallback": True, "first_err": err1[:120]}, ensure_ascii=False))
    except Exception as e2:
        update_task(tid, status="failed", error=(err1 + " | 兜底失败：" + str(e2))[:400])


# ---------------- 路由 ----------------
@router.get("/assets/{aid}/variants")
async def api_list_variants(aid: str):
    row = db.one("SELECT id,name,kind,prompt,path FROM assets WHERE id=?", (aid,))
    if not row:
        raise HTTPException(404, "角色资产不存在")
    items = list_variants(aid)
    base = {
        "id": "base",
        "label": "默认造型",
        "prompt": row.get("prompt") or "",
        "imageUrl": ("/media/" + row.get("path")) if row.get("path") else "",
    }
    return {"ok": True, "asset_id": aid, "name": row.get("name"), "base": base, "items": items}


@router.post("/assets/{aid}/variants")
async def api_create_variant(aid: str, body: dict = None):
    b = body or {}
    row = db.one("SELECT id,project_id,kind,name FROM assets WHERE id=?", (aid,))
    if not row:
        raise HTTPException(404, "角色资产不存在")
    label = str(b.get("label") or "").strip()
    if not label:
        raise HTTPException(400, "变体名称不能为空")
    ensure_table()
    vid = uuid.uuid4().hex[:12]
    now = int(time.time() * 1000)
    kw = b.get("keywords") or []
    if isinstance(kw, str):
        kw = [x for x in re.split(r"[，,、\s]+", kw) if x]
    if not kw:
        kw = auto_keywords(label, b.get("prompt") or "")
    db.execute(
        "INSERT INTO asset_variants(id,project_id,parent_id,label,prompt,keywords,image_path,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)",
        (vid, row.get("project_id") or "", aid, label, str(b.get("prompt") or "").strip(), json.dumps(kw, ensure_ascii=False), str(b.get("image_path") or "").strip(), now, now),
    )
    return {"ok": True, "item": get_variant(vid)}


@router.patch("/asset-variants/{vid}")
async def api_update_variant(vid: str, body: dict = None):
    b = body or {}
    cur = get_variant(vid)
    if not cur:
        raise HTTPException(404, "变体不存在")
    label = str(b.get("label", cur["label"]) or cur["label"]).strip()
    prompt = str(b.get("prompt", cur["prompt"]) if b.get("prompt") is not None else cur["prompt"])
    kw = b.get("keywords", cur["keywords"])
    if isinstance(kw, str):
        kw = [x for x in re.split(r"[，,、\s]+", kw) if x]
    ip = str(b.get("image_path", cur["image_path"]) if b.get("image_path") is not None else cur["image_path"]).strip()
    now = int(time.time() * 1000)
    db.execute("UPDATE asset_variants SET label=?,prompt=?,keywords=?,image_path=?,updated_at=? WHERE id=?",
               (label, prompt.strip(), json.dumps(kw or [], ensure_ascii=False), ip, now, vid))
    return {"ok": True, "item": get_variant(vid)}


@router.delete("/asset-variants/{vid}")
async def api_delete_variant(vid: str):
    cur = get_variant(vid)
    if not cur:
        return {"ok": True}
    db.execute("DELETE FROM asset_variants WHERE id=?", (vid,))
    # 清理引用该变体的段落 charVariants（置为 auto 自动）
    try:
        rows = db.query("SELECT id,params FROM shots WHERE project_id=? AND params LIKE ?", (cur["project_id"], f"%{vid}%")) or []
        for r in rows:
            p = db.jload(r.get("params"), {}) or {}
            cv = p.get("charVariants") or {}
            changed = False
            for k, v in list(cv.items()):
                if v == vid:
                    cv[k] = "auto"
                    changed = True
            if changed:
                p["charVariants"] = cv
                db.execute("UPDATE shots SET params=? WHERE id=?", (json.dumps(p, ensure_ascii=False), r["id"]))
    except Exception:
        pass
    return {"ok": True}


@router.post("/asset-variants/{vid}/generate-image")
async def api_gen_variant_image(vid: str, body: dict = None):
    b = body or {}
    cur = get_variant(vid)
    if not cur:
        raise HTTPException(404, "变体不存在")
    a = db.one("SELECT id,name,kind,prompt,path,meta FROM assets WHERE id=?", (cur["parent_id"],)) or {}
    user_prompt = (cur.get("prompt") or "").strip()
    if not user_prompt:
        raise HTTPException(400, "请先填写该造型的服装与外观文字描述")
    # 参考人脸底图：优先使用请求指定 ref_image_path（例如基于某造型继续改），默认取当前母版图；母版无图时取第一个有图的变体
    ref_rel = str(b.get("ref_image_path") or "").strip() or str(a.get("path") or "").strip()
    if not ref_rel:
        for _vv in list_variants(cur["parent_id"]):
            if _vv.get("image_path"):
                ref_rel = _vv["image_path"]
                break
    full_prompt = user_prompt + "，标准角色四视图设定参考图，纯色浅灰背景，无文字"
    meta = db.jload(a.get("meta"), {}) or {}
    aspect = str(b.get("aspect") or meta.get("aspect") or "16:9")
    if aspect not in ("16:9", "21:9", "4:3"):
        aspect = "16:9"
    tid = create_task(cur["project_id"], "image", {"asset_id": cur["parent_id"], "variant_id": vid, "name": f"{a.get('name') or '角色'}·{cur['label']}", "prompt": full_prompt[:80]})
    from . import prompt_format as _pf_vn
    _neg_v = str(b.get("negative") or meta.get("negative") or "").strip()
    _neg_v = (_neg_v + ", " if _neg_v else "") + _pf_vn.CHR_FOUR_VIEW_NEGATIVE
    opts = {"aspect": aspect, "negative": _neg_v, "mode": b.get("mode") or "", "provider_id": b.get("provider_id"), "model": b.get("model")}
    asyncio.create_task(_run_variant_image(tid, vid, cur["parent_id"], cur["project_id"], full_prompt, opts, user_prompt=user_prompt, ref_rel=ref_rel))
    return {"ok": True, "task_id": tid}


@router.get("/shots/{sid}/char-variants")
async def api_shot_char_variants(sid: str):
    shot = db.one("SELECT id,project_id,title,description,segment_id,slots,params FROM shots WHERE id=?", (sid,))
    if not shot:
        raise HTTPException(404, "段落不存在")
    slots = db.jload(shot.get("slots"), {}) or {}
    img_ids = slots.get("img") or []
    seen = set()
    out = []
    for aid in img_ids:
        if not aid or aid in seen:
            continue
        seen.add(aid)
        row = db.one("SELECT id,name,kind,prompt,path FROM assets WHERE id=?", (aid,))
        if not row or (row.get("kind") or "").upper() != "CHR":
            continue
        variants = list_variants(aid)
        if not variants:
            continue
        info = resolve_shot_chr(shot, row)
        options = [{"id": "auto", "label": "自动匹配"}, {"id": "base", "label": "默认造型"}] + [{"id": v["id"], "label": v["label"]} for v in variants]
        out.append({
            "asset_id": aid,
            "name": row.get("name"),
            "selected": info["selected"],
            "variant_id": info["variant_id"],
            "label": info["label"],
            "imageUrl": info["imageUrl"],
            "variants": options,
        })
    return {"ok": True, "items": out}


@router.post("/shots/{sid}/char-variants")
async def api_set_shot_char_variant(sid: str, body: dict = None):
    b = body or {}
    aid = str(b.get("asset_id") or "").strip()
    vid = str(b.get("variant_id") or "auto").strip() or "auto"
    if not aid:
        raise HTTPException(400, "缺少角色 asset_id")
    shot = db.one("SELECT id,params FROM shots WHERE id=?", (sid,))
    if not shot:
        raise HTTPException(404, "段落不存在")
    p = db.jload(shot.get("params"), {}) or {}
    cv = p.get("charVariants") or {}
    cv[aid] = vid
    p["charVariants"] = cv
    if vid == "auto":
        _ah = p.get("charVariantsAutoHash") or {}
        _ah.pop(aid, None)
        p["charVariantsAutoHash"] = _ah
        _ap = p.get("charVariantsAutoPick") or {}
        _ap.pop(aid, None)
        p["charVariantsAutoPick"] = _ap
    db.execute("UPDATE shots SET params=? WHERE id=?", (json.dumps(p, ensure_ascii=False), sid))
    return {"ok": True, "charVariants": cv}


@router.post("/asset-variants/{vid}/upload-image")
async def api_upload_variant_image(vid: str, file: UploadFile = File(...)):
    cur = get_variant(vid)
    if not cur:
        raise HTTPException(404, "变体不存在")
    raw = await file.read()
    if not raw:
        raise HTTPException(400, "上传文件为空")
    ext = os.path.splitext(file.filename or "")[1].lower().lstrip(".") or "png"
    if ext not in ("png", "jpg", "jpeg", "webp"):
        ext = "png"
    rel = os.path.join(cur["project_id"] or "common", f"chrvar_upload_{vid}_{int(time.time())}.{ext}")
    full = os.path.join(str(ASSET_DIR), rel)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "wb") as f:
        f.write(raw)
    now = int(time.time() * 1000)
    db.execute("UPDATE asset_variants SET image_path=?, updated_at=? WHERE id=?", (rel, now, vid))
    return {"ok": True, "item": get_variant(vid)}

