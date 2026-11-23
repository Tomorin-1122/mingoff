# -*- coding: utf-8 -*-
"""部院大臣年表（南京）任职段（official_njbuyuan）校验。

锚点均经 CBDB / 明史 / 明实录 / 原书 10x 裁切四方核验（2026-11-22 解析轮）：
  * 師逵：吏部+戶部 兼任 1424.8 双段（仁宗即位三日後進南京戶部尚書，
    明史卷157），卒 1427.1（CBDB 66672 1366-1427 双任南京吏戶全合）；
  * 黃福：戶部 1432.8-1440.1 卒謚忠宣（明史卷153；CBDB 30659 戶部尚書·南京
    1432-1440）；兵部 1433.8 起（兼掌南兵部事）；
  * 王恕：都察院 1477.8→兵部 1478.3→1484.4-1486.9（CBDB 62505 三段全合）；
  * 海瑞：都察院 1586.2-1587.10 卒謚忠介（万曆十五年十月；CBDB 30284）；
  * 王守仁：兵部 1521.7 巡撫南贛右副都遷參贊軍務尋丁憂（CBDB 30374）；
  * 史可法：兵部 1643.7-1644.3 + 吏部 1643-1644.3 署（D15 截尾）；
  * 張本：兵部/都察院 1424.8-1425.3 兼任双带重列（CBDB 66883 1367-1431）；
  * 考据补名链：趙羾/熊概/軒輗（總督糧儲 1458-1463+都察院 1454-56 双带，
    CBDB 66894 卒 1464）/王軏（都察院 1532-33→戶部 1535→兵部 1536-39 削籍，
    原书 10x 四页目验）/張績（右都 1524→工部 1525-27 致仕）/王倶（吏部
    1488-1495 致仕謚文肃）/丘橒（1585 卒謚簡肅）/吳槚（孝宗实录弘治三年）/孫鑨。
"""
import json
from pathlib import Path

import pytest

from mingoff import official_njbuyuan as onb

DATA = Path(onb.DATA)
has_asset = (DATA / "vol2_njbuyuan_entries.json").is_file() and \
            (DATA / "official_njbuyuan.json").is_file()
pytestmark = pytest.mark.skipif(not has_asset, reason="南京部院数据资产未生成")


@pytest.fixture(scope="module")
def doc():
    return json.loads((DATA / "official_njbuyuan.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def tenures(doc):
    return doc["tenures"]


def by_person(tenures, name):
    return [t for t in tenures if t["person"] == name]


def test_scale(tenures):
    assert 800 <= len(tenures) <= 950
    span = (min(t["start_year"] for t in tenures),
            max(t["end_year"] for t in tenures))
    assert span == (1424, 1644), span


def test_offices_legal(tenures):
    legal = {"吏部", "戶部", "禮部", "兵部", "刑部", "工部", "總督糧儲", "都察院"}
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


def test_shi_kui_dual_tenure(tenures):
    """師逵：吏部+戶部 兼任 1424.8 双段至 1427.1 卒。"""
    for off in ("吏部", "戶部"):
        ts = [t for t in by_person(tenures, "師逵") if t["office"] == off]
        assert len(ts) == 1, ts
        t = ts[0]
        assert (t["start_year"], t["start_month"]) == (1424, 8), t
        assert (t["end_year"], t["end_month"]) == (1427, 1), t
        assert t["leave"] == "卒于任", t


def test_huang_fu_chain(tenures):
    """黃福：戶部 1432.8-1440.1 + 兵部 1433.8（兼掌），卒謚忠宣。"""
    hb = [t for t in by_person(tenures, "黃福") if t["office"] == "戶部"]
    bb = [t for t in by_person(tenures, "黃福") if t["office"] == "兵部"]
    assert hb and (hb[0]["start_year"], hb[0]["start_month"]) == (1432, 8), hb
    assert (hb[0]["end_year"], hb[0]["end_month"]) == (1440, 1), hb
    assert hb[0]["leave"] == "卒于任", hb[0]
    assert bb and bb[0]["start_year"] == 1433, bb


def test_wang_shu_chain(tenures):
    """王恕：都察院 1477.8-1478.3 → 兵部 1478.3-1479.1 → 1484.4-1486.9 致仕。"""
    dd = sorted([t for t in by_person(tenures, "王恕") if t["office"] == "都察院"],
                key=lambda t: t["start_year"])
    bb = sorted([t for t in by_person(tenures, "王恕") if t["office"] == "兵部"],
                key=lambda t: t["start_year"])
    assert dd and (dd[0]["start_year"], dd[0]["start_month"]) == (1477, 8), dd
    assert bb and (bb[0]["start_year"], bb[0]["start_month"]) == (1478, 3), bb
    assert bb[-1]["start_year"] == 1484 and bb[-1]["leave"] == "致仕", bb[-1]


def test_hai_rui(tenures):
    """海瑞：都察院 1586.2-1587.10 卒于任（万曆十五年十月十六）。"""
    ts = [t for t in by_person(tenures, "海瑞") if t["office"] == "都察院"]
    assert ts and (ts[0]["start_year"], ts[0]["start_month"]) == (1586, 2), ts
    assert (ts[0]["end_year"], ts[0]["end_month"]) == (1587, 10), ts
    assert ts[0]["leave"] == "卒于任", ts[0]


def test_wang_shouren(tenures):
    """王守仁：兵部 1521.7（巡撫南贛右副都遷，尋丁憂）。"""
    ts = [t for t in by_person(tenures, "王守仁") if t["office"] == "兵部"]
    assert ts and ts[0]["start_year"] == 1521, ts
    assert "丁憂" in ts[0]["note"], ts[0]["note"]


def test_shi_kefa_d15(tenures):
    """史可法：兵部 1643.7-1644.3 截尾 + 吏部署 1643-1644.3。"""
    bb = [t for t in by_person(tenures, "史可法") if t["office"] == "兵部"]
    jb = [t for t in by_person(tenures, "史可法") if t["office"] == "吏部"]
    assert bb and bb[0]["start_year"] == 1643 and bb[0]["end_year"] == 1644, bb
    assert bb[0]["end_clamped"], bb[0]
    assert jb and jb[0]["end_year"] == 1644, jb


def test_zhang_ben_dual(tenures):
    """張本：兵部/都察院 1424.8-1425.3 兼任双带重列（改行在兵尚）。"""
    for off in ("兵部", "都察院"):
        ts = [t for t in by_person(tenures, "張本") if t["office"] == off]
        assert ts and ts[0]["start_year"] == 1424, ts
        assert ts[0]["end_year"] == 1425 and ts[0]["leave"] == "改除", ts


def test_name_fix_chains(tenures):
    """考据补名轮锚点：单字名/形讹归一后成段。"""
    zl = [t for t in by_person(tenures, "趙羾") if t["office"] == "刑部"]
    assert zl and zl[0]["start_year"] == 1424, zl
    xg = sorted([t for t in by_person(tenures, "軒輗")],
                key=lambda t: (t["office"], t["start_year"]))
    assert {(t["office"], t["start_year"]) for t in xg} == \
        {("都察院", 1454), ("總督糧儲", 1458), ("都察院", 1464)}, xg
    wy = sorted([t for t in by_person(tenures, "王軏")],
                key=lambda t: (t["office"], t["start_year"]))
    assert {(t["office"], t["start_year"]) for t in wy} == \
        {("都察院", 1532), ("戶部", 1535), ("兵部", 1536)}, wy
    bb = [t for t in wy if t["office"] == "兵部"][0]
    assert (bb["end_year"], bb["end_month"]) == (1539, 5), bb
    assert bb["leave"] == "削籍", bb
    zj = sorted([t for t in by_person(tenures, "張績")],
                key=lambda t: (t["office"], t["start_year"]))
    assert {(t["office"], t["start_year"]) for t in zj} == \
        {("都察院", 1524), ("工部", 1525)}, zj
    assert not [t for t in tenures if t["person"] in
                ("趙", "熊", "軒輓", "軒覿", "軒親", "王輒", "王俱", "吳槽",
                 "儲灌", "儲罐", "孫豅", "余減", "熊腫", "呂維琪", "黃克瓚",
                 "薑寶", "鄒乾", "吳岳", "胡應臺")]


def test_no_overlap_same_person_office(tenures):
    by_key = {}
    for t in tenures:
        by_key.setdefault((t["person_id"], t["office"]), []).append(t)
    for ts in by_key.values():
        ts.sort(key=lambda t: t["start_year"])
        for a, b in zip(ts, ts[1:]):
            assert a["end_year"] < b["start_year"] or a.get("gap_years"), \
                (a["person"], a["office"], a["end_year"], b["start_year"])


def test_cbdb_core_aligned(tenures):
    """核心人物 CBDB 对齐锚。"""
    want = {"師逵": 66672, "王恕": 62505, "黃福": 30659, "海瑞": 30284,
            "王守仁": 30374, "史可法": 34792, "周瑄": 66971, "陰武卿": 130719,
            "趙羾": 66668, "熊概": 66897, "孫鑨": 125300, "儲巏": 133449}
    got = {}
    for t in tenures:
        if t["person"] in want and t.get("cbdb_id"):
            got[t["person"]] = t["cbdb_id"]
    for name, cid in want.items():
        assert got.get(name) == cid, (name, got.get(name))
