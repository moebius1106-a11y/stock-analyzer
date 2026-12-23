"""R12：與外部風險站（stocks-two-omega.vercel.app）相同的評分公式。

規則來自外部站公開的設定頁、每項指標的中文說明，以及 2026/12/22 的逐檔比對：
十項指標與技術分數 86／86 檔一致、葛蘭碧 258／258 組一致、美股隔夜分數 81／82 筆一致
（例外是外部站當天沿用前一日數字）、VIX 分級 72／75 天一致。
外部站沒有揭露、只能推估的門檻集中在 entry_exit() 並於畫面註明。

與本站其他頁的差異：KD 用簡單平均（台股看盤軟體多用遞迴平滑）、CCI 用 14 日。
2026/12/22 以 60／20／20 回測未通過，頁面必須一併顯示 BACKTEST_NOTE。
條件檢核，不是買賣建議；不做空、不當沖、不使用槓桿。純函式，不連網。
"""
from __future__ import annotations

import math
from datetime import date, timedelta

REFRESH_REVISION = "11120-r129"
# 2026/12/22 一次性回測的結論；公式或期間改變時必須重測，不可只改文字
BACKTEST_NOTE = ("⚠️ 這套公式未通過回測：2017～2026 年 50 檔大型股，照它的部位進出，扣成本後三段期間都虧損，也都輸給買進持有。"
                 "分數只適合用來描述目前的技術面，「強力買進」「偏空」都不是買賣訊號；進出場請以個股頁的主結論與主防守價為準。")
BACKTEST_DETAIL = """| 期間 | 照公式進出（扣成本） | 最大回撤 | 買進持有 | 買進持有最大回撤 |
|---|---|---|---|---|
| 2017/01～2022/12 | -35.4% | -36.2% | +95.9% | -28.4% |
| 2022/12～2024/12 | -20.0% | -20.0% | +23.0% | -10.1% |
| 2024/12～2026/12（封存測試） | -3.4% | -8.1% | +60.7% | -20.9% |

- **換手太快**：訊號平均約 3 天就變。封存段不計成本是 +18.4%，扣掉手續費、證交稅與滑價後變成 -3.4%。
- **排序能力不足**：封存段技術分數與未來 10 日報酬的相關只有 0.034（t = 1.42，未達顯著）；把報酬日期打亂後仍有 0.032。
- **偏空不代表會跌**：判為偏空的股票，之後 10 日在三段期間平均都是上漲。
- **做法**：收盤出訊號、隔日開盤成交，買 0.2425%、賣 0.5425%，報酬含息；股票等權，建議部位以外的資金視為現金、不計息。
- **限制**：50 檔為憑記憶列出的 2016 年前後大型股，查不到已下市的 6 檔，結果偏樂觀；未計最低手續費。歷史結果不代表未來。"""
WINDOW_DAYS = 400                      # 外部站只取最近 400 個日曆天；OBV 起算日會影響分數
CATEGORIES = (("趨勢類", 0.35, ("sma", "macd", "adx")), ("動能類", 0.25, ("rsi", "kd", "cci")),
              ("波動與風險類", 0.20, ("bbands", "atr")), ("成交量與資金類", 0.20, ("obv", "mfi")))
NAMES = {"sma": "SMA 20/60 均線", "macd": "MACD", "adx": "ADX / +DI / -DI", "rsi": "RSI", "kd": "KD 隨機指標",
         "cci": "CCI", "bbands": "布林通道 (Bollinger Bands)", "atr": "ATR", "obv": "OBV", "mfi": "MFI"}
INDEX_NAMES = {"^GSPC": "S&P 500", "^NDX": "Nasdaq-100", "^SOX": "費城半導體"}
US_WEIGHTS = {"半導體/電子/科技": {"^GSPC": 0.25, "^NDX": 0.35, "^SOX": 0.40},
              "一般產業": {"^GSPC": 0.60, "^NDX": 0.25, "^SOX": 0.15}}
VIX_LEVELS = (("normal", "正常", 65, 1.0, True), ("cautious", "謹慎", 70, 0.7, True),
              ("high_risk", "高風險", 75, 0.4, False), ("extreme", "極端波動", 85, 0.25, False))


def window(bars: list[dict]) -> list[dict]:
    if not bars:
        return []
    cut = (date.fromisoformat(bars[-1]["date"]) - timedelta(days=WINDOW_DAYS)).isoformat()
    return [b for b in bars if b["date"] >= cut]


def _mean(a):
    return sum(a) / len(a)


def _finite(*values) -> bool:
    return all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in values)


def _cross(p0, q0, p1, q1):
    """前一日 (p1,q1)、今日 (p0,q0)：向上穿越 +1、向下跌破 -1、沒有 0。"""
    return 1 if p1 <= q1 and p0 > q0 else -1 if p1 >= q1 and p0 < q0 else 0


def _band(v, hi2, hi1, lo1, lo2):
    return 2 if v >= hi2 else -2 if v <= lo2 else 1 if v >= hi1 else -1 if v <= lo1 else 0


def kd_cci(bars: list[dict]) -> dict[str, list]:
    """外部站的 KD(9,3,3) 簡單平均與 CCI(14) 序列。"""
    h, l, c = ([float(b[k]) for b in bars] for k in ("high", "low", "close"))
    n = len(c)
    rsv, k, d, cci = ([None] * n for _ in range(4))
    tp = [(h[i] + l[i] + c[i]) / 3 for i in range(n)]
    for i in range(n):
        if i >= 8:
            hh, ll = max(h[i - 8:i + 1]), min(l[i - 8:i + 1])
            rsv[i] = 100 * (c[i] - ll) / (hh - ll) if hh > ll else 50.0
        if i >= 10:
            k[i] = _mean(rsv[i - 2:i + 1])
        if i >= 12:
            d[i] = _mean(k[i - 2:i + 1])
        if i >= 13:
            w = tp[i - 13:i + 1]
            m = _mean(w)
            mad = _mean([abs(x - m) for x in w])
            cci[i] = (tp[i] - m) / (0.015 * mad) if mad > 1e-12 else 0.0
    return {"k": k, "d": d, "cci": cci}


def indicators(bars: list[dict], series: dict) -> dict | None:
    """十項指標 −2～+2 分。series 為 stock_analysis_v117.compute_series(同一段 bars)。"""
    n = len(bars)
    s = series
    if n < 61 or s["macd_hist"][-2] is None or s["adx"][-1] is None:
        return None
    x = kd_cci(bars)
    c = s["close"]
    out: dict[str, tuple] = {}

    def add(key, score, value, prev, why, cross=0):
        out[key] = {"score": score, "value": value, "prev": prev, "why": why, "cross": cross}

    a, b, a1, b1 = s["sma20"][-1], s["sma60"][-1], s["sma20"][-2], s["sma60"][-2]
    cr = _cross(a, b, a1, b1) if None not in (a1, b1) else 0
    add("sma", 2 * cr or (a > b) - (a < b), f"{a:,.2f} / {b:,.2f}", f"{a1:,.2f} / {b1:,.2f}" if b1 else "★待核對",
        "月線在季線之上" if a > b else "月線在季線之下", cr)
    m, g, m1, g1 = s["macd"][-1], s["macd_sig"][-1], s["macd"][-2], s["macd_sig"][-2]
    cr = _cross(m, g, m1, g1)
    sc = 2 * cr or (1 if m > g and m - g > m1 - g1 else -1 if m < g and m - g < m1 - g1 else 0)
    add("macd", sc, f"{m:,.2f}（訊號 {g:,.2f}）", f"{m1:,.2f}（訊號 {g1:,.2f}）",
        {1: "在訊號線上且柱狀放大", -1: "在訊號線下且柱狀擴大向下", 0: "方向與動能不一致"}.get(sc, "今日穿越訊號線"), cr)
    v, p, q = s["adx"][-1], s["pdi"][-1], s["mdi"][-1]
    add("adx", 0 if v < 20 else (2 if v >= 25 else 1) * (1 if p > q else -1), f"{v:.1f}（+{p:.1f}／-{q:.1f}）",
        f"{s['adx'][-2]:.1f}" if s["adx"][-2] is not None else "★待核對", "趨勢不明顯" if v < 20 else "趨勢強" if v >= 25 else "趨勢略成形")
    v = s["rsi"][-1]
    add("rsi", _band(v, 70, 55, 45, 30), f"{v:.1f}", f"{s['rsi'][-2]:.1f}", "55 以上偏多、45 以下偏空")
    k, d, k1, d1 = x["k"][-1], x["d"][-1], x["k"][-2], x["d"][-2]
    cr = _cross(k, d, k1, d1)
    add("kd", 2 * cr or (1 if k > d and k > 50 else -1 if k < d and k < 50 else 0), f"K {k:.1f} / D {d:.1f}",
        f"K {k1:.1f} / D {d1:.1f}", "K 在 D 之上且過 50 偏多，反之偏空", cr)
    v = x["cci"][-1]
    add("cci", 2 if v > 100 else -2 if v < -100 else 1 if v > 20 else -1 if v < -20 else 0, f"{v:.1f}",
        f"{x['cci'][-2]:.1f}", "±20 內中立、±100 外為強")
    track = lambda i: (c[i] - s["bb_dn"][i]) / (s["bb_up"][i] - s["bb_dn"][i]) if s["bb_up"][i] > s["bb_dn"][i] else 0.5
    v = track(-1)
    add("bbands", 2 if v > 1 else -2 if v < 0 else 1 if v > 0.8 else -1 if v < 0.2 else 0, f"{v * 100:.0f}% 軌位",
        f"{track(-2) * 100:.0f}% 軌位", "80% 以上近上軌、20% 以下近下軌")
    v, avg = s["atr"][-1], _mean([z for z in s["atr"][-20:] if z is not None])
    add("atr", 0 if v <= avg else 1 if c[-1] > a else -1, f"{v:,.2f}（{v / c[-1] * 100:.1f}%）", f"{s['atr'][-2]:,.2f}",
        "波動高於 20 日均值才計分，方向看月線")
    base = s["volume"][0]              # 外部站 OBV 從區間第一根的成交量起算
    def obv5(i):                       # 第 i 根的 OBV 與近 5 日變化
        now, old = s["obv"][i] + base, s["obv"][i - 5] + base
        return now, (now - old) / abs(old) * 100 if old else 0.0
    now, v = obv5(-1)
    now1, v1 = obv5(-2)
    add("obv", 2 if v >= 5 else -2 if v <= -5 else 1 if v > 0.5 else -1 if v < -0.5 else 0, f"近 5 日 {v:+.1f}%（{now / 1000:,.0f} 張）",
        f"近 5 日 {v1:+.1f}%（{now1 / 1000:,.0f} 張）", "近 5 日變化 5% 以上為強")
    v = s["mfi"][-1]
    add("mfi", _band(v, 70, 55, 45, 30), f"{v:.1f}", f"{s['mfi'][-2]:.1f}", "55 以上偏多、45 以下偏空")
    return out


def technical_score(ind: dict) -> tuple[float, dict]:
    cats = {name: sum(ind[k]["score"] for k in keys) / len(keys) for name, _, keys in CATEGORIES}
    return round(50 * sum(w * cats[name] for name, w, _ in CATEGORIES), 2), cats


def conflicts(ind: dict) -> set:
    pos = sum(v["score"] > 0 for v in ind.values())
    neg = sum(v["score"] < 0 for v in ind.values())
    minority = 0 if not pos or not neg else -1 if pos >= neg else 1
    return {k for k, v in ind.items() if minority and v["score"] * minority > 0}


def index_detail(closes: list[float]) -> dict | None:
    """單一美股指數的明細（中文說明用），計算口徑與 index_score 相同。"""
    score = index_score(closes)
    if score is None:
        return None
    c, streak = closes, 0
    step = (c[-1] > c[-2]) - (c[-1] < c[-2])
    while step and streak < len(c) - 1 and (c[-1 - streak] - c[-2 - streak]) * step > 0:
        streak += 1
    return {"score": score, "day": (c[-1] / c[-2] - 1) * 100, "week": (c[-1] / c[-6] - 1) * 100,
            "above20": c[-1] > _mean(c[-20:]), "above60": c[-1] > _mean(c[-60:]), "streak": streak * step}


def index_text(name: str, d: dict | None) -> str:
    if d is None:
        return f"{name}：★待核對"
    side = lambda up: "之上" if up else "之下"
    run = f"，連{'漲' if d['streak'] > 0 else '跌'} {abs(d['streak'])} 天" if abs(d["streak"]) >= 2 else ""
    return (f"{name} 單日 {d['day']:+.2f}%、近 5 日 {d['week']:+.2f}%，月線{side(d['above20'])}、"
            f"季線{side(d['above60'])}{run}（分數 {d['score']:+.1f}）")


def index_score(closes: list[float]) -> float | None:
    """單一美股指數：單日漲跌 ×8 ＋ 近 5 日漲跌 ×2 ＋ 20／60 日均線各 ±10 ＋ 連漲（跌）2 天以上 ±5。"""
    if len(closes) < 60 or not all(math.isfinite(x) and x > 0 for x in closes[-60:]):
        return None
    c = closes
    sign = (c[-1] > c[-2]) - (c[-1] < c[-2])
    streak = bool(sign) and ((c[-2] > c[-3]) - (c[-2] < c[-3])) == sign
    v = (c[-1] / c[-2] - 1) * 800 + (c[-1] / c[-6] - 1) * 200
    v += sum(10 if c[-1] > _mean(c[-n:]) else -10 for n in (20, 60)) + (5 * sign if streak else 0)
    return round(max(-100.0, min(100.0, v)), 2)


def overnight_score(closes: dict[str, list[float]], industry: str) -> float | None:
    """三個指數都有效才計算；缺一個就回 None（★待核對），不用部分資料湊分數。"""
    weights = US_WEIGHTS.get(industry, US_WEIGHTS["半導體/電子/科技"])
    s = {k: index_score(closes.get(k) or []) for k in weights}
    return None if None in s.values() else round(sum(w * s[k] for k, w in weights.items()), 2)


def vix_state(closes: list[float]) -> dict | None:
    """252 日百分位分四級；VIX 連漲 3 天以上再升一級。"""
    if len(closes) < 252 or not all(math.isfinite(x) and x > 0 for x in closes[-252:]):
        return None
    v, w = closes[-1], closes[-252:]
    pct = sum(x <= v for x in w) / 252 * 100
    streak = 0
    while streak < 250 and closes[-1 - streak] > closes[-2 - streak]:
        streak += 1
    i = 0 if pct < 50 else 1 if pct < 75 else 2 if pct < 90 else 3
    i = min(3, i + (streak >= 3))
    key, label, threshold, ratio, chase = VIX_LEVELS[i]
    return {"key": key, "label": label, "threshold": threshold, "ratio": ratio, "chase": chase, "close": v,
            "percentile": pct, "change": (v / closes[-2] - 1) * 100}


def position_cap(vix: dict | None) -> tuple[float, str]:
    """這個 VIX 狀態下 decide() 實際可能給的最高部位與白話說明；畫面文字一律由這裡產生，不會與公式不一致。

    站長 2026/12/22 決定維持較嚴格的規則：高風險最多 20%、極端波動 0%。"""
    if not vix:
        return 1.0, ""
    pct = f"一年百分位 {vix['percentile']:.0f}%，"
    if vix["key"] == "extreme":
        return 0.0, pct + "暫停新增部位，公式部位 0%"
    if vix["change"] >= 20:
        return 0.0, pct + f"單日上升 {vix['change']:.0f}%，等下一交易日確認，公式部位 0%"
    if not vix["chase"]:
        cap = 0.5 * vix["ratio"]
        return cap, pct + f"不追價，公式部位最多 {cap * 100:.0f}%"
    return vix["ratio"], pct + f"買進門檻 {vix['threshold']} 分，公式部位上限 {vix['ratio'] * 100:.0f}%"


def buy_filter(ind: dict, cats: dict, series: dict, overnight: float | None) -> list[str]:
    c, vol = series["close"][-1], series["volume"]
    ma60, atr = series["sma60"][-1], series["atr"][-1]
    out = []
    if c <= ma60:
        out.append(f"收盤價（{c:,.2f}）未站上 60 日均線（{ma60:,.2f}）")
    if len(conflicts(ind)) / len(ind) >= 0.4:
        out.append("十大指標之間出現嚴重方向衝突")
    if cats["趨勢類"] <= -1:
        out.append("趨勢類指標（SMA／MACD／ADX）呈明顯空頭")
    if _mean(vol[-20:]) > 0 and _mean(vol[-5:]) / _mean(vol[-20:]) < 0.6:
        out.append("近 5 日均量較 20 日均量明顯萎縮")
    if atr / c > 0.06:
        out.append(f"ATR 占股價 {atr / c * 100:.1f}%，波動過高")
    if overnight is not None and overnight <= -30:
        out.append(f"美股隔夜分數 {overnight:.1f}，明顯偏空")
    return out


def decide(tech: float, overnight: float | None, vix: dict | None, failed: list[str]) -> dict:
    """vix=None 代表未啟用濾網（等同正常）。回傳外部站的結論與建議部位比例。"""
    final = round(tech * 0.8 + overnight * 0.2, 2) if overnight is not None else round(tech, 2)
    v = vix or dict(zip(("key", "label", "threshold", "ratio", "chase"), VIX_LEVELS[0]), change=0.0)
    if final <= -65:
        label, pos = "強力賣出訊號", 0.0
    elif final <= -35:
        label, pos = "偏空觀察", 0.0
    elif v["key"] == "extreme":
        label, pos = "市場風險過高，暫停新增部位", 0.0
    elif final < 35:
        label, pos = "中立等待", 0.0
    elif v["change"] >= 20:
        label, pos = "等待下一交易日確認", 0.0
    elif failed or not v["chase"]:
        label, pos = "偏多但不宜追價", 0.5
    elif final >= v["threshold"]:
        label, pos = "強力買進訊號", 1.0
    else:
        label, pos = "偏多觀察", 1.0
    return {"final": final, "label": label, "position": round(pos * v["ratio"], 4)}


RULES = {1: "均線未跌、股價向上穿越均線", 2: "均線上升中的假跌破", 3: "站上均線回檔不破再上揚", 4: "跌破均線且負乖離過大",
         5: "均線未漲、股價向下跌破均線", 6: "均線下降中的假突破", 7: "跌破均線反彈不過再下跌", 8: "突破均線且正乖離過大"}


# 量能確認：突破／跌破要放量，假跌破／假突破不能放量。外部站未公開門檻；
# 2026/12/23 以 99 檔核對：規則 2 在 1.145 倍仍算縮量、1.264 倍不算，故兩邊同取 1.2 倍
VOLUME_UP, VOLUME_DOWN = 1.2, 1.2


def granville(closes: list[float], volumes: list[float], period: int, limit: float) -> dict | None:
    """均線方向看 5 日前後；1–4 買進、5–8 賣出。notes 是八條規則目前的數值說明，volume_ok 是已觸發且量能相符的規則。"""
    c = closes
    if len(c) < period + 5 or not _finite(*c[-period - 5:]) or min(c[-period - 5:]) <= 0:
        return None
    ma = [_mean(c[len(c) - period - k:len(c) - k]) for k in (0, 1, 5)]
    slope = ma[0] - ma[2]
    up, dn = c[-2] <= ma[1] and c[-1] > ma[0], c[-2] >= ma[1] and c[-1] < ma[0]
    bias = (c[-1] / ma[0] - 1) * 100
    hit = {1: up and slope >= 0, 2: dn and slope > 0,
           3: not up and c[-1] > ma[0] and c[-2] > ma[1] and c[-1] > c[-2] and slope > 0, 4: bias <= -limit,
           5: dn and slope <= 0, 6: up and slope < 0,
           7: not dn and c[-1] < ma[0] and c[-2] < ma[1] and c[-1] < c[-2] and slope < 0, 8: bias >= limit}
    hits = [k for k, v in hit.items() if v]
    recent = [v for v in volumes[-20:] if _finite(v)]
    avg = _mean(recent) if recent else 0
    ratio = volumes[-1] / avg if avg > 0 and _finite(volumes[-1]) else None
    trend = "上升" if slope > 0 else "下降" if slope < 0 else "持平"
    cross = ("當日由下往上穿越均線" if up else "當日由上往下跌破均線" if dn else
             f"收盤 {c[-1]:,.2f} 在均線 {ma[0]:,.2f} {'之上' if c[-1] > ma[0] else '之下' if c[-1] < ma[0] else '同價'}，當日沒有穿越")
    move = f"當日{'上漲' if c[-1] > c[-2] else '下跌' if c[-1] < c[-2] else '持平'} {abs(c[-1] / c[-2] - 1) * 100:.2f}%"
    a, b = f"{cross}；均線{trend}", f"收盤在均線{'之上' if c[-1] > ma[0] else '之下'}、{move}；均線{trend}"
    vol = "" if ratio is None else f"；量為 20 日均量 {ratio:.2f} 倍"
    notes = {1: a + (vol if hit[1] else ""), 2: a + (vol if hit[2] else ""), 3: b, 4: f"乖離 {bias:+.2f}%，門檻 -{limit:g}%",
             5: a + (vol if hit[5] else ""), 6: a + (vol if hit[6] else ""), 7: b, 8: f"乖離 {bias:+.2f}%，門檻 +{limit:g}%"}
    ok = [k for k in hits if ratio is not None and
          (k in (1, 5) and ratio >= VOLUME_UP or k in (2, 6) and ratio < VOLUME_DOWN)]
    return {"hits": hits, "ma": ma[0], "bias": bias, "slope": slope, "vol_ratio": ratio, "notes": notes, "volume_ok": ok}


def _pending_rules() -> dict:
    row = lambda name: {"name": name, "triggered": False, "note": "★待核對"}
    return {"entry": [row(n) for n in ("均線突破＋爆量", "回檔支撐反彈", "法人籌碼連續買超", "營收年增成長")],
            "exit": [row(n) for n in ("跌破關鍵均線", "爆量不漲或長黑K", "營收年增衰退")], "summary": ""}


def entry_exit(series: dict) -> dict:
    """進出場規則。「跌破關鍵均線」已逐檔核對；其餘三條的門檻外部站未揭露，依觸發案例推估（2026/12/23 以 99 檔重新校正）。"""
    c, o, h, v = (series[k] for k in ("close", "open", "high", "volume"))
    if len(c) < 61 or not _finite(*c[-2:], o[-1], v[-1], *h[-60:], series["low"][-1], series["sma20"][-1], series["sma20"][-2], series["sma60"][-1]) \
            or min(c[-2], o[-1]) <= 0:
        return _pending_rules()        # 日線不足或缺值：全部待核對，不用部分資料判斷
    a, a1, b = series["sma20"][-1], series["sma20"][-2], series["sma60"][-1]
    vr = v[-1] / _mean(v[-20:]) if _mean(v[-20:]) else 1.0
    top = max(h[-21:-1])
    ch = (c[-1] / c[-2] - 1) * 100
    e1 = c[-2] <= a1 and c[-1] > a and vr >= 1.5
    # 2026/12/23 以 99 檔核對：當日最低價要回到前波（前 20 日）高點以下，收盤仍在月線之上；整天都在前高之上不算回檔
    e2 = a > b and c[-1] > c[-2] and c[-1] > a and series["low"][-1] <= top
    x1 = c[-1] < a and c[-2] < a1
    # 爆量不漲：同日核對，+0.28% 觸發、+0.53% 不觸發，取 0.5%；「未創新高」比的是收盤價與前 20 日最高價
    x2 = vr >= 2 and ch < 0.5 and c[-1] < top or vr >= 1.5 and (c[-1] / o[-1] - 1) * 100 <= -5
    pend = {"triggered": False, "note": "★待核對"}
    return {"entry": [{"name": "均線突破＋爆量", "triggered": e1, "note": f"當日由下往上突破月線，且量達 20 日均量 1.5 倍（目前 {vr:.2f} 倍）"},
                      {"name": "回檔支撐反彈", "triggered": e2, "note": "月線在季線之上，當日最低價回到前波高點以下，收盤守住月線且收高"},
                      {"name": "法人籌碼連續買超", **pend}, {"name": "營收年增成長", **pend}],
            "exit": [{"name": "跌破關鍵均線", "triggered": x1, "note": "連續 2 個交易日收盤低於月線"},
                     {"name": "爆量不漲或長黑K", "triggered": x2, "note": f"量達 2 倍、漲幅不到 0.5% 且收盤未過前高，或放量長黑（目前 {vr:.2f} 倍、{ch:+.2f}%）"},
                     {"name": "營收年增衰退", **pend}], "summary": ""}
