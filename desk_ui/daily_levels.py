"""R11.5：每日目標價與回檔數據（條件檢核，不是買賣建議）。

R11.7：收盤後仍顯示當日目標價與實際結果（day），個股頁與診斷頁最上方有橫條。
R11.6：加入大盤（加權指數，無漲跌停與升降單位）、一鍵戰報全清單總表、除權息參考價換算，
日線缺最近交易日時改標 ★待核對，不拿舊的 K 棒冒充昨天。


做法（全部用同一份日 K，不另抓資料、不編數字）：
- 當日價位：以「上一個已收盤交易日」的高、低、收算經典樞紐點
  P=(H+L+C)/3、上檔 R1=2P−L、R2=P+(H−L)、下檔 S1=2P−H、S2=P−(H−L)，
  再限制在漲跌停 ±10% 內，並依台股升降單位取整。
- 驗證：把同一套算法套到過去每一天，統計隔天最高價是否碰到 R1／R2、最低價是否碰到 S1／S2，
  讓使用者知道這些價位「過去多常被碰到」，而不是當成保證。
- 回檔：收盤距當日高點回落、開盤後下探、碰到 R1 那幾天的回吐、距 20 日高點的波段回檔，
  各給中位數與 80 百分位；盤中另算今天從高點回落多少，與歷史分布比較。

只做多方研究：上檔是「可能遇壓的位置」，下檔是「回檔可能有支撐的位置」，
不提供放空、當沖或槓桿用途；實際進出以主結論與主防守價為準。
"""
from __future__ import annotations

import math
from datetime import date, datetime, time, timedelta
from html import escape

REFRESH_REVISION = "11120-r183"

import numpy as np
import pandas as pd

LIMIT_PCT = 0.10          # 台股漲跌幅限制
CLOSE_TIME = time(13, 30)
PULL_STEPS = (0.5, 1.0, 2.0, 3.0)


def tick_size(price: float, is_etf: bool = False) -> float:
    """台股升降單位（2026 現行規則；ETF 另有較細的級距）。"""
    if is_etf:
        return 0.01 if price < 50 else 0.05
    for bound, tick in ((10, 0.01), (50, 0.05), (100, 0.1), (500, 0.5), (1000, 1.0)):
        if price < bound:
            return tick
    return 5.0


def round_tick(price: float, is_etf: bool = False, mode: str = "nearest") -> float:
    t = tick_size(price, is_etf)
    q = price / t
    q = np.floor(q + 1e-9) if mode == "down" else np.ceil(q - 1e-9) if mode == "up" else np.round(q)
    return round(float(q * t), 2)


def _to_date(v):
    if isinstance(v, (datetime, pd.Timestamp)):
        return v.date()
    if isinstance(v, date):
        return v
    s = str(v).strip()
    for fmt in ("%y/%m/%d", "%Y-%m-%d", "%Y/%m/%d", "%Y%m%d"):
        try:
            return datetime.strptime(s[:10], fmt).date()
        except ValueError:
            continue
    return None


def _prepare(frame) -> pd.DataFrame | None:
    if frame is None or len(frame) == 0:
        return None
    cols = {str(c).lower(): c for c in frame.columns}
    if not all(k in cols for k in ("high", "low", "close")):
        return None
    df = pd.DataFrame({k: pd.to_numeric(frame[cols[k]], errors="coerce").to_numpy()
                       for k in ("high", "low", "close")})
    df["open"] = (pd.to_numeric(frame[cols["open"]], errors="coerce").to_numpy()
                  if "open" in cols else df["close"].to_numpy())
    raw_dates = frame[cols["date"]] if "date" in cols else frame.index
    df["date"] = [_to_date(d) for d in raw_dates]
    ok = (df[["open", "high", "low", "close"]] > 0).all(axis=1) & (df["low"] <= df["high"])
    df = df[ok].reset_index(drop=True)
    return df if len(df) >= 2 else None


def pivots(h: float, l: float, c: float) -> dict:
    p = (h + l + c) / 3.0
    return {"P": p, "R1": 2 * p - l, "R2": p + (h - l), "S1": 2 * p - h, "S2": p - (h - l)}


def _round_vec(v, is_etf, mode, index=False):
    """round_tick 的陣列版（歷史驗證一次算完，101 檔總表才不會拖慢畫面）。"""
    if index:
        return np.round(v, 2)
    if is_etf:
        t = np.where(v < 50, 0.01, 0.05)
    else:
        t = np.select([v < 10, v < 50, v < 100, v < 500, v < 1000], [0.01, 0.05, 0.1, 0.5, 1.0], 5.0)
    q = v / t
    q = np.floor(q + 1e-9) if mode == "down" else np.ceil(q - 1e-9) if mode == "up" else np.round(q)
    return np.round(q * t, 2)


def _levels_vec(h, l, c, is_etf, limit, index=False):
    out = {}
    for k, v in pivots(h, l, c).items():
        if limit:
            v = np.minimum(np.maximum(v, c * (1 - limit)), c * (1 + limit))
        elif not index:
            v = np.maximum(v, 0.01)     # 興櫃沒有跌幅限制，振幅很大時公式可能算出負價
        out[k] = _round_vec(v, is_etf, "down" if k[0] == "R" else "up" if k[0] == "S" else "nearest", index)
    return out


def _bounded(lv: dict, prev_close: float, is_etf: bool) -> dict:
    hi, lo = prev_close * (1 + LIMIT_PCT), prev_close * (1 - LIMIT_PCT)
    out = {}
    for k, v in lv.items():
        v = min(max(v, lo), hi)
        # 上檔往下取、下檔往上取：都取離現價較近、較保守的一檔
        mode = "down" if k.startswith("R") else "up" if k.startswith("S") else "nearest"
        out[k] = round_tick(v, is_etf, mode)
    return out


def _pct(arr, q):
    a = np.asarray([x for x in arr if x is not None and np.isfinite(x)], dtype=float)
    return float(np.percentile(a, q)) if a.size else None


def is_intraday(last_day, now: datetime | None) -> bool:
    """最後一根 K 是今天、且還沒到 13:30 收盤 → 視為盤中進行中的 K 棒。"""
    if now is None or last_day is None:
        return False
    return last_day == now.date() and now.weekday() < 5 and now.time() < CLOSE_TIME


def _missed(last_day, today):
    """最後一根日 K 之後、今天之前缺幾個交易日；不在日曆年份時以日曆天粗估。"""
    try:
        from stock_analysis_v117 import missed_trading_days
        m = missed_trading_days(last_day.isoformat(), today)
    except Exception:
        m = None
    return m if m is not None else (0 if (today - last_day).days <= 4 else 1)


def _is_open_day(day):
    """證交所是否開市（含國定假日）。"""
    try:
        from stock_analysis_v117 import _is_tw_trading_day
        return bool(_is_tw_trading_day(day))
    except Exception:
        return day.weekday() < 5


def _merge_today(df, bar, today):
    """把證交所當日開高低收併入日 K：同日取代、隔日接上；數字不合理就不採用。"""
    try:
        o, h, l, c = (float(bar[k]) for k in ("open", "high", "low", "close"))
    except (TypeError, ValueError, KeyError):
        return df, False
    last = df["date"].iloc[-1]
    if not (0 < l <= min(o, c) <= max(o, c) <= h < float("inf")) or last is None or last > today:
        return df, False
    df = df.copy()
    df.loc[len(df) - int(last == today), ["open", "high", "low", "close", "date"]] = [o, h, l, c, today]
    return df, True


def _outcome(lv, day, base_day, base, hi, lo, px, p80, final, flat):
    pull = (hi - px) / hi * 100.0
    return {"date": day, "from": base_day, "base": float(base), "levels": lv, "final": final, "flat": bool(flat),
            "high": float(hi), "low": float(lo), "price": float(px), "pull": float(pull),
            "hit_R1": hi >= lv["R1"], "hit_R2": hi >= lv["R2"], "hit_S1": lo <= lv["S1"], "hit_S2": lo <= lv["S2"],
            "deep": p80 is not None and pull > p80}


def compute(frame, *, now: datetime | None = None, live_price: float | None = None,
            is_etf: bool = False, lookback: int = 60, recent: int = 10, index: bool = False,
            limit: float | None = LIMIT_PCT, today_bar: dict | None = None,
            prev_ref: float | None = None) -> dict | None:
    """回傳每日目標價與回檔數據；資料不足或缺最近交易日時回傳 None（畫面顯示 ★待核對）。

    index：大盤指數，不套漲跌停與升降單位。today_bar：證交所當日開高低收（key: open/high/low/close）。
    prev_ref：證交所公布的今日參考價（昨收）；除權息日與日線收盤不同時，前一日高低收同比例換算。"""
    df = _prepare(frame)
    if df is None:
        return None
    if index:
        limit = None
    today = now.date() if now is not None else None
    merged = False
    if today_bar and today:
        df, merged = _merge_today(df, today_bar, today)
    last = df["date"].iloc[-1]
    intraday = is_intraday(last, now)
    done = df.iloc[:-1].reset_index(drop=True) if intraday else df
    if len(done) < 2:
        return None
    base_day = done["date"].iloc[-1]
    if today and base_day and base_day < today and _missed(base_day, today) > 0:
        return None
    before_close = now is not None and _is_open_day(today) and now.time() < CLOSE_TIME
    is_today = intraday or bool(before_close and base_day and base_day < today)

    o, h, l, c = (done[k].to_numpy(dtype=float) for k in ("open", "high", "low", "close"))
    bh, bl, bc = h[-1], l[-1], c[-1]
    adjusted = False
    if is_today and prev_ref and bc > 0 and 0.5 < prev_ref / bc < 1.5 and abs(prev_ref / bc - 1) > 0.0005:
        k = float(prev_ref) / bc
        bh, bl, bc, adjusted = bh * k, bl * k, float(prev_ref), True
    levels = {k: float(v) for k, v in
              _levels_vec(np.float64(bh), np.float64(bl), np.float64(bc), is_etf, limit, index).items()}

    # 歷史驗證：第 i 天的價位由第 i-1 天算出，比對第 i 天的高低點
    lv = _levels_vec(h[:-1], l[:-1], c[:-1], is_etf, limit, index)
    dh, dl_, dc, do = h[1:], l[1:], c[1:], o[1:]
    hist = pd.DataFrame({
        "date": done["date"].to_numpy()[1:], **lv, "open": do, "high": dh, "low": dl_, "close": dc,
        "hit_R1": dh >= lv["R1"], "hit_R2": dh >= lv["R2"], "hit_S1": dl_ <= lv["S1"], "hit_S2": dl_ <= lv["S2"],
        "above_P": dc >= lv["P"],
        "pull_close": (dh - dc) / dh * 100.0, "dip_open": np.maximum(0.0, (do - dl_) / do * 100.0),
    }).tail(lookback)
    n = len(hist)
    hit_r1 = hist[hist["hit_R1"]]

    # 波段回檔：收盤距近 20 日最高價
    hh20 = done["high"].rolling(20, min_periods=20).max()
    dd20 = ((hh20 - done["close"]) / hh20 * 100.0).dropna()
    cur_dd = float(dd20.iloc[-1]) if len(dd20) else None
    dd_hist = dd20.tail(250)

    out = {
        "intraday": intraday, "index": index, "adjusted": adjusted,
        # 收盤後半小時內若當日 K 棒不是證交所報價，可能是延遲資料
        "provisional": bool(today and base_day == today and not merged and now.time() < time(14, 0)),
        "target_day": "今日" if is_today else "下一交易日",
        "base_day": base_day,
        "prev_close": float(bc),
        "levels": levels,
        "samples": n,
        "rates": {k: float(hist[f"hit_{k}"].mean() * 100.0) for k in ("R1", "R2", "S1", "S2")}
        | {"above_P": float(hist["above_P"].mean() * 100.0)},
        "pull_close": {"median": _pct(hist["pull_close"], 50), "p80": _pct(hist["pull_close"], 80)},
        # R11.8：收盤自當日高點回落達各門檻的歷史比例（首頁大盤重點）
        "pull_prob": {x: float((hist["pull_close"] >= x).mean() * 100.0) for x in PULL_STEPS},
        "dip_open": {"median": _pct(hist["dip_open"], 50), "p80": _pct(hist["dip_open"], 80)},
        "after_r1": {"days": int(len(hit_r1)), "median": _pct(hit_r1["pull_close"], 50)},
        "swing": {"current": cur_dd, "median": _pct(dd_hist, 50), "p80": _pct(dd_hist, 80), "days": int(len(dd_hist)),
                  "high20": float(hh20.iloc[-1]) if len(dd20) else None,
                  "rank": float((dd_hist <= cur_dd).mean() * 100.0) if cur_dd is not None else None},
        "recent": hist.tail(recent).iloc[::-1].to_dict("records") if recent else [],
        "today": None,
    }
    out["model_in"] = None
    from desk_ui import outlook as _ol
    inp = _ol.level_inputs(h, l, c)
    if inp:
        out["model_in"] = inp | {"dates": done["date"].tolist()[-250:], "close": c[-250:]}
    # 前一日最高＝最低（多為整天鎖漲跌停）：公式只會得到同一個價位，不能當上下檔
    out["flat"] = bool(bh <= bl)
    out["day"] = None
    if not intraday and today and base_day == today and len(done) >= 3 and _missed(done["date"].iloc[-2], today) == 0:
        # R11.7 收盤後：今天的價位（昨天推算）與實際結果
        k = float(prev_ref) / c[-2] if prev_ref and abs(prev_ref / c[-2] - 1) > 0.0005 and 0.5 < prev_ref / c[-2] < 1.5 else 1.0
        lv0 = {a: float(v) for a, v in _levels_vec(np.float64(h[-2] * k), np.float64(l[-2] * k), np.float64(c[-2] * k),
                                                   is_etf, limit, index).items()}
        out["day"] = _outcome(lv0, today, done["date"].iloc[-2], c[-2] * k, h[-1], l[-1], c[-1],
                              out["pull_close"]["p80"], True, h[-2] <= l[-2])
    elif is_today and not intraday:
        out["day"] = {"date": today, "from": base_day, "base": float(bc), "levels": levels, "final": False,
                      "price": None, "flat": out["flat"]}
    if intraday:
        t = df.iloc[-1]
        px = float(live_price) if live_price else float(t["close"])
        hi, lo = max(float(t["high"]), px), min(float(t["low"]), px)
        pull = (hi - px) / hi * 100.0
        p80 = out["pull_close"]["p80"]
        out["today"] = {"high": hi, "low": lo, "price": px, "pull": pull,
                        "hit_R1": hi >= levels["R1"], "hit_R2": hi >= levels["R2"],
                        "hit_S1": lo <= levels["S1"], "hit_S2": lo <= levels["S2"],
                        "deep": p80 is not None and pull > p80}
        out["day"] = _outcome(levels, last, base_day, float(bc), hi, lo, px, p80, False, out["flat"])
    return out


def with_probs(res: dict | None, ctx: dict | None) -> dict | None:
    """R18.2：碰到機率改用台指夜盤／美股、價位距離與波動估算；算不出來就保留過去命中率。"""
    if not res:
        return res
    from desk_ui import outlook as _ol
    try:
        return _ol.attach(res, ctx, None if res["target_day"] == "今日" else next_session(res["base_day"]))
    except Exception:
        return res


def _rate_word(res) -> str:
    return "估計機率" if res.get("prob_mode") else "過去命中"


def _f(v, nd=2):
    return "★待核對" if v is None else f"{v:,.{nd}f}"


FLAT_NOTE = "前一日最高價等於最低價（多為整天鎖漲跌停），推算不出上下檔，R1／S1 不適用。"
NAMES = {"R2": "上檔目標 2", "R1": "上檔目標 1", "S1": "回檔支撐 1", "S2": "回檔支撐 2"}


def day_text(d: dict) -> str:
    """當日目標價與回檔的一句話結果（盤中或收盤）。"""
    if d["price"] is None:
        return "尚未開盤或還沒有今日成交。"
    up = "碰到上檔目標 2" if d["hit_R2"] else "碰到上檔目標 1" if d["hit_R1"] else "未碰到上檔目標"
    dn = "跌到回檔支撐 2" if d["hit_S2"] else "跌到回檔支撐 1" if d["hit_S1"] else "未跌到回檔支撐"
    if d["flat"]:
        up = dn = ""
    head = "，".join(x for x in (f"最高 {d['high']:,.2f}" + (f" {up}" if up else ""),
                                f"最低 {d['low']:,.2f}" + (f" {dn}" if dn else "")) if x)
    return (f"{head}；{'收盤' if d['final'] else '現價'} {d['price']:,.2f}，自高點回檔 {d['pull']:.2f}%"
            + ("，比過去 80% 的交易日深" if d["deep"] else "") + "。")


def strip_html(res: dict | None, *, dark: bool = False) -> str:
    """個股頁／診斷頁主結論下方的「當日目標價與回檔」橫條：不用展開就看得到。"""
    ink, sub, card = ("#EEF6FF", "#B8C7D9", "#0D1626") if dark else ("#10233D", "#3E5571", "#FFFFFF")
    line = "#2B3C55" if dark else "#D5DEE8"
    box = (f'<section aria-label="當日目標價與回檔" style="background:{card};color:{ink};border:1px solid {line};'
           'border-radius:12px;padding:10px 14px;margin:0 0 10px">')
    d = (res or {}).get("day")
    if not res:
        return (box + '<b>📏 當日目標價與回檔</b><div style="font-size:12.5px">★待核對（日線不足或缺最近交易日）</div></section>')
    title, use = (("今日目標價與回檔", d) if d else
                  ("下一交易日目標價與回檔", {"levels": res["levels"], "price": None, "flat": res["flat"],
                                             "from": res["base_day"], "final": False}))
    state = ("" if not d else f"　{d['date']:%m/%d} " + ("收盤結果" if d["final"] else "盤中" if d["price"] else "開盤前"))
    out = (box + f'<div style="font-size:14px;font-weight:700">📏 {"大盤" if res["index"] else ""}{title}'
           f'<span style="font-weight:400;font-size:12px;color:{sub}">{state}</span></div>')
    if use["flat"]:
        out += f'<div style="font-size:12.5px;color:{sub};margin-top:4px">{FLAT_NOTE}</div>'
    else:
        out += _cells(use, res["rates"], dark, _rate_word(res))
        if res.get("prob_mode"):
            out += f'<div style="font-size:12.5px;margin-top:4px"><b>{_up_text(res)}</b><span style="color:{sub}">{_prob_note(res)}。</span></div>'
    if d and d["price"]:
        med = res["pull_close"]["median"]
        out += (f'<div style="font-size:13px;margin-top:6px">{escape(day_text(d))}'
                f'<span style="color:{sub}">（平常收盤距高點中位數 {_f(med)}%）</span></div>')
    if d and d["final"]:
        lv = res["levels"]
        out += (f'<div style="font-size:12.5px;margin-top:4px;color:{sub}">'
                + (FLAT_NOTE if res["flat"] else
                   f'下一交易日：上檔目標 {_num(lv["R1"])}／{_num(lv["R2"])}，回檔支撐 {_num(lv["S1"])}／{_num(lv["S2"])}') + '</div>')
    return (out + f'<div style="font-size:12px;margin-top:4px;color:{sub}">用前一交易日高低收推算的參考價，不是買賣建議；'
            f'{"個股" if res["index"] else ""}進出場以主結論與主防守價為準。</div></section>')


def next_session(day):
    """day 之後的下一個台股交易日；日曆未收錄該年時回傳 None，不猜日期。"""
    try:
        from stock_analysis_v117 import TW_CALENDAR_YEARS, _is_tw_trading_day
    except Exception:
        return None
    for i in range(1, 16):
        n = day + timedelta(days=i)
        if n.year not in TW_CALENDAR_YEARS:
            return None
        if _is_tw_trading_day(n):
            return n
    return None


def lean_text(rates: dict) -> str:
    """一句話比較上檔與回檔的歷史機率；差距 5 個百分點以內視為相近。"""
    u, s = rates["R1"], rates["S1"]
    if abs(u - s) <= 5:
        return f"碰到上檔目標（{u:.0f}%）與跌到回檔支撐（{s:.0f}%）的機率相近"
    return (f"碰到上檔目標的機率（{u:.0f}%）高於跌到回檔支撐（{s:.0f}%）" if u > s else
            f"跌到回檔支撐的機率（{s:.0f}%）高於碰到上檔目標（{u:.0f}%）")


def _prob_note(res) -> str:
    from desk_ui import outlook as _ol
    return _ol.note(res)


def _up_text(res) -> str:
    return "" if res.get("up") is None else f'收漲機率 {res["up"]:.0f}%、收跌 {100 - res["up"]:.0f}%。'


def mini_html(res: dict | None, idx: dict | None = None, *, dark: bool = False) -> str:
    """各頁頁首的大盤目標價精簡列；完整說明在首頁與「大盤分時」。"""
    ink, sub, card, line = (("#EEF6FF", "#B8C7D9", "#0D1626", "#2B3C55") if dark
                            else ("#10233D", "#3E5571", "#FFFFFF", "#C9D6E3"))
    up, dn, am = ("#FF7C83", "#42DCA0", "#F5B14C") if dark else ("#C8233F", "#037D58", "#975800")
    box = (f'<section aria-label="大盤目標價與回檔" style="background:{card};color:{ink};border:1px solid {line};border-radius:12px;'
           'padding:8px 12px;margin:0 0 8px;font-size:13px;line-height:1.6;font-variant-numeric:tabular-nums">')
    if not res:
        return box + '🎯 <b>大盤目標價與回檔</b>　★待核對（加權日線載入中或不足）</section>'
    lv, r, d = res["levels"], res["rates"], res.get("day")
    if res["target_day"] == "今日":
        when, day = "今日", d["date"] if d else None
    else:
        when, day = "下一交易日", next_session(res["base_day"])
    head = f'<b>🎯 大盤{when}{f"（{day:%m/%d}）" if day else ""}</b>'
    if res["flat"]:
        return box + head + f'　{FLAT_NOTE}</section>'
    seen = lambda k: ("　✓ 已觸及" if d["hit_" + k] else "　未觸及") if d and d["price"] and not d["final"] and not d["flat"] else ""
    pull = (f'{"今日收盤" if d["final"] else "目前"}自高點回檔 {d["pull"]:.2f}%' if d and d["price"] else
            f'收盤回檔 1% 以上的機率 {res["pull_prob"][1.0]:.0f}%')
    return (box + '<div style="display:flex;flex-wrap:wrap;gap:0 14px;align-items:baseline">' + head
            + f'<span style="color:{up}">上檔目標 <b>{lv["R1"]:,.0f}</b>（{r["R1"]:.0f}%）{seen("R1")}</span>'
            + f'<span style="color:{dn}">回檔支撐 <b>{lv["S1"]:,.0f}</b>（{r["S1"]:.0f}%）{seen("S1")}</span>'
            + f'<span style="color:{am}">{pull}</span>'
            + f'<span style="color:{sub};font-size:12px">{_up_text(res)}{_prob_note(res) or "括號為過去 " + str(res["samples"]) + " 個交易日碰到的比例，不是保證"}</span></div></section>')


def hero_html(res: dict | None, idx: dict | None = None, *, dark: bool = False, loading: bool = False) -> str:
    """首頁頂端：大盤目標價與回檔機率重點（Quiet Precision 非對稱 2+1 結構）。盤中看今日；收盤後看下一交易日，並附今日結果。"""
    ink, sub, card, tint = (("#F0F3F6", "#9AA5B4", "#151B23", "#1B232E") if dark
                            else ("#14171A", "#525A65", "#FFFFFF", "#F7F7F5"))
    up, dn, am = ("#F26B7E", "#36C999", "#E8A849") if dark else ("#C4243D", "#0C7A59", "#A15C07")
    line = "#252F3D" if dark else "#E2E5E9"
    mono = "font-family:'JetBrains Mono',ui-monospace,monospace;font-variant-numeric:tabular-nums"
    box = (f'<section class="cl-enter" aria-label="大盤目標價與回檔機率" style="background:{card};color:{ink};border:1px solid {line};'
           'border-radius:12px;padding:14px 18px;margin:2px 0 10px;box-shadow:0 1px 2px rgba(20,23,26,.04);'
           'font-variant-numeric:tabular-nums">')
    if not res:
        why = "加權日線載入中…" if loading else "★待核對（加權日線不足或缺最近交易日）"
        return (box + f'<b style="font-size:15px;letter-spacing:-.015em">大盤目標價與回檔機率</b>'
                f'<div style="font-size:13px;color:{sub};min-height:84px;margin-top:6px">{why}</div></section>')
    d, lv, r, pp = res.get("day"), res["levels"], res["rates"], res["pull_prob"]
    done = bool(d and d["final"])
    if res["target_day"] == "今日":
        when, day = "今日", d["date"] if d else None
    else:
        when, day = "下一交易日", next_session(res["base_day"])
    px = (idx or {}).get("price")
    now_txt = (f"加權 {px:,.2f}（{escape(str(idx.get('time', '')))} {escape(str(idx.get('status') or ''))}）" if px else
               f"依 {res['base_day']:%m/%d} 收盤 {res['prev_close']:,.2f} 推算")
    head = (f'<div style="display:flex;flex-wrap:wrap;gap:4px 12px;align-items:baseline;justify-content:space-between;'
            f'padding-bottom:10px;border-bottom:1px solid {line}">'
            f'<b style="font-size:15.5px;letter-spacing:-.015em">大盤{when}目標價與回檔機率{f"（{day:%m/%d}）" if day else ""}</b>'
            f'<span style="font-size:12px;color:{sub};{mono}">{now_txt}</span></div>')

    def tile(color, label, big, prob, note):
        return (f'<div style="flex:1 1 210px;box-sizing:border-box;background:{tint};border:1px solid {line};'
                f'border-top:3px solid {color};border-radius:8px;padding:10px 12px">'
                f'<div style="display:flex;justify-content:space-between;align-items:baseline;font-size:12px;color:{sub}">'
                f'<span>{label}</span><b style="color:{color};{mono}">{prob}</b></div>'
                f'<div style="font-size:23px;font-weight:700;line-height:1.25;margin:3px 0 2px;color:{color};{mono};letter-spacing:-.025em">{big}</div>'
                f'<div style="font-size:12px;color:{sub};line-height:1.45">{note}</div></div>')

    def note(a, b):
        second = f'第二{"目標" if a == "R1" else "支撐"} {lv[b]:,.0f}（{r[b]:.0f}%）'
        if d and d["price"] and not d["flat"]:
            hit = d["hit_" + b] and 2 or d["hit_" + a] and 1 or 0
            txt = ("✓ 已到第二" + ("目標" if a == "R1" else "支撐") if hit == 2 else "✓ 已觸及" if hit else "未觸及")
            second += (f'<br>今日 {d["levels"][a]:,.0f}：{txt}' if done else f'<br><b style="color:{ink}">今日 {txt}</b>')
        return second

    if res["flat"]:
        pair = f'<div style="font-size:13px;margin-top:10px">{FLAT_NOTE}</div>'
    else:
        pair = ('<div style="display:flex;flex-wrap:wrap;gap:10px;margin-top:10px">'
                + tile(up, "上檔目標（靠近易遇壓不追高）", f"{lv['R1']:,.0f}", f"機率 {r['R1']:.0f}%", note("R1", "R2"))
                + tile(dn, "回檔支撐（回測止穩屬洗盤）", f"{lv['S1']:,.0f}", f"機率 {r['S1']:.0f}%", note("S1", "S2"))
                + '</div>')
    pull_pct = min(100.0, max(0.0, float(pp[1.0])))
    pull_note = f"回檔 2% 以上 {pp[2.0]:.0f}% · 3% 以上 {pp[3.0]:.0f}%"
    if d and d["price"]:
        pull_note += f'　·　<b style="color:{ink}">今日自高點回檔 {d["pull"]:.2f}%</b>'
    pull_band = (
        f'<div style="margin-top:10px;padding:10px 12px;border-radius:8px;background:{am}14;border:1px solid {am}40">'
        f'<div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:baseline;gap:6px">'
        f'<span style="font-size:12.5px;font-weight:600;color:{ink}">收盤自當日高點回檔 1% 以上</span>'
        f'<span style="font-size:18px;font-weight:700;color:{am};{mono}">{pp[1.0]:.0f}% <small style="font-size:12px">機率</small></span></div>'
        f'<div style="height:6px;border-radius:99px;background:{am}26;overflow:hidden;margin:6px 0">'
        f'<i class="cl-meter-fill" style="display:block;height:100%;width:{pull_pct:.1f}%;background:{am};border-radius:99px"></i></div>'
        f'<div style="font-size:12px;color:{sub};{mono}">{pull_note}</div></div>')
    lean = "" if res["flat"] else f'<div style="font-size:13.5px;margin-top:10px;color:{ink}"><b>重點：</b>{_up_text(res)}{lean_text(r)}。</div>'
    foot = _prob_note(res) or f'機率＝過去 {res["samples"]} 個交易日用同一算法實際發生的比例，是歷史統計，不是保證'
    return (box + head + pair + pull_band + lean
            + f'<div style="font-size:11.5px;color:{sub};margin-top:6px">{foot}，也沒有判斷突發消息；不是買賣建議。</div></section>')


def _cells(d: dict, rates: dict | None, dark: bool, word: str = "過去命中") -> str:
    """四個價位格（手機兩欄、寬螢幕四欄）。已碰到的加粗框並寫出文字，不只靠顏色。"""
    up, dn = ("#FF7C83", "#42DCA0") if dark else ("#C8233F", "#037D58")
    sub = "#B8C7D9" if dark else "#3E5571"
    cells = ""
    for k, name in NAMES.items():
        color = up if k[0] == "R" else dn
        hit = d.get("price") and d.get("hit_" + k)
        note = "✓ 今日已觸及" if hit else "今日未觸及" if d.get("price") else ""
        rate = f"{word} {_f(rates[k], 0)}%" if rates else ""
        cells += (f'<div style="border:{2 if hit else 1}px solid {color}{"" if hit else "66"};border-radius:8px;padding:5px 8px">'
                  f'<div style="font-size:12px;color:{sub}">{name}（{k}）</div>'
                  f'<div style="font-size:17px;font-weight:700;color:{color};font-variant-numeric:tabular-nums">{d["levels"][k]:,.2f}</div>'
                  f'<div style="font-size:12px;color:{sub}">{"　".join(x for x in (note, rate) if x)}</div></div>')
    return ('<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(135px,1fr));gap:6px;margin-top:6px">'
            + cells + '</div>')


def summary_lines(res: dict, main_stop: float | None = None) -> list[str]:
    """白話摘要（給 st.markdown / 戰報用）。"""
    if not res:
        return ["每日目標價：★待核對（日線不足）"]
    lv, r = res["levels"], res["rates"]
    d = res.get("day")
    lines = [
        f"{res['target_day']}參考價位（依 {res['base_day']} 收盤 {res['prev_close']:,.2f} 推算）："
        + ("上下檔不適用。" if res.get("flat") else
           f"上檔 R1 {lv['R1']:,.2f}／R2 {lv['R2']:,.2f}，下檔 S1 {lv['S1']:,.2f}／S2 {lv['S2']:,.2f}。"),
        (f"{_up_text(res)}{_prob_note(res)}：" if res.get("prob_mode") else f"過去 {res['samples']} 個交易日：")
        + f"最高價碰到 R1 的{'機率' if res.get('prob_mode') else '比例'} {_f(r['R1'],0)}%、R2 {_f(r['R2'],0)}%；"
        f"最低價碰到 S1 {_f(r['S1'],0)}%、S2 {_f(r['S2'],0)}%。",
        f"常見回檔：收盤距當日高點中位數 {_f(res['pull_close']['median'])}%（80% 的日子在 {_f(res['pull_close']['p80'])}% 以內）；"
        f"開盤後下探中位數 {_f(res['dip_open']['median'])}%。",
    ]
    sw = res["swing"]
    if sw["current"] is not None:
        lines.append(f"波段：收盤距近 20 日高點 {sw['high20']:,.2f} 回檔 {sw['current']:.2f}%，"
                     f"過去 {sw['days']} 個交易日中位數 {_f(sw['median'])}%、80 百分位 {_f(sw['p80'])}%。")
    if d and d["final"]:
        lines.append(f"今日（{d['date']}）結果：" + day_text(d))
    if res.get("flat"):
        lines.append(FLAT_NOTE)
    if res.get("after_r1", {}).get("days"):
        lines.append(f"碰到 R1 的 {res['after_r1']['days']} 天，收盤距當日高點中位數 {_f(res['after_r1']['median'])}%。")
    if res.get("adjusted"):
        lines.append("證交所今日參考價與日線收盤不同（多為除權息），前一日高低收已同比例換算。")
    if res.get("provisional"):
        lines.append("今日收盤 K 棒來源有延遲，14:00 後才算定稿。")
    t = res.get("today")
    if t:
        lines.append(f"今日盤中：最高 {t['high']:,.2f}，現價 {t['price']:,.2f}，自高點回落 {t['pull']:.2f}%"
                     + ("，已大於過去 80% 交易日的收盤回落幅度" if t["deep"] else "") + "。")
    if main_stop and not res.get("flat") and lv["S2"] < main_stop:
        lines.append(f"S2 {lv['S2']:,.2f} 已低於主防守價 {main_stop:,.2f}，回檔到主防守價就依主結論處理，不必等 S2。")
    return lines


def html(res: dict, *, dark: bool = False, main_stop: float | None = None) -> str:
    """個股頁／診斷頁的「每日目標價與回檔數據」卡片。紅色＝上檔、綠色＝下檔（台股慣例）。"""
    if not res:
        return '<div style="padding:8px 12px;border:1px dashed #8FA3BA;border-radius:8px">每日目標價與回檔數據：★待核對（日線不足）</div>'
    up, dn, mute = ("#FF7C83", "#42DCA0", "#8FA3BA") if dark else ("#C8233F", "#037D58", "#56697F")
    lv, r = res["levels"], res["rates"]
    d = res.get("day")
    past = ""
    if d and d["final"]:
        past = (f'<div style="font-weight:700">{"大盤" if res.get("index") else ""}今日目標{"點位" if res.get("index") else "價"}與回檔'
                f'<span style="color:{mute};font-weight:400;font-size:12px">　{d["date"]} 收盤結果・依 {d["from"]} 收盤 {d["base"]:,.2f} 推算</span></div>'
                + (f"<div>{FLAT_NOTE}</div>" if d["flat"] else _cells(d, None, dark))
                + f'<div style="font-size:13px;margin:6px 0 12px">{escape(day_text(d))}</div>')

    who = "大盤" if res.get("index") else ""
    head = (f'<div style="font-weight:700;margin-bottom:4px">{who}{escape(res["target_day"])}參考{"點位" if who else "價位"}'
            f'<span style="color:{mute};font-weight:400;font-size:12px">　依 {escape(str(res["base_day"]))} 收盤 '
            f'{res["prev_close"]:,.2f} 推算・樞紐點 P {lv["P"]:,.2f}</span></div>')
    grid = "" if res["flat"] else _cells(d if d and not d["final"] else {"levels": lv}, r, dark, _rate_word(res))
    body = "".join(f"<li>{escape(x)}</li>" for x in summary_lines(res, main_stop)[1:] if not x.startswith("今日（"))
    rec = res.get("recent") or []
    trs = "".join(
        f'<tr><td>{escape(str(x["date"]))}</td>'
        f'<td style="color:{up}">{x["R1"]:,.2f}</td><td>{x["high"]:,.2f}</td><td>{"✓" if x["hit_R1"] else "—"}</td>'
        f'<td style="color:{dn}">{x["S1"]:,.2f}</td><td>{x["low"]:,.2f}</td><td>{"✓" if x["hit_S1"] else "—"}</td>'
        f'<td>{x["pull_close"]:.2f}%</td></tr>' for x in rec)
    table = ('<div style="overflow-x:auto"><table style="border-collapse:collapse;width:100%;min-width:520px;color:inherit;font-size:12.5px;font-variant-numeric:tabular-nums;margin-top:6px">'
             '<tr style="text-align:left"><th scope="col">日期</th><th scope="col">R1</th><th scope="col">最高</th><th scope="col">碰 R1</th>'
             '<th scope="col">S1</th><th scope="col">最低</th><th scope="col">碰 S1</th><th scope="col">收盤距高點</th></tr>'
             + trs + '</table></div>') if trs else ""
    foot = (f'<div style="color:{mute};font-size:12px;margin-top:6px">樞紐點是用前一日高低收推算的參考線，'
            '機率與歷史比例都不保證會到；'
            + ('大盤價位只用來判斷盤勢，個股進出場以各自的主結論與主防守價為準。' if res.get("index") else '進出場以主結論與主防守價為準。')
            + '條件檢核，不是買賣建議；不做空、不當沖、不使用槓桿。</div>')
    return (f'<div style="border:1px solid {mute}55;border-radius:10px;padding:10px 12px">{past}{head}{grid}'
            f'<ul style="margin:6px 0 0 18px;padding:0">{body}</ul>{table}{foot}</div>')


def reference_price(quote: dict | None, now: datetime) -> float | None:
    """證交所報價裡的今日參考價（昨收；除權息日為調整後）；不是今天的報價就不用。"""
    q = quote or {}
    try:
        v = float(q.get("yesterday_close") or 0)
    except (TypeError, ValueError):
        return None
    return v if v > 0 and str(q.get("date_str", "")) == now.strftime("%Y%m%d") else None


# ---------------- R11.6：大盤與一鍵戰報 ----------------
def fill_official(frame, rows: dict | None):
    """以證交所官方開高低收補上或更正同期間的日線；沒有官方資料時原樣返回。"""
    df = _prepare(frame) if rows else None
    if df is None:
        return frame
    first = df["date"].iloc[0]
    own = {r["date"]: (r["open"], r["high"], r["low"], r["close"]) for r in df.to_dict("records")}
    own.update({k: v for k, v in ((_to_date(k), v) for k, v in rows.items()) if k and k >= first})
    return pd.DataFrame([(k, *own[k]) for k in sorted(own)], columns=["date", "open", "high", "low", "close"])


def excess_return(stock, market, n: int, official=None) -> float | None:
    """R13.3：近 n 個交易日漲幅減大盤同期間漲幅（百分點）。以個股的起訖日對大盤同一天的收盤；
    大盤缺其中一天時用 official()（證交所官方日線）補，還是沒有就回 None（★待核對），不當成 0。"""
    def closes(f):
        if f is None or not len(f) or "Close" not in f:
            return {}
        return {pd.Timestamp(d).date(): float(c) for d, c in zip(f.index, pd.to_numeric(f["Close"], errors="coerce"))
                if math.isfinite(c) and c > 0}
    if stock is None or len(stock) <= n:
        return None
    try:
        a, b = (pd.Timestamp(stock.index[i]).date() for i in (-1 - n, -1))
        own, mkt = closes(stock), closes(market)
        if own and official and (a not in mkt or b not in mkt):
            mkt = {**{d: float(r[3]) for k, r in (official() or {}).items() if (d := _to_date(k))}, **mkt}
        value = (own[b] / own[a] - mkt[b] / mkt[a]) * 100
    except Exception:
        return None
    return value if math.isfinite(value) else None


def excess_text(value) -> str:
    return "★待核對" if value is None else f"{value:+.2f}%"


def index_result(frame, idx: dict | None, now: datetime, official: dict | None = None) -> dict | None:
    """加權指數：日 K 用現有來源，當日開高低收與昨收用證交所 MIS（market_live 的 index 快照）。"""
    idx = idx or {}
    frame = fill_official(frame, official)
    is_now = idx.get("day") == now.date().isoformat() and bool(idx.get("price"))
    bar = ({"open": idx.get("open"), "high": idx.get("high"), "low": idx.get("low"), "close": idx["price"]}
           if is_now else None)
    return compute(frame, now=now, index=True, today_bar=bar, live_price=idx.get("price") if is_now else None,
                   prev_ref=idx.get("prev") if is_now else None)


def row_result(row: dict, now: datetime) -> dict | None:
    """戰報清單一列：日線陣列 dl_bars ＋ 證交所當日開高低（live_ohl）與參考價（live_prev）。"""
    bars = row.get("dl_bars")
    if not row.get("ok") or row.get("restricted") or bars is None:
        return None
    live = bool(row.get("live"))
    ohl = row.get("live_ohl") if live else None
    code = str(row.get("code", ""))
    # 槓桿 ETF 漲跌幅限制為 2 倍；興櫃沒有漲跌幅限制
    from desk_ui import policy
    limit = None if row.get("type") == "興櫃" else policy.price_limit(code)
    return compute(pd.DataFrame(bars), now=now, is_etf=code.startswith("00"), recent=0, limit=limit,
                   live_price=row.get("close") if live else None,
                   prev_ref=row.get("live_prev") if live else None,
                   today_bar=dict(zip(("open", "high", "low"), ohl), close=row["close"]) if ohl else None)


def _num(v):
    return f"{v:,.2f}".rstrip("0").rstrip(".")


def flags(res: dict) -> str:
    t = (res or {}).get("day")
    if not t or not t["price"]:
        return ""
    if t["flat"]:
        return "回落偏深" if t["deep"] else ""
    out = ["已碰 R2" if t["hit_R2"] else "已碰 R1" if t["hit_R1"] else "",
           "已碰 S2" if t["hit_S2"] else "已碰 S1" if t["hit_S1"] else "", "回落偏深" if t["deep"] else ""]
    return "・".join(x for x in out if x)


def brief(res: dict | None) -> str:
    """戰報一行：R1／S1、命中率與回檔中位數。"""
    if not res:
        return "R1/S1 ★待核對"
    lv, r = res["levels"], res["rates"]
    f = flags(res)
    if f and res["day"]["final"]:
        f = "今日" + f
    if res["flat"]:
        return "R1/S1 不適用（前一日無高低差）" + (f" {f}" if f else "")
    return (f"R1 {_num(lv['R1'])}({r['R1']:.0f}%) S1 {_num(lv['S1'])}({r['S1']:.0f}%)"
            f" 回檔 {_f(res['pull_close']['median'], 1)}%" + (f" {f}" if f else ""))


def day_label(results: dict) -> str:
    """總表標題用：價位適用今日或下一交易日，以及推算所依據的日期（取多數）。"""
    keys = [(r["target_day"], r["base_day"]) for r in results.values() if r]
    if not keys:
        return "★待核對"
    target, base = max(set(keys), key=keys.count)
    return f"{target}適用，依 {base} 日 K"


def index_lines(res: dict | None) -> list[str]:
    if not res:
        return ["- 📏 大盤目標價與回檔：★待核對（加權日線不足或缺最近交易日）"]
    first, *rest = summary_lines(res)
    return [f"- 📏 大盤{first}", *[f"  - {x}" for x in rest]]


def table(rows: list[dict], results: dict) -> pd.DataFrame:
    """一鍵戰報全清單總表；算不出來的欄位留空並在狀態欄寫 ★待核對。"""
    out = []
    for row in rows:
        if row.get("restricted"):
            continue
        res = results.get(row["code"])
        item = {"代號": str(row["code"]), "名稱": row.get("name"), "現價": row.get("close") if row.get("ok") else None}
        if res:
            lv, r, px = res["levels"], res["rates"], row["close"]
            d = res["day"] or {}
            fin = bool(d.get("final"))
            lv = {k: None for k in lv} if res["flat"] else lv
            gap = lambda v: None if v is None or not px else (v / px - 1) * 100
            item |= {"今日R1": d["levels"]["R1"] if fin and not d["flat"] else None,
                     "今日S1": d["levels"]["S1"] if fin and not d["flat"] else None,
                     "今日最高": d.get("high"), "今日最低": d.get("low"), "R1": lv["R1"], "收漲%": res.get("up"), "距R1%": gap(lv["R1"]), "碰R1%": r["R1"], "R2": lv["R2"], "碰R2%": r["R2"],
                     "S1": lv["S1"], "距S1%": gap(lv["S1"]), "碰S1%": r["S1"], "S2": lv["S2"], "碰S2%": r["S2"],
                     "當日回檔中位%": res["pull_close"]["median"], "回檔80%位": res["pull_close"]["p80"],
                     "今日回落%": d.get("pull"), "距20日高%": res["swing"]["current"],
                     "適用": res["target_day"], "狀態": "・".join(x for x in (flags(res), "R1/S1 不適用" if res["flat"] else "") if x)}
        else:
            item |= {"狀態": "★待核對"}
        out.append(item)
    cols = ["代號", "名稱", "現價", "狀態", "今日最高", "今日最低", "今日回落%", "今日R1", "今日S1", "收漲%", "R1", "距R1%", "碰R1%", "R2", "碰R2%", "S1", "距S1%", "碰S1%", "S2", "碰S2%",
            "當日回檔中位%", "回檔80%位", "距20日高%", "適用"]
    df = pd.DataFrame(out, columns=cols)
    num = [c for c in cols if c not in ("代號", "名稱", "適用", "狀態")]
    df[num] = df[num].apply(pd.to_numeric, errors="coerce")
    if df["今日R1"].isna().all():      # 盤中與開盤前：R1／S1 本身就是今日價位，不重複列
        df = df.drop(columns=["今日R1", "今日S1"])
    return df
