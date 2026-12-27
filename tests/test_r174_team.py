"""R17.4：AI 選股團隊。離線、合成資料；不呼叫模型。"""
import ast
import json
from datetime import date
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from desk_ui import chips as C, chips_job as J, team as T, team_page as G, warroom_ai
from test_r150_chips import TODAY, make_index, price, stock

ROOT = Path(__file__).resolve().parents[1]


def keys(q):
    return [(c["key"], c["op"], c["val"]) for c in T.parse(q)["conds"]]


# ---------------------------------------------------------------- 聽懂
@pytest.mark.parametrize("q,want", [
    ("找出 ROE 超過 15%、近三年獲利持續成長的公司", {("roe", ">=", 15), ("grow", ">=", 3)}),
    ("ROE超過15%營收成長10%以上本益比低於20", {("roe", ">=", 15), ("rev3", ">=", 10), ("pe", "<=", 20)}),
    ("20倍以下本益比，毛利率三成以上", {("pe", "<=", 20), ("gm", ">=", 30)}),
    ("本益比10到20倍", {("pe", ">=", 10), ("pe", "<=", 20)}),
    ("ROE 不低於 12，負債比不超過五成", {("roe", ">=", 12), ("debt", "<=", 50)}),
    ("兩成五以上的毛利率", {("gm", ">=", 25)}),
    ("連續配息 5 年以上，殖利率 4% 以上，配息率低於 80%", {("div_years", ">=", 5), ("dy", ">=", 4), ("payout", "<=", 80)}),
    ("外資和投信都買超", {("f5v", ">", 0), ("t5v", ">", 0)}),
    ("營收連續6個月年增且沒有虧損", {("rev_run", ">=", 6), ("eps", ">", 0)}),
    ("股價創60日新高 融資減少", {("high", ">=", 60), ("mg20", "<", 0)}),
    ("找 ETF 連續配息 10 年以上", {("etf", "is", True), ("div_years", ">=", 10)}),
])
def test_plain_words_become_conditions(q, want):
    got = T.parse(q)
    assert set(keys(q)) == want and got["unknown"] == []


@pytest.mark.parametrize("q", ["EPS 成長 20% 以上", "營收 100 億以上", "不要 ROE 低於 10 的", "營收衰退 10% 以上", "獲利成長 20% 以上", "董事長很帥", "殖利率前十名"])
def test_what_it_cannot_read_is_said_not_guessed(q):
    got = T.parse(q)
    assert got["conds"] == [] and got["unknown"]


def test_group_and_exclusion():
    assert keys("資安，ROE 10 以上")[0] == ("group", "in", ("資安",)) and keys("排除資安，ROE 10 以上")[0] == ("group", "not", ("資安",))
    assert ("etf", "is", True) not in keys("ROE 10 以上，不含ETF")


def test_short_selling_is_declined():
    got = T.parse("放空 ROE 10以下的股票")
    assert "不提供做空" in got["notes"][0] and keys("放空 ROE 10以下的股票") == [("roe", "<=", 10)]


def test_missing_direction_is_flagged_and_years_are_capped():
    assert "沒寫以上或以下" in T.parse("本益比 15 倍")["conds"][0]["text"]
    got = T.parse("獲利連續 6 年成長")
    assert got["conds"][0]["val"] == 4 and "只夠比對 4 年" in got["notes"][0]


@pytest.mark.parametrize("q", ["", "，，，", "ROE", "%%%", "<script>alert(1)</script>", "(((" * 60, "一二三四五六七八九十百" * 20, "ROE>" * 60, "本益比-5到-3"])
def test_odd_input_never_breaks(q):
    got = T.parse(q)
    assert set(got) == {"conds", "unknown", "notes"} and all(isinstance(c["text"], str) for c in got["conds"])


def test_examples_all_understood():
    for _, q in T.EXAMPLES:
        got = T.parse(q)
        assert got["conds"] and not got["unknown"] and not got["notes"]


# ---------------------------------------------------------------- 選股
def test_missing_data_is_never_a_match():
    row = dict(name="甲", group="🏛️核心權值", etf=False)
    rows = {"A": dict(row, roe=20, pe=10), "B": dict(row, roe=20, pe=None), "C": dict(row, roe=20, pe=30), "D": dict(row, roe=1, pe=30), "E": dict(row, etf=True, roe=99, pe=1)}
    r = T.screen(rows, T.parse("ROE 15 以上，本益比 20 倍以下")["conds"])
    assert (r["hit"], [c for c, _ in r["near"]], [c for c, _ in r["blank"]], r["total"]) == (["A"], ["C"], ["B"], 4)
    assert T.screen(rows, [])["hit"] == []


def test_growth_years_by_hand():
    st = stock()
    def with_net(nets):
        out = []
        for i, n in enumerate(nets):
            y, q = 2021 + i // 4, i % 4 + 1
            out.append([f"{y}Q{q}", 1000.0, 500.0, 300.0, 400.0, 100.0, n, 2.0, 5000.0, 3000.0])
        return dict(st, fin=out)
    assert C.growth_years(with_net([1.0] * 4 + [2.0] * 4 + [3.0] * 4 + [4.0] * 4)) == 3
    assert C.growth_years(with_net([1.0] * 4 + [5.0] * 4 + [3.0] * 4 + [4.0] * 4)) == 1
    assert C.growth_years(with_net([1.0] * 4 + [0.5] * 4)) == 0
    assert C.growth_years(with_net([-9.0] * 4 + [-1.0] * 4)) == 0                 # 虧損縮小不算成長
    assert C.growth_years(with_net([1.0] * 7)) is None
    broken = with_net([1.0] * 4 + [2.0] * 4)
    broken["fin"].pop(5)
    assert C.growth_years(broken) is None


def test_nightly_index_carries_the_new_fields():
    row = next(r for r in make_index()["rows"].values() if not r["etf"])
    assert all(k in row for k in ("grow", "gm", "om", "debt", "rev_run")) and row["gm"] == 50.0 and row["rev_run"] > 12


# ---------------------------------------------------------------- 分析師、辯論、風險管理
def crew(**over):
    st = stock(**over)
    x = C.facts(st, price(), TODAY)
    team = T.analysts(st, price(), x)
    return st, x, team


def test_each_analyst_only_uses_own_group():
    _, x, team = crew()
    assert [t["role"] for t in team] == ["基本面分析師", "估值分析師", "籌碼分析師", "技術分析師", "新聞分析師"]
    for t, (_, g, _) in zip(team, T.ROLES):
        assert all(r["group"] == g for r in t["rows"])
    known = {r["name"]: r["text"] for r in C.checks(x)}
    for t in team[:4]:
        assert all(r["text"] == known[r["name"]] for r in t["rows"] if r["name"] != "獲利連續成長")      # 不另外算一套數字
    assert team[4]["word"] == T.NA


def test_headlines_do_not_count_as_evidence():
    st = stock()
    x = C.facts(st, price(), TODAY)
    news = [dict(title="營收暴跌 遭調查", link="https://example.com", source="示範")] * 5
    a, b = T.analysts(st, price(), x), T.analysts(st, price(), x, news=news)
    assert T.referee(a, x) == T.referee(b, x) and T.debate(a, x) == T.debate(b, x)


def test_every_claim_gets_a_reply_and_numbers_come_from_facts():
    _, x, team = crew()
    talk = T.debate(team, x)
    assert talk["bull"] and all(b["reply"] and b["check"] for b in talk["bull"]) and all(b["reply"] for b in talk["bear"])
    assert len(talk["bull"]) <= 4 and len(talk["bear"]) <= 4
    pack = T.pack("2330", "台積電", x, team, talk, T.referee(team, x))
    assert warroom_ai.review(json.dumps(talk, ensure_ascii=False), pack) == []


def test_referee_order_of_rules():
    _, x, team = crew()
    assert T.referee(team, x, alerts=["處置中"])["level"] == "先排除"
    lose = dict(x, q=dict(x["q"], ttm_eps=-1.0))
    assert T.referee(team, lose)["level"] == "先排除"
    under = dict(x, close=90.0, ma20=100.0)
    r = T.referee(team, under)
    assert r["level"] == "先觀察" and any("月線" in w for w in r["why"])
    assert T.referee(team, dict(x, close=None))["level"] == "先觀察"
    assert "落後" in " ".join(T.referee(team, x, late=3)["why"])
    empty = T.analysts(J.new_stock("2330", "台積電"), None, C.facts(J.new_stock("2330", "台積電"), None, TODAY))
    assert T.referee(empty, C.facts(J.new_stock("2330", "台積電"), None, TODAY))["level"] == "資料不足"


def test_core_does_not_touch_the_network_or_a_model():
    used = {n.module or "" if isinstance(n, ast.ImportFrom) else a.name for n in ast.walk(ast.parse((ROOT / "desk_ui/team.py").read_text(encoding="utf-8"))) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
    assert not used & {"requests", "urllib", "gemini_client", "yfinance", "streamlit"}


# ---------------------------------------------------------------- 追蹤與技能
def test_state_from_browser_is_checked():
    good = dict(app=T.APP, skills=[dict(name="a", q="ROE 10 以上"), dict(name="", q="x"), 5], track=[dict(code="2330", day="2026-12-24", px=2120, bench=89.25), dict(code="2330", day="2026-12-24", px=1, bench=1), dict(code="<b>", day="2026-12-24", px=1, bench=1), dict(code="2317", day="昨天", px=1, bench=1), dict(code="2317", day="2026-12-24", px=float("nan"), bench=1)])
    s = T.clean_state(json.dumps(good))
    assert len(s["skills"]) == 1 and [t["code"] for t in s["track"]] == ["2330"]
    for bad in ("{", "[]", '{"app":"x"}', b"\xff" * 9, b"1" * 70000):
        with pytest.raises(ValueError):
            T.clean_state(bad)


def test_results_against_benchmark_by_hand():
    tr = [dict(code="2330", day="2026-12-24", px=100.0, bench=50.0, why=""), dict(code="9999", day="2026-12-24", px=1.0, bench=1.0, why="")]
    rows = {"2330": dict(name="台積電", px=110.0, px_day="2026-12-28"), "0050": dict(px=52.0, px_day="2026-12-28")}
    a, b = T.results(tr, rows)
    assert (round(a["ret"], 6), round(a["bench_ret"], 6), b["state"], b["ret"]) == (10.0, 4.0, "na", None)
    assert T.results(tr, {**rows, "2330": dict(rows["2330"], px_day="2026-12-24"), "0050": dict(px=50.0, px_day="2026-12-24")})[0]["state"] == "new"
    assert T.results(tr, {**rows, "0050": dict(px=52.0, px_day="2026-12-24")})[0]["state"] == "na"      # 日期不同不可比較


# ---------------------------------------------------------------- 畫面
def idx():
    d = make_index()
    for r in d["rows"].values():
        r.update(px=100.0, px_day="2026-12-24")
    d["rows"]["2330"] = dict(next(r for r in d["rows"].values() if not r["etf"]), name="台積電")
    d["rows"]["0050"] = dict(name="元大台灣50", group="🏛️核心權值", etf=True, px=90.0, px_day="2026-12-24")
    return d


def page(monkeypatch, step=0, index=True, key="", theme="極淨白", **state):
    monkeypatch.setattr(G.cp, "load_index", idx if index else (lambda: 1 / 0))
    monkeypatch.setattr(G.cp, "load_stock", lambda c: {**stock(), "code": c})
    monkeypatch.setattr(G.cp, "price_pack", lambda c: price())
    monkeypatch.setattr(G.cp, "lag", lambda *a: 0)
    at = AppTest.from_string(f"from desk_ui import team_page as g\ng.render(key_fn=lambda: {key!r}, news_fn=lambda q: [dict(title='<img src=x>', link='javascript:1', source='s')], on_diag=lambda c: None)", default_timeout=40)
    at.session_state["user_data"] = {"ui_theme": theme}
    at.session_state["team_step"] = G.STEPS[step]
    for k, v in state.items():
        at.session_state[k] = v
    return at.run()


def text(at):
    return "\n".join(str(e.value) for k in (at.markdown, at.caption, at.info, at.warning) for e in k)


def test_screen_then_study(monkeypatch):
    at = page(monkeypatch, team_q="毛利率 30% 以上，營收成長 10% 以上，很有前途")
    t = text(at)
    assert not at.exception and "毛利率 30%以上" in t and "沒有拿來篩選" in t and "很有前途" in t and "不是全市場" in t
    at.button(key="team_go").click().run()
    assert not at.exception and at.session_state["team_step"] == G.STEPS[1] and "風險管理員排的研究順序" in text(at)


@pytest.mark.parametrize("theme", ["極淨白", "深空曜石"])
def test_study_page(monkeypatch, theme):
    at = page(monkeypatch, 1, theme=theme)
    t = text(at)
    assert not at.exception and "反方質疑" in t and "不是買賣建議" in t and "主結論為準" in t
    assert "<img" not in t and "&lt;img" in t and "javascript:" not in t
    assert "team_ai_run" not in [b.key for b in at.button]                        # 沒有金鑰就沒有呼叫鈕


def test_follow_save_and_backup(monkeypatch):
    at = page(monkeypatch, 1)
    at.button(key="team_track").click().run()
    d = at.session_state["mqd_team"]
    assert [t["code"] for t in d["track"]] == ["2330"] and json.loads(at.session_state["mqd_store_cmd"]["team_json"]) == d
    at = page(monkeypatch, 2, mqd_team=d)
    assert not at.exception and "還沒有新收盤" in text(at)


def test_ai_reply_is_checked(monkeypatch):
    import ai_research_agents as hub
    seen = {}
    monkeypatch.setattr(hub, "ask_gemini", lambda k, m, s, p: seen.update(s=s, p=p) or ("m", "目標價 987654 元，建議放空"))
    at = page(monkeypatch, 1, key="k")
    at.button(key="team_ai_run").click().run()
    t = text(at)
    assert "987654" in t and "請勿採用" in t and "不符合本站規則" in t and "不得推翻「規則結論」" in seen["s"] and '"k"' not in seen["p"]


def test_no_data_says_so(monkeypatch):
    at = page(monkeypatch, 0, index=False)
    assert not at.exception and T.NA in text(at)


def test_restore_once_and_ignores_garbage(monkeypatch):
    s = {}
    monkeypatch.setattr(G.st, "session_state", s)
    G.restore({"team": "{壞"})
    assert G.KEY not in s
    s.clear()
    G.restore({"team": json.dumps(dict(app=T.APP, skills=[dict(name="a", q="b")]))})
    assert s[G.KEY]["skills"]
