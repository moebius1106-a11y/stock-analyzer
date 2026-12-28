"""R17.0：微台自動交易模擬的每日排程（GitHub Actions）。只讀公開資料、只寫 paper-data 分支；不讀金鑰、不送委託。

行情存進 bars.json 後就不再改動，模擬帳戶每次都從同一份行情重跑，再和已公布的成交逐筆核對。
"""
from __future__ import annotations

import argparse
import json
import math
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from desk_ui import paper as P
from desk_ui.classic_job import apply_action, read_control

REFRESH_REVISION = "11120-r177"
SCHEMA = 1
TAIPEI = timezone(timedelta(hours=8))
FIRST = "2024-07-29"            # 微型臺指上市日
LIVE_START = "2026-12-28"       # 模擬帳戶起算日，固定不動
LIVE_WARM = "2026-07-01"        # 模擬帳戶的指標從這天開始暖身；固定，補歷史資料不會改變結果
WARM_DAYS = 30
API = "https://api.finmindtrade.com/api/v4/data?dataset={k}&start_date={s}"


def _get(url):
    from desk_ui.chips_job import _get as get
    return get(url)


def rows(j) -> list[dict]:
    if j.get("status") != 200 or not isinstance(j.get("data"), list):
        raise ConnectionError(str(j.get("msg"))[:80])
    return j["data"]


def parse_day(data: list[dict], day: str) -> list | None:
    """5 秒指數 → 54 根 5 分 K（整數點）。09:00:00 是前一日收盤，不列入；資料不完整回 None。"""
    box = [[] for _ in range(P.BARS)]
    seen = set()
    for r in data:
        d, _, t = str(r.get("date")).partition(" ")
        if d != day or t in seen:
            continue
        try:
            h, m, s = map(int, t.split(":"))
        except ValueError:
            continue
        if t != f"{h:02d}:{m:02d}:{s:02d}" or not (0 <= m < 60 and 0 <= s < 60):
            continue
        sec = h * 3600 + m * 60 + s - 32400
        v = r.get("TAIEX")
        if 0 < sec <= 16200 and isinstance(v, (int, float)) and math.isfinite(v) and v > 1000:
            seen.add(t)
            box[min((sec - 1) // 300, P.BARS - 1)].append((sec, float(v)))
    if "13:30:00" not in seen or sum(len(b) >= 40 for b in box) < P.BARS - 4:
        return None
    out = []
    for b in box:
        if len(b) < 40:                     # 這 5 分鐘缺太多，整根當作斷線
            out += [None] * 4
            continue
        v = [round(x) for _, x in sorted(b)]
        out += [v[0], max(v), min(v), v[-1]]
    return out


def parse_tmf(data: list[dict]) -> dict:
    """{日期: [近月契約, 日盤收盤]}；取一般交易時段成交量最大的月契約。"""
    best = {}
    for r in data:
        c = str(r.get("contract_date"))
        if r.get("futures_id") == "TMF" and r.get("trading_session") == "position" and len(c) == 6 and c.isdigit() and (r.get("close") or 0) > 0:
            d, vol = r["date"], r.get("volume") or 0
            if d not in best or vol > best[d][2]:
                best[d] = [c, r["close"], vol]
    return {d: v[:2] for d, v in best.items()}


def read_bars(path) -> dict:
    p = Path(path)
    if not p.exists():
        return dict(schema=SCHEMA, days=[], tmf={}, tries={}, closed=[])
    b = json.loads(p.read_text(encoding="utf-8"))
    if b["schema"] != SCHEMA:
        raise ValueError("schema")
    b["days"] = P.clean_days(b["days"])
    b.setdefault("closed", [])
    return b


def refresh(b: dict, now: datetime, minutes: float, get=_get, sleep=time.sleep) -> list[str]:
    """先補最新的日子，再往前補歷史。"""
    stop, notes = time.monotonic() + minutes * 60, []
    have = max(b["tmf"], default=FIRST)
    s = date.fromisoformat(have) - timedelta(days=7 if b["tmf"] else 0)
    while s <= now.date():
        e = min(s + timedelta(days=120), now.date())
        try:
            b["tmf"].update({d: v for d, v in parse_tmf(rows(get(API.format(k="TaiwanFuturesDaily", s=s) + f"&data_id=TMF&end_date={e}"))).items() if d not in b["tmf"]})
        except Exception as x:
            notes.append(f"微台日線 {s}：{type(x).__name__}")
            break
        s = e + timedelta(days=1)
    _confirm_closed(b, get, notes)
    done = {d for d, _ in b["days"]}
    fails = 0
    for d in sorted((d for d in b["tmf"] if d not in done and (d >= LIVE_WARM or b["tries"].get(d, 0) < 6)), reverse=True):
        if time.monotonic() > stop:
            notes.append("時間到，剩下的下次再補")
            break
        try:
            v = parse_day(rows(get(API.format(k="TaiwanVariousIndicators5Seconds", s=d))), d)
            fails = 0
        except Exception as x:
            fails += 1
            notes.append(f"{d}：{type(x).__name__} {str(x)[:60]}")
            if fails >= 3:
                break
            sleep(2)
            continue
        if v is None or None in v:
            b["tries"][d] = b["tries"].get(d, 0) + 1
        else:
            b["days"].append([d, v])
            b["tries"].pop(d, None)
        sleep(.2)
    b["days"].sort()
    P.clean_days(b["days"])
    return notes


def _calendar_days(last: str) -> list[str]:
    from stock_analysis_v117 import TW_CALENDAR_YEARS, _is_tw_trading_day
    out, cur = [], date.fromisoformat(LIVE_START)
    while cur.isoformat() <= last and cur.year in TW_CALENDAR_YEARS:
        if _is_tw_trading_day(cur):
            out.append(cur.isoformat())
        cur += timedelta(days=1)
    return out


def _confirm_closed(b: dict, get, notes: list) -> None:
    """臨時休市：微台日線已有更晚的日期、卻沒有這一天，且 5 秒檔也明確回覆沒有資料，才認定休市。"""
    for d in _calendar_days(max(b["tmf"], default="")):
        if d in b["tmf"] or d in b["closed"]:
            continue
        try:
            if rows(get(API.format(k="TaiwanVariousIndicators5Seconds", s=d) + f"&end_date={d}")):
                notes.append(f"{d}：只有一個來源有資料，維持停下")
            else:
                b["closed"].append(d)
                notes.append(f"{d}：兩個來源都沒有資料，認定臨時休市")
        except Exception as x:
            notes.append(f"{d} 休市確認：{type(x).__name__}")


def history(b: dict) -> list:
    """回測只用最新一段連續且完整的行情；中間缺日就停在缺口之後，不跨過缺口計算。"""
    have, out = dict(b["days"]), []
    for d in sorted(set(b["tmf"]) | set(have), reverse=True):
        if d not in have or d not in b["tmf"] or None in have[d]:
            break
        out.append([d, have[d]])
    return out[::-1]


def _missing_days(b: dict, through: str = "") -> list[str]:
    """微台日線為主，起算後再用站內行事曆交叉檢查兩份資料同時缺日。"""
    have = {d for d, _ in b["days"]}
    expected = {d for d in b["tmf"] if d >= LIVE_WARM}
    last = max(expected | have | {through})
    expected |= set(_calendar_days(last)) - set(b.get("closed", []))
    # 中斷的暫估行情可在記憶體演練，正式資料必須整天完整才可公布。
    invalid = {d for d, v in b["days"] if d >= LIVE_WARM and (None in v or d not in b["tmf"])}
    return sorted((expected - have) | invalid)


def live_days(b: dict, *, missing=None) -> list:
    """暖身或帳戶行情缺日就停在缺口前。更早的待補歷史不影響模擬帳戶。"""
    if missing is None:
        missing = _missing_days(b)
    hole = missing[0] if missing else "9999"
    return [x for x in b["days"] if LIVE_WARM <= x[0] < hole]


def stop_days(control: dict, days: list[str]) -> set:
    out, on, ev = set(), False, sorted(control["events"], key=lambda e: e["date"])
    for d in days:
        while ev and ev[0]["date"] < d:           # 停止從下一個交易日開盤起生效
            on = ev.pop(0)["action"] == "stop"
        if on:
            out.add(d)
    return out


def basis(b: dict) -> dict:
    """加權指數和微台近月收盤差多少點：說明用指數代替的誤差。"""
    c = {d: v[-1] for d, v in b["days"] if v[-1] is not None}
    gap = [(d, t[1] - c[d]) for d, t in sorted(b["tmf"].items()) if d in c]
    if not gap:
        return dict(n=0)
    a = sorted(abs(g) for _, g in gap)
    return dict(n=len(a), last_day=gap[-1][0], last=round(gap[-1][1]), avg=round(sum(a) / len(a)), p95=round(a[int(len(a) * .95) - 1 if len(a) > 1 else 0]))


def live_book(b: dict, control: dict) -> tuple[dict, dict | None]:
    P.clean_days(b["days"])
    missing = _missing_days(b)
    days = live_days(b, missing=missing)
    issues = [f"{missing[0]} 行情缺漏，已停止推進帳本"] if missing else []
    use = [d for d, _ in days if d >= LIVE_START]
    if not use:
        return dict(days=[], fills=[], issues=issues), None
    f = P.frame(days)
    r = P.simulate(f, LIVE_START, stopped=stop_days(control, use))
    return dict(days=r["days"], fills=P.fills(f, r), issues=issues + r["issues"]), r


def _validation(days, f, out):
    """同一窗口做成本與延遲壓測。分段從空手起算，指標只暖身至該段，不挑選策略。"""
    start = days[WARM_DAYS][0]
    for scenario in ("cost_x2", "delay_1"):
        r = P.simulate(f, start, scenario=scenario)
        out["issues"].extend(r["issues"])
        out["stress"][scenario] = {k: P.stats(a) for k, a in r["accounts"].items()}

    n = len(days) - WARM_DAYS
    for i in range(5):
        lo, hi = WARM_DAYS + i * n // 5, WARM_DAYS + (i + 1) * n // 5
        r = P.simulate(P.frame(days[:hi]), days[lo][0])
        out["issues"].extend(r["issues"])
        out["walk"].append(dict(start=days[lo][0], end=days[hi - 1][0], days=hi - lo,
                                ret={k: P.stats(a)["ret"] for k, a in r["accounts"].items()}))


def _checked_book(b, control, old):
    book, _ = live_book(b, control)
    if old is None:
        return book
    before = old.get("live") if isinstance(old, dict) else None
    if not isinstance(before, dict) or not all(isinstance(before.get(k), list) for k in ("days", "fills", "issues")):
        return dict(days=[], fills=[], issues=["缺少已公布帳本，禁止重新起算"])
    bad = [*before["issues"], *book["issues"]]
    bad.extend(P.recover(before["fills"], book["fills"], published_days=before["days"], rerun_days=book["days"]))
    if old.get("live_start", LIVE_START) != LIVE_START or old.get("frozen", P.FROZEN) != P.FROZEN:
        bad.append("模擬起點或規則定案日變更")
    if old.get("last") and old["last"] >= LIVE_START and before["days"][-1:] != [old["last"]]:
        bad.append("公布日與帳本最後交易日不符")
    dates = {d for d, _ in b["days"]}
    if not dates.issuperset(old.get("curve_days", [])) or (old.get("first") and old["first"] not in dates):
        bad.append("已公布的行情日期缺漏")
    if old.get("curve_days") and [d for d in old["curve_days"] if d >= LIVE_START] != before["days"]:
        bad.append("已公布的曲線與帳本日期不符")
    if bad:
        return dict(before, issues=bad)
    return book


def build(b: dict, control: dict, now: datetime, old: dict | None = None) -> dict:
    book = _checked_book(b, control, old)
    out = dict(schema=SCHEMA, generated_at=now.isoformat(timespec="seconds"), live_start=LIVE_START, frozen=P.FROZEN, count=len(b["days"]), wanted=len(b["tmf"]),
               first=b["days"][0][0] if b["days"] else None, last=b["days"][-1][0] if b["days"] else None, basis=basis(b),
               control=dict(stopped=bool(control["events"]) and control["events"][-1]["action"] == "stop"), live=book, strategies={}, bench=None, stress={}, walk=[])
    use = history(b)
    out["history"] = dict(used=len(use), start=use[0][0] if use else None, waiting=len(set(b["tmf"]) - {d for d, _ in use}))
    if len(use) > WARM_DAYS + 20:
        f = P.frame(use)
        full = P.simulate(f, use[WARM_DAYS][0])
        bench = P.hold(f, full["days"])
        clean = 0 if book["issues"] else len(book["days"])
        out["bench"], out["window"], out["risk"] = bench, [full["days"][0], full["days"][-1], len(full["days"])], len(full["risk"])
        out["blocked"] = sum(o["st"] == "擋下" for o in full["orders"])
        out["issues"] = full["issues"]
        for k, a in full["accounts"].items():
            st, sg = P.stats(a), P.segments(a, full["days"])
            out["strategies"][k] = dict(stats=st, segments=sg, gates=P.gates(st, sg, bench, len(book["days"]), clean), curve=[round(e) for e in a["equity"]])
        out["curve_days"] = full["days"]
        _validation(use, f, out)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--action", default="run", choices=["run", "stop", "resume"])
    ap.add_argument("--minutes", type=float, default=14)
    a = ap.parse_args(argv)
    out, now = Path(a.out), datetime.now(TAIPEI)
    # 正式排程只續接既有分支，缺檔不能視為首次開帳。
    if not (out / "control.json").is_file():
        print("缺少停止紀錄，停止更新")
        return 1
    previous = read_control(out / "control.json")
    today = now.date().isoformat()

    def dump(name, x):
        tmp = out / (name + ".tmp")
        tmp.write_text(json.dumps(x, ensure_ascii=False, allow_nan=False, separators=(",", ":")), encoding="utf-8")
        tmp.replace(out / name)

    closed: list = []

    def finish(state, reason=""):
        """不論成敗都留下狀態，網站才分得出「正常」「等資料」「異常」。"""
        try:
            last = json.loads((out / "latest.json").read_text(encoding="utf-8"))["live"]["days"][-1:]
        except Exception:
            last = []
        dump("status.json", dict(at=now.isoformat(timespec="seconds"), state=state, reason=reason, ledger_day=last[0] if last else None, closed=closed))
        if reason:
            print(reason)
        return 0 if state == "ok" else 1

    if previous.get("broken") and a.action != "stop":
        return finish("error", "停止紀錄無法讀取，維持停止，需人工確認")
    # 紀錄損壞時仍要能停；重建成「從起算日就停止」最安全，恢復須人工處理。
    control = apply_action(previous, a.action, today)
    if a.action == "stop":
        dump("control.json", dict(events=control["events"]))
    if not all((out / name).is_file() for name in ("latest.json", "bars.json")):
        return finish("error", "缺少既有帳本或行情，停止更新")
    old = json.loads((out / "latest.json").read_text(encoding="utf-8"))
    if not isinstance(old, dict) or old.get("schema") != SCHEMA:
        return finish("error", "帳本格式異常，停止更新")
    b = read_bars(out / "bars.json")
    for line in refresh(b, now, a.minutes):
        print(line)
    closed += b["closed"]
    # 收盤後應有的最後一天若兩個來源都沒回傳，也不能宣告對帳成功。
    through = now.date() if (now.hour, now.minute) >= (13, 30) else now.date() - timedelta(days=1)
    missing = _missing_days(b, through.isoformat())
    if missing:
        # 帳本不動；缺口以前、已通過檢查的行情與重試次數先保存，下次才不用從頭再補。
        hole = missing[0]
        ledger = _checked_book(dict(b, days=[x for x in b["days"] if x[0] < hole], tmf={d: v for d, v in b["tmf"].items() if d < hole}), control, old)
        if ledger["issues"]:
            return finish("error", f"對帳異常，保留原帳本：{ledger['issues'][0]}")
        dump("bars.json", dict(b, days=[x for x in b["days"] if x[0] < hole]))
        if a.action == "resume":
            dump("control.json", control)
        wait = missing == [through.isoformat()]
        return finish("waiting" if wait else "error", f"{hole} 行情{'尚未公布，等下次更新' if wait else '缺漏，保留原帳本並停止推進'}")
    res = build(b, control, now, old)
    if res["live"]["issues"] or res.get("issues"):
        return finish("error", f"行情或對帳異常，保留原帳本：{(res['live']['issues'] or res['issues'])[0]}")
    dump("bars.json", b)
    dump("latest.json", res)
    if a.action == "resume":
        dump("control.json", control)
    finish("ok")
    print(f"行情 {res['count']}／{res['wanted']} 天，{res['first']}～{res['last']}；模擬帳戶 {len(res['live']['days'])} 天、成交 {len(res['live']['fills'])} 筆；對帳 {res['live']['issues'] or '無誤'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
