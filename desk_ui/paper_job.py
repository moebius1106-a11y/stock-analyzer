"""R17.0：微台自動交易模擬的每日排程（GitHub Actions）。只讀公開資料、只寫 paper-data 分支；不讀金鑰、不送委託。

行情存進 bars.json 後就不再改動，模擬帳戶每次都從同一份行情重跑，再和已公布的成交逐筆核對。
"""
from __future__ import annotations

import argparse
import json
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from desk_ui import paper as P
from desk_ui.classic_job import apply_action, read_control

REFRESH_REVISION = "11120-r170"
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
        seen.add(t)
        h, m, s = map(int, t.split(":"))
        sec = h * 3600 + m * 60 + s - 32400
        v = r.get("TAIEX")
        if 0 < sec <= 16200 and isinstance(v, (int, float)) and v > 1000:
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
        return dict(schema=SCHEMA, days=[], tmf={}, tries={})
    b = json.loads(p.read_text(encoding="utf-8"))
    if b["schema"] != SCHEMA:
        raise ValueError("schema")
    b["days"] = P.clean_days(b["days"])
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
    done = {d for d, _ in b["days"]}
    fails = 0
    for d in sorted((d for d in b["tmf"] if d not in done and b["tries"].get(d, 0) < 6), reverse=True):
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
        if v is None:
            b["tries"][d] = b["tries"].get(d, 0) + 1
        else:
            b["days"].append([d, v])
            b["tries"].pop(d, None)
        sleep(.2)
    b["days"].sort()
    P.clean_days(b["days"])
    return notes


def live_days(b: dict) -> list:
    """模擬帳戶只用連續的日子：中間缺一天就停在缺口前，等補到再往下走。"""
    have = {d for d, _ in b["days"]}
    hole = min((d for d in b["tmf"] if d >= LIVE_WARM and d not in have), default="9999")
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
    days = live_days(b)
    use = [d for d, _ in days if d >= LIVE_START]
    if not use:
        return dict(days=[], fills=[], issues=[]), None
    f = P.frame(days)
    r = P.simulate(f, LIVE_START, stopped=stop_days(control, use))
    return dict(days=r["days"], fills=P.fills(f, r), issues=r["issues"]), r


def build(b: dict, control: dict, now: datetime, old: dict | None = None) -> dict:
    book, r = live_book(b, control)
    before = ((old or {}).get("live") or {})
    if before.get("fills"):
        bad = P.recover(before["fills"], book["fills"])
        if bad:                                   # 對不上：保留已公布的紀錄，停下來等人工檢查
            book = dict(before, issues=[*bad])
    if before.get("days") and len(before["days"]) > len(book["days"]):
        book = dict(before, issues=["重跑的天數比已公布的少"])
    out = dict(schema=SCHEMA, generated_at=now.isoformat(timespec="seconds"), live_start=LIVE_START, frozen=P.FROZEN, count=len(b["days"]), wanted=len(b["tmf"]),
               first=b["days"][0][0] if b["days"] else None, last=b["days"][-1][0] if b["days"] else None, basis=basis(b),
               control=dict(stopped=bool(control["events"]) and control["events"][-1]["action"] == "stop"), live=book, strategies={}, bench=None)
    if len(b["days"]) > WARM_DAYS + 20:
        f = P.frame(b["days"])
        full = P.simulate(f, b["days"][WARM_DAYS][0])
        bench = P.hold(f, full["days"])
        clean = 0 if book["issues"] else len(book["days"])
        out["bench"], out["window"], out["risk"] = bench, [full["days"][0], full["days"][-1], len(full["days"])], len(full["risk"])
        out["blocked"] = sum(o["st"] == "擋下" for o in full["orders"])
        out["issues"] = full["issues"]
        for k, a in full["accounts"].items():
            st, sg = P.stats(a), P.segments(a, full["days"])
            out["strategies"][k] = dict(stats=st, segments=sg, gates=P.gates(st, sg, bench, len(book["days"]), clean), curve=[round(e) for e in a["equity"]])
        out["curve_days"] = full["days"]
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--action", default="run", choices=["run", "stop", "resume"])
    ap.add_argument("--minutes", type=float, default=14)
    a = ap.parse_args(argv)
    out, now = Path(a.out), datetime.now(TAIPEI)
    out.mkdir(parents=True, exist_ok=True)
    control = apply_action(read_control(out / "control.json"), a.action, now.date().isoformat())
    dump = lambda name, x: (out / name).write_text(json.dumps(x, ensure_ascii=False, allow_nan=False, separators=(",", ":")), encoding="utf-8")
    dump("control.json", {"events": control["events"]})
    b = read_bars(out / "bars.json")
    for line in refresh(b, now, a.minutes):
        print(line)
    dump("bars.json", b)
    old = json.loads((out / "latest.json").read_text(encoding="utf-8")) if (out / "latest.json").exists() else None
    res = build(b, control, now, old)
    dump("latest.json", res)
    print(f"行情 {res['count']}／{res['wanted']} 天，{res['first']}～{res['last']}；模擬帳戶 {len(res['live']['days'])} 天、成交 {len(res['live']['fills'])} 筆；對帳 {res['live']['issues'] or '無誤'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
