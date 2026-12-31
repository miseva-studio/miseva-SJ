"""Word 剧本文本提取：.docx（含自动列表编号补全）与旧版 .doc（纯 Python OLE2 + Piece Table）。"""
import io
import re
import struct
import zipfile
from xml.etree import ElementTree as ET

_W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _extract_docx_text(raw: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        xml = z.read("word/document.xml")
        num_map, abs_map = {}, {}
        if "word/numbering.xml" in z.namelist():
            try:
                nroot = ET.fromstring(z.read("word/numbering.xml"))
                for an in nroot.iter(_W_NS + "abstractNum"):
                    aid_el = an.attrib.get(_W_NS + "abstractNumId")
                    lvls = {}
                    for lv in an.findall(_W_NS + "lvl"):
                        ilvl = lv.attrib.get(_W_NS + "ilvl", "0")
                        lt = lv.find(_W_NS + "lvlText")
                        if lt is not None:
                            lvls[ilvl] = lt.attrib.get(_W_NS + "val", "")
                    abs_map[str(aid_el)] = lvls
                for nm in nroot.iter(_W_NS + "num"):
                    nid = nm.attrib.get(_W_NS + "numId")
                    ref = nm.find(_W_NS + "abstractNumId")
                    if ref is not None:
                        num_map[str(nid)] = abs_map.get(str(ref.attrib.get(_W_NS + "val")), {})
            except Exception:
                num_map = {}
    root = ET.fromstring(xml)
    counters = {}
    paras = []
    for pnode in root.iter(_W_NS + "p"):
        t = "".join(n.text or "" for n in pnode.iter(_W_NS + "t"))
        # 处理 Word 自动列表编号：若 lvlText 含「集/话」且段落本身未写出「第N集」，自动补齐集标题文字
        ppr = pnode.find(_W_NS + "pPr")
        if ppr is not None and num_map:
            npr = ppr.find(_W_NS + "numPr")
            if npr is not None:
                nid_el = npr.find(_W_NS + "numId")
                ilv_el = npr.find(_W_NS + "ilvl")
                nid = nid_el.attrib.get(_W_NS + "val") if nid_el is not None else ""
                ilv = ilv_el.attrib.get(_W_NS + "val", "0") if ilv_el is not None else "0"
                lvl_text = (num_map.get(str(nid)) or {}).get(str(ilv), "")
                if lvl_text and ("集" in lvl_text or "话" in lvl_text) and "%1" in lvl_text:
                    key = (str(nid), str(ilv))
                    counters[key] = counters.get(key, 0) + 1
                    prefix = lvl_text.replace("%1", str(counters[key]))
                    prefix = re.sub(r"%[2-9]", str(counters[key]), prefix)
                    if not re.match(r"^\s*第\s*\d+", t):
                        t = prefix + t
        paras.append(t)
    return "\n".join(paras)


# ---------------- 旧版二进制 .doc（MS-DOC OLE2）纯 Python 解析 ----------------

def _u16(buf, off):
    return struct.unpack_from("<H", buf, off)[0]


def _u32(buf, off):
    return struct.unpack_from("<I", buf, off)[0]


class _Ole2:
    END = 0xFFFFFFFE
    FREE = 0xFFFFFFFF

    def __init__(self, data: bytes):
        if data[:8] != b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
            raise ValueError("不是有效的旧版 Word .doc 文件（文件头标识不符）")
        self.data = data
        self.sector_size = 1 << _u16(data, 0x1E)
        self.mini_sector_size = 1 << _u16(data, 0x20)
        self.mini_cutoff = _u32(data, 0x38)
        self.num_fat = _u32(data, 0x2C)
        self.dir_start = _u32(data, 0x30)
        self.minifat_start = _u32(data, 0x3C)
        self.num_minifat = _u32(data, 0x40)
        self.difat_start = _u32(data, 0x44)
        self.num_difat = _u32(data, 0x48)
        difat = [_u32(data, 0x4C + i * 4) for i in range(109)]
        # 读取扩展 DIFAT 链
        sec = self.difat_start
        guard = 0
        while self.num_difat and sec not in (self.END, self.FREE) and guard < self.num_difat + 16:
            raw = self._sector(sec)
            if not raw:
                break
            for i in range(self.sector_size // 4 - 1):
                v = _u32(raw, i * 4)
                if v != self.FREE:
                    difat.append(v)
            sec = _u32(raw, self.sector_size - 4)
            guard += 1
        self.fat = []
        for fs in difat[:max(self.num_fat, len(difat))]:
            if fs in (self.FREE, self.END) or fs * self.sector_size > len(data):
                continue
            raw = self._sector(fs)
            self.fat.extend(struct.unpack_from("<%dI" % (self.sector_size // 4), raw, 0))
        # 目录流
        dir_bytes = self._chain_bytes(self.dir_start)
        self.entries = []
        for off in range(0, len(dir_bytes) - 127, 128):
            name_len = _u16(dir_bytes, off + 64)
            typ = dir_bytes[off + 66]
            if name_len < 2 or typ not in (1, 2, 5):
                continue
            name = dir_bytes[off:off + min(name_len - 2, 64)].decode("utf-16-le", "ignore")
            start = _u32(dir_bytes, off + 116)
            size = _u32(dir_bytes, off + 120)
            self.entries.append((name, typ, start, size))
        self.root = next((e for e in self.entries if e[1] == 5), None)
        self.minifat = []
        if self.minifat_start not in (self.END, self.FREE):
            mf_raw = self._chain_bytes(self.minifat_start)
            if mf_raw:
                self.minifat = list(struct.unpack_from("<%dI" % (len(mf_raw) // 4), mf_raw, 0))
        self.ministream = self._chain_bytes(self.root[2]) if self.root else b""

    def _sector(self, sid: int) -> bytes:
        pos = (sid + 1) * self.sector_size
        return self.data[pos:pos + self.sector_size]

    def _chain_sectors(self, start):
        out, sec, seen = [], start, set()
        while sec not in (self.END, self.FREE) and 0 <= sec < len(self.fat) and sec not in seen:
            seen.add(sec)
            out.append(sec)
            sec = self.fat[sec]
        return out

    def _chain_bytes(self, start):
        if start in (self.END, self.FREE):
            return b""
        return b"".join(self._sector(s) for s in self._chain_sectors(start))

    def read_stream(self, name: str) -> bytes:
        ent = next((e for e in self.entries if e[0] == name), None)
        if not ent:
            raise ValueError("缺少流：" + name)
        start, size = ent[2], ent[3]
        if size < self.mini_cutoff:
            parts = []
            ms = start
            seen = set()
            while ms not in (self.END, self.FREE) and ms not in seen:
                seen.add(ms)
                pos = ms * self.mini_sector_size
                parts.append(self.ministream[pos:pos + self.mini_sector_size])
                if ms >= len(self.minifat):
                    break
                ms = self.minifat[ms]
            return b"".join(parts)[:size]
        return self._chain_bytes(start)[:size]


def _clean_doc_chars(text: str) -> str:
    out = []
    in_code = False
    field_stack = []
    for ch in text:
        o = ord(ch)
        if o == 0x13:  # 域开始
            field_stack.append(in_code)
            in_code = True
            continue
        if o == 0x14 and field_stack:  # 域代码结束、进入域结果
            in_code = False
            continue
        if o == 0x15 and field_stack:  # 域结束恢复外层状态
            in_code = field_stack.pop()
            continue
        if in_code:
            continue  # 跳过域指令本身
        if ch == "\r" or o in (0x0B, 0x0C):
            out.append("\n")
        elif o == 0x07:
            out.append("\n")  # 表格单元格结束
        elif o == 0x09 or o == 0x0A:
            out.append(ch)
        elif o >= 0x20 and o != 0xFEFF:
            out.append(ch)
    return "".join(out)


def _extract_doc_text(raw: bytes) -> str:
    ole = _Ole2(raw)
    wd = ole.read_stream("WordDocument")
    if len(wd) < 0x200:
        raise ValueError("WordDocument 流过短")
    if _u16(wd, 0) != 0xA5EC:
        raise ValueError("WordDocument 标识不正确")
    flags = _u16(wd, 0x0A)
    tbl_name = "1Table" if (flags & 0x0200) else "0Table"
    # 动态计算 FibRgFcLcbBlob 偏移
    off = 0x20
    csw = _u16(wd, off)
    off += 2 + 2 * csw
    cslw = _u16(wd, off)
    off += 2 + 4 * cslw
    off += 2  # cbRgFcLcb
    fc_clx = _u32(wd, off + 33 * 8)
    lcb_clx = _u32(wd, off + 33 * 8 + 4)
    tbl = ole.read_stream(tbl_name)
    text = ""
    if lcb_clx > 0 and fc_clx + lcb_clx <= len(tbl):
        clx = tbl[fc_clx:fc_clx + lcb_clx]
        pos = 0
        plcpcd = None
        while pos < len(clx):
            tag = clx[pos]
            if tag == 0x01:
                cb = _u16(clx, pos + 1)
                pos += 3 + cb
            elif tag == 0x02:
                lcb = _u32(clx, pos + 1)
                plcpcd = clx[pos + 5:pos + 5 + lcb]
                break
            else:
                pos += 1
        if plcpcd and len(plcpcd) >= 16:
            n = (len(plcpcd) - 4) // 12
            if n > 0 and (12 * n + 4) <= len(plcpcd):
                cps = [_u32(plcpcd, i * 4) for i in range(n + 1)]
                pcd_base = (n + 1) * 4
                chunks = []
                for i in range(n):
                    cp_len = cps[i + 1] - cps[i]
                    if cp_len <= 0:
                        continue
                    fc_raw = _u32(plcpcd, pcd_base + i * 8 + 2)
                    if fc_raw & 0x40000000:
                        byte_off = (fc_raw & 0x3FFFFFFF) // 2
                        chunk = wd[byte_off:byte_off + cp_len].decode("cp1252", "ignore")
                    else:
                        byte_off = fc_raw & 0x3FFFFFFF
                        chunk = wd[byte_off:byte_off + cp_len * 2].decode("utf-16-le", "ignore")
                    chunks.append(chunk)
                text = "".join(chunks)
    if not text:
        fc_min = _u32(wd, 0x18)
        fc_mac = _u32(wd, 0x1C)
        seg = wd[fc_min:fc_mac] if fc_mac > fc_min else b""
        text = seg.decode("utf-16-le", "ignore")
    text = _clean_doc_chars(text)
    text = re.sub(r"\n[ \t]+", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if not text:
        raise ValueError("未能从 .doc 中提取到正文文字")
    return text
