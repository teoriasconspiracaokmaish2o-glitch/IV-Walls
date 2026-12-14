"""Acesso a dados. Por defeito usa o Yahoo Finance (yfinance, grátis).
Com a variável de ambiente FAKE=1 usa dados simulados (só para testar o código)."""
import os
import time
from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd

from .config import ET

FAKE = os.environ.get("FAKE") == "1"


def _clean_daily(df: pd.DataFrame) -> pd.DataFrame:
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    df = df[["Open", "High", "Low", "Close"]].dropna()
    df.index = pd.to_datetime(df.index).tz_localize(None).normalize()
    return df


def daily(symbol: str, start: str = "2002-01-01") -> pd.DataFrame:
    """Barras diárias OHLC com índice de datas (sem fuso)."""
    if FAKE:
        return _fake_daily(symbol, start)
    import yfinance as yf
    for attempt in range(3):
        df = yf.download(symbol, start=start, interval="1d", progress=False, auto_adjust=False)
        if len(df):
            return _clean_daily(df)
        time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"Sem dados diários para {symbol}")


def intraday(symbol: str, period: str = "5d", interval: str = "5m") -> pd.DataFrame:
    """Barras intradiárias com índice em hora de Nova Iorque."""
    if FAKE:
        return _fake_hourly() if interval == "60m" else _fake_intraday(symbol)
    import yfinance as yf
    for attempt in range(3):
        df = yf.download(symbol, period=period, interval=interval, progress=False, auto_adjust=False)
        if len(df):
            if isinstance(df.columns, pd.MultiIndex):
                df.columns = df.columns.get_level_values(0)
            df = df[["Open", "High", "Low", "Close"]].dropna()
            idx = pd.to_datetime(df.index)
            if idx.tz is None:
                idx = idx.tz_localize("UTC")
            df.index = idx.tz_convert(ET)
            return df
        time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"Sem dados intradiários para {symbol}")


def option_chain(symbol: str, ref_date: date, max_days: int, max_expiries: int):
    """Lista de (data_vencimento, calls_df, puts_df). Colunas: strike, bid, ask,
    lastPrice, impliedVolatility, openInterest."""
    if FAKE:
        return _fake_chain(ref_date)
    import yfinance as yf
    tk = yf.Ticker(symbol)
    out = []
    expiries = []
    for e in tk.options:
        d = datetime.strptime(e, "%Y-%m-%d").date()
        if ref_date <= d <= ref_date + timedelta(days=max_days):
            expiries.append((d, e))
    for d, e in expiries[:max_expiries]:
        for attempt in range(3):
            try:
                ch = tk.option_chain(e)
                out.append((d, ch.calls.copy(), ch.puts.copy()))
                break
            except Exception:
                time.sleep(2 * (attempt + 1))
        time.sleep(0.4)
    if not out:
        raise RuntimeError(f"Option chain vazia para {symbol}")
    return out


# ---------------------------------------------------------------- dados simulados
_FAKE_BASE = {"NQ=F": 21000.0, "^NDX": 20900.0, "QQQ": 510.0, "^VXN": 20.0}


def _fake_daily(symbol, start):
    rng = np.random.default_rng(abs(hash(symbol)) % 2**32 if symbol != "^NDX" else 7)
    days = pd.bdate_range(start, pd.Timestamp.today().normalize())
    n = len(days)
    if symbol == "^VXN":
        v = 20 + np.cumsum(rng.normal(0, 0.6, n)) * 0.2
        v = np.clip(v, 12, 60)
        return pd.DataFrame({"Open": v, "High": v * 1.03, "Low": v * 0.97, "Close": v}, index=days)
    base = _FAKE_BASE.get(symbol, 100.0)
    r = rng.normal(0.0003, 0.0125, n)
    close = base * np.exp(np.cumsum(r) - np.cumsum(r)[-1])
    openp = close * np.exp(rng.normal(0, 0.003, n))
    hi = np.maximum(openp, close) * np.exp(np.abs(rng.normal(0, 0.006, n)))
    lo = np.minimum(openp, close) * np.exp(-np.abs(rng.normal(0, 0.006, n)))
    return pd.DataFrame({"Open": openp, "High": hi, "Low": lo, "Close": close}, index=days)


def _fake_intraday(symbol):
    rng = np.random.default_rng(3)
    today = datetime.now(ET).date()
    days = pd.bdate_range(today - timedelta(days=6), today)
    frames = []
    price = _FAKE_BASE["NQ=F"]
    for d in days:
        idx = pd.date_range(datetime(d.year, d.month, d.day, 9, 30, tzinfo=ET), periods=78, freq="5min")
        steps = rng.normal(0, 18, len(idx))
        c = price + np.cumsum(steps)
        o = np.r_[price, c[:-1]]
        h = np.maximum(o, c) + np.abs(rng.normal(0, 8, len(idx)))
        lo = np.minimum(o, c) - np.abs(rng.normal(0, 8, len(idx)))
        frames.append(pd.DataFrame({"Open": o, "High": h, "Low": lo, "Close": c}, index=idx))
        price = c[-1]
    return pd.concat(frames)


def _fake_hourly():
    rng = np.random.default_rng(5)
    today = datetime.now(ET).date()
    days = pd.bdate_range(today - timedelta(days=720), today - timedelta(days=1))
    frames = []
    price = _FAKE_BASE["^NDX"]
    for d in days:
        idx = pd.date_range(datetime(d.year, d.month, d.day, 9, 30, tzinfo=ET), periods=7, freq="60min")
        c = price + np.cumsum(rng.normal(0, 60, 7))
        o = np.r_[price, c[:-1]]
        h = np.maximum(o, c) + np.abs(rng.normal(0, 25, 7))
        lo = np.minimum(o, c) - np.abs(rng.normal(0, 25, 7))
        frames.append(pd.DataFrame({"Open": o, "High": h, "Low": lo, "Close": c}, index=idx))
        price = c[-1]
    return pd.concat(frames)


def _fake_chain(ref_date):
    rng = np.random.default_rng(11)
    spot = _FAKE_BASE["QQQ"]
    out = []
    d = ref_date
    for _ in range(12):
        strikes = np.arange(round(spot * 0.9), round(spot * 1.1) + 1, 1.0)
        def mk(is_call):
            oi = rng.integers(100, 5000, len(strikes)).astype(float)
            peak = spot * (1.03 if is_call else 0.97)
            oi += 40000 * np.exp(-((strikes - peak) / 2.5) ** 2)
            oi += 15000 * (strikes % 5 == 0)
            return pd.DataFrame({"strike": strikes, "bid": 1.0, "ask": 1.2, "lastPrice": 1.1,
                                 "impliedVolatility": 0.2, "openInterest": oi})
        out.append((d, mk(True), mk(False)))
        d += timedelta(days=1)
        while d.weekday() >= 5:
            d += timedelta(days=1)
    return out
