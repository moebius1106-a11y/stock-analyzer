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

REFRESH_REVISION = "11120-r51"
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
        return {"ink": "#eef6ff", "muted": "#a9bdd4", "rule": "#2f4560", "paper": "#0f1d2e",
                    "up": "#ff7c83", "dn": "#42dca0", "good": "#3fcf8e", "warn": "#f5b14c", "bad": "#ff6b6b",
                    "up_tint": "rgba(255,110,120,.26)", "dn_tint": "rgba(60,215,155,.24)"}
    return {"ink": "#12253f", "muted": "#4f6680", "rule": "#d7e2ef", "paper": "#ffffff",
                "up": "#c8233f", "dn": "#037d58", "good": "#1d8a4e", "warn": "#b86b00", "bad": "#c8233f",
                "up_tint": "rgba(220,38,38,.16)", "dn_tint": "rgba(5,150,105,.16)"}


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


def gauge_html(state, slot, value, *, lo, hi, bands, title, value_text, verdict, note="", dark=False):
    """半圓儀表。bands=[(上限, 名稱, 'good'|'warn'|'bad'), ...]，依序由低到高。

    指針從上一筆值轉到目前值；第一次顯示從最左邊轉入。value 為 None 時顯示待核對。
    """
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
    if value is None or not math.isfinite(value):
        needle = ""
        shown = "★待核對"
    else:
        prev, phase = step(state, slot, round(float(value), 2))
        to = _angle(value, lo, hi)
        frm = _angle(prev, lo, hi) if prev is not None else -90.0
        needle = (f'<g class="lm-needle lm-needle-{phase}" style="--lm-from:{frm:.1f}deg;--lm-to:{to:.1f}deg;'
                  f'transform:rotate({to:.1f}deg);transform-box:view-box;transform-origin:{cx}px {cy}px">'
                  f'<line x1="{cx}" y1="{cy}" x2="{cx}" y2="{cy - r + 9}" stroke="{p["ink"]}" stroke-width="3" '
                  'stroke-linecap="round"/></g>'
                  f'<circle cx="{cx}" cy="{cy}" r="5.5" fill="{p["ink"]}"/>')
        shown = value_text
    legend = "".join(f'<span><i style="background:{p[tone]}"></i>{escape(name)}</span>' for _, name, tone in bands)
    aria = f"{title}：{shown}，{verdict}"
    return (
        f'<div class="lm-gauge" role="img" aria-label="{escape(aria)}" style="--lm-ink:{p["ink"]};--lm-muted:{p["muted"]};'
        f'--lm-rule:{p["rule"]};--lm-paper:{p["paper"]}">'
        '<style>.lm-gauge{display:flex;align-items:center;gap:14px;flex-wrap:wrap;padding:12px 14px;border:1px solid var(--lm-rule);'
        'border-radius:14px;background:var(--lm-paper);color:var(--lm-ink);margin:8px 0}'
        '.lm-gauge svg{width:150px;height:auto;flex:none}.lm-gauge .g-t{font-size:.8rem;color:var(--lm-muted)}'
        '.lm-gauge .g-v{font-size:1.5rem;font-weight:750;font-variant-numeric:tabular-nums;line-height:1.3}'
        '.lm-gauge .g-s{font-size:.86rem;font-weight:650}.lm-gauge .g-n{font-size:.76rem;color:var(--lm-muted);margin-top:3px;max-width:36ch}'
        '.lm-gauge .g-l{display:flex;gap:10px;flex-wrap:wrap;font-size:.74rem;color:var(--lm-muted);margin-top:4px}'
        '.lm-gauge .g-l i{display:inline-block;width:8px;height:8px;border-radius:2px;margin-right:4px}</style>'
        f'<svg viewBox="0 -10 140 86" aria-hidden="true">{"".join(segs)}{"".join(ticks)}{needle}</svg>'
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
        f'<style>.lm-ib{{border:1px solid {p["rule"]};border-radius:14px;padding:10px 14px;margin:6px 0 10px;'
        f'background:{p["paper"]};color:{p["ink"]}}}.lm-ib .ib-h{{display:flex;justify-content:space-between;gap:8px;'
        f'flex-wrap:wrap;font-size:.84rem;font-weight:650;margin-bottom:6px}}.lm-ib .ib-h small{{font-weight:400;color:{p["muted"]}}}'
        '.lm-ib .ib-r{display:grid;grid-template-columns:3.4em 1fr 7.2em;align-items:center;gap:8px;font-size:.82rem;'
        'min-height:24px;font-variant-numeric:tabular-nums}.lm-ib .ib-sum{border-top:1px dashed ' + p["rule"] +
        ';margin-top:3px;padding-top:4px;font-weight:650}.lm-ib .ib-t{position:relative;height:12px}'
        '.lm-ib .ib-t::before{content:"";position:absolute;left:50%;top:-3px;bottom:-3px;width:1px;background:' + p["rule"] +
        '}.lm-ib .ib-b{position:absolute;top:0;height:12px;border-radius:3px;display:block}'
        '.lm-ib .ib-v{text-align:right;white-space:nowrap}</style>')
    return (css + '<div class="lm-ib"><div class="ib-h"><span>🏦 證交所三大法人買賣超</span>'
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
