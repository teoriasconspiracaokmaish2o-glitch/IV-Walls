"""Backtest histórico das bandas de IV com dados diários do Nasdaq-100 (^NDX) e do VXN.
Só testa as bandas: o GEX histórico precisaria de option chains históricas (pagas)."""
import math
from datetime import datetime

import numpy as np
import pandas as pd

from . import config as C
from .data import daily
from .models import yang_zhang_series


def _stats(df: pd.DataFrame, sigma: pd.Series, k: float) -> dict:
    up = df["prev"] + k * sigma
    dn = df["prev"] - k * sigma
    ok = sigma.notna()
    up, dn, d = up[ok], dn[ok], df[ok]
    n = len(d)
    t_up = d["High"] >= up
    t_dn = d["Low"] <= dn
    rev_up = t_up & (d["Close"] < up)
    rev_dn = t_dn & (d["Close"] > dn)
    deep_up = t_up & (d["Close"] <= up - C.TARGET_SIGMA * sigma[ok])
    deep_dn = t_dn & (d["Close"] >= dn + C.TARGET_SIGMA * sigma[ok])
    tot_t = int(t_up.sum() + t_dn.sum())
    pct = lambda a, b: round(100 * a / b, 1) if b else None
    return {
        "dias": n,
        "range_dentro_pct": pct(int(((d["High"] <= up) & (d["Low"] >= dn)).sum()), n),
        "fecho_dentro_pct": pct(int(((d["Close"] <= up) & (d["Close"] >= dn)).sum()), n),
        "dias_com_toque_pct": pct(int((t_up | t_dn).sum()), n),
        "toques": tot_t,
        "fechou_dentro_apos_toque_pct": pct(int(rev_up.sum() + rev_dn.sum()), tot_t),
        "reversao_forte_apos_toque_pct": pct(int(deep_up.sum() + deep_dn.sum()), tot_t),
    }


def run() -> dict:
    ndx = daily(C.SYMBOL_INDEX, start="2002-01-01")
    vxn = daily(C.SYMBOL_IV, start="2002-01-01")
    df = ndx.join(vxn["Close"].rename("vxn"), how="inner")
    df["prev"] = df["Close"].shift(1)
    f = 1 / math.sqrt(252)
    sig_iv = df["prev"] * (df["vxn"].shift(1) / 100) * f
    sig_hv = df["prev"] * yang_zhang_series(ndx).reindex(df.index).shift(1) * f
    df = df.dropna(subset=["prev"])
    sig_iv, sig_hv = sig_iv.reindex(df.index), sig_hv.reindex(df.index)

    recent = df.index >= df.index[-1] - pd.Timedelta(days=730)
    tabela = []
    for name, sig in (("IV (VXN)", sig_iv), ("HV 20d (Yang-Zhang)", sig_hv)):
        for k in (1.0, 1.5, 2.0):
            tabela.append({"fonte": name, "k": k, "periodo": "Tudo", **_stats(df, sig, k)})
            tabela.append({"fonte": name, "k": k, "periodo": "Últimos 2 anos",
                           **_stats(df[recent], sig[recent], k)})

    # contenção ±1σ por ano (IV)
    por_ano = []
    for y, g in df.groupby(df.index.year):
        s = _stats(g, sig_iv.reindex(g.index), 1.0)
        por_ano.append({"ano": int(y), "dias": s["dias"], "range_dentro_pct": s["range_dentro_pct"],
                        "fechou_dentro_apos_toque_pct": s["fechou_dentro_apos_toque_pct"]})

    ratio = (df["High"] - df["Low"]) / sig_iv
    return {
        "gerado_em": datetime.now(C.ET).isoformat(timespec="minutes"),
        "inicio": df.index[0].date().isoformat(), "fim": df.index[-1].date().isoformat(),
        "range_medio_em_sigma_iv": round(float(ratio.mean()), 2),
        "iv_media_sobre_hv": round(float((sig_iv / sig_hv).mean()), 2),
        "tabela": tabela, "por_ano": por_ano,
    }
