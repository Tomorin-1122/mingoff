# -*- coding: utf-8 -*-
"""部院侍郎年表（南京）任职段（official_njshilang）校验——初步整理轮。

锚点（原书样张 + 明史 + 与大臣表(南京)交叉互证，2026-11-23）：
  * 表起永樂十九年 (1421)，早期七带单侍郎，1471 起八带+提督操江；
  * 海瑞：吏部侍郎 1585.2-1586.2 遷除（遷南右都——与大臣表都察院 1586.2 链合）；
  * 王世貞：刑部侍郎 1584.2-.6（應天尹遷）→ 兵部侍郎 1587.10-1589.6（遷南刑尚，
    明史卒于南京刑部尚书任）；
  * 董鉞：禮部侍郎 1493-1500 → 大臣表工部段「南禮左侍遷」互证；
  * 1599 与 1600 双栏同页（p662），拆半后各自成带；
  * CBDB 对齐轮（2026-11-29）：单字名 9 人 NAME_FIX 三方证归一；張(1544)/
    沈(1618-20) 实录占位字形不可编码 manual-null；实体对齐 488/674。
"""
import json
from pathlib import Path

import pytest

from mingoff import official_njshilang as ons

DATA = Path(ons.DATA)
has_asset = (DATA / "vol2_njshilang_entries.json").is_file() and \
            (DATA / "official_njshilang.json").is_file()
pytestmark = pytest.mark.skipif(not has_asset, reason="南京侍郎数据资产未生成")


@pytest.fixture(scope="module")
def doc():
    return json.loads((DATA / "official_njshilang.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def tenures(doc):
    return doc["tenures"]


def by_person(tenures, name):
    return [t for t in tenures if t["person"] == name]


def test_scale(tenures):
    assert 800 <= len(tenures) <= 950
    span = (min(t["start_year"] for t in tenures),
            max(t["end_year"] for t in tenures))
    assert span == (1421, 1644), span


def test_offices_legal(tenures):
    legal = {"吏部侍郎", "戶部侍郎", "禮部侍郎", "兵部侍郎", "刑部侍郎",
             "工部侍郎", "提督操江", "都察院"}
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


def test_hai_rui_chain(tenures):
    """海瑞：吏部侍郎 1585.2-1586.2 遷除（遷南右都，接大臣表都察院段）。"""
    ts = [t for t in by_person(tenures, "海瑞") if t["office"] == "吏部侍郎"]
    assert ts and (ts[0]["start_year"], ts[0]["start_month"]) == (1585, 2), ts
    assert (ts[0]["end_year"], ts[0]["end_month"]) == (1586, 2), ts
    assert ts[0]["leave"] == "遷除", ts[0]
    assert "右" in ts[0]["note"], ts[0]["note"]


def test_wang_shizhen_chain(tenures):
    """王世貞：刑部侍郎 1584.2-.6 → 兵部侍郎 1587.10-1589.6。"""
    xb = [t for t in by_person(tenures, "王世貞") if t["office"] == "刑部侍郎"]
    bb = [t for t in by_person(tenures, "王世貞") if t["office"] == "兵部侍郎"]
    assert xb and (xb[0]["start_year"], xb[0]["start_month"]) == (1584, 2), xb
    assert bb and (bb[0]["start_year"], bb[0]["start_month"]) == (1587, 10), bb
    assert (bb[0]["end_year"], bb[0]["end_month"]) == (1589, 6), bb
    assert "起南刑右侍改" in bb[0]["note"], bb[0]["note"]


def test_zhao_zhenji(tenures):
    """趙貞吉：工部侍郎 1559.3-.5（南光禄卿遷，尋歸）。"""
    ts = [t for t in by_person(tenures, "趙貞吉") if t["office"] == "工部侍郎"]
    assert ts and (ts[0]["start_year"], ts[0]["start_month"]) == (1559, 3), ts
    assert ts[0]["end_year"] == 1559, ts


def test_dong_single_char_repaired(tenures):
    """董（鉞）：禮部侍郎 1493-1500，NAME_FIX 三方证归一「董鉞」（p559 10x +
    大臣表工部段「南禮左侍遷」互证），CBDB 300886 era-unique。"""
    ts = [t for t in by_person(tenures, "董鉞") if t["office"] == "禮部侍郎"]
    assert ts and ts[0]["start_year"] == 1493, ts
    assert ts[0]["end_year"] == 1500, ts
    assert ts[0].get("cbdb_id") == 300886, ts[0]
    assert not by_person(tenures, "董"), "单字「董」应已全部归一"


def test_double_year_page_1599_1600(tenures):
    """1599/1600 双栏同页：两年各自有段（在任者并入 1598 续段）、
    李廷機 1599 年同时占吏部+戶部。"""
    y99 = [t for t in tenures if 1599 in t["years"]]
    y00 = [t for t in tenures if 1600 in t["years"]]
    assert y99 and y00, (len(y99), len(y00))
    lj = [t for t in y99 if t["person"] == "李廷機"]
    assert {t["office"] for t in lj} >= {"吏部侍郎", "戶部侍郎"}, lj
    zz = [t for t in y99 if t["person"] == "臧惟一"]
    assert zz and zz[0]["office"] == "兵部侍郎", zz


def test_tidu_caojiang_era(tenures):
    """提督操江带 1471 起才出现（成化间设官）。"""
    tj = [t for t in tenures if t["office"] == "提督操江"]
    assert tj and min(t["start_year"] for t in tj) >= 1471, \
        min(t["start_year"] for t in tj)


def test_no_overlap_same_person_office(tenures):
    by_key = {}
    for t in tenures:
        by_key.setdefault((t["person_id"], t["office"]), []).append(t)
    for ts in by_key.values():
        ts.sort(key=lambda t: t["start_year"])
        for a, b in zip(ts, ts[1:]):
            assert a["end_year"] < b["start_year"] or a.get("gap_years"), \
                (a["person"], a["office"], a["end_year"], b["start_year"])


def test_cbdb_alignment_built(tenures):
    """CBDB 对齐轮（2026-11-29）：实体 488/674 对齐；張(1544)/沈(1618-20)
    实录占位字形（張＜羽惠＞/沈＜氵隺＞）不可编码 manual-null 宁空；
    除这两人外不得残留单字名（宁空勿误挂纪律）。"""
    ali = [t for t in tenures if t.get("cbdb_id")]
    assert len(ali) / len(tenures) >= 0.60, (len(ali), len(tenures))
    for name, office, sy in (("張", "戶部侍郎", 1544), ("沈", "禮部侍郎", 1618)):
        ts = [t for t in tenures if t["person"] == name
              and t["office"] == office and t["start_year"] == sy]
        assert ts and all(t.get("cbdb_id") is None for t in ts), ts
    single = {t["person"] for t in tenures if len(t["person"]) == 1}
    assert single == {"張", "沈"}, single
