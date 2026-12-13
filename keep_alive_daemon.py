"""本機／伺服器端可選用之 24/7 Streamlit 防休眠守護腳本.

除了雲端 GitHub Actions (.github/workflows/keep_alive.yml) 每 4 小時自動喚醒外，
若您希望在本機電腦背景額外雙重守護線上站台永不休眠，可直接執行：
    python keep_alive_daemon.py
單次立即測試喚醒則執行：
    python keep_alive_daemon.py --once
"""

from __future__ import annotations

import argparse
import time
from datetime import datetime
import requests

DEFAULT_APP_URL = "https://stock-analyzer-iapxysxpvkk5veomzu4vcu.streamlit.app/"


def ping_streamlit_app(app_url: str) -> bool:
    base = app_url.rstrip("/")
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        ),
        "Cache-Control": "no-cache",
    }
    try:
        r_main = requests.get(f"{base}/", headers=headers, timeout=25)
        # Streamlit Community Cloud 內部容器掛載於 /~/+/ 子路徑
        r_health = requests.get(f"{base}/~/+/_stcore/health", headers=headers, timeout=15)
        if r_health.status_code != 200 or "<!doctype html>" in r_health.text.lower():
            r_health = requests.get(f"{base}/_stcore/health", headers=headers, timeout=15)
        health_txt = r_health.text.strip()[:40]
        is_awake = r_health.text.strip().lower() == "ok"
        ok = (r_main.status_code == 200) and (r_health.status_code == 200) and is_awake
        now_s = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        print(
            f"[{now_s}] KeepAlive Ping -> main={r_main.status_code}, "
            f"container_health={r_health.status_code} ({health_txt!r}), awake={is_awake}"
        )
        return ok
    except Exception as exc:
        now_s = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        print(f"[{now_s}] KeepAlive Ping 異常: {exc}")
        return False


def main() -> None:
    parser = argparse.ArgumentParser(description="Streamlit 線上應用防休眠守護工具")
    parser.add_argument("--url", default=DEFAULT_APP_URL, help="目標 Streamlit 網址")
    parser.add_argument("--interval", type=int, default=600, help="巡檢間隔秒數（預設 600 秒 = 10 分鐘）")
    parser.add_argument("--once", action="store_true", help="僅執行單次檢測後結束")
    args = parser.parse_args()

    if args.once:
        ok = ping_streamlit_app(args.url)
        raise SystemExit(0 if ok else 1)

    print(f"🚀 已啟動 Streamlit 防休眠守護程序，每 {args.interval} 秒自動保活：{args.url}")
    while True:
        ping_streamlit_app(args.url)
        time.sleep(max(60, args.interval))


if __name__ == "__main__":
    main()
