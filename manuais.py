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
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from normalizacao import normalizar_codigo

BASE_DIR = Path(__file__).resolve().parent
PASTA_MANUAIS = BASE_DIR / "MANUAIS"


@dataclass
class EntradaManual:
    modelo: str  # rótulo pra log/debug (ex: "CBHM 2E", "FTC4300R")
    arquivo: Path


def _arquivo(nome_sem_prefixo: str) -> Path:
    return PASTA_MANUAIS / f"Manual - {nome_sem_prefixo}.pdf"


_EXATOS = {
    "FTC4300R": _arquivo("FTC4300R"),
    "FA5": _arquivo("FA5"),
    "FT10500-2E": _arquivo("FT10500-2E"),
    "CTH4500": _arquivo("CTH4500"),
    "ROÇAX1800": _arquivo("ROÇAX1800"),
}

# Todos os "slots" de manual que buscar_manual() sabe procurar — rótulo pra
# exibição + caminho do arquivo esperado. Usado pela tela de gerenciamento
# de arquivos (gerenciar_arquivos.py); não dá pra adicionar um manual fora
# dessa lista só mudando o nome do arquivo — precisaria alterar as regras
# de buscar_manual() acima também.
MODELOS_MANUAL = list(_EXATOS.items()) + [
    ("CBH 1 Eixo", _arquivo("CBH 1E")),
    ("CBH 2 Eixos", _arquivo("CBH 2E")),
    ("CBHM 1 Eixo", _arquivo("CBHM 1 EIXO")),
    ("CBHM 2 Eixos", _arquivo("CBHM 2 EIXOS")),
    ("FTC (genérico, qualquer um exceto FTC4300R)", _arquivo("FTC")),
    ("FA 1 Eixo (genérico, qualquer FA... exceto FA5)", _arquivo("FA 1 EIXO")),
    ("F 2 Eixos (genérico)", _arquivo("F 2 EIXOS")),
]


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
