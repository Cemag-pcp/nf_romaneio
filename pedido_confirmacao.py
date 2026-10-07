"""
Automação "Pedido + confirmação": recebe o Id de um Deal do Ploomes e traz
para a pasta downloads/<Id>/ os dois PDFs do pedido:

  - pedido.pdf — campo de arquivo "Pedido (Anexo)" do Deal (FieldId 208606).
  - confirmação do pedido.pdf — ainda NÃO mapeado: falta saber em qual campo
    (ou Document) do Ploomes ele fica. Enquanto FIELD_CONFIRMACAO_PEDIDO for
    None, a função avisa no log e não baixa esse arquivo.

Quando o campo da confirmação for definido, basta trocar FIELD_CONFIRMACAO_PEDIDO
pelo FieldId correspondente; o restante do fluxo já cobre esse caso.
"""

from pathlib import Path
from typing import Callable, Optional

from ploomes_api import FIELD_PEDIDO_ANEXO, baixar_anexo_do_campo

BASE_DIR = Path(__file__).resolve().parent

NOME_PEDIDO = "pedido.pdf"
NOME_CONFIRMACAO = "confirmacao do pedido.pdf"

# FieldId do campo de arquivo com a confirmação do pedido. None = ainda não mapeado.
FIELD_CONFIRMACAO_PEDIDO: Optional[int] = None


def baixar_pedido_e_confirmacao(deal_id: int, log: Callable[[str], None] = print) -> bool:
    """Baixa pedido.pdf e a confirmação do pedido do Deal para
    downloads/<deal_id>/. Retorna True se todos os arquivos foram baixados;
    False se algum faltou (campo vazio, Deal inexistente ou confirmação ainda
    não mapeada)."""
    pasta = BASE_DIR / "downloads" / str(deal_id)
    concluido = True

    log(f"Buscando pedido do Deal {deal_id}...")
    pedido = baixar_anexo_do_campo(deal_id, FIELD_PEDIDO_ANEXO, pasta, NOME_PEDIDO)
    if pedido is None:
        log("  pedido.pdf não encontrado (Deal inexistente ou campo 'Pedido (Anexo)' vazio).")
        concluido = False
    else:
        log(f"  pedido.pdf salvo em: {pedido}")

    if FIELD_CONFIRMACAO_PEDIDO is None:
        log("  confirmação do pedido: ainda não mapeada no Ploomes — não baixada.")
        concluido = False
    else:
        confirmacao = baixar_anexo_do_campo(deal_id, FIELD_CONFIRMACAO_PEDIDO, pasta, NOME_CONFIRMACAO)
        if confirmacao is None:
            log("  confirmação do pedido não encontrada no Deal.")
            concluido = False
        else:
            log(f"  confirmação do pedido salva em: {confirmacao}")

    return concluido
