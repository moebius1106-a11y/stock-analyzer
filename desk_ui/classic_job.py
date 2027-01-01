"""R14.0：六種經典策略的每日自動執行。由 GitHub Actions 在收盤後跑，也可手動執行：

    python -m desk_ui.classic_job --out out --control out/control.json [--action run|stop|resume]

只抓公開日線、只寫結果 JSON（不含逐日行情）；沒有任何券商、金鑰或委託功能。
"""
from __future__ import annotations

import argparse
import json
import math
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

from desk_ui import classic, policy

REFRESH_REVISION = "11120-r182"
SCHEMA = 1
TAIPEI = timezone(timedelta(hours=8))
LIVE_START = "2026-12-28"      # 每日模擬帳戶的起算日；固定不動，之後只往前累積
BENCH = "0050"
SKIP = {"00631L"}              # 槓桿型 ETF 不納入（紅線：零槓桿）


def universe() -> list[tuple]:
    """(代號, Yahoo 代碼, 名稱, 族群, 是否 ETF)。興櫃沒有漲跌幅與集中交易，不納入。"""
    return [(c, sym, name, group, kind == "ETF" or c.startswith("00")) for c, sym, name, group, kind in policy.WATCHLIST
            if c not in policy.EMERGING and c not in SKIP]


def fetch(sym: str):
    """還原權息日線：避免把除權息誤判成缺口或停損。"""
    import yfinance as yf
    for _ in range(3):
        try:
            df = classic.prepare(classic.adjusted(yf.Ticker(sym).history(period="3y", interval="1d", auto_adjust=False)))
            if df is not None:
                return df
        except Exception:
            continue
    return None


def _num(v):
    try:
        x = float(re.sub(r"<[^>]*>|,", "", str(v)))
        return x if math.isfinite(x) else None
    except ValueError:
        return None


def official_day(day: date, get=None, markets=("twse", "tpex")) -> dict:
    """證交所＋櫃買官方當日收盤：{代號: (開, 高, 低, 收, 量, 漲跌)}。除權息當日漲跌不是數字，該檔不收。"""
    import requests
    def _json(url):
        return requests.get(url, timeout=(5, 30), headers={"User-Agent": "Mozilla/5.0"}).json()
    get = get or _json
    out: dict = {}
    try:
        if "twse" not in markets:
            raise LookupError
        j = get(f"https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?date={day:%Y%m%d}&type=ALLBUT0999&response=json")
        if j.get("stat") == "OK" and str(j.get("date")) == f"{day:%Y%m%d}":
            t = next(t for t in j["tables"] if {"證券代號", "收盤價"} <= set(t.get("fields") or []))
            for r in t["data"]:
                sign = re.sub(r"<[^>]*>", "", str(r[9])).strip()
                chg = _num(r[10])
                chg = None if chg is None or sign not in ("+", "-", "") or (sign == "" and chg) else -chg if sign == "-" else chg
                out[str(r[0]).strip()] = (_num(r[5]), _num(r[6]), _num(r[7]), _num(r[8]), _num(r[2]), chg)
    except Exception:
        pass
    try:
        if "tpex" not in markets:
            raise LookupError
        j = get(f"https://www.tpex.org.tw/www/zh-tw/afterTrading/otc?date={day:%Y/%m/%d}&type=EW&response=json")
        if str(j.get("date")) == f"{day:%Y%m%d}":
            t = j["tables"][0]
            if [str(x).strip() for x in t["fields"][:7]] == ["代號", "名稱", "收盤", "漲跌", "開盤", "最高", "最低"]:
                for r in t["data"]:
                    out.setdefault(str(r[0]).strip(), (_num(r[4]), _num(r[5]), _num(r[6]), _num(r[2]), _num(r[7]), _num(r[3])))
    except Exception:
        pass
    return {k: v for k, v in out.items() if all(x is not None for x in v) and min(v[:4]) > 0}


def fill_latest(frames: dict, now: datetime, day_fn=official_day) -> tuple[dict, list]:
    """Yahoo 常缺最近一天：用官方收盤補。前一日收盤＋漲跌要對得上（差 0.2% 以內）才接，否則維持缺資料。"""
    t = now.astimezone(TAIPEI)
    last_ok = t.date() if (t.hour, t.minute) >= (14, 30) else t.date() - timedelta(days=1)
    out, filled = dict(frames), set()
    for back in range(4, -1, -1):
        day = last_ok - timedelta(days=back)
        need = [c for c, f in out.items() if f is not None and f.index[-1].date() < day]
        if day.weekday() >= 5 or not need:
            continue
        rows = day_fn(day)
        for c in need:
            r, f = rows.get(c), out[c]
            if not r or abs((r[3] - r[5]) / float(f.Close.iloc[-1]) - 1) > 0.002:
                continue
            bar = pd.DataFrame([r[:5]], columns=["Open", "High", "Low", "Close", "Volume"], index=[pd.Timestamp(day)]).astype(float)
            out[c] = pd.concat([f, bar])
            filled.add(day.isoformat())
    return out, sorted(filled)


def continuous(df):
    """上市櫃單日漲跌上限 10%。超過 11% 代表當時還在興櫃、剛掛牌，或減資分割沒還原；
    只採用最後一次異常之後的日線，不修改價格。回傳（日線或 None, 異常日或 None）。"""
    prev = df.Close.shift(1)
    jump = ((df.Close / prev - 1).abs() > 0.11) | ((df.Open / prev - 1).abs() > 0.11)
    if not jump.any():
        return df, None
    day = df.index[jump][-1]
    rest = df[df.index >= day]
    return (rest if len(rest) >= classic.MIN_BARS else None), day.date().isoformat()


def top_winners(trades: list, names: dict) -> dict:
    """最大 3 筆獲利占全部淨利的比重：太集中代表成績靠少數幾檔。"""
    total = sum(t["pnl"] for t in trades)
    best = sorted(trades, key=lambda t: -t["pnl"])[:3]
    best = [t for t in best if t["pnl"] > 0]
    return dict(share=_r(sum(t["pnl"] for t in best) / total * 100, 0) if total > 0 and best else None,
                rows=[f'{t["code"]} {names[t["code"]][0]} {t["pct"] * 100:+.0f}%' for t in best])


def closed_only(df, now: datetime):
    """盤中與收盤後一小時內，當天那根不算收盤資料。"""
    t = now.astimezone(TAIPEI)
    last_ok = t.date() if (t.hour, t.minute) >= (14, 30) else t.date() - timedelta(days=1)
    return df[df.index.date <= last_ok]


def read_control(path) -> dict:
    """手動停止紀錄。檔案存在卻讀不懂時，一律當成已停止（寧可停、不可誤開）。"""
    p = Path(path)
    if not p.exists():
        return {"events": []}
    try:
        ev = json.loads(p.read_text(encoding="utf-8"))["events"]
        clean = [{"date": pd.Timestamp(e["date"]).date().isoformat(), "action": e["action"]} for e in ev]
        if any(e["action"] not in ("stop", "resume") for e in clean):
            raise ValueError("action")
        return {"events": clean}
    except Exception:
        return {"events": [{"date": LIVE_START, "action": "stop"}], "broken": True}


def apply_action(control: dict, action: str, day: str) -> dict:
    if control.get("broken") and action != "resume":
        return control
    events = [] if control.get("broken") else list(control["events"])
    if control.get("broken"):
        events = [{"date": LIVE_START, "action": "stop"}]
    last = events[-1]["action"] if events else "resume"
    if action == "stop" and last != "stop":
        events.append({"date": day, "action": "stop"})
    elif action == "resume":
        events.append({"date": day, "action": "resume"})
    return {"events": events}


def _r(v, nd=2):
    if v is None:
        return None
    v = float(v)
    return round(v, nd) if math.isfinite(v) else None


def _stats(s):
    return {k: (v if k == "days" else _r(v)) for k, v in s.items()}


def _segs(rows):
    return [{**_stats({k: v for k, v in s.items() if k not in ("name", "start", "end")}), "name": s["name"],
             "start": classic.iso(s["start"]), "end": classic.iso(s["end"])} for s in rows]


def _plan(rows, names):
    return [dict(code=x["code"], name=names[x["code"]][0], close=_r(x["close"]), shares=round(x["shares"]),
                 stop=_r(x["stop_at"] if math.isfinite(x["stop_at"]) else x["close"] - x["dist"]),
                 target=_r(x["target"])) for x in rows]


def _holding(h, names):
    return dict(code=h["code"], name=names[h["code"]][0], shares=round(h["shares"]), late=h["late"], entry=classic.iso(h["entry"]), entry_px=_r(h["entry_px"]),
                close=_r(h["close"]), stop=_r(h["stop"]), target=_r(h["target"]), out=h["out"], pct=_r(h["pct"] * 100))


def _trade(t, names):
    return dict(code=t["code"], name=names[t["code"]][0], entry=classic.iso(t["entry"]), entry_px=_r(t["entry_px"]), exit=classic.iso(t["exit"]),
                exit_px=_r(t["exit_px"]), shares=round(t["shares"]), pct=_r(t["pct"] * 100), pnl=round(t["pnl"]), reason=t["reason"], hold=t["hold"])


def _curve(s, step=1):
    pick = list(range(0, len(s), step))
    if len(s) and pick[-1] != len(s) - 1:
        pick.append(len(s) - 1)
    return [[classic.iso(s.index[i]), round(float(s.iloc[i]))] for i in pick]


def read_state(path) -> dict:
    """模擬帳戶的帳本。檔案存在卻讀不懂時直接中止：不能悄悄重開一個新帳戶、把虧損洗掉。"""
    p = Path(path)
    if not p.exists():
        return {"schema": SCHEMA, "start": LIVE_START, "names": {}, "accounts": {}}
    try:
        s = json.loads(p.read_text(encoding="utf-8"))
        if s["schema"] != SCHEMA or not set(s["accounts"]) <= set(classic.STRATEGIES) or not isinstance(s["names"], dict):
            raise ValueError("schema")
        for a in s["accounts"].values():
            pd.Timestamp(a["last_day"])
            float(a["cash"])
        return s
    except Exception as e:
        raise RuntimeError("模擬帳本讀不懂，中止更新（請從 strategy-data 分支的歷史版本還原 state.json）") from e


def held_only(book: dict, wanted: list[tuple]) -> list[tuple]:
    """已移出清單、但模擬帳戶還持有的股票：繼續抓價到出場為止，不再新進場。"""
    now = {w[0] for w in wanted}
    held = {c for a in book["accounts"].values() for c in a["pos"]} - now
    return [(c, *book["names"][c]) for c in sorted(held)]


def build(frames: dict, control: dict, now: datetime, wanted: list[tuple] | None = None, book: dict | None = None) -> dict:
    """frames：{代號: 已整理日線}。回傳要發布的結果；book 是模擬帳本，會就地更新成最新狀態。"""
    wanted = wanted or universe()
    book = book if book is not None else read_state("/nonexistent/state.json")
    extra = held_only(book, wanted)
    known = {c: (v[1], v[2], v[3]) for c, v in book["names"].items()}
    names = {c: (name, group, etf) for c, _, name, group, etf in wanted}
    known.update(names)
    extra_frames = {c: g for c, *_ in extra if frames.get(c) is not None and len(g := closed_only(frames[c], now)) >= classic.MIN_BARS}
    frames = {c: g for c, f in frames.items() if c in names and f is not None and len(g := closed_only(f, now)) >= classic.MIN_BARS}
    trimmed = {}
    for c in list(frames):
        frames[c], day = continuous(frames[c])
        if day:
            trimmed[c] = day
        if frames[c] is None:
            del frames[c]
    if len(frames) < max(1, len(wanted) * 0.6) or BENCH not in frames:
        raise RuntimeError(f"資料不足：{len(frames)}/{len(wanted)}，不發布結果")
    last = classic.calendar(frames)[-1]
    live_frames = {**frames, **extra_frames}
    start = last - pd.DateOffset(years=2)
    etf = frozenset(c for c, v in names.items() if v[2])
    bench = classic.buy_and_hold({BENCH: frames[BENCH]}, start, etf=etf)
    equal = classic.buy_and_hold(frames, start, etf=etf)
    starts = [(m, last - pd.DateOffset(months=m)) for m in (24, 18, 12, 6)]      # 緊急停止後不恢復，換起始日才看得到後段行情
    b_starts = {m: classic.curve_stats(classic.buy_and_hold({BENCH: frames[BENCH]}, x, etf=etf), classic.CAPITAL)["ret"] for m, x in starts}
    b_stat, b_seg = classic.curve_stats(bench, classic.CAPITAL), classic.segments(bench, classic.CAPITAL)
    strategies = {}
    for key, info in classic.STRATEGIES.items():
        r = classic.simulate(frames, key, start=start, meta=names)
        s, seg, t = classic.curve_stats(r["equity"], r["capital"]), classic.segments(r["equity"], r["capital"]), classic.trade_stats(r["trades"])
        acc = book["accounts"].get(key)
        v = classic.simulate(live_frames, key, start=LIVE_START, meta=known, events=control["events"], block=frozenset(extra_frames),
                             state=acc if acc and acc["curve"] else None)      # 起算日前還沒開始記帳
        book["accounts"][key] = v["state"]
        tail = seg[-1]["start"]
        active = tail is not None and (bool(r["holdings"]) or any(x["exit"] >= tail for x in r["trades"]))
        by_start = []
        for m, x in starts:
            q = r if m == 24 else classic.simulate(frames, key, start=x, meta=names)
            by_start.append(dict(start=classic.iso(x), ret=_r(classic.curve_stats(q["equity"], q["capital"])["ret"]), bench=_r(b_starts[m]),
                                 trades=len(q["trades"]), best=top_winners(q["trades"], names), stop=next((classic.iso(h["day"]) for h in q["halts"] if "緊急停止" in h["label"]), None)))
        now_eq = float(v["equity"].iloc[-1]) if len(v["equity"]) else v["capital"]
        strategies[key] = dict(
            name=info["name"], stats=_stats(s), segments=_segs(seg), trades={k: (_r(x) if isinstance(x, float) else x) for k, x in t.items()},
            verdict=classic.verdict(s, seg, t, b_stat, b_seg, active), starts=by_start, exposure=_r(r["exposure"] * 100), curve=_curve(r["equity"], 3),
            halted=r["halted"], halts=[dict(day=classic.iso(h["day"]), label=h["label"]) for h in r["halts"]][-12:], halt_count=len(r["halts"]),
            recent=[_trade(x, names) for x in r["trades"][-20:]][::-1],
            live=dict(equity=round(now_eq), ret=_r((now_eq / v["capital"] - 1) * 100), days=len(v["equity"]), halted=v["halted"], why=v["why"],
                      paused=v["paused"], plan=_plan(v["plan"], known), holdings=[_holding(h, known) for h in v["holdings"]],
                      trades=[_trade(x, known) for x in v["trades"][-20:]][::-1], trade_count=len(v["trades"]), curve=_curve(v["equity"])))
    used = {c for a in book["accounts"].values() for c in [*a["pos"], *(t["code"] for t in a["trades"]), *(x["code"] for x in a["plan"])]}
    book["names"] = {c: [sym, name, group, etf] for c, sym, name, group, etf in [*wanted, *extra] if c in used} | {
        c: v for c, v in book["names"].items() if c in used and c not in names}
    stocks = {c: x for c, f in frames.items() if (x := classic.status(f))}
    behind = sorted(c for c, f in frames.items() if f.index[-1] < last)
    return dict(
        schema=SCHEMA, generated_at=now.astimezone(TAIPEI).isoformat(timespec="seconds"), data_date=classic.iso(last),
        window=[classic.iso(start), classic.iso(last)], live_start=LIVE_START, capital=classic.CAPITAL,
        limits=classic.LIMITS, costs=dict(fee=classic.FEE, slip=classic.SLIP, tax=classic.TAX, tax_etf=classic.TAX_ETF),
        coverage=dict(wanted=len(wanted), used=len(frames), missing=[f"{c} {names[c][0]}" for c in names if c not in frames],
                      behind=[f"{c} {names[c][0]}" for c in behind],
                      trimmed=[f"{c} {names[c][0]}（{day} 起）" for c, day in trimmed.items() if c in frames and day > classic.iso(start)]),
        control=dict(stopped=bool(control["events"]) and control["events"][-1]["action"] == "stop", events=control["events"][-10:],
                     broken=bool(control.get("broken"))),
        bench=dict(name="元大台灣50（0050）買進持有", stats=_stats(b_stat), segments=_segs(b_seg), curve=_curve(bench, 3)),
        equal=dict(name="同一批股票等權買進持有", stats=_stats(classic.curve_stats(equal, classic.CAPITAL)), curve=_curve(equal, 3)),
        strategies=strategies, stocks=stocks)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--control", required=True)
    ap.add_argument("--action", choices=("run", "stop", "resume"), default="run")
    a = ap.parse_args(argv)
    now = datetime.now(timezone.utc)
    out, ctl = Path(a.out), Path(a.control)
    out.mkdir(parents=True, exist_ok=True)
    t = now.astimezone(TAIPEI)
    day = t.date() - timedelta(days=1) if t.hour < 9 else t.date()      # 開盤前按停止，當天開盤就生效
    control = apply_action(read_control(ctl), a.action, day.isoformat())
    if not control.get("broken"):               # 先存停止狀態：就算後面抓資料失敗，停止仍然生效
        ctl.write_text(json.dumps(control, ensure_ascii=False, indent=1), encoding="utf-8")
    book = read_state(out / "state.json")
    wanted = universe()
    everything = [*wanted, *held_only(book, wanted)]
    with ThreadPoolExecutor(4) as pool:
        frames = dict(zip([w[0] for w in everything], pool.map(lambda w: fetch(w[1]), everything)))
    frames, filled = fill_latest(frames, now)
    result = build(frames, control, now, wanted, book)
    result["filled"] = filled
    for name, data in (("state.json", book), ("latest.json", result)):
        tmp = out / f"{name}.tmp"
        tmp.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")), encoding="utf-8")
        tmp.replace(out / name)
    c = result["coverage"]
    print(f"資料日 {result['data_date']}｜使用 {c['used']}/{c['wanted']} 檔｜缺 {c['missing']}｜落後 {c['behind']}")
    for k, s in result["strategies"].items():
        print(k, s["stats"], "trades", s["trades"]["n"], "pass", s["verdict"]["ok"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
