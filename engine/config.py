"""Parâmetros do modelo. Muda aqui e o resto do código segue."""
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")

SYMBOL_FUT = "NQ=F"     # futuros Nasdaq (contrato da frente)
SYMBOL_IV = "^VXN"      # índice de volatilidade implícita do Nasdaq-100
SYMBOL_ETF = "QQQ"      # option chain usada para o GEX
SYMBOL_INDEX = "^NDX"   # índice usado no backtest histórico (sem rolls de contratos)

RISK_FREE = 0.04        # taxa sem risco anual para o Black-Scholes
MAX_EXP_DAYS = 35       # só entram no GEX vencimentos até X dias
MAX_EXPIRIES = 20       # máximo de vencimentos pedidos ao Yahoo (evita bloqueios)
STRIKE_RANGE = 0.10     # strikes a ±10% do preço

BANDS = [1.0, 1.5]      # bandas de IV em múltiplos de sigma diário
TOL_SIGMA = 0.15        # confluência: banda e wall a menos de 0,15σ uma da outra
TARGET_SIGMA = 0.30     # forward test: "reverteu" = andou 0,30σ a favor do fade...
STOP_SIGMA = 0.15       # ...antes de andar 0,15σ contra (≈ 2R)

RTH_OPEN = (9, 30)      # sessão regular (hora de Nova Iorque)
RTH_CLOSE = (16, 0)

# --- v2: medição
NEAR_SIGMA = 0.05       # "toque próximo": conta como toque a menos de 0,05σ do nível...
NEAR_MIN_PTS = 8        # ...com um mínimo de 8 pontos
STOP_GRID = [0.10, 0.15, 0.20, 0.30]     # stops testados (em σ)
TARGET_GRID = [0.15, 0.25, 0.30, 0.50, 0.75]  # alvos testados (em σ)

# --- v3: contrato de futuros
FUT_ROOT = "NQ"
FUT_EXCHANGE = "CME"            # formato Yahoo: NQH27.CME
ROLL_DAYS_BEFORE_EXPIRY = 8     # roll na quinta-feira 8 dias antes do vencimento (convenção do CME)
