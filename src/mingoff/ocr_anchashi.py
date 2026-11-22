# -*- coding: utf-8 -*-
"""提刑按察使年表解析（2026-11-21）。与布政使同属 vol4，但**版式根本不同**：

  1. **无省标签列**：仅表首页 p395 印 14 行标签（北平/山東/山西/河南/陝西/四川/江西/
     湖廣/浙江/福建/廣東/廣西/雲南/貴州），后续页按固定行序排，**空格行 = 该省当年
     无新命**——纯名字序号会错位，必须用**格线检测**定行界（zoom1 灰度、横向暗像
     素比 ≥0.22、成簇取心；高带 >1.7×中位再用 0.12 阈值补内线）；
  2. 一页两年双栏（早期）或单年整栏（中后期）：双年份头 x 距 >500 → 中点分栏，
     虚拟键 page*2-1 / page*2，书页 = (key+1)//2 + 3177；
  3. 行内多人 = 同年先后接替：大字名（box 高 ≥45）各起一块，小字注（<45）按 x 最
     近左邻名块归属；页眉/页码/斜表头经 band 越界自然剔除；
  4. CBDB 铁锚验证：周新 1405=雲南（b13）、王英 1404=陝西（b5）——**b1=北平..b14=貴州**
     行序在 1405 成立；其余年代页 band→省份由诊断输出 + CBDB 批量一致性核定。
输出：vol4_anchashi_entries.json（entries 带 band 索引，省份映射在组装轮定）+ review。
"""
from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
sys.stdout.reconfigure(encoding="utf-8")

import fitz
import numpy as np

from mingoff.ocr_jingqing import RE_YEAR_FULL, RE_YEAR_BARE

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "_scratch/vol34/raw_anchashi"
OUT = ROOT / "src/mingoff/data/vol4_anchashi_entries.json"
REVIEW = ROOT / "src/mingoff/data/vol4_anchashi_review.json"
LO, HI = 395, 635            # 394 = 题名页，无内容
PAGE_OFFSET = 3177
DATASET = "提刑按察使年表"
VOL4 = Path(r"D:\北山研史\明代职官\明代职官年表_(第4册)_(张德信)_(z-library.sk,_1lib.sk,_z-lib.sk).pdf")

NAME_H = 45          # zoom3 姓名框高下限（名 50-67 / 注 36-42）
PROVINCES = frozenset((
    "北平", "山東", "山東", "山西", "河南", "陝西", "四川", "江西",
    "湖廣", "浙江", "福建", "廣東", "廣西", "雲南", "貴州", "交阯",
    # 印本标签偶用简体（正統五年页实证「陕西」）
    "陕西", "山东", "山西", "河南", "四川", "江西", "湖广", "浙江",
    "福建", "广东", "广西", "云南", "贵州", "交趾", "北平"))
RE_JUNK_NAME = re.compile(r"^[A-Za-z@._0-9]+$")   # 扫描伪影/邮箱/字母串
# 注折行冒名块：含标点/序数/干支/是年，或官名开头，或 3+ 字以动讫尾
RE_NOTEISH = re.compile(r"[、。，.；]|是年|[甲乙丙丁戊己庚辛壬癸][子丑寅卯辰巳午未申酉戌亥]")
RE_OFFICEISH = re.compile(
    r"^(御史|指揮|同知|僉事|副使|長史|主事|郎中|给事|按副|按僉|布使|都事|經歷|通判|知府)")
RE_TAIL_VERB = re.compile(r"(遷|改|降|卒)$")
RE_PAREN = re.compile(r"[（(]([^）)]*)[）)]")
SKIP_TEXTS = {"官職", "年代"}       # 斜表头（表首页）与重印页眉杂字
PROV14L = ["北平", "山東", "山西", "河南", "陝西", "四川", "江西", "湖廣",
           "浙江", "福建", "廣東", "廣西", "雲南", "貴州"]
ERA_PROVS = ((1368, 1406, PROV14L), (1407, 1432, PROV14L + ["交阯"]),
             (1433, 1644, PROV14L[1:]))
# Paddle 简体输出归一（同人物跨页黄/黃、吴/吳分裂实证；只收姓氏/名字常用且
# 简繁一一对应的字，于/钟/乾等多对应字不收）
SAFE_S2T = {"吴": "吳", "黄": "黃", "吕": "呂", "蒋": "蔣", "陈": "陳", "冲": "沖",
            "凯": "凱", "刘": "劉", "杨": "楊", "万": "萬", "云": "雲", "张": "張",
            "赵": "趙", "马": "馬", "许": "許", "郑": "鄭", "谢": "謝", "卢": "盧",
            "韦": "韋", "孙": "孫", "东": "東", "车": "車", "贝": "貝", "齐": "齊",
            "龙": "龍", "叶": "葉", "丰": "豐", "广": "廣", "庆": "慶", "荣": "榮",
            "荫": "蔭", "盖": "蓋", "郑": "鄭", "释": "釋", "钊": "釗", "钗": "釵"}


def norm_name(t: str) -> str:
    return "".join(SAFE_S2T.get(c, c) for c in t)
LINE_X0, LINE_X1 = 60, 540     # zoom1 表格横线采样窗口


def name_like(t: str) -> bool:
    """人名判定：≤4 字、无注词标点、非官名开头、非动讫尾（复姓 4 字保留）。"""
    if len(t) > 4 or RE_NOTEISH.search(t) or RE_OFFICEISH.match(t):
        return False
    if len(t) >= 3 and RE_TAIL_VERB.search(t):
        return False
    return True

_lines_cache: dict[int, list[float]] = {}


def _cluster(ys: list[int], gap: int = 2) -> list[float]:
    groups: list[list[int]] = []
    for y in ys:
        if groups and y - groups[-1][-1] <= gap:
            groups[-1].append(y)
        else:
            groups.append([y])
    return [sum(g) / len(g) for g in groups]


def _candidates(arr: np.ndarray, th: int) -> list[float]:
    seg = arr[:, LINE_X0:LINE_X1]
    full = (seg < th).sum(axis=1) / (LINE_X1 - LINE_X0)
    cand = [y for y in range(arr.shape[0]) if full[y] > 0.25]
    return _cluster(cand)


def _strongest(cs: list[float], full: np.ndarray, lo: int, hi: int) -> float | None:
    sub = [(full[int(y)], y) for y in cs if lo <= y <= hi]
    return max(sub)[1] if sub else None


def _rhythm(arr: np.ndarray, th: int, force_rows: int | None = None) -> list[float] | None:
    cs = _candidates(arr, th)
    if len(cs) < 8:
        return None
    full = (arr[:, LINE_X0:LINE_X1] < th).sum(axis=1) / (LINE_X1 - LINE_X0)
    top = _strongest(cs, full, 70, 100)
    bottom = _strongest(cs, full, 740, 790)
    if top is None or bottom is None or bottom - top < 500:
        return None
    # 表头分隔线不设先验窗（早期双栏页 ~54px、成熟期单栏页 ~25px）——
    # 全扫 top+10..top+95 各候选 sep，按「内部候选点到合成节奏线的距离和」
    # 全局评分取最优 (sep, N)，杜绝固定窗选错导致的 ±1 行毛刺。
    # 合成 sep 候选：真分隔线可能淡到无候选（p426 实证 85px「表头带」实为
    # 表头+首行合并），用全域行高节奏外推 top+k·h0glob
    all_gaps = [b - a for a, b in zip(cs, cs[1:]) if 33 <= b - a <= 72]
    h0glob = sorted(all_gaps)[len(all_gaps) // 2] if all_gaps else None
    sep_cands = [y for y in cs if top + 10 <= y <= top + 95]
    if h0glob:
        for k in (1, 2, 3):
            sy = top + k * h0glob
            if top + 10 < sy < top + 120 and not any(
                    abs(sy - c) < 6 for c in sep_cands):
                sep_cands.append(sy)
    best = None
    for sep in sep_cands:
        inner = [y for y in cs if sep + 15 < y < bottom - 6]
        if len(inner) < 6:
            continue
        gaps = [b - a for a, b in zip(inner, inner[1:]) if 30 <= b - a <= 66]
        if len(gaps) < 5:
            continue
        h0 = sorted(gaps)[len(gaps) // 2]
        n0 = round((bottom - sep) / h0)
        cands_n = (force_rows,) if force_rows else (n0 - 1, n0, n0 + 1)
        for n in cands_n:
            if not 12 <= n <= 17:
                continue
            h = (bottom - sep) / n
            synth = [sep + k * h for k in range(1, n)]
            score = sum(min(abs(y - s) for s in synth + [sep, bottom])
                        for y in inner)
            if best is None or score < best[0]:
                best = (score, sep, n)
    if best is None:
        return None
    _score, sep, n = best
    h = (bottom - sep) / n
    return [top, sep] + [sep + k * h for k in range(1, n + 1)]


def grid_lines(pdf: int, force_rows: int | None = None) -> list[float]:
    """zoom1 横格线（节奏重建：顶框+表头分隔+等距 N 行到底框）。
    版式实证全页行高均匀（早期 42-45px、成熟期 49-50px），断线/淡线由
    节奏补齐；多档暗度阈值自适应（淡线页需更高阈值）。
    force_rows：邻页众数行数（二次解析时强制，纠正 ±1 行毛刺）。"""
    ck = (pdf, force_rows)
    if ck in _lines_cache:
        return _lines_cache[ck]
    doc = fitz.open(VOL4)
    page = doc[pdf - 1]
    pix = page.get_pixmap(matrix=fitz.Matrix(1, 1), colorspace=fitz.csGRAY)
    arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)
    doc.close()
    out = None
    for th in (200, 215, 230, 242, 250):
        out = _rhythm(arr, th, force_rows)
        if out:
            break
    _lines_cache[ck] = out or []
    return _lines_cache[ck]


def load_split_pages() -> dict[int, list]:
    """双年份头页按 x 中点拆左右虚拟栏；键 page*2-1（左/整页）、page*2（右栏）。"""
    pages: dict[int, list] = {}
    for p in range(LO, HI + 1):
        f = RAW / f"p{p}.jsonl"
        if not f.is_file():
            continue
        d = json.loads(f.read_text(encoding="utf-8").splitlines()[0])
        oc = d["result"]["ocrResults"][0]["prunedResult"]
        rows = []
        for t, b in zip(oc["rec_texts"], oc["rec_boxes"]):
            x, y = int(b[0]), int(b[1])
            if x > 1150 and 1700 < y < 1850:
                continue
            rows.append((t.strip(), x, y, int(b[3]) - int(b[1])))
        hdrs = []
        for t, x, y, h in rows:
            if y > 400:
                continue
            m = RE_YEAR_FULL.search(t) or RE_YEAR_BARE.search(t)
            if m:
                yr = int(m.group(2)) if RE_YEAR_FULL.search(t) else int(m.group(1))
                hdrs.append((x, yr))
        hdrs.sort()
        if len(hdrs) >= 2 and hdrs[-1][0] - hdrs[0][0] > 500:
            mid = (hdrs[0][0] + hdrs[-1][0]) // 2
            pages[p * 2 - 1] = [r for r in rows if r[1] < mid]
            pages[p * 2] = [r for r in rows if r[1] >= mid]
        else:
            pages[p * 2 - 1] = rows
    return pages


def build_ymap(pages: dict[int, list]) -> tuple[dict[int, int], list[dict]]:
    """虚拟键 → 绝对年；缺头页邻居推断（nxt-prev==2 → prev+1），否则 review。"""
    heads: dict[int, int] = {}
    for key, rows in pages.items():
        for t, x, y, h in rows:
            if y > 400:
                continue
            m = RE_YEAR_FULL.search(t) or RE_YEAR_BARE.search(t)
            if m:
                yr = int(m.group(2)) if RE_YEAR_FULL.search(t) else int(m.group(1))
                if key not in heads or yr < heads[key]:
                    heads[key] = yr   # 双栏左页取左头（分栏后每键一个头）
    keys = sorted(heads)
    ymap = dict(heads)
    review = []
    for i in range(len(keys) - 1):
        k0, k1 = keys[i], keys[i + 1]
        gap_keys = k1 - k0 - 1
        if gap_keys <= 0:
            continue
        for k in range(k0 + 1, k1):
            if k in ymap:
                continue
            if ymap[k1] - ymap[k0] == gap_keys:
                ymap[k] = ymap[k0] + (k - k0)
            else:
                review.append({"kind": "缺年份头", "key": k,
                               "prev": (k0, ymap[k0]), "next": (k1, ymap[k1])})
    return ymap, review


def band_of(y: int, lines: list[float]) -> int:
    """zoom3 y → 数据带号（b1 起；0=年份头带，-1=越界）。"""
    y1 = y / 3.0
    if not lines or y1 < lines[0] or y1 > lines[-1]:
        return -1
    for i in range(len(lines) - 1):
        if lines[i] <= y1 < lines[i + 1]:
            return i
    return -1


def blocks_in_band(texts: list[tuple], col_lo: int, col_hi: int) -> list[dict]:
    """带内文本 → 名块（大字起块，小字归最近左邻块）。"""
    inb = [(t, x, y, h) for t, x, y, h in texts if col_lo <= x < col_hi]
    inb.sort(key=lambda r: r[1])
    blocks: list[dict] = []
    for t, x, y, h in inb:
        if h >= NAME_H:
            blocks.append({"person": t, "note": "", "x": x})
        elif blocks:
            best = min(blocks, key=lambda b: abs(b["x"] - x))
            best["note"] += t
    return blocks


PROV_SIMP2TRAD = {"陕西": "陝西", "山东": "山東", "湖广": "湖廣", "广东": "廣東",
                  "广西": "廣西", "云南": "雲南", "贵州": "貴州", "交趾": "交阯"}


def parse_page(key: int, year: int, pages: dict[int, list],
               force_rows: int | None, entries: list, review: list,
               band_stats: dict, label_keys: set | None = None) -> None:
    pdf = (key + 1) // 2
    rows = pages[key]
    lines = grid_lines(pdf, force_rows)
    mode = "grid"
    # 标签锚点：重印标签页（≥5 省名）一律以标签为行锚——格线失败页
    # （成化廿三/嘉靖四十实证）与格线成功但节奏选错 sep 的重印页
    # （p563 万历元年实证，王世貞误挂江西）都由标签直读兜住。
    labs = sorted({(t, y) for t, x, y, h in rows
                   if t in PROVINCES and x < 420 and y > 400}, key=lambda r: r[1])
    dedup: list[list] = []
    for t, y in labs:
        if dedup and y - dedup[-1][1] <= 12:
            dedup[-1][1] = (dedup[-1][1] + y) // 2
            continue
        dedup.append([PROV_SIMP2TRAD.get(t, t), y])
    seqs = ([["山東", "山西", "河南", "陝西", "四川", "江西", "湖廣", "浙江",
              "福建", "廣東", "廣西", "雲南", "貴州"]],
            [["北平"] + ["山東", "山西", "河南", "陝西", "四川", "江西", "湖廣",
                         "浙江", "福建", "廣東", "廣西", "雲南", "貴州"]],
            [["北平"] + ["山東", "山西", "河南", "陝西", "四川", "江西", "湖廣",
                         "浙江", "福建", "廣東", "廣西", "雲南", "貴州", "交阯"]])
    best = None
    for seq in seqs:
        seq0 = seq[0]
        pos = {p: i for i, p in enumerate(seq0)}
        if not all(p in pos for p, _y in dedup):
            continue
        order = [pos[p] for p, _y in dedup]
        if order != sorted(order):
            continue
        score = len(seq0) - len(dedup)     # 缺标签越少越优
        if best is None or score < best[0]:
            best = (score, seq0)
    era_seq = None
    for lo, hi, n in ((1368, 1406, 14), (1407, 1432, 15), (1433, 1644, 13)):
        if lo <= year <= hi:
            era_seq = seqs[0 if n == 13 else (1 if n == 14 else 2)][0]
            break
    # 守卫 = 对齐序列与时代规范序列一致（OCR 漏检标签由补锚解决，
    # 计数不必恰好；序列不符的 13 标签页可能实为 era1/2 页误配，回退格线）
    if best is not None and len(dedup) >= 5 and best[1] == era_seq:
        mode = "labels"
        seq0 = best[1]
        label_ys: list[list] = [[p, y] for p, y in dedup]
        have = {p: y for p, y in dedup}
        # 缺失标签锚补全：中点内插；缺首/尾锚按检出标签的中位行距外推
        # （旧式 min/max 外推会把首锚压到与次锚重合——p3690/p563 实证）
        dys = sorted(b - a for a, b in zip([y for _p, y in dedup],
                                           [y for _p, y in dedup][1:]))
        step = dys[len(dys) // 2] if dys else 150
        for i, p in enumerate(seq0):
            if p in have:
                continue
            prev_y = next((have[q] for q in reversed(seq0[:i]) if q in have), None)
            next_y = next((have[q] for q in seq0[i + 1:] if q in have), None)
            if prev_y and next_y:
                label_ys.append([p, (prev_y + next_y) // 2])
            elif next_y:
                label_ys.append([p, next_y - step])
            elif prev_y:
                label_ys.append([p, prev_y + step])
        label_ys.sort(key=lambda r: r[1])
        nbands = len(label_ys)
        lab_cols: set[int] = set()
        if label_keys is not None:
            label_keys.add(key)
    elif len(lines) >= 3:
        nbands = len(lines) - 1
        # 标签列剔除（不足 5 个标签的残页：同 x 桶 ≥3 省名仍剔）
        lab_x: dict[int, int] = defaultdict(int)
        for t, x, y, h in rows:
            if t in PROVINCES:
                lab_x[x // 60 * 60] += 1
        lab_cols = {xb for xb, n in lab_x.items() if n >= 3}
    else:
        review.append({"kind": "格线不足", "key": key, "pdf": pdf,
                       "n": len(lines), "labels": [p for p, _y in dedup]})
        return
    band_stats[year].append((nbands, mode))
    col_lo = 0
    if key % 2 == 0:          # 右栏：限定本栏 x（左边界=本页双头中点）
        rows_all = rows + pages.get(key - 1, [])
        hdrs = sorted(x for t, x, y, h in rows_all if y <= 400
                      and (RE_YEAR_FULL.search(t) or RE_YEAR_BARE.search(t)))
        col_lo = (hdrs[0] + hdrs[-1]) // 2 if len(hdrs) >= 2 else 0
    # 检出标签（x<420）→ era 位置偏移校正（陕西标签 126 页断续印刷实证）
    era_provs = None
    for lo, hi, provs in ERA_PROVS:
        if lo <= year <= hi:
            era_provs = provs
            break
    shift = 0
    det = [(PROV_SIMP2TRAD.get(t, t), band_of(y, lines))
           for t, x, y, h in rows
           if mode == "grid" and t in PROVINCES and x < 420 and y > 400
           and band_of(y, lines) >= 1]
    offs = set()
    for lp, ob in det:
        if lp in era_provs:
            offs.add(ob - (era_provs.index(lp) + 1))
    if len(offs) == 1 and len(det) >= 1 and len(det) * 2 > len(set(p for p, _o in det)):
        shift = next(iter(offs))
        if shift:
            review.append({"kind": "带偏移校正", "key": key, "year": year,
                           "shift": shift, "labels": det[:4]})
    by_band: dict[int, list] = defaultdict(list)
    for t, x, y, h in rows:
        if t in PROVINCES and (x < 260 or x // 60 * 60 in lab_cols):
            continue          # 标签列文本一律不入名块（126 页陕西假名实证）
        if t in SKIP_TEXTS or "年表" in t:
            continue
        if mode == "labels" and any(
                t == lp and abs(y - ly) <= 14 for lp, ly in label_ys):
            continue          # 标签锚文本自身不入名块
        if mode == "grid":
            b = band_of(y, lines) - shift
        else:                 # 标签锚点：最近标签行
            b = min(range(len(label_ys)),
                    key=lambda i: abs(label_ys[i][1] - y)) + 1
        if b >= 1:
            by_band[b].append((t, x, y, h))
    for b, texts in sorted(by_band.items()):
        for blk in blocks_in_band(texts, col_lo, 10 ** 6):
            blk["person"] = norm_name(blk["person"])
            blk["note"] = norm_name(blk["note"])
            if RE_JUNK_NAME.search(blk["person"]) or len(blk["person"]) < 2:
                review.append({"kind": "junk人名", "key": key, "year": year,
                               "band": b, "person": blk["person"]})
                continue
            if not name_like(blk["person"]):
                # 注折行/注碎块：挂回左邻名块（x 更小且同带），否则 review
                prev = [e for e in entries
                        if e["key"] == key and e["band"] == b
                        and e["x"] <= blk["x"]]
                if prev:
                    prev[-1]["note"] += blk["person"] + blk["note"]
                    continue
                review.append({"kind": "名块误判", "key": key, "year": year,
                               "band": b, "person": blk["person"]})
                continue
            paren = RE_PAREN.search(blk["person"])
            if paren:         # 「朱珮(未任)」→ 人名 + 注
                blk["note"] = paren.group(1) + blk["note"]
                blk["person"] = blk["person"][:paren.start()].strip()
            e = {"year": year, "band": b, "nbands": nbands,
                 "person": blk["person"], "note": blk["note"],
                 "book_page": pdf + PAGE_OFFSET, "key": key, "x": blk["x"]}
            if mode == "labels":
                lt = label_ys[b - 1][0]
                e["province"] = PROV_SIMP2TRAD.get(lt, lt)
            entries.append(e)


def parse():
    pages = load_split_pages()
    ymap, review = build_ymap(pages)
    band_stats: dict[int, list] = defaultdict(list)
    entries: list[dict] = []
    # 第一遍：自适应行数；记录各年行数用于众数校正
    keys = [k for k in sorted(pages) if k in ymap]
    label_keys: set = set()
    for key in keys:
        parse_page(key, ymap[key], pages, None, entries, review, band_stats,
                   label_keys)
    # 时代行数（硬编码三段，边界三方印证：年份头 dump、重印标签页、CBDB 锚）：
    # 1368-1406 = 14 行 [北平..貴州]；1407-1432 = 15 行 [北平空..貴州,交阯]；
    # 1433 起 = 13 行 [山東..貴州]。交阯司 1407 置、宣德间撤（表内行至 1432）。
    ERA_ROWS = ((1368, 1406, 14), (1407, 1432, 15), (1433, 1644, 13))

    def era_rows(y: int) -> int | None:
        for lo, hi, n in ERA_ROWS:
            if lo <= y <= hi:
                return n
        return None

    year_rows = {y: sorted(bs)[len(bs) // 2][0] for y, bs in band_stats.items()}
    redo = []
    for key in keys:
        y = ymap[key]
        er = era_rows(y)
        nb = year_rows.get(y)
        if er and nb and nb != er + 1 and key not in label_keys:
            redo.append((key, y, er, nb))
    from collections import Counter as _C
    print("首遍逐时代 nbands 分布:",
          {n: _C(year_rows.get(y) for y in range(lo, hi + 1) if y in year_rows)
           for lo, hi, n in ERA_ROWS})
    if redo:
        print(f"二次解析（行数毛刺 {len(redo)} 页）:",
              [(y, nb, er) for _k, y, er, nb in redo[:14]])
        for key, y, er, _nb in redo:
            entries[:] = [e for e in entries if e["key"] != key]
            review[:] = [r for r in review if r.get("key") != key]
            parse_page(key, y, pages, er, entries, review, band_stats)
    print("末遍逐时代 nbands 分布:",
          {n: _C(e2["nbands"] for e2 in entries if lo <= e2["year"] <= hi)
           for lo, hi, n in ERA_ROWS})
    meta = {
        "dataset": DATASET,
        "source": "张德信《明代职官年表》第4册 提刑按察使年表 PDF 395–635"
                  "（书页 3572–3812）；PaddleOCR 行框 + 格线节奏重建定行界"
                  "（无省标签版式，行序→省份由 CBDB 批量一致性核定）",
        "page_offset": PAGE_OFFSET,
        "layout": "无省标签；固定行序；空行=无新命；双栏/整栏自适应；"
                  "14行期(北平..貴州)→15行期(+交阯)→13行期(山東..貴州)",
        "entries": len(entries),
    }
    OUT.write_text(json.dumps({"meta": meta, "entries": entries},
                              ensure_ascii=False, indent=1), encoding="utf-8")
    REVIEW.write_text(json.dumps({"meta": meta, "items": review},
                                 ensure_ascii=False, indent=1), encoding="utf-8")
    print("entries:", len(entries), "review:", len(review))
    return entries, review, band_stats, ymap


if __name__ == "__main__":
    entries, review, band_stats, ymap = parse()
    # 诊断：各年 band 数分布（结构变化点）
    from collections import Counter
    cnt = Counter()
    for y, bs in sorted(band_stats.items()):
        cnt.update(bs)
    print("band数分布:", dict(cnt))
    for y in (1368, 1400, 1405, 1410, 1420, 1430, 1450, 1510, 1600, 1640):
        bs = band_stats.get(y)
        es = [(e["band"], e["person"], e["note"][:10])
              for e in entries if e["year"] == y]
        print(f"--- {y}: bands={bs} entries={len(es)}")
        for b, p, n in es[:16]:
            print(f"   b{b}: {p} {n}")