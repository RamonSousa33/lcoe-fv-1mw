# LCOE de usina fotovoltaica de 1 MWac

Aplicativo e núcleo de cálculo do trabalho "LCOE de Usina Fotovoltaica de 1 MW e Aplicativo de Cálculo"
(PROPECAUT, Ifes Campus Serra, 2026). O mesmo código gera os resultados da Etapa 1 (44 casos e sensibilidades)
e alimenta o aplicativo da Etapa 2.

- Energia: simulação horária com pvlib. T1 usa estrutura fixa e transposição de Perez. T2 usa seguidor de 1 eixo com backtracking e módulo bifacial (modelo *infinite sheds*). As perdas são declaradas e o clipping segue a razão DC/AC.
- LCOE: formulação da Seção 2.2 do enunciado, em base real, com a taxa r dada pela média ponderada entre K_e e K_d e convertida pelo IPCA.
- Matriz: 6 localidades × 4 financiamentos × 2 arranjos = 48 combinações, das quais 44 são válidas. F3 não se aplica a Serra nem a Porto Alegre.
- Sensibilidades: tornado sobre L1-F2-T1, Selic 2 p.p. mais baixa e decomposição L2 × L5 em efeito do recurso solar e efeito do financiamento.

## Instalação

Requer Python 3.11 ou mais novo.

```bash
git clone <url-do-repositorio>
cd lcoe-fv-1mw
python -m venv .venv
# Windows: .venv\Scripts\activate    Linux/Mac: source .venv/bin/activate
pip install -r requirements.txt
```

## Uso

```bash
python run_matrix.py          # Etapa 1 completa -> results/ (tabelas .csv/.xlsx e figuras .png)
streamlit run app.py          # aplicativo (formulário, local novo, matriz, sensibilidades, validação)
pytest                        # testes unitários
```

Na primeira execução, o clima de cada local é baixado do PVGIS (ano típico horário) e guardado em `data/clima/`.
As execuções seguintes usam esse cache, que também é o arquivo meteorológico oficial do trabalho. Uma cópia no
formato de importação ASCII do PVsyst (hora legal UTC−3, colunas separadas) é gravada em `results/clima_pvsyst/`.
Com o cache pronto, a matriz completa roda em poucos segundos; o requisito é menos de 5 minutos.

`python run_matrix.py --sintetico` usa clima sintético de céu claro e serve **apenas** para testar o código sem
internet. Os números gerados assim não valem como resultado.

## Premissas

Todas as premissas ficam em `premissas.yaml`. Cada valor tem os campos `valor`, `unidade`, `fonte` e `data`.
O aplicativo aceita YAML, JSON ou a planilha exportada pela aba Premissas, e permite editar tudo pelo formulário.

- `fonte` com **CONFIRMAR**: valor de partida do enunciado (11/11/2026). Confirme na fonte primária e atualize a data.
- `fonte` com **PLACEHOLDER**: valor ilustrativo, posto só para o código rodar. **Substitua antes da entrega.**
  Entram aqui o rateio do CAPEX, os spreads, as taxas FNE/FCO/FNO, o seguro, o arrendamento, as perdas e os parâmetros do módulo.

O `run_matrix.py` grava `results/auditoria_premissas.csv`, e a aba Premissas do app mostra a mesma auditoria:
a lista de todo parâmetro sem fonte, sem data, PLACEHOLDER ou a confirmar. Pelas regras do enunciado, número sem
fonte ou sem data zera o critério correspondente.

## Estrutura

```text
premissas.yaml          premissas com fonte e data
run_matrix.py           Etapa 1 completa (matriz, sensibilidades, figuras)
app.py                  interface Streamlit (só chama o núcleo)
lcoe_fv/
  premissas.py          leitura, auditoria, edição em tabela
  weather.py            PVGIS, NASA POWER, CSV (INPE/CRESESB), cache, exportação para o PVsyst
  energy.py             simulação horária T1/T2, perdas, clipping, PR, conferência por HSP
  finance.py            taxas, K_d por estrutura, CAPEX por item, custos anuais, LCOE e composição
  scenarios.py          matriz, tornado, Selic, decomposição recurso × capital
  validation.py         comparação com o PVsyst (energia mensal/anual, PR, LCOE)
  plots.py              gráficos do artigo e do app
tests/test_finance.py   testes (anuidade, LCOE sem degradação, câmbio, 44 casos, etc.)
validation/pvsyst/      relatórios, .PAN/.OND/.MET e tabela mensal do PVsyst
```

## Uso como biblioteca

```python
from lcoe_fv import premissas, scenarios
p = premissas.carregar("premissas.yaml")
energias = scenarios.simular_energias(p)          # {(local, arranjo): ResultadoEnergia}
casos = scenarios.matriz(p, energias)              # DataFrame com os 48 casos (44 elegíveis)
```

## Validação no PVsyst (Seção 4.3)

1. Importe no PVsyst o arquivo de `results/clima_pvsyst/` do local. Ele tem as mesmas horas e os mesmos valores usados pelo app.
2. Use no PVsyst os mesmos parâmetros de `premissas.yaml`: albedo, Uc/Uv, perdas e DC/AC.
3. Salve a tabela mensal do PVsyst no formato de `validation/pvsyst/modelo_mensal_pvsyst.csv` e envie na aba Validação do app.
4. LCOE L1-F1-T1: compare o valor do PVsyst com o do app. Para isolar a parte financeira, calcule também o LCOE do app com a E_Grid do PVsyst.

## Simplificações do modelo de energia (declarar no artigo)

- Potência CC pelo modelo PVWatts, com o coeficiente de temperatura do datasheet. O PVsyst usa o modelo de um diodo do .PAN. Para aproximar mais, os parâmetros podem ser lidos com `pvlib.iotools.read_panond`.
- Perda ôhmica CC proporcional à potência (I²R com tensão aproximadamente constante). As demais perdas são fatores fixos.
- IAM pelo modelo físico de Fresnel; a parcela difusa usa o fator integrado de Marion.
- Posição solar calculada no meio do intervalo horário (parâmetro `--deslocamento`). Confira contra o PVsyst.

## Licença

MIT. Veja `LICENSE`.
