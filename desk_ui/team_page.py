"""R17.4：AI 選股團隊的畫面。白話選股 → 分析師分工 → 多空辯論 → 追蹤。

- 沒有金鑰也能完整使用；有金鑰時可多按一次，請 Gemini 依同一份資料主持討論，回覆會核對數字。
- 技能與追蹤只存在使用者的瀏覽器，伺服器不保存。
"""
from __future__ import annotations

import json
from datetime import datetime
from html import escape

import streamlit as st

from . import chips, policy, team, warroom_ai
from . import chips_page as cp

REFRESH_REVISION = "11120-r174"
NA = "★待核對"
KEY = "mqd_team"
STEPS = ("一句話選股", "團隊研究", "技能與追蹤")
TONE = {"up": "cp-good", "dn": "cp-bad"}
CSS = """<style>
.tm-c{display:flex;flex-wrap:wrap;gap:6px;margin:4px 0 10px}
.tm-r{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px;margin:8px 0 14px}
.tm-r .cp-box h5{display:flex;justify-content:space-between;gap:8px;align-items:center}
.tm-r small{color:var(--qt-ink-2)}.tm-r ul{margin:8px 0 0;padding-left:1.15em;line-height:1.6;font-size:.92rem}.tm-r a{color:var(--qt-accent-ink)}
.tm-j{border:1px solid var(--qt-line);border-left:5px solid var(--qt-accent);border-radius:12px;background:var(--qt-surface);color:var(--qt-ink);padding:14px 16px;margin:8px 0 14px;line-height:1.65}
.tm-j.dn{border-left-color:var(--qt-warn)}.tm-j b{font-size:1.15rem}.tm-j ul{margin:6px 0 0;padding-left:1.2em}
.tm-t{border-top:1px solid var(--qt-line);padding:9px 0;line-height:1.6;font-size:.94rem}.tm-t:first-of-type{border-top:0}
.tm-t p{margin:2px 0 0}.tm-t .q{color:var(--qt-ink-2)}
</style>"""


# ---------------------------------------------------------------- 使用者資料
def data() -> dict:
    d = st.session_state.get(KEY)
    return d if isinstance(d, dict) else team.empty()


def save(d: dict) -> None:
    d = team.clean_state(d)
    st.session_state[KEY] = d
    st.session_state["mqd_store_cmd"] = {**(st.session_state.get("mqd_store_cmd") or {}), "team_json": json.dumps(d, ensure_ascii=False)}


def restore(stored) -> None:
    """開站時由瀏覽器帶回，只在這次連線的第一次。"""
    if st.session_state.get("_mqd_team_restored") or not isinstance(stored, dict):
        return
    st.session_state["_mqd_team_restored"] = True
    if stored.get("team") and KEY not in st.session_state:
        try:
            st.session_state[KEY] = team.clean_state(stored["team"])
        except ValueError:
            pass


def _use(q):
    st.session_state["team_q"] = q


def _study(code):
    st.session_state["team_code"] = code
    st.session_state["team_step"] = STEPS[1]


def _pills(items) -> str:
    return '<div class="tm-c">' + "".join(cp.pill(t, tone) for t, tone in items) + "</div>"


def _val(r, k):
    v = r.get(k)
    if v is None:
        return NA
    return f"{v:,.0f}" if k in ("grow", "rev_run", "div_years", "pe_rank", "high") else f"{v:,.1f}" if k != "px" else f"{v:,.2f}"


def _head(k) -> str:
    name, unit = team.LABEL[k]
    return f"{name}（{unit}）" if unit else name


def track(code, index, why) -> str:
    d, rows = data(), (index or {}).get("rows") or {}
    r, b = rows.get(code) or {}, rows.get("0050") or {}
    if code in [t["code"] for t in d["track"]]:
        return "已經在追蹤清單裡。"
    if len(d["track"]) >= team.MAX_TRACK:
        return f"追蹤清單最多 {team.MAX_TRACK} 檔，請先刪掉幾檔。"
    if not r.get("px") or not b.get("px") or r.get("px_day") != b.get("px_day"):
        return f"{NA}　這檔目前沒有同一天的收盤價可以記錄，今晚更新後再加入。"
    save(dict(d, track=[*d["track"], dict(code=code, day=r["px_day"], px=r["px"], bench=b["px"], why=why)]))
    return ""


# ---------------------------------------------------------------- 1 一句話選股
def _screen(index):
    skills = [(s["name"], s["q"]) for s in data()["skills"]]
    st.session_state.setdefault("team_q", team.EXAMPLES[0][1])
    q = st.text_input("想找什麼樣的公司？", key="team_q", max_chars=team.MAX_TEXT, placeholder="例如：ROE 超過 15%、近三年獲利持續成長、本益比低於 20 倍")
    st.caption("技能（按一下就套用）")
    with st.container(horizontal=True):
        for i, (name, text) in enumerate([*skills, *team.EXAMPLES]):
            st.button(("★ " if i < len(skills) else "") + name, key=f"team_ex_{i}", on_click=_use, args=(text,))
    got = team.parse(q)
    for n in got["notes"]:
        st.warning(n)
    if got["conds"]:
        st.markdown("**我這樣理解你的話**" + _pills([(c["text"], "ac") for c in got["conds"]]), unsafe_allow_html=True)
    if got["unknown"]:
        st.warning("這幾段沒看懂，**沒有拿來篩選**：" + "、".join(f"「{escape(u)}」" for u in got["unknown"]) + "。可以改寫成「指標＋數字」，例如「毛利率 30% 以上」。")
    if not got["conds"]:
        st.info("還沒有可以用的條件。支援：" + "、".join(n for _, n, *_ in team.METRICS) + "、獲利連續成長、營收連續年增、連續配息、外資或投信買賣超、融資增減、創新高，以及資安、台積電擴廠、AI、權值等族群。")
        return
    if not index:
        st.warning(f"{NA}　目前讀不到清單資料，請稍後再試。")
        return
    rows = index["rows"]
    late = [team.LABEL[c["key"]][0] for c in got["conds"] if c["key"] in team.LATER and not any(c["key"] in r for r in rows.values())]
    if late:
        st.info(f"{NA}　「{'、'.join(late)}」是新加入的欄位，要等下一次每晚更新後才有資料。")
    res = team.screen(rows, got["conds"])
    keys = list(dict.fromkeys(c["key"] for c in got["conds"] if c["key"] not in ("group", "etf")))[:5]
    cp.say(f"{res['total']} 檔裡有 {len(res['hit'])} 檔全部符合", f"範圍是本站每日整理的清單，不是全市場；資料日 {index.get('data_date') or NA}。要掃全市場請用「全市場選股」。")
    if res["hit"]:
        a, b = st.columns([3, 1], vertical_alignment="bottom")
        pick = a.selectbox("選一檔交給團隊研究", res["hit"], format_func=lambda c: f"{c} {rows[c]['name']}", key="team_pick")
        b.button("開始研究", key="team_go", type="primary", on_click=_study, args=(pick,), width="stretch")
        st.markdown(cp.table(["股票", "族群", *[_head(k) for k in keys]], [[f"{c} {rows[c]['name']}", cp._clean(rows[c]["group"]), *[_val(rows[c], k) for k in keys]] for c in res["hit"][:30]]), unsafe_allow_html=True)
    if res["near"]:
        with st.expander(f"只差一項的 {len(res['near'])} 檔"):
            st.markdown(cp.table(["股票", "差在哪裡", "目前數字"], [[f"{c} {rows[c]['name']}", m["text"], _val(rows[c], m["key"]) if m["key"] not in ("group", "etf") else cp._clean(rows[c]["group"])] for c, m in res["near"][:20]]), unsafe_allow_html=True)
    if res["blank"]:
        with st.expander(f"資料不齊、沒有列入的 {len(res['blank'])} 檔"):
            st.markdown("、".join(f"{c} {escape(rows[c]['name'])}（缺{'、'.join(team.LABEL[g['key']][0] for g in gap)}）" for c, gap in res["blank"][:40]))


# ---------------------------------------------------------------- 2 團隊研究
def _team_html(t) -> str:
    def line(r):
        name = f'<a href="{escape(r["link"], quote=True)}" target="_blank" rel="noopener noreferrer">{escape(r["text"])}</a>' if str(r.get("link", "")).startswith("https://") else escape(r["text"])
        mark = {"good": "有利", "bad": "留意", "mid": "普通", "na": "缺資料"}[r["state"]]
        head = f"<small>{escape(r['name'])}</small>　" if r.get("link") else f"<b>{escape(r['name'])}</b>（{mark}）　"
        return f"<li>{head}{name}</li>"
    return (f'<div class="cp-box"><h5><span>{escape(t["role"])}</span><span class="cp-tag {TONE.get(t["tone"], "")}">{escape(t["word"])}</span></h5>'
            f'<small>{escape(t["ask"])}</small><ul>{"".join(map(line, t["rows"]))}</ul></div>')


def _debate_html(talk) -> str:
    def side(title, items, label, empty):
        body = "".join(f'<div class="tm-t"><b>{escape(b["name"])}</b>　<small>{escape(b["role"])}</small><p>{escape(b["text"])}</p><p class="q">{label}：{escape(b["reply"])}</p></div>' for b in items)
        return f'<div class="cp-box"><h5><span>{title}</span></h5>{body or f"<p>{empty}</p>"}</div>'
    return ('<div class="tm-r">' + side("多方研究員", talk["bull"], "反方質疑", "沒有任何一項達到有利門檻。")
            + side("反方研究員", talk["bear"], "多方回應", "沒有任何一項達到留意門檻，但不代表沒有風險。") + "</div>")


def _research(index, key_fn, news_fn, on_diag):
    from .chips_job import universe
    names = {c: n for c, _, n, *_ in universe()}
    want = st.session_state.pop("team_code", None)
    if want in names:
        st.session_state["team_sel"] = want
    st.session_state.setdefault("team_sel", "2330")
    code = st.selectbox("研究哪一檔", list(names), format_func=lambda c: f"{c} {names[c]}", key="team_sel")
    try:
        stock = cp.load_stock(code)
    except Exception:
        st.warning(f"{NA}　目前讀不到 {code} 的籌碼與財報，請稍後再試。")
        return
    try:
        price = cp.price_pack(code)
    except Exception:
        price = None
    news = None
    if news_fn:
        try:
            news = [a for a in news_fn(f"{names[code].lstrip('★').rstrip('*')} {code}") if isinstance(a, dict)] or None
        except Exception:
            news = None
    now = datetime.now(cp.TAIPEI)
    x, etf = cp.full_facts(stock, price, index, now.date())
    crew = team.analysts(stock, price, x, etf, news)
    talk = team.debate(crew, x)
    alerts = (index or {}).get("alerts")
    lines = chips.alert_lines((alerts or {}).get(code), now.date()) if alerts is not None else []
    ref = team.referee(crew, x, etf, lines, cp.lag(x["day"], now))
    st.markdown(cp.header(code, names[code], price, x, now), unsafe_allow_html=True)
    st.markdown(f'<div class="tm-j {"dn" if ref["tone"] == "dn" else ""}" role="note">風險管理員排的研究順序：<b>{escape(ref["level"])}</b><ul>{"".join(f"<li>{escape(w)}</li>" for w in ref["why"])}</ul>'
                f'<small>有利 {ref["good"]}・留意 {ref["bad"]}・缺資料 {ref["na"]}。只決定先研究誰，不是買賣建議；能不能進場與防守價，以個股頁的主結論為準。</small></div>', unsafe_allow_html=True)
    if alerts is None:
        st.caption(f"處置與注意股公告：{NA}")
    a, b = st.columns(2)
    if on_diag:
        a.button("看主結論與防守價", key="team_diag", on_click=on_diag, args=(code,), width="stretch")
    if b.button("加入追蹤", key="team_track", width="stretch"):
        msg = track(code, index, f"研究順序：{ref['level']}")
        if msg:
            st.info(msg)
        else:
            st.toast(f"已開始追蹤 {code} {names[code]}")
            st.rerun()
    st.markdown("#### 五位分析師")
    st.markdown('<div class="tm-r">' + "".join(map(_team_html, crew)) + "</div>", unsafe_allow_html=True)
    st.markdown("#### 多空辯論")
    st.markdown(_debate_html(talk), unsafe_allow_html=True)
    if talk["todo"]:
        st.markdown("**下決定前還要查**：" + "、".join(map(escape, talk["todo"])) + "。")
    _ai(code, team.pack(code, names[code], x, crew, talk, ref), key_fn)


def _ai(code, facts, key_fn):
    key = key_fn() if key_fn else ""
    prompt = f"{team.TASK}\n\n```json\n{json.dumps(facts, ensure_ascii=False, indent=1)}\n```"
    with st.expander("請 AI 主持這場辯論（選用）"):
        st.caption("把上面的數字交給 Gemini，由它扮演多方、反方與風險管理員。按下才會呼叫，回覆會自動核對數字。")
        if key and st.button("開始 AI 辯論", key="team_ai_run", type="primary", width="stretch"):
            import ai_research_agents as hub
            import gemini_client
            with st.spinner("三位研究員討論中…"):
                try:
                    used, text = hub.ask_gemini(key, str(st.session_state.get("gemini_model_choice", "")), team.SYSTEM, prompt)
                    st.session_state["team_ai"] = dict(code=code, ok=True, text=text, used=used, issues=warroom_ai.review(text, facts))
                except gemini_client.GeminiError as exc:
                    st.session_state["team_ai"] = dict(code=code, ok=False, text=f"AI 暫時無法回應（{exc}）。上面的規則辯論不受影響。")
        if not key:
            st.info("尚未設定 Gemini 金鑰。上面的內容不需要金鑰；要用這項功能，請到「系統設定 → 主題與設定」填入。")
        got = st.session_state.get("team_ai")
        if got and got["code"] == code:
            if got["ok"]:
                for line in got["issues"]:
                    st.warning(f"⚠️ {line.replace('戰報資料', '這份資料')}")
                if not got["issues"]:
                    st.caption("✅ 已核對：文中的數字都能在資料裡找到。")
                st.markdown(got["text"])
                st.caption(f"由 {got['used']} 產生，不改變上面的規則結論。")
            else:
                st.warning(got["text"])
        if st.toggle("顯示分析包（可貼到其他 AI）", key="team_pack"):
            import gemini_client
            st.code(f"{gemini_client.COMPLIANCE_RULE}\n{team.SYSTEM}\n\n{prompt}", language="text")


# ---------------------------------------------------------------- 3 技能與追蹤
def _keep(index):
    d = data()
    st.markdown("#### 我的選股技能")
    st.caption(f"把常用的條件取個名字，之後一鍵套用。最多 {team.MAX_SKILLS} 個，存在這台瀏覽器。")
    with st.form("team_skill", clear_on_submit=True):
        name = st.text_input("技能名稱", max_chars=20, placeholder="例如：便宜成長股")
        text = st.text_input("條件", max_chars=team.MAX_TEXT, placeholder="例如：營收成長 20% 以上，本益比低於 15 倍")
        if st.form_submit_button("儲存技能"):
            got = team.parse(text)
            if not name.strip() or not got["conds"]:
                st.warning("請填名稱，並至少寫一個看得懂的條件。")
            elif got["unknown"]:
                st.warning("這幾段看不懂，先改寫再存：" + "、".join(got["unknown"]))
            elif len(d["skills"]) >= team.MAX_SKILLS:
                st.warning("技能已滿，請先刪除一個。")
            else:
                save(dict(d, skills=[*[s for s in d["skills"] if s["name"] != name.strip()], dict(name=name, q=text)]))
                st.rerun()
    for i, s in enumerate(d["skills"]):
        a, b = st.columns([4, 1], vertical_alignment="center")
        a.markdown(f"**{escape(s['name'])}**　{escape(s['q'])}")
        if b.button("刪除", key=f"team_sk_{i}", width="stretch"):
            save(dict(d, skills=[x for x in d["skills"] if x is not s]))
            st.rerun()
    st.markdown("#### 追蹤結果")
    res = team.results(d["track"], (index or {}).get("rows") or {})
    if not res:
        st.info("還沒有追蹤的股票。在「團隊研究」按「加入追蹤」，之後會用收盤價和 0050 比較。")
    else:
        done = [r for r in res if r["ret"] is not None]
        if done:
            win = sum(r["ret"] > r["bench_ret"] for r in done)
            cp.say(f"{len(done)} 檔有結果，{win} 檔贏過同期 0050", "用收盤價計算，不含股利、手續費與稅。檔數少、時間短時，輸贏多半是運氣。" if len(done) < 30 else "用收盤價計算，不含股利、手續費與稅。")
        pct = lambda v: "還沒有新收盤" if v is None else (v, f"{v:+.1f}%")
        st.markdown(cp.table(["股票", "加入日", "當時價", "現價", "漲跌", "同期 0050", "加入原因"], [[f"{r['code']} {r['name']}", r["day"], f"{r['px']:,.2f}", NA if r["now"] is None else f"{r['now']:,.2f}", NA if r["state"] == "na" else pct(r["ret"]), NA if r["state"] == "na" else pct(r["bench_ret"]), r["why"]] for r in res]), unsafe_allow_html=True)
        drop = st.multiselect("停止追蹤", [r["code"] for r in res], format_func=lambda c: next(f"{c} {r['name']}" for r in res if r["code"] == c), key="team_drop")
        if st.button("移除所選", key="team_drop_go", disabled=not drop):
            save(dict(d, track=[t for t in d["track"] if t["code"] not in drop]))
            st.session_state.pop("team_drop", None)
            st.rerun()
    with st.expander("備份或換裝置"):
        st.download_button("匯出技能與追蹤", json.dumps(d, ensure_ascii=False).encode("utf-8"), file_name="ai-team.json", mime="application/json", key="team_out")
        up = st.file_uploader("匯入", type=["json"], key="team_in")
        if up is not None and st.session_state.get("_team_in_id") != up.file_id:
            st.session_state["_team_in_id"] = up.file_id
            try:
                save(team.clean_state(up.getvalue()))
            except ValueError as e:
                st.error(f"匯入失敗：{e}")
            else:
                st.rerun()


def render(key_fn=None, news_fn=None, on_diag=None) -> None:
    st.markdown("### 🧑‍🔬 AI 選股團隊")
    st.markdown(cp.CSS + CSS, unsafe_allow_html=True)
    st.session_state.setdefault("team_step", STEPS[0])
    step = st.radio("步驟", STEPS, horizontal=True, key="team_step", label_visibility="collapsed")
    try:
        index = cp.load_index()
    except Exception:
        index = None
    if step == STEPS[0]:
        _screen(index)
    elif step == STEPS[1]:
        _research(index, key_fn, news_fn, on_diag)
    else:
        _keep(index)
    with st.expander("這個團隊怎麼運作、有什麼限制"):
        st.markdown(f"""- **不用金鑰就能用**：選股、分析師與辯論都由固定規則產生，同樣的資料永遠得到同樣的結果。
- **範圍**：{len(policy.WATCHLIST)} 檔清單中有資料的股票，不是全市場。
- **辯論**：每個有利條件都會被質疑，質疑只用手上的數字；沒有數字可以反駁時會直接承認。
- **新聞**：只看標題，沒有讀內文，不列入有利或留意。
- **沒有回測**：這些條件沒有證明能賺錢。追蹤功能從你加入的那天開始記，不會回頭補算。
- 分工與辯論的想法參考公開的多代理研究專案，本站程式與規則都是自己寫的。""")
