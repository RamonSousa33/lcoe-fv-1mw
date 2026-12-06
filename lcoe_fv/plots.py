"""Graficos do artigo e do aplicativo (matplotlib): LCOE por local e cenario, tornado,
composicao do LCOE, decomposicao recurso x capital e energia mensal."""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

# Paleta categorica em ordem fixa (validada para daltonismo) e tintas de texto.
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
TEXTO, TEXTO2, GRADE, NEUTRO = "#191919", "#666666", "#e6e6e6", "#9c9c9c"

plt.rcParams.update({
    "font.size": 9, "axes.edgecolor": GRADE, "axes.labelcolor": TEXTO2, "xtick.color": TEXTO2,
    "ytick.color": TEXTO2, "axes.titlecolor": TEXTO, "axes.titlesize": 10, "axes.titleweight": "bold",
    "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "axes.axisbelow": True,
    "grid.color": GRADE, "grid.linewidth": 0.6, "legend.frameon": False, "figure.dpi": 150,
    "savefig.bbox": "tight",
})
_BARRA = {"edgecolor": "white", "linewidth": 1.0}


def _fmt(x: float) -> str:
    return f"{x:,.0f}".replace(",", ".")


def lcoe_por_local(df: pd.DataFrame, nomes: dict | None = None):
    """Barras agrupadas: LCOE por local, uma cor por financiamento, um painel por arranjo."""
    arranjos = sorted(df["arranjo"].unique())
    fins = ["F1", "F2", "F3", "F4"]
    locais = list(dict.fromkeys(df["local"]))
    fig, axes = plt.subplots(1, len(arranjos), figsize=(5.2 * len(arranjos), 3.4), sharey=True, squeeze=False)
    largura = 0.8 / len(fins)
    for ax, T in zip(axes[0], arranjos):
        sub = df[df["arranjo"] == T]
        x = np.arange(len(locais))
        for i, F in enumerate(fins):
            vals = [sub[(sub["local"] == L) & (sub["financiamento"] == F)]["LCOE_BRL_MWh"].iloc[0]
                    for L in locais]
            pos = x - 0.4 + largura * (i + 0.5)
            alturas = [np.nan if val is None else val for val in vals]
            ax.bar(pos, alturas, largura, color=SERIES[i], label=F, **_BARRA)
            for xx, val in zip(pos, vals):
                if val is None or (isinstance(val, float) and np.isnan(val)):
                    ax.text(xx, 0, "n.e.", ha="center", va="bottom", fontsize=6.5, color=TEXTO2, rotation=90)
        ax.set_xticks(x)
        ax.set_xticklabels([(nomes or {}).get(L, L) for L in locais], rotation=20, ha="right")
        ax.set_title(f"Arranjo {T}")
        ax.grid(axis="x", visible=False)
    axes[0][0].set_ylabel("LCOE (BRL/MWh, base real 2026)")
    axes[0][-1].legend(title="Financiamento", loc="upper left", bbox_to_anchor=(1.0, 1.0))
    fig.text(0.0, -0.06, "n.e. = estrutura nao elegivel no local (F3 em Serra e Porto Alegre)",
             color=TEXTO2, fontsize=7)
    fig.tight_layout()
    return fig


def tornado(df: pd.DataFrame):
    base = df["LCOE_base"].iloc[0]
    d = df.iloc[::-1]
    fig, ax = plt.subplots(figsize=(6.4, 0.45 * len(d) + 1.0))
    y = np.arange(len(d))
    ax.barh(y, d["LCOE_min_param"] - base, left=base, color=SERIES[0], height=0.6,
            label="parametro no minimo", **_BARRA)
    ax.barh(y, d["LCOE_max_param"] - base, left=base, color=SERIES[1], height=0.6,
            label="parametro no maximo", **_BARRA)
    for yy, (_, row) in zip(y, d.iterrows()):
        for val, rot in ((row["LCOE_min_param"], row["rotulo_min"]), (row["LCOE_max_param"], row["rotulo_max"])):
            lado = "left" if val >= base else "right"
            ax.text(val + (4 if val >= base else -4), yy, f"{rot}: {_fmt(val)}", va="center", ha=lado,
                    fontsize=7, color=TEXTO2)
    ax.axvline(base, color=TEXTO, linewidth=1)
    ax.set_yticks(y)
    ax.set_yticklabels(d["fator"])
    ax.set_xlabel("LCOE (BRL/MWh)")
    ax.set_title(f"Tornado do caso {df.attrs.get('caso_base', '')} (base {_fmt(base)} BRL/MWh)")
    ax.grid(axis="y", visible=False)
    span = max(abs(d["LCOE_min_param"] - base).max(), abs(d["LCOE_max_param"] - base).max())
    ax.set_xlim(base - span * 1.7, base + span * 1.7)
    ax.legend(loc="lower right", fontsize=7)
    fig.tight_layout()
    return fig


COMPONENTES = [("LCOE_investimento", "Investimento"), ("LCOE_O&M", "O&M"),
               ("LCOE_encargos", "Encargos e tributos"), ("LCOE_seguro", "Seguro"),
               ("LCOE_arrendamento", "Arrendamento"), ("LCOE_reposicao", "Reposicao de inversores")]


def composicao(df: pd.DataFrame, rotulo: str = "caso"):
    """Barras horizontais empilhadas com a composicao do LCOE de cada linha de df."""
    d = df[df["elegivel"]].copy()
    rotulos = d[rotulo].tolist()
    fig, ax = plt.subplots(figsize=(6.8, 0.42 * len(d) + 1.2))
    y = np.arange(len(d))
    esquerda = np.zeros(len(d))
    for i, (col, nome) in enumerate(COMPONENTES):
        vals = d[col].to_numpy(dtype=float)
        ax.barh(y, vals, left=esquerda, color=SERIES[i], height=0.62, label=nome, **_BARRA)
        esquerda += vals
    for yy, tot in zip(y, esquerda):
        ax.text(tot + 5, yy, _fmt(tot), va="center", fontsize=7, color=TEXTO2)
    ax.set_yticks(y)
    ax.set_yticklabels(rotulos)
    ax.invert_yaxis()
    ax.set_xlabel("LCOE (BRL/MWh)")
    ax.set_title("Composicao do LCOE")
    ax.grid(axis="y", visible=False)
    ax.legend(loc="upper left", bbox_to_anchor=(1.0, 1.0), fontsize=7)
    fig.tight_layout()
    return fig


def cascata_decomposicao(df: pd.DataFrame):
    a = df.attrs
    inicio, rec, fin, fim = df["BRL_MWh"].tolist()
    fig, ax = plt.subplots(figsize=(5.6, 3.2))
    rot = [f"{a['local_b']}\n({a['fin_b']})", "Efeito\nrecurso solar", "Efeito\nfinanciamento",
           f"{a['local_a']}\n({a['fin_a']})"]
    ax.bar(0, inicio, color=NEUTRO, width=0.6, **_BARRA)
    ax.bar(1, rec, bottom=inicio, color=SERIES[0], width=0.6, **_BARRA)
    ax.bar(2, fin, bottom=inicio + rec, color=SERIES[1], width=0.6, **_BARRA)
    ax.bar(3, fim, color=NEUTRO, width=0.6, **_BARRA)
    for x, (val, topo) in enumerate([(inicio, inicio), (rec, inicio + max(rec, 0)),
                                     (fin, inicio + rec + max(fin, 0)), (fim, fim)]):
        txt = _fmt(val) if x in (0, 3) else f"{val:+,.0f}".replace(",", ".")
        ax.text(x, topo + 4, txt, ha="center", va="bottom", fontsize=8, color=TEXTO)
    ax.set_xticks(range(4))
    ax.set_xticklabels(rot)
    ax.set_ylabel("LCOE (BRL/MWh)")
    ax.set_title(f"Decomposicao {a['local_b']} -> {a['local_a']} (arranjo {a['arranjo']})")
    ax.grid(axis="x", visible=False)
    ax.set_ylim(min(inicio, fim) * 0.6, max(inicio, fim, inicio + rec) * 1.12)
    fig.tight_layout()
    return fig


def energia_mensal(series: dict[str, pd.Series], titulo: str, unidade: str = "MWh"):
    """Energia mensal. Ate 2 series (app x PVsyst, T1 x T2): barras lado a lado.
    Mais series (ex.: as 6 localidades): linhas com marcadores, legenda fora da area do grafico,
    ordenada pela energia anual (de cima para baixo) e com o total anual de cada serie."""
    meses = ["Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez"]
    x = np.arange(12)
    dados = {nome: s.reindex(range(1, 13)).to_numpy(dtype=float) for nome, s in series.items()}
    n = len(dados)
    if n <= 2:
        fig, ax = plt.subplots(figsize=(6.4, 3.0))
        largura = 0.8 / n
        for i, (nome, v) in enumerate(dados.items()):
            ax.bar(x - 0.4 + largura * (i + 0.5), v, largura, color=SERIES[i], label=nome, **_BARRA)
        ax.grid(axis="x", visible=False)
        if n > 1:
            ax.legend(fontsize=7.5, ncol=n, loc="lower center", bbox_to_anchor=(0.5, 1.0))
            ax.set_title(titulo, pad=22)
        else:
            ax.set_title(titulo)
    else:
        fig, ax = plt.subplots(figsize=(7.0, 3.2))
        cores = {nome: SERIES[i % len(SERIES)] for i, nome in enumerate(dados)}  # cor fixa por entidade
        ordem = sorted(dados, key=lambda k: -np.nansum(dados[k]))
        for nome in ordem:
            v = dados[nome]
            total = np.nansum(v)
            rotulo = f"{nome} ({total / 1000:.2f} GWh)".replace(".", ",") if unidade == "MWh" else nome
            ax.plot(x, v, color=cores[nome], linewidth=2, marker="o", markersize=4.5,
                    markeredgecolor="white", markeredgewidth=1, label=rotulo)
        ax.legend(fontsize=7.5, loc="center left", bbox_to_anchor=(1.01, 0.5),
                  title="Energia anual", title_fontsize=7.5, alignment="left", handlelength=1.6)
        ax.set_xlim(-0.4, 11.4)
        ax.set_title(titulo)
    ax.set_xticks(x)
    ax.set_xticklabels(meses)
    ax.set_ylabel(f"Energia injetada ({unidade})")
    fig.tight_layout()
    return fig
