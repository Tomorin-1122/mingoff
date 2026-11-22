# -*- coding: utf-8 -*-
"""提刑按察使年表任职段组装：vol4_anchashi_entries.json → official_anchashi.json。

official_buzhengshi 同构适配（无省标签版式差异）：
  * 行序→省份：三时代硬映射（1368-1406 = 14 行 [北平..貴州]；1407-1432 = 15 行
    [+交阯 尾行]；1433+ = 13 行 [山東..貴州]）。边界三方印证：年份头行数 dump、
    重印标签页（p395 洪武元年、p477 成化廿三、p551 嘉靖四十）直锚、CBDB 899 票
    任职地址反查（各 band 主导省 64-100% 吻合，周新 1405=雲南、王英 1404=陝西）；
  * office = 省份（同布政使表口径）；office_status = label（标签页直读）/
    row-order（行序映射）/ mixed；
  * 注文月份（「六、己丑、廿五，御史遷」）走 official_jingqing._start_month/_leave；
  * D-01 同名分代、gap 合并、D15 截断；CBDB 映射未建 → 宁空勿误挂。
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
CBDB_MAP_FILES: tuple[str, ...] = ("vol4_anchashi_person_cbdb_v1.json",)

# 行序→省份（三时代；与 ocr_anchashi.py ERA_ROWS 同源）
PROV14 = ["北平", "山東", "山西", "河南", "陝西", "四川", "江西", "湖廣",
          "浙江", "福建", "廣東", "廣西", "雲南", "貴州"]
PROV13 = PROV14[1:]
ERA_PROV = ((1368, 1406, PROV14), (1407, 1432, PROV14 + ["交阯"]),
            (1433, 1644, PROV13))


def prov_of(e: dict) -> str:
    if e.get("province"):
        return e["province"]
    for lo, hi, provs in ERA_PROV:
        if lo <= e["year"] <= hi:
            return provs[e["band"] - 1]
    return ""


def load_anchashi() -> list[dict]:
    return json.loads((DATA / "vol4_anchashi_entries.json")
                      .read_text(encoding="utf-8"))["entries"]


def load_anchashi_repaired(report: dict | None = None) -> list[dict]:
    return apply_glue_repair(load_anchashi(), "anchashi", report)


def load_anchashi_cbdb() -> dict:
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


def build_anchashi_tenures() -> list[dict]:
    raw = load_anchashi_repaired()
    entries = [e for e in raw if e["year"] <= CUT_Y]
    for e in entries:
        e["office"] = prov_of(e)
        e.setdefault("office_raw", "按察使")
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
    mapping = load_anchashi_cbdb()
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
        status_of = {e["year"]: "label" if e.get("province") else "row-order"
                     for e in rows}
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
            if sy == CUT_Y and sm is None and "南" in s_note:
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
                "office_raw": "按察使",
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
    tenures = build_anchashi_tenures()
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
    d15 = [t for t in tenures if t["end_year"] > CUT_Y
           or (t["start_year"] == CUT_Y and (t["start_month"] or 1) > CUT_M)]
    if d15:
        blockers.append(f"D15 残留 {len(d15)}")
    bad_prov = [t for t in tenures if t["office"] not in PROV13 and
                t["office"] not in ("北平", "交阯")]
    if bad_prov:
        blockers.append(f"省份越界 {len(bad_prov)}: "
                        f"{sorted({t['office'] for t in bad_prov})[:6]}")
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
    return {"blockers": blockers, "warnings": warnings, "tenures": len(tenures)}


def export_anchashi() -> dict:
    tenures = build_anchashi_tenures()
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
    }
    doc = {
        "meta": {
            "dataset": "提刑按察使年表",
            "source": "张德信《明代职官年表》第4册 提刑按察使年表 PDF 395–635"
                      "（书页 3572–3812）；PaddleOCR 行框 + 格线节奏重建定行界"
                      "（ocr_anchashi.py，无省标签版式）",
            "year_range": [1370, 1644],
            "page_offset": 3177,
            "band_rule": "无省标签固定行序；14行期[北平..貴州]→15行期[+交阯]"
                         "→13行期[山東..貴州]；边界由重印标签页直锚 + CBDB 899 票"
                         "任职地址反查验证（周新1405=雲南、王英1404=陝西等）",
            "stats": stats,
            "review_note": "junk/名块误判/缺头 review 见 vol4_anchashi_review.json；"
                           "CBDB 映射未建，全部 NULL",
        },
        "tenures": tenures,
    }
    (DATA / "official_anchashi.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    return doc


if __name__ == "__main__":
    doc = export_anchashi()
    r = audit()
    s = doc["meta"]["stats"]
    print(f"按察使段 {s['tenures']}（{s['persons']} 实体，{s['years_covered'][0]}–"
          f"{s['years_covered'][1]}，人-年 {s['person_years']}）")
    print(f"省份 {len(s['offices'])}:", "、".join(s["offices"]))
    print(f"有起月 {s['with_start_month']}，离任原因 {s['with_leave']}，"
          f"D15 截尾 {s['end_clamped']}，gap 合并 {s['gap_merged_tenures']}")
    print("office_status:", s["office_status_dist"])
    print("audit:", r)
