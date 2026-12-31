"""上传相关路由（剧本文件 / 画布图片 / 清理）。"""
import asyncio, base64, io, os, re, shutil, time, uuid
from typing import Optional  # noqa: F401

from fastapi import APIRouter, File, HTTPException, Request, UploadFile

from .. import assets_lib, config as cfg, db  # noqa: F401

router = APIRouter()


# ---------------- script document upload ----------------
@router.post("/api/uploads/script")
async def upload_script_file(file: UploadFile = File(...)):
    from ..doc_text import _extract_docx_text, _extract_doc_text
    from ..ep_split import split_episodes_by_headings
    raw = await file.read()
    if len(raw) > 12 * 1024 * 1024:
        raise HTTPException(400, "文件过大（最大 12MB）")
    name = file.filename or "script.txt"
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else "txt"
    text = ""
    if ext == "docx":
        try:
            text = _extract_docx_text(raw)
        except Exception as e:
            raise HTTPException(400, "DOCX 解析失败：" + str(e)[:80])
    elif ext == "doc":
        try:
            text = _extract_doc_text(raw)
        except Exception as e:
            raise HTTPException(400, "旧版 .doc 解析失败（" + str(e)[:60] + "），可在 Word/WPS 中另存为 .docx 或 .txt 后导入")
    elif ext in ("txt", "md", "markdown", "text", "fountain", "json"):
        for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk", "utf-16"):
            try:
                text = raw.decode(enc)
                break
            except Exception:
                continue
    else:
        raise HTTPException(400, "仅支持 TXT / MD / DOC / DOCX 等文本剧本")
    text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        raise HTTPException(400, "文件内容为空")
    title = os.path.splitext(os.path.basename(name))[0][:60] or "导入剧本"
    from ..ep_split import separate_body_and_appendix
    eps = split_episodes_by_headings(text)
    pre_eps = [e for e in eps if e.get("num") == "0"]
    non_pre = [e for e in eps if e.get("num") != "0"]
    body_non_pre, app_non_pre = separate_body_and_appendix(non_pre)
    ep_out = [{"title": e["title"], "content": e["content"]} for e in eps]
    body_out = [{"title": e["title"], "content": e["content"]} for e in (pre_eps + body_non_pre)]
    return {
        "title": title, "content": text[:500000], "chars": len(text), "filename": name,
        "episodes": ep_out, "episode_count": len(ep_out),
        "body_episodes": body_out, "has_appendix": len(app_non_pre) >= 2,
        "appendix_count": len(app_non_pre),
    }


UPLOAD_DIR = os.path.join(cfg.ASSET_DIR, "uploads")
UPLOAD_TRASH_DIR = os.path.join(cfg.DATA_DIR, "trash", "uploads")
UPLOAD_TRASH_DAYS = 30
_UPLOAD_REF_RE = re.compile(r"uploads/([A-Za-z0-9_.\-]+)")


def _upload_refs():
    """服务端全库扫描：扫描所有表的文本字段（画布节点 JSON / 素材 / 分镜 / 成片 / 配置等），
    收集仍被引用的 uploads 文件名。清理时不再信任前端传来的 keep 列表。"""
    refs = set()
    try:
        tables = db.query("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'") or []
    except Exception:
        return refs
    for t in tables:
        try:
            rows = db.query('SELECT * FROM "%s"' % str(t["name"]).replace('"', '""'))
        except Exception:
            continue
        for row in rows or []:
            for v in row.values():
                if isinstance(v, str) and "uploads/" in v:
                    for m in _UPLOAD_REF_RE.findall(v):
                        refs.add(m)
    return refs


def _purge_upload_trash():
    """回收目录里的待删上传文件保留 UPLOAD_TRASH_DAYS 天，过期后真正删除。"""
    if not os.path.isdir(UPLOAD_TRASH_DIR):
        return
    cutoff = time.time() - UPLOAD_TRASH_DAYS * 86400
    for fn in os.listdir(UPLOAD_TRASH_DIR):
        fp = os.path.join(UPLOAD_TRASH_DIR, fn)
        try:
            if os.path.isfile(fp) and os.path.getmtime(fp) < cutoff:
                os.remove(fp)
        except Exception:
            pass


@router.post("/api/uploads/image")
async def canvas_upload_image(req: Request):
    b = await req.json()
    s = b.get("data") or ""
    if len(s) > 17 * 1024 * 1024:
        raise HTTPException(413, "图片过大（最大约 12MB）")
    mm = re.match(r"^data:image/([a-zA-Z0-9+.-]+);base64,(.+)$", s, re.S)
    if not mm:
        raise HTTPException(400, "无效的图片数据")
    mime, b64 = mm.group(1).lower(), mm.group(2)
    try:
        raw = base64.b64decode(b64)
    except Exception:
        raise HTTPException(400, "图片解码失败")
    if len(raw) > 12 * 1024 * 1024:
        raise HTTPException(413, "图片过大（最大 12MB）")
    ext = {"jpeg": "jpg", "jpg": "jpg", "png": "png", "webp": "webp", "gif": "gif"}.get(mime, "jpg")
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    fn = "u_%d_%s.%s" % (int(time.time() * 1000), uuid.uuid4().hex[:6], ext)
    with open(os.path.join(UPLOAD_DIR, fn), "wb") as f:
        f.write(raw)
    return {"url": "/media/uploads/" + fn, "name": b.get("name") or fn, "size": len(raw)}


@router.post("/api/uploads/model")
async def canvas_upload_model(file: UploadFile = File(...)):
    """3D 导演台：上传 GLB / GLTF 模型（最大 80MB），存入 /media/uploads/。"""
    raw = await file.read()
    if len(raw) > 80 * 1024 * 1024:
        raise HTTPException(413, "模型过大（最大 80MB）")
    name = file.filename or "model.glb"
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in ("glb", "gltf"):
        raise HTTPException(400, "仅支持 .glb / .gltf 模型文件")
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    fn = "m_%d_%s.%s" % (int(time.time() * 1000), uuid.uuid4().hex[:6], ext)
    with open(os.path.join(UPLOAD_DIR, fn), "wb") as f:
        f.write(raw)
    return {"url": "/media/uploads/" + fn, "name": os.path.splitext(os.path.basename(name))[0], "size": len(raw)}


@router.post("/api/uploads/cleanup")
async def canvas_uploads_cleanup(req: Request):
    """清理未引用的上传文件：服务端扫描全库引用为准（前端 keep 仅作补充）；
    不再直接物理删除，而是移入 data/trash/uploads/ 回收目录保留 30 天。"""
    b = {}
    try:
        b = await req.json()
    except Exception:
        pass
    keep = set()
    if isinstance(b, dict):
        for u in (b.get("keep") or []):
            if isinstance(u, str) and "/media/uploads/" in u:
                keep.add(u.split("/media/uploads/")[-1].split("?")[0])
    refs = await asyncio.to_thread(_upload_refs)
    protected = refs | keep
    try:
        _purge_upload_trash()
    except Exception:
        pass
    moved = 0
    try:
        os.makedirs(UPLOAD_DIR, exist_ok=True)
        os.makedirs(UPLOAD_TRASH_DIR, exist_ok=True)
        for fn in os.listdir(UPLOAD_DIR):
            fp = os.path.join(UPLOAD_DIR, fn)
            if not os.path.isfile(fp) or fn in protected:
                continue
            try:
                dst = os.path.join(UPLOAD_TRASH_DIR, fn)
                if os.path.exists(dst):
                    dst = os.path.join(UPLOAD_TRASH_DIR, "%d_%s" % (int(time.time() * 1000), fn))
                shutil.move(fp, dst)
                moved += 1
            except Exception:
                pass
    except Exception:
        pass
    return {"ok": True, "removed": moved, "quarantined": moved, "referenced": len(refs),
            "trash_keep_days": UPLOAD_TRASH_DAYS}


