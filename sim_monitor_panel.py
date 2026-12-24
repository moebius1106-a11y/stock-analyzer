"""V11.6.1 本機模擬自動交易唯讀監控面板（模組 43｜雙軌隔離・零憑證・相容 TWQuant v2.2 / LocalSim・亮白／深空雙主題）.

升級重點（套用 Feynman / Ada / Aurelius / Kahneman / Web-App 審查修正）：
1. 嚴格雙軌隔離：本面板「純唯讀」，絕不存放券商 API Key、憑證或下單函式，絕不開啟 SQLite 帳本。
2. 三格式原生相容：
   - **TWQuant v2.2 Unified 原生格式**：`data/A.json`、`data/B.json`、`data/A.csv`、`data/B.csv`、`data/A.audit.json`、`data/B.audit.json`（分帳監控 A 台股 2330 ＋ B 微型臺指 TMF）。
   - **TWQuant v2 多帳戶快照**：`data/status_<plan>.json` 與 `data/equity_<plan>.csv`。
   - **LocalSim 舊版格式**：`state/live_status.json` 與 `logs/daily_rounds_reconcile.csv`。
3. 防誤導與嚴格資料驗證：
   - 採嚴格 JSON 解析（拒絕 `NaN`/`Infinity`），壞檔顯示「檔案損毀」而非誤導性 0 元。
   - 心跳超過 60 秒明確標示「⚠️ 心跳逾時（不可視為正常交易）」；支援 `PENDING_EXIT` 跨日待平原合約與 `MISMATCH · <reason>` 對帳異常警示。
   - 損益附「盈 +／虧 -／平 0」高對比文字前綴（不只靠紅綠區分），消除 `-0` 顯示異常。
"""

from __future__ import annotations

import json
from html import escape
import math
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

try:
    import pandas as pd
except ImportError:  # pragma: no cover
    pd = None  # type: ignore[assignment]

try:
    import streamlit as st
except ImportError:  # pragma: no cover
    st = None  # type: ignore[assignment]

BASE_DIR = Path(__file__).resolve().parent
REFRESH_REVISION = "11120-r137"
TAIPEI_TZ = timezone(timedelta(hours=8))
HEARTBEAT_STALE_SECONDS = 60

GATE_LABELS = {
    "OK": "風控正常",
    "HALT": "手動／系統停機鎖定 (HALT)",
    "PENDING": "跨日待平倉鎖定 (PENDING)",
    "FEED": "連續 3 次行情異常鎖定 (FEED)",
    "DAY": "單日虧損達 -2% 熔斷 (DAY)",
    "WEEK": "單週虧損達 -5% 熔斷 (WEEK)",
    "STREAK": "週內連虧 2 局鎖定 (STREAK)",
}


def strict_json_loads(text: str) -> Any:
    """Strictly parse JSON, rejecting NaN / Infinity / -Infinity."""
    def _reject(token: str) -> Any:
        raise ValueError(f"Non-standard JSON constant not allowed: {token}")

    def _number(token):
        value = float(token)
        return value if math.isfinite(value) else _reject(token)

    def _unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("Duplicate JSON field")
        return obj

    obj = json.loads(text.lstrip("\ufeff"), parse_constant=_reject, parse_float=_number,
                     object_pairs_hook=_unique)
    if not isinstance(obj, dict):
        raise ValueError("Expected a JSON object")
    return obj


def normalize_number(val: Any) -> float | None:
    """Parse finite float and normalize -0.0 to 0.0; return None if invalid."""
    if val is None or isinstance(val, bool):
        return None
    try:
        f = float(val)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(f):
        return None
    return 0.0 if abs(f) < 1e-12 else f


def format_signed_ntd(val: Any) -> tuple[str, str]:
    """Return (accessible_text, css_class) with explicit 盈/虧/平 prefix and no -0."""
    num = normalize_number(val)
    if num is None:
        return "★待核對", ""
    rounded = round(num, 2)
    if rounded == 0:
        return "平 0 元", ""
    amount = f"{abs(rounded):,.2f}" if not rounded.is_integer() else f"{int(abs(rounded)):,}"
    if rounded > 0:
        return f"盈 +{amount} 元", "sm-up"
    return f"虧 -{amount} 元", "sm-dn"


def classify_heartbeat(ts_str: str | None, now_dt: datetime | None = None) -> dict[str, Any]:
    """Classify heartbeat freshness without ever claiming normal trading when stale."""
    ref = now_dt or datetime.now(TAIPEI_TZ)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=TAIPEI_TZ)       # 沒有時區的時間一律視為台灣時間
    if ts_str and not re.search(r"\d[T ]\d{2}:\d{2}", str(ts_str)):
        return {"status": "INVALID", "badge": "🔴 心跳只有日期、沒有時間", "stale": True, "age_s": None}
    if not ts_str:
        return {"status": "MISSING", "badge": "🔴 缺心跳時間", "stale": True, "age_s": None}
    try:
        dt = datetime.fromisoformat(str(ts_str))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=TAIPEI_TZ)
        age_s = int((ref.astimezone(TAIPEI_TZ) - dt.astimezone(TAIPEI_TZ)).total_seconds())
    except (ValueError, TypeError):
        return {"status": "INVALID", "badge": "🔴 心跳格式異常", "stale": True, "age_s": None}

    if age_s < -5:
        return {"status": "FUTURE", "badge": f"🔵 未來時間（重播／時鐘差 {abs(age_s)}s）", "stale": True, "age_s": age_s}
    if age_s > HEARTBEAT_STALE_SECONDS:
        return {"status": "STALE", "badge": f"⚠️ 心跳逾時（{age_s}s 前，不可視為正常交易）", "stale": True, "age_s": age_s}
    return {"status": "OK", "badge": f"🟢 正常（{age_s}s 前）", "stale": False, "age_s": age_s}


def parse_v22_account_status(
    plan: str,
    status_text: str | None,
    audit_text: str | None = None,
    now_dt: datetime | None = None,
) -> dict[str, Any]:
    """Pure read-only parser for TWQuant v2.2 data/A.json & data/B.json (+ optional audit.json)."""
    audit_obj: dict[str, Any] | None = None
    if audit_text is not None:
        try:
            parsed_audit = strict_json_loads(audit_text)
            audit_obj = parsed_audit if isinstance(parsed_audit, dict) else {"status": "INVALID"}
        except Exception:
            audit_obj = {"status": "CORRUPT"}

    if status_text is None:
        return {
            "plan": plan,
            "unavailable": True,
            "reason": "MISSING_STATUS",
            "audit": audit_obj,
        }

    try:
        st_obj = strict_json_loads(status_text)
        if plan not in ("A", "B") or st_obj.get("plan", plan) != plan:
            raise ValueError("Unexpected account")
        if not isinstance(st_obj.get("locked", False), bool):
            raise ValueError("Invalid lock")
        if not isinstance(st_obj.get("today", {}), dict) or not isinstance(st_obj.get("pending", []), list):
            raise ValueError("Invalid snapshot")
        if not st_obj.get("gate") or not st_obj.get("time"):
            raise ValueError("Incomplete heartbeat")
    except Exception as exc:
        return {
            "plan": plan,
            "unavailable": True,
            "reason": f"CORRUPT_STATUS ({type(exc).__name__})",
            "audit": audit_obj,
        }

    hb = classify_heartbeat(st_obj.get("time"), now_dt=now_dt)
    gate_code = str(st_obj.get("gate") or "")
    event_code = str(st_obj.get("event") or "")
    pending = st_obj.get("pending") if isinstance(st_obj.get("pending"), list) else []
    today = st_obj.get("today") if isinstance(st_obj.get("today"), dict) else {}

    day_net = normalize_number(st_obj.get("day_net"))
    week_net = normalize_number(st_obj.get("week_net"))
    mark = normalize_number(today.get("mark"))
    if "mark" not in today and not today.get("side") and not pending:
        mark = 0.0

    audit_label = "無對帳檔"
    if audit_obj:
        fm = audit_obj.get("first_mismatch")
        if isinstance(fm, dict) and fm.get("reason"):
            audit_label = f"{audit_obj.get('status', 'UNKNOWN')} · {fm['reason']}"
        else:
            audit_label = str(audit_obj.get("status", "UNKNOWN"))

    locked = bool(st_obj.get("locked")) or bool(pending) or gate_code != "OK"
    gate_label = GATE_LABELS.get(gate_code, gate_code or "★待核對")
    if gate_code == "OK":
        if locked:
            gate_label = "已鎖定，請核對狀態"
        elif hb["stale"]:
            gate_label = "心跳異常，風控待核對"
        elif audit_obj and audit_obj.get("status") not in ("MATCH", "EMPTY"):
            gate_label = "對帳異常，風控待核對"
        elif st_obj.get("issue") or st_obj.get("errors"):
            gate_label = "有告警，請核對行情"
    return {
        "plan": plan,
        "unavailable": False,
        "heartbeat": hb,
        "time": str(st_obj.get("time") or "★待核對"),
        "event": event_code or "★待核對",
        "gate": gate_code or "★待核對",
        "gate_label": gate_label,
        "locked": locked,
        "errors": int(normalize_number(st_obj.get("errors")) or 0),
        "issue": str(st_obj.get("issue") or ""),
        "session": str(st_obj.get("session") or "休市／無"),
        "pending": [str(x) for x in pending],
        "day_net": day_net,
        "week_net": week_net,
        "mark": mark,
        "symbol": str(today.get("symbol") or ""),
        "side": int(normalize_number(today.get("side")) or 0),
        "entry": normalize_number(today.get("entry")),
        "audit": audit_obj,
        "audit_label": audit_label,
    }


def round_stats(df: Any, pnl_col: str) -> dict[str, Any]:
    """V11.7：只統計真正已平倉的局。

    TWQuant v2.x 的 ``A.csv``／``B.csv`` 由 ``ledger.report`` 匯出，每個交易時段一列，
    包含整天未進場或被風控鎖住的時段（net=0、closed 空白）。若把每列都當成一局，
    未交易時段會被算成虧損，勝率被嚴重低估。損益非數字的列一律排除，平手單獨計數。
    """
    if pd is None or df is None or pnl_col not in getattr(df, "columns", []):
        return {"total": 0, "wins": 0, "losses": 0, "ties": 0, "net": None, "skipped": 0}
    rows = df.loc[:, ~df.columns.duplicated()]      # 重複欄名只取第一欄
    if "closed" in rows.columns:
        closed = rows["closed"].astype(str).str.strip()
        rows = rows[rows["closed"].notna() & (closed != "") & (closed.str.lower() != "nan")]
    pnl = pd.to_numeric(rows[pnl_col], errors="coerce")
    finite = pnl[pnl.notna() & pnl.abs().lt(float("inf"))]
    wins = int((finite > 0).sum())
    losses = int((finite < 0).sum())
    ties = int((finite == 0).sum())
    return {
        "total": int(len(finite)),
        "wins": wins,
        "losses": losses,
        "ties": ties,
        "net": float(finite.sum()) if len(finite) else None,
        "skipped": int(len(df) - len(finite)),
    }


def valid_legacy(data):
    if not isinstance(data, dict) or not isinstance(data.get("meta", {}), dict):
        return False
    active = data.get("active_rounds", [])
    if not isinstance(active, list) or not all(isinstance(item, dict) for item in active):
        return False
    counts = [normalize_number(data.get(k)) for k in ("active_rounds_count", "closed_rounds_count")]
    return (all(v is not None and v.is_integer() and v >= 0 for v in counts)
            and counts[0] == len(active) and normalize_number(data.get("total_net_pnl_ntd")) is not None)


def csv_download(df):
    """Keep numbers numeric while exporting user text as plain spreadsheet cells."""
    def plain(value):
        if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
            if normalize_number(value) is None:
                return "'" + value
        return value
    clean = df.map(plain)
    clean.columns = [plain(col) for col in clean.columns]
    return clean.to_csv(index=False).encode("utf-8-sig")


def _read_text_or_error(path: Path) -> tuple[str | None, str | None]:
    """唯讀讀檔；權限或編碼錯誤回傳原因，不讓整個頁面崩潰."""
    if not path.exists():
        return None, None
    try:
        return path.read_text(encoding="utf-8"), None
    except (OSError, UnicodeDecodeError) as exc:
        return None, f"UNREADABLE ({type(exc).__name__})"


def _is_dark_mode() -> bool:
    try:
        ud = st.session_state.get("user_data", {})
        if isinstance(ud, dict):
            return "深空曜石" in str(ud.get("ui_theme", ""))
    except Exception:
        pass
    return False


def _inject_sim_monitor_css() -> None:
    dark = _is_dark_mode()
    if dark:
        c = {
            "bg": "#151B23", "sub": "#151B23", "bdr": "#252F3D",
            "sbdr": "#252F3D", "tp": "#F0F3F6", "ts": "#CBD5E1", "tm": "#9AA5B4",
            # V11.7：深色多空色保留 #F87171／#34D399（dataviz 驗證：紅綠色盲 ΔE 3.5→6.5，對比 ≥5.3:1，並以盈／虧文字輔助）
            "acc": "#56B4C6", "up": "#F87171", "dn": "#34D399", "sh": "0 1px 2px rgba(0,0,0,0.28)",
        }
    else:
        c = {
            "bg": "#FFFFFF", "sub": "#FFFFFF",
            "bdr": "#E2E5E9", "sbdr": "#E2E5E9", "tp": "#14171A", "ts": "#525A65",
            "tm": "#57606A", "acc": "#0F5C6E", "up": "#C8233F", "dn": "#037D58", "sh": "0 1px 2px rgba(20,23,26,0.04)",
        }
    st.markdown(
        f"""
        <style>
        .sm-hero {{
            background: {c['bg']}; border: 1px solid {c['bdr']}; border-radius: 12px;
            padding: 14px 16px; margin-bottom: 10px; box-shadow: {c['sh']};
        }}
        .sm-title {{ font-size: 0.98rem; font-weight: 700; letter-spacing: -0.015em; color: {c['tp']}; }}
        .sm-sub {{ font-size: 0.78rem; color: {c['ts']}; margin-top: 3px; line-height: 1.5; }}
        .sm-grid {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; margin-bottom: 10px; }}
        .sm-box {{
            background: {c['sub']}; border: 1px solid {c['sbdr']}; border-radius: 10px;
            padding: 10px 12px; box-shadow: {c['sh']};
        }}
        .sm-lbl {{ font-size: 0.74rem; color: {c['tm']}; font-weight: 600; }}
        .sm-val {{ font-size: 1.05rem; font-weight: 700; color: {c['tp']}; margin-top: 2px; font-family: "JetBrains Mono", ui-monospace, monospace; font-variant-numeric: tabular-nums; }}
        .sm-meta {{ font-size: 0.74rem; color: {c['ts']}; margin-top: 2px; font-family: "JetBrains Mono", ui-monospace, monospace; font-variant-numeric: tabular-nums; }}
        .sm-up {{ color: {c['up']}; }}
        .sm-dn {{ color: {c['dn']}; }}
        @media (max-width: 400px) {{ .sm-grid {{ grid-template-columns: 1fr; }} }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def _auto_find_local_file(rel_candidates: list[str]) -> Path | None:
    for rel in rel_candidates:
        p = (BASE_DIR / rel).resolve()
        if p.exists() and p.is_file():
            return p
    return None


def _auto_find_v22_data_dir() -> Path | None:
    for rel in (
        "../TWQuant/data",
        "../TWQuant-v2.4-RC/data",
        "../TWQuant-v2.3-RC/data",
        "../TWQuant-v2.2/data",
        "../TWQuant-v2.2-unified/data",
        "../TWQuant-v2.1-RC2/data",
        "data",
    ):
        p = (BASE_DIR / rel).resolve()
        if p.exists() and p.is_dir() and ((p / "A.json").exists() or (p / "B.json").exists()):
            return p
    return None


def _render_account_csv(plan: str, cp: Path) -> None:
    if cp.exists() and pd is not None:
        try:
            df_c = pd.read_csv(cp)
            if not df_c.empty:
                st.dataframe(df_c.tail(20), use_container_width=True, hide_index=True)
                st.download_button(
                    f"💾 下載 {plan} 帳戶對帳 CSV",
                    data=csv_download(df_c),
                    file_name=f"{plan}.csv",
                    mime="text/csv",
                    use_container_width=True,
                    key=f"v116_v22_dl_{plan}",
                )
        except Exception as exc:
            st.warning(f"⚠️ `{cp.name}` 讀取失敗：{exc}")


def _render_v22_accounts(data_dir: Path) -> bool:
    """唯讀渲染 TWQuant v2.2 原生 A/B 雙帳戶狀態（data/A.json, B.json, A.csv, B.csv, *.audit.json）."""
    found_any = False
    for plan, title in (("A", "A 帳戶｜台股 2330 模擬放空"), ("B", "B 帳戶｜微型臺指 TMF 日夜盤")):
        sp = data_dir / f"{plan}.json"
        ap = data_dir / f"{plan}.audit.json"
        cp = data_dir / f"{plan}.csv"
        if not sp.exists() and not cp.exists():
            continue
        found_any = True
        status_txt, status_err = _read_text_or_error(sp)
        audit_txt, audit_err = _read_text_or_error(ap)
        if audit_err:
            audit_txt = "{"  # 交給嚴格解析標成 CORRUPT
        view = parse_v22_account_status(plan, status_txt, audit_txt)
        if status_err:
            view = {"plan": plan, "unavailable": True, "reason": status_err, "audit": view.get("audit")}

        st.markdown(f"#### 🤖 {title}")
        if view["unavailable"]:
            st.error(f"⚠️ 無法讀取 `{plan}.json`（{view['reason']}），請勿誤判為零獲利或空帳。")
            _render_account_csv(plan, cp)     # 狀態檔壞了，對帳檔仍可看
            continue

        hb = view["heartbeat"]
        if hb["stale"]:
            st.warning(f"{hb['badge']} — 過期快照不可視為正常交易。")
        if view["pending"]:
            st.warning(f"🔒 跨日待平倉（PENDING_EXIT）：原時段 {', '.join(view['pending'])}")
        if view["audit"] and view["audit"].get("status") == "MISMATCH":
            st.error(f"🚨 盤後一致性稽核異常：`{escape(view['audit_label'])}`")

        d_txt, d_cls = format_signed_ntd(view["day_net"])
        w_txt, w_cls = format_signed_ntd(view["week_net"])
        m_txt, m_cls = format_signed_ntd(view["mark"])
        st.markdown(
            f"""
            <div class="sm-grid">
                <div class="sm-box">
                    <div class="sm-lbl">當日 / 當週已實現淨損益</div>
                    <div class="sm-val {d_cls}">{d_txt}</div>
                    <div class="sm-meta">單週：<span class="{w_cls}">{w_txt}</span> ｜ 浮動：<span class="{m_cls}">{m_txt}</span></div>
                </div>
                <div class="sm-box">
                    <div class="sm-lbl">風控狀態 / 對帳稽核</div>
                    <div class="sm-val">{escape(view['gate_label'])}</div>
                    <div class="sm-meta">事件：{escape(view['event'])} ｜ 稽核：{escape(view['audit_label'])} ｜ {hb['badge']}</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        _render_account_csv(plan, cp)
    return found_any


def _cents(raw: Any) -> float | None:
    """帳本以「分」儲存；缺欄位回傳 None，不以 0 代替。"""
    v = normalize_number(raw)
    return None if v is None else v / 100


def parse_auto_status_v28(data: Any) -> dict[str, Any] | None:
    """R11.4：TWQuant v2.8 本機自動模擬 data/paper_auto/auto_status.json（唯讀）。

    帳本金額以「分」儲存（×100），這裡換回元；欄位缺漏或型別不符時回傳 None，不顯示誤導性的零。"""
    if not isinstance(data, dict) or not isinstance(data.get("books"), dict) or data.get("simulation") is not True:
        return None
    rows = []
    for key, b in data["books"].items():
        if not isinstance(b, dict):
            return None
        vals = [normalize_number(b.get(k)) for k in ("cash", "net_realized", "unrealized")]
        if any(v is None for v in vals):
            return None
        rows.append({"帳本": str(b.get("label") or key), "軌道": {"dt": "當沖", "ms": "融券"}.get(b.get("track"), str(b.get("track"))),
                     "現金（元）": vals[0] / 100, "已實現淨損益（元）": vals[1] / 100, "未實現（元）": vals[2] / 100,
                     "持倉檔數": int(normalize_number(b.get("positions")) or 0),
                     "成交筆數": int(normalize_number(b.get("fills")) or 0),
                     "拒單筆數": int(normalize_number(b.get("rejects")) or 0)})
    fut = data.get("futures") if isinstance(data.get("futures"), dict) else {}
    recent = [e for e in data.get("recent") or [] if isinstance(e, dict)]
    kinds: dict[str, int] = {}
    for e in recent:
        kinds[str(e.get("kind"))] = kinds.get(str(e.get("kind")), 0) + 1
    return {"time": str(data.get("time") or ""), "rows": rows,
            "fut_equity": _cents(fut.get("equity")),
            "fut_net": _cents(fut.get("net_realized")),
            "fut_halt": fut.get("halt_new") if isinstance(fut.get("halt_new"), bool) else None, "kinds": kinds, "recent": recent[-10:]}


def _render_auto_status_v28(view: dict[str, Any]) -> None:
    hb = classify_heartbeat(view["time"] or None)
    st.markdown("#### 🤖 TWQuant v2.8 自動模擬（101 檔＋台指期）")
    st.caption(f"狀態檔時間：{view['time'] or '★待核對'}　{hb.get('badge', '')}　·　只讀檔案，不連券商、不下實單")
    if hb.get("stale"):
        st.warning("狀態檔不是最新的：模擬程式可能已停止或電腦休眠，下方數字是最後一次的快照。")
    if pd is not None:
        st.dataframe(pd.DataFrame(view["rows"]), hide_index=True, use_container_width=True)
    c1, c2, c3 = st.columns(3)
    c1.metric("期貨帳權益（元）", "★待核對" if view["fut_equity"] is None else f"{view['fut_equity']:,.0f}")
    c2.metric("期貨已實現淨損益（元）", format_signed_ntd(None if view["fut_net"] is None else round(view["fut_net"]))[0])
    c3.metric("期貨新倉", "★待核對" if view["fut_halt"] is None else "暫停" if view["fut_halt"] else "允許")
    if view["kinds"]:
        st.caption("最近 30 筆事件：" + "、".join(f"{k} {v}" for k, v in sorted(view["kinds"].items())))
    if view["kinds"].get("FETCH_ERROR", 0) >= 10:
        st.warning("最近事件多數是行情取得失敗（FETCH_ERROR），開盤區間可能無法成形，當天不會進場。")


def _render_v22_upload(view: dict[str, Any]) -> None:
    hb = view["heartbeat"]
    if hb["stale"]:
        st.warning(f"{hb['badge']} — 過期快照不可視為正常交易。")
    if view["pending"]:
        st.warning(f"🔒 跨日待平倉（PENDING_EXIT）：原時段 {', '.join(view['pending'])}")
    if view["issue"] or view["errors"]:
        st.warning(f"模擬程式告警：{view['issue'] or '未註明'}（錯誤 {view['errors']} 次）")
    d_txt, d_cls = format_signed_ntd(view["day_net"])
    w_txt, w_cls = format_signed_ntd(view["week_net"])
    st.markdown(
        f"""
        <div class="sm-grid">
            <div class="sm-box">
                <div class="sm-lbl">帳戶 {escape(view['plan'])} 當日 / 當週已實現</div>
                <div class="sm-val {d_cls}">{d_txt}</div>
                <div class="sm-meta">單週：<span class="{w_cls}">{w_txt}</span> ｜ 浮動：{format_signed_ntd(view["mark"])[0]}</div>
            </div>
            <div class="sm-box">
                <div class="sm-lbl">風控 / 心跳狀態</div>
                <div class="sm-val">{escape(view['gate_label'])}</div>
                <div class="sm-meta">事件：{escape(view['event'])} ｜ {hb['badge']}</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_sim_monitor_panel_mode() -> None:
    """渲染 V11.6.1 本機模擬自動交易唯讀監控面板（模組 43｜相容 TWQuant v2.2 與 LocalSim）."""
    _inject_sim_monitor_css()

    st.markdown(
        """
        <div class="sm-hero">
            <div class="sm-title">🤖 本機模擬自動交易・唯讀監控面板（V11.8.2 模組 43）</div>
            <div class="sm-sub">
                🛡️ <b>嚴格雙軌隔離</b>：本網頁僅唯讀檢視 <code>TWQuant</code> 匯出之狀態與對帳檔，不存放任何券商憑證、不開啟 SQLite 亦不觸發實盤下單。任何模擬結果均不作為實單啟用依據。
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # 1. 優先偵測 TWQuant v2.2 原生 A/B 帳本輸出
    v22_dir = _auto_find_v22_data_dir()
    rendered_v22 = False
    if v22_dir is not None:
        st.caption(f"🟢 已自動連線 TWQuant 唯讀資料夾：`{v22_dir.parent.name}/data/`")
        rendered_v22 = _render_v22_accounts(v22_dir)
        if rendered_v22:
            st.divider()

    # 2. 相容 LocalSim live_status.json / daily_rounds_reconcile.csv 與雲端手機上傳
    local_status = _auto_find_local_file([
        "data/paper_auto/auto_status.json",
        "state/live_status.json",
        "../TWQuantAutoTrader/state/live_status.json",
        "../TWQuant/data/paper_auto/auto_status.json",
    ])
    local_csv = _auto_find_local_file([
        "logs/daily_rounds_reconcile.csv",
        "../TWQuantAutoTrader/logs/daily_rounds_reconcile.csv",
    ])

    c_up1, c_up2 = st.columns(2)
    with c_up1:
        up_json = st.file_uploader("📂 上傳 auto_status.json / A.json / B.json / live_status.json（選填）", type=["json"], key="v116_sm_up_json")
    with c_up2:
        up_csv = st.file_uploader("📂 上傳 A.csv / B.csv / daily_rounds_reconcile.csv（選填）", type=["csv"], key="v116_sm_up_csv")

    status_data: dict[str, Any] | None = None
    if up_json is not None:
        try:
            raw_text = up_json.getvalue().decode("utf-8-sig")
            status_data = strict_json_loads(raw_text)
            if not isinstance(status_data, dict):
                raise ValueError("JSON 根節點必須為物件")
        except Exception as exc:
            status_data = None
            st.error(f"⚠️ JSON 解析失敗（已拒絕損毀或含 NaN/Infinity 檔案）：{exc}")
    elif local_status is not None:
        try:
            status_data = strict_json_loads(local_status.read_text(encoding="utf-8"))
            st.caption(f"🟢 已自動連線本機唯讀狀態檔：`{local_status.name}`")
        except Exception as exc:
            st.error(f"⚠️ 本機狀態檔損毀（不顯示誤導性零獲利）：{exc}")
            status_data = None

    df_rounds: Any = None
    if up_csv is not None and pd is not None:
        try:
            up_csv.seek(0)
            df_rounds = pd.read_csv(up_csv)
        except Exception as exc:
            st.error(f"CSV 解析失敗：{exc}")
    elif local_csv is not None and pd is not None:
        try:
            df_rounds = pd.read_csv(local_csv)
        except Exception:
            df_rounds = None

    if status_data is None and df_rounds is None and not rendered_v22:
        st.info(
            "💡 尚未偵測到本機 `data/paper_auto/auto_status.json`、`data/A.json`、`data/B.json` 或 `state/live_status.json`。\n\n"
            "• **本機檢視**：將本專案與 `TWQuant` 置於同層目錄，即可唯讀自動顯示 A/B 雙帳戶狀態。\n"
            "• **雲端手機檢視**：點擊上方按鈕上傳 `A.json`、`B.json`、`live_status.json` 或對帳 CSV 即可即時呈現。"
        )
        return

    # R11.4：TWQuant v2.8 自動模擬 auto_status.json
    v28 = parse_auto_status_v28(status_data) if status_data is not None else None
    if v28 is not None:
        _render_auto_status_v28(v28)
        status_data = None              # 已顯示；繼續往下畫同時上傳的對帳 CSV
    if status_data is not None and "books" in status_data:
        st.error("auto_status.json 欄位不完整或型別不符，暫不顯示（不以零代替）。")
        status_data = None

    # 若上傳的是 TWQuant v2.2 格式（含 plan + gate + time）
    if status_data is not None and ("plan" in status_data or "gate" in status_data):
        plan = str(status_data.get("plan") or "").strip().upper()
        if not plan:                    # 舊檔沒有帳戶欄位時，用檔名 A.json／B.json 判斷
            m = re.match(r"([AB])(?=[^A-Za-z]|$)", str(getattr(up_json, "name", "")).upper())
            plan = m.group(1) if m else "?"
        view = parse_v22_account_status(plan, json.dumps(status_data))
        if view["unavailable"]:
            st.error("狀態格式異常，請核對帳戶與欄位。" + ("（檔案沒有帳戶欄位，檔名請用 A.json 或 B.json）" if plan == "?" else ""))
        else:
            _render_v22_upload(view)
    elif status_data is not None and not valid_legacy(status_data):
        st.error("無法辨識模擬狀態或欄位異常，請確認來源。")
    elif status_data is not None:
        act_cnt = int(normalize_number(status_data.get("active_rounds_count")) or 0)
        cls_cnt = int(normalize_number(status_data.get("closed_rounds_count")) or 0)
        tot_txt, pnl_cls = format_signed_ntd(status_data.get("total_net_pnl_ntd"))
        upd_at = str(status_data.get("updated_at") or "★待核對")
        mode_lbl = str((status_data.get("meta") or {}).get("mode", "local_sim"))
        hb = classify_heartbeat(status_data.get("updated_at"))
        if hb["stale"]:
            st.warning(f"{hb['badge']} — 過期快照不可視為正常交易。")

        st.markdown(
            f"""
            <div class="sm-grid">
                <div class="sm-box">
                    <div class="sm-lbl">模擬盤累計淨損益（扣費）</div>
                    <div class="sm-val {pnl_cls}">{tot_txt}</div>
                    <div class="sm-meta">模式：{escape(mode_lbl)}</div>
                </div>
                <div class="sm-box">
                    <div class="sm-lbl">進行中 / 已完成局數</div>
                    <div class="sm-val">{act_cnt} 局 / {cls_cnt} 局</div>
                    <div class="sm-meta">更新：{escape(upd_at[:19])}</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        active_list = status_data.get("active_rounds", [])
        st.markdown("##### 📌 進行中模擬倉位（虛擬籃子即時狀態）")
        if active_list and pd is not None:
            st.dataframe(pd.DataFrame(active_list), use_container_width=True, hide_index=True)
        else:
            st.caption("目前空手（無進行中模擬持倉）。")

    if df_rounds is not None and not df_rounds.empty:
        st.markdown("##### 📋 每日模擬對帳明細（最近 20 局與一鍵下載）")
        pnl_col = "net_pnl_ntd" if "net_pnl_ntd" in df_rounds.columns else ("net" if "net" in df_rounds.columns else None)
        if pnl_col is not None:
            rs = round_stats(df_rounds, pnl_col)
            sum_txt, _ = format_signed_ntd(rs["net"])
            if rs["total"]:
                wr = rs["wins"] / rs["total"] * 100.0
                skip_txt = f"｜ 未平倉／無效列 {rs['skipped']} 列不計" if rs["skipped"] else ""
                st.caption(
                    f"已平倉 **{rs['total']}** 局 ｜ 勝率 **{wr:.1f}%**（{rs['wins']} 勝 / {rs['losses']} 負 / {rs['ties']} 平）"
                    f"｜ 扣費合計 **{sum_txt}** {skip_txt}"
                )
            else:
                st.caption("尚無已平倉局數，勝率 ★待核對。")
            try:
                from desk_ui import visual_hub as _vh
                _sm_dark = "深空曜石" in str((st.session_state.get("user_data") or {}).get("ui_theme", ""))
                _fig_eq = _vh.plotly_sim_equity_fig(df_rounds, pnl_col, dark=_sm_dark)
                if _fig_eq is not None:
                    st.plotly_chart(_fig_eq, width="stretch", config={"displayModeBar": False})
            except Exception:
                pass

        st.dataframe(df_rounds.tail(20), use_container_width=True, hide_index=True)
        st.download_button(
            "💾 一鍵下載當日模擬對帳 CSV",
            data=csv_download(df_rounds),
            file_name="daily_rounds_reconcile.csv",
            mime="text/csv",
            use_container_width=True,
            key="v116_sm_dl_csv",
        )
