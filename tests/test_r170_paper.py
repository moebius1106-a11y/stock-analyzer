"""R17.0：微台自動交易模擬。離線；只用合成行情與暫存目錄。"""
from __future__ import annotations

import ast
import copy
import datetime as dt
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from desk_ui import paper as P, paper_job as J, paper_page as G

ROOT = Path(__file__).resolve().parents[1]
NOW = dt.datetime(2026, 12, 29, 18, 41, tzinfo=J.TAIPEI)


def synth(n, seed=3, start="2026-07-01", mu=.00004, noise=.0011):
    r, px, out, d = np.random.default_rng(seed), 30000.0, [], dt.date.fromisoformat(start)
    while len(out) < n:
        if d.weekday() < 5:
            v = []
            for _ in range(P.BARS):
                o, c = px, px * (1 + r.normal(mu, noise))
                v += [int(o), int(max(o, c)) + 3, int(min(o, c)) - 3, int(c)]
                px = c
            out.append([d.isoformat(), v])
        d += dt.timedelta(1)
    return P.clean_days(out)


def flat(n, px=30000, start="2026-07-01"):
    out, d = [], dt.date.fromisoformat(start)
    while len(out) < n:
        if d.weekday() < 5:
            out.append([d.isoformat(), [px, px + 5, px - 5, px] * P.BARS])
        d += dt.timedelta(1)
    return out


def test_no_look_ahead():
    """改掉未來的行情，過去的成交一筆都不能變；成交一定晚於訊號那根 K 棒。"""
    days = synth(90)
    cut = 70
    other = days[:cut] + [[d, v] for (d, _), (_, v) in zip(days[cut:], synth(90, seed=99)[cut:])]
    a, b = (P.simulate(P.frame(x), days[30][0]) for x in (days, other))
    early = lambda r: [(o["id"], o["at"], o["px"], o["st"]) for o in r["orders"] if o["i"] < cut * P.BARS - 1]
    assert early(a) == early(b) and len(early(a)) > 40
    f = P.frame(days)
    for o in a["orders"]:
        if o["st"] == "成交" and o["kind"] == "市價":
            assert o["at"] > o["i"] and o["px"] == max(1, int(f["o"][o["at"]]) + P.SLIP * o["side"])


def test_limits_hold_everywhere():
    days = synth(140, mu=.0002)
    r = P.simulate(P.frame(days), days[30][0])
    pos, top, each = {k: 0 for k in P.STRATEGIES}, 0, 0
    for o in sorted((o for o in r["orders"] if o["st"] == "成交"), key=lambda o: o["at"]):
        pos[o["k"]] += o["side"] * o["q"]
        assert min(pos.values()) >= 0                       # 只做多
        each, top = max(each, *pos.values()), max(top, sum(pos.values()))
    assert each == P.MAX_EACH and top == P.MAX_ALL
    assert any("合計口數已達上限" in o["why"] for o in r["orders"] if o["st"] == "擋下")
    assert r["issues"] == []


def test_notional_never_exceeds_equity():
    days = synth(120, mu=.0002)
    r = P.simulate(P.frame(days), days[30][0], capital=600_000)      # 約 4 萬點 × 10 元，只夠 1 口
    assert max(o["q"] for o in r["orders"] if o["st"] == "成交") == 1
    assert any("超過帳戶淨值" in o["why"] for o in r["orders"]) and all(a["pos"] <= 1 for a in r["accounts"].values())


def crash(days, n, k, drop):
    out = copy.deepcopy(days)
    for d in range(n, len(out)):
        v = out[d][1]
        for i in range(k if d == n else 0, P.BARS):
            v[i * 4:i * 4 + 4] = [int(x * drop) for x in v[i * 4:i * 4 + 4]]
    return P.clean_days(out)


def test_stop_fills_at_the_gap_and_day_loss_stops_until_tomorrow():
    days = synth(80, mu=.0002)
    f0 = P.simulate(P.frame(days), days[30][0], days[60][0])
    held = [k for k, a in f0["accounts"].items() if a["pos"]]
    assert held
    bad = crash(days, 61, 10, .85)
    f = P.frame(bad)
    r = P.simulate(f, days[30][0])
    i = 61 * P.BARS + 10
    stop = [o for o in r["orders"] if o["at"] == i and o["kind"] == "停損"]
    assert stop and all(o["px"] == int(f["o"][i]) - P.SLIP for o in stop)      # 跳空用開盤價，不用防守價
    assert r["risk"] and all(x["i"] == i for x in r["risk"][:1])
    blocked = {x["k"] for x in r["risk"] if x["i"] // P.BARS == 61}
    keys = set(P.STRATEGIES) if "全部" in blocked else blocked
    later = [o for o in r["orders"] if o["k"] in keys and o["side"] > 0 and i < o["i"] < 62 * P.BARS - 1]
    assert later == []


def test_loss_limit_is_exactly_five_percent():
    days = flat(60)
    f = P.frame(days)
    r = P.simulate(f, days[30][0], capital=P.CAPITAL)
    assert r["orders"] == [] and r["risk"] == []
    a = dict(P.STRATEGIES)                                                      # 規則常數
    assert (P.MAX_EACH, P.MAX_ALL, P.DAY_LOSS, P.LIVE_ENABLED) == (3, 10, .05, False) and len(a) == 5


def test_feed_gap_cancels_buys_but_keeps_exits():
    days = synth(90)
    base = P.simulate(P.frame(days), days[30][0])
    pick = lambda side: next(o for o in base["orders"] if o["st"] == "成交" and o["kind"] == "市價" and o["side"] == side and o["i"] % P.BARS < 40)
    for side in (1, -1):
        o = pick(side)
        hole = copy.deepcopy(days)
        d, k = divmod(o["i"] + 1, P.BARS)
        hole[d][1][k * 4:k * 4 + 8] = [None] * 8
        f = P.frame(P.clean_days(hole))
        got = next(x for x in P.simulate(f, days[30][0])["orders"] if x["id"] == o["id"])
        if side > 0:
            assert got["st"] == "取消" and "行情中斷" in got["why"]
        else:
            assert got["st"] == "成交" and got["at"] == o["i"] + 3               # 行情恢復的第一根


def test_emergency_stop_flattens_and_blocks():
    days = synth(80, mu=.0002)
    r = P.simulate(P.frame(days), days[30][0], stopped={d for d, _ in days[60:]})
    late = [o for o in r["orders"] if o["i"] >= 60 * P.BARS]
    assert all(a["pos"] == 0 for a in r["accounts"].values()) and late and all(o["side"] < 0 or o["st"] != "成交" for o in late)
    assert any(o["why"] == "緊急停止" for o in late)


def test_broker_is_idempotent_and_reconcile_sees_tampering():
    b = P.PaperBroker()
    o = b.submit("x-1", "orb60", 5, 1, 1, "進場")
    assert b.submit("x-1", "orb60", 9, 1, 3, "重送") is o and len(b.orders) == 1
    b.fill(o, 6, 30000)
    with pytest.raises(ValueError):
        b.fill(o, 7, 30000)
    days = synth(80, mu=.0002)
    r = P.simulate(P.frame(days), days[30][0])
    assert P.reconcile(r["orders"], r["accounts"]) == []
    bad = copy.deepcopy(r["accounts"])
    k = next(k for k, a in bad.items() if a["trips"])
    bad[k]["cash"] += 100
    assert k in P.reconcile(r["orders"], bad)[0]


def test_recover_compares_every_published_fill():
    days = synth(80)
    f = P.frame(days)
    a = P.fills(f, P.simulate(f, days[30][0], days[60][0]))
    b = P.fills(f, P.simulate(f, days[30][0]))
    assert P.recover(a, b) == [] and len(b) > len(a)
    c = copy.deepcopy(a)
    c[3]["px"] += 1
    assert c[3]["id"] in P.recover(c, b)[0] and P.recover(b, a)


def test_costs_and_benchmark():
    assert P.cost(38000, 1) == 20 + 8 and P.cost(38000, 3) == 84
    days = flat(40)
    h = P.hold(P.frame(days), [d for d, _ in days])
    assert h["pnl"] == -2 * P.cost(30000, 3)
    g = P.gates(dict(n=40, pnl=10, mdd=5), [dict(ret=1)] * 3, dict(pnl=0), 60, 20)
    assert all(x["ok"] for x in g) and len(g) == 6
    assert not any(x["ok"] for x in P.gates(dict(n=2, pnl=-1, mdd=20), [], dict(pnl=0), 0, 0))


# ---- 行情檔
def ticks(day, base=30000.0, skip=()):
    out = [{"date": f"{day} 09:00:00", "TAIEX": 1.0 + 20000}]
    for s in range(5, 16201, 5):
        if (s - 1) // 300 in skip:
            continue
        t = 32400 + s
        out.append({"date": f"{day} {t // 3600:02d}:{t % 3600 // 60:02d}:{t % 60:02d}", "TAIEX": base + s / 100})
    return out


def test_parse_five_second_file():
    v = J.parse_day(ticks("2026-12-24"), "2026-12-24")
    assert len(v) == 216 and v[:4] == [30000, 30003, 30000, 30003] and v[-1] == 30162      # 前一日收盤不混入開盤
    assert J.parse_day(ticks("2026-12-24"), "2026-12-23") is None and J.parse_day([], "2026-12-24") is None
    assert J.parse_day(ticks("2026-12-24")[:-1], "2026-12-24") is None                         # 還沒收盤
    gap = J.parse_day(ticks("2026-12-24", skip=(5,)), "2026-12-24")
    assert gap[20:24] == [None] * 4 and gap[24] is not None
    assert J.parse_day(ticks("2026-12-24", skip=range(6)), "2026-12-24") is None


def tmf(day, c="202701", close=30100, vol=100, ses="position"):
    return dict(date=day, futures_id="TMF", contract_date=c, close=close, volume=vol, trading_session=ses)


def test_near_month_is_the_most_traded():
    got = J.parse_tmf([tmf("2026-12-24"), tmf("2026-12-24", "202702", 30200, 5), tmf("2026-12-24", "202701/202702", 90, 999), tmf("2026-12-24", close=30150, vol=9999, ses="after_market"), tmf("2026-12-24", "202612W4", 30050, 500)])
    assert got == {"2026-12-24": ["202701", 30100]}


def fake_api(days, fail=()):
    def get(url):
        s = url.split("start_date=")[1][:10]
        if "TaiwanFuturesDaily" in url:
            e = url.split("end_date=")[1][:10]
            return dict(status=200, data=[tmf(d) for d in days if s <= d <= e])
        if s in fail:
            raise ConnectionError("x")
        return dict(status=200, data=ticks(s))
    return get


def test_refresh_fills_newest_first_and_never_rewrites(tmp_path):
    days = [d for d, _ in flat(12, start="2026-12-10")]
    b = J.read_bars(tmp_path / "none.json")
    J.refresh(b, NOW, 1, get=fake_api(days, fail=(days[4],)), sleep=lambda s: None)
    have = [d for d, _ in b["days"]]
    assert have == [d for d in days if d <= "2026-12-29" and d != days[4]] and b["tries"] == {}
    before = json.dumps(b["days"][:4])
    J.refresh(b, NOW, 1, get=fake_api(days), sleep=lambda s: None)
    assert days[4] in [d for d, _ in b["days"]] and json.dumps(b["days"][:4]) == before
    limited = lambda url: dict(status=402, msg="limit", data=[])
    assert any("ConnectionError" in n for n in J.refresh(b, NOW, 1, get=limited, sleep=lambda s: None))


def book(n=10):
    days = [x for x in synth(140) if x[0] < "2026-12-28"]
    live = [x for x in synth(200) if x[0] >= "2026-12-28"][:n]
    allv = P.clean_days(days + live)
    return dict(schema=1, days=allv, tmf={d: ["202701", v[-1] - 20] for d, v in allv}, tries={})


def test_live_book_continues_and_freezes_on_mismatch():
    b = book()
    part = dict(b, days=b["days"][:-4], tmf={k: v for k, v in b["tmf"].items() if k <= b["days"][-5][0]})
    one = J.build(part, {"events": []}, NOW)
    two = J.build(b, {"events": []}, NOW, one)
    assert one["live"]["days"][0] == "2026-12-28" and len(two["live"]["days"]) == 10 and two["live"]["issues"] == []
    assert two["live"]["fills"][:len(one["live"]["fills"])] == one["live"]["fills"] and two["live"]["fills"]
    assert two["basis"]["avg"] == 20 and two["bench"] and set(two["strategies"]) == set(P.STRATEGIES)
    json.dumps(two, allow_nan=False)
    old = copy.deepcopy(two)
    old["live"]["fills"][0]["px"] += 5
    stuck = J.build(b, {"events": []}, NOW, old)
    assert stuck["live"]["issues"] and stuck["live"]["fills"][0]["px"] == old["live"]["fills"][0]["px"]
    assert not any(g["ok"] for g in stuck["strategies"]["orb60"]["gates"][-1:])


def test_older_history_does_not_change_the_live_account():
    b = book()
    more = dict(b, days=P.clean_days(synth(40, seed=8, start="2026-04-01") + b["days"]))
    assert J.live_book(b, {"events": []})[0] == J.live_book(more, {"events": []})[0]
    hole = dict(b, days=[x for x in b["days"] if x[0] != b["days"][-3][0]])
    assert J.live_book(hole, {"events": []})[0]["days"][-1] == b["days"][-4][0]       # 缺一天就停在缺口前


def test_stop_takes_effect_from_the_next_day():
    d = ["2026-12-28", "2026-12-29", "2026-12-30", "2026-12-31"]
    ev = [dict(date="2026-12-28", action="stop"), dict(date="2026-12-30", action="resume")]
    assert J.stop_days({"events": ev}, d) == {"2026-12-29", "2026-12-30"}


# ---- 頁面
def yf_frame(day, last=20):
    ix = pd.date_range(f"{day} 09:00", periods=last, freq="5min", tz="Asia/Taipei")
    return pd.DataFrame(dict(Open=30000.4, High=30010.0, Low=29990.0, Close=30005.0), index=ix)


def test_unfinished_bar_is_not_used():
    now = dt.datetime(2026, 12, 28, 10, 37, tzinfo=J.TAIPEI)
    v = G.yahoo_days(yf_frame("2026-12-28"), now)[0][1]
    assert v[18 * 4] == 30000 and v[19 * 4] is None                                    # 10:35 那根還沒收完
    full = G.yahoo_days(yf_frame("2026-12-28", 55), now.replace(hour=14))[0][1]
    assert full[-1] == 30005 and None not in full and G.yahoo_days(None, now) == []


def fake_page(monkeypatch, n=0, extra=()):
    b = book(n) if n else dict(book(1), days=book(1)["days"][:-1])
    d = J.build(b, {"events": []}, NOW)
    monkeypatch.setattr(G, "load", lambda: (d, b["days"]))
    monkeypatch.setattr(G, "load_control", lambda: [])
    monkeypatch.setattr(G, "load_today", lambda: list(extra))
    return AppTest.from_string("from desk_ui import paper_page as p\np.render(dark=False)", default_timeout=60)


def words(at):
    return "\n".join(str(x.value) for x in [*at.markdown, *at.caption, *at.info, *at.warning, *at.error])


@pytest.mark.parametrize("tab", G.TABS)
@pytest.mark.parametrize("n", [0, 5])
def test_every_tab_renders(monkeypatch, tab, n):
    at = fake_page(monkeypatch, n)
    at.session_state["paper_tab"] = tab
    at.run()
    assert not at.exception
    t = words(at)
    assert "沒有券商連線" in t and "nan" not in t.replace("Finance", "") and "None" not in t
    if tab == "即時模擬":
        assert "目前五個策略都空手" in t if n == 0 else "對帳" in t
    if tab == "實單準備":
        assert "真實送單：關閉" in t and "過關" in t


def test_custom_strategy_and_local_stop(monkeypatch):
    at = fake_page(monkeypatch, 5)
    at.session_state["paper_tab"] = "我的策略"
    at.run()
    at.number_input(key="paper_fast").set_value(50)
    at.number_input(key="paper_slow").set_value(20)
    at.button[0].click().run()
    assert at.error and "paper_custom" not in at.session_state
    at.number_input(key="paper_slow").set_value(90)
    at.button[0].click().run()
    assert not at.exception and at.session_state["paper_custom"]["slow"] == 90
    at.toggle(key="paper_halt").set_value(True).run()
    assert "緊急停止中" in words(at)


def test_missing_data_is_said_plainly(monkeypatch):
    def boom():
        raise OSError
    monkeypatch.setattr(G, "load", boom)
    monkeypatch.setattr(G, "load_control", boom)
    at = AppTest.from_string("from desk_ui import paper_page as p\np.render(dark=True)", default_timeout=30).run()
    assert not at.exception and "★待核對" in words(at)


def test_view_carries_the_same_numbers():
    days = synth(120)
    rp = G.replay.__wrapped__(days, 30)
    html = G.view_html(rp, False)
    d = json.loads(html.split("const D=")[1].split(";const $=")[0])
    assert len(d["days"]) - d["start"] == 30 and "__DATA__" not in html and "http" not in html
    for k, key in enumerate(P.STRATEGIES):                    # 由成交單重算的損益，和引擎一致
        cash = pos = 0
        for i, s, side, q, px, fee, _ in d["fills"]:
            if s == k:
                cash -= side * q * px * 10 + fee
                pos += side * q
        assert cash + pos * days[-1][1][-1] * 10 == pytest.approx(rp["stats"][key]["pnl"])


def test_no_broker_anywhere():
    for f in ("paper.py", "paper_job.py", "paper_page.py"):
        src = (ROOT / "desk_ui" / f).read_text(encoding="utf8")
        names = {n.names[0].name.split(".")[0] for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Import)} | {(n.module or "").split(".")[0] for n in ast.walk(ast.parse(src)) if isinstance(n, ast.ImportFrom)}
        assert not names & {"shioaji", "fubon_neo", "esun_trade", "ccxt", "sqlite3", "socket"}
        assert "st.secrets" not in src and "environ" not in src and "requests.post" not in src
    assert "LIVE_ENABLED = False" in (ROOT / "desk_ui/paper.py").read_text(encoding="utf8")
    flow = (ROOT / ".github/workflows/paper_sim.yml").read_text(encoding="utf8")
    assert "HEAD:paper-data" in flow and "HEAD:main" not in flow and "secrets." not in flow
