"""Uso:
  python run.py levels    [--date AAAA-MM-DD]   níveis do dia (antes da abertura)
  python run.py evaluate  [--date AAAA-MM-DD]   resultado do dia (depois do fecho; antes disso fica parcial)
  python run.py evaluate --date all             reavalia todos os dias dos últimos ~60 dias
  python run.py backtest                        backtest das bandas + estatística de exaustão
  python run.py rebuild                         recalcula o resumo do forward test
Com FAKE=1 usa dados simulados.
"""
import argparse
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

from engine import config as C

DATA = Path(__file__).parent / "docs" / "data"
DAYS = DATA / "days"


def session_date() -> date:
    """Dia de sessão relevante em Nova Iorque (fim de semana passa para segunda)."""
    d = datetime.now(C.ET).date()
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


def write(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=1))


def rebuild() -> None:
    from engine.evaluate import aggregate
    days = [json.loads(p.read_text()) for p in sorted(DAYS.glob("*.json"))]
    write(DATA / "index.json", [x["data"] for x in days])
    write(DATA / "forward.json", aggregate(days))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("task", choices=["levels", "evaluate", "backtest", "rebuild"])
    ap.add_argument("--date")
    a = ap.parse_args()
    if a.task == "evaluate" and a.date == "all":
        from engine.evaluate import evaluate
        lim = datetime.now(C.ET).date() - timedelta(days=58)
        for p in sorted(DAYS.glob("*.json")):
            day = json.loads(p.read_text())
            if date.fromisoformat(day["data"]) < lim:
                continue
            res = evaluate(day)
            if res:
                day["resultado"] = res
                write(p, day)
                print(f"Reavaliado {day['data']}")
        rebuild()
        return 0
    d = date.fromisoformat(a.date) if a.date else session_date()

    if a.task == "levels":
        from engine.levels import compute
        day = compute(d)
        old = DAYS / f"{d}.json"
        if old.exists():  # mantém um resultado que já exista
            day["resultado"] = json.loads(old.read_text()).get("resultado")
        write(old, day)
        print(f"Níveis {d}: σ={day['sigma_pts']} pts, call wall {day['gex']['call_wall']}, "
              f"put wall {day['gex']['put_wall']}, zonas {len(day['zonas'])}")
    elif a.task == "evaluate":
        from engine.evaluate import evaluate
        p = DAYS / f"{d}.json"
        if not p.exists():
            print(f"Sem níveis para {d}; nada a avaliar.")
            return 0
        day = json.loads(p.read_text())
        res = evaluate(day)
        if res is None:
            print(f"Sem barras RTH para {d} (feriado ou sessão ainda não abriu).")
            return 0
        day["resultado"] = res
        write(p, day)
        print(f"Avaliado {d}: HOD {res['hod']} LOD {res['lod']} parcial={res['parcial']}")
    elif a.task == "backtest":
        from engine import backtest, exhaustion
        ok = True
        for name, mod, out in (("Backtest", backtest, "backtest.json"), ("Exaustão", exhaustion, "exaustao.json")):
            try:
                write(DATA / out, mod.run())
                print(f"{name} actualizado.")
            except Exception as e:
                ok = False
                print(f"ERRO em {name}: {e!r}")
        if not ok:
            rebuild()
            return 1
    rebuild()
    return 0


if __name__ == "__main__":
    sys.exit(main())
