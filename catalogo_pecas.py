"""
Localiza o catálogo de peças (PDF) de uma carreta a partir do ProductCode do
Ploomes (ex: "FTC4300R SS RS/RS BB P750(I) M24") — os catálogos ficam em
"CAT. PEÇAS/", nomeados só pelo modelo base (ex: "FTC4300R.pdf"), sem os
sufixos de variante/versão/ano que o ProductCode carrega.

A correspondência usa o PRIMEIRO token do ProductCode (o modelo base, ex:
"FTC4300R", "CBHM5000") contra o token equivalente no nome de cada catálogo.
Alguns modelos têm mais de um catálogo com o mesmo modelo base (ex: CBHM6000
tem variante CAFEEIRA e USO GERAL) — nesses casos o código carrega uma sigla
de 2 letras logo depois do modelo indicando a variante (confirmado com o
usuário): UG=USO GERAL, GR=GRANELEIRA, FO=FORRAGEIRA, CA=CAFEEIRA. Se a
sigla não aparecer no código (ou não bater com nenhuma variante candidata),
cai pro marcador de eixos ("2E", quando um dos candidatos exige) e, por
último, procura a palavra-chave (GRANELEIRA/CAFEEIRA/...) solta no
ProductName do Ploomes. Se mesmo assim continuar ambíguo, devolve todos os
candidatos — não adivinha.

A lista de modelos conhecidos tem duas partes: _MODELOS_BASE (fixa, no
código — os modelos originais do projeto) e os modelos CUSTOMIZADOS,
guardados em modelos_customizados.json (ver ARQUIVO_MODELOS_CUSTOMIZADOS) —
essa segunda parte existe pra gerenciar_arquivos.py poder deixar o usuário
adicionar um modelo novo pela própria tela (botão "Adicionar modelo novo"),
sem precisar editar este arquivo .py (pedido do usuário 2026-10-20: "o
usuário não consegue adicionar novos catálogos").
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from normalizacao import normalizar_codigo

BASE_DIR = Path(__file__).resolve().parent
PASTA_CATALOGO = BASE_DIR / "CAT. PEÇAS"
ARQUIVO_MODELOS_CUSTOMIZADOS = BASE_DIR / "modelos_customizados.json"

SIGLAS_VARIANTE = {
    "UG": "USO GERAL",
    "GR": "GRANELEIRA",
    "FO": "FORRAGEIRA",
    "CA": "CAFEEIRA",
}


@dataclass
class EntradaCatalogo:
    modelo: str  # nome completo como está no arquivo, sem ".pdf"
    primario: str  # primeiro token do modelo (chave principal de busca)
    marcador: Optional[str]  # token extra de variante (ex: "2E"), se houver
    palavra_chave: Optional[str]  # descrição da variante (ex: "CAFEEIRA"), se houver
    arquivo: Path  # caminho completo do PDF


def _montar_entrada(modelo_com_descricao: str) -> EntradaCatalogo:
    if " - " in modelo_com_descricao:
        modelo, descricao = modelo_com_descricao.split(" - ", 1)
    else:
        modelo, descricao = modelo_com_descricao, ""
    tokens_modelo = normalizar_codigo(modelo).split()
    return EntradaCatalogo(
        modelo=modelo_com_descricao,
        primario=tokens_modelo[0],
        marcador=tokens_modelo[1] if len(tokens_modelo) > 1 else None,
        palavra_chave=descricao.strip() or None,
        arquivo=PASTA_CATALOGO / f"{modelo_com_descricao}.pdf",
    )


_MODELOS_BASE = [
    "CBH5 - USO GERAL",
    "CBH6 - FORRAGEIRA",
    "CBH6 2E - FORRAGEIRA",
    "CBH6R - FORRAGEIRA",
    "CBH7 - USO GERAL",
    "CBH7 2E - FORRAGEIRA",
    "CBHM2000",
    "CBHM3000",
    "CBHM3500 - USO GERAL",
    "CBHM4500 - CAFEEIRA",
    "CBHM5000 - GRANELEIRA",
    "CBHM6000 - CAFEEIRA",
    "CBHM6000 - USO GERAL",
    "CBHM6000 2E - USO GERAL",
    "CBHM8000 - FORRAGEIRA",
    "CBHM10000-2E",
    "CTH4500",
    "F4",
    "F6",
    "FA2 M23",
    "FA2A M23",
    "FTC4300R",
    "FTC6500",
    "FTC6500R",
]


def _carregar_modelos_customizados() -> list:
    if not ARQUIVO_MODELOS_CUSTOMIZADOS.exists():
        return []
    try:
        return json.loads(ARQUIVO_MODELOS_CUSTOMIZADOS.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []


def _salvar_modelos_customizados(modelos: list) -> None:
    ARQUIVO_MODELOS_CUSTOMIZADOS.write_text(
        json.dumps(modelos, ensure_ascii=False, indent=2), encoding="utf-8"
    )


_MODELOS = _MODELOS_BASE + _carregar_modelos_customizados()

CATALOGO = [_montar_entrada(m) for m in _MODELOS]


def adicionar_modelo_customizado(modelo_com_descricao: str) -> EntradaCatalogo:
    """Adiciona um modelo novo ao catálogo — grava em
    modelos_customizados.json (persiste entre execuções) E já inclui em
    CATALOGO na hora (pra funcionar sem precisar reiniciar o app). Chamado
    por gerenciar_arquivos.py quando o usuário usa "Adicionar modelo novo".
    `modelo_com_descricao` no mesmo formato de _MODELOS_BASE (ex.: "CBH8 2E
    - FORRAGEIRA", ou só "CBH8" sem variante). Levanta ValueError se esse
    modelo já existir (em _MODELOS_BASE ou já customizado)."""
    if modelo_com_descricao in _MODELOS:
        raise ValueError(f"O modelo '{modelo_com_descricao}' já existe no catálogo.")

    customizados = _carregar_modelos_customizados()
    customizados.append(modelo_com_descricao)
    _salvar_modelos_customizados(customizados)

    _MODELOS.append(modelo_com_descricao)
    entrada = _montar_entrada(modelo_com_descricao)
    CATALOGO.append(entrada)
    return entrada


def buscar_catalogo(codigo_produto: str, nome_produto: str = "") -> list:
    """Retorna a(s) EntradaCatalogo cujo modelo base bate com o início do
    `codigo_produto`. Lista vazia se nenhum modelo bater; mais de um item na
    lista quando não dá pra desambiguar sozinho entre variantes do mesmo
    modelo base (usa `nome_produto`, o ProductName do Ploomes, como último
    critério de desempate)."""
    tokens_codigo = normalizar_codigo(codigo_produto).split()
    if not tokens_codigo:
        return []
    primeiro_token = tokens_codigo[0]

    # Variante de 2 eixos (marcador "2E") só casa se o código de fato tiver o
    # "2E" — senão um CBH6 de 1 eixo cairia no catálogo "CBH6 2E".
    siglas_no_codigo = {SIGLAS_VARIANTE[t] for t in tokens_codigo[1:] if t in SIGLAS_VARIANTE}

    # Variante de outro tipo (ex: código CA=CAFEEIRA não pode receber o catálogo
    # GRANELEIRA) é descartada — nunca anexa documento de variante errada.
    candidatos = [
        c for c in CATALOGO
        if c.primario == primeiro_token
        and (c.marcador != "2E" or "2E" in tokens_codigo)
        and (c.palavra_chave is None or not siglas_no_codigo or c.palavra_chave in siglas_no_codigo)
    ]
    if len(candidatos) <= 1:
        return candidatos

    # 1º desempate: sigla de variante (UG/GR/FO/CA) em qualquer token do código.
    por_sigla = [c for c in candidatos if c.palavra_chave in siglas_no_codigo]
    if len(por_sigla) == 1:
        return por_sigla
    restantes = por_sigla if por_sigla else candidatos

    # 2º desempate: marcador de eixos (ex: "2E") presente como token à parte no código.
    com_marcador = [c for c in restantes if c.marcador and c.marcador in tokens_codigo]
    if len(com_marcador) == 1:
        return com_marcador
    restantes = com_marcador if com_marcador else [c for c in restantes if not c.marcador]
    if not restantes:
        restantes = candidatos

    # 3º desempate: palavra-chave da variante solta no nome completo do produto.
    if nome_produto and len(restantes) > 1:
        nome_up = nome_produto.upper()
        por_nome = [c for c in restantes if c.palavra_chave and c.palavra_chave in nome_up]
        if len(por_nome) == 1:
            return por_nome

    return restantes
