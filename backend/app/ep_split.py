"""剧本按集标题本地切分（不调用大模型、不压缩原文）。

支持「第N集」/「第N话」/EP01 等标题，识别连续递增集号链防误判；
合并同一集相邻的重复标题行（如「第1集：第 1 集」+「### 第1集｜附身」）；
可识别文档末尾附带的「分集梗概附录」（编号顺延但副标题重复正文集、内容为短简介），
避免把梗概附录误当成后续剧集正文。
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
_PLACEHOLDER_SUB = re.compile(r"^第\s*[" + _CN_NUM + r"]+\s*[集话回]$")
_SCENE_MARK = re.compile(r"(?:^|\n)\s*(?:场景\s*\d|第\s*[0-9一二三四五六七八九十百]+\s*[场幕]|[内外]景[·｜|\s]|INT\.|EXT\.|△)")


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
    if _PLACEHOLDER_SUB.match(rest):
        rest = ""
    if len(rest) > 36:
        return None
    if len(rest) > 12 and re.search(r"[。！？!?]$", rest):
        return None
    if rest.startswith(("，", "、", "。", "；")) and len(rest) > 14:
        return None
    return (idx, int(num), rest, s, kind)


def _pick_heading_chain(cands):
    n = len(cands)
    if n < 2:
        return []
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
            cur, k = [], i
            while k != -1:
                cur.append(cands[k])
                k = prev_for[k]
            best_chain = list(reversed(cur))
    if len(best_chain) >= 2:
        return best_chain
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
        cur, k = [], i
        while k != -1:
            cur.append(cands[k])
            k = prev_for2[k]
        cur = list(reversed(cur))
        nums = {x[1] for x in cur}
        if len(nums) == len(cur) and len(cur) > len(best_chain2):
            best_chain2 = cur
    return best_chain2 if len(best_chain2) >= 2 else []


def _merge_adjacent_blocks(chain, lines, cands):
    """把与链上切点同集号、相邻（中间仅空行）的其它候选标题行并成同一个标题块。"""
    cand_by_line = {c[0]: c for c in cands}
    blocks = []
    for h in chain:
        idx, num = h[0], h[1]
        members = [h]
        # 向前看最多 4 行找同 num 候选（中间只允许空行）
        j = idx - 1
        steps = 0
        while j >= 0 and steps < 4:
            if not lines[j].strip():
                j -= 1
                steps += 1
                continue
            cj = cand_by_line.get(j)
            if cj and cj[1] == num:
                members.append(cj)
                j -= 1
                continue
            break
        # 向后看最多 4 行
        j = idx + 1
        steps = 0
        while j < len(lines) and steps < 4:
            if not lines[j].strip():
                j += 1
                steps += 1
                continue
            cj = cand_by_line.get(j)
            if cj and cj[1] == num:
                members.append(cj)
                j += 1
                continue
            break
        members.sort(key=lambda x: x[0])
        start_line = members[0][0]
        end_line = members[-1][0]
        # 选标题：优先副标题非空的；若有多个副标题取更长的
        best_sub = ""
        for m in members:
            if len(m[2]) > len(best_sub):
                best_sub = m[2]
        blocks.append((start_line, end_line, num, best_sub))
    # 按 start_line 去重并保持顺序
    seen, out = set(), []
    for b in sorted(blocks, key=lambda x: x[0]):
        if b[0] not in seen:
            seen.add(b[0])
            out.append(b)
    return out


def _is_synopsis_like(content: str) -> bool:
    c = (content or "").strip()
    if len(c) >= 500:
        return False
    if _SCENE_MARK.search(c):
        return False
    paras = [p for p in c.split("\n") if p.strip()]
    return len(paras) <= 4


def separate_body_and_appendix(eps):
    """返回 (body_eps, appendix_eps)：仅当文件前段是连续正文集、后段全为短梗概且标题/长度特征吻合时切分。"""
    if len(eps) < 4:
        return eps, []
    # 只处理正文集连续编号的场景（不依赖具体 num 值，只看列表顺序）
    split_at = None
    for i, e in enumerate(eps):
        if _is_synopsis_like(e["content"]):
            split_at = i
            break
    if not split_at or split_at < 2:
        return eps, []
    body_eps = eps[:split_at]
    tail_eps = eps[split_at:]
    if len(tail_eps) < 2 or not all(_is_synopsis_like(e["content"]) for e in tail_eps):
        return eps, []
    def _sub(t):
        return (t.get("title") or "").split(" ", 1)[1].strip() if " " in (t.get("title") or "") else ""
    body_names = {_sub(e) for e in body_eps if _sub(e)}
    tail_names = [_sub(e) for e in tail_eps if _sub(e)]
    overlap = sum(1 for n in tail_names if n in body_names) / max(len(tail_names), 1)
    avg_body = sum(len(e["content"]) for e in body_eps) / len(body_eps)
    avg_tail = sum(len(e["content"]) for e in tail_eps) / len(tail_eps)
    # 标题高度重复 或 字数悬殊到 1/4 以下（避免普通短剧集被误判为附录）
    if overlap >= 0.5 or (avg_body > 0 and avg_tail < avg_body * 0.25):
        return body_eps, tail_eps
    return eps, []


def split_episodes_by_headings(text: str, strip_appendix: bool = False):
    text = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    cands = []
    for i in range(len(lines)):
        c = _candidate_at(lines, i)
        if c:
            cands.append(c)
    chain = _pick_heading_chain(cands)
    if len(chain) < 2:
        return []
    blocks = _merge_adjacent_blocks(chain, lines, cands)
    if len(blocks) < 2:
        return []
    eps = []
    pre = "\n".join(lines[:blocks[0][0]]).strip()
    if len(pre) >= 20:
        eps.append({"num": "0", "title": "故事简介与设定", "content": pre})
    for bi, (sline, eline, num, name) in enumerate(blocks):
        end = blocks[bi + 1][0] if bi + 1 < len(blocks) else len(lines)
        body = "\n".join(lines[eline + 1:end]).strip()
        if not body:
            continue
        title = f"第{num}集" + (f" {name}" if name else "")
        eps.append({"num": str(num), "title": title[:80], "content": body})
    non_preface = [e for e in eps if e["num"] != "0"]
    if len(non_preface) < 2:
        return []
    if strip_appendix and non_preface:
        pre_list = [e for e in eps if e["num"] == "0"]
        body_eps, _app = separate_body_and_appendix(non_preface)
        return pre_list + body_eps
    return eps
