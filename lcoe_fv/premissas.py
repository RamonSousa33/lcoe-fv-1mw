"""Leitura, auditoria e edicao do arquivo de premissas.

Cada parametro numerico e um dicionario {valor, unidade, fonte, data}.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

CAMPOS_META = ("unidade", "fonte", "data", "importado")


def carregar(caminho: str | Path) -> dict:
    """Le premissas de um arquivo YAML ou JSON."""
    caminho = Path(caminho)
    texto = caminho.read_text(encoding="utf-8")
    if caminho.suffix.lower() == ".json":
        return json.loads(texto)
    return yaml.safe_load(texto)


def carregar_texto(texto: str, formato: str = "yaml") -> dict:
    return json.loads(texto) if formato == "json" else yaml.safe_load(texto)


def salvar(p: dict, caminho: str | Path) -> None:
    caminho = Path(caminho)
    if caminho.suffix.lower() == ".json":
        caminho.write_text(json.dumps(p, ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        caminho.write_text(yaml.safe_dump(p, allow_unicode=True, sort_keys=False), encoding="utf-8")


def v(item: Any) -> Any:
    """Valor de um parametro (aceita dict {valor: ...} ou valor puro)."""
    if isinstance(item, dict) and "valor" in item:
        return item["valor"]
    return item


def _e_parametro(no: Any) -> bool:
    return isinstance(no, dict) and "valor" in no


def iterar_parametros(p: dict, prefixo: str = ""):
    """Gera (caminho, dict_do_parametro) para todo parametro com 'valor'."""
    for chave, no in p.items():
        caminho = f"{prefixo}.{chave}" if prefixo else str(chave)
        if _e_parametro(no):
            yield caminho, no
        elif isinstance(no, dict):
            yield from iterar_parametros(no, caminho)


def tabela(p: dict) -> pd.DataFrame:
    """Premissas como tabela (uma linha por parametro), para formulario e exportacao."""
    linhas = []
    for caminho, no in iterar_parametros(p):
        linhas.append({
            "parametro": caminho,
            "valor": no.get("valor"),
            "unidade": no.get("unidade", ""),
            "fonte": no.get("fonte", ""),
            "data": str(no.get("data", "")),
        })
    return pd.DataFrame(linhas)


def aplicar_tabela(p: dict, df: pd.DataFrame) -> dict:
    """Devolve uma copia de p com valores, fontes e datas editados na tabela."""
    novo = copy.deepcopy(p)
    for _, linha in df.iterrows():
        no = novo
        partes = str(linha["parametro"]).split(".")
        for parte in partes[:-1]:
            no = no[parte]
        alvo = no[partes[-1]]
        valor = linha["valor"]
        try:
            valor = float(valor)
            if valor.is_integer() and isinstance(alvo.get("valor"), int):
                valor = int(valor)
        except (TypeError, ValueError):
            pass
        alvo["valor"] = valor
        alvo["fonte"] = linha.get("fonte", alvo.get("fonte", ""))
        alvo["data"] = linha.get("data", alvo.get("data", ""))
    return novo


def auditar(p: dict) -> pd.DataFrame:
    """Lista parametros sem fonte, sem data, PLACEHOLDER, a CONFIRMAR ou PREMISSA do grupo."""
    problemas = []
    for caminho, no in iterar_parametros(p):
        fonte = str(no.get("fonte", "") or "")
        data = str(no.get("data", "") or "")
        if not fonte.strip():
            situacao = "SEM FONTE (zera o criterio)"
        elif not data.strip():
            situacao = "SEM DATA (zera o criterio)"
        elif "PLACEHOLDER" in fonte.upper():
            situacao = "PLACEHOLDER - substituir"
        elif "CONFIRMAR" in fonte.upper() or "CONFERIR" in fonte.upper():
            situacao = "Confirmar na fonte primaria"
        elif "PREMISSA" in fonte.upper():
            situacao = "Premissa do grupo (declarar no artigo)"
        else:
            continue
        problemas.append({"parametro": caminho, "valor": no.get("valor"),
                          "situacao": situacao, "fonte": fonte, "data": data})
    return pd.DataFrame(problemas, columns=["parametro", "valor", "situacao", "fonte", "data"])


def com_alteracao(p: dict, caminho: str, valor: Any) -> dict:
    """Copia de p com um parametro alterado (caminho com pontos)."""
    novo = copy.deepcopy(p)
    no = novo
    partes = caminho.split(".")
    for parte in partes[:-1]:
        no = no[parte]
    if _e_parametro(no[partes[-1]]):
        no[partes[-1]]["valor"] = valor
    else:
        no[partes[-1]] = valor
    return novo
