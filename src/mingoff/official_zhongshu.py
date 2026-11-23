# -*- coding: utf-8 -*-
"""中書省大臣年表任职段组装：vol1_zhongshu_entries.json → official_zhongshu.json。

official_buzhengshi 同构适配（无辖区、六官职）：
  * 分组键 = (person_id, office)；office = 左丞相/右丞相/平章政事/左丞/右丞/參知政事
    （band 直映射，无左右歧义——明史卷308证：汪广洋 右丞相 1371-73/1377-79、
    胡惟庸 右相 1373→左相 1377、左相座 1371-1377 虚悬「帝难其人久不置相」）；
  * 注文月份（「正、乙亥、四，任」式）走 official_jingqing._start_month/_leave；
  * 洪武断限：表止于 1380（废中书省），无 D15 问题；
  * CBDB 映射经 matcher 第 9 配置（官名即 CBDB 官名，命中率高）。
纪律不变：NULL≠0、不臆造、段可溯源。
"""
from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

from mingoff.glue_repair import apply_glue_repair
from mingoff.official import CUT_M, CUT_Y
from mingoff.official_buyuan import infer_yield_ends, merge_gap_segments
from mingoff.official_jingqing import _leave, _start_month, split_identities

DATA = Path(__file__).resolve().parent / "data"
CBDB_MAP_FILES: tuple[str, ...] = ("vol1_zhongshu_person_cbdb_v1.json",)

LEGAL_OFFICES = {"左丞相", "右丞相", "平章政事", "左丞", "右丞", "參知政事"}


def load_zhongshu() -> list[dict]:
    return json.loads((DATA / "vol1_zhongshu_entries.json")
                      .read_text(encoding="utf-8"))["entries"]


def load_zhongshu_repaired(report: dict | None = None) -> list[dict]:
    return apply_glue_repair(load_zhongshu(), "zhongshu", report)


def load_zhongshu_cbdb() -> dict:
    for v in CBDB_MAP_FILES:
        p = DATA / v
        if p.is_file():
            return json.loads(p.read_text(encoding="utf-8"))
    return {}


def build_page_map(entries: list[dict]) -> dict[int, tuple[int, int]]:
    ys: dict[int, list[int]] = defaultdict(list)
    for e in entries:
        if e.get("book_page"):
            ys[e["year"]].append(e["book_page"])
    return {y: (min(ps), max(ps)) for y, ps in ys.items()}


def build_zhongshu_tenures() -> list[dict]:
    raw = load_zhongshu_repaired()
    entries = [e for e in raw if e["year"] <= CUT_Y]
    identities = split_identities(entries)
    pid_of: dict[tuple[str, int], str] = {}
    for name, ents in identities.items():
        for pid, ys in ents:
            for y in ys:
                pid_of[(name, y)] = pid
    label_of: dict[str, str] = {}
    for name, ents in identities.items():
        for pid, ys in ents:
            label_of[pid] = f"{name}（{min(ys)}–{max(ys)}）" if pid != name else name

    page_map = build_page_map(raw)
    mapping = load_zhongshu_cbdb()
    by_key: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for e in entries:
        pid = pid_of[(e["person"], e["year"])]
        by_key[(pid, e["office"])].append(e)

    tenures: list[dict] = []
    for (pid, office), rows in sorted(by_key.items()):
        rows.sort(key=lambda e: e["year"])
        person = rows[0]["person"]
        dedup: list[dict] = []
        for e in rows:
            if dedup and dedup[-1]["year"] == e["year"]:
                if e["note"] and e["note"] not in dedup[-1]["note"]:
                    dedup[-1]["note"] = (dedup[-1]["note"] + "；" + e["note"]).strip("；")
            else:
                dedup.append(dict(e))
        rows = dedup

        years = [e["year"] for e in rows]
        note_of = {e["year"]: e["note"] for e in rows}
        segs, cur = [], [years[0]]
        for y in years[1:]:
            if y == cur[-1] + 1:
                cur.append(y)
            else:
                segs.append(cur)
                cur = [y]
        segs.append(cur)

        same_name_risk = len(identities[person]) > 1
        for seg in segs:
            sy, ey = seg[0], seg[-1]
            s_note, e_note = note_of.get(sy, ""), note_of.get(ey, "")
            sm, sm_leap, sm_event = _start_month(s_note)
            em, em_leap, leave = _leave(e_note)

            eff_sm = sm or (em if (sy == ey and em) else None)
            if sy > CUT_Y or (sy == CUT_Y and eff_sm and eff_sm > CUT_M):
                continue
            clamped = False
            if ey > CUT_Y:
                ey, em, clamped = CUT_Y, CUT_M, True
            elif ey == CUT_Y and (em is None or em > CUT_M):
                em, clamped = CUT_M, True

            conflict = bool(sy == ey and sm and em and sm > em)
            has_enter, has_leave = sm_event, leave != "未載"
            if has_enter and has_leave:
                conf = 0.8
            elif has_enter or has_leave:
                conf = 0.7
            elif sm or len(seg) >= 2:
                conf = 0.6
            else:
                conf = 0.5
            if conflict:
                conf = min(conf, 0.5)

            ttype = "署理" if "署" in s_note else "实授"
            m = mapping.get(pid, {})
            sp = page_map.get(sy, (None, None))[0]
            ep = page_map.get(ey, (None, None))[1]
            tenures.append({
                "person": person,
                "person_id": pid,
                "person_label": label_of[pid],
                "cbdb_id": m.get("cbdb_id"),
                "cbdb_name": m.get("cbdb_name"),
                "office": office,
                "office_raw": office,
                "tenure_type": ttype,
                "start_year": sy,
                "start_month": sm,
                **({"start_leap": True} if sm_leap else {}),
                "end_year": ey,
                "end_month": em,
                **({"end_leap": True} if em_leap else {}),
                "month_conflict": conflict,
                "end_clamped": clamped,
                "confidence": conf,
                "leave": leave,
                "note": s_note.strip(),
                "start_book_page": sp,
                "end_book_page": ep,
                "years": seg,
                **({"same_name_risk": True} if same_name_risk else {}),
            })
    return infer_yield_ends(merge_gap_segments(tenures))


# ---------------- 审计 ----------------

def audit() -> dict:
    tenures = build_zhongshu_tenures()
    blockers: list[str] = []
    warnings: list[str] = []
    bad_years = [t for t in tenures
                 if t["years"] != list(range(t["start_year"], t["end_year"] + 1))]
    if bad_years:
        blockers.append(f"段年不连续 {len(bad_years)}")
    bad_month = [t for t in tenures if any(
        mm is not None and not 1 <= mm <= 12 for mm in (t["start_month"], t["end_month"]))]
    if bad_month:
        blockers.append(f"月越界 {len(bad_month)}")
    bad_office = [t for t in tenures if t["office"] not in LEGAL_OFFICES]
    if bad_office:
        blockers.append(f"官职越界 {len(bad_office)}")
    d15 = [t for t in tenures if t["end_year"] > CUT_Y
           or (t["start_year"] == CUT_Y and (t["start_month"] or 1) > CUT_M)]
    if d15:
        blockers.append(f"D15 残留 {len(d15)}")
    by_key = defaultdict(list)
    for t in tenures:
        by_key[(t["person_id"], t["office"])].append(t)
    for key, ts in by_key.items():
        ts.sort(key=lambda t: t["start_year"])
        for a, b in zip(ts, ts[1:]):
            if a["end_year"] >= b["start_year"] and not a.get("gap_years"):
                blockers.append(f"段重叠 {key[0]}·{key[1]} "
                                f"{(a['end_year'], b['start_year'])}")
    no_page = [t for t in tenures
               if t["start_book_page"] is None or t["end_book_page"] is None]
    if no_page:
        warnings.append(f"无页码段 {len(no_page)}")
    span_bad = {t["person_id"] for t in tenures
                if t["end_year"] - t["start_year"] > 60}
    if span_bad:
        blockers.append(f"同名分代残留 {span_bad}")
    return {"blockers": blockers, "warnings": warnings, "tenures": len(tenures)}


def export_zhongshu() -> dict:
    tenures = build_zhongshu_tenures()
    stats = {
        "tenures": len(tenures),
        "persons": len({t["person_id"] for t in tenures}),
        "display_persons": len({t["person"] for t in tenures}),
        "offices": sorted({t["office"] for t in tenures}),
        "years_covered": [min(t["start_year"] for t in tenures),
                          max(t["end_year"] for t in tenures)],
        "person_years": sum(len(t["years"]) for t in tenures),
        "with_start_month": sum(1 for t in tenures if t["start_month"]),
        "with_end_month": sum(1 for t in tenures if t["end_month"]),
        "with_leave": sum(1 for t in tenures if t["leave"] != "未載"),
        "end_clamped": sum(1 for t in tenures if t["end_clamped"]),
        "gap_merged_tenures": sum(1 for t in tenures if t.get("merged_segments", 1) >= 2),
    }
    doc = {
        "meta": {
            "dataset": "中書省大臣年表",
            "source": "张德信《明代职官年表》第1册 中書省大臣年表 PDF 16–29"
                      "（书页 1–14，洪武元年-十三年）；PaddleOCR + 跨页共识模板线"
                      "（ocr_zhongshu.py，六子带序固定）",
            "year_range": [1368, 1380],
            "page_offset": -15,
            "band_rule": "六子带序固定=[左丞相,右丞相,平章政事,左丞,右丞,參知政事]；"
                         "左相座 1371-1377 虚悬（明史卷308「帝难其人，久不置相」）",
            "stats": stats,
            "review_note": "junk/名块误判 review 见 vol1_zhongshu_review.json",
        },
        "tenures": tenures,
    }
    (DATA / "official_zhongshu.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    return doc


if __name__ == "__main__":
    doc = export_zhongshu()
    r = audit()
    s = doc["meta"]["stats"]
    print(f"中书省段 {s['tenures']}（{s['persons']} 实体，{s['years_covered'][0]}–"
          f"{s['years_covered'][1]}，人-年 {s['person_years']}）")
    print("官职:", "、".join(s["offices"]))
    print(f"有起月 {s['with_start_month']}，离任原因 {s['with_leave']}，"
          f"gap 合并 {s['gap_merged_tenures']}")
    print("audit:", r)
