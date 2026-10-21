"""
Localiza o manual de montagem (PDF) de uma carreta a partir do ProductCode
do Ploomes — os manuais em "MANUAIS/" agrupam por família + número de eixos
(ex: "Manual - CBHM 2 EIXOS.pdf"), não por modelo exato como o catálogo de
peças (ver catalogo_pecas.py). Regras confirmadas com o usuário:

- CBHM...: token "2E" no código -> 2 eixos, senão -> 1 eixo.
- CBH... (mas não CBHM...): mesma lógica, token "2E" -> 2 eixos, senão -> 1 eixo.
- FTC4300R: manual próprio: qualquer outro código "FTC..." cai no genérico
  "Manual - FTC.pdf".
- FA...: sempre o manual "FA 1 EIXO" — EXCETO "FA5", que tem manual próprio.
- FT10500-2E, CTH4500, ROÇAX1800: manual próprio, batem pelo código exato.
- F... (não FTC, não FA, não FT10500-2E) com token "2E" -> "F 2 EIXOS". Sem
  "2E" não tem manual mapeado (não existe "F 1 EIXO" na pasta) — devolve None.

A ordem de checagem importa: primeiro os códigos exatos (FTC4300R, FA5,
FT10500-2E, CTH4500, ROÇAX1800), depois os prefixos mais específicos
(CBHM antes de CBH, FTC e FA antes do "F" genérico) — senão um código como
"CBHM2000" cairia na regra de "CBH", ou "FTC6500" cairia na regra de "F 2E".

Os "slots" genéricos (CBH/CBHM 1E/2E, FTC, FA, F 2E) são regras fixas de
família + eixos, não uma lista — não dá pra generalizar "adicionar modelo
novo" pra eles sem risco de colidir com as regras acima. Mas os CÓDIGOS
EXATOS (_EXATOS) são só pares código->arquivo, então esses sim viraram uma
lista aberta: a parte fixa fica em _EXATOS_BASE, e o usuário pode adicionar
mais pela tela "Gerenciar catálogo e manuais" (botão "Adicionar modelo
novo..."), gravado em manuais_customizados.json, fora do código (pedido do
usuário 2026-10-21).
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from normalizacao import normalizar_codigo

BASE_DIR = Path(__file__).resolve().parent
PASTA_MANUAIS = BASE_DIR / "MANUAIS"
ARQUIVO_MANUAIS_CUSTOMIZADOS = BASE_DIR / "manuais_customizados.json"


@dataclass
class EntradaManual:
    modelo: str  # rótulo pra log/debug (ex: "CBHM 2E", "FTC4300R")
    arquivo: Path


def _arquivo(nome_sem_prefixo: str) -> Path:
    return PASTA_MANUAIS / f"Manual - {nome_sem_prefixo}.pdf"


_EXATOS_BASE = {
    "FTC4300R": "FTC4300R",
    "FA5": "FA5",
    "FT10500-2E": "FT10500-2E",
    "CTH4500": "CTH4500",
    "ROÇAX1800": "ROÇAX1800",
}


def _carregar_exatos_customizados() -> dict:
    if not ARQUIVO_MANUAIS_CUSTOMIZADOS.exists():
        return {}
    try:
        return json.loads(ARQUIVO_MANUAIS_CUSTOMIZADOS.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def _salvar_exatos_customizados(dados: dict) -> None:
    ARQUIVO_MANUAIS_CUSTOMIZADOS.write_text(
        json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8"
    )


# {código exato: nome_sem_prefixo do arquivo} — igual nos dois casos (o
# nome do arquivo é sempre o próprio código), mas guardados separados pra
# _EXATOS_BASE nunca ser tocado por engano.
_codigos_customizados = _carregar_exatos_customizados()

_EXATOS = {codigo: _arquivo(nome) for codigo, nome in _EXATOS_BASE.items()}
_EXATOS.update({codigo: _arquivo(nome) for codigo, nome in _codigos_customizados.items()})


def _montar_modelos_manual() -> list:
    # Todos os "slots" de manual que buscar_manual() sabe procurar — rótulo
    # pra exibição + caminho do arquivo esperado. Usado pela tela de
    # gerenciamento de arquivos (gerenciar_arquivos.py).
    return list(_EXATOS.items()) + [
        ("CBH 1 Eixo", _arquivo("CBH 1E")),
        ("CBH 2 Eixos", _arquivo("CBH 2E")),
        ("CBHM 1 Eixo", _arquivo("CBHM 1 EIXO")),
        ("CBHM 2 Eixos", _arquivo("CBHM 2 EIXOS")),
        ("FTC (genérico, qualquer um exceto FTC4300R)", _arquivo("FTC")),
        ("FA 1 Eixo (genérico, qualquer FA... exceto FA5)", _arquivo("FA 1 EIXO")),
        ("F 2 Eixos (genérico)", _arquivo("F 2 EIXOS")),
    ]


MODELOS_MANUAL = _montar_modelos_manual()


def adicionar_manual_customizado(codigo_exato: str) -> EntradaManual:
    """Adiciona um código exato novo — grava em manuais_customizados.json
    (persiste entre execuções) E já inclui em _EXATOS/MODELOS_MANUAL na
    hora (pra funcionar sem precisar reiniciar o app). Chamado por
    gerenciar_arquivos.py quando o usuário usa "Adicionar modelo novo" na
    aba de Manuais. O arquivo esperado é sempre "Manual - <código>.pdf".
    Levanta ValueError se esse código já existir (fixo ou customizado)."""
    codigo_exato = codigo_exato.strip()
    if not codigo_exato:
        raise ValueError("Código em branco.")
    if codigo_exato in _EXATOS:
        raise ValueError(f"O código '{codigo_exato}' já existe nos manuais.")

    customizados = _carregar_exatos_customizados()
    customizados[codigo_exato] = codigo_exato
    _salvar_exatos_customizados(customizados)

    entrada_arquivo = _arquivo(codigo_exato)
    _EXATOS[codigo_exato] = entrada_arquivo
    MODELOS_MANUAL.append((codigo_exato, entrada_arquivo))
    return EntradaManual(modelo=codigo_exato, arquivo=entrada_arquivo)


def buscar_manual(codigo_produto: str) -> Optional[EntradaManual]:
    """Retorna a EntradaManual do primeiro token de `codigo_produto` (o
    modelo base), ou None se não bater com nenhuma regra conhecida."""
    tokens = normalizar_codigo(codigo_produto).split()
    if not tokens:
        return None
    primeiro = tokens[0]
    tem_2e = "2E" in tokens

    for chave, caminho in _EXATOS.items():
        chave_tokens = normalizar_codigo(chave).split()
        if tokens[: len(chave_tokens)] == chave_tokens:
            return EntradaManual(modelo=chave, arquivo=caminho)

    if primeiro.startswith("CBHM"):
        modelo = "CBHM 2E" if tem_2e else "CBHM 1E"
        nome = "CBHM 2 EIXOS" if tem_2e else "CBHM 1 EIXO"
        return EntradaManual(modelo=modelo, arquivo=_arquivo(nome))

    if primeiro.startswith("CBH"):
        modelo = "CBH 2E" if tem_2e else "CBH 1E"
        return EntradaManual(modelo=modelo, arquivo=_arquivo(modelo))

    if primeiro.startswith("FTC"):
        return EntradaManual(modelo="FTC", arquivo=_arquivo("FTC"))

    if primeiro.startswith("FA"):
        return EntradaManual(modelo="FA 1E", arquivo=_arquivo("FA 1 EIXO"))

    if primeiro.startswith("F") and tem_2e:
        return EntradaManual(modelo="F 2E", arquivo=_arquivo("F 2 EIXOS"))

    return None
