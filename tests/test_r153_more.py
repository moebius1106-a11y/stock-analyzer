"""R15.3：填息、處置風險、快速選股、族群資金、行事曆、走勢比較與進站更新。合成資料，不連網。"""
from datetime import date

import pandas as pd
import pytest

from desk_ui import chips as C, chips_job as J, chips_page as P, muse, news
from tests.test_r150_chips import DAY, TODAY, alert_get, make_index, page, price, stock, text


def raw(closes, divs):
    ix = pd.bdate_range("2026-01-05", periods=len(closes), tz="Asia/Taipei")
    return pd.DataFrame(dict(Close=closes, Dividends=[divs.get(i, 0.0) for i in range(len(closes))]), index=ix)


def test_fill_days():
    f = J.fill_days(raw([100, 95, 97, 100, 90, 85, 88], {1: 5.0, 4: 3.0}))
    assert [r[1:] for r in f] == [[5.0, 3], [3.0, None]] and f[0][0] == "2026-01-06"
    assert J.fill_days(raw([100, 101, 90], {1: 2.0}))[0][2] == 1          # 除息當天就漲回
    s = C.fill_stats(dict(fill=f))
    assert s["n"] == 2 and s["rate"] == 50 and s["avg"] == 3 and C.fill_stats({}) == {}


def test_traits():
    up = [100 + i for i in range(130)]
    t = C.traits(up, [100.0] * 129 + [300.0])
    assert t == dict(run=129, high=120, low=0, volx=3.0)
    assert C.traits(up[::-1])["low"] == 120 and C.traits(up[:10])["high"] == 0 and C.traits(up, [None] * 130)["volx"] is None


def days(*idx, first=True, n=30):
    s = [d.isoformat() for d in reversed(J.trading_days(DAY, n))]
    return [[s[i], first] for i in idx], s


@pytest.mark.parametrize("idx,first,left,rule", [
    ((-1, -2), True, 1, "連續 3 次（第一款）"), ((-1, -2, -3, -4), False, 1, "連續 5 次"), ((-1, -3, -5, -7, -9), False, 1, "10 日內 6 次"),
    (tuple(range(-29, -9, 2)) + (-1,), False, 1, "30 日內 12 次"), ((-1,), True, 2, "連續 3 次（第一款）"), ((-1,), False, 3, "連續 3 次（第一款）"), ((), True, 3, "連續 3 次（第一款）")])
def test_punish_risk(idx, first, left, rule):
    d, s = days(*idx, first=first)
    r = C.punish_risk(d, s)
    assert (r["left"], r["rule"]) == (left, rule)


def test_risk_line_only_when_close_and_not_already_punished():
    a = dict(kind="notice", day="2026-12-24", text="x", risk=dict(left=1, rule="連續 5 次"))
    assert "再被列 1 次" in C.alert_lines([a], TODAY)[0]
    assert len(C.alert_lines([{**a, "risk": dict(left=4, rule="連續 5 次")}], TODAY)) == 1
    p = dict(kind="punish", day="2026-12-22", start="2026-12-23", end="2026-12-29", every="2")
    assert not any("接近處置" in t for t in C.alert_lines([p, a], TODAY))
    got, _ = J.fetch_alerts({"TW": {"2330"}, "TP": {"6223", "3081"}}, TODAY, alert_get(), 0)
    assert got["2330"][1]["risk"]["left"] >= 2 and "first" not in got["2330"][1]


def test_shares_are_kept_and_refetched_when_missing(monkeypatch):
    st = J.new_stock("2330", "")
    J.put_day(st, "2026-12-24", dict(fr=67.0, sh=1000.0))
    J.put_day(st, "2026-12-20", dict(fr=66.0, sh=900.0))
    assert st["shares"] == 1000 and "sh" not in st["d"]
    del st["shares"]
    done = {"TW:ratio": ["2026-12-20", "2026-12-24"]}
    J.reopen_holes("TW", {"2330": st}, {"2330"}, done)
    assert done["TW:ratio"] == ["2026-12-20"]


def test_turnover_and_checks():
    st = stock(shares=100_000_000, fill=[["2026-07-01", 5.0, 3]] * 4 + [["2026-12-01", 1.0, None]])
    x = C.facts(st, price(), TODAY)
    assert x["turn1"] == pytest.approx(10) and x["turn60"] == pytest.approx(600)
    row = {c["name"]: c for c in C.checks(x)}
    assert row["除息後填息"]["state"] == "good" and row["創新高或新低"]["state"] == "good"
    assert {c["name"]: c for c in C.checks(C.facts(stock(), price(), TODAY))}["除息後填息"]["state"] == "na"


def test_presets_ignore_missing_values():
    empty = dict.fromkeys(("f5v", "t5v", "f_turn", "rev3", "roe", "pe_rank", "div_years", "dy", "payout", "fill", "mg20", "fr20", "high", "volx", "r21", "eps"))
    assert not [n for n, (_, f) in C.PRESETS.items() if f(empty) or f({})]
    assert C.PRESETS["外資投信同步買"][1](dict(f5v=1.0, t5v=.5)) and C.PRESETS["外資連賣後轉買"][1](dict(f_turn=-3)) and C.PRESETS["要小心的"][1](dict(eps=-1))
    assert "建議" not in str([d for d, _ in C.PRESETS.values()])


def test_flows():
    r = lambda g, f, t, px: dict(group=g, f5=f, t5=t, px=px, r5=1.0, r21=2.0, rev3=None, pe=10.0)
    f = C.flows(dict(a=r("甲", 1000, 0, 100), b=r("甲", 1000, 1000, 50), c=r("乙", -2000, 0, 100), d=r("丙", None, 1, 10)))
    assert [x["group"] for x in f] == ["甲", "乙", "丙"] and f[0]["f"] == pytest.approx(1.5) and f[0]["t"] == pytest.approx(.5) and f[1]["all"] == -2 and f[2]["all"] is None


def test_calendar():
    st = {"2330": stock(div=[["a", 7.0, 0, "2026-12-10", None, "2027-01-07"], ["b", 6.0, 1.0, "2027-01-15", "2027-01-16", None], ["c", 5.0, 0, "2027-06-01", None, None]])}
    assert [(r[0], r[2]) for r in J.build_calendar(st, TODAY)] == [("2027-01-07", "發放現金"), ("2027-01-15", "除息"), ("2027-01-16", "除權")]


@pytest.mark.parametrize("theme", ["極淨白", "深色"])
def test_list_views(monkeypatch, theme):
    idx = make_index()
    for i, r in enumerate(idx["rows"].values()):
        r.update(px=100.0, f5=1000.0 * (-1) ** i, fill=80.0, vola=30.0, high=60, volx=2.0, f_turn=-3)
    idx["calendar"] = [["2026-12-20", "2330", "除息", "x"], ["2099-01-01", "2330", "除息", "每股現金 7 元"]]
    at = page(monkeypatch, stock(shares=10 ** 8, fill=[["2026-07-01", 5.0, 3], ["2026-12-01", 1.0, None]]), idx, theme=theme).run()
    at.radio(key="chips_section").set_value("股利與估值").run()
    assert not at.exception and "尚未填息" in text(at) and "一年約領" in text(at)
    at.radio(key="chips_section").set_value("清單選股").run()
    for v in P.LISTS:
        at.radio(key="chips_list").set_value(v).run()
        assert not at.exception, v
        assert "nan" not in text(at).replace("Finance", "") and "None" not in text(at), v
    at.radio(key="chips_list").set_value("快速選股").run()
    for n in C.PRESETS:
        at.radio(key="chips_preset").set_value(n).run()
        assert not at.exception and "沒有回測" in text(at)


def test_old_index_without_new_fields_still_works(monkeypatch):
    """新程式先上線、資料晚點才更新的空窗期。"""
    idx = make_index()
    idx.pop("calendar")
    for r in idx["rows"].values():
        for k in ("px", "fill", "vola", "turn60", "high", "volx", "f_turn", "div_years", "payout"):
            r.pop(k, None)
    at = page(monkeypatch, stock(), idx).run()
    at.radio(key="chips_section").set_value("清單選股").run()
    for v in P.LISTS:
        at.radio(key="chips_list").set_value(v).run()
        assert not at.exception, v
    at.radio(key="chips_list").set_value("排序比較").run()
    at.selectbox(key="chips_sort").set_value("近 5 年填息率").run()
    assert not at.exception


def test_holdings_shortcut(monkeypatch):
    idx = make_index()
    code = next(iter(idx["rows"]))
    at = page(monkeypatch, stock(), idx)
    at.session_state["pf_table"] = pd.DataFrame([[code, 1000.0, None], ["9999", 1000.0, None]], columns=["代號", "股數", "成本均價"])
    at.run()
    at.radio(key="chips_section").set_value("清單選股").run()
    at.button(key="chips_mine").click().run()
    assert not at.exception and at.multiselect(key="chips_only").value == [code]


def test_visitors_are_told():
    u = news.UPDATES[0]
    assert u["ver"] == "R19.0" == news.NEWS_ID and u["mode"] == "minute_k" and u["kind"] == "新功能"
    u = news.UPDATES[1]
    assert u["ver"] == "R18.2" and u["mode"] == "live_watch" and u["kind"] == "新功能"
    u = news.UPDATES[2]
    assert u["ver"] == "R18.0" and u["mode"] == "ma_touch" and u["kind"] == "新功能"
    u = news.UPDATES[3]
    assert u["ver"] == "R17.5" and u["mode"] == "paper_futures" and u["kind"] == "新功能"
    u = news.UPDATES[4]
    assert u["ver"] == "R17.4" and u["mode"] == "ai_team" and u["kind"] == "新功能"
    steps = muse.TOURS["news"][2]
    assert [s[0] for s in steps[:2]] == ["chips", "chips"] and [s[2][0] for s in steps] == list("①②③④⑤⑥⑦")


def finmind_get(url):
    kind = url.split("dataset=")[1].split("&")[0]
    code = url.split("data_id=")[1].split("&")[0]
    out = []
    for d in J.trading_days(DAY, 30):
        base = dict(stock_id=code, date=d.isoformat())
        out += {"TaiwanStockInstitutionalInvestorsBuySell": [{**base, "name": n, "buy": b, "sell": s} for n, b, s in (("Foreign_Investor", 725508, 497955), ("Investment_Trust", 6000, 281000), ("Dealer_self", 4200, 8866), ("Dealer_Hedging", 65699, 43532))],
                "TaiwanStockShareholding": [{**base, "ForeignInvestmentSharesRatio": 30.55}],
                "TaiwanStockMarginPurchaseShortSale": [{**base, "MarginPurchaseTodayBalance": 838, "ShortSaleTodayBalance": 1}],
                "TaiwanStockDayTrading": [{**base, "Volume": 678000}]}[kind]
    return dict(status=200, msg="success", data=out)


def test_backfill_matches_official_and_never_overwrites():
    st = {"6223": J.new_stock("6223", "")}
    J.put_day(st["6223"], "2026-12-24", dict(f=999.0))                 # 已有的官方值
    used, bad = J.backfill(st, {"6223"}, TODAY, finmind_get, 0)
    d = st["6223"]["d"]
    assert used == 4 and not bad and len(d["dates"]) == 30 and d["f"][-1] == 999.0
    assert (d["f"][0], d["t"][0], d["s"][0], d["fr"][0], d["mg"][0], d["dt"][0]) == (227.553, -275.0, 17.501, 30.55, 838, 678.0)
    assert C.valid(st["6223"]) and J.backfill(st, {"6223"}, TODAY, lambda u: pytest.fail("again"), 0) == (0, [])


def test_backfill_quota_leaves_it_for_next_time():
    def over(url):
        raise RuntimeError("402 Client Error")
    st = {"6223": J.new_stock("6223", "")}
    assert J.backfill(st, {"6223"}, TODAY, over, 0)[1] and not st["6223"].get("back")


def test_otc_only_asks_recent_days(monkeypatch):
    monkeypatch.setattr(J, "PE_MONTHS", 0)
    seen = set()
    J.fill_market("TP", {"6223": J.new_stock("6223", "")}, {"6223"}, {}, TODAY, 9e18, lambda u: seen.add(u.split("date=")[1][:10]) or dict(stat="none"), 0)
    assert len(seen) == 10


def test_slow_site_stops_early_and_backup_fills_latest_day(monkeypatch):
    monkeypatch.setattr(J, "PE_MONTHS", 0)
    calls = []

    def dead(url):
        calls.append(url)
        raise ConnectionError("too slow")
    st = {"6223": J.new_stock("6223", ""), "2330": J.new_stock("2330", "")}
    J.fill_market("TP", st, {"6223"}, {}, TODAY, 9e18, dead, 0)
    assert len(calls) == 6
    J.put_day(st["6223"], "2026-12-23", dict(f=1.0))
    J.put_day(st["2330"], "2026-12-24", dict(f=1.0))
    st["6223"]["back"] = "2026-12-01"                     # 歷史早就補過，但最近一天沒抓到
    used, _ = J.backfill(st, {"6223"}, TODAY, finmind_get, 0)
    assert used == 4 and st["6223"]["d"]["dates"][-1] == "2026-12-24" and st["6223"]["d"]["f"][-1] == 227.553
    assert J.backfill(st, {"6223"}, TODAY, lambda u: pytest.fail("enough"), 0) == (0, [])


def test_request_has_a_total_time_limit(monkeypatch):
    import requests

    class Slow:
        encoding = "utf-8"
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def raise_for_status(self): pass
        def iter_content(self, n):
            while True:
                yield b" "
    monkeypatch.setattr(J, "TOTAL", .05)
    monkeypatch.setattr(requests, "get", lambda *a, **k: Slow())
    with pytest.raises(ConnectionError):
        J._get("https://example.org/a")


def test_request_reads_files_with_bom(monkeypatch):
    import requests

    class Bom:
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def raise_for_status(self): pass
        def iter_content(self, n): yield '\ufeff[{"名稱": "台積電"}]'.encode()
    monkeypatch.setattr(requests, "get", lambda *a, **k: Bom())
    assert J._get("https://example.org/a") == [{"名稱": "台積電"}]


def test_backfill_range_is_decided_per_stock():
    st = {c: J.new_stock(c, "") for c in ("6223", "8272", "2330")}
    J.put_day(st["2330"], "2026-12-24", dict(f=1.0))
    J.put_day(st["6223"], "2026-12-23", dict(f=1.0))
    st["6223"]["back"] = "2026-12-01"
    urls = []
    J.backfill(st, {"6223", "8272"}, TODAY, lambda u: urls.append(u) or finmind_get(u), 0)
    start = {u.split("data_id=")[1][:4]: u.split("start_date=")[1] for u in urls}
    assert start["6223"] == "2026-12-11" and start["8272"] < "2026-09-01"


def test_reports_are_not_fetched_again_every_night():
    """有一檔永遠查無資料，也不能讓整份日報每晚重抓。"""
    meta = {"2330": 1, "76101": 1}
    d = J.known_reports({"TW:inst": ["2026-12-24"]}, meta)
    assert d["TW:inst"] and d["codes"] == ["2330", "76101"]
    assert J.known_reports(dict(d), meta)["TW:inst"]
    assert J.known_reports(dict(d), {"2330": 1})["TW:inst"]                    # 移除股票不必重抓
    assert "TW:inst" not in J.known_reports(dict(d), {**meta, "2412": 1})       # 新增才重抓


def test_charts_are_readable_in_dark():
    """框架預設樣式會把字色改回深色；自己的圖要關掉它，全站再由深色樣式補強。"""
    import re
    from pathlib import Path
    root = Path(P.__file__).resolve().parent
    for name in ("chips_page.py", "classic_page.py"):
        calls = re.findall(r"st\.plotly_chart\(.*", open(f"{root}/{name}", encoding="utf8").read())
        assert calls and all("theme=None" in c for c in calls)
    css = open(f"{root}/tokens_dark.css", encoding="utf8").read()
    assert ".js-plotly-plot .ytick text" in css and ".js-plotly-plot .legendtext" in css
    assert '",.10~g"' in open(f"{root}/chips_page.py", encoding="utf8").read()
