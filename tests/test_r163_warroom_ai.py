"""R16.3：戰報串接修正、AI 解讀與同步工具。離線；只用合成資料與暫存目錄。"""
from __future__ import annotations

import importlib.util
import re
import shutil
from datetime import datetime
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import daily_warroom_report as W
import market_live as M
from desk_ui import warroom_ai as A
from tests.test_live_v1196 import _bundle

ROOT = Path(__file__).resolve().parents[1]
T = W.TAIPEI_TZ


def load_sync():
    spec = importlib.util.spec_from_file_location("sync_tool", ROOT / "tools/sync.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---- 串接
CSV = 'Date,"1 Mo","2 Yr","10 Yr"\n12/24/2026,4.35,4.85,5.04\n12/23/2026,4.35,4.86,5.03\n'


def test_two_year_yield_from_the_official_file():
    d = datetime(2026, 12, 26).date()
    got = W.parse_treasury_2y(CSV, d)
    assert got["ok"] and got["price"] == 4.85 and got["prev"] == 4.86 and got["last_date"] == "2026-12-24"
    assert not W.parse_treasury_2y(CSV, datetime(2027, 1, 20).date())["ok"]        # 太舊
    assert not W.parse_treasury_2y(CSV, datetime(2026, 12, 1).date())["ok"]        # 未來日期
    for bad in ("", "<html>", 'Date,"2 Yr"\n12/24/2026,N/A\n12/23/2026,4.8\n'):
        assert not W.parse_treasury_2y(bad, d)["ok"]


@pytest.mark.parametrize("now,ok", [
    ((2026, 12, 26, 10, 0), True),        # 週六，12/25 休市
    ((2026, 12, 28, 8, 30), True),        # 週一盤前
    ((2026, 12, 28, 9, 1), False),        # 已開盤卻還是前一日
    ((2026, 12, 28, 15, 0), False),       # 收盤後沒有更新
    ((2026, 12, 29, 8, 0), False)])       # 中間缺了 12/28
def test_last_close_is_the_base_only_before_the_next_open(now, ok):
    idx = dict(status="前次收盤", day="2026-12-24")
    assert W.next_session_base(idx, datetime(*now, tzinfo=T)) is ok
    assert not W.next_session_base({**idx, "status": "歷史"}, datetime(*now, tzinfo=T)) and not W.next_session_base(None, datetime(*now, tzinfo=T))


def test_light_says_which_rule_fired():
    assert W.light_reason(14.8, 7430, 161.81) == "美元兌日圓 161.81 達 160 警戒線"
    assert "VIX 26.00 達 25 以上" in W.light_reason(26, 6900, 150) and "跌破 7,000" in W.light_reason(26, 6900, 150)
    assert W.light_reason(14, 7400, 150) == "" == W.light_reason(None, None, None)


def bundle(**extra):
    q = {k: dict(ok=True, price=100.5 + i, pct=.5, last_date="2026-12-24") for i, k in enumerate(("TSM", "SOX", "NQ", "SPX", "VIX", "JPY"))}
    rows = [dict(code=str(2300 + i), name=f"測試{i}", ok=True, close=50.0 + i, chg_pct=float(i - 3), above_ma20=i > 2) for i in range(8)]
    return {**_bundle(rows), "us_quotes": q, "lead_bias_pct": .5, **extra}


BUILT = dict(target_wd_str="週一(12/28)", light_tag="🟡 黃燈", light_reason="測試", cash_band="30%～35%", model_ready=True, tw_base=38040.02, open_up_prob=65, close_up_prob=58,
             dl_index=dict(levels=dict(R1=38350.27, S1=37595.12), rates=dict(R1=37.0, S1=53.0)), ai_picks=[])


def test_facts_mark_every_gap():
    f = A.facts(bundle(), BUILT, None)
    assert f["跨市報價"]["美債2年期(%)"] == A.NA and "美債2年期(%)" in f["資料缺口"] and "加權指數" in f["資料缺口"]
    assert f["大盤參考價位"]["上檔R1"] == {"點位": 38350.27, "過去60日碰到%": 37}
    assert f["自選清單"] == {"有資料檔數": 8, "上漲": 4, "下跌": 3, "站上月線": 5, "跌破月線": 3} and f["漲幅前五"][0]["代號"] == "2307"
    off = A.facts(bundle(), {**BUILT, "model_ready": False}, None)
    assert off["規則估算（未經回測）"] == A.NA and "大盤開盤與收盤機率" in off["資料缺口"]


def test_review_catches_invented_numbers_and_bad_words():
    f = A.facts(bundle(), BUILT, None)
    assert A.review("1. 上檔 R1 38,350.27，碰到 37%；12/28 09:00 前先觀察。不做空、不當沖。測試7（2307）漲 4%。", f) == []
    bad = A.review("目標看 39,999 點，跌破 37,000 可以放空。", f)
    assert "39,999" in bad[0] and "37,000" in bad[0] and "放空" in bad[1]
    assert "38,350.27" not in bad[0]


def test_same_rules_inside_and_outside():
    import gemini_client
    text = A.pack_text(A.facts(bundle(), BUILT, None))
    assert gemini_client.COMPLIANCE_RULE in text and A.SYSTEM in text and "金鑰" not in text
    src = (ROOT / "desk_ui/warroom_ai.py").read_text(encoding="utf8")
    assert "hub.ask_gemini(" in src and "requests" not in src and "st.secrets" not in src


def page(key, reply):
    def app():
        import streamlit as st
        import ai_research_agents as hub
        import gemini_client
        from desk_ui import warroom_ai
        from tests import test_r163_warroom_ai as me
        calls = st.session_state.setdefault("calls", [])

        def fake(k, model, system, prompt):
            calls.append((k, system, prompt))
            if st.session_state["reply"] is None:
                raise gemini_client.GeminiError("測試失敗")
            return "gemini-test", st.session_state["reply"]
        hub.ask_gemini = fake
        warroom_ai.render(me.bundle(), me.BUILT, None, lambda: st.session_state["k"])
    at = AppTest.from_function(app, default_timeout=20)
    at.session_state["k"], at.session_state["reply"] = key, reply
    return at


@pytest.fixture(autouse=True)
def keep_hub():
    import ai_research_agents as hub
    old = hub.ask_gemini
    yield
    hub.ask_gemini = old


def test_button_calls_once_and_shows_the_check():
    at = page("k-test", "上檔 R1 38,350.27 是參考。").run()
    assert not at.exception and at.session_state["calls"] == []            # 沒按就不呼叫
    at.button(key="wr_ai_run").click().run()
    assert len(at.session_state["calls"]) == 1 and at.session_state["calls"][0][1] == A.SYSTEM
    assert any("38,350.27" in m.value for m in at.markdown) and not at.warning
    at.run()
    assert len(at.session_state["calls"]) == 1                             # 自動更新不重複呼叫


def test_failure_and_missing_key_do_not_break_the_report():
    at = page("k-test", None).run()
    at.button(key="wr_ai_run").click().run()
    assert not at.exception and "暫時無法回應" in at.warning[0].value
    at = page("", "x").run()
    assert not at.exception and not at.button and "尚未設定" in at.info[0].value
    at.toggle(key="wr_ai_pack").set_value(True).run()
    assert "資料缺口" in at.code[0].value


# ---- 同步工具
@pytest.fixture
def copy(tmp_path):
    for d in ("desk_ui", "tests", "tools"):
        shutil.copytree(ROOT / d, tmp_path / d, ignore=shutil.ignore_patterns("__pycache__"))
    for f in [*ROOT.glob("*.py"), *ROOT.glob("*.md"), ROOT / "SHA256SUMS.txt", ROOT / "requirements.txt", ROOT / "pytest.ini"]:
        shutil.copy(f, tmp_path / f.name)
    for line in (ROOT / "SHA256SUMS.txt").read_text(encoding="utf8").splitlines():
        rel = line.split(maxsplit=1)[1].lstrip("*")
        if not (tmp_path / rel).exists():
            (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / rel, tmp_path / rel)
    return tmp_path


def test_repo_is_consistent_and_bump_keeps_it_so(copy):
    S = load_sync()
    assert S.problems() == []
    old = S.version(copy)
    new = f"R{int(old[1:].split('.')[0]) + 1}.0"
    S.bump(new, "測試", copy, "2026-12-31")
    assert S.problems(copy) == [] and S.version(copy) == new and f"V11.12.0 {new}" in (copy / "AGENTS.md").read_text(encoding="utf8")
    assert f"## V11.12.0 {old}（" in (copy / "CHANGELOG.md").read_text(encoding="utf8")      # 舊紀錄不動
    (copy / "extra.py").write_text("x=1")
    (copy / "desk_ui/policy.py").write_text("x=1")
    text = "\n".join(S.problems(copy))
    assert "20 支" in text and "policy.py 的檢查碼不符" in text
    for bad in ("R1.0", old, "16.9"):
        with pytest.raises(S.Stop):
            S.bump(bad, "x", copy)


def test_push_needs_approval_sync_and_a_new_version(monkeypatch):
    S = load_sync()
    ran = []
    monkeypatch.setattr(S, "git", lambda *a, **k: ran.append(a) or "")
    monkeypatch.setattr(S, "check", lambda: ran.append("check"))
    good = dict(local="R99.1", remote="R99.0", ahead=1, behind=0, dirty=[], last="")
    for approved, change in ((False, {}), (True, dict(behind=1)), (True, dict(dirty=["a"])), (True, dict(ahead=0)), (True, dict(remote="R99.1"))):
        monkeypatch.setattr(S, "state", lambda c=change: {**good, **c})
        with pytest.raises(S.Stop):
            S.push(approved)
    assert ran == []
    monkeypatch.setattr(S, "state", lambda: good)
    S.push(True)
    assert ran[0] == "check" and ran[-1] == ("push", "origin", "HEAD:main") and not any("force" in str(a) for a in ran)
    for name in (".env", "a/secrets.toml", "user_settings_x.json", "x.sqlite", ".env.local"):
        assert S.BANNED.search(name)
    assert not S.BANNED.search("app.py") and not S.BANNED.search("desk_ui/keys.py")


def test_agents_file_states_the_rules():
    text = (ROOT / "AGENTS.md").read_text(encoding="utf8")
    for w in ("tools/sync.py pull", "--user-approved", "★待核對", "不接券商", "強制推送", "2026-12-28"):
        assert w in text
    assert not re.search(r"AIza|/home/|C:\\\\", text)


@pytest.mark.parametrize("now,shown", [((2026, 12, 26, 10, 0), True), ((2026, 12, 28, 8, 30), True), ((2026, 12, 28, 9, 30), False)])
def test_report_keeps_the_outlook_before_the_open(monkeypatch, now, shown):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(*now, tzinfo=T)
    monkeypatch.setattr(W, "datetime", Clock)
    idx = dict(price=38040.02, pct=2.06, prev=37271.13, day="2026-12-24", time="13:33:00", status="前次收盤", usable=False, source="證交所")
    b = bundle(watchlist_67=[])
    b["us_quotes"]["US2Y"] = W.parse_treasury_2y(CSV, datetime(2026, 12, 26).date())
    built = W.build_warroom_report_parts(bundle=b, twse_dash={"market98": True, "index": idx, "fx": None})
    text = "\n".join(built["parts"])
    assert ("全 54 時段每 5 分鐘" in text) is shown and (built["tw_base"] > 0) is shown
    assert built["base_note"] == ("（12/24 收盤）" if shown else "")
    assert "2Y 4.85%（財政部 12/24）" in text and "條件相同的股票數字會一樣" in text
    assert all(len(p) <= 5000 for p in built["parts"])
    assert (A.facts(b, built, {"index": idx, "fx": None})["規則估算（未經回測）"] != A.NA) is shown


def test_files_are_identical_on_windows():
    """不讓 git 轉換換行；檔案本身也不可混入 CRLF，否則各工具的檢查碼會對不上。"""
    assert "\n* -text\n" in "\n" + (ROOT / ".gitattributes").read_text(encoding="utf8")
    for rel in ("AGENTS.md", "tools/sync.py", "app.py", "desk_ui/warroom_ai.py"):
        assert b"\r\n" not in (ROOT / rel).read_bytes()
    text = (ROOT / "AGENTS.md").read_text(encoding="utf8")
    assert all(w in text for w in ("Muse", "Antigravity", "Codex", "Claude", "同一時間只讓一個工具修改"))
