"""剧本按集标题本地切分（不调用大模型、不压缩原文）。

只识别明确的集标题行（第N集/第N话/第N回、EP01/Episode 1 等），并用「连续递增集号链」
剔除正文里孤立提到的「第三集……」之类的干扰行，避免误判或漏判。
"""
import re

_CN_NUM = "0-9零〇一二两三四五六七八九十百千万"
_CN_DIGITS = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4,
              "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_CN_UNITS = {"十": 10, "百": 100, "千": 1000}

_PAT_EPISODE = re.compile(
    r"^第\s*([" + _CN_NUM + r"]+)\s*(集|话|回)\s*(?:[：:、.．\-—|｜]\s*)?(.*)$"
)
_PAT_EP = re.compile(
    r"^(?:EP|Episode)\s*[._\-]?\s*(\d{1,4})\s*(?:[：:、.．\-—|｜]\s*)?(.*)$",
    re.IGNORECASE,
)


def cn_num_to_int(s: str):
    s = str(s or "").strip()
    if not s:
        return None
    if s.isdigit():
        return int(s)
    total, section, number = 0, 0, 0
    for ch in s:
        if ch in _CN_DIGITS:
            number = _CN_DIGITS[ch]
        elif ch in _CN_UNITS:
            unit = _CN_UNITS[ch]
            section += (number if number else 1) * unit
            number = 0
        elif ch in ("万", "亿"):
            unit = 10000 if ch == "万" else 100000000
            section = (section + number) * unit
            total += section
            section, number = 0, 0
        else:
            return None
    return total + section + number


def _clean_heading_line(line: str) -> str:
    s = (line or "").strip()
    s = re.sub(r"^#{1,6}\s*", "", s).strip()
    s = re.sub(r"^[-*•▪]\s*", "", s).strip()
    if s.startswith("**") and s.endswith("**") and len(s) >= 4:
        s = s[2:-2].strip()
    elif s.startswith("**"):
        s = s[2:].strip()
    if s.endswith("**"):
        s = s[:-2].strip()
    # 支持【第1集 标题】 / [第1集] / ［第1集］ 形式
    m_wrap = re.match(r"^[【\[［](.+?)[】\]］](.*)$", s)
    if m_wrap and _PAT_EPISODE.match(m_wrap.group(1).strip()):
        inner, tail = m_wrap.group(1).strip(), m_wrap.group(2).strip(" ：:｜|-—")
        s = inner + ((" " + tail) if tail else "")
    return s.strip()


def _candidate_at(lines, idx):
    raw = lines[idx]
    if len(raw.strip()) > 80:
        return None
    s = _clean_heading_line(raw)
    if len(s) > 60 or not s:
        return None
    m = _PAT_EPISODE.match(s)
    kind = "ep"
    if m:
        num = cn_num_to_int(m.group(1))
        rest = (m.group(3) or "").strip()
    else:
        m2 = _PAT_EP.match(s)
        if not m2:
            return None
        num = cn_num_to_int(m2.group(1))
        rest = (m2.group(2) or "").strip()
        kind = "ep_en"
    if not num or num <= 0 or num > 99999:
        return None
    # 标题副标题不应是长句或带句末标点的大段正文
    if len(rest) > 36:
        return None
    if len(rest) > 12 and re.search(r"[。！？!?]$", rest):
        return None
    if rest.startswith(("，", "、", "。", "；", "：")):
        # 「第1集，天气晴朗……」这种逗号紧跟的多半是正文叙述，除非很短
        if len(rest) > 14:
            return None
    return (idx, int(num), rest, s, kind)


def _pick_heading_chain(cands):
    """从候选中挑出最长的一条行号递增且集号连续 +1 的链；若不足 2 个则尝试集号递增链。"""
    n = len(cands)
    if n < 2:
        return []
    # 1) 严格 num_prev + 1 == num_curr
    best_chain = []
    prev_for = [-1] * n
    dp = [1] * n
    for i in range(n):
        for j in range(i - 1, -1, -1):
            if cands[i][0] <= cands[j][0]:
                continue
            if cands[i][1] == cands[j][1] + 1:
                if dp[j] + 1 > dp[i]:
                    dp[i] = dp[j] + 1
                    prev_for[i] = j
        if dp[i] > len(best_chain):
            cur = []
            k = i
            while k != -1:
                cur.append(cands[k])
                k = prev_for[k]
            best_chain = list(reversed(cur))
    if len(best_chain) >= 2:
        return best_chain
    # 2) 兼容漏了某一集标题或试看集跳号（num 严格递增，且同一集号只取一次）
    best_chain2 = []
    prev_for2 = [-1] * n
    dp2 = [1] * n
    for i in range(n):
        for j in range(i - 1, -1, -1):
            if cands[i][0] <= cands[j][0]:
                continue
            if cands[j][1] < cands[i][1] and (cands[i][1] - cands[j][1]) <= 5:
                if dp2[j] + 1 > dp2[i]:
                    dp2[i] = dp2[j] + 1
                    prev_for2[i] = j
        cur = []
        k = i
        while k != -1:
            cur.append(cands[k])
            k = prev_for2[k]
        cur = list(reversed(cur))
        nums = {x[1] for x in cur}
        if len(nums) == len(cur) and len(cur) > len(best_chain2):
            best_chain2 = cur
    return best_chain2 if len(best_chain2) >= 2 else []


def split_episodes_by_headings(text: str):
    text = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    cands = []
    for i, l in enumerate(lines):
        c = _candidate_at(lines, i)
        if c:
            cands.append(c)
    chain = _pick_heading_chain(cands)
    if len(chain) < 2:
        return []
    # 去重：链已按行号严格递增，但不同 num 或同行去重保险
    seen_idx = set()
    hits = []
    for h in chain:
        if h[0] not in seen_idx:
            seen_idx.add(h[0])
            hits.append(h)
    eps = []
    # 前言（剧本名/人物小传/梗概）若足够长，作为前置条目保留，避免原文丢失
    pre = "\n".join(lines[:hits[0][0]]).strip()
    if len(pre) >= 20:
        eps.append({"num": "0", "title": "故事简介与设定", "content": pre})
    for hi, (idx, num, name, clean_s, kind) in enumerate(hits):
        end = hits[hi + 1][0] if hi + 1 < len(hits) else len(lines)
        body_lines = []
        for l in lines[idx + 1:end]:
            if re.match(r"^\s*第\s*[" + _CN_NUM + r"]+\s*集\s*[：:]\s*第\s*[" + _CN_NUM + r"]+\s*集\s*$", l):
                continue
            body_lines.append(l)
        body = "\n".join(body_lines).strip()
        if not body:
            continue
        title = f"第{num}集" + (f" {name}" if name else "")
        eps.append({"num": str(num), "title": title[:80], "content": body})
    # 至少需要 2 个带正文的集正文，否则视为未成功分集
    non_preface = [e for e in eps if e["num"] != "0"]
    return eps if len(non_preface) >= 2 else []
