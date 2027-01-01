"""R14.0：六種經典策略的訊號與回測引擎（純計算；不連網、不讀寫檔案、不接券商）。

- 參數全部是教科書常用值，看回測前就固定，不依結果調整，也不因成績差而拿掉任何一種。
- 只做多、不當沖：收盤出訊號、下一個交易日開盤成交；買進當天不賣，停損從隔天開始生效。
- 漲停鎖死買不到、跌停鎖死賣不掉；手續費、證交稅、滑價都計入。
"""
from __future__ import annotations

import math
from datetime import date

import numpy as np
import pandas as pd

from backtest import compute_mark_to_market_mdd, evaluate_trade_sample_adequacy

REFRESH_REVISION = "11120-r190"

FEE, SLIP, TAX, TAX_ETF = 0.001425, 0.001, 0.003, 0.001
CAPITAL = 1_000_000.0
LIMITS = {
    "risk": 0.01,          # 單筆：打到停損最多虧帳戶的 1%
    "position": 0.10,      # 單檔部位上限 10%
    "group": 0.30,         # 同族群上限 30%
    "exposure": 0.80,      # 總持股上限 80%，至少留 20% 現金
    "slots": 10,           # 最多同時持有 10 檔
    "volume": 0.01,        # 不超過 20 日均量的 1%
    "day": -0.02, "week": -0.05, "month": -0.08,   # 回撤熔斷：暫停新進場（與交易員風控頁同一組門檻）
    "emergency": -0.15,    # 緊急停止：自高點回撤 15% 全部出場，且不自動恢復
}
MIN_BARS = 60
PASS_TRADES = 30

STRATEGIES = {
    "bollinger": dict(name="布林帶反彈", icon="🎯", entry="前一日收在下軌（20 日、2 倍標準差）之下，今日收回下軌之上",
                      exit="收盤回到 20 日中軌", stop="進場價 − 2×ATR(14)"),
    "donchian": dict(name="唐奇安突破", icon="🚀", entry="收盤突破前 20 日最高價",
                     exit="收盤跌破前 10 日最低價", stop="進場價 − 2×ATR(14)"),
    "ema": dict(name="EMA 交叉", icon="✂️", entry="EMA20 由下往上穿越 EMA50",
                exit="EMA20 跌回 EMA50 之下", stop="進場價 − 2×ATR(14)"),
    "trailing": dict(name="移動止損", icon="🪜", entry="收盤由下往上站上 50 日均線",
                     exit="只靠移動停損出場", stop="持有期間最高收盤 − 3×ATR(14)，只上移不下移"),
    "macd": dict(name="MACD 動量", icon="⚡", entry="DIF 在零軸上，柱狀體由負轉正（12, 26, 9）",
                 exit="柱狀體轉負", stop="進場價 − 2×ATR(14)"),
    "gap": dict(name="缺口回補", icon="🕳️", entry="開盤向下跳空 2% 以上、當日未回補，且收紅（收盤高於開盤）",
                exit="回補到缺口上緣（前一日最低價），或持有滿 10 個交易日", stop="跳空當日最低價"),
}


def adjusted(df):
    """還原權息，但同一段除權息期間只用同一個還原係數。

    行情源的還原收盤有極小的位數誤差，逐日相除會讓原本相同的價格變成差 0.00001%，
    「同價」因此被誤判成「突破」或「跳空」，同一段行情每次重算結果都不同。
    真正的除權息至少差 0.01%，遠大於這裡合併的 0.0002%。"""
    if df is None or not len(df) or "Adj Close" not in df.columns:
        return df
    out = df.copy()
    raw = pd.to_numeric(out["Close"], errors="coerce")
    k = (pd.to_numeric(out["Adj Close"], errors="coerce") / raw.where(raw > 0)).to_numpy(dtype=float, copy=True)
    nxt = float("nan")
    for i in range(len(k) - 1, -1, -1):
        if math.isfinite(k[i]) and math.isfinite(nxt) and abs(k[i] / nxt - 1) < 2e-6:
            k[i] = nxt
        elif math.isfinite(k[i]):
            nxt = k[i]
    for x in ("Open", "High", "Low", "Close"):
        out[x] = pd.to_numeric(out[x], errors="coerce") * k
    return out.drop(columns="Adj Close")


def prepare(df) -> pd.DataFrame | None:
    """整理日線：去時區、去重、排序；開高低收任一缺值、非正數或高低不合理的日子剔除。"""
    if df is None or not len(df) or not {"Open", "High", "Low", "Close", "Volume"} <= set(df.columns):
        return None
    out = df[["Open", "High", "Low", "Close", "Volume"]].apply(pd.to_numeric, errors="coerce")
    ix = pd.DatetimeIndex(pd.to_datetime(out.index))
    out.index = (ix.tz_localize(None) if ix.tz is not None else ix).normalize()
    out = out[~out.index.duplicated(keep="last")].sort_index().replace([np.inf, -np.inf], np.nan)
    px = out[["Open", "High", "Low", "Close"]]
    eps = 1 + 1e-6            # 還原股價的浮點誤差
    ok = px.notna().all(axis=1) & (px > 0).all(axis=1) & (out.High * eps >= px.max(axis=1)) & (out.Low <= px.min(axis=1) * eps)
    out = out[ok]
    out["Volume"] = out["Volume"].fillna(0.0)
    return out if len(out) >= MIN_BARS else None


def _ema(s, n):
    return s.ewm(span=n, adjust=False, min_periods=n).mean()


def atr(df, n=14):
    pc = df.Close.shift(1)
    tr = pd.concat([df.High - df.Low, (df.High - pc).abs(), (df.Low - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def signals(df: pd.DataFrame, key: str) -> dict:
    """每日收盤後的進出場訊號；第 t 天只用到第 t 天（含）以前的資料。"""
    c, h, l, o = df.Close, df.High, df.Low, df.Open
    a = atr(df)
    nan = pd.Series(np.nan, index=df.index)
    never = pd.Series(False, index=df.index)
    out = dict(stop_dist=2 * a, stop_at=nan, target=nan, trail=None, max_hold=None, exit=never)
    if key == "bollinger":
        mid, sd = c.rolling(20).mean(), c.rolling(20).std(ddof=0)
        low = mid - 2 * sd
        back = c >= mid * (1 - 1e-9)        # 剛好等於中軌也算回到中軌；平均值的浮點誤差不能決定進出場
        out.update(entry=(c.shift(1) < low.shift(1)) & (c >= low) & ~back, exit=back)
    elif key == "donchian":
        out.update(entry=c > h.rolling(20).max().shift(1), exit=c < l.rolling(10).min().shift(1))
    elif key == "ema":
        f, s = _ema(c, 20), _ema(c, 50)
        out.update(entry=(f > s) & (f.shift(1) <= s.shift(1)), exit=f < s)
    elif key == "trailing":
        m = c.rolling(50).mean()
        out.update(entry=(c > m) & (c.shift(1) <= m.shift(1)), stop_dist=3 * a, trail=3 * a)
    elif key == "macd":
        dif = _ema(c, 12) - _ema(c, 26)
        hist = dif - dif.ewm(span=9, adjust=False, min_periods=9).mean()
        out.update(entry=(dif > 0) & (hist > 0) & (hist.shift(1) <= 0), exit=hist < 0)
    elif key == "gap":
        edge = l.shift(1)
        hit = (o <= c.shift(1) * 0.98) & (o < edge) & (h < edge) & (c > o) & (l < c)
        out.update(entry=hit, stop_at=l.where(hit), target=edge.where(hit), max_hold=10)
    else:
        raise KeyError(key)
    out["entry"] = out["entry"].fillna(False) & a.notna()
    out["exit"] = out["exit"].fillna(False)
    out["atr"] = a
    return out


def _arrays(df, key):
    s = signals(df, key)
    vol20 = df.Volume.rolling(20, min_periods=1).mean()
    arr = {k: (v.to_numpy() if isinstance(v, pd.Series) else v) for k, v in s.items()}
    arr.update(o=df.Open.to_numpy(), h=df.High.to_numpy(), l=df.Low.to_numpy(), c=df.Close.to_numpy(),
               vol20=vol20.to_numpy(), turn=(vol20 * df.Close).to_numpy(), pos={d: i for i, d in enumerate(df.index)})
    return arr


def calendar(frames) -> list[pd.Timestamp]:
    """至少一半股票有成交的日子才算交易日，避免單一股票的錯誤日期。"""
    count: dict = {}
    for f in frames.values():
        for d in f.index:
            count[d] = count.get(d, 0) + 1
    need = max(1, math.ceil(len(frames) * 0.5))
    return sorted(d for d, n in count.items() if n >= need)


def _locked(a, i, up):
    """一價到底的漲停或跌停：買不到、賣不掉。"""
    if i == 0 or a["h"][i] - a["l"][i] > a["c"][i] * 1e-6:
        return False
    chg = a["o"][i] / a["c"][i - 1] - 1
    return chg >= 0.095 if up else chg <= -0.095


_FLOATS = ("cash", "peak", "equity", "week_base", "month_base")
_FLAGS = ("halted", "why", "week_block", "month_block", "paused")


def _plain(v):
    """轉成 JSON 可存的型別；日期存 ISO 字串、缺值存 None。"""
    if isinstance(v, dict):
        return {k: _plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_plain(x) for x in v]
    if isinstance(v, (pd.Timestamp, date)):
        return iso(v)
    if isinstance(v, (bool, str)) or v is None:
        return v
    if isinstance(v, (int, np.integer)):
        return int(v)
    return float(v) if math.isfinite(v) else None


def _nan(v):
    return float("nan") if v is None else v


def _rescale(x: dict, f: float) -> None:
    """還原權息後歷史價格整條平移：持股換到新的價格基準，市值與成本不變。"""
    for k in ("px", "stop", "target", "top", "close", "dist", "stop_at", "entry_px"):
        if k in x:
            x[k] *= f
    x["shares"] = x["shares"] / f


def _pending(events, applied) -> list:
    """還沒處理過的手動停止／恢復。與已處理的紀錄比對共同開頭，其餘都要處理。"""
    rows = [(e["date"], e["action"]) for e in events or []]
    done = [tuple(x) for x in applied]
    k = 0
    while k < min(len(rows), len(done)) and rows[k] == done[k]:
        k += 1
    return rows[k:]


def simulate(frames: dict, key: str, *, start, end=None, meta: dict | None = None, capital: float = CAPITAL,
             events: list | None = None, limits: dict | None = None, state: dict | None = None, block=frozenset()) -> dict:
    """單一策略、單一帳戶、多檔股票。meta：{代號: (名稱, 族群, 是否 ETF)}。
    events：[{"date": "YYYY-MM-DD", "action": "stop" 或 "resume"}]，手動緊急停止，於當天收盤後生效。
    state：上次回傳的 state，從下一個交易日接續；已寫下的成交與淨值不重算。block：只准出場、不准新進場的代號。"""
    lim = {**LIMITS, **(limits or {})}
    meta = meta or {}
    days_all = calendar(frames)
    start = pd.Timestamp(start)
    if state:
        start = max(start, pd.Timestamp(state["last_day"]) + pd.Timedelta(days=1))
    days = [d for d in days_all if d >= start and (end is None or d <= pd.Timestamp(end))]
    before = [d for d in days_all if d < start]
    if state:
        before = [d for d in before if d <= pd.Timestamp(state["last_day"])] or [pd.Timestamp(state["last_day"])]
    data = {s: _arrays(f, key) for s, f in frames.items()}
    none = dict(pos={}, trail=None, exit=None, max_hold=None)      # 今天抓不到日線的持股：保留部位、沿用上次收盤
    applied = [tuple(x) for x in state["applied"]] if state else []
    todo = _pending(events, applied)
    if len(todo) < len(events or []):
        applied = [(e["date"], e["action"]) for e in events][:len(events) - len(todo)]
    elif todo:
        applied = []
    queue = sorted(((pd.Timestamp(d), a) for d, a in todo), key=lambda x: x[0])

    cash, peak, equity = float(capital), float(capital), float(capital)
    pos: dict = {}
    trades, curve, halts, exposure = [], [], [], []
    plan: list = []
    halted, why = False, ""
    week_base = month_base = float(capital)
    week_block = month_block = False         # 觸發後整週／整月都不進場，不因淨值回升提早解除
    last_close: dict = {}
    seen: dict = {}                          # 每檔最後一次有收盤價的日期
    if state:
        cash, peak, equity, week_base, month_base = (float(state[k]) for k in _FLOATS)
        halted, why, week_block, month_block, _ = (state[k] for k in _FLAGS)
        pos = {k: {**p, "day": pd.Timestamp(p["day"]), "target": _nan(p["target"])} for k, p in state["pos"].items()}
        plan = [{**x, "stop_at": _nan(x["stop_at"]), "target": _nan(x["target"])} for x in state["plan"]]
        trades = [{**t, "entry": pd.Timestamp(t["entry"]), "exit": pd.Timestamp(t["exit"])} for t in state["trades"]]
        curve = [(pd.Timestamp(d), v) for d, v in state["curve"]]
        halts = [{**h, "day": pd.Timestamp(h["day"])} for h in state["halts"]]
        exposure = list(state["exposure"])
        for s, (d, c) in state["marks"].items():
            last_close[s], seen[s] = c, pd.Timestamp(d)
            i = data.get(s, none)["pos"].get(seen[s])
            if i is not None and abs(data[s]["c"][i] / c - 1) > 1e-9:
                f = data[s]["c"][i] / c
                last_close[s] = data[s]["c"][i]
                for x in ([pos[s]] if s in pos else []) + [x for x in plan if x["code"] == s]:
                    _rescale(x, f)
    elif before:
        for s, a in data.items():
            i = a["pos"].get(before[-1])
            if i is not None:
                last_close[s], seen[s] = a["c"][i], before[-1]

    def tax(s):
        return TAX_ETF if (meta.get(s) or ("", "", False))[2] else TAX

    def sell(s, price, day, reason):
        nonlocal cash
        p = pos.pop(s)
        px = price * (1 - SLIP)
        got = px * p["shares"] * (1 - FEE - tax(s))
        cash += got
        trades.append(dict(code=s, entry=p["day"], entry_px=p["px"], exit=day, exit_px=px, shares=p["shares"],
                           pnl=got - p["cost"], pct=got / p["cost"] - 1, reason=reason, hold=p["held"]))

    def value(s):
        return pos[s]["shares"] * last_close.get(s, pos[s]["px"])

    def make_plan(day, pause):
        """收盤後排出下一個交易日的買進計畫；成交額大的優先，不看回測成績。"""
        if halted or pause:
            return []
        found = []
        for s, a in data.items():
            i = a["pos"].get(day)
            if i is None or s in pos or s in block or not a["entry"][i]:
                continue
            c = a["c"][i]
            dist = c - a["stop_at"][i] if np.isfinite(a["stop_at"][i]) else a["stop_dist"][i]
            if not np.isfinite(dist) or dist <= 0 or dist >= c:
                continue
            shares = int(min(equity * lim["risk"] / dist, equity * lim["position"] / c, a["vol20"][i] * lim["volume"]))
            if shares >= 1:
                found.append(dict(code=s, close=c, dist=dist, stop_at=a["stop_at"][i], target=a["target"][i],
                                  shares=shares, turn=a["turn"][i]))
        found.sort(key=lambda x: (-x["turn"], x["code"]))
        keep, room = [], lim["slots"] - sum(1 for p in pos.values() if not p["out"])
        total = sum(value(s) for s in pos)
        groups: dict = {}
        for s in pos:
            g = (meta.get(s) or ("", s, False))[1]
            groups[g] = groups.get(g, 0.0) + value(s)
        for x in found:
            g, cost = (meta.get(x["code"]) or ("", x["code"], False))[1], x["shares"] * x["close"]
            if len(keep) >= room:
                break
            if total + cost > equity * lim["exposure"] or groups.get(g, 0.0) + cost > equity * lim["group"]:
                continue
            total += cost
            groups[g] = groups.get(g, 0.0) + cost
            keep.append(x)
        return keep

    def manual(until, day):
        """套用到 until（含）為止的手動停止／恢復；停止時取消買進計畫，持股排入出場。"""
        nonlocal halted, why, peak, plan
        while queue and queue[0][0] <= until:
            when, act = queue.pop(0)
            applied.append((iso(when), act))
            if act == "stop" and not halted:
                halted, why = True, "手動緊急停止"
                halts.append(dict(day=day, label="手動緊急停止：全部出場"))
            elif act == "resume" and halted:
                halted, why, peak = False, "", equity
                halts.append(dict(day=day, label="手動恢復"))
        if halted:
            plan = []
            for p in pos.values():
                p["out"] = p["out"] or "緊急停止"

    if before and not state:
        plan = make_plan(before[-1], False)

    prev_day, pause_day = (before[-1] if before else None), bool(state and state["paused"])
    for d in days:
        if prev_day is not None:
            if d.isocalendar()[:2] != prev_day.isocalendar()[:2]:
                week_base, week_block = equity, False
            if (d.year, d.month) != (prev_day.year, prev_day.month):
                month_base, month_block = equity, False
        manual(d - pd.Timedelta(days=1), d)     # 前一日（含假日）按下的停止，今天開盤前就生效
        # 開盤：先出後進
        for s in [s for s, p in pos.items() if p["out"]]:
            i = data.get(s, none)["pos"].get(d)
            if i is not None and not _locked(data[s], i, up=False):
                sell(s, data[s]["o"][i], d, pos[s]["out"])
        for x in plan:
            s, a = x["code"], data.get(x["code"], none)
            i = a["pos"].get(d)
            if i is None or _locked(a, i, up=True) or s in pos:
                continue
            o = a["o"][i]
            stop = x["stop_at"] if np.isfinite(x["stop_at"]) else o - x["dist"]
            if o <= stop or (np.isfinite(x["target"]) and o >= x["target"]):
                continue                      # 開盤已跌破停損或已到目標，放棄
            px = o * (1 + SLIP)
            # 跳空開高時，用實際價位重算上限，避免超過單檔部位與單筆風險
            shares = int(min(x["shares"], equity * lim["position"] / px, equity * lim["risk"] / max(px - stop, 1e-9), cash / (px * (1 + FEE))))
            if shares < 1:
                continue
            cost = px * shares * (1 + FEE)
            cash -= cost
            pos[s] = dict(shares=shares, px=px, cost=cost, day=d, stop=stop, target=x["target"], top=o, held=0, out="")
        # 盤中：停損優先於目標；買進當天不賣
        for s in list(pos):
            a, p = data.get(s, none), pos[s]
            i = a["pos"].get(d)
            if i is None or p["day"] == d or _locked(a, i, up=False):
                continue
            if a["l"][i] <= p["stop"]:
                sell(s, min(a["o"][i], p["stop"]), d, "移動停損" if a["trail"] is not None else "停損")
            elif np.isfinite(p["target"]) and a["h"][i] >= p["target"]:
                sell(s, max(a["o"][i], p["target"]), d, "缺口回補")
        # 收盤：評價、更新停損、產生出場訊號
        for s, a in data.items():
            i = a["pos"].get(d)
            if i is not None:
                last_close[s], seen[s] = a["c"][i], d
        for s, p in pos.items():
            a = data.get(s, none)
            i = a["pos"].get(d)
            if i is None:
                continue
            p["held"] += 1
            p["top"] = max(p["top"], a["c"][i])
            if a["trail"] is not None and np.isfinite(a["trail"][i]):
                p["stop"] = max(p["stop"], p["top"] - a["trail"][i])
            if not p["out"]:
                if a["exit"][i]:
                    p["out"] = "出場訊號"
                elif a["max_hold"] and p["held"] >= a["max_hold"]:
                    p["out"] = "持有期滿"
        old, equity = equity, cash + sum(value(s) for s in pos)
        peak = max(peak, equity)
        curve.append((d, equity))
        exposure.append(1 - cash / equity if equity > 0 else 0.0)
        # 熔斷與緊急停止
        day_hit = equity / old - 1 <= lim["day"]
        week_hit = not week_block and equity / week_base - 1 <= lim["week"]
        month_hit = not month_block and equity / month_base - 1 <= lim["month"]
        week_block, month_block = week_block or week_hit, month_block or month_hit
        pause_day = bool(day_hit or week_block or month_block)      # 比較結果是 numpy 真假值，不轉換就寫不進 JSON
        if not halted:
            halts += [dict(day=d, label=label) for hit, label in (
                (day_hit, "單日回撤達 2%：隔日不進場"), (week_hit, "單週回撤達 5%：本週不再進場"),
                (month_hit, "單月回撤達 8%：本月不再進場")) if hit]
            if equity / peak - 1 <= lim["emergency"]:
                halted, why = True, "自高點回撤達 15%"
                halts.append(dict(day=d, label="緊急停止：自高點回撤達 15%，全部出場"))
        manual(d, d)
        plan = make_plan(d, pause_day)
        prev_day = d
    keep = set(pos) | {x["code"] for x in plan}
    saved = _plain(dict(last_day=prev_day, cash=cash, peak=peak, equity=equity, week_base=week_base, month_base=month_base,
                        halted=halted, why=why, week_block=week_block, month_block=month_block, paused=pause_day, pos=pos, plan=plan,
                        trades=trades, curve=curve, halts=halts, exposure=exposure, applied=applied,
                        marks={s: (seen[s], last_close[s]) for s in keep if s in seen})) if prev_day is not None else None
    if queue:                                    # 最後一個交易日之後才按的停止，也要擋下計畫
        manual(queue[-1][0], queue[-1][0])
    holdings = [dict(code=s, shares=p["shares"], entry=p["day"], entry_px=p["px"], close=last_close.get(s, p["px"]),
                     stop=p["stop"], target=p["target"], out=p["out"], late=bool(s in seen and prev_day is not None and seen[s] < prev_day), pct=value(s) * (1 - FEE - tax(s)) / p["cost"] - 1)
                for s, p in pos.items()]
    return dict(key=key, equity=pd.Series(dict(curve), dtype=float), trades=trades, holdings=holdings, plan=plan, state=saved,
                halts=halts, halted=halted, why=why, paused=pause_day, cash=cash, capital=float(capital),
                exposure=float(np.mean(exposure)) if exposure else 0.0, last_day=days[-1] if days else prev_day)


def curve_stats(equity: pd.Series, base: float) -> dict:
    """報酬、年化、最大回撤、夏普（無風險利率以 0 計）。"""
    if equity is None or not len(equity) or base <= 0:
        return dict(ret=None, cagr=None, mdd=None, sharpe=None, days=0)
    full = pd.concat([pd.Series([base]), equity.reset_index(drop=True)], ignore_index=True)
    r = full.pct_change().dropna()
    n, total, sd = len(r), full.iloc[-1] / base - 1, r.std(ddof=1) if len(r) > 1 else 0.0
    return dict(ret=total * 100, cagr=((1 + total) ** (252 / n) - 1) * 100 if n >= 60 and total > -1 else None,
                mdd=compute_mark_to_market_mdd(full), sharpe=float(r.mean() / sd * math.sqrt(252)) if sd > 1e-12 else None, days=n)


def segments(equity: pd.Series, base: float) -> list[dict]:
    """依時間切 60／20／20。參數事先固定，三段都沒有拿來調參；分段只看表現穩不穩。"""
    n = len(equity)
    a, b = int(n * .6), int(n * .8)
    out = []
    for name, lo, hi in (("前 60%", 0, a), ("中 20%", a, b), ("後 20%", b, n)):
        part = equity.iloc[lo:hi]
        out.append(dict(name=name, start=part.index[0] if len(part) else None, end=part.index[-1] if len(part) else None,
                        **curve_stats(part, base if lo == 0 else float(equity.iloc[lo - 1]))))
    return out


def trade_stats(trades: list[dict]) -> dict:
    n = len(trades)
    win = [t for t in trades if t["pnl"] > 0]
    gain, loss = sum(t["pnl"] for t in win), -sum(t["pnl"] for t in trades if t["pnl"] <= 0)
    s = evaluate_trade_sample_adequacy(n, len(win))
    return dict(n=n, win=s["win_rate_pct"] if n else None, win_low=s["ci95_low_pct"] if n else None, win_high=s["ci95_high_pct"] if n else None,
                pf=gain / loss if loss > 0 else None, avg=float(np.mean([t["pct"] for t in trades]) * 100) if n else None,
                hold=float(np.mean([t["hold"] for t in trades])) if n else None, thin=n < PASS_TRADES)


def buy_and_hold(frames: dict, start, end=None, *, etf=frozenset(), capital: float = CAPITAL) -> pd.Series:
    """第一天開盤等權買進後不動；含買進成本，期末以可賣出淨值計。"""
    start = pd.Timestamp(start)
    days = [d for d in calendar(frames) if d >= start and (end is None or d <= pd.Timestamp(end))]
    legs = []
    for s, f in frames.items():
        part = f[(f.index >= start) & (f.index <= (days[-1] if days else start))]
        if days and len(part) and part.index[0] <= days[min(4, len(days) - 1)]:
            units = 1 / (part.Open.iloc[0] * (1 + SLIP) * (1 + FEE))
            legs.append((part.Close * units).reindex(days).ffill().bfill() * (1 - SLIP) * (1 - FEE - (TAX_ETF if s in etf else TAX)))
    return sum(legs) / len(legs) * capital if legs else pd.Series(dtype=float)


def verdict(stats: dict, segs: list, t: dict, bench: dict, bench_segs: list, active: bool = True) -> dict:
    """看結果前就訂好的四個條件，全部成立才算通過。active：最後一段有實際持股；整段空手不算贏過 0050。"""
    def gt(a, b):
        return a is not None and b is not None and a > b
    checks = [("全期扣成本後贏過 0050 買進持有", gt(stats["ret"], bench.get("ret"))),
              ("最後 20% 期間也贏過 0050", active and bool(segs and bench_segs) and gt(segs[-1]["ret"], bench_segs[-1]["ret"])),
              ("最大回撤小於 15%", stats["mdd"] is not None and stats["mdd"] < 15),
              (f"交易至少 {PASS_TRADES} 筆", t["n"] >= PASS_TRADES)]
    return dict(ok=all(x for _, x in checks), checks=[dict(text=a, ok=bool(b)) for a, b in checks])


def single(df, key: str) -> dict | None:
    """單檔檢視：每次投入固定金額，看這檔過去每筆進出；不含帳戶層的部位與熔斷限制。"""
    f = prepare(df)
    if f is None:
        return None
    wide = dict(risk=1e9, position=0.95, group=9, exposure=9, slots=1, volume=1e9, day=-9, week=-9, month=-9, emergency=-9)
    begin = max(f.index[-1] - pd.DateOffset(years=2), f.index[min(MIN_BARS, len(f) - 1)])
    r = simulate({"x": f}, key, start=begin, capital=1e9, limits=wide)
    s = signals(f, key)
    r.update(frame=f[f.index >= begin], today=bool(s["entry"].iloc[-1]), stats=trade_stats(r["trades"]))
    return r


def level(df: pd.DataFrame, key: str) -> str:
    """離下一個進場條件還有多遠；只描述現況，不預測。"""
    c, h, l = df.Close, df.High, df.Low
    now = float(c.iloc[-1])

    def gap(x):
        return f"{x:,.2f}（{(x / now - 1) * 100:+.1f}%）"
    if key == "bollinger":
        return f"下軌 {gap(float(c.rolling(20).mean().iloc[-1] - 2 * c.rolling(20).std(ddof=0).iloc[-1]))}"
    if key == "donchian":
        return f"20 日最高 {gap(float(h.iloc[-20:].max()))}"
    if key == "ema":
        f, s = float(_ema(c, 20).iloc[-1]), float(_ema(c, 50).iloc[-1])
        return f"EMA20 {f:,.2f}{'高於' if f > s else '低於'} EMA50 {s:,.2f}"
    if key == "trailing":
        return f"50 日均線 {gap(float(c.rolling(50).mean().iloc[-1]))}"
    if key == "macd":
        dif = _ema(c, 12) - _ema(c, 26)
        hist = dif - dif.ewm(span=9, adjust=False, min_periods=9).mean()
        return f"DIF {'在零軸上' if dif.iloc[-1] > 0 else '在零軸下'}、柱狀體{'為正' if hist.iloc[-1] > 0 else '為負'}"
    o, pc = float(df.Open.iloc[-1]), float(c.iloc[-2])
    return f"今日開盤較昨收 {(o / pc - 1) * 100:+.1f}%（要跳空 −2% 以上）"


STATE = {"entry": "今日符合進場條件", "exit": "出現出場條件", "hold": "條件持續中", "flat": "未符合"}


def status(df) -> dict | None:
    """單檔六策略現況：狀態、離條件多遠、停損參考、這檔 2 年模擬的筆數／勝率／平均每筆。"""
    f = prepare(df)
    if f is None:
        return None
    rows = {}
    for key in STRATEGIES:
        r = single(f, key)
        h = r["holdings"][0] if r["holdings"] else None
        state = ("exit" if h["out"] else "hold") if h else "entry" if r["today"] else "flat"
        x = r["plan"][0] if state == "entry" and r["plan"] else None
        stop = h["stop"] if h else None if x is None else x["stop_at"] if np.isfinite(x["stop_at"]) else x["close"] - x["dist"]
        t = r["stats"]
        rows[key] = _plain(dict(state=state, level=level(f, key), stop=None if stop is None else round(float(stop), 2), since=h["entry"] if h else None,
                                n=t["n"], win=None if t["win"] is None else round(t["win"]), avg=None if t["avg"] is None else round(t["avg"], 1)))
    return dict(day=iso(f.index[-1]), start=iso(max(f.index[-1] - pd.DateOffset(years=2), f.index[min(MIN_BARS, len(f) - 1)])), close=round(float(f.Close.iloc[-1]), 2), rows=rows)


def iso(d) -> str | None:
    return None if d is None or d is pd.NaT else (d if isinstance(d, date) and not isinstance(d, pd.Timestamp) else pd.Timestamp(d).date()).isoformat()
