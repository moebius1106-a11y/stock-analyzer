"""R7：看盤 SOP 導覽。新手知道從哪裡開始看，老手可以只看進度列。

捲動時刻：往下捲，一條路線從「大盤溫度」畫到「風控」，經過的站點逐一亮起，
每站的迷你示意圖在進入畫面時畫出來。全部用 CSS 捲動時間軸（animation-timeline: view()），
不在頁面執行腳本；瀏覽器不支援時直接顯示完成狀態。
所有文字集中在 STEPS，改內容只改這裡。僅供研究，不構成投資建議。
"""
from __future__ import annotations

from html import escape

REFRESH_REVISION = "11120-r190"

# 每一步：標題、何時看、新手看什麼、怎麼讀、老手加看、在哪裡、前往的頁面
STEPS = [
    {
        "key": "market", "title": "大盤溫度", "when": "開盤前、盤中隨時",
        "look": "最上方的美股時段列、頁首的加權指數、台幣匯率、台積電 ADR 與費半漲跌，以及大盤目標價與回檔支撐。",
        "read": "行情數字同方向，代表今天氣氛一致；方向分歧時，個股容易各走各的，先保守。",
        "pro": "大盤分時的盤勢脈動看漲跌家數、委買委賣力道與量能推估；外匯與 VIX 頁看避險情緒。",
        "where": "頁首行情條 · 即時 › 大盤分時", "mode": "live_watch", "go": "看大盤分時",
    },
    {
        "key": "verdict", "title": "跨市判讀", "when": "開盤前 08:30 前",
        "look": "一鍵戰報最上方的燈號、參考現金與 VIX 儀表。",
        "read": "綠燈可正常操作，黃燈減少新部位，紅燈以防守為主。機率量尺越靠近中線 50%，越像五五波。",
        "pro": "核對燈號另計的標普 500 與日圓條件，並看 54 時段預測表的轉折時段。",
        "where": "一鍵戰報", "mode": "daily_warroom_report", "go": "開啟一鍵戰報",
    },
    {
        "key": "position", "title": "個股位置", "when": "盤中",
        "look": "個股頁最上方的主結論與主防守價，接著看當日目標價與回檔支撐，再看「進場條件檢核」符合幾項。",
        "read": "八項逐一確認趨勢、位置、RSI、MACD、成本線、布林、K 棒與支撐。單一指標不算數，多項一致才有意義；位置太高就拉高不追。",
        "pro": "對照 5 日、20 日、60 日均線的排列，以及分時五檔的委買委賣厚度。",
        "where": "即時 › 行動籌碼室 › 個股", "mode": "mobile_chip_live", "go": "開啟個股",
    },
    {
        "key": "chips", "title": "籌碼", "when": "盤後 16:00 後（證交所公布）",
        "look": "三大法人長條：紅色是買超，綠色是賣超，中線是零。",
        "read": "外資與投信同方向買超，籌碼面較一致；只有自營商進出，參考價值較低。",
        "pro": "籌碼研究頁看連續買賣超天數與持股比例變化。",
        "where": "即時 › 行動籌碼室 › 籌碼研究", "mode": "mobile_chip_live", "go": "開啟籌碼",
    },
    {
        "key": "research", "title": "深入研究", "when": "盤後或週末",
        "look": "診斷頁的十大指標，以及量化頁的選股與估值。",
        "read": "指標多數同向才算訊號；單一指標轉向只當提醒，不當買賣理由。",
        "pro": "28 種選股法掃全市場、101 檔 DCF 估值與跨市研究台，交叉驗證後再列入自選股。",
        "where": "診斷 · 量化", "mode": "stock_analysis_v117", "go": "開啟十大指標",
    },
    {
        "key": "risk", "title": "風控與檢討", "when": "下單前、收盤後",
        "look": "交易員風控頁的防守價、單筆風險與部位上限。",
        "read": "先決定跌破哪個價格就離場，再決定買多少。不做空、不當沖、不使用融資融券槓桿。",
        "pro": "模擬盤監控核對紀律執行；庫存動態檢查持股是否仍符合原本理由。",
        "where": "風控 › 交易員風控", "mode": "tradermonty_suite", "go": "開啟交易員風控",
    },
]

# 每個功能頁屬於哪一步、這頁先看什麼
MODE_STEP = {
    "live_watch": (0, "先看盤勢脈動的分數與漲跌家數，再看委買委賣力道與指數在今日區間的位置。"),
    "minute_k": (2, "先看現價和均價線的距離，再看早盤、午間各走了多少；要不要進場仍看個股頁的主結論與防守價。"),
    "forex": (0, "先看美元兌台幣方向，再看 VIX 位階與收盤日期。"),
    "events": (0, "先看今晚美股與法說時程，標出可能影響明天開盤的事件。"),
    "daily_warroom_report": (1, "先看最上方燈號與參考現金，再看機率量尺與 101 檔漲跌分布。"),
    "my_list": (1, "先決定要監控哪些股票，一鍵戰報會依這份清單產出。"),
    "mobile_chip_live": (2, "先看進場條件檢核的結論與防守價，再看三大法人與 K 線。"),
    "tw_stock": (4, "先看綜合評分，再看各指標是否同向。"),
    "stock_analysis_v117": (4, "先看十大指標的多空數量，再看葛蘭碧位置；美股與 VIX 要留意收盤日期。"),
    "us_stock": (4, "先看趨勢與估值，再看與台股相關供應鏈的連動。"),
    "etf": (4, "先看折溢價與成交量，再看成分股集中度。"),
    "tw_futures": (4, "先看期現貨價差，再看未平倉變化；本站不做空、不當沖。"),
    "us_futures": (4, "先看那斯達克與標普期貨方向，作為明天開盤參考。"),
    "quant_suite": (4, "先看估值區間，再看與現價的距離。"),
    "twse_screener": (4, "先看 28 種方法的績效，再選條件；找到候選就帶到台股診斷看主結論與防守價。"),
    "chips": (3, "先看總覽的幾句話，再點進法人、大戶或營收看細節；不改變個股頁的主結論。"),
    "classic_strategies": (4, "先看哪些策略通過驗證，再看今日模擬計畫；未通過的只當參考。"),
    "paper_futures": (4, "先看重播，再看回測最後 20% 有沒有賺錢；沒過關的策略只當教材。"),
    "ma_touch": (4, "先看現在高於或低於均線，再看「回測與規則」為什麼它不能當買點。"),
    "research_desk": (4, "先看跨市結論，再看支撐這個結論的資料。"),
    "ai_team": (4, "先確認條件有沒有被看懂，再看研究順序；進出場仍看個股頁的主結論與防守價。"),
    "ai_agents": (4, "先看結論，再逐項核對資料來源與時間。"),
    "market": (4, "先看體質分數，再看拖累分數的項目。"),
    "tradermonty_suite": (5, "先設定防守價，再依單筆風險算出部位。"),
    "sim_monitor": (5, "先看今日是否觸發風控，再看本週損益與紀律紀錄。"),
}


def _pal(dark):
    if dark:
        return {"ink": "#EEF6FF", "sub": "#9AA5B4", "mut": "#8E99A8", "rule": "#252F3D", "card": "#151B23",
                    "acc": "#56B4C6", "acc_soft": "rgba(86,180,198,.14)", "up": "#F26B7E", "dn": "#36C999",
                    "warn": "#E8A849", "ghost": "rgba(154,165,180,.20)"}
    return {"ink": "#10233D", "sub": "#525A65", "mut": "#57606A", "rule": "#E2E5E9", "card": "#FFFFFF",
                "acc": "#0F5C6E", "acc_soft": "rgba(15,92,110,.09)", "up": "#C8233F", "dn": "#037D58",
                "warn": "#A15C07", "ghost": "rgba(20,23,26,.10)"}


# ---------- 每一頁：SOP 進度列 ----------

def stepper_html(mode, *, novice=True, dark=False):
    """導覽列下方的 6 步驟進度列。novice=True 時多一行「這頁先看什麼」。"""
    p = _pal(dark)
    idx, hint = MODE_STEP.get(mode, (None, ""))
    dots = []
    for i, s in enumerate(STEPS):
        state = "now" if i == idx else ("done" if idx is not None and i < idx else "todo")
        cur = ' aria-current="step"' if state == "now" else ""
        dots.append(f'<li class="sp-{state}"{cur}><i>{i + 1}</i><span>{escape(s["title"])}</span></li>')
    nxt = ""
    if idx is not None and idx + 1 < len(STEPS):
        nxt = f'下一步：{escape(STEPS[idx + 1]["title"])}（{escape(STEPS[idx + 1]["where"])}）'
    tip = ""
    if novice and idx is not None:
        tip = (f'<div class="sp-tip"><b>第 {idx + 1} 步 · {escape(STEPS[idx]["title"])}</b>'
               f'<span>{escape(hint)}</span>{f"<em>{nxt}</em>" if nxt else ""}</div>')
    css = (
        "<style>"
        f".sop-bar{{margin:2px 0 10px;color:{p['ink']}}}"
        ".sop-bar ol{display:flex;gap:0;list-style:none;margin:0;padding:0;overflow-x:auto;scrollbar-width:none}"
        ".sop-bar ol::-webkit-scrollbar{display:none}"
        ".sop-bar li{position:relative;flex:1 0 auto;display:flex;align-items:center;gap:6px;padding:4px 10px 4px 0;"
        f"font-size:.8rem;color:{p['mut']};white-space:nowrap}}"
        f".sop-bar li:not(:last-child)::after{{content:'';flex:1 1 14px;min-width:14px;height:2px;border-radius:1px;"
        f"background:{p['rule']};margin-left:4px}}"
        f".sop-bar li.sp-done::after{{background:{p['acc']};opacity:.55}}"
        ".sop-bar li i{flex:none;display:inline-grid;place-items:center;width:22px;height:22px;border-radius:50%;"
        f"font-style:normal;font-size:.74rem;font-weight:700;border:1.5px solid {p['rule']};background:{p['card']};"
        "font-variant-numeric:tabular-nums}"
        f".sop-bar li.sp-done i{{border-color:{p['acc']};color:{p['acc']}}}"
        f".sop-bar li.sp-now{{color:{p['ink']};font-weight:700}}"
        f".sop-bar li.sp-now i{{background:{p['acc']};border-color:{p['acc']};color:{'#0E1217' if dark else '#fff'};"
        f"box-shadow:0 0 0 4px {p['acc_soft']}}}"
        f".sop-tip,.sop-bar .sp-tip{{display:flex;flex-wrap:wrap;gap:4px 12px;align-items:baseline;margin-top:6px;"
        f"padding:8px 12px;border-radius:10px;background:{p['acc_soft']};font-size:.86rem;line-height:1.5}}"
        f".sop-bar .sp-tip b{{color:{p['ink']}}}.sop-bar .sp-tip span{{color:{p['ink']}}}"
        f".sop-bar .sp-tip em{{font-style:normal;color:{p['sub']};font-size:.8rem}}"
        "@media (prefers-reduced-motion:no-preference){.sop-bar li.sp-now i{animation:sp-pop .32s cubic-bezier(.34,1.56,.64,1) both}"
        "@keyframes sp-pop{from{transform:scale(.8);opacity:.4}to{transform:none;opacity:1}}}"
        "@media (max-width:640px){.sop-bar li:not(.sp-now) span{display:none}}"
        "</style>")
    return (css + f'<nav class="sop-bar" aria-label="看盤 SOP 進度"><ol>{"".join(dots)}</ol>{tip}</nav>')


# ---------- 導覽：迷你示意圖（每站一張，進入畫面時畫出） ----------

def _mini(key, p):
    up, dn, acc, mut, rule, warn = p["up"], p["dn"], p["acc"], p["mut"], p["rule"], p["warn"]
    if key == "market":
        cells = [("加權", "+0.44%", up), ("台幣", "33.10", mut), ("TSM", "+7.10%", up), ("費半", "+8.65%", up)]
        g = "".join(
            f'<g class="g-in" style="--d:{i * 90}ms"><rect x="{8 + i * 78}" y="18" width="70" height="52" rx="8" '
            f'fill="none" stroke="{rule}"/><text x="{16 + i * 78}" y="38" font-size="12.5" fill="{mut}">{n}</text>'
            f'<text x="{16 + i * 78}" y="58" font-size="16" font-weight="700" fill="{c}">{v}</text></g>'
            for i, (n, v, c) in enumerate(cells))
        return (f'<svg viewBox="0 0 330 100" aria-hidden="true">{g}'
                f'<text x="8" y="94" font-size="11" fill="{mut}">示意圖，數字不是即時行情</text></svg>')
    if key == "verdict":
        return (f'<svg viewBox="0 0 330 96" aria-hidden="true">'
                f'<path class="g-draw" pathLength="1" d="M40 80 A60 60 0 0 1 95 21" stroke="#1d8a4e" stroke-width="10" fill="none"/>'
                f'<path class="g-draw" style="--d:150ms" pathLength="1" d="M99 20.5 A60 60 0 0 1 128 25" stroke="{warn}" stroke-width="10" fill="none"/>'
                f'<path class="g-draw" style="--d:300ms" pathLength="1" d="M132 27 A60 60 0 0 1 160 80" stroke="{up}" stroke-width="10" fill="none"/>'
                f'<g class="g-needle"><line x1="100" y1="80" x2="100" y2="34" stroke="{p["ink"]}" stroke-width="3" stroke-linecap="round"/></g>'
                f'<circle cx="100" cy="80" r="5" fill="{p["ink"]}"/>'
                f'<rect x="190" y="30" width="120" height="8" rx="4" fill="{rule}"/>'
                f'<rect class="g-grow" x="190" y="30" width="78" height="8" rx="4" fill="{up}"/>'
                f'<rect x="190" y="62" width="120" height="8" rx="4" fill="{rule}"/>'
                f'<rect class="g-grow" style="--d:150ms" x="190" y="62" width="52" height="8" rx="4" fill="{up}"/>'
                f'<line x1="250" y1="24" x2="250" y2="76" stroke="{p["card"]}" stroke-width="2"/>'
                f'<text x="190" y="22" font-size="12.5" fill="{mut}">開盤收紅</text><text x="190" y="54" font-size="12.5" fill="{mut}">終場收紅</text></svg>')
    if key == "position":
        return (f'<svg viewBox="0 0 330 88" aria-hidden="true">'
                f'<text x="10" y="30" font-size="22" font-weight="800" fill="{p["ink"]}">2,125.00</text>'
                f'<text x="128" y="30" font-size="12" font-weight="700" fill="{up}">▲ +1.67%</text>'
                f'<text x="10" y="64" font-size="12" fill="{mut}">低</text><text x="304" y="64" font-size="12" fill="{mut}">高</text>'
                f'<rect x="28" y="56" width="268" height="6" rx="3" fill="{rule}"/>'
                f'<rect class="g-grow" x="28" y="56" width="176" height="6" rx="3" fill="{dn}"/>'
                f'<circle class="g-in" style="--d:450ms" cx="204" cy="59" r="7" fill="{p["card"]}" stroke="{dn}" stroke-width="3"/>'
                f'<line x1="250" y1="50" x2="250" y2="68" stroke="{p["ink"]}" stroke-width="2"/>'
                f'<text x="236" y="84" font-size="11" fill="{mut}">開盤</text>'
                f'<text x="128" y="84" font-size="11" fill="{mut}">示意數字</text></svg>')
    if key == "chips":
        rows = [("外資", 0.92), ("投信", -0.40), ("自營", 0.13), ("合計", 0.65)]
        g = []
        for i, (n, v) in enumerate(rows):
            y = 10 + i * 19
            w = abs(v) * 110
            x = 190 if v >= 0 else 190 - w
            org = "left" if v >= 0 else "right"
            g.append(f'<text x="10" y="{y + 10}" font-size="12.5" fill="{mut}">{n}</text>'
                     f'<rect class="g-grow" style="--d:{i * 90}ms;transform-origin:{org} center" x="{x:.0f}" y="{y}" '
                     f'width="{w:.0f}" height="11" rx="3" fill="{up if v > 0 else dn}"/>')
        return (f'<svg viewBox="0 0 330 88" aria-hidden="true">{"".join(g)}'
                f'<line x1="190" y1="4" x2="190" y2="86" stroke="{rule}" stroke-width="1.5"/></svg>')
    if key == "research":
        # (x, 實體上緣 y, 實體下緣 y, 紅漲綠跌)；影線上下各多 6
        bars = [(30, 50, 62, up), (60, 46, 58, dn), (90, 40, 52, up), (120, 34, 46, up), (150, 36, 44, dn),
                (180, 28, 40, up), (210, 22, 32, up), (240, 24, 34, dn), (270, 16, 28, up)]
        g = "".join(f'<g class="g-in" style="--d:{i * 45}ms"><line x1="{x}" y1="{top - 6}" x2="{x}" y2="{bot + 6}" stroke="{c}"/>'
                    f'<rect x="{x - 6}" y="{top}" width="12" height="{bot - top}" fill="{c}" rx="1.5"/></g>'
                    for i, (x, top, bot, c) in enumerate(bars))
        return (f'<svg viewBox="0 0 330 88" aria-hidden="true">{g}'
                f'<path class="g-draw" style="--d:300ms" pathLength="1" d="M20 62 C80 58, 120 46, 170 40 S 250 24, 300 20" '
                f'stroke="{acc}" stroke-width="2.2" fill="none"/></svg>')
    # risk
    return (f'<svg viewBox="0 0 330 88" aria-hidden="true">'
            f'<path class="g-draw" pathLength="1" d="M10 30 L60 36 L100 26 L150 44 L190 38 L240 54 L290 48" '
            f'stroke="{p["ink"]}" stroke-width="2" fill="none"/>'
            f'<line class="g-in" style="--d:300ms" x1="10" y1="62" x2="320" y2="62" stroke="{up}" stroke-width="2" stroke-dasharray="6 5"/>'
            f'<text class="g-in" style="--d:420ms" x="200" y="80" font-size="12.5" fill="{up}">防守價：跌破即離場</text></svg>')


def guide_html(dark=False):
    """捲動式 SOP 導覽本體。"""
    p = _pal(dark)
    stations = []
    for i, s in enumerate(STEPS):
        stations.append(
            f'<li class="st" style="--i:{i}"><div class="st-node"><i>{i + 1}</i></div>'
            f'<article class="st-card"><header><div class="st-t" role="heading" aria-level="4">{escape(s["title"])}</div><span class="st-when">{escape(s["when"])}</span></header>'
            f'<div class="st-viz">{_mini(s["key"], p)}</div>'
            f'<dl><dt>先看</dt><dd>{escape(s["look"])}</dd><dt>怎麼讀</dt><dd>{escape(s["read"])}</dd>'
            f'<dt>老手加看</dt><dd>{escape(s["pro"])}</dd></dl>'
            f'<p class="st-where">位置：{escape(s["where"])}</p></article></li>')
    css = f"""<style>
.sop-guide{{color:{p['ink']};font-variant-numeric:tabular-nums}}
.sop-guide .sg-head{{display:flex;flex-wrap:wrap;align-items:baseline;justify-content:space-between;gap:6px 14px;margin:4px 0 14px}}
.sop-guide .sg-head .sg-t{{margin:0;font-size:1.25rem;font-weight:800;letter-spacing:-.01em;color:{p['ink']}}}
.sop-guide .sg-head p{{margin:0;font-size:.86rem;color:{p['sub']};max-width:56ch;line-height:1.55}}
.sop-guide ol.sg-route{{position:relative;list-style:none;margin:0;padding:0 0 0 48px}}
.sop-guide ol.sg-route::before{{content:'';position:absolute;left:17px;top:14px;bottom:14px;width:2px;background:{p['ghost']};
  background-image:linear-gradient({p['ghost']} 50%,transparent 0);background-size:2px 8px}}
.sop-guide .st{{position:relative;padding:0 0 22px}}
.sop-guide .st::before{{content:'';position:absolute;left:-31px;top:30px;bottom:-8px;width:2px;background:{p['acc']};
  transform-origin:top center}}
.sop-guide .st:last-child::before{{display:none}}
.sop-guide .st-node{{position:absolute;left:-48px;top:2px;width:36px;height:36px;display:grid;place-items:center}}
.sop-guide .st-node i{{display:grid;place-items:center;width:32px;height:32px;border-radius:50%;font-style:normal;font-weight:800;
  font-size:.9rem;color:#fff;background:{p['acc']};box-shadow:0 0 0 5px {p['acc_soft']}}}
.sop-guide .st-card{{border:1px solid {p['rule']};border-radius:16px;background:{p['card']};padding:14px 16px}}
.sop-guide .st-card header{{display:flex;flex-wrap:wrap;align-items:baseline;gap:4px 12px;margin-bottom:8px}}
.sop-guide .st-card .st-t{{margin:0;font-size:1.08rem;font-weight:800;color:{p['ink']}}}
.sop-guide .st-when{{font-size:.78rem;color:{p['acc']};font-weight:700}}
.sop-guide .st-viz svg{{width:100%;max-width:420px;height:auto;display:block;margin:2px 0 8px}}
.sop-guide dl{{display:grid;grid-template-columns:4.6em 1fr;gap:5px 10px;margin:0;font-size:.88rem;line-height:1.55}}
.sop-guide dt{{color:{p['mut']};font-weight:700}}.sop-guide dd{{margin:0;color:{p['ink']}}}
.sop-guide .st-where{{margin:10px 0 0;font-size:.8rem;color:{p['sub']}}}
.sop-guide .g-draw{{stroke-dasharray:1}}
@media (max-width:560px){{.sop-guide ol.sg-route{{padding-left:40px}}.sop-guide .st-node{{left:-42px}}
  .sop-guide .st::before{{left:-25px}}.sop-guide ol.sg-route::before{{left:15px}}
  .sop-guide dl{{grid-template-columns:1fr;gap:1px}}.sop-guide dd{{margin-bottom:6px}}}}
@supports (animation-timeline: view()) {{
 @media (prefers-reduced-motion:no-preference) {{
  .sop-guide .st::before{{animation:sg-line linear both;animation-timeline:view();animation-range:entry 40% cover 60%}}
  .sop-guide .st-node i{{animation:sg-node linear both;animation-timeline:view();animation-range:entry 20% entry 70%}}
  .sop-guide .st-card{{animation:sg-card linear both;animation-timeline:view();animation-range:entry 0% entry 60%}}
  .sop-guide .st-viz .g-draw{{animation:sg-draw linear both;animation-timeline:view();animation-range:entry 30% cover 45%}}
  .sop-guide .st-viz .g-grow{{transform-box:fill-box;transform-origin:left center;animation:sg-grow linear both;
    animation-timeline:view();animation-range:entry 30% cover 45%}}
  .sop-guide .st-viz .g-in{{animation:sg-in linear both;animation-timeline:view();animation-range:entry 30% cover 40%}}
  .sop-guide .st-viz .g-needle{{transform-box:view-box;transform-origin:100px 80px;animation:sg-needle linear both;
    animation-timeline:view();animation-range:entry 30% cover 50%}}
 }}
}}
@keyframes sg-line{{from{{transform:scaleY(0)}}to{{transform:scaleY(1)}}}}
@keyframes sg-node{{from{{transform:scale(.7);opacity:.25;filter:grayscale(1)}}to{{transform:none;opacity:1;filter:none}}}}
@keyframes sg-card{{from{{transform:translateY(28px);opacity:.15}}to{{transform:none;opacity:1}}}}
@keyframes sg-draw{{from{{stroke-dashoffset:1}}to{{stroke-dashoffset:0}}}}
@keyframes sg-grow{{from{{transform:scaleX(.04)}}to{{transform:none}}}}
@keyframes sg-in{{from{{opacity:0;transform:translateY(6px)}}to{{opacity:1;transform:none}}}}
@keyframes sg-needle{{from{{transform:rotate(-80deg)}}to{{transform:rotate(25deg)}}}}
</style>"""
    head = ('<div class="sg-head"><div class="sg-t" role="heading" aria-level="3">看盤 SOP：六個步驟，由淺入深</div>'
            '<p>新手照順序往下捲，每一站都說明先看什麼、怎麼讀，以及在哪一頁。老手可直接點下方按鈕跳到需要的步驟。'
            '本站僅供研究，不構成投資建議；查無即時資料時一律標示 ★待核對。</p></div>')
    return css + f'<section class="sop-guide" aria-label="看盤 SOP 導覽">{head}<ol class="sg-route">{"".join(stations)}</ol></section>'


# ---------- R9 指標教室：5 個指標與 10 種 K 棒（台股紅漲綠跌） ----------

INDICATORS = [
    ("RSI", "70 以上超買、30 以下超賣。強勢趨勢裡 RSI 可以一直在 70 以上，不要只因 70 就賣。"),
    ("EMA 均線", "價格在 200 日 EMA 之上代表趨勢向上；20／50 日 EMA 是回檔時的支撐。"),
    ("MACD", "MACD 線往上穿過訊號線，動能向上；往下穿過，動能變弱。"),
    ("成交均價（VWAP）", "價格在成交均價之上，代表買方控制；之下代表多數買方套牢。"),
    ("布林通道", "通道變窄叫壓縮，可能要出現大行情，但方向要等突破才知道。"),
]

LESSON_CANDLES = [
    ("光頭光腳", "幾乎沒有影線的長實體，最強勢。", (10, 2, 2), "up"),
    ("大陽線", "長紅實體，買方力道強。", (9, 4, 3), "up"),
    ("大陰線", "長黑實體，賣方力道強。", (9, 3, 4), "dn"),
    ("十字線", "開收幾乎相同，多空拔河。", (0.4, 12, 12), "flat"),
    ("蜻蜓十字", "下方被強力拒絕，下面有人接。", (0.4, 0.5, 20), "flat"),
    ("墓碑十字", "上方被拒絕，推上去又被砸回。", (0.4, 20, 0.5), "flat"),
    ("吊人線", "長下影線出現在上漲頂部：頂部警訊。", (4, 1, 14), "up"),
    ("鎚子線", "與吊人線形狀相同，但出現在下跌後：買方不認帳，偏多。", (4, 1, 14), "up"),
    ("倒鎚線", "長上影線：上推被打回，要看位置與下一根。", (4, 14, 1), "up"),
    ("紡錘線", "上下影線加小實體，多空猶豫。", (3, 9, 9), "up"),
]


def _candle_svg(body, upper, lower, tone, p):
    col = p["up"] if tone == "up" else p["dn"] if tone == "dn" else p["mut"]
    total = upper + body + lower
    s = 60 / max(total, 1)
    yu, yb, yl = 6, 6 + upper * s, 6 + (upper + body) * s
    return (f'<svg viewBox="0 0 28 72" width="28" height="72" aria-hidden="true">'
            f'<line class="g-draw" pathLength="1" x1="14" y1="{yu:.1f}" x2="14" y2="{yl + lower * s:.1f}" stroke="{col}" stroke-width="2"/>'
            f'<rect class="g-grow-y" x="7" y="{yb:.1f}" width="14" height="{max(body * s, 2):.1f}" rx="1.5" fill="{col}"/></svg>')


def lessons_html(dark=False):
    """指標與 K 棒的圖解卡片。捲動進入畫面時畫出；不支援或減少動態時直接顯示。"""
    p = _pal(dark)
    ind = "".join(f'<li><b>{escape(n)}</b><span>{escape(t)}</span></li>' for n, t in INDICATORS)
    cards = "".join(
        f'<li class="lc">{_candle_svg(*shape, tone, p)}<div><b>{escape(n)}</b><span>{escape(t)}</span></div></li>'
        for n, t, shape, tone in LESSON_CANDLES)
    css = f"""<style>
.sop-learn{{color:{p['ink']};margin:18px 0 6px}}
.sop-learn .sl-t{{font-size:1.1rem;font-weight:800;margin:0 0 4px}}
.sop-learn .sl-s{{font-size:.84rem;color:{p['sub']};margin:0 0 10px;line-height:1.55}}
.sop-learn ul{{list-style:none;margin:0 0 14px;padding:0;display:grid;gap:8px;grid-template-columns:repeat(auto-fit,minmax(230px,1fr))}}
.sop-learn ul.sl-ind li{{border:1px solid {p['rule']};border-radius:12px;background:{p['card']};padding:10px 12px;font-size:.86rem;line-height:1.5}}
.sop-learn li b{{display:block;font-size:.95rem;margin-bottom:2px}}.sop-learn li span{{color:{p['sub']}}}
.sop-learn .lc{{display:grid;grid-template-columns:28px 1fr;gap:10px;align-items:center;border:1px solid {p['rule']};
  border-radius:12px;background:{p['card']};padding:8px 12px;font-size:.86rem;line-height:1.5}}
.sop-learn .sl-key{{font-size:.88rem;padding:10px 12px;border-radius:10px;background:{p['acc_soft']};line-height:1.6}}
@supports (animation-timeline: view()) {{ @media (prefers-reduced-motion:no-preference) {{
  .sop-learn li{{animation:sg-card linear both;animation-timeline:view();animation-range:entry 0% entry 70%}}
  .sop-learn .g-draw{{stroke-dasharray:1;animation:sg-draw linear both;animation-timeline:view();animation-range:entry 20% cover 40%}}
  .sop-learn .g-grow-y{{transform-box:fill-box;transform-origin:center;animation:sl-grow linear both;animation-timeline:view();animation-range:entry 20% cover 40%}}
}} }}
@keyframes sl-grow{{from{{transform:scaleY(.1)}}to{{transform:none}}}}
</style>"""
    return (css + '<section class="sop-learn" aria-label="看懂 5 個指標與 10 種 K 棒">'
            '<div class="sl-t" role="heading" aria-level="3">看懂 5 個指標與 10 種 K 棒</div>'
            '<p class="sl-s">個股頁的「進場條件檢核」就是用這些觀念逐項判斷。K 棒採台股配色：紅漲綠跌。</p>'
            f'<ul class="sl-ind">{ind}</ul><ul>{cards}</ul>'
            '<div class="sl-key"><b>最重要的一件事：</b>單看一個指標或一根 K 棒沒有用。'
            '要「指標＋支撐壓力＋價格行為」互相確認；同一種形狀出現在不同位置，意義也不同。</div></section>')
