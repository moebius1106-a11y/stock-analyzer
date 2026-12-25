"""Shared read-only market clock, valuations and intraday views."""
from __future__ import annotations

import inspect
import math
import re
from concurrent.futures import ThreadPoolExecutor, wait
from threading import Lock, local
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from html import escape

import requests
import streamlit as st

from stock_analysis_v117 import TAIPEI_TZ, TW_CALENDAR_YEARS, _is_tw_trading_day

MIS = "https://mis.twse.com.tw/stock/api/"
INDEX = MIS + "getStockInfo.jsp?ex_ch=tse_t00.tw&json=1&delay=0"
TREND = MIS + "getChartOhlcStatis.jsp?ex=tse&ch=t00.tw&it=t"
YAHOO = "https://{}/v8/finance/chart/TWD=X?range=1d&interval=5m"
FX_HOSTS = ("query1.finance.yahoo.com", "query2.finance.yahoo.com")
REFRESH_REVISION = "11120-r157"
mis_sessions = local()
MIS_HOST = "mis.twse.com.tw"


class MisGate:
    """全程序共用的證交所 MIS 流量閘門。

    證交所 MIS 對同一 IP 的限制約為每 5 秒 3 個請求，超過會被暫時封鎖；Streamlit Cloud
    多位使用者與多條執行緒共用同一出口 IP，必須在程序層級統一計數，不能各執行緒各自控管。
    取不到額度時回傳 False，呼叫端改用快取或日線，不排長隊拖慢畫面。
    疑似被封鎖（HTTP 403/429/5xx、連線被拒或重置、連續逾時）時進入冷卻，冷卻時間逐次加倍，上限 10 分鐘。
    """

    def __init__(self, limit=3, window=5.5):
        self.limit, self.window = limit, window
        self.lock = Lock()
        self.reset()

    def reset(self):
        with getattr(self, "lock", Lock()):
            self.sent, self.cool_until, self.strikes, self.soft = [], 0.0, 0, 0
            self.stats = {"sent": 0, "denied": 0, "ok": 0, "errors": 0}
            self.last_error, self.last_ok_at = "", ""

    def acquire(self, wait_max=1.2):
        from time import monotonic, sleep
        end = monotonic() + max(0.0, wait_max)
        while True:
            with self.lock:
                now = monotonic()
                if now < self.cool_until:
                    self.stats["denied"] += 1
                    return False
                self.sent = [t for t in self.sent if now - t < self.window]
                if len(self.sent) < self.limit:
                    self.sent.append(now)
                    self.stats["sent"] += 1
                    return True
                pause = self.sent[0] + self.window - now
            if now + pause > end:
                with self.lock:
                    self.stats["denied"] += 1
                return False
            sleep(min(pause, 0.25) + 0.01)

    def report(self, ok, reason="", blocked=False):
        from time import monotonic
        with self.lock:
            if ok:
                self.strikes = 0
                self.soft = 0
                self.stats["ok"] += 1
                self.last_ok_at = clock().strftime("%H:%M:%S")
                return
            self.stats["errors"] += 1
            self.last_error = f"{clock().strftime('%H:%M:%S')} {reason}".strip()
            if not blocked:
                # R11.4：逾時多半是證交所回應慢（實測同一請求 6 秒或 0.03 秒都有），不是封鎖。
                # 舊版兩次逾時就冷卻 30 秒並逐次加倍，盤中整站退回日線；改為連續 4 次才短冷卻 15 秒。
                self.soft = getattr(self, "soft", 0) + 1
                if self.soft >= 4:
                    self.soft = 0
                    self.cool_until = max(self.cool_until, monotonic() + 15.0)
                return
            self.strikes += 2
            if self.strikes >= 2:
                self.cool_until = monotonic() + min(600.0, 30.0 * 2 ** max(0, self.strikes // 2 - 1))

    def state(self):
        from time import monotonic
        with self.lock:
            left = max(0, int(round(self.cool_until - monotonic())))
            return {"cooling": left > 0, "cool_left": left, "last_error": self.last_error,
                    "last_ok": self.last_ok_at, **self.stats}


MIS_GATE = MisGate()


def classify_failure(exc=None, status=None):
    """把連線失敗分類成可讀原因；blocked=True 代表疑似被證交所限流或封鎖。"""
    if status is not None:
        if status in (403, 429):
            return f"證交所拒絕請求 HTTP {status}（疑似限流封鎖）", True
        if status >= 500:
            return f"證交所伺服器錯誤 HTTP {status}", True
        return f"證交所回應 HTTP {status}", False
    name = type(exc).__name__.lower() if exc is not None else ""
    text = str(exc).lower() if exc is not None else ""
    if "nameresolution" in text or "getaddrinfo" in text or "name or service" in text:
        return "無法解析證交所主機名稱（DNS）", False
    if "reset" in text or "refused" in text or "remotedisconnected" in text or "aborted" in text:
        return "證交所中斷連線（疑似限流封鎖）", True
    if "timeout" in name or "timed out" in text:
        return "證交所連線逾時", False
    if "ssl" in name or "ssl" in text:
        return "證交所加密連線失敗", False
    return "證交所連線失敗", False


def gated_get(getter, url, **kw):
    """經由閘門呼叫 MIS；非 MIS 網址直接呼叫。取不到額度時拋出 ConnectionError（呼叫端會改用快取）。"""
    if MIS_HOST not in url:
        return getter(url, **kw)
    if not MIS_GATE.acquire(kw.pop("gate_wait", 1.2)):
        st_ = MIS_GATE.state()
        raise requests.ConnectionError(
            f"證交所限流冷卻中（剩 {st_['cool_left']} 秒）" if st_["cooling"] else "證交所請求額度已滿，稍後自動重試")
    try:
        resp = getter(url, **kw)
    except Exception as exc:
        reason, blocked = classify_failure(exc)
        MIS_GATE.report(False, reason, blocked)
        raise
    status = getattr(resp, "status_code", 200)
    if status != 200:
        reason, blocked = classify_failure(status=status)
        MIS_GATE.report(False, reason, blocked)
    else:
        MIS_GATE.report(True)
    return resp


def clock():
    return datetime.now(TAIPEI_TZ)


def is_open(now):
    return (now.year in TW_CALENDAR_YEARS and _is_tw_trading_day(now.date())
            and "09:00:00" <= now.strftime("%H:%M:%S") <= "13:30:00")


def delayed_close(quote, now):
    """A separate, display-only eligibility test for corroborated TSE closing prints."""
    try:
        if not isinstance(quote, dict) or quote.get("market") != "tse" or quote.get("is_trading") is not True:
            return False
        if now.tzinfo:
            now = now.astimezone(TAIPEI_TZ)
        stamp = now.replace(hour=13, minute=33, second=0, microsecond=0)
        return (quote.get("time") == "13:33:00" and quote.get("date_str") == now.strftime("%Y%m%d")
                and now.year in TW_CALENDAR_YEARS and _is_tw_trading_day(now.date()) and stamp <= now
                and quote.get("_close_proof") == (quote["code"], int(stamp.timestamp())*1000,
                                                   _number(quote["match_price"])))
    except (KeyError, ValueError, TypeError, OverflowError):
        return False


def _number(raw):
    if isinstance(raw, bool) or not re.fullmatch(r"\d{1,10}(?:\.\d{1,10})?", str(raw)):
        raise ValueError("invalid price")
    n = float(raw)
    if not 0 < n < 1e9 or not math.isfinite(n):
        raise ValueError("invalid price")
    return n


def source_clock(header, local):
    """Correct small local clock drift only against the HTTPS response's own clock."""
    try:
        stamp = parsedate_to_datetime(header).astimezone(TAIPEI_TZ)
        if abs((stamp - local).total_seconds()) <= 20 and stamp.date() == local.date():
            return stamp
    except (TypeError, ValueError, AttributeError, OverflowError):
        pass
    return local


def _get(url):
    headers = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
    if url.startswith(MIS):
        url += "&_=" + str(int(clock().timestamp() * 1000))
        headers["Referer"] = "https://mis.twse.com.tw/stock/index.jsp"
    # R11.4：分時序列（getChartOhlcStatis，約 14 KB）實測回應 2.2 秒，3.5 秒讀取上限常逾時 → 放寬到 6 秒，並多等閘門額度
    slow = "getChartOhlcStatis" in url
    r = gated_get(requests.get, url, headers=headers, timeout=(2.2, 6.0 if slow else 3.5),
                  **({"gate_wait": 3.0} if slow else {}))
    r.raise_for_status()
    now = clock()
    return r.json(), source_clock(r.headers.get("Date"), now), now


def decode_index(payload, now):
    if payload.get("rtcode") != "0000":
        raise ValueError("MIS")
    row, = [r for r in payload["msgArray"] if r.get("ch") == "t00.tw"
            and r.get("ex") == "tse" and r.get("c") == "t00"]
    date_time = row["d"] + " " + row["t"]
    stamp = datetime.strptime(date_time, "%Y%m%d %H:%M:%S").replace(tzinfo=TAIPEI_TZ)
    # 2026-12-16 MIS published an additional t00 snapshot at 13:33.
    # Match its independent epoch too. This exception never feeds regular_trade.
    closing_update = (row["t"] == "13:33:00" and "tlong" in row
                      and stamp.year in TW_CALENDAR_YEARS and _is_tw_trading_day(stamp.date()))
    if (stamp.strftime("%Y%m%d %H:%M:%S") != date_time or not (is_open(stamp) or closing_update)
            or stamp > now or now - stamp > timedelta(days=14)):
        raise ValueError("MIS clock")
    if "tlong" in row and int(row["tlong"]) // 1000 != int(stamp.timestamp()):
        raise ValueError("MIS timestamp")
    z, y = _number(row["z"]), _number(row["y"])
    if ("l" in row and z < _number(row["l"])) or ("h" in row and z > _number(row["h"])):
        raise ValueError("MIS range")
    out = dict(price=z, prev=y, change=z-y, pct=(z-y)*100/y, stamp=stamp,
               day=stamp.date().isoformat(), time=stamp.strftime("%H:%M:%S"), source="證交所 MIS")
    if all(k in row for k in ("o", "h", "l")):      # R11.6：大盤目標價與回檔需要當日開高低
        try:
            out.update(open=_number(row["o"]), high=_number(row["h"]), low=_number(row["l"]))
        except ValueError:
            pass
    return out


def decode_fx(payload, now):
    meta = payload["chart"]["result"][0]["meta"]
    if (meta["symbol"] != "TWD=X" or meta["currency"] != "TWD"
            or meta["instrumentType"] != "CURRENCY"):
        raise ValueError("FX pair")
    stamp = datetime.fromtimestamp(int(meta["regularMarketTime"]), TAIPEI_TZ)
    px = _number(meta["regularMarketPrice"])
    if stamp > now or now - stamp > timedelta(days=5) or not 1 < px < 100:
        raise ValueError("FX quote")
    try:
        prev = _number(meta.get("previousClose"))
    except ValueError:
        prev = None
    return dict(price=px, prev=prev, stamp=stamp, day=stamp.date().isoformat(),
                time=stamp.strftime("%H:%M:%S"), source="Yahoo USD/TWD")


def decode_series(payload, now):
    if payload.get("rtcode") != "0000" or payload.get("ch") != "t00.tw" or payload.get("ex") != "tse":
        return []
    points = {}
    for row in payload["ohlcArray"]:
        try:
            stamp = datetime.fromtimestamp(int(row["t"])/1000, TAIPEI_TZ)
            if (stamp.strftime("%H%M%S") == row["ts"] and stamp.date() == now.date()
                    and stamp <= now and is_open(stamp)):
                points[stamp] = _number(row["c"])
        except (KeyError, ValueError, TypeError, OverflowError, OSError):
            continue
    return sorted(points.items())


def _read(url, decoder):
    try:
        raw, remote, local = _get(url)
        q = decoder(raw, remote)
        return dict(q, received=local, remote=remote)
    except (requests.RequestException, KeyError, IndexError, TypeError, AttributeError,
            ValueError, OverflowError, OSError):
        return None


_INDEX_NAME = "發行量加權股價指數"
_DAILY = "https://www.twse.com.tw/rwd/zh/"


def decode_index_month(raw, today):
    """證交所「發行量加權股價指數歷史資料」：日期、開、高、低、收。任何一列不合理就略過那一列。"""
    if raw.get("stat") != "OK" or raw.get("fields") != ["日期", "開盤指數", "最高指數", "最低指數", "收盤指數"]:
        return {}
    rows = {}
    for r in raw.get("data") or []:
        try:
            y, mo, d = (int(x) for x in str(r[0]).split("/"))
            day = today.replace(year=y + 1911, month=mo, day=d)
            o, h, l, c = map(_positive, r[1:5])
            if day <= today and l <= min(o, c) <= max(o, c) <= h:
                rows[day.isoformat()] = (o, h, l, c)
        except (ValueError, TypeError, IndexError):
            continue
    return rows


@st.cache_data(ttl=180, show_spinner=False)
def _index_month(month, day):
    try:
        raw, _, _ = _get(_DAILY + f"TAIEX/MI_5MINS_HIST?response=json&date={month}01")
        return decode_index_month(raw, datetime.fromisoformat(day).date())
    except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError, OSError):
        return {}


def index_daily():
    """本月與上月的加權指數官方日線，用來補 Yahoo 日線的缺漏日。取不到回傳空字典。"""
    today = clock().date()
    last = today.replace(day=1) - timedelta(days=1)
    return {**_index_month(f"{last:%Y%m}", today.isoformat()), **_index_month(f"{today:%Y%m}", today.isoformat())}


def after_close(now):
    return now.hour >= 14 and now.year in TW_CALENDAR_YEARS and _is_tw_trading_day(now.date())


def completed_day(now):
    """Most recent completed session, including holidays and pre-open."""
    day = now.date()
    if now.hour < 14:
        day -= timedelta(days=1)
    for _ in range(15):
        if day.year not in TW_CALENDAR_YEARS:
            return None
        if _is_tw_trading_day(day):
            return day
        day -= timedelta(days=1)
    return None


def _positive(x):
    return _number(str(x).replace(",", ""))


def _close_pair(price, sign, magnitude):
    z = _positive(price)
    direction = re.sub(r"<[^>]*>", "", str(sign)).strip()
    change = str(magnitude).replace(",", "")
    if not re.fullmatch(r"\d{1,9}(?:\.\d{1,6})?", change):
        raise ValueError("missing change")
    if direction not in ("+", "-") and not (direction == "" and float(change) == 0):
        raise ValueError("unmatched reference")
    return z, _number(round(z - (-1 if direction == "-" else 1) * float(change), 6))


def decode_sheet(raw, now):
    """After-hours comparison only. No order book or fabricated trade times."""
    day = completed_day(now)
    if day is None or raw.get("stat") != "OK" or raw.get("date") != day.strftime("%Y%m%d"):
        return {}
    indices, stocks, bars, seen = [], {}, {}, set()
    for t in raw["tables"]:
        fields = t.get("fields") or []
        if fields[:4] == ["指數", "收盤指數", "漲跌(+/-)", "漲跌點數"]:
            indices.extend(r for r in t["data"] if r and r[0] == _INDEX_NAME)
        if fields[:11] != ["證券代號", "證券名稱", "成交股數", "成交筆數", "成交金額",
                          "開盤價", "最高價", "最低價", "收盤價", "漲跌(+/-)", "漲跌價差"]:
            continue
        for r in t["data"]:
            try:
                if not re.fullmatch(r"[0-9A-Z]{4,8}", r[0]):
                    continue
                key = r[0] + ".TW"
                if key in seen:
                    stocks.pop(key, None)
                    bars.pop(key, None)
                    continue
                seen.add(key)
                z, y = _close_pair(*r[8:11])
                o, hi, lo = map(_positive, r[5:8])
                volume = int(str(r[2]).replace(",", ""))
                if 0 < volume < 10**12 and lo <= min(o,z) <= max(o,z) <= hi:
                    stocks[key] = (z, y)
                    bars[key] = dict(Open=o, High=hi, Low=lo, Close=z, Volume=volume)
            except (TypeError, ValueError, IndexError):
                continue
    if len(indices) != 1:
        return {}
    z, y = _close_pair(*indices[0][1:4])
    stamp = datetime.combine(day, datetime.min.time(), tzinfo=TAIPEI_TZ).replace(hour=13, minute=30)
    return dict(index=dict(price=z, prev=y, change=z-y, pct=(z-y)*100/y, stamp=stamp,
                           day=day.isoformat(), time="13:30:00", source="證交所收盤日報"),
                stocks=stocks, bars=bars, day=day.isoformat())


@st.cache_resource(ttl=120, show_spinner=False, max_entries=2)
def _closing_sheet(day):
    now = clock()
    if not day or completed_day(now) != day:
        return {}
    try:
        raw, _, _ = _get(_DAILY + f"afterTrading/MI_INDEX?response=json&date={day:%Y%m%d}&type=ALLBUT0999")
        return decode_sheet(raw, now)
    except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError, IndexError, OSError):
        # A single unavailable sheet must not cause one network retry per symbol.
        return {}


def sheet_job(now):
    day = completed_day(now)
    if day and (after_close(now) or now.hour < 9 or not _is_tw_trading_day(now.date())):
        return background_jobs().submit(("eod", day), _closing_sheet, day)


def repair_daily(frame, symbol, *, sheet=None):
    """Only replace a missing close after matching venue, date, prior close and OHLC."""
    import pandas as pd
    try:
        if (not symbol.endswith(".TW") or len(frame) < 2 or not isinstance(frame.index, pd.DatetimeIndex)
                or not frame.index.is_monotonic_increasing or not frame.index.is_unique
                or not pd.isna(frame["Close"].iloc[-1])):
            return frame
        dates = frame.index.tz_convert(TAIPEI_TZ) if frame.index.tz else frame.index
        day = dates[-1].date()
        if day != completed_day(clock()) or dates[-2].date() != completed_day(
                datetime.combine(day, datetime.min.time(), tzinfo=TAIPEI_TZ)):
            return frame
        sheet = _closing_sheet(day) if sheet is None else sheet
        bar = sheet.get("bars", {}).get(symbol)
        if not bar or not verified_close(sheet, symbol, day.isoformat(), bar["Close"], float(frame.Close.iloc[-2])):
            return frame
        for k in ("Open", "High", "Low"):
            if not math.isclose(float(frame[k].iloc[-1]), bar[k], abs_tol=.0001, rel_tol=1e-6):
                return frame
        fixed = frame.copy()
        for k,v in bar.items():
            fixed.loc[fixed.index[-1], k] = v
        return fixed
    except (ValueError, KeyError, TypeError, IndexError, AttributeError, OSError, OverflowError):
        return frame


@st.cache_resource(ttl=120, show_spinner=False, max_entries=2)
def _closing_otc(day):
    """櫃買當日收盤：{代號: (開, 高, 低, 收, 量, 漲跌)}；失敗回傳空的，2 分鐘內不重試。"""
    from desk_ui.classic_job import official_day
    return official_day(day, get=lambda url: requests.get(url, timeout=(4, 8), headers={"User-Agent": "Mozilla/5.0"}).json(),
                        markets=("tpex",)) if day else {}


def fill_official(frame, symbol, now, *, bars=None):
    """R14.2：Yahoo 缺最近一個收盤日時，用證交所／櫃買官方日報補上那一根。

    只補一天，且官方參考價（收盤－漲跌）要等於 Yahoo 前一日收盤才接；接不上（除權息、停牌、缺更多天）就原樣回傳。
    回傳（日線, 補上的日期或 None）。bars：測試用，{代號: (開, 高, 低, 收, 量, 參考價)}。"""
    import pandas as pd
    try:
        day = completed_day(now)
        ix = frame.index
        last = (ix[-1].tz_convert(TAIPEI_TZ) if ix.tz is not None else ix[-1]).date()
        if day is None or last >= day or last != completed_day(datetime.combine(day, datetime.min.time(), tzinfo=TAIPEI_TZ)):
            return frame, None
        symbol = symbol.upper()
        code = symbol.rsplit(".", 1)[0]
        if bars is not None:
            row = bars.get(symbol)
        elif symbol.endswith(".TW"):
            sheet = _closing_sheet(day)
            b, pair = sheet.get("bars", {}).get(symbol), sheet.get("stocks", {}).get(symbol)
            row = (*(b[k] for k in ("Open", "High", "Low", "Close", "Volume")), pair[1]) if b and pair and sheet.get("day") == day.isoformat() else None
        elif symbol.endswith(".TWO"):
            r = _closing_otc(day).get(code)
            row = (*r[:5], r[3] - r[5]) if r else None
        else:
            row = None
        if not row:
            return frame, None
        o, h, lo, c, vol, ref = map(float, row)
        if not (0 < lo <= min(o, c) <= max(o, c) <= h and vol > 0) or abs(float(frame["Close"].iloc[-1]) - ref) > .006:
            return frame, None
        new = pd.DataFrame([dict(Open=o, High=h, Low=lo, Close=c, Volume=vol)], index=[pd.Timestamp(day, tz=ix.tz)])
        return pd.concat([frame, new]), day
    except (ValueError, KeyError, TypeError, IndexError, AttributeError, OSError, OverflowError):
        return frame, None


def missing_close(frame, now):
    """日線裡沒有最近一個已收盤交易日時，回傳那一天；有的話回傳 None。"""
    day = completed_day(now)
    if day is None or frame is None or not len(frame):
        return None
    ix = frame.index[-5:]
    ix = ix.tz_convert(TAIPEI_TZ) if ix.tz is not None else ix
    return None if day in {i.date() for i in ix} else day


def verified_close(sheet, symbol, day, price, prev):
    pair = sheet.get("stocks", {}).get(symbol)
    return bool(pair and sheet.get("day") == day and price and prev
                and abs(price-pair[0]) < .001 and abs(prev-pair[1]) < .001)


@st.cache_data(ttl=600, show_spinner=False, max_entries=3)
def closing_series(day, close):
    now = clock()
    if day != completed_day(now):
        return []
    raw, _, _ = _get(_DAILY + f"TAIEX/MI_5MINS_INDEX?response=json&date={day:%Y%m%d}")
    if (raw.get("stat") != "OK" or raw.get("date") != day.strftime("%Y%m%d")
            or raw.get("fields", [])[:2] != ["時間", _INDEX_NAME]):
        return []
    points = []
    for row in raw["data"]:
        if not re.fullmatch(r"\d\d:\d\d:00", row[0]):
            continue
        stamp = datetime.combine(day, datetime.strptime(row[0], "%H:%M:%S").time(), tzinfo=TAIPEI_TZ)
        if is_open(stamp):
            if points and points[-1][0] >= stamp:
                return []
            points.append((stamp, _positive(row[1])))
    if not points or points[-1][0].strftime("%H:%M") != "13:30" or points[-1][1] != close:
        return []
    return points


@st.cache_data(ttl=8, show_spinner=False)
def index_tick():
    return _read(INDEX, decode_index)


@st.cache_data(ttl=45, show_spinner=False)
def fx_tick():
    for host in FX_HOSTS:
        result = _read(YAHOO.format(host), decode_fx)
        if result:
            return result
    return None


@st.cache_data(ttl=45, show_spinner=False)
def history(session_day=None):
    try:
        raw, remote, _ = _get(TREND)
        # Accept a historical series only for the independently validated index day.
        if session_day is not None and session_day != remote.date():
            if not 0 < (remote.date() - session_day).days <= 14:
                return []
            remote = datetime.combine(session_day, datetime.max.time(), tzinfo=remote.tzinfo)
        return decode_series(raw, remote)
    except (requests.RequestException, KeyError, ValueError, TypeError, AttributeError, OSError):
        return []


def classify(raw, now, fx=False, disconnected=False):
    if not raw:
        return None
    stamp = raw["stamp"]
    aligned = now + (raw["remote"]-raw["received"]) if "remote" in raw else now
    age = (aligned - stamp).total_seconds()
    if age < 0 or age > (5 if fx else 14)*86400:
        return None
    if disconnected:
        status = "斷線留存"
    elif fx:
        status = "近期報價" if age <= 900 else "延遲參考"
    elif stamp.date() != now.date():
        status = "前次收盤" if raw["time"] in ("13:30:00", "13:33:00") else "歷史"
    elif raw["time"] == "13:33:00":
        status = "盤後更新"
    elif raw["time"] == "13:30:00":
        status = "收盤"
    elif is_open(aligned) and age <= 90:
        status = "盤中"
    else:
        status = "延遲"
    return dict(raw, status=status, usable=status in ("盤中", "收盤", "盤後更新", "近期報價"))


class _PublicJobs:
    """Coalesce identical, public requests while they are in flight. No session data."""
    def __init__(self, workers):
        self.pool = ThreadPoolExecutor(workers, thread_name_prefix="market")
        self.lock = Lock()
        self.jobs = {}

    def submit(self, name, fn, *args):
        with self.lock:
            job = self.jobs.get(name)
            if job is None or job.done():
                self.jobs = {k: v for k, v in self.jobs.items() if not v.done()}
                job = self.jobs[name] = self.pool.submit(fn, *args)
            return job


@st.cache_resource(show_spinner=False)
def public_jobs():
    return _PublicJobs(5)


@st.cache_resource(show_spinner=False)
def background_jobs():
    # Daily context has a separate queue from quotes.
    return _PublicJobs(5)


@st.cache_resource(show_spinner=False)
def batch_pool():
    # Only public symbols, no credentials or portfolio data. Each worker
    # has its own MIS session so the warm-up survives Streamlit reruns.
    return ThreadPoolExecutor(max_workers=4, thread_name_prefix="mis")


def timed_batch(fetch, symbols, seconds=6.3):
    job = batch_pool().submit(fetch, list(symbols))
    wait([job], timeout=seconds)
    if not job.done():
        job.cancel()
        return {}
    return _ready(job, {}) or {}


def _ready(job, default=None):
    if job.done() and not job.cancelled() and job.exception() is None:
        return job.result()
    return default


def snapshot(session, refresh=False, *, budget=2.5):
    from time import monotonic
    deadline = monotonic() + budget
    if refresh:
        index_tick.clear()
        fx_tick.clear()
    # A slow FX server must not block a verified MIS tick. Do not shut down
    # a per-run executor here: it would wait for every timed-out request.
    pool = public_jobs()
    sheet = sheet_job(clock())
    jobs = [pool.submit("index", index_tick), pool.submit("fx", fx_tick)]
    wait(jobs, timeout=budget)
    quotes = tuple(_ready(j) for j in jobs)
    if sheet and not quotes[0]:
        wait([sheet], timeout=max(0, deadline-monotonic()))
    now = clock()
    out = {}
    for k, raw in zip(("index", "fx"), quotes):
        key = "market98_" + k
        old = session.get(key)
        if k == "index" and sheet and not raw and (not old or old["time"] != "13:33:00"
                                                  or old["day"] != now.date().isoformat()):
            raw = _ready(sheet, {}).get("index")
        if old and raw and old["stamp"] > raw["stamp"]:
            raw = None
        if raw:
            session[key] = raw
        out[k] = classify(raw or old, now, k == "fx", not raw)
    return out


# R8.1：大盤統計的最近一次成功資料（常駐模組，跨重跑與使用者共用）。
DASH_IDX_KEYS = ("twii_price", "twii_yclose", "twii_chg", "twii_pct", "twii_open", "twii_high", "twii_low",
                 "ex_fin_price", "ex_fin_chg", "ex_fin_pct", "otc_price", "otc_chg", "otc_pct",
                 "turnover_billion", "trade_lots", "trade_orders", "trade_date_ymd", "data_time")
DASH_OHLC_KEYS = ("intraday_turnover_billion", "bid_orders", "ask_orders", "trade_orders", "bid_lots",
                  "ask_lots", "trade_lots", "avg_bid_lots", "avg_ask_lots")
DASH_LAST = {}
DASH_INTRADAY_MAX_AGE = 90.0


def keep_dash(kind, result, ok, now_mono=None):
    """成功時記下這組欄位；失敗時沿用最近一次成功的資料。

    盤中只沿用 90 秒內的資料；最近一筆指數時間已在 13:30 以後（收盤定格）則沿用到下一次成功。
    沿用時回傳該筆的資料時間字串，否則回傳空字串。不會捏造任何數字。
    """
    from time import monotonic
    now_mono = monotonic() if now_mono is None else now_mono
    keys = DASH_IDX_KEYS if kind == "idx" else DASH_OHLC_KEYS
    if ok:
        DASH_LAST[kind] = (now_mono, {k: result.get(k) for k in keys})
        return ""
    rec = DASH_LAST.get(kind)
    if not rec:
        return ""
    stamp = str(DASH_LAST.get("idx", (0, {}))[1].get("data_time") or "")
    closed = len(stamp) >= 19 and stamp[11:19] >= "13:30:00"
    if now_mono - rec[0] > DASH_INTRADAY_MAX_AGE and not closed:
        return ""
    for k in keys:
        if rec[1].get(k) not in (None, 0, 0.0, ""):
            result[k] = rec[1][k]
    return stamp[11:19] if stamp else "最近一次"


def dash_fields(snap):
    idx = snap["index"]
    return {"twii_price": idx["price"] if idx else None, "twii_pct": idx["pct"] if idx else None,
            "market98": True, "index": idx, "fx": snap["fx"]}


def trend_points(idx, points):
    if not idx:
        return []
    rows = {t: p for t, p in points if t.date() == idx["stamp"].date() and t < idx["stamp"]}
    rows[idx["stamp"]] = idx["price"]
    return sorted(rows.items())


def matched_benchmark(idx, rows):
    def eligible(r):
        if str(r.get("source", "")).startswith(("成交 ", "延後收盤 ")):
            return True
        return r.get("verified_eod") is True and idx.get("time") in ("13:30:00", "13:33:00")
    if (not idx or not idx.get("usable") or not rows
            or any(r.get("day") != idx["day"] or not r.get("price")
                   or not eligible(r) for r in rows)):
        return None
    return idx["pct"]


def view_meta(q):
    return f"{q['source']} · {q['day'][5:]} {q['time']} · {q['status']}" if q else "來源未回應"


def header_html(snap, tsm="", sox="", state=None):
    """頁首。傳入 state（session_state）時啟用 R5 動態：時間與指數數字滾動、漲跌閃色、已更新小勾。"""
    idx, fx = snap["index"], snap["fx"]
    active = idx and idx["status"] == "盤中"
    dot = "v113-pulse-dot" if active else "v113-pulse-dot v113-idle"
    label = escape(view_meta(idx)) if idx else "行情★待核對"
    motion = None
    if state is not None:
        from desk_ui import motion
        if idx:
            t_prev, t_phase = motion.step(state, "hdr_time", f'{idx["day"]} {idx["time"]}')
            same_day = t_prev is not None and t_prev[:10] == idx["day"]
            clock_html = motion.roll(t_prev[11:] if same_day else None, idx["time"], t_phase, "up")
            label = (f'{escape(idx["source"])} · {escape(idx["day"][5:])} {clock_html} · {escape(idx["status"])}'
                     + motion.fresh_mark(t_prev, t_phase))
    head = (f'<div class="v113-topbar"><div class="v113-brand">'
            '<span class="v113-brand-title">股期決策站</span><span class="v113-ver-pill">V11.12.0 R15.7</span>'
            f'</div><div class="v113-live-tag"><span class="{dot}"></span>{label}</div>'
            '<a class="rd-link" href="https://stocks-two-omega.vercel.app/?openExternalBrowser=1" '
            'target="_blank" rel="noopener noreferrer" aria-label="外部風險站，另開分頁">外部風險站 '
            '<span aria-hidden="true">↗</span></a></div>' )
    tw = "加權 ★待核對"
    if idx:
        css = "tw-up" if idx["pct"] > 0 else ("tw-down" if idx["pct"] < 0 else "tw-flat")
        price_s, pct_s = f'{idx["price"]:,.2f}', f'{idx["pct"]:+.2f}%'
        if motion is not None:
            price_s = motion.live_value(state, "hdr_px", price_s)
            p_prev, p_phase = motion.step(state, "hdr_pct", pct_s)
            pct_s = motion.roll(p_prev, pct_s, p_phase)
        tw = (f'加權 <b class="{css}">{price_s}　{pct_s}</b>'
              f' <small>昨收 {idx["prev"]:,.2f}</small>')
    fx_s = f'{fx["price"]:.3f}' if fx else ""
    if fx and motion is not None:
        fx_s = motion.live_value(state, "hdr_fx", fx_s)
    rate = (f'美元兌台幣 <b>{fx_s}</b> <small>{view_meta(fx)}</small>'
            if fx else "美元兌台幣 ★待核對")
    items = [f'<span class="v113-ticker-item">{part}</span>' for part in (tw, rate)]
    if tsm:
        items.append(tsm)
    if sox:
        items.append(f'<span class="v113-ticker-item">{sox}</span>')
    return head, '<div class="v113-ticker-pill">' + "".join(items) + '</div>'


def observe(state, idx, series_key, pct, label):
    """Retain observed points only, never backfill portfolio values from the index."""
    if not idx or not idx["usable"] or pct is None or not math.isfinite(pct):
        return []
    key = (idx["day"], series_key, label)
    if state.get("pulse98_key") != key:
        state["pulse98_key"], state["pulse98_samples"] = key, {}
    samples = state["pulse98_samples"]
    if samples and idx["stamp"] < max(samples):
        return []
    samples[idx["stamp"]] = pct
    if len(samples) > 1700:
        del samples[min(samples)]
    return sorted(samples.items())


def market_chart(snap, *, label=None, pct=None, series_key=None, key="market", dark=False, profit=None):
    import plotly.graph_objects as go
    idx, fx = snap["index"], snap["fx"]
    if not idx:
        st.warning("證交所加權行情暫缺，暫停分時圖與相對表現。")
        return
    from live_visuals import collect, quote_board
    observed = collect(st.session_state, "index", idx, idx["price"], idx["prev"])
    day = idx["stamp"].date()
    if idx.get("source") == "證交所收盤日報":
        history_job = background_jobs().submit(("close_series", day, idx["price"]), closing_series, day, idx["price"])
    else:
        history_job = public_jobs().submit(("series", day), history, day)
    wait([history_job], timeout=1.8)
    points = trend_points(idx, _ready(history_job, []) + observed)
    samples = observe(st.session_state, idx, series_key, pct, label) if label else []
    bg, ink, sub, line, up, down, accent = (
        ("#101F31", "#EEF6FF", "#B2C5D9", "#304155", "#FF8181", "#47D8A7", "#86BCFF")
        if dark else ("#F8FAFE", "#122540", "#485D75", "#DDE5EF", "#BC2436", "#007657", "#165EC7")
    )
    tone = lambda n: up if n > 0 else down if n < 0 else sub
    st.html(quote_board(st.session_state, idx, fx, points, label, pct, series_key, profit, dark))
    if idx["stamp"].date() < clock().date():
        st.caption(f"歷史分時 · {idx['day']}，目前尚無當日加權分時。")
    if len(points) < 2:
        st.caption("分時序列尚未取得，僅顯示已核對的快照。")
        return
    # Numeric minutes keep the Taipei axis invariant under browser timezone changes.
    def minute(t):
        return (t.hour-9)*60 + t.minute + t.second/60
    zoom = st.segmented_control("分時圖範圍", ["全日", "近 60 分", "近 15 分"],
                                default="全日", key="zoom111_"+key, label_visibility="collapsed") or "全日"
    end = minute(idx["stamp"])
    width = {"近 60 分":60, "近 15 分":15}.get(zoom)
    if width:
        left = max(0, end-width)
        axis = [left-.15, max(end,width)+.4]
        ticks = [left+i*width/3 for i in range(4)]
        points = [(t,p) for t,p in points if minute(t) >= left]
        samples = [(t,v) for t,v in samples if minute(t) >= left]
    else:
        axis = [-2,276]
        ticks = [0,60,120,180,273 if idx["time"]=="13:33:00" else 270]
    labels = [(idx["stamp"].replace(hour=9,minute=0,second=0)+timedelta(minutes=x)).strftime("%H:%M") for x in ticks]
    fig = go.Figure()
    full = [(t,(p/idx["prev"]-1)*100) for t,p in points]
    # Separate actual segments and leave missing minutes blank.
    def plot(data, title, color, size, markers):
        x, y, text = [], [], []
        for t, v in data:
            if x and minute(t)-x[-1] > 3:
                x.append(None)
                y.append(None)
                text.append("")
            x.append(minute(t))
            y.append(v)
            text.append(t.strftime("%H:%M:%S"))
        fig.add_trace(go.Scatter(x=x, y=y, text=text, name=title, mode="lines+markers",
                                 line=dict(color=color, width=size), marker=dict(size=markers,color=color),
                                 hovertemplate="%{text}　%{y:+.2f}%<extra>%{fullData.name}</extra>"))
    plot(full, "加權", accent, 2.2, 2.4)
    if samples:
        plot(samples, label, "#E59812" if dark else "#AA5808", 2.5, 6)
    if not width:
        fig.add_hline(y=0, line_dash="dot", line_width=1.3, line_color=sub)
    fig.add_trace(go.Scatter(x=[minute(idx["stamp"])],y=[idx["pct"]],showlegend=False,
                             mode="markers",marker=dict(size=8,color=tone(idx["pct"])),
                             hovertemplate=f"{idx['time']}　{idx['price']:,.2f} (%{{y:+.2f}}%)<extra>加權</extra>"))
    fig.update_layout(height=245, margin=dict(t=12,l=47,r=20,b=12), paper_bgcolor=bg, plot_bgcolor=bg,
                      font=dict(color=sub,size=11), hovermode="x unified", dragmode=False,
                      legend=dict(orientation="h", y=-.13), hoverlabel=dict(bgcolor=bg,font_color=ink),
                      xaxis=dict(tickvals=ticks,ticktext=labels,
                                 fixedrange=True,range=axis,gridcolor=line,zeroline=False),
                      yaxis=dict(ticksuffix="%",fixedrange=True,gridcolor=line,zeroline=False,
                                 automargin=True,nticks=6,rangemode="normal" if width else "tozero"))
    _chart_size = ({"width": "stretch"}
                   if "width" in inspect.signature(st.plotly_chart).parameters
                   else {"use_container_width": True})
    st.plotly_chart(fig, key="live98_"+key, theme=None, config={"displayModeBar":False,"scrollZoom":False},
                    **_chart_size)
    from desk_ui import intraday_readout
    intraday_readout(key, points, idx["prev"], samples, label, idx["usable"])
    note = f"加權分時 {len(full)} 點。" + ("局部刻度依區間調整。" if width else "虛線為昨收。")
    if not idx["usable"]:
        note += "加權資料未更新，曲線僅供回顧。"
    if label:
        note += (f"{label}從本次開啟後開始記錄，共 {len(samples)} 點。" if samples else
                 "缺少同日有效成交，暫停相對表現比較。")
    st.caption(note + "滑動或指向曲線查看時間與漲跌幅。")


def breadth_html(rows, idx, dark=False, state=None, show_tiles=True):
    """A visual watchlist, not a proxy for the whole market.

    R5.1：傳入 state 時，漲跌幅變動會滾動並閃色，漲平跌比例條平滑伸縮，磚塊首次出現時依序淡入。"""
    motion = None
    if state is not None:
        from desk_ui import motion
    active = [r for r in rows if r.get("live") and not r.get("restricted")]
    if not active:
        return ""
    active.sort(key=lambda r: -r["chg_pct"])
    rise = sum(r["chg_pct"] > 0 for r in active)
    fall = sum(r["chg_pct"] < 0 for r in active)
    total = len(active)
    flat = total - rise - fall
    up, down, neutral = ("#F26B7E","#36C999","#9AA5B4") if dark else ("#C8233F","#037D58","#525A65")
    backdrop = "#151B23" if dark else "#FFFFFF"
    rule = "#252F3D" if dark else "#E2E5E9"
    tiles = []
    for i, r in enumerate(active):
        v = r["chg_pct"]
        rgb, color = ("200,35,63",up) if v>0 else (("3,125,88",down) if v<0 else ("118,138,158",neutral))
        alpha = .055 + min(.19,abs(v)*.02)
        pct_s = f"{v:+.2f}%"
        cls, delay = "", ""
        if motion is not None:
            pct_s = motion.live_value(state, f'br_{r["code"]}', pct_s)
            cls, delay = ' class="lm-in"', f"animation-delay:{min(i * 36, 432)}ms;"
        tiles.append(f'<div{cls} style="{delay}background:rgba({rgb},{alpha});color:{color}">'
                     f'<small>{escape(str(r["code"]))} {escape(str(r.get("name","")))}</small>'
                     f'<b>{pct_s}</b><span>{r["close"]:,.2f} · {escape(str(r["src"])[-8:])}</span></div>')
    counts = {"total": str(total), "rise": str(rise), "flat": str(flat), "fall": str(fall)}
    if motion is not None:
        for k in counts:
            prev, phase = motion.step(state, f"br_n_{k}", counts[k])
            counts[k] = motion.roll(prev, counts[k], phase)
    faster = (f'　強於加權 {sum(r["chg_pct"] > idx["pct"] for r in active)} 檔'
              if idx and idx["usable"] else "")
    return f"""<style>
.b98{{background:{backdrop};border:1px solid {rule};border-radius:12px;padding:12px;color:{neutral};
font-variant-numeric:tabular-nums;font-size:.84rem;box-shadow:0 1px 2px rgba(20,23,26,.04)}}
.b98 .bar98{{display:flex;overflow:hidden;border-radius:4px;gap:1px;height:7px;margin:8px 0 13px}}
.b98 .tiles98{{display:grid;gap:5px;grid-template-columns:repeat(auto-fit,minmax(min(122px,100%),1fr));}}
.tiles98>div{{border-radius:8px;padding:8px;min-width:0}}
.tiles98 :is(b,span,small){{display:block;line-height:1.5;overflow-wrap:anywhere}}
.tiles98 b{{font-size:1.05rem;font-family:"JetBrains Mono",ui-monospace,monospace}}.tiles98 :is(span,small){{color:{neutral};font-size:.73rem}}
.b98 .bar98 i{{transition:flex-grow .6s cubic-bezier(.23,1,.32,1)}}
.b98.s98{{margin-bottom:12px}}.b98.s98 .bar98{{margin-bottom:2px}}
@media (prefers-reduced-motion:reduce){{.b98 .bar98 i{{transition:none}}}}
</style><div class="b98{'' if show_tiles else ' s98'}" role="region" aria-label="自選股漲跌分布"><strong>成交 {counts['total']} 檔</strong>　
<span style="color:{up}">漲 {counts['rise']}</span>　平 {counts['flat']}　<span style="color:{down}">跌 {counts['fall']}</span>{faster}
<div class="bar98"><i style="flex:{rise};background:{up}"></i><i style="flex:{flat};background:#90A1B5"></i>
<i style="flex:{fall};background:{down}"></i></div>{f'<div class="tiles98">{"".join(tiles)}</div>' if show_tiles else ''}</div>"""
