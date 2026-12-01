"""Modelos de nome para as partes de um PDF dividido.

Campos disponíveis no modelo:
    {nome}    nome do arquivo original, sem ".pdf"
    {parte}   número da parte (1, 2, 3...). Aceita formatação, ex.: {parte:02d} -> 01, 02
    {total}   total de partes
    {inicio}  primeira página da parte
    {fim}     última página da parte
"""

from __future__ import annotations

import re
import string

PRESETS: dict[str, str] = {
    "Padrão (processo_parte1de3)": "{nome}_parte{parte}de{total}",
    "Por extenso (processo - Parte 1 de 3)": "{nome} - Parte {parte} de {total}",
    "Numeração (processo_01)": "{nome}_{parte:02d}",
    "Com páginas (processo - págs. 1-50)": "{nome} - págs. {inicio}-{fim}",
}
MODELO_PADRAO = PRESETS["Padrão (processo_parte1de3)"]

CAMPOS = {"nome", "parte", "total", "inicio", "fim"}
_PROIBIDOS = re.compile(r'[\\/:*?"<>|]')


class ModeloInvalido(ValueError):
    pass


def _limpar(modelo: str) -> str:
    modelo = modelo.strip()
    if modelo.lower().endswith(".pdf"):
        modelo = modelo[:-4]
    return modelo


def validar(modelo: str) -> str:
    """Devolve o modelo normalizado ou levanta ModeloInvalido com uma mensagem clara."""
    modelo = _limpar(modelo)
    if not modelo:
        raise ModeloInvalido("O modelo de nome está vazio.")
    try:
        campos = {c for _, c, _, _ in string.Formatter().parse(modelo) if c is not None}
    except ValueError:
        raise ModeloInvalido("Chaves { } desbalanceadas no modelo de nome.") from None
    desconhecidos = campos - CAMPOS
    if desconhecidos:
        nomes = ", ".join("{" + c + "}" for c in sorted(desconhecidos))
        raise ModeloInvalido(f"Campo desconhecido no modelo: {nomes}. Use {{nome}}, {{parte}}, {{total}}, {{inicio}} ou {{fim}}.")
    if not campos & {"parte", "inicio"}:
        raise ModeloInvalido("O modelo precisa ter {parte} ou {inicio}, senão todas as partes teriam o mesmo nome.")
    try:
        exemplo = renderizar(modelo, "processo", 1, 3, 1, 50, _validar=False)
    except (ValueError, KeyError, IndexError) as e:
        raise ModeloInvalido(f"Formato inválido no modelo: {e}") from None
    if _PROIBIDOS.search(exemplo.replace("processo", "")):
        raise ModeloInvalido('O nome não pode ter os caracteres \\ / : * ? " < > |')
    return modelo


def renderizar(modelo: str, nome: str, parte: int, total: int, inicio: int, fim: int, _validar: bool = True) -> str:
    """Monta o nome do arquivo (com .pdf) para uma parte."""
    if _validar:
        modelo = validar(modelo)
    texto = modelo.format(nome=nome, parte=parte, total=total, inicio=inicio, fim=fim)
    return texto.strip() + ".pdf"


def exemplo(modelo: str) -> str:
    """Prévia para mostrar na janela."""
    return renderizar(modelo, "processo", 1, 3, 1, 50)
