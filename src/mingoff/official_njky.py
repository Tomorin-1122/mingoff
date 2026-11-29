# -*- coding: utf-8 -*-
"""京卿年表（南京）任职段组装：vol2_njky_entries.json → official_njky.json。

official_njshilang 同构适配（八衙带、行带全员）：
  * 分组键 = (person_id, office)；office ∈ 八京卿（通政使/大理卿/太常卿/光祿卿/
    太僕卿/鴻臚卿/尚寶卿/應天府府尹）；
  * 行带列出当年在任者全员 → 段 = 连续在任年；兼任跨带重列天然成多段；
  * 注文月份走 official_buyuan._start_month/_leave（「太僕卿遷」「應天尹改」式）；
  * D-01 同名分代、gap 合并、D15 截断（1644/3；1645 弘光条目剔除）；
  * **原书跳印成化十二年（1476）**：书页 2051(1475)→2052(1477) 连续缺年，
    同人跨 1476 两段由 merge_gap_segments 按 gap_years=[1476] 显式合并
    （置信降档、前端虚线）；1368/1369/1422/1423 为真空年（南京诸卿未设/虚位）；
  * CBDB 映射文件未建（解析轮），全部 NULL——宁空勿误挂。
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
from mingoff.official_buyuan import _leave, _start_month, infer_yield_ends, merge_gap_segments
from mingoff.official_jingqing import split_identities

DATA = Path(__file__).resolve().parent / "data"
CBDB_MAP_FILES: tuple[str, ...] = ("vol2_njky_person_cbdb_v1.json",)

LEGAL_OFFICES = {"通政使", "大理卿", "太常卿", "光祿卿", "太僕卿", "鴻臚卿",
                 "尚寶卿", "應天府府尹"}
#: 原书真空/跳印年（非解析缺失）：1368/1369 京卿未设，1422/1423 南京诸卿虚位，
#: 1476 成化十二年原书跳印（书页 2051→2052 连续）
BUILTIN_EMPTY_YEARS = (1368, 1369, 1422, 1423, 1476)


def load_njky() -> list[dict]:
    return json.loads((DATA / "vol2_njky_entries.json")
                      .read_text(encoding="utf-8"))["entries"]


def load_njky_repaired(report: dict | None = None) -> list[dict]:
    return apply_glue_repair(load_njky(), "njky", report)


def load_njky_cbdb() -> dict:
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


def build_njky_tenures() -> list[dict]:
    raw = load_njky_repaired()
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
    mapping = load_njky_cbdb()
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
        status_of = {e["year"]: e.get("office_status", "row-order") for e in rows}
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
            em, em_leap, leave = _leave(e_note, office)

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
            statuses = {status_of.get(y, "row-order") for y in seg}
            basis = ("label" if statuses == {"label"} else
                     "row-order" if statuses == {"row-order"} else "mixed")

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
                "office_status": basis,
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
    tenures = build_njky_tenures()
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
        blockers.append(f"官职越界 {len(bad_office)}: "
                        f"{sorted({t['office'] for t in bad_office})[:6]}")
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
                if t["end_year"] - t["start_year"] > 80}
    if span_bad:
        blockers.append(f"同名分代残留 {span_bad}")
    gap_book = [t for t in tenures if 1476 in (t.get("gap_years") or [])]
    if gap_book:
        warnings.append(f"跨原书跳印年 1476 合并段 {len(gap_book)}")
    return {"blockers": blockers, "warnings": warnings, "tenures": len(tenures)}


def export_njky() -> dict:
    tenures = build_njky_tenures()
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
        "office_status_dist": {s: sum(1 for t in tenures if t["office_status"] == s)
                               for s in {t["office_status"] for t in tenures}},
        "end_clamped": sum(1 for t in tenures if t["end_clamped"]),
        "gap_merged_tenures": sum(1 for t in tenures if t.get("merged_segments", 1) >= 2),
        "gap_1476_tenures": sum(1 for t in tenures if 1476 in (t.get("gap_years") or [])),
    }
    doc = {
        "meta": {
            "dataset": "京卿年表（南京）",
            "source": "张德信《明代职官年表》第2册 京卿年表(南京) PDF 709–958"
                      "（书页 1971–2220，洪武元年1368–弘光元年1645）；PaddleOCR"
                      " + 固定10线网格重建（ocr_njky.py）",
            "year_range": [1368, 1644],
            "page_offset": 1262,
            "band_rule": "八带[通政使,大理卿,太常卿,光祿卿,太僕卿,鴻臚卿,尚寶卿,"
                         "應天府府尹]全表不变；行带列出当年在任者全员；"
                         "双年页时代 1368–1423（一页两年竖分栏）；"
                         "万曆后带内纵向堆叠常态化（名+注块上下相续）；"
                         "原书跳印成化十二年(1476)——跨年段由 gap_years 显式合并；"
                         "1368/1369/1422/1423 真空年；"
                         "CBDB 映射未建（解析轮），全部 NULL",
            "stats": stats,
            "review_note": "单字名/无主注文/结构体检 review 见 vol2_njky_review.json",
        },
        "tenures": tenures,
    }
    (DATA / "official_njky.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    return doc


if __name__ == "__main__":
    doc = export_njky()
    r = audit()
    s = doc["meta"]["stats"]
    print(f"南京京卿段 {s['tenures']}（{s['persons']} 实体，{s['years_covered'][0]}–"
          f"{s['years_covered'][1]}，人-年 {s['person_years']}）")
    print(f"衙署 {len(s['offices'])}:", "、".join(s["offices"]))
    print(f"有起月 {s['with_start_month']}，离任原因 {s['with_leave']}，"
          f"D15 截尾 {s['end_clamped']}，gap 合并 {s['gap_merged_tenures']}"
          f"（含跨1476 {s['gap_1476_tenures']}）")
    print("office_status:", s["office_status_dist"])
    print("audit:", r)
