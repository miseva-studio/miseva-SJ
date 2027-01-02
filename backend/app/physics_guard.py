# -*- coding: utf-8 -*-
"""道具物理真实感与同一道具去重守卫：
1) PHYSICS_WRITING_RULE：注入提示词生成/修正 system prompt 的物理因果转译规则；
2) enforce_physics_prompt(text)：最终提示词英文硬约束后处理（防弹跳/防悬浮/防穿模兜底）；
3) prop_group_key / dedup_prop_ids：同一核心道具（如「手机」与「智能手机」）识别与同段槽位去重。
"""
import re

PHYSICS_WRITING_RULE = (
    "\n\n【道具与材质物理真实感铁律（必须遵守）】\n"
    "1. 写任何道具运动/振动/声响时，必须同时写清四个物理要素：所在容器或支撑面约束、受力位置、局部物理现象、明确不发生的行为。\n"
    "2. 手机或小型物件在口袋、包里、桌面等封闭/半封闭空间内震动时：机身位置被口袋布料与相邻身体部位固定，只能写包裹它的外层布料表面出现局部高频小幅颤动（pocket fabric trembling locally in rapid, tiny, high-frequency ripples），"
    "并明确写出否定约束：机身不上下弹跳、不位移（the phone does not bounce or jump, stays anchored in place inside the pocket, no vertical displacement）；声音写低沉闷嗡声（low muffled buzzing sound）。严禁只写抽象的 buzzing motion 或把道具写成单独跳动的物体。\n"
    "3. 若手机握在手中震动：写机身被手掌与手指紧握住不滑落不弹跳，只有接触部位出现细微震颤（subtle high-frequency micro-tremors in the fingers）。\n"
    "4. 道具不得无支撑悬浮、不得穿透人体或衣物、不得与自身参考图发生形变漂移；人物持物动作需交代手部握持点。\n"
    "【角色服装与造型匹配铁律】\n"
    "5. 人物服装以本段剧情为最高优先级：若本段剧本正文或场景明确写出角色换穿某套服装（如「换上…」「身穿…」「一袭…」「身着…」等），提示词中的服装描写严格以本段剧情为准；若本段未明确写换穿服装，则采用本段为该角色绑定的造型参考图（Subject 外观描述）中的服装与状态，不要跨段强行套同一套固定衣服。\n"
    "6. 人物的脸部骨相五官锚点来自角色恒定参考，服装与气质状态描述必须与当前所选造型变体保持一致，不要同时混入另一套造型的冲突服装词（例如已选黑色皮衣造型则不要又写深灰蓝西装）。\n"
)

# 核心同物别名组：同一组内的核心关键词命中且无明显冲突修饰时视为同一类道具
_PROP_GROUPS = [
    ("phone", ["手机", "智能手机", "移动电话", "智能机", "iPhone", "phone", "smartphone", "mobile phone", "handset"]),
]
# 冲突修饰词：若两个名字里一个含这些状态修饰，不强行合并为一个资产（可能是破损态/特殊态）
_CONFLICT_MODS = ["碎屏", "坏掉", "报废", "模型", "玩具", "备用机", "另一部", "两部"]


def is_phone_asset(name: str, prompt: str = "") -> bool:
    """判断资产是否为手机类道具（排除手机壳、手机店、充电线等配件/场景）。"""
    nm = str(name or "").strip()
    if not nm:
        return False
    if any(x in nm for x in ("手机壳", "手机套", "手机店", "手机膜", "手机链", "手机支架", "数据线", "充电器", "充电宝", "营业厅")):
        return False
    low = nm.lower()
    for kw in ("手机", "智能手机", "智能机", "smartphone", "handset"):
        if kw.lower() in low:
            return True
    # 名字本身为英文 phone / mobile phone
    if re.search(r"\b(phone|mobile|iphone)\b", low):
        return True
    return False


def phone_conflict(name: str, prompt: str = "") -> bool:
    txt = (name or "") + " " + (prompt or "")
    return any(m in txt for m in _CONFLICT_MODS)


def prop_group_of(asset: dict) -> str:
    """返回资产所属的同物核心分组 key（目前支持手机类；其他按空字符串表示不强制并卡）。"""
    if not asset or (asset.get("kind") or "").upper() != "PRP":
        return ""
    if is_phone_asset(asset.get("name") or "", asset.get("prompt") or "") and not phone_conflict(asset.get("name") or "", asset.get("prompt") or ""):
        return "prop:phone"
    return ""


def dedup_prop_ids(img_ids, asset_lookup):
    """对 slots.img 的资产 id 列表做同物去重：同组 PRP 只保留第一个（或优先有图的），返回 (新列表, 是否变动, 移除的id列表)。"""
    preferred = {}
    for aid in img_ids or []:
        if not aid:
            continue
        a = asset_lookup(aid) or {}
        g = prop_group_of(a)
        if g and g not in preferred and str(a.get("path") or "").strip():
            preferred[g] = aid
    seen_groups = set()
    clean = []
    for aid in img_ids or []:
        if not aid:
            continue
        a = asset_lookup(aid) or {}
        g = prop_group_of(a)
        if not g:
            if aid not in clean:
                clean.append(aid)
            continue
        if g in seen_groups:
            continue
        seen_groups.add(g)
        keep = preferred.get(g) or aid
        if keep not in clean:
            clean.append(keep)
    orig_clean = [x for x in (img_ids or []) if x]
    changed = (clean != orig_clean)
    removed = [x for x in orig_clean if x not in clean]
    return clean, changed, removed


def enforce_physics_prompt(text: str) -> str:
    """幂等英文后处理：纠正手机弹跳/上下跳写的错误动作，并补齐口袋/手部震动物理约束句。"""
    if not text or not isinstance(text, str):
        return text or ""
    t = text
    # 1) 若直接把手机写成 bounce/jump/leap 主语动作，改回局部微颤
    t = re.sub(
        r"\b(?:the\s+)?(?:phone|smartphone|handset|mobile phone)\s+(?:is\s+)?(?:bouncing|jumping|leaping)\b",
        "the phone trembling rapidly in place",
        t, flags=re.I,
    )
    t = re.sub(
        r"\bbouncing\s+(?:of\s+the\s+|on\s+)?(?:phone|smartphone|handset)\b",
        "high-frequency local micro-trembling of the phone",
        t, flags=re.I,
    )
    # 2) 检测含手机震动/嗡嗡但缺少物理约束句的情况
    has_vib = re.search(r"\b(vibrat\w*|buzz\w*)\b", t, flags=re.I)
    has_phone = re.search(r"\b(phone|smartphone|handset|mobile phone)\b", t, flags=re.I)
    has_guard = ("no vertical displacement" in t.lower()) or ("does not bounce" in t.lower() and "anchored" in t.lower())
    if has_vib and has_phone and not has_guard:
        low = t.lower()
        in_pocket = ("pocket" in low) or ("裤兜" in t) or ("口袋" in t)
        if in_pocket:
            guard = (
                " Physical constraint for the phone vibration: the phone remains anchored at a fixed position inside the pocket, "
                "and does not bounce or jump (no vertical displacement); only the outer pocket fabric trembles locally in rapid, tiny, "
                "high-frequency ripples, accompanied by a low muffled buzz."
            )
        else:
            guard = (
                " Physical constraint for the phone vibration: the phone stays firmly held without bouncing or jumping (no vertical displacement); "
                "it produces only subtle high-frequency micro-tremors at the fingertips holding it, paired with a low buzzing sound."
            )
        # 放在 detailed_description 段内末尾（若在 retention_analysis / overall_soundscape 前插入，避免污染栏目结构）
        m = re.search(r"\n\s*(?:retention_analysis|overall_soundscape|non_diegetic_music)\s*:", t, flags=re.I)
        if m:
            t = t[:m.start()] + guard + "\n" + t[m.start():].lstrip("\n")
        else:
            t = t.rstrip() + guard
    return t


def detect_prop_vibration_issue(prompt: str) -> bool:
    """供体检 _issues 判断：提示词存在道具振动描述但缺少防位移约束。"""
    if not prompt:
        return False
    low = prompt.lower()
    if re.search(r"\b(vibrat\w*|buzz\w*)\b", low) and re.search(r"\b(phone|smartphone|handset)\b", low):
        return not ("no vertical displacement" in low or "does not bounce" in low)
    return False
