"""Offline test isolation. AppTest keeps local loopback sockets for asyncio on Windows."""
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    import socket
    import requests
    import streamlit as st
    import pandas as pd
    import yfinance as yf
    try:
        from curl_cffi import requests as curl
    except ImportError:
        curl = None

    original = socket.socket.connect

    def local_only(self, address):
        if isinstance(address, tuple) and address[0] in ("127.0.0.1", "::1", "localhost"):
            return original(self, address)
        raise OSError("offline test")

    def deny(*args, **kwargs):
        raise OSError("offline test")

    for name in ("ADMIN_PIN", "GEMINI_API_KEY", "GOOGLE_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(st, "secrets", {})
    monkeypatch.setattr(socket.socket, "connect", local_only)
    monkeypatch.setattr(requests.sessions.Session, "request", deny)
    if curl is not None:
        monkeypatch.setattr(curl.Session, "request", deny)
    monkeypatch.setattr(yf, "download", lambda *a, **kw: pd.DataFrame())
    monkeypatch.setattr(yf.Ticker, "history", lambda *a, **kw: pd.DataFrame())
    monkeypatch.setattr(yf.Ticker, "info", property(lambda self: {}))



@pytest.fixture(autouse=True)
def _reset_mis_gate():
    """R4：證交所 MIS 閘門是全程序共用狀態；每項測試開始前歸零，避免前一項測試的冷卻影響下一項。"""
    try:
        import market_live
        market_live.MIS_GATE.reset()
    except Exception:
        pass
    yield
