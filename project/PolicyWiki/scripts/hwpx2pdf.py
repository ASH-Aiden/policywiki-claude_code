#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
hwpx2pdf.py - HWPX(한글) -> PDF 직접 변환기 (한컴오피스·LibreOffice 불필요)
=====================================================================

HWPX 를 다른 문서 형식(DOCX/ODT/HTML)으로 바꿨다가 PDF 로 만들면
바탕쪽(배경 그림)·글상자·묶음 개체·표 테두리·글머리표 그림·장평/자간이 빠지기 쉽다.
이 스크립트는 HWPX 의 XML 을 직접 읽어 자체 조판(줄 나눔·쪽 나눔)을 한 뒤
PDF 에 좌표 단위로 그린다. 편집 용지 크기, 바탕쪽, 머리말/꼬리말, 표, 도형, 그림,
글머리표, 쪽 번호, 각주를 원본 배치대로 그리는 것이 목표다.

한계 (결과 보고의 "경고"에 표시됨)
- 한컴오피스의 조판 엔진이 아니라 공개 자료로 재구현한 것이므로 한글의 출력과 100% 같다고 보장할 수 없다.
- 수식은 스크립트 글자로, OLE·차트·글맵시·양식 개체는 빈 상자로 그린다.
- 어울림(SQUARE) 배치, 겹친 묶음 개체의 회전, 회전된 글상자는 근사 처리한다.
- 하이퍼링크·책갈피·PDF 태그는 만들지 않는다.
- 문서가 쓰는 글꼴 파일이 없으면 대체 글꼴로 조판되어 줄 나눔·쪽 수가 달라진다.

사용법
------
    python hwpx2pdf.py 입력.hwpx                       # 입력.pdf 생성
    python hwpx2pdf.py 입력.hwpx -o 출력.pdf --png 미리보기폴더
    python hwpx2pdf.py 입력.hwpx --font-dir ./fonts --font-dir /mnt/data
    python hwpx2pdf.py --list-fonts 입력.hwpx          # 문서가 요구하는 글꼴과 실제 매칭 결과만 확인

필수:  reportlab   (없으면 pip 설치를 시도)
선택:  fonttools   (OTF/CFF·TTC 글꼴을 PDF 에 넣을 때 필요, 없으면 pip 설치를 시도)
       Pillow      (PNG 등 JPEG 이외 그림, 그림 자르기)
       PyMuPDF / pypdfium2 / pdftoppm 중 하나 (--png 미리보기용)

글꼴
----
문서에 지정된 글꼴 이름(예: "KoPub돋움체 Medium")을 시스템·작업 폴더·--font-dir 에서 찾는다.
이름이 정확히 같지 않아도 (예: "KoPub돋움체_Pro Medium") 자동으로 맞춘다.
글꼴을 못 찾으면 비슷한 글꼴로 대체하고 그 사실을 결과 보고에 적는다.
대체가 일어나면 줄 나눔·쪽 수가 원본과 달라질 수 있으므로 --font-dir 로 글꼴을 넣어 주는 것이 좋다.

종료 코드: 0 = 성공, 1 = 실패, 2 = 성공했지만 --strict-fonts 인데 대체 글꼴 사용
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unicodedata
import xml.etree.ElementTree as ET
import zipfile

__version__ = "1.0.0"

EPS = 1.0            # HWPUNIT 허용 오차
INF = float("inf")


# ----------------------------------------------------------------------------
# 공통 유틸
# ----------------------------------------------------------------------------
def _f(v, d=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return d


def _i(v, d=0):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return d


def parse_color(s):
    """'#RRGGBB' -> (r, g, b) 0..1.  'none'/빈 값 -> None"""
    if not s:
        return None
    s = s.strip()
    if s.lower() == "none":
        return None
    if s.startswith("#"):
        s = s[1:]
    if len(s) == 8:
        s = s[2:]
    if len(s) != 6:
        return None
    try:
        v = int(s, 16)
    except ValueError:
        return None
    return (((v >> 16) & 255) / 255.0, ((v >> 8) & 255) / 255.0, (v & 255) / 255.0)


def parse_len_hu(s, d=0.0):
    """'0.12 mm' / '1 pt' / 숫자 -> HWPUNIT (1/7200 inch)"""
    if s is None:
        return d
    m = re.match(r"\s*(-?[\d.]+)\s*([a-zA-Z]*)", str(s))
    if not m:
        return d
    v = _f(m.group(1))
    u = m.group(2).lower()
    if u == "mm":
        return v * 7200.0 / 25.4
    if u == "cm":
        return v * 7200.0 / 2.54
    if u == "pt":
        return v * 100.0
    if u in ("in", "inch"):
        return v * 7200.0
    return v


class Warns:
    """같은 경고는 한 번만 모아서 보고한다."""

    def __init__(self):
        self.items = {}

    def add(self, key, msg=None):
        e = self.items.get(key)
        if e is None:
            self.items[key] = [msg or key, 1]
        else:
            e[1] += 1

    def as_list(self):
        return ["%s%s" % (m, (" (x%d)" % n) if n > 1 else "") for m, n in self.items.values()]


# ----------------------------------------------------------------------------
# 글꼴 파일(TTF/OTF/TTC) 읽기 - 이름·cmap·글자 폭만 직접 해석 (외부 라이브러리 불필요)
# ----------------------------------------------------------------------------
def norm_name(s):
    s = unicodedata.normalize("NFKC", s or "")
    return re.sub(r"[\s\-_.,]+", "", s).lower()


_LOOSE_RE = re.compile(r"(pro|std|world|otf|ttf|글꼴|font)")


def loose_name(s):
    return _LOOSE_RE.sub("", norm_name(s))


WEIGHT_WORDS = [
    ("extralight", 200), ("ultralight", 200), ("semibold", 600), ("demibold", 600),
    ("extrabold", 800), ("ultrabold", 800), ("thin", 100), ("hairline", 100),
    ("light", 300), ("regular", 400), ("normal", 400), ("book", 400), ("medium", 500),
    ("bold", 700), ("heavy", 900), ("black", 900),
]


def split_weight(name):
    """'KoPub돋움체 Medium' -> ('KoPub돋움체', 500).  못 나누면 (name, None)"""
    n = (name or "").strip()
    low = n.lower()
    for w, val in WEIGHT_WORDS:
        if low.endswith(w) and len(low) > len(w):
            base = n[: len(n) - len(w)].rstrip(" -_")
            base = re.sub(r"[\s_-]*\d$", "", base) if re.search(r"\s\d$", base) else base
            if base:
                return base, val
    m = re.match(r"^(.*\S)\s+(EB|[LMBR])$", n)
    if m:
        return m.group(1), {"L": 300, "M": 500, "B": 700, "R": 400, "EB": 800}[m.group(2)]
    return n, None


class Face:
    """글꼴 파일 안의 한 face"""

    __slots__ = ("path", "index", "tables", "fam", "full", "ps", "weight", "italic", "is_cff",
                 "upm", "_cmap", "_adv", "keys", "famkeys", "fam1w", "uid", "order", "_vm")

    def __init__(self, path, index, tables):
        self.path = path
        self.index = index
        self.tables = tables
        self.fam = set()
        self.full = set()
        self.ps = set()
        self.weight = 400
        self.italic = False
        self.is_cff = ("glyf" not in tables) and ("CFF " in tables or "CFF2" in tables)
        self.upm = 1000
        self._cmap = None
        self._adv = None
        self.keys = set()
        self.famkeys = set()
        self.fam1w = set()
        self._vm = None
        self.uid = "%s#%d" % (path, index)
        self.order = 0

    def _read(self, tag):
        ent = self.tables.get(tag)
        if not ent:
            return b""
        with open(self.path, "rb") as f:
            f.seek(ent[0])
            return f.read(ent[1])

    @property
    def label(self):
        nm = sorted(self.full or self.fam or {os.path.basename(self.path)}, key=lambda s: (len(s), s))
        ko = [n for n in nm if any(ord(c) > 0x3000 for c in n)]
        return (ko or nm)[0]

    def _load_metrics(self):
        head = self._read("head")
        if len(head) >= 20:
            self.upm = struct.unpack(">H", head[18:20])[0] or 1000
        hhea = self._read("hhea")
        nh = struct.unpack(">H", hhea[34:36])[0] if len(hhea) >= 36 else 0
        hmtx = self._read("hmtx")
        adv = []
        if nh and len(hmtx) >= 4 * nh:
            vals = struct.unpack(">" + "Hh" * nh, hmtx[: 4 * nh])
            adv = list(vals[0::2])
        self._adv = adv or [self.upm]

    def vmetrics(self):
        """(ascent, descent) em 단위 - 글꼴 고유 줄 높이용 (OS/2 win 값, 없으면 hhea)"""
        if self._vm is None:
            a, d = 0.85, 0.15
            try:
                if self._adv is None:
                    self._load_metrics()
                os2 = self._read("OS/2")
                if len(os2) >= 78:
                    wa, wd = struct.unpack(">HH", os2[74:78])
                    if wa + wd > 0:
                        a, d = wa / float(self.upm), wd / float(self.upm)
                else:
                    hh = self._read("hhea")
                    if len(hh) >= 8:
                        ha, hd = struct.unpack(">hh", hh[4:8])
                        if ha - hd > 0:
                            a, d = ha / float(self.upm), -hd / float(self.upm)
            except Exception:
                pass
            self._vm = (a, d)
        return self._vm

    def cmap(self):
        if self._cmap is None:
            try:
                self._cmap = _parse_cmap(self._read("cmap"))
            except Exception:
                self._cmap = {}
        return self._cmap

    def has(self, cp):
        return cp in self.cmap()

    def adv(self, cp):
        """글자 폭 (em 단위).  글리프가 없으면 None"""
        gid = self.cmap().get(cp)
        if gid is None:
            return None
        if self._adv is None:
            self._load_metrics()
        a = self._adv
        return (a[gid] if gid < len(a) else a[-1]) / float(self.upm)


def _parse_cmap(d):
    out = {}
    if len(d) < 4:
        return out
    n = struct.unpack(">H", d[2:4])[0]
    subs = []
    for i in range(n):
        pid, eid, off = struct.unpack(">HHI", d[4 + 8 * i: 12 + 8 * i])
        if off + 2 > len(d):
            continue
        fmt = struct.unpack(">H", d[off: off + 2])[0]
        pri = -1
        if fmt == 12 and (pid == 0 or (pid == 3 and eid == 10)):
            pri = 5
        elif fmt == 4 and (pid == 0 or (pid == 3 and eid == 1)):
            pri = 4
        elif fmt == 4 and pid == 3 and eid == 0:
            pri = 2
        elif fmt == 6 and pid in (0, 3):
            pri = 1
        if pri >= 0:
            subs.append((pri, off, fmt, pid, eid))
    subs.sort()
    seen = set()
    for pri, off, fmt, pid, eid in subs:      # 우선순위 낮은 것부터 채우고 높은 것으로 덮어쓴다
        if off in seen:
            continue
        seen.add(off)
        if fmt == 4:
            segx2 = struct.unpack(">H", d[off + 6: off + 8])[0]
            sc = segx2 // 2
            p = off + 14
            endc = struct.unpack(">%dH" % sc, d[p: p + segx2])
            p += segx2 + 2
            startc = struct.unpack(">%dH" % sc, d[p: p + segx2])
            p += segx2
            delta = struct.unpack(">%dh" % sc, d[p: p + segx2])
            p += segx2
            ro_pos = p
            ro = struct.unpack(">%dH" % sc, d[p: p + segx2])
            sym = (pid == 3 and eid == 0)
            for k in range(sc):
                s, e = startc[k], endc[k]
                if s > e or s == 0xFFFF:
                    continue
                if ro[k] == 0:
                    dl = delta[k]
                    for c in range(s, e + 1):
                        g = (c + dl) & 0xFFFF
                        if g:
                            out[c] = g
                            if sym and 0xF000 <= c <= 0xF0FF:
                                out.setdefault(c - 0xF000, g)
                else:
                    base = ro_pos + 2 * k + ro[k]
                    cnt = e - s + 1
                    if base + 2 * cnt > len(d):
                        continue
                    gl = struct.unpack(">%dH" % cnt, d[base: base + 2 * cnt])
                    dl = delta[k]
                    for j, g in enumerate(gl):
                        if g:
                            g = (g + dl) & 0xFFFF
                            c = s + j
                            out[c] = g
                            if sym and 0xF000 <= c <= 0xF0FF:
                                out.setdefault(c - 0xF000, g)
        elif fmt == 12:
            ng = struct.unpack(">I", d[off + 12: off + 16])[0]
            p = off + 16
            if p + 12 * ng > len(d):
                ng = (len(d) - p) // 12
            vals = struct.unpack(">%dI" % (3 * ng), d[p: p + 12 * ng])
            for k in range(ng):
                s, e, g0 = vals[3 * k], vals[3 * k + 1], vals[3 * k + 2]
                if e - s > 0x30000:
                    continue
                for c in range(s, e + 1):
                    out[c] = g0 + (c - s)
        elif fmt == 6:
            first, cnt = struct.unpack(">HH", d[off + 6: off + 10])
            gl = struct.unpack(">%dH" % cnt, d[off + 10: off + 10 + 2 * cnt])
            for j, g in enumerate(gl):
                if g:
                    out[first + j] = g
    return out


def _decode_name(raw, pid, eid):
    try:
        if pid in (0, 3):
            return raw.decode("utf-16-be", "ignore")
        if pid == 1:
            if eid == 3:
                return raw.decode("euc-kr", "ignore")
            if eid == 1:
                return raw.decode("shift_jis", "ignore")
            return raw.decode("mac_roman", "ignore")
    except Exception:
        pass
    return raw.decode("latin-1", "ignore")


def read_font_file(path):
    """글꼴 파일에서 face 목록을 읽는다 (이름·굵기만).  실패하면 []"""
    faces = []
    try:
        with open(path, "rb") as f:
            hdr = f.read(12)
            if len(hdr) < 12:
                return faces
            if hdr[:4] == b"ttcf":
                n = struct.unpack(">I", hdr[8:12])[0]
                if n > 64:
                    return faces
                offs = struct.unpack(">%dI" % n, f.read(4 * n))
            else:
                offs = [0]
            for idx, o in enumerate(offs):
                f.seek(o)
                h = f.read(12)
                if len(h) < 12 or h[:4] not in (b"\x00\x01\x00\x00", b"OTTO", b"true"):
                    continue
                nt = struct.unpack(">H", h[4:6])[0]
                recs = f.read(16 * nt)
                tables = {}
                for j in range(nt):
                    r = recs[16 * j: 16 * j + 16]
                    if len(r) < 16:
                        break
                    tables[r[:4].decode("latin-1")] = struct.unpack(">II", r[8:16])
                if "cmap" not in tables or "hmtx" not in tables or "name" not in tables:
                    continue
                face = Face(path, idx, tables)
                # name
                off, ln = tables["name"]
                f.seek(off)
                d = f.read(min(ln, 1 << 20))
                if len(d) >= 6:
                    cnt, soff = struct.unpack(">HH", d[2:6])
                    groups = {}
                    for k in range(cnt):
                        rec = d[6 + 12 * k: 18 + 12 * k]
                        if len(rec) < 12:
                            break
                        pid, eid, lid, nid, sl, so = struct.unpack(">6H", rec)
                        if nid not in (1, 2, 4, 6, 16, 17):
                            continue
                        s = _decode_name(d[soff + so: soff + so + sl], pid, eid).strip("\x00 ")
                        if s:
                            groups.setdefault((pid, eid, lid), {})[nid] = s
                    for gk, g in groups.items():
                        if 1 in g:
                            face.fam.add(g[1])
                            if gk[0] == 3:
                                face.fam1w.add(norm_name(g[1]))
                        if 16 in g:
                            face.fam.add(g[16])
                        if 4 in g:
                            face.full.add(g[4])
                        if 6 in g:
                            face.ps.add(g[6])
                        if 1 in g and 2 in g:
                            face.full.add(g[1] + " " + g[2])
                        if 16 in g and 17 in g:
                            face.full.add(g[16] + " " + g[17])
                # OS/2
                if "OS/2" in tables:
                    off, ln = tables["OS/2"]
                    f.seek(off)
                    d = f.read(min(ln, 80))
                    if len(d) >= 6:
                        face.weight = struct.unpack(">H", d[4:6])[0] or 400
                    if len(d) >= 64:
                        face.italic = bool(struct.unpack(">H", d[62:64])[0] & 1)
                for s in face.fam:
                    face.famkeys.add(norm_name(s))
                for s in face.fam | face.full | face.ps:
                    face.keys.add(norm_name(s))
                faces.append(face)
    except Exception:
        return []
    return faces


FONT_EXT = (".ttf", ".otf", ".ttc", ".otc")
SKIP_DIRS = {"node_modules", ".git", "__pycache__", "site-packages", "proc", "sys", "dev", ".cache", "venv", ".venv"}

SANS_PREF = ["kopub돋움체", "kopubdotum", "kopubworld돋움체", "kopubworlddotum", "pretendard", "notosanscjkkr",
             "notosanskr", "sourcehansanskr", "sourcehansansk", "본고딕", "nanumgothic", "나눔고딕", "malgungothic", "맑은고딕",
             "applesdgothicneo", "nanumbarungothic", "나눔바른고딕", "함초롬돋움", "hcrdotum", "undotum", "baekmukdotum",
             "gulim", "굴림", "dotum", "돋움", "wenquanyizenhei", "droidsansfallback", "unifont"]
SERIF_PREF = ["kopub바탕체", "kopubbatang", "kopubworld바탕체", "kopubworldbatang", "함초롬바탕", "hcrbatang",
              "notoserifcjkkr", "notoserifkr", "sourcehanserifkr", "sourcehanserifk", "본명조", "nanummyeongjo", "나눔명조",
              "batang", "바탕", "unbatang", "baekmukbatang"]
SERIF_HINT = ["명조", "바탕", "myeongjo", "myungjo", "batang", "serif", "궁서", "신명", "song", "ming", "times"]
ALIASES = {
    "맑은고딕": ["malgungothic"], "malgungothic": ["맑은고딕"],
    "바탕": ["batang"], "바탕체": ["batangche", "batang"], "돋움": ["dotum"], "돋움체": ["dotumche", "dotum"],
    "굴림": ["gulim"], "굴림체": ["gulimche", "gulim"], "궁서": ["gungsuh"], "궁서체": ["gungsuhche", "gungsuh"],
    "나눔고딕": ["nanumgothic"], "나눔명조": ["nanummyeongjo"], "나눔바른고딕": ["nanumbarungothic"],
    "함초롬바탕": ["hcrbatang", "함초롬바탕lvt", "hcrbatanglvt"], "함초롬돋움": ["hcrdotum", "함초롬돋움lvt", "hcrdotumlvt"],
    "한컴바탕": ["hcrbatang", "함초롬바탕", "hancombatang"], "한컴돋움": ["hcrdotum", "함초롬돋움", "hancomdotum"],
    "본고딕": ["notosanscjkkr", "sourcehansanskr", "notosanskr"], "본명조": ["notoserifcjkkr", "sourcehanserifkr", "notoserifkr"],
    "notosanskr": ["notosanscjkkr"], "notoserifkr": ["notoserifcjkkr"],
    "kopub돋움체": ["kopubdotum", "kopubworld돋움체", "kopubworlddotum"], "kopub바탕체": ["kopubbatang", "kopubworld바탕체", "kopubworldbatang"],
    "페이퍼로지": ["paperlogy"], "프리텐다드": ["pretendard"],
    "arial": ["liberationsans", "arimo", "dejavusans"], "timesnewroman": ["liberationserif", "tinos", "dejavuserif"],
    "couriernew": ["liberationmono", "cousine", "dejavusansmono"], "calibri": ["carlito"], "cambria": ["caladea"],
}


class FontBook:
    """글꼴 검색·매칭·대체"""

    def __init__(self, warns, allow_cff=True):
        self.warns = warns
        self.faces = []
        self.by_key = {}
        self.by_loose = {}
        self.by_fam = {}
        self.by_loosefam = {}
        self.seen_files = set()
        self.allow_cff = allow_cff
        self.cache = {}
        self.report = {}          # 요청 이름 -> (실제 글꼴 label, 방식, 파일)
        self.user_map = {}        # --font-map
        self.fallback_cache = {}
        self.fallback_faces = None
        self.missing_glyphs = {}
        self.tmpdirs = []

    # -- 검색 ------------------------------------------------------------
    def add_file(self, path):
        rp = os.path.realpath(path)
        if rp in self.seen_files:
            return
        self.seen_files.add(rp)
        for face in read_font_file(path):
            face.order = len(self.faces)
            self.faces.append(face)
            for k in face.keys:
                self.by_key.setdefault(k, []).append(face)
                self.by_loose.setdefault(_LOOSE_RE.sub("", k), []).append(face)
            for k in face.famkeys:
                self.by_fam.setdefault(k, []).append(face)
                self.by_loosefam.setdefault(_LOOSE_RE.sub("", k), []).append(face)

    def add_zip(self, path):
        try:
            with zipfile.ZipFile(path) as z:
                names = [n for n in z.namelist() if n.lower().endswith(FONT_EXT)]
                if not names or len(names) > 400:
                    return
                td = tempfile.mkdtemp(prefix="hwpx2pdf_fonts_")
                self.tmpdirs.append(td)
                for i, n in enumerate(names):
                    dst = os.path.join(td, "%03d_%s" % (i, os.path.basename(n)))
                    with z.open(n) as src, open(dst, "wb") as out:
                        shutil.copyfileobj(src, out)
                    self.add_file(dst)
        except Exception:
            pass

    def add_dir(self, d, depth=6, zips=False, limit=6000):
        if not d:
            return
        if os.path.isfile(d):
            if d.lower().endswith(FONT_EXT):
                self.add_file(d)
            elif d.lower().endswith(".zip"):
                self.add_zip(d)
            return
        if not os.path.isdir(d):
            return
        base_depth = d.rstrip(os.sep).count(os.sep)
        count = 0
        seen = 0
        for root, dirs, files in os.walk(d, followlinks=False):
            seen += 1 + len(files)
            if seen > 60000:                              # 너무 큰 폴더는 끝까지 뒤지지 않는다
                break
            if root.count(os.sep) - base_depth >= depth:
                dirs[:] = []
            else:
                dirs[:] = [x for x in dirs if x not in SKIP_DIRS and not x.startswith(".git")]
            for fn in files:
                low = fn.lower()
                if low.endswith(FONT_EXT):
                    self.add_file(os.path.join(root, fn))
                    count += 1
                elif zips and low.endswith(".zip") and os.path.getsize(os.path.join(root, fn)) < 300 * 1024 * 1024:
                    self.add_zip(os.path.join(root, fn))
            if count > limit:
                break

    def scan_default(self, extra_dirs, input_path, use_system=True):
        here = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.getcwd()
        inp = os.path.dirname(os.path.abspath(input_path)) if input_path else None
        for d in extra_dirs or []:                      # 1순위: 사용자가 지정한 폴더/zip
            self.add_dir(d, depth=8, zips=True)
        local = []
        for base in (inp, os.getcwd(), here):
            if base:
                local += [os.path.join(base, "fonts"), os.path.join(base, "Fonts"), os.path.join(base, "font")]
        for d in local:
            self.add_dir(d, depth=4, zips=True)
        for base in (inp, os.getcwd(), here, "/mnt/data", "/mnt/user-data", "/home/oai/share", "/home/sandbox"):
            if base and os.path.isdir(base):
                self.add_dir(base, depth=3, zips=True, limit=2000)
        if not use_system:
            return
        home = os.path.expanduser("~")
        sysdirs = [os.path.join(home, ".fonts"), os.path.join(home, ".local/share/fonts"), os.path.join(home, "Library/Fonts"),
                   "/usr/share/fonts", "/usr/local/share/fonts", "/Library/Fonts", "/System/Library/Fonts",
                   "/opt/fonts", "/usr/share/texmf/fonts/opentype", "/usr/share/texlive/texmf-dist/fonts/truetype"]
        windir = os.environ.get("WINDIR") or os.environ.get("SystemRoot")
        if windir:
            sysdirs.append(os.path.join(windir, "Fonts"))
        la = os.environ.get("LOCALAPPDATA")
        if la:
            sysdirs.append(os.path.join(la, "Microsoft", "Windows", "Fonts"))
        for d in sysdirs:
            self.add_dir(d, depth=7)
        try:                                            # fontconfig 가 아는 그 밖의 위치
            out = subprocess.run(["fc-list", "--format", "%{file}\n"], capture_output=True, timeout=15)
            for line in out.stdout.decode("utf-8", "ignore").splitlines():
                p = line.strip()
                if p.lower().endswith(FONT_EXT) and os.path.isfile(p):
                    self.add_file(p)
        except Exception:
            pass

    # -- 매칭 ------------------------------------------------------------
    def _usable(self, faces):
        if self.allow_cff:
            return list(faces)
        return [f for f in faces if not f.is_cff]

    def _pick(self, faces, weight=None, italic=False):
        faces = self._usable(faces)
        if not faces:
            return None
        w = 400 if weight is None else weight

        def score(f):
            return (abs(f.weight - w) + (0 if f.italic == italic else 1000), 1 if f.is_cff else 0, f.order)
        return min(faces, key=score)

    def _lookup(self, name, weight=None, italic=False):
        """이름으로 찾기.  (face, how) 또는 (None, None)"""
        key = norm_name(name)
        if not key:
            return None, None
        c = self._pick(self.by_key.get(key, []), weight, italic)
        if c:
            return c, "exact"
        lk = _LOOSE_RE.sub("", key)
        c = self._pick(self.by_loose.get(lk, []), weight, italic)
        if c:
            return c, "similar-name"
        base, w = split_weight(name)
        if w is not None:
            bk = norm_name(base)
            for idx in (self.by_fam, self.by_loosefam):
                c = self._pick(idx.get(bk if idx is self.by_fam else _LOOSE_RE.sub("", bk), []), w, italic)
                if c:
                    return c, "family+weight"
            for al in ALIASES.get(bk, []):
                c = self._pick(self.by_fam.get(al, []) or self.by_key.get(al, []), w, italic)
                if c:
                    return c, "alias"
        for al in ALIASES.get(key, []):
            c = self._pick(self.by_key.get(al, []) or self.by_fam.get(al, []), weight, italic)
            if c:
                return c, "alias"
        return None, None

    def resolve(self, name, bold=False, italic=False, subst=None):
        """문서의 글꼴 이름 -> (Face, 가짜굵게 필요 여부).  항상 Face 를 돌려준다(없으면 대체)."""
        ck = (name, bold, italic)
        if ck in self.cache:
            return self.cache[ck]
        face, how = None, None
        want = self.user_map.get(norm_name(name))
        if want:
            face, how = self._lookup(want)
            if face:
                how = "font-map"
        if face is None:
            face, how = self._lookup(name)
        if face is None and subst:
            face, how = self._lookup(subst)
            if face:
                how = "substFont"
        if face is None:
            face, how = self._generic(name), "FALLBACK"
        synth = False
        if bold and face is not None:
            # 윈도우 기준 family 안에 진짜 Bold 가 있으면 그것을 쓰고, 없으면 굵게 흉내(윤곽선 덧그리기)
            real = None
            if face.weight < 600:
                sib = []
                for k in (face.fam1w or face.famkeys):
                    for f in self.by_fam.get(k, []):
                        if f is not face and f.weight >= 600 and f.italic == face.italic and k in (f.fam1w or f.famkeys):
                            sib.append(f)
                sib = self._usable(sib)
                if sib:
                    real = min(sib, key=lambda f: (abs(f.weight - 700), f.order))
            if real is not None:
                face = real
            else:
                synth = True
        if name not in self.report:
            self.report[name] = (face.label if face else None, how, face.path if face else None, bool(face and face.is_cff))
        res = (face, synth)
        self.cache[ck] = res
        return res

    def _generic(self, name):
        low = norm_name(name)
        serif = any(h in low for h in SERIF_HINT)
        _, w = split_weight(name)
        if w is None:
            w = 700 if ("bold" in low or "헤드라인" in low or "견고딕" in low or "견명조" in low) else 400
        prefs = (SERIF_PREF + SANS_PREF) if serif else (SANS_PREF + SERIF_PREF)
        for p in prefs:
            c = self._pick(self.by_fam.get(p, []), w)
            if c and c.has(0xAC00):
                return c
        best = None
        for f in self._usable(self.faces):               # 한글이 들어 있는 아무 글꼴
            if f.has(0xAC00):
                sc = (abs(f.weight - w), f.order)
                if best is None or sc < best[0]:
                    best = (sc, f)
        if best:
            return best[1]
        us = self._usable(self.faces)
        return us[0] if us else None

    # -- 글리프 대체 -----------------------------------------------------
    def glyph(self, face, cp):
        """(실제 face, 폭 em).  face 에 글자가 없으면 다른 글꼴에서 찾는다."""
        if face is not None:
            a = face.adv(cp)
            if a is not None:
                return face, a
        key = (face.uid if face else None, cp)
        hit = self.fallback_cache.get(key)
        if hit is not None:
            return hit
        if self.fallback_faces is None:
            fb = []
            for p in SANS_PREF + SERIF_PREF + ["dejavusans", "notosanssymbols", "notosanssymbols2", "symbola",
                                                "notosans", "liberationsans", "freesans", "unifont"]:
                c = self._pick(self.by_fam.get(p, []), 400)
                if c and c not in fb:
                    fb.append(c)
            self.fallback_faces = fb
        cands = list(self.fallback_faces)
        if face is not None:
            sib = []
            for fk in face.famkeys:
                sib += self._usable(self.by_fam.get(fk, []))
            cands = sorted(set(sib), key=lambda f: abs(f.weight - face.weight)) + cands
        res = None
        for c in cands:
            a = c.adv(cp)
            if a is not None:
                res = (c, a)
                break
        if res is None:
            for c in self._usable(self.faces):
                a = c.adv(cp)
                if a is not None:
                    res = (c, a)
                    break
        if res is None:
            self.missing_glyphs[cp] = self.missing_glyphs.get(cp, 0) + 1
            res = (face, 1.0 if cp > 0x2E80 else 0.5)
        self.fallback_cache[key] = res
        return res

    def cleanup(self):
        for td in self.tmpdirs:
            shutil.rmtree(td, ignore_errors=True)
        self.tmpdirs = []


# ----------------------------------------------------------------------------
# HWPX 문서 읽기
# ----------------------------------------------------------------------------
def _strip_ns(root):
    for el in root.iter():
        t = el.tag
        if isinstance(t, str) and "}" in t:
            el.tag = t.rsplit("}", 1)[1]
        if el.attrib:
            for k in [k for k in el.attrib if "}" in k]:
                el.attrib[k.rsplit("}", 1)[1]] = el.attrib.pop(k)
    return root


def _resolve_switches(root):
    """<hp:switch><hp:case HwpUnitChar>..</hp:case><hp:default>..</hp:default></hp:switch> 를 한쪽으로 정리.
    default 쪽만 있으면 값이 2배 단위이므로 _dbl='1' 표시를 남긴다."""
    for parent in list(root.iter()):
        kids = list(parent)
        if not any(k.tag == "switch" for k in kids):
            continue
        new = []
        for k in kids:
            if k.tag != "switch":
                new.append(k)
                continue
            chosen, dbl = None, False
            for c in k:
                if c.tag == "case" and "HwpUnitChar" in (c.get("required-namespace") or ""):
                    chosen = c
                    break
            if chosen is None:
                for c in k:
                    if c.tag == "default":
                        chosen, dbl = c, True
                        break
            if chosen is None and len(k):
                chosen = k[0]
            if chosen is not None:
                for g in chosen:
                    if dbl:
                        g.set("_dbl", "1")
                    new.append(g)
        parent[:] = new
    return root


LANGS = ("hangul", "latin", "hanja", "japanese", "other", "symbol", "user")
LANG_XML = {"HANGUL": "hangul", "LATIN": "latin", "HANJA": "hanja", "JAPANESE": "japanese",
            "OTHER": "other", "SYMBOL": "symbol", "USER": "user"}


def lang_of(cp):
    if 0xAC00 <= cp <= 0xD7A3 or 0x1100 <= cp <= 0x11FF or 0x3130 <= cp <= 0x318F or 0xA960 <= cp <= 0xA97F or 0xD7B0 <= cp <= 0xD7FF:
        return "hangul"
    if cp < 0x0250:
        return "latin"
    if 0x4E00 <= cp <= 0x9FFF or 0x3400 <= cp <= 0x4DBF or 0xF900 <= cp <= 0xFAFF or 0x20000 <= cp <= 0x2FFFF:
        return "hanja"
    if 0x3040 <= cp <= 0x30FF or 0x31F0 <= cp <= 0x31FF:
        return "japanese"
    if 0x2000 <= cp <= 0x2BFF or 0x3000 <= cp <= 0x303F or 0xFE30 <= cp <= 0xFE4F or 0xFF00 <= cp <= 0xFFEF or 0x3200 <= cp <= 0x33FF or 0xE000 <= cp <= 0xF8FF:
        return "symbol"
    return "other"


def is_cjk(cp):
    """줄 나눔에서 '한글 단위'(글자/어절) 규칙을 적용받는 글자"""
    return (0xAC00 <= cp <= 0xD7A3 or 0x1100 <= cp <= 0x11FF or 0x3130 <= cp <= 0x318F or 0x4E00 <= cp <= 0x9FFF
            or 0x3400 <= cp <= 0x4DBF or 0x3040 <= cp <= 0x30FF or 0xF900 <= cp <= 0xFAFF or 0xFF66 <= cp <= 0xFF9F
            or 0x20000 <= cp <= 0x2FFFF)


class CharPr:
    __slots__ = ("id", "height", "color", "shade", "ufs", "font", "ratio", "spacing", "relsz", "offset", "bold", "italic",
                 "underline", "strike", "sup", "sub", "shadow", "outline", "bfid")


class ParaPr:
    __slots__ = ("id", "tab", "condense", "align", "valign", "head_type", "head_id", "head_level", "brk_latin", "brk_nonlatin",
                 "widow", "keep_next", "keep_lines", "pb_before", "indent", "left", "right", "prev", "next",
                 "ls_type", "ls_val", "bfid", "boff", "bconnect", "bignore", "char_unit", "font_lh")


STRIKE_OK = {"SOLID", "DASH", "DOT", "DASH_DOT", "DASH_DOT_DOT", "LONG_DASH", "CIRCLE", "DOUBLE_SLIM", "SLIM_THICK",
             "THICK_SLIM", "SLIM_THICK_SLIM", "WAVE", "DOUBLEWAVE"}


class HwpxDoc:
    def __init__(self, path, warns):
        self.path = path
        self.warns = warns
        self.zip = zipfile.ZipFile(path)
        self.names = set(self.zip.namelist())
        self.tmpdir = tempfile.mkdtemp(prefix="hwpx2pdf_")
        self.title = ""
        self.bin = {}            # id -> zip 내부 경로
        self.bin_files = {}      # id -> 풀어 놓은 파일 경로
        self.sections = []
        self.masters = {}
        self.fonts = {l: {} for l in LANGS}        # lang -> id -> (face, subst)
        self.charpr = {}
        self.parapr = {}
        self.tabpr = {}
        self.borderfill = {}
        self.numbering = {}
        self.bullet = {}
        self.begin = {"page": 1, "footnote": 1, "endnote": 1, "pic": 1, "tbl": 1, "equation": 1}
        self.word_compat = False     # MS Word 호환 문서: 줄 높이를 글꼴 고유 높이로 계산
        self._load()

    # -- 패키지 ----------------------------------------------------------
    def _xml(self, name):
        root = ET.fromstring(self.zip.read(name))
        return _resolve_switches(_strip_ns(root))

    def _load(self):
        if "mimetype" in self.names:
            mt = self.zip.read("mimetype").decode("latin-1", "ignore").strip()
            if "hwp" not in mt:
                self.warns.add("mimetype", "mimetype 이 HWPX 가 아님: %s" % mt)
        hpf = "Contents/content.hpf"
        if "META-INF/container.xml" in self.names:
            try:
                c = _strip_ns(ET.fromstring(self.zip.read("META-INF/container.xml")))
                for rf in c.iter("rootfile"):
                    if (rf.get("media-type") or "").endswith("hwpml-package+xml"):
                        hpf = rf.get("full-path") or hpf
            except Exception:
                pass
        base = os.path.dirname(hpf)
        sec_names, header_name = [], None
        if hpf in self.names:
            pkg = _strip_ns(ET.fromstring(self.zip.read(hpf)))
            t = pkg.find(".//title")
            if t is not None and t.text:
                self.title = t.text.strip()
            items = {}
            for it in pkg.iter("item"):
                href = it.get("href") or ""
                full = href if href in self.names else (base + "/" + href if base else href)
                if full not in self.names and "/".join(["Contents", href]) in self.names:
                    full = "Contents/" + href
                items[it.get("id")] = full
                mt = (it.get("media-type") or "").lower()
                low = href.lower()
                if "bindata" in low or mt.startswith("image/") or low.endswith((".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tif", ".tiff", ".wmf", ".emf", ".svg")):
                    self.bin[it.get("id")] = full
            for ref in pkg.iter("itemref"):
                full = items.get(ref.get("idref"))
                if not full:
                    continue
                low = os.path.basename(full).lower()
                if low.startswith("header"):
                    header_name = full
                elif low.startswith("section"):
                    sec_names.append(full)
            for iid, full in items.items():
                if os.path.basename(full).lower().startswith("masterpage") and full in self.names:
                    try:
                        mp = self._xml(full)
                        self.masters[mp.get("id") or iid] = mp
                        self.masters.setdefault(iid, mp)
                    except Exception as e:
                        self.warns.add("master:" + full, "바탕쪽 읽기 실패 %s: %s" % (full, e))
        if not header_name:
            header_name = "Contents/header.xml"
        if not sec_names:
            sec_names = sorted([n for n in self.names if re.match(r"Contents/section\d+\.xml$", n)],
                               key=lambda s: int(re.findall(r"\d+", s)[-1]))
        for n in self.names:                            # manifest 에 없는 BinData 도 등록
            if n.startswith("BinData/"):
                self.bin.setdefault(os.path.splitext(os.path.basename(n))[0], n)
        self._load_header(self._xml(header_name))
        for n in sec_names:
            self.sections.append(self._xml(n))

    def bin_path(self, bid):
        """BinData 를 임시 폴더에 풀고 경로를 돌려준다."""
        if bid in self.bin_files:
            return self.bin_files[bid]
        name = self.bin.get(bid)
        p = None
        if name and name in self.names:
            p = os.path.join(self.tmpdir, re.sub(r"[^A-Za-z0-9_.-]", "_", os.path.basename(name)))
            with open(p, "wb") as f:
                f.write(self.zip.read(name))
        self.bin_files[bid] = p
        return p

    def close(self):
        try:
            self.zip.close()
        finally:
            shutil.rmtree(self.tmpdir, ignore_errors=True)

    # -- header.xml ------------------------------------------------------
    def _load_header(self, h):
        cd = h.find(".//compatibleDocument")
        if cd is not None and (cd.get("targetProgram") or "").upper() == "MS_WORD":
            self.word_compat = True
        bn = h.find("beginNum")
        if bn is not None:
            for k in self.begin:
                self.begin[k] = _i(bn.get(k), 1)
        for ff in h.iter("fontface"):
            lang = LANG_XML.get((ff.get("lang") or "").upper())
            if not lang:
                continue
            for f in ff.findall("font"):
                sub = f.find("substFont")
                self.fonts[lang][f.get("id")] = (f.get("face") or "", sub.get("face") if sub is not None else None)
        for bf in h.iter("borderFill"):
            self.borderfill[bf.get("id")] = self._parse_borderfill(bf)
        for cp in h.iter("charPr"):
            c = self._parse_charpr(cp)
            self.charpr[c.id] = c
        for tp in h.iter("tabPr"):
            items = []
            for ti in tp.iter("tabItem"):
                pos = _f(ti.get("pos"))
                if ti.get("_dbl") == "1":
                    pos /= 2.0
                items.append((pos, (ti.get("type") or "LEFT").upper(), (ti.get("leader") or "NONE").upper()))
            items.sort()
            self.tabpr[tp.get("id")] = (tp.get("autoTabLeft") == "1", tp.get("autoTabRight") == "1", items)
        for pp in h.iter("paraPr"):
            p = self._parse_parapr(pp)
            self.parapr[p.id] = p
        for nb in h.iter("numbering"):
            if nb.find("paraHead") is None:
                continue
            lv = {}
            for ph in nb.findall("paraHead"):
                lv[_i(ph.get("level"), 1)] = (dict(ph.attrib), ph.text or "")
            self.numbering[nb.get("id")] = (_i(nb.get("start"), 1), lv)
        for bl in h.iter("bullet"):
            img = bl.find("img")
            ph = bl.find("paraHead")
            self.bullet[bl.get("id")] = {
                "char": bl.get("char") or "", "checked": bl.get("checkedChar") or "",
                "img": img.get("binaryItemIDRef") if (img is not None and bl.get("useImage") == "1") else None,
                "head": dict(ph.attrib) if ph is not None else {},
            }

    def _parse_fill(self, fb):
        """fillBrush 요소 -> dict 또는 None"""
        if fb is None:
            return None
        wb = fb.find("winBrush")
        if wb is not None:
            col = parse_color(wb.get("faceColor"))
            hs = (wb.get("hatchStyle") or "").upper()
            if col is None and (not hs or hs == "NONE"):
                return None
            alpha = _f(wb.get("alpha"))
            op = 1.0 - (alpha / 255.0 if alpha > 1.0 else alpha) if alpha > 0 else 1.0
            return {"t": "color", "color": col, "op": max(0.0, min(1.0, op)),
                    "hatch": hs if hs and hs != "NONE" else None, "hcolor": parse_color(wb.get("hatchColor"))}
        gr = fb.find("gradation")
        if gr is not None:
            cols = [parse_color(c.get("value")) for c in gr.findall("color")]
            cols = [c for c in cols if c is not None]
            if len(cols) >= 2:
                return {"t": "grad", "type": (gr.get("type") or "LINEAR").upper(), "angle": _f(gr.get("angle")),
                        "cx": _f(gr.get("centerX"), 50), "cy": _f(gr.get("centerY"), 50), "colors": cols, "op": 1.0}
            if cols:
                return {"t": "color", "color": cols[0], "op": 1.0, "hatch": None, "hcolor": None}
        ib = fb.find("imgBrush")
        if ib is not None:
            im = ib.find("img")
            if im is not None and im.get("binaryItemIDRef"):
                return {"t": "image", "id": im.get("binaryItemIDRef"), "mode": (ib.get("mode") or "TOTAL").upper(), "op": 1.0}
        return None

    def _parse_borderfill(self, bf):
        d = {}
        for side, tag in (("l", "leftBorder"), ("r", "rightBorder"), ("t", "topBorder"), ("b", "bottomBorder")):
            e = bf.find(tag)
            if e is None or (e.get("type") or "NONE").upper() == "NONE":
                d[side] = None
            else:
                d[side] = ((e.get("type") or "SOLID").upper(), parse_len_hu(e.get("width"), 28.0), parse_color(e.get("color")) or (0, 0, 0))
        for key, tag in (("slash", "slash"), ("bslash", "backSlash")):
            e = bf.find(tag)
            d[key] = None
            if e is not None and (e.get("type") or "NONE").upper() != "NONE":
                dg = bf.find("diagonal")
                if dg is not None and (dg.get("type") or "NONE").upper() != "NONE":
                    d[key] = ((dg.get("type") or "SOLID").upper(), parse_len_hu(dg.get("width"), 28.0), parse_color(dg.get("color")) or (0, 0, 0))
        d["fill"] = self._parse_fill(bf.find("fillBrush"))
        return d

    def _parse_charpr(self, e):
        c = CharPr()
        c.id = e.get("id")
        c.height = _f(e.get("height"), 1000)
        c.color = parse_color(e.get("textColor")) or (0.0, 0.0, 0.0)
        c.shade = parse_color(e.get("shadeColor"))
        c.ufs = e.get("useFontSpace") == "1"
        c.bfid = e.get("borderFillIDRef")

        def per_lang(tag, default, conv=_f):
            el = e.find(tag)
            return {l: (conv(el.get(l), default) if el is not None else default) for l in LANGS}
        fr = e.find("fontRef")
        c.font = {l: (fr.get(l) if fr is not None else "0") for l in LANGS}
        c.ratio = per_lang("ratio", 100.0)
        c.spacing = per_lang("spacing", 0.0)
        c.relsz = per_lang("relSz", 100.0)
        c.offset = per_lang("offset", 0.0)
        c.bold = e.find("bold") is not None
        c.italic = e.find("italic") is not None
        c.sup = e.find("supscript") is not None
        c.sub = e.find("subscript") is not None
        c.underline = None
        u = e.find("underline")
        if u is not None and (u.get("type") or "NONE").upper() != "NONE":
            c.underline = ((u.get("type") or "BOTTOM").upper(), (u.get("shape") or "SOLID").upper(), parse_color(u.get("color")))
        c.strike = None
        s = e.find("strikeout")
        if s is not None and (s.get("shape") or "NONE").upper() in STRIKE_OK:
            c.strike = ((s.get("shape") or "SOLID").upper(), parse_color(s.get("color")))
        c.shadow = None
        sh = e.find("shadow")
        if sh is not None and (sh.get("type") or "NONE").upper() != "NONE":
            c.shadow = (parse_color(sh.get("color")) or (0.75, 0.75, 0.75), _f(sh.get("offsetX"), 10), _f(sh.get("offsetY"), 10))
        ol = e.find("outline")
        c.outline = ol is not None and (ol.get("type") or "NONE").upper() != "NONE"
        return c

    def _parse_parapr(self, e):
        p = ParaPr()
        p.id = e.get("id")
        p.tab = e.get("tabPrIDRef") or "0"
        p.condense = min(75.0, max(0.0, _f(e.get("condense"))))
        p.font_lh = e.get("fontLineHeight") == "1"
        al = e.find("align")
        p.align = (al.get("horizontal") if al is not None else "JUSTIFY") or "JUSTIFY"
        p.valign = (al.get("vertical") if al is not None else "BASELINE") or "BASELINE"
        hd = e.find("heading")
        p.head_type = (hd.get("type") if hd is not None else "NONE") or "NONE"
        p.head_id = hd.get("idRef") if hd is not None else "0"
        p.head_level = _i(hd.get("level")) if hd is not None else 0
        bs = e.find("breakSetting")
        g = (lambda k, d: (bs.get(k) if bs is not None else d) or d)
        p.brk_latin = g("breakLatinWord", "KEEP_WORD")
        p.brk_nonlatin = g("breakNonLatinWord", "KEEP_WORD")
        p.widow = g("widowOrphan", "0") == "1"
        p.keep_next = g("keepWithNext", "0") == "1"
        p.keep_lines = g("keepLines", "0") == "1"
        p.pb_before = g("pageBreakBefore", "0") == "1"
        p.indent = p.left = p.right = p.prev = p.next = 0.0
        p.char_unit = {}
        mg = e.find("margin")
        if mg is not None:
            for key, tag in (("indent", "intent"), ("left", "left"), ("right", "right"), ("prev", "prev"), ("next", "next")):
                m = mg.find(tag)
                if m is None:
                    continue
                v = _f(m.get("value"))
                if (m.get("unit") or "").upper() == "CHAR":
                    p.char_unit[key] = v           # 글자 단위: 조판 때 글자 크기로 환산
                    v = 0.0
                elif mg.get("_dbl") == "1":
                    v /= 2.0
                setattr(p, key, v)
        p.ls_type, p.ls_val = "PERCENT", 160.0
        ls = e.find("lineSpacing")
        if ls is not None:
            p.ls_type = (ls.get("type") or "PERCENT").upper()
            p.ls_val = _f(ls.get("value"), 160.0)
            if p.ls_type != "PERCENT" and ls.get("_dbl") == "1":
                p.ls_val /= 2.0
        b = e.find("border")
        p.bfid = b.get("borderFillIDRef") if b is not None else None
        p.boff = tuple(_f(b.get(k)) for k in ("offsetLeft", "offsetRight", "offsetTop", "offsetBottom")) if b is not None else (0, 0, 0, 0)
        p.bconnect = b is not None and b.get("connect") == "1"
        p.bignore = b is not None and b.get("ignoreMargin") == "1"
        return p


# ----------------------------------------------------------------------------
# 조판 자료 구조
# ----------------------------------------------------------------------------
class Style:
    __slots__ = ("cp", "size", "base", "ratio", "spf", "color", "face", "synth", "ital", "off", "ufs",
                 "underline", "strike", "shade", "shadow", "key")


class Item:
    """문단 안의 한 요소.  k: c=글자 s=빈칸 o=글자처럼 취급 개체 a=조판 부호(폭 0) t=탭 b=강제 줄 바꿈"""
    __slots__ = ("k", "ch", "st", "face", "w", "el", "obj", "h", "om", "cjk", "ctl", "sp", "em", "base")

    def __init__(self, k, st=None, ch="", w=0.0):
        self.k = k
        self.st = st
        self.ch = ch
        self.w = w
        self.face = None
        self.el = None
        self.obj = None
        self.h = 0.0
        self.om = (0.0, 0.0, 0.0, 0.0)
        self.cjk = False
        self.ctl = None
        self.sp = 0.0        # 자간(HWPUNIT) - 글자 폭에 이미 포함
        self.em = 0.0        # 글리프 전진폭(em)
        self.base = w        # 자간을 뺀 폭


class Line:
    __slots__ = ("start", "end", "widths", "vertsize", "maxfont", "spacing", "pitch", "base", "forced", "last", "avail", "has_tab")


class Prep:
    __slots__ = ("P", "items", "head", "mark", "floats", "ctls", "left", "right", "indent", "prev", "next", "dry", "notes")


class Flow:
    """문단을 위에서 아래로 쌓는 영역.  쪽 본문(쪽 나눔 있음)과 셀·글상자(쪽 나눔 없음)에 공통으로 쓴다."""

    def __init__(self, R, x0, y0, w, bottom=INF, paginate=False):
        self.R = R
        self.x0 = x0
        self.y0 = y0
        self.w = w
        self.bottom = bottom
        self.paginate = paginate
        self.y = y0
        self.fresh = True
        self.ops = []
        self.behind = []
        self.front = []
        self.floats = []
        self.lines = []
        self.maxb = y0
        self.paper = None
        self.body = None
        self.page = None
        self.sec = None
        self.frames = []
        self.fi = 0
        self.page_no = 1
        self.auto_break = False
        self.hidden_empty = 0
        self.tab_default = 4000.0

    def slot(self, y, h):
        """y 에서 높이 h 인 줄이 들어갈 자리.  자리차지 개체는 건너뛰고, 어울림 개체는 폭을 줄인다."""
        x0, x1 = self.x0, self.x0 + self.w
        if not self.floats:
            return y, x0, x1
        for _ in range(50):
            moved = False
            for f in self.floats:
                fx0, fy0, fx1, fy1, wrap, side = f
                if fx1 <= x0 + EPS or fx0 >= x1 - EPS:
                    continue
                if y < fy1 - EPS and y + max(h, 1.0) > fy0 + EPS and wrap != "SQUARE":
                    y = fy1
                    moved = True
            if moved:
                continue
            xl, xr = x0, x1
            push = None
            for f in self.floats:
                fx0, fy0, fx1, fy1, wrap, side = f
                if wrap != "SQUARE" or fx1 <= xl + EPS or fx0 >= xr - EPS:
                    continue
                if y < fy1 - EPS and y + max(h, 1.0) > fy0 + EPS:
                    lsp, rsp = fx0 - xl, xr - fx1
                    if side == "LEFT_ONLY":
                        use_left = True
                    elif side == "RIGHT_ONLY":
                        use_left = False
                    else:
                        use_left = lsp >= rsp
                    if use_left:
                        xr = fx0
                    else:
                        xl = fx1
                    if xr - xl < 1500:
                        push = fy1 if push is None else max(push, fy1)
            if push is not None:
                y = push
                continue
            return y, xl, xr
        return y, x0, x1

    def content_height(self):
        return max(0.0, self.maxb - self.y0)

    def merged_ops(self):
        out = []
        for _, o in sorted(self.behind, key=lambda t: t[0]):
            out.extend(o)
        out.extend(self.ops)
        for _, o in sorted(self.front, key=lambda t: t[0]):
            out.extend(o)
        return out


def shift_ops(ops, dx, dy):
    """그리기 명령 목록을 (dx, dy) 만큼 옮긴 사본"""
    if not dx and not dy:
        return list(ops)
    out = []
    for o in ops:
        k = o[0]
        if k == "text":
            out.append((k, o[1] + dx, o[2] + dy) + o[3:])
        elif k in ("rect", "image", "ellipse", "clip"):
            out.append((k, o[1] + dx, o[2] + dy) + o[3:])
        elif k == "line":
            out.append((k, o[1] + dx, o[2] + dy, o[3] + dx, o[4] + dy) + o[5:])
        elif k == "poly":
            out.append((k, [(px + dx, py + dy) for px, py in o[1]]) + o[2:])
        elif k == "path":
            out.append((k, [(c[0],) + tuple((c[i] + dx) if i % 2 == 1 else (c[i] + dy) for i in range(1, len(c))) for c in o[1]]) + o[2:])
        elif k == "push":
            a, b, c, d, e, f = o[1]
            # 평행이동 T(dx,dy) 뒤에 원래 변환이 오도록: M' = T * M * T^-1
            e2 = e + dx - (a * dx + c * dy)
            f2 = f + dy - (b * dx + d * dy)
            out.append((k, (a, b, c, d, e2, f2)))
        else:
            out.append(o)
    return out


# 줄 머리 금칙(줄 처음에 올 수 없는 글자) / 줄 끝 금칙(줄 끝에 올 수 없는 글자)
NO_START = set(")]},.!?;:'\"\u3001\u3002\u2026\u2024\u00b7\u2027\u2015\u30fc\u300b\u300d\u300f\u3011\uff09\uff5d\u3015\u3009\uff1e\u226b"
               "\uff3d\ufe5e\u301e\u2019\u201d\uff0c\uff0e\uff01\uff1f\uff1b\uff1a%\u2030\u2103\u00b0\uff05\u318d")
NO_END = set("([{'\u300a\u300c\u300e\u3010\uff08\uff5b\u3014\u3008\uff1c\u226a\uff3b\u301d\u2018\u201c$\u20a9\u00a3\u20ac\u00a5\uff04\uffe5")

_E6 = 1e-6


def hancom_advance(em, size, ratio, spf, is_space):
    """한/글이 글자를 놓는 폭.  (자간 제외 폭, 자간) - 둘 다 HWPUNIT.

    한/글은 글자 전진폭을 1800dpi 장치 단위(= 4 HWPUNIT)의 정수로 정한다.
      ppem  = floor(글자 크기 / 4)
      폭    = 장평 100% 이면 round(em * ppem), 아니면 floor(em * ppem * 장평)
              (빈칸은 floor(em * ppem) 뒤에 장평을 곱해 반올림)
      자간  = round(자간% * 폭)   <- 글자 크기가 아니라 '그 글자의 폭'에 비례
    """
    ppem = math.floor(size / 4.0 + _E6)
    if ppem <= 0 or em <= 0:
        return 0.0, 0.0
    if is_space:
        u = math.floor(em * ppem + _E6)
        if abs(ratio - 1.0) > _E6:
            u = math.floor(u * ratio + 0.5 + _E6)
    elif abs(ratio - 1.0) <= _E6:
        u = math.floor(em * ppem + 0.5 + _E6)
    else:
        u = math.floor(em * ppem * ratio + _E6)
    s = spf * u
    su = math.copysign(math.floor(abs(s) + 0.5 + _E6), s) if s else 0.0
    if su < 0 and u + su < u * 0.5:
        su = -math.floor(u * 0.5)
    return u * 4.0, su * 4.0


def round4(v):
    """4 HWPUNIT 배수로 반올림 (0 에서 먼 쪽)"""
    return math.copysign(math.floor(abs(v) / 4.0 + 0.5) * 4.0, v) if v else 0.0


NUM_HANGUL = "가나다라마바사아자차카타파하"
NUM_JAMO = "ㄱㄴㄷㄹㅁㅂㅅㅇㅈㅊㅋㅌㅍㅎ"
NUM_HANJA = "一二三四五六七八九十"
NUM_HPHON = ["일", "이", "삼", "사", "오", "육", "칠", "팔", "구", "십"]


def _roman(n):
    if n <= 0 or n >= 4000:
        return str(n)
    out = ""
    for v, s in ((1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"), (50, "L"), (40, "XL"),
                 (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")):
        while n >= v:
            out += s
            n -= v
    return out


def format_number(n, fmt):
    fmt = (fmt or "DIGIT").upper()
    if fmt == "DIGIT":
        return str(n)
    if fmt == "CIRCLED_DIGIT":
        return chr(0x2460 + n - 1) if 1 <= n <= 20 else str(n)
    if fmt == "ROMAN_CAPITAL":
        return _roman(n)
    if fmt == "ROMAN_SMALL":
        return _roman(n).lower()
    if fmt in ("LATIN_CAPITAL", "LATIN_SMALL"):
        s, m = "", n
        while m > 0:
            m -= 1
            s = chr(ord("A") + m % 26) + s
            m //= 26
        return s if fmt == "LATIN_CAPITAL" else s.lower()
    if fmt == "CIRCLED_LATIN_CAPITAL":
        return chr(0x24B6 + n - 1) if 1 <= n <= 26 else str(n)
    if fmt == "CIRCLED_LATIN_SMALL":
        return chr(0x24D0 + n - 1) if 1 <= n <= 26 else str(n)
    if fmt == "HANGUL_SYLLABLE":
        return NUM_HANGUL[(n - 1) % 14] if n >= 1 else str(n)
    if fmt == "CIRCLED_HANGUL_SYLLABLE":
        return chr(0x326E + n - 1) if 1 <= n <= 14 else str(n)
    if fmt == "HANGUL_JAMO":
        return NUM_JAMO[(n - 1) % 14] if n >= 1 else str(n)
    if fmt == "CIRCLED_HANGUL_JAMO":
        return chr(0x3260 + n - 1) if 1 <= n <= 14 else str(n)
    if fmt == "HANGUL_PHONETIC":
        return NUM_HPHON[n - 1] if 1 <= n <= 10 else str(n)
    if fmt == "IDEOGRAPH":
        return NUM_HANJA[n - 1] if 1 <= n <= 10 else str(n)
    if fmt == "CIRCLED_IDEOGRAPH":
        return chr(0x3280 + n - 1) if 1 <= n <= 10 else str(n)
    return str(n)


OBJ_TAGS = {"tbl", "pic", "container", "rect", "ellipse", "arc", "polygon", "curve", "line", "connectLine",
            "equation", "ole", "textart", "chart", "video", "compose", "dutmal", "btn", "radioBtn", "checkBtn",
            "comboBox", "edit", "listBox", "scrollBar"}


# ----------------------------------------------------------------------------
# 글자·문단 조판
# ----------------------------------------------------------------------------
class TextLayout:
    """글자 모양 해석, 줄 나눔, 문단 쌓기"""

    # -- 글자 모양 -------------------------------------------------------
    def style(self, cpid, lang):
        key = (cpid, lang)
        st = self._styles.get(key)
        if st is not None:
            return st
        cp = self.doc.charpr.get(cpid) or self.doc.charpr.get("0") or next(iter(self.doc.charpr.values()))
        st = Style()
        st.cp = cp
        st.base = cp.height
        size = cp.height * cp.relsz.get(lang, 100.0) / 100.0
        off = size * cp.offset.get(lang, 0.0) / 100.0
        if cp.sup:
            off -= size * 0.33
            size *= 0.6
        elif cp.sub:
            off += size * 0.12
            size *= 0.6
        st.size = max(1.0, size)
        st.off = off
        st.ratio = max(0.1, cp.ratio.get(lang, 100.0) / 100.0)
        st.spf = cp.spacing.get(lang, 0.0) / 100.0
        st.color = cp.color
        st.ufs = cp.ufs
        name, subst = self.doc.fonts.get(lang, {}).get(cp.font.get(lang), ("", None))
        if not name:
            name, subst = self.doc.fonts["hangul"].get(cp.font.get("hangul"), ("", None))
        st.face, st.synth = self.fonts.resolve(name or "함초롬바탕", cp.bold, cp.italic, subst)
        st.ital = cp.italic and not (st.face is not None and st.face.italic)
        st.underline = cp.underline
        st.strike = cp.strike
        st.shade = cp.shade
        st.shadow = cp.shadow
        st.key = (st.face.uid if st.face is not None else None, round(st.size, 2), round(st.ratio, 4), st.color, st.synth, st.ital,
                  round(st.off, 2), st.underline, st.strike, st.shade, st.shadow)
        self._styles[key] = st
        return st

    def char_item(self, ch, cpid, st=None):
        cp = ord(ch)
        if ch == " " or cp == 0xA0:
            if st is None:
                st = self.style(cpid, "latin")
            it = Item("s" if ch == " " else "c", st, ch)
            face, em = self.fonts.glyph(st.face, 0x20)
            it.face = face
            it.em = em
            it.base, it.sp = hancom_advance(em if st.ufs else 0.5, st.size, st.ratio, st.spf, True)
            it.w = it.base + it.sp
            return it
        if st is None:
            st = self.style(cpid, lang_of(cp))
        it = Item("s" if cp == 0x3000 else "c", st, ch)
        face, em = self.fonts.glyph(st.face, cp)
        it.face = face
        it.em = em
        it.base, it.sp = hancom_advance(em, st.size, st.ratio, st.spf, cp == 0x3000)
        it.w = it.base + it.sp
        it.cjk = is_cjk(cp)
        return it

    def text_items(self, s, cpid, items):
        for ch in s:
            o = ord(ch)
            if o < 0x20:
                if ch == "\t":
                    items.append(Item("t", self.style(cpid, "latin")))
                continue
            if 0xFE00 <= o <= 0xFE0F or o == 0x200B or o == 0xFEFF or o == 0x200D:
                continue
            items.append(self.char_item(ch, cpid))

    def str_width(self, s, cpid):
        return sum(self.char_item(ch, cpid).w for ch in s)

    # -- 문단 준비 -------------------------------------------------------
    def prepare(self, p, flow):
        key = (id(p), self._vol)
        prep = self._prep.get(key)
        if prep is not None:
            return prep
        prep = Prep()
        P = self.doc.parapr.get(p.get("paraPrIDRef")) or self.doc.parapr.get("0") or next(iter(self.doc.parapr.values()))
        prep.P = P
        items = []
        prep.items = items
        prep.floats = []
        prep.ctls = []
        prep.notes = []
        prep.dry = {}
        last_cp = None
        first_cp = None
        for run in p:
            if run.tag != "run":
                continue
            cpid = run.get("charPrIDRef") or "0"
            last_cp = cpid
            if first_cp is None:
                first_cp = cpid
            for ch in run:
                t = ch.tag
                if t == "t":
                    self._t_items(ch, cpid, items)
                elif t == "secPr":
                    it = Item("a", self.style(cpid, "latin"))
                    it.ctl = ch
                    items.append(it)
                    prep.ctls.append(ch)
                elif t == "ctrl":
                    for c in ch:
                        self._ctrl(c, cpid, items, prep, flow)
                elif t in OBJ_TAGS:
                    self._obj_item(ch, cpid, items, prep)
        if last_cp is None:
            last_cp = "0"
        prep.mark = self.style(last_cp, "hangul")
        fs = self.style(first_cp or last_cp, "hangul")
        ch_w = fs.base / 200.0                            # 글자 단위 여백: 값 100 = 한 글자 = 글자 크기의 절반
        cu = P.char_unit
        prep.left = P.left + cu.get("left", 0.0) * ch_w
        prep.right = P.right + cu.get("right", 0.0) * ch_w
        prep.indent = P.indent + cu.get("indent", 0.0) * ch_w
        prep.prev = P.prev + cu.get("prev", 0.0) * ch_w
        prep.next = P.next + cu.get("next", 0.0) * ch_w
        prep.head = self._para_head(P, items, fs, flow)
        self._prep[key] = prep
        return prep

    def _t_items(self, t, cpid, items):
        if t.text:
            self.text_items(t.text, cpid, items)
        for sub in t:
            tag = sub.tag
            if tag == "tab":
                it = Item("t", self.style(cpid, "latin"))
                it.el = sub
                items.append(it)
            elif tag == "lineBreak":
                items.append(Item("b", self.style(cpid, "latin")))
            elif tag == "nbSpace":
                it = self.char_item(" ", cpid)
                it.k = "c"
                it.ch = " "
                items.append(it)
            elif tag == "fwSpace":
                it = self.char_item("　", cpid)
                items.append(it)
            elif tag == "hyphen":
                items.append(self.char_item("-", cpid))
            if sub.tail:
                self.text_items(sub.tail, cpid, items)

    def _ctrl(self, c, cpid, items, prep, flow):
        tag = c.tag
        st = self.style(cpid, "latin")
        if tag == "autoNum":
            s = self._auto_num(c, flow)
            if s:
                self.text_items(s, cpid, items)
            return
        if tag in ("footNote", "endNote"):
            kind = "footnote" if tag == "footNote" else "endnote"
            n = self.counters[kind]
            self.counters[kind] += 1
            c.set("_num", str(n))
            mark = format_number(n, "DIGIT") + ")"
            for ch in mark:
                items.append(self.char_item(ch, cpid, self._sup_style(self.style(cpid, "latin"))))
            prep.notes.append((kind, c, n))
            return
        if tag in ("fieldBegin", "fieldEnd", "bookmark", "indexmark", "hiddenComment"):
            return
        it = Item("a", st)
        it.ctl = c
        items.append(it)
        prep.ctls.append(c)

    def _sup_style(self, st):
        key = ("sup", id(st))
        s2 = self._styles.get(key)
        if s2 is None:
            s2 = Style()
            for k in Style.__slots__:
                setattr(s2, k, getattr(st, k))
            s2.off = st.off - st.size * 0.33
            s2.size = st.size * 0.6
            s2.key = ("sup",) + st.key
            self._styles[key] = s2
        return s2

    def _auto_num(self, c, flow):
        typ = (c.get("numType") or "PAGE").upper()
        fmt_el = c.find("autoNumFormat")
        fmt = fmt_el.get("type") if fmt_el is not None else "DIGIT"
        pre = (fmt_el.get("prefixChar") or "") if fmt_el is not None else ""
        suf = (fmt_el.get("suffixChar") or "") if fmt_el is not None else ""
        if typ == "PAGE":
            n = flow.page_no if flow is not None else 1
        elif typ == "TOTAL_PAGE":
            n = self.total_pages or len(self.pages) or 1
        elif typ in ("FOOTNOTE", "ENDNOTE"):
            n = self._note_num if self._note_num is not None else _i(c.get("num"), 1)
        else:
            key = {"PICTURE": "pic", "TABLE": "tbl", "EQUATION": "equation"}.get(typ, "pic")
            n = self.counters[key]
            self.counters[key] += 1
        return pre + format_number(n, fmt) + suf

    def _obj_item(self, el, cpid, items, prep):
        st = self.style(cpid, "latin")
        pos = el.find("pos")
        tac = pos is not None and pos.get("treatAsChar") == "1"
        if el.tag == "tbl":
            self.counters["tbl_seen"] = self.counters.get("tbl_seen", 0) + 1
        it = Item("o" if tac else "a", st)
        it.el = el
        if tac:
            w, h = self.obj_size(el)
            om = el.find("outMargin")
            ml, mr, mt, mb = (_f(om.get("left")), _f(om.get("right")), _f(om.get("top")), _f(om.get("bottom"))) if om is not None else (0, 0, 0, 0)
            it.om = (ml, mr, mt, mb)
            it.w = w + ml + mr
            it.h = h + mt + mb
        else:
            prep.floats.append(it)
        items.append(it)

    def _para_head(self, P, items, fs, flow):
        ht = P.head_type.upper()
        if ht not in ("BULLET", "NUMBER", "OUTLINE"):
            return None
        head = {"w": 0.0, "gap": 0.0, "auto": False, "img": None, "items": [], "st": fs}
        if ht == "BULLET":
            b = self.doc.bullet.get(P.head_id)
            if not b:
                return None
            ha = b["head"]
            text = b["char"]
        else:
            nid = P.head_id
            if ht == "OUTLINE" and flow is not None and flow.sec is not None:
                nid = flow.sec.get("outline") or nid
            nb = self.doc.numbering.get(nid) or self.doc.numbering.get("1")
            if not nb:
                return None
            start, levels = nb
            lv = P.head_level + 1
            if lv not in levels:
                return None
            ha, fmt = levels[lv]
            cnt = self._numstate.setdefault(nid, {})
            cnt[lv] = cnt.get(lv, _i(ha.get("start"), 1) - 1) + 1
            for k in [k for k in cnt if k > lv]:
                del cnt[k]

            def rep(m):
                k = _i(m.group(1))
                a = levels.get(k, (ha, ""))[0]
                return format_number(cnt.get(k, _i(a.get("start"), 1)), a.get("numFormat"))
            text = re.sub(r"\^(\d+)", rep, fmt or "")
            b = {"img": None}
        cpref = ha.get("charPrIDRef")
        st = fs
        cpid = fs.cp.id
        if cpref and cpref in self.doc.charpr and cpref != "4294967295":
            cpid = cpref
            st = self.style(cpid, "hangul")
        head["st"] = st
        if b.get("img"):
            head["img"] = b["img"]
            head["w"] = st.size
        else:
            hi = []
            self.text_items(text, cpid, hi)
            head["items"] = hi
            head["w"] = sum(i.w for i in hi)
        head["w"] += _f(ha.get("widthAdjust"))
        to = _f(ha.get("textOffset"))
        head["gap"] = st.size * to / 100.0 if (ha.get("textOffsetType") or "PERCENT").upper() == "PERCENT" else to
        head["auto"] = ha.get("autoIndent") == "1"
        return head

    # -- 줄 나눔 ---------------------------------------------------------
    def _can_break(self, a, b, P):
        """요소 a 와 b 사이에서 줄을 나눌 수 있는가"""
        ka, kb = a.k, b.k
        if kb == "s" or kb == "b":
            return False
        if ka == "s" or ka == "o" or kb == "o" or ka == "t":
            return True
        if ka == "a" or kb == "a" or kb == "t":
            return False
        ca, cb = a.ch, b.ch
        if cb in NO_START or ca in NO_END or ca == "\u00a0" or cb == "\u00a0":
            return False
        if a.cjk and b.cjk:
            return P.brk_nonlatin == "KEEP_WORD"          # HWPX 의 KEEP_WORD = 글자 단위, BREAK_WORD = 어절 단위
        if not a.cjk and not b.cjk:
            return P.brk_latin == "BREAK_WORD"            # 영어는 KEEP_WORD = 단어 단위, BREAK_WORD = 글자 단위
        return P.brk_nonlatin == "KEEP_WORD"

    def _tab_stop(self, items, i, x, P, right_edge, flow, hang_x):
        """탭 뒤의 x 위치(영역 왼쪽 기준)와 채움선 종류"""
        auto_l, auto_r, stops = self.doc.tabpr.get(P.tab, (False, False, []))
        cand = list(stops)
        if auto_l and hang_x > x + EPS:
            cand.append((hang_x, "LEFT", "NONE"))
        if auto_r:
            cand.append((right_edge, "RIGHT", "NONE"))
        cand.sort()
        for pos, typ, leader in cand:
            if pos > x + EPS:
                if typ in ("RIGHT", "CENTER", "DECIMAL"):
                    w = 0.0
                    for j in range(i + 1, len(items)):
                        it = items[j]
                        if it.k in ("t", "b"):
                            break
                        if typ == "DECIMAL" and it.k == "c" and it.ch == ".":
                            break
                        w += it.w
                    nx = pos - (w / 2.0 if typ == "CENTER" else w)
                    return max(x, nx), leader
                return pos, leader
        d = flow.tab_default if flow is not None and flow.tab_default > 0 else 4000.0
        return (math.floor((x + EPS) / d) + 1) * d, "NONE"

    def break_line(self, items, start, avail, P, x_org, right_edge, flow, hang_x, mark):
        """items[start:] 에서 한 줄을 잘라 Line 을 돌려준다.

        들어가는지 판정(한/글 실측 규칙):
          1) 자연폭으로 들어가면 넣는다.
          2) 넘치면 줄 안 빈칸을 '공백 최소값'만큼 줄였을 때 들어가야 한다.
          3) 단, 빈칸 뒤에서 새 낱말을 시작하는 글자는 그 빈칸 앞까지가 이미 자연폭으로 꽉 찼으면 넣지 않는다.
        """
        n = len(items)
        i = start
        x = 0.0
        save = 0.0
        gap_before = None
        seen_ink = False
        widths = []
        cond = P.condense
        last_break = None
        forced = False
        has_tab = False
        while i < n:
            it = items[i]
            k = it.k
            if k == "b":
                widths.append(0.0)
                i += 1
                forced = True
                break
            if k == "s":
                if gap_before is None:
                    gap_before = x
                x += it.w
                if seen_ink and cond > 0:
                    save += math.floor(it.base * cond / 100.0)
                widths.append(it.w)
                i += 1
                if i < n and items[i].k not in ("s", "b"):
                    last_break = i
                continue
            if k == "t":
                nx, leader = self._tab_stop(items, i, x_org + x, P, right_edge, flow, hang_x)
                w = max(0.0, nx - (x_org + x))
                it.ch = leader
                has_tab = True
            else:
                w = it.w
            if i > start and k not in ("a", "t"):
                cand = x + w - (it.sp if k == "c" else 0.0)       # 맞춤 판정에서는 후보 글자 뒤의 자간을 뺀다
                if cand > avail + 0.5:
                    fits = cand - save <= avail + 0.5
                    if fits and gap_before is not None and gap_before >= avail - 0.5:
                        fits = False
                    if not fits:
                        cut = last_break if last_break is not None else i
                        del widths[cut - start:]
                        i = cut
                        break
            x += w
            widths.append(w)
            i += 1
            if k != "a":
                seen_ink = True
                gap_before = None
            if i < n and self._can_break(it, items[i], P):
                last_break = i
        ln = Line()
        ln.start = start
        ln.end = i
        ln.widths = widths
        ln.forced = forced
        ln.last = i >= n
        ln.avail = avail
        ln.has_tab = has_tab
        mf = 0.0
        oh = 0.0
        fh = 0.0                                          # 글꼴 고유 줄 높이(MS Word 호환/글꼴에 어울리는 줄 높이)
        fa = 0.0
        font_lh = P.font_lh or self.doc.word_compat
        for j in range(start, i):
            it = items[j]
            if it.k == "o":
                if it.h > oh:
                    oh = it.h
                if it.st.base > mf:
                    mf = it.st.base
            elif it.st is not None:
                if it.st.size > mf:
                    mf = it.st.size
                if font_lh and it.face is not None:
                    a, d = it.face.vmetrics()
                    if (a + d) * it.st.size > fh:
                        fh, fa = (a + d) * it.st.size, a * it.st.size
        if mf <= 0.0 or i >= n:                           # 문단 끝 부호(마지막 글자 모양)도 마지막 줄 높이에 든다
            mf = max(mf, mark.size)
            if font_lh and mark.face is not None:
                a, d = mark.face.vmetrics()
                if (a + d) * mark.size > fh:
                    fh, fa = (a + d) * mark.size, a * mark.size
        ln.maxfont = mf
        if font_lh and fh > 0:
            mf = round4(fh)
            ln.vertsize = max(mf, oh)
            ln.base = math.floor(fa + 0.5) if oh <= mf else math.floor(0.85 * ln.vertsize + 0.5)
        else:
            ln.vertsize = max(mf, oh)
            ln.base = math.floor(0.85 * ln.vertsize + 0.5)
        t = P.ls_type
        v = P.ls_val
        if t == "PERCENT":
            ln.spacing = round4(mf * (v - 100.0) / 100.0)
        elif t == "BETWEEN_LINES":
            ln.spacing = v
        else:                                             # FIXED / AT_LEAST: 줄 높이가 값보다 작을 때만 채운다
            ln.spacing = max(0.0, v - ln.vertsize)
        ln.pitch = ln.vertsize + ln.spacing
        return ln

    def line_geometry(self, items, ln, P):
        """줄 안 요소들의 x 좌표(줄 시작 기준)와 폭.  (seg, xs, ws, m) - m 은 끝 빈칸을 뺀 요소 수"""
        seg = items[ln.start:ln.end]
        ws = list(ln.widths) + [0.0] * (len(seg) - len(ln.widths))
        m = len(seg)
        while m > 0 and seg[m - 1].k in ("s", "b"):
            m -= 1
        tail = seg[m - 1].sp if (m > 0 and seg[m - 1].k == "c") else 0.0
        content = sum(ws[:m]) - tail
        lead = 0
        while lead < m and seg[lead].k in ("s", "a"):
            lead += 1
        sp_idx = [j for j in range(lead, m) if seg[j].k == "s"]
        slack = ln.avail - content
        align = P.align.upper()
        x0 = 0.0
        if slack < -0.5:
            if sp_idx and P.condense > 0:                 # 공백 최소값: 넘친 만큼 빈칸을 고르게 줄인다
                allow = [math.floor(seg[j].base * P.condense / 100.0) for j in sp_idx]
                budget = sum(allow)
                if budget > 0:
                    share = min(1.0, -slack / budget)
                    for j, a in zip(sp_idx, allow):
                        ws[j] -= a * share
        elif slack > 0.5:
            last_tab = max([j for j in range(m) if seg[j].k == "t"] or [-1])
            jus_sp = [j for j in sp_idx if j > last_tab]
            if align == "RIGHT":
                x0 = slack
            elif align == "CENTER":
                x0 = slack / 2.0
            elif align in ("JUSTIFY", "DISTRIBUTE_SPACE") and (align == "DISTRIBUTE_SPACE" or not (ln.last or ln.forced)):
                if jus_sp:
                    add = slack / len(jus_sp)
                    for j in jus_sp:
                        ws[j] += add
                else:
                    gaps = [j for j in range(max(lead, last_tab + 1), m - 1) if seg[j].k == "c" and seg[j + 1].k == "c"]
                    if gaps and slack < ln.avail * 0.25:
                        add = slack / len(gaps)
                        for j in gaps:
                            ws[j] += add
            elif align == "DISTRIBUTE":
                gaps = [j for j in range(lead, m - 1) if seg[j].k in ("c", "s")]
                if gaps:
                    add = slack / len(gaps)
                    for j in gaps:
                        ws[j] += add
        xs = []
        x = x0
        for j in range(len(seg)):
            xs.append(x)
            x += ws[j]
        return seg, xs, ws, m

    def dry_lines(self, prep, width, flow):
        """쪽 나눔 판단용: 폭 width 에서 문단의 줄 높이 목록 [(vertsize, pitch)]"""
        key = round(width)
        got = prep.dry.get(key)
        if got is not None:
            return got
        P = prep.P
        items = prep.items
        first_x, other_x = self._indents(prep)
        out = []
        idx = 0
        first = True
        guard = 0
        while True:
            xs = first_x if first else other_x
            avail = math.floor(max(100.0, width - prep.right - xs) / 4.0) * 4.0
            ln = self.break_line(items, idx, avail, P, xs, width - prep.right, flow, other_x, prep.mark)
            out.append((ln.vertsize, ln.pitch))
            nxt = ln.end if ln.end > idx else idx + 1
            idx = nxt
            first = False
            guard += 1
            if idx >= len(items) or guard > 5000:
                break
        prep.dry[key] = out
        return out

    def _indents(self, prep):
        """(첫 줄 시작 x, 나머지 줄 시작 x) - 영역 왼쪽 기준"""
        L = prep.left
        ind = prep.indent
        first = L + max(ind, 0.0)
        other = L + max(-ind, 0.0)
        hd = prep.head
        if hd is not None:
            body = first + hd["w"] + hd["gap"]
            if hd["auto"]:
                other = body
            first = body
        return first, other

    # -- 문단 배치 -------------------------------------------------------
    def place_para(self, flow, p, following=()):
        prep = self.prepare(p, flow)
        P = prep.P
        if flow.paginate:
            if p.get("pageBreak") == "1" or P.pb_before:
                if not self._page_is_fresh(flow):
                    self.new_page(flow)
            elif p.get("columnBreak") == "1" and not flow.fresh:
                self.next_frame(flow)
            # 쪽 맨 위의 빈 줄 감추기
            if (flow.auto_break and flow.fresh and flow.hidden_empty < 2 and not prep.items
                    and flow.sec is not None and flow.sec.get("hide_empty")):
                flow.hidden_empty += 1
                return
            if not flow.fresh:
                need = self._need_height(prep, flow, following)
                if flow.y + prep.prev + need > flow.bottom + EPS:
                    self.next_frame(flow, auto=True)
        self.apply_controls(flow, prep)
        y = flow.y + prep.prev
        para_top = y
        blocks = []
        for it in prep.floats:
            try:
                r = self.place_float(flow, it, para_top, prep)
                if r is not None:
                    blocks.append(r)
            except Exception as e:                       # 개체 하나 때문에 전체가 멈추지 않게
                self.warns.add("float:" + it.el.tag, "개체(%s) 배치 실패: %s" % (it.el.tag, e))
        if blocks:
            y = max(y, max(blocks))
        items = prep.items
        n = len(items)
        idx = 0
        first = True
        first_x, other_x = self._indents(prep)
        seg_i0 = len(flow.ops)
        seg_y0 = None
        seg_y1 = None
        bf = self.doc.borderfill.get(P.bfid) if P.bfid else None
        has_border = bf is not None and (bf["fill"] is not None or bf["l"] or bf["r"] or bf["t"] or bf["b"])
        guard = 0
        while True:
            guard += 1
            est = prep.mark.size
            ln = None
            for _ in range(3):
                ys, xl, xr = flow.slot(y, est)
                xoff = (first_x if first else other_x)
                xs = xl + xoff
                right = xr - prep.right
                avail = math.floor(max(100.0, right - xs) / 4.0) * 4.0
                ln = self.break_line(items, idx, avail, P, xs - flow.x0, right - flow.x0, flow, other_x, prep.mark)
                if ln.vertsize <= est + EPS:
                    break
                est = ln.vertsize
            y = ys
            if flow.paginate and y + ln.vertsize > flow.bottom + EPS and not flow.fresh and guard < 4000:
                if has_border and seg_y0 is not None:
                    self._para_border(flow, bf, P, prep, seg_i0, seg_y0, seg_y1)
                self.next_frame(flow, auto=True)
                y = flow.y
                seg_i0 = len(flow.ops)
                seg_y0 = seg_y1 = None
                continue
            if flow.paginate and y + ln.vertsize > flow.bottom + 4.0 and flow.page is not None:
                self.warns.add("overflow:%d" % flow.page.index,
                               "%d쪽: 내용이 본문 영역 아래로 %.0fpt 넘칩니다 (한 쪽보다 큰 '글자처럼 취급' 표·개체는 나눌 수 없습니다)"
                               % (flow.page.index + 1, (y + ln.vertsize - flow.bottom) / 100.0))
            i0 = len(flow.ops)
            self.emit_line(flow, items, ln, xs, y, P, prep, first)
            flow.lines.append((y, ln.vertsize, i0, len(flow.ops)))
            flow.fresh = False
            flow.auto_break = False
            if seg_y0 is None:
                seg_y0 = y
            seg_y1 = y + ln.vertsize
            if y + ln.vertsize > flow.maxb:
                flow.maxb = y + ln.vertsize
            if first:
                for note in prep.notes:
                    self.add_note(flow, note)
            y += ln.pitch
            idx = ln.end if ln.end > idx else idx + 1
            first = False
            if idx >= n or guard > 20000:
                break
        if has_border and seg_y0 is not None:
            self._para_border(flow, bf, P, prep, seg_i0, seg_y0, seg_y1)
        flow.y = y + prep.next

    def _para_border(self, flow, bf, P, prep, i0, y0, y1):
        ol, orr, ot, ob = P.boff
        if P.bignore:
            xa, xb = flow.x0 - ol, flow.x0 + flow.w + orr
        else:
            xa, xb = flow.x0 + prep.left - ol, flow.x0 + flow.w - prep.right + orr
        ops = []
        self.draw_borderfill(ops, bf, xa, y0 - ot, xb - xa, (y1 - y0) + ot + ob)
        flow.ops[i0:i0] = ops

    def _need_height(self, prep, flow, following):
        """이 문단을 현재 쪽에서 시작하려면 최소한 필요한 높이"""
        P = prep.P
        dl = self.dry_lines(prep, flow.w, flow)
        if P.keep_lines:
            need = sum(pp for _, pp in dl[:-1]) + dl[-1][0]
        elif P.widow and len(dl) >= 2:
            need = dl[0][1] + dl[1][0] if len(dl) > 2 else dl[0][1] + dl[1][0]
        else:
            need = dl[0][0]
        fl = 0.0
        for it in prep.floats:
            el = it.el
            pos = el.find("pos")
            wrap = (el.get("textWrap") or "").upper()
            if pos is None or (pos.get("vertRelTo") or "").upper() != "PARA" or wrap not in ("TOP_AND_BOTTOM", "SQUARE"):
                continue
            if el.tag == "tbl" and wrap == "TOP_AND_BOTTOM" and flow.paginate:
                tb = self.table_box(el)
                h = tb.first_part_height()
            else:
                h = self.obj_size(el)[1]
            fl = max(fl, _f(pos.get("vertOffset")) + h)
        if fl > 0:
            need = max(need, fl) if fl < (flow.bottom - flow.y0) else need
        if P.keep_next and following:
            total = sum(pp for _, pp in dl)
            depth = 0
            for nxt in following:
                depth += 1
                if nxt is None or nxt.tag != "p" or nxt.get("pageBreak") == "1":
                    break
                np_ = self.prepare(nxt, flow)
                ndl = self.dry_lines(np_, flow.w, flow)
                gap = prep.next + np_.prev
                if np_.P.keep_next and depth < 3:
                    total += gap + sum(pp for _, pp in ndl)
                    prep = np_
                    continue
                cand = total + gap + ndl[0][0]
                if cand < (flow.bottom - flow.y0) * 0.9:
                    need = max(need, cand)
                break
        return need

    # -- 한 줄 그리기 ----------------------------------------------------
    def emit_line(self, flow, items, ln, xs0, y, P, prep, first):
        ops = flow.ops
        seg, xs, ws, m = self.line_geometry(items, ln, P)
        valign = P.valign.upper()
        vs = ln.vertsize
        base_y = y + ln.base
        # 문단 머리(글머리표·번호)
        hd = prep.head
        if first and hd is not None:
            hx = xs0 - hd["gap"] - hd["w"]
            st = hd["st"]
            if hd["img"]:
                path = self.doc.bin_path(hd["img"])
                if path:
                    top = y + ln.base - 0.85 * st.size
                    ops.append(("image", hx, top, st.size, st.size, path, None, 1.0))
            else:
                x = hx
                run = []
                for hi in hd["items"]:
                    run.append((hi, x))
                    x += hi.w
                self._emit_text_runs(ops, [(hi, hx_) for hi, hx_ in run], [hi.w for hi, _ in run], y, vs, ln, valign, 0.0)
        # 본문 요소
        pairs = []
        wlist = []
        for j in range(m):
            it = seg[j]
            k = it.k
            if k in ("c", "s"):
                pairs.append((it, xs0 + xs[j]))
                wlist.append(ws[j])
                continue
            if pairs:
                self._emit_text_runs(ops, pairs, wlist, y, vs, ln, valign, 0.0)
                pairs, wlist = [], []
            if k == "o":
                ml, mr, mt, mb = it.om
                oy = y + vs - it.h if it.h >= ln.maxfont else base_y - it.h
                try:
                    self.draw_object(it.el, xs0 + xs[j] + ml, oy + mt, ops, flow)
                except Exception as e:
                    self.warns.add("obj:" + it.el.tag, "개체(%s) 그리기 실패: %s" % (it.el.tag, e))
            elif k == "t" and it.ch and it.ch != "NONE" and ws[j] > 300:
                st = it.st
                ly = base_y - st.size * 0.05
                dash = {"DOT": (60, 180), "DASH": (300, 150), "DASH_DOT": (300, 120, 60, 120), "LONG_DASH": (500, 200)}.get(it.ch)
                ops.append(("line", xs0 + xs[j] + 100, ly, xs0 + xs[j] + ws[j] - 100, ly, st.color, 40.0, dash))
        if pairs:
            self._emit_text_runs(ops, pairs, wlist, y, vs, ln, valign, 0.0)

    def _emit_text_runs(self, ops, pairs, wlist, y, vs, ln, valign, extra):
        """(Item, x) 목록을 같은 모양끼리 묶어 text 명령으로 내보낸다."""
        cur = None           # [x, y, 글자들, st, face, 자간, 예상 펜 위치, 낱말 간격]
        deco = None          # 밑줄/취소선/음영 구간 [st, x0, x1, by, top]

        def flush():
            nonlocal cur
            if cur is not None and cur[2].strip():
                st = cur[3]
                tw = cur[7] or 0.0
                if st.shadow is not None:
                    sc, ox, oy = st.shadow
                    ops.append(("text", cur[0] + st.size * ox / 100.0, cur[1] + st.size * oy / 100.0, cur[2], cur[4], st.size,
                                st.ratio, cur[5], sc, st.synth, st.ital, tw))
                ops.append(("text", cur[0], cur[1], cur[2], cur[4], st.size, st.ratio, cur[5], st.color, st.synth, st.ital, tw))
            cur = None

        def flush_deco():
            nonlocal deco
            if deco is not None:
                st, x0, x1, by, top = deco
                if st.shade is not None:
                    ops.insert(deco_base[0], ("rect", x0, top, x1 - x0, st.size * 1.0, {"t": "color", "color": st.shade, "op": 1.0}, None, 0.0))
                if st.underline is not None:
                    typ, shape, col = st.underline
                    uy = by + st.size * 0.12 if typ == "BOTTOM" else (by - st.size * 0.3 if typ == "CENTER" else by - st.size * 0.88)
                    lw = max(30.0, st.size * 0.05)
                    dash = {"DASH": (300, 150), "DOT": (60, 120), "DASH_DOT": (300, 120, 60, 120), "LONG_DASH": (500, 200)}.get(shape)
                    ops.append(("line", x0, uy, x1, uy, col or st.color, lw, dash))
                    if shape in ("DOUBLE_SLIM", "DOUBLEWAVE"):
                        ops.append(("line", x0, uy + lw * 2.2, x1, uy + lw * 2.2, col or st.color, lw, dash))
                if st.strike is not None:
                    shape, col = st.strike
                    sy = by - st.size * 0.3
                    ops.append(("line", x0, sy, x1, sy, col or st.color, max(30.0, st.size * 0.05), None))
            deco = None

        deco_base = [len(ops)]
        for (it, x), w in zip(pairs, wlist):
            st = it.st
            if valign == "CENTER":
                by = y + (vs - st.size) / 2.0 + 0.85 * st.size + st.off
            elif valign == "TOP":
                by = y + 0.85 * st.size + st.off
            elif valign == "BOTTOM":
                by = y + (vs - st.size) + 0.85 * st.size + st.off
            else:
                by = y + ln.base + st.off
            if st.underline is not None or st.strike is not None or st.shade is not None:
                if deco is not None and deco[0].key == st.key and abs(deco[2] - x) < 2.0:
                    deco[2] = x + w
                else:
                    flush_deco()
                    deco = [st, x, x + w, by, by - 0.85 * st.size]
            else:
                flush_deco()
            nat = it.em * st.size * st.ratio              # PDF 가 글리프만으로 전진하는 폭
            same = (cur is not None and cur[3].key == st.key and cur[4] is it.face and abs(cur[1] - by) < 0.01
                    and abs(cur[6] - x) <= 6.0)
            if it.k == "s":
                if same:
                    need = w - nat - cur[5]               # 이 빈칸에 필요한 낱말 간격(Tw)
                    if cur[7] is None:
                        cur[7] = need
                    cur[2] += " "
                    if abs(cur[7] - need) <= 4.0:
                        cur[6] += nat + cur[5] + cur[7]
                        continue
                flush()
                continue
            if same:
                cur[2] += it.ch
                cur[6] += nat + cur[5]
            else:
                flush()
                cur = [x, by, it.ch, st, it.face, w - nat, x + w, None]
        flush()
        flush_deco()


# ----------------------------------------------------------------------------
# 개체(도형·그림·묶음·표)
# ----------------------------------------------------------------------------
def mat_mul(m1, m2):
    """m1 ∘ m2 (m2 를 먼저 적용).  행렬 (a, b, c, d, e, f): x' = a x + c y + e, y' = b x + d y + f"""
    a1, b1, c1, d1, e1, f1 = m1
    a2, b2, c2, d2, e2, f2 = m2
    return (a1 * a2 + c1 * b2, b1 * a2 + d1 * b2, a1 * c2 + c1 * d2, b1 * c2 + d1 * d2,
            a1 * e2 + c1 * f2 + e1, b1 * e2 + d1 * f2 + f1)


def mat_pt(m, x, y):
    return (m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5])


def _hmat(e):
    """hc:transMatrix / scaMatrix / rotMatrix -> 행렬"""
    return (_f(e.get("e1"), 1), _f(e.get("e4")), _f(e.get("e2")), _f(e.get("e5"), 1), _f(e.get("e3")), _f(e.get("e6")))


DASHES = {"DASH": (300, 150), "DOT": (60, 120), "DASH_DOT": (300, 120, 60, 120), "DASH_DOT_DOT": (300, 120, 60, 120, 60, 120),
          "LONG_DASH": (500, 200), "CIRCLE": (40, 140)}


class Blk:
    __slots__ = ("ops", "main", "h", "lines", "pre")


class Cell:
    __slots__ = ("r", "c", "rs", "cs", "dw", "dh", "ml", "mr", "mt", "mb", "bf", "valign", "sub", "x", "w", "blk", "need", "header")


class TableBox:
    """표 한 개의 조판 결과"""

    def __init__(self, R, el):
        self.R = R
        self.el = el
        sz = el.find("sz")
        self.decl_w = _f(sz.get("width")) if sz is not None else 0.0
        im = el.find("inMargin")
        dm = (_f(im.get("left")), _f(im.get("right")), _f(im.get("top")), _f(im.get("bottom"))) if im is not None else (141.0, 141.0, 141.0, 141.0)
        self.bf = R.doc.borderfill.get(el.get("borderFillIDRef"))
        self.page_break = (el.get("pageBreak") or "CELL").upper()
        self.repeat = el.get("repeatHeader") == "1"
        cells = []
        for ri, tr in enumerate(el.findall("tr")):
            ci = 0
            for tc in tr.findall("tc"):
                c = Cell()
                ad, sp, cz, cm = tc.find("cellAddr"), tc.find("cellSpan"), tc.find("cellSz"), tc.find("cellMargin")
                c.c = _i(ad.get("colAddr"), ci) if ad is not None else ci
                c.r = _i(ad.get("rowAddr"), ri) if ad is not None else ri
                c.cs = max(1, _i(sp.get("colSpan"), 1)) if sp is not None else 1
                c.rs = max(1, _i(sp.get("rowSpan"), 1)) if sp is not None else 1
                c.dw = _f(cz.get("width")) if cz is not None else 0.0
                c.dh = _f(cz.get("height")) if cz is not None else 0.0
                if tc.get("hasMargin") == "1" and cm is not None:
                    c.ml, c.mr, c.mt, c.mb = _f(cm.get("left")), _f(cm.get("right")), _f(cm.get("top")), _f(cm.get("bottom"))
                else:
                    c.ml, c.mr, c.mt, c.mb = dm
                c.bf = R.doc.borderfill.get(tc.get("borderFillIDRef"))
                c.sub = tc.find("subList")
                c.valign = ((c.sub.get("vertAlign") if c.sub is not None else "CENTER") or "CENTER").upper()
                c.header = tc.get("header") == "1"
                cells.append(c)
                ci = c.c + c.cs
        self.cells = cells
        ncol = max([c.c + c.cs for c in cells] + [_i(el.get("colCnt"), 1)])
        nrow = max([c.r + c.rs for c in cells] + [_i(el.get("rowCnt"), 1)])
        colw = [0.0] * ncol
        for c in cells:
            if c.cs == 1 and c.dw > colw[c.c]:
                colw[c.c] = c.dw
        for c in sorted(cells, key=lambda c: c.cs):
            if c.cs > 1:
                cur = sum(colw[c.c:c.c + c.cs])
                if cur < c.dw - 1:
                    tg = [k for k in range(c.c, c.c + c.cs) if colw[k] <= 0] or [c.c + c.cs - 1]
                    for k in tg:
                        colw[k] += (c.dw - cur) / len(tg)
        zeros = [k for k in range(ncol) if colw[k] <= 0]
        if zeros:
            left = max(0.0, self.decl_w - sum(colw))
            for k in zeros:
                colw[k] = left / len(zeros) if left > 0 else 1000.0
        self.colx = [0.0]
        for wv in colw:
            self.colx.append(self.colx[-1] + wv)
        for c in cells:
            c.x = self.colx[c.c]
            c.w = self.colx[min(ncol, c.c + c.cs)] - c.x
            c.blk = R.layout_block(c.sub, max(100.0, c.w - c.ml - c.mr))
            c.need = c.blk.h + c.mt + c.mb
        rowh = [0.0] * nrow
        for c in cells:
            if c.rs == 1:
                rowh[c.r] = max(rowh[c.r], c.dh, c.need)
        for c in cells:
            if c.rs > 1:
                cur = sum(rowh[c.r:c.r + c.rs])
                need = max(c.dh, c.need)
                if cur < need:
                    rowh[min(nrow - 1, c.r + c.rs - 1)] += need - cur
        self.rowh = rowh
        self.rowy = [0.0]
        for hv in rowh:
            self.rowy.append(self.rowy[-1] + hv)
        self.w = self.colx[-1]
        self.h = self.rowy[-1]
        self.nrow = nrow
        hr = 0
        if self.repeat:
            while hr < nrow and any(c.header for c in cells if c.r == hr):
                hr += 1
            if hr >= nrow:
                hr = 0
        self.hdr_rows = hr
        # 줄 사이에서 자를 수 있는 행 경계 (병합 셀 한가운데는 불가)
        self.safe = [True] * (nrow + 1)
        for c in cells:
            for k in range(c.r + 1, c.r + c.rs):
                if k <= nrow:
                    self.safe[k] = False

    def first_part_height(self):
        h = self.rowy[self.hdr_rows] if self.hdr_rows else 0.0
        r = self.hdr_rows if self.hdr_rows < self.nrow else 0
        if self.page_break == "CELL":
            fl = 0.0
            for c in self.cells:
                if c.r == r and c.blk.lines:
                    y0, h0 = c.blk.lines[0][0], c.blk.lines[0][1]
                    fl = max(fl, y0 + h0 + c.mt + c.mb)
            return h + (fl or self.rowh[r])
        return h + self.rowh[r]

    def emit(self, ops, x, y, r0=0, r1=None):
        R = self.R
        if r1 is None:
            r1 = self.nrow
        if r1 <= r0:
            return
        ytop = self.rowy[r0]
        ybot = self.rowy[r1]
        if self.bf is not None and self.bf["fill"] is not None:
            R.draw_fill(ops, self.bf["fill"], x, y, self.w, ybot - ytop)
        vis = []
        for c in self.cells:
            a, b = max(c.r, r0), min(c.r + c.rs, r1)
            if a >= b:
                continue
            cy0 = y + self.rowy[a] - ytop
            cy1 = y + self.rowy[b] - ytop
            vis.append((c, x + c.x, cy0, c.w, cy1 - cy0))
        for c, cx, cy, cw, ch in vis:
            if c.bf is not None and c.bf["fill"] is not None:
                R.draw_fill(ops, c.bf["fill"], cx, cy, cw, ch)
        for c, cx, cy, cw, ch in vis:
            if c.r < r0:
                continue
            full_h = self.rowy[min(self.nrow, c.r + c.rs)] - self.rowy[c.r]
            free = full_h - c.mt - c.mb - c.blk.h
            dy = 0.0
            if free > 0:
                dy = free / 2.0 if c.valign == "CENTER" else (free if c.valign == "BOTTOM" else 0.0)
            ops.extend(shift_ops(c.blk.ops, cx + c.ml, cy + c.mt + dy))
        for c, cx, cy, cw, ch in vis:
            if c.bf is not None:
                R.draw_borders(ops, c.bf, cx, cy, cw, ch)

    def emit_row_part(self, ops, x, y, r, avail, state):
        """행 r 을 셀 안의 줄 경계에서 잘라 그린다.  (그린 높이, 끝났는지, 다음 state)"""
        R = self.R
        cells = [c for c in self.cells if c.r == r]
        new_state = {}
        parts = []
        done = True
        used = 0.0
        for c in cells:
            lines = c.blk.lines
            k0 = state.get(id(c), 0)
            base = lines[k0][0] if k0 < len(lines) else 0.0
            if k0 == 0:
                base = 0.0
            room = avail - c.mt - c.mb
            k1 = k0
            while k1 < len(lines) and lines[k1][0] + lines[k1][1] - base <= room + EPS:
                k1 += 1
            if k1 == k0 and k0 < len(lines) and not state:
                return 0.0, False, state                 # 첫 줄도 안 들어감 -> 호출 쪽에서 다음 쪽으로
            if k1 == k0 and k0 < len(lines):
                k1 = k0 + 1                               # 새 쪽에서도 안 들어가면 한 줄은 강제로
            main = c.blk.main
            i0 = lines[k0][2] if (k0 < len(lines) and k0 > 0) else (len(main) if k0 >= len(lines) and k0 > 0 else 0)
            i1 = lines[k1][2] if k1 < len(lines) else len(main)
            sub = main[i0:i1]
            if k0 == 0:
                sub = list(c.blk.pre) + sub
            part_h = (lines[k1 - 1][0] + lines[k1 - 1][1] - base) if k1 > k0 else 0.0
            parts.append((c, sub, base, part_h))
            new_state[id(c)] = k1
            if k1 < len(lines):
                done = False
            used = max(used, part_h + c.mt + c.mb)
        h = avail if not done else max(used, 0.0)
        if done and not state:
            h = max(h, self.rowh[r])
        for c, sub, base, part_h in parts:
            cx = x + c.x
            if c.bf is not None and c.bf["fill"] is not None:
                R.draw_fill(ops, c.bf["fill"], cx, y, c.w, h)
        for c, sub, base, part_h in parts:
            ops.extend(shift_ops(sub, x + c.x + c.ml, y + c.mt - base))
        for c, sub, base, part_h in parts:
            if c.bf is not None:
                R.draw_borders(ops, c.bf, x + c.x, y, c.w, h)
        return h, done, new_state


class ObjectLayout:
    # -- 공통 ------------------------------------------------------------
    def table_box(self, el):
        key = (id(el), self._vol)
        tb = self._tables.get(key)
        if tb is None:
            tb = TableBox(self, el)
            self._tables[key] = tb
        return tb

    def obj_size(self, el):
        if el.tag == "tbl":
            tb = self.table_box(el)
            return tb.w, tb.h
        sz = el.find("sz")
        w = _f(sz.get("width")) if sz is not None else 0.0
        h = _f(sz.get("height")) if sz is not None else 0.0
        if w <= 0 or h <= 0:
            for tag in ("curSz", "orgSz"):
                e = el.find(tag)
                if e is not None:
                    w = w if w > 0 else _f(e.get("width"))
                    h = h if h > 0 else _f(e.get("height"))
        return max(w, 0.0), max(h, 0.0)

    def layout_block(self, sub, width):
        """글상자·셀 안의 문단들을 폭 width 로 조판"""
        blk = Blk()
        f = Flow(self, 0.0, 0.0, width)
        ctx = self._ctx
        if ctx is not None:
            f.page_no = ctx.page_no
            f.sec = ctx.sec
            f.tab_default = ctx.tab_default
        if sub is not None:
            paras = [c for c in sub if c.tag == "p"]
            for i, p in enumerate(paras):
                self.place_para(f, p)
        blk.pre = []
        for _, o in sorted(f.behind, key=lambda t: t[0]):
            blk.pre.extend(o)
        blk.main = f.ops
        post = []
        for _, o in sorted(f.front, key=lambda t: t[0]):
            post.extend(o)
        blk.ops = blk.pre + f.ops + post
        blk.h = f.content_height()
        blk.lines = f.lines
        return blk

    # -- 채우기·테두리 ---------------------------------------------------
    def draw_fill(self, ops, fill, x, y, w, h, radius=0.0):
        if fill is None or w <= 0 or h <= 0:
            return
        if fill["t"] == "image":
            path = self.doc.bin_path(fill["id"])
            if path:
                ops.append(("image", x, y, w, h, path, None, fill.get("op", 1.0)))
            return
        ops.append(("rect", x, y, w, h, fill, None, radius))

    def draw_borders(self, ops, bf, x, y, w, h):
        for side, (x1, y1, x2, y2) in (("t", (x, y, x + w, y)), ("b", (x, y + h, x + w, y + h)),
                                       ("l", (x, y, x, y + h)), ("r", (x + w, y, x + w, y + h))):
            b = bf.get(side)
            if b is not None:
                self._border_line(ops, b, x1, y1, x2, y2)
        if bf.get("slash"):
            self._border_line(ops, bf["slash"], x, y + h, x + w, y)
        if bf.get("bslash"):
            self._border_line(ops, bf["bslash"], x, y, x + w, y + h)

    def _border_line(self, ops, b, x1, y1, x2, y2):
        typ, lw, col = b
        lw = max(lw, 10.0)
        if typ in ("DOUBLE_SLIM", "SLIM_THICK", "THICK_SLIM", "SLIM_THICK_SLIM"):
            t = lw / 3.0
            horiz = abs(y2 - y1) < abs(x2 - x1)
            for sgn in (-1, 1):
                dx, dy = (0.0, sgn * t) if horiz else (sgn * t, 0.0)
                ops.append(("line", x1 + dx, y1 + dy, x2 + dx, y2 + dy, col, t, None, True))
            return
        ops.append(("line", x1, y1, x2, y2, col, lw, DASHES.get(typ), True))

    def draw_borderfill(self, ops, bf, x, y, w, h):
        if bf is None:
            return
        self.draw_fill(ops, bf["fill"], x, y, w, h)
        self.draw_borders(ops, bf, x, y, w, h)

    def _stroke(self, el):
        ls = el.find("lineShape")
        if ls is None or (ls.get("style") or "SOLID").upper() == "NONE":
            return None
        col = parse_color(ls.get("color")) or (0.0, 0.0, 0.0)
        lw = max(10.0, _f(ls.get("width"), 28.0))
        return (col, lw, DASHES.get((ls.get("style") or "").upper()))

    # -- 개체 그리기 -----------------------------------------------------
    def draw_object(self, el, x, y, ops, flow):
        tag = el.tag
        if tag == "tbl":
            self.table_box(el).emit(ops, x, y)
            return
        w, h = self.obj_size(el)
        sub = []
        if tag == "container":
            self._draw_group(el, x, y, sub, flow)
        else:
            org = el.find("orgSz")
            w0 = (_f(org.get("width")) if org is not None else 0.0) or w or 1.0
            h0 = (_f(org.get("height")) if org is not None else 0.0) or h or 1.0
            M = (w / w0, 0.0, 0.0, h / h0, x, y)
            fl = el.find("flip")
            if fl is not None and tag != "pic":
                if fl.get("horizontal") == "1":
                    M = mat_mul(M, (-1.0, 0.0, 0.0, 1.0, w0, 0.0))
                if fl.get("vertical") == "1":
                    M = mat_mul(M, (1.0, 0.0, 0.0, -1.0, 0.0, h0))
            self._draw_shape(el, M, sub, flow)
        ri = el.find("rotationInfo")
        ang = _f(ri.get("angle")) if ri is not None else 0.0
        if ang and sub:
            t = math.radians(ang)
            cx, cy = x + w / 2.0, y + h / 2.0
            cs, sn = math.cos(t), math.sin(t)
            rot = (cs, sn, -sn, cs, cx - cs * cx + sn * cy, cy - sn * cx - cs * cy)
            ops.append(("push", rot))
            ops.extend(sub)
            ops.append(("pop",))
        else:
            ops.extend(sub)

    def _child_matrix(self, el):
        ri = el.find("renderingInfo")
        M = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
        if ri is None:
            off = el.find("offset")
            if off is not None:
                M = (1.0, 0.0, 0.0, 1.0, _f(off.get("x")), _f(off.get("y")))
            return M
        first = True
        for m in ri:
            if m.tag == "transMatrix" and first:
                M = _hmat(m)
                first = False
            elif m.tag in ("scaMatrix", "rotMatrix"):
                M = mat_mul(M, _hmat(m))
        return M

    def _draw_group(self, el, gx, gy, ops, flow):
        kids = [c for c in el if c.tag in OBJ_TAGS]
        for c in kids:
            try:
                if c.tag == "container":
                    self._draw_group(c, gx, gy, ops, flow)
                else:
                    M = mat_mul((1.0, 0.0, 0.0, 1.0, gx, gy), self._child_matrix(c))
                    self._draw_shape(c, M, ops, flow)
            except Exception as e:
                self.warns.add("grp:" + c.tag, "묶음 안 개체(%s) 그리기 실패: %s" % (c.tag, e))

    def _draw_shape(self, el, M, ops, flow):
        tag = el.tag
        org = el.find("orgSz")
        w0 = _f(org.get("width")) if org is not None else 0.0
        h0 = _f(org.get("height")) if org is not None else 0.0
        if w0 <= 0 or h0 <= 0:
            sw, sh = self.obj_size(el)
            w0, h0 = w0 or sw or 1.0, h0 or sh or 1.0
        axis = abs(M[1]) < 1e-6 and abs(M[2]) < 1e-6
        fill = self.doc._parse_fill(el.find("fillBrush"))
        stroke = self._stroke(el)
        bbox = None

        def box_of(pts):
            tp = [mat_pt(M, px, py) for px, py in pts]
            xs = [p[0] for p in tp]
            ys = [p[1] for p in tp]
            return tp, (min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))

        if tag == "pic":
            self._draw_pic(el, M, w0, h0, ops, axis)
            return
        if tag == "rect":
            pts = []
            for k in ("pt0", "pt1", "pt2", "pt3"):
                p = el.find(k)
                if p is not None:
                    pts.append((_f(p.get("x")), _f(p.get("y"))))
            if len(pts) != 4:
                pts = [(0, 0), (w0, 0), (w0, h0), (0, h0)]
            tp, bbox = box_of(pts)
            if fill is not None or stroke is not None:
                if axis:
                    ratio = _f(el.get("ratio"))
                    rad = min(bbox[2], bbox[3]) * min(50.0, max(0.0, ratio)) / 100.0
                    if fill is not None and fill["t"] == "image":
                        self.draw_fill(ops, fill, bbox[0], bbox[1], bbox[2], bbox[3])
                        fill = None
                    if fill is not None or stroke is not None:
                        ops.append(("rect", bbox[0], bbox[1], bbox[2], bbox[3], fill, stroke, rad))
                else:
                    ops.append(("poly", tp, fill, stroke, True))
        elif tag in ("ellipse", "arc"):
            tp, bbox = box_of([(0, 0), (w0, 0), (w0, h0), (0, h0)])
            if fill is not None or stroke is not None:
                ops.append(("ellipse", bbox[0], bbox[1], bbox[2], bbox[3], fill, stroke))
        elif tag == "polygon":
            pts = [(_f(p.get("x")), _f(p.get("y"))) for p in el.findall("pt")]
            if len(pts) >= 2:
                tp, bbox = box_of(pts)
                if fill is not None or stroke is not None:
                    ops.append(("poly", tp, fill if (fill is None or fill["t"] != "image") else None, stroke, True))
        elif tag == "curve":
            pts = []
            for s in el.findall("seg"):
                if not pts:
                    pts.append((_f(s.get("x1")), _f(s.get("y1"))))
                pts.append((_f(s.get("x2")), _f(s.get("y2"))))
            if len(pts) >= 2:
                tp, bbox = box_of(pts)
                ops.append(("poly", tp, fill, stroke or ((0, 0, 0), 28.0, None), False))
        elif tag in ("line", "connectLine"):
            sp, ep = el.find("startPt"), el.find("endPt")
            if sp is not None and ep is not None:
                a = mat_pt(M, _f(sp.get("x")), _f(sp.get("y")))
                b = mat_pt(M, _f(ep.get("x")), _f(ep.get("y")))
                if stroke is not None:
                    ops.append(("line", a[0], a[1], b[0], b[1], stroke[0], stroke[1], stroke[2]))
        elif tag == "equation":
            tp, bbox = box_of([(0, 0), (w0, 0), (w0, h0), (0, h0)])
            sc = el.find("script")
            txt = (sc.text or "").strip() if sc is not None else ""
            self.warns.add("equation", "수식 개체는 수식 스크립트 글자로만 표시됩니다")
            if txt:
                items = []
                cpid = next(iter(self.doc.charpr))
                self.text_items(txt, cpid, items)
                x = bbox[0]
                size = min(_f(el.get("baseUnit"), 1000.0), max(400.0, bbox[3]))
                for it in items:
                    sc_ = size / it.st.size
                    ops.append(("text", x, bbox[1] + bbox[3] * 0.75, it.ch, it.face, size, it.st.ratio, 0.0, (0, 0, 0), False, False, 0.0))
                    x += it.base * sc_
            return
        else:
            tp, bbox = box_of([(0, 0), (w0, 0), (w0, h0), (0, h0)])
            self.warns.add("unsupported:" + tag, "지원하지 않는 개체(%s)는 빈 상자로 표시됩니다" % tag)
            ops.append(("rect", bbox[0], bbox[1], bbox[2], bbox[3], None, ((0.6, 0.6, 0.6), 28.0, (200, 100)), 0.0))
            return
        dt = el.find("drawText")
        if dt is not None and bbox is not None:
            sub = dt.find("subList")
            tm = dt.find("textMargin")
            ml, mr, mt, mb = (_f(tm.get("left")), _f(tm.get("right")), _f(tm.get("top")), _f(tm.get("bottom"))) if tm is not None else (283.0, 283.0, 283.0, 283.0)
            if sub is not None:
                blk = self.layout_block(sub, max(100.0, bbox[2] - ml - mr))
                va = (sub.get("vertAlign") or "TOP").upper()
                free = bbox[3] - mt - mb - blk.h
                if free < -100.0:
                    txt = "".join((t.text or "") for t in sub.iter("t")).strip()[:28]
                    self.warns.add("tb-over:" + txt, "글상자 넘침: \"%s…\" 글 높이 %.1fpt 가 상자 안쪽 높이 %.1fpt 보다 큽니다 (글이 상자 밖으로 나옴)"
                                   % (txt, blk.h / 100.0, (bbox[3] - mt - mb) / 100.0))
                dy = free / 2.0 if va == "CENTER" else (free if va == "BOTTOM" else 0.0)
                if va == "TOP" or (free < 0 and va != "CENTER"):
                    dy = 0.0
                ops.extend(shift_ops(blk.ops, bbox[0] + ml, bbox[1] + mt + dy))

    def _draw_pic(self, el, M, w0, h0, ops, axis):
        img = el.find("img")
        if img is None:
            return
        path = self.doc.bin_path(img.get("binaryItemIDRef"))
        tp = [mat_pt(M, px, py) for px, py in ((0, 0), (w0, 0), (w0, h0), (0, h0))]
        xs = [p[0] for p in tp]
        ys = [p[1] for p in tp]
        bx, by, bw, bh = min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)
        if not path:
            self.warns.add("img-missing", "그림 데이터를 찾지 못함: %s" % img.get("binaryItemIDRef"))
            ops.append(("rect", bx, by, bw, bh, None, ((0.6, 0.6, 0.6), 28.0, None), 0.0))
            return
        crop = None
        cl, dm = el.find("imgClip"), el.find("imgDim")
        if cl is not None and dm is not None:
            dw, dh = _f(dm.get("dimwidth")), _f(dm.get("dimheight"))
            if dw > 0 and dh > 0:
                l, r, t, b = _f(cl.get("left")), _f(cl.get("right")), _f(cl.get("top")), _f(cl.get("bottom"))
                if r > l and b > t and (l > dw * 0.002 or t > dh * 0.002 or r < dw * 0.998 or b < dh * 0.998) and r <= dw * 1.002 and b <= dh * 1.002:
                    crop = (max(0.0, l / dw), max(0.0, t / dh), min(1.0, r / dw), min(1.0, b / dh))
        alpha = _f(img.get("alpha"))
        op = 1.0 - (alpha / 255.0 if alpha > 1.0 else alpha) if alpha > 0 else 1.0
        fl = el.find("flip")
        fh = fl is not None and fl.get("horizontal") == "1"
        fv = fl is not None and fl.get("vertical") == "1"
        if fh or fv:
            cx, cy = bx + bw / 2.0, by + bh / 2.0
            sx, sy = (-1.0 if fh else 1.0), (-1.0 if fv else 1.0)
            ops.append(("push", (sx, 0.0, 0.0, sy, cx - sx * cx, cy - sy * cy)))
            ops.append(("image", bx, by, bw, bh, path, crop, op))
            ops.append(("pop",))
        else:
            ops.append(("image", bx, by, bw, bh, path, crop, op))
        st = self._stroke(el)
        if st is not None and el.find("lineShape") is not None and (el.find("lineShape").get("style") or "NONE").upper() != "NONE":
            ops.append(("rect", bx, by, bw, bh, None, st, 0.0))

    # -- 떠 있는 개체(글자처럼 취급 아님) ---------------------------------
    def place_float(self, flow, it, para_top, prep):
        el = it.el
        pos = el.find("pos")
        w, h = self.obj_size(el)
        om = el.find("outMargin")
        ml, mr, mt, mb = (_f(om.get("left")), _f(om.get("right")), _f(om.get("top")), _f(om.get("bottom"))) if om is not None else (0, 0, 0, 0)
        wrap = (el.get("textWrap") or "TOP_AND_BOTTOM").upper()
        side = (el.get("textFlow") or "BOTH_SIDES").upper()
        z = _i(el.get("zOrder"))
        g = (lambda k, d: ((pos.get(k) if pos is not None else d) or d).upper())
        vrel, hrel = g("vertRelTo", "PARA"), g("horzRelTo", "COLUMN")
        valign, halign = g("vertAlign", "TOP"), g("horzAlign", "LEFT")
        voff = _f(pos.get("vertOffset")) if pos is not None else 0.0
        hoff = _f(pos.get("horzOffset")) if pos is not None else 0.0
        fx0, fx1 = flow.x0, flow.x0 + flow.w
        paper = flow.paper or (fx0, flow.y0, fx1, max(flow.y0 + h, flow.bottom if flow.bottom < INF else flow.y0 + h))
        body = flow.body or paper
        if hrel == "PAPER":
            r0, r1 = paper[0], paper[2]
        elif hrel == "PAGE":
            r0, r1 = body[0], body[2]
        elif hrel == "PARA":
            r0, r1 = fx0 + prep.left, fx1 - prep.right
        else:
            r0, r1 = fx0, fx1
        if halign in ("RIGHT", "OUTSIDE"):
            x = r1 - w - hoff
        elif halign == "CENTER":
            x = (r0 + r1 - w) / 2.0 + hoff
        else:
            x = r0 + hoff
        if vrel == "PARA":
            y = para_top + voff
            if pos is not None and pos.get("flowWithText") == "1" and flow.paginate and flow.bottom < INF:
                if y + h > flow.bottom and h < flow.bottom - flow.y0:
                    y = max(flow.y0, flow.bottom - h)
        else:
            a0, a1 = (paper[1], paper[3]) if vrel == "PAPER" else (body[1], body[3])
            if valign in ("BOTTOM", "OUTSIDE"):
                y = a1 - h - voff
            elif valign == "CENTER":
                y = (a0 + a1 - h) / 2.0 + voff
            else:
                y = a0 + voff
        # 쪽을 넘겨 가며 놓는 표 (자리 차지 + 문단 기준)
        if el.tag == "tbl" and wrap == "TOP_AND_BOTTOM" and vrel == "PARA" and flow.paginate:
            tb = self.table_box(el)
            ty = flow.slot(max(y, flow.y), min(tb.first_part_height(), 3000.0))[0]
            return self.place_table_block(flow, tb, x, ty + mt, mb)
        ops = []
        self.draw_object(el, x, y, ops, flow)
        if wrap == "BEHIND_TEXT":
            flow.behind.append((z, ops))
        elif wrap == "IN_FRONT_OF_TEXT":
            flow.front.append((z, ops))
        else:
            flow.ops.extend(ops)
            flow.floats.append((x - ml, y - mt, x + w + mr, y + h + mb, "SQUARE" if wrap in ("SQUARE", "TIGHT", "THROUGH") else "TB", side))
            if y + h > flow.maxb and not flow.paginate:
                flow.maxb = y + h
            flow.fresh = False if flow.paginate else flow.fresh
        return None

    def place_table_block(self, flow, tb, x, y, mb):
        """쪽 경계에서 나뉠 수 있는 표를 본문 흐름에 놓는다.  표 아래쪽 y 를 돌려준다."""
        r = 0
        n = tb.nrow
        hdr = tb.hdr_rows
        first = True
        state = {}
        guard = 0
        while r < n and guard < 2000:
            guard += 1
            avail = flow.bottom - y
            if not first and hdr and r >= hdr and not state:
                hh = tb.rowy[hdr]
                if hh < avail:
                    tb.emit(flow.ops, x, y, 0, hdr)
                    y += hh
                    avail -= hh
            r1 = r
            hs = 0.0
            if not state:
                while r1 < n and hs + tb.rowh[r1] <= avail + EPS:
                    hs += tb.rowh[r1]
                    r1 += 1
                while r1 > r and not tb.safe[r1]:
                    r1 -= 1
                    hs -= tb.rowh[r1]
            if r1 > r:
                tb.emit(flow.ops, x, y, r, r1)
                y += hs
                flow.fresh = False
                r = r1
                first = False
                if r < n and tb.page_break != "CELL":
                    self.next_frame(flow, auto=True)
                    y = flow.y
                continue
            # 다음 행이 통째로는 안 들어간다
            can_split = tb.page_break == "CELL" and all(c.rs == 1 for c in tb.cells if c.r == r)
            if can_split and avail > 600:
                hgt, done, st2 = tb.emit_row_part(flow.ops, x, y, r, avail, state)
                if hgt > 0 or done:
                    y += hgt
                    flow.fresh = False
                    state = {} if done else st2
                    first = False
                    if done:
                        r += 1
                        continue
                    self.next_frame(flow, auto=True)
                    y = flow.y
                    continue
            if flow.fresh:                               # 새 쪽에서도 안 들어가면 그냥 그린다
                tb.emit(flow.ops, x, y, r, r + 1)
                y += tb.rowh[r]
                r += 1
                flow.fresh = False
                first = False
                state = {}
                if r < n:
                    self.next_frame(flow, auto=True)
                    y = flow.y
                continue
            self.next_frame(flow, auto=True)
            y = flow.y
            first = False
        if y > flow.maxb:
            flow.maxb = y
        flow.y = y + mb
        return flow.y


# ----------------------------------------------------------------------------
# 쪽·구역·바탕쪽·머리말/꼬리말
# ----------------------------------------------------------------------------
class Page:
    def __init__(self, w, h, sec, number, index):
        self.w = w
        self.h = h
        self.sec = sec
        self.number = number
        self.index = index
        self.sec_page = 0
        self.behind = []
        self.main = []
        self.front = []
        self.master = []
        self.hf = []
        self.hide = {"header": False, "footer": False, "master": False, "pagenum": False, "border": False, "fill": False}
        self.headers = {}
        self.footers = {}
        self.pagenum = None
        self.notes = []
        self.note_h = 0.0
        self.body = (0, 0, w, h)


class Renderer(TextLayout, ObjectLayout):
    def __init__(self, doc, fonts, warns):
        self.doc = doc
        self.fonts = fonts
        self.warns = warns
        self._styles = {}
        self._prep = {}
        self._tables = {}
        self._numstate = {}
        self._vol = None
        self._ctx = None
        self._note_num = None
        self.counters = {"footnote": doc.begin["footnote"], "endnote": doc.begin["endnote"], "pic": doc.begin["pic"],
                         "tbl": doc.begin["tbl"], "equation": doc.begin["equation"]}
        self.pages = []
        self.total_pages = 0
        self.endnotes = []
        self.cur_headers = {}
        self.cur_footers = {}
        self.cur_pagenum = None

    # -- 구역 ------------------------------------------------------------
    def parse_section(self, sp, colpr):
        sec = {"pw": 59528.0, "ph": 84188.0, "ml": 8504.0, "mr": 8504.0, "mt": 5668.0, "mb": 4252.0, "mh": 4252.0, "mf": 4252.0,
               "gutter": 0.0, "cols": 1, "colgap": 0.0, "masters": [], "hide_empty": False, "outline": None, "tab": 4000.0,
               "hide_first": {}, "start_page": 0, "fn": {}, "border": [], "colline": None}
        if sp is not None:
            pp = sp.find("pagePr")
            if pp is not None:
                w, h = _f(pp.get("width"), 59528), _f(pp.get("height"), 84188)
                if (pp.get("landscape") or "WIDELY").upper() == "NARROWLY" and w < h:
                    w, h = h, w
                sec["pw"], sec["ph"] = w, h
                mg = pp.find("margin")
                if mg is not None:
                    sec["ml"], sec["mr"] = _f(mg.get("left")), _f(mg.get("right"))
                    sec["mt"], sec["mb"] = _f(mg.get("top")), _f(mg.get("bottom"))
                    sec["mh"], sec["mf"] = _f(mg.get("header")), _f(mg.get("footer"))
                    sec["gutter"] = _f(mg.get("gutter"))
            sec["outline"] = sp.get("outlineShapeIDRef")
            ts = _f(sp.get("tabStop"), 8000.0)
            sec["tab"] = ts / 2.0 if ts > 0 else 4000.0
            sec["colgap"] = _f(sp.get("spaceColumns"))
            vis = sp.find("visibility")
            if vis is not None:
                sec["hide_empty"] = vis.get("hideFirstEmptyLine") == "1"
                sec["hide_first"] = {"header": vis.get("hideFirstHeader") == "1", "footer": vis.get("hideFirstFooter") == "1",
                                     "master": vis.get("hideFirstMasterPage") == "1", "pagenum": vis.get("hideFirstPageNum") == "1"}
            sn = sp.find("startNum")
            if sn is not None:
                sec["start_page"] = _i(sn.get("page"))
            for mp in sp.findall("masterPage"):
                m = self.doc.masters.get(mp.get("idRef"))
                if m is not None:
                    sec["masters"].append(m)
            fn = sp.find("footNotePr")
            if fn is not None:
                nl, ns, af = fn.find("noteLine"), fn.find("noteSpacing"), fn.find("autoNumFormat")
                sec["fn"] = {"len": _f(nl.get("length"), -1) if nl is not None else -1,
                             "line": (nl is None or (nl.get("type") or "SOLID").upper() != "NONE"),
                             "between": _f(ns.get("betweenNotes"), 283) if ns is not None else 283,
                             "below": _f(ns.get("belowLine"), 567) if ns is not None else 567,
                             "above": _f(ns.get("aboveLine"), 850) if ns is not None else 850,
                             "fmt": af.get("type") if af is not None else "DIGIT",
                             "suffix": (af.get("suffixChar") or ")") if af is not None else ")"}
            for pb in sp.findall("pageBorderFill"):
                bf = self.doc.borderfill.get(pb.get("borderFillIDRef"))
                if bf is not None and (bf["fill"] is not None or bf["l"] or bf["r"] or bf["t"] or bf["b"]):
                    off = pb.find("offset")
                    o = (_f(off.get("left")), _f(off.get("right")), _f(off.get("top")), _f(off.get("bottom"))) if off is not None else (0, 0, 0, 0)
                    sec["border"].append(((pb.get("type") or "BOTH").upper(), bf, (pb.get("textBorder") or "PAPER").upper(), o,
                                          (pb.get("fillArea") or "PAPER").upper()))
        if colpr is not None:
            sec["cols"] = max(1, _i(colpr.get("colCount"), 1))
            if colpr.get("sameGap") and _f(colpr.get("sameGap")) > 0:
                sec["colgap"] = _f(colpr.get("sameGap"))
            cl = colpr.find("colLine")
            if cl is not None and (cl.get("type") or "NONE").upper() != "NONE":
                sec["colline"] = (parse_color(cl.get("color")) or (0, 0, 0), parse_len_hu(cl.get("width"), 28.0))
        return sec

    def _frames(self, sec):
        bx0 = sec["ml"] + sec["gutter"]
        bx1 = sec["pw"] - sec["mr"]
        by0 = sec["mt"] + sec["mh"]
        by1 = sec["ph"] - sec["mb"] - sec["mf"]
        if bx1 - bx0 < 1000:
            bx0, bx1 = 0.0, sec["pw"]
        if by1 - by0 < 1000:
            by0, by1 = 0.0, sec["ph"]
        n = sec["cols"]
        if n <= 1:
            return [(bx0, by0, bx1 - bx0, by1)], (bx0, by0, bx1, by1)
        gap = sec["colgap"]
        cw = ((bx1 - bx0) - gap * (n - 1)) / n
        return [(bx0 + k * (cw + gap), by0, cw, by1) for k in range(n)], (bx0, by0, bx1, by1)

    def new_page(self, flow, auto=False):
        sec = flow.sec
        flow.page_no += 1
        pg = Page(sec["pw"], sec["ph"], sec, flow.page_no, len(self.pages))
        pg.sec_page = sec.get("_count", 0)
        sec["_count"] = pg.sec_page + 1
        frames, body = self._frames(sec)
        pg.body = body
        pg.headers = dict(self.cur_headers)
        pg.footers = dict(self.cur_footers)
        pg.pagenum = self.cur_pagenum
        if pg.sec_page == 0:
            for k, v in sec["hide_first"].items():
                if v:
                    pg.hide[k] = True
        self.pages.append(pg)
        flow.page = pg
        flow.frames = frames
        flow.fi = 0
        flow.paper = (0.0, 0.0, sec["pw"], sec["ph"])
        flow.body = body
        flow.ops = pg.main
        flow.behind = pg.behind
        flow.front = pg.front
        flow.floats = []
        flow.lines = []
        self._enter_frame(flow, auto)

    def _enter_frame(self, flow, auto):
        x, y, w, bottom = flow.frames[flow.fi]
        flow.x0, flow.y0, flow.w = x, y, w
        flow.bottom = bottom - (flow.page.note_h if flow.page is not None else 0.0)
        flow.y = y
        flow.maxb = y
        flow.fresh = True
        flow.auto_break = auto
        flow.hidden_empty = 0

    def next_frame(self, flow, auto=False):
        if flow.fi + 1 < len(flow.frames):
            flow.fi += 1
            self._enter_frame(flow, auto)
        else:
            self.new_page(flow, auto)

    def _page_is_fresh(self, flow):
        return flow.fresh and flow.fi == 0 and not flow.page.main and not flow.page.behind and not flow.page.front

    # -- 조판 부호 -------------------------------------------------------
    def apply_controls(self, flow, prep):
        if not flow.paginate or flow.page is None:
            return
        pg = flow.page
        for c in prep.ctls:
            t = c.tag
            if t == "pageHiding":
                for k, a in (("header", "hideHeader"), ("footer", "hideFooter"), ("master", "hideMasterPage"),
                             ("border", "hideBorder"), ("fill", "hideFill"), ("pagenum", "hidePageNum")):
                    if c.get(a) == "1":
                        pg.hide[k] = True
            elif t == "newNum":
                if (c.get("numType") or "PAGE").upper() == "PAGE":
                    n = _i(c.get("num"), 1)
                    flow.page_no = n
                    pg.number = n
            elif t in ("header", "footer"):
                typ = (c.get("applyPageType") or "BOTH").upper()
                d = self.cur_headers if t == "header" else self.cur_footers
                d[typ] = c
                (pg.headers if t == "header" else pg.footers)[typ] = c
            elif t == "pageNum":
                self.cur_pagenum = c
                pg.pagenum = c

    # -- 각주 ------------------------------------------------------------
    def add_note(self, flow, note):
        kind, el, n = note
        sub = el.find("subList")
        if sub is None:
            return
        if kind == "endnote" or not flow.paginate or flow.page is None:
            self.endnotes.append((el, n))
            return
        pg = flow.page
        fn = pg.sec.get("fn") or {}
        self._note_num = n
        saved = self._vol
        self._vol = ("note", n)
        try:
            blk = self.layout_block(sub, flow.w)
        finally:
            self._vol = saved
            self._note_num = None
        extra = blk.h + (fn.get("between", 283) if pg.notes else fn.get("above", 850) + fn.get("below", 567))
        pg.notes.append((blk, flow.x0, flow.w))
        pg.note_h += extra
        flow.bottom -= extra

    # -- 본문 흐름 -------------------------------------------------------
    def layout(self):
        flow = Flow(self, 0.0, 0.0, 1000.0, paginate=True)
        flow.page_no = self.doc.begin["page"] - 1
        self._ctx = flow
        for si, sec_el in enumerate(self.doc.sections):
            paras = [c for c in sec_el if c.tag == "p"]
            sp = sec_el.find(".//secPr")
            colpr = None
            if paras:
                for run in paras[0]:
                    if run.tag == "run":
                        for ch in run:
                            if ch.tag == "ctrl" and ch.find("colPr") is not None and colpr is None:
                                colpr = ch.find("colPr")
            sec = self.parse_section(sp, colpr)
            flow.sec = sec
            flow.tab_default = sec["tab"]
            if sec["start_page"] > 0:
                flow.page_no = sec["start_page"] - 1
            self.cur_headers, self.cur_footers = {}, {}
            self.new_page(flow)
            for i, p in enumerate(paras):
                try:
                    self.place_para(flow, p, paras[i + 1:i + 4])
                except Exception as e:
                    self.warns.add("para-fail", "문단 조판 실패(건너뜀): %s: %s" % (type(e).__name__, e))
                    if os.environ.get("HWPX2PDF_DEBUG"):
                        raise
        if self.endnotes:
            self._flush_endnotes(flow)
        self.total_pages = len(self.pages)
        self.finalize()

    def _flush_endnotes(self, flow):
        for el, n in self.endnotes:
            sub = el.find("subList")
            if sub is None:
                continue
            self._note_num = n
            self._vol = ("note", n)
            try:
                for p in [c for c in sub if c.tag == "p"]:
                    self.place_para(flow, p)
            finally:
                self._vol = None
                self._note_num = None

    # -- 쪽 마무리: 바탕쪽, 머리말/꼬리말, 쪽 번호, 각주 -------------------
    def _aux_flow(self, pg, x, y, w, bottom=INF):
        f = Flow(self, x, y, w, bottom)
        f.paper = (0.0, 0.0, pg.w, pg.h)
        f.body = pg.body
        f.page = None
        f.sec = pg.sec
        f.page_no = pg.number
        f.tab_default = pg.sec["tab"]
        return f

    def finalize(self):
        for pg in self.pages:
            sec = pg.sec
            self._vol = ("pg", pg.index)
            odd = (pg.number % 2 == 1)
            # 쪽 테두리/배경
            for typ, bf, tb, off, area in sec["border"]:
                if typ == "BOTH" or (typ == "ODD" and odd) or (typ == "EVEN" and not odd):
                    if tb == "PAPER":
                        x, y, w, h = off[0], off[2], pg.w - off[0] - off[1], pg.h - off[2] - off[3]
                    else:
                        bx0, by0, bx1, by1 = pg.body
                        x, y, w, h = bx0 - off[0], by0 - off[2], (bx1 - bx0) + off[0] + off[1], (by1 - by0) + off[2] + off[3]
                    if not pg.hide["fill"] and bf["fill"] is not None:
                        if area == "PAPER":
                            self.draw_fill(pg.master, bf["fill"], 0, 0, pg.w, pg.h)
                        else:
                            self.draw_fill(pg.master, bf["fill"], x, y, w, h)
                    if not pg.hide["border"]:
                        self.draw_borders(pg.master, bf, x, y, w, h)
            # 바탕쪽
            if not pg.hide["master"] and sec["masters"]:
                chosen = None
                for want in (("ODD" if odd else "EVEN"), "BOTH"):
                    for m in sec["masters"]:
                        if (m.get("type") or "BOTH").upper() == want:
                            chosen = m
                            break
                    if chosen is not None:
                        break
                if chosen is not None:
                    self._layout_aux(pg, chosen.find("subList") if chosen.find("subList") is not None else chosen,
                                     pg.body[0], pg.body[1], pg.body[2] - pg.body[0], pg.master)
            # 머리말 / 꼬리말
            for which, store, hide in (("header", pg.headers, pg.hide["header"]), ("footer", pg.footers, pg.hide["footer"])):
                if hide or not store:
                    continue
                c = store.get("ODD" if odd else "EVEN") or store.get("BOTH")
                if c is None:
                    continue
                sub = c.find("subList")
                if sub is None:
                    continue
                bx0, by0, bx1, by1 = pg.body
                if which == "header":
                    self._layout_aux(pg, sub, bx0, sec["mt"], bx1 - bx0, pg.hf, area_h=sec["mh"])
                else:
                    self._layout_aux(pg, sub, bx0, pg.h - sec["mb"] - sec["mf"], bx1 - bx0, pg.hf, area_h=sec["mf"])
            # 쪽 번호 매기기
            if pg.pagenum is not None and not pg.hide["pagenum"]:
                self._draw_pagenum(pg)
            # 각주
            if pg.notes:
                fn = sec.get("fn") or {}
                y = pg.body[3] - pg.note_h
                x0 = pg.notes[0][1]
                y += fn.get("above", 850)
                if fn.get("line", True):
                    ln = fn.get("len", -1)
                    width = pg.notes[0][2]
                    ll = width if ln > width or ln == 0 else (14173.0 if ln < 0 else ln)
                    pg.hf.append(("line", x0, y, x0 + min(ll, width), y, (0, 0, 0), 12.0, None))
                y += fn.get("below", 567)
                for blk, bx, bw in pg.notes:
                    pg.hf.extend(shift_ops(blk.ops, bx, y))
                    y += blk.h + fn.get("between", 283)
        self._vol = None

    def _layout_aux(self, pg, sub, x, y, w, target, area_h=None):
        f = self._aux_flow(pg, x, y, w)
        saved = self._ctx
        self._ctx = f
        try:
            for p in [c for c in sub if c.tag == "p"]:
                try:
                    self.place_para(f, p)
                except Exception as e:
                    self.warns.add("aux-fail", "바탕쪽/머리말 문단 조판 실패: %s" % e)
        finally:
            self._ctx = saved
        ops = f.merged_ops()
        if area_h is not None and sub.get("vertAlign"):
            va = sub.get("vertAlign").upper()
            free = area_h - f.content_height()
            if free > 0 and va in ("CENTER", "BOTTOM"):
                ops = shift_ops(ops, 0.0, free / 2.0 if va == "CENTER" else free)
        target.extend(ops)

    def _draw_pagenum(self, pg):
        c = pg.pagenum
        pos = (c.get("pos") or "BOTTOM_CENTER").upper()
        if pos == "NONE":
            return
        side = c.get("sideChar") or ""
        s = format_number(pg.number, c.get("formatType"))
        if side:
            s = "%s %s %s" % (side, s, side)
        cpid = "0" if "0" in self.doc.charpr else next(iter(self.doc.charpr))
        items = []
        self.text_items(s, cpid, items)
        w = sum(i.w for i in items)
        bx0, by0, bx1, by1 = pg.body
        sec = pg.sec
        odd = pg.number % 2 == 1
        if "INSIDE" in pos:
            pos = pos.replace("INSIDE", "LEFT" if odd else "RIGHT")
        if "OUTSIDE" in pos:
            pos = pos.replace("OUTSIDE", "RIGHT" if odd else "LEFT")
        x = bx0 if "LEFT" in pos else (bx1 - w if "RIGHT" in pos else (bx0 + bx1 - w) / 2.0)
        size = items[0].st.size if items else 1000.0
        if pos.startswith("TOP"):
            y = sec["mt"] + max(0.0, (sec["mh"] - size) / 2.0) + 0.85 * size if sec["mh"] > size else max(size, sec["mt"] * 0.6)
        else:
            y = (pg.h - sec["mb"] - sec["mf"] + (sec["mf"] - size) / 2.0 + 0.85 * size) if sec["mf"] > size else (pg.h - sec["mb"] * 0.55)
        for it in items:
            if it.k == "c":
                pg.hf.append(("text", x, y, it.ch, it.face, it.st.size, it.st.ratio, 0.0, it.st.color, it.st.synth, False, 0.0))
            x += it.w


# ----------------------------------------------------------------------------
# PDF 출력 (reportlab)
# ----------------------------------------------------------------------------
def _pip_install(pkg, quiet=True):
    try:
        cmd = [sys.executable, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", pkg]
        r = subprocess.run(cmd, capture_output=True, timeout=180)
        if r.returncode != 0:
            r = subprocess.run(cmd + ["--break-system-packages"], capture_output=True, timeout=180)
        return r.returncode == 0
    except Exception:
        return False


def _try_import(mod, pip_name=None, allow_pip=True):
    try:
        return __import__(mod)
    except Exception:
        if allow_pip and _pip_install(pip_name or mod):
            try:
                return __import__(mod)
            except Exception:
                return None
    return None


def _iter_text_ops(ops):
    for o in ops:
        if o[0] == "text":
            yield o


def cff_to_ttf(face, chars, out_path):
    """OTF(CFF)·TTC 글꼴에서 쓰인 글자만 뽑아 TrueType(glyf) 글꼴로 저장 (reportlab 은 CFF 를 직접 못 넣는다)"""
    import logging
    logging.getLogger("fontTools").setLevel(logging.ERROR)
    from fontTools import subset
    from fontTools.pens.cu2quPen import Cu2QuPen
    from fontTools.pens.ttGlyphPen import TTGlyphPen
    from fontTools.ttLib import TTFont, newTable

    f = TTFont(face.path, fontNumber=face.index, lazy=True)
    opts = subset.Options()
    opts.layout_features = []
    opts.name_IDs = ["*"]
    opts.name_languages = ["*"]
    opts.notdef_outline = True
    opts.glyph_names = False
    opts.hinting = False
    opts.desubroutinize = True
    opts.legacy_cmap = True
    opts.symbol_cmap = True
    opts.prune_unicode_ranges = False
    opts.drop_tables += ["GSUB", "GPOS", "GDEF", "BASE", "JSTF", "DSIG", "MATH", "kern", "vhea", "vmtx", "VORG", "SVG ", "COLR", "CPAL", "meta"]
    ss = subset.Subsetter(opts)
    ss.populate(unicodes=sorted({ord(c) for c in chars} | {0x20}))
    ss.subset(f)
    if "CFF " in f or "CFF2" in f:
        order = f.getGlyphOrder()
        gs = f.getGlyphSet()
        glyphs = {}
        for gn in order:
            pen = TTGlyphPen(None)
            try:
                gs[gn].draw(Cu2QuPen(pen, 1.0, reverse_direction=True))
                glyphs[gn] = pen.glyph()
            except Exception:
                glyphs[gn] = TTGlyphPen(None).glyph()
        f["loca"] = newTable("loca")
        f["glyf"] = glyf = newTable("glyf")
        glyf.glyphOrder = order
        glyf.glyphs = glyphs
        for t in ("CFF ", "CFF2", "VORG"):
            if t in f:
                del f[t]
        glyf.compile(f)
        hmtx = f["hmtx"]
        for gn, g in glyf.glyphs.items():
            if hasattr(g, "xMin"):
                hmtx[gn] = (hmtx[gn][0], g.xMin)
        f["maxp"] = maxp = newTable("maxp")
        maxp.tableVersion = 0x00010000
        maxp.maxZones = 1
        maxp.maxTwilightPoints = 0
        maxp.maxStorage = 0
        maxp.maxFunctionDefs = 0
        maxp.maxInstructionDefs = 0
        maxp.maxStackElements = 0
        maxp.maxSizeOfInstructions = 0
        maxp.maxComponentElements = 0
        maxp.compile(f)
        post = f["post"]
        post.formatType = 3.0
        post.extraNames = []
        post.mapping = {}
        post.glyphOrder = order
        f.sfntVersion = "\x00\x01\x00\x00"
    f.save(out_path)
    f.close()
    return out_path


class PdfWriter:
    def __init__(self, out_path, fonts, warns, title="", tmpdir=None, has_fonttools=True):
        self.out = out_path
        self.fonts = fonts
        self.warns = warns
        self.title = title
        self.tmp = tmpdir or tempfile.mkdtemp(prefix="hwpx2pdf_pdf_")
        self.own_tmp = tmpdir is None
        self.has_ft = has_fonttools
        self.fontname = {}
        self.images = {}
        self.fallback_name = None
        self.embedded = []

    # -- 글꼴 등록 -------------------------------------------------------
    def _register(self, face, chars):
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        name = "F%d" % (len(self.fontname) + 1)
        tries = []
        if not face.is_cff:
            tries.append(("direct", None))
        if self.has_ft:
            tries.append(("convert", None))
        err = None
        for how, _ in tries:
            try:
                if how == "direct":
                    pdfmetrics.registerFont(TTFont(name, face.path, subfontIndex=face.index))
                else:
                    out = os.path.join(self.tmp, "%s.ttf" % name)
                    cff_to_ttf(face, chars, out)
                    pdfmetrics.registerFont(TTFont(name, out))
                self.embedded.append((face.label, os.path.basename(face.path), how))
                return name
            except Exception as e:
                err = e
        self.warns.add("font-embed:" + face.uid, "글꼴을 PDF 에 넣지 못함(%s): %s" % (face.label, err))
        return None

    def prepare_fonts(self, pages):
        usage = {}
        faces = {}

        def scan(ops):
            for o in ops:
                if o[0] == "text" and o[4] is not None:
                    usage.setdefault(o[4].uid, set()).update(o[3])
                    faces[o[4].uid] = o[4]
        for pg in pages:
            scan(pg.master)
            scan(pg.main)
            scan(pg.hf)
            for _, ops in pg.behind:
                scan(ops)
            for _, ops in pg.front:
                scan(ops)
        for uid in sorted(usage, key=lambda u: -len(usage[u])):
            nm = self._register(faces[uid], usage[uid])
            self.fontname[uid] = nm
            if nm and self.fallback_name is None:
                self.fallback_name = nm
        if self.fallback_name is None:
            self.fallback_name = "Helvetica"

    # -- 그리기 ----------------------------------------------------------
    def _image(self, path, crop):
        key = (path, crop)
        if key in self.images:
            return self.images[key]
        res = None
        try:
            low = path.lower()
            if crop is None and low.endswith((".jpg", ".jpeg")):
                res = path
            else:
                from PIL import Image
                im = Image.open(path)
                im.load()
                if crop is not None:
                    W, H = im.size
                    im = im.crop((int(round(crop[0] * W)), int(round(crop[1] * H)), int(round(crop[2] * W)), int(round(crop[3] * H))))
                if im.mode not in ("RGB", "RGBA", "L"):
                    im = im.convert("RGBA" if "A" in im.getbands() or im.mode == "P" else "RGB")
                from reportlab.lib.utils import ImageReader
                res = ImageReader(im)
        except Exception as e:
            self.warns.add("img:" + os.path.basename(path), "그림을 넣지 못함(%s): %s" % (os.path.basename(path), e))
            res = None
        self.images[key] = res
        return res

    def _set_fill(self, c, fill):
        col = fill.get("color") or (1, 1, 1)
        c.setFillColorRGB(col[0], col[1], col[2])

    def _draw_ops(self, c, ops):
        st = self._tstate
        for o in ops:
            k = o[0]
            if k == "text":
                _, x, y, s, face, size, ratio, tc, col, synth, ital, tw = o
                fn = self.fontname.get(face.uid) if face is not None else None
                if fn is None:
                    fn = self.fallback_name
                t = c.beginText()
                if ital:
                    t.setTextTransform(1, 0, 0.21, -1, x, y)
                else:
                    t.setTextTransform(1, 0, 0, -1, x, y)
                t.setFont(fn, size)
                hz = round(ratio * 100.0, 2)
                if st.get("hz") != hz:
                    t.setHorizScale(hz)
                    st["hz"] = hz
                cs = round(tc / ratio, 2) if ratio else 0.0
                if st.get("cs") != cs:
                    t.setCharSpace(cs)
                    st["cs"] = cs
                ws = round(tw / ratio, 2) if ratio else 0.0
                if st.get("ws") != ws:
                    t.setWordSpace(ws)
                    st["ws"] = ws
                mode = 2 if synth else 0
                if st.get("mode") != mode:
                    try:
                        t._textRenderMode = None          # reportlab 은 새 text 개체마다 0 으로 가정하므로 강제로 내보낸다
                    except Exception:
                        pass
                    t.setTextRenderMode(mode)
                    st["mode"] = mode
                t.setFillColorRGB(col[0], col[1], col[2])
                if synth:
                    c.setStrokeColorRGB(col[0], col[1], col[2])
                    c.setLineWidth(size * 0.028)
                    c.setLineJoin(1)
                    c.setDash()
                t.textOut(s)
                c.drawText(t)
            elif k == "rect":
                _, x, y, w, h, fill, stroke, rad = o
                if w <= 0 or h <= 0:
                    continue
                do_fill = 0
                if fill is not None:
                    if fill["t"] == "grad":
                        self._gradient(c, fill, x, y, w, h, rad)
                    elif fill.get("color") is not None:
                        self._set_fill(c, fill)
                        do_fill = 1
                        if fill.get("op", 1.0) < 0.999:
                            c.setFillAlpha(max(0.0, fill["op"]))
                do_stroke = 0
                if stroke is not None:
                    col, lw, dash = stroke
                    c.setStrokeColorRGB(col[0], col[1], col[2])
                    c.setLineWidth(lw)
                    c.setLineJoin(0)
                    c.setDash(*([list(dash)] if dash else []))
                    do_stroke = 1
                if do_fill or do_stroke:
                    if rad > 1.0:
                        c.roundRect(x, y, w, h, min(rad, w / 2.0, h / 2.0), stroke=do_stroke, fill=do_fill)
                    else:
                        c.rect(x, y, w, h, stroke=do_stroke, fill=do_fill)
                if do_fill and fill.get("op", 1.0) < 0.999:
                    c.setFillAlpha(1.0)
            elif k == "line":
                x1, y1, x2, y2, col, lw, dash = o[1:8]
                c.setStrokeColorRGB(col[0], col[1], col[2])
                c.setLineWidth(lw)
                c.setLineCap(2 if (len(o) > 8 and o[8] and not dash) else 0)
                c.setDash(*([list(dash)] if dash else []))
                c.line(x1, y1, x2, y2)
            elif k == "image":
                _, x, y, w, h, path, crop, op = o
                img = self._image(path, crop)
                if img is None:
                    c.setStrokeColorRGB(0.6, 0.6, 0.6)
                    c.setLineWidth(28)
                    c.setDash()
                    c.rect(x, y, w, h, stroke=1, fill=0)
                    continue
                c.saveState()
                if op < 0.999:
                    c.setFillAlpha(max(0.0, op))
                c.translate(x, y + h)
                c.scale(1, -1)
                try:
                    c.drawImage(img, 0, 0, w, h, mask="auto")
                except Exception as e:
                    self.warns.add("imgdraw:" + str(path), "그림 그리기 실패(%s): %s" % (os.path.basename(str(path)), e))
                c.restoreState()
            elif k == "poly":
                _, pts, fill, stroke, closed = o
                if len(pts) < 2:
                    continue
                p = c.beginPath()
                p.moveTo(pts[0][0], pts[0][1])
                for px, py in pts[1:]:
                    p.lineTo(px, py)
                if closed:
                    p.close()
                do_fill = 0
                if fill is not None and fill.get("color") is not None and closed:
                    self._set_fill(c, fill)
                    do_fill = 1
                    if fill.get("op", 1.0) < 0.999:
                        c.setFillAlpha(max(0.0, fill["op"]))
                do_stroke = 0
                if stroke is not None:
                    col, lw, dash = stroke
                    c.setStrokeColorRGB(col[0], col[1], col[2])
                    c.setLineWidth(lw)
                    c.setDash(*([list(dash)] if dash else []))
                    do_stroke = 1
                if do_fill or do_stroke:
                    c.drawPath(p, stroke=do_stroke, fill=do_fill)
                if do_fill and fill.get("op", 1.0) < 0.999:
                    c.setFillAlpha(1.0)
            elif k == "ellipse":
                _, x, y, w, h, fill, stroke = o
                do_fill = 0
                if fill is not None and fill.get("color") is not None:
                    self._set_fill(c, fill)
                    do_fill = 1
                do_stroke = 0
                if stroke is not None:
                    col, lw, dash = stroke
                    c.setStrokeColorRGB(col[0], col[1], col[2])
                    c.setLineWidth(lw)
                    c.setDash(*([list(dash)] if dash else []))
                    do_stroke = 1
                if do_fill or do_stroke:
                    c.ellipse(x, y, x + w, y + h, stroke=do_stroke, fill=do_fill)
            elif k == "push":
                c.saveState()
                c.transform(*o[1])
                self._tstack.append(dict(st))
            elif k == "pop":
                c.restoreState()
                if self._tstack:
                    prev = self._tstack.pop()
                    st.clear()
                    st.update(prev)

    def _gradient(self, c, fill, x, y, w, h, rad):
        from reportlab.lib.colors import Color
        cols = [Color(r, g, b) for r, g, b in fill["colors"]]
        c.saveState()
        p = c.beginPath()
        if rad > 1.0:
            p.roundRect(x, y, w, h, min(rad, w / 2.0, h / 2.0))
        else:
            p.rect(x, y, w, h)
        c.clipPath(p, stroke=0, fill=0)
        try:
            if fill.get("type") in ("RADIAL", "CONICAL", "SQUARE"):
                cx = x + w * fill.get("cx", 50) / 100.0
                cy = y + h * fill.get("cy", 50) / 100.0
                c.radialGradient(cx, cy, max(w, h) * 0.75, cols, extend=True)
            else:
                ang = math.radians(fill.get("angle", 0.0))
                dx, dy = math.sin(ang), math.cos(ang)
                cx, cy = x + w / 2.0, y + h / 2.0
                hl = (abs(dx) * w + abs(dy) * h) / 2.0
                c.linearGradient(cx - dx * hl, cy - dy * hl, cx + dx * hl, cy + dy * hl, cols, extend=True)
        except Exception:
            col = fill["colors"][0]
            c.setFillColorRGB(*col)
            c.rect(x, y, w, h, stroke=0, fill=1)
        c.restoreState()

    def write(self, pages):
        from reportlab.pdfgen import canvas
        self.prepare_fonts(pages)
        first = pages[0] if pages else None
        psize = (first.w / 100.0, first.h / 100.0) if first else (595.28, 841.89)
        try:                                             # 기본 글꼴(Helvetica, 미내장)이 PDF 에 남지 않게 한다
            c = canvas.Canvas(self.out, pagesize=psize, pageCompression=1, initialFontName=self.fallback_name)
        except TypeError:
            c = canvas.Canvas(self.out, pagesize=psize, pageCompression=1)
        if self.title:
            c.setTitle(self.title)
        c.setCreator("hwpx2pdf.py %s" % __version__)
        for pg in pages:
            c.setPageSize((pg.w / 100.0, pg.h / 100.0))
            c.translate(0, pg.h / 100.0)
            c.scale(0.01, -0.01)
            self._tstate = {}
            self._tstack = []
            self._draw_ops(c, pg.master)
            for _, ops in sorted(pg.behind, key=lambda t: t[0]):
                self._draw_ops(c, ops)
            self._draw_ops(c, pg.main)
            self._draw_ops(c, pg.hf)
            for _, ops in sorted(pg.front, key=lambda t: t[0]):
                self._draw_ops(c, ops)
            c.showPage()
        c.save()
        if self.own_tmp:
            shutil.rmtree(self.tmp, ignore_errors=True)


def render_png(pdf_path, out_dir, dpi=110):
    """PDF 를 쪽별 PNG 로 저장(눈으로 확인용).  사용한 방법 이름을 돌려준다. 못 하면 None"""
    os.makedirs(out_dir, exist_ok=True)
    try:
        import fitz  # PyMuPDF
        d = fitz.open(pdf_path)
        for i, p in enumerate(d):
            p.get_pixmap(dpi=dpi).save(os.path.join(out_dir, "page_%03d.png" % (i + 1)))
        d.close()
        return "PyMuPDF"
    except Exception:
        pass
    try:
        import pypdfium2 as pdfium
        d = pdfium.PdfDocument(pdf_path)
        for i in range(len(d)):
            d[i].render(scale=dpi / 72.0).to_pil().save(os.path.join(out_dir, "page_%03d.png" % (i + 1)))
        d.close()
        return "pypdfium2"
    except Exception:
        pass
    exe = shutil.which("pdftoppm")
    if exe:
        try:
            subprocess.run([exe, "-r", str(dpi), "-png", pdf_path, os.path.join(out_dir, "page")], check=True, capture_output=True, timeout=300)
            return "pdftoppm"
        except Exception:
            pass
    return None


# ----------------------------------------------------------------------------
# 실행
# ----------------------------------------------------------------------------
def convert(input_path, output_path=None, font_dirs=None, font_map=None, png_dir=None, dpi=110,
            use_system_fonts=True, allow_pip=True, list_fonts_only=False):
    """HWPX -> PDF.  결과 보고(dict)를 돌려준다."""
    if not os.path.isfile(input_path):
        raise FileNotFoundError("입력 파일이 없습니다: %s" % input_path)
    if not zipfile.is_zipfile(input_path):
        raise ValueError("HWPX(zip) 형식이 아닙니다. .hwp(바이너리) 파일은 한글에서 HWPX 로 저장한 뒤 변환하세요: %s" % input_path)
    if output_path is None:
        output_path = os.path.splitext(input_path)[0] + ".pdf"
    warns = Warns()
    if not list_fonts_only and _try_import("reportlab", allow_pip=allow_pip) is None:
        raise RuntimeError("reportlab 이 필요합니다:  pip install reportlab")
    has_ft = _try_import("fontTools", "fonttools", allow_pip) is not None
    if _try_import("PIL", "Pillow", allow_pip) is None:
        warns.add("no-pil", "Pillow 가 없어 JPEG 이외 그림은 빠질 수 있습니다 (pip install Pillow)")
    if not has_ft:
        warns.add("no-fonttools", "fonttools 가 없어 OTF(CFF)/TTC 글꼴은 쓰지 못합니다 (pip install fonttools)")
    fonts = FontBook(warns, allow_cff=has_ft)
    for k, v in (font_map or {}).items():
        fonts.user_map[norm_name(k)] = v
    doc = HwpxDoc(input_path, warns)
    report = {"input": input_path, "output": output_path, "version": __version__}
    try:
        for bid, name in doc.bin.items():               # 문서에 포함된 글꼴
            if name.lower().endswith(FONT_EXT):
                p = doc.bin_path(bid)
                if p:
                    fonts.add_file(p)
        fonts.scan_default(font_dirs, input_path, use_system_fonts)
        if not fonts.faces:
            raise RuntimeError("쓸 수 있는 글꼴(TTF/OTF)을 하나도 찾지 못했습니다. --font-dir 로 글꼴 폴더를 지정하세요.")
        R = Renderer(doc, fonts, warns)
        if list_fonts_only:
            for cp in doc.charpr.values():
                for lang in ("hangul", "latin"):
                    R.style(cp.id, lang)
        else:
            R.layout()
            w = PdfWriter(output_path, fonts, warns, doc.title, has_fonttools=has_ft)
            w.write(R.pages)
            report["pages"] = len(R.pages)
            sizes = sorted({(round(p.w / 7200.0 * 25.4, 1), round(p.h / 7200.0 * 25.4, 1)) for p in R.pages})
            report["page_size_mm"] = ["%gx%g" % s for s in sizes]
            report["embedded_fonts"] = ["%s [%s]%s" % (a, b, " (TrueType 로 변환)" if h == "convert" else "") for a, b, h in w.embedded]
            report["bytes"] = os.path.getsize(output_path)
            if png_dir:
                how = render_png(output_path, png_dir, dpi)
                report["png"] = {"dir": png_dir, "by": how} if how else None
                if not how:
                    warns.add("no-png", "PNG 미리보기를 만들 도구(PyMuPDF/pypdfium2/pdftoppm)가 없습니다")
        fm = []
        subst = 0
        for name in sorted(fonts.report):
            label, how, path, is_cff = fonts.report[name]
            if how == "FALLBACK":
                subst += 1
            fm.append({"requested": name, "used": label, "match": how, "file": os.path.basename(path) if path else None})
        report["fonts"] = fm
        report["font_fallbacks"] = subst
        if fonts.missing_glyphs:
            chars = "".join(chr(c) for c in sorted(fonts.missing_glyphs)[:40])
            warns.add("missing-glyphs", "어느 글꼴에도 없는 글자 %d종: %s" % (len(fonts.missing_glyphs), chars))
        report["warnings"] = warns.as_list()
    finally:
        doc.close()
        fonts.cleanup()
    return report


def print_report(rep, out=sys.stdout):
    w = out.write
    w("=" * 70 + "\n")
    w("hwpx2pdf %s\n" % rep.get("version"))
    w("  입력 : %s\n" % rep.get("input"))
    if "pages" in rep:
        w("  출력 : %s  (%d쪽, %s mm, %.1f KB)\n" % (rep.get("output"), rep["pages"], ", ".join(rep.get("page_size_mm", [])), rep.get("bytes", 0) / 1024.0))
    w("  글꼴 매칭 (문서가 요구한 이름 -> 실제로 쓴 글꼴)\n")
    for f in rep.get("fonts", []):
        flag = {"exact": "일치", "similar-name": "유사 이름", "family+weight": "같은 계열", "alias": "별칭", "substFont": "문서 지정 대체",
                "font-map": "사용자 지정", "FALLBACK": "!! 대체 글꼴"}.get(f["match"], f["match"])
        w("    - %-28s -> %-30s [%s] %s\n" % (f["requested"], f["used"], flag, f["file"] or ""))
    if rep.get("font_fallbacks"):
        w("  ** 글꼴 %d종을 찾지 못해 다른 글꼴로 대체했습니다. 줄 나눔/쪽 수가 원본과 달라질 수 있습니다.\n" % rep["font_fallbacks"])
        w("     해당 글꼴 파일(.ttf/.otf)을 폴더에 넣고 --font-dir 폴더 로 다시 실행하세요.\n")
    if rep.get("png"):
        w("  미리보기 PNG : %s (%s)\n" % (rep["png"]["dir"], rep["png"]["by"]))
    ws = rep.get("warnings") or []
    if ws:
        w("  경고 %d건\n" % len(ws))
        for m in ws:
            w("    - %s\n" % m)
    w("=" * 70 + "\n")


def main(argv=None):
    ap = argparse.ArgumentParser(description="HWPX -> PDF 직접 변환기 (한컴오피스 불필요)")
    ap.add_argument("input", help="입력 .hwpx 파일")
    ap.add_argument("-o", "--output", help="출력 PDF 경로 (기본: 입력과 같은 이름.pdf)")
    ap.add_argument("--font-dir", action="append", default=[], help="글꼴 폴더 또는 글꼴 zip (여러 번 지정 가능)")
    ap.add_argument("--font-map", action="append", default=[], help='글꼴 강제 지정  예: --font-map "휴먼명조=KoPub바탕체 Medium"')
    ap.add_argument("--no-system-fonts", action="store_true", help="시스템 글꼴을 찾지 않음")
    ap.add_argument("--png", metavar="DIR", help="쪽별 PNG 미리보기를 이 폴더에 저장")
    ap.add_argument("--dpi", type=int, default=110, help="PNG 해상도 (기본 110)")
    ap.add_argument("--list-fonts", action="store_true", help="글꼴 매칭 결과만 출력하고 끝냄")
    ap.add_argument("--strict-fonts", action="store_true", help="대체 글꼴을 썼으면 종료 코드 2")
    ap.add_argument("--no-pip", action="store_true", help="없는 패키지를 pip 로 설치하지 않음")
    ap.add_argument("--report", metavar="JSON", help="결과 보고를 JSON 파일로도 저장")
    ap.add_argument("--version", action="version", version=__version__)
    a = ap.parse_args(argv)
    fmap = {}
    for m in a.font_map:
        if "=" in m:
            k, v = m.split("=", 1)
            fmap[k.strip()] = v.strip()
    try:
        rep = convert(a.input, a.output, a.font_dir, fmap, a.png, a.dpi, not a.no_system_fonts, not a.no_pip, a.list_fonts)
    except Exception as e:
        sys.stderr.write("[hwpx2pdf] 실패: %s: %s\n" % (type(e).__name__, e))
        if os.environ.get("HWPX2PDF_DEBUG"):
            raise
        return 1
    print_report(rep)
    if a.report:
        with open(a.report, "w", encoding="utf-8") as f:
            json.dump(rep, f, ensure_ascii=False, indent=2)
    if a.strict_fonts and rep.get("font_fallbacks"):
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
