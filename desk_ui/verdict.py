"""R11.3：全站主結論與主防守價（單一來源）。

使用者實測（2026-12-21 南亞科 2408、國巨 2327）發現：
- 同一畫面有多個結論互相打架（不新增部位 vs 偏多共振；進場通過 vs 禁止做多）。
- 停損多套並存（288.5、270、243.81），沒有說哪個為準。

做法：以「進場條件檢核」（desk_ui.entry）為唯一主結論，月線規則與診斷頁一致；
主防守價只有一個＝進場條件檢核的防守價（近 20 日低點與近 10 日大量 K 低點取高者）。
其他模組（波浪、費波、ATR）算出的價位一律標成「參考線」，衝突時以這裡為準。

這是條件檢核，不是買賣建議；不做空、不當沖、不使用融資融券槓桿。
"""
from __future__ import annotations

import math
from html import escape

REFRESH_REVISION = "11120-r141"

TONE = {"ok": ("符合", "#C4243D", "#F26B7E"), "warn": ("觀望", "#A15C07", "#E8A849"),
        "bad": ("不新增", "#0C7A59", "#36C999"), "na": ("待核對", "#525A65", "#9AA5B4")}


def frame_from_ohlc(df):
    """把診斷頁的 Open/High/Low/Close/Volume 欄位轉成 entry.analyze 需要的小寫欄位。"""
    if df is None or len(df) == 0:
        return None
    if getattr(df.columns, "nlevels", 1) > 1:
        df = df.copy()
        df.columns = df.columns.get_level_values(0)
    cols = {str(c).lower(): c for c in df.columns}
    need = ("open", "high", "low", "close")
    if not all(k in cols for k in need):
        return None
    out = df[[cols[k] for k in need]].copy()
    out.columns = list(need)
    out["volume"] = df[cols["volume"]] if "volume" in cols else 0.0
    return out.dropna(subset=list(need))


def unify(entry_res, close=None):
    """回傳 {'tone','title','reason','stop','stop_note','ma20'}；資料不足回傳 None。

    stop 只在低於現價時採用；否則為 None（顯示 ★待核對，不編數字）。"""
    if not entry_res:
        return None
    from desk_ui.entry import stop_floor
    state, title, reason = entry_res["verdict"]
    try:
        px = float(close) if close else float(entry_res.get("price") or 0)
    except (TypeError, ValueError):
        px = 0.0
    if not math.isfinite(px) or px <= 0:
        px = float(entry_res.get("price") or 0)
    stop = entry_res.get("defense")
    if not stop or not px or stop >= px:
        stop = None
    else:
        # 盤中價離開日線收盤時重算 10% 上限，距離永遠以現價為準
        stop = max(stop, stop_floor(px))
        stop = stop if stop < px else None
    ma20 = entry_res.get("ma20")
    if state == "ok" and ma20 and px < ma20:
        # 日線檢核後價格跌破月線：同一條月線規則，不能還顯示「符合」
        state, title = "warn", f"低於月線 {ma20 - px:,.2f} 元：先等站回"
        reason = f"現價 {px:,.2f} 在 20 日均線 {ma20:,.2f} 之下。全站規則：月線之下不新增部位，站回月線後再重新檢核。"
    return {"tone": state if state in TONE else "na", "title": title, "reason": reason, "stop": stop,
            "stop_note": (("近 20 日低點太遠，採現價下 10% 上限" if (entry_res.get("defense_raw") or 0) < stop
                           else "近 20 日低點與近 10 日大量 K 棒低點取較高者") if stop
                          else "★待核對：目前沒有低於現價的防守依據"),
            "ma20": ma20, "price": px, "score": entry_res.get("score")}


def with_main_stop(entry_res, v):
    """檢核卡改用主結論的防守價，同頁不出現第二個數字。"""
    if not entry_res or not v:
        return entry_res
    stop, px = v["stop"], v["price"]
    return dict(entry_res, defense=stop, risk=(px - stop) / px if stop and px else None)


def banner_html(v, name, code, *, dark=False, stamp=""):
    """個股頁／診斷頁最上方的主結論列（Quiet Precision 單一來源主結論）。包含代號，切換股票時一眼可確認不是上一檔。"""
    line = "#252F3D" if dark else "#E2E5E9"
    ink, sub, card, tint = (("#F0F3F6", "#9AA5B4", "#151B23", "#1B232E") if dark
                            else ("#14171A", "#525A65", "#FFFFFF", "#F7F7F5"))
    if not v:
        return (f'<div style="padding:12px 16px;background:{card};color:{ink};border:1px dashed {line};'
                f'border-radius:12px;font-size:13.5px">'
                f'<b>{escape(str(name))} {escape(str(code))}</b>　主結論：★待核對（日線不足）</div>')
    word, light, deep = TONE[v["tone"]]
    color = deep if dark else light
    badge_bg = f"{color}1A"
    stop = f'{v["stop"]:,.2f}' if v["stop"] else "★待核對"
    px = v.get("price") or 0
    dist = f'距現價 {(v["stop"] / px - 1):.2%}' if v.get("stop") and px else "尚無低於現價防守依據"
    when = f"　·　{escape(stamp)}" if stamp else ""
    from desk_ui.clarity import buffer_meter_html
    buf_html = buffer_meter_html(px, v.get("stop"), dark=dark)
    return (
        f'<section class="cl-enter" aria-label="主結論 {escape(str(code))}" style="background:{card};color:{ink};'
        f'border:1px solid {line};border-radius:14px;padding:16px 20px;'
        f'margin:4px 0 12px;box-shadow:0 1px 2px rgba(20,23,26,.04);'
        f'display:flex;flex-wrap:wrap;gap:14px 22px;align-items:center;justify-content:space-between">'
        f'<div style="flex:1 1 320px;min-width:0">'
        f'<div style="display:flex;flex-wrap:wrap;align-items:center;gap:8px;font-size:12.5px;color:{sub};margin-bottom:6px">'
        f'<span style="background:{badge_bg};color:{color};font-weight:700;padding:3px 10px;border-radius:999px">{escape(word)}</span>'
        f'<span>主結論（全站以此為準）　{escape(str(name))} <b style="font-family:\'JetBrains Mono\',ui-monospace,monospace">{escape(str(code))}</b>{when}</span></div>'
        f'<div style="font-size:20px;font-weight:800;letter-spacing:-.015em;color:{ink};line-height:1.35">{escape(v["title"])}</div>'
        f'<div style="font-size:13.5px;color:{sub};margin-top:5px;line-height:1.6;max-width:66ch">{escape(v["reason"])}'
        f' 其他區塊（波浪、費波、ATR 試算）的價位都是參考線，與這裡衝突時以這裡為準。條件檢核，不是買賣建議。</div></div>'
        f'<div style="flex:0 0 auto;min-width:186px;padding:12px 16px;border-radius:11px;background:{tint};'
        f'border:1px solid {line};text-align:right">'
        f'<div style="font-size:12px;color:{sub};font-weight:700">主防守價（跌破才減碼）</div>'
        f'<div style="font-size:26px;font-weight:800;line-height:1.2;margin-top:3px;color:{ink};'
        f'font-family:\'JetBrains Mono\',ui-monospace,monospace;font-variant-numeric:tabular-nums;letter-spacing:-.025em">{stop}</div>'
        f'<div style="font-size:12px;color:{color};font-weight:700;margin-top:2px;'
        f'font-family:\'JetBrains Mono\',ui-monospace,monospace;font-variant-numeric:tabular-nums">{dist}</div>'
        f'{buf_html}</div>'
        f'</section>')
