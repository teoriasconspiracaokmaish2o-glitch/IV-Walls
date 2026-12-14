"""Cálculo dos níveis do dia: bandas de IV, volatilidade histórica, walls de GEX e zonas de confluência."""
import math
from datetime import date, datetime, time

import numpy as np
import pandas as pd

from . import config as C
from .contracts import front_contract, is_roll_week
from .data import daily, intraday, option_chain
from .models import gamma_flip, gex_table, net_gex_at, yang_zhang


def _prev(df: pd.DataFrame, d: date) -> pd.DataFrame:
    return df[df.index < pd.Timestamp(d)]


def _mid(row) -> float:
    bid, ask, last = row.get("bid", 0) or 0, row.get("ask", 0) or 0, row.get("lastPrice", 0) or 0
    if bid > 0 and ask > 0:
        return (bid + ask) / 2
    return float(last or 0)


def compute(d: date) -> dict:
    # --- preços e volatilidade (só dados anteriores ao dia d)
    fc = front_contract(d)
    contrato, fallback = fc["simbolo"], False
    try:
        nq = _prev(daily(contrato, start="2024-01-01"), d)
        if nq.empty or (pd.Timestamp(d) - nq.index[-1]).days > 6 or len(nq) < 25:
            raise RuntimeError("histórico insuficiente")
    except Exception as e:
        print(f"AVISO: sem dados de {contrato} ({e}); a usar {C.SYMBOL_FUT}")
        contrato, fallback = C.SYMBOL_FUT, True
        nq = _prev(daily(C.SYMBOL_FUT, start="2024-01-01"), d)
    vxn = _prev(daily(C.SYMBOL_IV, start="2024-01-01"), d)
    qqq = _prev(daily(C.SYMBOL_ETF, start="2024-01-01"), d)
    if nq.empty or vxn.empty or qqq.empty:
        raise RuntimeError("Faltam dados diários antes desta data")

    # âncora: fecho RTH (última barra de 5 min antes das 16:00 ET) da sessão anterior.
    # O "Close" diário do Yahoo para futuros não coincide com nenhum fecho útil.
    prev_close = float(nq["Close"].iloc[-1])
    ancora_tipo = "fecho diário Yahoo"
    prev_day = nq.index[-1].date()
    try:
        bars = intraday(contrato, period="5d")
        end = datetime.combine(prev_day, time(*C.RTH_CLOSE), tzinfo=C.ET)
        start = datetime.combine(prev_day, time(*C.RTH_OPEN), tzinfo=C.ET)
        b = bars[(bars.index >= start) & (bars.index < end)]
        if len(b) >= 60:                         # sessão quase completa
            prev_close = float(b["Close"].iloc[-1])
            ancora_tipo = "fecho RTH 16:00 ET"
    except Exception as e:
        print(f"AVISO: sem barras intradiárias para a âncora ({e}); a usar o fecho diário")
    iv = float(vxn["Close"].iloc[-1]) / 100
    hv = yang_zhang(nq, 20)
    day_factor = 1 / math.sqrt(252)
    sigma = prev_close * iv * day_factor
    sigma_hv = prev_close * hv * day_factor

    qqq_close = float(qqq["Close"].iloc[-1])
    ratio = prev_close / qqq_close

    # --- option chain do QQQ
    chain = option_chain(C.SYMBOL_ETF, d, C.MAX_EXP_DAYS, C.MAX_EXPIRIES)
    ref_dt = datetime.combine(d, time(*C.RTH_OPEN), tzinfo=C.ET)
    rows = []
    straddle = None
    for exp, calls, puts in chain:
        exp_dt = datetime.combine(exp, time(16, 0), tzinfo=C.ET)
        T = max((exp_dt - ref_dt).total_seconds() / (365 * 24 * 3600), 1 / (365 * 24))
        for sign, legs in ((1, calls), (-1, puts)):
            legs = legs.copy()
            legs = legs[(legs["strike"] > qqq_close * (1 - C.STRIKE_RANGE)) &
                        (legs["strike"] < qqq_close * (1 + C.STRIKE_RANGE))]
            legs["oi"] = pd.to_numeric(legs["openInterest"], errors="coerce").fillna(0)
            ivs = pd.to_numeric(legs["impliedVolatility"], errors="coerce")
            ivs = ivs.where((ivs > 0.03) & (ivs < 3), iv)   # IV do Yahoo às vezes vem lixo
            rows.append(pd.DataFrame({"strike": legs["strike"].astype(float), "iv": ivs.astype(float),
                                      "oi": legs["oi"].astype(float), "T": T, "sign": sign}))
        # straddle ATM do vencimento mais próximo
        if straddle is None and len(calls) and len(puts):
            k = calls["strike"].iloc[(calls["strike"] - qqq_close).abs().argmin()]
            c = calls[calls["strike"] == k]
            p = puts[puts["strike"] == k]
            if len(c) and len(p):
                px = _mid(c.iloc[0]) + _mid(p.iloc[0])
                if px > 0:
                    straddle = {"vencimento": exp.isoformat(), "strike_qqq": float(k), "preco_qqq": round(px, 2),
                                "sigma_pts": round(px / 0.8 * ratio, 1)}
    legs = pd.concat(rows, ignore_index=True)
    legs = legs[legs["oi"] > 0]

    table = gex_table(legs, qqq_close, C.RISK_FREE)
    call_wall_q = float(table["call"].idxmax())
    put_wall_q = float(table["put"].idxmin())
    flip_q = gamma_flip(legs, qqq_close, C.RISK_FREE)
    net_now = float(net_gex_at(legs, np.array([qqq_close]), C.RISK_FREE)[0])

    near = table[(table.index > qqq_close * 0.95) & (table.index < qqq_close * 1.05)]
    perfil = [{"qqq": float(k), "nq": round(float(k) * ratio, 1),
               "call": round(float(r.call) / 1e6, 2), "put": round(float(r.put) / 1e6, 2)}
              for k, r in near.iterrows()]

    call_wall = round(call_wall_q * ratio, 1)
    put_wall = round(put_wall_q * ratio, 1)
    flip = round(flip_q * ratio, 1) if flip_q else None

    # --- bandas e níveis
    bandas, niveis = [], []
    for k in C.BANDS:
        up, dn = round(prev_close + k * sigma, 1), round(prev_close - k * sigma, 1)
        bandas.append({"k": k, "cima": up, "baixo": dn})
        niveis.append({"id": f"up_{k}", "nome": f"+{k:g}σ".replace(".", ","), "preco": up, "tipo": "banda", "lado": "cima"})
        niveis.append({"id": f"dn_{k}", "nome": f"-{k:g}σ".replace(".", ","), "preco": dn, "tipo": "banda", "lado": "baixo"})
    niveis.append({"id": "call_wall", "nome": "Call wall", "preco": call_wall, "tipo": "wall", "lado": None})
    niveis.append({"id": "put_wall", "nome": "Put wall", "preco": put_wall, "tipo": "wall", "lado": None})
    if flip:
        niveis.append({"id": "flip", "nome": "Gamma flip", "preco": flip, "tipo": "flip", "lado": None})

    tol = C.TOL_SIGMA * sigma
    zonas = []
    for b in [n for n in niveis if n["tipo"] == "banda"]:
        for w in [n for n in niveis if n["tipo"] == "wall"]:
            dist = abs(b["preco"] - w["preco"])
            if dist <= tol:
                zonas.append({"id": f"zona_{b['id']}_{w['id']}", "nome": f"Zona {b['nome']} + {w['nome']}",
                              "preco": round((b["preco"] + w["preco"]) / 2, 1), "lado": b["lado"],
                              "banda": b["nome"], "wall": w["nome"], "distancia": round(dist, 1)})
    for z in zonas:
        niveis.append({"id": z["id"], "nome": z["nome"], "preco": z["preco"], "tipo": "zona", "lado": z["lado"]})

    return {
        "data": d.isoformat(),
        "gerado_em": datetime.now(C.ET).isoformat(timespec="minutes"),
        "contrato": contrato, "contrato_fallback": fallback,
        "vencimento_contrato": fc["vencimento"], "semana_roll": is_roll_week(d),
        "nq_fecho_anterior": round(prev_close, 2),
        "data_fecho_anterior": nq.index[-1].date().isoformat(), "ancora_tipo": ancora_tipo,
        "iv": round(iv, 4),
        "hv20": round(hv, 4),
        "sigma_pts": round(sigma, 1),
        "sigma_hv_pts": round(sigma_hv, 1),
        "straddle": straddle,
        "bandas": bandas,
        "gex": {
            "qqq_fecho": round(qqq_close, 2), "racio_nq_qqq": round(ratio, 3),
            "call_wall": call_wall, "put_wall": put_wall, "flip": flip,
            "call_wall_qqq": call_wall_q, "put_wall_qqq": put_wall_q,
            "regime": "positivo" if net_now > 0 else "negativo",
            "net_total_mm": round(net_now / 1e6, 1),
            "vencimentos": len(chain),
            "perfil": perfil,
        },
        "tolerancia_pts": round(tol, 1),
        "zonas": zonas,
        "niveis": niveis,
        "resultado": None,
    }
