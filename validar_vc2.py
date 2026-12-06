"""Validacao app x PVsyst com o mesmo equipamento da versao do PVsyst do grupo (CS6U-320P + Ingecon 880 kWac).

Casos:
  ECO  - variante VC2 original (Ecoporanga, Meteonorm, com horizonte e sombra). Validacao preliminar:
         climas diferentes, entao compare o PR.
  L1   - copia da VC2 em Serra, com o clima do app (results/clima_pvsyst/L1_clima_UTC-3.csv),
         SEM horizonte e SEM sombreamento proximo. Validacao oficial (Secao 4.3).
  L2   - idem em Bom Jesus da Lapa.

Uso:
  python validar_vc2.py                                   (ECO, tabela do relatorio VC2)
  python validar_vc2.py --local L1 --pvsyst validation/pvsyst/L1_T1_pvsyst.csv
  python validar_vc2.py --local L2 --pvsyst validation/pvsyst/L2_T1_pvsyst.csv
"""
import argparse
from pathlib import Path

from lcoe_fv import plots, premissas, validation, weather
from lcoe_fv.energy import simular


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--local", default="ECO", choices=["ECO", "L1", "L2"])
    ap.add_argument("--pvsyst", default="validation/pvsyst/VC2_ecoporanga_mensal.csv")
    ap.add_argument("--sintetico", action="store_true", help="so para testar o codigo")
    args = ap.parse_args()

    p = premissas.carregar("premissas_vc2.yaml")
    if args.local != "ECO":   # copias sem horizonte e sem sombreamento proximo
        p["energia"]["perdas"]["indisponibilidade"]["valor"] = 0.0
    loc = p["localidades"][args.local]
    if args.sintetico:
        clima = weather.sintetico_ceu_claro(loc["lat"], loc["lon"], loc["alt"])
    else:   # L1 e L2 reutilizam o mesmo cache da matriz (data/clima/L1_pvgis.csv)
        clima = weather.carregar_ou_baixar(args.local, loc["lat"], loc["lon"], "pvgis")
    res = simular(clima, loc["lat"], loc["lon"], loc["alt"], p["arranjos"]["T1"], p["energia"])
    comp = validation.comparar(res, validation.ler_mensal_pvsyst(args.pvsyst))
    comp["dPR_pct"] = 100 * (comp["PR_app"] / comp["PR_PVsyst"] - 1)

    saida = Path("results/validacao_pvsyst")
    saida.mkdir(parents=True, exist_ok=True)
    comp.round(4).to_csv(saida / f"comparacao_{args.local}.csv", encoding="utf-8-sig")
    plots.energia_mensal({"App": comp["E_app_kWh"].drop("Ano") / 1000,
                          "PVsyst": comp["E_PVsyst_kWh"].drop("Ano") / 1000},
                         f"Energia mensal {loc['nome']}: app x PVsyst").savefig(saida / f"energia_mensal_{args.local}.png")
    a = comp.loc["Ano"]
    print(comp[["GHI_app", "GHI_PVsyst", "GlobInc_app", "GlobInc_PVsyst", "E_app_kWh", "E_PVsyst_kWh",
                "dE_pct", "PR_app", "PR_PVsyst"]].round(3).to_string())
    print(f"\n{loc['nome']}: GHI {100*(a['GHI_app']/a['GHI_PVsyst']-1):+.1f}% | GlobInc {a['dGlobInc_pct']:+.2f}% | "
          f"Energia {a['dE_pct']:+.2f}% | PR app {a['PR_app']:.3f} x PVsyst {a['PR_PVsyst']:.3f} ({a['dPR_pct']:+.2f}%)")
    if args.local != "ECO":
        print("APROVADO (<= 3% na energia anual)" if abs(a["dE_pct"]) <= 3 else "ACIMA DE 3%: ver a cascata GHI -> GlobInc -> E")
    print(f"Saidas em {saida}/")


if __name__ == "__main__":
    main()
