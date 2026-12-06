"""Comparacao app x PVsyst (Secao 4.3): energia mensal/anual, PR e LCOE."""
from __future__ import annotations

import pandas as pd

from .energy import ResultadoEnergia

TOLERANCIA = 0.03


def ler_mensal_pvsyst(arquivo) -> pd.DataFrame:
    """Le a tabela mensal do PVsyst salva como CSV com as colunas:
    mes (1-12), GlobHor (kWh/m2), GlobInc (kWh/m2), E_Grid (kWh). Veja o modelo em
    validation/pvsyst/modelo_mensal_pvsyst.csv.
    """
    df = pd.read_csv(arquivo, sep=None, engine="python")
    df.columns = [c.strip() for c in df.columns]
    return df.set_index("mes")


def comparar(res: ResultadoEnergia, pvsyst: pd.DataFrame) -> pd.DataFrame:
    app = res.mensal
    out = pd.DataFrame({
        "GHI_app": app["GHI_kWh_m2"], "GHI_PVsyst": pvsyst["GlobHor"],
        "GlobInc_app": app["H_plano_kWh_m2"], "GlobInc_PVsyst": pvsyst["GlobInc"],
        "E_app_kWh": app["E_kWh"], "E_PVsyst_kWh": pvsyst["E_Grid"],
    })
    out.loc["Ano"] = out.sum()
    out["dGlobInc_pct"] = 100 * (out["GlobInc_app"] / out["GlobInc_PVsyst"] - 1)
    out["dE_pct"] = 100 * (out["E_app_kWh"] / out["E_PVsyst_kWh"] - 1)
    out["PR_app"] = out["E_app_kWh"] / (out["GlobInc_app"] * res.kwp)
    out["PR_PVsyst"] = out["E_PVsyst_kWh"] / (out["GlobInc_PVsyst"] * res.kwp)
    out.attrs["aprovado"] = abs(out.loc["Ano", "dE_pct"]) <= 100 * TOLERANCIA
    return out


def comparar_lcoe(lcoe_app: float, lcoe_pvsyst: float) -> dict:
    d = lcoe_app / lcoe_pvsyst - 1
    return {"LCOE_app": lcoe_app, "LCOE_PVsyst": lcoe_pvsyst, "diferenca_pct": 100 * d,
            "aprovado": abs(d) <= TOLERANCIA}
