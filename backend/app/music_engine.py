"""AI 音乐工作室核心引擎（本地乐理合成 + DSP 后期 + MIDI 导出 + LLM 作词 + ACE 整曲适配）。"""
from __future__ import annotations

import asyncio
import functools
import json
import math
import os
import random
import shutil
import struct
import subprocess
import time
import uuid

import numpy as np
import soundfile as sf
from scipy import signal

from . import common, config, db

SR = 44100

NOTE_NAMES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
_NOTE_PC_MAP = {
    "c": 0, "b#": 0, "c#": 1, "db": 1, "d": 2, "d#": 3, "eb": 3, "e": 4, "fb": 4,
    "e#": 5, "f": 5, "f#": 6, "gb": 6, "g": 7, "g#": 8, "ab": 8, "a": 9, "a#": 10,
    "bb": 10, "b": 11, "cb": 11,
}

SCALES = {
    "major": {"name": "自然大调 (Ionian)", "intervals": [0, 2, 4, 5, 7, 9, 11], "degrees": ["I", "ii", "iii", "IV", "V", "vi", "vii°"]},
    "minor": {"name": "自然小调 (Aeolian)", "intervals": [0, 2, 3, 5, 7, 8, 10], "degrees": ["i", "ii°", "III", "iv", "v", "VI", "VII"]},
    "pentatonic_major": {"name": "五声宫调（明朗古风）", "intervals": [0, 2, 4, 7, 9], "degrees": ["宫", "商", "角", "徵", "羽"]},
    "pentatonic_minor": {"name": "五声羽调（深情古风）", "intervals": [0, 3, 5, 7, 10], "degrees": ["羽", "宫", "商", "角", "徵"]},
    "dorian": {"name": "多利亚调式（民谣/R&B）", "intervals": [0, 2, 3, 5, 7, 9, 10], "degrees": ["i", "ii", "III", "IV", "v", "vi°", "VII"]},
    "mixolydian": {"name": "混合利底亚（摇滚/布鲁斯）", "intervals": [0, 2, 4, 5, 7, 9, 10], "degrees": ["I", "ii", "iii°", "IV", "v", "vi", "VII"]},
}

CHORD_TYPES = {
    "": {"name": "大三和弦", "iv": [0, 4, 7]},
    "m": {"name": "小三和弦", "iv": [0, 3, 7]},
    "7": {"name": "属七和弦", "iv": [0, 4, 7, 10]},
    "maj7": {"name": "大七和弦", "iv": [0, 4, 7, 11]},
    "m7": {"name": "小七和弦", "iv": [0, 3, 7, 10]},
    "sus4": {"name": "挂四和弦", "iv": [0, 5, 7]},
    "sus2": {"name": "挂二和弦", "iv": [0, 2, 7]},
    "dim": {"name": "减三和弦", "iv": [0, 3, 6]},
    "add9": {"name": "加九和弦", "iv": [0, 2, 4, 7]},
    "madd9": {"name": "小三加九", "iv": [0, 2, 3, 7]},
    "aug": {"name": "增三和弦", "iv": [0, 4, 8]},
    "m9": {"name": "小九和弦", "iv": [0, 3, 7, 10, 14]},
    "9": {"name": "属九和弦", "iv": [0, 2, 4, 7, 10]},
}

PROGRESSIONS = [
    {"id": "p4536251", "name": "华语流行 4536251", "degrees": [4, 5, 3, 6, 2, 5, 1], "tags": "经典情歌 / 抒情流行"},
    {"id": "p_canon", "name": "卡农经典 15634145", "degrees": [1, 5, 6, 3, 4, 1, 4, 5], "tags": "清新温暖 / 婚礼 / 校园"},
    {"id": "p6415", "name": "深情回忆 6415", "degrees": [6, 4, 1, 5], "tags": "伤感抒情 / 古风 / 叙事"},
    {"id": "p1645", "name": "民谣扫弦 1645", "degrees": [1, 6, 4, 5], "tags": "民谣 / 轻快日常"},
    {"id": "p4536", "name": "日系王道 4536", "degrees": [4, 5, 3, 6], "tags": "日系热血 / 动漫 / 流行"},
    {"id": "p6416", "name": "电子循环 6415 变体", "degrees": [6, 4, 6, 5], "tags": "电子律动 / 现代流行"},
    {"id": "p1564", "name": "摇滚力量 1564", "degrees": [1, 5, 6, 4], "tags": "摇滚 / 燃向副歌"},
    {"id": "p251", "name": "爵士蓝调 2516", "degrees": [2, 5, 1, 6], "tags": "R&B / CityPop / Jazz"},
    {"id": "p6253", "name": "国风五声 6253", "degrees": [6, 2, 5, 3], "tags": "国风古韵 / 江湖侠气"},
    {"id": "p1235", "name": "诗意叙事 1235", "degrees": [1, 2, 3, 5], "tags": "治愈纯音乐 / 电影感"},
]


def note_pc(name: str) -> int:
    key = str(name or "C").strip().lower()
    if key in _NOTE_PC_MAP:
        return _NOTE_PC_MAP[key]
    if key and key[0] in "abcdefg":
        pc = _NOTE_PC_MAP.get(key[0], 0)
        if len(key) > 1 and key[1] == "#":
            return (pc + 1) % 12
        if len(key) > 1 and key[1] == "b":
            return (pc - 1) % 12
        return pc
    return 0


def note_pc_name(pc: int) -> str:
    return NOTE_NAMES[int(pc) % 12]


def midi_freq(m: float) -> float:
    return 440.0 * (2.0 ** ((float(m) - 69.0) / 12.0))


def scale_pcs(key: str, scale: str) -> list[int]:
    base = note_pc(key)
    iv = SCALES.get(scale, SCALES["minor"])["intervals"]
    return sorted(set((base + x) % 12 for x in iv))


def chord_notes_from_symbol(sym: str) -> list[int]:
    """解析和弦符号（如 Am7 / C#maj7 / Gsus4 / Bmadd9）为相对根音的半音偏移列表。"""
    s = str(sym or "Am").strip()
    root_s = s[:2] if len(s) >= 2 and s[1] in ("#", "b") else s[:1]
    rest = s[len(root_s):]
    if "/" in rest:
        rest = rest.split("/", 1)[0]
    if rest not in CHORD_TYPES:
        if rest.startswith("maj7"):
            rest = "maj7"
        elif rest.startswith("m7"):
            rest = "m7"
        elif rest.startswith("m") and rest not in CHORD_TYPES:
            rest = "m"
        elif rest.startswith("7"):
            rest = "7"
        else:
            rest = "m" if s[0:1].islower() else ""
    iv = CHORD_TYPES[rest]["iv"]
    root = note_pc(root_s)
    return sorted(set((root + x) % 12 for x in iv)), note_pc(root_s)


def chord_pitches(sym: str, octave: int = 4) -> list[int]:
    ivs, root = chord_notes_from_symbol(sym)
    base = (int(octave) + 1) * 12 + root
    out = []
    for iv in ivs:
        m = base + iv
        while m < base:
            m += 12
        out.append(m)
    return sorted(out)


_ROMAN_VALS = [("vii", 7), ("iii", 3), ("vi", 6), ("ii", 2), ("iv", 4), ("i", 1), ("v", 5), ("VII", 7), ("III", 3), ("VI", 6), ("II", 2), ("IV", 4), ("I", 1), ("V", 5)]
_ROMAN_SEV = [("vii", 7), ("iii", 3), ("vi", 6), ("ii", 2), ("iv", 4), ("i", 1), ("v", 5), ("VII", 7), ("III", 3), ("VI", 6), ("II", 2), ("IV", 4), ("I", 1), ("V", 5)]


def degree_chord(deg: int, key: str, scale: str) -> str:
    """把 1~7 级数按调内自然三度叠置转成标准流行音乐和弦符号（如 Am / Fmaj7 / G7）。"""
    sc = SCALES.get(scale, SCALES["minor"])
    iv = sc["intervals"]
    key_pc = note_pc(key)
    n = len(iv)
    d = ((int(deg) - 1) % n)
    root_pc = (key_pc + iv[d]) % 12
    if n < 7:
        # 五声调式用传统五声性和弦（大小三以三度距离判断）
        other = sorted(set((key_pc + x - root_pc) % 12 for x in iv))
        if 4 in other and 7 in other:
            return note_pc_name(root_pc)
        if 3 in other and 7 in other:
            return note_pc_name(root_pc) + "m"
        return note_pc_name(root_pc)
    third = (iv[(d + 2) % n] - iv[d]) % 12
    fifth = (iv[(d + 4) % n] - iv[d]) % 12
    seventh = (iv[(d + 6) % n] - iv[d]) % 12
    name = note_pc_name(root_pc)
    if third == 3 and fifth == 6:
        return name + "dim"
    if third == 3 and fifth == 7:
        if False:
            return name + "m7"
        return name + "m"
    if third == 4 and fifth == 7:
        if False:
            return name + "7"
        if False:
            return name + "maj7"
        return name
    return name


# ---------------- 曲风预设与乐器库 ----------------

INSTRUMENTS = [
    {"id": "piano", "name": "原声钢琴", "icon": "🎹", "color": "#5b8cff", "role": "harmony", "desc": "颗粒感温暖主奏与分解和弦"},
    {"id": "epiano", "name": "电钢琴 Rhodes", "icon": "🎛️", "color": "#a78bfa", "role": "harmony", "desc": "R&B / Lo-Fi 灵魂七和弦"},
    {"id": "guitar", "name": "木吉他", "icon": "🎸", "color": "#f59e0b", "role": "pluck", "desc": "物理拨弦建模，指弹与扫弦"},
    {"id": "guzheng", "name": "古筝拨弦", "icon": "🪕", "color": "#f43f5e", "role": "pluck", "desc": "国风清脆刮奏与轮指拨弦"},
    {"id": "strings", "name": "弦乐群", "icon": "🎻", "color": "#ec4899", "role": "pad", "desc": "宽广齐奏铺底与情感推进"},
    {"id": "pad", "name": "氛围合成 Pad", "icon": "🌌", "color": "#06b6d4", "role": "pad", "desc": "空气感铺底声场"},
    {"id": "lead", "name": "合成主音 Lead", "icon": "⚡", "color": "#eab308", "role": "lead", "desc": "带揉音的高穿透旋律主奏"},
    {"id": "flute", "name": "竹笛长笛", "icon": "🪈", "color": "#10b981", "role": "lead", "desc": "带气声与颤音的婉转独奏"},
    {"id": "bass", "name": "低频贝斯", "icon": "〰️", "color": "#fb923c", "role": "bass", "desc": "稳健律动低频支撑"},
    {"id": "drums", "name": "鼓组打击", "icon": "🥁", "color": "#ef4444", "role": "drums", "desc": "底鼓 / 军鼓 / 踩镲 / 吊镲"},
]

GENRES = [
    {"id": "pop", "name": "流行抒情", "en": "Mandarin Pop", "icon": "🎤", "color": "#5b8cff",
     "bpm": 92, "key": "A", "scale": "minor", "time_sig": 4, "prog": "p4536251",
     "instruments": ["piano", "strings", "guitar", "bass", "drums"], "melody_inst": "piano", "drum_style": "pop",
     "tags": "mandarin pop ballad, emotional piano, lush strings, acoustic guitar, warm bass, gentle pop drums, heartfelt vocal",
     "desc": "钢琴与弦乐铺陈，副歌抓耳深情，情歌与剧情配乐首选"},
    {"id": "guofeng", "name": "国风古韵", "en": "Chinese Guofeng", "icon": "🏮", "color": "#f43f5e",
     "bpm": 86, "key": "A", "scale": "pentatonic_minor", "time_sig": 4, "prog": "p6253",
     "instruments": ["guzheng", "flute", "strings", "pad", "bass", "drums"], "melody_inst": "flute", "drum_style": "half",
     "tags": "chinese guofeng, pentatonic melody, guzheng, dizi bamboo flute, cinematic strings, traditional oriental mood, expressive vocal",
     "desc": "五声羽调搭配古筝竹笛，江湖侠气与东方诗意"},
    {"id": "edm", "name": "电子电音", "en": "EDM / Electro", "icon": "⚡", "color": "#06b6d4",
     "bpm": 128, "key": "A", "scale": "minor", "time_sig": 4, "prog": "p6416",
     "instruments": ["lead", "pad", "epiano", "bass", "drums"], "melody_inst": "lead", "drum_style": "four",
     "tags": "edm synthwave electronic, four on the floor kick, supersaw lead synth, energetic festival drop, pulsing bass",
     "desc": "四四拍强鼓与合成 Lead，燃向剪辑与蹦迪节奏"},
    {"id": "rock", "name": "热血摇滚", "en": "Rock Anthem", "icon": "🤘", "color": "#ef4444",
     "bpm": 136, "key": "E", "scale": "minor", "time_sig": 4, "prog": "p1564",
     "instruments": ["guitar", "lead", "strings", "bass", "drums"], "melody_inst": "lead", "drum_style": "rock",
     "tags": "energetic rock anthem, driving electric guitar riffs, punchy drums, powerful bass, rebellious male vocal",
     "desc": "强力和弦与重鼓推进，热血不服输的少年感"},
    {"id": "folk", "name": "清新民谣", "en": "Indie Folk", "icon": "🍃", "color": "#10b981",
     "bpm": 96, "key": "G", "scale": "major", "time_sig": 4, "prog": "p1645",
     "instruments": ["guitar", "piano", "flute", "bass", "drums"], "melody_inst": "flute", "drum_style": "folk",
     "tags": "indie folk acoustic, fingerstyle acoustic guitar, warm harmonica flute, gentle brushed drums, storytelling vocal",
     "desc": "木吉他指弹与田园气息，诉说生活与远方"},
    {"id": "rnb", "name": "R&B 律动", "en": "R&B Soul", "icon": "🌙", "color": "#a78bfa",
     "bpm": 84, "key": "D", "scale": "dorian", "time_sig": 4, "prog": "p251",
     "instruments": ["epiano", "guitar", "pad", "bass", "drums"], "melody_inst": "epiano", "drum_style": "rnb",
     "tags": "smooth rnb soul, rhodes electric piano chords, groovy bassline, laid-back swung drums, silky melismatic vocal",
     "desc": "电钢琴七九和弦与慵懒律动，夜色微醺氛围"},
    {"id": "hiphop", "name": "嘻哈 Trap", "en": "Hip-Hop Trap", "icon": "💎", "color": "#eab308",
     "bpm": 140, "key": "C", "scale": "minor", "time_sig": 4, "prog": "p6416",
     "instruments": ["pad", "guzheng", "lead", "bass", "drums"], "melody_inst": "guzheng", "drum_style": "trap",
     "tags": "hip hop trap beat, dark atmospheric pad, melodic pluck, rolling hi-hats, deep 808 bass, rhythmic rap flow",
     "desc": "碎拍踩镲与重低音 808，节奏感说唱底色"},
    {"id": "epic", "name": "史诗交响", "en": "Epic Orchestral", "icon": "🛡️", "color": "#ec4899",
     "bpm": 110, "key": "D", "scale": "minor", "time_sig": 4, "prog": "p6415",
     "instruments": ["strings", "lead", "pad", "piano", "bass", "drums"], "melody_inst": "strings", "drum_style": "epic",
     "tags": "epic cinematic orchestral, dramatic string ostinato, heroic brass theme, timpani war drums, grand trailer score",
     "desc": "恢弘弦乐群与战鼓定音鼓，大片预告级气场"},
    {"id": "lofi", "name": "Lo-Fi 慵懒", "en": "Lo-Fi Chill", "icon": "☕", "color": "#14b8a6",
     "bpm": 76, "key": "F", "scale": "major", "time_sig": 4, "prog": "p251",
     "instruments": ["epiano", "guitar", "pad", "bass", "drums"], "melody_inst": "epiano", "drum_style": "lofi",
     "tags": "lofi hip hop chill, dusty rhodes chords, soft vinyl texture, mellow boom bap beat, relaxing study vibe, instrumental",
     "desc": "低保真慢拍与柔和电钢，学习发呆深夜电台"},
    {"id": "citypop", "name": "日系 CityPop", "en": "City Pop", "icon": "🌆", "color": "#fb7185",
     "bpm": 112, "key": "Ab", "scale": "major", "time_sig": 4, "prog": "p251",
     "instruments": ["epiano", "guitar", "lead", "bass", "drums"], "melody_inst": "lead", "drum_style": "pop",
     "tags": "80s japanese city pop, funky clean guitar, electric piano maj7 chords, groovy slap bass, nostalgic neon groove",
     "desc": "霓虹复古律动与放克吉他，都市夜色浪漫"},
    {"id": "ambient", "name": "治愈纯音乐", "en": "Ambient Healing", "icon": "🌿", "color": "#38bdf8",
     "bpm": 68, "key": "G", "scale": "major", "time_sig": 4, "prog": "p1235",
     "instruments": ["piano", "pad", "strings", "flute"], "melody_inst": "piano", "drum_style": "none",
     "tags": "healing ambient instrumental, delicate solo piano, warm atmospheric pad, gentle strings, peaceful nature soundscape",
     "desc": "纯净钢琴与绵长铺底，冥想放松与治愈旁白"},
    {"id": "anime", "name": "日系燃曲", "en": "Anime Opening", "icon": "🔥", "color": "#f97316",
     "bpm": 152, "key": "C", "scale": "major", "time_sig": 4, "prog": "p4536",
     "instruments": ["piano", "lead", "strings", "guitar", "bass", "drums"], "melody_inst": "lead", "drum_style": "rock",
     "tags": "japanese anime opening rock pop, fast energetic drums, bright synth lead melody, driving piano, powerful uplifting vocal",
     "desc": "王道进行与高燃速度，热血动漫片头曲既视感"},
]


# ---- 扩展曲风库（分类 + 43 个新流派，共 55 种） ----
GENRE_CATEGORIES = [{'id': 'all', 'name': '全部曲风'},
 {'id': 'pop', 'name': '流行 · 国风'},
 {'id': 'edm', 'name': '电子 · 舞曲'},
 {'id': 'hiphop', 'name': '嘻哈 · 律动'},
 {'id': 'rock', 'name': '摇滚 · 金属'},
 {'id': 'jazz', 'name': '爵士 · 古典'},
 {'id': 'score', 'name': '影视 · 情绪'},
 {'id': 'world', 'name': '世界 · 日韩'},
 {'id': 'scene', 'name': '场景 · 功能'}]

_ORIG_GENRE_CAT = {'ambient': 'scene',
 'anime': 'world',
 'citypop': 'hiphop',
 'edm': 'edm',
 'epic': 'score',
 'folk': 'pop',
 'guofeng': 'pop',
 'hiphop': 'hiphop',
 'lofi': 'hiphop',
 'pop': 'pop',
 'rnb': 'hiphop',
 'rock': 'rock'}

EXTRA_GENRES = [{'id': 'sweet_pop',
  'name': '甜系流行情歌',
  'en': 'Sweet Mandopop',
  'icon': '🍬',
  'color': '#fb7185',
  'bpm': 104,
  'key': 'F',
  'scale': 'major',
  'time_sig': 4,
  'prog': 'p_canon',
  'instruments': ['epiano', 'guitar', 'strings', 'bass', 'drums'],
  'melody_inst': 'epiano',
  'drum_style': 'pop',
  'tags': 'sweet mandarin pop love song, bright electric piano, clean acoustic guitar arpeggio, warm strings, bouncy '
          'pop drums, sweet female vocal, sugary romantic',
  'desc': '明亮清甜旋律与心跳律动，甜宠恋爱与告白首选',
  'cat': 'pop'},
 {'id': 'cantopop',
  'name': '粤语港风流行',
  'en': '90s Cantopop',
  'icon': '🌃',
  'color': '#f59e0b',
  'bpm': 94,
  'key': 'G',
  'scale': 'major',
  'time_sig': 4,
  'prog': 'p4536251',
  'instruments': ['piano', 'guitar', 'strings', 'bass', 'drums'],
  'melody_inst': 'piano',
  'drum_style': 'pop',
  'tags': 'classic 90s cantopop hong kong pop ballad, nostalgic piano intro, lush strings, acoustic guitar strum, '
          'expressive cantonese pop vocal, retro 90s studio polish',
  'desc': '怀旧港式编曲质感，粤语情歌与港风复古画面',
  'cat': 'pop'},
 {'id': 'guochao',
  'name': '国潮戏腔融合',
  'en': 'Guochao Opera Pop',
  'icon': '🎭',
  'color': '#e11d48',
  'bpm': 102,
  'key': 'A',
  'scale': 'pentatonic_minor',
  'time_sig': 4,
  'prog': 'p6253',
  'instruments': ['guzheng', 'flute', 'epiano', 'strings', 'bass', 'drums'],
  'melody_inst': 'guzheng',
  'drum_style': 'half',
  'tags': 'modern guochao chinese pop fusion, traditional chinese opera female vocals, guzheng plucks, dizi flute, '
          'modern pop beat, cinematic strings, east-meets-west',
  'desc': '戏曲旦角腔混搭现代流行鼓组，国潮变装与华流舞台',
  'cat': 'pop'},
 {'id': 'guofeng_love',
  'name': '古风虐恋情深',
  'en': 'Ancient Sad Love',
  'icon': '💔',
  'color': '#be123c',
  'bpm': 78,
  'key': 'D',
  'scale': 'pentatonic_minor',
  'time_sig': 4,
  'prog': 'p6415',
  'instruments': ['guzheng', 'flute', 'piano', 'strings', 'pad'],
  'melody_inst': 'flute',
  'drum_style': 'none',
  'tags': 'sad chinese ancient style love ballad, sorrowful dizi flute, delicate guzheng, tender piano, weeping '
          'strings, restrained emotional female vocal, tragic romance',
  'desc': '慢板五声羽调与悲笛弦乐，虐恋悲剧与宿命错过',
  'cat': 'pop'},
 {'id': 'wuxia',
  'name': '江湖武侠豪情',
  'en': 'Wuxia Sword Hero',
  'icon': '⚔️',
  'color': '#dc2626',
  'bpm': 112,
  'key': 'E',
  'scale': 'pentatonic_minor',
  'time_sig': 4,
  'prog': 'p6253',
  'instruments': ['guzheng', 'flute', 'strings', 'bass', 'drums'],
  'melody_inst': 'flute',
  'drum_style': 'epic',
  'tags': 'epic chinese wuxia martial arts theme, heroic bamboo flute melody, guzheng glissando, driving taiko and '
          'chinese drums, galloping strings, swordsman spirit',
  'desc': '笛剑齐鸣与战鼓马蹄节奏，江湖侠义与打戏混剪',
  'cat': 'pop'},
 {'id': 'minyue',
  'name': '民乐丝竹雅韵',
  'en': 'Chinese Silk Bamboo',
  'icon': '🪕',
  'color': '#16a34a',
  'bpm': 92,
  'key': 'D',
  'scale': 'pentatonic_major',
  'time_sig': 4,
  'prog': 'p1235',
  'instruments': ['guzheng', 'flute', 'pad', 'strings'],
  'melody_inst': 'guzheng',
  'drum_style': 'none',
  'tags': 'traditional chinese silk and bamboo instrumental ensemble, guzheng, erhu fiddle, dizi bamboo flute, pipa '
          'lute, pentatonic classical chinese melody, elegant teahouse',
  'desc': '纯器乐五声宫调丝竹合奏，茶室雅集与江南园林',
  'cat': 'pop'},
 {'id': 'nostalgic_pop',
  'name': '怀旧年代金曲',
  'en': 'Retro 80s Golden Hits',
  'icon': '📼',
  'color': '#d97706',
  'bpm': 88,
  'key': 'F',
  'scale': 'major',
  'time_sig': 4,
  'prog': 'p1645',
  'instruments': ['epiano', 'guitar', 'lead', 'bass', 'drums'],
  'melody_inst': 'lead',
  'drum_style': 'pop',
  'tags': 'retro 1980s 1990s chinese nostalgic golden pop hit, warm synth brass, clean chorus guitar, analog synth '
          'lead, vintage drum machine groove, nostalgic duet vocal',
  'desc': '八十年代磁带暖色音色与合成铜管，年代剧与怀旧金曲',
  'cat': 'pop'},
 {'id': 'city_ballad',
  'name': '城市深夜情歌',
  'en': 'Urban Late Night Ballad',
  'icon': '🌉',
  'color': '#6366f1',
  'bpm': 72,
  'key': 'C',
  'scale': 'minor',
  'time_sig': 4,
  'prog': 'p6415',
  'instruments': ['piano', 'epiano', 'strings', 'pad', 'bass'],
  'melody_inst': 'piano',
  'drum_style': 'lofi',
  'tags': 'intimate urban late night ballad, soft solo piano and rhodes, subtle strings swell, minimal heartbeat kick, '
          'lonely male vocal close mic, cinematic night mood',
  'desc': '近距离独白式演唱与极简伴奏，深夜独白与都市孤独',
  'cat': 'pop'},
 {'id': 'house',
  'name': '律动 House 浩室',
  'en': 'Deep / Future House',
  'icon': '🪩',
  'color': '#8b5cf6',
  'bpm': 122,
  'key': 'A',
  'scale': 'minor',
  'time_sig': 4,
  'prog': 'p6416',
  'instruments': ['lead', 'pad', 'epiano', 'bass', 'drums'],
  'melody_inst': 'lead',
  'drum_style': 'four',
  'tags': 'deep future house groove, four on the floor punchy kick, offbeat hi-hats, soulful chord stabs, warm plucky '
          'synth bassline, sleek vocal chops, club bounce',
  'desc': '四四拍强底鼓与弹性贝斯，夜店律动与时尚走秀卡点',
  'cat': 'edm'},
 {'id': 'techno',
  'name': '工业科技 Techno',
  'en': 'Melodic Techno',
  'icon': '🏭',
  'color': '#64748b',
  'bpm': 132,
  'key': 'C',
  'scale': 'minor',
  'time_sig': 4,
  'prog': 'p6416',
  'instruments': ['lead', 'pad', 'bass', 'drums'],
  'melody_inst': 'lead',
  'drum_style': 'four',
  'tags': 'driving melodic techno, hypnotic rolling analog bassline, relentless four on the floor kick, dark '
          'atmospheric arpeggios, warehouse rave energy, industrial synth texture',
  'desc': '循环催眠贝斯线与机械底鼓，工业废墟与未来实验室',
  'cat': 'edm'},
 {'id': 'dubstep',
  'name': '重低音 Dubstep',
  'en': 'Melodic Dubstep',
  'icon': '🔊',
  'color': '#7c3aed',
  'bpm': 140,
  'key': 'E',
  'scale': 'minor',
  'time_sig': 4,
  'prog': 'p6416',
  'instruments': ['lead', 'pad', 'strings', 'bass', 'drums'],
  'melody_inst': 'lead',
  'drum_style': 'half',
  'tags': 'melodic dubstep, emotional soaring lead build-up, massive wobble and growl bass drop, crisp half-time '
          'snare, cinematic chord progression, festival anthem drop',
  'desc': '情绪蓄力 Build-up 接凶猛重低音 Drop，高能变身与超燃混剪',
  'cat': 'edm'},
 {'id': 'synthwave',
  'name': '复古合成波',
  'en': 'Synthwave Retrowave',
  'icon': '🌆',
  'color': '#ec4899',
  'bpm': 108,
  'key': 'A',
  'scale': 'minor',
  'time_sig': 4,
  'prog': 'p6416',
  'instruments': ['lead', 'pad', 'epiano', 'bass', 'drums'],
  'melody_inst': 'lead',
  'drum_style': 'four',
  'tags': '80s retrowave synthwave, analog polysynth arpeggios, gated reverb snare, nostalgic neon pads, driving synth '
          'bassline, night drive highway, retro-futuristic',
  'desc': '门限混响军鼓与霓虹模拟合成器，赛博夜驰与蒸汽波复古',
  'cat': 'edm'},
 {'id': 'future_bass',
  'name': '未来贝斯灵动',
  'en': 'Future Bass',
  'icon': '✨',
  'color': '#22d3ee',
  'bpm': 150,
  'key': 'F',
  'scale': 'major',
  'time_sig': 4,
  'prog': 'p4536',
  'instruments': ['lead', 'pad', 'epiano', 'bass', 'drums'],
  'melody_inst': 'lead',
  'drum_style': 'half',
  'tags': 'colorful future bass, lush detuned supersaw chords, sidechained pumping pads, sparkling arpeggios, punchy '
          'half-time trap percussion, bright uplifting melody',
  'desc': '侧链摇曳超锯齿和弦与明亮琶音，青春活力与奇幻闪回',
  'cat': 'edm'},
 {'id': 'trance',
  'name': '迷幻电子 Trance',
  'en': 'Uplifting Trance',
  'icon': '🌀',
  'color': '#06b6d4',
  'bpm': 136,
  'key': 'F',
  'scale': 'minor',
  'time_sig': 4,
  'prog': 'p6415',
  'instruments': ['lead', 'pad', 'bass', 'drums'],
  'melody_inst': 'lead',
  'drum_style': 'four',
  'tags': 'uplifting euphoric trance, rolling 16th-note bassline, hypnotic pluck arpeggio, ethereal breakdown pads, '
          'soaring supersaw lead, festival euphoria',
  'desc': '十六分音符流动贝斯与空灵渐强 Breakdown，浩瀚星空与意识流',
  'cat': 'edm'},
 {'id': 'boombap',
  'name': '经典爵士嘻哈',
  'en': 'Boom Bap Jazz Rap',
  'icon': '🎧',
  'color': '#d97706',
  'bpm': 90,
  'key': 'D',
  'scale': 'dorian',
  'time_sig': 4,
  'prog': 'p251',
  'instruments': ['epiano', 'guitar', 'pad', 'bass', 'drums'],
  'melody_inst': 'epiano',
  'drum_style': 'lofi',
  'tags': '90s boom bap hip hop instrumental, dusty jazz rhodes chords, swung boom bap drums, crisp snare, warm '
          'upright bassline, vinyl crackle, head-nodding groove',
  'desc': '爵士七和弦采样感与摇摆鼓点，街头涂鸦与复古说唱伴奏',
  'cat': 'hiphop'},
 {'id': 'funk',
  'name': '复古放克律动',
  'en': 'Funk Groove',
  'icon': '🕺',
  'color': '#f59e0b',
  'bpm': 112,
  'key': 'E',
  'scale': 'mixolydian',
  'time_sig': 4,
  'prog': 'p251',
  'instruments': ['epiano', 'guitar', 'lead', 'bass', 'drums'],
  'melody_inst': 'epiano',
  'drum_style': 'pop',
  'tags': 'funky 70s funk groove, wah-wah muted guitar chops, slap bassline, clavinet stabs, tight syncopated drums, '
          'brass hits, irresistible dance floor bounce',
  'desc': '哇音闷音吉他切分与击勾贝斯，喜剧幽默与复古迪厅',
  'cat': 'hiphop'},
 {'id': 'reggaeton',
  'name': '拉丁雷鬼顿',
  'en': 'Reggaeton Latin Beat',
  'icon': '🌴',
  'color': '#ef4444',
  'bpm': 96,
  'key': 'A',
  'scale': 'minor',
  'time_sig': 4,
  'prog': 'p6416',
  'instruments': ['lead', 'pad', 'epiano', 'bass', 'drums'],
  'melody_inst': 'lead',
  'drum_style': 'pop',
  'tags': 'modern reggaeton beat, dembow rhythm pattern, deep sub bass, tropical pluck melody, warm percussion '
          'shakers, summer dancehall vibe, latin club',
  'desc': '经典 Dembow 节奏型与热带弹拨旋律，拉丁热舞与夏日海滩',
  'cat': 'hiphop'},
 {'id': 'punk',
  'name': '朋克青春反叛',
  'en': 'Pop Punk Rock',
  'icon': '🧷',
  'color': '#84cc16',
  'bpm': 165,
  'key': 'E',
  'scale': 'major',
  'time_sig': 4,
  'prog': 'p1564',
  'instruments': ['guitar', 'lead', 'bass', 'drums'],
  'melody_inst': 'guitar',
  'drum_style': 'rock',
  'tags': 'fast energetic pop punk rock, distorted power chord riffs, driving palm-muted guitars, punchy fast drums, '
          'rebellious youthful gang vocals, skate park attitude',
  'desc': '高速强力和弦与快速双踩底鼓，叛逆青春与校园躁动',
  'cat': 'rock'},
 {'id': 'metal',
  'name': '交响重金属',
  'en': 'Symphonic Metal',
  'icon': '⚙️',
  'color': '#991b1b',
  'bpm': 150,
  'key': 'E',
  'scale': 'minor',
  'time_sig': 4,
  'prog': 'p6415',
  'instruments': ['guitar', 'strings', 'lead', 'bass', 'drums'],
  'melody_inst': 'strings',
  'drum_style': 'epic',
  'tags': 'symphonic heavy metal, crushing down-tuned guitar chug riffs, soaring operatic female vocals, epic '
          'orchestral strings and choir, double bass drum gallops',
  'desc': '交响合唱叠加失真强力和弦与双踩，暗黑奇幻史诗大战',
  'cat': 'rock'},
 {'id': 'postrock',
  'name': '后摇情绪器乐',
  'en': 'Atmospheric Post-Rock',
  'icon': '🌫️',
  'color': '#64748b',
  'bpm': 88,
  'key': 'C',
  'scale': 'major',
  'time_sig': 4,
  'prog': 'p6415',
  'instruments': ['guitar', 'epiano', 'strings', 'pad', 'drums'],
  'melody_inst': 'guitar',
  'drum_style': 'pop',
  'tags': 'emotional cinematic post-rock instrumental, clean delay-drenched tremolo guitars, ambient soundscapes, '
          'slow-building crescendo strings, live dynamic drums',
  'desc': '大空间延迟点弦与层层递进的 Crescendo，旷野孤独与情绪爆发',
  'cat': 'rock'},
 {'id': 'britpop',
  'name': '英伦独立摇滚',
  'en': 'Britpop Anthem',
  'icon': '☂️',
  'color': '#3b82f6',
  'bpm': 120,
  'key': 'G',
  'scale': 'major',
  'time_sig': 4,
  'prog': 'p1645',
  'instruments': ['guitar', 'piano', 'strings', 'bass', 'drums'],
  'melody_inst': 'guitar',
  'drum_style': 'rock',
  'tags': '90s britpop indie rock anthem, jangly chorus electric guitars, soaring singalong melody, steady live rock '
          'drums, warm bass groove, wistful british rock vocal',
  'desc': '清脆合唱电吉他与万人大合唱旋律，公路旅行与英伦怀旧',
  'cat': 'rock'},
 {'id': 'jazz_swing',
  'name': '经典爵士摇摆',
  'en': 'Swing Jazz Club',
  'icon': '🎷',
  'color': '#eab308',
  'bpm': 126,
  'key': 'Bb',
  'scale': 'major',
  'time_sig': 4,
  'prog': 'p251',
  'instruments': ['epiano', 'guitar', 'bass', 'drums'],
  'melody_inst': 'epiano',
  'drum_style': 'lofi',
  'tags': 'classic 1930s swing jazz combo, walking upright bass, ride cymbal swing pattern, warm brass section stabs, '
          'vintage piano comping, sultry jazz club vibe',
  'desc': '行走贝斯与骑行镲摇摆律动，老上海百乐门与复古爵士酒吧',
  'cat': 'jazz'},
 {'id': 'bossa',
  'name': '巴萨诺瓦微风',
  'en': 'Bossa Nova Breeze',
  'icon': '🍹',
  'color': '#10b981',
  'bpm': 110,
  'key': 'D',
  'scale': 'major',
  'time_sig': 4,
  'prog': 'p251',
  'instruments': ['guitar', 'epiano', 'flute', 'bass', 'drums'],
  'melody_inst': 'flute',
  'drum_style': 'folk',
  'tags': 'smooth bossa nova, gentle nylon-string classical guitar syncopation, soft brushed snare, jazzy maj7 chords, '
          'breezy flute melody, brazilian seaside cafe',
  'desc': '尼龙弦切分与轻盈 brushes 鼓，里约午后与慵懒海岸咖啡',
  'cat': 'jazz'},
 {'id': 'blues',
  'name': '蓝调布鲁斯',
  'en': 'Slow Blues',
  'icon': '🎸',
  'color': '#2563eb',
  'bpm': 84,
  'key': 'E',
  'scale': 'mixolydian',
  'time_sig': 4,
  'prog': 'p251',
  'instruments': ['guitar', 'epiano', 'bass', 'drums'],
  'melody_inst': 'guitar',
  'drum_style': 'half',
  'tags': 'authentic chicago slow blues, soulful overdriven electric guitar bends, expressive vibrato solo, shuffle '
          'blues drums, warm organ and rhodes, gritty male vocal',
  'desc': '推弦揉弦电吉他独奏与 Shuffle 鼓点，烟酒嗓与人生沧桑',
  'cat': 'jazz'},
 {'id': 'classical_piano',
  'name': '古典钢琴独奏',
  'en': 'Classical Solo Piano',
  'icon': '🎼',
  'color': '#475569',
  'bpm': 80,
  'key': 'C',
  'scale': 'major',
  'time_sig': 4,
  'prog': 'p_canon',
  'instruments': ['piano'],
  'melody_inst': 'piano',
  'drum_style': 'none',
  'tags': 'solo classical grand piano piece, delicate fingerwork, romantic expressive dynamics, subtle rubato '
          'phrasing, resonant concert hall acoustics, pure acoustic piano',
  'desc': '纯三角钢琴独奏与细腻力度起伏，古典独白与静谧叙事',
  'cat': 'jazz'},
 {'id': 'neoclassical',
  'name': '新古典钢琴弦乐',
  'en': 'Neoclassical Strings',
  'icon': '🕊️',
  'color': '#94a3b8',
  'bpm': 72,
  'key': 'A',
  'scale': 'minor',
  'time_sig': 4,
  'prog': 'p6415',
  'instruments': ['piano', 'strings', 'pad'],
  'melody_inst': 'piano',
  'drum_style': 'none',
  'tags': 'modern neoclassical chamber music, intimate felt piano melody, solo cello and violin counterpoint, sparse '
          'atmospheric strings, minimalist emotional crescendo',
  'desc': '毛毡钢琴与独奏大提琴对话，极简克制的高级电影质感',
  'cat': 'jazz'},
 {'id': 'musical',
  'name': '音乐剧舞台',
  'en': 'Broadway Musical',
  'icon': '🎭',
  'color': '#db2777',
  'bpm': 116,
  'key': 'F',
  'scale': 'major',
  'time_sig': 4,
  'prog': 'p_canon',
  'instruments': ['piano', 'epiano', 'strings', 'lead', 'bass', 'drums'],
  'melody_inst': 'piano',
  'drum_style': 'pop',
  'tags': 'broadway musical theatre showtune, bright grand piano accompaniment, sweeping string section, bold brass '
          'fanfares, theatrical expressive female vocal, dramatic build',
  'desc': '华丽百老汇铜管与弦乐铺陈，角色独白与戏剧冲突高潮',
  'cat': 'jazz'},
 {'id': 'suspense',
  'name': '悬疑推理张力',
  'en': 'Suspense Thriller',
  'icon': '🕵️',
  'color': '#0ea5e9',
  'bpm': 98,
  'key': 'D',
  'scale': 'minor',
  'time_sig': 4,
  'prog': 'p6415',
  'instruments': ['strings', 'pad', 'piano', 'bass', 'drums'],
  'melody_inst': 'strings',
  'drum_style': 'half',
  'tags': 'tense detective thriller score, ticking clock percussion, staccato ostinato strings, deep pulsing synth '
          'bass, eerie dissonant textures, psychological suspense',
  'desc': '滴答节拍与不安弦乐断奏，探案推理与步步紧逼的危机',
  'cat': 'score'},
 {'id': 'horror_score',
  'name': '暗黑惊悚压迫',
  'en': 'Dark Horror Ambience',
  'icon': '👻',
  'color': '#7f1d1d',
  'bpm': 68,
  'key': 'C',
  'scale': 'minor',
  'time_sig': 4,
  'prog': 'p6415',
  'instruments': ['pad', 'strings', 'lead', 'bass'],
  'melody_inst': 'pad',
  'drum_style': 'none',
  'tags': 'dark horror movie soundscape, unsettling low drones, eerie whispers and metallic scrapes, dissonant high '
          'string tremolo, sudden sub-bass impacts, claustrophobic dread',
  'desc': '低频压迫嗡鸣与不协和泛音，鬼屋探险与高能恐怖预警',
  'cat': 'score'},
 {'id': 'tearjerker',
  'name': '催泪虐心弦乐',
  'en': 'Heartbreaking Score',
  'icon': '🥹',
  'color': '#3b82f6',
  'bpm': 66,
  'key': 'A',
  'scale': 'minor',
  'time_sig': 4,
  'prog': 'p6415',
  'instruments': ['piano', 'strings', 'pad'],
  'melody_inst': 'strings',
  'drum_style': 'none',
  'tags': 'heartbreaking emotional film score, sorrowful solo cello theme, fragile felt piano notes, swelling '
          'orchestral strings in the climax, poignant melancholic beauty',
  'desc': '独奏大提琴与逐步涌起的弦乐潮，诀别牺牲与回忆杀催泪',
  'cat': 'score'},
 {'id': 'xianxia_score',
  'name': '仙侠唯美云海',
  'en': 'Ethereal Xianxia',
  'icon': '☁️',
  'color': '#14b8a6',
  'bpm': 76,
  'key': 'G',
  'scale': 'pentatonic_minor',
  'time_sig': 4,
  'prog': 'p1235',
  'instruments': ['guzheng', 'flute', 'strings', 'pad', 'piano'],
  'melody_inst': 'flute',
  'drum_style': 'none',
  'tags': 'ethereal chinese xianxia fantasy score, graceful guzheng and xiao vertical flute, shimmering celesta '
          'chimes, lush celestial strings, floating cloud sea atmosphere',
  'desc': '古筝萧声与八音盒空灵泛音，御剑飞行与仙侠云海幻境',
  'cat': 'score'},
 {'id': 'cyberpunk',
  'name': '赛博朋克霓虹',
  'en': 'Cyberpunk Dystopia',
  'icon': '🤖',
  'color': '#06b6d4',
  'bpm': 112,
  'key': 'E',
  'scale': 'minor',
  'time_sig': 4,
  'prog': 'p6416',
  'instruments': ['lead', 'pad', 'bass', 'drums'],
  'melody_inst': 'lead',
  'drum_style': 'four',
  'tags': 'cyberpunk dystopian dark synth score, gritty analog bass sequence, neon haze pads, metallic percussion '
          'hits, futuristic noir city night, blade runner mood',
  'desc': '粗粝模拟贝斯序列与冷峻金属打击，霓虹雨夜与未来废土',
  'cat': 'score'},
 {'id': 'war_epic',
  'name': '战争战鼓冲锋',
  'en': 'Epic War Drums',
  'icon': '🥁',
  'color': '#b91c1c',
  'bpm': 128,
  'key': 'D',
  'scale': 'minor',
  'time_sig': 4,
  'prog': 'p6415',
  'instruments': ['strings', 'pad', 'lead', 'bass', 'drums'],
  'melody_inst': 'strings',
  'drum_style': 'epic',
  'tags': 'massive epic war drums, thunderous taiko ensemble percussion, aggressive brass stabs, tense string '
          'ostinatos, war horn calls, adrenaline battlefield charge',
  'desc': '密集太鼓军鼓连击与号角齐鸣，战前誓师与军团冲锋',
  'cat': 'score'},
 {'id': 'kpop',
  'name': '韩流 K-Pop 舞曲',
  'en': 'K-Pop Dance Hit',
  'icon': '💃',
  'color': '#ec4899',
  'bpm': 124,
  'key': 'C',
  'scale': 'minor',
  'time_sig': 4,
  'prog': 'p6416',
  'instruments': ['lead', 'pad', 'epiano', 'bass', 'drums'],
  'melody_inst': 'lead',
  'drum_style': 'four',
  'tags': 'catchy modern k-pop dance track, punchy trap-pop hybrid beat, sleek synth bass, addictive hook melody, '
          'sassy confident vocal delivery, polished idol group production',
  'desc': '洗脑 Hook 与切分舞曲编排，刀群舞与甜酷女团风',
  'cat': 'world'},
 {'id': 'jpop',
  'name': '日系 J-Pop 甜酷',
  'en': 'J-Pop Idol Pop',
  'icon': '🌸',
  'color': '#f472b6',
  'bpm': 134,
  'key': 'C',
  'scale': 'major',
  'time_sig': 4,
  'prog': 'p4536',
  'instruments': ['piano', 'lead', 'guitar', 'bass', 'drums'],
  'melody_inst': 'piano',
  'drum_style': 'pop',
  'tags': 'bright japanese j-pop idol song, sparkling piano arpeggios, catchy fast-paced melody, funky pop guitar '
          'licks, driving four-on-the-floor pop drums, joyful energetic vocal',
  'desc': '跳跃钢琴琶音与高密度旋律推进，樱花校园与偶像舞台',
  'cat': 'world'},
 {'id': 'reggae',
  'name': '加勒比雷鬼',
  'en': 'Island Reggae',
  'icon': '🏝️',
  'color': '#22c55e',
  'bpm': 76,
  'key': 'G',
  'scale': 'major',
  'time_sig': 4,
  'prog': 'p1645',
  'instruments': ['guitar', 'epiano', 'bass', 'drums'],
  'melody_inst': 'guitar',
  'drum_style': 'folk',
  'tags': 'laid-back jamaican reggae groove, offbeat skank clean guitar, deep melodic bassline, one-drop drums with '
          'rimshot, sunny beach island vibe, relaxed vocal',
  'desc': '反拍 Skank 吉他与 One-Drop 鼓点，海边度假与轻松午后',
  'cat': 'world'},
 {'id': 'flamenco',
  'name': '西班牙弗拉门戈',
  'en': 'Spanish Flamenco',
  'icon': '💃',
  'color': '#dc2626',
  'bpm': 124,
  'key': 'A',
  'scale': 'mixolydian',
  'time_sig': 4,
  'prog': 'p1645',
  'instruments': ['guitar', 'pad', 'strings', 'bass'],
  'melody_inst': 'guitar',
  'drum_style': 'pop',
  'tags': 'passionate spanish flamenco, virtuosic flamenco guitar rasgueado strums, rhythmic palmas hand claps, '
          'soulful cante vocals, dramatic minor harmony, fiery dance',
  'desc': '轮扫扫弦与拍掌击掌节奏，热情奔放的吉普赛舞步',
  'cat': 'world'},
 {'id': 'latin',
  'name': '热情拉丁桑巴',
  'en': 'Brazilian Samba',
  'icon': '🥁',
  'color': '#f59e0b',
  'bpm': 120,
  'key': 'C',
  'scale': 'major',
  'time_sig': 4,
  'prog': 'p1645',
  'instruments': ['guitar', 'flute', 'epiano', 'bass', 'drums'],
  'melody_inst': 'flute',
  'drum_style': 'pop',
  'tags': 'vibrant brazilian samba percussion, surdo bass drums, syncopated agogo bells, lively nylon guitar chords, '
          'festive carnival brass, joyful celebration',
  'desc': '巴图卡达鼓阵与桑巴铃声切分，狂欢节派对与热烈庆典',
  'cat': 'world'},
 {'id': 'wedding',
  'name': '婚礼誓言浪漫',
  'en': 'Wedding Romance',
  'icon': '💒',
  'color': '#f43f5e',
  'bpm': 96,
  'key': 'D',
  'scale': 'major',
  'time_sig': 4,
  'prog': 'p_canon',
  'instruments': ['piano', 'strings', 'guitar', 'flute'],
  'melody_inst': 'piano',
  'drum_style': 'none',
  'tags': 'romantic wedding ceremony instrumental, tender piano and string quartet arrangement, warm acoustic guitar '
          'arpeggio, heavenly harp glissando, pure love and devotion',
  'desc': '钢琴弦乐四重奏与竖琴泛音，婚礼入场与深情誓言时刻',
  'cat': 'scene'},
 {'id': 'kids',
  'name': '童趣活泼卡通',
  'en': 'Playful Kids Tune',
  'icon': '🧸',
  'color': '#facc15',
  'bpm': 116,
  'key': 'G',
  'scale': 'major',
  'time_sig': 4,
  'prog': 'p1645',
  'instruments': ['piano', 'lead', 'flute', 'bass', 'drums'],
  'melody_inst': 'flute',
  'drum_style': 'pop',
  'tags': 'cheerful playful kids music, bouncy toy piano melody, bright xylophone and glockenspiel, pizzicato strings, '
          'light handclaps and tambourine, cute and joyful',
  'desc': '玩具钢琴与木琴跳音拨弦弦乐，萌宠日常与儿童动画',
  'cat': 'scene'},
 {'id': 'festive',
  'name': '喜庆节日锣鼓',
  'en': 'Festive Chinese Gala',
  'icon': '🧨',
  'color': '#ef4444',
  'bpm': 120,
  'key': 'G',
  'scale': 'pentatonic_major',
  'time_sig': 4,
  'prog': 'p6253',
  'instruments': ['guzheng', 'flute', 'lead', 'strings', 'drums'],
  'melody_inst': 'guzheng',
  'drum_style': 'pop',
  'tags': 'joyful chinese new year festive music, lively suona and dizi flute, festive gong and cymbal crashes, '
          'cheerful pentatonic melody, celebratory drums, grand finale mood',
  'desc': '唢呐锣鼓齐鸣五声宫调，新春贺岁与开业喜庆场面',
  'cat': 'scene'},
 {'id': 'meditation',
  'name': '冥想自然白噪音',
  'en': 'Meditation Nature',
  'icon': '🧘',
  'color': '#34d399',
  'bpm': 60,
  'key': 'C',
  'scale': 'pentatonic_major',
  'time_sig': 4,
  'prog': 'p1235',
  'instruments': ['pad', 'flute', 'piano'],
  'melody_inst': 'flute',
  'drum_style': 'none',
  'tags': 'deep relaxation meditation ambient music, warm evolving drone pads, gentle singing bowl chimes, soft '
          'flowing water and wind textures, sparse warm notes, serene healing',
  'desc': '绵长暖音铺底与颂钵泛音，助眠减压与冥想禅修',
  'cat': 'scene'},
 {'id': 'workout',
  'name': '健身高燃卡点',
  'en': 'Workout Gym Hype',
  'icon': '🏋️',
  'color': '#f97316',
  'bpm': 135,
  'key': 'E',
  'scale': 'minor',
  'time_sig': 4,
  'prog': 'p6416',
  'instruments': ['lead', 'pad', 'bass', 'drums'],
  'melody_inst': 'lead',
  'drum_style': 'four',
  'tags': 'high-intensity workout motivation electronic music, aggressive driving kick drum, energizing synth stabs, '
          'relentless bass drop, sports gym training adrenaline',
  'desc': '高强度 135 BPM 重底鼓与冲击 Bass，运动健身与极限冲刺',
  'cat': 'scene'}]

for _g in GENRES:
    _g.setdefault("cat", _ORIG_GENRE_CAT.get(_g["id"], "pop"))
_existing_genre_ids = {g["id"] for g in GENRES}
for _g in EXTRA_GENRES:
    if _g["id"] not in _existing_genre_ids:
        GENRES.append(_g)
        _existing_genre_ids.add(_g["id"])

_GENRE_MAP = {g["id"]: g for g in GENRES}
_INST_MAP = {i["id"]: i for i in INSTRUMENTS}
_PROG_MAP = {p["id"]: p for p in PROGRESSIONS}


# ---------------- 音色物理合成（缓存加速） ----------------

def _env_adsr(n: int, sr: int, a=0.01, d=0.12, s=0.65, r=0.15, dur=None) -> np.ndarray:
    total = n / sr if dur is None else max(dur, 0.03)
    t = np.arange(n, dtype=np.float64) / sr
    e = np.ones(n, dtype=np.float64) * s
    na = max(1, int(a * sr))
    if na < n:
        e[:na] = np.linspace(0, 1, na)
    if a < total:
        d_end = min(n, na + int(d * sr))
        if d_end > na:
            e[na:d_end] = np.linspace(1, s, d_end - na)
    # release 靠近尾部
    nr = min(n, int(r * sr))
    if nr > 0:
        e[-nr:] *= np.linspace(1, 0, nr)
    # 若 sound 本身结束时间早于总长度则自然衰减到 0
    tail_start = int(total * sr)
    if tail_start < n:
        e[tail_start:] = 0
    return e


@functools.lru_cache(maxsize=3000)
def synth_note_cached(inst: str, midi: int, dur: float, vel: float) -> np.ndarray:
    dur = max(0.08, min(20.0, float(dur)))
    n = int(dur * SR)
    t = np.arange(n, dtype=np.float64) / SR
    f = midi_freq(midi)
    rng = np.random.default_rng((midi * 131 + int(dur * 100)) % (2**31 - 1))

    if inst == "piano":
        sig = np.zeros(n, dtype=np.float64)
        for k, amp in enumerate((1.0, 0.48, 0.26, 0.15, 0.09, 0.05), start=1):
            det = 1.0006 if k % 2 == 0 else 0.9995
            sig += amp * np.sin(2 * np.pi * f * k * det * t) * np.exp(-t * (1.2 + k * 0.85))
        env = (1 - np.exp(-t / 0.003)) * (0.55 * np.exp(-t * 1.8) + 0.45 * np.exp(-t * 0.35))
        sig = sig * env
        rel = min(n, int(0.08 * SR))
        sig[-rel:] *= np.linspace(1, 0, rel)
    elif inst == "epiano":
        mod_idx = 2.2 * np.exp(-t * 4.5) + 0.25
        mod = np.sin(2 * np.pi * (2 * f) * t)
        sig = np.sin(2 * np.pi * f * t + mod_idx * mod)
        sig += 0.28 * np.sin(2 * np.pi * f * 2.002 * t) * np.exp(-t * 3.0)
        env = (1 - np.exp(-t / 0.004)) * np.exp(-t * 1.1)
        sig = sig * env
        rel = min(n, int(0.12 * SR))
        sig[-rel:] *= np.linspace(1, 0, rel)
    elif inst in ("guitar", "guzheng"):
        # Karplus-Strong 拨弦物理建模
        period = max(2, int(round(SR / f)))
        buf = rng.uniform(-1, 1, period)
        if inst == "guzheng":
            # 古筝更明亮的初始激励与更长延音
            buf = np.resize(np.concatenate([buf[:period // 2], buf[:period // 2][::-1]]), period)
        out = np.zeros(n, dtype=np.float64)
        damp = 0.994 if inst == "guitar" else 0.9965
        b1, b2 = 0.52, 0.48
        idx = 0
        for i in range(n):
            cur = buf[idx]
            out[i] = cur
            nxt = (idx + 1) % period
            avg = b1 * cur + b2 * buf[nxt]
            buf[idx] = avg * damp
            idx = nxt
        # 拨片触感起音
        click_n = min(n, int(0.004 * SR))
        out[:click_n] += rng.normal(0, 0.18, click_n) * np.linspace(1, 0, click_n)
        env = np.minimum(1.0, t / 0.002) * np.exp(-t * (0.55 if inst == "guitar" else 0.9))
        sig = out * env
        # 尾部柔化防爆音
        rel = min(n, int(0.06 * SR))
        sig[-rel:] *= np.linspace(1, 0, rel)
    elif inst == "bass":
        s1 = signal.sawtooth(2 * np.pi * f * t)
        s2 = np.sign(np.sin(2 * np.pi * f * t * 0.999))
        raw = 0.55 * s1 + 0.35 * np.sin(2 * np.pi * f * t) + 0.18 * s2
        b_lp, a_lp = signal.butter(2, min(0.95, (f * 6) / (SR / 2)))
        filtered = signal.lfilter(b_lp, a_lp, raw)
        env = (1 - np.exp(-t / 0.005)) * np.exp(-t * 2.2) + 0.25 * np.exp(-t * 0.5)
        sig = filtered * np.minimum(env, 1.0)
        rel = min(n, int(0.04 * SR))
        sig[-rel:] *= np.linspace(1, 0, rel)
    elif inst in ("strings", "pad"):
        sig = np.zeros(n, dtype=np.float64)
        detunes = (-0.0045, -0.0021, 0.0, 0.0023, 0.0048) if inst == "strings" else (-0.006, -0.003, 0.003, 0.006)
        for dt in detunes:
            if inst == "strings":
                sig += signal.sawtooth(2 * np.pi * f * (1 + dt) * t) * 0.32
            else:
                sig += (np.sin(2 * np.pi * f * (1 + dt) * t) + 0.4 * signal.sawtooth(2 * np.pi * f * (1 + dt) * t)) * 0.22
        b_lp, a_lp = signal.butter(2, min(0.9, (f * (5 if inst == "strings" else 4)) / (SR / 2)))
        sig = signal.lfilter(b_lp, a_lp, sig)
        if inst == "strings":
            env = np.minimum(1.0, t / 0.35) * np.minimum(1.0, (dur - t) / 0.45)
        else:
            env = np.minimum(1.0, t / 0.9) * np.minimum(1.0, (dur - t) / 1.0)
        sig *= np.clip(env, 0, 1)
    elif inst == "lead":
        vib_depth = np.minimum(1.0, np.maximum(0.0, (t - 0.18) / 0.25)) * 0.0045
        phase = 2 * np.pi * f * (t + (vib_depth * np.sin(2 * np.pi * 5.6 * t)) * t * 0.1)
        # 用相位积分保证颤音频率准确
        inst_f = f * (1.0 + vib_depth * np.sin(2 * np.pi * 5.5 * t))
        ph = 2 * np.pi * np.cumsum(inst_f) / SR
        sig = 0.5 * signal.sawtooth(ph) + 0.4 * np.sin(ph) + 0.2 * signal.square(ph)
        env = (1 - np.exp(-t / 0.012)) * (0.85 - 0.2 * (t / max(dur, 0.1)))
        sig *= env
        rel = min(n, int(0.06 * SR))
        sig[-rel:] *= np.linspace(1, 0, rel)
    elif inst == "flute":
        vib_depth = np.minimum(1.0, np.maximum(0.0, (t - 0.2) / 0.3)) * 0.006
        inst_f = f * (1.0 + vib_depth * np.sin(2 * np.pi * 4.8 * t))
        ph = 2 * np.pi * np.cumsum(inst_f) / SR
        breath = rng.normal(0, 1, n)
        b_hp, a_hp = signal.butter(1, 1800 / (SR / 2), btype="high")
        breath = signal.lfilter(b_hp, a_hp, breath) * 0.06
        sig = np.sin(ph) + 0.16 * np.sin(2 * ph) + 0.06 * np.sin(3 * ph) + breath
        env = np.minimum(1.0, t / 0.08) * np.minimum(1.0, (dur - t) / 0.12)
        sig *= np.clip(env, 0, 1)
    else:
        sig = np.sin(2 * np.pi * f * t) * np.exp(-t * 1.5)

    peak = np.max(np.abs(sig)) or 1.0
    sig = (sig / peak) * (0.55 * float(vel))
    return sig.astype(np.float32)


@functools.lru_cache(maxsize=256)
def drum_hit(kind: str, sr: int = SR) -> np.ndarray:
    rng = np.random.default_rng(hash(kind) % (2**31 - 1))
    if kind == "kick":
        n = int(0.42 * sr)
        t = np.arange(n) / sr
        freq = 46 + 120 * np.exp(-t * 38)
        ph = 2 * np.pi * np.cumsum(freq) / sr
        body = np.sin(ph) * np.exp(-t * 7.5)
        click = rng.normal(0, 1, n) * np.exp(-t * 400) * 0.25
        return ((body + click) * 0.95).astype(np.float32)
    if kind == "snare":
        n = int(0.28 * sr)
        t = np.arange(n) / sr
        tone = np.sin(2 * np.pi * 185 * t) * np.exp(-t * 22) * 0.45
        noise = rng.normal(0, 1, n)
        b, a = signal.butter(2, [1200 / (sr / 2), 9000 / (sr / 2)], btype="band")
        ns = signal.lfilter(b, a, noise) * np.exp(-t * 14) * 0.55
        return (tone + ns).astype(np.float32)
    if kind == "clap":
        n = int(0.3 * sr)
        t = np.arange(n) / sr
        noise = rng.normal(0, 1, n)
        b, a = signal.butter(2, [900 / (sr / 2), 7000 / (sr / 2)], btype="band")
        ns = signal.lfilter(b, a, noise)
        env = (np.exp(-np.maximum(0, t - 0.0) * 200) * (t < 0.025)
               + np.exp(-np.maximum(0, t - 0.012) * 200) * ((t >= 0.012) & (t < 0.035))
               + np.exp(-np.maximum(0, t - 0.024) * 200) * ((t >= 0.024) & (t < 0.045))
               + np.exp(-np.maximum(0, t - 0.028) * 28) * 0.8)
        return (ns * env * 0.6).astype(np.float32)
    if kind == "openhat":
        n = int(0.3 * sr)
        t = np.arange(n) / sr
        noise = rng.normal(0, 1, n)
        b, a = signal.butter(2, 6800 / (sr / 2), btype="high")
        ns = signal.lfilter(b, a, noise) * np.exp(-t * 14)
        return (ns * 0.28).astype(np.float32)
    if kind == "crash":
        n = int(1.8 * sr)
        t = np.arange(n) / sr
        noise = rng.normal(0, 1, n)
        b, a = signal.butter(2, [3000 / (sr / 2), 12000 / (sr / 2)], btype="band")
        ns = signal.lfilter(b, a, noise) * np.exp(-t * 2.4)
        return (ns * 0.35).astype(np.float32)
    # closed hat
    n = int(0.07 * sr)
    t = np.arange(n) / sr
    noise = rng.normal(0, 1, n)
    b, a = signal.butter(2, 7500 / (sr / 2), btype="high")
    ns = signal.lfilter(b, a, noise) * np.exp(-t * 65)
    return (ns * 0.28).astype(np.float32)


def _pan_stereo(mono: np.ndarray, pan: float) -> np.ndarray:
    """等功率声像 pan ∈ [-1, 1]。"""
    p = (float(np.clip(pan, -1, 1)) + 1.0) * math.pi / 4.0
    out = np.empty((len(mono), 2), dtype=np.float32)
    out[:, 0] = mono * math.cos(p)
    out[:, 1] = mono * math.sin(p)
    return out


# ---------------- 作曲编曲草稿与多轨渲染 ----------------

DEFAULT_TRACK_MIX = {
    "piano": {"vol": 0.78, "pan": -0.12, "mute": False},
    "epiano": {"vol": 0.68, "pan": 0.08, "mute": False},
    "guitar": {"vol": 0.66, "pan": 0.22, "mute": False},
    "guzheng": {"vol": 0.72, "pan": 0.18, "mute": False},
    "strings": {"vol": 0.42, "pan": -0.18, "mute": False},
    "pad": {"vol": 0.32, "pan": 0.24, "mute": False},
    "lead": {"vol": 0.74, "pan": 0.0, "mute": False},
    "flute": {"vol": 0.74, "pan": -0.04, "mute": False},
    "bass": {"vol": 0.72, "pan": 0.0, "mute": False},
    "drums": {"vol": 0.86, "pan": 0.0, "mute": False},
}


def steps_per_bar(time_sig) -> int:
    try:
        ts = int(time_sig)
    except Exception:
        ts = 4
    return {3: 6, 6: 6, 12: 12, 2: 4}.get(ts, 8)


def build_progression(prog_id: str, key: str, scale: str) -> list[str]:
    p = _PROG_MAP.get(prog_id) or PROGRESSIONS[0]
    # 若用户指定小调调式，小调 6 级即该小调主音，需按小调级数解读经典中文级数（1=大调1级，小调作品仍以自然音阶内相对级数取和弦）
    # 为保证华语常用「6415 = Am-F-C-G」在 A 小调准确成立，直接以「调式一级/相对大三调级数」处理：
    return [degree_chord(d, key, scale) for d in p["degrees"]]


def prog_chords_for_degrees(degrees: list[int], key: str, scale: str) -> list[str]:
    # 华语数字级数约定：大调直接按大调音阶；小调歌曲的「6」指小调主音（如 A 小调 6 = Am），所以按相对大调音级理解更贴合用户习惯
    if scale in ("minor", "pentatonic_minor"):
        # 在自然小调中 1~7 级直接映射：i ii III iv v VI VII；但 6415 这类和弦名用六度级数相对大调更常用。
        # 这里统一按「调内自然级数」推导，保证 I/VI/IV/V 与各调式一致：
        pass
    return [degree_chord(d, key, scale) for d in degrees]


def resolve_prog_chords(prog_id: str, key: str, scale: str) -> list[str]:
    p = _PROG_MAP.get(prog_id) or PROGRESSIONS[0]
    degs = p["degrees"]
    # 流行/古风小调中常用的 6415/4536251 以关系大调计算（A 小调的关系大调是 C 大调 -> Am F C G），听感与华语乐理惯例一致
    key_pc = note_pc(key)
    if scale in ("minor", "pentatonic_minor"):
        major_ref_pc = (key_pc + 3) % 12
        return [degree_chord_in_pc(d, major_ref_pc, "major") for d in degs]
    return [degree_chord(d, key, scale) for d in degs]


def degree_chord_in_pc(deg: int, key_pc: int, scale: str) -> str:
    key_name = note_pc_name(key_pc)
    return degree_chord(deg, key_name, scale)


SECTION_PRESETS = [
    {"type": "intro", "name": "前奏", "bars": 4, "density": 0.42, "drums": 0.0},
    {"type": "verse", "name": "主歌 A", "bars": 8, "density": 0.52, "drums": 0.35},
    {"type": "prechorus", "name": "预副歌", "bars": 4, "density": 0.68, "drums": 0.6},
    {"type": "chorus", "name": "副歌 B", "bars": 8, "density": 0.9, "drums": 0.95},
    {"type": "interlude", "name": "间奏", "bars": 4, "density": 0.55, "drums": 0.3},
    {"type": "verse", "name": "主歌 A2", "bars": 8, "density": 0.56, "drums": 0.45},
    {"type": "chorus", "name": "高潮副歌", "bars": 8, "density": 1.0, "drums": 1.0},
    {"type": "outro", "name": "尾奏", "bars": 4, "density": 0.38, "drums": 0.0},
]


def make_arrangement(genre_id: str = "pop", key: str | None = None, scale: str | None = None,
                     bpm: int | None = None, progression_id: str | None = None,
                     time_sig: int = 4, instruments: list[str] | None = None) -> dict:
    g = _GENRE_MAP.get(genre_id) or GENRES[0]
    use_key = key or g["key"]
    use_scale = scale or g["scale"]
    use_bpm = int(bpm or g["bpm"])
    use_ts = int(time_sig or g.get("time_sig") or 4)
    spb = steps_per_bar(use_ts)
    base_chords = resolve_prog_chords(progression_id or g["prog"], use_key, use_scale)
    tracks = list(instruments or g["instruments"])

    sections = []
    rng = random.Random(use_bpm * 17 + note_pc(use_key))
    for idx, sp in enumerate(SECTION_PRESETS):
        if sp["type"] == "chorus" and ("pad" in tracks or "strings" in tracks) and "lead" not in tracks:
            pass
        sec_tracks = list(tracks)
        if sp["type"] == "intro":
            # 前奏精简鼓组，突出主奏乐器
            if "drums" in sec_tracks and g["drum_style"] in ("none", "ambient"):
                sec_tracks.remove("drums")
        if sp["type"] == "outro" and "drums" in sec_tracks:
            sec_tracks = [t for t in sec_tracks if t != "drums"] if g["drum_style"] == "none" else sec_tracks
        sec = {
            "id": f"s_{idx+1}_{uuid.uuid4().hex[:5]}",
            "name": sp["name"],
            "type": sp["type"],
            "bars": sp["bars"],
            "tracks": sec_tracks,
            "density": sp["density"],
            "drums": sp["drums"] if "drums" in sec_tracks else 0.0,
            "chords": list(base_chords),
        }
        sections.append(sec)

    mix = {inst["id"]: dict(DEFAULT_TRACK_MIX.get(inst["id"], {"vol": 0.7, "pan": 0.0, "mute": False})) for inst in INSTRUMENTS}
    melody_inst = g["melody_inst"] if g["melody_inst"] in tracks else ("piano" if "piano" in tracks else (tracks[0] if tracks else "piano"))
    arr = {
        "genre": g["id"],
        "bpm": max(50, min(190, use_bpm)),
        "key": use_key,
        "scale": use_scale,
        "time_sig": use_ts,
        "chords": base_chords,
        "sections": sections,
        "melody": [],
        "melody_inst": melody_inst,
        "track_mix": mix,
        "tags": g["tags"],
        "drum_style": g["drum_style"],
    }
    arr["melody"] = generate_melody(arr)
    return arr


def section_positions(arr: dict) -> list[dict]:
    spb = steps_per_bar(arr.get("time_sig", 4))
    cur = 0
    out = []
    for sec in arr.get("sections") or []:
        bars = max(1, min(64, int(sec.get("bars") or 4)))
        dur_steps = bars * spb
        row = dict(sec)
        row["start_step"] = cur
        row["end_step"] = cur + dur_steps
        row["total_steps"] = dur_steps
        out.append(row)
        cur += dur_steps
    return out


def generate_melody(arr: dict, section_id: str | None = None, seed: int | None = None) -> list[dict]:
    """调内动机+答句乐理作曲：主歌中低音区叙事，预副歌上行推进，副歌高音区记忆点反复。"""
    key = arr.get("key") or "A"
    scale = arr.get("scale") or "minor"
    pcs = scale_pcs(key, scale)
    key_pc = note_pc(key)
    spb = steps_per_bar(arr.get("time_sig", 4))
    rng = random.Random(seed if seed is not None else random.randint(1, 10**9))

    # 构建跨两个八度的调内音阶（MIDI 48~84），聚焦舒适人声区
    scale_midis = []
    for octv in (4, 5):
        base = (octv + 1) * 12 + key_pc
        for iv in scale_pcs(key, scale):
            rel = (iv - key_pc) % 12
            m = base + rel
            if 50 <= m <= 88:
                scale_midis.append(m)
    scale_midis = sorted(set(scale_midis))
    tonic_midis = [m for m in scale_midis if (m - key_pc) % 12 == 0] or [64]
    fifth_midis = [m for m in scale_midis if (m - key_pc) % 12 in (7, 10)] or scale_midis[:3]

    positions = section_positions(arr)
    existing = [n for n in (arr.get("melody") or []) if section_id and n.get("sec") != section_id]
    target_secs = [s for s in positions if not section_id or s["id"] == section_id]

    rhythm_banks = {
        "low": [[4, 2, 2], [4, 4], [2, 2, 4], [3, 3, 2], [6, 2]],
        "mid": [[2, 2, 2, 2], [3, 1, 2, 2], [2, 1, 1, 2, 2], [4, 2, 1, 1], [1, 1, 2, 2, 2]],
        "high": [[1, 1, 2, 1, 1, 2], [2, 1, 1, 1, 1, 2], [1, 1, 1, 1, 2, 2], [2, 2, 1, 1, 2]],
    }

    for sec in target_secs:
        stype = sec.get("type", "verse")
        density = float(sec.get("density", 0.6))
        sec_chords = sec.get("chords") or arr.get("chords") or ["Am", "F", "C", "G"]
        # 本段和弦跨度：每小节一个和弦（若和弦列表长度等于小节数则逐小节对齐，否则循环填充）
        bars = max(1, int(sec.get("bars") or 4))
        chord_per_bar = []
        for b in range(bars):
            ci = b % max(1, len(sec_chords))
            chord_per_bar.append(sec_chords[ci])
        chord_tones_per_step = []
        for b in range(bars):
            pitches = chord_pitches(chord_per_bar[b], 4)
            for s in range(spb):
                chord_tones_per_step.append(pitches)

        # 音区中心：副歌高亢、前奏空灵、主歌深情
        if stype in ("chorus", "final_chorus"):
            target_lo, target_hi = 64, 81
            bank = rhythm_banks["high"] if density > 0.75 else rhythm_banks["mid"]
        elif stype in ("prechorus", "bridge"):
            target_lo, target_hi = 58, 74
            bank = rhythm_banks["mid"]
        else:
            target_lo, target_hi = 55, 70
            bank = rhythm_banks["low"] if density < 0.6 else rhythm_banks["mid"]

        cand = [m for m in scale_midis if target_lo <= m <= target_hi] or scale_midis
        total_s = bars * spb
        step = 0
        motif = []  # 记忆点动机（首乐句的 (相对音级, 节奏) 序列），后乐句复用形成主题
        phrase_idx = 0
        prev_idx = len(cand) // 2
        while step < total_s:
            # 两小节（或 spb*2 步）为一个乐句单元
            phrase_start = (step // (2 * spb)) * (2 * spb)
            phrase_len = min(2 * spb, total_s - phrase_start)
            use_motif = (step > phrase_start)  # 同一两小节内后半句重复前半句节奏与走向（答句）
            dur_choices = bank[(phrase_idx + step // (2 * spb)) % len(bank)]
            local_step = step - phrase_start
            phrase_notes = []
            # 若已有动机节奏则优先套用
            for k, d in enumerate(dur_choices):
                if step >= total_s:
                    break
                if total_s - step < 1:
                    break
                actual_d = min(d, total_s - step)
                # 避免最后一小节全满无气口
                if step + actual_d >= total_s and actual_d > 1:
                    actual_d = max(1, actual_d - 1)

                chord_now = chord_tones_per_step[min(total_s - 1, step)]
                # 强拍（每拍起始偶数步）优先落和弦音
                on_beat = (step % 2 == 0)
                if on_beat and rng.random() < 0.75:
                    # 选择距离 prev_idx 最近的和弦音（在 cand 里的索引）
                    best_idx = prev_idx
                    best_score = -999.0
                    for ci, m in enumerate(cand):
                        is_chord = any((m % 12) in [p % 12 for p in chord_now] for _ in [0])
                        dist = abs(ci - prev_idx)
                        score = (2.4 if is_chord else -0.5) - dist * 0.65 + rng.uniform(-0.3, 0.3)
                        if score > best_score:
                            best_score = score
                            best_idx = ci
                    idx_now = best_idx
                else:
                    # 弱拍级进经过音
                    step_move = rng.choice([-2, -1, -1, 1, 1, 2])
                    if len(motif) > 0 and k < len(motif):
                        rel_dir = motif[k]
                        step_move = max(-3, min(3, int(round(rel_dir))))
                    idx_now = max(0, min(len(cand) - 1, prev_idx + step_move))

                # 乐句收尾落在主音或五音
                if step + actual_d >= phrase_start + phrase_len - 1:
                    stable = tonic_midis if phrase_idx % 2 == 0 else fifth_midis
                    near = [m for m in cand if m in stable] or cand
                    idx_now = min(range(len(cand)), key=lambda i: abs(cand[i] - near[-1]))
                    actual_d = max(actual_d, min(4, total_s - step))
                if not motif or step - phrase_start < phrase_len // 2:
                    motif.append(idx_now - prev_idx if motif else 0)
                phrase_notes.append({"sec": sec["id"], "step": int(step), "dur": int(actual_d), "midi": int(cand[idx_now]), "vel": round(0.78 + 0.16 * density, 2)})
                prev_idx = idx_now
                step += max(1, actual_d)
                local_step += max(1, actual_d)
            phrase_idx += 1
            # 防止死循环
            if step <= phrase_start:
                step = phrase_start + spb
        existing.extend(phrase_notes)
    # 清理落在同一段同一起点的重复音符
    seen = set()
    cleaned = []
    for n in sorted(existing, key=lambda x: (str(x.get("sec")), int(x.get("step", 0)), int(x.get("midi", 60)))):
        k = (n.get("sec"), int(n.get("step", 0)), int(n.get("midi", 60)))
        if k not in seen:
            seen.add(k)
            cleaned.append(n)
    return cleaned


def _add_mono(buf: np.ndarray, mono: np.ndarray, start_samp: int, gain: float, pan: float):
    if len(mono) == 0 or gain <= 0:
        return
    n = len(mono)
    s0 = max(0, int(start_samp))
    m0 = s0 - int(start_samp)
    if m0 >= n:
        return
    s1 = min(len(buf), s0 + (n - m0))
    if s1 <= s0:
        return
    seg = mono[m0:m0 + (s1 - s0)] * float(gain)
    p = (float(np.clip(pan, -1, 1)) + 1.0) * math.pi / 4.0
    buf[s0:s1, 0] += seg * math.cos(p)
    buf[s0:s1, 1] += seg * math.sin(p)


def make_reverb_ir(room: float = 0.5, rt60: float | None = None, seed: int = 42) -> np.ndarray:
    rng = np.random.default_rng(seed)
    rt = float(rt60) if rt60 else (0.9 + 2.4 * max(0.05, min(1.0, room)))
    length = int(min(3.5, rt * 1.2) * SR)
    t = np.arange(length) / SR
    ir = np.zeros((length, 2), dtype=np.float32)
    pre = int(0.022 * SR)
    for ch in range(2):
        noise = rng.normal(0, 1, length)
        b, a = signal.butter(2, 5200 / (SR / 2), btype="low")
        noise = signal.lfilter(b, a, noise)
        env = np.exp(-6.91 * t / max(0.2, rt))
        tail = noise * env * 0.035
        tail[:pre] = 0
        # 早期反射脉冲
        for delay_ms, amp in ((29, 0.22), (47, 0.16), (71, 0.12), (113, 0.08)):
            pos = int((delay_ms / 1000.0 + (0.004 if ch else 0.0)) * SR)
            if pos < length:
                tail[pos] += amp
        ir[:, ch] = tail
    return ir


def apply_reverb(stereo: np.ndarray, amount: float = 0.2, room: float = 0.45) -> np.ndarray:
    if amount <= 0.001:
        return stereo
    ir = make_reverb_ir(room)
    wet = np.zeros_like(stereo, dtype=np.float32)
    for ch in range(2):
        wet[:, ch] = signal.fftconvolve(stereo[:, ch], ir[:, ch], mode="full")[:len(stereo)]
    w = min(0.65, max(0.0, float(amount)))
    out = stereo * (1.0 - w * 0.55) + wet * w * 1.9
    return out


def render_arrangement(arr: dict, sr: int = SR, progress_cb=None) -> np.ndarray:
    """渲染多轨乐理编曲为立体声 float32 波形 (N, 2)。"""
    bpm = float(np.clip(arr.get("bpm", 92), 40, 240))
    step_sec = 60.0 / bpm / 2.0
    positions = section_positions(arr)
    total_steps = sum(int(s.get("total_steps", 0)) for s in positions)
    if total_steps <= 0:
        raise ValueError("曲式段落为空，请至少添加一个段落")
    total_samples = int(total_steps * step_sec * sr) + int(2.5 * sr)
    mix = np.zeros((total_samples, 2), dtype=np.float32)

    track_mix = dict(DEFAULT_TRACK_MIX)
    for k, v in (arr.get("track_mix") or {}).items():
        if isinstance(v, dict):
            base = dict(DEFAULT_TRACK_MIX.get(k, {"vol": 0.7, "pan": 0.0, "mute": False}))
            base.update(v)
            track_mix[k] = base

    melody = arr.get("melody") or []
    melody_inst = arr.get("melody_inst") or "piano"
    drum_style = arr.get("drum_style") or (_GENRE_MAP.get(arr.get("genre"), GENRES[0])["drum_style"])
    spb = steps_per_bar(arr.get("time_sig", 4))

    def step_to_samp(st):
        return int(st * step_sec * sr)

    for s_idx, sec in enumerate(positions):
        st_sec = sec["start_step"] * step_sec
        bars = max(1, int(sec.get("bars") or 4))
        s_tracks = sec.get("tracks") or []
        density = float(sec.get("density", 0.6))
        drum_amt = float(sec.get("drums", 0.6 if "drums" in s_tracks else 0.0))
        sec_chords = sec.get("chords") or arr.get("chords") or ["Am"]
        sec_len_sec = bars * spb * step_sec

        # 每小节和弦
        bar_chords = []
        for b in range(bars):
            bar_chords.append(sec_chords[b % max(1, len(sec_chords))])

        # 1) 和声与铺底
        for inst in s_tracks:
            if inst == melody_inst and inst != "drums":
                continue
            tm = track_mix.get(inst, DEFAULT_TRACK_MIX.get(inst, {"vol": 0.7}))
            if tm.get("mute"):
                continue
            vol = float(tm.get("vol", 0.7))
            base_pan = float(tm.get("pan", 0.0))
            role = (_INST_MAP.get(inst) or {}).get("role", "harmony")

            if inst in ("piano", "epiano") or role == "harmony":
                tone_inst = inst if inst in ("piano", "epiano") else "piano"
                for b, cname in enumerate(bar_chords):
                    pitches = chord_pitches(cname, 4)
                    if b * spb >= bars * spb:
                        break
                    bar_st = sec["start_step"] + b * spb
                    if density >= 0.78 and tone_inst == "piano":
                        # 副歌：柱式推进 + 高音点缀
                        for s_off in (0, 4):
                            t_samp = step_to_samp(bar_st + s_off)
                            for p in pitches[:4]:
                                _add_mono(mix, synth_note_cached(tone_inst, p, int(step_sec * 4 * 1000) / 1000.0, 0.5), t_samp, vol * 0.42, base_pan - 0.08)
                        arp_order = [pitches[-1] + 12, pitches[0] + 12, pitches[min(2, len(pitches)-1)] + 12, pitches[-1] + 12]
                        for k, p in enumerate(arp_order):
                            _add_mono(mix, synth_note_cached(tone_inst, min(96, p), step_sec * 1.4, 0.45), step_to_samp(bar_st + 1 + k * 2), vol * 0.32, base_pan + 0.15)
                    else:
                        # 分解和弦琶音：根-三-五-七-五-三
                        order = [0, 1, 2, len(pitches) - 1, 2, 1, 2, 1]
                        arp = [pitches[min(len(pitches) - 1, o)] for o in order]
                        skip_odd = density < 0.42
                        for k in range(min(spb, 8)):
                            if skip_odd and k % 2 == 1:
                                continue
                            p = arp[k % len(arp)] + (12 if inst == "epiano" else 0)
                            note_d = step_sec * (3.2 if skip_odd else 1.9)
                            _add_mono(mix, synth_note_cached(tone_inst, p, note_d, 0.62), step_to_samp(bar_st + k), vol * 0.5, base_pan)

            elif role == "pluck":
                if inst == "guitar":
                    for b, cname in enumerate(bar_chords):
                        pitches = chord_pitches(cname, 3)
                        bar_st = sec["start_step"] + b * spb
                        # 根音低音
                        _add_mono(mix, synth_note_cached("guitar", pitches[0] - 12 if pitches[0] - 12 >= 36 else pitches[0], step_sec * 4, 0.65), step_to_samp(bar_st), vol * 0.52, base_pan - 0.1)
                        if density > 0.75:
                            # 副歌扫弦（错开 6ms 的扫弦手感）
                            for s_off in (0, 4):
                                for j, p in enumerate(pitches):
                                    _add_mono(mix, synth_note_cached("guitar", p + 12, step_sec * 3.2, 0.55), step_to_samp(bar_st + s_off) + int(j * 0.006 * sr), vol * 0.26, base_pan + 0.06)
                        else:
                            # 指弹分解
                            seq = [pitches[min(len(pitches)-1, i)] + 12 for i in (0, 1, 2, 1, 2, 1, 2, 1)]
                            for k in range(min(spb, 8)):
                                if density < 0.45 and k % 2 == 1:
                                    continue
                                _add_mono(mix, synth_note_cached("guitar", seq[k % len(seq)], step_sec * 1.8, 0.58), step_to_samp(bar_st + k), vol * 0.38, base_pan + (k % 3 - 1) * 0.12)
                elif inst == "guzheng":
                    pent = scale_pcs(arr.get("key", "A"), "pentatonic_minor")
                    base_root = (4 + 1) * 12 + note_pc(arr.get("key", "A"))
                    pent_midis = []
                    for o in (0, 12):
                        for iv in pent:
                            # pent 是调内偏移，转回相对根音音高
                            rel = iv
                            m = base_root + o + rel
                            if m <= 96:
                                pent_midis.append(m)
                    pent_midis = sorted(set(pent_midis))[:10] or [69, 72, 74, 76, 79]
                    for b, cname in enumerate(bar_chords):
                        pitches = chord_pitches(cname, 4)
                        bar_st = sec["start_step"] + b * spb
                        for k in (0, 3, 6):
                            if k < spb:
                                p = pitches[(k // 2) % len(pitches)] + 12
                                _add_mono(mix, synth_note_cached("guzheng", p, step_sec * 3.0, 0.6), step_to_samp(bar_st + k), vol * 0.42, base_pan)
                    # 每两小节一次古筝刮奏（五声上行）
                    for b in range(0, bars, 2):
                        gliss_st = sec["start_step"] + b * spb + (spb * 0.5 if density > 0.5 else 0)
                        gliss_notes = pent_midis[-7:] if density < 0.7 else pent_midis[:8]
                        if density < 0.5:
                            gliss_notes = pent_midis[:5]
                        for j, p in enumerate(gliss_notes):
                            samp_off = step_to_samp(gliss_st) + int(j * 0.048 * sr)
                            _add_mono(mix, synth_note_cached("guzheng", p, step_sec * 5.0, 0.52), samp_off, vol * 0.36, base_pan + (j - 3) * 0.05)

            elif role == "pad":
                for b, cname in enumerate(bar_chords):
                    # 两小节铺一次减少 CPU 与浑浊
                    if b % 2 != 0 and arr.get("scale", "") != "ambient":
                        continue
                    pitches = chord_pitches(cname, 3)
                    dur_s = step_sec * spb * (2 if b + 1 < bars else 1) * 1.08
                    t_samp = step_to_samp(sec["start_step"] + b * spb)
                    for j, p in enumerate(pitches):
                        _add_mono(mix, synth_note_cached(inst, p, dur_s, 0.5), t_samp, vol * 0.42, base_pan + (j - 1.5) * 0.2)

            elif role == "bass":
                for b, cname in enumerate(bar_chords):
                    _, root_pc = chord_notes_from_symbol(cname)
                    root_m = (3 + 1) * 12 + root_pc  # 24+root -> 36..47 附近
                    if root_m > 47:
                        root_m -= 12
                    if root_m < 33:
                        root_m += 12
                    fifth_m = root_m + 7
                    bar_st = sec["start_step"] + b * spb
                    if drum_style in ("four", "rock", "trap") and density >= 0.7:
                        for k in range(spb):
                            m = fifth_m if k in (3, 7) else root_m
                            _add_mono(mix, synth_note_cached("bass", m, step_sec * 0.85, 0.72), step_to_samp(bar_st + k), vol * 0.46, 0.0)
                    else:
                        for k_off, dur_steps, m in ((0, 3, root_m), (4, 2, root_m), (6, 1.5, fifth_m if density > 0.5 else root_m)):
                            if k_off < spb:
                                _add_mono(mix, synth_note_cached("bass", m, step_sec * dur_steps, 0.7), step_to_samp(bar_st + k_off), vol * 0.48, 0.0)

            elif role == "drums" or inst == "drums":
                if drum_amt <= 0.01 or drum_style in ("none", None, ""):
                    continue
                for b in range(bars):
                    bar_st = sec["start_step"] + b * spb
                    # crash 在每段第一小节第一拍
                    if b == 0 and drum_amt >= 0.5 and s_idx in (0, 2, 3, 5, 6):
                        _add_mono(mix, drum_hit("crash"), step_to_samp(bar_st), vol * 0.26 * drum_amt, -0.1)
                    for k in range(spb):
                        samp = step_to_samp(bar_st + k)
                        is_bar_end_fill = (b == bars - 1 and k >= spb - 2 and drum_amt > 0.6)
                        if is_bar_end_fill:
                            _add_mono(mix, drum_hit("snare"), samp, vol * 0.42 * drum_amt * (k % 2 + 1) * 0.6, 0.05)
                            continue
                        if drum_style == "four":
                            if k % 2 == 0:
                                _add_mono(mix, drum_hit("kick"), samp, vol * 0.72, 0.0)
                            else:
                                _add_mono(mix, drum_hit("openhat"), samp, vol * 0.42, 0.12)
                            if k in (2, 6):
                                _add_mono(mix, drum_hit("clap"), samp, vol * 0.5, 0.04)
                        elif drum_style == "rock":
                            if k in (0, 3, 4):
                                _add_mono(mix, drum_hit("kick"), samp, vol * 0.78, 0.0)
                            if k in (2, 6):
                                _add_mono(mix, drum_hit("snare"), samp, vol * 0.72, 0.02)
                            _add_mono(mix, drum_hit("hat"), samp, vol * 0.45, -0.2)
                        elif drum_style == "trap":
                            if k in (0, 3, 7):
                                _add_mono(mix, drum_hit("kick"), samp, vol * 0.8, 0.0)
                            if k in (4,) or (spb == 6 and k == 3):
                                _add_mono(mix, drum_hit("snare"), samp, vol * 0.62, 0.0)
                            _add_mono(mix, drum_hit("hat"), samp, vol * 0.32, 0.18)
                            # 16 分碎拍附加踩镲
                            _add_mono(mix, drum_hit("hat"), samp + int(step_sec * 0.5 * sr), vol * 0.2 * drum_amt, 0.22)
                        elif drum_style == "half":
                            if k == 0 or k == spb - 1:
                                _add_mono(mix, drum_hit("kick"), samp, vol * 0.62, 0.0)
                            if k == spb // 2:
                                _add_mono(mix, drum_hit("snare"), samp, vol * 0.45, 0.0)
                            if k % 2 == 0:
                                _add_mono(mix, drum_hit("hat"), samp, vol * 0.3, 0.1)
                        else:  # pop / folk / rnb / lofi
                            kick_steps = (0, 3, 4) if drum_style == "pop" and density > 0.6 else (0, 4)
                            snare_steps = (2, 6) if spb == 8 else (3,)
                            if k in kick_steps and drum_amt > 0.25:
                                _add_mono(mix, drum_hit("kick"), samp, vol * 0.68, 0.0)
                            if k in snare_steps and drum_amt > 0.4:
                                _add_mono(mix, drum_hit("snare" if drum_style != "rnb" else "clap"), samp, vol * (0.5 if drum_style == "lofi" else 0.6), 0.02)
                            _add_mono(mix, drum_hit("hat"), samp, vol * (0.3 if k % 2 == 0 else 0.2), -0.15)

        # 2) 独奏主旋律乐器（独立于伴奏织体，演奏钢琴卷帘里的旋律；非独奏音色若只作伴奏不弹单音旋律）
        if melody_inst and (melody_inst not in s_tracks or melody_inst not in ("piano", "epiano", "guitar", "guzheng", "strings", "pad", "bass")):
            tm_m = track_mix.get(melody_inst, {"vol": 0.78, "pan": 0.0, "mute": False})
            if not tm_m.get("mute"):
                for n in melody:
                    if n.get("sec") != sec["id"]:
                        continue
                    rel_step = int(n.get("step", 0))
                    dur_steps = max(0.5, float(n.get("dur", 1)))
                    if rel_step < 0 or rel_step >= sec["total_steps"]:
                        continue
                    vel = float(n.get("vel", 0.8)) * float(np.clip(density * 0.5 + 0.6, 0.5, 1.15))
                    note_d = min(dur_steps, sec["total_steps"] - rel_step) * step_sec * 0.92
                    m_samp = step_to_samp(sec["start_step"] + rel_step)
                    _add_mono(mix, synth_note_cached(melody_inst, int(n.get("midi", 64)), note_d, vel), m_samp, float(tm_m.get("vol", 0.78)) * 0.85, float(tm_m.get("pan", 0.0)))
        if progress_cb:
            try:
                progress_cb(10 + int((s_idx + 1) / max(1, len(positions)) * 65))
            except Exception:
                pass

    # 3) 母带：混响、淡入淡出、软限幅与峰值归一化
    mix = apply_reverb(mix, 0.18, 0.42)
    total_s = total_samples / sr
    fade_in_n = min(len(mix), int(0.35 * sr))
    fade_out_n = min(len(mix), int(1.8 * sr))
    mix[:fade_in_n] *= np.linspace(0, 1, fade_in_n)[:, None]
    mix[-fade_out_n:] *= np.linspace(1, 0, fade_out_n)[:, None]
    mix = np.tanh(mix * 1.05)
    peak = float(np.max(np.abs(mix))) or 1.0
    mix = (mix / peak) * 0.89
    # 裁掉结尾多余静音（保留 0.6s 尾音）
    trim_n = min(total_samples, int(total_steps * step_sec * sr) + int(0.8 * sr))
    return mix[:trim_n].astype(np.float32)


INSTRUMENTS_IDS = [i["id"] for i in INSTRUMENTS]


# ---------------- 专业 DSP 后期剪辑与混音 ----------------

def load_stereo(path: str, target_sr: int = SR) -> tuple[np.ndarray, int]:
    """读取任意音频为立体声 float32 (N, 2)。优先 soundfile，失败用 ffmpeg 解码。"""
    try:
        data, sr = sf.read(path, dtype="float32", always_2d=True)
    except Exception:
        tmp_wav = os.path.join("/tmp", f"ms_decode_{uuid.uuid4().hex[:8]}.wav")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", path, "-ar", str(target_sr), "-ac", "2", tmp_wav],
                       check=True, timeout=120)
        try:
            data, sr = sf.read(tmp_wav, dtype="float32", always_2d=True)
        finally:
            try:
                os.remove(tmp_wav)
            except OSError:
                pass
    if data.shape[1] == 1:
        data = np.repeat(data, 2, axis=1)
    elif data.shape[1] > 2:
        data = data[:, :2]
    if sr != target_sr:
        import librosa
        left = librosa.resample(data[:, 0], orig_sr=sr, target_sr=target_sr)
        right = librosa.resample(data[:, 1], orig_sr=sr, target_sr=target_sr)
        n = min(len(left), len(right))
        data = np.stack([left[:n], right[:n]], axis=1)
        sr = target_sr
    return np.asarray(data, dtype=np.float32), sr


def _rbj_biquad(kind: str, f0: float, gain_db: float, q: float = 0.707, sr: int = SR):
    A = 10.0 ** (float(gain_db) / 40.0)
    w0 = 2.0 * math.pi * float(f0) / sr
    cw = math.cos(w0)
    sw = math.sin(w0)
    alpha = sw / (2.0 * max(0.05, q))
    if kind == "lowshelf":
        b0 = A * ((A + 1) - (A - 1) * cw + 2 * math.sqrt(A) * alpha)
        b1 = 2 * A * ((A - 1) - (A + 1) * cw)
        b2 = A * ((A + 1) - (A - 1) * cw - 2 * math.sqrt(A) * alpha)
        a0 = (A + 1) + (A - 1) * cw + 2 * math.sqrt(A) * alpha
        a1 = -2 * ((A - 1) + (A + 1) * cw)
        a2 = (A + 1) + (A - 1) * cw - 2 * math.sqrt(A) * alpha
    elif kind == "highshelf":
        b0 = A * ((A + 1) + (A - 1) * cw + 2 * math.sqrt(A) * alpha)
        b1 = -2 * A * ((A - 1) + (A + 1) * cw)
        b2 = A * ((A + 1) + (A - 1) * cw - 2 * math.sqrt(A) * alpha)
        a0 = (A + 1) - (A - 1) * cw + 2 * math.sqrt(A) * alpha
        a1 = 2 * ((A - 1) - (A + 1) * cw)
        a2 = (A + 1) - (A - 1) * cw - 2 * math.sqrt(A) * alpha
    else:  # peaking
        b0 = 1 + alpha * A
        b1 = -2 * cw
        b2 = 1 - alpha * A
        a0 = 1 + alpha / A
        a1 = -2 * cw
        a2 = 1 - alpha / A
    return np.array([b0 / a0, b1 / a0, b2 / a0]), np.array([1.0, a1 / a0, a2 / a0])


def apply_eq(stereo: np.ndarray, low_db: float = 0.0, mid_db: float = 0.0, high_db: float = 0.0, sr: int = SR) -> np.ndarray:
    out = stereo.astype(np.float64).copy()
    filters = [
        ("lowshelf", 220.0, low_db, 0.707),
        ("peaking", 1600.0, mid_db, 0.9),
        ("highshelf", 5200.0, high_db, 0.707),
    ]
    for kind, f0, gdb, q in filters:
        if abs(float(gdb or 0)) < 0.05:
            continue
        b, a = _rbj_biquad(kind, f0, float(gdb), q, sr)
        out[:, 0] = signal.lfilter(b, a, out[:, 0])
        out[:, 1] = signal.lfilter(b, a, out[:, 1])
    return out.astype(np.float32)


def apply_fades(stereo: np.ndarray, fade_in: float = 0.0, fade_out: float = 0.0, sr: int = SR) -> np.ndarray:
    out = stereo.copy()
    n = len(out)
    ni = min(n, max(0, int(float(fade_in or 0) * sr)))
    no = min(n, max(0, int(float(fade_out or 0) * sr)))
    if ni > 0:
        # 余弦淡入更自然
        out[:ni] *= (0.5 - 0.5 * np.cos(np.linspace(0, math.pi, ni)))[:, None]
    if no > 0:
        out[-no:] *= (0.5 + 0.5 * np.cos(np.linspace(0, math.pi, no)))[:, None]
    return out


def normalize_peak(stereo: np.ndarray, target_db: float = -1.0) -> np.ndarray:
    peak = float(np.max(np.abs(stereo))) if len(stereo) else 0.0
    if peak <= 1e-9:
        return stereo
    target = 10.0 ** (float(target_db) / 20.0)
    return (stereo * (target / peak)).astype(np.float32)


def apply_edits_to_stereo(y: np.ndarray, sr: int, edits: dict, progress_cb=None) -> np.ndarray:
    """按顺序应用编辑参数。edits 支持：
    trim:{start,end}, gain_db, eq:{low,mid,high}, tempo:{factor, keep_pitch}, pitch:{semitones},
    fade:{in_sec,out_sec}, reverb:{amount,room}, normalize:bool, reverse:bool, karaoke:bool
    """
    out = np.asarray(y, dtype=np.float32)
    if out.ndim == 1:
        out = np.stack([out, out], axis=1)

    trim = edits.get("trim") or {}
    if trim:
        st = max(0.0, float(trim.get("start") or 0.0))
        dur_total = len(out) / sr
        en = min(dur_total, float(trim.get("end") if trim.get("end") is not None else dur_total))
        if en - st < 0.05:
            raise ValueError(f"裁剪区间过短（{st:.2f}s ~ {en:.2f}s），请保证至少 0.05 秒有效声音")
        out = out[int(st * sr):int(en * sr)].copy()
    if progress_cb:
        progress_cb(15)

    rev = edits.get("reverse")
    if rev is True or (isinstance(rev, dict) and rev.get("enabled")):
        out = out[::-1].copy()

    if edits.get("karaoke"):
        # OOPS 中置声道消除（L-R 侧声道），输出立体声卡拉 OK 伴奏近似
        mid_removed = (out[:, 0] - out[:, 1]) * 0.5
        out = np.stack([mid_removed, -mid_removed], axis=1).astype(np.float32)

    tempo = edits.get("tempo") or {}
    factor = 1.0
    if isinstance(tempo, dict):
        factor = float(tempo.get("factor") or 1.0)
        keep_pitch = tempo.get("keep_pitch", True)
    elif isinstance(tempo, (int, float)):
        factor = float(tempo)
        keep_pitch = True
    factor = max(0.5, min(2.0, factor))
    if abs(factor - 1.0) > 0.005:
        import librosa
        if keep_pitch:
            st = librosa.effects.time_stretch(out.T.copy(), rate=factor).T
        else:
            n_target = max(16, int(len(out) / factor))
            st = signal.resample(out, n_target, axis=0)
        out = np.asarray(st, dtype=np.float32)
    if progress_cb:
        progress_cb(38)

    pitch = edits.get("pitch") or {}
    semis = float(pitch.get("semitones") or 0) if isinstance(pitch, dict) else float(pitch or 0)
    if abs(semis) >= 0.05:
        import librosa
        # 逐声道移调保证立体声相位稳定
        l_ch = librosa.effects.pitch_shift(out[:, 0].copy(), sr=sr, n_steps=semis)
        r_ch = librosa.effects.pitch_shift(out[:, 1].copy(), sr=sr, n_steps=semis)
        n_min = min(len(l_ch), len(r_ch))
        out = np.stack([l_ch[:n_min], r_ch[:n_min]], axis=1).astype(np.float32)
    if progress_cb:
        progress_cb(60)

    gain_db = float(edits.get("gain_db") or 0.0)
    if abs(gain_db) > 0.01:
        out = out * float(10.0 ** (gain_db / 20.0))

    eq = edits.get("eq") or {}
    if isinstance(eq, dict):
        out = apply_eq(out, float(eq.get("low") or 0), float(eq.get("mid") or 0), float(eq.get("high") or 0), sr)

    rv = edits.get("reverb") or {}
    if isinstance(rv, dict) and float(rv.get("amount") or 0) > 0.005:
        out = apply_reverb(out, float(rv.get("amount") or 0.2), float(rv.get("room") or 0.5))

    fade = edits.get("fade") or {}
    if isinstance(fade, dict):
        out = apply_fades(out, float(fade.get("in_sec") or 0), float(fade.get("out_sec") or 0), sr)

    if edits.get("normalize"):
        out = normalize_peak(out, -1.0)

    # 防爆音安全软限幅
    peak = float(np.max(np.abs(out))) if len(out) else 0.0
    if peak > 1.0:
        out = np.tanh(out * (0.9 / peak)).astype(np.float32)
    return out.astype(np.float32)


def render_mixdown_stereo(tracks_data: list[dict], mode: str = "overlay", crossfade: float = 1.5,
                         master: dict | None = None, sr: int = SR) -> np.ndarray:
    """tracks_data: [{'y': stereo, 'offset': sec, 'gain_db': float, 'pan': float, 'mute': bool}]"""
    master = master or {}
    if not tracks_data:
        raise ValueError("请至少选择一条要混音的音频")
    if mode == "concat":
        total_len = sum(len(t["y"]) for t in tracks_data)
        cf_n = int(max(0.0, min(8.0, float(crossfade or 0))) * sr)
        out = np.zeros((total_len + cf_n * len(tracks_data) + sr, 2), dtype=np.float32)
        pos = 0
        for i, item in enumerate(tracks_data):
            if item.get("mute"):
                continue
            y = item["y"] * float(10.0 ** (float(item.get("gain_db") or 0) / 20.0))
            n = len(y)
            if pos + n > len(out):
                out = np.pad(out, ((0, pos + n - len(out)), (0, 0)))
            if i > 0 and cf_n > 0 and pos >= cf_n:
                # 在重叠区做交叉淡化
                overlap = min(cf_n, pos, n)
                o_start = pos - overlap
                fade_out = np.linspace(1, 0, overlap)[:, None]
                fade_in = np.linspace(0, 1, overlap)[:, None]
                out[o_start:o_start + overlap] *= fade_out
                out[o_start:o_start + overlap] += y[:overlap] * fade_in
                out[o_start + overlap:o_start + n] = y[overlap:]
                pos = o_start + n
            else:
                out[pos:pos + n] += y
                pos += n
        out = out[:pos + int(0.1 * sr)]
    else:
        offsets = [max(0, int(float(t.get("offset") or 0) * sr)) for t in tracks_data]
        total = max(off + len(t["y"]) for off, t in zip(offsets, tracks_data)) + int(0.5 * sr)
        out = np.zeros((total, 2), dtype=np.float32)
        for off, t in zip(offsets, tracks_data):
            if t.get("mute"):
                continue
            y = t["y"] * float(10.0 ** (float(t.get("gain_db") or 0) / 20.0))
            _add_mono(out, y.mean(axis=1) if abs(float(t.get("pan") or 0)) > 0.01 else y, off, 1.0, float(t.get("pan") or 0)) if abs(float(t.get("pan") or 0)) > 0.01 else None
            if abs(float(t.get("pan") or 0)) <= 0.01:
                n = len(y)
                out[off:off + n] += y
    if master.get("trim"):
        mtr = master["trim"]
        st = max(0.0, float(mtr.get("start") or 0))
        en = min(len(out) / sr, float(mtr.get("end") if mtr.get("end") is not None else len(out) / sr))
        if en - st >= 0.05:
            out = out[int(st * sr):int(en * sr)]
    out = apply_eq(out, float(master.get("eq_low") or 0), float(master.get("eq_mid") or 0), float(master.get("eq_high") or 0), sr)
    if float(master.get("reverb") or 0) > 0.005:
        out = apply_reverb(out, float(master.get("reverb") or 0), 0.5)
    out = apply_fades(out, float(master.get("fade_in") or 0), float(master.get("fade_out") or 0), sr)
    if master.get("normalize", True):
        out = normalize_peak(out, -1.0)
    peak = float(np.max(np.abs(out))) if len(out) else 0
    if peak > 1.0:
        out = np.tanh(out).astype(np.float32)
    return out.astype(np.float32)


def save_stereo_asset(stereo: np.ndarray, sr: int, fmt: str = "mp3", display_name: str = "未命名曲目",
                      source: str = "edit", prompt: str = "", extra_meta: dict | None = None,
                      prefix: str = "ms") -> dict:
    os.makedirs(os.path.join(config.ASSET_DIR, "library", "AUD"), exist_ok=True)
    fmt = str(fmt or "mp3").lower()
    if fmt not in ("mp3", "wav", "flac"):
        fmt = "mp3"
    token = f"{prefix}_{time.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
    rel_dir = os.path.join("library", "AUD")
    wav_rel = os.path.join(rel_dir, token + ".wav")
    wav_full = os.path.join(config.ASSET_DIR, wav_rel)
    sf.write(wav_full, stereo, sr, subtype="PCM_16")
    if fmt == "wav":
        final_rel, final_full = wav_rel, wav_full
    else:
        final_rel = os.path.join(rel_dir, token + "." + fmt)
        final_full = os.path.join(config.ASSET_DIR, final_rel)
        codec_args = ["-codec:a", "libmp3lame", "-b:a", "320k"] if fmt == "mp3" else ["-codec:a", "flac"]
        r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", wav_full] + codec_args + [final_full],
                           capture_output=True, text=True, timeout=180)
        try:
            os.remove(wav_full)
        except OSError:
            pass
        if r.returncode != 0 or not os.path.isfile(final_full):
            # 回退 WAV 保底
            wav_full_fallback = os.path.join(config.ASSET_DIR, wav_rel)
            sf.write(wav_full_fallback, stereo, sr, subtype="PCM_16")
            final_rel, final_full = wav_rel, wav_full_fallback
            fmt = "wav"
    duration = round(len(stereo) / float(sr), 2)
    clean_name = (display_name or "未命名曲目").strip()[:80] or "未命名曲目"
    if not clean_name.lower().endswith("." + fmt):
        clean_name = f"{clean_name}.{fmt}"
    meta = {"source": source, "duration": duration}
    if extra_meta:
        meta.update(extra_meta)
    aid = common.add_asset(None, "AUD", clean_name, final_rel, prompt, meta)
    return {"id": aid, "name": clean_name, "path": final_rel, "url": "/media/" + final_rel, "duration": duration, "kind": "AUD", "source": source}


# ---------------- 标准 MIDI 文件导出（纯 Python SMF Format 1） ----------------

def _vlq(value: int) -> bytes:
    value = max(0, int(value))
    out = [value & 0x7F]
    value >>= 7
    while value:
        out.append((value & 0x7F) | 0x80)
        value >>= 7
    return bytes(reversed(out))


def _meta_event(delta: int, type_byte: int, payload: bytes) -> bytes:
    return _vlq(delta) + bytes([0xFF, type_byte]) + _vlq(len(payload)) + payload


def build_midi_bytes(arr: dict) -> bytes:
    bpm = max(40.0, min(240.0, float(arr.get("bpm") or 92)))
    tpq = 480
    ticks_per_step = tpq // 2  # 八分步 = 240 ticks
    spb = steps_per_bar(arr.get("time_sig", 4))
    positions = section_positions(arr)
    sec_starts = {s["id"]: s["start_step"] for s in positions}

    # Track 0: tempo + time signature + track name
    trk0 = bytearray()
    name_b = "Miseva Music Studio".encode("ascii")
    trk0 += _meta_event(0, 0x03, name_b)
    mpq = int(round(60_000_000 / bpm))
    trk0 += _meta_event(0, 0x51, struct.pack(">I", mpq)[1:])
    num = int(arr.get("time_sig") or 4)
    den_pow = {4: 2, 8: 3, 2: 1}.get(num, 2)
    # 6/8 拍 分母为 8；4/4 与 3/4 分母为 4
    denom = 8 if num in (6, 12) else 4
    trk0 += _meta_event(0, 0x58, bytes([num if denom != 8 else num, 3, 24, 8]))
    trk0 += _meta_event(0, 0x2F, b"")

    # Track 1: 独奏旋律（channel 0）
    ev1 = []
    for n in (arr.get("melody") or []):
        s_abs = sec_starts.get(n.get("sec"), 0) + int(n.get("step", 0))
        st_tick = int(round(s_abs * ticks_per_step))
        en_tick = max(st_tick + 20, int(round((s_abs + max(0.5, float(n.get("dur", 1)))) * ticks_per_step)) - 12)
        pitch = max(0, min(127, int(n.get("midi", 64))))
        vel = max(1, min(127, int(float(n.get("vel", 0.8)) * 127)))
        ev1.append((st_tick, 1, bytes([0x90, pitch, vel])))
        ev1.append((en_tick, 0, bytes([0x80, pitch, 0])))
    ev1.sort(key=lambda x: (x[0], x[1]))
    trk1 = bytearray()
    tname = f"Melody - {arr.get('melody_inst', 'lead')}".encode("ascii", "ignore")[:40]
    trk1 += _meta_event(0, 0x03, tname or b"Melody")
    last_t = 0
    for t, _p, ev in ev1:
        trk1 += _vlq(t - last_t) + ev
        last_t = t
    trk1 += _meta_event(0, 0x2F, b"")

    # Track 2: 和声参考轨（channel 1）
    ev2 = []
    for s in positions:
        chords = s.get("chords") or arr.get("chords") or ["Am"]
        bars = int(s.get("bars") or 4)
        for b in range(bars):
            cname = chords[b % max(1, len(chords))]
            st_tick = int(round((s["start_step"] + b * spb) * ticks_per_step))
            en_tick = st_tick + spb * ticks_per_step - 20
            for p in chord_pitches(cname, 3):
                ev2.append((st_tick, 1, bytes([0x91, max(0, min(127, p)), 78])))
                ev2.append((en_tick, 0, bytes([0x81, max(0, min(127, p)), 0])))
    ev2.sort(key=lambda x: (x[0], x[1]))
    trk2 = bytearray()
    trk2 += _meta_event(0, 0x03, b"Chord Reference")
    last_t = 0
    for t, _p, ev in ev2:
        trk2 += _vlq(t - last_t) + ev
        last_t = t
    trk2 += _meta_event(0, 0x2F, b"")

    def chunk(cid: bytes, body: bytes) -> bytes:
        return cid + struct.pack(">I", len(body)) + body

    header = struct.pack(">HHH", 1, 3, tpq)
    return chunk(b"MThd", header) + chunk(b"MTrk", bytes(trk0)) + chunk(b"MTrk", bytes(trk1)) + chunk(b"MTrk", bytes(trk2))


# ---------------- AI 作词与润色（自动匹配在线 LLM） ----------------

async def candidate_llms(provider_id: str | None = None) -> list[dict]:
    """返回可用于歌词创作的候选 LLM（provider dict, model, label）。"""
    from . import llm
    out = []
    seen = set()
    rows = []
    try:
        rows = db.query("SELECT id,name,kind,base_url,api_key,models,enabled,test_ok FROM providers WHERE enabled=1 AND kind='llm'") or []
    except Exception:
        rows = []

    def models_of(r):
        m = r.get("models")
        if isinstance(m, list):
            return m
        try:
            arr = json.loads(m or "[]")
            return arr if isinstance(arr, list) else [str(m)] if m else []
        except Exception:
            return [str(m)] if m else []

    # 若全局默认写作接口已配置且可用，排第一
    if not provider_id:
        try:
            p0, m0 = llm.resolve_llm()
            if p0 and m0:
                key = (p0.get("id") or p0.get("base_url"), m0)
                seen.add(key)
                out.append({"provider": p0, "model": m0, "label": f"{p0.get('name') or '默认写作'} · {m0}"})
        except Exception:
            pass

    # 优先本机热驻留文本模型（qwen3-4b 响应快、避免触发受管换模冷启动），其次写作模型与 Qwen4 兜底
    def rank(r):
        nm = (str(r.get("name") or "") + " " + str(r.get("models") or "")).lower()
        is_local = 1 if ("127.0.0.1" in str(r.get("base_url") or "") or "localhost" in str(r.get("base_url") or "")) else 0
        is_q3_text = 1 if ("qwen3-4b" in nm or ("qwen3" in nm and "vl" not in nm)) else 0
        is_write = 1 if ("写作" in nm or "write" in nm) else 0
        is_ok = 1 if str(r.get("test_ok") or "") == "ok" else 0
        return (-is_local, -is_q3_text, -is_write, -is_ok, -int(r.get("enabled") or 0))

    for r in sorted(rows, key=rank):
        if provider_id and str(r.get("id")) != str(provider_id):
            continue
        ms = models_of(r)
        if not ms or not r.get("base_url"):
            continue
        m = str(ms[0])
        key = (r.get("base_url"), m)
        if key in seen:
            continue
        seen.add(key)
        p = dict(r)
        p["models"] = ms
        out.append({"provider": p, "model": m, "label": f"{r.get('name') or 'LLM'} · {m}"})
    if provider_id and not out:
        # 允许未开启但指定的 provider 尝试（保持校验友好）
        for r in db.query("SELECT id,name,kind,base_url,api_key,models FROM providers WHERE id=?", (provider_id,)) or []:
            ms = models_of(r)
            if ms and r.get("base_url"):
                p = dict(r)
                p["models"] = ms
                out.append({"provider": p, "model": str(ms[0]), "label": f"{r.get('name')} · {ms[0]}"})
    return out


_LYRIC_SYS = (
    "你是一位资深流行音乐作词人、曲风企划与华语韵脚专家。"
    "只输出用户要求的内容本身（例如歌词正文，含标准英文方括号段落标签如 [Verse 1]、[Chorus]），"
    "严禁输出任何开场白、解释说明、分析过程或 Markdown 代码块围栏。"
)


def _strip_fences(text: str) -> str:
    t = str(text or "").strip()
    if t.startswith("```"):
        lines = t.splitlines()
        lines = [ln for ln in lines if not ln.strip().startswith("```")]
        t = "\n".join(lines).strip()
    return t


async def lyrics_ai(action: str, text: str = "", theme: str = "", genre: str = "pop",
                    language: str = "中文", provider_id: str | None = None,
                    rhyme_scheme: str = "", extra: str = "") -> dict:
    from . import llm
    cands = await candidate_llms(provider_id)
    if not cands:
        raise RuntimeError("未找到已启用的文本模型，请在「接口配置」启用本机或云端写作模型后再试")

    g = _GENRE_MAP.get(genre) or GENRES[0]
    lang = language or "中文"
    action = action or "write"
    base_theme = (theme or text or "青春、遗憾与重逢").strip()
    prompt_map = {
        "write": (
            f"请创作一首完整的{lang}歌词，曲风为「{g['name']}」（{g['en']}）。\n"
            f"主题与故事画面：{base_theme}\n"
            + (f"指定押韵韵脚：{rhyme_scheme}\n" if rhyme_scheme else "")
            + "要求：使用标准英文方括号段落标签分段（[Verse 1]、[Pre-Chorus]、[Chorus]、[Verse 2]、[Bridge]、[Final Chorus]、[Outro]）；"
            "主歌负责叙事与画面铺垫，每段 4~6 行；副歌必须有朗朗上口、能被人记住的核心金句，每段 4~8 行；"
            "韵脚统一自然、发音顺口，避免生硬辞藻堆砌和空洞口号；标注了 [Outro] 或 [Bridge] 可简短。"
        ),
        "polish": (
            f"请润色下面这首歌词，保留原有段落标签、核心故事含义与情感基调，但让画面感、修辞与演唱顺口度更出色，"
            f"修掉拗口或平淡的句子。曲风：{g['name']}。\n\n原文：\n{text}"
        ),
        "rhyme": (
            f"请优化下面歌词的押韵与节奏律动，保持段落标签、整体含义和原有意象不变，"
            f"让相邻句尾韵更统一自然（{'指定韵脚：' + rhyme_scheme if rhyme_scheme else '选择最贴合原词气质的韵辙'}）。\n\n原文：\n{text}"
        ),
        "expand": (
            f"请在下面这首歌词基础上进行扩写补全（例如补足缺失的主歌 2、桥段 [Bridge] 或第二遍副歌变化），"
            f"新扩写部分要与原有风格、叙事视角和韵脚完全一致，并输出包含原词在内的完整版本。主题参考：{base_theme}。\n\n原文：\n{text}"
        ),
        "guofeng": (
            f"请把下面这首词改写为国风古韵版本（可融入月色、山水、长街、孤舟、书信、灯火、剑意等古典意象，"
            f"含蓄典雅但不堆砌生僻字，副歌依旧要有记忆点），保留标准英文方括号段落标签。\n\n原文：\n{text}"
        ),
        "rap": (
            f"请把下面内容改写为说唱 Rap 段落版本（Flow 变化丰富、长短句交错、多押韵脚，可标注 [Rap Verse] / [Hook] 段落标签），"
            f"主题：{base_theme}。\n\n原文参考：\n{text or base_theme}"
        ),
        "translate_en": (
            "请将以下歌词改写为地道、富有诗意且音节适合旋律演唱的英文歌词（English Lyrics），"
            "完整保留原有的 [Verse]、[Chorus] 等英文段落标签，不要逐字直译，重在可唱性与情感传达。\n\n原文：\n"
            + (text or base_theme)
        ),
        "tags": (
            f"根据下面的歌曲{('歌词' if text else '主题描述')}与曲风「{g['name']}」，生成一段用于 AI 音乐生成模型（ACE-Step / Suno）的"
            f"英文曲风提示词 tags（用英文逗号分隔的短语，20~45 个单词左右，包含流派、人声特征如 male/female vocal、核心乐器、情绪、节奏速度；"
            f"{'纯音乐无人声则写 instrumental' if extra == 'instrumental' else '带人声演唱请标明 vocal 特征'}）。"
            f"只输出英文 tags 本身，不要解释。\n\n内容：\n{text or base_theme}"
        ),
        "title": (
            f"请为下面这首歌词起 5 个精炼好听的中文歌名（每个 2~6 个字），一行一个，只输出歌名，不要序号和书名号。\n\n{text or base_theme}"
        ),
    }
    uprompt = prompt_map.get(action) or prompt_map["write"]
    temp = 0.86 if action in ("write", "guofeng", "rap") else (0.45 if action in ("tags", "title", "translate_en") else 0.65)
    msgs = [{"role": "system", "content": _LYRIC_SYS}, {"role": "user", "content": uprompt}]

    last_err = None
    for cand in cands[:2]:
        try:
            content = await asyncio.wait_for(
                llm.chat_once(cand["provider"], cand["model"], msgs, temperature=temp, max_tokens=2800),
                timeout=85.0,
            )
            content = _strip_fences(content)
            if content:
                return {"ok": True, "result": content, "provider_label": cand["label"], "action": action}
            last_err = RuntimeError("模型返回内容为空")
        except Exception as e:
            last_err = e
            continue
    raise RuntimeError(f"本地写作模型调用未成功：{str(last_err)[:160]}")


# ---------------- ACE-Step 1.5 引擎适配与权重下载 ----------------

COMFY_MODELS_DIR = os.environ.get("COMFY_MODELS_DIR") or "/opt/ComfyUI/models"
ACE_WORKFLOW_ID = "cinecore-a02-acestep15"
ACE_MIRROR_BASE = "https://hf-mirror.com/Comfy-Org/ACE-Step-1.5/resolve/main/"

# (仓库内路径, 相对 ComfyUI models 的目标路径, 精确字节数)
ACE_FILES = [
    ("split_files/diffusion_models/acestep_v1.5_turbo.safetensors", "diffusion_models/acestep/acestep_v1.5_turbo.safetensors", 4788000000),
    ("split_files/text_encoders/qwen_0.6b_ace15.safetensors", "text_encoders/qwen_0.6b_ace15.safetensors", 1192000000),
    ("split_files/text_encoders/qwen_1.7b_ace15.safetensors", "text_encoders/qwen_1.7b_ace15.safetensors", 3709000000),
    ("split_files/vae/ace_1.5_vae.safetensors", "vae/ace_1.5_vae.safetensors", 337000000),
]
# 用已核实的十进制精确总字节（4.788+1.192+3.709+0.337 = 10.026 GB）
ACE_TOTAL_BYTES = sum(x[2] for x in ACE_FILES)


def _disk_avail_gb(path: str) -> float:
    p = path
    while p and not os.path.exists(p):
        np_p = os.path.dirname(p)
        if np_p == p:
            break
        p = np_p
    p = p or "/"
    try:
        u = shutil.disk_usage(p)
        return round(u.free / (1024 ** 3), 2)
    except Exception:
        return 0.0


def check_download_space(target_root: str | None = None) -> dict:
    """计算下载落盘目录（支持外置数据盘 + 自动软链接）的可用空间。"""
    base_models = COMFY_MODELS_DIR
    clean_root = str(target_root or "").strip()
    use_symlink = bool(clean_root) and os.path.realpath(clean_root) != os.path.realpath(base_models)
    write_root = clean_root if use_symlink else base_models
    avail_bytes = 0
    try:
        p = write_root
        while p and not os.path.exists(p):
            np_p = os.path.dirname(p)
            if np_p == p:
                break
            p = np_p
        u = shutil.disk_usage(p or "/")
        avail_bytes = u.free
    except Exception:
        avail_bytes = 0
    required_bytes = int(ACE_TOTAL_BYTES * 1.12)  # 留 12% 余量防写满
    return {
        "ok_space": avail_bytes >= required_bytes,
        "use_symlink": use_symlink,
        "write_root": write_root,
        "avail_gb": round(avail_bytes / (1024 ** 3), 2),
        "required_gb": round(required_bytes / (1024 ** 3), 2),
        "total_size_gb": round(ACE_TOTAL_BYTES / (1024 ** 3), 2),
    }


async def ace_engine_status() -> dict:
    missing_models = []
    missing_nodes = []
    runnable = False
    try:
        from . import workflows
        cat = await workflows.catalog()
        items = cat if isinstance(cat, list) else ((cat or {}).get("workflows") or [])
        found = next((w for w in items if str(w.get("id")) == ACE_WORKFLOW_ID), None)
        if found:
            runnable = bool(found.get("runnable"))
            missing_models = list(found.get("missingModels") or [])
            missing_nodes = list(found.get("missingNodes") or [])
        else:
            missing_models = [x[1] for x in ACE_FILES]
    except Exception:
        missing_models = [x[1] for x in ACE_FILES]

    files_info = []
    for repo_p, dest_rel, size_b in ACE_FILES:
        full_p = os.path.join(COMFY_MODELS_DIR, dest_rel)
        exists = os.path.isfile(full_p) and not os.path.islink(full_p) or (os.path.islink(full_p) and os.path.exists(full_p))
        size_gb = round(size_b / (1024 ** 3), 2)
        files_info.append({"repo_path": repo_p, "target_rel": dest_rel, "exists": bool(exists), "size_gb": size_gb})

    space = check_download_space(None)
    return {
        "id": "acestep15",
        "name": "ACE-Step 1.5 大模型引擎",
        "runnable": runnable and len(missing_nodes) == 0 and (not missing_models),
        "supports_vocal": True,
        "supports_instrumental": True,
        "duration_min": 10,
        "duration_max": 240,
        "missing_models": missing_models,
        "missing_nodes": missing_nodes,
        "files": files_info,
        "total_size_gb": space["total_size_gb"],
        "disk_avail_gb": _disk_avail_gb(COMFY_MODELS_DIR),
        "models_dir": COMFY_MODELS_DIR,
        "mirror_repo": ACE_MIRROR_BASE,
        "download": space,
    }


def build_ace_params(lyrics: str, tags: str, seconds: int, bpm: int = 92,
                     key_scale: str = "A minor", language: str = "zh",
                     instrumental: bool = False, seed: int | None = None) -> dict:
    sec = int(max(10, min(240, seconds or 60)))
    lyric_val = "[Instrumental]" if instrumental or not str(lyrics or "").strip() else str(lyrics).strip()[:3500]
    lang_map = {"中文": "zh", "英文": "en", "英语": "en", "日文": "ja", "日语": "ja", "粤语": "zh", "韩语": "ko", "西班牙语": "es", "法语": "fr"}
    lg = lang_map.get(str(language or ""), str(language or "zh")[:5])
    tags_val = (tags or "pop, emotional, expressive melody, studio quality").strip()[:1200]
    return {
        "prompt": tags_val,
        "seconds": sec,
        "seed": int(seed if seed not in (None, "") else random.randint(1, 2**31 - 1)),
        "graphSets": [
            {"target": "94:lyrics", "value": lyric_val},
            {"target": "94:language", "value": lg},
            {"target": "94:bpm", "value": str(int(bpm or 92))},
            {"target": "94:keyscale", "value": str(key_scale or "A minor")},
        ],
    }


async def run_ace_song_job(tid: str, display_name: str, params: dict):
    """在后台跑 ACE 工作流，完成后把产物统一规范为 AUD 资产并写入音乐资产信息。"""
    from . import workflows
    try:
        common.update_task(tid, status="running", progress=5)
        await workflows.run_workflow(tid, ACE_WORKFLOW_ID, None, params)
        row = db.one("SELECT status,result,error FROM tasks WHERE id=?", (tid,)) or {}
        if str(row.get("status")) != "done":
            raise RuntimeError(row.get("error") or "AI 音乐工作流未完成")
        res = json.loads(row.get("result") or "{}")
        assets = res.get("assets") or []
        audio_item = None
        for a in assets:
            ak = str(a.get("kind") or "").lower()
            if ak in ("audio", "aud"):
                aid = a.get("id")
                ar = db.one("SELECT name,path FROM assets WHERE id=?", (aid,)) or {}
                # 统一 kind 为 AUD，使其同时出现在 MV 曲库与音乐工作室曲目库
                db.execute("UPDATE assets SET kind='AUD' WHERE id=?", (aid,))
                clean_name = (display_name or "AI 生成歌曲").strip()[:60]
                ext = os.path.splitext(str(ar.get("path") or ""))[1] or ".mp3"
                if not clean_name.lower().endswith(ext.lower()):
                    clean_name = clean_name + ext
                meta = {"source": "ai", "engine": "ACE-Step 1.5", "duration": int(params.get("seconds") or 0)}
                db.execute("UPDATE assets SET name=?, meta=? WHERE id=?", (clean_name, json.dumps(meta, ensure_ascii=False), aid))
                p = str(ar.get("path") or "").replace("\\", "/")
                audio_item = {"id": aid, "name": clean_name, "path": p, "url": "/media/" + p.lstrip("/"), "duration": meta["duration"], "kind": "AUD", "source": "ai"}
                break
        if not audio_item:
            raise RuntimeError("工作流已结束，但未找到音频输出文件（请检查 ComfyUI 日志或模型兼容性）")
        res["audio"] = audio_item
        common.update_task(tid, status="done", progress=100, result=json.dumps(res, ensure_ascii=False))
    except Exception as e:
        common.update_task(tid, status="failed", progress=100, error=str(e)[:420])



LOCAL_AUDIO_ENGINES = [
    {"key": "sa3_music", "wid": "cinecore-a04-sa3-music", "name": "SA3 高保真短配乐", "short": "短配乐 10~120s",
     "desc": "Stable Audio 3 纯音乐与氛围配乐，无需人声，风格由提示词驱动，适合剧情背景乐、宣传片配乐",
     "min_seconds": 5, "max_seconds": 180, "default_seconds": 30, "source": "ai"},
    {"key": "sa3_medium", "wid": "cinecore-a05-sa3-medium", "name": "SA3 Medium 长音频大模型", "short": "长曲 20~300s",
     "desc": "Stable Audio 3 Medium 中型模型，更长更完整的音乐结构与复杂音景，适合片头曲与完整纯音乐作品",
     "min_seconds": 10, "max_seconds": 300, "default_seconds": 60, "source": "ai"},
    {"key": "sa3_sfx", "wid": "cinecore-a03-sa3-sfx", "name": "SA3 音效与环境音引擎", "short": "音效 2~120s",
     "desc": "专为音效与氛围声设计：雨声、脚步、打斗、机械、人群、自然白噪音，短剧后期直接垫底",
     "min_seconds": 2, "max_seconds": 120, "default_seconds": 8, "source": "sfx"},
]


async def local_audio_engines_status() -> dict:
    from . import workflows
    out = []
    try:
        cat = await workflows.catalog() or []
    except Exception:
        cat = []
    cmap = {str(w.get("id")): w for w in cat if isinstance(w, dict)}
    for cfg in LOCAL_AUDIO_ENGINES:
        w = cmap.get(cfg["wid"]) or {}
        missing_models = w.get("missingModels") or []
        out.append({
            **cfg,
            "exists": bool(w),
            "runnable": bool(w) and not missing_models and not (w.get("missingNodes") or []),
            "missing_models": missing_models,
        })
    return {"ok": True, "engines": out}


async def run_local_audio_job(tid: str, display_name: str, engine_key: str, prompt: str, seconds: int, seed: int | None = None):
    """运行本地 Stable Audio 3 音频工作流（纯音乐配乐 / 长音频 / 音效），产出统一入库。"""
    from . import workflows
    cfg = next((c for c in LOCAL_AUDIO_ENGINES if c["key"] == engine_key), LOCAL_AUDIO_ENGINES[0])
    sec = int(max(cfg["min_seconds"], min(cfg["max_seconds"], seconds)))
    sd = int(seed) if seed not in (None, "") else random.randint(1, 2**31 - 1)
    params = {"prompt": prompt.strip()[:1500], "seconds": sec, "seed": sd}
    try:
        common.update_task(tid, status="running", progress=5)
        await workflows.run_workflow(tid, cfg["wid"], None, params)
        row = db.one("SELECT status,result,error FROM tasks WHERE id=?", (tid,)) or {}
        if str(row.get("status")) != "done":
            raise RuntimeError(row.get("error") or "本地音频工作流未完成")
        res = json.loads(row.get("result") or "{}")
        assets = res.get("assets") or []
        audio_item = None
        for a in assets:
            ak = str(a.get("kind") or "").lower()
            if ak in ("audio", "aud"):
                aid = a.get("id")
                ar = db.one("SELECT name,path FROM assets WHERE id=?", (aid,)) or {}
                db.execute("UPDATE assets SET kind='AUD' WHERE id=?", (aid,))
                clean_name = (display_name or cfg["name"]).strip()[:60]
                ext = os.path.splitext(str(ar.get("path") or ""))[1] or ".mp3"
                if not clean_name.lower().endswith(ext.lower()):
                    clean_name = clean_name + ext
                src_tag = cfg["source"]
                meta = {"source": src_tag, "engine": cfg["name"], "duration": sec, "prompt": prompt[:300], "seed": sd}
                db.execute("UPDATE assets SET name=?, meta=? WHERE id=?", (clean_name, json.dumps(meta, ensure_ascii=False), aid))
                p = str(ar.get("path") or "").replace("\\", "/")
                audio_item = {"id": aid, "name": clean_name, "path": p, "url": "/media/" + p.lstrip("/"), "duration": sec, "kind": "AUD", "source": src_tag}
                break
        if not audio_item:
            raise RuntimeError("工作流已结束，但未找到音频输出文件")
        res["audio"] = audio_item
        common.update_task(tid, status="done", progress=100, result=json.dumps(res, ensure_ascii=False))
    except Exception as e:
        common.update_task(tid, status="failed", progress=100, error=str(e)[:420])


def _download_file_with_progress(url: str, dest_path: str, progress_cb) -> None:
    import urllib.request
    os.makedirs(os.path.dirname(dest_path), exist_ok=True)
    part_path = dest_path + ".part"
    existing = os.path.getsize(part_path) if os.path.isfile(part_path) else 0
    headers = {"User-Agent": "Miseva-Studio-Music-Downloader/1.0"}
    if existing > 0:
        headers["Range"] = f"bytes={existing}-"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=60) as resp:
        status = getattr(resp, "status", 200)
        mode = "ab" if (existing > 0 and status == 206) else "wb"
        if mode == "wb":
            existing = 0
        cl = resp.headers.get("Content-Length")
        total = (int(cl) + existing) if cl and str(cl).isdigit() else 0
        downloaded = existing
        last_report = time.time()
        with open(part_path, mode) as f:
            while True:
                chunk = resp.read(1024 * 512)
                if not chunk:
                    break
                f.write(chunk)
                downloaded += len(chunk)
                now = time.time()
                if now - last_report >= 1.0:
                    last_report = now
                    try:
                        progress_cb(downloaded, total)
                    except Exception:
                        pass
    os.replace(part_path, dest_path)


async def run_model_download_job(tid: str, target_root: str | None = None, monitor: dict | None = None):
    monitor = monitor if monitor is not None else {}
    monitor["progress"] = 0
    monitor["done"] = False
    try:
        space = check_download_space(target_root)
        if not space["ok_space"]:
            raise RuntimeError(
                f"目标存储位置可用空间不足：当前可用 {space['avail_gb']} GB，下载并安装 4 个权重至少需要 {space['required_gb']} GB。"
                f"建议挂载 AutoDL 扩容数据盘后填写「外置存储目录」（会自动下载到该目录并创建软链接，不占用系统盘）。"
            )
        use_symlink = space["use_symlink"]
        write_root = space["write_root"]
        total_all = ACE_TOTAL_BYTES
        completed_before = 0
        cur_prog = {"pct": 0}

        def _sync_run():
            nonlocal completed_before
            for idx, (repo_p, dest_rel, size_b) in enumerate(ACE_FILES):
                dest_comfy = os.path.join(COMFY_MODELS_DIR, dest_rel)
                if os.path.isfile(dest_comfy) and os.path.getsize(dest_comfy) > size_b * 0.85 and not use_symlink:
                    completed_before += size_b
                    continue
                if os.path.islink(dest_comfy) and os.path.exists(dest_comfy) and os.path.getsize(dest_comfy) > size_b * 0.85:
                    # 软链接已就位且指向完整文件，跳过重复下载
                    completed_before += size_b
                    continue
                if use_symlink:
                    rel_under = os.path.join("ace_step_15", dest_rel)
                    real_dest = os.path.join(write_root, rel_under)
                else:
                    real_dest = dest_comfy

                def cb(done_b, _tot, _cb=completed_before, _s=size_b):
                    pct = int(min(99, (_cb + min(done_b, _s)) / max(1, total_all) * 100))
                    monitor["progress"] = pct
                    cur_prog["pct"] = pct

                url = ACE_MIRROR_BASE + repo_p
                _download_file_with_progress(url, real_dest, cb)
                completed_before += size_b
                if use_symlink:
                    os.makedirs(os.path.dirname(dest_comfy), exist_ok=True)
                    if os.path.islink(dest_comfy):
                        os.unlink(dest_comfy)
                    if os.path.isfile(dest_comfy):
                        # 已有真实文件且大小正确则保留，否则备份覆盖风险过大直接跳过软链
                        if os.path.getsize(dest_comfy) >= size_b * 0.85:
                            continue
                        raise RuntimeError(f"模型目录已存在不同大小文件，为避免误覆盖已停止：{dest_comfy}")
                    os.symlink(real_dest, dest_comfy)

        dl_task = asyncio.create_task(asyncio.to_thread(_sync_run))
        while not dl_task.done():
            common.update_task(tid, progress=int(monitor.get("progress", 0)), status="running")
            await asyncio.sleep(1.5)
        await dl_task
        st = await ace_engine_status()
        monitor["progress"] = 100
        monitor["done"] = True
        common.update_task(tid, status="done", progress=100, result=json.dumps({"ok": True, "runnable": st["runnable"], "engine": st}, ensure_ascii=False))
    except Exception as e:
        monitor["done"] = True
        common.update_task(tid, status="failed", progress=100, error=str(e)[:450])
