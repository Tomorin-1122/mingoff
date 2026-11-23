# -*- coding: utf-8 -*-
"""京卿/六科 粘连人名格子级修复（2026-11-07，正字别名轮第一波）。

背景：多人同格（≥3 人并排）的格子，OCR 无分隔粘连（如「嚴世蕃陸煒徐養正四、乙酉、…」），
split_persons 兜底只切 2–4 字头 → 产出「嚴世蕃陸」这类假人名（CBDB no-candidate）。

修复方式（证据两级）：
  1. CBDB 人名词典（BIOG_MAIN 正名+别名 48.8 万+9.5 万）对格子人名区贪心最长匹配，
     全部成分命中才采纳（`_scratch/keji_survey/propose_glue_split.py` 提议、人工逐条核对）；
  2. 拆出的成分与原书注文事件交叉印证（如 沈人種|何源 的「閏九、戊午、廿一,遷大理卿」
     与 順天府府尹 格「何源閏九、戊午、廿一,太常卿遷」同日互证）。

应用（组装前）：按 (year, office) 定位格子 → 删除垃圾碎片条目（人名精确指认）→
按 persons 重建（首条带注文/原文，余人注文空），一律 conf 0.5 + review 留痕。
注文列对应关系本就不可知（多人同格纪律），故注文体留在首条、不猜配。
"""
from __future__ import annotations

import copy

# 格子拆分规格：year/office 定位；remove=垃圾碎片人名（逐格实查）；glue=人名区粘连原文；
# persons=正确拆分（词典命中+原书互证）
CELL_SPLITS: dict[str, list[dict]] = {
    "jingqing": [
        {"year": 1425, "office": "通政使", "remove": ["古樸李", "嘉顧佐"],
         "glue": "古樸李嘉顧佐", "persons": ["古樸", "李嘉", "顧佐"]},
        {"year": 1557, "office": "通政使", "remove": ["汪宗", "元盧勳"],
         "glue": "汪宗元盧勳", "persons": ["汪宗元", "盧勳"]},
        {"year": 1557, "office": "大理卿", "remove": ["張舜臣胡"],
         "glue": "張舜臣胡叔廉錢邦彥", "persons": ["張舜臣", "胡叔廉", "錢邦彥"]},
        {"year": 1557, "office": "光祿卿", "remove": ["郝良臣胡"],
         "glue": "郝良臣胡叔廉何遷", "persons": ["郝良臣", "胡叔廉", "何遷", "盧宗哲"]},
        {"year": 1557, "office": "尚寶卿", "remove": ["嚴世蕃陸"],
         "glue": "嚴世蕃陸煒徐養正", "persons": ["嚴世蕃", "陸煒", "徐養正"]},
        {"year": 1573, "office": "太僕卿", "remove": ["羅良李幼"],
         "glue": "羅良李幼滋吴道直王世貞", "persons": ["羅良", "李幼滋", "吴道直", "王世貞"]},
        {"year": 1585, "office": "太常卿", "remove": ["沈人", "種何源"],
         "glue": "沈人種何源", "persons": ["沈人種", "何源"]},
        {"year": 1622, "office": "太常卿", "remove": ["白瑜趙南"],
         "glue": "白瑜趙南星朱光祚", "persons": ["白瑜", "趙南星", "朱光祚"]},
        {"year": 1622, "office": "光祿卿", "remove": ["白所知許"],
         "glue": "白所知許維新洪翼聖胡克儉", "persons": ["白所知", "許維新", "洪翼聖", "胡克儉"]},
    ],
    "kejishizhong": [
        {"year": 1499, "office": "工科", "remove": ["林廷", "玉韓智"],
         "glue": "林廷玉韓智", "persons": ["林廷玉", "韓智"]},
        {"year": 1543, "office": "禮科", "remove": ["李泰管見"],
         "glue": "李泰管見劉大直周采", "persons": ["李泰", "管見", "劉大直", "周采"]},
        {"year": 1543, "office": "兵科", "remove": ["王繼宗錢"],
         "glue": "王繼宗錢亮戴夢桂", "persons": ["王繼宗", "錢亮", "戴夢桂"]},
    ],
}

# 假人名移除（格子内容实为官名串行/标签渗漏，非人名）
REMOVES: dict[str, list[tuple[int, str, str]]] = {
    "jingqing": [(1612, "太常卿", "光祿卿")],   # 格子原文「光祿卿.」= 官名渗漏
    "kejishizhong": [],
}

# 正字修复（外部考据裁决轮 2026-11-17）：按 (year, office, person) 精确改人名。
# year 可为整数或 (lo, hi) 闭区间。裁决证据全录 ambig_verdicts_r1.json。
NAME_FIXES: dict[str, list[dict]] = {
    "jingqing": [
        {"year": 1381, "office": "通政使", "person": "張紳", "to": "張紞",
         "why": "p1010原行「張紞(試)」+明史卷151/列卿纪卷84洪武十四年試左通政；"
                "书法家张绅（登州人，官至浙江左布政使）为另一人"},
        {"year": 1390, "office": "通政使", "person": "茹瑋", "to": "茹瑺",
         "why": "太祖实录卷201：洪武廿三年闰四月卅壬辰通政使茹瑺改右副都御史，"
                "条注「閏四、壬辰、卅，改右副都」相合"},
        {"year": 1390, "office": "通政使", "person": "詹嶽", "to": "詹徽",
         "why": "实录卷201：左都御史詹徽署通政使司事；条注「閏四、壬辰、卅，左都署」相合；"
                "paddle 詹微=徽/微形近，詹徽蓝玉案坐诛"},
        {"year": (1463, 1470), "office": "大理卿", "person": "王檗", "to": "王槩",
         "why": "英宗实录卷358：天顺七年十月戊戌改巡抚陕西右副都御史王概为大理寺卿，"
                "条注「十、戊戌、十三，巡撫陝西右副都改」即此；檗为槩之误；"
                "改名后与王槩 1467-1473 并为一段 1463-1473"},
    ],
    "njbuyuan": [
        {"year": (1630, 1634), "office": "總督糧儲", "person": "呂維琪", "to": "呂維祺",
         "why": "明史卷267呂維祺：崇祯间南京户部尚书兼右都御史提督粮储，"
                "迁南京兵部尚书（1634/1「遷南兵尚」相合）；祺/琪形近（礻/王旁）"},
        # ---- 2026-11-22 单字名/形讹考据轮：11 例单字 + 变体，全部三方证 ----
        {"year": (1424, 1430), "office": "刑部", "person": "趙", "to": "趙羾",
         "why": "CBDB 66668 趙羾(1364-1436)南京刑部尚书窗合；原书 p260-266 印「趙羾」"
                "（羾字 Paddle 漏读）"},
        {"year": (1430, 1433), "office": "刑部", "person": "熊", "to": "熊概",
         "why": "CBDB 66897 熊概(1385-1434)卒宣德九年合段终 1433；都察院「大理卿遷」"
                "合明史熊概大理寺卿→南京右都御史链"},
        {"year": (1430, 1433), "office": "都察院", "person": "熊", "to": "熊概",
         "why": "同上（刑部/都察院兼任双带重列）"},
        {"year": (1463, 1464), "office": "總督糧儲", "person": "軒", "to": "軒輗",
         "why": "CBDB 66894 軒輗(卒1464)窗合；明史卷158 軒輗总督南京粮储"},
        {"year": (1487, 1488), "office": "都察院", "person": "屠", "to": "屠滽",
         "why": "CBDB 131299 屠滽(1441-1512)窗合；成化末南京右都御史"},
        {"year": (1490, 1493), "office": "吏部", "person": "王", "to": "王倶",
         "why": "原书 p327/329/330 印「王倶」（倶字 Paddle 漏读），与 p324 全名同人"},
        {"year": 1501, "office": "工部", "person": "董", "to": "董鉞",
         "why": "原书 p337 印「董鉞」（鉞字漏读）"},
        {"year": 1526, "office": "工部", "person": "張", "to": "張績",
         "why": "原书 p364 印「張績」（績字漏读），与 p365 同人"},
        {"year": 1535, "office": "戶部", "person": "王", "to": "王軏",
         "why": "原书 p373 印「王軏」（軏字漏读）"},
        {"year": (1537, 1538), "office": "兵部", "person": "王", "to": "王軏",
         "why": "原书 p375/376 印「王軏」；1535 戶部→1537 兵部迁转同人"},
        {"year": 1558, "office": "兵部", "person": "張", "to": "張鏊",
         "why": "原书 p396 印「張鏊」（鏊字漏读），并入 1555-1560 段"},
        {"year": 1591, "office": "吏部", "person": "孫", "to": "孫鑨",
         "why": "CBDB 125300 孫鑨(1525-1594)；原书 p430 印「孫鑨」，1590 全名同人"},
        # ---- 形讹/变体归一（原书字形 + CBDB 写法双证）----
        {"year": (1590, 1593), "office": "吏部", "person": "孫豅", "to": "孫鑨",
         "why": "原书 p428 印「孫鑨」；CBDB 125300；与陸光祖「改刑尚」同页互证"},
        {"year": (1507, 1508), "office": "總督糧儲", "person": "儲灌", "to": "儲巏",
         "why": "原书 p343 印「儲巏」（山旁）；CBDB 133449 儲巏(1457-1513)窗合"},
        {"year": (1507, 1508), "office": "總督糧儲", "person": "儲罐", "to": "儲巏",
         "why": "同上（p344 续页同形）"},
        {"year": (1490, 1491), "office": "總督糧儲", "person": "吳槽", "to": "吳槚",
         "why": "原书 p326 印「吳槚」；孝宗实录弘治三年「右副都御史吴槚丁忧服阕改"
                "南京都察院总督粮储」+四年四月降山西左布政使链全合；CBDB 缺载"},
        {"year": (1641, 1642), "office": "兵部", "person": "余減", "to": "余珹",
         "why": "原书 p479 印「余珹」（王旁+成）；CBDB 374799；崇祯十四年十月"
                "协理戎政兵左侍迁南京兵部"},
        {"year": (1504, 1505), "office": "戶部", "person": "熊腫", "to": "熊翀",
         "why": "原书 p340 印「熊翀」（羽旁中）；孝宗实录「分巡副使熊翀」；"
                "CBDB 132269 熊翀；正德五年卒链合"},
        {"year": (1488, 1495), "office": "吏部", "person": "王俱", "to": "王倶",
         "why": "原书 p324 印「王倶」；弘治八年卒赠太子太保謚文肃；CBDB 缺载"},
        {"year": (1526, 1527), "office": "工部", "person": "張嶺", "to": "張績",
         "why": "原书 p365 印「張績」（10x 目验 龶+貝=責）；嘉靖六年三月致仕、"
                "十年正月卒；世宗实录同事件文本作张瓒（殆知阁 OCR 或原名存疑），照录原书"},
        {"year": (1564, 1573), "office": "禮部", "person": "尹台", "to": "尹臺",
         "why": "CBDB 34710 尹臺(1506-1579)；原书 p402-411 跨页台/臺混读，"
                "归一后 1563-1574 一段（贬为民→起復→致仕链）"},
        {"year": (1628, 1630), "office": "兵部", "person": "胡應臺", "to": "胡應台",
         "why": "CBDB 365460 记「胡應台」；总督/巡抚表同 id 三表一致"},
        {"year": (1587, 1589), "office": "禮部", "person": "薑寶", "to": "姜寶",
         "why": "CBDB 128983 姜寶(1514-1593)；姜为姓氏正字，薑为 Paddle 误读"},
        {"year": (1467, 1469), "office": "禮部", "person": "鄒乾", "to": "鄒幹",
         "why": "CBDB 523844 鄒幹；成化三年召还京改礼部尚书链合"},
        {"year": (1567, 1570), "office": "吏部", "person": "吳岳", "to": "吳嶽",
         "why": "CBDB 68315 吳嶽(1504-1570)南京吏部尚书→兵部寻致仕链合"},
        {"year": 1570, "office": "兵部", "person": "吳岳", "to": "吳嶽",
         "why": "同上"},
        {"year": 1567, "office": "禮部", "person": "吳岳", "to": "吳嶽",
         "why": "同上"},
        {"year": (1615, 1619), "office": "兵部", "person": "黃克瓚", "to": "黃克纘",
         "why": "CBDB 131382 黃克纘；糹/王旁形讹；与 1612-1616 段重叠 1615-1616 为一人"},
        # ---- 跨年异体链归一（原书 10x 目验：同一人第二字被 Paddle 误读多种）----
        {"year": (1454, 1454), "office": "都察院", "person": "軒", "to": "軒輗",
         "why": "p290「南管糧右副都遷左副都理院事」；与 1455 軒輓/1456 軒覿 同人"},
        {"year": (1455, 1455), "office": "都察院", "person": "軒輓", "to": "軒輗",
         "why": "輗/輓 車旁形讹（免/兒）；CBDB 66894 軒輗(卒1464) 链合"},
        {"year": 1456, "office": "都察院", "person": "軒覿", "to": "軒輗",
         "why": "輗/覿 形讹（兒/見）；總督糧儲 1459-60 軒覿 同人"},
        {"year": 1457, "office": "都察院", "person": "軒覿", "to": "軒輗",
         "why": "p293 同上；「二、庚子、六，遷刑尚」段终"},
        {"year": 1464, "office": "都察院", "person": "軒輓", "to": "軒輗",
         "why": "p300 印「軒輗」；「總督粮储左都改」天顺八年三月复左都（CBDB 卒 1464）"},
        {"year": 1458, "office": "總督糧儲", "person": "軒輓", "to": "軒輗",
         "why": "同上"},
        {"year": (1459, 1460), "office": "總督糧儲", "person": "軒覿", "to": "軒輗",
         "why": "同上；1463 軒、1464「軒改南左都」链终（CBDB 卒 1464）"},
        {"year": (1461, 1462), "office": "總督糧儲", "person": "軒親", "to": "軒輗",
         "why": "輗/親 形讹"},
        {"year": 1486, "office": "都察院", "person": "屠", "to": "屠滽",
         "why": "p322 印「屠滽」（滽漏读），1487-88 全名同人；「右都改」入场"},
        {"year": 1500, "office": "工部", "person": "董", "to": "董鉞",
         "why": "p336 印「董鉞」，1501 同人；「南禮左侍遷」入场"},
        {"year": (1524, 1524), "office": "都察院", "person": "張", "to": "張績",
         "why": "p362 張績任南京右都御史（1525「南右都改」自证），单字=績漏读"},
        {"year": 1525, "office": "工部", "person": "張", "to": "張績",
         "why": "p363 印「張績」四栏（崔文奎/陳雍/吳廷舉/張績），績漏读提升后归一"},
        {"year": (1532, 1532), "office": "都察院", "person": "王", "to": "王軏",
         "why": "p370 印「王軏」（10x 目验），1533 王輒 同人；「總儲户左侍遷」"},
        {"year": 1533, "office": "都察院", "person": "王輒", "to": "王軏",
         "why": "p371 10x 目验「王軏」（車+兀非輒）；1536「南户尚改」→兵部链"},
        {"year": (1536, 1536), "office": "兵部", "person": "王", "to": "王軏",
         "why": "p374 同王軏（「南户尚改」接 1535 戶部段）"},
        {"year": 1539, "office": "兵部", "person": "王輒", "to": "王軏",
         "why": "p377 10x 目验「王軏」；「五、甲戌、七，削籍」段终"},
        {"year": 1585, "office": "吏部", "person": "丘", "to": "丘橒",
         "why": "p423 印「丘橒」（木+雲）；「刑左侍遷；十二月卒，贈太子少保謚簡肅」；"
                "CBDB 缺载 NULL"},
    ],
}


def apply_glue_repair(entries: list[dict], table: str,
                      report: dict | None = None) -> list[dict]:
    """应用格子拆分/移除。返回新列表（不 mutate 入参）。"""
    rep = report if report is not None else {}
    out = [copy.deepcopy(e) for e in entries]
    splits, removes, fixes = 0, 0, 0

    # 正字修复：考据裁决改人名（组装前生效，同名合并自然发生）
    for spec in NAME_FIXES.get(table, []):
        for e in out:
            if e["office"] != spec["office"] or e["person"] != spec["person"]:
                continue
            y = spec["year"]
            ok = (y == e["year"]) if isinstance(y, int) else (y[0] <= e["year"] <= y[1])
            if ok:
                e["person"] = spec["to"]
                e["review"] = f"正字修复(考据轮2026-11-17)：{spec['why']}"
                e["src"] = "name-fix"
                fixes += 1

    for spec in CELL_SPLITS.get(table, []):
        idxs = [i for i, e in enumerate(out)
                if e["year"] == spec["year"] and e["office"] == spec["office"]
                and e["person"] in spec["remove"]]
        if not idxs:
            continue
        first = out[idxs[0]]
        raw = first.get("raw", "")
        note = raw[len(spec["glue"]):].strip(" ，。") if raw.startswith(spec["glue"]) \
            else first.get("note", "")
        persons = spec["persons"]
        rebuilt = []
        for k, p in enumerate(persons):
            rebuilt.append({
                "year": spec["year"], "office": spec["office"], "person": p,
                "note": note if k == 0 else "",
                "raw": raw if k == 0 else "",
                "conf": 0.5,
                "review": f"多人同格({len(persons)}人)，注文列对应丢失；"
                          f"按CBDB词典+原书格子拆分",
                "src": "glue-split",
            })
        at = idxs[0]
        for i in sorted(idxs, reverse=True):
            del out[i]
        out[at:at] = rebuilt
        splits += 1

    for (year, office, person) in REMOVES.get(table, []):
        before = len(out)
        out = [e for e in out
               if not (e["year"] == year and e["office"] == office
                       and e["person"] == person)]
        removes += before - len(out)

    rep["glue_repair"] = {"table": table, "cells_split": splits, "removed": removes,
                          "name_fixes": fixes}
    return out
