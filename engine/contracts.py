"""Escolha automática do contrato de NQ pelo calendário do CME.

Contratos trimestrais (H=mar, M=jun, U=set, Z=dez), vencimento na 3.ª sexta-feira do mês.
O roll (quando o volume passa para o contrato seguinte) é na quinta-feira 8 dias antes
do vencimento. A partir desse dia usamos já o contrato seguinte."""
from datetime import date, timedelta

from . import config as C

MONTH_CODES = {3: "H", 6: "M", 9: "U", 12: "Z"}


def third_friday(y: int, m: int) -> date:
    d = date(y, m, 15)                       # a 3.ª sexta está sempre entre 15 e 21
    return d + timedelta(days=(4 - d.weekday()) % 7)


def front_contract(d: date) -> dict:
    y, m = d.year, d.month
    for _ in range(6):
        qm = next(q for q in (3, 6, 9, 12) if q >= m) if m <= 12 else None
        if qm is None:
            y, m = y + 1, 1
            continue
        exp = third_friday(y, qm)
        roll = exp - timedelta(days=C.ROLL_DAYS_BEFORE_EXPIRY)
        if d < roll:
            sym = f"{C.FUT_ROOT}{MONTH_CODES[qm]}{str(y)[-2:]}.{C.FUT_EXCHANGE}"
            return {"simbolo": sym, "vencimento": exp.isoformat(), "roll": roll.isoformat()}
        # já passou o roll deste trimestre: avança para o seguinte
        m = qm + 1
        if m > 12:
            y, m = y + 1, 1
    raise RuntimeError("Não consegui determinar o contrato")


def is_roll_week(d: date) -> bool:
    """True entre o roll e o vencimento do contrato anterior (liquidez a mudar)."""
    prev = front_contract(d - timedelta(days=1))
    cur = front_contract(d)
    if prev["simbolo"] != cur["simbolo"]:
        return True
    # dias entre o roll e o vencimento antigo
    for qm in (3, 6, 9, 12):
        exp = third_friday(d.year, qm)
        if exp - timedelta(days=C.ROLL_DAYS_BEFORE_EXPIRY) <= d <= exp:
            return True
    return False
