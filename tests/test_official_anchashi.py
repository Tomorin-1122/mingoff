# -*- coding: utf-8 -*-
"""提刑按察使年表任职段（official_anchashi）校验。

锚点均经 CBDB / 明史 / 原书标签页三方核验（2026-11-21 解析轮）：
  * 周新：雲南 1405-1408 → 浙江 1408-1412（CBDB 按察使 1405@雲南；罪誅=永樂十一年）
  * 王英：陝西 1404-1407 → 山西 1407-1413（CBDB 双段年份全合）
  * 黃福：交阯 1407-1423 + 1426-1427（以尚書兼掌/署掌；1424-1425 召還缺口）
  * 王世貞：山西 1569-1570（丁憂）→ 湖廣 1573（起復，九月遷廣西右布）
  * 时代行数：1368-1406=14行含北平；1407-1432=15行含交阯；1433+=13行
"""
import json
from pathlib import Path

import pytest

from mingoff import official_anchashi as oan

DATA = Path(oan.DATA)
has_asset = (DATA / "vol4_anchashi_entries.json").is_file() and \
            (DATA / "official_anchashi.json").is_file()
pytestmark = pytest.mark.skipif(not has_asset, reason="按察使数据资产未生成")


@pytest.fixture(scope="module")
def doc():
    return json.loads((DATA / "official_anchashi.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def tenures(doc):
    return doc["tenures"]


def by_person(tenures, name):
    return [t for t in tenures if t["person"] == name]


def test_scale(tenures):
    assert len(tenures) >= 1500
    span = (min(t["start_year"] for t in tenures),
            max(t["end_year"] for t in tenures))
    assert span[0] <= 1375 and span[1] == 1644, span


def test_provinces(tenures):
    offices = {t["office"] for t in tenures}
    for r in ("山東", "山西", "河南", "陝西", "四川", "江西", "湖廣",
              "浙江", "福建", "廣東", "廣西", "雲南", "貴州"):
        assert r in offices, r
    assert "交阯" in offices          # 永樂五年-宣德间交阯行
    # office 只允许 15 个合法辖区
    legal = set(oan.PROV14) | {"交阯"} | {"北平"}
    assert offices <= legal, offices - legal


def test_years_contiguous(tenures):
    for t in tenures:
        ys = t["years"]
        assert ys == list(range(ys[0], ys[-1] + 1)), t


def test_d15_cutoff(tenures):
    for t in tenures:
        assert t["end_year"] <= 1644
        if t["start_year"] == 1644:
            assert (t["start_month"] or 1) <= 3, t


def test_zhou_xin_yunnan_then_zhejiang(tenures):
    """周新：雲南 1405-1408 → 浙江 1408-1412，浙江段留=罪誅。"""
    ts = by_person(tenures, "周新")
    yn = [t for t in ts if t["office"] == "雲南"]
    zj = [t for t in ts if t["office"] == "浙江"]
    assert yn and yn[0]["start_year"] == 1405, yn
    assert zj and zj[0]["start_year"] == 1408 and zj[0]["end_year"] == 1412, zj
    assert zj[0]["leave"] == "罪誅", zj[0]["leave"]


def test_wang_ying_shaanxi_then_shanxi(tenures):
    """王英：陝西 1404-1407 → 山西 1407-1413（同 1407 交递）。"""
    ts = by_person(tenures, "王英")
    sx = [t for t in ts if t["office"] == "陝西"]
    sxx = [t for t in ts if t["office"] == "山西"]
    assert sx and sx[0]["start_year"] == 1404 and sx[0]["end_year"] == 1407, sx
    assert sxx and sxx[0]["start_year"] == 1407, sxx


def test_huang_fu_jiaozhi(tenures):
    """黃福：交阯 1407-1423 起段（以尚書兼掌）；召還缺口后 1426-1427 署掌。"""
    ts = [t for t in by_person(tenures, "黃福") if t["office"] == "交阯"]
    assert len(ts) == 2, ts
    assert ts[0]["start_year"] == 1407 and ts[0]["end_year"] == 1423, ts
    assert "尚書" in ts[0]["note"], ts[0]["note"]
    assert ts[1]["start_year"] == 1426 and ts[1]["end_year"] == 1427, ts
    assert not [t for t in by_person(tenures, "黄福")]   # 简/繁变体已归一


def test_wang_shizhen_huguang_1573(tenures):
    """王世貞：湖廣 1573（起復湖廣，九月遷廣西右布）——p563 重印标签页。"""
    ts = [t for t in by_person(tenures, "王世貞") if t["office"] == "湖廣"]
    assert ts and ts[0]["start_year"] == 1573, ts
    assert "湖廣" in ts[0]["note"] or "廣西右布" in ts[0]["note"]


def test_note_start_month(tenures):
    """注文月份提取：起任注「四、乙丑、廿九」式 → start_month。"""
    withsm = [t for t in tenures if t["start_month"]]
    assert len(withsm) >= 800
    for t in withsm[:200]:
        assert 1 <= t["start_month"] <= 12, t


def test_no_overlap_same_person_office(tenures):
    by_key = {}
    for t in tenures:
        by_key.setdefault((t["person_id"], t["office"]), []).append(t)
    for ts in by_key.values():
        ts.sort(key=lambda t: t["start_year"])
        for a, b in zip(ts, ts[1:]):
            assert a["end_year"] < b["start_year"] or a.get("gap_years"), \
                (a["person"], a["office"], a["end_year"], b["start_year"])
