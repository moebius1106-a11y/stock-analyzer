"""Read-only research panels for the existing mobile stock selector."""

from datetime import timedelta

import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st
from plotly.subplots import make_subplots

import chip_research as cr
from stock_analysis_v117 import is_date_stale

REFRESH_REVISION = "11120-r142"
PAGES = ("法人日報", "資券變化", "股權分散", "分點與分價量", "均線扣抵")
LINKS = {
    "T86": "https://www.twse.com.tw/zh/trading/foreign/t86.html",
    "MARGIN": "https://www.twse.com.tw/zh/trading/margin/mi-margn.html",
}


@st.cache_data(ttl=1200, max_entries=24, show_spinner=False)
def report(day, kind):
    return cr.fetch(day, kind)


@st.cache_data(ttl=3600, max_entries=1, show_spinner=False)
def holders():
    r = requests.get(cr.TDCC, timeout=(3, 15), allow_redirects=False)
    if r.status_code != 200:
        raise ValueError()
    data = r.json()
    if not isinstance(data, list):
        raise ValueError()
    return data


def get_day(day, kind):
    try:
        return report(day, kind)
    except (OSError, ValueError, TypeError, KeyError, OverflowError):
        return {}


@st.cache_data(ttl=300, max_entries=4, show_spinner=False)
def latest(today, kind):
    from stock_analysis_v117 import _is_tw_trading_day
    tried = 0
    for i in range(20):   # 春節可連休 9～11 天，以交易日計最多往回 5 天
        d = today - timedelta(days=i)
        if not _is_tw_trading_day(d):
            continue
        tried += 1
        if tried > 5:
            break
        result = get_day(d, kind)
        if result:
            return d, result
    return None, {}


def mark_date(day, weekly=False, source=None, unit=None):
    today = cr.taipei_today()
    age = (today - day).days
    if age < 0 or (age > 10 if weekly else is_date_stale(day.isoformat(), today=today)[0]):
        st.warning("這是歷史資料，時效待核對。")
    parts = [f"資料日期　{day.isoformat()}", f"距今 {age} 天"]
    if source:
        parts.insert(0, f"來源　{source}")
    if unit:
        parts.append(f"單位　{unit}")
    st.caption("　·　".join(parts))


def table(rows, filename=None):
    frame = pd.DataFrame(rows)
    if frame.empty:
        st.info("這個條件下沒有可顯示的資料。")
        return
    st.dataframe(frame, hide_index=True, use_container_width=True)
    if filename:
        st.download_button(
            "下載表格 CSV",
            frame.to_csv(index=False).encode("utf-8-sig"),
            file_name=filename,
            mime="text/csv",
            key="c45_export_" + filename,
        )


def metrics(values):
    for cell, (label, value) in zip(st.columns(len(values)), values):
        cell.metric(label, value)


def public_panel(code, watch, kind, blocked):
    inst = kind == "T86"
    source = "三大法人買賣超日報" if inst else "融資融券餘額"
    unit_note = (
        "張（每 1,000 股折算 1 張；下表與匯出為股）"
        if inst
        else "報表交易單位（餘額與增減沿用證交所資券報表）"
    )
    st.caption(
        f"[證交所 {source}]({LINKS[kind]})　·　僅涵蓋該報表收錄的上市證券，排除已下市標的。"
    )
    today = cr.taipei_today()
    custom = st.checkbox("指定交易日", key="c45_custom_" + kind)
    if custom:
        day = st.date_input(
            "交易日", value=today, max_value=today, key="c45_day_" + kind
        )
        if day is None:
            return
        records = get_day(day, kind)
    else:
        day, records = latest(today, kind)
    if not records:
        if custom:
            st.warning(
                f"★待核對　指定交易日 {day.isoformat()} 沒有可驗證的{source}（不自動回退前一日），"
                "可能尚未公告、休市或來源異常。"
            )
        else:
            st.warning(
                f"★待核對　所選期間沒有可驗證的{source}，可能尚未公告、休市或來源異常。"
            )
        return
    mark_date(day, source=f"證交所 {source}", unit=unit_note)
    records = {c: r for c, r in records.items() if c not in blocked}
    row = records.get(code)
    if row:
        st.subheader(f"{row['代號']}　{row['名稱']}")
        if inst:
            metrics([(k + "（張）", f"{row[k] / 1000:+,.3f}") for k in cr.SIDES[:3]])
            st.write(f"三大法人合計　{row['三大法人']:+,} 股")
        else:
            pct = "待核對" if row["券資比%"] is None else f"{row['券資比%']:.3f}%"
            metrics(
                [
                    ("融資餘額", f"{row['融資餘額']:,}"),
                    ("融券餘額", f"{row['融券餘額']:,}"),
                    ("券資比", pct),
                ]
            )
            st.write(
                f"融資增減 {row['融資增減']:+,}　·　融券增減 {row['融券增減']:+,}　·　資券互抵 {row['資券互抵']:,}"
            )
    else:
        st.info(f"{code} 未收錄或資料未通過檢查。可繼續查看其餘證券。")
    if inst:
        st.caption(
            "外陸資不含外資自營商。每 1,000 股折算一張，下表及匯出保留原始股數。"
        )
        if row and st.checkbox("展開最近 5 個交易日", key="c45_show5"):
            try:
                days = cr.market_days(day, 5)
            except ValueError:
                st.info("所選期間超出交易日曆範圍。")
            else:
                with st.spinner("核對五個交易日"):
                    series = {
                        d: (records if d == day else get_day(d, kind)) for d in days
                    }
                detail, agg = cr.institution_series(series, code)
                missing_days = [d.isoformat() for d in days if code not in series[d]]
                if missing_days:
                    st.warning(
                        f"★待核對　最近 5 個交易日有缺日（{'、'.join(missing_days)}），"
                        "缺值不補零並停止加總，五日合計留缺；連續筆數遇到缺值即中斷。"
                    )
                st.caption("正數為連續買超，負數為連續賣超，最多顯示五日。")
                table(agg)
                table(detail, f"T86_{code}_{day}_5d.csv")
    else:
        st.caption(
            "餘額與增減沿用報表交易單位。券資比為融券餘額除以融資餘額。融資為零時不計算。"
        )
    st.divider()
    st.subheader("自選對照與市場排行")
    scope = st.radio(
        "範圍", ["自選清單", "報表全市場"], horizontal=True, key="c45_scope_" + kind
    )
    subset = watch if scope == "自選清單" else None
    if subset is not None:
        missing = [s for s in watch if s not in records]
        if missing:
            st.caption("未收錄或待核對　" + "、".join(missing) + "（上櫃股不在證交所報表內，請到櫃買中心查詢）")
    fields = (
        cr.SIDES[::-1]
        if inst
        else ("融資增減", "融券增減", "券資比%", "融資餘額", "融券餘額", "資券互抵")
    )
    c1, c2 = st.columns(2)
    field = c1.selectbox("排序欄位", fields, key="c45_field_" + kind)
    side = c2.selectbox("方向", ["全部", "正值", "負值"], key="c45_side_" + kind)
    rows = cr.ranked(
        records, field, side, subset, len(watch) if subset is not None else 30
    )
    st.caption("負值由小到大，其餘由大到小。全市場顯示前 30 檔。")
    table(rows, f"{kind}_{day}_rank.csv")


def holder_panel(code):
    st.caption(
        "[集保戶股權分散表](https://data.gov.tw/dataset/11452)　·　以集保分級呈現最近一期持有結構，無法據此判斷當日買賣。"
    )
    try:
        with st.spinner("核對集保週資料"):
            d, levels, total = cr.holder_snapshot(holders(), code, tdcc_open_data=True)
    except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
        # Keep remote responses and internal exception details out of Markdown.
        reason = {
            "集保資料缺漏或跨期": "分級資料缺漏或跨期",
            "集保日期異常": "資料日期無效或晚於今日",
            "集保欄位缺漏": "資料欄位不完整",
            "集保分級異常": "分級重複或超出範圍",
            "集保調整列異常": "第 16 級調整數或占比超出範圍",
            "集保股數未對平": "明細扣除第 16 級調整數後，股數未對平",
            "股數與持股比例不符": "股數與持股占比不符",
            "持股比例異常": "持股占比格式或範圍異常",
        }.get(str(exc), "未取得可核對的完整集保資料")
        st.warning(f"★待核對　{reason}，暫停顯示股權分散圖表。")
        return
    mark_date(d, weekly=True, source="集保戶股權分散表", unit="人數／股數／占比%")
    metrics(
        [
            ("合計人數", f"{total['人數']:,}"),
            ("第 15 級人數", f"{levels[-1]['人數']:,}"),
            ("第 15 級占比", f"{levels[-1]['占比%']:.2f}%"),
        ]
    )
    st.caption("圖表僅列第 1 至 15 級。核對股數時，明細合計扣除第 16 級調整數後須等於第 17 級合計。")
    fig = go.Figure(
        go.Bar(
            x=[r["持股分級"] for r in levels],
            y=[r["占比%"] for r in levels],
            marker_color="#168883",
            hovertemplate="分級 %{x} · %{y:.2f}%<extra></extra>",
        )
    )
    fig.update_layout(
        height=280,
        margin=dict(l=0, r=10, t=15, b=20),
        xaxis=dict(dtick=1, title="持股分級"),
        yaxis_ticksuffix="%",
    )
    st.plotly_chart(fig, use_container_width=True, key="c45_holders_plot")
    table(levels, f"holders_{code}_{d}.csv")


def broker_panel(code):
    st.caption(
        "使用你有權使用的券商分點成交資料。CSV 僅在執行本站的主機記憶體處理，請勿上傳帳號、姓名或客戶明細。"
    )
    st.write(
        "欄位順序為日期、代號、分點、買進股數、賣出股數。選填最後一欄「成交價」可計算均價與分價量。"
    )
    st.download_button(
        "下載欄位範本（不含行情）",
        (",".join((*cr.BRANCH_FIELDS, "成交價")) + "\n").encode("utf-8-sig"),
        file_name="broker_template.csv",
        mime="text/csv",
        key="c45_template",
    )
    st.caption(
        "UTF-8，日期格式 YYYY-MM-DD。每個交易日、分點、成交價只列一次。限所選代號，最多 2 MB、20,000 列。"
    )
    upload = st.file_uploader(
        f"匯入 {code} 的分點 CSV", type=["csv"], key="c45_csv_" + code
    )
    if not upload:
        return
    if upload.size > cr.MAX_BYTES:
        st.warning("檔案超過 2 MB。")
        return
    c1, c2 = st.columns(2)
    days = c1.selectbox("最近資料日數", [1, 5, 20], key="c45_days")
    top = c2.selectbox("前幾家淨買超", [5, 10, 15], key="c45_top")
    try:
        rep = cr.branch_report(cr.load_branches(upload.getvalue(), code), days, top)
    except ValueError as exc:
        st.warning(str(exc))
        return
    label = "待核對" if rep["ratio"] is None else f"{rep['ratio']:.3f}%"
    st.caption(
        f"{rep['days'][-1]} ～ {rep['days'][0]}　·　只統計檔案內的 {days} 個資料日，不保證連續或涵蓋全市場。"
    )
    metrics(
        [
            ("淨買分點", str(rep["buyers"])),
            ("淨賣分點", str(rep["sellers"])),
            (f"前 {top} 家占比", label),
        ]
    )
    st.caption(
        "本站自訂占比為前 N 家正淨買股數合計除以樣本總買進股數。不同分點可能代表同一投資人，同一分點也可能有多名投資人。"
    )
    if not rep["balanced"]:
        st.warning("★待核對　各日或各價位買賣股數未對平，僅列分點統計，暫停前幾家占比與分價量。")
    table(rep["rows"], f"branches_{code}_{days}d.csv")
    if rep["distribution"]:
        st.subheader("分價量")
        st.caption(
            "逐價位以單邊成交股數計量，避免買賣重複相加。圖示量最大的 30 個價位。"
        )
        frame = (
            pd.DataFrame(rep["distribution"])
            .nlargest(30, "成交股數")
            .sort_values("成交價")
        )
        try:
            from desk_ui import visual_hub as _vh
            _cv_dark = "深空曜石" in str((st.session_state.get("user_data") or {}).get("ui_theme", ""))
            _fig_vp = _vh.plotly_volume_profile_fig(frame, dark=_cv_dark)
            if _fig_vp is not None:
                st.plotly_chart(_fig_vp, width="stretch", config={"displayModeBar": False})
            else:
                st.bar_chart(frame.set_index("成交價")["成交股數"], color="#168883")
        except Exception:
            st.bar_chart(frame.set_index("成交價")["成交股數"], color="#168883")
        table(rep["distribution"], f"prices_{code}_{days}d.csv")
    elif rep["balanced"]:
        st.info(
            "此檔未提供選填欄位「成交價」，目前僅顯示分點買賣統計，不計算均價與分價量。"
            "若需分價量與均價，請在 CSV 第 6 欄補上「成交價」（欄位順序：日期,代號,分點,買進股數,賣出股數,成交價），"
            "或下載上方範本補齊後重新匯入。"
        )


def chart_panel(code, hp):
    if not isinstance(hp, dict):
        st.info("★待核對　沒有可核對的日 K。")
        return
    resolved = hp.get("resolved_ticker")
    if resolved is not None:
        ticker = resolved.strip().upper() if isinstance(resolved, str) else ""
        if ticker not in (code, f"{code}.TW", f"{code}.TWO"):
            st.warning("★待核對　行情代號與目前標的不符，暫停繪圖與試算。")
            return
        resolved = ticker
    try:
        df = cr.price_frame(hp.get("df"))
    except (TypeError, ValueError):
        st.info("★待核對　沒有可核對的完整日 K，暫停均線計算。")
        return
    resolved = resolved or code
    mark_date(df.date.iloc[-1].date(), source=f"{resolved} yfinance 日 K", unit="價：元／量：約張")
    st.caption(
        f"{resolved}　·　沿用本站 yfinance 日 K 價格，盤中最後一根可能尚未收盤。"
    )
    chosen = st.multiselect(
        "均線週期", [5, 10, 20, 30, 60, 120], default=[5, 20, 60], key="c45_periods"
    )
    n = st.radio("圖表範圍", [20, 60, 120], index=1, horizontal=True, key="c45_window")
    fig = make_subplots(
        rows=2,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.04,
        row_heights=[0.75, 0.25],
    )
    d = df.tail(n)
    x = d.date.dt.strftime("%Y-%m-%d")
    fig.add_trace(
        go.Candlestick(
            x=x,
            open=d.open,
            high=d.high,
            low=d.low,
            close=d.close,
            name="日 K",
            increasing_line_color="#cf4946",
            decreasing_line_color="#158171",
        ),
        row=1,
        col=1,
    )
    insufficient = [period for period in chosen if len(df) < period]
    for period in chosen:
        if len(df) >= period:
            fig.add_trace(
                go.Scatter(
                    x=x,
                    y=df.close.rolling(period).mean().tail(n),
                    name=f"MA{period}",
                    mode="lines",
                ),
                row=1,
                col=1,
            )
    fig.add_trace(
        go.Bar(x=x, y=d.volume_lots, marker_color="#8195ae", name="成交量（約張）"),
        row=2,
        col=1,
    )
    fig.update_xaxes(type="category", nticks=6, rangeslider_visible=False)
    fig.update_layout(
        height=480,
        margin=dict(l=0, r=10, t=5, b=10),
        legend_orientation="h",
        hovermode="x unified",
    )
    st.plotly_chart(fig, use_container_width=True, key="c45_plot")
    st.caption("下期扣抵價是下一根日 K 加入時將移出均線的收盤價。只列樣本足夠的週期。")
    if insufficient:
        st.info(
            f"樣本不足（目前共 {len(df)} 筆日 K）："
            + "、".join(f"MA{p}（需 {p} 筆）" for p in insufficient)
            + " 未繪製且不列入扣抵表。"
        )
    table(cr.rolloff(df, chosen))
    if st.checkbox("手動持股試算", key="c45_calc"):
        cost = st.number_input(
            "每股平均成本", min_value=0.0, step=0.1, key="c45_cost_" + code
        )
        qty = st.number_input(
            "持有股數", min_value=0, max_value=100000000, key="c45_qty_" + code
        )
        if cost > 0 and qty > 0:
            close = float(df.close.iloc[-1])
            st.metric(
                "按末筆日 K 收盤價試算的價差損益", f"{(close - cost) * qty:+,.2f} 元"
            )
            st.caption(
                "成本須與圖表同一股價基準，未計稅費、股利及其他調整。試算不回寫帳本。"
            )


def render(code, watch, history_provider, blocked):
    if not cr.SYMBOL.fullmatch(code) or code in blocked:
        st.warning("代號無效或已下市，停止研究。")
        return
    st.subheader(f"籌碼研究　{code}")
    st.caption("模組 45　·　唯讀研究　·　資料日期依各來源分開顯示")
    choice = st.radio(
        "研究項目", PAGES, horizontal=True, key="c45_page", label_visibility="collapsed"
    )
    st.caption(dict(zip(PAGES, (
        "先看買賣超方向，再對照股價。正值代表買進多於賣出，負值則相反。",
        "融資是借錢買股，融券是借股票賣出。餘額變化反映部位增減。",
        "比較同一持股級距的週變化。持股分布無法辨認個別持有人。",
        "分點統計交易來源，分價量看哪些價位成交較多，兩者都無法確認交易者身分。",
        "下一交易日會移除最舊一筆。新價格高於被移除的價格時，均線會上移。",
    ))).get(choice, "請先選擇研究項目。"))
    if choice in PAGES[:2]:
        scope = list(
            dict.fromkeys(
                s for s in [code, *watch] if cr.SYMBOL.fullmatch(s) and s not in blocked
            )
        )
        public_panel(code, scope, "T86" if choice == PAGES[0] else "MARGIN", blocked)
    elif choice == PAGES[2]:
        holder_panel(code)
    elif choice == PAGES[3]:
        broker_panel(code)
    else:
        chart_panel(code, history_provider())
