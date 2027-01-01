"""R10：Muse 視覺方向（Muse Quant Desk 規格 v2.0 第 15–19 章）移植到 Streamlit 決策站。

- 主題「深空曜石・Muse 玻璃流光」：名稱含「深空曜石」，所以全站深色元件自動沿用；再疊加 Muse 的
  深空底、玻璃卡片、流光邊框、青紫互動色。預設主題仍為亮白（使用者決定）。
- 粒子流場：四檔（關／低／中／高），預設低。particles() 可接受上漲比例與燈號，本版尚未接行情：紅綠各半、固定流速，僅為背景氛圍。
- 導覽三路徑（新手 6 步／進階 4 步／老手 3 步）、白話名詞字典 12 詞、每頁三段提示列。
- 瀏覽器保存：localStorage 前綴 mqd_（mqd_fx 粒子、mqd_guideDone 導覽、mqd_seenNews 看過的更新、mqd_watch 我的清單、mqd_team 選股技能與追蹤）。

紅漲綠跌；只用 transform／opacity／filter 做動畫；prefers-reduced-motion 時動畫近乎停用、粒子預設低。
"""
from __future__ import annotations

from html import escape

import streamlit as st

REFRESH_REVISION = "11120-r190"
THEME = "深空曜石・Muse 玻璃流光"
FX_LEVELS = ["關閉", "低", "中", "高"]


def is_muse(theme) -> bool:
    return "Muse" in str(theme or "")


# ---------------------------------------------------------------- 樣式（第 15 章 tokens）
def muse_css() -> str:
    return """<style>
:root{--mq-bg:#0E1217;--mq-card:rgba(21,27,35,.86);--mq-card2:rgba(27,35,46,.88);--mq-line:rgba(154,165,180,.18);
--mq-txt:#F0F3F6;--mq-dim:#9AA5B4;--mq-red:#ff3b4e;--mq-grn:#16c784;--mq-cyan:#56B4C6;--mq-gold:#E8A849;--mq-vio:#3D6C7A}
html,body{background:
 radial-gradient(1000px 560px at 88% -12%,rgba(15,92,110,.22) 0,transparent 62%),var(--mq-bg) fixed!important;color:var(--mq-txt)!important}
/* 粒子畫在 body 最底層：App 容器改透明並墊高一層，卡片的玻璃底就透出流動粒子 */
[data-testid="stApp"],[data-testid="stAppViewContainer"],[data-testid="stMain"],[data-testid="stBottomBlockContainer"]{background:transparent!important;color:var(--mq-txt)!important}
[data-testid="stApp"]{position:relative;z-index:1}
#mqd-particles{z-index:0!important;opacity:.22!important}
[data-testid="stHeader"]{background:rgba(14,18,23,.82)!important;backdrop-filter:blur(10px)}
/* 既有亮色表面在 Muse 主題轉成沉穩曜石玻璃 */
.v113-topbar,.v11-hero-body,[class*="st-key-v11_tools"],[class*="st-key-reader_nav"],[data-testid="stAlertContainer"],
[data-testid="stExpander"] summary,[data-testid="stPopoverButton"]{background:var(--mq-card2)!important;
 border-color:var(--mq-line)!important;color:var(--mq-txt)!important}
.v113-topbar *:not(svg):not(path):not(rect),.v11-hero-body *:not(svg):not(path):not(rect),
[data-testid="stAlertContainer"] *,[data-testid="stPopoverButton"] *{color:var(--mq-txt)}
.v113-topbar{backdrop-filter:blur(8px)}
[data-testid="stApp"] p,[data-testid="stApp"] label,[data-testid="stApp"] li,[data-testid="stCaptionContainer"]{color:var(--mq-txt)}
[data-testid="stCaptionContainer"],[data-testid="stCaptionContainer"] *{color:var(--mq-dim)!important}
.num,[data-testid="stMetricValue"]{font-variant-numeric:tabular-nums}
/* 曜石玻璃卡片（克制髮絲線，無霓虹光暈） */
[data-testid="stExpander"] details,[data-testid="stVerticalBlockBorderWrapper"]:has(> div > [data-testid="stVerticalBlock"]),
[data-testid="stMetric"],.pl-c,.lm-vd,.ec,.wr-kpi,.b98,.sop-guide,.sop-learn{position:relative;
 background:var(--mq-card)!important;border:1px solid var(--mq-line)!important;border-radius:12px!important;
 backdrop-filter:blur(8px);isolation:isolate}
[data-testid="stMetric"]{padding:12px 15px}
[data-testid="stExpander"] summary{color:var(--mq-txt)!important}
/* 按鈕（沉穩青灰觸感，無外發光） */
[data-testid="stBaseButton-secondary"],[data-testid="stBaseButton-primary"],[data-testid="stDownloadButton"] button{
 background:rgba(86,180,198,.14)!important;border:1px solid rgba(86,180,198,.34)!important;
 color:var(--mq-txt)!important;border-radius:8px!important;font-weight:600;transition:transform .18s,background-color .18s}
[data-testid="stBaseButton-secondary"]:hover,[data-testid="stBaseButton-primary"]:hover{transform:translateY(-1px);
 background:rgba(86,180,198,.24)!important}
/* 分頁與分段鈕：單一機構青灰主色 */
[data-testid="stButtonGroup"] button{border-radius:8px!important;border:1px solid var(--mq-line)!important;
 background:rgba(21,27,35,.88)!important;color:var(--mq-txt)!important;font-weight:600}
[data-testid="stButtonGroup"] button[aria-checked="true"],[data-testid="stButtonGroup"] button[kind*="Active"],
[data-testid="stButtonGroup"] button[data-testid*="Active"]{background:#0F5C6E!important;
 border-color:var(--mq-cyan)!important;color:#FFFFFF!important}
[data-testid="stTabs"] [role="tab"][aria-selected="true"]{color:var(--mq-cyan)!important}
/* 輸入框 */
[data-baseweb="select"]>div *{background-color:transparent!important}
[data-testid="stDialog"] [role="dialog"],[data-testid="stPopoverBody"],[data-baseweb="popover"] ul{
 background:#151B23!important;border:1px solid var(--mq-line)!important;color:var(--mq-txt)!important}
[data-testid="stDialog"] [role="dialog"] *,[data-testid="stPopoverBody"] *,[data-baseweb="popover"] li{color:var(--mq-txt)}
[data-testid="stTextInputRootElement"],[data-baseweb="select"]>div,[data-testid="stNumberInputContainer"],
[data-testid="stTextAreaRootElement"],textarea{
 background:rgba(14,18,23,.9)!important;border-color:var(--mq-line)!important;border-radius:8px!important;color:var(--mq-txt)!important}
/* SOP 六步 */
.sop-bar li.sp-now i{box-shadow:0 0 0 2px var(--mq-cyan)}
.tiles98>div{border:1px solid rgba(255,255,255,.10)}
/* 頁面進場 */
[data-testid="stMainBlockContainer"]{animation:mqpin .28s cubic-bezier(.22,1,.36,1)}
@keyframes mqpin{from{opacity:0;transform:translateY(5px)}to{opacity:1;transform:none}}
a{color:var(--mq-cyan)}
@media (prefers-reduced-motion:reduce){*{animation-duration:.01s!important;transition-duration:.01s!important}}
</style>"""


def common_css(dark: bool) -> str:
    """提示列、導覽卡、聚光、名詞樣式：任何主題都可用。"""
    ink, dim = ("#eef3ff", "#9db0d6") if dark else ("#0F172A", "#475569")
    hint_bg = "rgba(10,26,44,.55)" if dark else "rgba(14,116,144,.06)"
    card = "linear-gradient(160deg,#12224e,#0a0f24)" if dark else "#FFFFFF"
    return f"""<style>
.mq-hint{{border:1px dashed rgba(56,225,255,.45);border-radius:14px;padding:10px 14px;background:{hint_bg};
 font-size:.9rem;line-height:1.65;color:{ink};margin:4px 0 10px}}
.mq-hint b{{color:{ink}}}.mq-hint span{{color:{dim}}}
.st-key-mqd_tour{{position:fixed;left:50%;transform:translateX(-50%);bottom:max(16px,env(safe-area-inset-bottom));z-index:999;
 width:min(560px,calc(100% - 24px));background:{card};border:1px solid #38e1ff;border-radius:18px;padding:14px 16px;
 box-shadow:0 20px 60px rgba(0,0,0,.45);animation:mqpin2 .35s ease}}
.st-key-mqd_tour p{{line-height:1.75}}
@keyframes mqpin2{{from{{opacity:0;transform:translate(-50%,10px)}}to{{opacity:1;transform:translate(-50%,0)}}}}
.mq-dots{{display:flex;gap:6px;margin:2px 0 6px}}.mq-dots i{{width:9px;height:9px;border-radius:50%;background:rgba(148,163,184,.35)}}
.mq-dots i.on{{background:#38e1ff;box-shadow:0 0 10px #38e1ff}}
.mqd-spot{{outline:3px solid #38e1ff!important;outline-offset:3px;border-radius:14px;
 box-shadow:0 0 0 6px rgba(56,225,255,.22),0 0 42px rgba(56,225,255,.5)!important}}
.mq-term{{color:{"#38e1ff" if dark else "#0E7490"};font-weight:700}}
.st-key-mqd_toolrow [data-testid="stHorizontalBlock"]{{flex-wrap:nowrap!important;gap:8px}}
.st-key-mqd_toolrow [data-testid="stColumn"]{{min-width:0!important;width:auto!important;flex:1 1 0!important}}
.st-key-mqd_toolrow button p{{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
@media (prefers-reduced-motion:reduce){{.st-key-mqd_tour{{animation:none}}}}
</style>"""


# ---------------------------------------------------------------- 粒子流場（第 16 章）
PARTICLES_JS = r"""
export default function({data, setStateValue}){
  const W = window, KEY = 'mqd_fx';
  const reduce = W.matchMedia && W.matchMedia('(prefers-reduced-motion: reduce)').matches;
  let lv = data && data.level;
  if (lv === null || lv === undefined) {           // first mount: restore the visitor's choice
    let saved = null; try { saved = JSON.parse(localStorage.getItem(KEY)); } catch (e) {}
    lv = Number.isInteger(saved) ? saved : 1;       // default 低 (user decision); reduced motion also 低
    if (!W.__mqdFxReported) { W.__mqdFxReported = true; setStateValue('fx', lv); }
  } else { try { localStorage.setItem(KEY, JSON.stringify(lv)); } catch (e) {} }
  const S = W.__mqdFx || (W.__mqdFx = {ps: [], t: 0, raf: 0, px: -1e4, py: -1e4});
  S.level = data && data.muse ? lv : 0; S.up = (data && data.up != null) ? data.up : 0.5;
  S.speed = (data && data.speed) || 0.9;
  if (!S.cv) {
    const cv = document.createElement('canvas'); cv.id = 'mqd-particles'; cv.setAttribute('aria-hidden', 'true');
    cv.style.cssText = 'position:fixed;inset:0;z-index:0;pointer-events:none;opacity:.55';
    document.body.appendChild(cv); S.cv = cv; S.ctx = cv.getContext('2d');
    const fit = () => { cv.width = innerWidth; cv.height = innerHeight; }; fit(); addEventListener('resize', fit);
    addEventListener('pointermove', e => { S.px = e.clientX; S.py = e.clientY; }, {passive: true});
    addEventListener('touchmove', e => { const t = e.touches[0]; if (t) { S.px = t.clientX; S.py = t.clientY; } }, {passive: true});
    document.addEventListener('visibilitychange', () => { if (!document.hidden) loop(); });
  }
  function make(red) { return {x: Math.random() * S.cv.width, y: Math.random() * S.cv.height, s: 1 + Math.random() * 2.4, red}; }
  function loop() {
    cancelAnimationFrame(S.raf);
    const c = S.ctx, cv = S.cv; c.clearRect(0, 0, cv.width, cv.height);
    if (!S.level || document.hidden) { S.ps.length = 0; return; }
    let target = [0, 80, 190, 320][S.level]; if (innerWidth < 640) target = Math.round(target * .55);
    while (S.ps.length < target) S.ps.push(make(Math.random() < S.up));
    if (S.ps.length > target) S.ps.length = target;
    S.t += .008;
    for (const p of S.ps) {
      const ang = Math.sin(p.x * .0022 + S.t * 2) + Math.cos(p.y * .0026 - S.t * 1.6);
      p.x += Math.cos(ang) * S.speed * p.s; p.y += Math.sin(ang) * S.speed * p.s - .18 * p.s;
      const dx = p.x - S.px, dy = p.y - S.py, d2 = dx * dx + dy * dy;
      if (d2 < 14400 && d2 > 0) { const d = Math.sqrt(d2); p.x += dx / d * 2.2; p.y += dy / d * 2.2; }
      if (p.x < -10) p.x = cv.width + 10; if (p.x > cv.width + 10) p.x = -10;
      if (p.y < -10) p.y = cv.height + 10; if (p.y > cv.height + 10) p.y = -10;
      const tail = 30 * p.s / 3.4;
      c.strokeStyle = p.red ? 'rgba(255,59,78,.38)' : 'rgba(22,199,132,.34)'; c.lineWidth = 1.7;
      c.beginPath(); c.moveTo(p.x, p.y); c.lineTo(p.x - Math.cos(ang) * tail, p.y - Math.sin(ang) * tail); c.stroke();
      c.fillStyle = p.red ? 'rgba(255,90,110,.9)' : 'rgba(50,235,175,.85)';
      if (!reduce) { c.shadowColor = c.fillStyle; c.shadowBlur = 8; }
      c.beginPath(); c.arc(p.x, p.y, p.s, 0, 6.283); c.fill(); c.shadowBlur = 0;
    }
    S.raf = requestAnimationFrame(loop);
  }
  for (const p of S.ps) if (Math.random() < .08) p.red = Math.random() < S.up;   // drift toward the new ratio
  loop();
}
"""

STORE_JS = r"""
export default function({data, setStateValue}){
  const W = window;
  if (data && data.watch) { try { localStorage.setItem('mqd_watch', data.watch); } catch (e) {} }
  if (data && data.clear_watch) { try { localStorage.removeItem('mqd_watch'); } catch (e) {} }
  if (data && data.team) { try { localStorage.setItem('mqd_team', data.team); } catch (e) {} }
  if (data && data.guide_done) { try { localStorage.setItem('mqd_guideDone', 'true'); } catch (e) {} }
  if (data && data.seen_news) { try { localStorage.setItem('mqd_seenNews', data.seen_news); } catch (e) {} }
  if (!W.__mqdStoreReported) {
    W.__mqdStoreReported = true;
    let watch = null, done = false, news = null, team = null;
    try { watch = localStorage.getItem('mqd_watch'); done = localStorage.getItem('mqd_guideDone') === 'true'; news = localStorage.getItem('mqd_seenNews'); team = localStorage.getItem('mqd_team'); } catch (e) {}
    setStateValue('stored', {watch: watch, guide_done: done, seen_news: news, team: team});
  }
}
"""

SPOT_JS = r"""
export default function({data}){
  document.querySelectorAll('.mqd-spot').forEach(el => el.classList.remove('mqd-spot'));
  const sel = data && data.selector; if (!sel) return;
  let tries = 0;
  const find = () => {
    const el = document.querySelector(sel);
    if (el) { el.classList.add('mqd-spot');
      const smooth = !(window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches);
      el.scrollIntoView({block: 'center', behavior: smooth ? 'smooth' : 'auto'}); return; }
    if (++tries < 25) setTimeout(find, 120);          // wait for the page to render the target
  };
  setTimeout(find, 120);
}
"""

_particles = st.components.v2.component("mqd_particles", js=PARTICLES_JS)
_store = st.components.v2.component("mqd_store", js=STORE_JS)
_spot = st.components.v2.component("mqd_spot", js=SPOT_JS)


def particles(level, *, muse, up_ratio=None, light=""):
    """掛上粒子層。level=None 時由瀏覽器回報上次選擇（mqd_fx）。回傳瀏覽器回報的檔位或 None。"""
    speed = 1.7 if "紅" in str(light) else 1.25 if "黃" in str(light) else 0.9
    up = None if up_ratio is None else max(0.0, min(1.0, float(up_ratio)))
    res = _particles(data=dict(level=level, muse=bool(muse), up=up, speed=speed), key="mqd_particles_c", height=0,
                     on_fx_change=lambda: None)
    return getattr(res, "fx", None)


def store(*, watch_json=None, clear_watch=False, guide_done=False, seen_news=None, team_json=None):
    res = _store(data=dict(watch=watch_json, clear_watch=clear_watch, guide_done=guide_done, seen_news=seen_news, team=team_json), key="mqd_store_c",
                 height=0, on_stored_change=lambda: None)
    return getattr(res, "stored", None)


def spotlight(selector):
    _spot(data=dict(selector=selector), key="mqd_spot_c", height=0)


# ---------------------------------------------------------------- 名詞字典（第 17.4 節，文案照抄）
GLOSSARY = [
    ("RSI", "相對強弱指標（0–100）：45–70 健康偏強；≥70 偏熱不追高；≤30 超賣也不急著接刀"),
    ("EMA", "指數移動平均線，越近權重越重：20 短線、50 波段、200 長線，價在線上＝趨勢偏多"),
    ("MACD", "趨勢動能：柱 >0 偏多、<0 偏空，要與趨勢位置一起看"),
    ("VWAP", "量加權平均價＝市場平均成本線，價在線上支撐較強"),
    ("布林通道", "標準差通道：壓縮到很窄常是大行情前兆，等突破方向"),
    ("防守價", "跌破就先退場（20 日低與大量 K 低取高者）；部位大小由防守距離決定"),
    ("燈號", "看 VIX、美股、日圓定現金：綠 25–30%、黃 30–35%、紅 35–40%"),
    ("VIX", "美股恐慌指數：≥20 警戒、≥25 高防禦，先守現金"),
    ("ATR", "平均真實波幅：一天大概晃多少，用來設區間防插針"),
    ("ROD", "當日有效限價單；本系統只做現股／零股分批 ROD，不做空不當沖零槓桿"),
    ("熱力磚", "一格一檔：紅漲綠跌，色越深漲跌越大，一眼看族群"),
    ("Lead Bias", "TSM ADR／費半／那指期推估開盤方向，規則式估算未回測校準"),
]


def glossary_popover():
    with st.popover("📖 名詞白話", use_container_width=True):
        st.markdown("**看不懂的名詞，這裡用一句話說清楚**")
        for name, text in GLOSSARY:
            st.markdown(f'<span class="mq-term">{escape(name)}</span>　{escape(text)}', unsafe_allow_html=True)


# ---------------------------------------------------------------- 三段提示列（第 17.3 節）
_LIVE = ("大盤溫度與跨市環境，先決定今天能不能積極", "先看頁首行情與盤勢脈動，再看漲跌家數與量能",
         "外匯與 VIX 頁看避險情緒；Lead Bias 四情境在一鍵戰報")
HINTS3 = {
    "live_watch": _LIVE,
    "mobile_chip_live": ("一檔股票能不能進場、哪裡防守", "先看進場條件檢核的結論與防守價，再看 K 線與三大法人",
                         "五檔委買賣厚度、與加權同步比較、波浪與費波帶"),
    "events": ("影響明天的國際消息與法說會", "先看標題與時間，再看是否牽動你的持股族群", "外電要和跨市燈號一起看，不單獨當訊號"),
    "daily_warroom_report": ("開盤前 3 分鐘看完今天的作戰地圖", "先看燈號與 54 時段，再掃 101 檔熱力與買賣點",
                             "直接複製 LINE 戰報分篇貼到記事本"),
    "tw_stock": ("一檔台股的完整體質", "先看趨勢與位置，再看估值與成交量", "和十大指標、葛蘭碧位置交叉比對"),
    "stock_analysis_v117": ("深入研究一檔的指標與相對位置，不是進場訊號本身", "先看十大指標多數方向，再看與多數衝突的指標",
                            "葛蘭碧三條均線乖離帶、VIX 濾網後的部位，以及美股與 VIX 的收盤日期"),
    "us_stock": ("美股標的體質與隔夜影響", "先看趨勢與成交量，再看和台股供應鏈的連動", "財報日與盤後價"),
    "etf": ("ETF 的費用、配息與追蹤", "先看配息日曆與殖利率，再看折溢價", "成分股集中度與槓桿型的波動"),
    "tw_futures": ("台指期行情判讀（不提供槓桿交易建議）", "先看期現價差與夜盤方向", "未平倉與外資期貨部位"),
    "us_futures": ("美股期貨方向", "先看那指、標普期貨漲跌", "與台股開盤的落差"),
    "quant_suite": ("101 檔估值與量化篩選", "先看 DCF 總表的低估與待核對，再看 VCP、CANSLIM", "回撤熔斷與部位試算"),
    "twse_screener": ("28 種選股法掃全市場，或用估值與外資連買篩選", "先看方法績效，再選條件看候選", "把候選帶到台股診斷看主結論與防守價"),
    "research_desk": ("跨市場研究：先看天氣、再看潮水、最後看船", "先看總經與資金流，再看個股", "相對大盤報酬與估值"),
    "ai_team": ("用一句話選股，再由五位分析師分工、多空互相質疑", "先看它把你的話理解成哪些條件，再看風險管理員排的研究順序", "差一項的名單、反方質疑裡要再查的事，以及追蹤後贏不贏 0050"),
    "ai_agents": ("AI 研究員的判讀摘要（須核對資料時間）", "先看結論與依據，再看反方審查", "回測與日誌復盤"),
    "market": ("體質雷達：獲利、成長、財務、估值、籌碼", "先看哪個角最弱", "與同族群比較"),
    "tradermonty_suite": ("下單前最後一道門，過不了就不下", "先逐項勾紀律閘門，全過才考慮", "移動保護線與回撤熔斷"),
    "forex": ("匯率與恐慌指數", "先看 VIX 位階與收盤日期，再看美元兌台幣方向", "日圓 160 警戒線"),
    "sim_monitor": ("本機模擬帳戶的唯讀監控", "先看心跳與對帳狀態，再看損益", "與防守價的距離與紀律執行"),
    "chips": ("一檔股票的籌碼、營收、獲利、股利與估值", "先看總覽的白話重點，再看有利與留意條件", "大戶級距、同族群本益比、近 3 年估值位置與清單比較"),
    "classic_strategies": ("六種經典策略的每日模擬與 2 年回測", "先看策略有沒有通過驗證，再看今日計畫", "分段表現、熔斷紀錄與贏不贏得過 0050"),
    "paper_futures": ("微台自動交易模擬，全部是假錢", "按播放看策略怎麼進出，再看回測有沒有賺", "分段績效、上線關卡、對帳與斷線恢復"),
    "ma_touch": ("價格回到長均線時守不守得住，只觀察不下單", "先看最上面那句現在狀態，低於均線就不進場", "上下邊界、通道收縮，以及那斯達克對台股開盤的影響"),
    "minute_k": ("任一檔股票每一分鐘的走勢，盤中自動更新", "先看現價在均價線之上或之下，再看早盤和午間各走了多少", "前 5 分鐘高低點、均價線穿越次數、量能倍數與 CSV 下載"),
    "my_list": ("把這份 101 檔變成你自己的清單", "加入你關注的台股、刪掉不看的，戰報會即時連動", "匯出 JSON 備份，換裝置再匯入"),
}


def hint_html(mode) -> str:
    h = HINTS3.get(mode)
    if not h:
        return ""
    return (f'<div class="mq-hint" role="note"><b>👀 這頁看什麼：</b><span>{escape(h[0])}</span><br>'
            f'<b>👉 先看哪裡：</b><span>{escape(h[1])}</span><br><b>⚡ 老手加看：</b><span>{escape(h[2])}</span></div>')


# ---------------------------------------------------------------- 導覽三路徑（第 17.2 節，對應本站頁面）
PATHS = {
    "new": ("🌱 新手路徑（約 2 分鐘）", "大盤溫度 → 跨市燈號 → 選一檔看結論 → 防守價 → 熱力磚 → 一鍵戰報", [
        ("live_watch", ".pl-c", "① 先看大盤溫度",
         "就像出門先看天氣：盤勢脈動把漲跌家數、委買賣力道、指數位置合成 0–100 分。台股是紅漲綠跌。"),
        ("daily_warroom_report", ".lm-vd", "② 燈號決定現金",
         "跨市燈號看 VIX、美股與日圓：綠燈 25–30%、黃燈 30–35%、紅燈 35–40% 現金。燈號越紅越不要急著買。"),
        ("mobile_chip_live", ".ec", "③ 選一檔，先看結論",
         "進場條件檢核最上方就是結論：符合幾項、能不能進場。條件檢核，不是買賣建議。"),
        ("mobile_chip_live", ".ec-def", "④ 先想好退場",
         "防守價＝跌破就先退場的價格；部位大小＝可承受虧損 ÷ 防守距離。進場前先想好退場。"),
        ("daily_warroom_report", ".b98", "⑤ 熱力磚看族群",
         "一格一檔，紅漲綠跌、顏色越深漲跌越大，一眼看出今天哪個族群強。"),
        ("daily_warroom_report", '[data-testid="stCode"]', "⑥ 一鍵戰報收尾",
         "戰報把燈號、機率、101 檔買賣點整理成 LINE 純文字，可分篇複製。想自訂清單，到「⭐ 我的清單」。"),
    ]),
    "mid": ("🔍 進階路徑", "籌碼法人 → 十大指標 → DCF 估值 → 全市場選股", [
        ("mobile_chip_live", ".lm-ib", "① 三大法人（T86）",
         "外資、投信、自營商的買賣超，中線為零、紅買綠賣；報表日期獨立標示，16:00 後更新。"),
        ("stock_analysis_v117", None, "② 十大指標與葛蘭碧",
         "看十個指標多數方向，與多數衝突的會被標出；葛蘭碧三條均線乖離帶看位置。"),
        ("quant_suite", None, "③ DCF 估值",
         "101 檔 DCF 估值總表與敏感度；無正向自由現金流者標待核對，不捏造。"),
        ("twse_screener", None, "④ 全市場選股",
         "28 種選股法掃全市場，先看方法績效再選條件；也能用本益比、殖利率與外資連買篩選。"),
    ]),
    "pro": ("⚡ 老手路徑", "一鍵戰報 → 風控閘門 → 模擬盤監控", [
        ("daily_warroom_report", ".lm-vd", "① 直達戰報", "燈號、參考現金、收紅機率量尺（規則式情境估算，未經回測校準）。"),
        ("tradermonty_suite", None, "② 下單前紀律閘門", "逐項勾選，任一未過就不下；回撤熔斷達門檻先停。"),
        ("sim_monitor", None, "③ 模擬盤監控", "唯讀檢查本機模擬帳戶心跳、對帳與防守價距離。"),
    ]),
}


_SEC = 'section[aria-label="{}"]'.format
TOURS = {**PATHS, "news": ("🆕 新功能巡禮", "籌碼財報 → 清單選股 → 美股時段 → 大盤目標價 → 個股目標價 → 28 種選股法 → 資料日期", [
    ("chips", ".st-key-chips_pick", "① 籌碼財報：一檔股票一頁看完",
     "選一檔股票，先看總覽那幾句白話，再點法人、大戶、營收或獲利看細節。"),
    ("chips", ".st-key-chips_section", "② 清單選股：讓條件幫你找",
     "點最後一個「清單選股」，可以用現成條件縮小範圍，也能看族群資金、走勢比較與除息行事曆。條件沒有回測，找到後仍以主結論為準。"),
    ("mobile_chip_live", _SEC("美股交易狀態"), "③ 美股現在開著嗎",
     "全站最上方。美股改為每天 23 小時交易，這裡看目前時段、切換倒數，以及下一場正規盤的台灣時間。"),
    ("mobile_chip_live", _SEC("大盤目標價與回檔機率"), "④ 大盤目標價與回檔",
     "先看上檔目標與回檔支撐，再看收盤自高點回檔 1%／2%／3% 的歷史比例。是統計，不是保證。"),
    ("mobile_chip_live", _SEC("當日目標價與回檔"), "⑤ 個股目標價與回檔",
     "在主結論正下方。價位是參考線，能不能進場、哪裡離場，一律以主結論與主防守價為準。"),
    ("twse_screener", None, "⑥ 28 種選股法",
     "先到「28 種方法與績效」看各方法過去的實際績效，再回「選股結果」挑條件，最後帶到台股診斷。"),
    ("stock_analysis_v117", ".st-key-v117_code", "⑦ 留意資料日期",
     "按「開始分析」後，美股指數與 VIX 都會標收盤日期。看到「資料慢」或★待核對，先不要拿它做決定。"),
])}


def tour_state():
    return st.session_state.get("mqd_tour")


def start_tour(path):
    st.session_state["mqd_tour"] = {"path": path, "i": 0}
    st.session_state["mqd_welcome"] = None
    st.session_state.main_mode = TOURS[path][2][0][0]


def render_tour():
    """浮動導覽卡＋聚光。回傳 True 表示導覽中。"""
    t = tour_state()
    if not t or t.get("path") not in TOURS:
        spotlight(None)
        return False
    steps = TOURS[t["path"]][2]
    i = max(0, min(int(t.get("i", 0)), len(steps) - 1))
    mode, selector, title, body = steps[i]
    if st.session_state.get("main_mode") != mode:
        st.session_state.main_mode = mode
        st.rerun()
    spotlight(selector)
    with st.container(key="mqd_tour"):
        st.markdown(f"**{escape(title)}**　<span style='opacity:.7'>{i + 1}/{len(steps)}</span>", unsafe_allow_html=True)
        st.markdown(escape(body))
        dots = "".join(f'<i class="{"on" if k == i else ""}"></i>' for k in range(len(steps)))
        st.markdown(f'<div class="mq-dots" aria-hidden="true">{dots}</div>', unsafe_allow_html=True)
        c1, c2, c3 = st.columns(3)
        if c1.button("跳過", key="mqd_tour_skip", use_container_width=True):
            st.session_state["mqd_tour"] = None
            st.session_state["mqd_guide_done"] = True
            st.rerun()
        if i > 0 and c2.button("上一步", key="mqd_tour_prev", use_container_width=True):
            t["i"] = i - 1
            st.rerun()
        last = i == len(steps) - 1
        if c3.button("完成 ✓" if last else "下一步", key="mqd_tour_next", type="primary", use_container_width=True):
            if last:
                st.session_state["mqd_tour"] = None
                st.session_state["mqd_guide_done"] = True
                st.toast("🎉 導覽完成！之後按「🧭 導覽・更新」可重播。")
            else:
                t["i"] = i + 1
            st.rerun()
    return True
