"""微台引擎離線驗算。只使用合成行情與暫存目錄。"""

import copy
import json
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from desk_ui import paper as P, paper_job as J
from test_r170_paper import NOW, book, flat, synth, ticks


START = "2026-12-28"
EMPTY = {"events": []}


def signal(close=30000, atr=100, *, buy=False, exit_all=False, reduce=False):
    return buy, exit_all, reduce, atr, close


def run(days, script, keys=("channel",), **kwargs):
    with patch.object(P, "signals", lambda f, k, p: script[k]):
        return P.simulate(P.frame(days), days[0][0], keys=keys, **kwargs)


def verify_account(days, expected, actual, factor=1, offset=0):
    """用有理數與移動平均成本獨立記帳。不讀引擎的現金、費率、均價或損益來推算下一筆。"""
    qty = 0
    total_cost = realized = Fraction(0)
    peak = cash = 1_500_000
    drawdown = paid = j = 0
    curve = []
    for day, (_, bars) in enumerate(days):
        while j < len(expected) and expected[j][0] // 54 == day:
            index, change, price = expected[j]
            commission = abs(change) * 20 * factor
            tax = abs(change) * round(Fraction(price, 5000)) * factor
            cash -= price * 10 * change + commission + tax
            paid += commission + tax
            realized -= commission + tax
            if change > 0:
                total_cost += price * change
            else:
                removed = total_cost * (-change) / qty
                realized += (-change * price - removed) * 10
                total_cost -= removed
            qty += change
            avg = total_cost / qty if qty else 0
            snap = actual["journal"][j]
            o = snap["order"]
            assert (o["at"], o["side"] * o["q"], o["px"]) == (index + offset, change, price)
            assert (o["commission"], o["tax"], o["fee"]) == (commission, tax, commission + tax)
            assert (snap["pos"], snap["cash"], snap["paid"]) == (qty, cash, paid)
            assert snap["avg"] == pytest.approx(float(avg))
            assert snap["realized"] == pytest.approx(float(realized), abs=1e-7)
            j += 1
        net = cash + bars[-1] * qty * 10
        curve.append(net)
        peak = max(peak, net)
        drawdown = max(drawdown, (peak - net) * 100 / peak)
    assert j == len(expected) == len(actual["journal"])
    assert curve == actual["equity"]
    assert (actual["pos"], actual["cash"], actual["paid"]) == (qty, cash, paid)
    assert actual["avg"] == pytest.approx(float(total_cost / qty) if qty else 0)
    stats = P.stats(actual)
    assert stats["pnl"] == curve[-1] - 1_500_000
    assert stats["mdd"] == pytest.approx(drawdown, abs=1e-9)


@pytest.mark.parametrize("scenario,factor,wait", [("base", 1, 1), ("cost_x2", 2, 1), ("delay_1", 1, 2)])
def test_independent_execution_and_ledger(scenario, factor, wait):
    # 逐根建立價格路徑，獨立從指令與開盤價推導成交。最後保留一口未平倉。
    days = flat(4, start=START)
    plan = [(0, 1), (5, 1), (10, 1), (18, -1), (58, -2), (60, 1), (113, -1), (165, 1)]
    prices = [30000, 30200, 30410, 30500, 30400, 30350, 30250, 30380]
    tape = [(i, px) for (i, _), px in zip(plan, prices)]
    for day, (_, bars) in enumerate(days):
        for slot in range(54):
            i = day * 54 + slot
            px = next(p for start, p in reversed(tape) if i >= start) + i % 3
            bars[4 * slot : 4 * slot + 4] = [px, px + 2, px - 2, px]
    steps, expected = {}, []
    for i, change in plan:
        close = days[i // 54][1][4 * (i % 54) + 3]
        steps[i] = signal(close, buy=change > 0, reduce=i == 18, exit_all=change < 0 and i != 18)
        d, slot = divmod(i + wait, 54)
        px = days[d][1][4 * slot] + (factor if change > 0 else -factor)
        expected.append((i + wait, change, px))
    result = run(days, {"channel": steps}, scenario=scenario)
    assert not result["issues"]
    verify_account(days, expected, result["accounts"]["channel"], factor)


def test_five_strategy_accounting_and_no_future_data():
    days = synth(65)
    f = P.frame(days)
    r = P.simulate(f, days[30][0])
    assert not r["issues"]
    for k, a in r["accounts"].items():
        trades = [(x["i"] - 30 * 54, x["side"] * x["q"], x["px"]) for x in P.fills(f, r) if x["k"] == k]
        assert trades
        verify_account(days[30:], trades, a, offset=30 * 54)
    # 在日內非整點切斷，後面的高低收不能影響已完成訊號。
    cut = 51 * 54 + 13
    other = copy.deepcopy(f)
    for name in "ohlc":
        other[name][cut:] += 5000
    for k in P.STRATEGIES:
        got = lambda src: {i: s for i, s in P.signals(src, k).items() if i < cut}
        assert got(other) == got(f)


def test_full_book_no_intrabar_lookahead_and_fixed_priority():
    script = {
        k: {
            0: signal(atr=10 if k == "ma10_100" else 100, buy=True),
            1: signal(30160),
            2: signal(30320),
            3: signal(30480),
        }
        for k in P.STRATEGIES
    }
    for low in (30470, 29980):
        days = flat(1, px=30480, start=START)
        days[0][1][:20] = (
            [30000] * 4
            + [30000, 30160, 30000, 30160]
            + [30160, 30320, 30160, 30320]
            + [30320, 30480, 30320, 30480]
            + [30480, 30480, low, 30480]
        )
        r = run(days, script, keys=list(reversed(P.STRATEGIES)))
        assert not r["issues"]
        assert [o["k"] for o in r["orders"] if o["at"] == 3] == ["ma20_60", "orb60"]
        assert sum(o["q"] for o in r["orders"] if o["at"] is not None and o["at"] < 4) == 10
        assert all(o["st"] == "擋下" for o in r["orders"] if o["k"] == "channel" and o["i"] in (2, 3))
        assert any(o["kind"] == "停損" for o in r["orders"]) == (low == 29980)


@pytest.mark.parametrize("capital,qty", [(300010, 0), (300035, 0), (300036, 1)])
def test_cost_paid_before_allowing_purchase(capital, qty):
    r = run(flat(1), {"channel": {0: signal(buy=True)}}, capital=capital)
    assert r["accounts"]["channel"]["pos"] == qty
    assert r["accounts"]["channel"]["cash"] >= 0


def test_stop_overrides_overnight_reduction_and_waits_for_feed():
    days = flat(2, start=START)
    days[0][1][4:] = [30000, 30160, 30000, 30160] + [30160] * 208
    days[1][1][:4] = [None] * 4
    script = {0: signal(buy=True), 1: signal(30160), 53: signal(30160, reduce=True), 60: signal(buy=True)}
    r = run(days, {"channel": script}, stopped={days[1][0]})
    assert not r["issues"] and not r["pending"] and r["accounts"]["channel"]["pos"] == 0
    assert [(o["q"], o["at"], o["why"]) for o in r["orders"] if o["at"] and o["at"] >= 54] == [(2, 55, "緊急停止")]
    assert r["orders"][2]["st"] == "取消"


def test_gap_through_stop_cancels_add_and_uses_open():
    days = flat(1)
    days[0][1][4:12] = [30000, 30200, 30000, 30200, 29000, 29100, 28900, 29000]
    r = run(days, {"channel": {0: signal(buy=True), 1: signal(30200)}})
    assert [(o["side"], o["px"]) for o in r["orders"] if o["st"] == "成交"] == [(1, 30001), (-1, 28999)]
    assert "開盤已碰到停損" in r["orders"][1]["why"]


def test_day_limit_uses_previous_close_including_cost_and_resets():
    # 第一天淨值 1,599,964，次日跌 79,990 尚未達標，跌 80,000 觸發。
    days = flat(3, px=32000, start=START)
    days[0][1] = [30000] * 4 + [30000, 40000, 30000, 40000] + [40000] * 208
    days[1][1][:4] = [32001] * 4
    script = {0: signal(buy=True, atr=20000), 58: signal(buy=True), 108: signal(buy=True)}
    r = run(days, {"channel": script})
    assert r["accounts"]["channel"]["equity"][0] == 1599964
    assert [(x["k"], x["i"]) for x in r["risk"]] == [("全部", 55), ("channel", 55)]
    assert [(o["at"], o["side"]) for o in r["orders"]] == [(1, 1), (56, -1), (109, 1)]


def test_delay_does_not_postpone_protection_or_create_short():
    days = flat(1)
    days[0][1][16:20] = [29000] * 4
    r = run(days, {"channel": {0: signal(buy=True), 3: signal(exit_all=True)}}, scenario="delay_1")
    assert not r["issues"] and not r["pending"]
    assert [(x["at"], x["side"]) for x in r["orders"] if x["st"] == "成交"] == [(2, 1), (4, -1)]
    assert r["orders"][1]["st"] == "取消"


@pytest.fixture(scope="module")
def sample():
    b = book(3)
    return b, J.build(b, EMPTY, NOW)


@pytest.mark.parametrize("damage", ["fee", "why", "k", "i", "missing", "duplicate", "truncated", "unknown", "type"])
def test_reconcile_and_recover_reject_bad_rows(damage):
    days = flat(1, start=START)
    r = run(days, {"channel": {0: signal(buy=True), 2: signal(exit_all=True)}})
    good = P.fills(P.frame(days), r)

    def damage_rows(rows):
        bad = copy.deepcopy(rows)
        if damage == "missing":
            bad.pop()
        elif damage == "duplicate":
            bad.append(bad[-1].copy())
        elif damage == "truncated":
            bad.clear()
        elif damage == "unknown":
            del bad[0]["side"]
        elif damage == "type":
            bad[0]["q"] = True
        else:
            bad[0][damage] = {"fee": 0, "why": "其他", "k": "orb60", "i": 900}[damage]
        return bad

    assert not r["issues"]
    assert P.reconcile(damage_rows(r["orders"]), r["accounts"])
    for before, after in [(damage_rows(good), good), (good, damage_rows(good))]:
        assert P.recover(before, after, published_days=[START], rerun_days=[START])


@pytest.mark.parametrize("field", ["pos", "avg", "cash", "paid", "order_count"])
def test_reconcile_sees_balance_change(field):
    r = run(flat(1), {"channel": {0: signal(buy=True)}})
    r["accounts"]["channel"][field] += 0.01
    assert P.reconcile(r["orders"], r["accounts"])


def test_recover_checks_even_zero_trade_days():
    days = [START, "2026-12-29", "2026-12-30"]
    assert not P.recover([], [], published_days=days[:2], rerun_days=days)
    for changed in (days[:2], days[::2], [*days[:2], "2026-12-31"], [days[0]] * 3):
        assert P.recover([], [], published_days=days, rerun_days=changed)


@pytest.mark.parametrize(
    "damage", ["last_fill", "all_fills", "duplicate", "fee", "drop_day", "replace_day", "drop_live", "unresolved"]
)
def test_do_not_extend_corrupted_ledger(sample, damage):
    b, previous = sample
    old = copy.deepcopy(previous)
    live = old["live"]
    if damage == "last_fill":
        live["fills"].pop()
    elif damage == "all_fills":
        live["fills"].clear()
    elif damage == "duplicate":
        live["fills"].append(live["fills"][-1])
    elif damage == "fee":
        live["fills"][0]["fee"] += 1
    elif damage == "drop_day":
        live["days"].pop()
    elif damage == "replace_day":
        live["days"][1] = "2026-12-31"
    elif damage == "drop_live":
        del old["live"]
    else:
        live["issues"].append("尚待核對")
    got = J._checked_book(b, EMPTY, old)
    assert got["issues"]
    if "live" in old:
        assert got["days"] == live["days"] and got["fills"] == live["fills"]


@pytest.mark.parametrize("damage", ["absent", "both", "missing_bar", "tmf"])
def test_calendar_and_bars_fail_closed(sample, damage):
    b = copy.deepcopy(sample[0])
    day = b["days"][-2][0]
    if damage in ("absent", "both"):
        b["days"].pop(-2)
    if damage in ("tmf", "both"):
        del b["tmf"][day]
    if damage == "missing_bar":
        b["days"][-2][1][:4] = [None] * 4
    book_before_gap, _ = J.live_book(b, EMPTY)
    assert book_before_gap["days"] == [START] and day in book_before_gap["issues"][0]
    frozen = J._checked_book(b, EMPTY, sample[1])
    assert frozen["issues"] and frozen["fills"] == sample[1]["live"]["fills"]


@pytest.mark.parametrize(
    "damage", ["short", "duplicate", "reversed", "mixed", "negative", "bool", "infinite", "low", "high", "fraction"]
)
def test_bad_ohlc_or_dates(damage):
    days = flat(2, start=START)
    if damage == "short":
        days[1][1].pop()
    elif damage == "duplicate":
        days[1][0] = START
    elif damage == "reversed":
        days.reverse()
    else:
        days[0][1][1] = {
            "mixed": None,
            "negative": -1,
            "bool": True,
            "infinite": float("inf"),
            "low": 30005,
            "high": 29999,
            "fraction": 30005.1,
        }[damage]
        if damage == "low":
            days[0][1][2] = 30001
    with pytest.raises(ValueError):
        P.clean_days(days)


def test_bad_close_tick_not_valid():
    data = ticks(START)
    data[-1]["TAIEX"] = float("inf")
    assert J.parse_day(data, START) is None
    data.append({"date": START + " 13:30:00", "TAIEX": 30500})
    assert J.parse_day(data, START)[-1] == 30500


def test_research_outputs_match_separate_runs(sample):
    b, result = sample
    json.dumps(result, allow_nan=False)
    assert set(result["stress"]) == {"cost_x2", "delay_1"}
    days = b["days"]
    for scenario, observed in result["stress"].items():
        r = P.simulate(P.frame(days), days[30][0], scenario=scenario)
        assert observed == {k: P.stats(a) for k, a in r["accounts"].items()}
    assert len(result["walk"]) == 5
    cursor = 30
    for w in result["walk"]:
        end = cursor + w["days"]
        assert (w["start"], w["end"]) == (days[cursor][0], days[end - 1][0])
        r = P.simulate(P.frame(days[:end]), days[cursor][0])
        assert w["ret"] == {k: P.stats(a)["ret"] for k, a in r["accounts"].items()}
        cursor = end
    assert cursor == len(days)
    assert any(v < 0 for w in result["walk"] for v in w["ret"].values())
    assert set(result["strategies"]) == set(P.STRATEGIES)
    assert result["live"] == J.live_book(b, EMPTY)[0]


def test_short_history_schema():
    b = dict(days=[], tmf={}, tries={}, schema=1)
    result = J.build(b, EMPTY, NOW)
    assert result["stress"] == {} and result["walk"] == [] and result["live"]["days"] == []


@pytest.mark.parametrize("action", ["run", "stop", "resume"])
def test_job_does_not_publish_or_resume_on_mismatch(tmp_path, sample, monkeypatch, action):
    b, previous = copy.deepcopy(sample)
    previous["live"]["fills"][0]["fee"] += 1
    control = {"events": [{"date": "2026-12-31", "action": "stop"}]} if action == "resume" else EMPTY
    files = {"bars.json": b, "latest.json": previous, "control.json": control}
    for name, data in files.items():
        (tmp_path / name).write_text(json.dumps(data), encoding="utf8")
    old = {k: (tmp_path / k).read_bytes() for k in files}
    monkeypatch.setattr(J, "refresh", lambda *args: [])
    monkeypatch.setattr(J, "datetime", SimpleNamespace(now=lambda tz: NOW))
    assert J.main(["--out", str(tmp_path), "--action", action]) != 0
    for name in files:
        if name == "control.json" and action == "stop":
            assert json.loads((tmp_path / name).read_bytes())["events"][-1]["action"] == "stop"
        else:
            assert (tmp_path / name).read_bytes() == old[name]


def test_missing_book_does_not_bootstrap(tmp_path):
    (tmp_path / "control.json").write_text(json.dumps(EMPTY), encoding="utf8")
    assert J.main(["--out", str(tmp_path)]) != 0
    assert not (tmp_path / "latest.json").exists()


def test_production_branch_and_inputs_locked():
    assert (P.LIVE_ENABLED, P.FROZEN, J.LIVE_START, J.LIVE_WARM) == (False, "2026-12-26", START, "2026-07-01")
    assert (P.FEE, P.SLIP, P.TAX, P.STOP_ATR, P.MAX_ALL, P.MAX_EACH, P.DAY_LOSS) == (20, 1, 0.00002, 2, 10, 3, 0.05)
    src = (Path(__file__).parents[1] / ".github/workflows/paper_sim.yml").read_text(encoding="utf8")
    assert "github.ref == 'refs/heads/main'" in src and "--orphan" not in src
    assert "inputs.action == 'stop'" in src and "git add -- control.json" in src
    assert "HEAD:paper-data" in src and "HEAD:main" not in src


def test_publish_success_then_missing_new_day(tmp_path, sample, monkeypatch):
    b, previous = sample
    for name, data in (("control", EMPTY), ("latest", previous), ("bars", b)):
        (tmp_path / f"{name}.json").write_text(json.dumps(data), encoding="utf8")
    monkeypatch.setattr(J, "refresh", lambda *args: [])
    monkeypatch.setattr(J, "datetime", SimpleNamespace(now=lambda tz: NOW.replace(day=30)))
    assert J.main(["--out", str(tmp_path)]) == 0
    path = tmp_path / "latest.json"
    published = path.read_bytes()
    new = json.loads(published)
    assert new["live"] == previous["live"] and new["stress"] and len(new["walk"]) == 5
    monkeypatch.setattr(J, "datetime", SimpleNamespace(now=lambda tz: NOW.replace(day=31)))
    assert J.main(["--out", str(tmp_path)]) != 0
    assert path.read_bytes() == published


def test_warmup_day_missing_from_both_sources(sample):
    b, previous = copy.deepcopy(sample)
    day = b["days"].pop(53)[0]
    del b["tmf"][day]
    got = J._checked_book(b, EMPTY, previous)
    assert got["issues"] and got["fills"] == previous["live"]["fills"]


def test_same_bar_entry_and_stop_in_order():
    days = flat(1)
    days[0][1][4:8] = [30000, 30100, 29700, 30000]
    r = run(days, {"channel": {0: signal(buy=True)}})
    assert not r["issues"]
    assert [(x["i"], x["side"], x["px"]) for x in P.fills(P.frame(days), r)] == [(1, 1, 30001), (1, -1, 29800)]
    assert r["accounts"]["channel"]["trips"][0]["pnl"] == -2062


def test_incomplete_group_does_not_trigger_add():
    days = flat(4)
    days[-1][1][:4] = [None] * 4
    days[-1][1][20:24] = [30150] * 4
    sig = P.signals(P.frame(days), "channel")
    assert sig[3 * 54 + 5][:4] == (False, False, False, 0.0)


def test_delay_overnight_cancels_if_quote_missing():
    days = flat(2)
    script = {"channel": {53: signal(buy=True)}}
    r = run(days, script, scenario="delay_1")
    assert r["orders"][0]["at"] == 55
    days[1][1][:4] = [None] * 4
    r = run(days, script, scenario="delay_1")
    assert r["orders"][0]["st"] == "取消" and r["accounts"]["channel"]["pos"] == 0
