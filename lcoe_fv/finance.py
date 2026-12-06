"""Funcoes financeiras: taxas, custo da divida por estrutura, CAPEX, custos anuais e LCOE.

Formulacao da Secao 2.2 do enunciado, em base real (precos constantes de 2026):

    LCOE = [I0 + sum_t (O&M_t + R_t + S_t + L_t)(1+r)^-t - V_N (1+r)^-N]
           / sum_t E1 (1-d)^(t-1) (1+r)^-t

    r_nom = (E/V) K_e + (D/V) K_d ;  r = (1 + r_nom)/(1 + pi) - 1
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .premissas import v


# --------------------------------------------------------------------------- taxas
def taxa_real(nominal: float, inflacao: float) -> float:
    return (1 + nominal) / (1 + inflacao) - 1


def wacc_nominal(ke: float, kd: float, dv: float) -> float:
    return (1 - dv) * ke + dv * kd


def fator_recuperacao_capital(r: float, n: int) -> float:
    if abs(r) < 1e-12:
        return 1 / n
    return r * (1 + r) ** n / ((1 + r) ** n - 1)


def custo_capital_proprio(p: dict) -> float:
    m = p["macro"]
    return float(v(m["selic"])) + float(v(m["ke_premio"]))


def custo_divida(p: dict, financiamento: str, fundo: str | None) -> float | None:
    """K_d nominal da estrutura; None quando a estrutura nao se aplica ao local."""
    m, f = p["macro"], p["financiamento"]
    selic, ipca = float(v(m["selic"])), float(v(m["ipca"]))
    if financiamento == "F1":
        return 0.0
    if financiamento == "F2":
        spread = float(v(f["F2"]["spread"]))
        if f["F2"].get("indexador", "TLP").upper() == "SELIC":
            return selic + spread
        return (1 + float(v(m["tlp_real"]))) * (1 + ipca) - 1 + spread
    if financiamento == "F3":
        if not fundo:
            return None
        return float(v(f["F3"]["taxa_fundo"][fundo]))
    if financiamento == "F4":
        cdi = selic + float(v(m["cdi_menos_selic"]))
        return cdi + float(v(f["F4"]["spread"]))
    raise ValueError(f"Estrutura de financiamento desconhecida: {financiamento}")


@dataclass
class Taxas:
    ke: float
    kd: float
    dv: float
    r_nominal: float
    r_real: float


def taxas(p: dict, financiamento: str, fundo: str | None) -> Taxas | None:
    kd = custo_divida(p, financiamento, fundo)
    if kd is None:
        return None
    ke = custo_capital_proprio(p)
    dv = float(v(p["financiamento"][financiamento]["dv"]))
    rn = wacc_nominal(ke, kd, dv)
    return Taxas(ke, kd, dv, rn, taxa_real(rn, float(v(p["macro"]["ipca"]))))


# --------------------------------------------------------------------------- custos
def capex_itens(arranjo: dict, kwp: float, fator_cambio: float = 1.0,
                capex_total_wp: float | None = None) -> dict[str, float]:
    """CAPEX por item em BRL.

    fator_cambio: cambio usado / cambio base (atua so na parcela importada).
    capex_total_wp: se informado, reescala todos os itens para esse total (BRL/Wp).
    """
    itens = arranjo["capex"]
    base = {k: float(v(x)) for k, x in itens.items()}
    escala = 1.0
    if capex_total_wp is not None:
        escala = capex_total_wp / sum(base.values())
    out = {}
    for k, x in itens.items():
        imp = float(x.get("importado", 0.0)) if isinstance(x, dict) else 0.0
        out[k] = base[k] * escala * (1 + imp * (fator_cambio - 1)) * kwp * 1000
    return out


@dataclass
class FluxoCustos:
    """Custos anuais (BRL, valores reais) por componente, anos 1..N."""
    om: np.ndarray
    encargos: np.ndarray
    seguro: np.ndarray
    arrendamento: np.ndarray
    reposicao: np.ndarray

    def total(self) -> np.ndarray:
        return self.om + self.encargos + self.seguro + self.arrendamento + self.reposicao


def custos_anuais(p: dict, capex: dict[str, float], kwac: float, vida: int) -> FluxoCustos:
    e = p["economia"]
    capex_total = sum(capex.values())
    um = np.ones(vida)
    reposicao = np.zeros(vida)
    ano = int(v(e["ano_reposicao_inversor"]))
    if 1 <= ano <= vida:
        reposicao[ano - 1] = capex.get("inversores", 0.0) * float(v(e["fator_custo_reposicao"]))
    return FluxoCustos(
        om=um * float(v(e["om"])) * kwac,
        encargos=um * float(v(e["encargos"])) * kwac,
        seguro=um * float(v(e["seguro"])) * capex_total,
        arrendamento=um * float(v(e["arrendamento"])),
        reposicao=reposicao,
    )


# --------------------------------------------------------------------------- LCOE
@dataclass
class ResultadoLCOE:
    lcoe: float                         # BRL/MWh
    composicao: dict = field(default_factory=dict)   # BRL/MWh por componente
    energia_descontada_mwh: float = 0.0


def lcoe(capex_total: float, custos: FluxoCustos, e1_mwh: float, degradacao: float,
         r: float, vida: int, valor_residual: float = 0.0) -> ResultadoLCOE:
    """LCOE em BRL/MWh (base real), com composicao por componente."""
    t = np.arange(1, vida + 1)
    desc = (1 + r) ** (-t)
    energia = float(np.sum(e1_mwh * (1 - degradacao) ** (t - 1) * desc))
    comp = {
        "investimento": capex_total,
        "O&M": float(np.sum(custos.om * desc)),
        "encargos": float(np.sum(custos.encargos * desc)),
        "seguro": float(np.sum(custos.seguro * desc)),
        "arrendamento": float(np.sum(custos.arrendamento * desc)),
        "reposicao": float(np.sum(custos.reposicao * desc)),
        "valor_residual": -valor_residual * (1 + r) ** (-vida),
    }
    comp = {k: x / energia for k, x in comp.items()}
    return ResultadoLCOE(sum(comp.values()), comp, energia)


def lcoe_anualidade(capex_total: float, custo_anual: float, e1_mwh: float, r: float, vida: int) -> float:
    """Solucao analitica sem degradacao e com custo anual constante (usada nos testes)."""
    return (capex_total * fator_recuperacao_capital(r, vida) + custo_anual) / e1_mwh
