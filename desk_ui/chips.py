"""R15.0：籌碼與財報全覽的純計算。不連網、不讀檔；缺資料一律回傳 None，由畫面標「★待核對」。

單檔資料格式（chips_job 產生，張＝千股、金額＝百萬元）：
  d    每日：dates 與 f 外資、t 投信、s 自營、fr 外資持股%、mg 融資餘額、ms 融券餘額、dt 當沖、sl 借券賣出餘額
  pe   估值取樣：[日期, 本益比, 股價淨值比, 殖利率]
  h    集保：[日期, [15 級占比], [15 級人數]]
  rev  月營收：[年月, 營收, 公布日]
  fin  季報：[年季, 營收, 毛利, 營業利益, 稅前, 業外, 母公司淨利, EPS, 母公司權益, 總負債]
  div  股利：[所屬期間, 現金, 股票, 除息日, 除權日, 發放日]
"""
from __future__ import annotations

from datetime import date, timedelta
from statistics import median

REFRESH_REVISION = "11120-r182"
DAILY = ("f", "t", "s", "fr", "mg", "ms", "dt", "sl")
FIN = ("q", "rev", "gross", "op", "pretax", "nonop", "net", "eps", "equity", "debt")
RULES = dict(foreign=1.0, trust=.5, ratio=.3, margin_up=10.0, margin_dn=-5.0, big=.2, day=40.0, rev=10.0, margin_pp=1.0, nonop=50.0,
             roe_hi=15.0, roe_lo=5.0, pe_lo=30, pe_hi=80, peer_lo=.8, peer_hi=1.3, payout=80.0, years=5)
# 集保 15 級的下限（張）：第 12 級以上＝逾 400 張，第 15 級＝逾 1,000 張
BIG = {400: 12, 600: 13, 800: 14, 1000: 15}
SMALL = {50: 8, 100: 9, 200: 10, 400: 11}      # 第 8 級以下＝50 張以下，依此類推


def pct(a, b):
    return None if a is None or not b or b < 0 else (a / b - 1) * 100


def tail_sum(xs, n):
    """最近 n 筆合計；任何一天缺就不算，避免少一天看起來像少賣。"""
    v = xs[-n:]
    return sum(v) if len(v) == n and None not in v else None


def streak(xs):
    """最近連續同方向的天數；正＝買超、負＝賣超。"""
    n = 0
    for v in reversed(xs):
        if not v or (n and v * n < 0):
            break
        n += 1 if v > 0 else -1
    return n


def turned(xs) -> int:
    """最近一天剛轉向時，回傳轉向前連續幾天（正＝原本連買）；沒有轉向或未滿 3 天是 0。"""
    if len(xs) < 4 or not xs[-1]:
        return 0
    old = streak(xs[:-1])
    return old if abs(old) >= 3 and old * xs[-1] < 0 else 0


def change(xs, n):
    v = xs[-n - 1:]
    return v[-1] - v[0] if len(v) == n + 1 and v[0] is not None and v[-1] is not None else None


def volumes(st, price):
    """把日線成交量（張）對齊籌碼日期；沒有的日期是 None。"""
    vol = (price or {}).get("volume") or {}
    return [vol.get(d) for d in st["d"]["dates"]]


def revenue(st) -> list[dict]:
    """月營收＋月增、年增、累計年增、是否創新高。"""
    by = {ym: (v, pub) for ym, v, pub in st.get("rev") or []}
    out, top = [], None
    for ym in sorted(by):
        y, m = map(int, ym.split("-"))
        v, pub = by[ym]
        prev = by.get(f"{y if m > 1 else y - 1}-{m - 1 if m > 1 else 12:02d}", (None,))[0]
        last = by.get(f"{y - 1}-{m:02d}", (None,))[0]
        a = [by.get(f"{y}-{k:02d}", (None,))[0] for k in range(1, m + 1)]
        b = [by.get(f"{y - 1}-{k:02d}", (None,))[0] for k in range(1, m + 1)]
        out.append(dict(ym=ym, rev=v, pub=pub, mom=pct(v, prev), yoy=pct(v, last), cum=pct(sum(a), sum(b)) if None not in a + b else None,
                        high=top is not None and len(out) >= 24 and v > top))
        top = v if top is None else max(top, v)
    return out


def quarters(st) -> list[dict]:
    """季報比率。金融業沒有毛利與營業利益，保持 None。"""
    out = []
    for r in st.get("fin") or []:
        x = dict(zip(FIN, r))
        rev = x["rev"]
        for k, src in (("gm", "gross"), ("om", "op"), ("nm", "net")):
            x[k] = x[src] / rev * 100 if x[src] is not None and rev and rev > 0 else None
        x["nonop_pct"] = x["nonop"] / x["pretax"] * 100 if x["nonop"] is not None and x["pretax"] and x["pretax"] > 0 else None
        out.append(x)
    for i, x in enumerate(out):
        four = out[i - 3:i + 1] if i >= 3 and _consecutive(out[i - 3:i + 1]) else []
        x["ttm_eps"] = sum(q["eps"] for q in four) if four and all(q["eps"] is not None for q in four) else None
        net = [q["net"] for q in four]
        eq = [q["equity"] for q in (out[i - 4:i + 1] if i >= 4 else four) if q["equity"]]
        x["roe"] = sum(net) / (sum(eq) / len(eq)) * 100 if four and None not in net and eq else None
        x["debt_pct"] = x["debt"] / (x["debt"] + x["equity"]) * 100 if x["debt"] is not None and x["equity"] else None
        x["yoy"] = next((q for q in out if q["q"] == f'{int(x["q"][:4]) - 1}{x["q"][4:]}'), None)
    return out


def _consecutive(qs) -> bool:
    n = [int(q["q"][:4]) * 4 + int(q["q"][5]) for q in qs]
    return all(b - a == 1 for a, b in zip(n, n[1:]))


def dividends(st) -> list[dict]:
    """依除息（權）年度彙總。"""
    years: dict = {}
    for _, cash, stock, ex, ex2, _ in st.get("div") or []:
        for amount, day, k in ((cash, ex, "cash"), (stock, ex2, "stock")):
            if amount and day:
                y = years.setdefault(int(day[:4]), dict(cash=0.0, stock=0.0, n=0))
                y[k] += amount
                y["n"] += 1
    return [dict(year=y, **v) for y, v in sorted(years.items())]


def paid_years(rows, today: date) -> int:
    """截至去年連續配發幾年（今年已配也算一年）。"""
    have = {r["year"] for r in rows}
    y = today.year if today.year in have else today.year - 1
    n = 0
    while y in have:
        n, y = n + 1, y - 1
    return n


def next_ex(st, today: date):
    """下一次除息：(除息日, 現金股利)；沒有公告就是 None。"""
    days = sorted((ex, cash) for _, cash, _, ex, _, _ in st.get("div") or [] if ex and cash and ex > today.isoformat())
    return days[0] if days else None


def valuation(st) -> dict:
    """本益比、股價淨值比與殖利率在近 3 年取樣中的位置。"""
    rows = st.get("pe") or []
    if not rows:
        return {}
    out = dict(day=rows[-1][0], n=len(rows), start=rows[0][0])
    for k, i in (("pe", 1), ("pb", 2), ("dy", 3)):
        now = rows[-1][i]
        hist = [r[i] for r in rows if r[i] is not None]
        out[k] = now
        out[k + "_rank"] = round(sum(v <= now for v in hist) / len(hist) * 100) if now is not None and len(hist) >= 24 else None
        out[k + "_range"] = (min(hist), median(hist), max(hist)) if hist else None
    return out


def holders(st, big=1000, small=400) -> list[dict]:
    out = []
    for day, p, n in st.get("h") or []:
        a, b = BIG[big] - 1, SMALL[small]
        out.append(dict(day=day, big=sum(p[a:]), small=sum(p[:b]), big_n=sum(n[a:]), small_n=sum(n[:b]), all_n=sum(n)))
    for i, x in enumerate(out):
        x["chg"] = x["big"] - out[i - 1]["big"] if i else None
    return out


def facts(st, price=None, today: date | None = None) -> dict:
    """全站共用的一組數字：總覽、條件檢查與清單比較都從這裡取，不各算各的。"""
    today = today or date.today()
    d = st["d"]
    vol = volumes(st, price)
    v5, v1 = tail_sum(vol, 5), vol[-1] if vol else None
    x = dict(day=d["dates"][-1] if d["dates"] else None)
    for k in "fts":
        x[k + "1"], x[k + "5"], x[k + "20"], x[k + "_run"] = d[k][-1] if d[k] else None, tail_sum(d[k], 5), tail_sum(d[k], 20), streak(d[k])
        x[k + "_turn"] = turned(d[k])
        x[k + "5_vol"] = x[k + "5"] / v5 * 100 if x[k + "5"] is not None and v5 else None
    three = [x["f1"], x["t1"], x["s1"]]
    x["all1"] = sum(three) if None not in three else None
    x["all5"] = sum((x["f5"], x["t5"], x["s5"])) if None not in (x["f5"], x["t5"], x["s5"]) else None
    x["fr"], x["fr20"] = d["fr"][-1] if d["fr"] else None, change(d["fr"], 20)
    x["mg"] = d["mg"][-1] if d["mg"] else None
    base = d["mg"][-21] if len(d["mg"]) >= 21 else None
    x["mg20"] = pct(x["mg"], base) if base and base >= 100 else None        # 餘額太小時，百分比沒有意義
    x["ms"] = d["ms"][-1] if d["ms"] else None
    x["short_ratio"] = x["ms"] / x["mg"] * 100 if x["ms"] is not None and x["mg"] else None
    x["day1"] = d["dt"][-1] / v1 * 100 if d["dt"] and d["dt"][-1] is not None and v1 else None
    dt5 = tail_sum(d["dt"], 5)
    x["day5"] = dt5 / v5 * 100 if dt5 is not None and v5 else None
    r = revenue(st)
    x["rev"] = r[-1] if r else None
    x["rev_run"] = 0
    for m in reversed(r):
        if m["yoy"] is None or m["yoy"] <= 0:
            break
        x["rev_run"] += 1
    three = r[-3:]
    x["rev3"] = None
    if len(three) == 3:
        by = {q["ym"]: q["rev"] for q in r}
        old = [by.get(f'{int(q["ym"][:4]) - 1}{q["ym"][4:]}') for q in three]
        x["rev3"] = pct(sum(q["rev"] for q in three), sum(old)) if None not in old else None
    q = quarters(st)
    x["q"] = q[-1] if q else None
    gm = [m["gm"] for m in q if m["gm"] is not None]
    x["gm_high"] = len(gm) if len(gm) >= 12 and q[-1]["gm"] is not None and q[-1]["gm"] >= max(gm) else 0      # 創這幾季新高
    x["ttm_prev"] = q[-5]["ttm_eps"] if len(q) >= 5 else None
    x["val"] = valuation(st)
    dv = dividends(st)
    x["div_years"], x["next_ex"] = paid_years(dv, today), next_ex(st, today)
    past = (today - timedelta(days=365)).isoformat()
    x["cash12"] = sum(c for _, c, _, ex, _, _ in st.get("div") or [] if c and ex and past < ex <= today.isoformat()) or None
    x["payout"] = x["cash12"] / x["q"]["ttm_eps"] * 100 if x["cash12"] and x["q"] and x["q"]["ttm_eps"] and x["q"]["ttm_eps"] > 0 else None
    h = holders(st)
    x["big"] = h[-1] if h else None
    c = (price or {}).get("close") or []
    x["close"] = c[-1] if c else None
    x["traits"] = traits(c, list(((price or {}).get("volume") or {}).values()))
    x["fill"] = fill_stats(st)
    sh = st.get("shares")
    x["turn1"] = v1 * 1000 / sh * 100 if v1 and sh else None
    v60 = tail_sum(list(((price or {}).get("volume") or {}).values()), 60)
    x["turn60"] = v60 * 1000 / sh * 100 if v60 and sh else None
    x["px20"] = pct(c[-1], c[-21]) if len(c) >= 21 else None
    for n in (20, 60):
        x[f"ma{n}"] = sum(c[-n:]) / n if len(c) >= n else None
    return x


def growth_years(stock: dict) -> int | None:
    """近四季淨利合計，連續幾年比前一年高（最多 4 年）。資料不夠回 None；最近一年沒賺錢算 0。"""
    q = quarters(stock)
    net = []
    for back in range(5):
        four = q[len(q) - 4 * (back + 1):len(q) - 4 * back] if len(q) >= 4 * (back + 1) else []
        if len(four) < 4 or not _consecutive(four) or any(x["net"] is None for x in four):
            break
        net.append(sum(x["net"] for x in four))
    if len(net) < 2:
        return None
    n = 0
    for a, b in zip(net, net[1:]):
        if a <= 0 or a <= b:
            break
        n += 1
    return n


def extra_fields(stock: dict, x: dict) -> dict:
    """每晚整理清單時多存的欄位，給白話選股用。"""
    q = x.get("q") or {}
    return dict(grow=growth_years(stock), gm=q.get("gm"), om=q.get("om"), debt=q.get("debt_pct"), rev_run=x.get("rev_run") if x.get("rev") else None)


def lots(v, sign=True):
    return "★待核對" if v is None else f"{v:+,.0f} 張" if sign else f"{v:,.0f} 張"


def _p(v, digits=1, sign=True):
    return "★待核對" if v is None else f"{v:+.{digits}f}%" if sign else f"{v:.{digits}f}%"


def _md(day):
    return f"{day[5:7]}/{day[8:10]}" if day else ""


def insights(x: dict, etf=False) -> list[dict]:
    """五句話看懂這檔。tone：up 有利、dn 留意、na 中性或缺資料。"""
    out = []

    def add(title, text, tone, day, go):
        out.append(dict(title=title, text=text, tone=tone, day=day, go=go))
    if x["all5"] is None:
        add("法人在買還是賣", "★待核對（近 5 日資料不完整）", "na", x["day"], "法人")
    else:
        who = "外資" if abs(x["f5"]) >= max(abs(x["t5"]), abs(x["s5"])) else "投信" if abs(x["t5"]) >= abs(x["s5"]) else "自營商"
        amount = {"外資": x["f5"], "投信": x["t5"], "自營商": x["s5"]}[who]
        share = "" if x["f5_vol"] is None else f"，外資{'買' if x['f5'] > 0 else '賣'}超占成交量 {abs(x['f5_vol']):.1f}%"
        run = f'；外資連{abs(x["f_run"])}日{"買" if x["f_run"] > 0 else "賣"}超' if abs(x["f_run"]) >= 2 else ""
        if x["f_turn"]:
            run = f'；外資連{abs(x["f_turn"])}日{"買" if x["f_turn"] > 0 else "賣"}超後，最近一天轉{"賣" if x["f_turn"] > 0 else "買"}'
        add("法人在買還是賣", f"近 5 日三大法人合計 {lots(x['all5'])}，主要是{who} {lots(amount)}{share}{run}。",
            "na" if not x["all5"] else "up" if x["all5"] > 0 else "dn", x["day"], "法人")
    if x["mg20"] is None:
        add("散戶借錢買的有沒有變多", "融資餘額太少或資料不足 21 天，不做比較。" if x["mg"] is not None else "★待核對", "na", x["day"], "資券當沖")
    else:
        hot = x["mg20"] >= RULES["margin_up"] and (x["px20"] or 0) < 0
        text = "股價跌、融資卻增加，借錢攤平的人變多，再跌時賣壓較重。" if hot else "借錢買的人減少，浮動籌碼變輕。" if x["mg20"] <= RULES["margin_dn"] else "變化不大，不是主要影響。"
        add("散戶借錢買的有沒有變多", f"融資餘額 {lots(x['mg'], False)}，20 日 {_p(x['mg20'])}。{text}", "dn" if hot else "up" if x["mg20"] <= RULES["margin_dn"] else "na", x["day"], "資券當沖")
    if etf:
        return out
    r = x["rev"]
    if r is None or r["yoy"] is None:
        add("生意有沒有變好", "★待核對", "na", None, "營收")
    else:
        extra = ("，創這段期間新高" if r["high"] else "") + (f"，已連 {x['rev_run']} 個月年增" if x["rev_run"] >= 3 else "")
        add("生意有沒有變好", f"{int(r['ym'][5:])} 月營收 {r['rev'] / 100:,.1f} 億元，年增 {_p(r['yoy'])}{extra}；近 3 個月合計年增 {_p(x['rev3'])}。",
            "na" if x["rev3"] is None else "up" if x["rev3"] >= RULES["rev"] else "dn" if x["rev3"] < 0 else "na", r["pub"], "營收")
    q = x["q"]
    if q is None or q["eps"] is None:
        add("有沒有真的賺錢", "★待核對", "na", None, "獲利")
    else:
        old = q["yoy"]
        cmp_ = "" if not old or old["eps"] is None else f"，去年同季 {old['eps']:.2f} 元"
        om = "" if q["om"] is None else f"；營業利益率 {q['om']:.1f}%" + ("" if not old or old["om"] is None else f"（去年同季 {old['om']:.1f}%）")
        om += f"；毛利率 {q['gm']:.1f}%，創近 {x['gm_high']} 季新高" if x["gm_high"] else ""
        better = None if not old or old["eps"] is None else q["eps"] - old["eps"]
        add("有沒有真的賺錢", f"{q['q']} 每股盈餘 {q['eps']:.2f} 元{cmp_}{om}。", "na" if not better else "up" if better > 0 else "dn", None, "獲利")
    v = x["val"]
    if not v or v.get("pe") is None:
        add("現在算貴還是便宜", "沒有本益比（近四季虧損或資料未公布）。" if v else "★待核對", "na", v.get("day"), "股利與估值")
    else:
        rank = v["pe_rank"]
        where = "樣本不足，不比較歷史位置" if rank is None else f"比近 3 年約 {rank}% 的時間{'貴' if rank >= 50 else '高，偏便宜的一側'}"
        peer = "" if not x.get("peer_pe") else f"；同族群中位數 {x['peer_pe']:.1f} 倍"
        add("現在算貴還是便宜", f"本益比 {v['pe']:.1f} 倍，{where}{peer}。", "na" if rank is None else "up" if rank <= RULES["pe_lo"] else "dn" if rank >= RULES["pe_hi"] else "na", v["day"], "股利與估值")
    return out


def checks(x: dict, etf=False) -> list[dict]:
    """有利／留意條件。每條都附實際數字與門檻；未達門檻或缺資料不計入任何一邊。"""
    R, out = RULES, []

    def add(group, name, value, good, bad, text, rule):
        state = "na" if value is None else "good" if good(value) else "bad" if bad(value) else "mid"
        out.append(dict(group=group, name=name, state=state, text="★待核對" if value is None else text, rule=rule))
    add("籌碼", "外資近 5 日", x["f5_vol"], lambda v: v >= R["foreign"], lambda v: v <= -R["foreign"], f"{lots(x['f5'])}，占成交量 {_p(x['f5_vol'])}", "占近 5 日成交量 ±1% 以上才算")
    add("籌碼", "投信近 5 日", x["t5_vol"], lambda v: v >= R["trust"], lambda v: v <= -R["trust"], f"{lots(x['t5'])}，占成交量 {_p(x['t5_vol'])}", "占近 5 日成交量 ±0.5% 以上才算")
    add("籌碼", "外資持股比率", x["fr20"], lambda v: v >= R["ratio"], lambda v: v <= -R["ratio"], f"{_p(x['fr'], 2, False)}，20 日 {x['fr20'] or 0:+.2f} 個百分點", "20 日變化 ±0.3 個百分點以上才算")
    hot = None if x["mg20"] is None or x["px20"] is None else x["mg20"]
    add("籌碼", "融資餘額", hot, lambda v: v <= R["margin_dn"], lambda v: v >= R["margin_up"] and x["px20"] < 0, f"20 日 {_p(x['mg20'])}，同期股價 {_p(x['px20'])}", "減 5% 以上有利；增 10% 以上且股價下跌要留意")
    if x["big"] and x["big"]["chg"] is not None:
        add("籌碼", "千張以上大戶", x["big"]["chg"], lambda v: v >= R["big"], lambda v: v <= -R["big"], f"持股 {x['big']['big']:.2f}%，較上次 {x['big']['chg']:+.2f} 個百分點", "較上次 ±0.2 個百分點以上才算")
    add("籌碼", "當沖比重", x["day5"], lambda v: False, lambda v: v >= R["day"], f"近 5 日 {_p(x['day5'], 0, False)}", "40% 以上代表短線進出多、波動容易放大")
    for n, name in ((20, "月線"), (60, "季線")):
        ma = x[f"ma{n}"]
        gap = pct(x["close"], ma)
        add("價格", f"站上{name}", gap, lambda v: v > 0, lambda v: v < 0, f"收盤 {x['close'] or 0:,.2f}，{name} {ma or 0:,.2f}（{_p(gap)}）", f"收盤與{name}比較")
    t = x["traits"]
    peak = None if x["close"] is None else t["high"] - t["low"]
    add("價格", "創新高或新低", peak, lambda v: v >= 60, lambda v: v <= -60, f"收盤創 {abs(peak or 0)} 日新{'高' if (peak or 0) > 0 else '低'}" if peak else "近 20 日沒有創新高或新低", "收盤創 60 日以上新高有利；新低要留意")
    fill = x["fill"].get("rate") if x["fill"].get("n", 0) >= 3 else None
    add("估值股利", "除息後填息", fill, lambda v: v >= 80, lambda v: v < 50, f"近 5 年 {x['fill'].get('n', 0)} 次除息，{x['fill'].get('done', 0)} 次漲回除息前價位", "八成以上有利；不到一半要留意（至少 3 次才算）")
    if etf:
        return out
    add("營收獲利", "近 3 月營收", x["rev3"], lambda v: v >= R["rev"], lambda v: v < 0, f"年增 {_p(x['rev3'])}", "年增 10% 以上有利；衰退要留意")
    q = x["q"] or {}
    old = q.get("yoy") or {}
    om = q["om"] - old["om"] if q.get("om") is not None and old.get("om") is not None else None
    add("營收獲利", "營業利益率", om, lambda v: v >= R["margin_pp"], lambda v: v <= -R["margin_pp"], f"{q.get('om') or 0:.1f}%，較去年同季 {om or 0:+.1f} 個百分點", "較去年同季 ±1 個百分點以上才算")
    ttm = pct(q.get("ttm_eps"), x["ttm_prev"])
    add("營收獲利", "近四季每股盈餘", ttm, lambda v: v > 0, lambda v: v < 0, f"{q.get('ttm_eps') or 0:.2f} 元，前四季 {x['ttm_prev'] or 0:.2f} 元（{_p(ttm)}）", "與去年同期的近四季合計比較")
    add("營收獲利", "股東權益報酬率", q.get("roe"), lambda v: v >= R["roe_hi"], lambda v: v < R["roe_lo"], f"近四季 {_p(q.get('roe'), 1, False)}", "15% 以上有利；低於 5% 要留意")
    add("營收獲利", "業外占獲利", q.get("nonop_pct"), lambda v: False, lambda v: v >= R["nonop"], f"占稅前淨利 {_p(q.get('nonop_pct'), 0, False)}", "50% 以上代表獲利多半不是本業賺的")
    v = x["val"]
    add("估值股利", "本益比位置", v.get("pe_rank"), lambda r: r <= R["pe_lo"], lambda r: r >= R["pe_hi"], f"{v.get('pe') or 0:.1f} 倍，近 3 年第 {v.get('pe_rank')} 百分位", "30 以下相對便宜；80 以上相對貴")
    if x.get("peer_pe") and v.get("pe"):
        k = v["pe"] / x["peer_pe"]
        add("估值股利", "和同族群比", k, lambda r: r <= R["peer_lo"], lambda r: r >= R["peer_hi"], f"{v['pe']:.1f} 倍，族群中位數 {x['peer_pe']:.1f} 倍", "低於中位數 20% 有利；高出 30% 要留意")
    add("估值股利", "連續配息", x["div_years"], lambda n: n >= R["years"], lambda n: n == 0, f"連續 {x['div_years']} 年", "連續 5 年以上有利；沒有配息要留意")
    if x["payout"] is not None:
        add("估值股利", "配息占獲利", x["payout"], lambda n: False, lambda n: n > R["payout"], f"近一年配出獲利的 {x['payout']:.0f}%", "超過 80% 時，高殖利率不一定能維持")
    return out


def peer_pe(index_rows: dict, code: str, group: str):
    """同族群本益比中位數（不含自己，至少 4 檔）。"""
    v = [r["pe"] for c, r in index_rows.items() if c != code and r.get("group") == group and r.get("pe")]
    return median(v) if len(v) >= 4 else None


def events(st, first: str, last: str) -> list[dict]:
    """日線範圍內的除息、除權與月營收公布。"""
    out = []
    for period, cash, stock, ex, ex2, _ in st.get("div") or []:
        if cash and ex:
            out.append(dict(day=ex, kind="息", text=f"除息，每股現金 {cash:g} 元（{period}）"))
        if stock and ex2:
            out.append(dict(day=ex2, kind="權", text=f"除權，每股股票股利 {stock:g} 元（{period}）"))
    for r in revenue(st):
        if r["pub"]:
            out.append(dict(day=r["pub"], kind="營", text=f"{int(r['ym'][5:])} 月營收公布：{r['rev'] / 100:,.1f} 億元，年增 {_p(r['yoy'])}{'，創新高' if r['high'] else ''}"))
    return sorted((e for e in out if first <= e["day"] <= last), key=lambda e: e["day"])


def fill_stats(st) -> dict:
    """近 5 年除息後多久漲回除息前收盤。days 是 None 代表到現在還沒填息。"""
    rows = st.get("fill") or []
    if not rows:
        return {}
    done = [r[2] for r in rows if r[2] is not None]
    return dict(n=len(rows), done=len(done), rate=len(done) / len(rows) * 100, avg=sum(done) / len(done) if done else None, mid=median(done) if done else None)


def traits(close, volume=None) -> dict:
    """收盤價與量的特徵：連漲跌天數、創幾日新高／新低、量是 20 日均量的幾倍。"""
    out = dict(run=0, high=0, low=0, volx=None)
    if len(close) < 21:
        return out
    out["run"] = streak([b - a for a, b in zip(close, close[1:])])
    for n in (20, 60, 120, 240):
        if len(close) >= n:
            last = close[-n:]
            if close[-1] >= max(last):
                out["high"] = n
            if close[-1] <= min(last):
                out["low"] = n
    if volume and len(volume) >= 21 and None not in volume[-21:]:
        base = sum(volume[-21:-1]) / 20
        out["volx"] = volume[-1] / base if base > 0 else None
    return out


def punish_risk(days: list, sessions: list[str]) -> dict:
    """用近期注意股紀錄估算離處置還有幾次。days：[[日期, 是否第一款]]（只含第一至第八款）；sessions：近 30 個交易日，舊到新。
    觸發條件依證交所、櫃買中心公告的處置原因：連續 3 次（第一款）、連續 5 次、10 日內 6 次、30 日內 12 次。"""
    hit = {d: bool(one) for d, one in days}
    run = run1 = 0
    for d in reversed(sessions):
        if d not in hit:
            break
        run += 1
    for d in reversed(sessions):
        if not hit.get(d):
            break
        run1 += 1
    c10, c30 = (sum(d in hit for d in sessions[-n:]) for n in (9, 29))       # 預留明天這一次
    need = dict(zip(("連續 3 次（第一款）", "連續 5 次", "10 日內 6 次", "30 日內 12 次"), (3 - run1, 5 - run, 6 - c10, 12 - c30)))
    rule = min(need, key=need.get)
    return dict(left=max(1, need[rule]), rule=rule, run=run, c10=c10, c30=c30)


# 快速選股：條件都用公開資料，沒有回測；(名稱, 說明, 判斷)
def _v(r, k, d=None):
    return d if r.get(k) is None else r[k]


PRESETS = {
    "外資投信同步買": ("近 5 日外資買超占成交量 1% 以上，投信占 0.5% 以上", lambda r: _v(r, "f5v", 0) >= 1 and _v(r, "t5v", 0) >= .5),
    "外資連賣後轉買": ("外資連續賣超 3 天以上，最近一天轉為買超", lambda r: _v(r, "f_turn", 0) <= -3),
    "成長而且不貴": ("近 3 月營收年增 10% 以上、股東權益報酬率 10% 以上、本益比在近 3 年 40 百分位以下", lambda r: _v(r, "rev3", 0) >= 10 and _v(r, "roe", 0) >= 10 and _v(r, "pe_rank", 100) <= 40),
    "穩定配息": ("連續配息 5 年以上、殖利率 4% 以上、配息不超過獲利八成、近 5 年填息率 60% 以上",
             lambda r: _v(r, "div_years", 0) >= 5 and _v(r, "dy", 0) >= 4 and _v(r, "payout", 999) <= 80 and _v(r, "fill", 0) >= 60),
    "籌碼變乾淨": ("融資 20 日減少 5% 以上，外資持股增加 0.3 個百分點以上", lambda r: _v(r, "mg20", 0) <= -5 and _v(r, "fr20", 0) >= .3),
    "帶量創新高": ("收盤創 60 日以上新高，成交量是 20 日均量 1.5 倍以上", lambda r: _v(r, "high", 0) >= 60 and _v(r, "volx", 0) >= 1.5),
    "要小心的": ("融資 20 日增加 10% 以上且股價下跌，或近四季虧損", lambda r: (_v(r, "mg20", 0) >= 10 and _v(r, "r21", 0) < 0) or _v(r, "eps", 1) < 0),
}


def flows(rows: dict) -> list[dict]:
    """依族群加總近 5 日外資與投信買賣超金額（億元，以最新收盤估算），報酬取中位數。"""
    out: dict = {}
    for r in rows.values():
        out.setdefault(r["group"], []).append(r)
    res = []
    for g, rs in out.items():
        def money(k):
            v = [r[k] * r["px"] / 1e5 for r in rs if r.get(k) is not None and r.get("px")]
            return sum(v) if v else None

        def mid(k):
            v = [r[k] for r in rs if r.get(k) is not None]
            return median(v) if v else None
        f, t = money("f5"), money("t5")
        res.append(dict(group=g, n=len(rs), f=f, t=t, all=None if f is None or t is None else f + t, r5=mid("r5"), r21=mid("r21"), rev3=mid("rev3"), pe=mid("pe")))
    return sorted(res, key=lambda x: -(x["all"] if x["all"] is not None else -9e9))


def alert_lines(items, today: date) -> list[str]:
    """處置與注意股的白話說明；過期的不顯示。"""
    out, now = [], today.isoformat()
    for a in items or []:
        if a["kind"] == "punish" and a["end"] >= now:
            when = f"{_md(a['start'])}～{_md(a['end'])}"
            slow = f"，約每 {a['every']} 分鐘才撮合一次" if a.get("every") else ""
            out.append(f"{'處置中' if a['start'] <= now else '即將處置'}（{when}）{slow}。買賣會變慢，且可能要先收足款項，流動性風險較高。")
        if a["kind"] == "notice" and a["day"] >= (today - timedelta(days=7)).isoformat():
            risk = a.get("risk")
            if risk and risk["left"] <= 2 and not any(b["kind"] == "punish" and b["end"] >= now for b in items):
                out.append(f"接近處置標準：再被列 {risk['left']} 次就達到「{risk['rule']}」。處置後約 2 分鐘以上才撮合一次。這是依公告次數估算，以官方公告為準。")
            out.append(f"{_md(a['day'])} 被列為注意股：{a['text'][:90]}{'…' if len(a['text']) > 90 else ''}")
    return out


def valid(st) -> bool:
    try:
        d = st["d"]
        n = len(d["dates"])
        return (st["schema"] == 1 and isinstance(st["code"], str) and all(len(d[k]) == n for k in DAILY)
                and d["dates"] == sorted(set(d["dates"])) and all(date.fromisoformat(x) for x in d["dates"])
                and all(len(r) == 4 for r in st["pe"]) and all(len(p) == len(q) == 15 for _, p, q in st["h"])
                and all(len(r) == 3 for r in st["rev"]) and all(len(r) == len(FIN) for r in st["fin"]) and all(len(r) == 6 for r in st["div"]))
    except Exception:
        return False
