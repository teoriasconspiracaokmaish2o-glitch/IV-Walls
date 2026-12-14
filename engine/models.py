"""Matemática: volatilidade histórica, Black-Scholes e GEX."""
import math

import numpy as np
import pandas as pd


def yang_zhang(df: pd.DataFrame, window: int = 20) -> float:
    """Volatilidade histórica anualizada (Yang-Zhang) das últimas `window` sessões."""
    d = df.tail(window + 1)
    o, h, l, c = (np.log(d[k].values) for k in ("Open", "High", "Low", "Close"))
    oc_prev = o[1:] - c[:-1]          # gap da abertura
    co = c[1:] - o[1:]                # abertura -> fecho
    rs = (h[1:] - c[1:]) * (h[1:] - o[1:]) + (l[1:] - c[1:]) * (l[1:] - o[1:])
    n = len(co)
    k = 0.34 / (1.34 + (n + 1) / (n - 1))
    var = np.var(oc_prev, ddof=1) + k * np.var(co, ddof=1) + (1 - k) * rs.mean()
    return float(math.sqrt(var * 252))


def yang_zhang_series(df: pd.DataFrame, window: int = 20) -> pd.Series:
    o, h, l, c = (np.log(df[k]) for k in ("Open", "High", "Low", "Close"))
    oc_prev = o - c.shift(1)
    co = c - o
    rs = (h - c) * (h - o) + (l - c) * (l - o)
    k = 0.34 / (1.34 + (window + 1) / (window - 1))
    var = oc_prev.rolling(window).var() + k * co.rolling(window).var() + (1 - k) * rs.rolling(window).mean()
    return np.sqrt(var * 252)


def bs_gamma(S, K, sigma, T, r):
    """Gamma de Black-Scholes (igual para calls e puts). Aceita arrays."""
    S = np.asarray(S, dtype=float)
    sqrtT = np.sqrt(T)
    d1 = (np.log(S / K) + (r + 0.5 * sigma**2) * T) / (sigma * sqrtT)
    return np.exp(-0.5 * d1**2) / (np.sqrt(2 * np.pi) * S * sigma * sqrtT)


def gex_table(legs: pd.DataFrame, spot: float, r: float) -> pd.DataFrame:
    """legs: colunas strike, iv, oi, T, sign (+1 call, -1 put).
    Devolve GEX por strike, em dólares por 1% de movimento do subjacente."""
    g = bs_gamma(spot, legs["strike"].values, legs["iv"].values, legs["T"].values, r)
    legs = legs.assign(gex=legs["sign"] * g * legs["oi"] * 100 * spot**2 * 0.01)
    by = legs.pivot_table(index="strike", columns="sign", values="gex", aggfunc="sum").fillna(0.0)
    by = by.rename(columns={1: "call", -1: "put"})
    for col in ("call", "put"):
        if col not in by:
            by[col] = 0.0
    by["net"] = by["call"] + by["put"]
    return by.sort_index()


def net_gex_at(legs: pd.DataFrame, spots: np.ndarray, r: float) -> np.ndarray:
    """GEX total para preços hipotéticos (para encontrar o gamma flip)."""
    K = legs["strike"].values
    iv = legs["iv"].values
    T = legs["T"].values
    w = legs["sign"].values * legs["oi"].values * 100 * 0.01
    out = []
    for s in spots:
        g = bs_gamma(s, K, iv, T, r)
        out.append(float(np.sum(w * g) * s**2))
    return np.array(out)


def gamma_flip(legs: pd.DataFrame, spot: float, r: float):
    spots = np.linspace(spot * 0.92, spot * 1.08, 321)
    tot = net_gex_at(legs, spots, r)
    sign = np.sign(tot)
    cross = np.where(np.diff(sign) != 0)[0]
    if len(cross) == 0:
        return None
    # cruzamento mais perto do preço actual, interpolado
    best = min(cross, key=lambda i: abs(spots[i] - spot))
    x0, x1, y0, y1 = spots[best], spots[best + 1], tot[best], tot[best + 1]
    return float(x0 - y0 * (x1 - x0) / (y1 - y0))
