"""Read-only session traces. A timer tick alone is never a market observation."""
from __future__ import annotations

from base64 import b64encode
from html import escape
from math import isfinite


def collect(state, channel, quote, value, identity=None):
    """Sparse, bounded, per-session samples. Ignore repeats and time reversals."""
    if (not quote or not quote.get("usable") or isinstance(value, bool)
            or value is None or not isfinite(value)):
        return []
    key = "tape111_" + channel
    stamp = quote["stamp"]
    scope = (stamp.date(), identity)
    old_scope, points = state.get(key, (None, []))
    if scope != old_scope:
        points = []
    if points:
        gap = (stamp - points[-1][0]).total_seconds()
        if gap < 0:
            return []
        if gap > (180 if channel == "fx" else 90):
            points = []
        elif gap == 0:
            points = points[:-1]
    points = points[-89:] + [(stamp, value)]
    state[key] = (scope, points)
    return points


def mini(points, color):
    """Time-scaled observations. Axes span the observed window only."""
    if len(points) < 2:
        return '<div class="lv-wait">等待下一筆來源報價</div>'
    start, end = points[0][0], points[-1][0]
    span = (end - start).total_seconds()
    if span <= 0:
        return ""
    lo, hi = min(p for _, p in points), max(p for _, p in points)
    xy = [(5 + 230 * (t - start).total_seconds()/span,
           24 if hi == lo else 41 - 34*(v-lo)/(hi-lo)) for t, v in points]
    path = " ".join(f"{x:.2f},{y:.2f}" for x, y in xy)
    yy = xy[-1][1]
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="240" height="48" viewBox="0 0 240 48" preserveAspectRatio="none">'
            f'<polygon fill="{color}" opacity=".09" points="5,48 {path} 235,48"/>'
            f'<polyline stroke="{color}" stroke-width="2.2" stroke-linejoin="round" fill="none" points="{path}"/>'
            f'<circle cx="235" cy="{yy:.2f}" r="3.4" fill="{color}"/></svg>')
    encoded = b64encode(svg.encode("ascii")).decode("ascii")
    alt = f"{start:%H:%M:%S} 至 {end:%H:%M:%S}，最低 {lo:,.3f}，最高 {hi:,.3f}"
    return f'<img class="lv-spark" alt="{alt}" src="data:image/svg+xml;base64,{encoded}"/>'


def movement(points, digits, unit, active):
    if not active or len(points) < 2:
        return ""
    delta = round(points[-1][1] - points[-2][1], digits)
    mark = "▲" if delta > 0 else "▼" if delta < 0 else "＝"
    tone = "rise" if delta > 0 else "fall" if delta < 0 else ""
    change = f"{abs(delta):,.{digits}f} {unit}" if delta else "持平"
    return (f'<div class="lv-move {tone}">較 {points[-2][0]:%H:%M:%S}　{mark} {change}</div>')


def quote_board(state, idx, fx, history, label=None, pct=None, identity=None, profit=None, dark=False):
    """One data snapshot drives the numbers, direction, time and small charts."""
    bg, ink, muted, rule, up, down, blue, gold = (
        ("#151B23", "#F0F3F6", "#9AA5B4", "#252F3D", "#F26B7E", "#36C999", "#56B4C6", "#E8A849")
        if dark else ("#FFFFFF", "#14171A", "#525A65", "#E2E5E9", "#C8233F", "#037D58", "#0F5C6E", "#A15C07")
    )
    css = f"""<style>
.m98.lv{{container-type:inline-size;--lv-up:{up};--lv-down:{down};background:{bg};color:{ink};
border:1px solid {rule};border-radius:12px;overflow:hidden;box-shadow:0 1px 2px rgba(20,23,26,.04);font-variant-numeric:tabular-nums}}
.lv .lv-title,.lv .lv-row{{display:flex;align-items:center;justify-content:space-between;gap:4px 12px;flex-wrap:wrap}}
.lv .lv-title{{background:{blue}0c;padding:10px 16px;border-bottom:1px solid {rule};font-size:.84rem}}
.lv .lv-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,226px),1fr));gap:1px;background:{rule}}}
.lv .lv-tile{{padding:13px 16px;background:{bg};min-width:0;overflow-wrap:anywhere}}
.lv .lv-value{{font-size:clamp(1.28rem,4.5cqw,1.72rem);font-weight:700;font-family:"JetBrains Mono",ui-monospace,monospace;line-height:1.35;letter-spacing:-.025em}}
.lv .lv-sub,.lv .lv-move,.lv .lv-time{{color:{muted};font-size:.78rem;line-height:1.55}}
.lv .lv-time{{font-size:.75rem;font-family:"JetBrains Mono",ui-monospace,monospace}}.lv .lv-name{{font-size:.9rem;font-weight:650}}
.lv .lv-tag{{font-size:.72rem;font-weight:600;padding:2px 7px;border-radius:5px;background:{blue}14;color:{blue}}}
.lv .lv-warn{{color:{gold};background:{gold}15}}.lv .rise{{color:{up}}}.lv .fall{{color:{down}}}
.lv .lv-wait{{display:flex;align-items:center;justify-content:center;
height:46px;color:{muted};font-size:.78rem;background:{blue}08;border-radius:6px;margin:5px 0}}
.lv .lv-spark{{width:100%;height:46px;display:block;margin:5px 0}}
@container(max-width:475px){{.lv .lv-grid{{grid-template-columns:1fr}}.lv .lv-tile{{padding:10px 14px}}
.lv .lv-spark,.lv .lv-wait{{height:32px}}.lv .lv-value{{font-size:1.35rem}}}}
@media(prefers-reduced-motion:no-preference){{.lv .lv-move{{animation:lv-enter .35s ease-out}}
@keyframes lv-enter{{from{{transform:translateY(2px);opacity:.65}}to{{transform:none;opacity:1}}}}}}
</style>"""
    def tone(n):
        return "rise" if n > 0 else "fall" if n < 0 else ""

    def tile(name, q, main, sub, line, color, change, origin, hint):
        status = q["status"] if q else "無報價"
        warn = "" if q and q["usable"] else " lv-warn"
        when = f"{q['day'][5:]} {q['time']}" if q else "待核對"
        if q and not q["usable"]:
            visual = '<div class="lv-wait">暫停更新 · 僅供參考</div>'
        else:
            if q and q["status"] in ("收盤", "盤後更新") and len(line) < 2:
                visual = '<div class="lv-wait">收盤快照 · 未累積盤中序列</div>'
            else:
                visual = mini(line, color) if q else '<div class="lv-wait">等待資料來源</div>'
        return (f'<div class="lv-tile"><div class="lv-row"><span class="lv-name">{escape(name)}</span>'
                f'<span role="status" class="lv-tag{warn}">{escape(status)}</span></div>'
                f'<div class="lv-row"><span class="lv-value">{main}</span>{change}</div>'
                f'<div class="lv-sub">{sub}</div>{visual}'
                f'<div class="lv-row lv-time"><span>{origin} · {when}</span><span>{hint}</span></div></div>')

    tape = collect(state, "index", idx, idx["price"], idx["prev"])
    active = idx["status"] == "盤中"
    # Only show the most recent contiguous intraday segment.
    recent = history[-30:]
    if (len(recent) > 2 and idx["status"] == "盤後更新"
            and (recent[-1][0]-recent[-2][0]).total_seconds() > 180):
        recent = recent[:-1]
    for k in range(len(recent)-1, 0, -1):
        if (recent[k][0]-recent[k-1][0]).total_seconds() > 180:
            recent = recent[k:]
            break
    cards = [tile("加權指數", idx, f'{idx["price"]:,.2f}',
                  f'<strong class="{tone(idx["pct"])}">{idx["change"]:+,.2f}　{idx["pct"]:+.2f}%</strong>　昨收 {idx["prev"]:,.2f}',
                  recent, blue, movement(tape, 2, "點", active), "TWSE",
                  f'{recent[0][0]:%H:%M}–{recent[-1][0]:%H:%M}' if len(recent)>1 else "")]
    fx_points = collect(state, "fx", fx, fx["price"] if fx else None)
    cards.append(tile("美元兌台幣", fx, f'{fx["price"]:.3f}' if fx else "—",
                      "USD/TWD · 獨立外匯報價", fx_points, blue, movement(fx_points, 3, "元", True),
                      "Yahoo", f"觀測 {len(fx_points)} 筆" if fx_points else ""))
    if label:
        valued = pct is not None and isfinite(pct) and idx["usable"]
        money = profit is not None and isfinite(profit)
        measure = profit if money else pct
        pts = collect(state, "relative", idx, measure if valued else None, (label,identity,money))
        val = f'{profit:+,.0f}' if money and valued else f'{pct:+.2f}%' if valued else "—"
        info = (f'<strong class="{tone(pct)}">{pct:+.2f}%</strong>　相對加權 {pct-idx["pct"]:+.2f} 個百分點'
                if valued else "缺少同步報價，暫停比較")
        cards.append(tile("今日損益 · NT$" if money else label+" · 漲跌幅", idx if valued else None,
                          val, info, pts, gold, movement(pts, 0 if money else 2, "元" if money else "百分點", active),
                          "對齊加權", f"觀測 {len(pts)} 筆" if pts else ""))
    return (css + '<div class="m98 lv" role="region" aria-label="行情動態比較">'
            '<div class="lv-title"><strong>行情動態</strong>'
            f'<span class="lv-time">{idx["day"]}　台北時間 · 各圖獨立刻度</span></div>'
            '<div class="lv-grid">' + "".join(cards) + '</div></div>').replace("\n", "")

