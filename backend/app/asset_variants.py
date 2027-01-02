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

from fastapi import APIRouter, HTTPException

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
    sel = str((_shot_params(shot).get("charVariants") or {}).get(a["id"]) or "auto").strip() or "auto"
    vid = sel
    if sel in ("auto", "自动"):
        vid = auto_pick_variant_id(shot, variants, seg_text=seg_text)
    if vid == "base" or not variants:
        base_info["selected"] = sel
        return base_info
    chosen = next((v for v in variants if v.get("id") == vid), None)
    if not chosen:
        base_info["selected"] = sel
        return base_info
    # 变体提示词作为该角色外观描述；参考图有专属图则用专属图，没有则回退母版图（文字以变体服装为准）
    img_rel = chosen.get("image_path") or base_info["path"]
    return {
        "selected": sel,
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
async def _run_variant_image(tid: str, vid: str, aid: str, pid: str, prompt: str, opts: dict):
    try:
        from .routers import images as images_router
        async with _IMG_SEM:
            update_task(tid, status="running", progress=10)
            w, h = dims_for_aspect(opts.get("aspect") or "3:4")
            opts = {**opts, "width": w, "height": h, "size": f"{w}x{h}"}
            provider, model = llm.resolve_image(opts.get("provider_id"), opts.get("model"))
            comfy_cfg = db.get_setting("comfyui", {}) or {}
            use_api = opts.get("mode") == "api" or (opts.get("mode") != "local" and bool(provider and model))
            if use_api:
                from .routers import images as ir
                img_bytes, ext = await ir._api_image(provider, model, prompt, opts, [])
                used = "api:" + str(model)
            else:
                if not comfy_cfg.get("enabled", True):
                    raise RuntimeError("本机 ComfyUI 未启用，无法生成变体参考图")
                img_bytes = await comfy.txt2img(prompt, negative=opts.get("negative") or negative_prompts(kind="CHR"), width=w, height=h)
                ext = "png"
                used = "comfyui"
            update_task(tid, progress=80)
            ensure_table()
            rel = os.path.join(pid or "common", f"chrvar_{aid}_{vid}_{int(time.time())}.{ext}")
            full = os.path.join(str(ASSET_DIR), rel)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "wb") as f:
                f.write(img_bytes)
            now = int(time.time() * 1000)
            db.execute("UPDATE asset_variants SET image_path=?, updated_at=? WHERE id=?", (rel, now, vid))
            update_task(tid, status="done", progress=100, result=json.dumps({"variant_id": vid, "asset_id": aid, "path": rel, "model": used}, ensure_ascii=False))
    except Exception as e:
        update_task(tid, status="failed", error=str(e)[:300])
        raise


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
    a = db.one("SELECT id,name,kind,prompt,meta FROM assets WHERE id=?", (cur["parent_id"],)) or {}
    base_prompt = cur.get("prompt") or a.get("prompt") or ""
    # 角色参考图统一白底/中性灰背景、干净柔光、全身正面立绘，避免场景光效污染服装辨识度
    full_prompt = base_prompt + "，角色造型参考图，单人全身正面站姿，纯中性浅灰背景，均匀柔和棚拍光，无场景环境光，画面清晰无文字"
    meta = db.jload(a.get("meta"), {}) or {}
    aspect = str(b.get("aspect") or meta.get("aspect") or "3:4")
    if aspect not in ("3:4", "16:9", "9:16", "1:1", "4:3"):
        aspect = "3:4"
    tid = create_task(cur["project_id"], "image", {"asset_id": cur["parent_id"], "variant_id": vid, "name": f"{a.get('name') or '角色'}·{cur['label']}", "prompt": full_prompt[:80]})
    opts = {"aspect": aspect, "negative": b.get("negative") or meta.get("negative") or "", "mode": b.get("mode") or "", "provider_id": b.get("provider_id"), "model": b.get("model")}
    asyncio.create_task(_run_variant_image(tid, vid, cur["parent_id"], cur["project_id"], full_prompt, opts))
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
    db.execute("UPDATE shots SET params=? WHERE id=?", (json.dumps(p, ensure_ascii=False), sid))
    return {"ok": True, "charVariants": cv}
