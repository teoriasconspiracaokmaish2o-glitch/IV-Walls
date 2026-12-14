"""Forward test: o que o preço fez em cada nível durante a sessão regular (RTH)."""
from datetime import date, datetime, time

import pandas as pd

from . import config as C
from .data import intraday


def _session(bars: pd.DataFrame, d: date) -> pd.DataFrame:
    start = datetime.combine(d, time(*C.RTH_OPEN), tzinfo=C.ET)
    end = datetime.combine(d, time(*C.RTH_CLOSE), tzinfo=C.ET)
    return bars[(bars.index >= start) & (bars.index < end)]


def react(bars: pd.DataFrame, level: float, side: str, target: float, stop: float) -> dict:
    """Simula um fade no nível: 'cima' = vender o toque, 'baixo' = comprar o toque.
    Reverteu = andou `target` pontos a favor antes de `stop` contra."""
    up = side == "cima"
    touched_at = None
    for i, (ts, b) in enumerate(bars.iterrows()):
        if touched_at is None:
            if (up and b.High >= level) or (not up and b.Low <= level):
                touched_at = ts
                # na própria barra do toque só contamos o stop (conservador)
                if (up and b.High >= level + stop) or (not up and b.Low <= level - stop):
                    return {"toque": ts.strftime("%H:%M"), "resultado": "rompeu"}
            continue
        if (up and b.High >= level + stop) or (not up and b.Low <= level - stop):
            return {"toque": touched_at.strftime("%H:%M"), "resultado": "rompeu"}
        if (up and b.Low <= level - target) or (not up and b.High >= level + target):
            return {"toque": touched_at.strftime("%H:%M"), "resultado": "reverteu"}
    if touched_at is None:
        return {"toque": None, "resultado": "sem toque"}
    return {"toque": touched_at.strftime("%H:%M"), "resultado": "indefinido"}


def evaluate(day: dict) -> dict | None:
    d = date.fromisoformat(day["data"])
    bars = _session(intraday(C.SYMBOL_FUT, period="5d" if (date.today() - d).days < 5 else "60d"), d)
    if bars.empty:
        return None
    now = datetime.now(C.ET)
    parcial = now < datetime.combine(d, time(*C.RTH_CLOSE), tzinfo=C.ET)
    rth_open = float(bars["Open"].iloc[0])
    hi, lo, cl = float(bars["High"].max()), float(bars["Low"].min()), float(bars["Close"].iloc[-1])
    sigma = day["sigma_pts"]
    target, stop = C.TARGET_SIGMA * sigma, C.STOP_SIGMA * sigma

    contencao = {}
    for b in day["bandas"]:
        contencao[f"{b['k']:g}"] = {"range_dentro": hi <= b["cima"] and lo >= b["baixo"],
                                    "fecho_dentro": b["baixo"] <= cl <= b["cima"]}

    niveis = []
    for n in day["niveis"]:
        side = n["lado"] or ("cima" if n["preco"] > rth_open else "baixo")
        r = react(bars, n["preco"], side, target, stop)
        niveis.append({**{k: n[k] for k in ("id", "nome", "preco", "tipo")}, "lado": side, **r})

    return {
        "parcial": parcial,
        "atualizado_em": now.isoformat(timespec="minutes"),
        "abertura_rth": round(rth_open, 2), "hod": round(hi, 2), "lod": round(lo, 2), "fecho_rth": round(cl, 2),
        "range_pts": round(hi - lo, 1), "range_em_sigma": round((hi - lo) / sigma, 2),
        "alvo_pts": round(target, 1), "stop_pts": round(stop, 1),
        "contencao": contencao,
        "niveis": niveis,
    }


def aggregate(days: list[dict]) -> dict:
    """Estatísticas acumuladas de todos os dias completos."""
    done = [x for x in days if x.get("resultado") and not x["resultado"]["parcial"]]
    out = {"dias": len(done), "contencao": {}, "por_tipo": {}}
    for k in C.BANDS:
        key = f"{k:g}"
        rs = [x["resultado"]["contencao"].get(key) for x in done if key in x["resultado"]["contencao"]]
        if rs:
            out["contencao"][key] = {
                "range_dentro_pct": round(100 * sum(r["range_dentro"] for r in rs) / len(rs), 1),
                "fecho_dentro_pct": round(100 * sum(r["fecho_dentro"] for r in rs) / len(rs), 1)}

    groups = {"Bandas ±1σ": lambda n: n["id"].endswith("_1.0") and n["tipo"] == "banda",
              "Bandas ±1,5σ": lambda n: n["id"].endswith("_1.5") and n["tipo"] == "banda",
              "Call/put walls": lambda n: n["tipo"] == "wall",
              "Gamma flip": lambda n: n["tipo"] == "flip",
              "Zonas de confluência": lambda n: n["tipo"] == "zona"}
    for name, f in groups.items():
        ns = [n for x in done for n in x["resultado"]["niveis"] if f(n)]
        touched = [n for n in ns if n["resultado"] != "sem toque"]
        rev = sum(n["resultado"] == "reverteu" for n in touched)
        brk = sum(n["resultado"] == "rompeu" for n in touched)
        out["por_tipo"][name] = {
            "niveis": len(ns), "toques": len(touched), "reverteu": rev, "rompeu": brk,
            "indefinido": len(touched) - rev - brk,
            "taxa_reversao_pct": round(100 * rev / len(touched), 1) if touched else None}
    return out
