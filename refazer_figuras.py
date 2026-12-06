"""Refaz a figura de energia mensal a partir de results/energia_mensal.csv, sem simular de novo.
Uso: python refazer_figuras.py [--saida results] [--premissas premissas.yaml]"""
import argparse
from pathlib import Path

import pandas as pd

from lcoe_fv import plots, premissas

ap = argparse.ArgumentParser()
ap.add_argument("--saida", default="results")
ap.add_argument("--premissas", default="premissas.yaml")
a = ap.parse_args()
saida = Path(a.saida)
p = premissas.carregar(a.premissas)
nomes = {L: d["nome"] for L, d in p["localidades"].items()}
m = pd.read_csv(saida / "energia_mensal.csv")
for T in ("T1", "T2"):
    series = {nomes[L]: m[m["caso"] == f"{L}-{T}"].set_index("mes")["E_kWh"] / 1000
              for L in p["localidades"] if (m["caso"] == f"{L}-{T}").any()}
    if series:
        destino = saida / "figuras" / f"energia_mensal_{T}.png"
        destino.parent.mkdir(parents=True, exist_ok=True)
        plots.energia_mensal(series, f"Energia mensal injetada, arranjo {T}").savefig(destino, dpi=300)
        print("salvo", destino)
