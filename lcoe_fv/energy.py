"""Simulacao horaria da producao (pvlib) para os arranjos T1 (fixo) e T2 (seguidor bifacial).

Cadeia de calculo (mesma ordem do diagrama de perdas do PVsyst):
  clima -> posicao solar -> irradiancia no plano (Perez no fixo; infinite sheds
  no seguidor bifacial) -> IAM -> sujidade -> temperatura de celula (modelo
  PVsyst Uc/Uv) -> potencia CC (PVWatts) -> LID, qualidade, descasamento,
  ohmica CC -> inversor PVWatts com clipping na potencia CA nominal ->
  perdas CA e transformador -> indisponibilidade -> energia injetada.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
import pvlib

from .premissas import v


@dataclass
class ResultadoEnergia:
    horario: pd.DataFrame        # series horarias (W, W/m2)
    mensal: pd.DataFrame         # kWh e kWh/m2 por mes
    e1_kwh: float                # energia injetada no ano 1
    yf: float                    # kWh/kWp.ano
    pr: float                    # PR (definicao PVsyst: E / (H_plano x kWp))
    h_plano: float               # irradiacao no plano frontal, kWh/m2.ano
    h_horizontal: float          # kWh/m2.ano
    kwp: float
    kwac: float
    perda_clipping: float        # fracao da energia CA perdida por clipping

    def resumo(self) -> dict:
        return {"E1_MWh": self.e1_kwh / 1000, "Yf_kWh_kWp": self.yf, "PR": self.pr,
                "H_horiz_kWh_m2": self.h_horizontal, "H_plano_kWh_m2": self.h_plano,
                "HSP_plano_h": self.h_plano / 365, "kWp": self.kwp, "kWac": self.kwac,
                "perda_clipping": self.perda_clipping}


def _funcao_iam(energia: dict):
    """Perfil IAM do PVsyst (iam_perfil) se houver; senao Fresnel fisico."""
    perfil = energia.get("iam_perfil")
    if perfil:
        ang, fat = perfil["angulos"], perfil["fatores"]
        return lambda aoi: pvlib.iam.interp(aoi, ang, fat, method="linear")
    return pvlib.iam.physical


def _iam_difuso(f_iam, inclinacao: float) -> float:
    return float(pvlib.iam.marion_integrate(f_iam, inclinacao, "sky"))


def simular(clima: pd.DataFrame, lat: float, lon: float, alt: float, arranjo: dict,
            energia: dict, deslocamento_min: float = 30.0) -> ResultadoEnergia:
    """Simula um ano. `arranjo` e `energia` sao os blocos do arquivo de premissas.

    `deslocamento_min`: minutos somados ao rotulo horario para calcular a posicao
    solar (30 = meio do intervalo horario). Conferir contra o PVsyst.
    """
    kwac = float(v(arranjo["pac_kw"]))
    kwp = kwac * float(v(arranjo["dc_ac"]))
    albedo = float(v(energia["albedo"]))
    perdas = {k: float(v(x)) for k, x in energia["perdas"].items()}

    loc = pvlib.location.Location(lat, lon, altitude=alt)
    pos = loc.get_solarposition(clima.index + pd.Timedelta(minutes=deslocamento_min))
    pos.index = clima.index
    dni_extra = pvlib.irradiance.get_extra_radiation(clima.index)
    massa_ar = pvlib.atmosphere.get_relative_airmass(pos["apparent_zenith"])

    if arranjo.get("montagem", "fixo") == "fixo":
        inclinacao = arranjo.get("inclinacao")
        inclinacao = max(abs(lat), 10.0) if inclinacao is None else float(v(inclinacao))
        azimute = float(arranjo.get("azimute", 0 if lat < 0 else 180))
        poa = pvlib.irradiance.get_total_irradiance(
            inclinacao, azimute, pos["apparent_zenith"], pos["azimuth"],
            clima["dni"], clima["ghi"], clima["dhi"], dni_extra=dni_extra,
            airmass=massa_ar, albedo=albedo, model="perez")
        aoi = pvlib.irradiance.aoi(inclinacao, azimute, pos["apparent_zenith"], pos["azimuth"])
        frente = poa["poa_global"].fillna(0)
        direta = poa["poa_direct"].fillna(0)
        difusa = poa["poa_diffuse"].fillna(0)
        traseira = pd.Series(0.0, index=clima.index)
        iam_dif = _iam_difuso(_funcao_iam(energia), inclinacao)
    else:
        rastreio = pvlib.tracking.singleaxis(
            pos["apparent_zenith"], pos["azimuth"], axis_tilt=0,
            axis_azimuth=float(arranjo.get("eixo_azimute", 0)),
            max_angle=float(v(arranjo["angulo_max"])), backtrack=True,
            gcr=float(v(arranjo["gcr"])))
        incl = rastreio["surface_tilt"].fillna(0)
        azim = rastreio["surface_azimuth"].fillna(90)
        aoi = rastreio["aoi"].fillna(90)
        gcr = float(v(arranjo["gcr"]))
        pitch = float(v(arranjo["largura_coletor"])) / gcr
        bifac = float(v(arranjo.get("bifacialidade", 0))) if arranjo.get("bifacial") else 0.0
        irr = pvlib.bifacial.infinite_sheds.get_irradiance(
            incl, azim, pos["apparent_zenith"], pos["azimuth"], gcr,
            float(v(arranjo["altura"])), pitch, clima["ghi"], clima["dhi"], clima["dni"],
            albedo, model="haydavies", dni_extra=dni_extra, bifaciality=bifac)
        frente = irr["poa_front"].fillna(0)
        direta = irr["poa_front_direct"].fillna(0)
        difusa = irr["poa_front_diffuse"].fillna(0)
        sombra = float(v(arranjo.get("sombra_traseira", 0.0)))
        desc_tras = float(v(arranjo.get("descasamento_traseiro", 0.0)))
        traseira = irr["poa_back"].fillna(0) * bifac * (1 - sombra) * (1 - desc_tras)
        inc_media = float(np.nanmean(np.abs(incl[pos["apparent_zenith"] < 90])))
        iam_dif = _iam_difuso(_funcao_iam(energia), inc_media if inc_media > 0 else 30.0)

    iam = pd.Series(np.asarray(_funcao_iam(energia)(aoi), dtype=float), index=clima.index).fillna(0)
    efetiva = direta * iam + difusa * iam_dif + traseira
    efetiva = efetiva * (1 - perdas["sujidade"])

    t_cel = pvlib.temperature.pvsyst_cell(
        frente + traseira, clima["temp_air"], clima["wind_speed"],
        u_c=float(v(energia["u_c"])), u_v=float(v(energia["u_v"])),
        module_efficiency=float(v(energia["eficiencia_modulo"])))
    pdc = pvlib.pvsystem.pvwatts_dc(efetiva, t_cel, kwp * 1000, float(v(energia["gamma_pdc"])))
    pdc = pdc * (1 - perdas["lid"]) * (1 - perdas["qualidade_modulo"]) * (1 - perdas["descasamento"])
    pdc = pdc * (1 - perdas["ohmica_cc_stc"] * (pdc / (kwp * 1000)).clip(lower=0))  # I2R ~ P

    eta = float(v(energia["eta_inversor"]))
    pac_sem_limite = pvlib.inverter.pvwatts(pdc, kwac * 1000 / eta * 100, eta)  # sem clipping
    pac = pvlib.inverter.pvwatts(pdc, kwac * 1000 / eta, eta).clip(lower=0)
    perda_clip = 1 - pac.sum() / max(pac_sem_limite.clip(lower=0).sum(), 1e-9)
    pgrid = pac * (1 - perdas["ohmica_ca"]) * (1 - perdas["transformador"]) * (1 - perdas["indisponibilidade"])

    horario = pd.DataFrame({
        "ghi": clima["ghi"], "poa_frente": frente, "poa_traseira": traseira,
        "poa_efetiva": efetiva, "t_celula": t_cel, "pdc_W": pdc, "pac_W": pac,
        "pgrid_W": pgrid})
    mensal = pd.DataFrame({
        "GHI_kWh_m2": clima["ghi"].groupby(clima.index.month).sum() / 1000,
        "H_plano_kWh_m2": frente.groupby(clima.index.month).sum() / 1000,
        "E_kWh": pgrid.groupby(clima.index.month).sum() / 1000,
    })
    mensal.index.name = "mes"
    mensal["PR"] = mensal["E_kWh"] / (mensal["H_plano_kWh_m2"] * kwp)

    e1 = float(pgrid.sum() / 1000)
    h_plano = float(frente.sum() / 1000)
    return ResultadoEnergia(horario, mensal, e1, e1 / kwp, e1 / (h_plano * kwp), h_plano,
                            float(clima["ghi"].sum() / 1000), kwp, kwac, float(perda_clip))


def conferencia_hsp(res: ResultadoEnergia, pr_referencia: float = 0.80) -> dict:
    """Conferencia simples E = P x HSP x 365 x PR (Secao 4.3 do enunciado).

    Usa um PR de referencia independente (declarado nas premissas), para que a
    conferencia nao seja circular. HSP no plano frontal e P em kWp.
    """
    hsp = res.h_plano / 365
    estimada = res.kwp * hsp * 365 * pr_referencia
    return {"HSP_plano_h": hsp, "PR_referencia": pr_referencia, "PR_simulado": res.pr,
            "E_estimada_MWh": estimada / 1000, "E_simulada_MWh": res.e1_kwh / 1000,
            "diferenca_pct": 100 * (res.e1_kwh / estimada - 1)}
