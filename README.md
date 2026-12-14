# IV Walls · NQ

Níveis diários para os futuros do Nasdaq (NQ): bandas de volatilidade implícita, walls de GEX (market maker exposure) e zonas de confluência, com forward test automático e backtest histórico das bandas.

Tudo corre de graça no GitHub: o **GitHub Actions** calcula os dados e o **GitHub Pages** mostra o site.

## Montar (uma vez, ~10 minutos)

1. Cria um repositório novo no GitHub (pode ser privado só se tiveres GitHub Pro; para Pages grátis, **público**). Nome sugerido: `ivwalls`.
2. Envia estes ficheiros para o repositório (Add file → Upload files). Atenção: a pasta `.github` começa por ponto e o Finder/Explorador esconde-a. Se não aparecer, cria o ficheiro à mão: Add file → Create new file → nome `.github/workflows/daily.yml` → cola o conteúdo.
3. Settings → Pages → Source: *Deploy from a branch* → Branch `main`, pasta `/docs` → Save.
4. Actions → (se pedir) "I understand my workflows, go ahead and enable them".

## Primeiro teste

Actions → **Daily** → **Run workflow**, e escolhe a tarefa:

- `levels` — níveis do dia (calculados com os dados até ao fecho anterior).
- `evaluate` — resultado do dia. Antes das 21:00 (Lisboa) fica marcado como parcial.
- `backtest` — estatísticas históricas das bandas desde 2002 (corre uma vez para ver logo resultados).

O site fica em `https://<o-teu-utilizador>.github.io/ivwalls/`.

## Horários automáticos (dias úteis)

| Tarefa | UTC | Lisboa |
|---|---|---|
| levels | 12:00 | 12:00 |
| evaluate | 21:30 | 21:30 |
| backtest | domingo 10:00 | domingo 10:00 |

O GitHub às vezes atrasa os agendamentos alguns minutos. Em feriados dos EUA não há sessão e o dia fica sem resultado.

## Parâmetros

Estão todos em `engine/config.py`: bandas (1σ, 1,5σ), tolerância de confluência (0,15σ), alvo/stop do fade simulado (0,30σ / 0,15σ), vencimentos incluídos no GEX, etc.

## Correr no teu PC (opcional)

```
pip install -r requirements.txt
python run.py levels
python run.py evaluate
python run.py backtest
```

`FAKE=1 python run.py levels` usa dados simulados (só para testar o código).

## Limitações

- Dados do Yahoo Finance via `yfinance`: grátis mas não oficiais; às vezes falham.
- O open interest é do fecho anterior e não inclui o volume 0DTE do próprio dia.
- O GEX assume dealers comprados em calls e vendidos em puts — é uma estimativa.
- O backtest só cobre as bandas; o GEX só pode ser validado no forward test.

Ferramenta de estudo, não é aconselhamento financeiro.
