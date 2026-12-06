"""Matriz de cenarios (6 locais x 4 financiamentos x 2 arranjos), sensibilidades e decomposicao."""
from __future__ import annotations

from typing import Callable

import pandas as pd

from . import energy, finance, weather
from .premissas import com_alteracao, v

FINANCIAMENTOS = ["F1", "F2", "F3", "F4"]


# --------------------------------------------------------------------------- energia
def simular_energias(p: dict, locais: list[str] | None = None, arranjos: list[str] | None = None,
                     obter_clima: Callable[[str, dict], pd.DataFrame] | None = None,
                     deslocamento_min: float = 30.0) -> dict:
    """Simula cada par (local, arranjo). Devolve {(L, T): ResultadoEnergia}."""
    locais = locais or list(p["localidades"])
    arranjos = arranjos or list(p["arranjos"])
    fonte = p["energia"].get("fonte_clima", "pvgis")
    if obter_clima is None:
        def obter_clima(chave, loc):
            return weather.carregar_ou_baixar(chave, loc["lat"], loc["lon"], fonte)
    out = {}
    climas = {}
    for L in locais:
        loc = p["localidades"][L]
        clima = obter_clima(L, loc)
        climas[L] = clima
        for T in arranjos:
            out[(L, T)] = energy.simular(clima, loc["lat"], loc["lon"], loc.get("alt", 0),
                                         p["arranjos"][T], p["energia"], deslocamento_min)
    simular_energias.climas = climas  # ultimo conjunto de climas usado (para exportar ao PVsyst)
    return out


def tabela_energia(p: dict, energias: dict) -> pd.DataFrame:
    linhas = []
    for (L, T), res in energias.items():
        linhas.append({"local": L, "nome": p["localidades"][L]["nome"], "arranjo": T, **res.resumo()})
    return pd.DataFrame(linhas)


# --------------------------------------------------------------------------- um caso
def calcular_caso(p: dict, L: str, F: str, T: str, res: energy.ResultadoEnergia, *,
                  capex_total_wp: float | None = None, fator_cambio: float = 1.0,
                  fator_yf: float = 1.0, delta_ke: float = 0.0, delta_kd: float = 0.0,
                  degradacao: float | None = None, vida: int | None = None,
                  fundo: str | None = "auto", e1_mwh: float | None = None) -> dict:
    """LCOE de um caso. Os argumentos opcionais servem as sensibilidades.

    fundo="auto" usa a linha regional do proprio local L.
    e1_mwh substitui a energia simulada (usado na decomposicao e na validacao PVsyst).
    """
    loc = p["localidades"][L]
    if fundo == "auto":
        fundo = loc.get("fundo")
    tx = finance.taxas(p, F, fundo)
    base = {"local": L, "nome": loc["nome"], "financiamento": F, "arranjo": T,
            "kWp": res.kwp, "kWac": res.kwac}
    if tx is None:
        return {**base, "elegivel": False, "LCOE_BRL_MWh": None}
    ke, kd = tx.ke + delta_ke, tx.kd + (delta_kd if tx.dv > 0 else 0.0)
    rn = finance.wacc_nominal(ke, kd, tx.dv)
    r = finance.taxa_real(rn, float(v(p["macro"]["ipca"])))
    e = p["economia"]
    vida = int(vida if vida is not None else v(e["vida_util"]))
    deg = float(degradacao if degradacao is not None else v(e["degradacao"]))
    capex = finance.capex_itens(p["arranjos"][T], res.kwp, fator_cambio, capex_total_wp)
    custos = finance.custos_anuais(p, capex, res.kwac, vida)
    e1 = (e1_mwh if e1_mwh is not None else res.e1_kwh / 1000) * fator_yf
    out = finance.lcoe(sum(capex.values()), custos, e1, deg, r, vida, float(v(e["valor_residual"])))
    return {**base, "elegivel": True, "Ke": ke, "Kd": kd if tx.dv > 0 else None, "D/V": tx.dv,
            "r_nominal": rn, "r_real": r, "CAPEX_BRL": sum(capex.values()),
            "CAPEX_BRL_Wp": sum(capex.values()) / (res.kwp * 1000), "E1_MWh": e1,
            "Yf_kWh_kWp": e1 * 1000 / res.kwp, "LCOE_BRL_MWh": out.lcoe,
            **{f"LCOE_{k}": x for k, x in out.composicao.items()}}


# --------------------------------------------------------------------------- matriz
def matriz(p: dict, energias: dict) -> pd.DataFrame:
    """Todos os casos; os inelegiveis aparecem com elegivel=False (fazem parte do resultado)."""
    linhas = []
    for (L, T), res in energias.items():
        for F in FINANCIAMENTOS:
            linhas.append(calcular_caso(p, L, F, T, res))
    return pd.DataFrame(linhas)


# --------------------------------------------------------------------------- sensibilidades
def tornado(p: dict, energias: dict) -> pd.DataFrame:
    s = p["sensibilidade"]
    cb = s["caso_base"]
    L, F, T = cb["localidade"], cb["financiamento"], cb["arranjo"]
    res = energias[(L, T)]
    base = calcular_caso(p, L, F, T, res)["LCOE_BRL_MWh"]
    capex_base = sum(float(v(x)) for x in p["arranjos"][T]["capex"].values())
    dp = s["taxa_var_pp"]
    fatores = [
        ("CAPEX (BRL/Wp)", f"{s['capex_min']:.2f}", f"{s['capex_max']:.2f}",
         {"capex_total_wp": s["capex_min"]}, {"capex_total_wp": s["capex_max"]}),
        ("Cambio", f"-{s['cambio_var']:.0%}", f"+{s['cambio_var']:.0%}",
         {"fator_cambio": 1 - s["cambio_var"]}, {"fator_cambio": 1 + s["cambio_var"]}),
        ("K_e", f"-{dp*100:.0f} p.p.", f"+{dp*100:.0f} p.p.", {"delta_ke": -dp}, {"delta_ke": dp}),
        ("K_d", f"-{dp*100:.0f} p.p.", f"+{dp*100:.0f} p.p.", {"delta_kd": -dp}, {"delta_kd": dp}),
        ("Y_f", f"-{s['yf_var']:.0%}", f"+{s['yf_var']:.0%}",
         {"fator_yf": 1 - s["yf_var"]}, {"fator_yf": 1 + s["yf_var"]}),
        ("Degradacao", f"{s['degradacao_min']:.1%}/ano", f"{s['degradacao_max']:.1%}/ano",
         {"degradacao": s["degradacao_min"]}, {"degradacao": s["degradacao_max"]}),
        ("Vida util", f"{s['vida_min']} anos", f"{s['vida_max']} anos",
         {"vida": s["vida_min"]}, {"vida": s["vida_max"]}),
    ]
    linhas = []
    for nome, rot_a, rot_b, kw_a, kw_b in fatores:
        la = calcular_caso(p, L, F, T, res, **kw_a)["LCOE_BRL_MWh"]
        lb = calcular_caso(p, L, F, T, res, **kw_b)["LCOE_BRL_MWh"]
        linhas.append({"fator": nome, "rotulo_min": rot_a, "rotulo_max": rot_b,
                       "LCOE_min_param": la, "LCOE_max_param": lb, "LCOE_base": base,
                       "amplitude": abs(lb - la)})
    df = pd.DataFrame(linhas).sort_values("amplitude", ascending=False).reset_index(drop=True)
    df.attrs["caso_base"] = f"{L}-{F}-{T}"
    df.attrs["capex_base_wp"] = capex_base
    return df


def selic_menor(p: dict, energias: dict) -> pd.DataFrame:
    """Repete os casos do local/arranjo base com a Selic deslocada (K_e e linhas Selic/CDI)."""
    s = p["sensibilidade"]
    cb = s["caso_base"]
    L, T = cb["localidade"], cb["arranjo"]
    p2 = com_alteracao(p, "macro.selic", float(v(p["macro"]["selic"])) + s["selic_delta"])
    linhas = []
    for F in FINANCIAMENTOS:
        a = calcular_caso(p, L, F, T, energias[(L, T)])
        b = calcular_caso(p2, L, F, T, energias[(L, T)])
        if not a["elegivel"]:
            linhas.append({"caso": f"{L}-{F}-{T}", "elegivel": False})
            continue
        linhas.append({"caso": f"{L}-{F}-{T}", "elegivel": True,
                       "r_real_base": a["r_real"], "r_real_selic": b["r_real"],
                       "LCOE_base": a["LCOE_BRL_MWh"], "LCOE_selic": b["LCOE_BRL_MWh"],
                       "variacao_pct": 100 * (b["LCOE_BRL_MWh"] / a["LCOE_BRL_MWh"] - 1)})
    df = pd.DataFrame(linhas)
    df.attrs["selic"] = float(v(p2["macro"]["selic"]))
    return df


def melhor_financiamento(p: dict, L: str, T: str, energias: dict) -> str:
    casos = [calcular_caso(p, L, F, T, energias[(L, T)]) for F in FINANCIAMENTOS]
    casos = [c for c in casos if c["elegivel"]]
    return min(casos, key=lambda c: c["LCOE_BRL_MWh"])["financiamento"]


def decomposicao(p: dict, energias: dict) -> pd.DataFrame:
    """Separa a diferenca de LCOE entre dois locais em efeito recurso solar e efeito financiamento.

    Cada local usa a sua melhor linha elegivel. Troca-se um fator por vez, nas duas
    ordens, e reporta-se a media (os efeitos interagem, a ordem muda a divisao).
    """
    d = p["sensibilidade"]["decomposicao"]
    A, B, T = d["local_a"], d["local_b"], d["arranjo"]
    fa, fb = melhor_financiamento(p, A, T, energias), melhor_financiamento(p, B, T, energias)
    ea, eb = energias[(A, T)].e1_kwh / 1000, energias[(B, T)].e1_kwh / 1000
    fundo_a, fundo_b = p["localidades"][A].get("fundo"), p["localidades"][B].get("fundo")
    res = energias[(B, T)]

    def l(e1, F, fundo):
        return calcular_caso(p, B, F, T, res, e1_mwh=e1, fundo=fundo)["LCOE_BRL_MWh"]

    l_bb = l(eb, fb, fundo_b)          # local B: recurso B, financiamento B
    l_ab = l(ea, fb, fundo_b)          # recurso A, financiamento B
    l_ba = l(eb, fa, fundo_a)          # recurso B, financiamento A
    l_aa = l(ea, fa, fundo_a)          # local A completo
    rec_1, fin_1 = l_ab - l_bb, l_aa - l_ab      # ordem 1: recurso primeiro
    fin_2, rec_2 = l_ba - l_bb, l_aa - l_ba      # ordem 2: financiamento primeiro
    total = l_aa - l_bb
    linhas = [
        {"etapa": f"LCOE {B} ({fb})", "BRL_MWh": l_bb},
        {"etapa": "Efeito recurso solar (media das ordens)", "BRL_MWh": (rec_1 + rec_2) / 2},
        {"etapa": "Efeito financiamento (media das ordens)", "BRL_MWh": (fin_1 + fin_2) / 2},
        {"etapa": f"LCOE {A} ({fa})", "BRL_MWh": l_aa},
    ]
    df = pd.DataFrame(linhas)
    df.attrs.update({"total": total, "recurso_ordem1": rec_1, "recurso_ordem2": rec_2,
                     "financiamento_ordem1": fin_1, "financiamento_ordem2": fin_2,
                     "local_a": A, "local_b": B, "fin_a": fa, "fin_b": fb, "arranjo": T,
                     "parcela_recurso_pct": 100 * (rec_1 + rec_2) / 2 / total if total else None})
    return df
