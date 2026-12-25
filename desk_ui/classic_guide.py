"""R14.3：六種經典策略的白話解說與示意圖。

示意圖是人工設定的走勢，但進出場、停損與報酬全部由 classic.py 的正式規則算出，不另外手寫，避免圖文與實際規則不一致。
"""
from __future__ import annotations

from functools import lru_cache
from html import escape

import numpy as np
import pandas as pd

from . import classic

REFRESH_REVISION = "11120-r160"

# kind：順勢＝等漲勢成形才跟；逆勢＝等跌多了賭反彈
GUIDE = {
    "bollinger": dict(
        kind="逆勢", one="跌得太急，等它自己站回來，賺一小段反彈。",
        idea="股價多數時間在平均值附近來回。把 20 日均線當中心，上下各拉開 2 倍標準差（近 20 天的波動大小），就是布林帶。收盤掉到下軌之外，代表相對最近 20 天跌得特別急；重新站回下軌，表示賣壓可能暫時緩了。",
        read=[("下軌", "20 日均線減 2 倍標準差。波動越大，帶子越寬、下軌越遠。"), ("中軌", "就是月線（20 日均線），也是這個策略的出場目標。")],
        good="區間整理、沒有明確方向，跌深後常常彈回均線的股票。",
        bad="持續下跌的空頭。股價可以貼著下軌一路往下，每次「反彈」都只是中途休息。",
        myth="「跌破下軌就是便宜」是誤會。下軌會跟著股價一起往下移，跌破只代表跌得快，不代表已經跌完。所以規則要等「站回」才算，不在跌破當天接。"),
    "donchian": dict(
        kind="順勢", one="創 20 天新高就跟，跌破 10 天新低就走。",
        idea="唐奇安通道只看一件事：過去一段時間的最高與最低價。收盤超過前 20 天的最高價，表示這 20 天買進的人幾乎都賺錢，上方暫時沒有套牢賣壓，漲勢可能延續。",
        read=[("20 日高點", "前 20 個交易日的最高價，不含今天。這是進場門檻。"), ("10 日低點", "前 10 個交易日的最低價，不含今天。收盤跌破就出場。")],
        good="有題材或業績推動、會走一大段的趨勢行情。",
        bad="上下震盪的盤整。常常剛突破就拉回，連續被停損好幾次，俗稱假突破。",
        myth="「創新高太貴不能買」與「突破一定會漲」都不對。突破策略多數交易是小賠，靠少數抓到大波段的那幾筆補回來；抓不到，整體就是虧損。"),
    "ema": dict(
        kind="順勢", one="短期平均成本超過中期，才承認趨勢轉強。",
        idea="EMA 是指數移動平均線，越近的價格占比越重。EMA20 代表近一個月的平均成本，EMA50 代表近兩個多月。短線由下往上穿過長線，表示最近買的人願意出更高的價格，趨勢可能由弱轉強。",
        read=[("EMA20", "反應較快的短線。"), ("EMA50", "反應較慢的長線。EMA20 由下往上穿過它，俗稱黃金交叉；反過來叫死亡交叉。")],
        good="緩慢而長的上升趨勢，抱得住就能吃到中間一大段。",
        bad="盤整時兩條線反覆交叉，來回停損。急漲急跌時也來不及反應。",
        myth="「黃金交叉就是起漲點」是誤會。均線是用過去的價格算的，交叉時股價通常已經漲了一段，出場時也已經從高點跌了一段。它換到的是方向比較明確，代價是晚進晚出。"),
    "trailing": dict(
        kind="順勢", one="不猜高點，讓停損價跟著股價往上爬。",
        idea="重點不在怎麼買，而在怎麼賣。本站用「收盤站上 50 日均線」當進場條件，之後只靠一條會往上移的停損線：持有期間最高收盤減 3 倍 ATR。股價創新高，停損跟著上移；股價回檔，停損不動；碰到就出場。",
        read=[("ATR(14)", "近 14 天平均每天的波動幅度。用 3 倍，是為了不被日常晃動洗出場。"), ("移動停損", "只會往上，不會往下。漲得夠多之後，停損會高於進場價，等於先鎖住一部分獲利。")],
        good="走勢平順、一路墊高的多頭股。",
        bad="一天就大漲大跌的股票，容易在回檔時被洗出場，接著又漲上去。",
        myth="「設了移動停損就一定賺」是誤會。剛進場時停損仍在成本之下，走錯照樣會賠；隔天直接跳空跌破時，也只能用更低的開盤價賣出。"),
    "macd": dict(
        kind="順勢", one="漲勢中途喘口氣，重新加速時跟上。",
        idea="MACD 比較兩條均線的距離。DIF 是 12 日 EMA 減 26 日 EMA，大於零代表中期偏多。再把 DIF 和它自己的 9 日平均相減，就是柱狀體：由負轉正，表示上漲力道重新變強。兩個條件都成立才進場，避免在下跌趨勢裡搶反彈。",
        read=[("DIF 在零軸上", "短期平均成本高於中期，大方向偏多。"), ("柱狀體", "由負轉正是力道轉強，由正轉負是力道轉弱。轉負就出場，不等股價跌破什麼價位。")],
        good="多頭趨勢中，漲一段、休息、再漲的股票。",
        bad="沒有方向的盤整。柱狀體在零附近來回翻，交易次數多，手續費和小虧會累積。",
        myth="「柱狀體變長就會繼續漲」是誤會。它描述的是最近的力道，不預測明天；柱狀體也常在股價還創新高時就先縮短。"),
    "gap": dict(
        kind="逆勢", one="開盤被嚇跌、當天又有人買回來，賭它補回缺口。",
        idea="缺口是兩天之間沒有成交的價格區間。今天開盤比昨天收盤低 2% 以上，盤中最高價又沒碰到昨天的最低價，就留下一個向下缺口。如果當天收紅（收盤高於開盤），表示低檔有人承接，股價可能往上把缺口補起來。",
        read=[("缺口上緣", "前一天的最低價，也是出場目標。"), ("跳空日低點", "停損價。跌破它，代表承接的人也認輸了。"), ("10 天期限", "補不回來就不等了，持有滿 10 個交易日出場。")],
        good="因大盤或短期情緒被錯殺，本身沒有壞消息的股票。",
        bad="公司真的出事：財報差、掉單、被調降。這種缺口可能很久都補不回來。",
        myth="「缺口必補」是誤會。有些缺口隔天就補，有些幾年都沒補；而且補之前可能先跌更多，所以停損和期限都要先設好。"),
}

# 示意走勢：（第幾天, 收盤價）折線，前段是讓均線成形的暖身
_PATHS = {
    "bollinger": [(0, 100), (60, 101), (77, 101), (82, 90), (83, 89.5), (84, 92.5), (93, 99.5), (104, 101)],
    "donchian": [(0, 96), (60, 99), (78, 99), (84, 106), (100, 126), (108, 116), (114, 113)],
    "ema": [(0, 118), (66, 100), (74, 100), (90, 114), (122, 150), (134, 144), (160, 122)],
    "trailing": [(0, 112), (60, 100), (72, 99), (80, 107), (102, 130), (108, 117), (114, 113)],
    "macd": [(0, 90), (62, 100), (74, 110), (84, 107), (90, 112), (100, 124), (108, 122), (114, 120)],
    "gap": [(0, 100), (60, 103), (78, 102), (79, 97), (81, 96.8), (84, 101), (92, 103)],
}


@lru_cache(maxsize=None)
def _frame(key: str) -> pd.DataFrame:
    pts = _PATHS[key]
    n = pts[-1][0] + 1
    c = np.interp(np.arange(n), *zip(*pts)) + .55 * np.sin(np.arange(n) * 2.1) + .3 * np.cos(np.arange(n) * 3.7)
    o = np.r_[c[0], c[:-1]] + .15 * np.sin(np.arange(n) * 1.3)
    if key == "gap":
        o[79] = c[79] - .9          # 向下跳空後收紅
    h, l = np.maximum(o, c) + .45, np.minimum(o, c) - .45
    return pd.DataFrame(dict(Open=o, High=h, Low=l, Close=c, Volume=5e6), index=pd.bdate_range("2024-01-01", periods=n))


@lru_cache(maxsize=None)
def example(key: str) -> dict:
    """用正式規則跑示意走勢，回傳最後一筆完整交易與它的位置。"""
    f = _frame(key)
    r = classic.single(f, key)
    t = r["trades"][-1]
    a, b = f.index.get_loc(t["entry"]), f.index.get_loc(t["exit"])
    s = classic.signals(f, key)
    dist = f.Close.iloc[a - 1] - s["stop_at"].iloc[a - 1] if np.isfinite(s["stop_at"].iloc[a - 1]) else s["stop_dist"].iloc[a - 1]
    first = float(s["stop_at"].iloc[a - 1]) if np.isfinite(s["stop_at"].iloc[a - 1]) else float(f.Open.iloc[a] - dist)
    stops = [first]
    for i in range(a, b):            # 移動停損：收盤後才上移，隔天生效
        nxt = stops[-1]
        if s["trail"] is not None:
            nxt = max(nxt, max(float(f.Open.iloc[a]), float(f.Close.iloc[a:i + 1].max())) - float(s["trail"].iloc[i]))
        stops.append(nxt)
    return dict(frame=f, a=a, b=b, trade=t, stops=stops, target=float(s["target"].iloc[a - 1]))


def _lines(key: str, f) -> list[tuple]:
    c = f.Close
    ma = c.rolling(20).mean()
    return {"bollinger": [("中軌（月線）", ma, 1), ("下軌", ma - 2 * c.rolling(20).std(ddof=0), 2)],
            "donchian": [("前 20 日高點", f.High.rolling(20).max().shift(1), 1), ("前 10 日低點", f.Low.rolling(10).min().shift(1), 2)],
            "ema": [("EMA20", classic._ema(c, 20), 1), ("EMA50", classic._ema(c, 50), 2)],
            "trailing": [("50 日均線", c.rolling(50).mean(), 1)], "macd": [], "gap": []}[key]


def chart(key: str) -> str:
    """K 線示意圖（紅漲綠跌）＋進出場、停損線；顏色取全站色票，深淺色共用。"""
    x = example(key)
    f, a, b, t = x["frame"], x["a"], x["b"], x["trade"]
    lo_i = max(0, a - 14)
    hi_i = min(len(f), max(lo_i + 26, b + 4))
    v = f.iloc[lo_i:hi_i]
    lines = [(n, s.iloc[lo_i:hi_i], k) for n, s, k in _lines(key, f)]
    prices = [v.High.max(), v.Low.min(), *x["stops"], *(q for _, s, _ in lines for q in (s.min(), s.max()))]
    if np.isfinite(x["target"]):
        prices.append(x["target"])
    top, bot = max(prices), min(prices)
    W, H, L, R, T = 400, 230, 6, 50, 26
    low = H + (74 if key == "macd" else 0)
    step = (W - L - R) / len(v)

    def X(i):
        return L + (i - lo_i + .5) * step

    def Y(p):
        return T + (top - p) / (top - bot) * (H - T - 30)
    out = []
    for i, r in zip(range(lo_i, hi_i), v.itertuples()):
        col = "var(--qt-up)" if r.Close >= r.Open else "var(--qt-dn)"
        out.append(f'<path d="M{X(i):.1f} {Y(r.High):.1f}V{Y(r.Low):.1f}" stroke="{col}" stroke-width="1.2"/>'
                   f'<rect x="{X(i) - step * .32:.1f}" y="{Y(max(r.Open, r.Close)):.1f}" width="{step * .64:.1f}" height="{max(1.2, abs(Y(r.Open) - Y(r.Close))):.1f}" fill="{col}"/>')
    ink = {1: "var(--qt-accent)", 2: "var(--qt-ink-2)"}
    legend = []
    for name, s, k in lines:
        pts = " ".join(f"{X(lo_i + j):.1f},{Y(p):.1f}" for j, p in enumerate(s) if np.isfinite(p))
        dash = ' stroke-dasharray="6 4"' if k == 2 else ""
        out.append(f'<polyline points="{pts}" fill="none" stroke="{ink[k]}" stroke-width="2"{dash}/>')
        legend.append(f'<span><i style="border-top:2px {"dashed" if k == 2 else "solid"} {ink[k]}"></i>{escape(name)}</span>')
    pts = " ".join(f"{X(a + j):.1f},{Y(p):.1f}" for j, p in enumerate(x["stops"]))
    out.append(f'<polyline points="{pts}" fill="none" stroke="var(--qt-warn)" stroke-width="2.4" stroke-dasharray="2 3"/>')
    legend.append('<span><i style="border-top:3px dotted var(--qt-warn)"></i>停損價</span>')
    if np.isfinite(x["target"]):
        out.append(f'<path d="M{X(a - 2):.1f} {Y(x["target"]):.1f}H{X(b) + step:.1f}" stroke="var(--qt-accent)" stroke-width="2"/>')
        legend.append('<span><i style="border-top:2px solid var(--qt-accent)"></i>缺口上緣（目標）</span>')
    for i, p, word, side in ((a, t["entry_px"], "買", "end"), (b, t["exit_px"], "賣", "start")):
        out.append(f'<path d="M{X(i):.1f} {T - 6}V{H - 26}" stroke="var(--qt-ink-2)" stroke-width="1" stroke-dasharray="3 3"/>'
                   f'<circle cx="{X(i):.1f}" cy="{Y(p):.1f}" r="4.5" fill="var(--qt-surface)" stroke="var(--qt-ink)" stroke-width="2"/>'
                   f'<text x="{X(i):.1f}" y="{T - 10}" text-anchor="{side}" font-size="14" font-weight="700" fill="var(--qt-ink)">{word} {p:.1f}</text>')
    if key == "macd":
        c = f.Close
        dif = classic._ema(c, 12) - classic._ema(c, 26)
        hist = (dif - dif.ewm(span=9, adjust=False, min_periods=9).mean()).iloc[lo_i:hi_i]
        m, mid = float(hist.abs().max()), H + 26
        out.append(f'<path d="M{L} {mid}H{W - R}" stroke="var(--qt-line)"/><text x="{W - R + 6}" y="{mid + 5}" font-size="13" fill="var(--qt-ink-2)">柱狀體</text>')
        for j, q in enumerate(hist):
            y = mid - q / m * 28
            out.append(f'<rect x="{X(lo_i + j) - step * .32:.1f}" y="{min(y, mid):.1f}" width="{step * .64:.1f}" height="{max(1, abs(y - mid)):.1f}" '
                       f'fill="{"var(--qt-up)" if q > 0 else "var(--qt-dn)"}"/>')
    label = f'{classic.STRATEGIES[key]["name"]}示意圖：{t["entry_px"]:.1f} 買進，{t["exit_px"]:.1f} 賣出，原因是{t["reason"]}'
    return (f'<figure class="cg-fig"><svg viewBox="0 0 {W} {low}" role="img" aria-label="{escape(label)}">{"".join(out)}</svg>'
            f'<figcaption>{"".join(legend)}<span>示意走勢，非真實股票</span></figcaption></figure>')


def steps(key: str) -> list[tuple[str, str]]:
    """把示意圖那一筆交易拆成逐步說明；數字全部來自引擎。"""
    x = example(key)
    f, a, b, t = x["frame"], x["a"], x["b"], x["trade"]
    info = classic.STRATEGIES[key]
    out = [("收盤後出現訊號", f'{info["entry"]}。當天收盤 {f.Close.iloc[a - 1]:.1f}，不追，等隔天。'),
           ("隔天開盤買進", f'開盤加上滑價，買在 {t["entry_px"]:.1f}。'),
           ("同時設好停損", f'{info["stop"]}，這筆是 {x["stops"][0]:.1f}，最多約虧 {(1 - x["stops"][0] / t["entry_px"]) * 100:.1f}%（跳空除外）。')]
    if key == "trailing":
        out.append(("停損跟著上移", f'股價創新高，停損從 {x["stops"][0]:.1f} 一路移到 {x["stops"][-1]:.1f}。'))
    how = {"出場訊號": f'{info["exit"]}，隔天開盤', "移動停損": "跌到移動停損價，當天", "停損": "跌到停損價，當天", "缺口回補": "漲到缺口上緣，當天", "持有期滿": "持有滿 10 天，隔天開盤"}[t["reason"]]
    out.append(("出場", f'{how}賣在 {t["exit_px"]:.1f}。持有 {t["hold"]} 個交易日，扣掉手續費與證交稅後 {t["pct"] * 100:+.1f}%。'))
    return out


CSS = """<style>
.cg-fig{margin:8px 0 14px;background:var(--qt-surface);border:1px solid var(--qt-line);border-radius:12px;padding:10px 12px}
.cg-fig svg{display:block;width:100%;height:auto;max-width:620px;margin:0 auto}
.cg-fig figcaption{display:flex;flex-wrap:wrap;gap:4px 16px;font-size:.82rem;color:var(--qt-ink-2);margin-top:6px}
.cg-fig figcaption span{display:inline-flex;align-items:center;gap:6px}.cg-fig figcaption i{width:22px;display:inline-block}
.cg-one{font-size:1.12rem;font-weight:700;line-height:1.5;color:var(--qt-ink);margin:2px 0 6px}
.cg-body{color:var(--qt-ink);line-height:1.75;max-width:46em}
.cg-body h5{margin:14px 0 4px;font-size:1rem;color:var(--qt-ink)}.cg-body p{margin:0 0 6px}
.cg-body ol,.cg-body ul{margin:0 0 6px;padding-left:1.4em}.cg-body li{margin:3px 0}
.cg-two{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:0 24px}
</style>"""


def record(key: str, d: dict | None) -> str:
    """這個策略在本站回測的成績，每天跟著資料更新。"""
    try:
        s = d["strategies"][key]
        st_, t, v = s["stats"], s["trades"], s["verdict"]
        text = (f'近 2 年（{d["window"][0]}～{d["window"][1]}）報酬 {st_["ret"]:+.1f}%，同期 0050 買進持有 {d["bench"]["stats"]["ret"]:+.1f}%；'
                f'最大回撤 {st_["mdd"]:.1f}%，{t["n"]} 筆交易、勝率 {t["win"]:.0f}%、平均持有 {t["hold"]:.0f} 天。')
        stop = next((x["stop"] for x in s.get("starts") or [] if x.get("stop")), None) if s.get("halted") else None
        text += f"{stop} 從高點回撤達 15%，觸發緊急停止，之後都是空手。" if stop else ""
        return text + ("四個驗證條件全部通過。" if v["ok"] else "沒有通過驗證，只適合觀察，不要照著做。")
    except (KeyError, TypeError, ValueError):
        return "★待核對：目前讀不到回測結果。"


def caveat(d, key: str) -> str:
    """示意圖都是走對的例子，要讓讀者知道實際上多常賠錢。"""
    try:
        lose = 100 - float(d["strategies"][key]["trades"]["win"])
        return f"這張圖是走對的樣子。本站 2 年回測裡，這個策略每 100 筆約有 {lose:.0f} 筆是賠的。"
    except (KeyError, TypeError, ValueError):
        return "這張圖是走對的樣子，實際上也常常會賠。"


def html(key: str, d: dict | None) -> str:
    g, info = GUIDE[key], classic.STRATEGIES[key]
    read = "".join(f"<li><b>{escape(a)}</b>：{escape(b)}</li>" for a, b in g["read"])
    todo = "".join(f"<li><b>{escape(a)}</b>：{escape(b)}</li>" for a, b in steps(key))
    return (f'{CSS}<div class="cg-body"><h4 style="margin:6px 0 2px">{escape(info["name"])}（{g["kind"]}策略）</h4><p class="cg-one">{escape(g["one"])}</p>'
            f'<h5>在想什麼</h5><p>{escape(g["idea"])}</p></div>{chart(key)}<div class="cg-body">'
            f'<h5>圖上這筆怎麼做</h5><ol>{todo}</ol><p><b>{escape(caveat(d, key))}</b></p><h5>看懂圖上的線</h5><ul>{read}</ul>'
            f'<div class="cg-two"><div><h5>適合的行情</h5><p>{escape(g["good"])}</p></div><div><h5>容易失靈的行情</h5><p>{escape(g["bad"])}</p></div></div>'
            f'<h5>常見誤會</h5><p>{escape(g["myth"])}</p><h5>在本站的實際成績</h5><p>{escape(record(key, d))}</p></div>')


BASICS = """
**順勢**策略等漲勢成形才買，常見的樣子是賠多次小錢、偶爾賺一次大的，所以勝率低不一定代表差。**逆勢**策略在跌深時買，賺的幅度通常較小，最怕一路跌不停。

**看成績，要一起看這四件事**

1. **有沒有贏過單純抱 0050**：贏不了，就不必多花力氣和手續費。
2. **最大回撤**：從最高點最多跌掉多少。回撤 50%，要再漲 100% 才回得來。
3. **交易筆數**：少於 30 筆，好壞都可能只是運氣。
4. **獲利是否只靠幾筆**：拿掉那幾檔就變虧損，下次很難重來。

**部位怎麼算**：先決定最多願意虧多少，再反推買幾股。例如帳戶 100 萬、單筆最多虧 1%（1 萬元），買進價 100 元、停損 95 元，每股風險 5 元，算出 2,000 股；但單檔上限是 10%（10 萬元），所以只買 1,000 股。兩個數字取小的。

**停損不是保證價**：隔天直接跳空跌破時，只能用更低的開盤價賣出；跌停鎖死時，當天可能賣不掉。
"""
