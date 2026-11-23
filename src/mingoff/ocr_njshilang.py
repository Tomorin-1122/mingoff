# -*- coding: utf-8 -*-
"""部院侍郎年表（南京）解析（2026-11-23，Paddle 版）。

vol2 PDF 483–708（书页 1745–1970，永樂十九年 1421 – 崇禎十八年 1645；
书页 = PDF + 1262；PDF 483 = 扉页，708 = 空白末页）。

版式（p484/p500/p534/p600 实证）：
  * **双时代固定线网格**：7 行带时代（1421–1470）9 线、行带 ~71pt；
    **8 行带时代（1471–1645）10 线、行带 ~61pt**——第 7 带新增「提督操江」
    （成化间设提督操江，置于都察院前）。双 REL 自适配：两套网格各拟合并
    按实线吸附数取优（错套网格时实线偏离 ~10pt 不吸附，判别显著）；
  * 8 行带 = [吏部,戶部,禮部,兵部,刑部,工部,**提督操江**,都察院]——六部
    **一带不分左右侍**（office=「X部侍郎」，左/右见注文「兵右侍改」式），
    都察院带=右副都御史/右僉都御史（副职混列），提督操江带=提督操江差委；
  * 行带列出当年在任者全员；兼任跨带重列（簡霄 提督操江+都察院）；
  * 奇偶书页双版式：偶书页带左标签列（「提督操江」标签为**横排双件**
    提督|操江 同 y 并列，join 后 VAR 归一），奇书页无标签人名左移 x≈150；
  * 双页年 1563（三页）/1582/1589 续页无年份头；1599 页无头但非续页
    （前后锚年差 2 → 中页补年）。
产出 vol2_njshilang_entries.json + review。
纪律：人名可自动取；注文只挂干净归属；歧义块标 review。
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
sys.stdout.reconfigure(encoding="utf-8")

import fitz
import numpy as np

from mingoff.ocr_jingqing import RE_YEAR_FULL, RE_YEAR_BARE

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "_scratch/vol2nj/raw_njshilang"
OUT = ROOT / "src/mingoff/data/vol2_njshilang_entries.json"
REVIEW = ROOT / "src/mingoff/data/vol2_njshilang_review.json"
LO, HI = 483, 708
BOOK_OFFSET = 1262          # 书页 = PDF + 1262
DATASET = "部院侍郎年表（南京）"
VOL2 = Path(r"D:\北山研史\明代职官\明代职官年表_第2册_(张德信著)_(z-library.sk,_1lib.sk,_z-lib.sk).pdf")

BAND_BASE = ["吏部", "戶部", "禮部", "兵部", "刑部", "工部", "提督操江", "都察院"]
BAND_BASE_7 = [b for b in BAND_BASE if b != "提督操江"]


def offices_of(n_bands: int) -> list[str]:
    """带序 → office：六部带=部名+侍郎，提督操江/都察院=本名。"""
    out = []
    for b in BAND_BASE if n_bands == 8 else BAND_BASE_7:
        out.append(b + "侍郎" if b.endswith("部") else b)
    return out


S2T_CHAR = {"户": "戶", "礼": "禮", "粮": "糧", "储": "儲", "总": "總"}
LABEL_VARIANT = {"操江提督": "提督操江", "提督": "提督操江", "操江": "提督操江",
                 "督操江": "提督操江", "提操江": "提督操江", "提督操": "提督操江",
                 "總糧儲": "總督糧儲", "督糧儲": "總督糧儲", "糧儲": "總督糧儲"}
LABEL_PIECES = {"吏", "戶", "户", "禮", "礼", "兵", "刑", "工", "部",
                "吏部", "戶部", "户部", "禮部", "礼部", "兵部", "刑部", "工部",
                "總督", "總糧儲", "督", "糧", "粮", "储", "儲", "糧儲",
                "都察院", "總督糧儲", "总督",
                "提督", "操江", "提督操江", "提督操", "督操江", "操江提督"}
NAME_H = 33
COL_GAP = 140
RE_NOTEISH = re.compile(r"[、。，,.；;：:！？·（）()「」『』]"
                        r"|[甲乙丙丁戊己庚辛壬癸][子丑寅卯辰巳午未申酉戌亥]"
                        r"|[0-9０-９]")
RE_PAREN = re.compile(r"[（(]([^）)]*)[）)]")
RE_JUNK_NAME = re.compile(r"^[A-Za-z@._0-9]+$")
RE_FOOTER = re.compile(r"^[·.。0-9０-９]+$")
RE_WM = re.compile(r"^[A-Za-z0-9]{1,4}$")
RE_OFFICEISH = re.compile(
    r"尚書|侍郎|右侍|左侍|御史|總督|巡撫|糧儲|參政|參議|副使|僉事|郎中|主事"
    r"|右都|左都|吏尚|戶尚|户尚|禮尚|礼尚|兵尚|刑尚|工尚|操江")
RE_CJK = re.compile(r"[\u4e00-\u9fff]")

SAFE_S2T = {"吴": "吳", "黄": "黃", "吕": "呂", "蒋": "蔣", "陈": "陳", "冲": "沖",
            "凯": "凱", "刘": "劉", "杨": "楊", "万": "萬", "云": "雲", "张": "張",
            "赵": "趙", "马": "馬", "许": "許", "郑": "鄭", "谢": "謝", "卢": "盧",
            "韦": "韋", "孙": "孫", "东": "東", "车": "車", "贝": "貝", "齐": "齊",
            "龙": "龍", "叶": "葉", "丰": "豐", "广": "廣", "庆": "慶", "荣": "榮",
            "荫": "蔭", "盖": "蓋", "释": "釋", "钊": "釗", "钗": "釵",
            "贞": "貞", "鲁": "魯", "参": "參", "焕": "煥", "悦": "悅", "鹏": "鵬",
            "瑶": "瑤", "晋": "晉", "鉴": "鑑", "荆": "荊", "静": "靜", "鲂": "魴",
            "彦": "彥", "凤": "鳳", "肿": "腫", "训": "訓", "韩": "韓", "冯": "馮",
            "减": "減", "钫": "鈁", "翘": "翹", "挚": "摯", "禄": "祿", "户": "戶"}


def norm_name(t: str) -> str:
    return "".join(SAFE_S2T.get(c, c) for c in t)


# 双时代相对结构（zoom1；页间整体平移 ±5 + 微拉伸）
REL7 = [0.0, 35.5, 106.5, 177.5, 249.0, 320.5, 391.5, 462.0, 538.0]   # 9 线 7 带
REL8 = [0.0, 35.75, 96.3, 157.2, 218.7, 278.8, 340.2, 401.3, 462.2, 538.5]  # 10 线 8 带

_lines_cache: dict[int, list[float]] = {}


def load_pages() -> dict[int, list]:
    pages = {}
    for p in range(LO, HI + 1):
        f = RAW / f"p{p}.jsonl"
        if not f.is_file():
            continue
        d = json.loads(f.read_text(encoding="utf-8").splitlines()[0])
        oc = d["result"]["ocrResults"][0]["prunedResult"]
        rows = []
        for t, b in zip(oc["rec_texts"], oc["rec_boxes"]):
            t = t.strip()
            if not t:
                continue
            x0, y0, x1, y1 = int(b[0]), int(b[1]), int(b[2]), int(b[3])
            if x1 - x0 < 8 or y1 - y0 < 8 or (y1 - y0) > 130:
                continue
            if RE_FOOTER.fullmatch(t) or RE_WM.fullmatch(t):
                continue
            rows.append((t, x0, y0, y1 - y0))
        pages[p] = rows
    return pages


def _cluster(ys, gap=2):
    groups = []
    for y in ys:
        if groups and y - groups[-1][-1] <= gap:
            groups[-1].append(y)
        else:
            groups.append([y])
    return [sum(g) / len(g) for g in groups]


def _longest_run(dark, bridge=3):
    best = cur = gp = 0
    for v in dark:
        if v:
            cur += 1
            gp = 0
        else:
            gp += 1
            if gp > bridge:
                if cur > best:
                    best = cur
                cur = 0
    return max(best, cur)


def page_lines(pdf: int) -> list[float]:
    """检线：run(b3, 灰度254) > 115 且簇厚 ≤4 行。"""
    if pdf in _lines_cache:
        return _lines_cache[pdf]
    doc = fitz.open(VOL2)
    pix = doc[pdf - 1].get_pixmap(matrix=fitz.Matrix(1, 1), colorspace=fitz.csGRAY)
    arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)
    doc.close()
    seg = arr[:, 55:445]
    dark = seg < 254
    n = arr.shape[0]
    runs = [_longest_run(dark[y]) for y in range(n)]
    ys = [y for y in range(n) if runs[y] > 115]
    groups = []
    for y in ys:
        if groups and y - groups[-1][-1] <= 1:
            groups[-1].append(y)
        else:
            groups.append([y])
    cs = []
    for g in groups:
        cs.append(sum(g) / len(g) if len(g) <= 4
                  else float(max(g, key=lambda yy: runs[yy])))
    _lines_cache[pdf] = cs
    return cs


def _fit_rel(cands: list[float], rel: list[float]) -> tuple[list[float] | None, int]:
    """顶锚 A + 相对结构拟合；返回 (lines, 实线吸附数)。"""
    ests = sorted(c - r for c in cands for r in rel if 55 <= c - r <= 85)
    if not ests:
        return None, 0
    A = ests[len(ests) // 2]
    real: dict[int, float] = {}
    for _ in range(3):
        for i, r in enumerate(rel):
            ideal = A + r
            near = [c for c in cands if abs(c - ideal) <= 8]
            if near:
                real[i] = min(near, key=lambda c: abs(c - ideal))
            else:
                real.pop(i, None)
        if real:
            A = sum(c - rel[i] for i, c in real.items()) / len(real)
        else:
            break
    lines = [None] * len(rel)
    for i, c in real.items():
        lines[i] = c
    idx = [i for i in range(len(rel)) if lines[i] is not None]
    if not idx:
        return None, 0
    for i in range(len(rel)):
        if lines[i] is not None:
            continue
        lo = max((j for j in idx if j < i), default=None)
        hi = min((j for j in idx if j > i), default=None)
        if lo is None:
            lines[i] = lines[hi] - (rel[hi] - rel[i])
        elif hi is None:
            lines[i] = lines[lo] + (rel[i] - rel[lo])
        else:
            t = (rel[i] - rel[lo]) / (rel[hi] - rel[lo])
            lines[i] = lines[lo] + t * (lines[hi] - lines[lo])
    return [round(v, 1) for v in lines], len(real)


def _gap_ok(lines: list[float], lo_band: float, hi_band: float) -> bool:
    gaps = [lines[i + 1] - lines[i] for i in range(len(lines) - 1)]
    if not (28 <= gaps[0] <= 46) or not (70 <= gaps[-1] <= 88):
        return False
    return all(lo_band <= g <= hi_band for g in gaps[1:-1])


def reconstruct(pdf: int) -> tuple[list[float], int, list[str]]:
    """双结构自适配重建：REL7(9线/7带) vs REL8(10线/8带) 拟合取优。"""
    notes: list[str] = []
    cands = page_lines(pdf)
    if not cands:
        return [], 0, ["零线候选"]
    best = None
    for rel, n_bands, lo_b, hi_b in ((REL7, 7, 66.0, 78.0), (REL8, 8, 55.0, 68.0)):
        lines, n_real = _fit_rel(cands, rel)
        if lines is None:
            continue
        ok = _gap_ok(lines, lo_b, hi_b)
        score = (n_real + (5 if ok else 0), n_real)
        if best is None or score > best[0]:
            best = (score, lines, n_bands, n_real, ok)
    if best is None:
        return [], 0, ["双结构拟合失败"]
    _, lines, n_bands, n_real, ok = best
    if not ok:
        notes.append("带高越界")
    if n_real < len(lines) - 3:
        notes.append(f"实线仅{n_real}/{len(lines)}")
    return lines, n_bands, notes


def band_of(y3: float, h3: int, lines: list[float]) -> int:
    """zoom3 (y,h) 框中心归带：0=表头带，1..N=行带，-1=框外。"""
    y = (y3 + h3 / 2.0) / 3.0
    if not lines or y < lines[0] or y > lines[-1]:
        return -1
    for i in range(len(lines) - 1):
        if lines[i] <= y < lines[i + 1]:
            return i
    return -1


# ---- 一页两年双栏页（p662: 1599|1600）----
ERA_BASE = {"洪武": 1368, "建文": 1399, "永樂": 1403, "洪熙": 1425, "宣德": 1426,
            "正統": 1436, "景泰": 1450, "天順": 1457, "成化": 1465, "弘治": 1488,
            "正德": 1506, "嘉靖": 1522, "隆慶": 1567, "萬曆": 1573, "泰昌": 1620,
            "天啟": 1621, "崇禎": 1628}
RE_ERA_HEAD = re.compile(r"(洪武|建文|永樂|洪熙|宣德|正統|景泰|天順|成化|弘治|"
                         r"正德|嘉靖|隆慶|萬曆|泰昌|天啟|崇禎)"
                         r"[一二三四五六七八九十廿卅]{1,3}年")
RE_YEAR_HEAD = re.compile(r"[(（]\d{3,4}[)）]")


def cn2int(s: str) -> int:
    """中文纪年数（廿七→27，卅一→31，十九→19）。"""
    n = 0
    for ch in s:
        if ch == "十":
            n = (n or 1) * 10
        elif ch in "廿卄":
            n += 20
        elif ch == "卅":
            n += 30
        else:
            n += "一二三四五六七八九".index(ch) + 1
    return n


def _vertical_divider(pdf: int, x_lo: float, x_hi: float) -> float | None:
    """两栏页的竖直分栏线：head 区间内最长竖暗游程列（zoom1 pt）。"""
    doc = fitz.open(VOL2)
    pix = doc[pdf - 1].get_pixmap(matrix=fitz.Matrix(1, 1), colorspace=fitz.csGRAY)
    arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)
    doc.close()
    seg = arr[90:640, :]
    dark = seg < 254
    best = (0, None)
    for x in range(int(x_lo), int(x_hi) + 1):
        col = dark[:, x]
        b = cur = gp = 0
        for v in col:
            if v:
                cur += 1
                gp = 0
            else:
                gp += 1
                if gp > 3:
                    if cur > b:
                        b = cur
                    cur = 0
        b = max(b, cur)
        if b > best[0]:
            best = (b, x)
    return float(best[1]) if best[0] > 300 else None


def _era_year(text: str) -> int | None:
    m = RE_ERA_HEAD.search(text)
    if m and m.group(1) in ERA_BASE:
        num = re.findall(r"[一二三四五六七八九十廿卅]{1,3}", m.group(0)[len(m.group(1)):])
        if num:
            return ERA_BASE[m.group(1)] + cn2int(num[0]) - 1
    return None


def _name_split(t: str) -> tuple[str, str] | None:
    """名块判定：返回 (person, 括注) 或 None；注碎片守卫同 njbuyuan。"""
    m = RE_PAREN.search(t)
    if m:
        base = t[:m.start()].strip()
        if 1 <= len(base) <= 4 and not RE_NOTEISH.search(base):
            return norm_name(base), m.group(1)
        return None
    if 2 <= len(t) <= 4 and not RE_NOTEISH.search(t):
        if t.startswith(("是年", "是歲")) or RE_OFFICEISH.search(t):
            return None
        return norm_name(t), ""
    return None


def parse():
    pages = load_pages()
    entries: list[dict] = []
    review: list[dict] = []
    raw_year: dict[int, int | None] = {}
    prev_year = None

    for pdf in sorted(pages):
        rows = pages[pdf]
        lines, n_bands, notes = reconstruct(pdf)
        if not lines:
            review.append({"kind": "结构异常", "pdf": pdf, "notes": notes})
            continue
        if notes:
            review.append({"kind": "结构体检", "pdf": pdf, "notes": notes})
        # 年份头（可能双头 = 一页两年双栏，如 p662: 1599|1600）
        heads: list[tuple[int, int | None, str]] = []
        for t, x, y, h in sorted(rows, key=lambda r: r[2]):
            if band_of(y, h, lines) != 0:
                continue
            if not (RE_YEAR_HEAD.search(t) or RE_ERA_HEAD.search(t)):
                continue
            m = RE_YEAR_FULL.search(t) or RE_YEAR_BARE.search(t)
            v = None
            if m:
                v = int(m.group(2)) if (m.lastindex or 0) >= 2 and m.group(2) \
                    else int(m.group(1))
                if not (1400 <= v <= 1660):
                    v = None
            heads.append((x, v, t))
        jobs: list[tuple[list, int | None, str | None]] = []
        if len(heads) >= 2 and heads[-1][0] - heads[0][0] > 300:
            x1, x2 = heads[0][0], heads[-1][0]
            div = _vertical_divider(pdf, x1 / 3.0, x2 / 3.0)
            div_z3 = div * 3.0 if div is not None else (x1 + x2) / 2.0
            left_rows = [r for r in rows if r[1] < div_z3]
            right_rows = [r for r in rows if r[1] >= div_z3]
            yl = heads[0][1] or _era_year(heads[0][2]) or \
                (prev_year + 1 if prev_year else None)
            yr_r = heads[-1][1] or _era_year(heads[-1][2])
            jobs = [(left_rows, yl, "双栏左"), (right_rows, yr_r, "双栏右")]
            raw_year[pdf] = yr_r
            review.append({"kind": "双栏年页", "pdf": pdf,
                           "years": [yl, yr_r], "div": round(div_z3)})
        else:
            yr = heads[0][1] if heads else None
            raw_year[pdf] = yr
            if yr is None:
                review.append({"kind": "缺年份头", "pdf": pdf, "notes": notes})
            jobs = [(rows, yr, None)]
        prev_year = raw_year[pdf] or prev_year

        for rows_h, yr_fixed, half_tag in jobs:
            labeled_boxes = [(t, x, y, h) for t, x, y, h in rows_h
                             if 140 <= x <= 265 and h >= 36
                             and t in LABEL_PIECES
                             and band_of(y, h, lines) >= 1]
            band_set = {band_of(y, h, lines) for t, x, y, h in labeled_boxes}
            labeled = len(band_set) >= 5
            xmin = 265 if labeled else 100

            label_of: dict[int, str] = {}
            if labeled:
                by_lb: dict[int, list] = defaultdict(list)
                for t, x, y, h in labeled_boxes:
                    by_lb[band_of(y, h, lines)].append((y, x, t))
                for b, items in by_lb.items():
                    items.sort(key=lambda r: (round(r[0] / 40), r[1]))
                    raw = "".join(t for _, _, t in items)
                    raw = "".join(S2T_CHAR.get(c, c) for c in raw)
                    raw = LABEL_VARIANT.get(raw, raw)
                    label_of[b] = raw
                    if raw not in BAND_BASE:
                        review.append({"kind": "标签异常", "pdf": pdf, "band": b,
                                       "label": raw, "half": half_tag})

            by_band = defaultdict(list)
            for t, x, y, h in rows_h:
                if t in {"官", "職", "年", "代"} or "明代職官年表" in t \
                        or "部院侍郎年表" in t:
                    continue
                b = band_of(y, h, lines)
                if 1 <= b <= n_bands and x >= xmin and len(t) <= 30:
                    by_band[b].append((t, x, y, h))
            yr = yr_fixed
            yr_src = "fixed" if (yr_fixed is not None and half_tag) else None

            for b in range(1, n_bands + 1):
                items = by_band.get(b, [])
                if not items:
                    continue
                base = BAND_BASE[b - 1] if n_bands == 8 else BAND_BASE_7[b - 1]
                office_raw = label_of.get(b, base)
                if office_raw not in BAND_BASE:
                    office_raw = base
                office = office_raw + "侍郎" if office_raw.endswith("部") else office_raw
                names, notes_b = [], []
                for t, x, y, h in items:
                    sp = _name_split(t)
                    if sp and h >= NAME_H and not RE_JUNK_NAME.fullmatch(t):
                        names.append((t, x, y, h, sp[0], sp[1]))
                    else:
                        notes_b.append((t, x, y, h))
                if not names:
                    single = [(t, x, y, h) for t, x, y, h in notes_b
                              if len(t) == 1 and h >= NAME_H
                              and not RE_NOTEISH.search(t) and RE_CJK.search(t)]
                    for t, x, y, h in single:
                        names.append((t, x, y, h, norm_name(t), ""))
                        notes_b.remove((t, x, y, h))
                        review.append({"kind": "单字名", "pdf": pdf, "year": yr,
                                       "band": b, "person": t, "x": x, "y": y})
                if not names:
                    for t, x, y, h in notes_b:
                        review.append({"kind": "无主注文", "pdf": pdf, "year": yr,
                                       "band": b, "text": t, "x": x, "y": y})
                    continue
                names.sort(key=lambda r: r[1])
                cols: list[list] = []
                for nm in names:
                    if cols and nm[1] - cols[-1][-1][1] <= COL_GAP:
                        cols[-1].append(nm)
                    else:
                        cols.append([nm])
                # 远列单字名提升（同 njbuyuan：须同列下方注文佐证）
                col_max = cols[-1][-1][1] if cols else 0
                for t, x, y, h in list(notes_b):
                    if (len(t) == 1 and h >= 36 and RE_CJK.search(t)
                            and x - col_max > 150
                            and any(nx - 90 <= x <= nx + 10 and y < ny <= y + 120
                                    for nt, nx, ny, nh in notes_b
                                    if (nt, nx, ny, nh) != (t, x, y, h))):
                        notes_b.remove((t, x, y, h))
                        nm = (t, x, y, h, norm_name(t), "")
                        if cols and nm[1] - cols[-1][-1][1] <= COL_GAP:
                            cols[-1].append(nm)
                        else:
                            cols.append([nm])
                        review.append({"kind": "提升名", "pdf": pdf, "year": yr,
                                       "band": b, "person": t, "x": x, "y": y})
                # 栏首单字名提升（p563 董型：单字在同列首名上方、下有注文——
                # 前任离任年与继任同带纵排，首名第二字被吞）
                col_x_now = [sum(n[1] for n in c) / len(c) for c in cols]
                for t, x, y, h in list(notes_b):
                    if not (len(t) == 1 and h >= 36 and RE_CJK.search(t)):
                        continue
                    ci = min(range(len(col_x_now)), key=lambda i: abs(col_x_now[i] - x))
                    col_tops = [n[2] for n in cols[ci]]
                    if col_tops and y < min(col_tops) - 5 and any(
                            nx - 90 <= x <= nx + 10 and y < ny <= y + 120
                            for nt, nx, ny, nh in notes_b
                            if (nt, nx, ny, nh) != (t, x, y, h)):
                        notes_b.remove((t, x, y, h))
                        cols[ci].insert(0, (t, x, y, h, norm_name(t), ""))
                        review.append({"kind": "提升名", "pdf": pdf, "year": yr,
                                       "band": b, "person": t, "x": x, "y": y})
                # 新列孤儿名提升（小号名被当注、x 开新列）
                col_x_pre = [sum(n[1] for n in c) / len(c) for c in cols]
                promoted = []
                for t, x, y, h in list(notes_b):
                    if (2 <= len(t) <= 4 and h >= 30 and RE_CJK.search(t)
                            and not RE_NOTEISH.search(t)
                            and min(abs(x - cx) for cx in col_x_pre) > 100):
                        promoted.append((t, x, y, h))
                for t, x, y, h in promoted:
                    notes_b.remove((t, x, y, h))
                    nm = (t, x, y, h, norm_name(t), "")
                    if nm[1] - cols[-1][-1][1] <= COL_GAP:
                        cols[-1].append(nm)
                    else:
                        cols.append([nm])
                    review.append({"kind": "提升名", "pdf": pdf, "year": yr,
                                   "band": b, "person": t, "x": x, "y": y})
                col_x = [sum(n[1] for n in c) / len(c) for c in cols]
                attach: dict[tuple, list] = defaultdict(list)
                orphans = []
                for t, x, y, h in notes_b:
                    if len(t) == 1 and RE_CJK.search(t) and x > 1150 and y > 1500:
                        review.append({"kind": "孤字垃圾", "pdf": pdf, "year": yr,
                                       "band": b, "text": t, "x": x, "y": y})
                        continue
                    ci = min(range(len(col_x)), key=lambda i: abs(col_x[i] - x))
                    cand_n = [n for n in cols[ci] if n[2] <= y + 25]
                    if cand_n:
                        tgt = max(cand_n, key=lambda n: n[2])
                    elif cols[ci]:
                        tgt = cols[ci][0]
                        orphans.append((t, y))
                    else:
                        orphans.append((t, y))
                        continue
                    attach[tgt].append((y, t))
                for ci, col in enumerate(cols):
                    for t, x, y, h, person, pnote in col:
                        note = pnote + "".join(
                            tt for _, tt in
                            sorted(attach.get((t, x, y, h, person, pnote), [])))
                        if not person:
                            continue
                        ent = {
                            "year": yr, "band": b, "office": office,
                            "office_raw": office_raw,
                            "person": person, "note": note,
                            "book_page": pdf + BOOK_OFFSET, "pdf": pdf,
                            "x": x, "y": y,
                            "office_status": "label" if labeled else "row-order",
                        }
                        if half_tag:
                            ent["half"] = half_tag
                        if len(person) == 1:
                            ent["flag"] = "单字名"
                        entries.append(ent)
                for t, y in orphans:
                    review.append({"kind": "孤注", "pdf": pdf, "year": yr,
                                   "band": b, "text": t, "y": y})

    # ---- 年份插值（双页年/残头页） ----
    anchors = [(p, y) for p, y in sorted(raw_year.items()) if y is not None]
    final_year: dict[int, int] = {}
    for (a1, y1), (a2, y2) in zip(anchors, anchors[1:]):
        final_year[a1] = y1
        n = a2 - a1
        if y2 == y1 + 1:
            for p in range(a1 + 1, a2):
                final_year[p] = y1          # 续页归前年
        elif n - 1 == y2 - y1 - 1:
            for i, p in enumerate(range(a1 + 1, a2)):
                final_year[p] = y1 + 1 + i  # 逐年补（1599 无头页型）
        else:
            for p in range(a1 + 1, a2):
                final_year[p] = None
            review.append({"kind": "年插值失败", "between": [a1, a2],
                           "years": [y1, y2]})
    last_a, last_y = anchors[-1]
    final_year[last_a] = last_y
    for e in entries:
        if e["year"] is None:           # 双栏年页半区已带年份，不覆写
            e["year"] = final_year.get(e["pdf"])
            if e["year"] is None:
                review.append({"kind": "无年份条目", "pdf": e["pdf"],
                               "person": e["person"]})

    meta = {
        "dataset": DATASET,
        "source": "张德信《明代职官年表》第2册 部院侍郎年表(南京) PDF 483–708"
                  "（书页 1745–1970，永樂十九年1421–崇禎十八年1645）；PaddleOCR"
                  " + 双时代固定线网格重建（ocr_njshilang.py）",
        "page_offset": BOOK_OFFSET,
        "band_rule": "七带[吏部..都察院](1421-1470)→八带+提督操江(1471-)；"
                     "六部一带不分左右侍（office=部名侍郎，左右见注文）；"
                     "都察院带=右副都/右僉都混列；行带列出当年在任者全员；"
                     "兼任跨带重列；双页年 1563(三页)/1582/1589/1599 锚插值",
        "entries": len(entries),
    }
    OUT.write_text(json.dumps({"meta": meta, "entries": entries},
                              ensure_ascii=False, indent=1), encoding="utf-8")
    REVIEW.write_text(json.dumps({"meta": meta, "items": review},
                                 ensure_ascii=False, indent=1),
                      encoding="utf-8")
    print("entries:", len(entries), "review:", len(review))
    return entries, review


if __name__ == "__main__":
    entries, review = parse()
    print("office 分布:", dict(Counter(e["office"] for e in entries)))
    yrs = Counter(e["year"] for e in entries)
    print("年份覆盖:", min(y for y in yrs if y), "-", max(y for y in yrs if y),
          f"({len([y for y in yrs if y])} 年)")
    print("review 明细:", Counter(r["kind"] for r in review))
    for e in entries[:10]:
        print(f"  {e['year']} {e['office']:<6} {e['person']:<4} | {e['note'][:30]}")
