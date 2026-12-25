"""R15.0：籌碼與財報。官方欄位以 2026-12-24 的實際回應格式為準；其餘用合成資料，不連網。"""
import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from desk_ui import chips as C, chips_job as J, chips_page as P, news

ROOT = Path(__file__).resolve().parents[1]
DAY, TODAY = date(2026, 12, 24), date(2026, 12, 25)
TWO = {
    ("TW", "inst"): (["證券代號", "證券名稱", "外陸資買進股數(不含外資自營商)", "外陸資賣出股數(不含外資自營商)", "外陸資買賣超股數(不含外資自營商)", "外資自營商買進股數", "外資自營商賣出股數", "外資自營商買賣超股數",
                      "投信買進股數", "投信賣出股數", "投信買賣超股數", "自營商買賣超股數", "自營商買進股數(自行買賣)", "自營商賣出股數(自行買賣)", "自營商買賣超股數(自行買賣)", "自營商買進股數(避險)", "自營商賣出股數(避險)", "自營商買賣超股數(避險)", "三大法人買賣超股數"],
                     ["2330", "台積電  ", "10,569,896", "7,555,215", "3,014,681", "0", "0", "0", "185,312", "51,000", "134,312", "652,926", "315,600", "62,015", "253,585", "433,531", "34,190", "399,341", "3,801,919"],
                     dict(f=3014.681, t=134.312, s=652.926)),
    ("TP", "inst"): (["代號", "名稱", *["買進股數", "賣出股數", "買賣超股數"] * 7, "三大法人買賣超股數合計"],
                     ["6223", "旺矽", "725,508", "497,955", "227,553", "0", "0", "0", "725,508", "497,955", "227,553", "6,000", "281,000", "-275,000", "4,200", "8,866", "-4,666", "65,699", "43,532", "22,167", "69,899", "52,398", "17,501", "-29,946"],
                     dict(f=227.553, t=-275.0, s=17.501)),
    ("TW", "ratio"): (["證券代號", "證券名稱", "國際證券編碼", "發行股數", "外資及陸資尚可投資股數", "全體外資及陸資持有股數", "外資及陸資尚可投資比率", "全體外資及陸資持股比率", "a", "b", "c", "d"],
                      ["2330", "台積電", "TW0002330008", "25,932,364,970", "8,456,681,711", "17,475,683,259", 32.61, 67.38, "100.00", "100.00", "", ""], dict(fr=67.38, sh=25932364970)),
    ("TP", "ratio"): (["排行", "代號", "名稱", "發行股數(A)", "僑外資及陸資尚可投資股數B=A*F-C", "僑外資及陸資持有股數(C)", "僑外資及陸資尚可投資比率(D=B/A)", "僑外資及陸資持股比率(E=C/A)", "法令投資上限比率(F)", "備註"],
                      ["59", "6223", "旺矽", "97,981,309", "68,040,769", "29,940,540", "69.44%", "30.55%", "100%", ""], dict(fr=30.55, sh=97981309)),
    ("TW", "margin"): (["代號", "名稱", "買進", "賣出", "現金償還", "前日餘額", "今日餘額", "次一營業日限額", "買進", "賣出", "現券償還", "前日餘額", "今日餘額", "次一營業日限額", "資券互抵", "註記"],
                       ["2330", "台積電", "191", "603", "6", "27,988", "27,570", "6,483,091", "1", "4", "0", "16", "19", "6,483,091", "0", " "], dict(mg=27570, ms=19)),
    ("TP", "margin"): (["代號", "名稱", "前資餘額(張)", "資買", "資賣", "現償", "資餘額", "資屬證金", "資使用率(%)", "資限額", "前券餘額(張)", "券賣", "券買", "券償", "券餘額", "券屬證金", "券使用率(%)", "券限額", "資券相抵(張)", "備註"],
                       ["6223", "旺矽", "829", "50", "35", "6", "838", "22", "3.42", "24,495", "1", "0", "0", "0", "1", "0", "0.0", "24,495", "0", ""], dict(mg=838, ms=1)),
    ("TW", "day"): (["證券代號", "證券名稱", "暫停現股賣出後現款買進當沖註記", "當日沖銷交易成交股數", "當日沖銷交易買進成交金額", "當日沖銷交易賣出成交金額"], ["2330", "台積電", "", "3,703,000", "1", "1"], dict(dt=3703.0)),
    ("TP", "lend"): (["股票代號", "股票名稱", "前日餘額", "賣出", "買進", "現券", "當日餘額", "限額", "前日餘額", "當日賣出", "當日還券", "當日調整數額", "當日餘額", "次一營業日可借券賣出限額", "備註"],
                     ["6223", "旺矽", "1,000", "0", "0", "0", "1,000", "24,495,327", "2,270,689", "4,000", "0", "0", "2,274,689", "11,772", ""], dict(sl=2274.689)),
    ("TW", "pe"): (["證券代號", "證券名稱", "收盤價", "殖利率(%)", "股利年度", "本益比", "股價淨值比", "財報年/季"], ["2330", "台積電", "2,120.00", "1.04", 114, "21.58", "7.86", "115/3"], dict(pe=21.58, pb=7.86, dy=1.04)),
    ("TP", "pe"): (["股票代號", "公司名稱", "本益比", "每股股利", "股利年度", "殖利率(%)", "股價淨值比", "財報年/季"], ["6223", "旺矽", "51.90", "22.0", 114, "0.74", "15.93", "115Q3"], dict(pe=51.9, pb=15.93, dy=.74)),
}


@pytest.mark.parametrize("key", TWO, ids=str)
def test_official_reports(key):
    fields, row, want = TWO[key]
    ok = dict(stat="ok" if key[0] == "TP" else "OK", date="20261224", tables=[dict(fields=["總計"], data=[["1"]]), dict(fields=fields, data=[row]), dict(fields=None, data=None)])
    assert J.parse_report(*key, DAY, ok)[row[1] if key == ("TP", "ratio") else row[0]] == pytest.approx(want)
    for bad in ({**ok, "date": "20261223"}, {**ok, "stat": "很抱歉，沒有符合條件的資料!"}, {**ok, "tables": [dict(fields=[f + "x" for f in fields], data=[row])]}, {**ok, "tables": [dict(fields=fields, data=[])]}):
        with pytest.raises(ValueError):
            J.parse_report(*key, DAY, bad)


def test_unbalanced_institution_row_is_dropped():
    fields, row, _ = TWO["TW", "inst"]
    with pytest.raises(ValueError):
        J.parse_report("TW", "inst", DAY, dict(stat="OK", date="20261224", fields=fields, data=[[*row[:-1], "9,999,999"]]))


def stock(n=60, weeks=3, **over):
    st = J.new_stock("2330", "台積電")
    for i, d in enumerate(reversed(J.trading_days(DAY, n))):
        J.put_day(st, d.isoformat(), dict(f=100.0 if i % 9 else -50.0, t=10.0, s=-5.0, fr=60 + i * .02, mg=20000.0 + i * 10, ms=20.0, dt=3000.0, sl=5.0))
    st["pe"] = [[m.isoformat(), 10 + i * .5, 2.0, 3.0] for i, m in enumerate(sorted(J.month_ends(TODAY, 36)))]
    st["h"] = [[(DAY - timedelta(days=7 * (weeks - 1 - w))).isoformat(), [1.0] * 14 + [86.0], [10] * 15] for w in range(weeks)]
    st["rev"] = [[f"{y}-{m:02d}", 100.0 * (1.2 ** (y - 2021)) + m, f"{y + (m == 12)}-{m % 12 + 1:02d}-10"] for y in range(2021, 2027) for m in range(1, 13) if (y, m) <= (2026, 11)]
    st["fin"] = [[f"{y}Q{q}", 1000.0, 500.0, 300.0 + y - 2021, 400.0, 100.0, 250.0, 2.0 + (y - 2021) * .5, 5000.0, 3000.0] for y in range(2021, 2027) for q in range(1, 5) if (y, q) <= (2026, 3)]
    st["div"] = [[f"{y - 1911}年", 5.0, 0.0, f"{y}-07-01", None, None] for y in range(2018, 2027)]
    st.update(fund_at="2026-12-24", **over)
    assert C.valid(st)
    return st


def price(n=125):
    days = [d.isoformat() for d in reversed(J.trading_days(DAY, n))]
    c = [100 + i * .1 for i in range(len(days))]
    return dict(days=days, close=c, open=c, high=[v + 1 for v in c], low=[v - 1 for v in c], volume={d: 10000.0 for d in days})


def test_numbers():
    x = C.facts(stock(), price(), TODAY)
    st = stock()
    assert x["f5"] == sum(st["d"]["f"][-5:]) and x["f5_vol"] == pytest.approx(x["f5"] / 50000 * 100) and x["day5"] == pytest.approx(30)
    assert x["fr20"] == pytest.approx(.4) and x["mg20"] == pytest.approx(200 / 20390 * 100)
    assert x["q"]["ttm_eps"] == pytest.approx(4.5 * 3 + 4.0)
    assert x["q"]["roe"] == pytest.approx(20) and x["q"]["om"] == pytest.approx(30.5) and x["q"]["nonop_pct"] == 25 and x["q"]["debt_pct"] == 37.5
    assert x["div_years"] == 9 and x["cash12"] == 5 and x["val"]["pe_rank"] == 100
    r = C.revenue(st)[-1]
    old = 100 * 1.2 ** 4 + 11
    assert r["yoy"] == pytest.approx((r["rev"] / old - 1) * 100) and r["high"] and r["pub"] == "2026-12-10"


def test_missing_values_never_become_numbers():
    st = stock()
    st["d"]["f"][-2] = None
    x = C.facts(st, price(), TODAY)
    assert x["f5"] is None and x["all5"] is None
    assert "★待核對" in C.insights(x)[0]["text"]
    assert next(c for c in C.checks(x) if c["name"] == "外資近 5 日")["state"] == "na"
    empty = C.facts(J.new_stock("2330", ""), None, TODAY)
    assert all(c["state"] in ("na", "bad") for c in C.checks(empty)) and "nan" not in str(C.insights(empty)) + str(C.checks(empty))
    gap = stock()
    del gap["fin"][-3]                       # 缺一季就不能算近四季
    assert C.quarters(gap)[-1]["ttm_eps"] is None and C.quarters(gap)[-1]["roe"] is None


def test_holders_levels_and_bank_and_loss():
    st = stock()
    p = [float(i) for i in range(1, 16)]
    st["h"] = [["2026-12-24", p, [1] * 15]]
    h = C.holders(st, 400, 50)[0]
    assert h["big"] == sum(p[11:]) and h["small"] == sum(p[:8]) and h["chg"] is None
    bank = stock()
    for r in bank["fin"]:
        r[2] = r[3] = None
    q = C.quarters(bank)[-1]
    assert q["gm"] is None and q["om"] is None and q["nm"] == 25
    loss = stock(pe=[["2026-12-24", None, 1.0, 0.0]])
    assert "沒有本益比" in C.insights(C.facts(loss, price(), TODAY))[-1]["text"]


def test_rules_are_shown_and_wording_is_safe():
    x = C.facts(stock(), price(), TODAY)
    x["peer_pe"] = 20.0
    rows = C.checks(x)
    assert all(r["rule"] and r["text"] for r in rows) and {r["state"] for r in rows} <= {"good", "bad", "mid", "na"}
    text = str(rows) + str(C.insights(x)) + (ROOT / "desk_ui/chips_page.py").read_text(encoding="utf8")
    for bad in ("放空", "做空", "必漲", "穩賺", "建議買進", "籌碼K線", "下單"):
        assert bad not in text


def test_fill_market_resumes_and_keeps_partial_days(monkeypatch):
    monkeypatch.setattr(J, "KEEP_DAYS", 6)
    monkeypatch.setattr(J, "PE_MONTHS", 1)
    calls = []

    def get(url):
        calls.append(url)
        kind = next(k for k, (u, *_) in ((k, J.REPORTS["TW", k]) for k in (*J.DAILY_KINDS, "pe")) if url.startswith(u.split("{")[0]))
        if kind == "margin" and "20261224" in url:
            return dict(stat="沒有資料")
        fields, row, _ = TWO.get(("TW", kind)) or (["代號", "名稱", *"abcdefghij", "當日餘額"], ["2330", "", *["0"] * 10, "5,000"], None)
        return dict(stat="OK", date=url.split("date=")[1][:8], fields=fields, data=[row])
    st, done = {"2330": J.new_stock("2330", "")}, {}
    bad = J.fill_market("TW", st, {"2330"}, done, TODAY, 9e18, get, 0)
    d = st["2330"]["d"]
    assert len(d["dates"]) == 6 and d["mg"][-1] is None and d["mg"][0] == 27570 and d["f"][-1] == 3014.681 and len(bad) == 1
    assert "2026-12-24" not in done["TW:margin"] and st["2330"]["pe"][-1][1] == 21.58
    calls.clear()
    J.fill_market("TW", st, {"2330"}, done, TODAY, 9e18, get, 0)
    assert len(calls) == 2                         # 只重抓缺的融資與最新估值
    J.fill_market("TW", st, {"2330"}, {}, TODAY, 0, lambda u: pytest.fail("deadline"), 0)


def test_finmind_conversion_and_quota():
    rev = [dict(stock_id="2330", revenue=561906541000, revenue_month=11, revenue_year=2026, create_time="2026-12-10")]
    assert J.to_revenue(rev) == [["2026-11", 561906.54, "2026-12-10"]]
    inc = [dict(date="2026-09-30", type=t, value=v) for t, v in (("Revenue", 1494243284000), ("GrossProfit", 992378650000), ("OperatingIncome", 876445164000), ("PreTaxIncome", 911038770000),
                                                                ("TotalNonoperatingIncomeAndExpense", 34593606000), ("EquityAttributableToOwnersOfParent", 763064422000), ("EPS", 29.43))]
    bal = [dict(date="2026-09-30", type="EquityAttributableToOwnersOfParent", value=6997901424000), dict(date="2026-09-30", type="Liabilities", value=3009660084000)]
    s = J.to_statements(inc, bal)
    assert s == [["2026Q3", 1494243.28, 992378.65, 876445.16, 911038.77, 34593.61, 763064.42, 29.43, 6997901.42, 3009660.08]]
    dv = J.to_dividends([dict(year="115年第2季", CashEarningsDistribution=7.00000137, CashStatutorySurplus=0, StockEarningsDistribution=0, StockStatutorySurplus=0, CashExDividendTradingDate="2026-12-10", StockExDividendTradingDate="", CashDividendPaymentDate="2027-01-07")])
    assert dv == [["115年第2季", 7.0, 0, "2026-12-10", None, "2027-01-07"]]
    st = {"2330": J.new_stock("2330", ""), "2317": J.new_stock("2317", "")}
    meta = {c: (c, "", "", "", False) for c in st}

    def get(url):
        raise RuntimeError("402 Client Error")
    assert len(J.fill_fundamentals(st, meta, TODAY, get, 0)) == 1 and st["2330"]["fund_at"] is None


def test_refresh_order():
    st = stock()
    assert J.wants_fund(J.new_stock("1", ""), False, TODAY) == (0, True)
    assert J.wants_fund({**st, "fund_at": "2026-12-20"}, False, TODAY)[1] is False
    assert J.wants_fund({**st, "fund_at": "2027-01-04"}, False, date(2027, 1, 8)) == (1, True)       # 上月營收還沒進來
    assert J.wants_fund({**st, "fund_at": "2026-12-17"}, True, TODAY)[1] is True


def make_index():
    meta = {w[0]: w for w in J.universe()}
    stocks = {c: {**stock(), "code": c} for c in list(meta)[:20]}
    return J.build_index(stocks, {c: meta[c] for c in stocks}, {}, TODAY, datetime(2026, 12, 25, tzinfo=TPE), [])


TPE = timezone(timedelta(hours=8))


def test_index_is_plain_json():
    d = make_index()
    assert json.loads(json.dumps(d, allow_nan=False))["coverage"]["have"] == 20


def page(monkeypatch, st=None, idx=None, px=price, theme="極淨白"):
    monkeypatch.setattr(P, "load_stock", (lambda c: st) if st else (lambda c: 1 / 0))
    monkeypatch.setattr(P, "load_index", (lambda: idx) if idx else (lambda: 1 / 0))
    monkeypatch.setattr(P, "price_pack", lambda c: px() if px else None)
    monkeypatch.setattr(P, "lag", lambda *a: 0)
    at = AppTest.from_string("from desk_ui.chips_page import render\nrender()", default_timeout=40)
    at.session_state["user_data"] = {"ui_theme": theme}
    return at


def text(at):
    return "\n".join(str(x.value) for k in (at.markdown, at.caption, at.info, at.warning) for x in k)


@pytest.mark.parametrize("theme", ["極淨白", "深色"])
def test_every_section(monkeypatch, theme):
    at = page(monkeypatch, stock(), make_index(), theme=theme).run()
    for s in P.SECTIONS:
        at.radio(key="chips_section").set_value(s).run()
        assert not at.exception, s
        assert not re.search(r"\bnan\b|\bNone\b", text(at)), s


def test_page_degrades(monkeypatch):
    at = page(monkeypatch, None, None).run()
    assert not at.exception and "★待核對" in text(at)
    bare = J.new_stock("2330", "")
    at = page(monkeypatch, bare, None, px=None).run()
    for s in P.SECTIONS:
        at.radio(key="chips_section").set_value(s).run()
        assert not at.exception, s
    etf = {**stock(), "code": "0050", "rev": [], "fin": []}
    at = page(monkeypatch, etf, None)
    at.session_state["chips_code"] = "0050"
    at.run()
    at.radio(key="chips_section").set_value("獲利").run()
    assert not at.exception and "ETF 沒有獲利資料" in text(at)


def test_summary_opens_the_page(monkeypatch):
    monkeypatch.setattr(P, "ready", lambda c, t=0: (stock(), None))
    monkeypatch.setattr(P, "lag", lambda *a: 0)
    at = AppTest.from_string("from desk_ui import chips_page as P\nP.summary('2330.TW', None, 'k')", default_timeout=30).run()
    assert not at.exception and "不改變主結論" in text(at)
    at.button(key="k").click().run()
    assert at.session_state["main_mode"] == "chips" and at.session_state["chips_code"] == "2330"
    at = AppTest.from_string("from desk_ui import chips_page as P\nP.summary('76101.TWO', None, 'k')", default_timeout=30).run()
    assert not at.button


def test_events_and_codes():
    st = stock()
    ev = C.events(st, "2026-10-01", "2026-12-24")
    assert [e["kind"] for e in ev] == ["營"] * 3 and ev[-1]["day"] == "2026-12-10"
    assert P.parse_code("2330 台積電") == "2330" and P.parse_code("00981a") == "00981A" and P.parse_code("../x") is None and P.parse_code("abc") is None


def test_workflow_and_release():
    y = (ROOT / ".github/workflows/chip_data.yml").read_text(encoding="utf8")
    assert "HEAD:chip-data" in y and "secrets." not in y and "47 13 * * 1-5" in y and "--force" not in y
    app = (ROOT / "app.py").read_text(encoding="utf8")
    assert '"desk_ui.chips", "desk_ui.chips_job", "desk_ui.chips_page", "desk_ui.news")' in app and app.count("_chips.summary(") == 1
    assert next(u for u in news.UPDATES if u["ver"] == "R15.0")["mode"] == "chips"


PUNISH_TW = (["編號", "公布日期", "證券代號", "證券名稱", "累計", "處置條件", "處置起迄時間", "處置措施", "處置內容", "備註"],
             [1, "115/12/22", "2330", "台積電", 1, "連續三次", "115/12/23～116/01/06", "第一次處置", "ａ以人工管制之撮合終端機執行撮合作業（約每二十分鐘撮合一次）。", ""])
PUNISH_TP = (["編號", "公布日期", "證券代號", "證券名稱", "累計", "處置起訖時間", "處置原因", "處置措施", "處置內容", "收盤價", "本益比", " "],
             [2, "115/12/23", "6223", "旺矽", 2, "115/12/24~115/12/31", "連續3個營業日", "再次處置", "執行撮合作業(約每25分鐘撮合一次)", "1", "N/A", ""])
NOTICE_TW = (["編號", "證券代號", "證券名稱", "累計次數", "注意交易資訊", "日期", "收盤價", "本益比"], [1, "2330", "台積電", "1", "最近六個營業日累積收盤價漲幅達35.55%﹝第一款﹞。", "115.12.23", "5.85", "-----"])
NOTICE_TP = (["編號", "證券代號", "證券名稱", "累計", "注意交易資訊", "公告日期", "收盤價", "本益比", "link"], [1, "3081", "聯亞", 22, "週轉率達5.05%", "115/12/24", "1285.00", "81.95", ""])


def alert_get(broken=None):
    def get(url):
        key = next(k for k, (u, _) in J.ALERTS.items() if url.startswith(u.split("?")[0]))
        if key == broken:
            raise RuntimeError("down")
        f, r = {("TW", "punish"): PUNISH_TW, ("TP", "punish"): PUNISH_TP, ("TW", "notice"): NOTICE_TW, ("TP", "notice"): NOTICE_TP}[key]
        return dict(stat="ok", tables=[dict(fields=f, data=[r, [""] * len(r)])]) if key[0] == "TP" else dict(stat="OK", fields=f, data=[r])
    return get


def test_disposition_and_attention():
    codes = {"TW": {"2330"}, "TP": {"6223", "3081"}}
    a, bad = J.fetch_alerts(codes, TODAY, alert_get(), 0)
    assert not bad and a["2330"][0] == dict(kind="punish", day="2026-12-22", start="2026-12-23", end="2027-01-06", every="20") and a["6223"][0]["every"] == "25"
    lines = C.alert_lines(a["2330"], TODAY)
    assert lines[0].startswith("處置中（12/23～01/06），約每 20 分鐘") and "35.55%" in lines[1]
    assert not C.alert_lines(a["6223"], date(2027, 1, 1)) and not C.alert_lines(None, TODAY)
    assert C.alert_lines(a["6223"], date(2026, 12, 23))[0].startswith("即將處置")
    for k in J.ALERTS:                                      # 任一來源失敗：整份待核對，不當成沒有處置
        got, bad = J.fetch_alerts(codes, TODAY, alert_get(k), 0)
        assert got is None and bad
    assert "★待核對" in P.alert_html({"alerts": None, "rows": {"2330": {}}}, "2330", TODAY) and "★待核對" in P.alert_html({"alerts": {}, "rows": {}}, "1234", TODAY)
    assert P.alert_html({"alerts": {}, "rows": {"2330": {}}}, "2330", TODAY) == "" and "處置中" in P.alert_html({"alerts": a, "rows": {"2330": {}}}, "2330", TODAY)
    with pytest.raises(ValueError):
        J.parse_alerts("punish", J.ALERTS["TW", "punish"][1], dict(stat="OK", fields=["改版"], data=[]), {"2330"})


def test_turns_and_streaks():
    assert C.turned([1, -5, -5, -5, 3]) == -3 and C.turned([5, 5, 5, 5, -1]) == 4 and C.turned([5, 5, -1]) == 0 and C.turned([5, 5, 5, 5]) == 0 and C.turned([5, 5, 5, None]) == 0
    st = stock()
    st["d"]["f"][-5:] = [-100.0, -100.0, -100.0, -100.0, 500.0]
    x = C.facts(st, price(), TODAY)
    text = str(C.insights(x))
    assert "日賣超後，最近一天轉買" in text and x["rev_run"] >= 12 and f"已連 {x['rev_run']} 個月年增" in text
    st["fin"][-1][2] = 900.0
    assert C.facts(st, price(), TODAY)["gm_high"] == len(st["fin"])


def test_network_failure_is_retried_not_forgotten(monkeypatch):
    """連線失敗不能當成那天沒資料；舊版已誤記的日子也要重新開放。"""
    monkeypatch.setattr(J, "KEEP_DAYS", 8)
    monkeypatch.setattr(J, "PE_MONTHS", 0)
    old = J.trading_days(TODAY, 8)[-1]
    down = {"on": True}

    def get(url):
        kind = next(k for k in (*J.DAILY_KINDS, "pe") if url.startswith(J.REPORTS["TW", k][0].split("{")[0]))
        if down["on"] and kind == "ratio" and f"{old:%Y%m%d}" in url:
            raise ConnectionError("timeout")
        fields, row, _ = TWO.get(("TW", kind)) or (["代號", "名稱", *"abcdefghij", "當日餘額"], ["2330", "", *["0"] * 10, "5,000"], None)
        return dict(stat="OK", date=url.split("date=")[1][:8], fields=fields, data=[row])
    st, done = {"2330": J.new_stock("2330", "")}, {}
    J.fill_market("TW", st, {"2330"}, done, TODAY, 9e18, get, 0)
    assert old.isoformat() not in done["TW:ratio"] and st["2330"]["d"]["fr"][0] is None
    done["TW:ratio"].append(old.isoformat())
    down["on"] = False
    J.fill_market("TW", st, {"2330"}, done, TODAY, 9e18, get, 0)
    assert st["2330"]["d"]["fr"][0] == 67.38


def test_valuation_comes_before_old_days(monkeypatch):
    order = []
    monkeypatch.setattr(J, "KEEP_DAYS", 7)
    monkeypatch.setattr(J, "PE_MONTHS", 1)

    def get(url):
        order.append(next(k for k in (*J.DAILY_KINDS, "pe") if url.startswith(J.REPORTS["TW", k][0].split("{")[0])))
        return dict(stat="none")
    J.fill_market("TW", {"2330": J.new_stock("2330", "")}, {"2330"}, {}, TODAY, 9e18, get, 0)
    assert order.index("pe") == 25 and order[-1] != "pe"


def test_notice_text_has_no_markup():
    f, r = NOTICE_TW
    row = list(r)
    row[4] = "當沖占 64.13%<font color='#FF0000'>﹝第十三款﹞</font>。"
    assert J.parse_alerts("notice", J.ALERTS["TW", "notice"][1], dict(stat="OK", fields=f, data=[row]), {"2330"})["2330"][0]["text"] == "當沖占64.13%﹝第十三款﹞。"


def test_foreign_share_says_buy_or_sell():
    st = stock()
    st["d"]["f"][-5:], st["d"]["t"][-5:] = [-300.0] * 5, [900.0] * 5
    text = C.insights(C.facts(st, price(), TODAY))[0]["text"]
    assert "主要是投信 +4,500 張" in text and "外資賣超占成交量 3.0%" in text
