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

REFRESH_REVISION = "11120-r170"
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
        date.fromisoformat(d)
        if d <= last or len(v) != BARS * 4:
            raise ValueError("bars")
        for i in range(0, len(v), 4):
            q = v[i:i + 4]
            if q == [None] * 4:
                continue
            if None in q or not 0 < q[2] <= min(q[0], q[3]) <= max(q[0], q[3]) <= q[1]:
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
    return {int(e): (bool(g and r), bool(x and r), bool(k and r), float(t) if t == t else 0.0, float(c))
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

    def fill(self, o, i, px):
        if o["st"] != "已送出":
            raise ValueError("order state")
        o.update(st="成交", at=i, px=int(px), fee=cost(px, o["q"]))

    def close(self, o, state, note):
        if o["st"] == "已送出":
            o.update(st=state, why=f'{o["why"]}；{note}')


def cost(px, qty) -> int:
    return int(qty * (FEE + round(px * POINT * TAX)))


def reconcile(orders, accounts) -> list[str]:
    """用成交單重算每個帳戶的口數與現金，和帳上比對；不一致就列出來。"""
    bad = []
    for key, a in accounts.items():
        pos, cash = 0, a["capital"]
        for o in orders:
            if o["k"] == key and o["st"] == "成交":
                pos += o["side"] * o["q"]
                cash -= o["side"] * o["q"] * o["px"] * POINT + o["fee"]
        if pos != a["pos"] or abs(cash - a["cash"]) > .5:
            bad.append(f"{key}：帳上 {a['pos']} 口，成交單算出 {pos} 口")
        if not 0 <= pos <= MAX_EACH:
            bad.append(f"{key}：口數 {pos} 超出範圍")
    if sum(a["pos"] for a in accounts.values()) > MAX_ALL:
        bad.append("合計口數超過上限")
    return bad


def recover(published: list[dict], rerun: list[dict]) -> list[str]:
    """斷線或重新啟動後，用同一份行情重跑；已公布的成交必須逐筆相同，否則停下來人工檢查。"""
    if len(rerun) < len(published):
        return [f"重跑只有 {len(rerun)} 筆，已公布 {len(published)} 筆"]
    for a, b in zip(published, rerun):
        if any(a[c] != b[c] for c in ("id", "side", "q", "px", "t")):
            return [f"{a['id']} 和已公布的紀錄不同"]
    return []


# ------------------------------------------------------------ 模擬
def simulate(f: dict, start: str, end: str | None = None, keys=None, *, capital: float = CAPITAL, stopped=(), custom: dict | None = None) -> dict:
    """stopped：緊急停止的日期集合；那幾天開盤就全部平倉，不送新單。"""
    keys = list(keys or STRATEGIES)
    dates = f["dates"]
    days = [n for n, d in enumerate(dates) if d >= start and (end is None or d <= end)]
    sig = {k: signals(f, k, custom if k == "mine" else None) for k in keys}
    adds = {k: (custom if k == "mine" else STRATEGIES[k])["adds"] for k in keys}
    atr_n = {k: (custom or {}).get("stop", STOP_ATR) if k == "mine" else STOP_ATR for k in keys}
    step = {k: STEP.get(k, 1.5) for k in keys}
    br = PaperBroker()
    acc = {k: dict(capital=capital, cash=capital, pos=0, avg=0.0, stop=None, last=None, base=capital, blocked=False, equity=[], trips=[], paid=0.0) for k in keys}
    queue = {k: None for k in keys}
    risk_log, total_base, all_block = [], capital * len(keys), False
    mark = None

    def equity(a, px):
        return a["cash"] + a["pos"] * px * POINT

    def settle(k, o, i, px):
        a = acc[k]
        br.fill(o, i, px)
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

    def send(k, i, side, qty, why, atr=0.0, kind="市價"):
        o = br.submit(br.new_id(k), k, i, side, qty, why, kind)
        o["atr"] = atr
        return o

    for n in days:
        halted = dates[n] in stopped
        all_block = False
        for a in acc.values():
            a["blocked"] = False
        for i in range(n * BARS, (n + 1) * BARS):
            if halted and i % BARS == 0:
                for k in keys:
                    if queue[k] and queue[k]["side"] > 0:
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
            for k in keys:
                a, q = acc[k], queue[k]
                if q:
                    queue[k] = None
                    if q["side"] > 0:
                        px = int(o_) + SLIP
                        room = min(MAX_EACH - a["pos"], MAX_ALL - sum(x["pos"] for x in acc.values()))
                        if room < q["q"]:
                            br.close(q, "擋下", "合計口數已達上限")
                        elif (a["pos"] + q["q"]) * px * POINT > equity(a, px):
                            br.close(q, "擋下", "契約總值會超過帳戶淨值")
                        else:
                            settle(k, q, i, px)
                    else:
                        settle(k, q, i, max(1, int(o_) - SLIP))
                if a["pos"] and a["stop"] is not None and l_ <= a["stop"]:
                    settle(k, send(k, i, -1, a["pos"], "碰到停損", kind="停損"), i, max(1, int(min(o_, a["stop"])) - SLIP))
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
    return dict(days=[dates[n] for n in days], accounts=acc, orders=orders, risk=risk_log, pending={k: v for k, v in queue.items() if v}, mark=mark, issues=reconcile(orders, acc))


def when(f, i, end=False) -> str:
    return f"{f['dates'][i // BARS]} {bar_time(i, end)}"


def fills(f, r) -> list[dict]:
    got = [o for o in r["orders"] if o["st"] == "成交"]
    return [dict(id=o["id"], k=o["k"], t=when(f, o["at"]), i=o["at"], side=o["side"], q=o["q"], px=o["px"], fee=o["fee"], why=o["why"].split("；")[0]) for o in sorted(got, key=lambda o: (o["at"], list(STRATEGIES).index(o["k"]) if o["k"] in STRATEGIES else 9))]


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
