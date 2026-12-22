"""R11.5：每日目標價與回檔數據（條件檢核，不是買賣建議）。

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

from datetime import date, datetime, time
from html import escape

REFRESH_REVISION = "11120-r115"

import numpy as np
import pandas as pd

LIMIT_PCT = 0.10          # 台股漲跌幅限制
CLOSE_TIME = time(13, 30)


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


def compute(frame, *, now: datetime | None = None, live_price: float | None = None,
            is_etf: bool = False, lookback: int = 60, recent: int = 10) -> dict | None:
    """回傳每日目標價與回檔數據；資料不足回傳 None（畫面顯示 ★待核對）。"""
    df = _prepare(frame)
    if df is None:
        return None
    intraday = is_intraday(df["date"].iloc[-1], now)
    done = df.iloc[:-1].reset_index(drop=True) if intraday else df
    if len(done) < 2:
        return None
    base = done.iloc[-1]
    prev_close = float(base["close"])
    levels = _bounded(pivots(base["high"], base["low"], base["close"]), prev_close, is_etf)

    # 歷史驗證：第 i 天的價位由第 i-1 天算出，比對第 i 天的高低點
    rows = []
    for i in range(1, len(done)):
        b, d = done.iloc[i - 1], done.iloc[i]
        lv = _bounded(pivots(b["high"], b["low"], b["close"]), float(b["close"]), is_etf)
        rows.append({
            "date": d["date"], "R1": lv["R1"], "R2": lv["R2"], "S1": lv["S1"], "S2": lv["S2"], "P": lv["P"],
            "open": float(d["open"]), "high": float(d["high"]), "low": float(d["low"]), "close": float(d["close"]),
            "hit_R1": d["high"] >= lv["R1"], "hit_R2": d["high"] >= lv["R2"],
            "hit_S1": d["low"] <= lv["S1"], "hit_S2": d["low"] <= lv["S2"],
            "above_P": d["close"] >= lv["P"],
            "pull_close": (d["high"] - d["close"]) / d["high"] * 100.0,
            "dip_open": max(0.0, (d["open"] - d["low"]) / d["open"] * 100.0),
        })
    hist = pd.DataFrame(rows).tail(lookback)
    n = len(hist)
    rate = (lambda col: float(hist[col].mean() * 100.0)) if n else (lambda col: None)
    hit_r1 = hist[hist["hit_R1"]] if n else hist

    # 波段回檔：收盤距近 20 日最高價
    hh20 = done["high"].rolling(20, min_periods=20).max()
    dd20 = ((hh20 - done["close"]) / hh20 * 100.0).dropna()
    cur_dd = float(dd20.iloc[-1]) if len(dd20) else None
    dd_hist = dd20.tail(250)

    out = {
        "intraday": intraday,
        "target_day": "今日" if (intraday or (now is not None and now.weekday() < 5 and base["date"] is not None
                                            and base["date"] < now.date() and now.time() < CLOSE_TIME)) else "下一交易日",
        "base_day": base["date"],
        "prev_close": prev_close,
        "levels": levels,
        "samples": n,
        "rates": {k: rate(f"hit_{k}") for k in ("R1", "R2", "S1", "S2")} | {"above_P": rate("above_P")},
        "pull_close": {"median": _pct(hist.get("pull_close", []), 50), "p80": _pct(hist.get("pull_close", []), 80)},
        "dip_open": {"median": _pct(hist.get("dip_open", []), 50), "p80": _pct(hist.get("dip_open", []), 80)},
        "after_r1": {"days": int(len(hit_r1)),
                     "median": _pct((hit_r1["high"] - hit_r1["close"]) / hit_r1["high"] * 100.0, 50)
                     if len(hit_r1) else None},
        "swing": {"current": cur_dd, "median": _pct(dd_hist, 50), "p80": _pct(dd_hist, 80),
                  "high20": float(hh20.iloc[-1]) if len(dd20) else None,
                  "rank": float((dd_hist <= cur_dd).mean() * 100.0) if cur_dd is not None and len(dd_hist) else None},
        "recent": hist.tail(recent).iloc[::-1].to_dict("records") if n else [],
        "today": None,
    }
    if intraday:
        t = df.iloc[-1]
        px = float(live_price) if live_price else float(t["close"])
        hi = max(float(t["high"]), px)
        pull = (hi - px) / hi * 100.0
        p80 = out["pull_close"]["p80"]
        out["today"] = {"high": hi, "low": min(float(t["low"]), px), "price": px, "pull": pull,
                        "hit_R1": hi >= levels["R1"], "hit_R2": hi >= levels["R2"],
                        "hit_S1": min(float(t["low"]), px) <= levels["S1"],
                        "hit_S2": min(float(t["low"]), px) <= levels["S2"],
                        "deep": p80 is not None and pull > p80}
    return out


def _f(v, nd=2):
    return "★待核對" if v is None else f"{v:,.{nd}f}"


def summary_lines(res: dict, main_stop: float | None = None) -> list[str]:
    """白話摘要（給 st.markdown / 戰報用）。"""
    if not res:
        return ["每日目標價：★待核對（日線不足）"]
    lv, r = res["levels"], res["rates"]
    lines = [
        f"{res['target_day']}參考價位（依 {res['base_day']} 收盤 {res['prev_close']:,.2f} 推算）："
        f"上檔 R1 {lv['R1']:,.2f}／R2 {lv['R2']:,.2f}，下檔 S1 {lv['S1']:,.2f}／S2 {lv['S2']:,.2f}。",
        f"過去 {res['samples']} 個交易日：最高價碰到 R1 的比例 {_f(r['R1'],0)}%、R2 {_f(r['R2'],0)}%；"
        f"最低價碰到 S1 {_f(r['S1'],0)}%、S2 {_f(r['S2'],0)}%。",
        f"常見回檔：收盤距當日高點中位數 {_f(res['pull_close']['median'])}%（80% 的日子在 {_f(res['pull_close']['p80'])}% 以內）；"
        f"開盤後下探中位數 {_f(res['dip_open']['median'])}%。",
    ]
    sw = res["swing"]
    if sw["current"] is not None:
        lines.append(f"波段：收盤距近 20 日高點 {sw['high20']:,.2f} 回檔 {sw['current']:.2f}%，"
                     f"過去一年中位數 {_f(sw['median'])}%、80 百分位 {_f(sw['p80'])}%。")
    t = res.get("today")
    if t:
        lines.append(f"今日盤中：最高 {t['high']:,.2f}，現價 {t['price']:,.2f}，自高點回落 {t['pull']:.2f}%"
                     + ("，已大於過去 80% 交易日的收盤回落幅度" if t["deep"] else "") + "。")
    if main_stop and lv["S2"] < main_stop:
        lines.append(f"S2 {lv['S2']:,.2f} 已低於主防守價 {main_stop:,.2f}，回檔到主防守價就依主結論處理，不必等 S2。")
    return lines


def html(res: dict, *, dark: bool = False, main_stop: float | None = None) -> str:
    """個股頁／診斷頁的「每日目標價與回檔數據」卡片。紅色＝上檔、綠色＝下檔（台股慣例）。"""
    if not res:
        return '<div style="padding:8px 12px;border:1px dashed #8FA3BA;border-radius:8px">每日目標價與回檔數據：★待核對（日線不足）</div>'
    up, dn, mute = ("#FF7C83", "#42DCA0", "#8FA3BA") if dark else ("#C8233F", "#037D58", "#5F7590")
    lv, r = res["levels"], res["rates"]
    t = res.get("today") or {}

    def cell(name, key, color, rate_key, hit_key):
        hit = t.get(hit_key)
        mark = "　<b>今日已觸及</b>" if hit else ""
        return (f'<td style="padding:4px 8px;color:{color};font-variant-numeric:tabular-nums"><b>{name} {lv[key]:,.2f}</b>{mark}'
                f'<div style="color:{mute};font-size:12px">過去命中 {_f(r[rate_key],0)}%</div></td>')

    head = (f'<div style="font-weight:700;margin-bottom:4px">{escape(res["target_day"])}參考價位'
            f'<span style="color:{mute};font-weight:400;font-size:12px">　依 {escape(str(res["base_day"]))} 收盤 '
            f'{res["prev_close"]:,.2f} 推算・樞紐點 P {lv["P"]:,.2f}</span></div>')
    grid = ('<table style="border-collapse:collapse;width:100%"><tr>'
            + cell("R2", "R2", up, "R2", "hit_R2") + cell("R1", "R1", up, "R1", "hit_R1")
            + cell("S1", "S1", dn, "S1", "hit_S1") + cell("S2", "S2", dn, "S2", "hit_S2") + "</tr></table>")
    body = "".join(f"<li>{escape(x)}</li>" for x in summary_lines(res, main_stop)[1:])
    rec = res.get("recent") or []
    trs = "".join(
        f'<tr><td>{escape(str(x["date"]))}</td>'
        f'<td style="color:{up}">{x["R1"]:,.2f}</td><td>{x["high"]:,.2f}</td><td>{"✓" if x["hit_R1"] else "—"}</td>'
        f'<td style="color:{dn}">{x["S1"]:,.2f}</td><td>{x["low"]:,.2f}</td><td>{"✓" if x["hit_S1"] else "—"}</td>'
        f'<td>{x["pull_close"]:.2f}%</td></tr>' for x in rec)
    table = ('<table style="border-collapse:collapse;width:100%;font-size:12.5px;font-variant-numeric:tabular-nums;margin-top:6px">'
             '<tr style="text-align:left"><th scope="col">日期</th><th scope="col">R1</th><th scope="col">最高</th><th scope="col">碰 R1</th>'
             '<th scope="col">S1</th><th scope="col">最低</th><th scope="col">碰 S1</th><th scope="col">收盤距高點</th></tr>'
             + trs + '</table>') if trs else ""
    foot = (f'<div style="color:{mute};font-size:12px;margin-top:6px">樞紐點是用前一日高低收推算的參考線，'
            '「過去命中」只是歷史統計，不保證今天會到；進出場以主結論與主防守價為準。條件檢核，不是買賣建議；不做空、不當沖、不使用槓桿。</div>')
    return (f'<div style="border:1px solid {mute}55;border-radius:10px;padding:10px 12px">{head}{grid}'
            f'<ul style="margin:6px 0 0 18px;padding:0">{body}</ul>{table}{foot}</div>')
