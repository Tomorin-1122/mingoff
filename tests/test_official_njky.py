# -*- coding: utf-8 -*-
"""京卿年表（南京）任职段（official_njky）校验——解析+CBDB 对齐轮。

锚点（原书 10x 裁片 + 明实录 + 跨表同 id，2026-11-28）：
  * 八带全表不变（通政使..應天府府尹），双年页时代 1368–1423（一页两年竖分栏）；
  * 蘭以權：府尹 1370-1371 卒于任（首年条目，太祖实录蘭字形）；
  * 李德：府尹 1387.2 孝廉授（太祖实录己丑日条）——CBDB 李德条为清人，宁空；
  * 胡概：大理卿 1425.8-1430.3（=熊概，跨表部院大臣表 66897）；
  * 鄺埜：府尹 1433.9-1436 遷兵左侍（明史鄺埜链，CBDB 67248）；
  * 呂㦂：通政使 1495-96（左通政署）→ 太常卿 1496-1501 丁憂 → 1503.10-1507
    服阕復任（孝宗实录＜常心＞占位即此人，CBDB 128330）；
  * 原书跳印成化十二年（1476）：魯崇志/萬翼等 5 段 gap_years 显式合并；
  * 王世貞：大理卿 1576.6-.10 罷 → 府尹 1578.8-.11 回籍 → 府尹 1584.1-.2 起復遷
    （实录「改应天府尹陈于陛为太常寺卿」侧证陈于陛链；王世貞 CBDB 34717）；
  * 張檟：府尹 1587-1589.6（CBDB 任职逐条合）；費寀：尚寶卿 1527-1530
    （CBDB 尚寶司卿·南京 1527-29）；
  * 凌義渠：光祿卿 1642.2-1643.2（CBDB 34757 与部院/京卿北京跨表一致）；
  * D15 截断（1644/3），1645 弘光条目剔除。
"""
import json
from pathlib import Path

import pytest

from mingoff import official_njky as ok

DATA = Path(ok.DATA)
has_asset = (DATA / "vol2_njky_entries.json").is_file() and \
            (DATA / "official_njky.json").is_file()
pytestmark = pytest.mark.skipif(not has_asset, reason="南京京卿数据资产未生成")


@pytest.fixture(scope="module")
def doc():
    return json.loads((DATA / "official_njky.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def tenures(doc):
    return doc["tenures"]


def by_person(tenures, name):
    return [t for t in tenures if t["person"] == name]


def test_scale(tenures):
    assert 850 <= len(tenures) <= 1050
    span = (min(t["start_year"] for t in tenures),
            max(t["end_year"] for t in tenures))
    assert span == (1370, 1644), span


def test_offices_legal(tenures):
    legal = {"通政使", "大理卿", "太常卿", "光祿卿", "太僕卿", "鴻臚卿",
             "尚寶卿", "應天府府尹"}
    assert {t["office"] for t in tenures} <= legal


def test_years_contiguous(tenures):
    for t in tenures:
        ys = t["years"]
        assert ys == list(range(ys[0], ys[-1] + 1)), t


def test_d15_cutoff(tenures):
    for t in tenures:
        assert t["end_year"] <= 1644
        if t["start_year"] == 1644:
            assert (t["start_month"] or 1) <= 3, t


def test_lan_yiquan_first(tenures):
    """蘭以權：府尹 1370-1371 卒于任——表首条目（1370 蘭/1371 藺归一）。"""
    ts = by_person(tenures, "蘭以權")
    assert ts and ts[0]["office"] == "應天府府尹", ts
    assert (ts[0]["start_year"], ts[0]["end_year"]) == (1370, 1371), ts
    assert ts[0]["leave"] == "卒于任", ts[0]


def test_li_de_null(tenures):
    """李德：府尹 1387.2 孝廉授（太祖实录）；CBDB 唯一李德条为清人——宁空。"""
    ts = by_person(tenures, "李德")
    assert ts and ts[0]["office"] == "應天府府尹", ts
    assert (ts[0]["start_year"], ts[0]["start_month"]) == (1387, 2), ts
    assert "孝廉" in ts[0]["note"], ts[0]["note"]
    assert ts[0]["cbdb_id"] is None


def test_hu_gai_chain(tenures):
    """胡概：大理卿 1425.8-1430.3（=熊概，宣德实录两种写法并见）。"""
    ts = [t for t in by_person(tenures, "胡概") if t["office"] == "大理卿"]
    assert ts and ts[0]["start_year"] == 1425, ts
    assert (ts[0]["start_month"], ts[0]["end_year"]) == (8, 1430), ts
    assert ts[0]["cbdb_id"] == 66897, ts[0]
    assert ts[0]["cbdb_name"] == "熊概"


def test_kuang_ye_chain(tenures):
    """鄺埜：府尹 1433.9-1436 遷兵左侍（明史鄺埜应天尹→兵左侍→尚书死土木）。"""
    ts = by_person(tenures, "鄺埜")
    assert ts and ts[0]["office"] == "應天府府尹", ts
    assert (ts[0]["start_year"], ts[0]["start_month"]) == (1433, 9), ts
    assert ts[0]["end_year"] == 1436 and ts[0]["leave"] == "遷除", ts
    assert ts[0]["cbdb_id"] == 67248, ts[0]


def test_lv_gai_two_segments(tenures):
    """呂㦂：通政使 1495-96（左通政署）+ 太常卿 1496-1501 丁憂/1503-1507 服阕復任。"""
    tz = [t for t in by_person(tenures, "呂㦂") if t["office"] == "太常卿"]
    assert len(tz) == 2, tz
    tz.sort(key=lambda t: t["start_year"])
    assert (tz[0]["start_year"], tz[0]["end_year"]) == (1496, 1501), tz
    assert tz[0]["leave"] == "丁憂", tz[0]
    assert tz[1]["start_year"] == 1503 and "服阕復任" in tz[1]["note"], tz[1]
    assert all(t["cbdb_id"] == 128330 for t in tz), tz
    tz2 = [t for t in by_person(tenures, "呂㦂") if t["office"] == "通政使"]
    assert tz2 and tz2[0]["start_year"] == 1495, tz2


def test_gap_1476_book_skip(tenures):
    """原书跳印成化十二年：魯崇志/萬翼等 5 段 gap_years=[1476] 显式合并。"""
    gaps = [t for t in tenures if 1476 in (t.get("gap_years") or [])]
    assert len(gaps) == 5, [(t["person"], t["office"]) for t in gaps]
    lz = next(t for t in gaps if t["person"] == "魯崇志")
    assert lz["office"] == "應天府府尹" and lz["start_year"] == 1472, lz
    assert lz["end_year"] == 1483, lz


def test_wang_shizhen_chain(tenures):
    """王世貞：大理卿 1576.6-.10 罷 → 府尹 1578.8-.11 回籍 → 府尹 1584.1-.2 起復遷。"""
    dl = [t for t in by_person(tenures, "王世貞") if t["office"] == "大理卿"]
    assert dl and (dl[0]["start_month"], dl[0]["end_month"]) == (6, 10), dl
    assert dl[0]["leave"] == "罷" and dl[0]["cbdb_id"] == 34717, dl[0]
    fy = [t for t in by_person(tenures, "王世貞") if t["office"] == "應天府府尹"]
    fy.sort(key=lambda t: t["start_year"])
    assert [(t["start_year"], t["start_month"], t["end_month"]) for t in fy] == \
        [(1578, 8, 11), (1584, 1, 2)], fy
    assert fy[0]["leave"] == "回籍" and "起改" in fy[0]["note"], fy[0]
    assert fy[1]["leave"] == "遷除" and "起復" in fy[1]["note"], fy[1]


def test_zhang_jia_fei_cai(tenures):
    """張檟：府尹 1587-1589.6（CBDB 任职逐条合）；費寀：尚寶卿 1527-1530。"""
    zj = by_person(tenures, "張檟")
    assert zj and zj[0]["office"] == "應天府府尹", zj
    assert zj[0]["cbdb_id"] == 68851, zj[0]
    fc = by_person(tenures, "費寀")
    assert fc and fc[0]["office"] == "尚寶卿", fc
    assert (fc[0]["start_year"], fc[0]["end_year"]) == (1527, 1530), fc
    assert fc[0]["cbdb_id"] == 68134, fc[0]


def test_ling_yiqu_cross_table(tenures):
    """凌義渠：光祿卿 1642.2-1643.2；CBDB 34757 与部院/京卿(北京)跨表一致。"""
    ts = by_person(tenures, "凌義渠")
    assert ts and ts[0]["office"] == "光祿卿", ts
    assert (ts[0]["start_year"], ts[0]["start_month"]) == (1642, 2), ts
    assert ts[0]["cbdb_id"] == 34757, ts[0]


def test_cbdb_coverage(tenures):
    """对齐率 ≥ 82%；宁空段（manual-null 四人）确认为 NULL。"""
    got = sum(1 for t in tenures if t["cbdb_id"])
    assert got / len(tenures) >= 0.82, got / len(tenures)
    for name in ("李德", "余瑊", "陳於陛", "董天錫"):
        for t in by_person(tenures, name):
            assert t["cbdb_id"] is None, (name, t)


def test_no_overlap_same_person_office(tenures):
    by_key = {}
    for t in tenures:
        by_key.setdefault((t["person_id"], t["office"]), []).append(t)
    for ts in by_key.values():
        ts.sort(key=lambda t: t["start_year"])
        for a, b in zip(ts, ts[1:]):
            assert a["end_year"] < b["start_year"] or a.get("gap_years"), \
                (a["person"], a["office"], a["end_year"], b["start_year"])
