"""Executa a Etapa 1 inteira a partir do arquivo de premissas e grava tudo em results/.

Uso:
    python run_matrix.py                         # premissas.yaml, clima PVGIS (com cache)
    python run_matrix.py --premissas outro.yaml --saida results_v2
    python run_matrix.py --sintetico             # clima sintetico, SO para testar o codigo offline
"""
from __future__ import annotations

import argparse
import time
from pathlib import Path

import pandas as pd

from lcoe_fv import energy, plots, premissas, scenarios, weather


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--premissas", default="premissas.yaml")
    ap.add_argument("--saida", default="results")
    ap.add_argument("--sintetico", action="store_true", help="clima sintetico (nao usar nos resultados)")
    ap.add_argument("--deslocamento", type=float, default=30.0,
                    help="minutos somados ao rotulo horario para a posicao solar (padrao 30)")
    args = ap.parse_args()

    t0 = time.perf_counter()
    p = premissas.carregar(args.premissas)
    saida = Path(args.saida)
    (saida / "figuras").mkdir(parents=True, exist_ok=True)

    auditoria = premissas.auditar(p)
    if len(auditoria):
        for situacao, n in auditoria["situacao"].value_counts().items():
            print(f"Auditoria de premissas: {n} x {situacao}")
        print(f"  (detalhes em {saida}/auditoria_premissas.csv)")

    obter = None
    if args.sintetico:
        print("ATENCAO: clima SINTETICO - resultados sem validade, apenas teste do codigo.")
        def obter(chave, loc):
            return weather.sintetico_ceu_claro(loc["lat"], loc["lon"], loc.get("alt", 0))

    energias = scenarios.simular_energias(p, obter_clima=obter, deslocamento_min=args.deslocamento)
    t_energia = time.perf_counter() - t0

    nomes = {L: d["nome"] for L, d in p["localidades"].items()}
    tab_energia = scenarios.tabela_energia(p, energias)
    mensal = pd.concat({f"{L}-{T}": r.mensal for (L, T), r in energias.items()}, names=["caso"]).reset_index()
    hsp = pd.DataFrame([{"caso": f"{L}-{T}", **energy.conferencia_hsp(r, float(premissas.v(p["energia"]["pr_referencia"])))} for (L, T), r in energias.items()])
    casos = scenarios.matriz(p, energias)
    casos.insert(0, "caso", casos["local"] + "-" + casos["financiamento"] + "-" + casos["arranjo"])
    torn = scenarios.tornado(p, energias)
    selic = scenarios.selic_menor(p, energias)
    decomp = scenarios.decomposicao(p, energias)

    n_valid = int(casos["elegivel"].sum())
    print(f"Casos: {len(casos)} combinacoes, {n_valid} validas")

    tabelas = {
        "casos": casos, "energia": tab_energia, "energia_mensal": mensal, "conferencia_hsp": hsp,
        "tornado": torn, "selic_menor": selic, "decomposicao": decomp,
        "premissas": premissas.tabela(p), "auditoria_premissas": auditoria,
    }
    for nome, df in tabelas.items():
        df.to_csv(saida / f"{nome}.csv", index=False, encoding="utf-8-sig")
    with pd.ExcelWriter(saida / "resultados_lcoe.xlsx") as xls:
        for nome, df in tabelas.items():
            df.to_excel(xls, sheet_name=nome[:31], index=False)
    pd.DataFrame([decomp.attrs]).to_csv(saida / "decomposicao_detalhe.csv", index=False)

    figs = {
        "lcoe_por_local": plots.lcoe_por_local(casos, nomes),
        "tornado": plots.tornado(torn),
        "composicao_T1_F2": plots.composicao(
            casos[(casos["arranjo"] == "T1") & (casos["financiamento"] == "F2")].assign(
                caso=lambda d: d["local"].map(nomes)), "caso"),
        "decomposicao": plots.cascata_decomposicao(decomp),
        "energia_mensal_T1": plots.energia_mensal(
            {nomes[L]: energias[(L, "T1")].mensal["E_kWh"] / 1000 for L in p["localidades"]
             if (L, "T1") in energias}, "Energia mensal injetada, arranjo T1"),
    }
    (saida / "clima_pvsyst").mkdir(exist_ok=True)
    for L, clima in scenarios.simular_energias.climas.items():
        weather.exportar_para_pvsyst(clima, saida / "clima_pvsyst" / f"{L}_clima_UTC-3.csv")

    for nome, fig in figs.items():
        fig.savefig(saida / "figuras" / f"{nome}.png")

    print(tab_energia[["local", "arranjo", "E1_MWh", "Yf_kWh_kWp", "PR"]].round(3).to_string(index=False))
    print(f"\nDecomposicao {decomp.attrs['local_b']}->{decomp.attrs['local_a']}: "
          f"total {decomp.attrs['total']:.1f} BRL/MWh, recurso {decomp['BRL_MWh'][1]:.1f}, "
          f"financiamento {decomp['BRL_MWh'][2]:.1f}")
    print(f"Tempo: energia {t_energia:.1f} s, total {time.perf_counter() - t0:.1f} s. Saidas em {saida}/")


if __name__ == "__main__":
    main()
