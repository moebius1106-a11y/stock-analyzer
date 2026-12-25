"""R8：盤勢脈動面板。每一格回答一個看盤問題，資料全部來自證交所大盤統計（fetch_twse_market_dashboard）。

動態：數字變動時滾動並閃色；比例條、力道條、位置點以 transform 平滑移到新值（第一次出現時由起點長出）。
簡易盤勢分數是透明的加權平均，畫面上列出每一項與權重；缺資料的項目不計分並重新分配權重，少於兩項時標示待核對。
僅供研究，不構成投資建議。
"""
from __future__ import annotations

import math
from html import escape

from desk_ui import motion

REFRESH_REVISION = "11120-r154"

SCORE_BANDS = [(40, "偏弱 <40", "dn"), (60, "中性 40–60", "warn"), (100, "偏強 ≥60", "up")]
WEIGHTS = {"breadth": 0.35, "force": 0.25, "position": 0.25, "small": 0.15}
SESSION_MIN = 270  # 09:00–13:30


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def components(dash):
    """回傳 {名稱: (0–100 分數, 說明)}，缺資料的項目不列入。"""
    out = {}
    up, dn = _num(dash.get("up_count")), _num(dash.get("down_count"))
    if up is not None and dn is not None and up + dn > 0:
        v = up / (up + dn) * 100
        out["breadth"] = (v, f"上漲家數占漲跌家數 {v:.0f}%")
    bid, ask = _num(dash.get("bid_lots")), _num(dash.get("ask_lots"))
    if bid and ask:
        v = bid / (bid + ask) * 100
        out["force"] = (v, f"委買張數占委買賣 {v:.0f}%")
    px, hi, lo = _num(dash.get("twii_price")), _num(dash.get("twii_high")), _num(dash.get("twii_low"))
    if px and hi and lo and hi > lo:
        v = max(0.0, min(100.0, (px - lo) / (hi - lo) * 100))
        out["position"] = (v, f"加權位於今日高低區間的 {v:.0f}%")
    tw, otc = _num(dash.get("twii_pct")), _num(dash.get("otc_pct"))
    if tw is not None and otc is not None and _num(dash.get("otc_price")):
        diff = otc - tw
        v = 50 + max(-50.0, min(50.0, diff * 25))
        out["small"] = (v, f"櫃買比加權 {diff:+.2f} 個百分點")
    return out


def score(dash):
    """簡易盤勢分數。至少兩項有資料才計算，否則回傳 None。"""
    comp = components(dash)
    if len(comp) < 2:
        return None, comp
    total = sum(WEIGHTS[k] for k in comp)
    return sum(comp[k][0] * WEIGHTS[k] for k in comp) / total, comp


def _band(v):
    return "偏強" if v >= 60 else "中性" if v >= 40 else "偏弱"


def projected_turnover(dash, minutes_since_open):
    """依目前成交速度推估全日成交金額（億）。盤中且開盤 15 分鐘後才估。"""
    t = _num(dash.get("turnover_billion"))
    if not t or "盤中" not in str(dash.get("market_phase", "")):
        return None
    if minutes_since_open is None or minutes_since_open < 15:
        return None
    return t / (min(minutes_since_open, SESSION_MIN) / SESSION_MIN)


def _fmt(v, spec, missing="★待核對"):
    return missing if v is None else format(v, spec)


def with_header_index(dash, header_index):
    """大盤統計缺加權指數時，用頁首的證交所即時資料補上價格與漲跌（沒有開高低，區間仍待核對）。"""
    if _num(dash.get("twii_price")) or not header_index or not _num(header_index.get("price")):
        return dash, ""
    out = dict(dash)
    out.update(twii_price=header_index["price"], twii_pct=header_index.get("pct"),
               twii_chg=header_index.get("change"), twii_yclose=header_index.get("prev"))
    return out, f"加權取自頁首即時資料（{header_index.get('source', '證交所')} {header_index.get('time', '')}）"


def pulse_html(state, dash, *, minutes_since_open=None, dark=False, header_index=None):
    p = motion._palette(dark)
    dash, header_note = with_header_index(dash, header_index)
    lv = lambda slot, text: motion.live_value(state, "pl_" + slot, text)
    sc, comp = score(dash)
    # ---- 分數卡 ----
    if sc is None:
        gauge = motion.gauge_svg(state, "pl_gauge", None, lo=0, hi=100, bands=SCORE_BANDS, dark=dark)
        score_txt, verdict = "★待核對", "資料不足兩項，暫不計分"
    else:
        gauge = motion.gauge_svg(state, "pl_gauge", round(sc, 1), lo=0, hi=100, bands=SCORE_BANDS, dark=dark)
        score_txt, verdict = lv("score", f"{sc:.0f}"), _band(sc)
    names = {"breadth": "寬度", "force": "力道", "position": "位置", "small": "中小型"}
    rows = []
    for k, name in names.items():
        if k in comp:
            v, why = comp[k]
            rows.append(f'<div class="pc-r" title="{escape(why)}"><span>{name}</span><i><b style="transform:scaleX({v / 100:.3f})"></b></i>'
                        f'<em>{v:.0f}</em><small>權重 {WEIGHTS[k]:.0%}</small></div>')
        else:
            rows.append(f'<div class="pc-r pc-miss"><span>{name}</span><i></i><em>—</em><small>暫缺</small></div>')
    score_card = (
        f'<section class="pl-c pl-score" aria-label="簡易盤勢分數 {escape(str(score_txt))}，{verdict}">'
        f'<div class="pl-t">簡易盤勢分數</div><div class="pl-sg">{gauge}<div><div class="pl-big">{score_txt}</div>'
        f'<div class="pl-v">{escape(verdict)}</div></div></div><div class="pc">{"".join(rows)}</div>'
        '<div class="pl-n">四項的加權平均，只描述當下盤面，不是預測。</div></section>')

    # ---- 寬度 ----
    up, dn, fl = dash.get("up_count"), dash.get("down_count"), dash.get("flat_count")
    if up is not None and dn is not None:
        fl_n = fl or 0
        tot = max(up + dn + fl_n, 1)
        seg = (f'<i style="flex:{up};background:{p["up"]}"></i><i style="flex:{fl_n};background:{p["rule"]}"></i>'
               f'<i style="flex:{dn};background:{p["dn"]}"></i>')
        breadth = (
            f'<div class="pl-k"><span class="u">漲 {lv("up", f"{up:,}")}</span><span>平 {lv("fl", f"{fl_n:,}")}</span>'
            f'<span class="d">跌 {lv("dn", f"{dn:,}")}</span></div><div class="pl-seg" role="img" '
            f'aria-label="上漲 {up} 家、平盤 {fl_n} 家、下跌 {dn} 家">{seg}</div>'
            f'<div class="pl-s">漲停 {dash.get("limit_up", 0)} 家　跌停 {dash.get("limit_down", 0)} 家　上漲占 {up / tot:.0%}</div>')
    else:
        breadth = '<div class="pl-miss">漲跌家數：證交所結算同步中 ★待核對</div>'
    breadth_card = f'<section class="pl-c"><div class="pl-t">上漲是普遍還是少數？</div>{breadth}</section>'

    # ---- 委買委賣力道 ----
    bid, ask = _num(dash.get("bid_lots")), _num(dash.get("ask_lots"))
    if bid and ask:
        share = bid / (bid + ask)
        force = (
            f'<div class="pl-k"><span class="u">委買 {lv("bid", f"{bid:,.0f}")} 張</span>'
            f'<span class="d">委賣 {lv("ask", f"{ask:,.0f}")} 張</span></div>'
            f'<div class="pl-tug" role="meter" aria-valuemin="0" aria-valuemax="100" aria-valuenow="{share * 100:.0f}" '
            f'aria-label="委買占 {share:.0%}"><b style="transform:scaleX({share:.3f});background:{p["up"]}"></b>'
            f'<u></u></div><div class="pl-s">委買占 {share:.0%}　平均每筆 買 {escape(str(dash.get("avg_bid_lots") or "—"))} 張'
            f' · 賣 {escape(str(dash.get("avg_ask_lots") or "—"))} 張</div>')
    else:
        force = '<div class="pl-miss">委買委賣：證交所結算同步中 ★待核對</div>'
    force_card = f'<section class="pl-c"><div class="pl-t">買盤還是賣盤積極？</div>{force}</section>'

    # ---- 指數位置 ----
    px, hi, lo, op = (_num(dash.get(k)) for k in ("twii_price", "twii_high", "twii_low", "twii_open"))
    if px and hi and lo and hi > lo:
        x = max(0.0, min(1.0, (px - lo) / (hi - lo)))
        ox = max(0.0, min(1.0, ((op or px) - lo) / (hi - lo)))
        chg = _num(dash.get("twii_chg")) or 0.0
        col = p["up"] if chg > 0 else p["dn"] if chg < 0 else p["muted"]
        px_html = lv("px", format(px, ",.2f"))
        pct_html = lv("pct", format(_num(dash.get("twii_pct")) or 0.0, "+.2f") + "%")
        pos = (
            f'<div class="pl-k"><span>加權 <b class="pl-px">{px_html}</b></span>'
            f'<span style="color:{col}">{pct_html}</span></div>'
            f'<div class="pl-rng" role="img" aria-label="加權位於今日區間 {x:.0%}，低 {lo:,.2f}，高 {hi:,.2f}">'
            f'<i class="pl-fill" style="transform:scaleX({x:.3f});background:{col}"></i>'
            f'<s style="transform:translateX({ox * 100:.1f}%)"><em></em></s>'
            f'<span class="pl-dot" style="transform:translateX({x * 100:.1f}%)"><em style="border-color:{col}"></em></span></div>'
            f'<div class="pl-ends"><span>低 {lo:,.2f}</span><span>開 {op or 0:,.2f}</span><span>高 {hi:,.2f}</span></div>')
    else:
        pos = '<div class="pl-miss">今日高低區間：★待核對</div>'
    pos_card = f'<section class="pl-c"><div class="pl-t">指數在今天區間的哪裡？</div>{pos}</section>'

    # ---- 權值與中小型 ----
    trio = [("加權", dash.get("twii_pct"), dash.get("twii_price")), ("未含金融", dash.get("ex_fin_pct"), dash.get("ex_fin_price")),
            ("櫃買", dash.get("otc_pct"), dash.get("otc_price"))]
    vals = [(n, _num(v)) for n, v, prc in trio if _num(prc)]
    if vals:
        top = max(max(abs(v or 0) for _, v in vals), 0.5)
        rel = []
        for n, v in vals:
            v = v or 0.0
            w = abs(v) / top * 50
            side = "left:50%;transform-origin:left center" if v >= 0 else "right:50%;transform-origin:right center"
            rel.append(f'<div class="pl-rr"><span>{n}</span><i><b style="{side};width:{w:.1f}%;'
                       f'background:{p["up"] if v > 0 else p["dn"] if v < 0 else p["muted"]}"></b></i>'
                       f'<em>{lv("rel_" + n, f"{v:+.2f}%")}</em></div>')
        small = "".join(rel)
    else:
        small = '<div class="pl-miss">指數漲跌：★待核對</div>'
    rel_card = f'<section class="pl-c"><div class="pl-t">權值股還是中小型強？</div>{small}</section>'

    # ---- 量能 ----
    t = _num(dash.get("turnover_billion"))
    proj = projected_turnover(dash, minutes_since_open)
    vol = (f'<div class="pl-k"><span>成交金額 <b class="pl-px">{lv("turn", f"{t:,.0f}") if t else "★待核對"}</b> 億</span></div>'
           + (f'<div class="pl-s">依目前速度推估全日約 {proj:,.0f} 億（推估，非實際）</div>' if proj else
              '<div class="pl-s">收盤後顯示全日實際成交；盤中開盤 15 分鐘後提供推估。</div>'))
    vol_card = f'<section class="pl-c"><div class="pl-t">量能夠不夠？</div>{vol}</section>'

    phase = escape(str(dash.get("market_phase", "")))
    stamp = escape(str(dash.get("data_time", "")))
    notes = "".join(f" · {escape(n)}" for n in (dash.get("stale_note"), header_note) if n)
    foot = (f'<div class="pl-foot">資料來源：證交所 MIS 大盤統計 · 資料時間 {stamp} · {phase}{notes}'
            ' · 每 15 秒檢查更新</div>')
    css = (
        "<style>"
        f".pl{{color:{p['ink']};font-variant-numeric:tabular-nums;margin:6px 0 12px}}"
        ".pl-g{display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:12px}"
        f".pl-c{{border:1px solid {p['rule']};border-radius:12px;background:{p['paper']};padding:12px 14px;min-width:0;box-shadow:0 1px 2px rgba(20,23,26,.04)}}"
        ".pl-score{grid-row:span 2}"
        f".pl-t{{font-size:.86rem;font-weight:700;color:{p['muted']};margin-bottom:8px}}"
        ".pl-sg{display:flex;align-items:center;gap:12px}.pl-sg svg{width:128px;height:auto;flex:none}"
        '.pl-big{font-size:2rem;font-weight:800;line-height:1;font-family:"JetBrains Mono",ui-monospace,monospace}'
        ".pl-v{font-size:.95rem;font-weight:700;margin-top:4px}"
        ".pc{display:grid;gap:7px;margin-top:10px}"
        ".pc-r{display:grid;grid-template-columns:3.4em 1fr 2.2em 4.4em;align-items:center;gap:8px;font-size:.82rem}"
        f".pc-r i{{position:relative;height:7px;border-radius:4px;background:{p['rule']};overflow:hidden}}"
        f".pc-r i b{{position:absolute;inset:0;transform-origin:left center;background:{p['ink']};opacity:.75;border-radius:4px}}"
        f'.pc-r em{{font-style:normal;font-weight:700;text-align:right;font-family:"JetBrains Mono",ui-monospace,monospace}}.pc-r small{{color:{p["muted"]}}}'
        f".pc-miss{{color:{p['muted']}}}"
        f".pl-n,.pl-s{{font-size:.8rem;color:{p['muted']};margin:8px 0 0;line-height:1.5}}"
        ".pl-k{display:flex;justify-content:space-between;align-items:baseline;gap:8px;flex-wrap:wrap;font-size:.95rem}"
        f".pl-k .u{{color:{p['up']};font-weight:700}}.pl-k .d{{color:{p['dn']};font-weight:700}}"
        '.pl-px{font-size:1.3rem;font-family:"JetBrains Mono",ui-monospace,monospace}'
        ".pl-seg{display:flex;gap:2px;height:14px;border-radius:7px;overflow:hidden;margin-top:8px}"
        f".pl-tug{{position:relative;height:14px;border-radius:7px;background:{p['dn']};overflow:hidden;margin-top:8px}}"
        ".pl-tug b{position:absolute;inset:0;transform-origin:left center}"
        f".pl-tug u{{position:absolute;left:50%;top:0;bottom:0;width:2px;margin-left:-1px;background:{p['paper']}}}"
        f".pl-rng{{position:relative;height:10px;border-radius:5px;background:{p['rule']};margin:16px 0 4px}}"
        ".pl-rng .pl-fill{position:absolute;inset:0;transform-origin:left center;border-radius:5px;opacity:.85}"
        ".pl-rng s,.pl-rng .pl-dot{position:absolute;inset:0;pointer-events:none}"
        f".pl-rng s em{{position:absolute;left:-1px;top:-5px;width:2px;height:20px;background:{p['ink']}}}"
        f".pl-rng .pl-dot em{{position:absolute;left:-8px;top:-4px;width:12px;height:12px;border-radius:50%;"
        f"background:{p['paper']};border:3px solid}}"
        f".pl-ends{{display:flex;justify-content:space-between;font-size:.76rem;color:{p['muted']}}}"
        ".pl-rr{display:grid;grid-template-columns:4.6em 1fr 4.6em;align-items:center;gap:8px;font-size:.85rem;min-height:24px}"
        ".pl-rr i{position:relative;height:10px}"
        f".pl-rr i::before{{content:'';position:absolute;left:50%;top:-3px;bottom:-3px;width:1px;background:{p['rule']}}}"
        '.pl-rr b{position:absolute;top:0;height:10px;border-radius:3px}.pl-rr em{font-style:normal;text-align:right;font-weight:700;font-family:"JetBrains Mono",ui-monospace,monospace}'
        f".pl-miss{{font-size:.88rem;color:{p['muted']}}}"
        f".pl-foot{{font-size:.76rem;color:{p['muted']};margin-top:8px}}"
        "@media (prefers-reduced-motion:no-preference){"
        ".pl-seg i{transition:flex-grow .6s cubic-bezier(.23,1,.32,1)}"
        ".pc-r i b,.pl-tug b,.pl-rng .pl-fill,.pl-rng .pl-dot,.pl-rng s{transition:transform .6s cubic-bezier(.23,1,.32,1)}"
        ".pl-rr b{transition:width .6s cubic-bezier(.23,1,.32,1)}"
        "@starting-style{.pc-r i b,.pl-tug b,.pl-rng .pl-fill{transform:scaleX(.03)}.pl-rng .pl-dot{transform:translateX(0)}}"
        "}"
        "@media (max-width:560px){.pl-score{grid-row:auto}.pl-sg svg{width:108px}}"
        "</style>")
    return (css + '<div class="pl" aria-label="盤勢脈動">'
            f'<div class="pl-g">{score_card}{breadth_card}{force_card}{pos_card}{rel_card}{vol_card}</div>{foot}</div>')
