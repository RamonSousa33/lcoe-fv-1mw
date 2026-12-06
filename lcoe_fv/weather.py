"""Recurso solar: download (PVGIS TMY, NASA POWER), importacao de CSV e cache local.

Todas as funcoes devolvem um DataFrame horario com indice tz-aware e as colunas
ghi, dni, dhi (W/m2), temp_air (graus C) e wind_speed (m/s).
"""
from __future__ import annotations

import io
from pathlib import Path

import numpy as np
import pandas as pd
import pvlib

COLUNAS = ["ghi", "dni", "dhi", "temp_air", "wind_speed"]
PASTA_CACHE = Path(__file__).resolve().parent.parent / "data" / "clima"


def _normalizar(df: pd.DataFrame) -> pd.DataFrame:
    faltando = [c for c in COLUNAS if c not in df.columns]
    if "wind_speed" in faltando:
        df = df.assign(wind_speed=1.0)
        faltando.remove("wind_speed")
    if faltando:
        raise ValueError(f"Arquivo meteorologico sem as colunas: {faltando}")
    df = df[COLUNAS].astype(float).clip(lower=-50)
    df[["ghi", "dni", "dhi"]] = df[["ghi", "dni", "dhi"]].clip(lower=0)
    if df.index.tz is None:
        df.index = df.index.tz_localize("UTC")
    return df.sort_index()


def baixar_pvgis_tmy(lat: float, lon: float) -> pd.DataFrame:
    """Ano meteorologico tipico horario do PVGIS (indice em UTC, ano 1990)."""
    resultado = pvlib.iotools.get_pvgis_tmy(lat, lon, map_variables=True, usehorizon=False)
    dados = resultado[0] if isinstance(resultado, tuple) else resultado
    return _normalizar(dados)


def baixar_nasa_power(lat: float, lon: float, ano: int = 2023) -> pd.DataFrame:
    """Ano horario do NASA POWER (ano real, nao tipico; declarar no relatorio)."""
    inicio = pd.Timestamp(f"{ano}-01-01 00:00", tz="UTC")
    fim = pd.Timestamp(f"{ano}-12-31 23:59", tz="UTC")
    dados, _ = pvlib.iotools.get_nasa_power(lat, lon, inicio, fim, map_variables=True)
    return _normalizar(dados)


def ler_csv(arquivo, coluna_tempo: str | None = None, fuso: str = "UTC",
            mapa_colunas: dict | None = None) -> pd.DataFrame:
    """Importa CSV horario (INPE/LABREN, CRESESB ou exportado de outro programa).

    O arquivo precisa ter uma coluna de data/hora e as grandezas ghi, dni, dhi,
    temp_air e (opcional) wind_speed. Use `mapa_colunas` para renomear, por
    exemplo {"GHI": "ghi", "Tamb": "temp_air"}. `fuso` e o fuso dos horarios do
    arquivo (ex.: "America/Sao_Paulo" ou "Etc/GMT+3").
    """
    if isinstance(arquivo, (bytes, bytearray)):
        arquivo = io.BytesIO(arquivo)
    df = pd.read_csv(arquivo, sep=None, engine="python")
    if mapa_colunas:
        df = df.rename(columns=mapa_colunas)
    coluna_tempo = coluna_tempo or df.columns[0]
    df.index = pd.to_datetime(df.pop(coluna_tempo))
    if df.index.tz is None:
        df.index = df.index.tz_localize(fuso)
    return _normalizar(df)


def carregar_ou_baixar(chave: str, lat: float, lon: float, fonte: str = "pvgis",
                       pasta: Path = PASTA_CACHE, ano_nasa: int = 2023) -> pd.DataFrame:
    """Usa o CSV em cache se existir; senao baixa e grava (data/clima/<chave>_<fonte>.csv).

    O CSV em cache e o arquivo meteorologico "oficial": importe o mesmo no PVsyst.
    """
    pasta = Path(pasta)
    pasta.mkdir(parents=True, exist_ok=True)
    arquivo = pasta / f"{chave}_{fonte}.csv"
    if arquivo.exists():
        df = pd.read_csv(arquivo, index_col=0, parse_dates=True)
        df.index = pd.to_datetime(df.index, utc=True)
        return _normalizar(df)
    if fonte == "pvgis":
        df = baixar_pvgis_tmy(lat, lon)
    elif fonte == "nasa_power":
        df = baixar_nasa_power(lat, lon, ano_nasa)
    else:
        raise ValueError(f"Sem cache para {chave} e fonte '{fonte}' nao baixavel. "
                         f"Coloque o CSV em {arquivo}.")
    df.to_csv(arquivo)
    return df


def sintetico_ceu_claro(lat: float, lon: float, alt: float = 0.0, ano: int = 1990,
                        semente: int = 0) -> pd.DataFrame:
    """Clima SINTETICO (ceu claro com nebulosidade aleatoria). So para testes do codigo.

    Nunca use nos resultados do trabalho.
    """
    idx = pd.date_range(f"{ano}-01-01", f"{ano}-12-31 23:00", freq="h", tz="UTC")
    loc = pvlib.location.Location(lat, lon, altitude=alt)
    cs = loc.get_clearsky(idx + pd.Timedelta(minutes=30))
    cs.index = idx
    rng = np.random.default_rng(semente)
    k = np.repeat(rng.uniform(0.45, 1.0, size=len(idx) // 24 + 1), 24)[: len(idx)]
    ghi = cs["ghi"] * k
    dni = cs["dni"] * k**2
    dhi = (ghi - dni * np.cos(np.radians(
        loc.get_solarposition(idx + pd.Timedelta(minutes=30))["apparent_zenith"].values))).clip(lower=0)
    return pd.DataFrame({"ghi": ghi.values, "dni": dni.values, "dhi": dhi.values,
                         "temp_air": 26.0, "wind_speed": 2.0}, index=idx)


def exportar_para_pvsyst(df: pd.DataFrame, caminho, fuso: str = "Etc/GMT+3") -> None:
    """Grava o clima com colunas separadas de data e hora (hora legal UTC-3), para a
    importacao "ASCII meteo file" do PVsyst. Assim o PVsyst usa exatamente o mesmo arquivo do app.
    Colunas: Year, Month, Day, Hour, Minute, GHI, DHI, DNI (W/m2), Tamb (C), WindVel (m/s).
    """
    loc = df.tz_convert(fuso)
    out = pd.DataFrame({
        "Year": loc.index.year, "Month": loc.index.month, "Day": loc.index.day,
        "Hour": loc.index.hour, "Minute": loc.index.minute,
        "GHI": loc["ghi"].round(1).values, "DHI": loc["dhi"].round(1).values,
        "DNI": loc["dni"].round(1).values, "Tamb": loc["temp_air"].round(2).values,
        "WindVel": loc["wind_speed"].round(2).values,
    })
    # ano tipico: as horas que "vazaram" para o ano anterior/seguinte voltam ao mesmo ano
    out["Year"] = int(out["Year"].mode()[0])
    out = out.sort_values(["Month", "Day", "Hour", "Minute"]).drop_duplicates(["Month", "Day", "Hour", "Minute"])
    out.to_csv(caminho, index=False, sep=";")
