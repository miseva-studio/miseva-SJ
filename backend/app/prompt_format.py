"""导演台提示词格式与工作流能力推导（单一事实源）。

规则对齐参考机（影核 CineCore）：
- 格式不由用户手选或创作方案默认值决定，而由「当前工作流图槽能力 + 实际绑定的首/尾帧 + 模型族」推导。
- H3 家族（H3 底模、HyperFlow GGUF H3、Pika H3 等）：支持 Picture/Audio/Video 标签，按格式输出六段或三栏。
- 非 H3 家族（LTX 2.5、Wan 等）：不吃 <Picture> 标签，输出连贯自然语言（freeform），素材靠图槽与外观文字生效。
- 首尾帧工作流只有首帧时按图生首帧（fl2va / I2VA）处理，不虚构尾帧 Picture 2。
"""
import json
import math
import re

I2VA_INSTRUCTION = "For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced."

H3_FIELDS_SIX = (
    "subject_definitions", "summary", "retention_analysis",
    "detailed_description", "overall_soundscape", "non_diegetic_music",
)
H3_FIELDS_THREE = (
    "integrated_multimodal_description", "overall_soundscape", "non_diegetic_music",
)
H3_ALL_FIELD_RE = re.compile(
    r"^\s*(?:#{1,6}\s*|\*\*)?(?:"
    + "|".join(H3_FIELDS_SIX + H3_FIELDS_THREE)
    + r")\s*(?:\*\*)?\s*[:：]\s*", re.I
)
TAG_ANY_RE = re.compile(r"<(?:Picture|Image|Subject|Audio|Video)\s+\d+\s*>", re.I)
TAG_PICTURE_RE = re.compile(r"<(?:Picture|Image)\s+(\d+)\s*>", re.I)


def _jload(v, default=None):
    if isinstance(v, (dict, list)):
        return v
    try:
        return json.loads(v) if v else (default if default is not None else {})
    except Exception:
        return default if default is not None else {}


def _mapping_list(e, key):
    m = (e or {}).get("mapping") or {}
    v = m.get(key)
    if isinstance(v, list):
        return v
    return [] if not v else [v]


def entry_slots(e):
    im = _mapping_list(e, "images")
    au = _mapping_list(e, "audios")
    vd = _mapping_list(e, "videos")
    req = (e or {}).get("required") or {}

    def _ri(k):
        try:
            return int(req.get(k) or 0)
        except Exception:
            return 0

    lo = (e or {}).get("durationMin")
    hi = (e or {}).get("durationMax")
    try:
        lo = float(lo) if lo is not None and str(lo).strip() != "" else None
    except Exception:
        lo = None
    try:
        hi = float(hi) if hi is not None and str(hi).strip() != "" else None
    except Exception:
        hi = None
    sec_map = (e or {}).get("mapping", {}).get("seconds")
    by_input = (lo is None or hi is None) or (sec_map in (None, "", []))
    try:
        fps = float((e or {}).get("secondsToFrames") or 0)
    except Exception:
        fps = 0.0
    return {
        "img_cap": len(im),
        "aud_cap": len(au),
        "vid_cap": len(vd),
        "img_req": _ri("images"),
        "aud_req": _ri("audios"),
        "vid_req": _ri("videos"),
        "duration_min": lo,
        "duration_max": hi,
        "duration_by_input": by_input,
        "seconds_to_frames": fps or None,
        "frame_mode": str((e or {}).get("frameMode") or "").strip().lower(),
        "default_seconds": (e or {}).get("defaultSeconds"),
    }


def is_h3_workflow(wid, e=None, default_unet=""):
    text = " ".join([str(wid or "").lower(), str((e or {}).get("mode") or "").lower(), str(default_unet or "").lower()])
    if "ltx" in text:
        return False
    if re.search(r"(?:^|[/_-])wan[-_0-9]", text) or str(wid or "").lower().startswith("wan"):
        return False
    return True


def align_ltx_frames(seconds, fps=24.0):
    """LTX 帧数对齐 8n+1；返回 (帧数, 实际秒数)。"""
    fps = float(fps or 24.0)
    s = max(1.0, float(seconds or 5.0))
    frames = max(9, 8 * int(round((s * fps - 1.0) / 8.0)) + 1)
    return frames, frames / fps


def feed_mode_for(wid, e, params=None, n_img=0, prompt="", img_cap_override=None):
    """纯自动识别投喂模式（参考机按载荷/路由识别思想，无手动模式参数）：
    - 首尾帧档且绑图不超载（≤2 图）→ flf
    - 绑图数超过当前档图容量（如 LTX 单图档却绑 2~3 图），或多参档已有参考图，或多参六段稿且多图 → ref2va
    - 其余按档能力归 fl2va / t2va
    """
    e = e or {}
    name = str(e.get("name") or "")
    img_cap = len(_mapping_list(e, "images")) if img_cap_override is None else int(img_cap_override)
    multi_ref = bool(e.get("multiRef"))
    is_flf_wf = str(e.get("frameMode") or "").lower() == "flf" or "首尾" in name or str(wid) == "ltx25-fl2v"
    n_img = int(n_img or 0)
    is_six_prompt = bool(prompt and re.search(r"subject_definitions\s*:", str(prompt), re.I))
    if is_flf_wf and not multi_ref and n_img <= 2:
        return "flf"
    if n_img > img_cap and n_img >= 2:
        return "ref2va"
    if multi_ref and (n_img >= 1 or is_six_prompt):
        return "ref2va"
    if n_img >= 2 and (multi_ref or is_six_prompt or img_cap <= 1):
        return "ref2va"
    if img_cap == 0:
        return "t2va"
    if is_flf_wf:
        return "flf"
    if multi_ref:
        return "ref2va"
    return "fl2va"


_DUR_RANGE_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*(?:s|秒)?\s*(?:[-~—–]|至|到){1}\s*(\d+(?:\.\d+)?)\s*(?:s|秒)?\s*$", re.I)
_DUR_SINGLE_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*(?:s|秒)?\s*$", re.I)


def parse_duration_range(v):
    """解析方案时长为 (lo, hi) 整数秒：支持 15 / 15s / 15秒 固定值与 10-15 / 10~15 / 10至15 区间；非法返回 None。"""
    if v is None:
        return None
    s = str(v).strip()
    if not s:
        return None
    m = _DUR_RANGE_RE.match(s)
    if m:
        a, b = float(m.group(1)), float(m.group(2))
        lo, hi = max(1, int(round(min(a, b)))), max(1, int(round(max(a, b))))
        return (lo, hi)
    m = _DUR_SINGLE_RE.match(s)
    if m:
        n = max(1, int(round(float(m.group(1)))))
        return (n, n)
    return None


def plan_duration_range(pid, script_id=""):
    """读取项目当前生效创作方案的 output.duration 解析为 (lo, hi)；未设置或非法返回 None。"""
    if not pid:
        return None
    try:
        from . import plan_store
        eff = plan_store.effective(pid, script_id or "") or {}
        out = eff.get("output") if isinstance(eff.get("output"), dict) else {}
        return parse_duration_range(out.get("duration"))
    except Exception:
        return None


_NUM_DUR_WORD = r"(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|sixty|\d+(?:\.\d+)?)"


def normalize_duration_text(text, dur_sec):
    """把提示词正文中描述总时长的英文秒数表述统一为 dur_sec（如 across the full six seconds -> across the full 15 seconds）。"""
    t = str(text or "")
    if not t or not dur_sec:
        return t
    ds = ("%g" % float(dur_sec))
    # 修饰语 + 数词/数字 + seconds
    pat1 = re.compile(r"\b((?:across|through|throughout|over|for|during|lasting|lasts|spans|spanning|totaling|totalling)\s+(?:the\s+)?(?:full\s+|entire\s+|whole\s+)?)(" + _NUM_DUR_WORD + r")(\s+seconds?\b)", re.I)
    t = pat1.sub(lambda m: m.group(1) + ds + m.group(3), t)
    # full/entire X seconds
    pat2 = re.compile(r"\b((?:full|entire|whole)\s+)(" + _NUM_DUR_WORD + r")(\s+seconds\b)", re.I)
    t = pat2.sub(lambda m: m.group(1) + ds + m.group(3), t)
    # a six-second shot / a six second clip
    pat3 = re.compile(r"\b(" + _NUM_DUR_WORD + r")(\s*-\s*second|\s+second)(\s+(?:shot|take|clip|segment|video)\b)", re.I)
    t = pat3.sub(lambda m: ds + m.group(2) + m.group(3), t)
    return t


def fix_false_weak_reference(text):
    """若主体在定义行已绑定 <Picture K>，retention 行却仍写 no image asset is bound / weak_reference，修正为 fully_preserved 并指向对应图。"""
    t = str(text or "")
    if "no image asset is bound" not in t.lower():
        return t
    subj_pic = {}
    for m in re.finditer(r"<Subject\s+(\d+)>[^\n]*?<Picture\s+(\d+)>", t, re.I):
        subj_pic[int(m.group(1))] = int(m.group(2))
    if not subj_pic:
        return t
    out_lines = []
    for ln in t.splitlines():
        ms = re.match(r"^(\s*<Subject\s+(\d+)>\s*\([^\n]*?\)\s*:\s*)(.*)$", ln)
        if ms and int(ms.group(2)) in subj_pic and "no image asset is bound" in ms.group(3).lower():
            pk = subj_pic[int(ms.group(2))]
            ln = ms.group(1) + "fully_preserved — identity, appearance and key visual details follow <Picture %d> consistently." % pk
        out_lines.append(ln)
    return "\n".join(out_lines)


def derive_format(wid, e, params=None, slots=None, shot_duration=None, is_h3=None, default_unet="", prompt=""):
    """根据工作流 entry、参数与槽位推导提示词目标格式与时长。

    返回 dict 关键字段：
      kind: h3_ref2va | h3_fl2va | h3_flf | h3_t2va | freeform
      is_h3, prompt_model, use_tags, dur_sec, fps, ...（含 entry_slots 全部字段）
    """
    params = params if isinstance(params, dict) else {}
    slots = slots if isinstance(slots, dict) else {}
    slots_meta = entry_slots(e)
    if is_h3 is None:
        is_h3 = is_h3_workflow(wid, e, default_unet)

    imgs = [x for x in (slots.get("img") or []) if str(x or "").strip()]
    auds = [x for x in (slots.get("aud") or []) if str(x or "").strip()]
    vids = [x for x in (slots.get("vid") or []) if str(x or "").strip()]
    n_img = len(imgs)

    if not is_h3:
        kind = "freeform"
    elif slots_meta["img_cap"] == 0:
        kind = "h3_t2va"
    elif slots_meta["frame_mode"] == "flf":
        kind = "h3_flf" if n_img >= 2 else "h3_fl2va"
    else:
        kind = "h3_ref2va"

    feed_mode = feed_mode_for(wid, e, params=params, n_img=n_img, prompt=prompt)
    multi_ref = bool((e or {}).get("multiRef"))
    prompt_model = "h3" if kind != "freeform" else ("ltx25" if ("ltx" in str(wid or "").lower() or not str(wid or "").startswith("wan")) else "wan")

    # 时长：优先 params.duration（已与 shots.duration 同步），其次 shot_duration，再其次工作流默认
    dur = None
    for cand in (params.get("duration"), shot_duration, slots_meta["default_seconds"], 8):
        try:
            f = float(str(cand).replace("s", "").strip())
            if f > 0:
                dur = f
                break
        except Exception:
            continue
    if dur is None:
        dur = 8.0
    dur_raw = dur
    lo, hi = slots_meta["duration_min"], slots_meta["duration_max"]
    if not slots_meta["duration_by_input"]:
        if lo is not None and dur < lo:
            dur = lo
        if hi is not None and dur > hi:
            dur = hi

    fps = slots_meta["seconds_to_frames"] or 24.0
    aligned_sec = dur
    if slots_meta["seconds_to_frames"]:
        _fr, aligned_sec = align_ltx_frames(dur, fps)

    return {
        **slots_meta,
        "wid": str(wid or ""),
        "kind": kind,
        "is_h3": is_h3,
        "multi_ref": multi_ref,
        "feed_mode": feed_mode,
        "prompt_model": prompt_model,
        "use_tags": kind in ("h3_ref2va", "h3_fl2va", "h3_flf"),
        "n_img": n_img,
        "n_aud": len(auds),
        "n_vid": len(vids),
        "dur_sec": int(round(dur)) if abs(dur - round(dur)) < 0.01 else round(dur, 2),
        "dur_raw": round(float(dur_raw), 2),
        "aligned_sec": round(aligned_sec, 3),
    }


def flf_instruction(dur_sec, last_shot=1):
    s = ("%0.2f" % float(dur_sec or 8)).rstrip("0").rstrip(".")
    # 参考机使用 toFixed(2)（保留两位小数），如 8.00-second
    s2 = "%.2f" % float(dur_sec or 8)
    return (
        "How the reference pictures align with the target video — Picture 1 (from Shot 1) aligns with the 0.00-second mark "
        "of the target video; Picture 2 (from Shot %d) aligns with the %s-second mark of the target video." % (max(1, int(last_shot or 1)), s2)
    )


def official_first_line(kind, dur_sec=8, last_shot=1, has_first=True):
    if kind == "h3_fl2va" and has_first:
        return I2VA_INSTRUCTION
    if kind == "h3_flf" and has_first:
        return flf_instruction(dur_sec, last_shot)
    return ""


_H3_THREE_RULES = (
    "【输出格式硬契约】只输出三个字段，字段名各占一行并以英文冒号结尾，顺序固定、一个都不能缺、不能改名：\n"
    "integrated_multimodal_description:\noverall_soundscape:\nnon_diegetic_music:\n"
    "字段要求：\n"
    "- integrated_multimodal_description：先用 1~2 句英文交代画风、色板与光线，再从 [Shot 1] 开始画面叙述，写清景别、运镜、人物动作与表情、场景环境、光线氛围；后续真实切镜才写 [Shot N] At MM:SS.mmm（时间码必须严格小于本段总时长）；对白写 <d>[Chinese] 原台词</d>（台词保留原语言，一字不改）。%s\n"
    "- overall_soundscape：写环境声、动作音效、对白声场等；non_diegetic_music：写背景配乐；没有配乐时字段名单独一行「non_diegetic_music:」，下一行写 N/A。\n"
    "- 每个字段都必须写出实际内容；除 non_diegetic_music 外禁止写 N/A、None、无、暂无、TBD 等占位符。\n"
    "- 字段内容用英文（对白、歌词、画面内文字保留原语言）；直接输出正文，不要解释、不要 Markdown 代码块、不要额外标题或编号。"
)

_H3_REF2VA_SYSTEM = (
    "你是短剧导演与 MiniMax H3 视频提示词专家。本段使用 H3 Ref2VA 多参考模式（ref2va），必须严格输出 H3 官方六段式："
    "六个字段名各占一行并以英文冒号结尾，顺序固定、一个都不能缺、顺序不能换：\n"
    "subject_definitions:\nsummary:\nretention_analysis:\ndetailed_description:\noverall_soundscape:\nnon_diegetic_music:\n"
    "字段要求（严格遵守编号铁律与引用规则）：\n"
    "- 【编号铁律】素材清单里的顺序＝标签号＝实际提交给模型的参考文件顺序：第 1 张图就是 <Picture 1>、第 2 张图就是 <Picture 2>，依此类推；"
    "一张不许跳、不许换、编号绝不许错位！严禁写出超过本稿实际图片张数的 <Picture K>，严禁写 <Picture 0>。<Audio K>/<Video K> 同理只能引用清单中列出的编号。\n"
    "- subject_definitions：每个 <Subject N> 单独占一行，按本镜实际角色、场景、道具分别立主体。"
    "【关键】有参考图的每个 <Subject N> 定义行内必须明确引用对应的 <Picture K>，推荐写成 \"<Subject 1> is the ... from <Picture 1>, ...\"（主体标签 is 身份或物名 from 对应图号）；"
    "模型与系统正是通过定义行内的 <Picture K> 把主体与第 K 张输入图绑定的，漏写 <Picture K> 就等于这张图没被引用！"
    "角色、场景、道具参考图都各自有对应的 <Subject N> 行和 <Picture K>；同一张参考图只并入一个主 Subject 行，同一角色的多张参考图合并到同一个 <Subject N> 行并写清每张 <Picture K> 的分工（如面容/全身/材质）。"
    "只写参考图真实可见的身份、服装、环境、材质，不虚构；音频写 \"<Audio 1> is the voice-timbre reference for <Subject 1> (S1).\"；本稿没有参考图时立纯文字主体且不写任何 <Picture>/<Audio>/<Video> 标签。\n"
    "- summary：用 1~2 句英文概括本段主事件（有参考素材时以 [reference generation] 起头），只使用已定义的标签。\n"
    "- retention_analysis：严格一行一个标签，每个定义过的 <Subject N> 都要有一行，形如 \"<Subject 1> (appears in [Shot 1]): fully_preserved — brief English reason\"；"
    "Subject 条目必须注明实际出场镜头；画面保留值只用 fully_preserved / partially_preserved / attribute_transfer / weak_reference（同一角色仅新增动作仍用 fully_preserved）；"
    "音频保留值只用 fully_copy / partially_copy / reference / weak_reference；本段绝不出现 (Sx)。\n"
    "- detailed_description：先用 1 句英文交代统一的画风、色板与光线，随后必须以 [Shot 1] 开始画面叙述（[Shot 1] 后面严禁加 At 时间码），点名本镜出场的 <Subject N> 并在动作描写中持续用 <Subject N> 指代各角色/场景/道具"
    "（每个绑定参考图的主体都要在画面中真实出场发挥作用，不要让某张参考图对应的主体全程消失）；写清景别、运镜、人物动作与表情、场景环境、光线氛围；"
    "只有真实切镜才另起 [Shot N] 且 N≥2 时必须紧跟 At MM:SS.mmm（形如 [Shot 2] At 00:04.500，时间码严格小于总时长）；不需要切镜时全篇只保留 [Shot 1] 单镜头叙述；"
    "对白写 <d>[Chinese] 台词</d>（原台词一字不改保留原语言），同一说话人固定用 (S1)、(S2) 编号；只引用素材清单里实际给出的参考标签编号。\n"
    "- overall_soundscape：只写环境声、动作音效、对白声场等已知剧内声音，不重复画面；non_diegetic_music：写已指定的画外配乐，没有配乐时字段名单独一行「non_diegetic_music:」下一行写 N/A。\n"
    "- 字段内容用英文（对白、歌词、画面内文字保留原语言）；直接输出六段正文，不要解释、不要 Markdown 代码块、不要额外标题或编号。\n"
)


def build_system_and_ctx_contract(kind, prompt_model, profile, dur_sec, roster_text=""):
    """返回 (system_text, model_for_compose, use_skill_tools)。"""
    dur_txt = ("%g" % float(dur_sec))
    if kind == "h3_ref2va":
        ros_block = ("\n【本稿投喂素材清单（顺序＝标签号＝模型实际输入顺序，严格对号）】\n" + str(roster_text).strip() + "\n") if roster_text else ""
        return _H3_REF2VA_SYSTEM + ros_block + f"\n【本段时长】本段出片总时长为 {dur_txt} 秒，所有 [Shot N] At MM:SS.mmm 时间码必须大于 0 且严格小于 {dur_txt} 秒，动作与对白量要能在 {dur_txt} 秒内自然完成。再次强调：N≥2 的 [Shot N] 必须写成 [Shot N] At MM:SS.mmm，否则请只写 [Shot 1]。", "h3", True
    if kind == "h3_fl2va":
        rule = ("<Picture 1> 是本段首帧参考图：开场第 0 帧充分对齐它，画面从首帧状态自然续动。正文里可以用 <Picture 1> 指代首帧画面锚点，"
                "但严禁虚构尾帧或写出 <Picture 2>（本段只有首帧 1 张参考图），正文不使用 <Subject N>/<Audio N> 标签；"
                "首行官方对齐指令由系统在你输出后统一加上，你只需从 integrated_multimodal_description: 开始输出。")
        return _H3_THREE_RULES % rule + f"\n【本段时长】总时长 {dur_txt} 秒。", "h3", True
    if kind == "h3_flf":
        rule = ("<Picture 1> 是首帧图（第 0 秒状态），<Picture 2> 是尾帧图（最后一秒必须落到的状态）：正文写清从首帧到尾帧的连续动作推进与运镜变化，"
                "结尾姿态与构图要能自然落向 <Picture 2>；正文不使用 <Subject N>/<Audio N> 标签，不要引用其它编号图片；"
                "首行官方首尾帧对齐指令由系统统一加上，你只需从 integrated_multimodal_description: 开始输出。")
        return _H3_THREE_RULES % rule + f"\n【本段时长】总时长 {dur_txt} 秒，首尾帧官方指令尾帧时间点为 {float(dur_sec):.2f} 秒。", "h3", True
    if kind == "h3_t2va":
        rule = "本段为零图参考文生视频（T2VA）：严禁在正文输出 <Picture N>、<Subject N> 或 <Audio N> 参考标签，角色、场景、道具外观完全靠英文细节描述准确写出。"
        return _H3_THREE_RULES % rule + f"\n【本段时长】总时长 {dur_txt} 秒。", "h3", True

    # freeform（LTX / Wan / 其它非 H3 模型）
    lang_zh = str((profile or {}).get("lang") or "") == "zh" and prompt_model != "ltx25"
    lang_req = "用简体中文自然语言描述（台词保留原语言）；" if lang_zh else "用英文自然语言描述（对白台词可保留剧本原语言并放在英文双引号内，也可按下方模型写法契约执行）；"
    fmt_contract = str((profile or {}).get("format") or "").strip()
    sys = (
        "你是短剧导演与 AI 视频提示词专家。请为本段镜头写一段可直接投喂给「%s」的%s。\n"
        "%s"
        "【严禁事项（最高优先级）】\n"
        "1) 严禁输出任何 H3 字段名或栏名，包括但不限于 subject_definitions:、summary:、retention_analysis:、detailed_description:、integrated_multimodal_description:、overall_soundscape:、non_diegetic_music:；\n"
        "2) 严禁输出 <Picture N>、<Image N>、<Subject N>、<Audio N>、<Video N> 等任何尖括号参考标签——本模型不靠标签识别素材；\n"
        "3) 不要 Markdown 标题、不要代码块、不要分点编号、不要解释性前言后语，只输出连续、连贯的提示词正文（自然段落即可）；\n"
        "4) 动作与运镜推进要能在本段总时长 %s 秒内自然完成，不要写超出该秒数的时间列表或时间戳区间。\n"
        "【素材忠实与外观硬规则】用户消息会把素材分为「实际作为图片输入模型的素材」与「仅作文字参考、不会作为图片输入的素材」。"
        "正文必须把画面中应出现的角色服装颜色与款式、发型特征、道具材质细节、场景环境特征准确写进文字描述，严禁编造与设定冲突的颜色或款式"
        "（例如设定为纯黑皮夹克配纯白色圆领T恤，就必须写 a black leather jacket over a plain white crew-neck T-shirt，不得写成 dark grey jacket 或 black T-shirt）；"
        "仅作文字参考的素材如需入画，也要把其外观细节自然写进画面，但不得声称画面是严格按参考图复刻的。\n"
        % ((profile or {}).get("name") or prompt_model, "视频提示词" if lang_zh else "video prompt", lang_req, dur_txt)
    )
    if fmt_contract:
        sys += "\n【目标模型原生写法契约（必须严格遵循）】\n" + fmt_contract + "\n"
    sys += f"\n【本段时长】出片时长约 {dur_txt} 秒。"
    return sys, prompt_model, False


# 角色标准四视图版式：左侧正面胸口以上胸像特写 + 右侧正/侧/背全身三视图（角色母图与造型变体统一执行）
CHR_FOUR_VIEW_PROMPT = (
    "【四视图版式硬性要求】生成一张标准角色设定四视图（character turnaround sheet），横向宽画幅、严格四格横向并排布局："
    "最左侧第 1 格（约占画面总宽度四分之一）为同一角色的正面胸口以上特写肖像（front-facing bust close-up portrait: head, face and chest above only, looking straight at camera），清晰展示五官与发型细节；"
    "右侧剩余区域从左到右依次并排三格全身视图：第 2 格为正面全身立绘（full body front view）、第 3 格为侧面全身立绘（side profile full body view）、第 4 格为背面全身立绘（back full body view）；"
    "右侧三幅全身立绘必须从头到底完整入画（头顶到鞋底完整不裁切），四格人物互不重叠、间距均匀、底部脚线对齐；"
    "四个视图中的角色必须是同一个人：五官骨相、脸型、肤色、发型发色、服装款式颜色、配饰细节完全一致；"
    "纯色简洁浅灰或米白色背景，均匀柔和棚拍光，无场景环境、无道具、无地面杂物；严禁在画面中出现任何文字、字母、标注线、编号、水印或边框。"
)
CHR_FOUR_VIEW_NEGATIVE = "text, letters, label, caption, watermark, dimension lines, cropped feet, cut off head, overlapping figures, messy layout, extra views, duplicate panels, blurry face, inconsistent outfit, dark background"

def retime_prompt_durations(text, new_dur, old_dur_hint=0):
    """时长区间重算专用：按旧总时长把提示词内 [Shot N] At MM:SS.mmm 时间码等比缩放到新时长区间内，并同步总时长文字。"""
    t = str(text or "").strip()
    try:
        nd = float(new_dur or 0)
    except Exception:
        return t
    if not t or nd <= 0:
        return t
    # 1) 提取正文明确总时长（支持数字与英文数词，如 fifteen seconds）
    pat_sec = re.compile(r"(" + _NUM_DUR_WORD + r")\s+seconds?\b", re.I)
    _w2n = {"one":1,"two":2,"three":3,"four":4,"five":5,"six":6,"seven":7,"eight":8,"nine":9,"ten":10,"eleven":11,"twelve":12,"thirteen":13,"fourteen":14,"fifteen":15,"sixteen":16,"seventeen":17,"eighteen":18,"nineteen":19,"twenty":20,"thirty":30,"forty":40,"sixty":60}
    body_ds = []
    for m in pat_sec.finditer(t):
        tok = m.group(1).lower()
        v = float(tok) if re.match(r"^[\d.]+$", tok) else float(_w2n.get(tok, 0))
        if 2 <= v <= 90:
            body_ds.append(v)
    old_d = max(body_ds) if body_ds else 0.0
    tcs = []
    for m in re.finditer(r"\bAt\s+(\d{1,2}):(\d{1,2}(?:\.\d+)?)", t):
        tcs.append((m.group(0), int(m.group(1)) * 60 + float(m.group(2))))
    max_tc = max((x[1] for x in tcs), default=0.0)
    if old_d <= 0:
        try:
            h = float(old_dur_hint or 0)
        except Exception:
            h = 0.0
        old_d = h if h > 2 else 0.0
    # 若提示词最后一个时间码超出或紧贴旧时长（说明旧时长提示小于提示词实际跨度），按最大时间码 + 单镜余量推断
    if max_tc > 0 and max_tc >= old_d - 0.3:
        old_d = max(old_d, max_tc + min(4.0, max(2.5, max_tc * 0.3)))
    if old_d <= 0 and max_tc > 0:
        old_d = max_tc + 3.5
    if old_d > 0 and abs(old_d - nd) > 0.05 and tcs:
        def _scale_tc(m):
            mm, ss = int(m.group(1)), float(m.group(2))
            sec = (mm * 60 + ss) * nd / old_d
            sec = max(0.05, min(nd - 0.25, sec))
            n_mm = int(sec // 60)
            n_ss = sec - 60 * n_mm
            return f"At {n_mm:02d}:{n_ss:06.3f}"
        t = re.sub(r"\bAt\s+(\d{1,2}):(\d{1,2}(?:\.\d+)?)", _scale_tc, t)
    return normalize_duration_text(t, int(round(nd)))


def finalize_prompt(kind, text, dur_sec=8, n_img=0, n_aud=0, n_vid=0, has_first=True):
    t = str(text or "").strip()
    t = re.sub(r"<!--\s*options\s*-->[\s\S]*?<!--\s*/options\s*-->", "", t, flags=re.I)
    t = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", t.strip(), flags=re.M).strip()
    # 去掉开头模型偶发的解释句（如 "Here is the prompt:"）
    t = re.sub(r"^(?:Here is(?: the)?[^\n:]{0,40}:|以下是[^\n:]{0,20}[:：])\s*\n+", "", t, flags=re.I).strip()

    if kind == "freeform":
        # 若模型仍带了栏名前缀，剥掉栏名只留正文并合并为连续段落
        lines = []
        for ln in t.split("\n"):
            s = ln.strip()
            if not s:
                continue
            if s.startswith("---") or re.match(r"^#{1,6}\s*", s):
                continue
            s2 = H3_ALL_FIELD_RE.sub("", s)
            # 也处理 "**Subject definitions:**" 之类变体
            s2 = re.sub(r"^\*\*[^*]{2,40}\*\*\s*[:：]\s*", "", s2) if H3_ALL_FIELD_RE.search(ln.replace("**", "")) else s2
            s2 = TAG_ANY_RE.sub("", s2).strip()
            if s2:
                lines.append(s2)
        t = re.sub(r"\s{2,}", " ", " ".join(lines)).strip()
        return t

    # H3 系
    if kind == "h3_ref2va":
        t = re.sub(r"<\s*Image\s+(\d+)\s*>", r"<Picture \1>", t, flags=re.I)
        if n_img and int(n_img) > 0:
            def _clean_over_pic(m):
                k = int(m.group(1))
                return f"<Picture {k}>" if 1 <= k <= int(n_img) else ""
            t = re.sub(r"<\s*(?:Picture|Image)\s+(\d+)\s*>", _clean_over_pic, t, flags=re.I)
            t = re.sub(r"[ \t]{2,}", " ", t)
        else:
            t = re.sub(r"<\s*(?:Picture|Image)\s+\d+\s*>", "", t, flags=re.I)
            t = re.sub(r"<\s*Audio\s+\d+\s*>", "", t, flags=re.I)
            t = re.sub(r"<\s*Video\s+\d+\s*>", "", t, flags=re.I)
    elif kind in ("h3_t2va",):
        t = re.sub(r"<\s*(?:Picture|Image|Subject|Audio|Video)\s+\d+\s*>", "", t, flags=re.I)
    elif kind == "h3_fl2va":
        if n_img >= 1:
            t = TAG_PICTURE_RE.sub(lambda m: "<Picture 1>" if int(m.group(1)) >= 1 else m.group(0), t)
        else:
            t = re.sub(r"<\s*(?:Picture|Image|Subject)\s+\d+\s*>", "", t, flags=re.I)
    elif kind == "h3_flf":
        # 尾帧/首帧编号若被写错（如 Picture 3）归一到 Picture 2 或移除
        def _fix_flf(m):
            n = int(m.group(1))
            return "<Picture 1>" if n <= 1 else ("<Picture 2>" if n == 2 else "")
        t = TAG_PICTURE_RE.sub(_fix_flf, t)

    # 剥掉旧的官方指令首行（防重复），再统一前置
    lines = t.split("\n")
    cleaned = []
    for i, ln in enumerate(lines):
        s = ln.strip()
        if re.match(r"^For the target video, at 0\.00 seconds", s, re.I):
            continue
        if re.match(r"^How the reference pictures align with the target video", s, re.I):
            continue
        cleaned.append(ln)
    t = "\n".join(cleaned).strip()
    # 保证以对应栏名开头（模型若在首行前加了多余说明，裁到首个合法栏名）
    first_field = "integrated_multimodal_description:" if kind in ("h3_fl2va", "h3_flf", "h3_t2va") else "subject_definitions:"
    pos = t.lower().find(first_field.lower())
    if pos > 0:
        t = t[pos:]
    if kind in ("h3_fl2va", "h3_flf"):
        shots = [int(x) for x in re.findall(r"\[Shot\s*(\d+)\]", t, re.I) if int(x) < 99]
        last_shot = max(shots) if shots else 1
        fl = official_first_line(kind, dur_sec, last_shot, has_first=(n_img >= 1))
        if fl:
            t = fl + "\n" + t
    # 兜底：仅在描述栏内检查行首 [Shot N]（不碰 retention 里的 [Shot N] 引用）；
    # 若 N≥2 的切点时间码缺失、乱序或超出目标时长，统一重排为严格递增且小于 dur_sec 的合法时间码
    dur_f = float(dur_sec or 8) or 8.0
    m_ds = re.search(r"(?im)^\s*(detailed_description|integrated_multimodal_description)\s*:", t)
    seg_a, seg_b = (m_ds.end(), len(t)) if m_ds else (0, len(t))
    m_de = re.search(r"(?im)^\s*(overall_soundscape|non_diegetic_music)\s*:", t[seg_a:seg_b])
    if m_ds and m_de:
        seg_b = seg_a + m_de.start()
    seg_txt = t[seg_a:seg_b]
    smatches = list(re.finditer(r"(?im)^\s*\[Shot\s+(\d+)\][^\n]*", seg_txt))
    seq = []
    for sm in smatches:
        n_v = int(sm.group(1))
        tm = re.search(r"At\s+(\d{1,2}):(\d{2})\.(\d{3})", sm.group(0), re.I)
        sec_v = (int(tm.group(1)) * 60 + int(tm.group(2)) + int(tm.group(3)) / 1000.0) if tm else None
        seq.append((sm, n_v, sec_v))
    need_fix = False
    prev_v = 0.0
    for _, n_v, sec_v in seq:
        if n_v == 1:
            continue
        if sec_v is None or sec_v <= prev_v or sec_v >= dur_f:
            need_fix = True
            break
        prev_v = sec_v
    if need_fix and any(n_v >= 2 for _, n_v, _ in seq):
        ge2 = [x for x in seq if x[1] >= 2]
        cnt_g = len(ge2)
        # 按行倒序替换各 Shot 行中的时间码（无 At 则紧跟在 [Shot N] 后插入）
        line_edits = []
        for k_g, (sm, n_v, _) in enumerate(ge2):
            pos_s = round(dur_f * (k_g + 1) / (cnt_g + 1), 3)
            mm_t = int(pos_s // 60)
            ss_t = pos_s - 60 * mm_t
            line_edits.append((sm.start(), sm.end(), f" At {mm_t:02d}:{ss_t:06.3f}"))
        # 从后往前在单行内重建
        new_seg = seg_txt
        for st, en, tc_str in reversed(line_edits):
            ln_txt = new_seg[st:en]
            mm_br = re.match(r"(\s*\[Shot\s*\d+\])", ln_txt)
            rest_ln = ln_txt[mm_br.end():]
            # 去掉紧跟其后已有的 At MM:SS.mmm（若有），再接新的
            rest_ln = re.sub(r"^\s+At\s+\d{1,2}:\d{2}(?:\.\d{3})?", "", rest_ln, flags=re.I)
            new_seg = new_seg[:st] + mm_br.group(1) + tc_str + rest_ln + new_seg[en:]
        t = t[:seg_a] + new_seg + t[seg_b:]
    t = normalize_duration_text(t, dur_sec)
    t = fix_false_weak_reference(t)
    try:
        from .physics_guard import enforce_physics_prompt
        t = enforce_physics_prompt(t)
    except Exception:
        pass
    return t.strip()


def check_format_issues(kind, prompt, dur_sec, img_cap, n_img, n_aud, n_vid):
    """返回体检 issues 列表（不含通用项），供 director._issues 使用。"""
    p = str(prompt or "")
    issues = []
    if not p.strip():
        return issues
    low = p.lower()
    has_picture_tag = bool(re.search(r"<(?:Picture|Image)\s+\d+>", p, re.I))
    if kind == "freeform":
        if H3_ALL_FIELD_RE.search(p) or re.search(r"(?:integrated_multimodal_description|overall_soundscape|non_diegetic_music|subject_definitions|detailed_description)\s*:", low):
            issues.append({"level": "error", "code": "h3_header_in_freeform", "message": "当前工作流使用自由格式提示词，正文里却含有 H3 栏名，请重新生成或点「一键修正」"})
        if has_picture_tag or re.search(r"<Subject\s+\d+>", p, re.I):
            issues.append({"level": "error", "code": "tag_in_freeform", "message": "当前模型不使用 <Picture>/<Subject> 参考标签，正文含标签会导致误读；素材已通过图槽和外观文字生效，请清除标签"})
        if dur_sec and re.search(r"\b\d{2}:\d{2}\.\d{3}\b", p):
            issues.append({"level": "warn", "code": "timestamp_in_freeform", "message": "自由格式提示词建议用连贯动作叙述，不要堆砌 H3 式时间码"})
    elif kind == "h3_t2va":
        if has_picture_tag or re.search(r"<Subject\s+\d+>", p, re.I):
            issues.append({"level": "error", "code": "tag_in_t2va", "message": "当前为零图参考工作流（t2va），不应引用 <Picture>/<Subject> 标签"})
        if "integrated_multimodal_description:" not in low:
            issues.append({"level": "warn", "code": "missing_three_field", "message": "缺少 integrated_multimodal_description 栏名"})
    elif kind == "h3_fl2va":
        nums = [int(x) for x in re.findall(r"<(?:Picture|Image)\s+(\d+)>", p, re.I)]
        if any(n > 1 for n in nums):
            issues.append({"level": "error", "code": "extra_picture_ref", "message": "当前按图生首帧模式出片（只有首帧 Picture 1），提示词却引用了 <Picture 2> 等不存在的尾帧标签"})
        if "integrated_multimodal_description:" not in low:
            issues.append({"level": "error", "code": "wrong_format_for_fl2va", "message": "当前为图生首帧格式，应为 integrated_multimodal_description 三栏（非六段式），请重新生成"})
    elif kind == "h3_flf":
        nums = [int(x) for x in re.findall(r"<(?:Picture|Image)\s+(\d+)>", p, re.I)]
        if max(nums or [0]) > max(2, n_img):
            issues.append({"level": "error", "code": "ref_missing_image", "message": "提示词引用的 Picture 编号超过首尾帧范围（最多 Picture 2）"})
        if "integrated_multimodal_description:" not in low:
            issues.append({"level": "error", "code": "wrong_format_for_flf", "message": "当前为首尾帧三栏格式，缺少 integrated_multimodal_description 栏名"})
    elif kind == "h3_ref2va":
        if "subject_definitions:" not in low:
            issues.append({"level": "error", "code": "missing_six_field", "message": "当前为 H3 多参考模式，必须包含完整六段字段（含 subject_definitions）"})
        pic_nums = [int(x) for x in re.findall(r"<\s*Picture\s+(\d+)\s*>", p, re.I)]
        over_nums = [n for n in pic_nums if n < 1 or (n_img and n > n_img)]
        if over_nums:
            issues.append({"level": "error", "code": "ref_missing_image", "message": "提示词引用了越界的 <Picture %d>（本稿实际只投喂 %d 张参考图，合法编号 1~%d）" % (over_nums[0], n_img, n_img)})
        if n_img:
            missing_p = [i for i in range(1, int(n_img) + 1) if i not in pic_nums]
            if missing_p:
                issues.append({"level": "error", "code": "missing_picture_ref", "message": "第 %s 张参考图未在提示词中被 <Picture N> 标签引用（标签号必须与图片顺序一一对应）" % "、".join(str(x) for x in missing_p)})
            m_sd = re.search(r"(?im)^\s*subject_definitions\s*:\s*([\s\S]*?)(?=^\s*summary\s*:|\Z)", p)
            sd_txt = m_sd.group(1) if m_sd else ""
            rows_s = [ln for ln in sd_txt.splitlines() if re.search(r"<Subject\s+\d+>", ln, re.I)]
            orphan = [ln for ln in rows_s if "<picture" not in ln.lower()]
            if rows_s and orphan:
                issues.append({"level": "warn", "code": "subject_no_picture", "message": "部分 <Subject N> 定义行未在行内写对应 <Picture K>，建议补上行内图片标签以明确主体对应哪张参考图"})
            m_desc = re.search(r"(?im)^\s*detailed_description\s*:\s*([\s\S]*?)(?=^\s*overall_soundscape\s*:|\Z)", p)
            desc_txt = m_desc.group(1) if m_desc else ""
            if desc_txt and not re.search(r"<Subject\s+\d+>", desc_txt, re.I):
                issues.append({"level": "warn", "code": "desc_no_subject", "message": "画面叙述栏（detailed_description）未点名 <Subject N> 主体标签，建议直接引用已定义的主体标签"})
    # 通用：时间码不能超过目标时长 + 0.5s
    for mm, ss, _ms in re.findall(r"(\d{2}):(\d{2})\.(\d{3})", p):
        t = int(mm) * 60 + int(ss) + int(_ms) / 1000.0
        if dur_sec and t > float(dur_sec) + 0.5:
            issues.append({"level": "error", "code": "timecode_over_duration", "message": "提示词时间码 %s:%s 超过本段目标时长 %gs" % (mm, ss, float(dur_sec))})
            break
    return issues


def _split_h3_sections(t):
    matches = list(re.finditer(r"(?im)^\s*(" + "|".join(H3_FIELDS_SIX + H3_FIELDS_THREE) + r")\s*:\s*", t))
    out = []
    for i, m in enumerate(matches):
        a = m.end()
        b = matches[i + 1].start() if i + 1 < len(matches) else len(t)
        out.append((m.group(1).lower(), t[a:b]))
    return out


def ensure_h3_references(prompt, img_roster, n_aud=0, n_vid=0):
    """H3 多参稿引用确定性兜底（对齐参考机 payloadIssues 目标）：
    1) 去掉越界 <Picture K>；2) 每个 <Subject> 定义行尽量带 <Picture K>（只补缺不改已有正确映射）；
    3) 保证每张投喂图 1..N 都在正文中出现 <Picture K>；4) 补齐缺失 Subject 的 retention 行。
    """
    t = str(prompt or "").strip()
    n_img = len(img_roster or [])
    if not t or n_img <= 0 or "subject_definitions" not in t.lower():
        return t
    t = re.sub(r"<\s*Image\s+(\d+)\s*>", r"<Picture \1>", t, flags=re.I)

    def _pic_ok(m):
        k = int(m.group(1))
        return "<Picture %d>" % k if 1 <= k <= n_img else ""
    t = re.sub(r"<\s*Picture\s+(\d+)\s*>", _pic_ok, t)
    t = re.sub(r"[ \t]{2,}", " ", t)

    def _score_line_for_img(ln, im):
        low_l = ln.lower()
        nm = str(im.get("name") or "").lower()
        score = 0
        if nm and len(nm) >= 2 and nm in low_l:
            score += 10
        for w in re.findall(r"[a-z]{3,}", nm):
            if w in low_l:
                score += 4
        pairs = [
            (("酒", "瓶"), ("bottle", "liquor", "baijiu", "glass")),
            (("天台", "楼顶", "夜景"), ("roof", "rooftop", "parapet", "skyline", "night")),
            (("人", "男", "女", "角色"), ("man", "woman", "boy", "girl", "person", "young")),
            (("车", "街", "城市"), ("car", "street", "city", "traffic")),
        ]
        for pair in pairs:
            if any(z in nm for z in pair[0]) and any(en in low_l for en in pair[1]):
                score += 3
        return score

    m_sd0 = re.search(r"(?ims)^\s*subject_definitions\s*:\s*([\s\S]*?)(?=^\s*summary\s*:|\Z)", t)
    if not m_sd0:
        return t
    sd = m_sd0.group(1)
    lines = sd.strip().splitlines()
    line_pic = {}
    for i, ln in enumerate(lines):
        if not re.search(r"<Subject\s+\d+>", ln, re.I):
            continue
        pm = re.search(r"<Picture\s+(\d+)>", ln, re.I)
        if pm and 1 <= int(pm.group(1)) <= n_img:
            line_pic[i] = int(pm.group(1))

    taken = set(line_pic.values())
    for i, ln in enumerate(lines):
        if not re.search(r"<Subject\s+\d+>", ln, re.I) or i in line_pic:
            continue
        cands = [im["n"] for im in img_roster if im["n"] not in taken]
        if not cands:
            continue
        best_p = max(cands, key=lambda pn: _score_line_for_img(ln, next(x for x in img_roster if x["n"] == pn)))
        taken.add(best_p)
        clean_ln = re.sub(r"[.\.\s]+$", "", ln.rstrip())
        lines[i] = clean_ln + ", referencing <Picture %d>." % best_p

    t = t[:m_sd0.start(1)] + "\n" + "\n".join(lines) + "\n" + t[m_sd0.end(1):]

    all_pics_now = {int(x) for x in re.findall(r"<Picture\s+(\d+)>", t, re.I)}
    missing_pics = [k for k in range(1, n_img + 1) if k not in all_pics_now]
    if missing_pics:
        m_sd2 = re.search(r"(?ims)^\s*subject_definitions\s*:\s*([\s\S]*?)(?=^\s*summary\s*:|\Z)", t)
        if m_sd2:
            lines2 = m_sd2.group(1).strip().splitlines()
            subj_idx = [i for i, ln in enumerate(lines2) if re.search(r"<Subject\s+\d+>", ln, re.I)]
            if subj_idx:
                for k in missing_pics:
                    im = next(x for x in img_roster if x["n"] == k)
                    best_i = max(subj_idx, key=lambda idx: _score_line_for_img(lines2[idx], im))
                    cl = re.sub(r"[.\.\s]+$", "", lines2[best_i].rstrip())
                    lines2[best_i] = cl + ", with <Picture %d>." % k
                t = t[:m_sd2.start(1)] + "\n" + "\n".join(lines2) + "\n" + t[m_sd2.end(1):]

    m_ret = re.search(r"(?ims)^\s*retention_analysis\s*:\s*([\s\S]*?)(?=^\s*detailed_description\s*:|\Z)", t)
    m_sd3 = re.search(r"(?ims)^\s*subject_definitions\s*:\s*([\s\S]*?)(?=^\s*summary\s*:|\Z)", t)
    if m_ret and m_sd3:
        ret_subjs = set(re.findall(r"<Subject\s+(\d+)\s*>", m_ret.group(1), re.I))
        sd_subjs = set(re.findall(r"<Subject\s+(\d+)\s*>", m_sd3.group(1), re.I))
        add_lines = []
        for s_n in sorted(sd_subjs - ret_subjs, key=lambda z: int(z)):
            add_lines.append("<Subject %s> (appears in [Shot 1]): fully_preserved — preserves the referenced appearance and identity" % s_n)
        if add_lines:
            pos_r = m_ret.end(1)
            while pos_r > m_ret.start(1) and t[pos_r - 1] in " \t\r\n":
                pos_r -= 1
            t = t[:pos_r] + "\n" + "\n".join(add_lines) + "\n\n" + t[pos_r:].lstrip("\r\n")
    t = fix_false_weak_reference(t)
    return t.strip()
