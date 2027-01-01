"""R18.2：開盤前的大盤漲跌機率，以及大盤與個股目標價的碰到機率（條件檢核，不是買賣建議）。

兩種輸入，依資料齊全程度自動選擇，畫面會標明用的是哪一種：
- night：台指期夜盤漲跌＋夜盤沒涵蓋到的費半漲跌（台股連假期間的美股場次）。
- us：還沒有夜盤報價時，用美股九項（台積電 ADR、費半、那斯達克 100、標普、台灣 ETF、VIX、美債殖利率，加上前一日台股）。

係數在 2017/6～2026/12 的資料上定版，存在 outlook_params.py；選做法只用前 80%，最後 20%（2025/2 起 467 日）只看一次。
網站只抓近一年行情計算「最近誤差大小」，不在線上重新訓練。查不到的資料不補數字，直接改用次一級輸入或標 ★待核對。
"""
from __future__ import annotations

import math
from datetime import date, datetime, time, timedelta, timezone
from html import escape

import numpy as np
import pandas as pd

from .outlook_params import BUCKETS, OPEN, PARAMS, VALID

REFRESH_REVISION = "11120-r190"
TPE = timezone(timedelta(hours=8))
US_SYMS = ("TSM", "SOXX", "^NDX", "^GSPC", "EWT", "^VIX", "^TNX")
FINMIND = "https://api.finmindtrade.com/api/v4/data?dataset=TaiwanFuturesDaily&data_id=TX&start_date={s}"
LABEL = {"night": "台指夜盤", "us": "美股收盤", "none": "價位距離與波動"}
KEYS = ("R1", "R2", "S1", "S2")


def _sig(x):
    return 1 / (1 + math.exp(-max(-30.0, min(30.0, x))))


def _lin(name, x):
    m = PARAMS[name]
    return m["b"] + sum(w * x[k] for k, w in m["w"].items())


def up_prob(mode, mu, sigma) -> float:
    """P(收盤 > 前收)：用歷史標準化誤差的分位數，不假設常態分布。"""
    z = PARAMS[mode]["z"]
    return float(min(.98, max(.02, 1 - np.interp(-mu / sigma, z, np.linspace(0, 1, len(z))))))


def band(mode, mu, sigma, lo, hi):
    z = PARAMS[mode]["z"]
    q = np.interp([lo, hi], np.linspace(0, 1, len(z)), z)
    return float(mu + q[0] * sigma), float(mu + q[1] * sigma)


# ---------------- 特徵 ----------------
def _last_before(s: pd.Series, days) -> np.ndarray:
    """每個台股交易日開盤前，最近一個已經結束的美股場次（日期嚴格早於當日）。"""
    i = np.searchsorted(s.index.values, pd.DatetimeIndex(days).values, side="left") - 1
    v = s.to_numpy(float)
    return np.where(i >= 0, v[np.maximum(i, 0)], np.nan)


def features(tw: pd.Series, t1: pd.Series, us: dict, night: pd.Series, target) -> pd.DataFrame:
    """tw／t1：加權與台積電收盤；us：各美股收盤；night：台指夜盤漲跌（日期＝隔天的交易日）。最後一列是目標日。"""
    days = tw.index.append(pd.DatetimeIndex([pd.Timestamp(target)]))
    f = pd.DataFrame(index=days)
    for name, sym in (("tsm", "TSM"), ("soxx", "SOXX"), ("ndx", "^NDX"), ("spx", "^GSPC"), ("ewt", "EWT")):
        f[name] = pd.Series(_last_before(us[sym], days), days).pct_change(fill_method=None)
    f["tnx"] = pd.Series(_last_before(us["^TNX"], days), days).diff()
    f["dvix"] = np.log(pd.Series(_last_before(us["^VIX"], days), days)).diff()
    f["tw1"] = tw.pct_change(fill_method=None).reindex(days).shift(1)
    f["t1"] = t1.reindex(tw.index).ffill().pct_change(fill_method=None).reindex(days).shift(1)
    f["night"] = night.reindex(days)
    # 夜盤和前一台股交易日同日期的美股場次一起收；之後的場次（台股連假）夜盤看不到
    sox, prev = us["SOXX"], pd.Series(days, days).shift(1)
    p0 = pd.Series([np.nan if pd.isna(p) or not len(sox[:p]) else sox[:p].iloc[-1] for p in prev], days)
    f["p_sox"] = pd.Series(_last_before(sox, days), days) / p0 - 1
    f["y"] = tw.pct_change(fill_method=None).reindex(days)
    return f


def _mu(f, mode):
    m = PARAMS[mode]
    return m["b"] + sum(w * f[k] for k, w in m["w"].items())


def _sigma(f, mode):
    """近期預測誤差的指數加權平均（半衰期 20 日）；波動變大時區間跟著變寬。"""
    e = (f["y"] - _mu(f, mode)).iloc[:-1].dropna()
    return float(math.sqrt((e ** 2).ewm(halflife=20).mean().iloc[-1])) if len(e) >= 60 else None


def night_series(rows) -> pd.Series:
    """FinMind 台指期日資料 → 夜盤漲跌（收盤對前一日結算價，取成交量最大的月份）。"""
    d = pd.DataFrame(rows or [])
    need = {"date", "contract_date", "trading_session", "close", "spread", "volume"}
    if d.empty or not need <= set(d.columns):
        return pd.Series(dtype=float)
    d = d[(d["trading_session"] == "after_market") & ~d["contract_date"].astype(str).str.contains("/") & (d["close"] > 0)]
    d = d[(d["close"] - d["spread"]) > 0].sort_values("volume").groupby("date").tail(1)
    s = pd.Series((d["close"] / (d["close"] - d["spread"]) - 1).to_numpy(float), pd.to_datetime(d["date"])).sort_index()
    return s[s.abs() < .11]


def live_night(quote: dict | None, prev: date, now: datetime) -> tuple[float | None, bool]:
    """期交所夜盤報價 → (漲跌, 是否已收盤)。報價日不是前一交易日開出的那一場就不用。"""
    q = quote or {}
    try:
        day, v = date.fromisoformat(str(q["last_date"])[:10]), float(q["price"]) / float(q["prev"]) - 1
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return None, False
    end = datetime.combine(prev + timedelta(days=1), time(5, 0), TPE)
    # 跨過午夜後，來源的日期可能是開盤日或次日
    if not q.get("ok") or q.get("session") != "夜盤" or day not in (prev, prev + timedelta(days=1)) or abs(v) >= .11:
        return None, False
    return v, now >= end


# ---------------- 組合 ----------------
def sessions(now: datetime, last_close: date, is_open):
    """目標交易日與它的前一個交易日；last_close 之後缺交易日時回傳 None，不拿舊收盤估今天。"""
    d = last_close + timedelta(days=1)
    for _ in range(20):
        if is_open(d):
            return None if d < now.date() or (d == now.date() and now.time() >= time(13, 30)) else d
        d += timedelta(days=1)
    return None


def us_state(target: date, prev: date, now: datetime) -> tuple[bool, bool]:
    """(目標日開盤前的美股場次是否至少有一場可用, 是否全部收盤)。"""
    from .us_market import ET, segments
    got, done, d = False, True, prev
    while d < target:
        reg = next((s for s in segments(d) if s[0] == "regular"), None)
        if reg:
            got |= now >= reg[1]
            done &= now >= reg[2] + timedelta(minutes=20)
        d += timedelta(days=1)
    none_open = all(not segments(prev + timedelta(days=i)) for i in range((target - prev).days))
    return got or none_open, done


def later_us_done(target: date, prev: date, now: datetime) -> bool:
    """夜盤看不到的場次（前一交易日之後、目標日之前，台股連假才有）是否都收盤了。"""
    from .us_market import segments
    days = (prev + timedelta(days=i) for i in range(1, (target - prev).days))
    return all(now >= s[2] + timedelta(minutes=20) for d in days for s in segments(d) if s[0] == "regular")


def build(tw, t1, us, night, target: date, now: datetime, quote=None) -> dict | None:
    """算出目標日的漲跌機率與區間。資料不足回傳 None。"""
    tw = tw.dropna()
    if len(tw) < 90:
        return None
    prev = tw.index[-1].date()
    have_us, us_done = us_state(target, prev, now)
    night = night.copy()
    ts, night_done = pd.Timestamp(target), True
    if ts not in night.index:
        v, night_done = live_night(quote, prev, now)
        if v is not None:
            night.loc[ts] = v
    f = features(tw, t1, us, night.sort_index(), target)
    x = f.iloc[-1]
    for mode in ("night", "us"):
        if mode == "us" and not have_us:
            continue
        if not all(np.isfinite(x[k]) for k in PARAMS[mode]["w"]):
            continue
        s = _sigma(f, mode)
        if not s:
            continue
        mu = float(_mu(x, mode))
        o = OPEN[mode]
        return {"mode": mode, "target": target, "prev": prev, "base": float(tw.iloc[-1]), "mu": mu, "sigma": s,
                "p_up": up_prob(mode, mu, s), "p_open": min(.98, max(.02, _sig(o["b"] + o["w"] * max(-3, min(3, mu * 100))))),
                "c68": band(mode, mu, s, .16, .84), "c90": band(mode, mu, s, .05, .95),
                "final": bool(night_done and later_us_done(target, prev, now) if mode == "night" else us_done),
                "x": {k: (float(v) if np.isfinite(v) else None) for k, v in x.items() if k != "y"} if have_us else
                     {"night": float(x["night"])},
                "mkt": tw.pct_change(fill_method=None).dropna(), "at": now}
    return None


def _close(h, tz):
    i = pd.to_datetime(h.index)
    i = (i.tz_convert(tz).normalize().tz_localize(None) if i.tz is not None else i.normalize())
    s = pd.Series(pd.to_numeric(h["Close"], errors="coerce").to_numpy(float), i).dropna()
    return s[~s.index.duplicated(keep="last")].sort_index()


def _finmind(start: date):
    import requests
    r = requests.get(FINMIND.format(s=start.isoformat()), timeout=(4, 15))
    r.raise_for_status()
    return r.json().get("data") or []


_NIGHT = {"at": None, "s": None}
_STORE = {"at": None, "tried": None, "ctx": None}


def load(now: datetime | None = None) -> dict | None:
    """抓公開行情並計算；供背景工作呼叫。任何一項缺漏都不補數字。"""
    from concurrent.futures import ThreadPoolExecutor

    import yfinance as yf
    from stock_analysis_v117 import _is_tw_trading_day, TW_CALENDAR_YEARS
    from daily_warroom_report import fetch_taifex_night
    now = now or datetime.now(TPE)
    syms = ("^TWII", "2330.TW", *US_SYMS)
    with ThreadPoolExecutor(5) as ex:
        hist = dict(zip(syms, ex.map(lambda s: yf.Ticker(s).history(period="1y", interval="1d", auto_adjust=False), syms)))
    if any(h is None or h.empty for h in hist.values()):
        return None
    tw, t1 = (_close(hist[s], "Asia/Taipei") for s in syms[:2])
    if now.time() < time(14, 0):       # 今天還沒收盤的 K 棒不能當成結果
        tw, t1 = (s[s.index < pd.Timestamp(now.date())] for s in (tw, t1))
    us = {s: _close(hist[s], "America/New_York") for s in US_SYMS}
    target = sessions(now, tw.index[-1].date(), lambda d: d.year in TW_CALENDAR_YEARS and _is_tw_trading_day(d))
    if target is None:
        return None
    if _NIGHT["s"] is None or now - _NIGHT["at"] > timedelta(hours=3) or pd.Timestamp(target) not in _NIGHT["s"].index and now - _NIGHT["at"] > timedelta(minutes=30):
        try:
            got = night_series(_finmind(now.date() - timedelta(days=330)))
            _NIGHT.update(at=now, s=got if len(got) else _NIGHT["s"])
        except Exception:
            _NIGHT["at"] = now
    night = _NIGHT["s"] if _NIGHT["s"] is not None else pd.Series(dtype=float)
    try:
        quote = fetch_taifex_night() if pd.Timestamp(target) not in night.index else None
    except Exception:
        quote = None
    return build(tw, t1, us, night, target, now, quote)


def _job():
    now = _STORE["tried"] = datetime.now(TPE)
    got = load(now)
    if got:
        _STORE.update(at=now, ctx=got)
    return got


def current(now: datetime | None = None, wait: float = 0) -> dict | None:
    """不擋畫面：背景每 10 分鐘更新一次，還沒好就先回傳上一份；上一份的目標日已收盤就不用。"""
    import market_live as ml
    from concurrent.futures import wait as _wait
    now = now or datetime.now(TPE)
    at, tried, ctx = _STORE["at"], _STORE["tried"], _STORE["ctx"]
    stale = at is None or now - at > timedelta(minutes=10)
    if stale and (tried is None or now - tried > timedelta(minutes=2)):
        job = ml.background_jobs().submit("outlook", _job)
        if wait:
            _wait([job], timeout=wait)
            ctx = _STORE["ctx"]
    done = ctx and (ctx["target"] < now.date() or ctx["target"] == now.date() and now.time() >= time(13, 30))
    return None if done else ctx


# ---------------- 目標價機率 ----------------
def level_inputs(h, l, c) -> dict | None:
    """已收盤日 K（依日期排序）→ 波動、前一日漲跌；與建模時的定義相同。"""
    if len(c) < 30:
        return None
    rg = pd.Series((h[1:] - l[1:]) / c[:-1]).ewm(halflife=10).mean().iloc[-1]
    if not (np.isfinite(rg) and rg > 0):
        return None
    return {"rg": float(rg), "r1": float((c[-1] / c[-2] - 1) / rg)}


def beta(dates, c, mkt) -> float:
    """對大盤的連動（近 120 日，至少 60 日）；算不出來用 1。"""
    if mkt is None:
        return 1.0
    r = pd.Series(c, pd.DatetimeIndex(pd.to_datetime(list(dates)))).pct_change(fill_method=None)
    z = pd.concat([r, mkt.reindex(r.index)], axis=1).dropna().tail(120)
    v = z.iloc[:, 1].var() if len(z) >= 60 else 0
    b = z.iloc[:, 0].cov(z.iloc[:, 1]) / v if v else 1.0
    return float(min(3.0, max(0.0, b))) if np.isfinite(b) else 1.0


def probs(levels, base, rates, inp, *, ctx=None, index=False, b=1.0) -> dict:
    """各價位在目標日被碰到的機率（%）。ctx 是 None 時只看距離、波動與過去命中率。"""
    mode, kind, out = (ctx["mode"] if ctx else "none"), "IX" if index else "ST", {}
    for k in KEYS:
        sg = 1 if k[0] == "R" else -1
        d = abs(levels[k] / base - 1) / inp["rg"]
        f = min(.95, max(.05, rates[k] / 100))
        x = {"d": math.log(min(5, max(.02, d))), "d2": min(5, d), "f": math.log(f / (1 - f)), "r1": min(2, max(-2, inp["r1"])) * sg}
        if ctx:
            m = min(3, max(-3, ctx["mu"] * b * sg / inp["rg"]))
            x |= {"m": m, "md": m * x["d2"], "am": min(3, abs(ctx["mu"]) / inp["rg"])}
        out[k] = 100 * _sig(_lin(f"{mode}|{kind}|{k}", x))
    out["R2"], out["S2"] = min(out["R1"], out["R2"]), min(out["S1"], out["S2"])
    return out


def stock_up(ctx, inp, b) -> float:
    c = lambda v, n: min(n, max(-n, v))
    return 100 * _sig(_lin(f"{ctx['mode']}|UP", {"m": c(ctx["mu"] * b / inp["rg"], 3), "mu": c(ctx["mu"] / inp["rg"], 3), "r1": c(inp["r1"], 2)}))


def attach(res: dict | None, ctx: dict | None, day=None) -> dict | None:
    """把機率寫進 daily_levels 的結果；目標日不同、沒有高低差或資料不足時不動原本的歷史比例。"""
    inp = (res or {}).get("model_in")
    if not inp or res["flat"]:
        return res
    target = res["day"]["date"] if res["target_day"] == "今日" and res.get("day") else day
    use = ctx if ctx and target and ctx["target"] == target else None
    b = 1.0 if res["index"] else beta(inp["dates"], inp["close"], use["mkt"]) if use else 1.0
    return res | {"hist_rates": res["rates"], "prob_mode": use["mode"] if use else "none", "prob_final": use["final"] if use else True,
                  "rates": res["rates"] | probs(res["levels"], res["prev_close"], res["rates"], inp, ctx=use, index=res["index"], b=b),
                  "up": None if not use else 100 * use["p_up"] if res["index"] else stock_up(use, inp, b)}


# ---------------- 畫面 ----------------
NAMES = (("night", "台指夜盤"), ("soxx", "費半"), ("ndx", "那斯達克"), ("spx", "標普 500"), ("tsm", "台積電 ADR"),
         ("ewt", "台灣 ETF"), ("dvix", "VIX 恐慌"))


def monitor(ctx) -> list[dict]:
    """每個指標目前的漲跌，以及歷史上同樣幅度時大盤的收跌比例。"""
    out = []
    for k, name in NAMES:
        v = ctx["x"].get(k)
        if v is None or not np.isfinite(v):
            continue
        n, down, avg = BUCKETS[k]["rows"][int(np.searchsorted(BUCKETS[k]["cuts"], v, side="right"))]
        out.append({"key": k, "name": name, "value": (math.exp(v) - 1 if k == "dvix" else v) * 100, "n": n, "down": down, "avg": avg,
                    "hit": BUCKETS[k]["hit"]})
    return out


def html(ctx: dict, *, dark: bool = False) -> str:
    ink, sub, card, line = ("#F0F3F6", "#9AA5B4", "#151B23", "#252F3D") if dark else ("#14171A", "#525A65", "#FFFFFF", "#E2E5E9")
    up, dn = ("#F26B7E", "#36C999") if dark else ("#C4243D", "#0C7A59")
    p, v = ctx["p_up"] * 100, VALID[ctx["mode"]]
    color = up if p >= 55 else dn if p <= 45 else ink
    say = "收漲機率較高" if p >= 55 else "收跌機率較高" if p <= 45 else "漲跌機率接近"
    lo, hi = ctx["c68"]
    lo9, hi9 = ctx["c90"]
    pt = lambda r: f"{ctx['base'] * (1 + r):,.0f}"
    rows = "".join(
        f'<tr><th scope="row" style="text-align:left;font-weight:500;padding:6px 2px 6px 0">{escape(r["name"])}</th>'
        f'<td style="text-align:right;color:{up if r["value"] > 0 else dn if r["value"] < 0 else ink}">{r["value"]:+.2f}%</td>'
        f'<td style="text-align:right;padding-left:4px"><b>{r["down"]}%</b></td><td style="text-align:right;color:{sub};padding-left:4px">{r["avg"]:+.2f}%</td>'
        f'<td style="text-align:right;color:{sub};padding-left:4px">{r["n"]}</td></tr>' for r in monitor(ctx))
    state = "" if ctx["final"] else (f'<div style="font-size:13px;margin-top:6px;color:{ink}"><b>⚠️ 暫定值：</b>'
                                    '夜盤或美股還沒收盤，數字會再變；請以台灣時間清晨收盤後為準。</div>')
    return (f'<section aria-label="大盤漲跌機率" style="background:{card};color:{ink};border:1px solid {line};border-radius:12px;padding:14px 16px;'
            f'margin:0 0 10px;font-variant-numeric:tabular-nums"><div style="font-size:13px;color:{sub}">{ctx["target"]:%m/%d} 大盤收盤（對 {ctx["prev"]:%m/%d} 收盤 {ctx["base"]:,.0f}）'
            f'・依 {LABEL[ctx["mode"]]}</div>'
            f'<div style="font-size:26px;font-weight:700;color:{color};line-height:1.3">{say}</div>'
            f'<div style="font-size:16px"><b>收漲 {p:.0f}%</b>　<b>收跌 {100 - p:.0f}%</b></div>'
            f'<div style="font-size:14px;margin-top:4px">預估 {ctx["mu"] * 100:+.2f}%（約 {pt(ctx["mu"])} 點）</div>'
            f'<div style="font-size:13px;color:{sub};margin-top:2px">68% 區間 {pt(lo)}～{pt(hi)}；90% 區間 {pt(lo9)}～{pt(hi9)}</div>{state}'
            f'<div style="overflow-x:auto;margin-top:10px"><table style="border-collapse:collapse;width:100%;font-size:13px;color:inherit">'
            f'<caption style="text-align:left;font-weight:600;padding-bottom:4px">各指標現在的漲跌，和過去同樣幅度時的大盤</caption>'
            f'<tr style="color:{sub};font-size:12px"><th scope="col" style="text-align:left">指標</th><th scope="col" style="text-align:right">漲跌</th>'
            f'<th scope="col" style="text-align:right;padding-left:4px">大盤收跌</th><th scope="col" style="text-align:right;padding-left:4px">平均漲跌</th>'
            f'<th scope="col" style="text-align:right;padding-left:4px">次數</th></tr>{rows}</table></div>'
            f'<div style="font-size:12px;color:{sub};margin-top:8px;line-height:1.55">沒看過的 {v["n"]} 個交易日：方向命中 {v["hit"]}%，90% 區間實際涵蓋 {v["c90"]}%。'
            f'<b style="color:{ink}">影響幾乎都在開盤瞬間反映：開盤後到收盤的方向命中只有 48%，不能拿來當沖或追價。</b>'
            '突發消息不在模型內；進出場仍以個股主結論與主防守價為準，不是買賣建議。</div></section>')


def note(res: dict) -> str:
    """目標價區塊的機率說明。"""
    m = res.get("prob_mode")
    if not m:
        return ""
    src = {"night": "台指夜盤、", "us": "美股收盤、"}.get(m, "")
    return (f"機率依{src}價位距離與近期波動估算" + ("" if res.get("prob_final", True) else "（夜盤或美股未收盤，暫定）")
            + "；在沒看過的資料上驗證過，仍不是保證")
