"""Forward test: o que o preço fez em cada nível durante a sessão regular (RTH).

Para cada nível guarda o primeiro toque (com tolerância de "toque próximo"), o contexto
desse momento e as excursões a favor/contra (MFE/MAE) em sigmas. Com isso o resumo
calcula a expectativa de qualquer combinação alvo/stop, em vez de uma só fixa."""
from datetime import date, datetime, time
from pathlib import Path

import numpy as np
import pandas as pd

from . import config as C
from .data import intraday

EVENTS_FILE = Path(__file__).resolve().parent.parent / "docs" / "data" / "eventos.txt"


def event_dates() -> set[str]:
    if not EVENTS_FILE.exists():
        return set()
    return {l.strip() for l in EVENTS_FILE.read_text().splitlines() if l.strip() and not l.startswith("#")}


def _session(bars: pd.DataFrame, d: date) -> pd.DataFrame:
    start = datetime.combine(d, time(*C.RTH_OPEN), tzinfo=C.ET)
    end = datetime.combine(d, time(*C.RTH_CLOSE), tzinfo=C.ET)
    return bars[(bars.index >= start) & (bars.index < end)]


def hour_bucket(hhmm: str) -> str:
    h, m = map(int, hhmm.split(":"))
    t = h + m / 60
    if t < 10.5:
        return "09:30–10:30"
    if t < 12:
        return "10:30–12:00"
    if t < 14:
        return "12:00–14:00"
    return "14:00–16:00"


def range_bucket(x: float) -> str:
    return "<0,5σ" if x < 0.5 else "0,5–1σ" if x < 1 else ">1σ"


def gap_bucket(x: float) -> str:
    a = abs(x)
    return "gap <0,25σ" if a < 0.25 else "gap 0,25–0,75σ" if a < 0.75 else "gap >0,75σ"


def react(bars: pd.DataFrame, level: float, side: str, sigma: float, near: float, session_open_hi_lo) -> dict:
    """Fade simulado: 'cima' = vender no nível, 'baixo' = comprar no nível.
    Todas as distâncias medidas a partir do nível, em sigmas."""
    up = side == "cima"
    H, L, Cl = bars["High"].values, bars["Low"].values, bars["Close"].values
    hit = (H >= level - near) if up else (L <= level + near)
    if not hit.any():
        return {"toque": None, "resultado": "sem toque"}
    i = int(np.argmax(hit))
    ts = bars.index[i]

    # contexto no momento do toque: range até à barra anterior + barra do toque
    rng_so_far = (H[: i + 1].max() - L[: i + 1].min()) / sigma

    # toques distintos: o preço afasta-se mais de 0,15σ e volta
    touches, away = 1, False
    for j in range(i + 1, len(H)):
        dist = (level - H[j]) if up else (L[j] - level)
        if dist > 0.15 * sigma:
            away = True
        elif away and ((H[j] >= level - near) if up else (L[j] <= level + near)):
            touches += 1
            away = False

    # excursões depois do toque. Na barra do toque só conta o lado adverso (conservador).
    adv = (H[i:] - level) if up else (level - L[i:])
    fav = (level - L[i + 1:]) if up else (H[i + 1:] - level)
    adv_run = np.maximum.accumulate(np.maximum(adv, 0)) / sigma          # MAE acumulado por barra
    fav_s = np.r_[0.0, np.maximum(fav, 0) / sigma]                        # alinhado com adv_run
    mfe_before = {}
    stop_hit = {}
    for s in C.STOP_GRID:
        over = np.nonzero(adv_run >= s)[0]
        cut = over[0] if len(over) else len(adv_run)                      # barra onde o stop seria atingido
        mfe_before[f"{s:g}"] = round(float(fav_s[:cut].max()) if cut > 0 else 0.0, 3)
        stop_hit[f"{s:g}"] = bool(len(over))
    close_fav = ((level - Cl[-1]) if up else (Cl[-1] - level)) / sigma

    # resultado "clássico" com o alvo/stop por defeito
    s0, t0 = f"{C.STOP_SIGMA:g}", C.TARGET_SIGMA
    if mfe_before[s0] >= t0:
        res = "reverteu"
    elif stop_hit[s0]:
        res = "rompeu"
    else:
        res = "indefinido"

    return {
        "toque": ts.strftime("%H:%M"), "resultado": res, "toques_distintos": touches,
        "exato": bool((H[i] >= level) if up else (L[i] <= level)),
        "mfe": round(float(fav_s.max()), 3), "mae": round(float(adv_run[-1]), 3),
        "mfe_antes_stop": mfe_before, "stop_atingido": stop_hit, "fecho_fav": round(float(close_fav), 3),
        "range_no_toque_sigma": round(float(rng_so_far), 2),
        "bucket_hora": hour_bucket(ts.strftime("%H:%M")), "bucket_range": range_bucket(rng_so_far),
    }


def evaluate(day: dict) -> dict | None:
    d = date.fromisoformat(day["data"])
    age = (datetime.now(C.ET).date() - d).days
    period = "5d" if age < 5 else "60d"
    contrato = day.get("contrato") or C.SYMBOL_FUT
    try:
        bars = _session(intraday(contrato, period=period), d)
    except Exception:
        bars = pd.DataFrame()
    contrato_eval = contrato
    if bars.empty and contrato != C.SYMBOL_FUT:
        print(f"AVISO: sem barras de {contrato}; a usar {C.SYMBOL_FUT}")
        contrato_eval = C.SYMBOL_FUT
        bars = _session(intraday(C.SYMBOL_FUT, period=period), d)
    if bars.empty:
        return None
    # fora das estatísticas se os níveis e as barras não vierem do mesmo contrato garantido
    excluir = bool(day.get("contrato_fallback")) or contrato_eval != contrato
    now = datetime.now(C.ET)
    parcial = now < datetime.combine(d, time(*C.RTH_CLOSE), tzinfo=C.ET)
    rth_open = float(bars["Open"].iloc[0])
    hi, lo, cl = float(bars["High"].max()), float(bars["Low"].min()), float(bars["Close"].iloc[-1])
    sigma = day["sigma_pts"]
    near = max(C.NEAR_SIGMA * sigma, C.NEAR_MIN_PTS)
    gap = (rth_open - day["nq_fecho_anterior"]) / sigma

    contencao = {}
    for b in day["bandas"]:
        contencao[f"{b['k']:g}"] = {"range_dentro": hi <= b["cima"] and lo >= b["baixo"],
                                    "fecho_dentro": b["baixo"] <= cl <= b["cima"]}

    niveis = []
    for n in day["niveis"]:
        side = n["lado"] or ("cima" if n["preco"] > rth_open else "baixo")
        r = react(bars, n["preco"], side, sigma, near, (hi, lo))
        niveis.append({**{k: n[k] for k in ("id", "nome", "preco", "tipo")}, "lado": side, **r})

    hod_t = bars["High"].idxmax().strftime("%H:%M")
    lod_t = bars["Low"].idxmin().strftime("%H:%M")
    return {
        "parcial": parcial, "excluir": excluir, "contrato": contrato_eval,
        "atualizado_em": now.isoformat(timespec="minutes"),
        "abertura_rth": round(rth_open, 2), "hod": round(hi, 2), "lod": round(lo, 2), "fecho_rth": round(cl, 2),
        "hora_hod": hod_t, "hora_lod": lod_t,
        "range_pts": round(hi - lo, 1), "range_em_sigma": round((hi - lo) / sigma, 2),
        "gap_sigma": round(gap, 2), "bucket_gap": gap_bucket(gap),
        "dia_evento": d.isoformat() in event_dates(),
        "toque_proximo_pts": round(near, 1),
        "alvo_pts": round(C.TARGET_SIGMA * sigma, 1), "stop_pts": round(C.STOP_SIGMA * sigma, 1),
        "contencao": contencao,
        "niveis": niveis,
    }


# ------------------------------------------------------------------ resumo
GROUPS = {
    "Bandas ±1σ": lambda n: n["tipo"] == "banda" and n["id"].endswith("_1.0"),
    "Bandas ±1,5σ": lambda n: n["tipo"] == "banda" and n["id"].endswith("_1.5"),
    "Call/put walls": lambda n: n["tipo"] == "wall",
    "Gamma flip": lambda n: n["tipo"] == "flip",
    "Zonas de confluência": lambda n: n["tipo"] == "zona",
}


def trade_r(n: dict, t: float, s: float) -> float:
    """Resultado de um fade com alvo t e stop s (ambos em σ), em σ."""
    key = f"{s:g}"
    if n["mfe_antes_stop"][key] >= t:
        return t
    if n["stop_atingido"][key]:
        return -s
    return max(min(n["fecho_fav"], t), -s)     # saída no fecho


def summarize(ns: list[dict]) -> dict:
    touched = [n for n in ns if n["resultado"] != "sem toque" and "mfe_antes_stop" in n]
    out = {"niveis": len(ns), "toques": len(touched)}
    if not touched:
        return out
    rev = sum(n["resultado"] == "reverteu" for n in touched)
    brk = sum(n["resultado"] == "rompeu" for n in touched)
    out.update({
        "reverteu": rev, "rompeu": brk, "indefinido": len(touched) - rev - brk,
        "taxa_reversao_pct": round(100 * rev / len(touched), 1),
        "mfe_mediano": round(float(np.median([n["mfe"] for n in touched])), 2),
        "mae_mediano": round(float(np.median([n["mae"] for n in touched])), 2),
        "exp_padrao_r": round(float(np.mean([trade_r(n, C.TARGET_SIGMA, C.STOP_SIGMA) for n in touched])) / C.STOP_SIGMA, 2),
    })
    grid = []
    for s in C.STOP_GRID:
        for t in C.TARGET_GRID:
            rs = [trade_r(n, t, s) for n in touched]
            wins = sum(r >= t - 1e-9 for r in rs)
            grid.append({"stop": s, "alvo": t, "wr_pct": round(100 * wins / len(rs), 1),
                         "exp_sigma": round(float(np.mean(rs)), 3), "exp_r": round(float(np.mean(rs)) / s, 2)})
    out["grelha"] = grid
    best = max(grid, key=lambda g: g["exp_r"])
    out["melhor"] = best
    return out


def aggregate(days: list[dict]) -> dict:
    done = [x for x in days if x.get("resultado") and not x["resultado"]["parcial"]]
    excl = [x for x in done if x["resultado"].get("excluir") or not x.get("contrato")]
    done = [x for x in done if x not in excl]
    out = {"dias": len(done), "dias_excluidos": [x["data"] for x in excl], "contencao": {}, "por_tipo": {}, "contexto": {},
           "parametros": {"alvo": C.TARGET_SIGMA, "stop": C.STOP_SIGMA}}
    for k in C.BANDS:
        key = f"{k:g}"
        rs = [x["resultado"]["contencao"].get(key) for x in done if key in x["resultado"]["contencao"]]
        if rs:
            out["contencao"][key] = {
                "range_dentro_pct": round(100 * sum(r["range_dentro"] for r in rs) / len(rs), 1),
                "fecho_dentro_pct": round(100 * sum(r["fecho_dentro"] for r in rs) / len(rs), 1)}

    # cada nível com o contexto do seu dia
    rows = []
    for x in done:
        r = x["resultado"]
        for n in r["niveis"]:
            rows.append({**n, "regime": x["gex"]["regime"], "bucket_gap": r.get("bucket_gap"),
                         "evento": "Dia de evento" if r.get("dia_evento") else "Dia normal"})
    for name, f in GROUPS.items():
        out["por_tipo"][name] = summarize([n for n in rows if f(n)])

    # contexto: só níveis "fadeáveis" (bandas, walls, zonas)
    core = [n for n in rows if n["tipo"] in ("banda", "wall", "zona")]
    dims = {
        "Regime de gamma": lambda n: "Gamma " + n["regime"],
        "Hora do 1.º toque (ET)": lambda n: n.get("bucket_hora"),
        "Range do dia no toque": lambda n: n.get("bucket_range"),
        "Gap na abertura": lambda n: n.get("bucket_gap"),
        "Toque exato vs próximo": lambda n: None if n.get("exato") is None else
                                            ("Exato" if n["exato"] else "Só próximo"),
        "Eventos": lambda n: n["evento"],
    }
    for dim, f in dims.items():
        buckets = {}
        for n in core:
            b = f(n)
            if b:
                buckets.setdefault(b, []).append(n)
        out["contexto"][dim] = {b: {k: v for k, v in summarize(ns).items() if k not in ("grelha",)}
                                for b, ns in sorted(buckets.items())}
    return out
