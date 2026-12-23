"""R11 K 棒白話解讀：單根／兩根 K 棒、市場結構、缺口（FVG）、掃流動性、五種圖表型態。

依使用者提供的教學影片整理（2026/12/20），改寫成台股規則：
- 紅漲綠跌（影片是綠漲紅跌，這裡一律轉換）。
- 只做多、現股零股 ROD：影片裡的「偏空／空單」在這裡一律寫成「轉弱：不進場、持股守防守價或減碼」。
- 影片的 AMD 與亞洲／倫敦／紐約時段是外匯盤的概念，台股單一時段不適用，不採用。
- 核心觀念：位置比形狀重要；形態不是進場理由，要等下一根確認；只看一根 K 不交易；
  突破要「收盤」站上且有位移（用力的大 K）才算，慢慢磨上去的突破先不信。

全部是規則式描述，不是統計模型、未經回測校準，是條件檢核，不是買賣建議。
"""
from __future__ import annotations

import datetime as _dt
import math

REFRESH_REVISION = "11120-r125b"

BULL, BEAR, NEUTRAL = "bull", "bear", "neutral"

# 代碼: (名稱, 圖上短標, 白話說明)
CANDLES = {
    "marubozu_up": ("光頭光腳紅 K", "光頭紅", "幾乎沒有上下影線的長紅：從開盤到收盤都是買方主導，是最強勢的一根。"),
    "marubozu_dn": ("光頭光腳綠 K", "光頭綠", "幾乎沒有影線的長綠：整天都是賣方主導。"),
    "big_up": ("大紅 K", "大紅K", "實體很長的紅 K：買方力道強。"),
    "big_dn": ("大綠 K", "大綠K", "實體很長的綠 K：賣方力道強。"),
    "doji": ("十字星", "十字", "開盤價和收盤價幾乎一樣：買賣雙方打成平手，誰都沒拿到控制權。猶豫不等於方向。"),
    "dragonfly": ("蜻蜓十字", "蜻蜓", "賣方先把價格壓下去，買方又整個拉回來：下面有人接。"),
    "gravestone": ("墓碑十字", "墓碑", "買方先推上去，賣方又整個砸回來：上面被拒絕。"),
    "hammer": ("鎚子線", "鎚子", "長長的下影線、小實體在上面：價格跌了一段，但買方進場把它拉回來，拒絕低點。"),
    "hanging": ("吊人線", "吊人", "長得像鎚子，但出現在上漲之後：代表賣方開始進場，上漲可能變吃力。"),
    "inv_hammer": ("倒鎚子", "倒鎚", "長上影線、小實體在下面，出現在下跌後：買方開始往上試探，但還沒站穩。"),
    "shooting_star": ("流星", "流星", "長長的上影線、出現在上漲後：買方往上衝，卻被賣方打回來，上方有賣壓。"),
    "spinning": ("紡錘線", "紡錘", "上下都有影線、中間小實體：多空都在猶豫，跟十字星類似但有一點實體。"),
    "bull_engulf": ("看漲吞沒", "吞沒↑", "一根紅 K 的實體把前一根綠 K 的實體整個包住：買方把控制權拿回來。"),
    "bear_engulf": ("看跌吞沒", "吞沒↓", "一根綠 K 的實體把前一根紅 K 的實體整個包住：賣方接手。"),
}
BULLISH = {"marubozu_up", "big_up", "dragonfly", "hammer", "inv_hammer", "bull_engulf"}
BEARISH = {"marubozu_dn", "big_dn", "gravestone", "hanging", "shooting_star", "bear_engulf"}
REVERSAL = {"dragonfly", "hammer", "inv_hammer", "bull_engulf", "gravestone", "hanging", "shooting_star", "bear_engulf"}


def _num(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _r(v, n=2):
    return None if v is None else round(float(v), n)


def _clean(rows):
    out = []
    for r in rows or []:
        o, h, l, c = (_num(r.get(k)) for k in ("open", "high", "low", "close"))
        if None in (o, h, l, c) or h < max(o, c) or l > min(o, c) or l <= 0:
            out.append(None)
            continue
        out.append(dict(o=o, h=h, l=l, c=c, v=_num(r.get("volume")) or 0.0, date=str(r.get("date", ""))))
    return out


def _atr(bars, i, n=14):
    seg = [b for b in bars[max(0, i - n + 1):i + 1] if b]
    trs = []
    for k, b in enumerate(seg):
        pc = seg[k - 1]["c"] if k else b["o"]
        trs.append(max(b["h"] - b["l"], abs(b["h"] - pc), abs(b["l"] - pc)))
    return sum(trs) / len(trs) if trs else 0.0


def _atr_series(bars, n=14):
    """一次算好每一根的 ATR（與 _atr 結果相同，但不用每根重算）。"""
    out, trs, prev = [0.0] * len(bars), [], None
    for i, b in enumerate(bars):
        if not b:
            trs = []                 # 遇到缺資料就重新起算，和 _atr 只取連續有效 K 的行為一致
            prev = None
            continue
        pc = prev["c"] if prev else b["o"]
        trs.append(max(b["h"] - b["l"], abs(b["h"] - pc), abs(b["l"] - pc)))
        if len(trs) > n:
            trs.pop(0)
        out[i] = sum(trs) / len(trs)
        prev = b
    return out


def _trend_before(bars, i, atr):
    """前 5 根的方向：收盤變化超過 1 個 ATR 才算上漲或下跌。"""
    if i < 5 or not bars[i - 5] or not bars[i - 1]:
        return "flat"
    d = bars[i - 1]["c"] - bars[i - 5]["c"]
    return "up" if d > atr else "down" if d < -atr else "flat"


def classify(b, prev, trend):
    """單根與兩根 K 棒。回傳型態代碼或 None。"""
    rng = b["h"] - b["l"]
    if rng <= 0:
        return "doji"
    body = abs(b["c"] - b["o"])
    us, ds = b["h"] - max(b["o"], b["c"]), min(b["o"], b["c"]) - b["l"]
    br = body / rng
    if prev:
        pb_lo, pb_hi = min(prev["o"], prev["c"]), max(prev["o"], prev["c"])
        if prev["c"] < prev["o"] and b["c"] > b["o"] and b["o"] <= pb_lo and b["c"] >= pb_hi and body > (pb_hi - pb_lo):
            return "bull_engulf"
        if prev["c"] > prev["o"] and b["c"] < b["o"] and b["o"] >= pb_hi and b["c"] <= pb_lo and body > (pb_hi - pb_lo):
            return "bear_engulf"
    if br < 0.1:
        if ds / rng > 0.6 and us / rng < 0.1:
            return "dragonfly"
        if us / rng > 0.6 and ds / rng < 0.1:
            return "gravestone"
        return "doji"
    if br >= 0.9:
        return "marubozu_up" if b["c"] > b["o"] else "marubozu_dn"
    if br >= 0.65:
        return "big_up" if b["c"] > b["o"] else "big_dn"
    if br <= 0.35 and ds >= 2 * body and us <= 0.15 * rng:
        return "hanging" if trend == "up" else "hammer"
    if br <= 0.35 and us >= 2 * body and ds <= 0.15 * rng:
        return "shooting_star" if trend == "up" else "inv_hammer"
    if br <= 0.35:
        return "spinning"
    return None


def _swings(bars, k=2):
    """左右各 k 根都比它低（高）的點才算轉折高（低）。最後 k 根還不能確認，不列入。"""
    out = []
    for i in range(k, len(bars) - k):
        b = bars[i]
        if not b or any(x is None for x in bars[i - k:i + k + 1]):
            continue
        left, right = bars[i - k:i], bars[i + 1:i + k + 1]
        if b["h"] > max(x["h"] for x in left) and b["h"] >= max(x["h"] for x in right):
            out.append(dict(i=i, kind="H", value=b["h"]))
        if b["l"] < min(x["l"] for x in left) and b["l"] <= min(x["l"] for x in right):
            out.append(dict(i=i, kind="L", value=b["l"]))
    last = {}
    for s in out:
        p = last.get(s["kind"])
        if s["kind"] == "H":
            s["label"] = "" if p is None else ("HH" if s["value"] > p["value"] else "LH")
        else:
            s["label"] = "" if p is None else ("HL" if s["value"] > p["value"] else "LL")
        last[s["kind"]] = s
    return out


def _structure(swings):
    hs = [s for s in swings if s["kind"] == "H" and s["label"]]
    ls = [s for s in swings if s["kind"] == "L" and s["label"]]
    if not hs or not ls:
        return NEUTRAL, "轉折點還不夠，結構待確認"
    h, l = hs[-1]["label"], ls[-1]["label"]
    if h == "HH" and l == "HL":
        return BULL, "多頭結構：高點越來越高、低點也越來越高（HH＋HL）"
    if h == "LH" and l == "LL":
        return BEAR, "空頭結構：高點越來越低、低點也越來越低（LH＋LL）"
    return NEUTRAL, f"盤整結構：最近高點 {h}、低點 {l}，方向不一致"


def _displacement(b, atr, avg_body):
    """位移＝很用力的 K：振幅超過 1.2 ATR、實體佔 6 成以上、實體大於平均 1.5 倍。"""
    rng = b["h"] - b["l"]
    body = abs(b["c"] - b["o"])
    return rng >= 1.2 * atr and rng > 0 and body / rng >= 0.6 and body >= 1.5 * avg_body


def _fvgs(bars, atr, last):
    """三根 K 的缺口：第 1 根高點和第 3 根低點之間沒有重疊＝向上缺口（下方可能止穩）。"""
    zones = []
    for i in range(2, last + 1):
        a, c = bars[i - 2], bars[i]
        if not a or not c or not bars[i - 1]:
            continue
        if c["l"] > a["h"] and c["l"] - a["h"] >= 0.15 * atr:
            zones.append(dict(i0=i - 1, lo=a["h"], hi=c["l"], kind=BULL, inverse=False))
        elif c["h"] < a["l"] and a["l"] - c["h"] >= 0.15 * atr:
            zones.append(dict(i0=i - 1, lo=c["h"], hi=a["l"], kind=BEAR, inverse=False))
    active = []
    for z in zones:
        filled = False
        for j in range(z["i0"] + 2, last + 1):
            b = bars[j]
            if not b:
                continue
            if z["kind"] == BULL:
                if b["c"] < z["lo"]:
                    z["inverse"] = True      # 收盤打穿：支撐變壓力（反向缺口）
                if b["l"] <= z["lo"] and not z["inverse"]:
                    filled = True
            else:
                if b["c"] > z["hi"]:
                    z["inverse"] = True      # 收盤站上：壓力變支撐
                if b["h"] >= z["hi"] and not z["inverse"]:
                    filled = True
        if not filled and z["i0"] >= last - 60:
            active.append(z)
    merged = []
    for z in active:                 # 互相重疊的同向缺口合併成一個區間
        if merged and merged[-1]["kind"] == z["kind"] and merged[-1]["inverse"] == z["inverse"] \
                and z["lo"] <= merged[-1]["hi"] and z["hi"] >= merged[-1]["lo"]:
            m = merged[-1]
            m["lo"], m["hi"] = min(m["lo"], z["lo"]), max(m["hi"], z["hi"])
        else:
            merged.append(dict(z))
    active = merged
    for z in active:
        support = (z["kind"] == BULL) != z["inverse"]
        z["role"] = "support" if support else "resist"
        z["label"] = ("反向缺口・" if z["inverse"] else "缺口 FVG・") + ("支撐" if support else "壓力")
    # 只留離現價最近的下方支撐、上方壓力各一個，圖上才看得清楚
    px = bars[last]["c"]
    sup = [z for z in active if z["role"] == "support" and z["hi"] <= px]
    res = [z for z in active if z["role"] == "resist" and z["lo"] >= px]
    inside = [z for z in active if z["lo"] < px < z["hi"]]
    pick = ([max(sup, key=lambda z: z["hi"])] if sup else []) + ([min(res, key=lambda z: z["lo"])] if res else [])
    pick += inside[-1:]
    return sorted({id(z): z for z in pick}.values(), key=lambda z: z["i0"])


def _sweep(bars, swings, last):
    """掃流動性：盤中跌破前低（停損單被掃）但收盤站回＝掃低收回；衝過前高又收回去＝假突破。"""
    for j in range(last, max(last - 5, 0), -1):
        b = bars[j]
        if not b:
            continue
        lows = [s for s in swings if s["kind"] == "L" and j - 30 <= s["i"] < j - 1]
        highs = [s for s in swings if s["kind"] == "H" and j - 30 <= s["i"] < j - 1]
        if lows and b["l"] < lows[-1]["value"] < b["c"]:
            return dict(i=j, kind=BULL, level=lows[-1]["value"], label="掃低收回",
                        text=f"盤中跌破前低 {lows[-1]['value']:,.2f}（掃掉停損單）但收盤站回：賣壓被吸收，偏多觀察。")
        if highs and b["h"] > highs[-1]["value"] > b["c"]:
            return dict(i=j, kind=BEAR, level=highs[-1]["value"], label="假突破",
                        text=f"盤中衝過前高 {highs[-1]['value']:,.2f} 卻收回下方：上方套牢賣壓還在，不追高。")
    return None


def _bos(bars, swings, last, atr, avg_body):
    """結構突破：收盤站上最近一個轉折高（或跌破轉折低），並檢查是不是用力的位移 K。"""
    for j in range(last, max(last - 15, 0), -1):
        b = bars[j]
        if not b:
            continue
        hs = [s for s in swings if s["kind"] == "H" and s["i"] < j]
        ls = [s for s in swings if s["kind"] == "L" and s["i"] < j]
        p = bars[j - 1]
        if hs and p and b["c"] > hs[-1]["value"] >= p["c"]:
            disp = _displacement(b, atr, avg_body)
            gap = _left_gap(bars, j, last, BULL)
            if disp and gap:
                tag, why = "・有位移", "而且是超大實體、還留下缺口（FVG）：真的破結構，可信度較高。"
            elif disp:
                tag, why = "・有位移", "而且是用力的大 K（有位移），但沒留下缺口，可信度中等，等回測不破。"
            elif gap:
                tag, why = "・留缺口", "實體不算大但有留下缺口，等回踩缺口不破再確認。"
            else:
                tag, why = "・慢慢磨", "但是慢慢磨上去、沒有位移也沒留缺口：磨過去的不算，先別急著相信。"
            return dict(i=j, kind=BULL, level=hs[-1]["value"], displacement=disp, gap=gap,
                        label="突破前高" + tag, text=f"收盤站上前高 {hs[-1]['value']:,.2f}，" + why)
        if ls and p and b["c"] < ls[-1]["value"] <= p["c"]:
            disp = _displacement(b, atr, avg_body)
            return dict(i=j, kind=BEAR, level=ls[-1]["value"], displacement=disp,
                        label="跌破前低" + ("・有位移" if disp else ""),
                        text=f"收盤跌破前低 {ls[-1]['value']:,.2f}：結構轉弱，不進場，持股守防守價。")
    return None


def _left_gap(bars, j, last, side):
    """突破那根前後有沒有留下三根 K 的缺口（FVG）：破得用力才會留缺口。"""
    for c in (j - 1, j, j + 1):
        if c - 1 < 0 or c + 1 > last or not bars[c - 1] or not bars[c + 1]:
            continue
        if side == BULL and bars[c + 1]["l"] > bars[c - 1]["h"]:
            return True
        if side == BEAR and bars[c + 1]["h"] < bars[c - 1]["l"]:
            return True
    return False


def _prev_sweep(bars, last):
    """前一根 K 定方向：最新一根掃過前一根高（低）點又收回來。"""
    b, p = bars[last], bars[last - 1] if last > 0 else None
    if not b or not p:
        return None
    if b["h"] > p["h"] and b["c"] < p["h"] and b["c"] < b["o"]:
        return dict(i=last, kind=BEAR, level=p["h"], label="掃前K高收回",
                    text=f"盤中衝過前一根高點 {p['h']:,.2f} 又收回下方：高檔遇壓的訊號，絕不開盤追高。")
    if b["l"] < p["l"] and b["c"] > p["l"] and b["c"] > b["o"]:
        return dict(i=last, kind=BULL, level=p["l"], label="掃前K低收回",
                    text=f"盤中跌破前一根低點 {p['l']:,.2f} 又收回上方：偏多反轉候選，等回測不破再確認。")
    return None


def _order_block(bars, bos):
    """訂單塊（OB）：用力向上突破之前的最後一根綠 K，是大戶進場的區域。"""
    if not bos or bos["kind"] != BULL or not (bos.get("displacement") or bos.get("gap")):
        return None
    for k in range(bos["i"] - 1, max(bos["i"] - 8, 0), -1):
        b = bars[k]
        if b and b["c"] < b["o"]:
            return dict(i0=k, lo=b["l"], hi=b["o"])
    return None


def _confirm(bars, i, side, last):
    """形態不是進場理由：偏多型態要等之後收盤站上該 K 高點，偏空要等收盤跌破低點。"""
    b = bars[i]
    for j in range(i + 1, min(last, i + 3) + 1):
        x = bars[j]
        if not x:
            continue
        if side == BULL:
            if x["c"] > b["h"]:
                return "confirmed"
            if x["c"] < b["l"]:
                return "failed"
        else:
            if x["c"] < b["l"]:
                return "confirmed"
            if x["c"] > b["h"]:
                return "failed"
    return "pending" if last - i < 3 else "open"


def _position(bars, i, atr):
    seg = [b for b in bars[max(0, i - 20):i] if b]
    if len(seg) < 5:
        return "mid", "位置資料不足"
    lo, hi = min(b["l"] for b in seg), max(b["h"] for b in seg)
    b = bars[i]
    if b["l"] <= lo + atr:
        return "low", "出現在近 20 日低檔附近（位置對了）"
    if b["h"] >= hi - atr:
        return "high", "出現在近 20 日高檔附近"
    return "mid", "出現在半山腰（參考性較低）"


def _patterns(bars, swings, last, atr, avg_body):
    """雙頂、雙底、頭肩頂、牛旗、上升三角。突破都要「收盤」才算；突破後又收回＝假突破。"""
    found = []
    rec = [s for s in swings if s["i"] >= last - 80]
    hs = [s for s in rec if s["kind"] == "H"]
    ls = [s for s in rec if s["kind"] == "L"]

    def after(i0):
        return [(j, bars[j]) for j in range(i0 + 1, last + 1) if bars[j]]

    def status_up(level, i0):
        brk = None
        for j, b in after(i0):
            if brk is None and b["c"] > level:
                brk = j
            elif brk is not None and b["c"] < level and j - brk <= 3:
                return "fake", brk
        return ("broken", brk) if brk is not None else ("forming", None)

    def status_dn(level, i0):
        for j, b in after(i0):
            if b["c"] < level:
                return "broken", j
        return "forming", None

    tol = lambda a, b: abs(a - b) / max(a, b) <= max(0.03, 0.8 * atr / max(a, b))  # noqa: E731
    # 雙底 W 底
    if len(ls) >= 2:
        l1, l2 = ls[-2], ls[-1]
        mids = [s for s in hs if l1["i"] < s["i"] < l2["i"]]
        if mids and l2["i"] - l1["i"] >= 5 and tol(l1["value"], l2["value"]):
            neck = max(s["value"] for s in mids)
            st, j = status_up(neck, l2["i"])
            if not any(b["c"] < min(l1["value"], l2["value"]) for _, b in after(l2["i"])):
                found.append(dict(code="double_bottom", name="雙底（W 底）", tone=BULL, neck=neck, status=st, i=l2["i"], bi=j,
                                  points=[l1["i"], l2["i"]]))
    # 雙頂 M 頭
    if len(hs) >= 2:
        h1, h2 = hs[-2], hs[-1]
        mids = [s for s in ls if h1["i"] < s["i"] < h2["i"]]
        if mids and h2["i"] - h1["i"] >= 5 and tol(h1["value"], h2["value"]):
            neck = min(s["value"] for s in mids)
            st, j = status_dn(neck, h2["i"])
            if not any(b["c"] > max(h1["value"], h2["value"]) for _, b in after(h2["i"])):
                found.append(dict(code="double_top", name="雙頂（M 頭）", tone=BEAR, neck=neck, status=st, i=h2["i"], bi=j,
                                  points=[h1["i"], h2["i"]]))
    # 頭肩頂
    if len(hs) >= 3:
        a, h, c = hs[-3], hs[-2], hs[-1]
        if (h["value"] > a["value"] * 1.02 and h["value"] > c["value"] * 1.02 and tol(a["value"], c["value"])):
            mids = [s for s in ls if a["i"] < s["i"] < c["i"]]
            if len(mids) >= 2:
                neck = sum(s["value"] for s in mids[-2:]) / 2
                st, j = status_dn(neck, c["i"])
                found.append(dict(code="head_shoulders", name="頭肩頂", tone=BEAR, neck=neck, status=st, i=c["i"], bi=j,
                                  points=[a["i"], h["i"], c["i"]]))
    # 上升三角：頂部平、低點越墊越高
    if len(hs) >= 2 and len(ls) >= 2:
        h1, h2 = hs[-2], hs[-1]
        l1, l2 = ls[-2], ls[-1]
        if abs(h1["value"] - h2["value"]) / h2["value"] <= 0.015 and l2["value"] > l1["value"] and l1["i"] > h1["i"] - 15:
            top = max(h1["value"], h2["value"])
            st, j = status_up(top, max(h2["i"], l2["i"]))
            if st != "broken" or (j is not None and last - j <= 10):
                found.append(dict(code="ascending_triangle", name="上升三角", tone=BULL, neck=top, status=st, i=h2["i"], bi=j,
                                  points=[h1["i"], h2["i"], l1["i"], l2["i"]]))
    # 牛旗：一根旗桿（8 根內漲超過 3 ATR），之後小幅整理、回檔不超過一半
    for top_i in range(last - 3, max(last - 25, 8), -1):
        tb = bars[top_i]
        if not tb:
            continue
        base = [bars[k] for k in range(top_i - 8, top_i) if bars[k]]
        if not base:
            continue
        pole_lo = min(b["l"] for b in base)
        pole = tb["h"] - pole_lo
        seg = [b for b in bars[top_i + 1:last + 1] if b]
        if pole < 3 * atr or len(seg) < 3:
            continue
        if tb["h"] < max(b["h"] for b in bars[top_i - 8:top_i + 1] if b) or max(b["h"] for b in seg[:-1] or seg) > tb["h"]:
            continue
        if min(b["l"] for b in seg) < tb["h"] - 0.5 * pole:
            continue
        # ② 畫旗子：上緣＝從旗桿頂連到旗面高點的線（取讓所有高點都在線下的那條），下緣畫平行線
        fidx = [k for k in range(top_i + 1, last) if bars[k]]          # 旗面（不含最新一根）
        if len(fidx) < 2:
            continue
        slope = max((bars[k]["h"] - tb["h"]) / (k - top_i) for k in fidx)
        slope = min(slope, 0.0)                                         # 旗子是平的或往下斜
        upper = lambda k: tb["h"] + slope * (k - top_i)                 # noqa: E731
        off = min(bars[k]["l"] - upper(k) for k in fidx)
        lower = lambda k: upper(k) + off                                # noqa: E731
        flag_lo = min(bars[k]["l"] for k in fidx)
        pole_bars = [b for b in bars[top_i - 8:top_i + 1] if b]
        flag_bars = [bars[k] for k in fidx]
        pole_vol = sum(b["v"] for b in pole_bars) / len(pole_bars)
        flag_vol = sum(b["v"] for b in flag_bars) / len(flag_bars)
        line_now = upper(last)
        st = "broken" if seg[-1]["c"] > line_now else "forming"      # ④ 收盤站上上面那條線才算，影線不算
        if st == "forming" and min(bars[last]["l"], flag_lo) < tb["h"] - 0.5 * pole:
            continue
        found.append(dict(code="bull_flag", name="牛旗", tone=BULL, neck=line_now, status=st, i=top_i,
                          bi=last if st == "broken" else None, points=[top_i],
                          flag=dict(pole=pole, pole_i0=top_i - 8 + [bars[k]["l"] if bars[k] else 1e18 for k in range(top_i - 8, top_i)].index(pole_lo),
                                    pole_lo=pole_lo, top=tb["h"], i0=top_i, i1=last,
                                    up0=tb["h"], up1=line_now, lo0=lower(top_i), lo1=lower(last),
                                    retrace=(tb["h"] - flag_lo) / pole,
                                    vol_cut=(1 - flag_vol / pole_vol) if pole_vol > 0 else None,
                                    vol_x=(seg[-1]["v"] / flag_vol) if flag_vol > 0 else None,
                                    stop=flag_lo, target=line_now + pole)))
        break
    for p in found:
        if p["status"] == "broken" and p.get("bi") is not None and bars[p["bi"]]:
            p["displacement"] = _displacement(bars[p["bi"]], atr, avg_body)
    found.sort(key=lambda p: -p["i"])
    return found[:2]


_PATTERN_TEXT = {
    "double_bottom": ("價格兩次跌到差不多的低點都沒破，中間的高點就是頸線。",
                      "收盤站上頸線＝買方可能回來了。"),
    "double_top": ("同一個高點衝了兩次都過不去，中間的低點就是頸線。",
                   "收盤跌破頸線＝賣方接手，不進場、持股減碼。"),
    "head_shoulders": ("左肩、頭、右肩三個高點，中間最高；兩個低點連成頸線。",
                       "頸線跌破＝上漲可能結束，不進場、持股守防守價。"),
    "bull_flag": ("先漲很快（旗桿），再慢慢往下滑（旗子），代表漲完在休息；但看到旗形就買，常常買在一張後來大跌的圖上。",
                  "收盤站上旗子上緣＝漲勢可能延續。"),
    "ascending_triangle": ("上面的壓力是平的，下面的低點越墊越高，賣方越來越撐不住。",
                           "收盤突破頂部＝可能往上走；小心突破後又跌回來的假突破。"),
}
_STATUS = {"forming": "形成中", "broken": "已突破", "fake": "假突破（突破後又收回）"}


def _flag_steps(p):
    f = p["flag"]
    vc, vx = f.get("vol_cut"), f.get("vol_x")
    step3 = ("★待核對（沒有成交量）" if vc is None else
             f"✓ 旗面量比旗桿少 {vc:.0%}（急著賣的人不多）" if vc > 0 else f"✗ 旗面量沒有變小（多 {-vc:.0%}）")
    if p["status"] == "broken":
        step4 = "✓ 收盤站上旗子上緣" + ("" if vx is None else
                                    f"，當天量是旗面平均的 {vx:.1f} 倍" + ("（放量，較好）" if vx >= 1.5 else "（量不夠大）"))
    else:
        step4 = f"等待：收盤站上旗子上緣 {f['up1']:,.2f} 才算，只有影線穿過不算"
    return (f"旗形 5 步：①找旗桿：從最低 {f['pole_lo']:,.2f} 衝到最高 {f['top']:,.2f}，旗桿長 {f['pole']:,.2f} ✓"
            f"　②畫旗子：上緣連旗面高點、下緣畫平行線，回檔 {f['retrace']:.0%}（掉超過旗桿一半就不算）✓"
            f"　③看成交量：{step3}　④等突破：{step4}"
            f"　⑤停損和目標：型態停損參考旗子最低點下面 {f['stop']:,.2f}（實際停損以主防守價為準）；目標＝把旗桿往上再量一次 ≈ {f['target']:,.2f}。"
            "先等它站上去，再決定要不要買；步驟都對，也可能賠。")


def _pattern_line(p):
    what, rule = _PATTERN_TEXT[p["code"]]
    if p.get("flag"):
        st = "已收盤站上旗子上緣" if p["status"] == "broken" else "旗子整理中，還沒站上去"
        return f"{p['name']}｜旗子上緣（今天）{p['neck']:,.2f}｜{st}。{what}{_flag_steps(p)}"
    if p["status"] == "broken":
        if p["tone"] == BULL:
            st = "已收盤突破頸線" + ("・有位移，可信度較高" if p.get("displacement") else "・但沒有位移，等回測不破再說")
        else:
            st = "已收盤跌破頸線：轉弱警示"
    elif p["status"] == "fake":
        st = "突破後又收回頸線下方：假突破，不追"
    else:
        st = "形成中：等收盤突破，規則只有一個——等突破"
    return f"{p['name']}｜頸線 {p['neck']:,.2f}｜{st}。{what}{rule}"


def _weekly(bars):
    """大週期定方向：把日 K 併成週 K，看最近 4 週收盤與 10 週均價。"""
    weeks, cur = [], None
    for b in bars:
        if not b:
            continue
        try:
            y, m, d = (int(x) for x in b["date"].replace("-", "/").split("/")[-3:])
            key = _dt.date(y + 2000 if y < 100 else y, m, d).isocalendar()[:2]
        except (ValueError, TypeError):
            key = b["date"]
        if cur is None or cur[0] != key:
            cur = [key, b["c"]]
            weeks.append(cur)
        cur[1] = b["c"]
    closes = [w[1] for w in weeks]
    if len(closes) < 6:
        return NEUTRAL, "週 K 資料不足"
    ma = sum(closes[-10:]) / len(closes[-10:])
    up = closes[-1] > ma and closes[-1] >= closes[-4]
    dn = closes[-1] < ma and closes[-1] <= closes[-4]
    if up:
        return BULL, f"週 K 偏多：收在近 10 週均價 {ma:,.2f} 之上，且比 3 週前高"
    if dn:
        return BEAR, f"週 K 偏弱：收在近 10 週均價 {ma:,.2f} 之下，且比 3 週前低"
    return NEUTRAL, f"週 K 盤整：在近 10 週均價 {ma:,.2f} 附近來回"


def analyze(rows):
    """輸入圖表的 bars（open/high/low/close/volume/date），回傳可直接畫在圖上的 JSON 安全資料。"""
    bars = _clean(rows)
    idx = [i for i, b in enumerate(bars) if b]
    if len(idx) < 10:
        return dict(ok=False, marks=[], swings=[], fvg=[], levels=[], events=[],
                    summary=dict(tone=NEUTRAL, title="K 棒資料不足", lines=["★待核對：日 K 少於 10 根，暫不判讀。"], next=""))
    last = idx[-1]
    atr = _atr(bars, last) or (bars[last]["h"] - bars[last]["l"]) or bars[last]["c"] * 0.02
    bodies = [abs(b["c"] - b["o"]) for b in bars[max(0, last - 20):last + 1] if b]
    avg_body = sum(bodies) / len(bodies) if bodies else atr * 0.5

    atr_at = _atr_series(bars)
    marks = []
    for i in idx:
        if i == 0:
            continue
        a_i = atr_at[i] or atr
        trend = _trend_before(bars, i, a_i)
        code = classify(bars[i], bars[i - 1], trend)
        if not code:
            continue
        if code in ("big_up", "big_dn", "marubozu_up", "marubozu_dn"):
            if not _displacement(bars[i], a_i, avg_body):
                continue           # 普通長 K 不標，只標真正用力的位移 K
        elif code in ("doji", "spinning"):
            if trend == "flat":
                continue           # 盤整裡的十字不標，避免整張圖都是字
        elif code in REVERSAL:
            if code in ("hammer", "dragonfly", "inv_hammer", "bull_engulf") and trend == "up":
                continue
            if code in ("gravestone", "shooting_star", "bear_engulf") and trend == "down":
                continue
        side = BULL if code in BULLISH else BEAR if code in BEARISH else NEUTRAL
        pos, pos_text = _position(bars, i, a_i)
        conf = _confirm(bars, i, side, last) if side != NEUTRAL else "open"
        name, short, text = CANDLES[code]
        b = bars[i]
        hi_s, lo_s = f"{b['h']:,.2f}", f"{b['l']:,.2f}"
        if side == BULL:
            nxt = {"confirmed": f"後面已收盤站上這根高點 {hi_s}，買方確實接手；之後守住 {lo_s} 就算有效。",
                   "failed": f"後面收盤跌破這根低點 {lo_s}，訊號失敗，別再拿它當理由。",
                   }.get(conf, f"等之後收盤站上 {hi_s}（這根高點）才算確認；跌破 {lo_s} 就失敗。")
        elif side == BEAR:
            nxt = {"confirmed": f"後面已收盤跌破這根低點 {lo_s}，轉弱成立：不進場、持股守防守價。",
                   "failed": f"後面收盤站回這根高點 {hi_s}，轉弱訊號解除。",
                   }.get(conf, f"等之後收盤跌破 {lo_s} 才算確認轉弱；站回 {hi_s} 就解除。")
        else:
            nxt = "猶豫不等於方向，等下一根表態。"
        state = {"confirmed": "✅ 已確認", "failed": "❌ 失敗", "pending": "⏳ 待確認", "open": "未確認"}[conf]
        good_pos = (side == BULL and pos == "low") or (side == BEAR and pos == "high")
        marks.append(dict(i=i, code=code, name=name, short=short, tone=side, confirm=conf,
                          text=f"{text}{pos_text}{'，位置對了' if good_pos and '位置對了' not in pos_text else ''}。{state}：{nxt}",
                          important=bool(good_pos and conf != "failed" and code in REVERSAL)))
    marks = marks[-40:]

    swings = _swings(bars)
    tone, struct_text = _structure(swings)
    fvg = _fvgs(bars, atr, last)
    sweep = _sweep(bars, swings, last)
    bos = _bos(bars, swings, last, atr, avg_body)
    pats = _patterns(bars, swings, last, atr, avg_body)
    wk_tone, wk_text = _weekly(bars)

    levels, events = [], []
    flag_geo = None
    for p in pats:
        if p.get("flag"):
            f = p["flag"]
            flag_geo = dict(pole_i0=f["pole_i0"], pole_lo=_r(f["pole_lo"]), i0=f["i0"], i1=f["i1"], top=_r(f["top"]),
                            up0=_r(f["up0"]), up1=_r(f["up1"]), lo0=_r(f["lo0"]), lo1=_r(f["lo1"]),
                            stop=_r(f["stop"]), target=_r(f["target"]), status=p["status"])
            continue
        short = {"forming": "形成中", "broken": "已突破" if p["tone"] == BULL else "已跌破", "fake": "假突破"}[p["status"]]
        levels.append(dict(value=_r(p["neck"]), label=f"{p['name'].split('（')[0]}頸線・{short}", tone=p["tone"],
                           i0=min(p["points"])))
    psweep = _prev_sweep(bars, last)
    if psweep and sweep and sweep["i"] == last:
        psweep = None                # 同一根已經算過掃前高／前低，不重複
    ob = _order_block(bars, bos)
    for ev in (bos, sweep, psweep):
        if ev:
            events.append(dict(i=ev["i"], label=ev["label"], tone=ev["kind"], level=_r(ev["level"]), text=ev["text"]))

    # ---------- 新手三步驟摘要（方向・區間・進場） ----------
    lm = next((m for m in reversed(marks) if last - m["i"] <= 2), None)
    cur = bars[last]
    lines = [f"① 方向（週 K）：{wk_text}。", f"② 結構（日 K）：{struct_text}。"]
    if bos:
        lines.append(f"　 最近事件：{bos['text']}")
    if sweep:
        lines.append(f"　 掃流動性：{sweep['text']}")
    lines.append(f"③ 最新 K 棒：{lm['name']}｜{lm['text']}" if lm else
                 "③ 最新 K 棒：近 3 根沒有明顯型態，別只看一根 K 線交易。")
    for p in pats:
        lines.append("④ 圖表型態：" + _pattern_line(p))
    if not pats:
        lines.append("④ 圖表型態：目前沒有成形的雙頂、雙底、頭肩頂、上升三角或牛旗；沒有型態時不硬套。")
    sup = [z for z in fvg if z["role"] == "support" and z["lo"] < cur["c"]]
    res = [z for z in fvg if z["role"] == "resist" and z["lo"] > cur["c"]]
    hi_above = [s["value"] for s in swings if s["kind"] == "H" and s["value"] > cur["c"]]
    tgt = f"目標看前高 {hi_above[-1]:,.2f}" if hi_above else "上方沒有明顯前高，目標 ★待核對"
    if sup:
        z = sup[-1]
        lines.append(f"⑤ 回測區：下方 {z['label']} {z['lo']:,.2f}～{z['hi']:,.2f}，價格回到這裡且收回上方，才是比較好的觀察位置；"
                     f"缺口下緣 {z['lo']:,.2f} 是型態參考線，跌破代表這個觀察失效；實際停損看主結論的主防守價。{tgt}。")
    if res:
        z = res[-1]
        lines.append(f"⑤ 上方壓力：{z['label']} {z['lo']:,.2f}～{z['hi']:,.2f}。")
    # ⑥ SMC 聰明錢三步：掃流動性 → 有位移的結構突破 → 回踩缺口（POI）
    swept = any(e and e["kind"] == BULL for e in (sweep, psweep)) or bool(
        [m for m in marks if m["code"] in ("hammer", "dragonfly", "bull_engulf") and last - m["i"] <= 10 and m["confirm"] == "confirmed"])
    mss = bool(bos and bos["kind"] == BULL and (bos.get("displacement") or bos.get("gap")))
    zone = sup[-1] if sup else None
    poi = ""
    if ob and zone and ob["lo"] <= zone["hi"] and ob["hi"] >= zone["lo"]:
        poi = f"POI＝訂單塊＋缺口重疊 {max(ob['lo'], zone['lo']):,.2f}～{min(ob['hi'], zone['hi']):,.2f}"
    elif ob:
        poi = f"POI＝訂單塊（突破前最後一根綠 K）{ob['lo']:,.2f}～{ob['hi']:,.2f}"
    elif zone:
        poi = f"POI＝缺口 {zone['lo']:,.2f}～{zone['hi']:,.2f}"
    back = bool(zone and cur["l"] <= zone["hi"] and cur["c"] >= zone["lo"])
    smc_state = "多頭（HH＋HL）" if tone == BULL else "空頭（LH＋LL）・轉弱" if tone == BEAR else "盤整"
    step3 = ("✓ 正在回踩，等止穩 K 確認" if back else "等回踩") if mss else "—"
    lines.append(f"⑥ SMC 聰明錢：結構 {smc_state}｜三步：①掃流動性 {'✓' if swept else '✗'} → ②有位移的結構突破 "
                 f"{'✓' if mss else '✗'} → ③回踩缺口 {step3}" + (f"｜{poi}" if poi else "") +
                 ("。三步都到才是比較完整的進場劇本；缺任何一步就是線索，不是保證。" if True else ""))
    if psweep:
        lines.append(f"　 前一根 K 定方向：{psweep['text']}")
    score = (1 if wk_tone == BULL else -1 if wk_tone == BEAR else 0) + (1 if tone == BULL else -1 if tone == BEAR else 0)
    score += (1 if bos and bos["kind"] == BULL else -1 if bos and bos["kind"] == BEAR else 0)
    score += (1 if sweep and sweep["kind"] == BULL else -1 if sweep and sweep["kind"] == BEAR else 0)
    score += (1 if psweep and psweep["kind"] == BULL else -1 if psweep and psweep["kind"] == BEAR else 0)
    for p in pats:                   # 圖表型態：多方突破 +1；假突破或空方跌破 −1
        if p["status"] == "broken":
            score += 1 if p["tone"] == BULL else -1
        elif p["status"] == "fake":
            score -= 1
    if lm and lm["confirm"] == "confirmed":
        score += 1 if lm["tone"] == BULL else -1 if lm["tone"] == BEAR else 0
    overall = BULL if score >= 2 else BEAR if score <= -2 else NEUTRAL
    title = {BULL: "K 棒偏多：方向與結構站在買方", BEAR: "K 棒轉弱：先不進場，持股守防守價",
             NEUTRAL: "K 棒中性：多空還在拉鋸，等表態"}[overall]
    if overall == BULL:
        nxt = "下一步：別追高，等回測（月線、缺口或頸線）不破、出現止穩 K 再用 ROD 分批；跌破防守價就走。"
    elif overall == BEAR:
        nxt = "下一步：不進場、不攤平；等重新站回前高或出現確認的止穩 K 再評估。"
    else:
        nxt = "下一步：等收盤突破或跌破關鍵價再表態；猶豫不等於方向。"
    return dict(
        ok=True,
        marks=[dict(i=m["i"], code=m["code"], name=m["name"], short=m["short"], tone=m["tone"], confirm=m["confirm"],
                    text=m["text"], important=m["important"]) for m in marks],
        swings=[dict(i=s["i"], kind=s["kind"], value=_r(s["value"]), label=s["label"]) for s in swings if s["i"] >= last - 120],
        fvg=[dict(i0=z["i0"], lo=_r(z["lo"]), hi=_r(z["hi"]), kind=z["kind"], inverse=z["inverse"], role=z["role"],
                  label=z["label"]) for z in fvg],
        levels=levels, events=events,
        patterns=[dict(code=p["code"], name=p["name"], tone=p["tone"], status=p["status"], neck=_r(p["neck"]),
                       text=_pattern_line(p)) for p in pats],
        flag=flag_geo,
        smc=dict(swept=swept, mss=mss, retest=back, poi=poi, ob=None if not ob else dict(i0=ob["i0"], lo=_r(ob["lo"]), hi=_r(ob["hi"]))),
        weekly=wk_tone, structure=tone,
        summary=dict(tone=overall, title=title, lines=lines, next=nxt),
    )


def brief(rows) -> str:
    """一行版（戰報用）：最近 3 根的型態、結構事件、圖表型態，各取最重要的一項。"""
    res = analyze(rows)
    if not res["ok"]:
        return ""
    n = len(rows)
    bits = []
    lm = [m for m in res["marks"] if m["i"] >= n - 3]
    if lm:
        m = lm[-1]
        bits.append(m["short"] + {"confirmed": "✓", "failed": "✗", "pending": "待確認", "open": ""}[m["confirm"]])
    for ev in res["events"]:
        if ev["i"] >= n - 3:
            bits.append(ev["label"])
    for p in res["patterns"][:1]:
        bits.append(p["name"].split("（")[0] + {"forming": "形成中", "broken": "突破" if p["tone"] == "bull" else "跌破",
                                                  "fake": "假突破" if p["tone"] == "bull" else "假跌破"}[p["status"]])
    return "・".join(bits[:3])
