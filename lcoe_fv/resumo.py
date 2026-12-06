"""Resumo didatico de viabilidade, em portugues, para a aba "Local novo" do app.

Compara o LCOE de cada caso com um preco de referencia de venda (contrato de longo prazo
+ prêmio da energia incentivada, ambos em premissas.yaml, bloco 'mercado') e explica de onde
vem o resultado: recurso solar, tecnologia e custo do capital."""
from __future__ import annotations

import pandas as pd

from . import premissas

NOMES_F = {"F1": "capital próprio", "F2": "BNDES Finame", "F3": "fundo constitucional regional",
           "F4": "banco comercial"}
NOMES_T = {"T1": "estrutura fixa", "T2": "seguidor bifacial"}

# Faixas de produtividade do arranjo fixo (Yf T1), tiradas das 6 localidades do trabalho
# (Tabela III do artigo: de 1.507 kWh/kWp em Manaus a 1.889 em Janaúba).
YF_EXCELENTE, YF_BOM = 1800.0, 1600.0


def _n(x: float, casas: int = 0) -> str:
    return f"{x:,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _pct(x: float) -> str:
    return f"{_n(abs(x) * 100)}%"


def classificar(lcoe: float, preco: float, margem: float) -> str:
    if lcoe <= preco * (1 - margem):
        return "viável"
    if lcoe <= preco * (1 + margem):
        return "no limite"
    return "inviável"


def resumo_viabilidade(casos: pd.DataFrame, p: dict, nome: str) -> dict:
    """Devolve {'veredito', 'cor', 'texto' (markdown), 'tabela'} a partir da tabela de casos do app."""
    m = p["mercado"]
    preco = float(premissas.v(m["preco_longo_prazo"])) + float(premissas.v(m["premio_incentivada"]))
    margem = float(premissas.v(m["margem_limite"]))
    ok = casos[casos["elegivel"].astype(bool)].copy()
    ok["situacao"] = [classificar(x, preco, margem) for x in ok["LCOE_BRL_MWh"]]
    melhor = ok.loc[ok["LCOE_BRL_MWh"].idxmin()]
    pior = ok.loc[ok["LCOE_BRL_MWh"].idxmax()]
    sit = melhor["situacao"]
    n_viaveis = int((ok["situacao"] == "viável").sum())

    linhas = []
    # 1. Veredito
    if sit == "viável":
        veredito, cor = "Viável aos preços atuais", "success"
        linhas.append(f"No melhor caso, a energia de **{nome}** custa **{_n(melhor['LCOE_BRL_MWh'])} BRL/MWh**, "
                      f"{_pct(1 - melhor['LCOE_BRL_MWh'] / preco)} abaixo do preço de referência de venda "
                      f"(**{_n(preco)} BRL/MWh**). {n_viaveis} de {len(ok)} "
                      + ("combinação fica" if n_viaveis == 1 else "combinações ficam") + " abaixo desse preço.")
    elif sit == "no limite":
        veredito, cor = "No limite da viabilidade", "warning"
        linhas.append(f"No melhor caso, a energia de **{nome}** custa **{_n(melhor['LCOE_BRL_MWh'])} BRL/MWh**, "
                      f"praticamente igual ao preço de referência de venda (**{_n(preco)} BRL/MWh**). "
                      "O projeto depende de conseguir um contrato um pouco acima do mercado ou de reduzir custos.")
    else:
        veredito, cor = "Inviável aos preços atuais", "error"
        linhas.append(f"Mesmo no melhor caso, a energia de **{nome}** custa **{_n(melhor['LCOE_BRL_MWh'])} BRL/MWh**, "
                      f"{_pct(melhor['LCOE_BRL_MWh'] / preco - 1)} acima do preço de referência de venda "
                      f"(**{_n(preco)} BRL/MWh**). Para fechar a conta, o contrato precisaria pagar pelo menos "
                      f"{_n(melhor['LCOE_BRL_MWh'])} BRL/MWh.")
    linhas.append(f"A melhor combinação é **{NOMES_T[melhor['arranjo']]} com {NOMES_F[melhor['financiamento']]}** "
                  f"({melhor['financiamento']}-{melhor['arranjo']}); a pior é {NOMES_T[pior['arranjo']]} com "
                  f"{NOMES_F[pior['financiamento']]}, com {_n(pior['LCOE_BRL_MWh'])} BRL/MWh.")

    # 2. Recurso solar
    t1 = ok[ok["arranjo"] == "T1"]
    yf = float(t1["Yf_kWh_kWp"].iloc[0]) if len(t1) else float(ok["Yf_kWh_kWp"].iloc[0])
    if yf >= YF_EXCELENTE:
        nivel = "excelente, no nível do semiárido (Bom Jesus da Lapa e Janaúba)"
    elif yf >= YF_BOM:
        nivel = "bom, na faixa de Serra e Cuiabá"
    else:
        nivel = "moderado, na faixa de Porto Alegre e Manaus"
    linhas.append(f"**Sol.** Cada kWp instalado com estrutura fixa gera {_n(yf)} kWh por ano. "
                  f"O recurso solar é {nivel}. Quanto mais energia, mais o investimento se dilui e menor o LCOE.")

    # 3. Tecnologia
    if {"T1", "T2"} <= set(ok["arranjo"]):
        e1 = ok.groupby("arranjo")["E1_MWh"].first()
        ganho_e = e1["T2"] / e1["T1"] - 1
        pares = ok.pivot_table(index="financiamento", columns="arranjo", values="LCOE_BRL_MWh").dropna()
        red = (1 - pares["T2"] / pares["T1"]).mean()
        if red > 0:
            linhas.append(f"**Tecnologia.** O seguidor bifacial produz {_pct(ganho_e)} mais energia que a estrutura "
                          f"fixa e reduz o LCOE em cerca de {_pct(red)}: o ganho de energia compensa o custo maior."
                          + (" O ganho é modesto porque, com mais nuvens, a luz chega difusa, de todas as direções, "
                             "e virar o módulo ajuda pouco." if ganho_e < 0.18 else ""))
        else:
            linhas.append(f"**Tecnologia.** O seguidor bifacial produz {_pct(ganho_e)} mais energia, mas isso nao "
                          f"compensa o custo maior: o LCOE fica {_pct(red)} acima da estrutura fixa.")

    # 4. Dinheiro
    por_f = ok[ok["arranjo"] == melhor["arranjo"]].set_index("financiamento")
    tem_f3 = "F3" in por_f.index
    partes = []
    if tem_f3 and "F1" in por_f.index:
        d = 1 - por_f.loc["F3", "LCOE_BRL_MWh"] / por_f.loc["F1", "LCOE_BRL_MWh"]
        partes.append(f"o fundo constitucional regional está disponível e reduz o LCOE em {_pct(d)} em relação ao "
                      f"capital próprio, porque a taxa real de desconto cai de {_n(por_f.loc['F1', 'r_real'] * 100, 1)}% "
                      f"para {_n(por_f.loc['F3', 'r_real'] * 100, 1)}%")
    elif not tem_f3:
        partes.append("não há fundo constitucional regional para este local, que é o financiamento mais barato "
                      "nas outras regiões")
    if {"F1", "F2"} <= set(por_f.index) and por_f.loc["F2", "LCOE_BRL_MWh"] > por_f.loc["F1", "LCOE_BRL_MWh"]:
        partes.append("o Finame não ajuda, porque os juros da dívida ficam acima do retorno exigido no capital próprio")
    inv = melhor["LCOE_investimento"] / melhor["LCOE_BRL_MWh"]
    linhas.append(f"**Dinheiro.** {_pct(inv).capitalize()} do LCOE paga o investimento inicial, por isso o custo do "
                  f"financiamento pesa tanto. Aqui, " + "; ".join(partes) + ".")

    # 5. Ressalva
    linhas.append(f"_Referência de preço: contrato de longo prazo ({_n(float(premissas.v(m['preco_longo_prazo'])))} "
                  f"BRL/MWh, Abraceel, mar/2026) + prêmio da energia incentivada "
                  f"({_n(float(premissas.v(m['premio_incentivada'])))} BRL/MWh, BBCE). A usina solar gera de dia, "
                  "quando a energia é mais barata, então o preço efetivamente capturado tende a ser menor. "
                  "Leia o veredito como indicativo, não como análise de investimento._")

    tab = ok.assign(caso=ok["financiamento"] + "-" + ok["arranjo"])[["caso", "LCOE_BRL_MWh", "situacao"]]
    tab = tab.assign(diferenca_para_preco=(tab["LCOE_BRL_MWh"] / preco - 1)).sort_values("LCOE_BRL_MWh")
    return {"veredito": veredito, "cor": cor, "texto": "\n\n".join(linhas), "tabela": tab, "preco": preco}


def legenda_md(p: dict) -> str:
    """Legenda dos códigos dos casos (T, F e L), montada a partir das premissas em uso."""
    f = p["financiamento"]
    mac = p["macro"]
    dv = {k: float(premissas.v(f[k]["dv"])) for k in ("F1", "F2", "F3", "F4")}
    ke = float(premissas.v(mac["selic"])) + float(premissas.v(mac["ke_premio"]))
    pct = lambda x: f"{_n(x * 100, 0 if abs(x * 100 - round(x * 100)) < 0.05 else 1)}%"  # noqa: E731
    a = p["arranjos"]
    t1, t2 = a["T1"], a["T2"]
    linhas = [
        "**Código do caso:** local (L) – financiamento (F) – tecnologia (T). Ex.: L2-F3-T2.",
        "",
        "**Tecnologia (T)**",
        f"- **T1** – estrutura fixa, módulos TOPCon monofaciais, inclinação igual à latitude "
        f"(DC/AC {_n(float(premissas.v(t1['dc_ac'])), 2)}).",
        f"- **T2** – seguidor solar de um eixo com backtracking e módulos bifaciais "
        f"(DC/AC {_n(float(premissas.v(t2['dc_ac'])), 2)}). Custa mais, gera mais.",
        "",
        f"**Financiamento (F)** – custo do capital próprio K_e = Selic + 3 p.p. = {_n(ke * 100, 2)}% a.a.",
        "- **F1** – só capital próprio, sem dívida.",
        f"- **F2** – BNDES Finame: {pct(dv['F2'])} de dívida (só os equipamentos), juros pela TLP + spreads.",
        f"- **F3** – fundo constitucional regional (FNE no Nordeste e norte de MG, FCO no Centro-Oeste, "
        f"FNO no Norte): {pct(dv['F3'])} de dívida, juros subsidiados. Não existe no Sul nem no Sudeste "
        "fora da área da Sudene (n.e. = não elegível).",
        f"- **F4** – banco comercial: {pct(dv['F4'])} de dívida, juros CDI + spread.",
        "",
        "**Localidades (L)**",
    ]
    for L, d in p["localidades"].items():
        fundo = d.get("fundo") or "sem fundo regional"
        linhas.append(f"- **{L}** – {d['nome']} ({fundo})")
    linhas += ["", "**Termos:** LCOE = custo nivelado da energia (BRL/MWh); r_real = taxa de desconto real "
               "(custo médio do capital sem a inflação); Yf = energia anual por kWp instalado (kWh/kWp); "
               "PR = performance ratio, fração do sol que vira energia entregue."]
    return "\n".join(linhas)
