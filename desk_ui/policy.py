"""R10：觀察清單與標的規則的唯一來源（Muse 規格 v2.0 第 2.2、7 章）。

- 78 檔預設清單：(代號, yfinance 代號, 名稱, 分組, 類型)，順序即呈現順序。
- 解禁：3443、3037、3374、5274、76101、00631L 不再攔截，統一輸出檢核與買賣點。
- 已下市：2314 台揚因淨值轉負，證交所公告 2026-12-21 終止上市（最後交易日 2026-12-18），
  保留歷史紀錄、不給買賣點。
- 可轉債：76101 聯友金屬一創無日 K 來源，標 ★待核對並連動母股 7610。
"""
from __future__ import annotations

REFRESH_REVISION = "11120-r111"

G_SPECIAL = "⭐特殊星號觀察"
G_STAR = "⭐重點星號"
G_FIVE = "💎五大重點"
G_TSMC = "🏭台積電擴廠"
G_CORE = "🏛️核心權值"
G_UNBAN = "🔥解禁高波動焦點"
G_AI = "⚡AI科技供應鏈"
G_TRAD = "🚢傳產記憶體ETF"
G_VOL = "⚠️高波動與可轉債"


def _s(code, name, group, otc=False, kind="個股"):
    return (code, f"{code}.TWO" if otc else f"{code}.TW", name, group, kind)


WATCHLIST_78: list[tuple[str, str, str, str, str]] = [
    _s("2313", "★華通", G_SPECIAL), _s("3189", "★景碩", G_SPECIAL), _s("4971", "★IET-KY", G_SPECIAL, True),
    _s("4991", "★環宇-KY", G_SPECIAL, True), _s("6223", "★旺矽", G_SPECIAL, True), _s("6274", "★台燿", G_SPECIAL, True),
    _s("6515", "★穎崴", G_SPECIAL),
    _s("8039", "★台虹", G_STAR),
    _s("00631L", "元大台灣50正2", G_FIVE, kind="ETF"), _s("2466", "冠西電", G_FIVE), _s("3163", "波若威", G_FIVE, True),
    _s("7765", "中華資安", G_FIVE), _s("6690", "安碁資訊", G_FIVE, True),
    _s("2404", "漢唐", G_TSMC), _s("6196", "帆宣", G_TSMC), _s("6488", "環球晶", G_TSMC, True), _s("5434", "崇越", G_TSMC),
    _s("3680", "家登", G_TSMC, True), _s("1560", "中砂", G_TSMC),
    _s("2330", "台積電", G_CORE), _s("0050", "元大台灣50", G_CORE, kind="ETF"), _s("2317", "鴻海", G_CORE),
    _s("2454", "聯發科", G_CORE), _s("3711", "日月光投控", G_CORE), _s("2382", "廣達", G_CORE), _s("2308", "台達電", G_CORE),
    _s("3008", "大立光", G_CORE),
    _s("3443", "創意", G_UNBAN), _s("3037", "欣興", G_UNBAN), _s("3374", "精材", G_UNBAN, True),
    _s("5274", "信驊", G_UNBAN, True),
    _s("2379", "瑞昱", G_AI), _s("2345", "智邦", G_AI), _s("2301", "光寶科", G_AI), _s("1815", "富喬", G_AI, True),
    _s("6213", "聯茂", G_AI), _s("3105", "穩懋", G_AI, True), _s("2368", "金像電", G_AI), _s("2449", "京元電子", G_AI),
    _s("6257", "矽格", G_AI), _s("3653", "健策", G_AI), _s("3017", "奇鋐", G_AI), _s("2455", "全新", G_AI),
    _s("2327", "國巨*", G_AI), _s("3034", "聯詠", G_AI), _s("8358", "金居", G_AI, True), _s("6672", "騰輝電子-KY", G_AI),
    _s("2357", "華碩", G_AI), _s("2377", "微星", G_AI), _s("2376", "技嘉", G_AI), _s("3231", "緯創", G_AI),
    _s("6669", "緯穎", G_AI), _s("3706", "神達", G_AI), _s("2353", "宏碁", G_AI), _s("3532", "台勝科", G_AI),
    _s("2603", "長榮", G_TRAD), _s("2609", "陽明", G_TRAD), _s("2211", "長榮鋼", G_TRAD), _s("1101", "台泥", G_TRAD),
    _s("2002", "中鋼", G_TRAD), _s("2027", "大成鋼", G_TRAD), _s("2634", "漢翔", G_TRAD), _s("8033", "雷虎", G_TRAD),
    _s("2645", "長榮航太", G_TRAD), _s("2618", "長榮航", G_TRAD), _s("2646", "星宇航空", G_TRAD), _s("1303", "南亞", G_TRAD),
    _s("1802", "台玻", G_TRAD), _s("2409", "友達", G_TRAD), _s("1506", "正道", G_TRAD), _s("2408", "南亞科", G_TRAD),
    _s("3260", "威剛", G_TRAD, True), _s("2344", "華邦電", G_TRAD), _s("00981A", "主動統一台股增長", G_TRAD, kind="ETF"),
    _s("2305", "全友", G_VOL), _s("7610", "聯友金屬-創", G_VOL), _s("8042", "金山電", G_VOL, True),
    _s("76101", "聯友金屬一創", G_VOL, True, kind="可轉債"),
]

GROUP_TITLES: list[tuple[str, str]] = [
    (G_SPECIAL, "⭐ 特殊星號觀察（7 檔）"),
    (G_STAR, "⭐ 重點星號（1 檔）"),
    (G_FIVE, "💎 五大重點（5 檔）"),
    (G_TSMC, "🏭 台積電擴廠供應鏈（6 檔）"),
    (G_CORE, "🏛️ 核心權值與 ETF（8 檔）"),
    (G_UNBAN, "🔥 解禁高波動焦點（4 檔）"),
    (G_AI, "⚡ AI 科技供應鏈（24 檔）"),
    (G_TRAD, "🚢 傳產／航運／軍工／記憶體／主動 ETF（19 檔）"),
    (G_VOL, "⚠️ 高波動與可轉債（4 檔）"),
]

# 已下市：保留歷史、不給買賣點
DELISTED: dict[str, dict[str, str]] = {
    "2314": {"name": "台揚", "delisted": "2026-12-21", "last_trade": "2026-12-18",
             "reason": "淨值轉負，證交所公告終止上市"},
}
# 可轉債：無日 K 來源，連動母股
CONVERTIBLE: dict[str, str] = {"76101": "7610"}
# 解禁後不再有永久禁區
PERMANENT_BAN: frozenset[str] = frozenset()
# 不給買賣點的代號（目前只有已下市）
BLOCKED_CODES: frozenset[str] = frozenset(DELISTED)

DISCLAIMER = "僅供量化研究參考，非投資建議。"
PROB_NOTE = "規則式情境估算，未經回測校準"


def blocked_text(code: str) -> str:
    """不給買賣點的原因（給畫面與戰報使用）。"""
    d = DELISTED.get(str(code).strip().upper())
    if not d:
        return ""
    return (f"{code} {d['name']} 已於 {d['delisted']} 終止上市（{d['reason']}，最後交易日 {d['last_trade']}），"
            "無法於集中市場交易，僅保留歷史紀錄，不給買賣點。")


def convertible_text(code: str) -> str:
    parent = CONVERTIBLE.get(str(code).strip().upper())
    if not parent:
        return ""
    return f"{code} 為可轉債，無日 K 來源：K 線與檢核標 ★待核對，價格連動母股 {parent} 計算折溢價。"


def codes() -> list[str]:
    return [c for c, *_ in WATCHLIST_78]


assert len(WATCHLIST_78) == 78 and len(set(codes())) == 78
