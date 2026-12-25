"""V11.12.0 R5 即時動態視覺（純 CSS，不在頁面執行腳本）。

設計原則：
- 只有資料真的改變才播放動畫。畫面標記只由（上一筆值、目前值、相位）決定，
  同一筆資料重跑時輸出完全相同，Streamlit 不會更動 DOM，動畫不會重播。
- 相位 a/b 交替切換動畫名稱，讓瀏覽器在值改變時重新播放同一種動畫。
- 高頻更新（頁首每 10 秒）只動有變化的數字，約 0.28 秒；閃色只用透明度。
- prefers-reduced-motion：拿掉位移，保留顏色提示。
- 台股紅漲綠跌；文字使用文字色，顏色只放在圖形上。
"""
from __future__ import annotations

import math
from html import escape

REFRESH_REVISION = "11120-r150"
EASE = "cubic-bezier(.23,1,.32,1)"


def step(state, slot, value):
    """記錄某個顯示位置的上一筆值與相位。

    回傳 (prev, phase)。值沒變時回傳與上次相同的結果，所以畫面標記不變。
    第一次看到時 prev 為 None（不播放數字動畫）。
    """
    key = "lm_" + slot
    rec = state.get(key)
    if rec is None:
        rec = {"v": value, "prev": None, "p": "a"}
        state[key] = rec
    elif rec["v"] != value:
        rec = {"v": value, "prev": rec["v"], "p": "b" if rec["p"] == "a" else "a"}
        state[key] = rec
    return rec["prev"], rec["p"]


def _num(text):
    try:
        return float(str(text).replace(",", "").replace("+", "").replace("%", "").strip())
    except ValueError:
        return None


def direction(prev_text, text):
    a, b = _num(prev_text), _num(text)
    if a is None or b is None or a == b:
        return ""
    return "up" if b > a else "dn"


def roll(prev_text, text, phase, dirn=None):
    """數字滾動：只有改變的數字位置從下方（上漲）或上方（下跌）滑入。"""
    text = str(text)
    if prev_text is None or str(prev_text) == text:
        return f'<span class="lm-num">{escape(text)}</span>'
    dirn = dirn or direction(prev_text, text) or "up"
    old = str(prev_text).rjust(len(text))[-len(text):]
    out, k = [], 0
    for i in range(len(text) - 1, -1, -1):
        c = text[i]
        if c.isdigit() and c != old[i]:
            delay = min(k * 22, 110)
            k += 1
            out.append(f'<span class="lm-d lm-{dirn}-{phase}" style="animation-delay:{delay}ms">{escape(c)}</span>')
        else:
            out.append(escape(c))
    return '<span class="lm-num">' + "".join(reversed(out)) + "</span>"


def flash(inner, prev_text, text, phase):
    """漲跌閃色：值改變時底色亮起後淡出（紅漲綠跌）。"""
    d = "" if prev_text is None else direction(prev_text, text)
    if not d:
        return inner
    return f'<span class="lm-flash lm-flash-{d}-{phase}">{inner}</span>'


def live_value(state, slot, text, dirn=None):
    """數字滾動＋閃色的組合，回傳 HTML。"""
    prev, phase = step(state, slot, str(text))
    return flash(roll(prev, text, phase, dirn), prev, text, phase)


def fresh_mark(prev, phase):
    """資料時間改變時跳出的小勾（已更新）。第一次載入不顯示。"""
    if prev is None:
        return ""
    return (f'<span class="lm-ok lm-ok-{phase}" title="資料時間已更新" aria-hidden="true">'
            '<svg viewBox="0 0 16 16" width="12" height="12"><path d="M3.5 8.5l3 3 6-7" fill="none" '
            'stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg></span>')


def _palette(dark):
    if dark:
        return {"ink": "#F0F3F6", "muted": "#9AA5B4", "rule": "#252F3D", "paper": "#151B23",
                    "up": "#F26B7E", "dn": "#36C999", "good": "#36C999", "warn": "#E8A642", "bad": "#F26B7E",
                    "up_tint": "rgba(242,107,126,.22)", "dn_tint": "rgba(54,201,153,.20)"}
    return {"ink": "#14171A", "muted": "#525A65", "rule": "#E2E5E9", "paper": "#FFFFFF",
                "up": "#c8233f", "dn": "#037d58", "good": "#1d8a4e", "warn": "#b86b00", "bad": "#c8233f",
                "up_tint": "rgba(200,35,63,.14)", "dn_tint": "rgba(3,125,88,.14)"}


def motion_css(dark=False):
    """全站共用的動效 CSS。放在每次執行都會輸出的樣式區即可。"""
    p = _palette(dark)
    return f"""<style>
:root{{--lm-ease:{EASE};--lm-up-tint:{p['up_tint']};--lm-dn-tint:{p['dn_tint']}}}
.lm-num{{font-variant-numeric:tabular-nums}}
.lm-d{{display:inline-block}}
.lm-flash{{position:relative;isolation:isolate}}
.lm-flash::before{{content:"";position:absolute;inset:-1px -5px;border-radius:6px;z-index:-1;opacity:0;pointer-events:none}}
.lm-flash-up-a::before,.lm-flash-up-b::before{{background:var(--lm-up-tint)}}
.lm-flash-dn-a::before,.lm-flash-dn-b::before{{background:var(--lm-dn-tint)}}
.lm-flash-up-a::before,.lm-flash-dn-a::before{{animation:lm-glow-a 1.2s ease-out}}
.lm-flash-up-b::before,.lm-flash-dn-b::before{{animation:lm-glow-b 1.2s ease-out}}
@keyframes lm-glow-a{{0%,15%{{opacity:1}}100%{{opacity:0}}}}
@keyframes lm-glow-b{{0%,15%{{opacity:1}}100%{{opacity:0}}}}
.lm-ok{{display:inline-flex;align-items:center;justify-content:center;width:16px;height:16px;margin-left:5px;
border-radius:50%;color:#fff;background:{p['good']};vertical-align:-3px}}
@media (prefers-reduced-motion:no-preference){{
.lm-up-a{{animation:lm-up-a .28s var(--lm-ease) both}}.lm-up-b{{animation:lm-up-b .28s var(--lm-ease) both}}
.lm-dn-a{{animation:lm-dn-a .28s var(--lm-ease) both}}.lm-dn-b{{animation:lm-dn-b .28s var(--lm-ease) both}}
@keyframes lm-up-a{{from{{transform:translateY(.5em);opacity:0}}to{{transform:none;opacity:1}}}}
@keyframes lm-up-b{{from{{transform:translateY(.5em);opacity:0}}to{{transform:none;opacity:1}}}}
@keyframes lm-dn-a{{from{{transform:translateY(-.5em);opacity:0}}to{{transform:none;opacity:1}}}}
@keyframes lm-dn-b{{from{{transform:translateY(-.5em);opacity:0}}to{{transform:none;opacity:1}}}}
.lm-ok-a{{animation:lm-pop-a .26s var(--lm-ease) both}}.lm-ok-b{{animation:lm-pop-b .26s var(--lm-ease) both}}
@keyframes lm-pop-a{{from{{transform:scale(.6);opacity:0}}to{{transform:none;opacity:1}}}}
@keyframes lm-pop-b{{from{{transform:scale(.6);opacity:0}}to{{transform:none;opacity:1}}}}
.lm-needle-a{{animation:lm-needle-a .7s var(--lm-ease) both}}.lm-needle-b{{animation:lm-needle-b .7s var(--lm-ease) both}}
@keyframes lm-needle-a{{from{{transform:rotate(var(--lm-from))}}to{{transform:rotate(var(--lm-to))}}}}
@keyframes lm-needle-b{{from{{transform:rotate(var(--lm-from))}}to{{transform:rotate(var(--lm-to))}}}}
.lm-bar-a{{animation:lm-grow-a .42s var(--lm-ease) both}}.lm-bar-b{{animation:lm-grow-b .42s var(--lm-ease) both}}
@keyframes lm-grow-a{{from{{transform:scaleX(.08);opacity:.2}}to{{transform:none;opacity:1}}}}
@keyframes lm-grow-b{{from{{transform:scaleX(.08);opacity:.2}}to{{transform:none;opacity:1}}}}
.lm-in{{animation:lm-in .32s var(--lm-ease) both}}
@keyframes lm-in{{from{{transform:translateY(6px);opacity:0}}to{{transform:none;opacity:1}}}}
.lm-draw{{stroke-dasharray:1;animation:lm-draw .7s var(--lm-ease) both}}
@keyframes lm-draw{{from{{stroke-dashoffset:1}}to{{stroke-dashoffset:0}}}}
.lm-fill{{transition:transform .6s var(--lm-ease)}}
.lm-done-a{{animation:lm-done-a .3s var(--lm-ease) both}}.lm-done-b{{animation:lm-done-b .3s var(--lm-ease) both}}
@keyframes lm-done-a{{from{{transform:translateY(-4px);opacity:0}}to{{transform:none;opacity:1}}}}
@keyframes lm-done-b{{from{{transform:translateY(-4px);opacity:0}}to{{transform:none;opacity:1}}}}
}}
</style>""".replace("\n", "")


# ---------- 風險儀表 ----------

def _pt(cx, cy, r, t):
    a = math.pi * (1 - t)
    return cx + r * math.cos(a), cy - r * math.sin(a)


def _arc(cx, cy, r, t0, t1):
    x0, y0 = _pt(cx, cy, r, t0)
    x1, y1 = _pt(cx, cy, r, t1)
    return f"M{x0:.2f},{y0:.2f} A{r},{r} 0 0 1 {x1:.2f},{y1:.2f}"


def _angle(value, lo, hi):
    t = 0.0 if hi <= lo else (min(max(value, lo), hi) - lo) / (hi - lo)
    return -90 + 180 * t


def gauge_svg(state, slot, value, *, lo, hi, bands, dark=False):
    """半圓儀表的 SVG（不含文字說明）。value 為 None 時不畫指針。"""
    p = _palette(dark)
    cx, cy, r = 70, 66, 52
    segs, start = [], lo
    for upper, name, tone in bands:
        t0 = (start - lo) / (hi - lo)
        t1 = (min(upper, hi) - lo) / (hi - lo)
        segs.append(f'<path d="{_arc(cx, cy, r, t0 + .006, t1 - .006)}" stroke="{p[tone]}" '
                    'stroke-width="11" fill="none"/>')
        start = upper
    ticks = []
    for upper, _, _ in bands[:-1]:
        t = (upper - lo) / (hi - lo)
        x, y = _pt(cx, cy, r + 13, t)
        ticks.append(f'<text x="{x:.1f}" y="{y + 3:.1f}" text-anchor="middle" font-size="9" fill="{p["muted"]}">'
                     f'{upper:g}</text>')
    needle = ""
    if value is not None and math.isfinite(value):
        prev, phase = step(state, slot, round(float(value), 2))
        to = _angle(value, lo, hi)
        frm = _angle(prev, lo, hi) if prev is not None else -90.0
        needle = (f'<g class="lm-needle lm-needle-{phase}" style="--lm-from:{frm:.1f}deg;--lm-to:{to:.1f}deg;'
                  f'transform:rotate({to:.1f}deg);transform-box:view-box;transform-origin:{cx}px {cy}px">'
                  f'<line x1="{cx}" y1="{cy}" x2="{cx}" y2="{cy - r + 9}" stroke="{p["ink"]}" stroke-width="3" '
                  'stroke-linecap="round"/></g>'
                  f'<circle cx="{cx}" cy="{cy}" r="5.5" fill="{p["ink"]}"/>')
    return f'<svg viewBox="0 -10 140 86" aria-hidden="true">{"".join(segs)}{"".join(ticks)}{needle}</svg>'


def gauge_html(state, slot, value, *, lo, hi, bands, title, value_text, verdict, note="", dark=False):
    """半圓儀表。bands=[(上限, 名稱, 'good'|'warn'|'bad'), ...]，依序由低到高。

    指針從上一筆值轉到目前值；第一次顯示從最左邊轉入。value 為 None 時顯示待核對。
    """
    p = _palette(dark)
    svg = gauge_svg(state, slot, value, lo=lo, hi=hi, bands=bands, dark=dark)
    shown = value_text if value is not None and math.isfinite(value) else "★待核對"
    legend = "".join(f'<span><i style="background:{p[tone]}"></i>{escape(name)}</span>' for _, name, tone in bands)
    aria = f"{title}：{shown}，{verdict}"
    return (
        f'<div class="lm-gauge" role="img" aria-label="{escape(aria)}" style="--lm-ink:{p["ink"]};--lm-muted:{p["muted"]};'
        f'--lm-rule:{p["rule"]};--lm-paper:{p["paper"]}">'
        '<style>.lm-gauge{display:flex;align-items:center;gap:14px;flex-wrap:wrap;padding:12px 14px;border:1px solid var(--lm-rule);'
        'border-radius:12px;background:var(--lm-paper);color:var(--lm-ink);margin:8px 0;box-shadow:0 1px 2px rgba(20,23,26,.04)}'
        '.lm-gauge svg{width:150px;height:auto;flex:none}.lm-gauge .g-t{font-size:.8rem;color:var(--lm-muted)}'
        '.lm-gauge .g-v{font-size:1.5rem;font-weight:750;font-family:"JetBrains Mono",ui-monospace,monospace;font-variant-numeric:tabular-nums;line-height:1.3}'
        '.lm-gauge .g-s{font-size:.86rem;font-weight:650}.lm-gauge .g-n{font-size:.76rem;color:var(--lm-muted);margin-top:3px;max-width:36ch}'
        '.lm-gauge .g-l{display:flex;gap:10px;flex-wrap:wrap;font-size:.74rem;color:var(--lm-muted);margin-top:4px}'
        '.lm-gauge .g-l i{display:inline-block;width:8px;height:8px;border-radius:2px;margin-right:4px}</style>'
        f'{svg}'
        f'<div><div class="g-t">{escape(title)}</div><div class="g-v">{escape(shown)}</div>'
        f'<div class="g-s">{escape(verdict)}</div><div class="g-l">{legend}</div>'
        + (f'<div class="g-n">{escape(note)}</div>' if note else "") + '</div></div>'
    )


def vix_gauge_html(state, vix, verdict, dark=False):
    """沿用戰報燈號門檻：VIX 20 以下穩健、20～25 警戒、25 以上高防禦。"""
    return gauge_html(
        state, "vix", vix, lo=10, hi=40,
        bands=[(20, "穩健 <20", "good"), (25, "警戒 20–25", "warn"), (40, "高防禦 ≥25", "bad")],
        title="VIX 波動位階（華爾街終盤）",
        value_text=f"VIX {vix:.2f}" if vix is not None and math.isfinite(vix) else "★待核對",
        verdict=f"綜合燈號：{verdict}",
        note="燈號另計標普 500 與日圓條件，與 VIX 位置可能不同。", dark=dark)


# ---------- 三大法人雙向長條 ----------

def _lots(v):
    return f"{v:+,.0f}" if abs(v) >= 10 else f"{v:+,.3f}"


def institutional_html(state, slot, rec, date_text, dark=False):
    """外資、投信、自營商與合計的買賣超，以中線為零的雙向長條呈現（買超紅、賣超綠）。"""
    p = _palette(dark)
    rows = [("外陸資", rec["foreign_lots"]), ("投信", rec["trust_lots"]),
            ("自營商", rec["dealer_lots"]), ("合計", rec["total_lots"])]
    top = max((abs(v) for _, v in rows), default=0) or 1.0
    _, phase = step(state, slot, (date_text, tuple(round(v, 3) for _, v in rows)))
    body = []
    for i, (name, v) in enumerate(rows):
        w = 50 * abs(v) / top
        side = "left:50%;transform-origin:left center" if v >= 0 else "right:50%;transform-origin:right center"
        color = p["up"] if v > 0 else p["dn"] if v < 0 else p["muted"]
        verb = "買超" if v > 0 else "賣超" if v < 0 else "持平"
        body.append(
            f'<div class="ib-r{" ib-sum" if name == "合計" else ""}" role="listitem" '
            f'aria-label="{name}{verb} {abs(v):,.3f} 張">'
            f'<span class="ib-n">{name}</span><span class="ib-t">'
            f'<i class="ib-b lm-bar-{phase}" style="{side};width:{w:.2f}%;background:{color};animation-delay:{i * 60}ms"></i>'
            f'</span><span class="ib-v" title="{v:+,.3f} 張">{_lots(v)} 張</span></div>')
    css = (
        f'<style>.lm-ib{{border:1px solid {p["rule"]};border-radius:12px;padding:10px 14px;margin:6px 0 10px;'
        f'background:{p["paper"]};color:{p["ink"]};box-shadow:0 1px 2px rgba(20,23,26,.04)}}.lm-ib .ib-h{{display:flex;justify-content:space-between;gap:8px;'
        f'flex-wrap:wrap;font-size:.84rem;font-weight:650;margin-bottom:6px}}.lm-ib .ib-h small{{font-weight:400;color:{p["muted"]}}}'
        '.lm-ib .ib-r{display:grid;grid-template-columns:3.4em 1fr 7.2em;align-items:center;gap:8px;font-size:.82rem;'
        'min-height:24px;font-variant-numeric:tabular-nums}.lm-ib .ib-sum{border-top:1px dashed ' + p["rule"] +
        ';margin-top:3px;padding-top:4px;font-weight:650}.lm-ib .ib-t{position:relative;height:12px}'
        '.lm-ib .ib-t::before{content:"";position:absolute;left:50%;top:-3px;bottom:-3px;width:1px;background:' + p["rule"] +
        '}.lm-ib .ib-b{position:absolute;top:0;height:12px;border-radius:3px;display:block}'
        '.lm-ib .ib-v{text-align:right;white-space:nowrap;font-family:"JetBrains Mono",ui-monospace,monospace}</style>')
    return (css + '<div class="lm-ib"><div class="ib-h"><span>證交所三大法人買賣超</span>'
            f'<small>{escape(date_text)} · 紅色買超　綠色賣超</small></div>'
            '<div role="list">' + "".join(body) + '</div></div>')


# ---------- 完成提示 ----------

def done_chip(state, slot, key, text, dark=False):
    """資料更新完成提示：內容改變時由上方滑入，平時靜止。"""
    p = _palette(dark)
    _, phase = step(state, slot, key)
    return (f'<div class="lm-done lm-done-{phase}" role="status" style="display:inline-flex;align-items:center;gap:7px;'
            f'padding:5px 12px 5px 6px;border-radius:999px;border:1px solid {p["rule"]};background:{p["paper"]};'
            f'color:{p["ink"]};font-size:.8rem;margin:4px 0 8px;font-variant-numeric:tabular-nums">'
            f'<span class="lm-ok" style="margin:0" aria-hidden="true"><svg viewBox="0 0 16 16" width="12" height="12">'
            '<path d="M3.5 8.5l3 3 6-7" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" '
            f'stroke-linejoin="round"/></svg></span>{escape(text)}</div>')


# ---------- 戰報判讀主視覺（R6） ----------

VIX_BANDS = [(20, "穩健 <20", "good"), (25, "警戒 20–25", "warn"), (40, "高防禦 ≥25", "bad")]


def light_tone(light_tag):
    t = str(light_tag)
    return "bad" if "紅燈" in t else "warn" if "黃燈" in t else "good" if "綠燈" in t else "muted"


def _strip_badge(text):
    """去掉燈號前的表情符號，狀態改由繪製的圓點表示。"""
    s = str(text).strip()
    while s and not ("\u4e00" <= s[0] <= "\u9fff" or s[0].isalnum()):
        s = s[1:].lstrip()
    return s or str(text)


def _meter(state, slot, label, prob, dark):
    p = _palette(dark)
    prev, phase = step(state, slot, int(prob))
    v = max(0.0, min(1.0, prob / 100))
    num = roll(None if prev is None else str(prev), str(int(prob)), phase)
    side = "偏多" if prob > 55 else "偏空" if prob < 45 else "接近五五波"
    return (
        f'<div class="vd-m" role="meter" aria-valuemin="0" aria-valuemax="100" aria-valuenow="{int(prob)}" '
        f'aria-label="{escape(label)} {int(prob)}%，{side}">'
        f'<div class="vd-ml"><span>{escape(label)}</span><b>{num}<small>%</small></b></div>'
        f'<div class="vd-bar"><i class="lm-meter-{phase}" style="--v:{v:.3f};transform:scaleX({v:.3f});background:{p["up"]}"></i>'
        '<u title="50%"></u></div>'
        f'<div class="vd-side">{side}</div></div>')


def verdict_html(state, *, light_tag, cash_band, vix, open_prob, close_prob, target, momentum, ready, dark=False):
    """戰報判讀主視覺：燈號結論、VIX 儀表、開盤與終場收紅機率量尺。

    量尺中央刻度為 50%（五五波），長條長度與數字一致。資料不足時不畫量尺、不估算。
    """
    p = _palette(dark)
    tone = light_tone(light_tag)
    ink = p[tone] if tone != "muted" else p["muted"]
    tint = {"good": ("rgba(29,138,78,.06)", "rgba(54,201,153,.09)"),
            "warn": ("rgba(184,107,0,.07)", "rgba(232,166,66,.10)"),
            "bad": ("rgba(200,35,63,.06)", "rgba(242,107,126,.10)"),
            "muted": ("rgba(82,90,101,.05)", "rgba(154,165,180,.07)")}[tone][1 if dark else 0]
    edge = {"good": "29,138,78", "warn": "184,107,0", "bad": "200,35,63", "muted": "82,90,101"}[tone]
    _, sphase = step(state, "vd_state", (tone, str(cash_band)))
    status = _strip_badge(light_tag)
    svg = gauge_svg(state, "vd_vix", vix, lo=10, hi=40, bands=VIX_BANDS, dark=dark)
    vix_ok = vix is not None and math.isfinite(vix)
    vix_text = f"{vix:.2f}" if vix_ok else "★待核對"
    legend = "".join(f'<span><i style="background:{p[t]}"></i>{escape(n)}</span>' for _, n, t in VIX_BANDS)
    if ready and open_prob is not None and close_prob is not None:
        probs = (_meter(state, "vd_open", f"{target}開盤收紅", open_prob, dark)
                 + _meter(state, "vd_close", "終場收紅", close_prob, dark))
    else:
        probs = '<div class="vd-none">跨市資料不足，暫停估算開盤與終場機率。</div>'
    css = (
        "<style>"
        f".lm-vd{{display:grid;grid-template-columns:minmax(0,1.05fr) auto minmax(0,1.25fr);gap:14px 22px;"
        f"align-items:center;padding:16px 18px;margin:8px 0 12px;border-radius:14px;background:{tint};"
        f"border:1px solid rgba({edge},.32);color:{p['ink']};font-variant-numeric:tabular-nums}}"
        ".lm-vd .vd-s{display:flex;align-items:center;gap:10px;font-size:1.65rem;font-weight:800;"
        f"line-height:1.15;color:{ink};letter-spacing:.01em}}"
        f".lm-vd .vd-s svg{{flex:none}}.lm-vd .vd-c{{margin-top:8px;font-size:.92rem;color:{p['ink']}}}"
        ".lm-vd .vd-c b{font-size:1.05rem}"
        f".lm-vd .vd-n{{margin-top:6px;font-size:.8rem;color:{p['muted']};line-height:1.45}}"
        f".lm-vd .vd-g{{display:flex;flex-direction:column;align-items:center;gap:2px;padding:0 6px;"
        f"border-left:1px solid {p['rule']};border-right:1px solid {p['rule']}}}"
        ".lm-vd .vd-g svg{width:136px;height:auto}"
        '.lm-vd .vd-gv{font-size:1.15rem;font-weight:750;margin-top:-4px;font-family:"JetBrains Mono",ui-monospace,monospace}'
        f".lm-vd .vd-gv small{{font-size:.74rem;font-weight:600;color:{p['muted']};margin-right:4px}}"
        f".lm-vd .vd-gl{{display:flex;gap:8px;flex-wrap:wrap;justify-content:center;font-size:.72rem;color:{p['muted']}}}"
        ".lm-vd .vd-gl i{display:inline-block;width:7px;height:7px;border-radius:2px;margin-right:3px}"
        ".lm-vd .vd-p{display:flex;flex-direction:column;gap:12px;min-width:0}"
        ".lm-vd .vd-ml{display:flex;justify-content:space-between;align-items:baseline;gap:8px;font-size:.86rem}"
        '.lm-vd .vd-ml b{font-size:1.45rem;font-weight:800;line-height:1;font-family:"JetBrains Mono",ui-monospace,monospace}'
        ".lm-vd .vd-ml small{font-size:.8rem;margin-left:1px}"
        f".lm-vd .vd-bar{{position:relative;height:8px;border-radius:4px;background:{p['rule']};margin-top:6px;overflow:hidden}}"
        ".lm-vd .vd-bar i{position:absolute;inset:0;transform-origin:left center;border-radius:4px}"
        f".lm-vd .vd-bar u{{position:absolute;left:50%;top:-2px;bottom:-2px;width:2px;margin-left:-1px;background:{p['paper']};opacity:.9}}"
        f".lm-vd .vd-side{{font-size:.74rem;color:{p['muted']};margin-top:3px}}"
        f".lm-vd .vd-none{{font-size:.9rem;color:{p['muted']}}}"
        "@media (max-width:720px){.lm-vd{grid-template-columns:minmax(0,1fr) auto}"
        ".lm-vd .vd-p{grid-column:1 / -1}.lm-vd .vd-g{border-right:0;padding-right:0}"
        ".lm-vd .vd-s{font-size:1.4rem}}"
        "@media (max-width:480px){.lm-vd{grid-template-columns:minmax(0,1fr);padding:14px;gap:12px}"
        f".lm-vd .vd-g{{display:grid;grid-template-columns:auto 1fr;align-items:center;column-gap:12px;border:0;"
        f"border-top:1px solid {p['rule']};border-bottom:1px solid {p['rule']};padding:8px 0}}"
        ".lm-vd .vd-g svg{width:104px;grid-row:span 2}.lm-vd .vd-gv{margin-top:0}"
        ".lm-vd .vd-gl{justify-content:flex-start}.lm-vd .vd-s{font-size:1.45rem}}"
        "@media (prefers-reduced-motion:no-preference){"
        ".lm-meter-a{animation:lm-meter-a .9s var(--lm-ease) both}.lm-meter-b{animation:lm-meter-b .9s var(--lm-ease) both}"
        ".vd-m+.vd-m .lm-meter-a,.vd-m+.vd-m .lm-meter-b{animation-delay:.12s}"
        "@keyframes lm-meter-a{from{transform:scaleX(.03)}to{transform:scaleX(var(--v))}}"
        "@keyframes lm-meter-b{from{transform:scaleX(.03)}to{transform:scaleX(var(--v))}}}"
        "</style>")
    dot = (f'<svg width="20" height="20" viewBox="0 0 20 20" aria-hidden="true"><circle cx="10" cy="10" r="9" '
           f'fill="{ink}" opacity=".18"/><circle cx="10" cy="10" r="5.5" fill="{ink}"/></svg>')
    return (
        css + f'<section class="lm-vd" aria-label="跨市判讀：{escape(status)}，參考現金 {escape(str(cash_band))}">'
        f'<div class="vd-st"><div class="vd-s lm-done-{sphase}">{dot}{escape(status)}</div>'
        f'<div class="vd-c">參考現金 <b>{escape(str(cash_band))}</b></div>'
        '<div class="vd-n">跨市風險模型，與加權漲跌分開判讀。燈號另計標普 500 與日圓條件。</div></div>'
        f'<div class="vd-g" role="img" aria-label="VIX {escape(vix_text)}">{svg}'
        f'<div class="vd-gv"><small>VIX</small>{escape(vix_text)}</div><div class="vd-gl">{legend}</div></div>'
        f'<div class="vd-p">{probs}<div class="vd-n">{escape(str(momentum))}</div></div>'
        '</section>')


# ---------- 瀏覽器原生細節與深色元件（R6） ----------

def surface_css(dark=False):
    """選取反白、捲軸、焦點框與數字等寬；深色主題另外覆寫 Streamlit 的輸入框、次要按鈕、開關、分頁與程式碼框。"""
    if dark:
        acc, sel_bg, sel_fg, thumb, track = "#56B4C6", "rgba(86,180,198,.26)", "#F0F3F6", "#252F3D", "#0E1217"
    else:
        acc, sel_bg, sel_fg, thumb, track = "#0F5C6E", "rgba(15,92,110,.16)", "#14171A", "#CBD2DA", "#F1F2EE"
    css = [
        f"::selection{{background:{sel_bg};color:{sel_fg}}}",
        f"html{{scrollbar-color:{thumb} {track};accent-color:{acc};caret-color:{acc}}}",
        f"::-webkit-scrollbar{{width:10px;height:10px}}::-webkit-scrollbar-track{{background:{track}}}",
        f"::-webkit-scrollbar-thumb{{background:{thumb};border-radius:8px;border:2px solid {track}}}",
        (f"button:focus-visible,a:focus-visible,input:focus-visible,textarea:focus-visible,[role=tab]:focus-visible,"
        f"[role=radio]:focus-visible,[role=switch]:focus-visible{{outline:2px solid {acc}!important;outline-offset:2px!important}}"),
        "[data-testid=stMetricValue],[data-testid=stTable] td,[data-testid=stDataFrame],.wr-kpi-val,.wr-kpi-sub{font-variant-numeric:tabular-nums}",
        "a{text-underline-offset:.18em}",
    ]
    if not dark:
        # 分段按鈕選中時使用深青主色，對比度超過 7:1（WCAG AAA）
        css.append("[data-testid=stButtonGroup] button[aria-checked=true] p{color:#0F5C6E}")
    if dark:
        css += [
            # 輸入框與下拉選單
            ("[data-testid=stTextInputRootElement],[data-testid=stNumberInputContainer],[data-baseweb=textarea],"
            "[data-baseweb=select]>div{background:#151B23!important;border-color:#252F3D!important}"),
            ("[data-testid=stTextInputRootElement] input,[data-testid=stNumberInputContainer] input,textarea,"
            "[data-baseweb=select] div{color:#F0F3F6!important;-webkit-text-fill-color:#F0F3F6}"),
            "input::placeholder,textarea::placeholder{color:#9AA5B4!important;-webkit-text-fill-color:#9AA5B4}",
            # 次要按鈕（例如「刷新」，保留深色背景與高對比文字契約）
            ("[data-testid=stBaseButton-secondary],[data-testid=stDownloadButton] button{background:#0F1A2C!important;"
            "color:#E2E8F0!important;border-color:#252F3D!important}"),
            "[data-testid=stBaseButton-secondary] p,[data-testid=stDownloadButton] button p{color:inherit!important}",
            ("@media (hover:hover){[data-testid=stBaseButton-secondary]:hover,[data-testid=stDownloadButton] button:hover"
            "{border-color:#56B4C6!important;color:#F0F3F6!important}}"),
            # 開關
            "[data-testid=stCheckbox] label>div:first-of-type{background:#252F3D!important}",
            "[data-testid=stCheckbox] label>div:first-of-type>div{background:#CBD5E1!important}",
            "[data-testid=stCheckbox] label:has(input:checked)>div:first-of-type{background:#0F5C6E!important}",
            "[data-testid=stCheckbox] label:has(input:checked)>div:first-of-type>div{background:#F0F3F6!important}",
            # 分頁（第一層維持實心，其餘選中改為 Quiet Precision 青色微亮）
            "[data-testid=stButtonGroup] button{color:#CBD5E1!important}[data-testid=stButtonGroup] button p{color:inherit!important}",
            ("[data-testid=stButtonGroup] button:not([aria-checked=true]){background:#151B23!important;"
             "border-color:#252F3D!important}"),
            ("[data-testid=stButtonGroup] button[aria-checked=true]{background:rgba(86,180,198,.16)!important;"
            "color:#E6F4F7!important;border-color:rgba(86,180,198,.48)!important}"),
            ('html body .block-container [class*="st-key-v113_sub_"] button[aria-checked=true]{'
             "background:rgba(86,180,198,.16)!important;box-shadow:inset 0 -2px #56B4C6!important}"),
            'html body .block-container [class*="st-key-v113_sub_"] button[aria-checked=true] *{color:#E6F4F7!important}',
            'html body .block-container [class*="st-key-v113_sub_"] button:not([aria-checked=true]) *{color:#CBD5E1!important}',
            # 程式碼框（LINE 複製框）
            "[data-testid=stCode] pre,[data-testid=stCode] code{background:#0E1217!important;color:#E2E8F0!important}",
            "[data-testid=stCode] pre{border:1px solid #252F3D!important}",
            # 警示框文字
            "[data-testid=stAlert] p{color:inherit!important}",
        ]
    return "<style>" + "".join(css) + "</style>"
