"""R17.0：微台自動交易模擬的核心引擎。純計算，不連網、不接券商、不送任何真實委託。

- 價格：加權指數 5 分 K 代替微型臺指（期交所歷史分鐘檔需人工驗證，不繞過）。每點 10 元、含手續費、期交稅與滑價。
- 訊號在 K 棒收完才成立，下一根 5 分 K 開盤才成交；不看未來。
- 只做多。口數上限之外，契約總值不得超過帳戶淨值（足額，不放大槓桿）。
- 歷史回測、30 天重播、每日模擬帳戶、盤中暫估都走同一個 simulate()。
"""
from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

REFRESH_REVISION = "11120-r182"
LIVE_ENABLED = False                 # 固定關閉；本專案沒有任何券商連線可以打開
POINT = 10                           # 微型臺指每點 10 元
FEE, TAX, SLIP = 20, 0.00002, 1      # 每口單邊手續費（假設值）、期交稅率、滑價點數
CAPITAL = 1_500_000.0                # 每個策略一個獨立帳戶
MAX_EACH, MAX_ALL, DAY_LOSS = 3, 10, 0.05
BARS = 54                            # 09:00～13:30 共 54 根 5 分 K
FROZEN = "2026-12-26"                # 規則定案日；這天以前的行情都算「設計時看過」

STRATEGIES = {
    "ma10_100": dict(name="均線 10/100", tf=30, icon="①", rule="30 分 K 的 EMA10 在 EMA100 之上且收盤也在 EMA100 之上時進場 1 口，不加碼。", out="EMA10 跌回 EMA100 之下。", adds=1),
    "ma20_60": dict(name="均線 20/60", tf=30, icon="②", rule="30 分 K 的 EMA20 在 EMA60 之上且收盤也在 EMA60 之上時進場；每再漲 1.5 倍 ATR 加 1 口。", out="EMA20 跌回 EMA60 之下。", adds=3),
    "orb60": dict(name="開盤突破 60 分", tf=30, icon="③", rule="10:00 後，30 分 K 收盤站上當天第一小時高點、且在 EMA60 之上時進場；每再漲 1.5 倍 ATR 加 1 口。", out="30 分 K 收盤跌破當天第一小時低點。", adds=3),
    "pullback": dict(name="順勢回檔", tf=15, icon="④", rule="15 分 K 的 EMA30 在 EMA60 之上，回檔碰到 EMA30 後又收在它上面時進場 1 口。", out="15 分 K 收盤跌破 EMA60。", adds=1),
    "channel": dict(name="通道分批", tf=30, icon="⑤", rule="30 分 K 收盤突破前 18 根高點時進場；每再漲 1 倍 ATR 加 1 口，跌破 EMA10 先減 1 口。", out="30 分 K 收盤跌破前 9 根低點。", adds=3),
}
STOP_ATR = 2.0
STEP = {"ma20_60": 1.5, "orb60": 1.5, "channel": 1.0}


# ------------------------------------------------------------ 行情
def clean_days(days) -> list:
    """[[日期, [開,高,低,收]*54]]；整數點位，缺的那根四個值都是 None。日期不遞增、長度或高低關係不符就丟例外。"""
    out, last = [], ""
    for d, v in days:
        if date.fromisoformat(d).isoformat() != d or d <= last or len(v) != BARS * 4:
            raise ValueError("bars")
        for i in range(0, len(v), 4):
            q = v[i:i + 4]
            if q == [None] * 4:
                continue
            if any(type(x) is not int for x in q) or not 0 < q[2] <= min(q[0], q[3]) <= max(q[0], q[3]) <= q[1]:
                raise ValueError("ohlc")
        out.append([d, list(v)])
        last = d
    return out


def frame(days) -> dict:
    a = np.array([[np.nan if x is None else float(x) for x in v] for _, v in days], dtype=float).reshape(-1, 4)
    return dict(dates=[d for d, _ in days], o=a[:, 0], h=a[:, 1], l=a[:, 2], c=a[:, 3], ok=~np.isnan(a[:, 3]))


def bar_time(i: int, end=False) -> str:
    m = 540 + (i % BARS + end) * 5
    return f"{m // 60:02d}:{m % 60:02d}"


def grouped(f: dict, tf: int) -> pd.DataFrame:
    """5 分 K 合成較長週期。整段都缺的不列入；60 分的最後一根是 13:00～13:30。"""
    g = tf // 5
    n = len(f["c"])
    day, k = np.divmod(np.arange(n), BARS)
    x = pd.DataFrame(dict(day=day, slot=k // g, i=np.arange(n), o=f["o"], h=f["h"], l=f["l"], c=f["c"]))
    x["want"] = 1
    q = x[f["ok"]].groupby(["day", "slot"]).agg(o=("o", "first"), h=("h", "max"), l=("l", "min"), c=("c", "last"), have=("want", "size"))
    end = x.groupby(["day", "slot"]).agg(end=("i", "last"), want=("want", "size"))
    q = q.join(end)
    q["full"] = q.have == q.want                 # 中間缺一根的 K 棒不發訊號
    return q.reset_index()


def ema(s, n):
    return s.ewm(span=n, adjust=False, min_periods=n).mean()


def signals(f: dict, key: str, p: dict | None = None) -> dict:
    """{5 分 K 序號: (進場, 出場, 減碼, ATR, 收盤)}；序號是該根較長週期 K 棒收完的位置。"""
    s = {**STRATEGIES.get(key, {}), **(p or {})}
    q = grouped(f, s["tf"])
    prev = q.c.shift()
    tr = pd.concat([q.h - q.l, (q.h - prev).abs(), (q.l - prev).abs()], axis=1).max(axis=1)
    atr = tr.ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    no = pd.Series(False, index=q.index)
    cut = no
    if key in ("ma10_100", "ma20_60", "mine"):
        a, b = {"ma10_100": (10, 100), "ma20_60": (20, 60)}.get(key) or (s["fast"], s["slow"])
        fast, slow = ema(q.c, a), ema(q.c, b)
        go, off = (fast > slow) & (q.c > slow), fast < slow
    elif key == "orb60":
        n = 60 // s["tf"]
        first = q[q.slot < n].groupby("day").agg(hi=("h", "max"), lo=("l", "min"), n=("full", "sum"))
        first = first[first.n == n]                 # 第一小時不完整的日子不進場
        hi, lo = q.day.map(first.hi), q.day.map(first.lo)
        late = q.slot >= n
        go, off = late & (q.c > hi) & (q.c > ema(q.c, 60)), late & (q.c < lo)
    elif key == "pullback":
        a, b = ema(q.c, 30), ema(q.c, 60)
        go, off = (a > b) & (q.l <= a) & (q.c > a), q.c < b
    else:
        go, off = q.c > q.h.rolling(18).max().shift(), q.c < q.l.rolling(9).min().shift()
        cut = q.c < ema(q.c, 10)
    ready = atr.notna() & q.full
    return {int(e): (bool(g and r), bool(x and r), bool(k and r), float(t) if r else 0.0, float(c))
            for e, g, x, k, t, c, r in zip(q.end, go.fillna(False), off.fillna(False), cut.fillna(False), atr, q.c, ready)}


# ------------------------------------------------------------ 送單流程（全部在記憶體內模擬）
class PaperBroker:
    """模擬委託簿。每張單有唯一編號，重送同一編號不會重複下單；沒有任何對外連線。"""

    def __init__(self):
        self.orders, self.seq = {}, {}

    def new_id(self, key):
        self.seq[key] = self.seq.get(key, 0) + 1
        return f"{key}-{self.seq[key]:05d}"

    def submit(self, oid, key, i, side, qty, why, kind="市價"):
        if oid in self.orders:                    # 斷線重送：回傳原本那張
            return self.orders[oid]
        self.orders[oid] = dict(id=oid, k=key, i=i, side=side, q=qty, kind=kind, why=why, st="已送出", at=None, px=None, fee=0)
        return self.orders[oid]

    def fill(self, o, i, px, *, multiplier=1):
        if o["st"] != "已送出":
            raise ValueError("order state")
        fee = cost(px, o["q"]) * multiplier
        commission = FEE * o["q"] * multiplier
        o.update(st="成交", at=i, px=int(px), fee=fee, commission=commission, tax=fee - commission)

    def close(self, o, state, note):
        if o["st"] == "已送出":
            o.update(st=state, why=f'{o["why"]}；{note}')


def cost(px, qty) -> int:
    return int(qty * (FEE + round(px * POINT * TAX)))


def _priority(key):
    return list(STRATEGIES).index(key) if key in STRATEGIES else len(STRATEGIES)


def _execution_order(o):
    # 開盤的市價單先執行，再處理盤中停損。同一階段依策略原始順序分配。
    return o["at"], o["kind"] == "停損", _priority(o["k"])


def reconcile(orders, accounts, *, multiplier=1) -> list[str]:
    """由委託簿重建每筆成交後的狀態。單號含取消與擋下的單，不允許跳號。"""
    try:
        seq = dict.fromkeys(accounts, 0)
        fills_only = []
        for o in orders:
            k = o["k"]
            if k not in accounts:
                return ["未知策略的委託"]
            seq[k] += 1
            if (o["id"] != f"{k}-{seq[k]:05d}" or type(o["side"]) is not int or o["side"] not in (-1, 1)
                    or type(o["q"]) is not int or not 1 <= o["q"] <= MAX_EACH
                    or type(o["i"]) is not int or o["i"] < 0 or o["kind"] not in ("市價", "停損")):
                return [f"{k}：委託編號、方向、時間或口數異常"]
            if o["st"] == "成交":
                if (type(o["at"]) is not int or o["at"] < o["i"] or type(o["px"]) is not int or o["px"] <= 0
                        or type(o["fee"]) is not int or o["fee"] != cost(o["px"], o["q"]) * multiplier
                        or o["commission"] != FEE * o["q"] * multiplier or o["tax"] != o["fee"] - o["commission"]):
                    return [f"{o['id']}：成交時間、價或費用異常"]
                fills_only.append(o)
            elif o["st"] not in ("取消", "已送出", "擋下") or o["at"] is not None or o["px"] is not None or o["fee"] != 0:
                return [f"{o['id']}：委託狀態異常"]

        pos, avg, paid, count = (dict.fromkeys(accounts, 0) for _ in range(4))
        cash = {k: a["capital"] for k, a in accounts.items()}
        for o in sorted(fills_only, key=_execution_order):
            k, qty, px = o["k"], o["side"] * o["q"], o["px"]
            if qty > 0:
                avg[k] = (pos[k] * avg[k] + qty * px) / (pos[k] + qty)
            pos[k] += qty
            if not pos[k]:
                avg[k] = 0
            cash[k] -= qty * px * POINT + o["fee"]
            paid[k] += o["fee"]
            if not 0 <= pos[k] <= MAX_EACH or sum(pos.values()) > MAX_ALL or (qty > 0 and cash[k] < 0):
                return [f"{o['id']}：成交後超出口數或資金限制"]
            row = accounts[k]["journal"][count[k]]
            count[k] += 1
            realized = cash[k] + avg[k] * pos[k] * POINT - accounts[k]["capital"]
            if (row["order"] != o or row["realized"] != realized
                    or (row["pos"], row["avg"], row["cash"], row["paid"]) != (pos[k], avg[k], cash[k], paid[k])):
                return [f"{o['id']}：逐筆對帳不符"]
        for k, a in accounts.items():
            if (seq[k] != a["order_count"] or count[k] != len(a["journal"])
                    or (pos[k], avg[k], cash[k], paid[k]) != (a["pos"], a["avg"], a["cash"], a["paid"])):
                return [f"{k}：委託數、成交數、口數、均價、現金或費用不符"]
    except (KeyError, IndexError, TypeError, ValueError, AttributeError, OverflowError):
        return ["委託簿或帳戶格式錯誤，已停止對帳"]
    return []


def recover(published: list[dict], rerun: list[dict], *, published_days=None, rerun_days=None) -> list[str]:
    """核對已公布的完整交易日（含零成交日）。只有公布日之後才允許新增成交。"""
    try:
        if (published_days is None) != (rerun_days is None):
            return ["交易日清單不完整"]
        if published_days is not None:
            for dates in (published_days, rerun_days):
                if (not isinstance(dates, list) or dates != sorted(set(dates))
                        or any(date.fromisoformat(d).isoformat() != d for d in dates)):
                    return ["交易日重複、順序或格式異常"]
            if published_days != rerun_days[:len(published_days)]:
                return ["已公布的交易日缺漏或變更"]
        for rows, dates in ((published, published_days), (rerun, rerun_days)):
            seen, last = set(), ""
            valid = set(dates) if dates is not None else None
            if not isinstance(rows, list):
                return ["成交清單格式錯誤"]
            for x in rows:
                oid, t = x["id"], x["t"]
                if (not isinstance(oid, str) or not oid or oid in seen or t < last
                        or any(type(x[k]) is not int for k in ("i", "side", "q", "px", "fee"))
                        or x["i"] < 0 or x["side"] not in (-1, 1) or not 1 <= x["q"] <= MAX_EACH
                        or x["px"] <= 0 or x["fee"] != cost(x["px"], x["q"])
                        or not isinstance(x["why"], str) or not oid.startswith(x["k"] + "-")
                        or t != date.fromisoformat(t[:10]).isoformat() + " " + bar_time(x["i"])
                        or (valid is not None and t[:10] not in valid)):
                    return [f"{oid}：成交編號重複、日期或成交內容異常"]
                seen.add(oid)
                last = t
        if published_days is not None:
            cutoff = published_days[-1] if published_days else ""
        else:
            cutoff = published[-1]["t"][:10] if published else ""
        # 同一根 K 棒內的排列順序不是帳務內容；依時間與編號排序後，每個欄位仍須完全相同。
        by_id = lambda x: (x["i"], x["id"])
        published = sorted(published, key=by_id)
        prior = sorted((x for x in rerun if x["t"][:10] <= cutoff), key=by_id)
        if len(prior) != len(published):
            return [f"已公布期間重跑有 {len(prior)} 筆，原有 {len(published)} 筆"]
        for a, b in zip(published, prior):
            if a != b:
                return [f"{a['id']} 和已公布的紀錄不同"]
    except (KeyError, IndexError, TypeError, ValueError, AttributeError, OverflowError):
        return ["成交紀錄格式錯誤，需人工核對"]
    return []


# ------------------------------------------------------------ 模擬
def simulate(f: dict, start: str, end: str | None = None, keys=None, *, capital: float = CAPITAL, stopped=(), custom: dict | None = None,
             scenario: str = "base", halt_at: int | None = None) -> dict:
    """緊急停止日開盤平倉，不送新單。halt_at 是盤中停止：從那一根 5 分 K 起平倉並停用，之前的成交不變。
    預設採原成本與下一根開盤成交。
    cost_x2 將每口費用、依原算法取整的稅及滑價加倍。
    delay_1 將策略委託再延後一根，停損、緊急停止與單日虧損上限照常執行。
    """
    if scenario not in ("base", "cost_x2", "delay_1"):
        raise ValueError("未知壓力測試")
    multiplier = 2 if scenario == "cost_x2" else 1
    slip = SLIP * multiplier
    keys = sorted(keys or STRATEGIES, key=_priority)
    dates = f["dates"]
    days = [n for n, d in enumerate(dates) if d >= start and (end is None or d <= end)]
    sig = {k: signals(f, k, custom if k == "mine" else None) for k in keys}
    adds = {k: (custom if k == "mine" else STRATEGIES[k])["adds"] for k in keys}
    atr_n = {k: (custom or {}).get("stop", STOP_ATR) if k == "mine" else STOP_ATR for k in keys}
    step = {k: STEP.get(k, 1.5) for k in keys}
    br = PaperBroker()
    acc = {k: dict(capital=capital, cash=capital, pos=0, avg=0.0, stop=None, last=None, base=capital, blocked=False, equity=[], trips=[], paid=0, journal=[], order_count=0) for k in keys}
    queue = {k: None for k in keys}
    risk_log, total_base, all_block = [], capital * len(keys), False
    mark = None

    def equity(a, px):
        return a["cash"] + a["pos"] * px * POINT

    def settle(k, o, i, px):
        a = acc[k]
        br.fill(o, i, px, multiplier=multiplier)
        a["paid"] += o["fee"]
        a["cash"] -= o["side"] * o["q"] * o["px"] * POINT + o["fee"]
        if o["side"] > 0:
            if a["pos"] == 0:
                a["trip"] = dict(i=i, px=o["px"], pnl=0.0)
            a["avg"] = (a["avg"] * a["pos"] + o["px"] * o["q"]) / (a["pos"] + o["q"])
            a["pos"] += o["q"]
            a["last"] = o["px"]
            new = o["px"] - atr_n[k] * o["atr"]
            a["stop"] = new if a["stop"] is None else max(a["stop"], new)
            a["trip"]["pnl"] -= o["fee"]
        else:
            a["trip"]["pnl"] += (o["px"] - a["avg"]) * o["q"] * POINT - o["fee"]
            a["pos"] -= o["q"]
            if a["pos"] == 0:
                a["trips"].append(dict(a.pop("trip"), out=i, out_px=o["px"], why=o["why"]))
                a.update(avg=0.0, stop=None, last=None)
        a["journal"].append(dict(order=o.copy(), pos=a["pos"], avg=a["avg"], cash=a["cash"], paid=a["paid"],
                                 realized=a["cash"] + a["avg"] * a["pos"] * POINT - a["capital"]))

    def send(k, i, side, qty, why, atr=0.0, kind="市價"):
        o = br.submit(br.new_id(k), k, i, side, qty, why, kind)
        acc[k]["order_count"] += 1
        o["atr"] = atr
        return o

    for n in days:
        halted = dates[n] in stopped or (halt_at is not None and n * BARS > halt_at)
        all_block = False
        for a in acc.values():
            a["blocked"] = False
        for i in range(n * BARS, (n + 1) * BARS):
            if (halted and i % BARS == 0) or i == halt_at:
                halted = True
                for k in keys:
                    if queue[k] and (queue[k]["side"] > 0 or queue[k]["q"] < acc[k]["pos"]
                                     or scenario == "delay_1"):
                        br.close(queue[k], "取消", "緊急停止")
                        queue[k] = None
                    if acc[k]["pos"] and not queue[k]:
                        queue[k] = send(k, i, -1, acc[k]["pos"], "緊急停止")
            if not f["ok"][i]:                     # 斷線：買單取消，平倉單保留到行情恢復
                for k in keys:
                    if queue[k] and queue[k]["side"] > 0:
                        br.close(queue[k], "取消", "行情中斷")
                        queue[k] = None
                continue
            o_, l_, c_ = f["o"][i], f["l"][i], f["c"][i]
            # 開盤只看開盤價。任何策略都不能拿到同一根盤中停損才會釋出的額度。
            for k in keys:
                a, q = acc[k], queue[k]
                if not q:
                    continue
                if scenario == "delay_1" and q["why"] not in ("緊急停止", "單日虧損上限") and i < q["i"] + 2:
                    continue
                queue[k] = None
                if q["side"] > 0:
                    px = int(o_) + slip
                    room = min(MAX_EACH - a["pos"], MAX_ALL - sum(x["pos"] for x in acc.values()))
                    if a["stop"] is not None and o_ <= a["stop"]:
                        br.close(q, "取消", "開盤已碰到停損")
                    elif room < q["q"]:
                        br.close(q, "擋下", "合計口數已達上限")
                    elif q["q"] * px * POINT + cost(px, q["q"]) * multiplier > a["cash"]:
                        br.close(q, "擋下", "契約總值會超過帳戶淨值")
                    else:
                        settle(k, q, i, px)
                else:
                    settle(k, q, i, max(1, int(o_) - slip))
            for k in keys:
                a = acc[k]
                if a["pos"] and a["stop"] is not None and l_ <= a["stop"]:
                    if queue[k]:
                        br.close(queue[k], "取消", "已觸發停損")
                        queue[k] = None
                    settle(k, send(k, i, -1, a["pos"], "碰到停損", kind="停損"), i, max(1, int(min(o_, a["stop"])) - slip))
            mark = c_
            # 單日虧損：單一策略與全部合計各看一次，達 5% 就平倉並停到隔天
            tot = sum(equity(a, c_) for a in acc.values())
            if not all_block and tot <= total_base * (1 - DAY_LOSS):
                all_block = True
                risk_log.append(dict(i=i, k="全部", why=f"合計單日虧損達 {DAY_LOSS:.0%}"))
            for k in keys:
                a = acc[k]
                hit = equity(a, c_) <= a["base"] * (1 - DAY_LOSS)
                if hit and not a["blocked"]:
                    risk_log.append(dict(i=i, k=k, why=f"單日虧損達 {DAY_LOSS:.0%}"))
                if (hit or all_block) and not a["blocked"]:
                    a["blocked"] = True
                    if queue[k]:
                        br.close(queue[k], "取消", "單日虧損上限")
                        queue[k] = None
                    if a["pos"]:
                        queue[k] = send(k, i, -1, a["pos"], "單日虧損上限")
                s = sig[k].get(i)
                if s is None or queue[k]:
                    continue
                go, off, cut, atr, close = s
                if a["pos"] and off:
                    queue[k] = send(k, i, -1, a["pos"], "出場條件")
                elif a["pos"] > 1 and cut:
                    queue[k] = send(k, i, -1, 1, "減碼")
                elif halted or a["blocked"] or off or atr <= 0:
                    continue
                elif a["pos"] == 0 and go:
                    queue[k] = send(k, i, 1, 1, "進場", atr)
                elif 0 < a["pos"] < min(adds[k], MAX_EACH) and close >= a["last"] + step[k] * atr:
                    queue[k] = send(k, i, 1, 1, "加碼", atr)
        for a in acc.values():
            a["base"] = equity(a, mark) if mark else a["capital"]
            a["equity"].append(a["base"])
        total_base = sum(a["base"] for a in acc.values())
    orders = list(br.orders.values())
    return dict(days=[dates[n] for n in days], accounts=acc, orders=orders, risk=risk_log, pending={k: v for k, v in queue.items() if v}, mark=mark, issues=reconcile(orders, acc, multiplier=multiplier))


def when(f, i, end=False) -> str:
    return f"{f['dates'][i // BARS]} {bar_time(i, end)}"


def fills(f, r) -> list[dict]:
    got = [o for o in r["orders"] if o["st"] == "成交"]
    return [dict(id=o["id"], k=o["k"], t=when(f, o["at"]), i=o["at"], side=o["side"], q=o["q"], px=o["px"], fee=o["fee"], why=o["why"].split("；")[0]) for o in sorted(got, key=_execution_order)]


def stats(a: dict) -> dict:
    e = np.array([a["capital"], *a["equity"]], dtype=float)
    peak = np.maximum.accumulate(e)
    pnl = [t["pnl"] for t in a["trips"]]
    win, loss = sum(p for p in pnl if p > 0), -sum(p for p in pnl if p < 0)
    return dict(ret=float((e[-1] / a["capital"] - 1) * 100), pnl=float(e[-1] - a["capital"]), mdd=float(((e / peak) - 1).min() * -100), n=len(pnl),
                win=float(sum(p > 0 for p in pnl) / len(pnl) * 100) if pnl else None, pf=float(win / loss) if loss else None, avg=float(np.mean(pnl)) if pnl else None)


def segments(a: dict, days: list[str]) -> list[dict]:
    """前 60%、中 20%、後 20%，依時間切開。"""
    e = [a["capital"], *a["equity"]]
    n = len(days)
    cuts = [0, int(n * .6), int(n * .8), n]
    return [dict(name=nm, start=days[x], end=days[y - 1], pnl=float(e[y] - e[x]), ret=float((e[y] / e[x] - 1) * 100)) for nm, x, y in zip(("前 60%", "中間 20%", "最後 20%"), cuts, cuts[1:]) if y > x]


def hold(f: dict, days: list[str], qty=MAX_EACH, capital=CAPITAL) -> dict:
    """對照組：第一天開盤買進同樣的最大口數，一直抱到最後。"""
    a, b = f["dates"].index(days[0]), f["dates"].index(days[-1])
    o = f["o"][a * BARS:(b + 1) * BARS]
    c = f["c"][a * BARS:(b + 1) * BARS]
    p0, p1 = o[~np.isnan(o)][0], c[~np.isnan(c)][-1]
    pnl = (p1 - p0) * qty * POINT - cost(p0, qty) - cost(p1, qty)
    return dict(pnl=float(pnl), ret=float(pnl / capital * 100))


def gates(st: dict, segs: list, bench: dict, live_days: int, clean_run: int) -> list[dict]:
    """上線關卡：全部過了也不會自動開啟，本站沒有真實下單功能。"""
    last = segs[-1]["ret"] if len(segs) == 3 else None
    return [
        dict(ok=st["n"] >= 30, text=f"完整交易至少 30 筆（目前 {st['n']}）"),
        dict(ok=last is not None and last > 0, text=f"最後 20% 扣成本後仍賺錢（{'★待核對' if last is None else f'{last:+.1f}%'}）"),
        dict(ok=st["pnl"] > bench["pnl"], text=f"贏過一直抱 {MAX_EACH} 口（{st['pnl']:+,.0f} 對 {bench['pnl']:+,.0f} 元）"),
        dict(ok=st["mdd"] <= 15, text=f"最大回撤不超過 15%（{st['mdd']:.1f}%）"),
        dict(ok=live_days >= 60, text=f"用沒看過的新行情模擬滿 60 個交易日（目前 {live_days}）"),
        dict(ok=clean_run >= 20, text=f"連續 20 個交易日對帳無誤（目前 {clean_run}）"),
    ]
