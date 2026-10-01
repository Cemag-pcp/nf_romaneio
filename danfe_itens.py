"""
Extrai a tabela "Dados do Produto/Serviço" de um PDF de DANFE (via pdfplumber),
devolvendo uma lista de itens (código, descrição, NCM, unidade, quantidade,
valores, nº de série).

O texto do PDF não tem um cabeçalho de tabela legível (a linha "CÓDIGO /
DESCRIÇÃO / NCM / CST / CFOP / UNID / QUANT / ..." não aparece como texto
extraível, só o conteúdo das linhas) — então a extração não pode se apoiar em
nomes de coluna. Em compensação, o layout é gerado sempre pelo mesmo template
(mesmo emissor/software), e a linha de grade (page.lines) por baixo da linha
do item tem os traços verticais de cada coluna sempre nas mesmas posições em
todas as DANFEs testadas (4 notas de deals diferentes) — os limites em
COLUNAS vêm exatamente dessas posições (não são um chute por leitura visual;
a coluna "Cód Produto" real vai até x=115,4, por exemplo — mais larga do que
parecia só olhando as palavras da descrição).

Uma linha é "início de item" quando tem uma palavra caindo na faixa x0 do NCM
(nenhuma outra linha do PDF cai nessa faixa). As linhas seguintes são tratadas
como continuação da descrição enquanto o espaçamento vertical entre elas for
pequeno (~6,3pt, uma linha de texto) — o texto de rodapé/observações fiscais
que vem depois da tabela usa a mesma coluna da esquerda (mesmo x0 da
descrição), então só o salto vertical grande (dezenas de pt) permite
distinguir "ainda é descrição do item" de "já é nota de rodapé".
"""

import re
from pathlib import Path
from typing import Optional

import pdfplumber

# (nome, x0, x1) — extensão real de cada coluna, lida direto dos traços
# verticais da grade da tabela (page.lines), confirmados idênticos nas 4
# DANFEs de teste. Não são limites "meio a meio" chutados: são a largura de
# cada célula mesmo — por isso a coluna "Cód Produto" vai até x=115,4 (bem
# mais larga do que parecia só olhando as primeiras palavras da descrição).
# CST e CFOP saem sempre grudados sem espaço nesse layout (ex: "0206101" =
# CST "020" + CFOP "6101"), então pdfplumber devolve os dois como uma única
# palavra — por isso viram uma coluna só (cst_cfop), não dá pra separar por
# texto.
COLUNAS = [
    ("codigo_produto", 65.9, 115.4),
    ("descricao", 116.5, 210.2),
    ("ncm", 211.3, 238.6),
    ("cst_cfop", 239.7, 267.1),
    ("unidade", 268.1, 276.6),
    ("quantidade", 277.6, 311.3),
    ("valor_unitario", 312.4, 346.1),
    ("valor_total", 347.1, 377.7),
    ("bc_icms", 378.7, 415.6),
    ("valor_icms", 416.7, 447.2),
    ("valor_ipi", 448.3, 478.8),
    ("aliq_icms", 479.9, 507.3),
    ("aliq_ipi", 508.3, 529.4),
]

_GAP_MAXIMO_CONTINUACAO = 15  # pt — linhas de descrição ficam a ~6,3pt uma da outra
_TOLERANCIA_MESMA_LINHA = 0.5  # pt — palavras da mesma linha têm o mesmo 'top'

# A posição x0 por si só não basta pra achar a linha do item: outros blocos
# do DANFE (endereço do destinatário, cabeçalho rotacionado no topo da
# página) têm texto caindo nas mesmas faixas de coluna por coincidência. Só a
# linha real do item tem NCM (8 dígitos), unidade (sigla curta) e quantidade
# (número com vírgula decimal) simultaneamente com esse formato.
_NCM_RE = re.compile(r"^\d{8}$")
_UNIDADE_RE = re.compile(r"^[A-Za-zÇç]{1,4}$")
_QUANTIDADE_RE = re.compile(r"^\d{1,3}(\.\d{3})*,\d+$")


def _coluna_de(word: dict) -> Optional[str]:
    """Decide a coluna de uma palavra pelo CENTRO dela (não pelo x0): o texto
    às vezes vaza um pouco pra fora da célula nominal (ex: "Un" começa em
    x=267,6, antes da borda 268,1 da coluna 'unidade'), mas o centro da
    palavra continua caindo dentro da célula certa."""
    centro = (word["x0"] + word["x1"]) / 2
    for nome, x_min, x_max in COLUNAS:
        if x_min <= centro < x_max:
            return nome
    # Fallback: coluna cujo centro está mais próximo — cobre palavras cujo
    # centro cai na frestazinha entre duas colunas.
    nome_mais_perto, _, _ = min(COLUNAS, key=lambda c: min(abs(centro - c[1]), abs(centro - c[2])))
    return nome_mais_perto


def _agrupar_por_linha(words: list) -> list:
    """Agrupa palavras (na ordem de leitura) em linhas visuais do PDF."""
    linhas = []
    linha_atual = []
    top_atual = None
    for w in sorted(words, key=lambda w: (w["top"], w["x0"])):
        if top_atual is not None and abs(w["top"] - top_atual) > _TOLERANCIA_MESMA_LINHA:
            linhas.append((top_atual, linha_atual))
            linha_atual = []
            top_atual = None
        linha_atual.append(w)
        if top_atual is None:
            top_atual = w["top"]
    if linha_atual:
        linhas.append((top_atual, linha_atual))
    return linhas


def _para_float(texto: str) -> Optional[float]:
    texto = texto.strip()
    if not texto:
        return None
    try:
        return float(texto.replace(".", "").replace(",", "."))
    except ValueError:
        return None


def _extrair_campos(words: list) -> dict:
    campos = {nome: [] for nome, _, _ in COLUNAS}
    for w in sorted(words, key=lambda w: w["x0"]):
        coluna = _coluna_de(w)
        if coluna:
            campos[coluna].append(w["text"])
    return {nome: " ".join(partes) for nome, partes in campos.items()}


def parse_itens_danfe(caminho_pdf: Path) -> list:
    """Retorna a lista de itens da DANFE em `caminho_pdf`. Cada item é um
    dict com codigo, descricao, ncm, cst_cfop, unidade, quantidade (float),
    valor_unitario (float), valor_total (float), bc_icms/valor_icms/
    valor_ipi/aliq_icms (float) e numero_serie (str ou None). Lista vazia se
    não encontrar nenhuma linha de item (layout inesperado)."""
    itens = []
    item_atual = None
    ultimo_top = None

    with pdfplumber.open(caminho_pdf) as pdf:
        for pagina in pdf.pages:
            words = pagina.extract_words(use_text_flow=False, keep_blank_chars=False)
            for top, palavras_linha in _agrupar_por_linha(words):
                campos = _extrair_campos(palavras_linha)
                eh_inicio_de_item = bool(
                    _NCM_RE.match(campos["ncm"])
                    and _UNIDADE_RE.match(campos["unidade"])
                    and _QUANTIDADE_RE.match(campos["quantidade"])
                )

                if eh_inicio_de_item:
                    item_atual = {
                        "codigo_produto": campos["codigo_produto"],
                        "descricao": campos["descricao"],
                        "ncm": campos["ncm"],
                        "cst_cfop": campos["cst_cfop"],
                        "unidade": campos["unidade"],
                        "quantidade": _para_float(campos["quantidade"]),
                        "valor_unitario": _para_float(campos["valor_unitario"]),
                        "valor_total": _para_float(campos["valor_total"]),
                        "bc_icms": _para_float(campos["bc_icms"]),
                        "valor_icms": _para_float(campos["valor_icms"]),
                        "valor_ipi": _para_float(campos["valor_ipi"]),
                        "aliq_icms": _para_float(campos["aliq_icms"]),
                        "aliq_ipi": _para_float(campos["aliq_ipi"]),
                        "numero_serie": None,
                    }
                    itens.append(item_atual)
                    ultimo_top = top
                elif item_atual is not None and ultimo_top is not None and (top - ultimo_top) <= _GAP_MAXIMO_CONTINUACAO:
                    texto_linha = " ".join(w["text"] for w in sorted(palavras_linha, key=lambda w: w["x0"]))
                    item_atual["descricao"] += " " + texto_linha
                    ultimo_top = top

    for item in itens:
        descricao = re.sub(r"\s+", " ", item["descricao"]).strip()
        # O valor do nº de série às vezes quebra de linha logo depois da "/"
        # (ex: "A-42790/" numa linha e "0826" na próxima) — junta de volta
        # antes de extrair, senão a regex só pega a primeira metade.
        descricao = re.sub(r"(Nr/S:\s*[\w.-]+/)\s+(\d)", r"\1\2", descricao)
        match_serie = re.search(r"Nr/S:\s*([\w./-]+)", descricao)
        if match_serie:
            item["numero_serie"] = match_serie.group(1).rstrip(".")
            descricao = re.sub(r"\s*Nr/S:\s*[\w./-]+\.?", "", descricao).strip()
        item["descricao"] = descricao

    return itens


if __name__ == "__main__":
    import sys

    for caminho in sys.argv[1:]:
        print(f"=== {caminho} ===")
        for i, item in enumerate(parse_itens_danfe(Path(caminho)), start=1):
            print(f"Item {i}: {item}")
        print()
