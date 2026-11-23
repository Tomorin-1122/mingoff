# -*- coding: utf-8 -*-
"""中書省大臣年表解析（2026-11-22，Paddle 版，取代 10-21 MinerU 试点）。

vol1 PDF 16–29（书页 1–14，洪武元年-十三年，书页 = PDF - 15）。

版式（p17/p25/p29 实证）：
  * 一年一页；左列**竖排官职带**：丞相（左/右 两条子带）、平章政事、
    丞（左/右 两条子带）、參知政事；**带可能因人多换行**（10-21 试点实测
    「某官职人多时另起一行」）→ 固定带序不可靠，改**标签锚定**：
    - 竖排标签 x<230：Paddle 拆单字框（丞@568/相@624）或纵连框（平章政事
      h=130），按 y 窄聚簇拼短语 → 短语 y 范围覆盖哪个格线区间 = 该带 base office；
    - 左/右副标 x∈[230,320]：丞相带→左丞相/右丞相，丞带→左丞/右丞；
  * 带内多人横排（平章四人一行），注在人名下方按最近左邻名块归属；
  * 年份头单年份（洪武元年戊申(1368) 式）。
产出 vol1_zhongshu_entries.json（office 直映）+ review。
纪律：人名可自动取；注文只挂在干净归属的名块下，歧义块标 review。
"""
from __future__ import annotations

import json
import re
import statistics
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
sys.stdout.reconfigure(encoding="utf-8")

import fitz
import numpy as np

from mingoff.ocr_jingqing import RE_YEAR_FULL, RE_YEAR_BARE

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "_scratch/vol1/vol1/raw_zhongshu"
OUT = ROOT / "src/mingoff/data/vol1_zhongshu_entries.json"
REVIEW = ROOT / "src/mingoff/data/vol1_zhongshu_review.json"
LO, HI = 16, 29
BOOK_OFFSET = -15            # 书页 = PDF - 15
DATASET = "中書省大臣年表"
VOL1 = Path(r"D:\北山研史\明代职官\明代职官年表_第1册_(张德信著)_(z-library.sk,_1lib.sk,_z-lib.sk).pdf")

NAME_H = 38                  # zoom3 名 42-44 / 注 25-35
NAME_X_MIN = 330             # 人名区；标签列 x<230、副标 [230,320)
RE_JUNK_NAME = re.compile(r"^[A-Za-z@._0-9()（）]+$")
RE_NOTEISH = re.compile(r"[、。，.；；]|[甲乙丙丁戊己庚辛壬癸][子丑寅卯辰巳午未申酉戌亥]")
RE_PAREN = re.compile(r"[（(]([^）)]*)[）)]")
OFFICES = ["左丞相", "右丞相", "平章政事", "左丞", "右丞", "參知政事"]
SKIP = {"官", "職", "年", "代", "左", "右", "丞相", "丞", "相",
        "平章政事", "參知政事", "参知政事", "明代職官年表"}

_lines_cache: dict[int, list[float]] = {}


def _cluster(ys, gap=2):
    groups = []
    for y in ys:
        if groups and y - groups[-1][-1] <= gap:
            groups[-1].append(y)
        else:
            groups.append([y])
    return [sum(g) / len(g) for g in groups]


def page_lines(pdf: int) -> list[float]:
    """单页 zoom1 横线候选（含注文噪声线）。"""
    if pdf in _lines_cache:
        return _lines_cache[pdf]
    doc = fitz.open(VOL1)
    pix = doc[pdf - 1].get_pixmap(matrix=fitz.Matrix(1, 1), colorspace=fitz.csGRAY)
    arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)
    doc.close()
    X0, X1 = 55, 500
    w = X1 - X0
    rd = (arr[:, X0:X1] < 200).sum(axis=1)
    cs = _cluster([y for y in range(arr.shape[0]) if rd[y] > w * 0.22])
    _lines_cache[pdf] = cs
    return cs


_TEMPLATE: list[float] | None = None


def template_lines(pages_pdfs: list[int]) -> list[float]:
    """跨页共识模板线：印刷框版 13 页同构，注文噪声线被投票淘汰。"""
    global _TEMPLATE
    if _TEMPLATE is not None:
        return _TEMPLATE
    allc = sorted(y for pdf in pages_pdfs for y in page_lines(pdf))
    groups = []
    for y in allc:
        if groups and y - groups[-1][-1] <= 8:
            groups[-1].append(y)
        else:
            groups.append([y])
    votes = [(sum(g) / len(g), len(g)) for g in groups]
    keep = [round(c, 1) for c, v in votes if v >= 5]
    _TEMPLATE = keep
    print(f"  共识模板线 {len(keep)}: {keep}")
    return _TEMPLATE


def band_of(y: int, lines: list[float]) -> int:
    y1 = y / 3.0 + 6          # 名框顶沿比字面高 ~15-20px(zoom3)，整体下移补偿
    if not lines or y1 < lines[0] or y1 > lines[-1]:
        return -1
    for i in range(len(lines) - 1):
        if lines[i] <= y1 < lines[i + 1]:
            return i
    return -1


def parse():
    pages = load_pages()
    lines = template_lines(sorted(pages))
    assert len(lines) == 8, f"模板线 {len(lines)} ≠ 8（表头+6带+底框）"
    entries, review = [], []
    for pdf in sorted(pages):
        rows = pages[pdf]
        yr = None
        for t, x, y, h in rows:
            if y > 400:
                continue
            mm = RE_YEAR_FULL.search(t) or RE_YEAR_BARE.search(t)
            if mm:
                yr = int(mm.group(2)) if RE_YEAR_FULL.search(t) else int(mm.group(1))
                break
        if yr is None:
            review.append({"kind": "缺年份头", "pdf": pdf})
            continue
        # 奇偶书页双版式：偶书页带标签列（人名 x≥330），奇书页无标签列
        # （人名左移 x≈173-230，注在人名右下 x≈215）——按页检测标签列有无
        labeled = any(t in {"丞相", "丞", "相", "平章政事", "參知政事", "参知政事"}
                      and x < 230 for t, x, y, h in rows)
        xmin = NAME_X_MIN if labeled else 170
        by_band = defaultdict(list)
        for t, x, y, h in rows:
            if t in SKIP or "年表" in t:
                continue
            if x < xmin:
                continue
            b = band_of(y, lines)
            if b >= 1:
                by_band[b].append((t, x, y, h))
        for b, texts in sorted(by_band.items()):
            texts.sort(key=lambda r: r[1])
            blocks: list[dict] = []
            for t, x, y, h in texts:
                name_like = (h >= NAME_H and len(t) <= 4
                             and not RE_NOTEISH.search(t)
                             and not RE_JUNK_NAME.search(t))
                if name_like:
                    blocks.append({"person": t, "note": [], "x": x})
                elif blocks:
                    best = min(blocks, key=lambda bk: abs(bk["x"] - x))
                    best["note"].append(t)
            # 单字名框合并（傅瓛/超某被 Paddle 拆框实证）
            merged: list[dict] = []
            for bk in blocks:
                if (merged and len(merged[-1]["person"]) == 1
                        and len(bk["person"]) == 1
                        and 0 < bk["x"] - merged[-1]["x"] <= 90):
                    merged[-1]["person"] += bk["person"]
                    merged[-1]["note"] += bk["note"]
                else:
                    merged.append(bk)
            blocks = merged
            office = OFFICES[b - 1]
            for blk in blocks:
                person = blk["person"]
                if RE_JUNK_NAME.search(person) or len(person) < 2:
                    review.append({"kind": "junk人名", "pdf": pdf, "year": yr,
                                   "band": b, "person": person})
                    continue
                if len(person) > 4 or RE_NOTEISH.search(person):
                    review.append({"kind": "名块误判", "pdf": pdf, "year": yr,
                                   "band": b, "person": person})
                    continue
                paren = RE_PAREN.search(person)
                note = "".join(blk["note"])
                if paren:
                    note = paren.group(1) + note
                    person = person[:paren.start()].strip()
                # 单案 patch：OCR 漏字（p17 参政带「傅瓛」只读出「傅」，
                # 洪武元年参知政事傅瓛见《明太祖实录》卷三五/《明史·宰辅年表》）
                if (yr, b, person) == (1368, 6, "傅") and not person.endswith("瓛"):
                    person = "傅瓛"
                    note = f"[OCR漏字补瓛] {note}"
                entries.append({
                    "year": yr, "band": b, "office": office,
                    "person": person, "note": note,
                    "book_page": pdf + BOOK_OFFSET, "pdf": pdf, "x": blk["x"],
                })
    meta = {
        "dataset": DATASET,
        "source": "张德信《明代职官年表》第1册 中書省大臣年表 PDF 16–29"
                  "（书页 1–14，洪武元年-十三年）；PaddleOCR + 跨页共识模板线"
                  "（ocr_zhongshu.py，六子带序固定）",
        "page_offset": BOOK_OFFSET,
        "band_rule": "六子带序固定=[左丞相,右丞相,平章政事,左丞,右丞,參知政事]；"
                     "带内多人横排；空带=当年无任",
        "entries": len(entries),
    }
    OUT.write_text(json.dumps({"meta": meta, "entries": entries},
                              ensure_ascii=False, indent=1), encoding="utf-8")
    REVIEW.write_text(json.dumps({"meta": meta, "items": review},
                                 ensure_ascii=False, indent=1), encoding="utf-8")
    print("entries:", len(entries), "review:", len(review))
    return entries, review


def load_pages() -> dict[int, list]:
    pages = {}
    for p in range(LO, HI + 1):
        f = RAW / f"p{p}.jsonl"
        if not f.is_file():
            continue
        d = json.loads(f.read_text(encoding="utf-8").splitlines()[0])
        oc = d["result"]["ocrResults"][0]["prunedResult"]
        rows = [(t.strip(), int(b[0]), int(b[1]), int(b[3]) - int(b[1]))
                for t, b in zip(oc["rec_texts"], oc["rec_boxes"])]
        pages[p] = rows
    return pages


if __name__ == "__main__":
    entries, review = parse()
    from collections import Counter
    print("office 分布:", dict(Counter(e["office"] for e in entries)))
    print("年份覆盖:", sorted(Counter(e["year"] for e in entries)))
    print("review 明细:", Counter(r["kind"] for r in review))
    for e in entries[:12]:
        print(f"  {e['year']} {e['office']:<5} {e['person']:<5} | {e['note'][:26]}")
