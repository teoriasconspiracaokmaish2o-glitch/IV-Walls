"""Exaustão da range: a uma dada hora, com o dia já a ter feito X sigmas de range,
qual a probabilidade de o HOD / LOD já estar feito?

Dados: ^NDX em barras de 1 hora (o Yahoo dá ~2 anos) e σ do VXN do fecho anterior.
O NDX acompanha o NQ de perto e as barras alinham com a abertura das 9:30 ET."""
import math
from datetime import datetime

import numpy as np
import pandas as pd

from . import config as C
from .data import daily, intraday

RANGE_BINS = [0, 0.5, 0.75, 1.0, 1.25, 99]
RANGE_LABELS = ["<0,5σ", "0,5–0,75σ", "0,75–1σ", "1–1,25σ", ">1,25σ"]


def run() -> dict:
    bars = intraday(C.SYMBOL_INDEX, period="730d", interval="60m")
    bars = bars[(bars.index.time >= datetime.strptime("09:30", "%H:%M").time()) &
                (bars.index.time < datetime.strptime("16:00", "%H:%M").time())]
    d_ndx = daily(C.SYMBOL_INDEX, start="2022-01-01")
    d_vxn = daily(C.SYMBOL_IV, start="2022-01-01")
    sig = (d_ndx["Close"] * d_vxn["Close"].reindex(d_ndx.index) / 100 / math.sqrt(252)).shift(1)

    recs = []
    for day, g in bars.groupby(bars.index.date):
        s = sig.get(pd.Timestamp(day))
        if s is None or not np.isfinite(s) or len(g) < 6:
            continue
        H, L = g["High"].values, g["Low"].values
        dh, dl = H.max(), L.min()
        for k in range(len(g) - 1):              # checkpoints ao fim de cada barra, menos a última
            end = (g.index[k] + pd.Timedelta(hours=1)).strftime("%H:%M")
            hs, ls = H[: k + 1].max(), L[: k + 1].min()
            recs.append({"hora": end, "range": (hs - ls) / s,
                         "hod": hs >= dh, "lod": ls <= dl,
                         "ext": ((dh - hs) + (ls - dl)) / s})
    df = pd.DataFrame(recs)
    if df.empty:
        raise RuntimeError("Sem barras horárias suficientes")
    df["bucket"] = pd.cut(df["range"], RANGE_BINS, labels=RANGE_LABELS, right=False)

    tabela = []
    for hora, g in df.groupby("hora"):
        row = {"hora": hora, "n": int(len(g)), "celulas": []}
        for lab in RANGE_LABELS:
            c = g[g["bucket"] == lab]
            row["celulas"].append({
                "bucket": lab, "n": int(len(c)),
                "hod_pct": round(100 * c["hod"].mean(), 1) if len(c) else None,
                "lod_pct": round(100 * c["lod"].mean(), 1) if len(c) else None,
                "ambos_pct": round(100 * (c["hod"] & c["lod"]).mean(), 1) if len(c) else None,
                "ext_mediana": round(float(c["ext"].median()), 2) if len(c) else None,
            })
        tabela.append(row)
    return {
        "gerado_em": datetime.now(C.ET).isoformat(timespec="minutes"),
        "dias": int(pd.Index(bars.index.date).nunique()),
        "inicio": str(bars.index[0].date()), "fim": str(bars.index[-1].date()),
        "buckets": RANGE_LABELS, "tabela": tabela,
    }
