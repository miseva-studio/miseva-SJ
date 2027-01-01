"""统一的项目出图画幅解析：创作方案画幅优先，支持显式指定与手动锁定。"""
import re

ASPECT_WH = {
    "16:9": (1344, 768),
    "9:16": (768, 1344),
    "3:4": (960, 1280),
    "4:3": (1152, 864),
    "1:1": (1024, 1024),
    "21:9": (1536, 656),
}


def norm_aspect(v):
    s = str(v or "").strip().replace("：", ":")
    if not s:
        return ""
    m = re.search(r"(\d+)\s*:\s*(\d+)", s)
    if not m:
        return ""
    a, b = int(m.group(1)), int(m.group(2))
    if a <= 0 or b <= 0:
        return ""
    return f"{a}:{b}"


def plan_aspect_of(pid, script_id=""):
    if not pid:
        return ""
    try:
        from . import plan_store
        p = plan_store.effective(pid, script_id) or {}
        a = norm_aspect(p.get("aspect"))
        if a:
            return a
        arr = p.get("aspects") if isinstance(p.get("aspects"), list) else []
        return norm_aspect(arr[0]) if arr else ""
    except Exception:
        return ""


def dims_for_aspect(aspect):
    a = norm_aspect(aspect) or "16:9"
    if a in ASPECT_WH:
        return ASPECT_WH[a]
    try:
        x, y = [int(v) for v in a.split(":")]
        r = x / y
        long_side = 1344
        if r >= 1:
            w = long_side
            h = int(round(long_side / r / 16.0) * 16)
        else:
            h = long_side
            w = int(round(long_side * r / 16.0) * 16)
        return max(256, w), max(256, h)
    except Exception:
        return ASPECT_WH["16:9"]


def resolve_opts_aspect(opts, pid, script_id="", fallback_aspect=""):
    """为 _run_image_task 准备 opts：显式 aspect 或显式 width/height 优先；否则严格跟随创作方案画幅。"""
    o = dict(opts or {})
    exp_a = norm_aspect(o.get("aspect"))
    has_wh = bool(o.get("width") and o.get("height"))
    if exp_a:
        aspect = exp_a
    elif has_wh:
        try:
            w0, h0 = int(o["width"]), int(o["height"])
            import math
            g = math.gcd(w0, h0) or 1
            aspect = f"{w0 // g}:{h0 // g}"
        except Exception:
            aspect = plan_aspect_of(pid, script_id) or fallback_aspect or "16:9"
        return o
    else:
        aspect = plan_aspect_of(pid, script_id) or norm_aspect(fallback_aspect) or "16:9"
    w, h = dims_for_aspect(aspect)
    o["aspect"] = aspect
    o["size"] = f"{w}x{h}"
    o["width"] = w
    o["height"] = h
    return o
