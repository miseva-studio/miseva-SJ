"""系统状态 / 本机模型 / 网络加速 / 更新 / ComfyUI 版本切换路由。"""
import asyncio
import json
import os
import re
import shutil
import signal
import subprocess
import tarfile
import threading
import time
from urllib.parse import quote, urlparse

import httpx
from fastapi import APIRouter, HTTPException, Request, Response

from .. import config as cfg, db, miseva_core as core

router = APIRouter()


@router.get("/api/local-ai/status")
async def local_ai_status(response: Response):
    response.headers["Cache-Control"] = "no-store"
    try:
        async with httpx.AsyncClient(timeout=3) as client:
            r = await client.get(cfg.LOCAL_AI_BASE + "/health")
            return r.json()
    except Exception as e:
        return {"ok": False, "error": str(e)[:120]}


@router.post("/api/local-ai/unload")
async def local_ai_unload():
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.post(cfg.LOCAL_AI_BASE + "/unload")
            return r.json()
    except Exception as e:
        return {"ok": False, "error": str(e)[:120]}


# ---------------- update check / one-click update ----------------
def _ver_tuple(v):
    return tuple(int(x) for x in re.findall(r"\d+", str(v or ""))[:4]) or (0,)


async def _fetch_manifest(url, timeout=12):
    u = urlparse(url)
    host = (u.hostname or "").lower()
    if u.scheme != "https" and not (u.scheme == "http" and host in ("127.0.0.1", "localhost")):
        raise RuntimeError("清单地址必须为 https")
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
        r = await client.get(url)
        r.raise_for_status()
        return r.json()


_UPDATE_TRUSTED_HOSTS = {"github.com", "api.github.com", "raw.githubusercontent.com", "objects.githubusercontent.com"}
_UPDATE_CDN_MAP_URL = "https://api.github.com/repos/miseva-studio/miseva-SJ/contents/update-cdn.json?ref=main"
_CDN_MAP_CACHE = {"ts": 0, "data": {}}
_UPDATE_PUBLIC_DEFAULT = ""
_UPDATE_DESIGN_DEFAULT_MANIFEST = "https://github.com/miseva-studio/miseva-SJ/releases/latest/download/update-manifest.json"

# 面板更新多源：按顺序列候选 GitHub 镜像（自动测速选最快）；可用 AISTUDIO_UPDATE_MIRRORS 覆盖（逗号分隔前缀）
_UPDATE_MIRROR_PREFIXES = [
    ("ghproxy.net", "https://ghproxy.net/"),
    ("gh-proxy.com", "https://gh-proxy.com/"),
]
_GITHUB_PREFIX = "https://github.com/"


def _update_mirror_prefixes():
    raw = (os.environ.get("AISTUDIO_UPDATE_MIRRORS") or "").strip()
    if not raw:
        return list(_UPDATE_MIRROR_PREFIXES)
    out = []
    for part in raw.split(","):
        p = part.strip()
        if not p:
            continue
        if not p.endswith("/"):
            p += "/"
        if not p.startswith("https://"):
            continue
        out.append(((urlparse(p).hostname or p), p))
    return out


def _mirror_candidates(url):
    """GitHub URL → 镜像候选（先镜像后直连）；其它 URL 只走直连。"""
    u = str(url or "").strip()
    if u.startswith(_GITHUB_PREFIX):
        out = [(name, prefix + u) for name, prefix in _update_mirror_prefixes()]
        out.append(("github", u))
        return out
    return [("direct", u)]


async def _probe_manifest(name, url, timeout=8.0):
    t0 = time.time()
    try:
        mm = await _fetch_manifest(url, timeout=timeout)
        if not isinstance(mm, dict) or not str(mm.get("version") or "").strip():
            raise RuntimeError("清单缺少版本号")
        return {"name": name, "url": url, "ok": True, "ms": int((time.time() - t0) * 1000),
                "version": str(mm.get("version")), "manifest": mm}
    except Exception as e:
        return {"name": name, "url": url, "ok": False, "ms": int((time.time() - t0) * 1000),
                "version": "", "error": (str(e)[:120] or e.__class__.__name__)}


def _manifest_sig(mm):
    mm = mm if isinstance(mm, dict) else {}
    return (str(mm.get("version") or "").strip().lstrip("v"), str(mm.get("sha256") or "").strip().lower())


def _trusted_pick(results):
    """可信选源：GitHub 直连为权威清单；镜像仅当版本+sha256 与权威完全一致才可作传输/下载源。
    直连不可用时，仅接受至少 2 个独立源一致的清单；否则拒绝。返回 (authoritative, transport, notes)。"""
    ok = [r for r in results if r.get("ok")]
    direct = [r for r in results if r.get("ok") and r.get("name") in ("github", "direct")]
    notes = {}
    if direct:
        auth = direct[0]
        sig = _manifest_sig(auth.get("manifest"))
        matched = []
        for r in ok:
            if r is auth or _manifest_sig(r.get("manifest")) == sig:
                matched.append(r)
            else:
                notes[r["url"]] = "清单与官方直连不一致（可能被篡改），已忽略"
        matched.sort(key=lambda r: r.get("ms", 999999))
        return auth, matched[0], notes
    if not ok:
        return None, None, notes
    groups = {}
    for r in ok:
        groups.setdefault(_manifest_sig(r.get("manifest")), []).append(r)
    agree = [(rs, sig) for sig, rs in groups.items() if len(rs) >= 2]
    if not agree:
        raise RuntimeError("无法验证更新清单：GitHub 直连不可用，且镜像清单不一致或可用源不足（" +
                           "、".join(r.get("name") or "?" for r in ok) + "）")
    agree.sort(key=lambda g: len(g[0]), reverse=True)
    rs = sorted(agree[0][0], key=lambda r: r.get("ms", 999999))
    sig = agree[0][1]
    for r in ok:
        if _manifest_sig(r.get("manifest")) != sig:
            notes[r["url"]] = "清单与其它源不一致（可能被篡改），已忽略"
    return rs[0], rs[0], notes


def _pick_manifest_result(results):
    """（兼容旧调用）有效清单中优先版本最新；同版本优先响应最快。"""
    ok = [r for r in results if r.get("ok")]
    if not ok:
        return None
    ok.sort(key=lambda r: (r.get("ms", 999999),))
    ok.sort(key=lambda r: _ver_tuple(r.get("version")), reverse=True)
    return ok[0]


def _update_sources(res, latest=""):
    out = []
    if res.get("source") == "public":
        out.append({"name": "public", "ok": True, "ms": 0, "version": latest or str((res.get("manifest") or {}).get("version") or ""), "selected": True})
    elif res.get("public_error"):
        out.append({"name": "public", "ok": False, "ms": 0, "version": "", "error": res["public_error"][:140], "selected": False})
    for s in (res.get("sources") or []):
        out.append({k: v for k, v in s.items() if k in ("name", "url", "ok", "ms", "version", "error", "selected")})
    return out


def _update_public_dir(app_s=None):
    """AutoDL 公共文件目录（参考实例同路径）：实例内只读挂载；可用 settings app.update_public_dir 或环境变量 AISTUDIO_UPDATE_PUBLIC_DIR 覆盖。"""
    a = app_s if isinstance(app_s, dict) else (db.get_setting("app", {}) or {})
    cand = a.get("update_public_dir") or os.environ.get("AISTUDIO_UPDATE_PUBLIC_DIR") or _UPDATE_PUBLIC_DEFAULT
    return str(cand or "").strip()


def _sha256_file(path):
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _public_update_source(app_s=None):
    """读取公共文件目录里的 update-manifest.json + 对应升级包（本地文件）。
    目录/清单不存在返回 None；清单或包不合法抛 RuntimeError。"""
    from urllib.parse import urlparse
    d = _update_public_dir(app_s)
    if not d or not os.path.isdir(d):
        return None
    mpath = os.path.join(d, "update-manifest.json")
    if not os.path.isfile(mpath):
        return None
    try:
        mm = json.loads(open(mpath, encoding="utf-8").read())
    except Exception:
        raise RuntimeError("公共文件清单格式无效")
    if not isinstance(mm, dict) or not str(mm.get("version") or "").strip():
        raise RuntimeError("公共文件清单缺少版本号")
    pkg_name = os.path.basename(urlparse(str(mm.get("url") or "")).path) or str(mm.get("file") or "")
    if not pkg_name or pkg_name in (".", "..") or "/" in pkg_name or "\\" in pkg_name:
        raise RuntimeError("公共文件清单缺少升级包文件名")
    pkg = os.path.join(d, pkg_name)
    if not os.path.isfile(pkg):
        raise RuntimeError("公共文件缺少升级包：" + pkg_name)
    if mm.get("size"):
        try:
            if int(mm.get("size")) != os.path.getsize(pkg):
                raise RuntimeError("升级包大小与清单不一致")
        except ValueError:
            pass
    sha = str(mm.get("sha256") or "").strip().lower()
    if sha and _sha256_file(pkg) != sha:
        raise RuntimeError("升级包 sha256 与清单不一致")
    return {"source": "public", "manifest": mm, "manifest_path": mpath, "pkg_path": pkg, "pkg_name": pkg_name, "public_dir": d}


async def _resolve_update(app_s, explicit_url=""):
    """更新源解析：优先 AutoDL 公共文件目录；否则并行探测 多个 GitHub 镜像 + 直连，自动选版本最新 / 最快的源。"""
    url = (app_s.get("update_manifest") or os.environ.get("AISTUDIO_UPDATE_MANIFEST") or _UPDATE_DESIGN_DEFAULT_MANIFEST).strip()
    if explicit_url:
        cfg_h = (urlparse(url).hostname or "").lower()
        url = explicit_url
        mu = urlparse(url)
        mh = (mu.hostname or "").lower()
        if mu.scheme != "https" or (mh not in _UPDATE_TRUSTED_HOSTS and mh != cfg_h):
            raise RuntimeError("不受信任的升级清单地址")
        mm = await _fetch_manifest(url)
        return {"source": "remote", "manifest": mm if isinstance(mm, dict) else {}, "manifest_ref": url, "sources": []}
    pub_err = ""
    try:
        pub = _public_update_source(app_s)
        if pub:
            res = {"source": "public", "manifest": pub["manifest"], "manifest_ref": pub["manifest_path"],
                   "pkg_path": pub["pkg_path"], "pkg_name": pub["pkg_name"], "public_dir": pub["public_dir"], "sources": [], "public_error": ""}
            return res
    except Exception as e:
        pub_err = str(e)[:140]
    if not url:
        raise RuntimeError(("公共文件：" + pub_err) if pub_err else "未配置更新源（manifest URL）")
    candidates = _mirror_candidates(url)
    results = await asyncio.gather(*[_probe_manifest(name, u) for name, u in candidates])
    trusted, picked, notes = _trusted_pick(results)
    sources = [{"name": r["name"], "url": r["url"], "ok": r["ok"], "ms": r["ms"],
                "version": r.get("version") or "", "error": r.get("error") or ""} for r in results]
    if picked:
        for s in sources:
            note = notes.get(s["url"])
            if note:
                s["ok"] = False
                s["error"] = note
            if s["url"] == picked["url"]:
                s["selected"] = True
        return {"source": picked["name"], "manifest": trusted["manifest"], "manifest_ref": picked["url"],
                "sources": sources, "public_error": pub_err}
    errs = "；".join(["%s：%s" % (r["name"], r.get("error") or "失败") for r in results])
    if pub_err:
        raise RuntimeError("公共文件：" + pub_err + "；在线源：" + (errs[:180] or "全部失败"))
    raise RuntimeError("在线源全部失败（" + (errs[:200] or "无可用源") + "）")


@router.get("/api/update/check")
async def update_check(force: bool = False):
    app_s = db.get_setting("app", {}) or {}
    cur = app_s.get("version") or "0.1.0"
    url = (app_s.get("update_manifest") or os.environ.get("AISTUDIO_UPDATE_MANIFEST") or _UPDATE_DESIGN_DEFAULT_MANIFEST).strip()
    key = _update_cache_key(app_s, cur, url)
    nowms = int(time.time() * 1000)
    cache = db.get_setting("update_cache", {}) or {}
    if (not force) and isinstance(cache, dict) and cache.get("key") == key and isinstance(cache.get("data"), dict):
        age = nowms - int(cache.get("at") or 0)
        ttl = 60 * 1000 if cache["data"].get("error") else 30 * 60 * 1000
        if 0 <= age < ttl:
            hit = dict(cache["data"])
            # 超过 5 分钟：先返回旧结果，后台刷新缓
            if age > 5 * 60 * 1000 and not _UPDATE_REFRESHING.get(key):
                _UPDATE_REFRESHING[key] = True

                async def _bg(_app_s=app_s, _cur=cur, _url=url, _key=key):
                    try:
                        out2 = await _compute_update_check(_app_s, _cur, _url)
                        db.set_setting("update_cache", {"key": _key, "at": int(time.time() * 1000), "data": out2})
                    except Exception:
                        pass
                    finally:
                        _UPDATE_REFRESHING.pop(_key, None)
                try:
                    asyncio.create_task(_bg())
                except Exception:
                    _UPDATE_REFRESHING.pop(key, None)
            return hit
    out = await _compute_update_check(app_s, cur, url)
    try:
        db.set_setting("update_cache", {"key": key, "at": int(time.time() * 1000), "data": out})
    except Exception:
        pass
    return out


_UPDATE_REFRESHING = {}


def _update_cache_key(app_s, cur, url):
    parts = [cur, url, str(app_s.get("update_public_dir") or "")]
    try:
        d = _update_public_dir(app_s)
        if d:
            mp = os.path.join(d, "update-manifest.json")
            parts.append(mp)
            try:
                st = os.stat(mp)
                parts.append("%d:%d" % (st.st_mtime_ns, st.st_size))
            except Exception:
                pass
    except Exception:
        pass
    return "|".join(parts)


async def _compute_update_check(app_s, cur, url):
    out = {"current": cur, "latest": cur, "has_update": False, "notes": "", "url": "", "sha256": "", "title": "",
           "checked_at": int(time.time() * 1000), "history": app_s.get("update_history") or [], "manifest": url, "error": "",
           "source": "", "pkg_file": "", "public_dir": "", "sources": []}
    try:
        res = await _resolve_update(app_s)
        mm = res["manifest"]
        latest = str(mm.get("version") or cur)
        out.update({"latest": latest, "notes": mm.get("notes") or "", "url": mm.get("url") or "",
                    "sha256": mm.get("sha256") or "", "title": mm.get("title") or "",
                    "has_update": latest != cur and _ver_tuple(latest) > _ver_tuple(cur),
                    "source": res.get("source") or "", "pkg_file": res.get("pkg_name") or "",
                    "manifest": res.get("manifest_ref") or url, "public_dir": res.get("public_dir") or "",
                    "sources": _update_sources(res, latest)})
        try:
            if mm.get("signature"):
                from .. import release_verify
                release_verify.verify_manifest_signature(mm)
                out["signature"] = "ok"
            else:
                out["signature"] = "unsigned"
        except Exception as e:
            out["signature"] = "bad"
            out["signature_error"] = str(e)[:140]
    except Exception as e:
        out["error"] = "检查更新失败：" + (str(e)[:200] or e.__class__.__name__)
    return out


async def _probe_pkg(name, url, timeout=10.0, sample=524288):
    """小范围测速：Range 取前 64KB 估计镜像下载速度。"""
    t0 = time.time()
    got = 0
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            async with client.stream("GET", url, headers={"Range": "bytes=0-%d" % (sample - 1)}) as r:
                if r.status_code >= 400:
                    raise RuntimeError("HTTP %d" % r.status_code)
                async for chunk in r.aiter_bytes():
                    got += len(chunk)
                    if got >= sample:
                        break
        if got <= 0:
            raise RuntimeError("空响应")
        el = max(0.001, time.time() - t0)
        return {"name": name, "url": url, "ok": True, "ms": int(el * 1000), "speed": int(got / el)}
    except Exception as e:
        return {"name": name, "url": url, "ok": False, "ms": int((time.time() - t0) * 1000), "speed": 0, "error": (str(e)[:120] or e.__class__.__name__)}


async def _fetch_cdn_urls_for_version(version, expect_sha):
    """从设计仓库根目录 update-cdn.json 读取指定版本的国内 CDN 直链（经 api.github.com 拉取，带缓存）。
    安全性：仅返回 doubaocdn 域名 https 链接，且必须与官方清单 sha256 一致；下载后仍强制校验 sha256。"""
    v = str(version or "").lstrip("v").strip()
    now = time.time()
    data = None
    if _CDN_MAP_CACHE["data"] and now - _CDN_MAP_CACHE["ts"] < 300:
        data = _CDN_MAP_CACHE["data"]
    else:
        headers = {"Accept": "application/vnd.github.raw", "User-Agent": "Miseva-Updater"}
        for u in (_UPDATE_CDN_MAP_URL, "https://gh-proxy.com/https://raw.githubusercontent.com/miseva-studio/miseva-SJ/main/update-cdn.json"):
            try:
                async with httpx.AsyncClient(timeout=10, follow_redirects=True) as cl:
                    r = await cl.get(u, headers=headers)
                    if r.status_code == 200:
                        d = r.json()
                        if isinstance(d, dict):
                            data = d
                            _CDN_MAP_CACHE["ts"] = now
                            _CDN_MAP_CACHE["data"] = d
                            break
            except Exception:
                continue
    if not isinstance(data, dict):
        return []
    ent = data.get(v) or data.get("v" + v)
    if not isinstance(ent, dict):
        return []
    esha = str(ent.get("sha256") or "").strip().lower()
    if expect_sha and esha and esha != str(expect_sha).strip().lower():
        return []
    raw_urls = ent.get("urls") or ([ent.get("url")] if ent.get("url") else [])
    out = []
    for _u in raw_urls:
        if not isinstance(_u, str):
            continue
        _u = _u.strip()
        if not _u.startswith("https://"):
            continue
        _h = (urlparse(_u).hostname or "").lower()
        if _h == "doubaocdn.com" or _h.endswith(".doubaocdn.com"):
            if _u not in out:
                out.append(_u)
    return out


async def _ordered_pkg_sources(pkg_url, ph):
    """升级包下载源：GitHub 包并行测速，按速度排序，后面补未成功探测的源作回退。"""
    cands = _mirror_candidates(pkg_url) if ph == "github.com" else [("direct", pkg_url)]
    if len(cands) <= 1:
        return cands, [], {}
    probes = await asyncio.gather(*[_probe_pkg(n, u) for n, u in cands])
    ok = sorted([p for p in probes if p.get("ok")], key=lambda x: x.get("ms", 999999))
    seen = {p["url"] for p in ok}
    ordered = [(p["name"], p["url"]) for p in ok] + [(n, u) for n, u in cands if u not in seen]
    info = [{"name": p["name"], "ok": p["ok"], "ms": p["ms"], "speed": p.get("speed", 0), "error": p.get("error", "")} for p in probes]
    best = {"name": ok[0]["name"], "ms": ok[0]["ms"], "speed": ok[0]["speed"]} if ok else {}
    return ordered, info, best


_UPDATE_PROG_FILE = "/tmp/aistudio_update_progress.json"
_BOOT_TS = time.time()
_UPDATE_JOB = {"running": False}


def _prog_write(**kw):
    try:
        base = {}
        if os.path.isfile(_UPDATE_PROG_FILE):
            try:
                base = json.load(open(_UPDATE_PROG_FILE, encoding="utf-8")) or {}
            except Exception:
                base = {}
        if kw.get("phase") in ("prepare", "done") and "error" not in kw:
            base.pop("error", None)
        base.update(kw)
        base["ts"] = int(time.time() * 1000)
        t = _UPDATE_PROG_FILE + ".tmp"
        with open(t, "w", encoding="utf-8") as f:
            json.dump(base, f, ensure_ascii=False)
        os.replace(t, _UPDATE_PROG_FILE)
    except Exception:
        pass


@router.get("/api/update/progress")
def update_progress():
    try:
        if os.path.isfile(_UPDATE_PROG_FILE):
            d = json.load(open(_UPDATE_PROG_FILE, encoding="utf-8"))
            if isinstance(d, dict):
                if d.get("phase") == "restart" and os.path.getmtime(_UPDATE_PROG_FILE) < _BOOT_TS:
                    return {"active": False, "phase": "done", "percent": 100, "msg": "升级完成，已运行新版本"}
                return d
    except Exception:
        pass
    return {"active": False, "phase": "idle", "percent": 0, "msg": ""}


def _download_parts_sync(order_urls, pkg_url, expect_size, tmp_out):
    """多源 Range 分块并发下载（流式实时字节进度）：收到数据立即累加进度，失败分段自动扣回换源重试。"""
    import concurrent.futures

    cands = []
    seen = set()
    for nm, u in order_urls:
        if u and u not in seen:
            seen.add(u)
            cands.append((nm, u))
    for nm, u in _mirror_candidates(pkg_url):
        if u and u not in seen:
            seen.add(u)
            cands.append((nm, u))
    if pkg_url not in seen:
        cands.append(("direct", pkg_url))

    def probe(item):
        nm, u = item
        try:
            t0 = time.time()
            with httpx.Client(timeout=httpx.Timeout(6.0, read=8.0), follow_redirects=True) as client:
                with client.stream("GET", u, headers={"Range": "bytes=0-65535"}) as r:
                    if r.status_code != 206:
                        return None
                    cr = r.headers.get("content-range") or ""
                    tot = None
                    if "/" in cr:
                        try:
                            tot = int(cr.split("/")[-1])
                        except Exception:
                            tot = None
                    got = 0
                    for ch in r.iter_bytes():
                        got += len(ch)
                        if got >= 65536:
                            break
                    if got <= 0:
                        return None
                    dt = max(time.time() - t0, 0.1)
                    return (nm, u, dt, got, tot)
        except Exception:
            return None

    total = expect_size or 0
    range_sources = []
    probe_list = cands[:14]
    with concurrent.futures.ThreadPoolExecutor(max_workers=14) as pex:
        for res in pex.map(probe, probe_list):
            if res:
                if not total and res[4]:
                    total = res[4]
                range_sources.append(res)
    range_sources.sort(key=lambda x: -(x[3] / max(x[2], 0.1)))
    range_sources = [(nm, u) for nm, u, _dt, _g, _t in range_sources][:6]

    if not range_sources or total < 2 * 1024 * 1024:
        raise RuntimeError("可用分块源不足，转单流下载")

    import tempfile
    part_dir = tempfile.mkdtemp(prefix="aistudio_parts_")
    CHUNK = 1024 * 1024
    tasks = []
    pos = 0
    idx = 0
    while pos < total:
        end = min(total, pos + CHUNK) - 1
        tasks.append((idx, pos, end))
        pos = end + 1
        idx += 1

    done_lock = threading.Lock()
    done_bytes = [0]
    part_done = {}
    finished_parts = [0]
    last_emit = [0.0]

    max_pct_floor = [5]

    def emit(source_name, force=False):
        now = time.time()
        if not force and now - last_emit[0] < 0.6:
            return
        last_emit[0] = now
        raw_pct = min(85, 5 + int(min(done_bytes[0], total) * 80 / max(total, 1)))
        pct = max(max_pct_floor[0], raw_pct)
        max_pct_floor[0] = pct
        _prog_write(active=True, phase="download", percent=pct,
                    downloaded=min(done_bytes[0], total), total=total,
                    source=source_name, msg="多源并发下载升级包（已完成 %d/%d 段）" % (finished_parts[0], len(tasks)))

    def fetch_part(t, boost=False):
        i, s, e = t
        want = e - s + 1
        pf = os.path.join(part_dir, "part_%05d" % i)
        part_done[i] = 0
        max_tries = max(28, len(range_sources) * 6) if boost else max(12, len(range_sources) * 3)
        last_err = ""
        for attempt in range(max_tries):
            nm, u = range_sources[(i + attempt) % len(range_sources)]
            try:
                with done_lock:
                    done_bytes[0] -= part_done.get(i, 0)
                    part_done[i] = 0
                got = 0
                with httpx.Client(timeout=httpx.Timeout(8.0, read=12.0), follow_redirects=True) as client:
                    with client.stream("GET", u, headers={"Range": "bytes=%d-%d" % (s, e)}) as r:
                        if r.status_code != 206:
                            raise RuntimeError("HTTP %d" % r.status_code)
                        with open(pf, "wb") as f:
                            for ch in r.iter_bytes():
                                f.write(ch)
                                got += len(ch)
                                with done_lock:
                                    part_done[i] = part_done.get(i, 0) + len(ch)
                                    done_bytes[0] += len(ch)
                                    emit(nm)
                                if got > want + 32768:
                                    raise RuntimeError("分段字节超限")
                if got != want:
                    raise RuntimeError("分段字节不符 %d/%d" % (got, want))
                with done_lock:
                    finished_parts[0] += 1
                    emit(nm, force=True)
                return pf
            except Exception as ex:
                last_err = str(ex)[:80]
                try:
                    if os.path.exists(pf):
                        os.remove(pf)
                except Exception:
                    pass
                time.sleep(0.4)
        return None

    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=12) as ex:
            futs = [ex.submit(fetch_part, t) for t in tasks]
            for f in futs:
                f.result()
        missing = []
        for ti, st, en in tasks:
            fp = os.path.join(part_dir, "part_%05d" % ti)
            if (not os.path.isfile(fp)) or os.path.getsize(fp) != (en - st + 1):
                missing.append((ti, st, en))
        if missing:
            _prog_write(active=True, phase="download", percent=max_pct_floor[0], downloaded=done_bytes[0], total=total, msg="正在单独补齐剩余 %d 个尾段…" % len(missing))
            with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex2:
                futs2 = [ex2.submit(fetch_part, mt, True) for mt in missing]
                for f in futs2:
                    f.result()
        still_missing = []
        for ti, st, en in tasks:
            fp = os.path.join(part_dir, "part_%05d" % ti)
            if (not os.path.isfile(fp)) or os.path.getsize(fp) != (en - st + 1):
                still_missing.append(ti)
        if still_missing:
            raise RuntimeError("仍有 %d 个分段未齐：%s" % (len(still_missing), still_missing[:5]))
        _prog_write(active=True, phase="verify", percent=max(max_pct_floor[0], 88), msg="下载完成，正在合并并校验 sha256…")
        with open(tmp_out, "wb") as out:
            for t in sorted(tasks, key=lambda x: x[0]):
                pf = os.path.join(part_dir, "part_%05d" % t[0])
                with open(pf, "rb") as inf:
                    shutil.copyfileobj(inf, out, 1024 * 512)
        return {"mode": "parallel", "size": total}
    finally:
        shutil.rmtree(part_dir, ignore_errors=True)


@router.post("/api/update/apply")
async def update_apply(req: Request):
    try:
        b = await req.json()
    except Exception:
        b = {}
    if not isinstance(b, dict):
        b = {}
    force_run = bool(b.get("force"))
    if _UPDATE_JOB["running"]:
        return {"ok": True, "started": False, "running": True, "msg": "升级任务正在后台执行"}
    _UPDATE_JOB["running"] = True
    asyncio.create_task(_run_update_job(force_run))
    return {"ok": True, "started": True, "running": True}


async def _run_update_job(force_run: bool = False):
    try:
        return await _update_apply_impl(force_run)
    except HTTPException as e:
        _msg = "升级已暂停" if "FORCE_INTERUPT" in str(e.detail) else "升级失败"
        _prog_write(active=False, phase="error", percent=0, error=str(e.detail), msg=_msg)
        return {"ok": False, "error": str(e.detail)}
    except Exception as e:
        _prog_write(active=False, phase="error", percent=0, error=str(e)[:200], msg="升级失败")
        return {"ok": False, "error": str(e)[:200]}
    finally:
        _UPDATE_JOB["running"] = False


async def _update_apply_impl(force_run: bool = False):
    app_s = db.get_setting("app", {}) or {}
    cur = app_s.get("version") or "0.1.0"
    from urllib.parse import urlparse
    b = {}
    _prog_write(active=True, phase="prepare", percent=2, downloaded=0, total=0, msg="正在检查生成任务与更新清单…")
    try:
        res = await _resolve_update(app_s, explicit_url=str(b.get("manifest") or ""))
    except Exception as e:
        raise HTTPException(502, "读取更新清单失败：" + str(e)[:200])
    mm = res["manifest"]
    latest = str(mm.get("version") or "")
    if not latest or latest == cur or _ver_tuple(latest) <= _ver_tuple(cur):
        _prog_write(active=False, phase="done", percent=100, downloaded=0, total=0, msg="当前已是最新版本（v%s）" % cur)
        return {"ok": True, "changed": False, "version": cur}
    if not force_run:
        try:
            run_n = db.one("SELECT COUNT(*) AS n FROM tasks WHERE status IN ('running','pending')")
            run_cnt = int((run_n or {}).get("n") or 0)
        except Exception:
            run_cnt = 0
        if run_cnt > 0:
            tip = "当前有 %d 个生成任务正在进行，立即升级重启会中断这些任务（强制升级标记FORCE_INTERUPT）" % run_cnt
            _prog_write(active=False, phase="error", percent=0, error=tip, msg="升级已暂停：有任务正在生成")
            raise HTTPException(409, tip)
    sha_req = str(mm.get("sha256") or "").strip().lower()
    if not re.match(r"^[a-f0-9]{64}$", sha_req):
        raise HTTPException(400, "更新清单缺少有效的 sha256，无法校验升级包完整性，已拒绝升级")
    if mm.get("signature"):
        try:
            from .. import release_verify
            release_verify.verify_manifest_signature(mm)
        except Exception as e:
            raise HTTPException(400, "更新清单签名校验失败：" + str(e)[:160])
    tmp = "/tmp/aistudio_update_%d.tgz" % int(time.time())
    if res.get("source") == "public":
        pkg_local = res.get("pkg_path") or ""
        if not pkg_local or not os.path.isfile(pkg_local):
            raise HTTPException(400, "公共文件中的升级包不存在")
        try:
            import shutil
            await asyncio.to_thread(shutil.copyfile, pkg_local, tmp)
        except Exception as e:
            raise HTTPException(500, "读取公共文件升级包失败：" + str(e)[:160])
    else:
        pkg = mm.get("url") or ""
        if not pkg:
            raise HTTPException(400, "清单未提供升级包地址（url）")
        pu = urlparse(pkg)
        ph = (pu.hostname or "").lower()
        mh2 = (urlparse(res.get("manifest_ref") or "").hostname or "").lower()
        if pu.scheme != "https" or (ph not in _UPDATE_TRUSTED_HOSTS and ph != mh2):
            raise HTTPException(400, "清单中的升级包地址不受信任")
        order, pkg_sources, pkg_best = await _ordered_pkg_sources(pkg, ph)
        cdn_urls = []
        try:
            cdn_urls = await _fetch_cdn_urls_for_version(mm.get("version") or latest, sha_req)
        except Exception:
            cdn_urls = []
        for _u in (mm.get("cdn_urls") or []):
            if isinstance(_u, str) and _u.startswith("https://") and (urlparse(_u).hostname or "").lower().endswith(".doubaocdn.com") and _u not in cdn_urls:
                cdn_urls.append(_u)
        used_src = ""
        if not cdn_urls:
            _prog_write(active=True, phase="download", percent=4, downloaded=0, total=int(mm.get("size") or 0), msg="多源测速完成，启动并发分段下载…")
            try:
                await asyncio.to_thread(_download_parts_sync, order, pkg, int(mm.get("size") or 0), tmp)
                used_src = "parallel-multi"
            except Exception as _pe:
                used_src = ""
        else:
            order = [("国内高速%d" % (i + 1), u) for i, u in enumerate(cdn_urls)] + order
        last_err = ""
        dl_ms = 0
        if not used_src:
            for nm, u in order:
                try:
                    total = 0
                    t0 = time.time()
                    _prog_write(active=True, phase="download", percent=5, downloaded=0, total=int(mm.get("size") or 0), source=nm, msg="单流下载升级包中…")
                    last_w = [time.time(), 0]
                    exp_sz = int(mm.get("size") or 0)
                    async with httpx.AsyncClient(timeout=180, follow_redirects=True) as client:
                        async with client.stream("GET", u) as r:
                            if r.status_code >= 400:
                                raise RuntimeError("HTTP %d" % r.status_code)
                            if not exp_sz:
                                try: exp_sz = int(r.headers.get("content-length") or 0)
                                except Exception: exp_sz = 0
                            with open(tmp, "wb") as f:
                                async for chunk in r.aiter_bytes():
                                    total += len(chunk)
                                    _cp = min(84, 5 + int(total * 80 / exp_sz)) if exp_sz else 15
                                    if total - last_w[1] >= 262144 or time.time() - last_w[0] >= 2:
                                        last_w[0] = time.time(); last_w[1] = total
                                        try:
                                            _cur_p = json.load(open(_UPDATE_PROG_FILE, encoding="utf-8")).get("percent", 0) or 0
                                            if _cp < _cur_p: _cp = _cur_p
                                        except Exception: pass
                                        _prog_write(active=True, phase="download", percent=_cp, downloaded=total, total=exp_sz, source=nm, msg="单流续速下载升级包中（%s）" % nm)
                                    if total > 200 * 1024 * 1024:
                                        raise RuntimeError("升级包过大")
                                    _el = max(time.time() - t0, 0.1)
                                    if (_el > 10 and total / _el < 600 * 1024) or (_el > 90 and total < exp_sz):
                                        raise RuntimeError("当前源下载过慢（速度过低），自动切换其他源")
                                    f.write(chunk)
                    h = await asyncio.to_thread(_sha256_file, tmp)
                    if h.lower() != sha_req:
                        raise RuntimeError("升级包 sha256 与官方清单不一致")
                    used_src = nm
                    dl_ms = int((time.time() - t0) * 1000)
                    break
                except Exception as e:
                    last_err = (str(e)[:140] or e.__class__.__name__)
                    try: os.remove(tmp)
                    except Exception: pass
        if not used_src:
            if last_err.startswith("升级包 sha256"):
                raise HTTPException(400, "升级包校验失败：%s（已尝试 %d 个源）" % (last_err, len(order)))
            raise HTTPException(502, "下载升级包失败（已尝试 %d 个源）：%s" % (len(order), last_err))
    sha = sha_req
    if sha:
        h = await asyncio.to_thread(_sha256_file, tmp)
        if h.lower() != sha:
            try: os.remove(tmp)
            except Exception: pass
            raise HTTPException(400, "升级包校验失败（sha256 不匹配）")
    try:
        if mm.get("size") and int(mm.get("size")) != os.path.getsize(tmp):
            try: os.remove(tmp)
            except Exception: pass
            raise HTTPException(400, "升级包大小与清单不一致")
    except HTTPException:
        raise
    except Exception:
        pass
    _prog_write(active=True, phase="extract", percent=90, msg="校验通过，正在备份并安装新版本…")
    backup_id = ""
    try:
        from .. import backup as _upbk
        backup_id = await asyncio.to_thread(_upbk.snapshot_before_upgrade, cur, latest, mm.get("title") or "")
    except Exception:
        backup_id = ""
    def _extract():
        import tarfile
        try:
            with tarfile.open(tmp, "r:*") as tf:
                for mem in tf.getmembers():
                    nm = mem.name.lstrip("./")
                    if nm.startswith("/") or ".." in nm.split("/"):
                        raise RuntimeError("升级包包含非法路径")
                    if not (mem.isfile() or mem.isdir()):
                        raise RuntimeError("升级包包含非法成员（链接/设备）")
                try:
                    tf.extractall("/opt/aistudio", filter="data")
                except TypeError:
                    tf.extractall("/opt/aistudio")
        finally:
            try: os.remove(tmp)
            except Exception: pass
    try:
        await asyncio.to_thread(_extract)
    except Exception as e:
        raise HTTPException(500, "解压升级包失败：" + str(e)[:160])
    a = db.get_setting("app", {}) or {}
    hist = a.get("update_history") or []
    hist.insert(0, {"from": cur, "to": latest, "at": int(time.time() * 1000), "ok": True,
                    "title": mm.get("title") or "", "source": res.get("source") or "", "backup": backup_id})
    a["update_history"] = hist[:30]
    a["version"] = latest
    db.set_setting("app", a)
    _prog_write(active=True, phase="restart", percent=100, msg="安装完成，服务正在重启…")
    threading.Timer(1.2, lambda: os._exit(0)).start()
    return {"ok": True, "changed": True, "version": latest, "restarting": True, "source": res.get("source") or "",
            "download_source": (used_src if res.get("source") != "public" else "public"),
            "download_sources": pkg_sources if res.get("source") != "public" else [], "download_ms": dl_ms if res.get("source") != "public" else 0,
            "history": hist[:30]}




# ---------------- system status / control ----------------
_CPU_LAST = {"idle": 0, "total": 0}


def _cpu_percent():
    def sample():
        try:
            with open("/proc/stat", encoding="utf-8") as f:
                parts = f.readline().split()
            vals = [int(x) for x in parts[1:9]]
            idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
            return idle, sum(vals)
        except Exception:
            return None
    cur = sample()
    if not cur:
        return 0.0
    idle, total = cur
    li, lt = _CPU_LAST["idle"], _CPU_LAST["total"]
    if lt and total > lt:
        d_idle = max(0, idle - li)
        d_total = max(1, total - lt)
        pct = 100.0 * (1 - d_idle / d_total)
    else:
        time.sleep(0.15)
        cur2 = sample()
        if cur2 and cur2[1] > total:
            idle, total = cur2
            pct = 100.0 * (1 - max(0, idle - li) / max(1, total - lt))
        else:
            pct = 0.0
    _CPU_LAST["idle"], _CPU_LAST["total"] = idle, total
    return round(max(0.0, min(100.0, pct)), 1)


def _gpu_info():
    try:
        try:
            out = subprocess.check_output(
                ["nvidia-smi", "--query-gpu=name,memory.used,memory.total,driver_version,compute_cap,utilization.gpu", "--format=csv,noheader,nounits"],
                timeout=3, text=True, stderr=subprocess.DEVNULL).strip().splitlines()[0]
        except Exception:
            out = subprocess.check_output(
                ["nvidia-smi", "--query-gpu=name,memory.used,memory.total,driver_version", "--format=csv,noheader,nounits"],
                timeout=3, text=True, stderr=subprocess.DEVNULL).strip().splitlines()[0]
        parts = [x.strip() for x in out.split(",")]
        name, used, total = parts[0], parts[1], parts[2]
        driver = parts[3] if len(parts) > 3 else ""
        compute = parts[4] if len(parts) > 4 else ""
        try:
            util = float(parts[5]) if len(parts) > 5 and parts[5] not in ("", "[N/A]") else None
        except Exception:
            util = None
        if util is None:
            try:
                util = float(subprocess.check_output(["nvidia-smi", "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits"], timeout=3, text=True, stderr=subprocess.DEVNULL).strip().splitlines()[0].strip())
            except Exception:
                util = 0.0
        cuda = ""
        try:
            full = subprocess.check_output(["nvidia-smi"], timeout=3, text=True, stderr=subprocess.DEVNULL)
            mm = re.search(r"CUDA Version:\s*([0-9.]+)", full)
            if mm:
                cuda = mm.group(1)
        except Exception:
            pass
        rtx = "RTX" in name.upper()
        try:
            drv_ok = (not driver) or int(driver.split(".")[0]) >= 530
        except Exception:
            drv_ok = True
        return {"name": name, "used_gb": round(float(used) / 1024, 1), "total_gb": round(float(total) / 1024, 1),
                "util_pct": round(float(util or 0), 1),
                "driver": driver, "cuda": cuda, "compute": compute,
                "rtx_vsr": bool(rtx and drv_ok),
                "rtx_vsr_note": ("支持" if (rtx and drv_ok) else ("需要 RTX 系列显卡" if not rtx else "需要 530 及以上驱动"))}
    except Exception as e:
        return {"name": "无 GPU", "used_gb": 0, "total_gb": 0, "util_pct": 0, "driver": "", "cuda": "", "compute": "", "rtx_vsr": False,
                "rtx_vsr_note": "未检测到 GPU", "error": str(e)[:100]}


def _cgroup_read(path):
    try:
        return open(path, encoding="utf-8").read().strip()
    except Exception:
        return ""


def _cpu_cores():
    """容器真实可用核数：优先 cgroup 限额，回退 os.cpu_count()。"""
    try:
        q = _cgroup_read("/sys/fs/cgroup/cpu.max")                 # cgroup v2: "quota period" 或 "max 100000"
        if q and not q.startswith("max"):
            parts = q.split()
            if len(parts) >= 2 and int(parts[1]) > 0 and int(parts[0]) > 0:
                return max(1, int(round(int(parts[0]) / int(parts[1]))))
        q1 = _cgroup_read("/sys/fs/cgroup/cpu/cpu.cfs_quota_us")    # cgroup v1
        p1 = _cgroup_read("/sys/fs/cgroup/cpu/cpu.cfs_period_us")
        if q1 and p1 and q1.isdigit() and p1.isdigit() and int(q1) > 0 and int(p1) > 0:
            return max(1, int(round(int(q1) / int(p1))))
    except Exception:
        pass
    return os.cpu_count() or 0


def _mem_info():
    """容器真实可用内存：优先 cgroup 限额，回退 /proc/meminfo。"""
    try:
        d = {}
        for line in open("/proc/meminfo", encoding="utf-8"):
            k, v = line.split(":", 1)
            d[k] = int(v.strip().split()[0])
        host_total = d.get("MemTotal", 0) / 1048576
        total = host_total
        used = None
        lim = _cgroup_read("/sys/fs/cgroup/memory.max")             # cgroup v2
        cur = _cgroup_read("/sys/fs/cgroup/memory.current")
        if not lim or lim == "max":
            lim = _cgroup_read("/sys/fs/cgroup/memory/memory.limit_in_bytes")   # cgroup v1
            cur = _cgroup_read("/sys/fs/cgroup/memory/memory.usage_in_bytes")
        if lim and lim.isdigit():
            lim_b = int(lim)
            # v1 无限制时常用 2^63-1 这类巨值，忽略之
            if 0 < lim_b < (1 << 60) and lim_b / 1073741824 < host_total:
                total = lim_b / 1073741824
                if cur and cur.isdigit():
                    used = int(cur) / 1073741824
        if used is None:
            avail = d.get("MemAvailable", 0) / 1048576
            used = total - avail
        used = min(max(used, 0.0), total)
        return {"total_gb": round(total, 1), "available_gb": round(total - used, 1), "used_gb": round(used, 1),
                "used_pct": int(round(used / total * 100)) if total else 0}
    except Exception:
        return {"total_gb": 0, "available_gb": 0, "used_gb": 0, "used_pct": 0}


def _disk_info():
    try:
        st = os.statvfs("/opt/aistudio")
        total = st.f_blocks * st.f_frsize / 1e9
        free = st.f_bavail * st.f_frsize / 1e9
        used = total - free
        return {"total_gb": round(total, 1), "free_gb": round(free, 1),
                "used_pct": int(round(used / total * 100)) if total else 0}
    except Exception:
        return {"total_gb": 0, "free_gb": 0, "used_pct": 0}


def _find_pid(needle):
    try:
        for dn in os.listdir("/proc"):
            if not dn.isdigit() or int(dn) == os.getpid():
                continue
            try:
                cmd = open("/proc/%s/cmdline" % dn, "rb").read().decode(errors="ignore").replace("\x00", " ").strip()
            except Exception:
                continue
            if needle in cmd:
                return int(dn)
    except Exception:
        pass
    return 0


_COMFY_LAST_OK = {"at": 0.0, "url": "", "fails": 0}


async def _comfy_online():
    """实时探测 ComfyUI：每次都现查 /system_stats（同影核 comfyStatsAvailable，不做掉线宽限缓存）。
    仅当 HTTP 忙碌无响应但端口仍在监听（进程存活）时判在线；端口关闭/未监听→ 立刻离线。"""
    cfg_s = db.get_setting("comfyui", {}) or {}
    url = (cfg_s.get("url") or cfg.COMFY_URL).rstrip("/")
    # 1) 实时 HTTP 探测
    try:
        async with httpx.AsyncClient(timeout=1.4) as client:
            r = await client.get(url + "/system_stats")
            if r.status_code == 200:
                _COMFY_LAST_OK["at"] = time.time()
                _COMFY_LAST_OK["url"] = url
                _COMFY_LAST_OK["fails"] = 0
                return True, url
    except Exception:
        pass
    # 2) HTTP 没响应（可能加载模型卡住处）：端口仍在监听才算进程存活；端口一关立即离线
    try:
        u = httpx.URL(url)
        host = u.host or "127.0.0.1"
        port = u.port or 8188
        reader, writer = await asyncio.wait_for(asyncio.open_connection(host, port), timeout=0.4)
        try:
            writer.close()
            await writer.wait_closed()
        except Exception:
            pass
        _COMFY_LAST_OK["at"] = time.time()
        _COMFY_LAST_OK["url"] = url
        _COMFY_LAST_OK["fails"] = 0
        return True, url
    except Exception:
        pass
    _COMFY_LAST_OK["fails"] = int(_COMFY_LAST_OK.get("fails") or 0) + 1
    return False, url


def _public_url(port: int = cfg.COMFY_PORT):
    try:
        for line in open("/init/others/help", encoding="utf-8", errors="ignore"):
            if f"AutoDLService{port}URL=" in line:
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    except Exception:
        pass
    return ""


def _apply_network(academic=True):
    """把学术加速开关真正落到系统：环境变量、新 shell、git 代理、supervisor.ini(HF_ENDPOINT)。"""
    net = db.get_setting("network", {}) or {}
    hf = (net.get("hf_endpoint") or "https://hf-mirror.com").rstrip("/")
    gh = (net.get("github_proxy") or "https://gh-proxy.com/").rstrip("/") + "/"
    endpoint = hf if academic else "https://huggingface.co"
    os.environ["HF_ENDPOINT"] = endpoint
    try:
        with open("/etc/profile.d/aistudio_network.sh", "w", encoding="utf-8") as f:
            f.write("# AutoDL AI Studio network settings (auto-generated)\n")
            f.write('export HF_ENDPOINT="%s"\n' % endpoint)
            if academic:
                f.write('export GH_PROXY="%s"\n' % gh)
    except Exception:
        pass
    try:
        subprocess.run([cfg.PYTHON_BIN, "-m", "pip", "config", "set", "global.index-url",
                        "https://pypi.tuna.tsinghua.edu.cn/simple" if academic else "https://pypi.org/simple"],
                       timeout=8, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass
    try:
        out = subprocess.run(["git", "config", "--global", "--name-only", "--get-regexp", r"^url\..*\.insteadof$"],
                             capture_output=True, text=True, timeout=5).stdout.splitlines()
        for k in out:
            subprocess.run(["git", "config", "--global", "--unset-all", k.strip()], timeout=5, capture_output=True)
        if academic and gh:
            subprocess.run(["git", "config", "--global", "url.%shttps://github.com/.insteadOf" % gh, "https://github.com/"],
                           timeout=5, capture_output=True)
    except Exception:
        pass
    try:
        ini = cfg.SUPERVISOR_INI
        txt = open(ini, encoding="utf-8").read()
        txt2 = re.sub(r'HF_ENDPOINT="[^"]*"', 'HF_ENDPOINT="%s"' % endpoint, txt)
        if txt2 != txt:
            open(ini, "w", encoding="utf-8").write(txt2)
    except Exception:
        pass
    return {"academic": bool(academic), "hf_endpoint": endpoint, "github_proxy": gh if academic else ""}


_STATUS_CACHE = {"academic": None, "academic_last_ok": 0.0}
_ACADEMIC_SCRIPT = "/etc/network_turbo"
_ACADEMIC_SCOPE = "仅用于版本管理内的 GitHub / Hugging Face 更新下载；不加速生成"


def _academic_state():
    """学术加速状态（同影核 academic_network_lib）：看平台脚本是否可用 + 开关是否开启，不做网络探测。"""
    net = db.get_setting("network", {}) or {}
    enabled = bool(net.get("academic"))
    available = os.path.isfile(_ACADEMIC_SCRIPT)
    return {"enabled": enabled, "available": bool(available), "ready": bool(enabled and available),
            "scope": _ACADEMIC_SCOPE, "hf_endpoint": net.get("hf_endpoint") or "https://hf-mirror.com",
            "github_proxy": net.get("github_proxy") or "https://gh-proxy.com/"}


def _set_academic(enabled: bool):
    net = db.get_setting("network", {}) or {}
    net["academic"] = bool(enabled)
    db.set_setting("network", net)
    applied = _apply_network(net["academic"])
    st = _academic_state()
    st["applied"] = applied
    st["ok"] = True
    return st


def _upscale_capability(gpu=None):
    """实时检测超分能力（模型 / 节点 / 显卡），文件每次都重新扫，不缓存。"""
    base = _comfy_dir()
    roots = [base, os.path.join(base, "ComfyUI")]
    root = next((b for b in roots if os.path.isdir(os.path.join(b, "models"))), base)

    def ls(rel):
        try:
            return [n for n in os.listdir(os.path.join(root, rel)) if not n.startswith(".") and n != "__pycache__"]
        except Exception:
            return []

    up = ls("models/upscale_models")
    latent = ls("models/latent_upscale_models")
    seedvr = ls("models/SEEDVR2")
    nodes = ls("custom_nodes")

    def pick(lst, pred):
        for n in lst:
            if pred(n.lower()):
                return n
        return ""

    us = pick(up, lambda n: "4x-ultrasharp" in n)
    h3 = pick(latent, lambda n: "h3" in n)
    ltx = pick(latent, lambda n: "ltx" in n)
    sv = seedvr[0] if seedvr else ""
    n_sv = pick(nodes, lambda n: "seedvr" in n)
    gpu_ok = bool(gpu and gpu.get("name") and gpu.get("name") != "无 GPU" and (gpu.get("total_gb") or 0) > 0)
    items = [
        {"id": "ultrasharp", "label": "4x-UltraSharp（图片放大）", "ok": bool(us), "detail": us or "缺失"},
        {"id": "latent-h3", "label": "H3 latent 放大（视频）", "ok": bool(h3), "detail": h3 or "缺失"},
        {"id": "latent-ltx", "label": "LTX latent 放大（视频）", "ok": bool(ltx), "detail": ltx or "缺失"},
        {"id": "seedvr2", "label": "SeedVR2（视频超分）", "ok": bool(sv), "detail": sv or "缺失"},
        {"id": "nodes-seedvr", "label": "SeedVR2 节点", "ok": bool(n_sv), "detail": n_sv or "缺失"},
        {"id": "gpu", "label": "显卡可用", "ok": gpu_ok, "detail": (gpu or {}).get("name") or "未检测到 GPU"},
    ]
    ok_n = sum(1 for x in items if x["ok"])
    return {"ok": ok_n == len(items), "ready": ok_n, "total": len(items), "items": items,
            "missing": [x["label"] for x in items if not x["ok"]], "summary": "%d/%d 可用" % (ok_n, len(items)),
            "root": root}


async def _comfy_queue():
    cfg_s = db.get_setting("comfyui", {}) or {}
    url = (cfg_s.get("url") or cfg.COMFY_URL).rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=1.2) as client:
            r = await client.get(url + "/queue")
            if r.status_code != 200:
                return None
            j = r.json()
            return {"running": len(j.get("queue_running") or []), "pending": len(j.get("queue_pending") or [])}
    except Exception:
        return None


async def _academic_probe(enabled, hf):
    if not enabled:
        return False
    try:
        async with httpx.AsyncClient(timeout=4.5, follow_redirects=True) as client:
            r = await client.get(hf)
            return r.status_code < 500
    except Exception:
        return False


@router.get("/api/academic-network")
def get_academic_network():
    return _academic_state()


@router.post("/api/academic-network")
async def set_academic_network(req: Request):
    b = {}
    try:
        b = await req.json()
    except Exception:
        pass
    if not isinstance(b.get("enabled"), bool):
        raise HTTPException(400, "请指定开启或关闭")
    return _set_academic(b.get("enabled"))


@router.get("/api/upscale-capability")
async def upscale_capability():
    gpu = await asyncio.to_thread(_gpu_info)
    return await asyncio.to_thread(_upscale_capability, gpu)


@router.get("/api/core/status")
async def core_status_route(response: Response):
    response.headers["Cache-Control"] = "no-store"
    return await asyncio.to_thread(core.status, True)


@router.get("/api/system/status")
async def system_status(response: Response):
    response.headers["Cache-Control"] = "no-store"
    now = time.time()
    cache_key = _sys_status_key()
    if (_SYS_STATUS_CACHE["data"] is not None and _SYS_STATUS_CACHE.get("key") == cache_key
            and now - _SYS_STATUS_CACHE["ts"] < _SYS_STATUS_TTL):
        return _SYS_STATUS_CACHE["data"]
    # single-flight：多标签页 / 并发请求复用同一次计算，避免扇出请求 ComfyUI
    loop = asyncio.get_running_loop()
    task = _SYS_STATUS_INFLIGHT.get(loop)
    if task is None or task.done():
        task = asyncio.create_task(_build_system_status())
        _SYS_STATUS_INFLIGHT[loop] = task

        def _cleanup(t, _loop=loop):
            try:
                t.result()
            except Exception:
                pass
            if _SYS_STATUS_INFLIGHT.get(_loop) is t:
                _SYS_STATUS_INFLIGHT.pop(_loop, None)

        task.add_done_callback(_cleanup)
    return await task


_SYS_STATUS_CACHE = {"ts": 0.0, "data": None, "key": None}
_SYS_STATUS_TTL = 1.5
_SYS_STATUS_INFLIGHT = {}


def _sys_status_key():
    """缓存区分键：无卡模式 / ComfyUI 地址变化时立即失效。"""
    try:
        cfg_s = db.get_setting("comfyui", {}) or {}
        comfy_url = cfg_s.get("url") or ""
    except Exception:
        cfg_s = {}
        comfy_url = ""
    try:
        gpu_on = bool(cfg.gpu_available())
    except Exception:
        gpu_on = True
    try:
        al_s = db.get_setting("active_llm", {}) or {}
        ai_s = db.get_setting("active_image", {}) or {}
        ag_s = (db.get_setting("purposes", {}) or {}).get("agent") or {}
        mkey = (al_s.get("provider_id"), al_s.get("model"), ag_s.get("provider_id"), ag_s.get("model"), ai_s.get("provider_id"), ai_s.get("model"), bool(cfg_s.get("enabled")))
    except Exception:
        mkey = ()
    return (gpu_on, comfy_url, mkey)

async def _build_system_status():
    gpu = await asyncio.to_thread(_gpu_info)
    cpu = await asyncio.to_thread(_cpu_percent)
    comfy_online, comfy_url = await _comfy_online()
    run_n = db.one("SELECT COUNT(*) n FROM tasks WHERE status='running'")["n"]
    pend_n = db.one("SELECT COUNT(*) n FROM tasks WHERE status='pending'")["n"]
    cq = await _comfy_queue() if comfy_online else None
    if cq is not None:
        queue = {"running": cq["running"], "pending": cq["pending"], "source": "comfy"}
    else:
        queue = {"running": run_n, "pending": pend_n, "source": "tasks"}
    providers = db.one("SELECT COUNT(*) n FROM providers")["n"]
    s = db.get_setting("active_llm", {}) or {}
    si = db.get_setting("active_image", {}) or {}
    cfg_s = db.get_setting("comfyui", {}) or {}
    purposes_s = db.get_setting("purposes", {}) or {}
    ag_s = purposes_s.get("agent") or {}
    _prov_ids = {r["id"] for r in db.query("SELECT id FROM providers")}
    llm_ok = bool(s.get("provider_id") and s.get("model") and s.get("provider_id") in _prov_ids)
    ag_ok = bool(ag_s.get("provider_id") and ag_s.get("model") and ag_s.get("provider_id") in _prov_ids)
    img_ok = bool((si.get("provider_id") and si.get("model") and si.get("provider_id") in _prov_ids) or cfg_s.get("enabled"))
    ready = sum([1 if llm_ok else 0, 1 if ag_ok else 0, 1 if img_ok else 0])
    app_s = db.get_setting("app", {}) or {}
    net = db.get_setting("network", {}) or {}
    ac_state = _academic_state()
    ac_on = ac_state["enabled"]
    ac_ok = ac_state["ready"]
    hf = ac_state["hf_endpoint"]
    up = await asyncio.to_thread(_upscale_capability, gpu)
    done_n = db.one("SELECT COUNT(*) n FROM tasks WHERE status='done'")["n"]
    fail_n = db.one("SELECT COUNT(*) n FROM tasks WHERE status='failed'")["n"]
    comfy_pid = _find_pid("main.py --listen 0.0.0.0 --port %d" % cfg.COMFY_PORT) if comfy_online else 0
    no_gpu = not cfg.gpu_available()
    data = {"gpu": gpu, "no_gpu": no_gpu, "cpu": {"percent": cpu, "cores": _cpu_cores()}, "comfy": {"online": comfy_online, "url": comfy_url, "public_url": _public_url(cfg.COMFY_PORT), "pid": comfy_pid, "version": _comfy_version(),
                      "switching": _COMFY_SWITCH["ver"] if _COMFY_SWITCH["state"] == "running" else "", "switch_state": _COMFY_SWITCH["state"],
                      "install": dict(_COMFY_INSTALL)},
            "queue": queue, "models": {"ready": ready, "total": 3, "providers": providers}, "version": app_s.get("version"),
            "academic": ac_on, "academic_ok": ac_ok, "academic_available": ac_state["available"], "academic_scope": ac_state["scope"], "hf_endpoint": hf,
            "upscale": up,
            "mem": _mem_info(), "disk": _disk_info(), "app": {"pid": os.getpid()},
            "core": await asyncio.to_thread(core.summary),
            "tasks": {"running": run_n, "pending": pend_n, "done": done_n, "failed": fail_n}}
    _SYS_STATUS_CACHE["data"] = data
    _SYS_STATUS_CACHE["ts"] = time.time()
    _SYS_STATUS_CACHE["key"] = _sys_status_key()
    return data


@router.post("/api/system/academic")
async def toggle_academic(req: Request):
    b = await req.json()
    return _set_academic(bool(b.get("enabled")))


@router.post("/api/system/restart")
async def system_restart():
    def _go():
        try:
            subprocess.Popen([cfg.SUPERVISORCTL, "-c", cfg.SUPERVISOR_INI, "restart", "comfyui"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        except Exception:
            pass
        time.sleep(1.0)
        os._exit(0)
    threading.Thread(target=_go, daemon=True).start()
    return {"ok": True, "restarting": ["comfyui", "aistudio"]}


_COMFY_VER_CACHE = {"at": 0.0, "list": []}
_COMFY_SWITCH = {"ver": "", "state": "idle", "at": 0.0}
_COMFY_OFFICIAL_API = "https://api.github.com/repos/Comfy-Org/ComfyUI"
_COMFY_OFFICIAL_TTL = 600
_COMFY_OFFICIAL_CACHE = {"at": 0.0, "list": [], "error": ""}
_COMFY_INSTALL_LOCK = threading.Lock()
_COMFY_INSTALL = {"version": "", "state": "idle", "step": "", "message": "", "error": "", "pct": 0, "at": 0.0}
_COMFY_TAG_RE = re.compile(r"^v?(\d+\.\d+\.\d+)$")


def _ver_key(s):
    try:
        return tuple(int(x) for x in s.split("."))
    except Exception:
        return (0,)


def _comfy_dir():
    try:
        txt = open(cfg.SUPERVISOR_INI, encoding="utf-8").read()
        m = re.search(r"\[program:comfyui\]([\s\S]*?)(?=\n\[|\Z)", txt)
        if m:
            dm = re.search(r"^directory=(.+)$", m.group(1), re.M)
            if dm:
                return dm.group(1).strip()
    except Exception:
        pass
    return "/opt/ComfyUI"


def _read_comfy_version(dirpath):
    for rel in ("comfyui_version.py", "ComfyUI/comfyui_version.py"):
        p = os.path.join(dirpath, rel)
        if os.path.isfile(p):
            try:
                mm = re.search(r"__version__\s*=\s*[\x22\x27]([^\x22\x27]+)", open(p, encoding="utf-8").read())
                if mm:
                    return mm.group(1)
            except Exception:
                pass
    return ""


def _comfy_version():
    v = _read_comfy_version(_comfy_dir())
    if v:
        return v
    return _read_comfy_version("/opt/ComfyUI")


def _comfy_local_dirs():
    out = []
    cur = os.path.realpath(_comfy_dir())
    try:
        names = sorted(os.listdir("/opt"))
    except Exception:
        names = []
    for name in names:
        if "comfyui" not in name.lower():
            continue
        full = os.path.join("/opt", name)
        if not os.path.isdir(full):
            continue
        v = _read_comfy_version(full)
        if v:
            out.append({"version": v, "path": full, "current": os.path.realpath(full) == cur})
    return out


def _comfy_prune(keep=3):
    """本地只保留最新 N 个 ComfyUI 版本（同时保留当前版本与共享目录 /opt/ComfyUI），删除更早的版本目录。"""
    cur = os.path.realpath(_comfy_dir())
    base = os.path.realpath("/opt/ComfyUI")
    items = _comfy_local_dirs()
    ordered = sorted(items, key=lambda it: _ver_key(it["version"]), reverse=True)
    keep_vers = []
    for it in ordered:
        if it["version"] not in keep_vers:
            keep_vers.append(it["version"])
        if len(keep_vers) >= max(1, int(keep)):
            break
    removed = []
    for it in ordered:
        full = it["path"]
        rp = os.path.realpath(full)
        if it["version"] in keep_vers or rp == cur or rp == base:
            continue
        try:
            if os.path.islink(full):
                continue
            shutil.rmtree(full)
            removed.append({"version": it["version"], "path": full})
        except Exception:
            pass
    return {"kept": keep_vers, "removed": removed}


async def _comfy_github_get(path):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "Miseva-Studio"}
    async with httpx.AsyncClient(timeout=20, follow_redirects=True, headers=headers) as client:
        r = await client.get(_COMFY_OFFICIAL_API + path)
        if r.status_code in (403, 429):
            reset = r.headers.get("x-ratelimit-reset") or ""
            tip = ""
            if reset.isdigit():
                tip = time.strftime("%H:%M", time.localtime(int(reset)))
            raise RuntimeError("GitHub API 限流" + (("，约 %s 后恢复" % tip) if tip else ""))
        if r.status_code >= 400:
            raise RuntimeError("GitHub API HTTP %d" % r.status_code)
        return r.json()


def _official_from_release(rel):
    if not isinstance(rel, dict):
        return None
    tag = str(rel.get("tag_name") or "").strip()
    m = _COMFY_TAG_RE.match(tag)
    if not m or rel.get("draft") or rel.get("prerelease"):
        return None
    return {"version": m.group(1), "tag": tag if tag.startswith("v") else "v" + tag,
            "name": str(rel.get("name") or tag), "published_at": str(rel.get("published_at") or ""),
            "release_id": rel.get("id") or 0, "notes": str(rel.get("body") or "")[:1200],
            "url": str(rel.get("html_url") or "")}


@router.get("/api/comfy/official")
async def comfy_official(refresh: int = 0):
    now = time.time()
    err = ""
    cache = _COMFY_OFFICIAL_CACHE
    if refresh or not cache["list"] or (now - cache["at"] > _COMFY_OFFICIAL_TTL):
        try:
            rows = await _comfy_github_get("/releases?per_page=30&page=1")
            items = [e for e in (_official_from_release(r) for r in (rows if isinstance(rows, list) else [])) if e]
            cache.update(at=now, list=items, error="")
        except Exception as e:
            err = str(e)[:200] or e.__class__.__name__
            cache["error"] = err
    local = await asyncio.to_thread(_comfy_local_dirs)
    cur = _comfy_version()
    inst = {i["version"] for i in local}
    versions = []
    for it in cache["list"]:
        row = dict(it)
        row["installed"] = row["version"] in inst
        row["current"] = row["version"] == cur
        versions.append(row)
    return {"ok": bool(versions), "versions": versions, "current": cur,
            "installed": sorted(inst, key=_ver_key, reverse=True),
            "fetched_at": cache["at"], "error": err or cache.get("error") or "", "source": "github-api"}


def _comfy_git_mirrors():
    raw = (os.environ.get("AISTUDIO_COMFY_GIT_MIRRORS") or "").strip()
    urls = [u.strip() for u in raw.split(",") if u.strip()] if raw else [
        "https://gitcode.com/gh_mirrors/co/ComfyUI.git",
        "https://gitee.com/mirrors/ComfyUI.git",
        "https://github.com/Comfy-Org/ComfyUI.git",
    ]
    out = []
    for u in urls:
        try:
            p = urlparse(u)
        except Exception:
            continue
        if p.scheme == "https" and p.hostname and not p.username and not p.password:
            out.append(u)
    return out


def _comfy_link_shared(target):
    base = "/opt/ComfyUI"
    for name in ("models", "custom_nodes", "input", "output", "user"):
        src = os.path.join(base, name)
        if not os.path.exists(src):
            continue
        dst = os.path.join(target, name)
        try:
            if os.path.islink(dst) or os.path.isfile(dst):
                os.unlink(dst)
            elif os.path.isdir(dst):
                shutil.rmtree(dst)
            os.symlink(src, dst)
        except Exception:
            pass


def _comfy_verify_tree(root, tree_sha):
    """用 GitHub 官方 commit 的 tree sha 校验解压后的源码树（防镜像篡改源码包）。"""
    if not re.match(r"^[a-f0-9]{40}$", str(tree_sha or "")):
        return False
    gd = os.path.join(os.path.dirname(root), ".verify_git")
    shutil.rmtree(gd, ignore_errors=True)
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["HOME"] = os.path.dirname(root)
    try:
        pr = subprocess.run(["git", "init", "--quiet", "--bare", gd], timeout=30, capture_output=True, text=True, env=env)
        if pr.returncode != 0:
            return False
        env["GIT_DIR"] = gd
        env["GIT_WORK_TREE"] = root
        pr = subprocess.run(["git", "add", "-A", "--force", "."], timeout=240, capture_output=True, text=True, env=env, cwd=root)
        if pr.returncode != 0:
            return False
        pr = subprocess.run(["git", "write-tree"], timeout=60, capture_output=True, text=True, env=env, cwd=root)
        got = (pr.stdout or "").strip().lower()
        return pr.returncode == 0 and got == tree_sha.lower()
    except Exception:
        return False
    finally:
        shutil.rmtree(gd, ignore_errors=True)


def _comfy_download_tree(ver, tag, commit, tmp, tree=""):
    """下载/解压 ComfyUI 官方源码：优先 git 镜像（校验 commit + 版本），失败回退 HTTP 镜像。"""
    tag = tag if str(tag).startswith("v") else "v" + str(tag)
    os.makedirs(tmp, exist_ok=True)
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update({"GIT_TERMINAL_PROMPT": "0", "GIT_CONFIG_NOSYSTEM": "1"})
    errs = []
    for url in _comfy_git_mirrors():
        host = urlparse(url).hostname or url
        with _COMFY_INSTALL_LOCK:
            _COMFY_INSTALL.update(step="下载", message="正在从镜像克隆 ComfyUI %s：%s" % (tag, host))
        d = os.path.join(tmp, "repo")
        shutil.rmtree(d, ignore_errors=True)
        try:
            pr = subprocess.run(["git", "clone", "--quiet", "--depth", "1", "--branch", tag, url, d],
                                timeout=240, capture_output=True, text=True, env=env)
            if pr.returncode != 0:
                raise RuntimeError((pr.stderr or "git clone 失败").strip()[:160])
            if commit:
                rr = subprocess.run(["git", "-C", d, "rev-parse", "HEAD"], timeout=20, capture_output=True, text=True)
                sha = (rr.stdout or "").strip().lower()
                if sha and sha != commit.lower():
                    raise RuntimeError("镜像提交 %s 与官方 %s 不一致" % (sha[:10], commit[:10]))
            vr = _read_comfy_version(d)
            if not vr:
                raise RuntimeError("源码缺少 comfyui_version.py")
            if vr.lstrip("v") != ver:
                raise RuntimeError("源码版本为 %s，与目标 %s 不一致" % (vr, ver))
            shutil.rmtree(os.path.join(d, ".git"), ignore_errors=True)
            return d
        except Exception as e:
            errs.append("%s：%s" % (host, str(e)[:120]))
            shutil.rmtree(d, ignore_errors=True)
    gh_archive = "https://github.com/Comfy-Org/ComfyUI/archive/refs/tags/%s.tar.gz" % tag
    for name, u in _mirror_candidates(gh_archive):
        with _COMFY_INSTALL_LOCK:
            _COMFY_INSTALL.update(step="下载", message="正在从 %s 下载 ComfyUI %s 源码包…" % (name, tag))
        ap = os.path.join(tmp, "src.tgz")
        try:
            total = 0
            with httpx.stream("GET", u, timeout=httpx.Timeout(connect=15, read=120, write=30, pool=15), follow_redirects=True) as r:
                if r.status_code >= 400:
                    raise RuntimeError("HTTP %d" % r.status_code)
                with open(ap, "wb") as f:
                    for chunk in r.iter_bytes():
                        total += len(chunk)
                        if total > 200 * 1024 * 1024:
                            raise RuntimeError("源码包过大")
                        f.write(chunk)
            ex = os.path.join(tmp, "ex")
            shutil.rmtree(ex, ignore_errors=True)
            os.makedirs(ex, exist_ok=True)
            with tarfile.open(ap, "r:*") as tf:
                for mem in tf.getmembers():
                    nm = mem.name.lstrip("./")
                    if nm.startswith("/") or ".." in nm.split("/"):
                        raise RuntimeError("源码包包含非法路径")
                try:
                    tf.extractall(ex, filter="data")
                except TypeError:
                    tf.extractall(ex)
            tops = [os.path.join(ex, n) for n in os.listdir(ex) if os.path.isdir(os.path.join(ex, n))]
            root = tops[0] if len(tops) == 1 else ex
            vr = _read_comfy_version(root)
            if vr.lstrip("v") != ver:
                raise RuntimeError("源码版本为 %s，与目标 %s 不一致" % (vr or "?", ver))
            if tree and not _comfy_verify_tree(root, tree):
                raise RuntimeError("源码包内容与官方提交树不一致，已拒绝")
            return root
        except Exception as e:
            errs.append("%s：%s" % (name, str(e)[:120]))
            try:
                os.remove(ap)
            except Exception:
                pass
    raise RuntimeError("全部源下载失败：" + "；".join(errs)[:300])


def _comfy_install_job(ver, tag, commit, tree=""):
    tmp = "/tmp/comfy_install_%s_%d" % (ver.replace(".", "_"), int(time.time()))
    try:
        src = _comfy_download_tree(ver, tag, commit, tmp, tree)
        target = "/opt/ComfyUI-%s" % ver
        with _COMFY_INSTALL_LOCK:
            _COMFY_INSTALL.update(step="安装", message="正在安装到 %s 并挂载共享目录…" % target)
        bak = None
        if os.path.exists(target):
            bak = target + ".old.%d" % int(time.time())
            os.rename(target, bak)
        try:
            shutil.move(src, target)
            _comfy_link_shared(target)
            if not _read_comfy_version(target):
                raise RuntimeError("安装后未找到 comfyui_version.py")
        except Exception:
            shutil.rmtree(target, ignore_errors=True)
            if bak and os.path.exists(bak):
                os.rename(bak, target)
            raise
        if bak:
            shutil.rmtree(bak, ignore_errors=True)
        try:
            _comfy_prune(3)
        except Exception:
            pass
        with _COMFY_INSTALL_LOCK:
            _COMFY_INSTALL.update(state="done", step="完成", message="已安装 ComfyUI %s，可切换到该版本（本地仅保留最新 3 个版本）" % ver, error="", pct=100, at=time.time())
    except Exception as e:
        with _COMFY_INSTALL_LOCK:
            _COMFY_INSTALL.update(state="failed", step="失败", message="", error=(str(e)[:300] or e.__class__.__name__), at=time.time())
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@router.post("/api/comfy/install")
async def comfy_install(req: Request):
    try:
        b = await req.json()
    except Exception:
        b = {}
    ver = str((b or {}).get("version") or "").strip().lstrip("v")
    if not re.match(r"^\d+\.\d+\.\d+$", ver):
        raise HTTPException(400, "版本号无效，格式如 0.50.0")
    items = await asyncio.to_thread(_comfy_local_dirs)
    if any(i["version"] == ver for i in items):
        return {"ok": True, "installed": True, "version": ver, "state": "done", "message": "该版本已安装"}
    with _COMFY_INSTALL_LOCK:
        if _COMFY_INSTALL.get("state") == "running":
            raise HTTPException(409, "已有 ComfyUI 下载安装任务进行中：" + str(_COMFY_INSTALL.get("version") or ""))
        _COMFY_INSTALL.update(version=ver, state="running", step="查询", message="正在查询官方版本信息…", error="", pct=0, at=time.time())
    tag = "v" + ver
    try:
        rel = await _comfy_github_get("/releases/tags/" + quote(tag))
        ent = _official_from_release(rel)
        if not ent or ent.get("version") != ver:
            raise RuntimeError("不是官方稳定版本（vX.Y.Z）")
        cm = await _comfy_github_get("/commits/" + quote(tag))
        commit = str((cm or {}).get("sha") or "").strip().lower()
        if not re.match(r"^[a-f0-9]{40}$", commit):
            raise RuntimeError("无法解析官方提交编号")
        tree = str((((cm or {}).get("commit") or {}).get("tree") or {}).get("sha") or "").strip().lower()
        if not re.match(r"^[a-f0-9]{40}$", tree):
            raise RuntimeError("无法解析官方提交树")
    except HTTPException:
        with _COMFY_INSTALL_LOCK:
            _COMFY_INSTALL.update(state="idle", step="", message="", error="", at=time.time())
        raise
    except Exception as e:
        msg = str(e)[:200] or e.__class__.__name__
        with _COMFY_INSTALL_LOCK:
            _COMFY_INSTALL.update(state="failed", step="查询", message="", error=msg, at=time.time())
        raise HTTPException(502, "查询官方版本失败：" + msg)
    threading.Thread(target=_comfy_install_job, args=(ver, tag, commit, tree), daemon=True).start()
    return {"ok": True, "installed": False, "version": ver, "state": "running", "message": "已开始下载安装"}


@router.get("/api/comfy/install/status")
def comfy_install_status():
    with _COMFY_INSTALL_LOCK:
        return dict(_COMFY_INSTALL)


@router.get("/api/comfy/versions")
async def comfy_versions(refresh: int = 0):
    cur = _comfy_version()
    items = await asyncio.to_thread(_comfy_local_dirs)
    vers = sorted({i["version"] for i in items} | ({cur} if cur else set()), key=_ver_key, reverse=True)
    return {"current": cur, "versions": vers, "items": items, "count": len(vers)}


def _set_comfy_dir(path):
    ini = cfg.SUPERVISOR_INI
    txt = open(ini, encoding="utf-8").read()
    def _rep(m):
        body = m.group(1)
        if re.search(r"^directory=", body, re.M):
            body = re.sub(r"^directory=.*$", lambda _d: "directory=" + path, body, flags=re.M)
        else:
            body = "\ndirectory=" + path + body
        return "[program:comfyui]" + body
    txt2 = re.sub(r"\[program:comfyui\]([\s\S]*?)(?=\n\[|\Z)", _rep, txt, count=1)
    open(ini, "w", encoding="utf-8").write(txt2)


def _supervisord_reload():
    """让 supervisord 重新读取 supervisor.ini（本机 Go 版只更新进程定义，需再 stop/start 才用新目录）。"""
    pid = 0
    try:
        txt = open(cfg.SUPERVISOR_INI, encoding="utf-8").read()
        m = re.search(r"^pidfile=(.+)$", txt, re.M)
        pf = m.group(1).strip() if m else "/tmp/aistudio-supervisord.pid"
        if os.path.isfile(pf):
            pid = int(open(pf).read().strip())
    except Exception:
        pid = 0
    if not pid:
        try:
            pid = int(open("/tmp/aistudio-supervisord.pid").read().strip())
        except Exception:
            pid = 0
    if not pid:
        return False
    try:
        os.kill(pid, signal.SIGHUP)
        time.sleep(1.5)
        return True
    except Exception:
        return False


def _comfy_restart(ctl):
    """重载 supervisord 配置后停止再启动 comfyui（只改 ini + restart 不生效的实现也适用）。"""
    _supervisord_reload()
    try:
        subprocess.run(ctl + ["stop", "comfyui"], timeout=60, capture_output=True)
        time.sleep(2.0)
        subprocess.run(ctl + ["start", "comfyui"], timeout=60, capture_output=True)
        return
    except Exception:
        pass
    try:
        subprocess.run(ctl + ["restart", "comfyui"], timeout=60, capture_output=True)
    except Exception:
        pass


def _comfy_switch_job(prev, ver):
    ctl = [cfg.SUPERVISORCTL, "-c", cfg.SUPERVISOR_INI]
    curdir = _comfy_dir()
    try:
        req = os.path.join(curdir, "requirements.txt")
        if os.path.isfile(req):
            base = [cfg.PYTHON_BIN, "-m", "pip", "install", "-q", "--disable-pip-version-check", "--timeout", "20", "-r", req]
            pr = subprocess.run(base, timeout=300, capture_output=True)
            if pr.returncode != 0:
                # 默认 pip 源可能缺新版本传递依赖，回退补充阿里云源再试一次
                subprocess.run(base + ["--extra-index-url", "https://mirrors.aliyun.com/pypi/simple/", "--trusted-host", "mirrors.aliyun.com"],
                               timeout=480, capture_output=True)
    except Exception:
        pass
    _comfy_restart(ctl)
    ok = False
    for _ in range(50):
        time.sleep(2)
        try:
            r = httpx.get(cfg.COMFY_URL + "/system_stats", timeout=2)
            if r.status_code == 200:
                ok = True
                break
        except Exception:
            pass
    if ok:
        _COMFY_SWITCH.update(ver=ver, state="done", at=time.time())
        return
    try:
        items = _comfy_local_dirs()
        tdir = _comfy_dir()
        pi = next((i for i in items if i["version"] == prev and i["path"] != tdir), None)
        if pi:
            _set_comfy_dir(pi["path"])
            _comfy_restart(ctl)
            _COMFY_SWITCH.update(ver=prev, state="rolled_back", at=time.time())
            return
    except Exception:
        pass
    _COMFY_SWITCH.update(ver=prev, state="failed", at=time.time())


@router.post("/api/comfy/switch")
async def comfy_switch(req: Request):
    b = await req.json()
    ver = str(b.get("version") or "").strip().lstrip("v")
    if not re.match(r"^\d+\.\d+(\.\d+)?$", ver):
        raise HTTPException(400, "版本号无效")
    cur = _comfy_version()
    if ver == cur:
        return {"ok": True, "version": cur, "changed": False}
    items = await asyncio.to_thread(_comfy_local_dirs)
    tgt = next((i for i in items if i["version"] == ver), None)
    if not tgt:
        raise HTTPException(404, "当前镜像没有内置该版本")
    try:
        _set_comfy_dir(tgt["path"])
    except Exception as e:
        raise HTTPException(500, "更新配置失败：" + str(e)[:160])
    _COMFY_SWITCH.update(ver=ver, state="running", at=time.time())
    threading.Thread(target=_comfy_switch_job, args=(cur, ver), daemon=True).start()
    return {"ok": True, "version": ver, "previous": cur, "restarting": True}


# __CINE_CATALOG_API__: 参考 402 条完整规则/预设/检查/源码原文目录（含子级原貌），按需加载
_CINE_CAT_CACHE = None

@router.get("/api/cinecore-catalog")
def cinecore_catalog_full():
    global _CINE_CAT_CACHE
    import json as _j, os as _os
    if _CINE_CAT_CACHE is None:
        fp = _os.path.abspath(_os.path.join(_os.path.dirname(__file__), "..", "data", "cinecore_catalog_402.json"))
        with open(fp, encoding="utf-8") as _f:
            _CINE_CAT_CACHE = _j.load(_f)
    return _CINE_CAT_CACHE
