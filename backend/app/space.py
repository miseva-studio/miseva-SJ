"""存储空间：统计 / 扫描可清理项 / 安全清理（孤儿文件、临时文件、缩略图缓存）。

安全约束：只清理 data/assets 与 data/thumbs 内的文件；不碰数据库、备份、字体；
孤儿文件必须不在 assets 表、不在 shot_takes.file、且不是刚生成（10 分钟内）的文件。
"""
import json as _json
import os
import re
import shutil
import time
from urllib.parse import unquote

from . import config as cfg, db

ASSET_DIR = os.path.realpath(cfg.ASSET_DIR)
THUMB_DIR = os.path.realpath(os.path.join(cfg.DATA_DIR, "thumbs"))
BACKUP_DIR = os.path.realpath(os.path.join(cfg.DATA_DIR, "backups"))
_TMP_RE = re.compile(r"(\.tmp(\.jpg)?|\.part|~)$", re.I)
_ORPHAN_GRACE_SEC = 86400   # 孤儿文件：24 小时内新生成文件绝不判定为孤儿
_TMP_GRACE_SEC = 1800       # 临时文件：30 分钟内（可能正在写入）绝不清理

# 硬保护目录（data/assets 下的一级目录）：APP 安装包、用户上传原件、公共演示素材等，绝不参与孤儿/临时扫描
PROTECTED_DIRS = {
    "mobile": "手机 APP 安装包与更新配置（miseva-latest.apk / version.json）",
    "uploads": "用户手动上传的原图与原文件",
    "creator_inputs": "创作者上传的参考输入素材",
    "common": "公共 / 演示 / 预设默认素材目录",
    "library": "公共素材库目录",
    "models3d": "3D 导演台模型资产目录",
    "fonts": "字体与排版资源目录",
}
# 孤儿清理只针对常见图片/音视频衍生媒体格式；APK/压缩包/文档/模型/工程配置等格式一律不列为孤儿
ORPHAN_EXTS = {
    ".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp",
    ".mp4", ".mov", ".webm", ".m4v", ".mp3", ".wav", ".flac", ".ogg", ".m4a",
}


def _in_protected_dir(fp):
    try:
        rp = os.path.realpath(fp)
        rel = os.path.relpath(rp, ASSET_DIR).replace("\\", "/")
        if rel.startswith(".."):
            return False
        parts = rel.split("/")
        return len(parts) > 1 and parts[0].lower() in PROTECTED_DIRS
    except Exception:
        return False


def _dir_size(path, limit=None):
    total = 0
    try:
        for cur, dirs, files in os.walk(path):
            for fn in files:
                try:
                    total += os.path.getsize(os.path.join(cur, fn))
                except Exception:
                    pass
    except Exception:
        pass
    return total


def _top_sizes():
    out = []
    try:
        for fn in os.listdir(db.DATA_DIR):
            fp = os.path.join(db.DATA_DIR, fn)
            try:
                if os.path.isdir(fp):
                    out.append({"name": fn, "kind": "dir", "bytes": _dir_size(fp)})
                elif os.path.isfile(fp):
                    out.append({"name": fn, "kind": "file", "bytes": os.path.getsize(fp)})
            except Exception:
                pass
    except Exception:
        pass
    out.sort(key=lambda x: x.get("bytes") or 0, reverse=True)
    return out


def status():
    du = None
    try:
        du = shutil.disk_usage(db.DATA_DIR)
    except Exception:
        pass
    return {
        "data_dir": db.DATA_DIR,
        "asset_dir": ASSET_DIR,
        "total_bytes": _dir_size(db.DATA_DIR),
        "tops": _top_sizes()[:14],
        "disk": ({"total": du.total, "used": du.used, "free": du.free} if du else None),
    }


def _registered_paths():
    """已登记 / 被引用的文件相对路径集合（相对 ASSET_DIR）。"""
    reg = set()
    def norm(p):
        s = str(p or "").strip().replace("\\", "/").lstrip("/")
        if s.startswith("/media/"):
            s = s[len("/media/"):]
        return s
    try:
        for r in db.query("SELECT path FROM assets") or []:
            p = norm(r.get("path"))
            if p:
                reg.add(p)
    except Exception:
        pass
    try:
        for r in db.query("SELECT file, url FROM shot_takes") or []:
            for v in (r.get("file"), r.get("url")):
                s = str(v or "").strip()
                if not s:
                    continue
                if os.path.isabs(s):
                    try:
                        rp = os.path.realpath(s)
                        if rp.startswith(ASSET_DIR + os.sep):
                            reg.add(os.path.relpath(rp, ASSET_DIR).replace("\\", "/"))
                    except Exception:
                        pass
                else:
                    reg.add(norm(s))
    except Exception:
        pass
    try:
        for r in db.query("SELECT slots FROM shots") or []:
            import json
            sl = json.loads(r.get("slots") or "{}") if isinstance(r.get("slots"), str) else (r.get("slots") or {})
            ids = []
            if isinstance(sl, dict):
                for k in ("img", "aud", "vid"):
                    ids.extend([x for x in (sl.get(k) or []) if x])
            if ids:
                q = ",".join("?" for _ in ids)
                for a in db.query("SELECT path FROM assets WHERE id IN (%s)" % q, tuple(ids)) or []:
                    p = norm(a.get("path"))
                    if p:
                        reg.add(p)
    except Exception:
        pass
    return reg


_REF_PATH_RE = re.compile(r"(?:/media/|/api/media/|assets/)([A-Za-z0-9_\-./%\u4e00-\u9fff]+)")
_EXT_TOKEN_RE = re.compile(r"[A-Za-z0-9_\-]+\.[A-Za-z0-9]{2,5}\b")


def _full_reference_set():
    """全量引用核算（服务端）：扫描数据库所有表的全部字段（含 JSON 递归），
    提取素材/分镜/关键帧/画布/项目/剧本等任何位置的路径、文件名与素材 ID 引用。

    返回 (relative_to_ASSET_DIR_paths, basenames)。
    设计原则：宁可多保护，不可误删——“无法确定是否被引用”的文件一律保留。
    """
    rels, names, ids = set(), set(), set()

    def _norm_rel(p):
        s = unquote(str(p or "").strip().replace("\\", "/"))
        s = re.sub(r"^[a-zA-Z][a-zA-Z0-9+.-]*://[^/]+", "", s)
        for pref in ("/media/", "media/", "/api/media/", "api/media/"):
            if s.startswith(pref):
                s = s[len(pref):]
        if s.startswith("/"):
            if s.startswith(ASSET_DIR + "/"):
                s = s[len(ASSET_DIR) + 1:]
            elif "/assets/" in s:
                s = s.split("/assets/", 1)[1]
            else:
                try:
                    rp = os.path.realpath(s)
                    if rp.startswith(ASSET_DIR + os.sep):
                        s = os.path.relpath(rp, ASSET_DIR).replace("\\", "/")
                    else:
                        s = s.lstrip("/")
                except Exception:
                    s = s.lstrip("/")
        elif s.startswith("assets/"):
            s = s[len("assets/"):]
        return s.strip("/")

    def _add_path(p):
        s = _norm_rel(p)
        if not s:
            return
        rels.add(s)
        names.add(s.rsplit("/", 1)[-1])

    def _walk(v, depth=0):
        if depth > 14:
            return
        if isinstance(v, str):
            if not v or len(v) > 2_000_000:
                return
            s = v.strip()
            if not s:
                return
            if len(s) >= 2 and s[0] in "[{" and s[-1] in "]}":
                try:
                    _walk(_json.loads(s), depth + 1)
                    return
                except Exception:
                    pass
            low = s.lower()
            if "/media/" in low or "assets/" in low or ASSET_DIR.lower() in low:
                for m in _REF_PATH_RE.findall(s):
                    _add_path(m)
            for m in re.findall(r"/api/media/asset/([A-Za-z0-9_\-]+)", s):
                ids.add(m)
            for m in _EXT_TOKEN_RE.findall(s):
                names.add(m)
            for m in re.findall(r"\b[a-f0-9]{12}\b", s):
                ids.add(m)
        elif isinstance(v, dict):
            for k, val in v.items():
                kk = str(k or "").lower()
                if isinstance(val, str) and "asset" in kk and 0 < len(val) <= 64 and re.match(r"^[A-Za-z0-9_\-]+$", val):
                    ids.add(val)
                _walk(val, depth + 1)
        elif isinstance(v, (list, tuple)):
            for x in v:
                _walk(x, depth + 1)

    # 1) assets 表：路径 + 素材 ID
    try:
        for r in db.query("SELECT id, path FROM assets") or []:
            if r.get("id"):
                ids.add(str(r["id"]))
            if r.get("path"):
                _add_path(r["path"])
    except Exception:
        pass
    # 2) 全库所有表递归提取（画布 nodes、分镜 params、剧本、项目、快照、团队等全部覆盖）
    try:
        tables = [r.get("name") for r in (db.query("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'") or [])]
    except Exception:
        tables = []
    for t in tables:
        if not t:
            continue
        try:
            rows = db.query('SELECT * FROM "%s"' % str(t).replace('"', ''))
        except Exception:
            continue
        for r in rows or []:
            vals = r.values() if isinstance(r, dict) else r
            for v in vals:
                _walk(v)
    # 3) 被引用的素材 ID → 路径映射
    if ids:
        idl = list(ids)
        for i in range(0, len(idl), 400):
            chunk = idl[i:i + 400]
            q = ",".join("?" for _ in chunk)
            try:
                for a in db.query("SELECT path FROM assets WHERE id IN (%s)" % q, tuple(chunk)) or []:
                    if a.get("path"):
                        _add_path(a["path"])
            except Exception:
                pass
    # 4) 采用成片 / 缩略图等显式文件字段
    try:
        for r in db.query("SELECT file, url FROM shot_takes") or []:
            for v in (r.get("file"), r.get("url")):
                if v:
                    _add_path(v)
    except Exception:
        pass
    return rels, names


def scan():
    """扫描可清理项（只读）。返回 candidates: [{rel, kind, bytes, reason}]。"""
    now = time.time()
    cands = []
    seen = set()
    reg, ref_names = _full_reference_set()

    def add(base, fp, kind, reason):
        try:
            rp = os.path.realpath(fp)
        except Exception:
            return
        if not os.path.isfile(rp):
            return
        try:
            st = os.stat(rp)
        except Exception:
            return
        rel = os.path.relpath(rp, os.path.realpath(db.DATA_DIR)).replace("\\", "/")
        if rel in seen:
            return
        seen.add(rel)
        cands.append({"rel": rel, "kind": kind, "bytes": int(st.st_size), "reason": reason,
                      "mtime": int(st.st_mtime * 1000)})

    # 1) assets 下的临时文件 + 孤儿文件（跳过保护目录）
    if os.path.isdir(ASSET_DIR):
        for cur, dirs, files in os.walk(ASSET_DIR):
            # 剪枝：不进入保护目录子树
            dirs[:] = [d for d in dirs if not (cur == ASSET_DIR and d.lower() in PROTECTED_DIRS)]
            if _in_protected_dir(cur + os.sep + "x"):
                continue
            for fn in files:
                fp = os.path.join(cur, fn)
                if _TMP_RE.search(fn):
                    try:
                        if now - os.path.getmtime(fp) >= _TMP_GRACE_SEC:
                            add(ASSET_DIR, fp, "tmp", "遗留超过 30 分钟的临时文件（非正在写入）")
                    except Exception:
                        pass
                    continue
                ext = os.path.splitext(fn)[1].lower()
                if ext not in ORPHAN_EXTS:
                    continue  # 非媒体文件（APK/文档/模型/压缩包/配置等）永不列为孤儿
                try:
                    if now - os.path.getmtime(fp) < _ORPHAN_GRACE_SEC:
                        continue
                except Exception:
                    continue
                rel_asset = os.path.relpath(os.path.realpath(fp), ASSET_DIR).replace("\\", "/")
                if rel_asset not in reg and os.path.basename(rel_asset) not in ref_names:
                    add(ASSET_DIR, fp, "orphan", "24小时前生成且全库无任何引用的媒体孤儿文件")
    # 2) 缩略图缓存（可重建，1 分钟以前）
    if os.path.isdir(THUMB_DIR):
        for fn in os.listdir(THUMB_DIR):
            fp = os.path.join(THUMB_DIR, fn)
            try:
                if os.path.isfile(fp) and now - os.path.getmtime(fp) >= 60:
                    add(THUMB_DIR, fp, "thumb", "成片缩略图缓存（清理后按需重新抽帧）")
            except Exception:
                pass
        for cur, dirs, files in os.walk(THUMB_DIR):
            for fn in files:
                fp = os.path.join(cur, fn)
                if _TMP_RE.search(fn):
                    add(THUMB_DIR, fp, "tmp", "遗留的临时文件")
    cands.sort(key=lambda x: x["bytes"], reverse=True)
    total = sum(c["bytes"] for c in cands)
    by_kind = {}
    for c in cands:
        by_kind[c["kind"]] = by_kind.get(c["kind"], 0) + c["bytes"]
    return {"candidates": cands, "count": len(cands), "total_bytes": total, "by_kind": by_kind,
            "asset_dir": ASSET_DIR, "thumb_dir": THUMB_DIR,
            "protected_dirs": [{"dir": k, "label": v} for k, v in PROTECTED_DIRS.items()]}


def clean(kinds=None, items=None):
    """安全清理：kinds 限定 ['orphan','tmp','thumb']；items 指定 rel 清单（也可同时用）。"""
    allow = set(k for k in (kinds or ["orphan", "tmp", "thumb"]) if k in ("orphan", "tmp", "thumb"))
    sc = scan()
    wanted = None
    if items is not None:
        wanted = set(str(x) for x in items if x)
    # 安全保护：必须明确指定具体条目 items（禁止只传 kinds 批量清空某类孤儿/临时文件），空请求不删除任何文件
    if not wanted:
        return {"ok": True, "removed": 0, "freed_bytes": 0, "items": [], "skipped": [],
                "note": "出于防误删保护，清理必须明确勾选具体文件条目（items），本次未删除任何文件"}
    removed, skipped = [], []
    freed = 0
    for c in sc["candidates"]:
        if c["kind"] not in allow:
            continue
        if wanted is not None and c["rel"] not in wanted:
            continue
        rp = os.path.realpath(os.path.join(db.DATA_DIR, c["rel"]))
        inside_ok = (rp.startswith(ASSET_DIR + os.sep) and not _in_protected_dir(rp)) or rp.startswith(THUMB_DIR + os.sep)
        if not inside_ok or not os.path.isfile(rp):
            skipped.append({"rel": c["rel"], "reason": "路径不在可清理范围"})
            continue
        try:
            sz = os.path.getsize(rp)
            os.remove(rp)
            freed += sz
            removed.append(c["rel"])
        except Exception as e:
            skipped.append({"rel": c["rel"], "reason": str(e)[:80]})
    # 清理空目录（assets 内）
    if os.path.isdir(ASSET_DIR):
        for cur, dirs, files in os.walk(ASSET_DIR, topdown=False):
            if os.path.realpath(cur) == ASSET_DIR or _in_protected_dir(cur + os.sep + "x"):
                continue
            try:
                if not os.listdir(cur):
                    os.rmdir(cur)
            except Exception:
                pass
    return {"ok": True, "removed": len(removed), "freed_bytes": freed, "items": removed[:200], "skipped": skipped[:100]}
