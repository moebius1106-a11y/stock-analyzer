"""R12.6：28 種選股法（台股收盤後全市場掃描）。唯讀資料，不下單、不改變主結論與主防守價。

資料與篩選條件來自開源專案 xang1234/stock-screener（Apache License 2.0，Copyright 2026 xang1234）
每個交易日收盤後公開的靜態檔。這裡自行實作條件判斷，並修正兩處對台股不適用的地方：
- 「距 52 週高點」在資料裡以正數表示低於高點的幅度，原條件寫成「≥ −5」等於不篩選；本站改為 5%／15% 以內。
- 「近期新上市」用資料起始日當上市日，會把老公司當成新股；本站不採用這一項。
"""
from __future__ import annotations

import math
import re
import threading
import time
from datetime import date, datetime
from html import escape

import requests
import streamlit as st

from desk_ui import policy

REFRESH_REVISION = "11120-r139"
BASE = "https://xang1234.github.io/stock-screener/static-data/"
SOURCE = "https://github.com/xang1234/stock-screener"
MAX_BYTES = 30_000_000
_ROOT = re.compile(r"g/[A-Za-z0-9_\-]+/")
_PATH = re.compile(r"markets/tw/[A-Za-z0-9_\-/]+\.json")
_SYMBOL = re.compile(r"\d{4}[0-9A-Z]{0,2}\.TWO?")
FIELDS = ("symbol", "company_name", "current_price", "price", "price_change_1d", "perf_week", "perf_month", "perf_3m", "perf_6m",
          "pct_day", "pct_week", "pct_month", "volume", "volume_surge", "gap_percent", "adr_percent",
          "rs_rating", "rs_rating_1m", "rs_rating_3m", "rs_rating_12m", "rs_line_blue_dot_recent", "stage",
          "ma_alignment", "minervini_score", "canslim_score", "composite_score", "ipo_score", "vcp_score", "vcp_detected",
          "volume_breakthrough_score", "correction_survivor", "resilience_score", "action_state", "pocket_pivot",
          "power_trend", "eps_growth_qq", "sales_growth_qq", "week_52_high_distance", "ibd_industry_group", "ibd_group_rank",
          "se_pattern_primary", "se_setup_score", "se_up_down_volume_ratio_10d", "data_status")

# 代號：(中文名, 類型, 白話條件)。條件文字與資料檔的實際門檻一致；資料檔若改門檻，畫面另列實際條件。
INFO = {
    "minervini": ("趨勢樣板", "趨勢", "均線多頭排列、處於上升階段、相對強度 70 以上"),
    "canslim": ("CANSLIM 成長", "成長", "成長評分 70、相對強度 80、每股盈餘季增 25% 以上"),
    "vcp": ("波動收縮 VCP", "型態", "震盪幅度逐次收斂，且趨勢評分 50 以上"),
    "blue_dot_leaders": ("強度先創高", "強度", "相對強度線比股價先創新高，處於上升階段"),
    "correction_survivors": ("修正抗跌股", "強度", "大盤修正時仍守住趨勢與相對強度"),
    "vol_break": ("爆量突破", "量能", "成交量創一年或五年新高"),
    "episodic_pivot": ("跳空爆量", "量能", "跳空 10% 以上、量增 2 倍以上"),
    "momentum": ("動能領先", "強度", "三個月漲 30%、六個月漲 80% 以上，處於上升階段"),
    "kell_growth": ("成長近高點", "成長", "營收與盈餘成長，且距 52 週高點 15% 以內"),
    "rs_power": ("極強相對強度", "強度", "相對強度 90 以上，處於上升階段"),
    "leaders_in_leading_groups": ("強勢族群領先股", "強度", "相對強度 80 以上、族群排名前 40、成交值 3,000 萬以上"),
    "new_highs": ("帶量近新高", "量能", "距 52 週高點 5% 以內、量增 1.3 倍、相對強度 70 以上"),
    "growth": ("高成長", "成長", "盈餘季增 40%、營收季增 30% 以上"),
    "tight": ("低波動整理", "型態", "日均振幅 4% 以下，收縮評分 30 以上，處於上升階段"),
    "ipo": ("近期新上市", "其他", "資料起始日被當成上市日，本站不採用"),
    "pocket_pivot": ("口袋支點", "量能", "上漲日的量大於前 10 日所有下跌日"),
    "power_trend": ("強勢趨勢", "趨勢", "股價沿 21 日線、站在上升的 50 日線之上"),
    "accumulation": ("量能偏買", "量能", "10 日上漲量是下跌量的 1.5 倍以上，處於上升階段"),
    "se_cup_handle": ("杯柄型", "型態", "偵測到最接近杯柄的型態（門檻寬鬆，命中多）"),
    "se_double_bottom": ("雙重底", "型態", "偵測到最接近雙重底的型態"),
    "se_high_tight_flag": ("高檔旗形", "型態", "急漲後高檔窄幅整理"),
    "se_first_pullback": ("首次拉回", "型態", "突破後第一次拉回"),
    "se_three_weeks_tight": ("三週窄幅", "型態", "連續三週收盤接近"),
    "se_nr7_inside_day": ("窄幅內縮日", "型態", "近七日最小振幅或內包日"),
    "gainers_4pct": ("單日漲 4%", "短線", "當日上漲 4% 以上"),
    "movers_9m": ("大量成交股", "量能", "量增 1.25 倍、成交值 1 億以上"),
    "movers_20_weekly": ("一週漲 20%", "短線", "五個交易日上漲 20% 以上"),
    "club_97": ("三週期前 3%", "短線", "日、週、月漲幅都在全市場前 3%"),
}
FIXED_HIGH = {"new_highs": 5.0, "kell_growth": 15.0}
SKIP = {"ipo": "資料起始日被當成上市日，結果不可信，本站不採用"}
STAGE = {1: "打底", 2: "上升", 3: "作頭", 4: "下跌"}
STATE = {"setup_ready": "型態就緒", "watch": "觀察", "extended": "漲多乖離", "exit_risk": "轉弱風險",
         "event_risk": "事件風險", "deteriorating": "走弱中", "data_limited": "資料不足"}
GROUP = {
    "Information Service": "資訊服務", "Shipping & Transportation": "航運", "Oil, Gas & Electricity": "油電燃氣",
    "Home Life": "居家生活", "Communications & Internet": "通信網路", "Digital & Cloud Services": "數位雲端",
    "Biotechnology & Medical Care": "生技醫療", "Electrical Machinery": "電機機械", "Iron & Steel": "鋼鐵",
    "Financial Services": "金融", "Textiles": "紡織", "Foods": "食品", "Computer & Peripheral Equipment": "電腦週邊",
    "Cement": "水泥", "Sports & Leisure": "運動休閒", "Other": "其他", "Building Materials & Construction": "建材營造",
    "Other Electronic": "其他電子", "Electronic Products Distribution": "電子通路", "Tourism & Hospitality": "觀光餐旅",
    "Trading & Consumer Goods": "貿易百貨", "Chemicals": "化學", "Rubber": "橡膠", "Automobile": "汽車",
    "Glass & Ceramics": "玻璃陶瓷", "Optoelectronic": "光電", "Plastics": "塑膠", "Electrical & Cable": "電器電纜",
    "Semiconductor": "半導體", "Electronic Parts/Components": "電子零組件",
    "Green Energy & Environmental Services": "綠能環保", "Paper & Pulp": "造紙"}
NOTE = "收盤後的條件命中清單，不是買賣訊號；能不能進場與防守價，一律以個股頁的主結論為準。"


# ---------------------------------------------------------------- 條件判斷
def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None


def _value(row, field):
    if field == "price":
        return row.get("price") if row.get("price") is not None else row.get("current_price")
    return row.get(field)


def _condition(row, c, preset=""):
    v, kind = _value(row, c.get("field")), c.get("kind")
    if kind == "range":
        v = _num(v)
        if v is None:
            return False
        lo, hi = _num(c.get("min")), _num(c.get("max"))
        if c.get("field") == "week_52_high_distance" and preset in FIXED_HIGH:
            lo, hi = None, FIXED_HIGH[preset]
        return (lo is None or v >= lo) and (hi is None or v <= hi)
    if kind == "boolean":
        return isinstance(v, bool) and v is c.get("value")
    if kind == "categorical":
        inside = v is not None and v in (c.get("values") or [])
        return not inside if c.get("mode") == "exclude" else inside
    return False         # 不認得的條件一律視為不符合


def _group(row, g, preset):
    got = [_condition(row, c, preset) for c in g.get("conditions") or []]
    return bool(got) and (any(got) if g.get("match") == "any" else all(got))


def matches(row, preset) -> bool:
    ex, pid = preset["filter_expression"], preset["id"]
    if not _group(row, ex["required"], pid):
        return False
    extra = [g for g in ex.get("groups") or [] if g.get("enabled") is not False]
    got = [_group(row, g, pid) for g in extra]
    return not got or (all(got) if ex.get("group_join") == "all" else any(got))


def _missing(rows, preset) -> list[str]:
    """這種方法用到、但全市場都沒有值的欄位（例如台股沒有每股盈餘季增）。"""
    names = {"eps_growth_qq": "每股盈餘季增", "sales_growth_qq": "營收季增"}
    used = {c.get("field") for c in preset["filter_expression"]["required"].get("conditions") or []}
    return [names.get(f, f) for f in sorted(used) if f and not any(_value(r, f) is not None for r in rows)]


def build(scan: dict, chunks: list[dict], scoreboard: dict | None = None) -> dict:
    """純函式：把公開檔整理成本站使用的結構。資料不完整就丟 ValueError，不以部分資料冒充全市場。"""
    day = date.fromisoformat(str(scan["as_of_date"]))
    raw = {}
    for r in [*(scan.get("initial_rows") or []), *(x for c in chunks for x in c.get("rows") or [])]:
        if isinstance(r, dict) and _SYMBOL.fullmatch(str(r.get("symbol") or "")):
            raw[r["symbol"]] = {k: r.get(k) for k in FIELDS}
    total = int(scan.get("rows_total") or 0)
    if len(raw) < 500 or len(raw) < total * 0.98:
        raise ValueError("incomplete scan")
    rows = {s: r for s, r in raw.items() if policy.bare(s) not in policy.BLOCKED_CODES}
    presets, hits = [], {s: [] for s in rows}
    for p in scan.get("preset_screens") or []:
        if not (isinstance(p, dict) and p.get("id") and isinstance((p.get("filter_expression") or {}).get("required"), dict)):
            continue
        name, kind, rule = INFO.get(p["id"], (str(p.get("name") or p["id"]), "其他", str(p.get("description") or "")))
        why = SKIP.get(p["id"], "")
        lack = [] if why else _missing(rows.values(), p)
        found = [] if why or lack else [s for s, r in rows.items() if matches(r, p)]
        for s in found:
            hits[s].append(p["id"])
        presets.append({"id": p["id"], "name": name, "kind": kind, "rule": rule, "count": None if why or lack else len(found),
                        "why": why or ("台股資料沒有" + "、".join(lack) + "，無法判定" if lack else ""),
                        "record": _record(scoreboard, p["id"])})
    groups = {}
    for r in rows.values():
        if r["ibd_industry_group"] and _num(r["ibd_group_rank"]):
            groups.setdefault(r["ibd_industry_group"], int(r["ibd_group_rank"]))
    return {"day": day, "rows": rows, "presets": presets, "hits": hits, "groups": groups}


def _record(board, pid):
    """事後績效：進入清單後 20 個交易日。條件被本站修正過的方法不套用原績效。"""
    if not board or pid in FIXED_HIGH or pid in SKIP:
        return None
    for c in board.get("cohorts") or []:
        if c.get("preset") == pid and c.get("origin") == "live" and not c.get("retired"):
            h = next((x for x in c.get("horizons") or [] if x.get("horizon_sessions") == 20), None)
            if h and h.get("sample_size") and _num(h.get("median_return_pct")) is not None:
                return {"n": int(h["sample_size"]), "thin": bool(h.get("thin")), "beat": _num(h.get("beat_benchmark_rate")),
                        "median": _num(h.get("median_return_pct")), "excess": _num(h.get("median_excess_return_pct"))}
    return None


# ---------------------------------------------------------------- 下載（有大小上限、只讀固定網址）
def _json(path):
    with requests.get(BASE + path, timeout=(4, 20), stream=True, headers={"User-Agent": "stock-analyzer"}) as r:
        r.raise_for_status()
        out = bytearray()
        for block in r.iter_content(262144):
            out += block
            if len(out) > MAX_BYTES:
                raise ValueError("file too large")
    import json
    return json.loads(out.decode("utf-8"))


@st.cache_data(ttl=900, show_spinner=False)
def _entry():
    m = _json("manifest.json")
    root, tw = str(m["data_root"]), m["markets"]["TW"]
    paths = [str(tw["pages"]["scan"]["path"]), str(((tw.get("assets") or {}).get("scoreboard") or {}).get("path") or "")]
    if not _ROOT.fullmatch(root) or not _PATH.fullmatch(paths[0]) or (paths[1] and not _PATH.fullmatch(paths[1])):
        raise ValueError("unexpected path")
    return root, paths[0], paths[1]


@st.cache_resource(ttl=86400, max_entries=2, show_spinner=False)
def _pack(root, scan_path, board_path):
    scan = _json(root + scan_path)
    chunks = []
    for c in scan.get("chunks") or []:
        path = str(c.get("path") or "")
        if not _PATH.fullmatch(path):
            raise ValueError("unexpected path")
        chunks.append(_json(root + path))
    try:
        board = _json(root + board_path) if board_path else None
    except (requests.RequestException, ValueError):
        board = None
    return build(scan, chunks, board)


@st.cache_resource(show_spinner=False)
def _state():
    return {"failed": 0.0, "lock": threading.Lock()}


def load():
    """回傳整理好的資料；失敗回傳 None，60 秒內不重試。"""
    s = _state()
    with s["lock"]:
        if time.monotonic() - s["failed"] < 60 and s["failed"]:
            return None
        try:
            return _pack(*_entry())
        except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError):
            s["failed"] = time.monotonic()
            return None


def ready(timeout=0.0):
    """背景載入，最多等 timeout 秒。回傳 (資料或 None, 是否仍在載入)。"""
    from concurrent.futures import wait
    import market_live as ml
    job = ml.background_jobs().submit("screens28", load)
    wait([job], timeout=timeout)
    return ml._ready(job), not job.done()


# ---------------------------------------------------------------- 顯示
def behind(day: date, now: datetime) -> int:
    """比最近一個已收盤交易日晚幾天。"""
    from market_live import completed_day
    from stock_analysis_v117 import missed_trading_days
    last = completed_day(now)
    if last is None or day >= last:
        return 0
    m = missed_trading_days(day.isoformat(), last)
    return (m if m is not None else max(0, (last - day).days - 1)) + 1


def find(pack, code):
    code = str(code or "").strip().upper()
    if "." in code:
        return code if code in pack["rows"] else None
    return next((s for s in (code + ".TW", code + ".TWO") if s in pack["rows"]), None)


def group_text(pack, row):
    g = row.get("ibd_industry_group")
    return f"{GROUP.get(g, g)} {int(row['ibd_group_rank'])}／{len(pack['groups'])}" if g and _num(row.get("ibd_group_rank")) else "—"


def stock_html(pack, code, now, *, dark=False) -> str:
    """個股頁的一行摘要；資料裡沒有這檔（ETF、興櫃等）回傳空字串。"""
    sym = find(pack, code)
    if not sym or policy.bare(sym) in policy.BLOCKED_CODES:
        return ""
    r, names = pack["rows"][sym], {p["id"]: p["name"] for p in pack["presets"]}
    ink, sub, card, line = (("#F0F3F6", "#9AA5B4", "#151B23", "#252F3D") if dark
                            else ("#14171A", "#525A65", "#FFFFFF", "#E2E5E9"))
    got = [names[i] for i in pack["hits"][sym]]
    late = behind(pack["day"], now)
    rs = _num(r["rs_rating"])
    bits = [f"相對強度 <b>{rs:.0f}</b>" + f"（{'強於' if rs >= 50 else '只強於'}約 {rs:.0f}% 的台股）" if rs is not None else "相對強度 ★待核對",
            f"{STAGE[r['stage']]}階段" if r.get("stage") in STAGE else "", f"族群 {escape(group_text(pack, r))}",
            f"狀態：{STATE.get(r.get('action_state'), '★待核對')}"]
    return (f'<section aria-label="選股法命中" style="background:{card};color:{ink};border:1px solid {line};border-radius:12px;'
            'padding:10px 14px;margin:8px 0;font-size:13px;line-height:1.65;box-shadow:0 1px 2px rgba(20,23,26,.04);font-variant-numeric:tabular-nums">'
            f'<b>選股法命中 {len(got)} 種</b>{"：" + escape("、".join(got)) if got else ""}<br>{"　".join(b for b in bits if b)}'
            f'<div style="color:{sub};font-size:12px;margin-top:2px">{pack["day"]:%m/%d} 收盤資料{f"（★落後 {late} 個交易日）" if late else ""}。'
            '只是條件命中，不改變上方主結論與主防守價。</div></section>')


def table(pack, symbols, name_of) -> list[dict]:
    out = []
    names = {p["id"]: p["name"] for p in pack["presets"]}
    for s in symbols:
        r = pack["rows"][s]
        dist = _num(r["week_52_high_distance"])
        out.append({"代號": policy.bare(s), "名稱": name_of(s) or r["company_name"] or "", "收盤": _num(r["current_price"]),
                    "漲跌%": _num(r["price_change_1d"]), "相對強度": _num(r["rs_rating"]),
                    "階段": STAGE.get(r.get("stage"), "★待核對"), "狀態": STATE.get(r.get("action_state"), "★待核對"),
                    "命中數": len(pack["hits"][s]), "命中方法": "、".join(names[i] for i in pack["hits"][s]),
                    "族群排名": group_text(pack, r), "距52週高%": None if dist is None else -dist,
                    "成交值(億)": None if _num(r["volume"]) is None else round(_num(r["volume"]) / 1e8, 2)})
    return out


def _names(stock_names):
    try:
        from desk_ui import reader
        listed = {c: str(v.get("公司名稱") or "").strip() for c, v in reader._dataset("revenue").items()}
    except Exception:
        listed = {}
    watch = {c: n for c, _, n, _, _ in policy.WATCHLIST}
    stock_names = stock_names or {}

    def get(sym):
        c = policy.bare(sym)
        return watch.get(c) or stock_names.get(sym) or stock_names.get(c) or listed.get(c) or ""
    return get


def render(stock_names=None, on_pick=None, my_codes=None):
    import pandas as pd
    from stock_analysis_v117 import TAIPEI_TZ
    st.subheader("🔎 28 種選股法｜台股收盤後全市場掃描")
    st.caption(NOTE)
    with st.spinner("載入全市場掃描結果（首次約需數秒）…"):
        pack, loading = ready(timeout=25)
    if pack is None:
        st.warning("★待核對：掃描資料" + ("仍在載入，請稍後重新整理。" if loading else "暫時無法取得，約一分鐘後可再試。"))
        return
    late = behind(pack["day"], datetime.now(TAIPEI_TZ))
    st.info(f"📌 **資料日**：{pack['day']:%Y/%m/%d} 收盤｜**範圍**：上市櫃 {len(pack['rows']):,} 檔（不含 ETF）")
    if late:
        st.warning(f"資料落後 {late} 個交易日。來源通常在收盤後的隔天上午更新，價格請以個股頁為準。")
    get, cols = _names(stock_names), {
        "收盤": st.column_config.NumberColumn(format="%.2f"), "漲跌%": st.column_config.NumberColumn(format="%+.2f"),
        "相對強度": st.column_config.NumberColumn(format="%.0f", help="1～99，近一年表現在全體台股的百分位"),
        "距52週高%": st.column_config.NumberColumn(format="%.1f"), "成交值(億)": st.column_config.NumberColumn(format="%.2f")}
    mine = [s for s in (find(pack, c) for c in (my_codes or policy.codes())) if s]
    view = st.radio("檢視", ["選股結果", "我的清單健檢", "28 種方法與績效", "族群強弱"], horizontal=True, key="s28_view")
    if view == "選股結果":
        ok = [p for p in pack["presets"] if p["count"] is not None]
        label = {p["id"]: f"{p['name']}（{p['count']}）" for p in ok}
        order = sorted(label, key=lambda i: list(INFO).index(i) if i in INFO else 99)
        chosen = st.multiselect("選股法（括號為今天命中檔數）", order, default=["minervini"] if "minervini" in label else order[:1],
                                format_func=label.get, key="s28_pick")
        c1, c2, c3 = st.columns(3)
        every = c1.radio("多種方法", ["全部符合", "任一符合"], horizontal=True, key="s28_join") == "全部符合"
        only = c2.checkbox("只看我的清單", key="s28_mine")
        turnover = c3.number_input("最低成交值（億元）", 0.0, 1000.0, 0.3, 0.1, key="s28_turn")
        for p in ok:
            if p["id"] in chosen:
                st.caption(f"**{p['name']}**：{p['rule']}")
        if not chosen:
            st.caption("請至少選一種方法。")
            return
        pool = mine if only else list(pack["rows"])
        found = [s for s in pool if (all if every else any)(i in pack["hits"][s] for i in chosen)
                 and (_num(pack["rows"][s]["volume"]) or 0) >= turnover * 1e8]
        found.sort(key=lambda s: (-(_num(pack["rows"][s]["rs_rating"]) or 0), s))
        st.markdown(f"**符合 {len(found)} 檔**（依相對強度排序）")
        if not found:
            st.caption("這組條件沒有命中的股票，不代表沒有好股票；可改成「任一符合」或降低成交值。")
            return
        df = pd.DataFrame(table(pack, found, get))
        st.dataframe(df, width="stretch", hide_index=True, column_config=cols)
        a, b = st.columns(2)
        a.download_button("💾 下載名單 CSV", df.to_csv(index=False).encode("utf-8-sig"),
                          f"screens28_{pack['day']:%Y%m%d}.csv", "text/csv", width="stretch", key="s28_csv")
        if on_pick:
            pick = b.selectbox("帶到台股診斷", found, format_func=lambda s: f"{policy.bare(s)} {get(s)}", key="s28_go")
            if b.button("🔍 看主結論與防守價", width="stretch", key="s28_go_btn"):
                on_pick(pick)
    elif view == "我的清單健檢":
        rows = table(pack, sorted(mine, key=lambda s: -(_num(pack["rows"][s]["rs_rating"]) or 0)), get)
        weak = sum(r["狀態"] == "轉弱風險" for r in rows)
        st.markdown(f"**清單 {len(rows)} 檔有資料**，其中 {weak} 檔標示「轉弱風險」：不進場、持有者守主防守價。")
        st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True, column_config=cols)
        gone = [c for c in (my_codes or policy.codes()) if not find(pack, c)]
        if gone:
            st.caption("沒有掃描資料（ETF、興櫃、可轉債或已下市）：" + "、".join(gone))
    elif view == "28 種方法與績效":
        rows = []
        for p in pack["presets"]:
            t = p["record"] or {}
            pct = lambda v, k=1: None if v is None else round(v * k, 1)
            rows.append({"方法": p["name"], "類型": p["kind"], "今天命中": p["count"], "條件": p["rule"],
                         "20日中位報酬%": pct(t.get("median")), "勝過大盤比例%": pct(t.get("beat"), 100),
                         "超額中位%": pct(t.get("excess")), "樣本": t.get("n"),
                         "備註": p["why"] or ("樣本不足" if t.get("thin") else "") or
                         ("本站已修正距高點條件，不套用原績效" if p["id"] in FIXED_HIGH else "")})
        st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
        bad = [r for r in rows if r["20日中位報酬%"] is not None and not r["備註"]]
        if bad:
            st.warning(f"績效是股票進入清單後 20 個交易日的表現（2026/10 起，未扣成本）。樣本足夠的 {len(bad)} 種方法中，"
                       f"{sum(r['20日中位報酬%'] < 0 for r in bad)} 種的中位報酬是負的。命中不等於會漲，請勿當成買進理由。")
    else:
        agg = {}
        for r in pack["rows"].values():
            if r["ibd_industry_group"] in pack["groups"]:
                agg.setdefault(r["ibd_industry_group"], []).append(r)
        rows = []
        for g, rank in sorted(pack["groups"].items(), key=lambda x: x[1]):
            rs = [x for x in (_num(r["rs_rating"]) for r in agg[g]) if x is not None]
            top = max(agg[g], key=lambda r: _num(r["rs_rating"]) or 0)
            rows.append({"排名": rank, "族群": GROUP.get(g, g), "檔數": len(agg[g]),
                         "相對強度中位": sorted(rs)[len(rs) // 2] if rs else None,
                         "上升階段檔數": sum(r.get("stage") == 2 for r in agg[g]),
                         "最強個股": f"{policy.bare(top['symbol'])} {get(top['symbol']) or top['company_name']}"})
        st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
    st.caption(f"資料與方法來源：[xang1234/stock-screener]({SOURCE})（Apache-2.0，公開收盤快照）。相對強度與型態由該專案計算，"
               "本站未逐檔重算；沒有值的欄位標待核對或留白。")
