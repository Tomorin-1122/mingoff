# -*- coding: utf-8 -*-
"""部院大臣年表（南京）解析（2026-11-22，Paddle 版）。

vol2 PDF 260–482（书页 1522–1744，永樂廿二年 1424 – 崇禎十七年 1644；
书页 = PDF + 1262；PDF 259 = 扉页）。

版式（p260/p261/p482 实证）：
  * **全书固定 10 线结构**：顶框 + 表头分隔 + 7 行带分隔 + 底框；8 行带 =
    [吏部,戶部,禮部,兵部,刑部,工部,總督糧儲,都察院]；表头带 ~35.5pt、
    行带 ~61pt、底带 ~77pt，页间整体 ±5px 漂移 → 逐页最长连续暗游程检线
    （bridge=3 容断）+ h0 节奏重建补缺线；**淡线页二级检线**（行暗数>170
    @灰度254 候选按规范网格吸附拟合，一致性 std<4 才采信——文字行吸附不上）；
  * **奇偶书页双版式**：偶书页（PDF 奇数）带左标签列（x∈[140,265] 竖排件，
    单字/连写框混出，按带聚簇拼短语），奇书页无标签（人名左移 x≈150）；
  * 行带列出**当年在任者全员**（在职无注=无事件；兼任跨带重列，如張本
    1424 兵部/都察院/總督糧儲三带同现）；带内 1–4 栏（栏 x 聚簇），
    栏内可纵叠多人（p482 禮部 6 人两栏）；
  * 注在名下方（x≈名+33）：**挂同栏最近上方名块**；
  * 年份头「永樂廿二年 甲辰 （1424）」式；**双页年**（1508/1523/1639）：
    续页无年份头，年按锚插值（前后锚年差 1 → 续页归前年；差 2 → 中页
    补年，p477「(139)」残头即 1639）。
产出 vol2_njbuyuan_entries.json + review。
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
RAW = ROOT / "_scratch/vol2nj/raw_njbuyuan"
OUT = ROOT / "src/mingoff/data/vol2_njbuyuan_entries.json"
REVIEW = ROOT / "src/mingoff/data/vol2_njbuyuan_review.json"
LO, HI = 260, 482
BOOK_OFFSET = 1262          # 书页 = PDF + 1262
DATASET = "部院大臣年表（南京）"
VOL2 = Path(r"D:\北山研史\明代职官\明代职官年表_第2册_(张德信著)_(z-library.sk,_1lib.sk,_z-lib.sk).pdf")

OFFICES = ["吏部", "戶部", "禮部", "兵部", "刑部", "工部", "總督糧儲", "都察院"]
S2T_CHAR = {"户": "戶", "礼": "禮", "粮": "糧", "储": "儲", "总": "總"}
# 连写标签的精确变体（不做子串 replace——级联膨胀教训见 2026-11-22 轮）
LABEL_VARIANT = {"總糧儲": "總督糧儲", "督糧儲": "總督糧儲", "糧儲": "總督糧儲",
                 "總督": "總督糧儲", "總督糧": "總督糧儲", "总督糧儲": "總督糧儲",
                 "總督粮储": "總督糧儲", "糧儲總督": "總督糧儲", "糧總督": "總督糧儲"}
LABEL_PIECES = {"吏", "戶", "户", "禮", "礼", "兵", "刑", "工", "部",
                "吏部", "戶部", "户部", "禮部", "礼部", "兵部", "刑部", "工部",
                "總督", "總糧儲", "督", "糧", "粮", "储", "儲", "糧儲",
                "都察院", "總督糧儲", "总督"}
NAME_H = 33                 # 名 33-48（密页 33）/ 注 22-31
COL_GAP = 140               # 栏 x 聚簇阈值
RE_NOTEISH = re.compile(r"[、。，,.；;：:！？·（）()「」『』]"
                        r"|[甲乙丙丁戊己庚辛壬癸][子丑寅卯辰巳午未申酉戌亥]"
                        r"|[0-9０-９]")
RE_PAREN = re.compile(r"[（(]([^）)]*)[）)]")
RE_JUNK_NAME = re.compile(r"^[A-Za-z@._0-9]+$")
RE_FOOTER = re.compile(r"^[·.。0-9０-９]+$")
RE_WM = re.compile(r"^[A-Za-z0-9]{1,4}$")   # 超星水印碎片 DG/PDG/OGO/6G
# 官衔词碎片守卫（真人名不含；卿/起 等名字常用字不列——陰武卿/李起元 实证）
RE_OFFICEISH = re.compile(
    r"尚書|侍郎|右侍|左侍|御史|總督|巡撫|糧儲|參政|參議|副使|僉事|郎中|主事"
    r"|右都|左都|吏尚|戶尚|户尚|禮尚|礼尚|兵尚|刑尚|工尚")
RE_CJK = re.compile(r"[\u4e00-\u9fff]")

SAFE_S2T = {"吴": "吳", "黄": "黃", "吕": "呂", "蒋": "蔣", "陈": "陳", "冲": "沖",
            "凯": "凱", "刘": "劉", "杨": "楊", "万": "萬", "云": "雲", "张": "張",
            "赵": "趙", "马": "馬", "许": "許", "郑": "鄭", "谢": "謝", "卢": "盧",
            "韦": "韋", "孙": "孫", "东": "東", "车": "車", "贝": "貝", "齐": "齊",
            "龙": "龍", "叶": "葉", "丰": "豐", "广": "廣", "庆": "慶", "荣": "榮",
            "荫": "蔭", "盖": "蓋", "释": "釋", "钊": "釗", "钗": "釵",
            # 本表实测补充（opencc 对照 + 人名域核验；范/岳/余/于/涂/游/栗/强/
            # 台/采/游 等繁体合法姓氏字不映射——宁保守）
            "贞": "貞", "鲁": "魯", "参": "參", "焕": "煥", "悦": "悅", "鹏": "鵬",
            "瑶": "瑤", "晋": "晉", "鉴": "鑑", "荆": "荊", "静": "靜", "鲂": "魴",
            "彦": "彥", "凤": "鳳", "肿": "腫", "训": "訓", "韩": "韓", "冯": "馮",
            "减": "減", "钫": "鈁", "翘": "翹", "挚": "摯", "禄": "祿", "户": "戶"}


def norm_name(t: str) -> str:
    return "".join(SAFE_S2T.get(c, c) for c in t)

# 相对结构（zoom1，三张清晰页 rel 均值；页间可整体平移 ±5 + 微拉伸 ±6）
REL = [0.0, 35.75, 96.3, 157.2, 218.7, 278.8, 340.2, 401.3, 462.2, 538.5]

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
    """检线：run(b3, 灰度254) > 115 且簇厚 ≤4 行（印刷框线细而长；
    文字行 run ≤88 或簇厚 >4 被滤）。淡线页靠低阈值容断。"""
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
        if len(g) <= 4:
            cs.append(sum(g) / len(g))
        else:                       # 厚簇 = 文字行贴线：取 run 峰值行
            peak = max(g, key=lambda y: runs[y])
            cs.append(float(peak))
    _lines_cache[pdf] = cs
    return cs


def reconstruct(pdf: int) -> tuple[list[float], list[str]]:
    """10 线重建：顶锚 A + 相对结构，实测线吸附（±8），缺槽邻域插值。"""
    notes: list[str] = []
    cands = page_lines(pdf)
    if not cands:
        return [], ["零线候选"]
    # A（顶框位置）估计：c-r ∈ [55,85] 的组合取中位
    ests = sorted(c - r for c in cands for r in REL if 55 <= c - r <= 85)
    if not ests:
        return [], ["无顶锚估计"]
    A = ests[len(ests) // 2]
    # 迭代吸附
    real: dict[int, float] = {}
    for _ in range(3):
        for i, r in enumerate(REL):
            ideal = A + r
            near = [c for c in cands if abs(c - ideal) <= 8]
            if near:
                real[i] = min(near, key=lambda c: abs(c - ideal))
            else:
                real.pop(i, None)
        if real:
            A = sum(c - REL[i] for i, c in real.items()) / len(real)
        else:
            break
    # 缺槽插值（REL 加权投影到最近实线邻居）
    lines = [None] * 10
    for i, c in real.items():
        lines[i] = c
    idx = [i for i in range(10) if lines[i] is not None]
    if not idx:
        return [], ["无实线"]
    for i in range(10):
        if lines[i] is not None:
            continue
        lo = max((j for j in idx if j < i), default=None)
        hi = min((j for j in idx if j > i), default=None)
        if lo is None:
            lines[i] = lines[hi] - (REL[hi] - REL[i])
        elif hi is None:
            lines[i] = lines[lo] + (REL[i] - REL[lo])
        else:
            t = (REL[i] - REL[lo]) / (REL[hi] - REL[lo])
            lines[i] = lines[lo] + t * (lines[hi] - lines[lo])
    lines = [round(v, 1) for v in lines]
    n_synth = 10 - len(real)
    if n_synth:
        notes.append(f"{n_synth} 槽插值(实线{len(real)})")
    # 体检：带高合理
    gaps = [round(lines[i + 1] - lines[i], 1) for i in range(9)]
    if not (28 <= gaps[0] <= 46) or not (70 <= gaps[-1] <= 88) \
            or any(not (54 <= g <= 70) for g in gaps[1:-1]):
        notes.append(f"间距异常 {gaps}")
    return lines, notes


def band_of(y3: float, h3: int, lines: list[float]) -> int:
    """zoom3 (y,h) 框中心归带：0=表头带，1..8=行带，-1=框外。
    中心点对 ±4 级插值误差与框顶垫（Paddle 框顶可比线高 ~1pt）稳健。"""
    y = (y3 + h3 / 2.0) / 3.0
    if not lines or y < lines[0] or y > lines[-1]:
        return -1
    for i in range(len(lines) - 1):
        if lines[i] <= y < lines[i + 1]:
            return i
    return -1


def _name_split(t: str) -> tuple[str, str] | None:
    """名块判定：返回 (person, 括注) 或 None。「趙焕(未赴)」型括注名支持。
    注碎片守卫：是年/是歲 领起、官衔词内嵌（侍遷/吏尚/南戶右侍 型）——
    真人名不含这些（李遷/李起元/陰武卿 实证保留）。"""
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

    for pdf in sorted(pages):
        rows = pages[pdf]
        lines, notes = reconstruct(pdf)
        if len(lines) != 10:
            review.append({"kind": "结构异常", "pdf": pdf, "notes": notes})
            continue
        if notes:
            review.append({"kind": "结构体检", "pdf": pdf, "notes": notes})
        # 年份头（表头带）
        yr = None
        for t, x, y, h in sorted(rows, key=lambda r: r[2]):
            if band_of(y, h, lines) != 0:
                continue
            m = RE_YEAR_FULL.search(t) or RE_YEAR_BARE.search(t)
            if m:
                v = int(m.group(2)) if (m.lastindex or 0) >= 2 and m.group(2) \
                    else int(m.group(1))
                if 1420 <= v <= 1660:
                    yr = v
                break
        raw_year[pdf] = yr
        if yr is None:
            review.append({"kind": "缺年份头", "pdf": pdf, "notes": notes})

        labeled_boxes = [(t, x, y, h) for t, x, y, h in rows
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
                by_lb[band_of(y, h, lines)].append((y, t))
            for b, items in by_lb.items():
                items.sort()
                raw = "".join(t for _, t in items)
                raw = "".join(S2T_CHAR.get(c, c) for c in raw)
                raw = LABEL_VARIANT.get(raw, raw)
                label_of[b] = raw
                if raw not in OFFICES:
                    review.append({"kind": "标签异常", "pdf": pdf, "band": b,
                                   "label": raw})

        by_band = defaultdict(list)
        for t, x, y, h in rows:
            if t in {"官", "職", "年", "代"} or "明代職官年表" in t \
                    or "部院大臣年表" in t:
                continue
            b = band_of(y, h, lines)
            if b >= 1 and x >= xmin and len(t) <= 30:
                by_band[b].append((t, x, y, h))

        for b in range(1, 9):
            items = by_band.get(b, [])
            if not items:
                continue
            office_raw = label_of.get(b, OFFICES[b - 1])
            office = office_raw if office_raw in OFFICES else OFFICES[b - 1]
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
            # 远列单字名提升（p363 張績 型：同带有他人名故不触发空带提升，
            # 名框第二字被吞成单字且 x 开新列；须有同列下方注文佐证——
            # 水印孤字（湖/欧 型，无下方注文）不提升）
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
            # 新列孤儿名提升（陰武卿 h=32 型：小号名被当注，且其 x 开新列）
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
            attach: dict[tuple, list] = defaultdict(list)   # 键=名块 tuple 值
            orphans = []
            for t, x, y, h in notes_b:
                # 水印孤字（湖/欧 型：右下区单 CJK 字）不挂名，只留 review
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
                        review.append({"kind": "junk人名", "pdf": pdf,
                                       "year": yr, "band": b,
                                       "person": person, "x": x, "y": y})
                        continue
                    ent = {
                        "year": yr, "band": b, "office": office,
                        "office_raw": office_raw,
                        "person": person, "note": note,
                        "book_page": pdf + BOOK_OFFSET, "pdf": pdf,
                        "x": x, "y": y,
                        "office_status": "label" if labeled else "row-order",
                    }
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
                final_year[p] = y1 + 1 + i  # 逐年补（p477=1639 型）
        else:
            for p in range(a1 + 1, a2):
                final_year[p] = None
            review.append({"kind": "年插值失败", "between": [a1, a2],
                           "years": [y1, y2]})
    last_a, last_y = anchors[-1]
    final_year[last_a] = last_y
    for e in entries:
        e["year"] = final_year.get(e["pdf"])
        if e["year"] is None:
            review.append({"kind": "无年份条目", "pdf": e["pdf"],
                           "person": e["person"]})

    meta = {
        "dataset": DATASET,
        "source": "张德信《明代职官年表》第2册 部院大臣年表(南京) PDF 260–482"
                  "（书页 1522–1744，永樂廿二年1424–崇禎十七年1644）；PaddleOCR"
                  " + 固定10线结构重建（ocr_njbuyuan.py）",
        "page_offset": BOOK_OFFSET,
        "band_rule": "8行带=[吏部,戶部,禮部,兵部,刑部,工部,總督糧儲,都察院]；"
                     "行带列出当年在任者全员；兼任跨带重列；带内 1–4 栏；"
                     "偶书页标签列直读、奇书页行序",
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
    for e in entries[:8]:
        print(f"  {e['year']} {e['office']:<5} {e['person']:<4} | {e['note'][:30]}")
