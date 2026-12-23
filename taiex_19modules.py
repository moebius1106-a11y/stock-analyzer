import math
from datetime import datetime, timedelta, timezone

TAIPEI_TZ = timezone(timedelta(hours=8))
REFRESH_REVISION = "11120-r125b"
VOLUME_CONFIRM_RATIO = 1.15  # 量比達此值才算量增


def _finite(*values):
    """全部是有限數字才回傳 True；None、NaN、無限大、布林與文字都不算。"""
    try:
        return all(not isinstance(v, (bool, str)) and math.isfinite(float(v)) for v in values)
    except (TypeError, ValueError, OverflowError):
        return False


def determine_market_light(twii_chg_pct, is_break_support, is_stand_ma5, volume_ratio):
    if not _finite(twii_chg_pct, volume_ratio):
        # 缺漲跌幅或量比：不判燈號，也不給可動用額度
        return {"light": "★待核對", "cash_target_range": "35% ～ 40%", "max_action_limit_pct": 0.0,
                "reason": "缺少大盤漲跌幅或量比，暫不判斷燈號與可動用額度"}
    # 量比未達門檻時，漲勢不視為確認
    is_volume_confirmed = bool(volume_ratio >= VOLUME_CONFIRM_RATIO)

    light = "🟡 黃燈"
    cash_target = "30% ～ 35%"
    action_limit = 0.10
    reason = "震盪情境：大盤未達明確趨勢標準"

    if twii_chg_pct < -1.0 and is_break_support:
        light = "🔴 紅燈"
        cash_target = "35% ～ 40%"
        action_limit = 0.0
        reason = "下跌情境：跌破前低且單日跌幅 > 1.0%"
    elif twii_chg_pct > 1.0 and is_stand_ma5 and is_volume_confirmed:
        light = "🟢 綠燈"
        cash_target = "25% ～ 30%"
        action_limit = 0.15
        reason = "上漲情境：站穩 MA5 且漲幅 > 1.0%"

    return {
        "light": light,
        "cash_target_range": cash_target,
        "max_action_limit_pct": action_limit,
        "reason": reason
    }

def calc_available_fund(total_capital, current_cash, t2_payable, light_limit_pct, cash_floor_pct):
    if not _finite(total_capital, current_cash, t2_payable, light_limit_pct, cash_floor_pct) or total_capital <= 0:
        # 任一金額缺漏就不核發額度，不用部分數字推算
        return {"defend_cash_ntd": 0, "current_cash_pct": 0.0, "available_pct": 0.0, "available_ntd": 0}
    defend_cash = current_cash - t2_payable
    current_cash_pct = defend_cash / total_capital
    available_pct = min(light_limit_pct, current_cash_pct - cash_floor_pct)
    if available_pct < 0:
        available_pct = 0.0

    return {
        "defend_cash_ntd": defend_cash,
        "current_cash_pct": current_cash_pct * 100.0,
        "available_pct": available_pct * 100.0,
        "available_ntd": int(total_capital * available_pct)
    }

def generate_line_memo(light_status, available_info, index_forecast, group1_stocks):
    now_str = datetime.now(TAIPEI_TZ).strftime("%Y-%m-%d %H:%M")
    p1 = f"🚨【一、總指令】\n"
    p1 += f"• 更新時間：{now_str}\n"
    p1 += f"• 燈號狀態：{light_status['light']}（{light_status['reason']}）\n"
    p1 += f"• 四大底線：只做現股零股、不做空、避高槓桿、留 {light_status['cash_target_range']} 防禦現金。\n"
    p1 += f"• 淨可動用額度：{available_info['available_ntd']:,} 元 (佔 {available_info['available_pct']:.1f}%)\n"
    p2 = f"\n⏱️【二、盤勢狀態推演】\n"
    p2 += f"• {index_forecast}\n"
    p3 = f"\n⭐【三、自選群組與零股追蹤】\n"
    for s in group1_stocks:
        p3 += f"• {s}\n"
    p4 = f"\n🧩【四、戰情模組摘要】\n"
    p4 += f"• 留意 00631L (正2) 嚴禁攤平加碼。\n"
    return p1 + p2 + p3 + p4
