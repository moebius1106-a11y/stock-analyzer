"""R10「⭐ 我的清單」：把內建 101 檔變成自己的監控清單（Muse 規格第 18 章）。

- 清單只放代號順序（session_state["mqd_watch_codes"]），並寫入瀏覽器 localStorage 的 mqd_watch，
  下次開站自動帶回；伺服器端不保存。
- 一鍵戰報依清單產出；清單外的代號當自選股加入。已下市代號可留在清單，但只顯示下市說明。
- 匯出／匯入 JSON：{"app": "stock-analyzer", "version": 1, "watch": ["2330", ...]}，匯入時逐項驗證。
"""
from __future__ import annotations

import json
import re

import streamlit as st

from desk_ui import policy

REFRESH_REVISION = "11120-r125b"
KEY = "mqd_watch_codes"
APP = "stock-analyzer"
MAX_CODES = 200
MAX_IMPORT_BYTES = 64 * 1024
_CODE_RE = re.compile(r"[0-9]{4,6}[A-Z]?")


def default_codes() -> list[str]:
    return [s[0] for s in policy.WATCHLIST_78]


def clean_codes(items) -> list[str]:
    """去空白、轉大寫、去重、只留台股代號格式，最多 200 檔。"""
    out: list[str] = []
    for x in items or []:
        c = str(x or "").strip().upper()
        if c.endswith((".TW", ".TWO")):
            c = c.rsplit(".", 1)[0]
        if _CODE_RE.fullmatch(c) and c not in out:
            out.append(c)
        if len(out) >= MAX_CODES:
            break
    return out


def export_json(codes) -> str:
    return json.dumps({"app": APP, "version": 1, "watch": list(codes)}, ensure_ascii=False)


def parse_import(raw: bytes | str) -> list[str]:
    """驗證匯入檔；格式不對時拋出 ValueError（訊息給使用者看）。"""
    if isinstance(raw, bytes):
        if len(raw) > MAX_IMPORT_BYTES:
            raise ValueError("檔案超過 64 KB，不是本站匯出的清單")
        raw = raw.decode("utf-8-sig", errors="strict")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        raise ValueError("不是有效的 JSON 檔") from e
    watch = data.get("watch") if isinstance(data, dict) else data if isinstance(data, list) else None
    if not isinstance(watch, list):
        raise ValueError("找不到清單內容（需要 watch 陣列）")
    codes = clean_codes(watch)
    if not codes:
        raise ValueError("清單裡沒有可用的台股代號")
    return codes


def current() -> list[str]:
    codes = st.session_state.get(KEY)
    return list(codes) if isinstance(codes, list) and codes else default_codes()


def is_custom() -> bool:
    return isinstance(st.session_state.get(KEY), list) and bool(st.session_state.get(KEY))


def save(codes) -> None:
    codes = clean_codes(codes)
    if codes == default_codes():
        st.session_state.pop(KEY, None)
        st.session_state["mqd_store_cmd"] = {"clear_watch": True}
    else:
        st.session_state[KEY] = codes
        st.session_state["mqd_store_cmd"] = {"watch_json": export_json(codes)}


def restore_from_browser(stored) -> None:
    """開站時由瀏覽器 localStorage 帶回清單（只在本次工作階段第一次）。"""
    if st.session_state.get("_mqd_watch_restored") or not isinstance(stored, dict):
        return
    st.session_state["_mqd_watch_restored"] = True
    raw = stored.get("watch")
    if raw and KEY not in st.session_state:
        try:
            st.session_state[KEY] = parse_import(raw)
        except ValueError:
            pass


def _name(code, names) -> str:
    for s in policy.WATCHLIST_78:
        if s[0] == code:
            return s[2]
    return (names or {}).get(f"{code}.TW") or (names or {}).get(f"{code}.TWO") or code


def render(stock_names=None) -> None:
    codes = current()
    builtin = {s[0]: s for s in policy.WATCHLIST_78}
    st.markdown(f"### ⭐ 我的清單　<span style='opacity:.7;font-size:1rem'>{len(codes)} 檔"
                f"{'（自訂）' if is_custom() else '（預設 101 檔）'}</span>", unsafe_allow_html=True)
    st.caption("清單存在你這台瀏覽器（localStorage），伺服器不保存；換裝置請用下方匯出／匯入。"
               "一鍵戰報會依這份清單產出。")

    c1, c2 = st.columns([3, 1])
    typed = c1.text_input("加入代號（可多個，逗號或空白分隔）", key="ml_add_text", max_chars=200,
                          placeholder="例如 2881, 2882 00878")
    if c2.button("加入", key="ml_add_btn", type="primary", use_container_width=True):
        new = clean_codes(re.split(r"[\s,，、]+", typed or ""))
        added = [c for c in new if c not in codes]
        if added:
            save(codes + added)
            st.toast(f"已加入 {len(added)} 檔：{'、'.join(added[:8])}")
            st.rerun()
        else:
            st.warning("沒有新的有效代號（4–6 碼數字，可帶一個英文字母）。")

    groups = list(dict.fromkeys(s[3] for s in policy.WATCHLIST_78))
    g1, g2 = st.columns([3, 1])
    grp = g1.selectbox("快速加入整組", groups, format_func=lambda g: dict(policy.GROUP_TITLES).get(g, g), key="ml_grp")
    if g2.button("加入整組", key="ml_grp_btn", use_container_width=True):
        add = [s[0] for s in policy.WATCHLIST_78 if s[3] == grp and s[0] not in codes]
        if add:
            save(codes + add)
            st.rerun()
        st.info("這組已全部在清單裡。")

    labels = {c: f"{c} {_name(c, stock_names)}" for c in codes}
    for c in codes:
        if c in policy.BLOCKED_CODES:
            labels[c] += "（已下市）"
        elif c not in builtin:
            labels[c] += "（自選）"
    drop = st.multiselect("選擇要刪除的代號", codes, format_func=lambda c: labels[c], key="ml_drop")
    d1, d2 = st.columns(2)
    if d1.button(f"刪除已選 {len(drop)} 檔", key="ml_drop_btn", disabled=not drop, use_container_width=True):
        left = [c for c in codes if c not in drop]
        if not left:
            st.warning("清單至少要留一檔；想重來請按「還原預設 101 檔」。")
        else:
            save(left)
            st.session_state.pop("ml_drop", None)
            st.rerun()
    if d2.button("還原預設 101 檔", key="ml_reset", disabled=not is_custom(), use_container_width=True):
        save(default_codes())
        st.rerun()

    with st.expander("調整順序", expanded=False):
        pick = st.selectbox("選一檔", codes, format_func=lambda c: labels[c], key="ml_move_pick")
        m1, m2, m3, m4 = st.columns(4)
        i = codes.index(pick)
        moves = {"置頂": 0, "上移": max(0, i - 1), "下移": min(len(codes) - 1, i + 1), "置底": len(codes) - 1}
        for col, (lbl, to) in zip((m1, m2, m3, m4), moves.items()):
            if col.button(lbl, key=f"ml_mv_{lbl}", use_container_width=True, disabled=to == i):
                lst = list(codes)
                lst.insert(to, lst.pop(i))
                save(lst)
                st.rerun()

    st.markdown("**目前清單**")
    st.markdown(" ".join(f"`{escape_md(labels[c])}`" for c in codes))

    e1, e2 = st.columns(2)
    e1.download_button("⬇️ 匯出 JSON", export_json(codes).encode("utf-8"), file_name="my-watchlist.json",
                       mime="application/json", key="ml_export", use_container_width=True)
    up = e2.file_uploader("⬆️ 匯入 JSON", type=["json"], key="ml_import", label_visibility="collapsed")
    if up is not None and st.session_state.get("_ml_import_id") != up.file_id:
        st.session_state["_ml_import_id"] = up.file_id
        try:
            got = parse_import(up.getvalue())
        except ValueError as e:
            st.error(f"匯入失敗：{e}")
        else:
            save(got)
            st.toast(f"已匯入 {len(got)} 檔")
            st.rerun()


def escape_md(text: str) -> str:
    return str(text).replace("`", "")
