# -*- coding: utf-8 -*-
"""京卿/六科人物 CBDB 对齐：official_{jingqing,kejishizhong} 未对齐实体 → person_cbdb_v1.json。

判据同部院 match_buyuan_cbdb.py（规范 3.2 + match_cbdb 8 层思想，宁空勿误挂）：
  1. 候选集 = BIOG_MAIN 精确同名 ∪ ALTNAME_DATA 别名同名（本名+简/繁归一形）；
  2. 生卒与段 span 完全不相斥才入围（卒年早于段起点 40 年+ = 硬冲突，任职再像也不挂）；
  3. 打分 = 时间相容（生卒窗重叠/段长）+ 本衙任职记录（POSTED_TO_OFFICE_DATA 年份相交
     且官名含本表关键词）；
  4. 唯一候选 ≥0.5 或 分差 >0.4 且 ≥1.0 才挂；并列/不足 → unresolved（top-4 留档）；
  5. MANUAL_MAP 人工裁决优先（method=manual / manual-null，带 note 留痕）；
     旧映射文件存在则合并、不覆盖人工结果。

用法：PYTHONPATH=src python scripts/match_official_cbdb.py [--table jingqing|kejishizhong]
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "src" / "mingoff" / "data"
CBDB = Path(r"C:\Users\31698\projects\guji-pipeline\_cbdb\cbdb_20261010.sqlite3")

# 简体→繁体（同部院：只映射确证字形）
S2T = {"邓": "鄧", "刘": "劉", "冲": "沖", "赵": "趙", "凯": "凱", "万": "萬",
       "吴": "吳", "吕": "呂", "张": "張", "陈": "陳", "杨": "楊", "黄": "黃",
       "马": "馬", "许": "許", "冯": "馮", "蒋": "蔣", "韩": "韓", "孙": "孫",
       "郑": "鄭", "王": "王", "李": "李",
       # 2026-11-28 京卿(南京)轮扩字：OCR 模块 SAFE_S2T 同款 + opencc 单候选 +
       # 简繁多候选中人名侧确证字形（凌→淩/台→臺/征→徵，参照尹台→尹臺先例）。
       # 姓氏敏感字不映射（余岳于后谷斗采沈范姜游松朱等保持原形）。
       "卢": "盧", "钱": "錢", "顾": "顧", "饶": "饒", "龚": "龔", "钟": "鐘",
       "鲍": "鮑", "锡": "錫", "钺": "鉞", "锺": "鍾", "鉴": "鑑", "荫": "蔭",
       "谭": "譚", "阴": "陰", "毕": "畢", "简": "簡", "记": "記", "铨": "銓",
       "盖": "蓋", "释": "釋", "钊": "釗", "钗": "釵", "贞": "貞", "鲁": "魯",
       "参": "參", "焕": "煥", "悦": "悅", "鹏": "鵬", "瑶": "瑤", "晋": "晉",
       "荆": "荊", "静": "靜", "鲂": "魴", "彦": "彥", "凤": "鳳", "肿": "腫",
       "训": "訓", "韦": "韋", "东": "東", "车": "車", "贝": "貝", "齐": "齊",
       "龙": "龍", "叶": "葉", "丰": "豐", "广": "廣", "庆": "慶", "荣": "榮",
       "垫": "墊", "廪": "廩", "强": "強", "潜": "潛", "焖": "燜", "碱": "鹼",
       "纪": "紀", "绍": "紹", "绑": "綁", "葱": "蔥", "觉": "覺", "镕": "鎔",
       "颙": "顒", "鹤": "鶴", "龄": "齡", "凌": "淩", "台": "臺", "征": "徵",
       "勋": "勳", "勲": "勳", "仆": "僕", "胪": "臚", "宝": "寶", "应": "應"}

# 表配置：输入 / 输出 / 本衙任职官名关键词（CBDB OFFICE_CODES 官名子串）/ 人工裁决
# 关键词精度原则：只认本表座主官（如「司通政使」不会命中右通政；「X科都給事中」不命中左右給事中）
TABLES: dict[str, dict] = {
    "jingqing": {
        "title": "京卿年表（京師）",
        "input": "official_jingqing.json",
        "out_map": "vol1_jingqing_person_cbdb_v1.json",
        "out_review": "vol1_jingqing_cbdb_unresolved.json",
        "old_maps": ["vol1_jingqing_person_cbdb_v1.json"],   # 自合并：重跑不覆盖人工/既有结果
        "office_hint": {
            "通政使": ["通政使司通政使"],
            "大理卿": ["大理寺卿", "大理卿"],
            "太常卿": ["太常寺卿", "太常卿"],
            "光祿卿": ["光祿寺卿", "光祿卿"],
            "太僕卿": ["太僕寺卿", "太僕卿"],
            "鴻臚卿": ["鴻臚寺卿", "鴻臚卿"],
            "尚寶卿": ["尚寶司卿", "尚寶卿"],
            "順天府府尹": ["順天府府尹", "府尹"],
        },
        "hint_fallback": ["卿", "府尹"],
        # 仕历链证据：本衙系统内任意职（CBDB 对座主官 recording 稀，但左/右/少卿等
        # 迁转链常见）——候选在本衙系统 ±6 年内有任职记录即 +0.5，唯一命中才随分差挂
        "career_hint": {
            "通政使": ["通政"], "大理卿": ["大理寺"], "太常卿": ["太常寺"],
            "光祿卿": ["光祿寺"], "太僕卿": ["太僕寺"], "鴻臚卿": ["鴻臚寺"],
            "尚寶卿": ["尚寶司"], "順天府府尹": ["順天府"],
        },
        "keep_null": set(),       # 人工既定 NULL（如部院李本 D44），留待 review 后增补
        "manual": {               # person_id → {"id": int|None, "note": str}，人工裁决留痕
            # 曾秉正 66533：CBDB 通政使 1377–1382 任职记录 + 卒 1382，与段 [1382,1382] 吻合
            "曾秉正": {"id": 66533,
                      "note": "CBDB 通政使 1377–1382 任职记录 + 卒 1382，段 [1382,1382] 吻合"},
            # 汪宗尹：CBDB 无此人条目（收作汪宗伊 127510 别名），但书内 1570–71 尚寶卿与
            # 1573–74 光祿卿（汪宗伊）是相邻两任，同一人还是兄弟两人待考 → NULL 留待正字轮
            "汪宗尹": {"id": None,
                      "note": "CBDB 无条目（仅作汪宗伊别名收）；与汪宗伊 1573–74 是相邻两任，"
                              "同一人抑或两人待考，宁空勿误挂"},
        },
    },
    "kejishizhong": {
        "title": "六科都給事中年表",
        "input": "official_kejishizhong.json",
        "out_map": "vol2_kejishizhong_person_cbdb_v1.json",
        "out_review": "vol2_kejishizhong_cbdb_unresolved.json",
        "old_maps": ["vol2_kejishizhong_person_cbdb_v1.json"],   # 自合并
        "office_hint": {
            "吏科": ["吏科都給事中", "都給事中"],
            "戶科": ["戶科都給事中", "都給事中"],
            "禮科": ["禮科都給事中", "都給事中"],
            "兵科": ["兵科都給事中", "都給事中"],
            "刑科": ["刑科都給事中", "都給事中"],
            "工科": ["工科都給事中", "都給事中"],
        },
        "hint_fallback": ["都給事中"],
        "career_hint": {
            "吏科": ["吏科"], "戶科": ["戶科"], "禮科": ["禮科"],
            "兵科": ["兵科"], "刑科": ["刑科"], "工科": ["工科"],
        },
        "keep_null": set(),
        "manual": {
            # 凌義渠 34757：生卒 1593–1644 与史实吻合（甲申殉节），京卿表同名 scored-unique 同证
            "凌義渠": {"id": 34757,
                      "note": "生卒 1593–1644 与史实吻合；京卿表同名候选 scored-unique 同证"},
            # 薛國觀 362351：index 1589 与天啟/崇禎朝仕历相合（另一候选 133302 无任何年代信息）
            "薛國觀": {"id": 362351,
                      "note": "index 1589 与天啟/崇禎朝仕历相合；另一候选 133302 无任何年代信息"},
            # 范淑泰 360850：index 1598 与崇禎初工科給事中仕历相合（另一候选无年代信息）
            "范淑泰": {"id": 360850,
                      "note": "index 1598 与崇禎初工科給事中仕历相合；另一候选无年代信息"},
            # 張孔教 125527：卒 1644 + index 1581，与 吏科 1617 署–1622 遷 仕历相合；
            # 另一候选 345329 无任何年代/任职信息
            "張孔教": {"id": 125527,
                      "note": "卒 1644 + index 1581 与吏科 1617–1622 仕历相合；另一候选无年代信息"},
        },
    },
    "shilang": {
        "title": "部院侍郎年表（京師）",
        "input": "official_shilang.json",
        "out_map": "vol1_shilang_person_cbdb_v1.json",
        "out_review": "vol1_shilang_cbdb_unresolved.json",
        "old_maps": ["vol1_shilang_person_cbdb_v1.json"],   # 自合并
        "office_hint": {
            **{f"{m}侍郎": [f"{m}侍郎"] for m in ("吏部", "戶部", "禮部", "兵部", "刑部", "工部")},
            **{f"{m}左侍郎": [f"{m}左侍郎", f"{m}侍郎"] for m in ("吏部", "戶部", "禮部", "兵部", "刑部", "工部")},
            **{f"{m}右侍郎": [f"{m}右侍郎", f"{m}侍郎"] for m in ("吏部", "戶部", "禮部", "兵部", "刑部", "工部")},
            "副都御史": ["副都御史"],
            "左副都御史": ["左副都御史", "副都御史"],
            "右副都御史": ["右副都御史", "副都御史"],
            "御史中丞": ["御史中丞", "御史"],
            "提督易州山廠": ["山廠"],
            "總糧儲": ["總督倉場", "倉場", "糧儲"],
        },
        "hint_fallback": ["侍郎", "御史"],
        "career_hint": {
            **{f"{m}{s}": [m] for m in ("吏部", "戶部", "禮部", "兵部", "刑部", "工部")
               for s in ("侍郎", "左侍郎", "右侍郎")},
            "副都御史": ["御史"], "左副都御史": ["御史"], "右副都御史": ["御史"],
            "御史中丞": ["御史"],
            "提督易州山廠": ["工部", "山廠"], "總糧儲": ["總督倉場", "戶部"],
        },
        "keep_null": set(),
        "manual": {
            # 王之寀：书页 p964（崇禎四年）兵部带白纸黑字印王之寀（1631 在任），
            # 而 CBDB 65713 卒 1627——书库矛盾待考，宁空勿误挂
            "王之寀": {"id": None,
                      "note": "书 p964 崇禎四年兵部带仍印王之寀，CBDB 65713 卒 1627 矛盾，待考"},
        },
    },
    "jingying": {
        "title": "总督京营戎政大臣年表",
        "input": "official_jingying.json",
        "out_map": "vol3_jingying_person_cbdb_v1.json",
        "out_review": "vol3_jingying_cbdb_unresolved.json",
        "old_maps": ["vol3_jingying_person_cbdb_v1.json"],
        "office_hint": {
            "總督京營戎政": ["总督京营戎政", "提督京营戎政", "总督京营"],
            "協理京營戎政": ["协理京营戎政", "協理京營戎政", "提督京营戎政"],
            "五軍營": ["五军营", "五军"],
            "三千營": ["三千营", "神枢营"],
            "神樞營": ["神枢营", "三千营"],
            "神機營": ["神机营"],
            "京營參將": ["京营参将", "参将"],
        },
        "hint_fallback": ["京营", "营"],
        "career_hint": {
            "總督京營戎政": ["京营"], "協理京營戎政": ["京营"],
            "五軍營": ["京营", "五军"], "三千營": ["京营", "神枢", "三千"],
            "神樞營": ["京营", "神枢"], "神機營": ["京营", "神机"],
            "京營參將": ["京营", "参将"],
        },
        "keep_null": set(),
        "manual": {},
    },
    "zongdu": {
        "title": "总督年表",
        "input": "official_zongdu.json",
        "out_map": "vol3_zongdu_person_cbdb_v1.json",
        "out_review": "vol3_zongdu_cbdb_unresolved.json",
        "old_maps": ["vol3_zongdu_person_cbdb_v1.json"],
        "office_hint": {
            "兩廣": ["总督两广"], "宣大": ["总督宣大", "宣大"],
            "薊遼": ["总督蓟辽", "蓟辽"], "漕運": ["总督漕运", "漕运"],
            "河道": ["总督河道", "总理河道", "河道"],
            "陕西三邊": ["陕西三边", "三边"], "貴州": ["总督贵州"],
            "京師": ["总督京师"], "遼東": ["总督辽东"],
            "遼東經略": ["辽东经略", "经略"], "朝鮮": ["经略朝鲜", "朝鲜"],
            "經略": ["经略"], "河漕": ["总督河漕"],
            "湖廣四川貴州": ["总督四川贵州", "四川贵州"],
            "川貴湖廣": ["总督川贵", "四川贵州湖广"],
            "總督五省軍務": ["总理", "总督"],
            "總督": ["总督"], "保定": ["总督保定", "保定"],
        },
        "hint_fallback": ["总督", "总理", "经略"],
        "career_hint": {
            "兩廣": ["两广", "广东", "广西"], "宣大": ["宣府", "大同"],
            "薊遼": ["蓟州", "辽东"], "漕運": ["漕运", "凤阳"],
            "河道": ["河道"], "陕西三邊": ["固原", "宁夏", "甘肃", "延绥"],
            "貴州": ["贵州"], "遼東": ["辽东"], "遼東經略": ["辽东"],
            "朝鮮": ["朝鲜"], "經略": ["朝鲜", "辽东"],
            "湖廣四川貴州": ["四川", "贵州"], "川貴湖廣": ["四川", "贵州", "湖广"],
        },
        "keep_null": set(),
        "manual": {
            # 商周祚：部院+京卿双证 339168(idx1571)；总督侧误挂 54150(idx1575) 同名重出条
            "商周祚": {"id": 339168,
                      "note": "部院+京卿双证 339168；54150(idx1575) 疑 CBDB 重出条，归一"},
            # 孫應奎：CBDB 68295/68296 同名重出条；部院表已裁 68295(d-1570,idx1507)
            "孫應奎": {"id": 68295,
                      "note": "部院表已裁 68295；68296 为重出条，归一"},
        },
    },
    "xunfu": {
        "title": "巡抚年表",
        "input": "official_xunfu.json",
        "out_map": "vol3_xunfu_person_cbdb_v1.json",
        "out_review": "vol3_xunfu_cbdb_unresolved.json",
        "old_maps": ["vol3_xunfu_person_cbdb_v1.json"],
        "office_hint": {
            "江西": ["巡抚江西"], "浙江": ["巡抚浙江"], "湖廣": ["巡抚湖广"],
            "山東": ["巡抚山东"], "山西": ["巡抚山西"], "陕西": ["巡抚陕西"],
            "河南": ["巡抚河南"], "四川": ["巡抚四川"], "貴州": ["巡抚贵州"],
            "雲南": ["巡抚云南"], "廣西": ["巡抚广西"], "廣東": ["巡抚广东"],
            "福建": ["巡抚福建"], "遼東": ["巡抚辽东"], "宣府": ["巡抚宣府"],
            "大同": ["巡抚大同"], "甘肅": ["巡抚甘肃"], "寧夏": ["巡抚宁夏"],
            "延綏": ["巡抚延绥"], "應天": ["巡抚应天", "应天巡抚"],
            "鳳陽": ["巡抚凤阳"], "鄖陽": ["巡抚郧阳"], "保定": ["巡抚保定"],
            "順天": ["巡抚顺天"], "天津": ["巡抚天津"], "登萊": ["巡抚登莱"],
            "南赣": ["巡抚南赣", "南赣巡抚"], "南直隸蘇松": ["巡抚苏松"],
            "河南山西": ["巡抚河南", "巡抚山西"], "北直隸山東": ["巡抚山东"],
            "大同宣府": ["巡抚大同", "巡抚宣府"],
        },
        "hint_fallback": ["巡抚"],
        "career_hint": {
            **{p: [p] for p in ("江西", "浙江", "湖广", "山东", "山西", "陕西",
                                "河南", "四川", "贵州", "云南", "广西", "广东",
                                "福建", "辽东", "宣府", "大同", "甘肃", "宁夏",
                                "延绥", "郧阳", "保定", "顺天", "天津", "登莱")},
            "南直隸蘇松": ["苏州", "松江"], "應天": ["应天", "苏州"],
            "河南山西": ["河南", "山西"], "北直隸山東": ["山东", "北直隶"],
            "大同宣府": ["大同", "宣府"],
        },
        "keep_null": set(),
        "manual": {
            # 王永壽：巡抚侧误挂 69123（清人 idx1787 卒 1850）；正统景泰间王永壽无确证，宁空
            "王永壽": {"id": None,
                      "note": "69123 卒 1850 与正统段(湖廣1454-56/貴州1455-57)硬冲突，宁空勿误挂"},
            # 張鎣：部院+侍郎双证 347193(idx1418)；130680(1422-1493) 疑 CBDB 重出条
            "張鎣": {"id": 347193,
                    "note": "部院+侍郎双证 347193；130680 疑重出条，归一"},
        },
    },    "zongbing": {
        "title": "镇守总兵官年表",
        "input": "official_zongbing.json",
        "out_map": "vol3_zongbing_person_cbdb_v1.json",
        "out_review": "vol3_zongbing_cbdb_unresolved.json",
        "old_maps": ["vol3_zongbing_person_cbdb_v1.json"],
        "office_hint": {
            **{r: [f"镇守{r}总兵", f"{r}总兵", "总兵官", "总兵"]
               for r in ("薊州", "宣府", "大同", "遼東", "寧夏", "甘肅", "延綏", "陕西",
                         "湖廣", "昌平", "保定", "通州", "山東", "河南", "密雲", "雲南",
                         "貴州", "四川", "廣西", "浙江", "福建", "凉州", "兩廣", "廣東",
                         "臨洮", "松潘", "四川松潘", "京師", "漕運", "南贛")},
            "薊州山海": ["山海关", "总兵官"],
            "昌平易州": ["昌平", "总兵官"],
        },
        "hint_fallback": ["总兵官", "总兵", "副總兵"],
        "career_hint": {
            **{r: [r, "".join(S2T.get(c, c) for c in r)]
               for r in ("薊州", "宣府", "大同", "遼東", "寧夏", "甘肅", "延綏",
                         "湖廣", "昌平", "保定", "通州", "山東", "河南", "密雲",
                         "雲南", "貴州", "四川", "廣西", "浙江", "福建", "凉州",
                         "兩廣", "廣東", "臨洮", "松潘")},
        },
        "keep_null": set(),
        "manual": {},
    },
    "buzhengshi": {
        "title": "承宣布政使年表",
        "input": "official_buzhengshi.json",
        "out_map": "vol4_buzhengshi_person_cbdb_v1.json",
        "out_review": "vol4_buzhengshi_cbdb_unresolved.json",
        "old_maps": ["vol4_buzhengshi_person_cbdb_v1.json"],
        "office_hint": {
            **{pr: [f"{pr}布政", f"{pr}左布政", f"{pr}右布政", "布政使"]
               for pr in ("北平", "山東", "山西", "河南", "四川", "江西", "浙江",
                          "福建", "廣東", "廣西", "湖廣", "雲南", "貴州")},
            "陕西": ["陕西布政", "陝西布政", "陕西左布政", "陝西左布政", "陝西右布政"],
        },
        "hint_fallback": ["布政使", "參政", "參議"],
        "career_hint": {
            **{pr: [pr, "".join(S2T.get(c, c) for c in pr)]
               for pr in ("北平", "山東", "山西", "河南", "陕西", "四川", "江西",
                          "浙江", "福建", "廣東", "廣西", "湖廣", "雲南", "貴州")},
        },
        "keep_null": set(),
        "manual": {
            # 2026-11-21 冲突 triage：CBDB 重出条按老表多表双证值归一（office_raw 留痕见 unresolved）
            "何鰲": {"id": 128463, "note": "段1533-1550嘉靖，128463(1497-1559) 吻合；311991(idx1490) 疑重出"},
            "党馨": {"id": 205616, "note": "段1589湖廣万历，与巡抚表一致"},
            "張本": {"id": 66903,
                      "note": "CBDB 同名两代：66883(1367-1431)=永乐张本(侍郎1406-24)；弘治湖广布政使 1502-03 归 66903(1437-1508)"},
            "張瓚": {"id": 67443,
                      "note": "CBDB 同名两代：67450(1473-1542)=弘治嘉靖张瓚(侍郎1478-1535/京卿1525-31)；成化浙江布政使 1471-74 归 67443(1427-1481)"},
            "徐作": {"id": 204951, "note": "京卿表证；530915 疑重出条"},
            "徐貫": {"id": 198667, "note": "侍郎+巡抚双证(1422-)；479757 疑重出条"},
            "文明": {"id": 126424, "note": "部院证；503111 疑重出条"},
            "李嗣": {"id": 127965, "note": "侍郎+巡抚双证；470109 疑重出条"},
            "李敏": {"id": 67840,
                      "note": "CBDB 同名两代：67848(卒1585,idx1522)=京卿1565-67/六科1553-56李敏；成化四川/山西布政使 1474-77 归 67840(1425-1491)"},
            "李貢": {"id": 127870, "note": "侍郎证；503100 疑重出条"},
            "王敏": {"id": 100799, "note": "部院证；503089 疑重出条"},
            "王詔": {"id": 67938,
                      "note": "CBDB 同名两代：67953(卒1480,idx1417)=侍郎1469-80王詔；成化湖广/云南布政使 1483-88 归 67938(1428-1491)"},
            "畢亨": {"id": 131062, "note": "部院证；198441(idx1420) 与段1502-04 相距太远，待考"},
            "謝存儒": {"id": 133159, "note": "巡抚证；503117 疑重出条"},
            "路璧": {"id": 132032, "note": "六科证；479751 疑重出条"},
            "鄭洛": {"id": 125020, "note": "巡抚证；214361(idx1523) 疑重出条"},
            "高友璣": {"id": 129362, "note": "四表双证(1461-1546)；503087 疑重出条"},
            # 於/于 简繁变体（CBDB 收于形；生卒窗硬含段，形讹反查唯一命中）
            "侯於趙": {"id": 129248, "note": "CBDB 侯于趙(1536-1597)，於/于变体；生卒窗硬含段1580-83"},
            "周於德": {"id": 205516, "note": "CBDB 周于德(1538-)，於/于变体；段1555-1600 相容"},
        },
    },
    "zhongshu": {
        "title": "中書省大臣年表",
        "input": "official_zhongshu.json",
        "out_map": "vol1_zhongshu_person_cbdb_v1.json",
        "out_review": "vol1_zhongshu_cbdb_unresolved.json",
        "old_maps": ["vol1_zhongshu_person_cbdb_v1.json"],
        # CBDB 官名：中書省左丞相/中書省右丞相/中書省平章政事/中書省左丞/
        # 中書省右丞/參知政事（元末明初人物，多带「中書省」前缀）
        "office_hint": {
            "左丞相": ["左丞相"], "右丞相": ["右丞相"],
            "平章政事": ["平章政事", "平章"],
            "左丞": ["左丞"], "右丞": ["右丞"],
            "參知政事": ["參知政事", "参知政事"],
        },
        "hint_fallback": ["丞相", "平章政事", "參知政事", "左丞", "右丞"],
        "career_hint": {
            o: ["中書省", "中书省"] for o in
            ("左丞相", "右丞相", "平章政事", "左丞", "右丞", "參知政事")
        },
        "keep_null": set(),
        "manual": {},
    },
    "anchashi": {
        "title": "提刑按察使年表",
        "input": "official_anchashi.json",
        "out_map": "vol4_anchashi_person_cbdb_v1.json",
        "out_review": "vol4_anchashi_cbdb_unresolved.json",
        "old_maps": ["vol4_anchashi_person_cbdb_v1.json"],
        # CBDB 官名「提刑按察使司按察使/按察使」不含辖区——辖区证据走
        # use_addr 地址并串 + career_hint 省名（副使/僉事不含「按察使」子串，
        # 天然排除）
        "office_hint": {pr: ["按察使"] for pr in
                        ("北平", "山東", "山西", "河南", "陝西", "陕西", "四川",
                         "江西", "湖廣", "浙江", "福建", "廣東", "廣西", "雲南",
                         "貴州", "交阯", "交趾")},
        "hint_fallback": ["按察使"],
        "career_hint": {
            **{pr: [pr, "".join(S2T.get(c, c) for c in pr)]
               for pr in ("北平", "山東", "山西", "河南", "陕西", "四川", "江西",
                          "浙江", "福建", "廣東", "廣西", "湖廣", "雲南", "貴州",
                          "交阯", "交趾")},
        },
        "use_addr": True,
        "keep_null": set(),
        "manual": {
            # 於/于 变体——按察使表专属（中书省人物无此问题）
            "侯於趙": {"id": 129248, "note": "CBDB 侯于趙(1536-1597)，於/于变体"},
            "周於德": {"id": 205516, "note": "CBDB 周于德(1538-)，於/于变体"},
            # 2026-11-22 跨表冲突 triage（多表双证优先；重出条让位）
            "何鰲": {"id": 128463,
                     "note": "段1543-44貴州在 128463(1497-1559) 窗内；287410(idx1498) 疑重出"},
            "劉喬": {"id": 305290,
                     "note": "湖廣按使1488→布政使1489-93 仕历连续（同 305290）；201108(1465-) 疑重出"},
            "劉敷": {"id": 132920,
                     "note": "段江西1466/福建1469-70 在 132920(1421-1502) 窗内；479749 无年代疑重出"},
            "徐作": {"id": 204951,
                     "note": "雲南按使1577→廣東布政1578→…→山西1592 链条合 204951(1540-)；530915 无年代疑重出"},
            "劉璋": {"id": None,
                     "note": "同名两代未分代：山西1498=67890(1429-1511)；四川1534-36=嘉靖间另一刘璋（67892 idx1436 两不符）——宁空"},
            "戴書": {"id": 133411,
                     "note": "貴州按使1530-32 窗合(1465-1533)；巡抚表1534 段取 503215 无年代——或同名两代/卒年存疑，待考"},
        },
    },
    "njbuyuan": {
        "title": "部院大臣年表（南京）",
        "input": "official_njbuyuan.json",
        "out_map": "vol2_njbuyuan_person_cbdb_v1.json",
        "out_review": "vol2_njbuyuan_cbdb_unresolved.json",
        "old_maps": ["vol2_njbuyuan_person_cbdb_v1.json"],
        # CBDB 不设「南京X部尚書」官名——南京任职记在地址（addr=南京，
        # use_addr 并串「吏部尚書·南京」）；office_hint 只含官名本部，
        # 南京 vs 京师同衙的区分靠 career_hint=南京 的 s_career + 生卒窗。
        # 師逵66672/王恕62505/黃福30659 三锚实测全合（2026-11-22）。
        "office_hint": {
            "吏部": ["吏部尚書", "吏部尚书"],
            "戶部": ["戶部尚書", "户部尚书"],
            "禮部": ["禮部尚書", "礼部尚书"],
            "兵部": ["兵部尚書", "兵部尚书"],
            "刑部": ["刑部尚書", "刑部尚书"],
            "工部": ["工部尚書", "工部尚书"],
            "總督糧儲": ["總督南京糧儲", "總督糧儲", "總理糧儲"],
            "都察院": ["右都御史", "左都御史"],
        },
        "hint_fallback": ["尚書", "右都御史", "左都御史", "總督南京糧儲"],
        "career_hint": {
            o: ["南京"] for o in
            ("吏部", "戶部", "禮部", "兵部", "刑部", "工部", "總督糧儲", "都察院")
        },
        "use_addr": True,
        "keep_null": set(),
        "manual": {
            # 2026-11-22 triage（实录/CBDB 任职证据留痕）
            "周瑄": {"id": 66971,
                     "note": "CBDB 66971(1407-1484) 南京刑部尚書 1469-1477（明實錄憲宗"
                             "卷65）与我方刑部段全合；251106 疑重出条无日期让位；"
                             "1465-69 右都御史=總督糧儲段亦合"},
            "吳廷舉": {"id": 351654,
                       "note": "351654 有都御史/尚書任职；128179 吳廷擧 空任职疑重出条"
                               "（擧/舉异体）；明史卷201 南京右都御史"},
            "張慎言": {"id": 347158,
                       "note": "CBDB 347158/347159/347160 三重出条均无数据，取最小 id；"
                               "明史卷275 崇祯间南京吏部尚书段 1640-44 合"},
            "劉定國": {"id": 68437,
                       "note": "68437 劉定國(卒1634) 段 1633-35 窗合；370329 实名「劉是」"
                               "（altname 撞名）让位"},
        },
    },
    "njky": {
        "title": "京卿年表（南京）",
        "input": "official_njky.json",
        "out_map": "vol2_njky_person_cbdb_v1.json",
        "out_review": "vol2_njky_cbdb_unresolved.json",
        "old_maps": ["vol2_njky_person_cbdb_v1.json"],
        # CBDB 不设「南京X寺卿」官名——南京任职记在地址（addr=南京，use_addr
        # 并串「太常寺卿·南京」）；office_hint 只含官名本部，南京 vs 京师同衙
        # 靠 career_hint=南京 区分。CBDB 官名为繁体（太僕寺卿/光祿寺卿/尚寶司卿）。
        # 應天府尹记 office='府尹'+addr='應天府'（順天/奉天/開封同官名，
        # career_hint=應天 区分；顺天府尹同 hint，靠府尹任地链裁定）。
        "office_hint": {
            "通政使": ["通政使"],
            "大理卿": ["大理寺卿"],
            "太常卿": ["太常寺卿"],
            "光祿卿": ["光祿寺卿"],
            "太僕卿": ["太僕寺卿"],
            "鴻臚卿": ["鴻臚寺卿"],
            "尚寶卿": ["尚寶司卿"],
            "應天府府尹": ["府尹"],
        },
        "hint_fallback": ["寺卿", "通政使", "尚寶司卿", "府尹"],
        "career_hint": {
            **{o: ["南京"] for o in
               ("通政使", "大理卿", "太常卿", "光祿卿", "太僕卿", "鴻臚卿", "尚寶卿")},
            "應天府府尹": ["應天"],
        },
        "use_addr": True,
        "keep_null": set(),
        "manual": {
            # 2026-11-28 triage（10x 裁片 + 明实录 + 跨表同 id 三证留痕）
            "王之寀": {"id": 124992,
                       "note": "原书 p933 印寀、实录三链全合作采（陕西左布政→南京太常卿"
                               "1620→右副都抚宁夏1621.6丙戌→兵右侍回部）；CBDB 王之采 "
                               "124992/342552(idx1568窗不合)/467470 重出无任职取124992；"
                               "梃击案王之寀65713(刑右侍1624-25)非此人；巡抚表同段误挂"
                               "65713 待重裁"},
            "胡檟": {"id": 129084,
                     "note": "原书 p890-891 10x 印檟；实录「升南京光禄寺卿胡价为南京右"
                             "佥都御史提督操江」即此人（价=檟转录讹）；CBDB 胡价 129084"
                             "(idx1532窗合)/326131(idx1522窗不合)/44772(宋)重出取129084"},
            "張檟": {"id": 68851,
                     "note": "原书 10x 印檟；CBDB 68851 任职逐条合（尚宝卿1568→太仆少"
                             "卿1569-85→大理寺丞→应天府丞1586→大理左少卿→府尹·應天"
                             "1587-89 与本表段全合）"},
            "呂㦂": {"id": 128330,
                     "note": "孝宗实录以＜常心＞占位（南京太常寺卿，丁忧服阕复除原职与本表"
                             "1501丁憂→1503復任合）；CBDB 128330(呂㦂)=67603(呂常心)同人"
                             "重出(1449-1511)取128330；本表六种 OCR 变体已归一"},
            "任漢": {"id": 278176,
                     "note": "段1516-22（巡抚郧阳右副都遷→侍養歸）；CBDB 任漢三条："
                             "200498(生1462)窗不合，278176/297647 双条窗合无据细分取278176；"
                             "世宗实录被劾名单大理寺卿任汉链合"},
            "陳於陛": {"id": None,
                       "note": "南京历官链全实（通政署1574-75→南太僕→府尹1578.3-.8→"
                               "太常卿1578.8，实录「改应天府尹陈于陛为太常寺卿」合）；"
                               "CBDB 陳于陛 5 条：123939(1545-1596 大学士型翰林链不合)、"
                               "123940/214991/228589 无卒年难分——宁空"},
            "方孔昭": {"id": 54991,
                       "note": "明史方孔炤(方以智父)湖广巡抚崇祯十二与本表1638「遷右都"
                               "撫湖廣」合，炤/昭异体；CBDB 方孔炤 54991/126380 重出无"
                               "任职取小 id"},
            "蔡子舉": {"id": 363255,
                       "note": "原书 p857 10x 印舉形（OCR 皋为形讹）；CBDB 唯一蔡子舉 "
                               "idx1496 窗合段1544"},
            "余瑊": {"id": None,
                     "note": "原书 p950/951 10x 印瑊（王+咸）；CBDB 余瑊 277824(idx1474) "
                             "年代不合让位；崇祯实录 corpus 无其条"},
            "李德": {"id": None,
                     "note": "洪武二十年孝廉授应天府尹（太祖实录己丑日条与本表1387.2乙丑八"
                             "合）；CBDB 唯一李德条 77188 为清人(卒1763)让位；本表 1386 "
                             "李拳原书另形存疑不并"},
            "李镕": {"id": 103073,
                     "note": "宪宗实录「擢鸿胪寺鸣赞李镕为左寺丞」链合；CBDB 李鎔三条"
                             "（103073/454518/455798）均无数据取小 id"},
            "盧勲": {"id": 133063,
                     "note": "与京卿(北京)/六科给事中表同 id 跨表一致；实录隆庆间南京刑部"
                             "尚书卢勋链合；CBDB 盧奇(idx1550)同窗竞争故手动钉死"},
            "劉自强": {"id": 132719,
                       "note": "世宗实录「升湖广左布政使刘自强为应天府府尹」逐字合段1564；"
                               "CBDB 劉自強 132719(1508-1582 明史刑部尚书)；333412/588646 "
                               "让位"},
            "曾於拱": {"id": 131229,
                       "note": "世宗实录「升山东右布政使曾于拱」；於/于变体（同侯於趙/"
                               "周於德先例）；CBDB 131229 曾于拱(1521-1588)"},
            "閔廷甲": {"id": 373668,
                       "note": "原书 p923 10x 第三字近甲（OCR 申为形讹）；CBDB 唯一閔廷甲 "
                               "idx1559；段1610-11 窗边界合"},
            "李佺台": {"id": 358074,
                       "note": "CBDB 唯一李佺臺 idx1577；段1642-43 窗稍溢但同名唯一"},
            "李敏#2": {"id": 67848,
                       "note": "布政使表 manual 同判：67848(卒1585,idx1522)=萬曆间京卿李敏"
                               "（京卿北京 1565-67/六科 1553-56）；67849(卒1463) 为正统代"
                               "李敏#1（府尹 1440-51）"},
            "伍符": {"id": 127462,
                     "note": "布政使表同 id"},
            "劉望之": {"id": 335690,
                     "note": "京卿(北京)表同 id"},
            "吳國仕": {"id": 352210,
                     "note": "按察使/布政使表同 id"},
            "孟春": {"id": 301114,
                     "note": "侍郎表同 id"},
            "屠楷": {"id": 131298,
                     "note": "侍郎表/部院(南京)表同 id；c0.5 南京仕历证"},
            "常自裕": {"id": 62608,
                     "note": "六科给事中表同 id"},
            "張惠": {"id": 130529,
                     "note": "部院(南京)表同 id；c0.5"},
            "張鏡心": {"id": 60027,
                     "note": "侍郎表同 id；CBDB 1590-1656 窗合段 1635-37"},
            "徐鐸": {"id": 513107,
                     "note": "布政使表同 id；太祖实录平阳知府徐铎→应天府尹→户部尚书链"},
            "徐養正": {"id": 335498,
                     "note": "部院(南京)表同 id"},
            "文明": {"id": 126424,
                     "note": "布政使表 manual 同 id"},
            "李暹": {"id": 262358,
                     "note": "侍郎表同 id"},
            "李木": {"id": 127747,
                     "note": "京卿(北京)表同 id"},
            "王元敬": {"id": 126472,
                     "note": "按察使/布政使表同 id；c0.5"},
            "萬翼": {"id": 257816,
                     "note": "侍郎表同 id；段 1475-82 跨原书跳印年"},
            "袁愷": {"id": 262366,
                     "note": "布政使表同 id；三条 idx 窗合让位于跨表一致"},
            "陳瓚": {"id": 371196,
                     "note": "侍郎表同 id"},
            "陳絳": {"id": 203551,
                     "note": "京卿(北京)/布政使表同 id；o1.0 c0.5；438813 重出条让位"},
            "陸光祖": {"id": 319123,
                     "note": "侍郎表同 id；c0.5"},
            "黃鉞": {"id": 199686,
                     "note": "总兵表同 id；1436- 窗合"},
            "錢鉞": {"id": 133131,
                     "note": "按察使表同 id；孝宗实录贵州按察使钱钺→右佥都抚山东→太仆寺卿→南京光禄寺卿链"},
            "葉紹颙": {"id": 73156,
                     "note": "73156(1594-1670) 窗合；363510 idx1595 让位；颙/顒异体"},
            "王之垣": {"id": 126464,
                     "note": "126464(1527-1604) 窗合 tight；京卿(北京) auto 217737 空条存异待考"},
            "李汶": {"id": 127793,
                     "note": "127793(1536-1609) 窗合 tight；布政使表 auto 503133 空条存异"},
            "朱綱": {"id": 439524,
                     "note": "439524(1527-1590) 窗合；按察使表 67016 清初人(idx1665) 与段 1572 不合让位"},
            "周詩": {"id": 128891,
                     "note": "六科表同 id；idx1526 窗合；206238 生1544 至段1571 仅27岁不取"},
            "孫植": {"id": 129768,
                     "note": "o1.0 任职直证；京卿(北京)表同 id；侍郎表 215728 存异"},
            "宋懷": {"id": 226261,
                     "note": "CBDB 有大理寺卿任职直证覆盖 1457；idx1402 偏早存疑"},
            "王弼": {"id": 126706,
                     "note": "c0.5 南京仕历证"},
            "陸淞": {"id": 302475,
                     "note": "o1.0 c0.5；idx1481 窗合；311515/322989 重出条让位"},
            "錢邦彥": {"id": 133102,
                     "note": "133102(1501-) 窗合 c0.5"},
            "衛道": {"id": 313297,
                     "note": "idx1490 窗合 c0.5；50826 宋人让位"},
            "陳儒": {"id": 131016,
                     "note": "131016(1488-1561) 卒年合段终 1551；buzhengshi auto 371320 空窗存异"},
            "項錫": {"id": 131286,
                     "note": "131286(1490-1553) 窗合 o1.0 c0.5"},
            "舒應龍": {"id": 230828,
                     "note": "idx1539 窗合段 1586-87"},
            "蔣應奎": {"id": 361259,
                     "note": "idx1496 窗边界合段 1546-48"},
            "路王道": {"id": 132028,
                     "note": "idx1523 窗边界合段 1573"},
            "邢簡": {"id": 217448,
                     "note": "idx1432 窗合段 1477；侍郎表 auto 211468 空条存异"},
            "王鹤": {"id": 126882,
                     "note": "实录「升大理寺左少卿王鹤为南京太仆寺卿」；idx1514 窗恰含 1564"},
            "王榮": {"id": 67455,
                     "note": "67455(1416-1475) 明人窗合；69409 清人(卒1842) 伞形让位"},
            "李炳": {"id": 206964,
                     "note": "206964(1558-) 明人窗合；102852 元人伞形让位"},
            "吳華": {"id": 206807,
                     "note": "206807(1550-) 窗合；201533 生1468 至段 1618 已 150 岁不可能让位"},
            "毛渠": {"id": 126971,
                     "note": "126971(1497-1547) 卒年合段终 1545"},
            "王大用": {"id": 126454,
                     "note": "126454(1479-1553) 窗合 tight"},
            "王湘": {"id": 126704,
                     "note": "126704(1528-1593) 窗合 tight；205964 伞形让位"},
            "王道": {"id": 126743,
                     "note": "126743(1487-1547) 卒年合段终 1546"},
            "王激": {"id": 126820,
                     "note": "126820(1476-1537) 卒年合段终 1534"},
            "周希旦": {"id": 128818,
                     "note": "128818(1528-1597) 窗合"},
            "楊所修": {"id": 131795,
                     "note": "idx1580 窗合段 1627"},
            "王爚": {"id": 212079,
                     "note": "idx1535 窗合段 1557-66"},
            "盧亨": {"id": 133034,
                     "note": "idx1457 窗边界合段 1507-09"},
            "羅良": {"id": 133522,
                     "note": "idx1523 窗合段 1572"},
            "林衡": {"id": 363956,
                     "note": "idx1381 窗合段 1390-92"},
            "龔永吉": {"id": 683018,
                     "note": "唯一 dated 未相斥候选"},
            "邊憲": {"id": 502886,
                     "note": "唯一 dated 未相斥候选"},
            "凌義渠": {"id": 34757,
                       "note": "CBDB 34757(淩義渠)/438334(凌義渠) 同人重出；跨表部院/京卿"
                               "(北京)一致取 34757；438334 有生卒(1593-1644) 供并档"},
            "胡概": {"id": 66897,
                     "note": "胡概=熊概同人（宣德实录两种写法并见）；跨表与部院(南京)表(熊概)一致"},
            "吳炯": {"id": 352403,
                     "note": "熹宗实录南太仆寺卿吴炯闲住链合段 1625-29；idx1559 偏早但无更合条"},
            "董天錫": {"id": None,
                     "note": "131987(idx1466) 与段 1540 相距七十余年矛盾；503459 空条；布政使表同挂 131987 存疑待考；实录嘉靖间大理卿董天锡链在"},
            "張鉞": {"id": 106714,
                     "note": "宋/清条(1047/1038/59844 生 1686) 年代相斥让位；106714 唯一"
                             "未相斥空条；本表 1539 同带全名自证"},
        },
    },
    "njshilang": {
        "title": "部院侍郎年表（南京）",
        "input": "official_njshilang.json",
        "out_map": "vol2_njshilang_person_cbdb_v1.json",
        "out_review": "vol2_njshilang_cbdb_unresolved.json",
        "old_maps": ["vol2_njshilang_person_cbdb_v1.json"],
        # CBDB 无「南京X部侍郎」官名——南京任职记在地址（addr=南京）；office_hint
        # 用 CBDB 繁体左右侍全名（「吏部侍郎」不是「吏部左侍郎」的子串）；
        # 都察院带=右副都/右僉都副职混列；南京 vs 京师靠 career_hint=南京 区分。
        "office_hint": {
            "吏部侍郎": ["吏部左侍郎", "吏部右侍郎"],
            "戶部侍郎": ["戶部左侍郎", "戶部右侍郎"],
            "禮部侍郎": ["禮部左侍郎", "禮部右侍郎"],
            "兵部侍郎": ["兵部左侍郎", "兵部右侍郎"],
            "刑部侍郎": ["刑部左侍郎", "刑部右侍郎"],
            "工部侍郎": ["工部左侍郎", "工部右侍郎"],
            "提督操江": ["提督操江"],
            "都察院": ["右副都御史", "右僉都御史", "僉都御史"],
        },
        "hint_fallback": ["侍郎", "右副都御史", "僉都御史", "提督操江"],
        "career_hint": {
            o: ["南京"] for o in
            ("吏部侍郎", "戶部侍郎", "禮部侍郎", "兵部侍郎", "刑部侍郎",
             "工部侍郎", "提督操江", "都察院")
        },
        "use_addr": True,
        "keep_null": set(),
        "manual": {
            # 2026-11-29 残案裁决（三方证留痕）
            "張": {"id": None,
                   "note": "戶部侍郎 1544「撫延绥兵右侍兼右僉都遷」——世宗实录「改巡抚"
                           "延绥兵部右侍郎兼右佥都御史張＜羽惠＞为南京户部右侍郎」，"
                           "字形不可编码宁空"},
            "沈": {"id": None,
                   "note": "禮部侍郎 1618-20——熹宗实录「原任南京礼部右侍郎今起召入阁"
                           "沈＜氵隺＞」占位字形不可编码宁空"},
        },
    },
}


def t2s_norm(name: str) -> str:
    return "".join(S2T.get(ch, ch) for ch in name)


def span_compat(birth, death, iy, lo, hi) -> float:
    """生卒与段 span 的相容分：重叠年数/段长，无生卒给中性分 0.5。

    生卒窗 = birth+15 .. death（含端点，重叠按闭区间年数 +1 计——单年段与窗恰交
    是真重叠，不是 0）。
    无生卒但有 index_year（中举/入仕年代锚，软证据）：窗 iy−30..iy+50 命中给 0.7、
    未命中给 0.0——可拉开并列但不触发硬拒（宁空勿误挂仍由 ambiguous 兜底）。
    """
    if birth is None and death is None:
        if iy:
            wb, we = iy - 30, iy + 50
            return 0.7 if (min(hi, we) - max(lo, wb) + 1) > 0 else 0.0
        return 0.5
    b = birth if birth is not None else -9999
    d = death if death is not None else 9999
    wb, we = b + 15, d
    ov = max(0, min(hi, we) - max(lo, wb) + 1)
    if ov > 0:
        return min(1.0, ov / max(1, hi - lo + 1))
    if we < lo - 40:
        return -1.0
    return 0.0


def match_table(key: str, cfg: dict, con: sqlite3.Connection,
                postings: dict[int, list[tuple[str, int, int]]],
                altnames: dict[str, set[int]],
                biog_by_name: dict[str, list[tuple]],
                biog_by_id: dict[int, tuple],
                biog_by_name_simp: dict[str, list[tuple]] | None = None
                ) -> tuple[dict, list[dict]]:
    doc = json.loads((DATA / cfg["input"]).read_text(encoding="utf-8"))
    by_pid: dict[str, dict] = {}
    for t in doc["tenures"]:
        pid = t["person_id"]
        e = by_pid.setdefault(pid, {"person": t["person"],
                                    "span": [t["start_year"], t["end_year"]],
                                    "offices": set(), "aligned": bool(t.get("cbdb_id"))})
        e["span"][0] = min(e["span"][0], t["start_year"])
        e["span"][1] = max(e["span"][1], t["end_year"])
        e["offices"].add(t["office"])

    old_map: dict[str, dict] = {}
    for v in cfg["old_maps"]:
        p = DATA / v
        if p.is_file():
            old_map.update(json.loads(p.read_text(encoding="utf-8")))
            break

    keep_null = cfg["keep_null"]
    manual: dict[str, dict] = dict(cfg["manual"])
    # 辖区+年代任职反查的可决集（classify_unresolved.py 生成，region-unique 证据）
    gen = DATA / "vol3_cbdb_region_unique.json"
    if gen.is_file():
        for k, v in json.loads(gen.read_text(encoding="utf-8")).get(key, {}).items():
            manual.setdefault(k, v)
    todo = [p for p, e in by_pid.items()
            if not e["aligned"] and p not in keep_null and p not in manual]
    print(f"[{key}] {cfg['title']}：未对齐实体 {len(todo)} 个"
          f"（keep_null {len(keep_null)} / manual {len(manual)}），开始对齐")

    new_map: dict[str, dict] = {}
    unresolved: list[dict] = []

    # 人工裁决优先
    for pid, spec in manual.items():
        e = by_pid.get(pid)
        if e is None:
            continue
        lo, hi = e["span"]
        if spec["id"] is None:
            new_map[pid] = {"cbdb_id": None, "cbdb_name": e["person"],
                            "method": "manual-null", "score": None,
                            "birth": None, "death": None, "span": [lo, hi],
                            "note": spec.get("note", "")}
            continue
        r = biog_by_id.get(spec["id"])
        if not r:
            unresolved.append({"person_id": pid, "name": e["person"],
                               "reason": "manual-id-not-found", "manual_id": spec["id"]})
            continue
        new_map[pid] = {"cbdb_id": spec["id"], "cbdb_name": r[0],
                        "method": "manual", "score": None,
                        "birth": r[1], "death": r[2], "span": [lo, hi],
                        "note": spec.get("note", "")}

    for pid in todo:
        e = by_pid[pid]
        name, (lo, hi), offices = e["person"], e["span"], e["offices"]
        qname = t2s_norm(name)
        cand_rows = (biog_by_name.get(name, []) + biog_by_name.get(qname, [])
                     + (biog_by_name_simp.get(qname, []) if biog_by_name_simp else []))
        cands = {r[0]: r[1:] for r in cand_rows}
        for cpid in (altnames.get(name, set()) | altnames.get(qname, set())):
            if cpid in cands:
                continue
            r = biog_by_id.get(cpid)
            if r:
                cands[cpid] = r
        if not cands:
            unresolved.append({"person_id": pid, "name": name, "reason": "no-candidate"})
            continue

        hints = sorted({h for o in offices for h in
                        cfg["office_hint"].get(o, cfg["hint_fallback"])})
        career_stems = sorted({s for o in offices
                               for s in cfg["career_hint"].get(o, [])})
        sur = t2s_norm(name)[0]  # 本实体姓氏（S2T 归一）——任职证据的同姓守卫
        scored = []
        for cpid, (cn, birth, death, iy) in cands.items():
            s_time = span_compat(birth, death, iy, lo, hi)
            if s_time <= 0 and (birth is not None or death is not None):
                continue
            if s_time < 0:
                continue
            # 任职/仕历证据要求同姓：前任/继任同名不同姓是高发混淆
            # （如 趙榮 大理寺卿 1461–63 与 王榮 大理卿 1465），异姓不给任职分
            sur_ok = bool(cn) and t2s_norm(cn)[0] == sur
            s_office = 0.0
            if sur_ok:
                for chn, fy, ly in postings.get(cpid, ()):
                    if fy <= hi and ly >= lo and any(h in chn for h in hints):
                        s_office = 1.0
                        break
            # 仕历链分：本衙系统内任意职、窗 ±6 年（座主官前任通常为左/右/少卿等，
            # 迁转链相邻）——CBDB 座主官 recording 稀薄时的次强证据
            s_career = 0.0
            if sur_ok and career_stems:
                for chn, fy, ly in postings.get(cpid, ()):
                    if fy <= hi + 6 and ly >= lo - 6 and any(s in chn for s in career_stems):
                        s_career = 0.5
                        break
            score = s_time + s_office + s_career
            scored.append({"id": cpid, "name": cn, "birth": birth, "death": death,
                           "iy": iy, "s_time": round(s_time, 2), "s_office": s_office,
                           "s_career": s_career, "score": round(score, 2)})
        if not scored:
            unresolved.append({"person_id": pid, "name": name, "reason": "time-conflict"})
            continue
        scored.sort(key=lambda s: -s["score"])
        top, second = scored[0], (scored[1] if len(scored) > 1 else None)
        if len(scored) == 1 and top["score"] >= 0.5:
            m = "exact-unique"
        elif second is None or (top["score"] - second["score"] > 0.4
                                and top["score"] >= 1.0):
            m = "scored-unique"
        elif (top["score"] == 0.7 and second["score"] == 0.0
              and all(s["score"] == 0.0 for s in scored[1:])):
            # era-unique：无生卒，唯一年代锚合窗，其余候选全部年代相斥——
            # 1.0 门槛是为有生卒/任职分的候选定的；纯 index_year 案例里
            # 「合窗 vs 相斥」对比即强证据。任一候选未相斥（≥0.5）则仍拒绝。
            m = "era-unique"
        else:
            unresolved.append({"person_id": pid, "name": name, "reason": "ambiguous",
                               "cands": scored[:4]})
            continue
        new_map[pid] = {"cbdb_id": top["id"], "cbdb_name": top["name"], "method": m,
                        "score": top["score"], "birth": top["birth"], "death": top["death"],
                        "span": [lo, hi]}

    merged = dict(old_map)
    merged.update(new_map)
    (DATA / cfg["out_map"]).write_text(
        json.dumps(merged, ensure_ascii=False, indent=1), encoding="utf-8")
    (DATA / cfg["out_review"]).write_text(
        json.dumps({"unresolved": unresolved}, ensure_ascii=False, indent=1),
        encoding="utf-8")
    dist = Counter(v["method"] for v in new_map.values())
    print(f"[{key}] 新增对齐 {len(new_map)}；仍未决 {len(unresolved)}"
          f"（→ {cfg['out_review']}）；总映射 {len(merged)} → {cfg['out_map']}")
    print(f"[{key}] 方法分布: {dict(dist)}")
    return merged, unresolved


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--table", choices=sorted(TABLES), default=None,
                    help="只跑指定表；缺省两表都跑")
    args = ap.parse_args()
    if not CBDB.is_file():
        print(f"CBDB 库缺失: {CBDB}", file=sys.stderr)
        return 1
    con = sqlite3.connect(str(CBDB))

    print("预载 CBDB 索引…", flush=True)
    postings: dict[int, list[tuple[str, int, int]]] = defaultdict(list)
    for cpid, chn, fy, ly in con.execute(
            "select p.c_personid, o.c_office_chn, p.c_firstyear, p.c_lastyear "
            "from POSTED_TO_OFFICE_DATA p join OFFICE_CODES o on o.c_office_id=p.c_office_id"):
        fy2 = fy or 0
        ly2 = ly if ly else (fy2 + 30 if fy2 else 9999)
        postings[cpid].append((chn, fy2, min(ly2, 9999)))
    altnames: dict[str, set[int]] = defaultdict(set)
    for cpid, alt in con.execute("select c_personid, c_alt_name_chn from ALTNAME_DATA"):
        if alt:
            altnames[alt].add(cpid)
    # BIOG_MAIN 也一次全扫进内存（c_name_chn 无索引，逐候选查询 = 每次全表扫 66 万行）
    biog_by_name: dict[str, list[tuple]] = defaultdict(list)
    biog_by_name_simp: dict[str, list[tuple]] = defaultdict(list)
    biog_by_id: dict[int, tuple] = {}
    for cpid, cn, b, d, iy in con.execute(
            "select c_personid, c_name_chn, c_birthyear, c_deathyear, c_index_year "
            "from BIOG_MAIN"):
        row = (cn, b, d, iy)
        biog_by_name[cn].append((cpid,) + row)
        # 简体键副索引：查侧繁简同形字（台/臺、于/於、岳/嶽 等）只在本方
        # 归一，CBDB 侧原字形不落 t2s——尹台 查 尹臺 型失败由此修复
        simp = t2s_norm(cn)
        if simp != cn:
            biog_by_name_simp[simp].append((cpid,) + row)
        biog_by_id[cpid] = row
    print(f"  任职记录 {sum(len(v) for v in postings.values())} 条 / 别名 {len(altnames)} 项 / "
          f"人名 {len(biog_by_name)} 项 / 简体键 {len(biog_by_name_simp)} 项", flush=True)

    # use_addr 表需要地址增强 postings（官名·地址并串，辖区 career 证据生效）；
    # 未开启的表沿用原 postings（保证既有七表结果字节级不变）
    need_addr = any(cfg.get("use_addr") for cfg in TABLES.values())
    postings_addr = postings
    if need_addr:
        postings_addr = defaultdict(list)
        for cpid, chn, fy, ly, ad in con.execute(
                "select p.c_personid, o.c_office_chn, p.c_firstyear, p.c_lastyear, "
                "a.c_name_chn from POSTED_TO_OFFICE_DATA p "
                "join OFFICE_CODES o on o.c_office_id=p.c_office_id "
                "left join POSTED_TO_ADDR_DATA pa on pa.c_personid=p.c_personid "
                "  and pa.c_posting_id=p.c_posting_id "
                "left join ADDR_CODES a on a.c_addr_id=pa.c_addr_id"):
            fy2 = fy or 0
            ly2 = ly if ly else (fy2 + 30 if fy2 else 9999)
            postings_addr[cpid].append(
                (chn + ("·" + ad if ad else ""), fy2, min(ly2, 9999)))
        print(f"  地址增强任职 {sum(len(v) for v in postings_addr.values())} 条", flush=True)

    for key, cfg in TABLES.items():
        if args.table and key != args.table:
            continue
        posts = postings_addr if cfg.get("use_addr") else postings
        match_table(key, cfg, con, posts, altnames, biog_by_name,
                    biog_by_id, biog_by_name_simp)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())