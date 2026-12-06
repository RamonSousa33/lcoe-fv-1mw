"""Aplicativo Streamlit do LCOE de usina FV de 1 MWac.

Rodar:  streamlit run app.py
A interface so chama o nucleo `lcoe_fv` (que tambem roda sozinho em run_matrix.py).
"""
from __future__ import annotations

import copy
import io
from pathlib import Path

import pandas as pd
import streamlit as st

from lcoe_fv import energy, plots, premissas, scenarios, validation, weather, resumo

RAIZ = Path(__file__).resolve().parent
st.set_page_config(page_title="LCOE FV 1 MWac", layout="wide")


# --------------------------------------------------------------------------- estado
def premissas_ativas() -> dict:
    if "p" not in st.session_state:
        st.session_state.p = premissas.carregar(RAIZ / "premissas.yaml")
    return st.session_state.p


@st.cache_data(show_spinner="Baixando dados meteorologicos...")
def clima_coord(chave: str, lat: float, lon: float, fonte: str, ano_nasa: int) -> pd.DataFrame:
    return weather.carregar_ou_baixar(chave, lat, lon, fonte, ano_nasa=ano_nasa)


def xlsx_bytes(tabelas: dict[str, pd.DataFrame]) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf) as xls:
        for nome, df in tabelas.items():
            df.to_excel(xls, sheet_name=nome[:31], index=False)
    return buf.getvalue()


# --------------------------------------------------------------------------- barra lateral
st.sidebar.title("LCOE FV 1 MWac")
st.sidebar.caption("Base real, precos constantes de 2026. Potencia em kWac (1.000 kWac); kWp = kWac x DC/AC.")
arquivo = st.sidebar.file_uploader("Arquivo de premissas (YAML, JSON ou planilha .xlsx/.csv da aba Premissas)",
                                   type=["yaml", "yml", "json", "xlsx", "csv"])
if arquivo is not None and st.session_state.get("arquivo_nome") != arquivo.name:
    nome = arquivo.name.lower()
    if nome.endswith((".yaml", ".yml", ".json")):
        st.session_state.p = premissas.carregar_texto(arquivo.getvalue().decode("utf-8"),
                                                      "json" if nome.endswith(".json") else "yaml")
    else:
        df = pd.read_excel(arquivo) if nome.endswith(".xlsx") else pd.read_csv(arquivo, sep=None, engine="python")
        st.session_state.p = premissas.aplicar_tabela(premissas_ativas(), df)
    st.session_state.arquivo_nome = arquivo.name
    st.session_state.pop("energias", None)
if st.sidebar.button("Restaurar premissas padrao"):
    st.session_state.pop("p", None)
    st.session_state.pop("energias", None)

p = premissas_ativas()
fonte_clima = st.sidebar.selectbox("Fonte do recurso solar", ["pvgis", "nasa_power"],
                                   index=0 if p["energia"].get("fonte_clima", "pvgis") == "pvgis" else 1)
ano_nasa = st.sidebar.number_input("Ano NASA POWER", 2001, 2025, 2023)
deslocamento = st.sidebar.number_input("Deslocamento da posicao solar (min)", -60.0, 60.0, 30.0, 5.0,
                                       help="30 = meio do intervalo horario. Conferir contra o PVsyst.")
with st.sidebar.expander("Legenda: L, F, T e termos"):
    st.markdown(resumo.legenda_md(p))
aud = premissas.auditar(p)
if len(aud):
    st.sidebar.warning(f"{len(aud)} premissas sem fonte confirmada. Veja a aba Premissas.")

aba_p, aba_novo, aba_matriz, aba_sens, aba_val = st.tabs(
    ["Premissas", "Local novo", "Matriz de casos", "Sensibilidades", "Validacao PVsyst"])

# --------------------------------------------------------------------------- premissas
with aba_p:
    st.subheader("Premissas (cada valor com fonte e data)")
    editada = st.data_editor(premissas.tabela(p), num_rows="fixed", width="stretch",
                             disabled=["parametro", "unidade"], key="editor_premissas", height=520)
    c1, c2, c3, c4 = st.columns(4)
    if c1.button("Aplicar alteracoes", type="primary"):
        st.session_state.p = premissas.aplicar_tabela(p, editada)
        st.session_state.pop("energias", None)
        st.rerun()
    c2.download_button("Baixar YAML", premissas.yaml.safe_dump(p, allow_unicode=True, sort_keys=False),
                       "premissas.yaml")
    c3.download_button("Baixar JSON", premissas.json.dumps(p, ensure_ascii=False, indent=2), "premissas.json")
    c4.download_button("Baixar planilha", xlsx_bytes({"premissas": premissas.tabela(p)}), "premissas.xlsx")
    st.subheader("Auditoria de rastreabilidade")
    st.caption("Todo numero sem fonte ou sem data recebe nota zero no criterio correspondente.")
    st.dataframe(aud, width="stretch", hide_index=True)

# --------------------------------------------------------------------------- local novo
with aba_novo:
    st.subheader("LCOE de uma localidade nova")
    with st.form("form_novo"):
        c1, c2, c3, c4 = st.columns(4)
        nome = c1.text_input("Nome", "Petrolina (PE)")
        lat = c2.number_input("Latitude", -35.0, 6.0, -9.39, format="%.4f")
        lon = c3.number_input("Longitude", -75.0, -30.0, -40.50, format="%.4f")
        alt = c4.number_input("Altitude (m)", 0.0, 3000.0, 380.0)
        c5, c6, c7 = st.columns(3)
        fundo = c5.selectbox("Linha regional elegivel (F3)", ["nenhuma", "FNE", "FCO", "FNO"])
        origem = c6.radio("Clima", ["Baixar (fonte da barra lateral)", "Enviar CSV (INPE, CRESESB...)"])
        fuso = c7.text_input("Fuso dos horarios do CSV", "UTC", help="Ex.: UTC, Etc/GMT+3, America/Sao_Paulo")
        csv = st.file_uploader("CSV horario com colunas de data/hora, ghi, dni, dhi, temp_air, wind_speed", type=["csv"])
        rodar = st.form_submit_button("Calcular", type="primary")
    if rodar:
        try:
            if origem.startswith("Enviar"):
                if csv is None:
                    st.error("Envie o CSV meteorologico.")
                    st.stop()
                clima = weather.ler_csv(csv.getvalue(), fuso=fuso)
            else:
                clima = clima_coord(f"novo_{lat:.3f}_{lon:.3f}", lat, lon, fonte_clima, ano_nasa)
        except Exception as e:  # noqa: BLE001
            st.error(f"Nao foi possivel obter o clima: {e}")
            st.stop()
        p2 = copy.deepcopy(p)
        p2["localidades"] = {"NOVO": {"nome": nome, "regiao": "-", "fundo": None if fundo == "nenhuma" else fundo,
                                      "lat": lat, "lon": lon, "alt": alt}}
        energias = scenarios.simular_energias(p2, obter_clima=lambda c, l: clima, deslocamento_min=deslocamento)
        casos = scenarios.matriz(p2, energias)
        casos.insert(0, "caso", casos["financiamento"] + "-" + casos["arranjo"])
        if "mercado" in p:
            r = resumo.resumo_viabilidade(casos, p, nome)
            with st.container(border=True):
                st.markdown(f"### Resumo de viabilidade: {nome}")
                getattr(st, r["cor"])(f"**{r['veredito']}**")
                st.caption("F1 capital próprio · F2 BNDES Finame · F3 fundo regional · F4 banco comercial · "
                           "T1 estrutura fixa · T2 seguidor bifacial. Legenda completa na barra lateral.")
                st.markdown(r["texto"])
                st.dataframe(r["tabela"].assign(diferenca_para_preco=lambda d: (d["diferenca_para_preco"] * 100).round(1))
                             .round(1).rename(columns={"LCOE_BRL_MWh": "LCOE (BRL/MWh)", "situacao": "situação",
                                                       "diferenca_para_preco": "diferença para o preço (%)"}),
                             hide_index=True, width="stretch")
        st.markdown("### Detalhes")
        st.dataframe(scenarios.tabela_energia(p2, energias).round(3), hide_index=True, width="stretch")
        cols = ["caso", "elegivel", "Ke", "Kd", "D/V", "r_real", "CAPEX_BRL_Wp", "E1_MWh", "LCOE_BRL_MWh"]
        st.dataframe(casos[cols].round(4), hide_index=True, width="stretch")
        c1, c2 = st.columns(2)
        c1.pyplot(plots.composicao(casos, "caso"))
        c2.pyplot(plots.energia_mensal({T: energias[("NOVO", T)].mensal["E_kWh"] / 1000 for T in p2["arranjos"]},
                                       f"Energia mensal, {nome}"))
        pr_ref = float(premissas.v(p["energia"]["pr_referencia"]))
        st.write("Conferencia E = P x HSP x 365 x PR:",
                 pd.DataFrame([{"arranjo": T, **energy.conferencia_hsp(energias[("NOVO", T)], pr_ref)}
                               for T in p2["arranjos"]]).round(3))
        st.download_button("Baixar resultados (.xlsx)", xlsx_bytes({"casos": casos}), f"lcoe_{nome}.xlsx")

# --------------------------------------------------------------------------- matriz
with aba_matriz:
    st.subheader("Matriz: 6 localidades x 4 financiamentos x 2 arranjos")
    if st.button("Executar a matriz completa", type="primary"):
        try:
            with st.spinner("Simulando 12 pares local x arranjo..."):
                st.session_state.energias = scenarios.simular_energias(
                    p, obter_clima=lambda c, l: clima_coord(c, l["lat"], l["lon"], fonte_clima, ano_nasa),
                    deslocamento_min=deslocamento)
        except Exception as e:  # noqa: BLE001
            st.error(f"Falha ao obter clima: {e}. Coloque os CSVs em data/clima/ ou verifique a internet.")
    if "energias" in st.session_state:
        energias = st.session_state.energias
        nomes = {L: d["nome"] for L, d in p["localidades"].items()}
        casos = scenarios.matriz(p, energias)
        casos.insert(0, "caso", casos["local"] + "-" + casos["financiamento"] + "-" + casos["arranjo"])
        st.caption(f"{len(casos)} combinacoes, {int(casos['elegivel'].sum())} validas.")
        st.dataframe(casos.round(4), hide_index=True, width="stretch", height=350)
        energia_tab = scenarios.tabela_energia(p, energias)
        c1, c2 = st.columns(2)
        c1.download_button("Baixar .xlsx", xlsx_bytes({"casos": casos, "energia": energia_tab}), "matriz_lcoe.xlsx")
        c2.download_button("Baixar .csv", casos.to_csv(index=False).encode("utf-8-sig"), "matriz_lcoe.csv")
        st.pyplot(plots.lcoe_por_local(casos, nomes))
        c1, c2, c3 = st.columns(3)
        F = c1.selectbox("Financiamento", scenarios.FINANCIAMENTOS, index=1)
        T = c2.selectbox("Arranjo", list(p["arranjos"]))
        sel = casos[(casos["financiamento"] == F) & (casos["arranjo"] == T)].assign(caso=lambda d: d["local"].map(nomes))
        st.pyplot(plots.composicao(sel, "caso"))
        st.dataframe(energia_tab.round(3), hide_index=True, width="stretch")
    else:
        st.info("Clique em Executar. Os climas baixados ficam em data/clima/ (cache) e servem tambem ao PVsyst.")

# --------------------------------------------------------------------------- sensibilidades
with aba_sens:
    st.subheader("Sensibilidades (Secao 2.4)")
    if "energias" not in st.session_state:
        st.info("Execute a matriz primeiro.")
    else:
        energias = st.session_state.energias
        torn = scenarios.tornado(p, energias)
        st.pyplot(plots.tornado(torn))
        st.dataframe(torn.round(2), hide_index=True)
        st.markdown("**Selic deslocada** (K_e e linhas indexadas a Selic/CDI)")
        st.dataframe(scenarios.selic_menor(p, energias).round(4), hide_index=True)
        dec = scenarios.decomposicao(p, energias)
        st.pyplot(plots.cascata_decomposicao(dec))
        st.write({k: (round(x, 2) if isinstance(x, float) else x) for k, x in dec.attrs.items()})

# --------------------------------------------------------------------------- validacao
with aba_val:
    st.subheader("Validacao contra o PVsyst (tolerancia 3%)")
    st.caption("Envie a tabela mensal do PVsyst (CSV com mes, GlobHor, GlobInc, E_Grid em kWh). "
               "Modelo em validation/pvsyst/modelo_mensal_pvsyst.csv.")
    if "energias" not in st.session_state:
        st.info("Execute a matriz primeiro.")
    else:
        energias = st.session_state.energias
        caso = st.selectbox("Caso", ["L1-T1", "L2-T1", "L1-T2", "L2-T2"])
        arq = st.file_uploader("Tabela mensal do PVsyst", type=["csv"], key="pvs")
        if arq is not None:
            L, T = caso.split("-")
            comp = validation.comparar(energias[(L, T)], validation.ler_mensal_pvsyst(arq))
            st.dataframe(comp.round(3), width="stretch")
            (st.success if comp.attrs["aprovado"] else st.error)(
                f"Energia anual: diferenca de {comp.loc['Ano', 'dE_pct']:.2f}%")
            st.pyplot(plots.energia_mensal({"App": comp["E_app_kWh"].drop("Ano") / 1000,
                                            "PVsyst": comp["E_PVsyst_kWh"].drop("Ano") / 1000},
                                           f"Energia mensal {caso}: app x PVsyst"))
        st.markdown("**LCOE L1-F1-T1**")
        c1, c2 = st.columns(2)
        lcoe_pvs = c1.number_input("LCOE do PVsyst (BRL/MWh)", 0.0, 5000.0, 0.0)
        e_pvs = c2.number_input("E_Grid do PVsyst, L1-T1 (MWh/ano)", 0.0, 5000.0, 0.0)
        app_proprio = scenarios.calcular_caso(p, "L1", "F1", "T1", energias[("L1", "T1")])["LCOE_BRL_MWh"]
        st.write(f"LCOE do app com a energia do app: {app_proprio:,.2f} BRL/MWh")
        if e_pvs > 0:
            app_pvs = scenarios.calcular_caso(p, "L1", "F1", "T1", energias[("L1", "T1")], e1_mwh=e_pvs)["LCOE_BRL_MWh"]
            st.write(f"LCOE do app com a E_Grid do PVsyst (isola a parte financeira): {app_pvs:,.2f} BRL/MWh")
        if lcoe_pvs > 0:
            r = validation.comparar_lcoe(app_proprio, lcoe_pvs)
            (st.success if r["aprovado"] else st.error)(f"Diferenca: {r['diferenca_pct']:.2f}%")
