"""R16.0：籌碼與財報進階拆解運算引擎（純函式・不連網・不讀檔；缺資料一律回傳 None，由畫面標「★待核對」）。

完整涵蓋十大核心模組之量化與結構運算：
1. 四大維度智慧特徵標籤雲（籌碼面／價量面／基本面／技術面）
2. 六維度綜合體質健診與財務掃雷（短中長趨勢三燈號・股價評價分級・公司體質・五項掃雷）
3. 三維投資屬性適配雷達（長期存股 × 波段價值 × 短線價差 0～100% 評分與單項明細）
4. 多週期籌碼日報（1／3／5／10／20／60 日法人集中度・土洋對作／同步診斷・5日與20日滾動集中度）
5. 資券當沖五視角與公開日線加權估算融資成本／整戶維持率
6. 集保 15 級距完整籌碼金字塔與股權結構拆解（大戶／中實戶／散戶／零股族／外資／融資占比）
7. 月營收歷年 1～12 月同月季節性疊圖矩陣
8. 季報完整損益與資產負債直式矩陣（金額／季增率 QoQ／年增率 YoY）
9. 多副圖連動 K 線技術與籌碼序列（日／週／月 K 重取樣、14 種副圖對齊、區間分價量 POC 與 70% 核心密集區）
10. 清單與持股分析套件（持股風格契合度圓環・持股體檢矩陣・多維度報酬與籌碼看板）
"""
from __future__ import annotations

import math
from statistics import median
from typing import Any

from . import chips

REFRESH_REVISION = "11120-r171"

TDCC_TIERS: tuple[tuple[int, str, str], ...] = (
    (1, "1～999 股（零股）", "散戶"),
    (2, "1～5 張", "散戶"),
    (3, "5～10 張", "散戶"),
    (4, "10～15 張", "散戶"),
    (5, "15～20 張", "散戶"),
    (6, "20～30 張", "散戶"),
    (7, "30～40 張", "散戶"),
    (8, "40～50 張", "散戶"),
    (9, "50～100 張", "中實戶"),
    (10, "100～200 張", "中實戶"),
    (11, "200～400 張", "中實戶"),
    (12, "400～600 張", "大戶"),
    (13, "600～800 張", "大戶"),
    (14, "800～1,000 張", "大戶"),
    (15, "1,000 張以上（千張大戶）", "大戶"),
)


def _clamp(v: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, float(v)))


def _lerp_score(val: float | None, pts: list[tuple[float, float]]) -> int | None:
    """依分段折線點 [(x0, s0), (x1, s1), ...] 線性插值 0～100 分；缺值回 None。"""
    if val is None or not math.isfinite(float(val)):
        return None
    v = float(val)
    if v <= pts[0][0]:
        return round(_clamp(pts[0][1]))
    for (x0, s0), (x1, s1) in zip(pts, pts[1:]):
        if v <= x1:
            if abs(x1 - x0) < 1e-12:
                return round(_clamp(s1))
            t = (v - x0) / (x1 - x0)
            return round(_clamp(s0 + t * (s1 - s0)))
    return round(_clamp(pts[-1][1]))


def _ma(closes: list[float], n: int) -> float | None:
    if not closes or len(closes) < n:
        return None
    sub = closes[-n:]
    return None if any(v is None for v in sub) else sum(sub) / n


# ---------------------------------------------------------------- 1. 智慧特徵標籤雲
def smart_tags(stock: dict, price: dict | None, x: dict, etf: bool = False) -> list[dict[str, str]]:
    """四大維度（籌碼／價量／基本／技術）動態特徵膠囊，僅列出有明確數據支撐之特徵。"""
    tags: list[dict[str, str]] = []

    def add(group: str, label: str, tone: str):
        tags.append(dict(group=group, label=label, tone=tone))

    f5, t5, s5 = x.get("f5"), x.get("t5"), x.get("s5")
    if None not in (f5, t5, s5):
        if f5 > 0 and t5 > 0 and s5 > 0:
            add("籌碼", "三大法人同步買超", "up")
        elif f5 < 0 and t5 < 0 and s5 < 0:
            add("籌碼", "三大法人同步賣超", "dn")
        elif f5 > 0 > t5 and abs(f5) >= 50 and abs(t5) >= 50:
            add("籌碼", "外資買・投信賣（土洋對作）", "na")
        elif t5 > 0 > f5 and abs(t5) >= 50 and abs(f5) >= 50:
            add("籌碼", "投信買・外資賣（土洋對作）", "na")

    if abs(x.get("f_run") or 0) >= 3:
        r = x["f_run"]
        add("籌碼", f"外資連{abs(r)}日{'買超' if r > 0 else '賣超'}", "up" if r > 0 else "dn")
    if abs(x.get("t_run") or 0) >= 3:
        r = x["t_run"]
        add("籌碼", f"投信連{abs(r)}日{'買超' if r > 0 else '賣超'}", "up" if r > 0 else "dn")
    if (x.get("fr") or 0) >= 40:
        add("籌碼", f"外資高持股 {x['fr']:.1f}%", "up")
    big = x.get("big")
    if big and big.get("big") is not None:
        if big["big"] >= 60:
            add("籌碼", f"千張大戶高持股 {big['big']:.1f}%", "up")
        if big.get("chg") is not None and abs(big["chg"]) >= 0.2:
            add("籌碼", f"大戶{'增持' if big['chg'] > 0 else '減碼'} {big['chg']:+.2f}%", "up" if big["chg"] > 0 else "dn")
    if x.get("mg20") is not None:
        if x["mg20"] <= -5:
            add("籌碼", f"融資減肥 {x['mg20']:+.1f}%", "up")
        elif x["mg20"] >= 10 and (x.get("px20") or 0) < 0:
            add("籌碼", "融資逆勢增加", "dn")
    if (x.get("day5") or 0) >= 35:
        add("籌碼", f"當沖熱絡 {x['day5']:.0f}%", "dn")

    tr = x.get("traits") or {}
    volx = tr.get("volx")
    closes = (price or {}).get("close") or []
    day_chg = (closes[-1] - closes[-2]) if len(closes) >= 2 else 0.0
    if volx is not None:
        if volx >= 1.5:
            add("價量", f"量增 {volx:.1f} 倍", "up" if day_chg >= 0 else "dn")
        elif volx <= 0.65:
            add("價量", f"量縮 {(1 - volx) * 100:.0f}%", "na")
    if tr.get("high"):
        add("價量", f"創 {tr['high']} 日新高", "up")
    elif tr.get("low"):
        add("價量", f"創 {tr['low']} 日新低", "dn")
    if abs(tr.get("run") or 0) >= 3:
        rn = tr["run"]
        add("價量", f"連{abs(rn)}日收{'漲' if rn > 0 else '跌'}", "up" if rn > 0 else "dn")

    ma5 = _ma(closes, 5)
    ma20, ma60, cl = x.get("ma20"), x.get("ma60"), x.get("close")
    if None not in (cl, ma5, ma20, ma60):
        if cl > ma5 > ma20 > ma60:
            add("技術", "均線多頭排列", "up")
        elif cl < ma5 < ma20 < ma60:
            add("技術", "均線空頭排列", "dn")
        else:
            add("技術", "月線之上" if cl >= ma20 else "月線之下", "up" if cl >= ma20 else "dn")

    if not etf:
        rev = x.get("rev")
        if rev and rev.get("high"):
            add("基本", "單月營收創新高", "up")
        if (x.get("rev3") or 0) >= 20:
            add("基本", f"營收高成長 +{x['rev3']:.1f}%", "up")
        elif (x.get("rev_run") or 0) >= 6:
            add("基本", f"營收連{x['rev_run']}月年增", "up")
        q = x.get("q") or {}
        if (q.get("roe") or 0) >= 18:
            add("基本", f"高 ROE {q['roe']:.1f}%", "up")
        if x.get("gm_high"):
            add("基本", "毛利率創多季新高", "up")
        val = x.get("val") or {}
        if val.get("pe_rank") is not None and val["pe_rank"] <= 25:
            add("基本", f"本益比低位階 ({val['pe_rank']}百分位)", "up")
    if (x.get("div_years") or 0) >= 5:
        add("基本", f"連續配息 {x['div_years']} 年", "up")
    fill = x.get("fill") or {}
    if fill.get("n", 0) >= 3 and (fill.get("rate") or 0) >= 80:
        add("基本", f"高填息率 {fill['rate']:.0f}%", "up")

    return tags


# ---------------------------------------------------------------- 2. 六維體質健診與財務掃雷
def valuation_grade(pe: float | None, pe_rank: float | None, peer_pe: float | None = None, pb: float | None = None) -> tuple[str, str]:
    """回傳 (評價膠囊文字, tone: up|na|dn)。"""
    if pe is not None and pe_rank is not None:
        r = float(pe_rank)
        if peer_pe and peer_pe > 0:
            ratio = pe / peer_pe
            if r <= 20 and ratio <= 0.9:
                return ("便宜", "up")
            if r <= 40 and ratio <= 1.1:
                return ("合理偏低", "up")
            if r >= 85 and ratio >= 1.25:
                return ("昂貴", "dn")
        if r <= 20:
            return ("便宜", "up")
        if r <= 42:
            return ("合理偏低", "up")
        if r <= 68:
            return ("合理", "na")
        if r <= 85:
            return ("偏高", "dn")
        return ("昂貴", "dn")
    if pe is not None and peer_pe and peer_pe > 0:
        ratio = pe / peer_pe
        return ("合理偏低", "up") if ratio <= 0.85 else ("偏高", "dn") if ratio >= 1.3 else ("合理", "na")
    if pb is not None:
        return ("淨值偏低", "up") if pb < 1.2 else ("淨值偏高", "dn") if pb > 6.0 else ("合理", "na")
    return ("★待核對", "na")


def is_active_etf(code: str) -> bool:
    """主動式 ETF 的代號以 A 結尾（例如 00981A）；由經理人選股，不追蹤指數。"""
    return str(code).startswith("00") and str(code).endswith("A")


def quality_grade(roe: float | None, rev3: float | None, eps: float | None, nonop_pct: float | None = None, debt_pct: float | None = None, etf: bool = False, active: bool = False, warned: bool = False) -> tuple[str, str]:
    """回傳 (公司體質評級: 優良|普通|留意|★待核對, tone)。ETF 沒有公司體質，只標示類型。
    warned：有任何一項財務警示（虧損、業外過高、負債過高、配息過高）時，最高只給普通。"""
    if etf and active:
        return ("主動式 ETF", "na")
    if etf:
        return ("指數分散", "up")
    if roe is None and eps is None and rev3 is None:
        return ("★待核對", "na")
    if (eps is not None and eps <= 0) or (roe is not None and roe < 4):
        return ("留意", "dn")
    pts = 0
    if (roe or 0) >= 15:
        pts += 2
    elif (roe or 0) >= 8:
        pts += 1
    if (rev3 or 0) >= 10:
        pts += 2
    elif (rev3 or 0) >= 0:
        pts += 1
    if nonop_pct is not None and nonop_pct >= 50:
        pts -= 1
    if debt_pct is not None and debt_pct >= 70:
        pts -= 1
    if pts >= 3 and not warned:
        return ("優良", "up")
    if pts >= 1:
        return ("普通", "na")
    return ("留意", "dn")


def money_flags(q: dict, payout: float | None) -> list[str]:
    """財務警示（不含籌碼面）。只要有一項，體質評級最高為普通。"""
    out = []
    if q.get("ttm_eps") is not None and q["ttm_eps"] <= 0:
        out.append(f"近四季每股盈餘為負（{q['ttm_eps']:.2f} 元），處於虧損狀態")
    if q.get("nonop_pct") is not None and q["nonop_pct"] >= 50:
        out.append(f"業外占稅前淨利達 {q['nonop_pct']:.0f}%，本業獲利純度偏低")
    if q.get("debt_pct") is not None and q["debt_pct"] >= 70:
        out.append(f"負債比達 {q['debt_pct']:.0f}%（一般製造與科技業宜留意財務槓桿）")
    if payout is not None and payout > 85:
        out.append(f"配息率達 {payout:.0f}%，" + ("配出去的現金比賺的多，要留意能不能持續" if payout > 100 else "大部分盈餘都配出去，保留給未來的不多"))
    return out


def health_check(stock: dict, price: dict | None, x: dict, etf: bool = False) -> dict[str, Any]:
    """六維綜合健診矩陣＋短中長趨勢三燈號＋財務與籌碼掃雷。"""
    closes = (price or {}).get("close") or []
    cl = x.get("close")
    ma5, ma20, ma60 = _ma(closes, 5), x.get("ma20"), x.get("ma60")

    def trend_pill(label: str, ma: float | None) -> dict[str, Any]:
        if cl is None or ma is None or ma <= 0:
            return dict(name=label, word="★待核對", tone="na", gap=None, ma=None)
        gap = (cl / ma - 1.0) * 100.0
        return dict(name=label, word="偏強" if gap >= 0 else "偏弱", tone="up" if gap >= 0 else "dn", gap=gap, ma=ma)

    trends = [trend_pill("短線 (5MA)", ma5), trend_pill("中線 (20MA)", ma20), trend_pill("長線 (60MA)", ma60)]
    val = x.get("val") or {}
    q = x.get("q") or {}
    v_word, v_tone = valuation_grade(val.get("pe"), val.get("pe_rank"), x.get("peer_pe"), val.get("pb"))
    money = [] if etf else money_flags(q, x.get("payout"))
    q_word, q_tone = quality_grade(q.get("roe"), x.get("rev3"), q.get("ttm_eps"), q.get("nonop_pct"), q.get("debt_pct"), etf=etf, active=is_active_etf(stock.get("code", "")), warned=bool(money))

    # 五項財務與籌碼掃雷
    flags: list[str] = list(money)
    if x.get("mg20") is not None and x.get("px20") is not None and x["mg20"] >= 10 and x["px20"] < 0:
        flags.append(f"近 20 日股價回檔 {x['px20']:+.1f}% 但融資逆勢增加 {x['mg20']:+.1f}%，散戶攤平籌碼凌亂")

    # 綜合一句話評語
    parts: list[str] = []
    big = x.get("big")
    if big and big.get("big") is not None:
        parts.append(f"千張大戶持股 {big['big']:.1f}%")
    if x.get("all5") is not None:
        parts.append(f"三大法人近 5 日{'合計買超' if x['all5'] > 0 else '合計賣超' if x['all5'] < 0 else '買賣持平'} {abs(x['all5']):,.0f} 張")
    if v_word != "★待核對":
        parts.append(f"目前歷史評價屬「{v_word}」")
    if not etf and x.get("rev3") is not None:
        parts.append(f"近 3 月營收{'年增' if x['rev3'] >= 0 else '年減'} {abs(x['rev3']):.1f}%")
    if (x.get("div_years") or 0) > 0:
        parts.append(f"連續 {x['div_years']} 年配息")
    verdict = "，".join(parts) + "。" if parts else "★待核對（部分核心資料尚未齊全）。"

    rows = chips.checks(x, etf)
    good = [r for r in rows if r["state"] == "good"]
    bad = [r for r in rows if r["state"] == "bad"]
    advantage = "多方優勢" if len(good) >= len(bad) + 2 else ("空方優勢" if len(bad) >= len(good) + 2 else "多空拉鋸")
    adv_tone = "up" if advantage == "多方優勢" else ("dn" if advantage == "空方優勢" else "na")

    return dict(
        verdict=verdict,
        trends=trends,
        val_badge=(v_word, v_tone),
        quality_badge=(q_word, q_tone),
        red_flags=flags,
        scan_clean=len(flags) == 0,
        good_count=len(good),
        bad_count=len(bad),
        advantage=(advantage, adv_tone),
    )


# ---------------------------------------------------------------- 3. 三維投資屬性雷達
def style_profile(stock: dict, price: dict | None, x: dict, etf: bool = False) -> dict[str, Any]:
    """計算『長期存股 × 波段價值 × 短線價差』三維適配度（0～100%）與逐項得分明細。"""
    val = x.get("val") or {}
    q = x.get("q") or {}
    fill = x.get("fill") or {}
    tr = x.get("traits") or {}
    closes = (price or {}).get("close") or []

    # 年化波動率 (%)
    vola = None
    if len(closes) >= 22:
        rets = [closes[i] / closes[i - 1] - 1.0 for i in range(max(1, len(closes) - 60), len(closes)) if closes[i - 1] > 0]
        if len(rets) >= 15:
            mean_r = sum(rets) / len(rets)
            var = sum((r - mean_r) ** 2 for r in rets) / (len(rets) - 1)
            vola = math.sqrt(var) * math.sqrt(252.0) * 100.0

    def pack(items: list[tuple[str, str, int | None]]) -> tuple[int | None, list[dict[str, Any]]]:
        valid_scores = [sc for _, _, sc in items if sc is not None]
        avg = round(sum(valid_scores) / len(valid_scores)) if len(valid_scores) >= 2 else None
        detail = [dict(name=nm, value=txt, score=sc) for nm, txt, sc in items]
        return avg, detail

    # (A) 長期存股
    qs = chips.quarters(stock)
    pos_q_pct = (sum(1 for r in qs[-12:] if (r.get("eps") or 0) > 0) / len(qs[-12:]) * 100.0) if len(qs) >= 4 else None
    lt_items = [
        ("連續配息年數", f"{x.get('div_years', 0)} 年", _lerp_score(x.get("div_years"), [(0, 10), (3, 45), (5, 72), (10, 96)])),
        ("近 5 年填息率", f"{fill['rate']:.0f}%" if fill.get("n", 0) >= 2 else "★待核對", _lerp_score(fill.get("rate") if fill.get("n", 0) >= 2 else None, [(0, 15), (50, 55), (80, 85), (100, 98)])),
        ("官方現金殖利率", f"{val['dy']:.2f}%" if val.get("dy") is not None else "★待核對", _lerp_score(val.get("dy"), [(0, 15), (1.5, 45), (3.5, 76), (5.5, 96)])),
        ("低波動穩定度", f"年化波動 {vola:.1f}%" if vola is not None else "★待核對", _lerp_score(vola, [(15, 96), (25, 80), (40, 52), (65, 20)])),
    ]
    if not etf:
        lt_items.append(("近四季 ROE", f"{q['roe']:.1f}%" if q.get("roe") is not None else "★待核對", _lerp_score(q.get("roe"), [(0, 15), (8, 55), (15, 82), (25, 98)])))
        lt_items.append(("近 12 季獲利穩定度", f"正獲利季占比 {pos_q_pct:.0f}%" if pos_q_pct is not None else "★待核對", _lerp_score(pos_q_pct, [(25, 15), (50, 45), (85, 80), (100, 98)])))

    # (B) 波段價值
    ttm_yoy = chips.pct(q.get("ttm_eps"), x.get("ttm_prev")) if not etf else None
    pe_rank = val.get("pe_rank")
    v20 = chips.tail_sum(chips.volumes(stock, price), 20)
    inst20_pct = ((x["f20"] + x["t20"]) / v20 * 100.0) if (x.get("f20") is not None and x.get("t20") is not None and v20) else None
    sv_items = [
        ("本益比 3 年位階", f"{val['pe']:.1f} 倍（{pe_rank} 百分位）" if (val.get("pe") is not None and pe_rank is not None) else "★待核對",
         _lerp_score(100 - pe_rank if pe_rank is not None else None, [(10, 20), (40, 58), (70, 84), (90, 96)])),
        ("法人 20 日籌碼占量", f"{inst20_pct:+.1f}%" if inst20_pct is not None else "★待核對", _lerp_score(inst20_pct, [(-6, 18), (0, 52), (3, 78), (8, 96)])),
    ]
    if not etf:
        sv_items.extend([
            ("近 3 月營收年增率", f"{x['rev3']:+.1f}%" if x.get("rev3") is not None else "★待核對", _lerp_score(x.get("rev3"), [(-15, 15), (0, 48), (15, 78), (40, 98)])),
            ("近四季 EPS 年增率", f"{ttm_yoy:+.1f}%" if ttm_yoy is not None else "★待核對", _lerp_score(ttm_yoy, [(-20, 15), (0, 50), (20, 82), (50, 98)])),
            ("營業利益率", f"{q['om']:.1f}%" if q.get("om") is not None else "★待核對", _lerp_score(q.get("om"), [(0, 20), (10, 60), (25, 85), (45, 98)])),
        ])
    else:
        gap60 = chips.pct(x.get("close"), x.get("ma60"))
        sv_items.append(("季線趨勢乖離", f"{gap60:+.1f}%" if gap60 is not None else "★待核對", _lerp_score(gap60, [(-10, 25), (0, 60), (6, 85), (15, 92)])))

    # (C) 短線價差
    gap20 = chips.pct(x.get("close"), x.get("ma20"))
    v5 = chips.tail_sum(chips.volumes(stock, price), 5)
    inst5_pct = (x["all5"] / v5 * 100.0) if (x.get("all5") is not None and v5) else None
    st_items = [
        ("月線動能位階", f"{gap20:+.1f}%" if gap20 is not None else "★待核對", _lerp_score(gap20, [(-8, 18), (-1, 45), (2, 76), (8, 94)])),
        ("量能放大倍數 (20MA)", f"{tr['volx']:.2f} 倍" if tr.get("volx") is not None else "★待核對", _lerp_score(tr.get("volx"), [(0.5, 28), (1.0, 58), (1.6, 84), (2.5, 96)])),
        ("三大法人 5 日集中度", f"{inst5_pct:+.1f}%" if inst5_pct is not None else "★待核對", _lerp_score(inst5_pct, [(-8, 15), (0, 50), (4, 80), (10, 96)])),
        ("創新高突破力道", f"創 {tr['high']} 日新高" if tr.get("high") else ("創低整理" if tr.get("low") else "區間震盪"),
         95 if (tr.get("high") or 0) >= 60 else (78 if (tr.get("high") or 0) >= 20 else (25 if tr.get("low") else 52))),
    ]

    lt_sc, lt_det = pack(lt_items)
    sv_sc, sv_det = pack(sv_items)
    st_sc, st_det = pack(st_items)

    scores = {"波段價值": sv_sc, "長期存股": lt_sc, "短線價差": st_sc}
    ranked = sorted(((k, v) for k, v in scores.items() if v is not None), key=lambda kv: kv[1], reverse=True)
    fits = [k for k, v in ranked if v >= 65] or ([ranked[0][0]] if ranked else [])

    return dict(
        scores=scores,
        best=ranked[0][0] if ranked else "★待核對",
        best_score=ranked[0][1] if ranked else None,
        fits=fits,
        details={"波段價值": sv_det, "長期存股": lt_det, "短線價差": st_det},
    )


def snapshot(stock: dict, price: dict | None, x: dict, etf: bool = False) -> dict[str, Any]:
    """每晚收盤後算好的一份屬性與體質。個股頁與持股體檢共用，兩頁不會各算各的。"""
    return dict(day=x.get("day"), **style_profile(stock, price, x, etf), quality_badge=list(health_check(stock, price, x, etf)["quality_badge"]))


def shared_profile(stock: dict, price: dict | None, x: dict, etf: bool = False) -> dict[str, Any]:
    """優先用每晚算好的那一份；清單外的股票或尚未產生時才當場計算。"""
    s = stock.get("style")
    return s if s and s.get("day") and s["day"] == x.get("day") else style_profile(stock, price, x, etf)


def index_row_style(r: dict) -> dict[str, Any]:
    """由 index.json 單列快速計算三維屬性、評價膠囊與體質評級（供 清單持股風格契合度與體檢使用）。"""
    etf = bool(r.get("etf"))
    lt = [
        _lerp_score(r.get("div_years"), [(0, 10), (3, 45), (5, 72), (10, 96)]),
        _lerp_score(r.get("fill"), [(0, 15), (50, 55), (80, 85), (100, 98)]),
        _lerp_score(r.get("dy"), [(0, 15), (1.5, 45), (3.5, 76), (5.5, 96)]),
        _lerp_score(r.get("vola"), [(15, 96), (25, 80), (40, 52), (65, 20)]),
    ]
    if not etf:
        lt.append(_lerp_score(r.get("roe"), [(0, 15), (8, 55), (15, 82), (25, 98)]))

    pe_rank = r.get("pe_rank")
    inst5 = (r.get("f5v") or 0) + (r.get("t5v") or 0) if (r.get("f5v") is not None or r.get("t5v") is not None) else None
    sv = [
        _lerp_score(100 - pe_rank if pe_rank is not None else None, [(10, 20), (40, 58), (70, 84), (90, 96)]),
        _lerp_score(inst5, [(-6, 20), (0, 52), (3, 78), (8, 96)]),
    ]
    if not etf:
        sv.append(_lerp_score(r.get("rev3"), [(-15, 15), (0, 48), (15, 78), (40, 98)]))
        sv.append(_lerp_score(r.get("roe"), [(0, 15), (8, 55), (15, 82), (25, 98)]))
    else:
        sv.append(_lerp_score(r.get("r63"), [(-10, 25), (0, 58), (8, 84), (18, 94)]))

    st_list = [
        _lerp_score(r.get("r21"), [(-10, 20), (0, 52), (6, 80), (15, 95)]),
        _lerp_score(r.get("volx"), [(0.5, 28), (1.0, 58), (1.6, 84), (2.5, 96)]),
        _lerp_score(inst5, [(-8, 15), (0, 50), (4, 80), (10, 96)]),
        95 if (r.get("high") or 0) >= 60 else (78 if (r.get("high") or 0) >= 20 else 50),
    ]

    def avg(xs):
        v = [a for a in xs if a is not None]
        return round(sum(v) / len(v)) if len(v) >= 2 else None

    scores = {"波段價值": avg(sv), "長期存股": avg(lt), "短線價差": avg(st_list)}
    ranked = sorted(((k, v) for k, v in scores.items() if v is not None), key=lambda kv: kv[1], reverse=True)
    v_word, v_tone = valuation_grade(r.get("pe"), r.get("pe_rank"), r.get("peer_pe"), r.get("pb"))
    q_word, q_tone = quality_grade(r.get("roe"), r.get("rev3"), r.get("eps"), etf=etf, active=str(r.get("name", "")).startswith("主動"),
                                   warned=not etf and bool(money_flags({"ttm_eps": r.get("eps")}, r.get("payout"))))
    done = r.get("style")
    if done:                       # 與個股頁同一份結果；下方只在舊資料還沒有時才用
        scores = done["scores"]
        ranked = [(done["best"], done["best_score"])] if done["best_score"] is not None else []
        q_word, q_tone = done["quality_badge"]
    chip_word, chip_tone = (
        ("★待核對", "na") if inst5 is None else
        ("大買", "up") if inst5 >= 6 else
        ("偏買", "up") if inst5 >= 1.5 else
        ("大賣", "dn") if inst5 <= -6 else
        ("偏賣", "dn") if inst5 <= -1.5 else
        ("中立", "na")
    )
    return dict(
        scores=scores,
        best=ranked[0][0] if ranked else "無明顯特徵",
        best_score=ranked[0][1] if ranked else None,
        val_badge=(v_word, v_tone),
        quality_badge=(q_word, q_tone),
        chip_badge=(chip_word, chip_tone),
    )


# ---------------------------------------------------------------- 4. 多週期籌碼日報 & 土洋對作
def chip_daily_report(stock: dict, price: dict | None, window: int = 5) -> dict[str, Any]:
    """支援 1 / 3 / 5 / 10 / 20 / 60 日區間法人籌碼集中度、土洋對作判讀與 5日/20日滾動集中度序列。"""
    d = stock["d"]
    dates = d["dates"]
    vols = chips.volumes(stock, price)
    w = max(1, min(int(window), max(1, len(dates))))

    f_net = chips.tail_sum(d["f"], w)
    t_net = chips.tail_sum(d["t"], w)
    s_net = chips.tail_sum(d["s"], w)
    all_net = (f_net + t_net + s_net) if None not in (f_net, t_net, s_net) else None
    vol_sum = chips.tail_sum(vols, w)
    dt_sum = chips.tail_sum(d["dt"], w)
    conc_pct = (all_net / vol_sum * 100.0) if (all_net is not None and vol_sum and vol_sum > 0) else None
    dt_pct = (dt_sum / vol_sum * 100.0) if (dt_sum is not None and vol_sum and vol_sum > 0) else None

    sh = stock.get("shares")
    share_pct = (all_net * 1000.0 / sh * 100.0) if (all_net is not None and sh) else None
    turn_pct = (vol_sum * 1000.0 / sh * 100.0) if (vol_sum is not None and sh) else None

    if conc_pct is None and all_net is None:
        posture = ("★待核對", "na")
    else:
        ref = conc_pct if conc_pct is not None else (1.0 if (all_net or 0) > 0 else -1.0 if (all_net or 0) < 0 else 0.0)
        posture = (
            ("大買", "up") if ref >= 8.0 else
            ("偏買", "up") if ref >= 1.5 else
            ("大賣", "dn") if ref <= -8.0 else
            ("偏賣", "dn") if ref <= -1.5 else
            ("中立", "na")
        )

    # 土洋對作／同步／轉向智慧判讀
    f_turn = chips.turned(d["f"])
    if None in (f_net, t_net, s_net):
        reg_title, reg_desc, reg_tone = "法人動向待核對", "區間內有缺漏日期，暫不判定土洋對作或同步方向。", "na"
    elif f_net > 0 and t_net > 0 and s_net >= 0:
        reg_title = "三大法人同步偏多"
        reg_desc = f"近 {w} 日三大法人合計買超 {all_net:+,.0f} 張（外資 {f_net:+,.0f}、投信 {t_net:+,.0f}），土洋方向一致。"
        reg_tone = "up"
    elif f_net < 0 and t_net < 0 and s_net <= 0:
        reg_title = "三大法人同步調節"
        reg_desc = f"近 {w} 日三大法人合計賣超 {abs(all_net):,.0f} 張（外資 {f_net:+,.0f}、投信 {t_net:+,.0f}），籌碼偏向調節。"
        reg_tone = "dn"
    elif f_net > 0 > t_net:
        reg_title = "外資買・投信賣（土洋對作）"
        reg_desc = f"近 {w} 日外資買超 {f_net:+,.0f} 張，但投信賣超 {abs(t_net):,.0f} 張，土洋籌碼分歧。"
        reg_tone = "up" if all_net >= 0 else "na"
    elif t_net > 0 > f_net:
        reg_title = "投信買・外資賣（內資承接・土洋對作）"
        reg_desc = f"近 {w} 日外資賣超 {abs(f_net):,.0f} 張，投信逆勢買超 {t_net:+,.0f} 張形成土洋對作。"
        reg_tone = "up" if all_net >= 0 else "dn"
    else:
        reg_title = "法人買賣互見"
        reg_desc = f"近 {w} 日三大法人合計 {all_net:+,.0f} 張（外資 {f_net:+,.0f}、投信 {t_net:+,.0f}、自營 {s_net:+,.0f}）。"
        reg_tone = "up" if all_net > 0 else ("dn" if all_net < 0 else "na")
    if f_turn <= -3:
        reg_desc += f" 最新一日外資結束連 {abs(f_turn)} 日賣超轉為買超。"
    elif f_turn >= 3:
        reg_desc += f" 最新一日外資結束連 {f_turn} 日買超轉為賣超。"

    # 5 日與 20 日滾動法人籌碼集中度 (%)
    total_daily = [None if None in v else sum(v) for v in zip(d["f"], d["t"], d["s"])]
    c5, c20 = [], []
    for i in range(len(dates)):
        for span, dest in ((5, c5), (20, c20)):
            if i + 1 < span:
                dest.append(None)
            else:
                seg_i = total_daily[i + 1 - span:i + 1]
                seg_v = vols[i + 1 - span:i + 1]
                if None in seg_i or None in seg_v or sum(seg_v) <= 0:
                    dest.append(None)
                else:
                    dest.append(sum(seg_i) / sum(seg_v) * 100.0)

    return dict(
        window=w,
        f_net=f_net,
        t_net=t_net,
        s_net=s_net,
        all_net=all_net,
        vol_sum=vol_sum,
        conc_pct=conc_pct,
        share_pct=share_pct,
        turn_pct=turn_pct,
        dt_pct=dt_pct,
        posture=posture,
        regime=dict(title=reg_title, desc=reg_desc, tone=reg_tone),
        conc5=c5,
        conc20=c20,
    )


# ---------------------------------------------------------------- 5. 資券五視角 & 估算融資維持率
def margin_analytics(stock: dict, price: dict | None) -> dict[str, Any]:
    """計算融資／融券增減、券資比、借券賣出、當沖占比，以及近 60 日加權估算融資成本與維持率。"""
    d = stock["d"]
    dates = d["dates"]
    vols = chips.volumes(stock, price)
    cl_aligned = [dict(zip(price["days"], price["close"])).get(dt) for dt in dates] if price else [None] * len(dates)

    mg, ms, sl, dt = d["mg"], d["ms"], d["sl"], d["dt"]
    mg_diff = [None, *(b - a if a is not None and b is not None else None for a, b in zip(mg, mg[1:]))]
    ms_diff = [None, *(b - a if a is not None and b is not None else None for a, b in zip(ms, ms[1:]))]
    sr = [s / m * 100.0 if (s is not None and m and m > 0) else None for m, s in zip(mg, ms)]
    dt_pct = [a / v * 100.0 if (a is not None and v and v > 0) else None for a, v in zip(dt, vols)]

    sh = stock.get("shares")
    mg_last = mg[-1] if mg else None
    mg_share_pct = (mg_last * 1000.0 / sh * 100.0) if (mg_last is not None and sh) else None

    # 依近 60 日收盤與融資增加張數加權估算融資均價（若無增加日則取近 60 日均價）
    est_cost = None
    est_maint = None
    w_px, w_tot = 0.0, 0.0
    for px, df_m in zip(cl_aligned[-60:], mg_diff[-60:]):
        if px is not None and px > 0:
            wt = max(float(df_m), 0.0) + 1.0 if df_m is not None else 1.0
            w_px += px * wt
            w_tot += wt
    if w_tot > 0 and mg_last and mg_last >= 50:
        est_cost = w_px / w_tot
        last_px = next((p for p in reversed(cl_aligned) if p is not None), None)
        if last_px and est_cost > 0:
            # 台股一般上市櫃融資成數 6 成：借入金額 ≈ 0.6 × 成本 -> 維持率 = 現價 / (0.6 × 成本) × 100%
            est_maint = last_px / (est_cost * 0.6) * 100.0

    return dict(
        mg_diff=mg_diff,
        ms_diff=ms_diff,
        short_ratio=sr,
        dt_ratio=dt_pct,
        mg_share_pct=mg_share_pct,
        est_cost=est_cost,
        est_maint_pct=est_maint,
    )


# ---------------------------------------------------------------- 6. 集保 15 級距金字塔 & 股權結構
def tdcc_15_tiers(stock: dict) -> list[dict[str, Any]]:
    """回傳最新一週集保 15 級距完整明細（含較上一週占比與人數變化）。"""
    h = stock.get("h") or []
    if not h:
        return []
    day, pcts, counts = h[-1]
    prev_pcts = h[-2][1] if len(h) >= 2 else None
    prev_counts = h[-2][2] if len(h) >= 2 else None
    out = []
    for idx, label, bucket in TDCC_TIERS:
        i = idx - 1
        p = float(pcts[i])
        n = int(counts[i])
        dp = (p - float(prev_pcts[i])) if prev_pcts is not None else None
        dn = (n - int(prev_counts[i])) if prev_counts is not None else None
        out.append(dict(level=idx, label=label, bucket=bucket, pct=p, holders=n, diff_pct=dp, diff_holders=dn, day=day))
    return out


def ownership_breakdown(stock: dict, x: dict) -> dict[str, Any]:
    """彙整總發行張數、外資持股張數與占比、融資／借券占股本比，以及集保三大群體 100% 結構。"""
    sh = stock.get("shares")
    total_lots = int(round(sh / 1000.0)) if sh else None
    fr = x.get("fr")
    foreign_lots = int(round(total_lots * fr / 100.0)) if (total_lots and fr is not None) else None
    mg = x.get("mg")
    mg_pct = (mg / total_lots * 100.0) if (total_lots and mg is not None) else None
    sl_list = stock["d"].get("sl") or []
    sl = sl_list[-1] if sl_list else None
    sl_pct = (sl / total_lots * 100.0) if (total_lots and sl is not None) else None
    return dict(
        total_lots=total_lots,
        foreign_pct=fr,
        foreign_lots=foreign_lots,
        foreign_chg20_pp=x.get("fr20"),
        margin_lots=mg,
        margin_pct=mg_pct,
        sbl_lots=sl,
        sbl_pct=sl_pct,
    )


# ---------------------------------------------------------------- 7. 營收季節性疊圖 & 8. 損益矩陣
def revenue_seasonal(stock: dict, max_years: int = 4) -> dict[int, list[float | None]]:
    """整理最近 N 年 1～12 月營收（億元），供歷年同月季節性走勢疊圖比較。"""
    rows = chips.revenue(stock)
    by_year: dict[int, list[float | None]] = {}
    for r in rows:
        y, m = map(int, r["ym"].split("-"))
        by_year.setdefault(y, [None] * 12)[m - 1] = round(r["rev"] / 100.0, 2)
    years = sorted(by_year)[-max_years:]
    return {y: by_year[y] for y in years}


LOW_BASE, LOW_BASE_PCT = "基期過低", 1000.0      # 對照期太小時，百分比沒有比較意義


def statement_matrix(stock: dict, mode: str = "金額", max_quarters: int = 8) -> tuple[list[str], list[list[Any]]]:
    """直式財報科目 × 橫向季度矩陣。mode: '金額' | '季增率' | '年增率'。金額單位：億元。"""
    qs = chips.quarters(stock)
    if not qs:
        return [], []
    by_q = {r["q"]: r for r in qs}
    recent = list(reversed(qs[-max_quarters:]))
    head = ["科目", *(r["q"] for r in recent)]

    specs = [
        ("營業收入（億）", "rev", True),
        ("營業毛利（億）", "gross", True),
        ("營業利益（億）", "op", True),
        ("業外收支（億）", "nonop", True),
        ("稅前純益（億）", "pretax", True),
        ("母公司淨利（億）", "net", True),
        ("每股盈餘（元）", "eps", False),
        ("毛利率（%）", "gm", False),
        ("營業利益率（%）", "om", False),
        ("稅後淨利率（%）", "nm", False),
        ("近四季 ROE（%）", "roe", False),
        ("負債比（%）", "debt_pct", False),
    ]

    def prev_q_name(qname: str) -> str:
        y, qn = int(qname[:4]), int(qname[5])
        return f"{y - 1}Q4" if qn == 1 else f"{y}Q{qn - 1}"

    rows_out: list[list[Any]] = []
    for label, key, to_yi in specs:
        line: list[Any] = [label]
        for r in recent:
            cur = r.get(key)
            if cur is None:
                line.append(None)
                continue
            if mode == "金額":
                val = cur / 100.0 if to_yi else cur
                fmt_txt = f"{val:,.1f}" if to_yi else (f"{val:,.2f}" if key == "eps" else f"{val:,.1f}%")
                line.append((val, fmt_txt) if key in ("eps", "nonop") else fmt_txt)
            else:
                ref_q = by_q.get(prev_q_name(r["q"])) if mode == "季增率" else r.get("yoy")
                ref = ref_q.get(key) if ref_q else None
                if key in ("gm", "om", "nm", "roe", "debt_pct"):
                    diff = (cur - ref) if ref is not None else None
                    line.append(None if diff is None else (diff, f"{diff:+.1f} pp"))
                else:
                    g = chips.pct(cur, ref) if (ref is not None and ref > 0) else None
                    line.append(None if g is None else LOW_BASE if abs(g) >= LOW_BASE_PCT else (g, f"{g:+.1f}%"))
        rows_out.append(line)
    return head, rows_out


# ---------------------------------------------------------------- 9. 多副圖 K 線、重取樣與區間分價量
def period_key(day: str, tf: str) -> str:
    if tf == "月":
        return day[:7]
    y, w, _ = chips.date.fromisoformat(day).isocalendar()
    return f"{y}-W{w:02d}"


def period_subpanel(stock: dict, p_tf: dict, view_days: list[str], kind: str) -> tuple[str, str, list[float | None], str] | None:
    """週 K／月 K 的籌碼副圖。買賣超、融資增減與當沖要整段加總；餘額與持股比率取期末值。

    期間內缺任何一天就回 None，不用部分天數冒充整段；最近一根算到最新籌碼日為止。
    """
    d, tf, spans = stock["d"], p_tf["tf"], p_tf["spans"]
    dates = d["dates"]
    if not dates:
        return None
    pos = {day: i for i, day in enumerate(dates)}
    chip_days: dict[str, list[str]] = {}
    for day in dates:
        chip_days.setdefault(period_key(day, tf), []).append(day)
    first_price = next(iter(spans.values()))[0]
    # 日線與籌碼都從同一段中間開始時，無法確認前面有沒有缺，不計算
    unsure = first_price if first_price == period_key(dates[0], tf) else None

    def days_of(view: str) -> list[int] | None:
        key, traded = spans[view]
        need = sorted({*(a for a in traded if a <= dates[-1]), *chip_days.get(key, [])})
        return None if key == unsure or not need or any(a not in pos for a in need) else [pos[a] for a in need]

    def total(arr) -> list[float | None]:
        out = []
        for view in view_days:
            ix = days_of(view)
            vals = [arr[i] for i in ix] if ix else [None]
            out.append(None if None in vals else sum(vals))
        return out

    def last(arr) -> list[float | None]:
        return [arr[pos[chip_days[k][-1]]] if (k := spans[view][0]) in chip_days else None for view in view_days]

    three = [None if None in v else sum(v) for v in zip(d["f"], d["t"], d["s"])]
    flows = {"三大法人": ("三大法人買賣超", three), "外資買賣超": ("外資買賣超", d["f"]), "投信買賣超": ("投信買賣超", d["t"]), "自營商買賣超": ("自營商買賣超", d["s"]),
             "融資增減": ("融資增減", [None, *(b - a if None not in (a, b) else None for a, b in zip(d["mg"], d["mg"][1:]))])}
    if kind in flows:
        name, arr = flows[kind]
        return (f"{name}（張，{tf}合計）", "bar", total(arr), "張")
    if kind == "當沖比重":
        vols = [p_tf["day_volume"].get(day) for day in dates]
        return (f"當沖占成交量（%，{tf}平均）", "vbar", [a / v * 100.0 if a is not None and v else None for a, v in zip(total(d["dt"]), total(vols))], "%")
    ratio = [s / m * 100.0 if s is not None and m else None for m, s in zip(d["mg"], d["ms"])]
    ends = {"外資持股比率": ("外資持股比率", d["fr"], "%"), "融資餘額": ("融資餘額", d["mg"], "張"), "融券餘額": ("融券餘額", d["ms"], "張"),
            "券資比": ("券資比", ratio, "%"), "借券賣出餘額": ("借券賣出餘額", d["sl"], "張")}
    if kind in ends:
        name, arr, unit = ends[kind]
        return (f"{name}（{unit}，{tf}底）", "line", last(arr), unit)
    return None


def resample_price(price: dict | None, tf: str = "日") -> dict | None:
    """將日線重取樣為『日』『週』『月』OHLCV（張）。"""
    if not price or not price.get("days"):
        return None
    if tf == "日":
        return price
    buckets: list[tuple[str, list[int]]] = []
    for idx, d in enumerate(price["days"]):
        key = period_key(d, tf)
        if not buckets or buckets[-1][0] != key:
            buckets.append((key, [idx]))
        else:
            buckets[-1][1].append(idx)
    days, op, hi, lo, cl, vol, spans = [], [], [], [], [], {}, {}
    for key, idxs in buckets:
        last_d = price["days"][idxs[-1]]
        spans[last_d] = (key, [price["days"][i] for i in idxs])
        days.append(last_d)
        op.append(price["open"][idxs[0]])
        hi.append(max(price["high"][i] for i in idxs))
        lo.append(min(price["low"][i] for i in idxs))
        cl.append(price["close"][idxs[-1]])
        vol[last_d] = sum(price["volume"].get(price["days"][i], 0.0) for i in idxs)
    return dict(days=days, open=op, high=hi, low=lo, close=cl, volume=vol, tf=tf, spans=spans, day_volume=price["volume"])


SUBPANEL_OPTIONS: tuple[str, ...] = (
    "成交量",
    "三大法人",
    "外資買賣超",
    "投信買賣超",
    "自營商買賣超",
    "外資持股比率",
    "融資餘額",
    "融資增減",
    "融券餘額",
    "券資比",
    "借券賣出餘額",
    "當沖比重",
    "MACD 柱狀",
    "KD (K值)",
    "RSI (14)",
)


def kline_subpanel(stock: dict, full_price: dict, view_days: list[str], kind: str) -> tuple[str, str, list[float | None], str]:
    """對齊 K 線日期回傳 (標題, 圖種 bar|vbar|line, 數值序列, 單位)。"""
    if full_price.get("spans"):
        got = period_subpanel(stock, full_price, view_days, kind)
        if got:
            return got
    d = stock["d"]
    c_idx = {dt: i for i, dt in enumerate(d["dates"])}
    p_days = full_price["days"]
    p_idx = {dt: i for i, dt in enumerate(p_days)}
    closes = full_price["close"]
    highs = full_price["high"]
    lows = full_price["low"]
    vols_map = full_price["volume"]

    def from_chip(arr: list, fn=None) -> list[float | None]:
        out = []
        for dt in view_days:
            i = c_idx.get(dt)
            v = arr[i] if i is not None and i < len(arr) else None
            out.append(fn(dt, v, i) if fn else v)
        return out

    if kind == "成交量":
        return ("成交量（張）", "vbar", [vols_map.get(dt) for dt in view_days], "張")
    if kind == "三大法人":
        tot = [None if None in v else sum(v) for v in zip(d["f"], d["t"], d["s"])]
        return ("三大法人買賣超（張）", "bar", from_chip(tot), "張")
    if kind == "外資買賣超":
        return ("外資買賣超（張）", "bar", from_chip(d["f"]), "張")
    if kind == "投信買賣超":
        return ("投信買賣超（張）", "bar", from_chip(d["t"]), "張")
    if kind == "自營商買賣超":
        return ("自營商買賣超（張）", "bar", from_chip(d["s"]), "張")
    if kind == "外資持股比率":
        return ("外資持股比率（%）", "line", from_chip(d["fr"]), "%")
    if kind == "融資餘額":
        return ("融資餘額（張）", "line", from_chip(d["mg"]), "張")
    if kind == "融資增減":
        diff = [None, *(b - a if a is not None and b is not None else None for a, b in zip(d["mg"], d["mg"][1:]))]
        return ("融資單日增減（張）", "bar", from_chip(diff), "張")
    if kind == "融券餘額":
        return ("融券餘額（張）", "line", from_chip(d["ms"]), "張")
    if kind == "券資比":
        sr = [s / m * 100.0 if (s is not None and m and m > 0) else None for m, s in zip(d["mg"], d["ms"])]
        return ("券資比（%）", "line", from_chip(sr), "%")
    if kind == "借券賣出餘額":
        return ("借券賣出餘額（張）", "line", from_chip(d["sl"]), "張")
    if kind == "當沖比重":
        def _dt_r(dt, v, _):
            vol = vols_map.get(dt)
            return (v / vol * 100.0) if (v is not None and vol and vol > 0) else None
        return ("當沖占成交量（%）", "vbar", from_chip(d["dt"], _dt_r), "%")

    # 技術指標（於完整日線上計算再對齊至 view_days，避免暖機失真）
    n = len(closes)
    if kind == "MACD 柱狀":
        e12, e26, hist = 0.0, 0.0, [None] * n
        dea = 0.0
        for i, c in enumerate(closes):
            e12 = c if i == 0 else (c * 2 / 13 + e12 * 11 / 13)
            e26 = c if i == 0 else (c * 2 / 27 + e26 * 25 / 27)
            dif = e12 - e26
            dea = dif if i == 0 else (dif * 2 / 10 + dea * 8 / 10)
            if i >= 25:
                hist[i] = round(dif - dea, 3)
        return ("MACD 柱狀體 (12,26,9)", "bar", [hist[p_idx[dt]] if dt in p_idx else None for dt in view_days], "點")

    if kind == "KD (K值)":
        k_val, ks = 50.0, [None] * n
        for i in range(n):
            if i >= 8:
                hh = max(highs[i - 8:i + 1])
                ll = min(lows[i - 8:i + 1])
                rsv = ((closes[i] - ll) / (hh - ll) * 100.0) if hh > ll else 50.0
                k_val = k_val * 2 / 3 + rsv / 3
                ks[i] = round(k_val, 1)
        return ("KD 隨機指標 K(9,3)", "line", [ks[p_idx[dt]] if dt in p_idx else None for dt in view_days], "%")

    # RSI (14)
    rsis: list[float | None] = [None] * n
    avg_g = avg_l = 0.0
    for i in range(1, n):
        ch = closes[i] - closes[i - 1]
        g, ls = max(ch, 0.0), max(-ch, 0.0)
        if i <= 14:
            avg_g += g / 14.0
            avg_l += ls / 14.0
            if i == 14:
                rsis[i] = 100.0 if avg_l == 0 else round(100.0 - 100.0 / (1.0 + avg_g / avg_l), 1)
        else:
            avg_g = (avg_g * 13.0 + g) / 14.0
            avg_l = (avg_l * 13.0 + ls) / 14.0
            rsis[i] = 100.0 if avg_l == 0 else round(100.0 - 100.0 / (1.0 + avg_g / avg_l), 1)
    return ("RSI 相對強弱 (14)", "line", [rsis[p_idx[dt]] if dt in p_idx else None for dt in view_days], "%")


def volume_by_price(price: dict | None, n_days: int = 60, bins: int = 14) -> dict[str, Any]:
    """以區間典型價 (H+L+C)/3 加權成交量計算分價量分布、最大量密集價 (POC) 與 70% 核心價值區間。"""
    if not price or len(price.get("days") or []) < 5:
        return {}
    days = price["days"][-n_days:]
    hi = price["high"][-n_days:]
    lo = price["low"][-n_days:]
    cl = price["close"][-n_days:]
    vols = [float(price["volume"].get(d) or 0.0) for d in days]
    tot_vol = sum(vols)
    if tot_vol <= 0:
        return {}
    p_min, p_max = min(lo), max(hi)
    if p_max <= p_min:
        return {}
    nb = max(6, min(int(bins), 24))
    step = (p_max - p_min) / nb
    buckets = [0.0] * nb
    for h, l, c, v in zip(hi, lo, cl, vols):
        typ = (h + l + c) / 3.0
        idx = min(nb - 1, max(0, int((typ - p_min) / step)))
        buckets[idx] += v
    centers = [round(p_min + (i + 0.5) * step, 2) for i in range(nb)]
    labels = [f"{p_min + i * step:,.1f}～{p_min + (i + 1) * step:,.1f}" for i in range(nb)]
    poc_i = max(range(nb), key=lambda i: buckets[i])

    # Expand from POC until >= 70% of volume is covered
    acc = buckets[poc_i]
    left = right = poc_i
    while acc < tot_vol * 0.70 and (left > 0 or right < nb - 1):
        lv = buckets[left - 1] if left > 0 else -1.0
        rv = buckets[right + 1] if right < nb - 1 else -1.0
        if rv >= lv and right < nb - 1:
            right += 1
            acc += buckets[right]
        elif left > 0:
            left -= 1
            acc += buckets[left]
        else:
            break

    val_low = round(p_min + left * step, 2)
    val_high = round(p_min + (right + 1) * step, 2)
    poc_px = centers[poc_i]
    now_px = cl[-1]
    status = (
        "現價位於最大量密集區之上（下方具籌碼支撐）" if now_px > val_high else
        "現價位於最大量密集區之下（上方留意套牢反壓）" if now_px < val_low else
        "現價正處於 70% 核心籌碼換手密集區內"
    )
    return dict(
        labels=labels,
        centers=centers,
        volumes=[round(v, 1) for v in buckets],
        poc_index=poc_i,
        poc_price=poc_px,
        poc_label=labels[poc_i],
        va_low=val_low,
        va_high=val_high,
        close=now_px,
        status=status,
    )


# ---------------------------------------------------------------- 10. 持股風格契合度與體檢套件
def portfolio_suite(index_rows: dict, codes: list[str] | None = None, pref: str = "波段價值", market_values: dict[str, float] | None = None) -> dict[str, Any]:
    """針對使用者持股或觀察子集計算『持股風格契合度圓環』與『評價×體質×籌碼×四期報酬體檢表』。"""
    if not index_rows:
        return dict(rows=[], match_pct=0.0, dist={}, count=0)
    pick = [c for c in (codes or []) if c in index_rows]
    is_sample = False
    if not pick:
        pick = list(index_rows)[:10]
        is_sample = True

    mv_map = market_values or {}
    has_mv = any((mv_map.get(c) or 0) > 0 for c in pick)
    weights = {c: float(mv_map[c]) if has_mv and (mv_map.get(c) or 0) > 0 else 1.0 for c in pick}
    tot_w = sum(weights.values()) or 1.0

    dist = {"波段價值": [0.0, 0], "長期存股": [0.0, 0], "短線價差": [0.0, 0], "無明顯特徵": [0.0, 0]}
    matched_w = 0.0
    table_rows: list[dict[str, Any]] = []

    for c in pick:
        r = index_rows[c]
        prof = index_row_style(r)
        best = prof["best"]
        w_pct = weights[c] / tot_w * 100.0
        bucket = best if best in dist else "無明顯特徵"
        dist[bucket][0] += w_pct
        dist[bucket][1] += 1
        pref_sc = prof["scores"].get(pref)
        is_fit = bool(best == pref or (pref_sc is not None and pref_sc >= 65))
        if is_fit:
            matched_w += w_pct
        table_rows.append(dict(
            code=c,
            name=r.get("name", ""),
            px=r.get("px"),
            weight_pct=round(w_pct, 1),
            best=best,
            best_score=prof["best_score"],
            pref_score=pref_sc,
            is_fit=is_fit,
            val_badge=prof["val_badge"],
            quality_badge=prof["quality_badge"],
            chip_badge=prof["chip_badge"],
            r5=r.get("r5"),
            r21=r.get("r21"),
            r63=r.get("r63"),
            r252=r.get("r252"),
        ))

    return dict(
        is_sample=is_sample,
        pref=pref,
        count=len(table_rows),
        match_pct=round(matched_w, 1),
        dist={k: dict(weight_pct=round(v[0], 1), count=v[1]) for k, v in dist.items()},
        rows=table_rows,
    )
