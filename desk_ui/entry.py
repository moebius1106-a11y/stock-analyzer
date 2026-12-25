"""R9：進場條件檢核。用個股日線逐項判斷，回答「現在處於什麼狀況、是否適合進場」。

整合三個觀念：
- 五個指標要互相確認（EMA 趨勢與回檔支撐、RSI、MACD、成交均價、布林壓縮），單看一個沒有用。
- 拉高不追、等回測確認、先決定防守價（波段版本，不做當沖）。
- K 棒看型態也看位置；別只看一根。

這是條件檢核，不是買賣建議。不做空、不當沖、不使用融資融券槓桿。資料不足的項目標示待核對、不計分。
"""
from __future__ import annotations

import math
from html import escape

import numpy as np
import pandas as pd

REFRESH_REVISION = "11120-r152"

OK, WARN, BAD, INFO, NA = "ok", "warn", "bad", "info", "na"


def _ema(xs, n):
    out, k, prev = [None] * len(xs), 2 / (n + 1), None
    for i, x in enumerate(xs):
        if i + 1 < n:
            continue
        prev = sum(xs[i + 1 - n:i + 1]) / n if prev is None else x * k + prev * (1 - k)
        out[i] = prev
    return out


MAX_STOP_PCT = 0.10   # 主防守價距現價上限；全站只有這一個值


def stop_floor(price: float) -> float:
    """防守價下限（無條件進位到分）。四捨五入會讓低價股的距離略超過 10%。"""
    return math.ceil(price * (1 - MAX_STOP_PCT) * 100 - 1e-6) / 100


def _clean(df):
    """剔除缺值、非有限與不合理的 K 棒；缺值不能進入檢核，否則比較結果會被當成「符合」。"""
    cols = ["open", "high", "low", "close"]
    num = df[cols].apply(pd.to_numeric, errors="coerce")
    ok = np.isfinite(num).all(axis=1) & (num > 0).all(axis=1) & (num["low"] <= num["high"])
    return df[ok.to_numpy()]


def _series(df):
    vol = "volume_lots" if "volume_lots" in df.columns else "volume"
    cols = [list(map(float, df[c])) for c in ("open", "high", "low", "close")]
    v = [0.0 if math.isnan(float(x)) else float(x) for x in df[vol]] if vol in df.columns else [0.0] * len(df)
    return (*cols, v)


# ---------- K 棒（台股：紅漲綠跌） ----------

CANDLES = {
    "marubozu_up": ("光頭光腳紅 K", "幾乎沒有上下影線的長紅，買方全場主導，是最強勢的 K 棒。"),
    "marubozu_dn": ("光頭光腳黑 K", "幾乎沒有影線的長黑，賣方全場主導。"),
    "big_up": ("大陽線", "長紅實體，買方力道強。"),
    "big_dn": ("大陰線", "長黑實體，賣方力道強。"),
    "doji": ("十字線", "開盤與收盤幾乎相同，多空拔河，市場還沒選邊。"),
    "dragonfly": ("蜻蜓十字", "賣方先壓低、買方再拉回，下方有人接（T 字形）。"),
    "gravestone": ("墓碑十字", "買方先推高、賣方再砸回，上方被拒絕。"),
    "hammer": ("鎚子線", "長下影線、小實體在上方。出現在下跌後，代表買方不認帳。"),
    "hanging": ("吊人線", "形狀同鎚子線，但出現在上漲的頂部，代表上方賣壓開始進場。"),
    "inv_hammer": ("倒鎚線", "長上影線、小實體在下方：買方往上推，但被賣方打回。"),
    "spinning": ("紡錘線", "上下都有影線、中間小實體，多空都在猶豫。"),
    "normal": ("一般 K 棒", "沒有明顯型態。"),
}


def classify_candle(o, h, l, c, prior_trend):
    """回傳 (型態代碼, 狀態, 說明)。prior_trend：'up' / 'down' / 'flat'（前五根的方向）。"""
    rng = h - l
    if rng <= 0:
        return "doji", INFO, CANDLES["doji"][1]
    body = abs(c - o)
    up_sh, dn_sh = h - max(o, c), min(o, c) - l
    b, us, ds = body / rng, up_sh / rng, dn_sh / rng
    if b < 0.1:
        if ds > 0.6 and us < 0.1:
            code = "dragonfly"
        elif us > 0.6 and ds < 0.1:
            code = "gravestone"
        else:
            code = "doji"
    elif b >= 0.9:
        code = "marubozu_up" if c > o else "marubozu_dn"
    elif b >= 0.65:
        code = "big_up" if c > o else "big_dn"
    elif b <= 0.35 and ds >= 2 * body / rng and us <= 0.15:
        code = "hanging" if prior_trend == "up" else "hammer"
    elif b <= 0.35 and us >= 2 * body / rng and ds <= 0.15:
        code = "inv_hammer"
    elif b <= 0.35:
        code = "spinning"
    else:
        code = "normal"
    text = CANDLES[code][1]
    state = INFO
    if code in ("marubozu_up", "big_up"):
        state = OK
    elif code in ("marubozu_dn", "big_dn", "hanging"):
        state = BAD if code != "hanging" else WARN
    elif code in ("hammer", "dragonfly") and prior_trend == "down":
        state, text = OK, text + "出現在下跌後，是偏多訊號，仍需下一根收高確認。"
    elif code == "gravestone" and prior_trend == "up":
        state, text = WARN, text + "出現在上漲後，留意頂部訊號。"
    elif code == "inv_hammer" and prior_trend == "down":
        state, text = INFO, text + "出現在下跌後，買方開始試探，需下一根確認。"
    return code, state, text


# ---------- 檢核 ----------

def analyze(df):
    """回傳 {'items': [...], 'verdict': (狀態, 標題, 說明), 'defense': ..., 'score': (符合, 計分項)}。"""
    if df is None or len(df) == 0 or not {"open", "high", "low", "close"} <= set(df.columns):
        return None
    df = _clean(df)
    if len(df) < 30:
        return None
    o, h, l, c, v = _series(df)
    n, px = len(c), c[-1]
    e20, e50, e200 = _ema(c, 20), _ema(c, 50), _ema(c, 200)
    # 日線不足 200 根時，以 120 日 EMA 代替長期趨勢並明確標示；不足 120 根則不判斷趨勢。
    long_n, e_long = (200, e200) if e200[-1] else (120, _ema(c, 120))
    from stock_analysis_v117 import momentum_series
    rsi, _macd, _sig, hist = momentum_series(c)
    tr = [h[0] - l[0]] + [max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1])) for i in range(1, n)]
    atr = sum(tr[-14:]) / min(14, n)
    items = []

    def add(key, name, state, value, explain):
        items.append({"key": key, "name": name, "state": state, "value": value, "explain": explain})

    # 1 趨勢：200 日 EMA（不足時以 120 日 EMA 代替並標示）
    if e_long[-1]:
        d = px / e_long[-1] - 1
        sub = "" if long_n == 200 else f"日線僅 {n} 根，以 120 日 EMA 代替 200 日 EMA。"
        add("trend", "趨勢", OK if d > 0 else BAD, f"{long_n} 日 EMA {e_long[-1]:,.2f}（{d:+.1%}）",
            sub + (f"價格在 {long_n} 日 EMA 之上，代表長期趨勢向上。" if d > 0 else
                   f"價格在 {long_n} 日 EMA 之下，長期趨勢偏空，不適合新增部位。"))
    else:
        add("trend", "趨勢", NA, f"日線僅 {n} 根", "日線不足 120 根，無法判斷長期趨勢，結論不採用趨勢方向。")

    # 2 位置：20 / 50 日 EMA，拉高不追
    if e50[-1]:
        d20 = px / e20[-1] - 1
        far = max(0.08, 3 * atr / px)
        if px < e50[-1]:
            add("position", "位置", WARN, f"跌破 50 日 EMA {e50[-1]:,.2f}",
                "跌破 50 日 EMA，回檔支撐轉弱，先等站回。")
            items[-1]["kind"] = "below50"
        elif d20 > far:
            add("position", "位置", WARN, f"高於 20 日 EMA {d20:+.1%}",
                f"離 20 日 EMA 太遠：拉高不追，等回測 20 日 EMA（約 {e20[-1]:,.2f}）附近再看。")
            items[-1]["kind"] = "stretched"
        else:
            add("position", "位置", OK, f"距 20 日 EMA {d20:+.1%}",
                "在 20／50 日 EMA 支撐附近，位置不追高。")
    else:
        add("position", "位置", NA, "日線不足 50 根", "資料不足。")

    # 3 RSI
    r = rsi[-1]
    if r is None:
        add("rsi", "RSI", NA, "★待核對", "資料不足。")
    elif r >= 70:
        strong = bool(e_long[-1] and px > e_long[-1])
        add("rsi", "RSI", WARN, f"{r:.0f}（超買）",
            "70 以上叫超買。強勢趨勢裡 RSI 可以一直待在 70 以上，不要只因 70 就賣，但也不追高。" if strong else
            "70 以上叫超買，追高風險高。")
    elif r <= 30:
        add("rsi", "RSI", WARN, f"{r:.0f}（超賣）", "30 以下叫超賣，可能反彈，但趨勢還沒確認前不急著接。")
    elif r < 45:
        add("rsi", "RSI", WARN, f"{r:.0f}（偏弱）", "動能偏弱，等回到 50 以上。")
    else:
        add("rsi", "RSI", OK, f"{r:.0f}", "介於 45～70，動能健康、未過熱。")

    # 4 MACD
    if hist[-1] is None:
        add("macd", "MACD", NA, "★待核對", "資料不足。")
    else:
        up = hist[-1] > 0
        k = None
        for i in range(n - 1, 0, -1):
            if hist[i] is None or hist[i - 1] is None:
                break
            if (hist[i] > 0) != (hist[i - 1] > 0):
                k = n - 1 - i
                break
        cross = (f"維持在{'上' if up else '下'}方，資料期間內沒有交叉" if k is None else
                 f"{'往上' if up else '往下'}交叉（{f'{k} 天前' if k else '今天'}）")
        add("macd", "MACD", OK if up else BAD, cross,
            "MACD 線在訊號線之上，動能向上。" if up else "MACD 線在訊號線之下，動能變弱。")

    # 5 成本線：近 20 日量加權均價（成交均價的日線替代）
    if sum(v[-20:]) > 0:
        tp = [(h[i] + l[i] + c[i]) / 3 for i in range(n - 20, n)]
        vw = sum(t * x for t, x in zip(tp, v[-20:])) / sum(v[-20:])
        add("cost", "成本線", OK if px > vw else BAD, f"近 20 日量加權均價 {vw:,.2f}",
            "價格在近 20 日的平均持有成本之上，買方占優。" if px > vw else
            "價格在近 20 日的平均持有成本之下，多數買方套牢，上方有賣壓。")
    else:
        add("cost", "成本線", NA, "缺成交量", "資料不足。")

    # 6 布林壓縮（只提醒，不計分）
    bw = []
    for i in range(19, n):
        win = c[i - 19:i + 1]
        m = sum(win) / 20
        sd = math.sqrt(sum((x - m) ** 2 for x in win) / 20)
        bw.append(4 * sd / m if m else 0)
    if len(bw) >= 60:
        recent = bw[-120:]
        pct = sum(1 for x in recent if x <= bw[-1]) / len(recent)
        add("squeeze", "布林通道", INFO, f"寬度位於近 {len(recent)} 日 {pct:.0%}",
            "通道變窄叫壓縮，可能要出現大行情，但方向未定，要等突破方向。" if pct <= 0.2 else
            "通道寬度正常，沒有壓縮訊號。")

    # 7 K 棒型態與位置
    prior = "flat"
    if n >= 7:
        chg = c[-2] / c[-7] - 1
        prior = "up" if chg > 0.03 else "down" if chg < -0.03 else "flat"
    code, cst, ctext = classify_candle(o[-1], h[-1], l[-1], c[-1], prior)
    ctx = ""
    try:  # R11：補上結構與圖表型態的白話（不改變計分）
        from desk_ui import kbar as _kbar
        kb = _kbar.analyze([dict(open=o[i], high=h[i], low=l[i], close=c[i], volume=v[i], date=str(i))
                            for i in range(max(0, n - 120), n)])
        if kb.get("ok"):
            ctx = kb["summary"]["lines"][1].replace("② 結構（日 K）：", "結構：")
            if kb.get("patterns"):
                p0 = kb["patterns"][0]
                ctx += f"型態：{p0['name']}，頸線 {p0['neck']:,.2f}（{ {'forming': '形成中，等收盤突破', 'broken': '已突破' if p0['tone'] == 'bull' else '已跌破', 'fake': '假突破，不追'}[p0['status']] }）。"
    except Exception:
        ctx = ""
    add("candle", "K 棒", cst, CANDLES[code][0], ctext + "別只看一根，要和前幾根一起看；形態不是進場理由，要等下一根收盤確認。" + ctx)

    # 8 支撐確認：近 20 日低點與測試次數
    lo20 = min(l[-21:-1]) if n > 21 else min(l[:-1])
    hi20 = max(h[-21:-1]) if n > 21 else max(h[:-1])
    zone = lo20 * 1.015
    tests = sum(1 for i in range(max(0, n - 21), n) if l[i] <= zone and c[i] >= lo20)
    if px < lo20:
        add("support", "支撐", BAD, f"跌破近 20 日低點 {lo20:,.2f}", "跌破支撐，價格行為轉弱。")
    elif tests >= 3 and px <= lo20 * 1.06:
        add("support", "支撐", OK, f"{lo20:,.2f} 附近守住 {tests} 次",
            "支撐被測試多次都守住，價格行為確認支撐有效。")
    else:
        add("support", "支撐", INFO, f"支撐 {lo20:,.2f}（{px / lo20 - 1:+.1%}）・壓力 {hi20:,.2f}",
            "距支撐還有距離或測試次數不足，支撐尚未確認。")

    # 防守價：近 10 日大量 K 棒的低點與近 20 日低點，取較高者（移動停損的概念）
    vol20 = sum(v[-20:]) / 20 if sum(v[-20:]) > 0 else 0
    big_lows = [l[i] for i in range(max(0, n - 10), n) if vol20 and v[i] >= 1.5 * vol20 and l[i] < px]
    defense = max([lo20] + big_lows) if lo20 < px else None
    # R11.3：距離上限 10%（與診斷頁 MAX_STOP_PCT 相同）。近 20 日低點太遠時（如急殺後反彈），
    # 防守失去意義，改用現價下 10% 並標示原始低點，全站仍只有這一個數字。
    defense_raw = defense
    if defense:
        defense = max(defense, stop_floor(px))
        defense = defense if defense < px else None
    risk = (px - defense) / px if defense else None

    # 分母固定為有資料的計分項（含「參考」），讓「幾項符合」的意義一致；待核對的項目不計入。
    scored = [it for it in items if it["key"] in ("trend", "position", "rsi", "macd", "cost", "candle", "support")
              and it["state"] in (OK, WARN, BAD, INFO)]
    good = sum(1 for it in scored if it["state"] == OK)
    by = {it["key"]: it["state"] for it in items}
    pos_kind = next((it.get("kind") for it in items if it["key"] == "position"), None)
    trend_up = by.get("trend") == OK
    if by.get("trend") == BAD:
        verdict = (BAD, "趨勢向下：不新增部位",
                   f"價格在 {long_n} 日 EMA 之下。等趨勢翻多再評估，持股者依防守價控管。")
    elif pos_kind == "below50":
        verdict = (WARN, "跌破 50 日 EMA：支撐轉弱，先觀望",
                   f"等站回 50 日 EMA（約 {e50[-1]:,.2f}）並守住，再重新檢核。")
    elif pos_kind == "stretched" or (r is not None and r >= 75):
        lead = "趨勢向上但位置偏高" if trend_up else "位置偏高"
        verdict = (WARN, f"{lead}：拉高不追", f"等回測 20 日 EMA（約 {e20[-1]:,.2f}）並守住，再重新檢核。"
                   if e20[-1] else "等回檔並守住支撐，再重新檢核。")
    elif good >= 5 and trend_up and not any(it["state"] == BAD for it in scored):
        verdict = (OK, "條件多數符合：可依防守價規劃",
                   "指標、支撐與價格行為互相確認。先決定防守價與部位大小，再決定是否進場。")
    else:
        verdict = (WARN, "訊號分歧：先觀望", "指標彼此不一致，單看一個指標沒有用，等更多條件確認。")
    # R11.3：月線閘門。與「診斷」頁同一條規則（收盤低於 20 日均線＝不做多），
    # 避免同一檔一邊「條件多數符合」、一邊「禁止做多」。差距再小也照規則，並寫出差多少。
    ma20 = sum(c[-20:]) / 20 if n >= 20 else None
    if ma20 and px < ma20 and verdict[0] != BAD:
        gap = ma20 - px
        verdict = (WARN, f"低於月線 {gap:,.2f} 元：先等站回",
                   f"收盤 {px:,.2f} 在 20 日均線 {ma20:,.2f} 之下（{px / ma20 - 1:+.2%}）。"
                   "全站規則：月線之下不新增部位，站回月線後再重新檢核。")
    return {"items": items, "verdict": verdict, "defense": defense, "risk": risk, "score": (good, len(scored)),
            "price": px, "candle": code, "ma20": ma20, "defense_raw": defense_raw}


# ---------- 畫面 ----------

def _icon(state, p):
    color = {OK: p["up"], WARN: p["warn"], BAD: p["dn"], INFO: p["acc"], NA: p["mut"]}[state]
    path = {OK: "M4 8.5l3 3 5-6.5", WARN: "M8 4v5M8 11.6v.4", BAD: "M5 5l6 6M11 5l-6 6",
            INFO: "M8 7.5v4M8 4.6v.4", NA: "M5 8h6"}[state]
    return (f'<svg width="20" height="20" viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="7.2" '
            f'fill="{color}" opacity=".16"/><path d="{path}" stroke="{color}" stroke-width="1.9" fill="none" '
            'stroke-linecap="round"/></svg>')


STATE_WORD = {OK: "符合", WARN: "留意", BAD: "不符合", INFO: "參考", NA: "待核對"}


def _pal(dark):
    if dark:
        return {"ink": "#F0F3F6", "sub": "#9AA5B4", "mut": "#8E99A8", "rule": "#252F3D", "card": "#151B23",
                    "up": "#F26B7E", "dn": "#36C999", "warn": "#E8A849", "acc": "#56B4C6"}
    return {"ink": "#14171A", "sub": "#525A65", "mut": "#57606A", "rule": "#E2E5E9", "card": "#FFFFFF",
                "up": "#C8233F", "dn": "#037D58", "warn": "#A15C07", "acc": "#0F5C6E"}


def checklist_html(state, slot, res, *, dark=False):
    """進場條件檢核卡。res 為 analyze() 的結果；None 時顯示資料不足。"""
    from desk_ui import motion
    p = _pal(dark)
    if not res:
        return (f'<div style="border:1px solid {p["rule"]};border-radius:12px;padding:12px 16px;background:{p["card"]};color:{p["mut"]}">'
                '進場條件檢核：日線不足 30 根，★待核對</div>')
    vstate, vtitle, vtext = res["verdict"]
    vcol = {OK: p["up"], WARN: p["warn"], BAD: p["dn"]}[vstate]
    good, total = res["score"]
    _, phase = motion.step(state, slot, (vtitle, good, total, round(res["price"], 2)))
    segs = "".join(
        f'<i class="ec-seg lm-in" style="animation-delay:{i * 60}ms;background:'
        f'{({OK: p["up"], WARN: p["warn"], BAD: p["dn"], INFO: p["rule"]}[it["state"]])}"></i>'
        for i, it in enumerate(x for x in res["items"] if x["key"] in
                               ("trend", "position", "rsi", "macd", "cost", "candle", "support")
                               and x["state"] in (OK, WARN, BAD, INFO)))
    rows = "".join(
        f'<li class="ec-r ec-{it["state"]}">{_icon(it["state"], p)}<div><div class="ec-h"><b>{escape(it["name"])}</b>'
        f'<span>{escape(STATE_WORD[it["state"]])}</span><em>{escape(it["value"])}</em></div>'
        f'<div class="ec-x">{escape(it["explain"])}</div></div></li>' for it in res["items"])
    if res["defense"]:
        dfn = (f'<div class="ec-def"><b>防守價參考 {res["defense"]:,.2f}</b>'
               f'<span>距現價 {res["risk"]:.1%}。跌破即依紀律離場；部位大小請以「可承受虧損 ÷ 這個距離」計算。'
               '防守價取近 20 日低點與近 10 日大量 K 棒低點中較高者，會隨行情上移。'
               + (f'近 20 日低點 {res["defense_raw"]:,.2f} 距現價超過 10%，改用 10% 上限。'
                  if res.get("defense_raw") and res["defense_raw"] < res["defense"] else '')
               + '</span></div>')
    else:
        dfn = '<div class="ec-def"><span>已跌破近 20 日低點，沒有有效的防守價可參考。</span></div>'
    css = (
        "<style>"
        f".ec{{border:1px solid {p['rule']};border-radius:12px;background:{p['card']};color:{p['ink']};"
        "padding:16px 18px;margin:8px 0 12px;box-shadow:0 1px 2px rgba(20,23,26,.04);font-variant-numeric:tabular-nums}"
        ".ec-top{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:8px 16px}"
        f".ec-v{{font-size:1.18rem;font-weight:700;letter-spacing:-.015em;color:{vcol};display:flex;align-items:center;gap:8px}}"
        f".ec-v i{{width:10px;height:10px;border-radius:50%;background:{vcol};box-shadow:0 0 0 3px {vcol}22}}"
        f".ec-vt{{font-size:.86rem;color:{p['sub']};margin:4px 0 0;line-height:1.55}}"
        f".ec-sc{{text-align:right;font-size:.78rem;color:{p['mut']}}}"
        f".ec-sc b{{font-size:1.35rem;color:{p['ink']};font-family:'JetBrains Mono',ui-monospace,monospace}}"
        ".ec-bar{display:flex;gap:4px;margin:10px 0 4px}.ec-seg{flex:1;height:6px;border-radius:3px}"
        ".ec ul{list-style:none;margin:10px 0 0;padding:0;display:grid;gap:8px}"
        f".ec-r{{display:grid;grid-template-columns:22px 1fr;gap:8px;padding-top:8px;border-top:1px solid {p['rule']}}}"
        ".ec-h{display:flex;flex-wrap:wrap;align-items:baseline;gap:2px 10px;font-size:.9rem}"
        f".ec-h span{{font-size:.74rem;font-weight:700;padding:1px 7px;border-radius:4px;background:{p['rule']}88}}"
        f".ec-ok .ec-h span{{color:{p['up']}}}.ec-warn .ec-h span{{color:{p['warn']}}}.ec-bad .ec-h span{{color:{p['dn']}}}"
        f".ec-info .ec-h span{{color:{p['acc']}}}.ec-na .ec-h span{{color:{p['mut']}}}"
        f".ec-h em{{font-style:normal;color:{p['sub']};font-size:.84rem;font-family:'JetBrains Mono',ui-monospace,monospace}}"
        f".ec-x{{font-size:.82rem;color:{p['sub']};line-height:1.55;margin-top:2px}}"
        f".ec-def{{margin-top:12px;padding:10px 12px;border-radius:8px;border:1px dashed {p['rule']};font-size:.84rem;line-height:1.55}}"
        f".ec-def b{{display:block;color:{p['ink']};font-family:'JetBrains Mono',ui-monospace,monospace}}.ec-def span{{color:{p['sub']}}}"
        f".ec-foot{{font-size:.75rem;color:{p['mut']};margin-top:8px}}"
        "@media (prefers-reduced-motion:no-preference){.ec-seg{transform-origin:left center}}"
        "</style>")
    return (css + f'<section class="ec" aria-label="進場條件檢核：{escape(vtitle)}，符合 {good}/{total} 項">'
            f'<div class="ec-top"><div><div class="ec-v lm-done-{phase}"><i></i>{escape(vtitle)}</div>'
            f'<div class="ec-vt">{escape(vtext)}</div></div>'
            f'<div class="ec-sc">進場條件檢核<br><b>{good}</b> / {total} 項符合<br>計分項：趨勢、位置、RSI、MACD、成本線、K 棒、支撐</div></div>'
            f'<div class="ec-bar" aria-hidden="true">{segs}</div><ul>{rows}</ul>{dfn}'
            '<div class="ec-foot">依日線收盤計算，盤中會隨最新價變動。這是條件檢核，不是買賣建議；'
            '不做空、不當沖、不使用融資融券槓桿。</div></section>')
