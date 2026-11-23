# -*- coding: utf-8 -*-
"""中書省大臣年表任职段（official_zhongshu）校验。

锚点（明史卷308 宰辅表/胡惟庸传/汪广洋传 + 原书页三方核验，2026-11-22）：
  * 李善長：左丞相 1368-1371（洪武四年致仕）
  * 徐達：右丞相 1368-1380（挂衔至洪武十八年卒，表止 1380）
  * 胡惟庸：左丞 1371-1372 → 右丞相 1373-1377（六年七月拜）→
    左丞相 1377-1380（十年九月进，十三年伏誅）
  * 汪廣洋：參知政事 1368 → 右丞 1370 → 右丞相 1371-1373（降广东参政）→
    复右丞相 1377-1379（贬海南道卒）
  * 左丞相座 1372-1376 虚悬（明史「帝难其人，久不置相」）
"""
import json
from pathlib import Path

import pytest

from mingoff import official_zhongshu as ozs

DATA = Path(ozs.DATA)
has_asset = (DATA / "vol1_zhongshu_entries.json").is_file() and \
            (DATA / "official_zhongshu.json").is_file()
pytestmark = pytest.mark.skipif(not has_asset, reason="中书省数据资产未生成")


@pytest.fixture(scope="module")
def doc():
    return json.loads((DATA / "official_zhongshu.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def tenures(doc):
    return doc["tenures"]


def by_person(tenures, name):
    return [t for t in tenures if t["person"] == name]


def test_scale(tenures):
    assert 25 <= len(tenures) <= 60
    span = (min(t["start_year"] for t in tenures),
            max(t["end_year"] for t in tenures))
    assert span == (1368, 1380), span


def test_offices_legal(tenures):
    assert {t["office"] for t in tenures} <= \
        {"左丞相", "右丞相", "平章政事", "左丞", "右丞", "參知政事"}


def test_years_contiguous(tenures):
    for t in tenures:
        ys = t["years"]
        assert ys == list(range(ys[0], ys[-1] + 1)), t


def test_li_shanchang_zuo_xiang(tenures):
    """李善長：左丞相 1368-1371，洪武四年致仕。"""
    ts = [t for t in by_person(tenures, "李善長") if t["office"] == "左丞相"]
    assert len(ts) == 1, ts
    assert ts[0]["start_year"] == 1368 and ts[0]["end_year"] == 1371, ts
    assert ts[0]["leave"] == "致仕", ts[0]["leave"]


def test_xu_da_you_xiang_continuous(tenures):
    """徐達：右丞相 1368-1380 一段（挂衔至终）。"""
    ts = [t for t in by_person(tenures, "徐達") if t["office"] == "右丞相"]
    assert len(ts) == 1, ts
    assert ts[0]["start_year"] == 1368 and ts[0]["end_year"] == 1380, ts


def test_hu_weiyong_arc(tenures):
    """胡惟庸：左丞 1371-72 → 右丞相 1373-77 → 左丞相 1377-80 伏誅。"""
    zc = [t for t in by_person(tenures, "胡惟庸") if t["office"] == "左丞"]
    yc = [t for t in by_person(tenures, "胡惟庸") if t["office"] == "右丞相"]
    zz = [t for t in by_person(tenures, "胡惟庸") if t["office"] == "左丞相"]
    assert zc and zc[0]["start_year"] == 1371, zc
    assert yc and yc[0]["start_year"] == 1373 and yc[0]["end_year"] == 1377, yc
    assert zz and zz[0]["start_year"] == 1377 and zz[0]["end_year"] == 1380, zz
    assert zz[0]["leave"] in ("伏誅", "死", "誅"), zz[0]["leave"]


def test_wang_guangyang_two_stints(tenures):
    """汪廣洋：右丞相两度（1371-1373 降职 / 1377-1379 卒于任）。"""
    ts = [t for t in by_person(tenures, "汪廣洋") if t["office"] == "右丞相"]
    assert len(ts) == 2, ts
    assert (ts[0]["start_year"], ts[0]["end_year"]) == (1371, 1373), ts
    assert (ts[1]["start_year"], ts[1]["end_year"]) == (1377, 1379), ts
    assert ts[1]["leave"] == "卒于任", ts[1]["leave"]


def test_zuo_xiang_vacant_1372_1376(tenures):
    """左相座 1372-1376 虚悬（明史卷308「帝难其人，久不置相」）。"""
    occ = set()
    for t in by_person(tenures, "李善長") + by_person(tenures, "胡惟庸"):
        if t["office"] == "左丞相":
            occ |= set(t["years"])
    assert not (occ & set(range(1372, 1377))), occ


def test_cbdb_core_aligned(tenures):
    """五位中书省核心人物 CBDB 对齐。"""
    for name, cid in (("李善長", 66289), ("徐達", 66290),
                      ("常遇春", 66291), ("汪廣洋", 66237),
                      ("胡惟庸", 125388)):
        ts = by_person(tenures, name)
        assert ts and ts[0].get("cbdb_id") == cid, (name, ts[0].get("cbdb_id"))
