"""
Automação "Pedido + confirmação" (envio pra contabilidade): recebe o Id do
Deal DERIVADO do Ploomes (o que o usuário acompanha no dia a dia, ex:
17140884) e traz os documentos do negócio pra downloads/<Id>/, cada um no
seu próprio arquivo:

  - proposta.pdf — Quotes.DocumentUrl.
  - pedido_<OrderNumber>.pdf — Orders.DocumentUrl, UM arquivo POR Order do
    negócio (um negócio pode ter mais de um pedido de venda — ex: um por
    carreta/carga desmembrada). Só são trazidos se o Deal de origem tiver o
    campo "Código do ERP do Pedido" (FIELD_CODIGO_ERP_PEDIDO, no Deal, NÃO
    no Order — confirmado pelo usuário 2026-10-09) preenchido; esse campo
    funciona como "gate": sinaliza que o negócio já está sincronizado com o
    ERP e os pedidos de venda já valem pra mandar pra contabilidade.
  - link_aceite.txt — link público de aceite da proposta, montado com
    Quotes.Key: https://documents.ploomes.com/?k=<Key>&entity=quote
    (formato confirmado pelo usuário com um link real do Ploomes).
  - confirmação do pedido.pdf — ainda NÃO mapeado.
  - desmembramento.pdf — ainda NÃO mapeado.

A Proposta e os Pedidos de venda NÃO ficam no Deal derivado que o usuário
digita — ficam no Deal de ORIGEM dele (deal['OriginDealId'], confirmado
2026-10-09: "o usuário irá entrar com o derivado e você deve achar o
deal"). Por isso o primeiro passo é sempre resolver essa cadeia com
ploomes_api.buscar_negocio_de_origem().
"""

from pathlib import Path
from typing import Callable, Optional

from ploomes_api import (
    FIELD_CODIGO_ERP_PEDIDO,
    baixar_arquivo_de_url,
    buscar_negocio_de_origem,
    buscar_pedidos_de_venda_do_deal,
    buscar_proposta_do_deal,
    montar_link_documento_publico,
    outra_propriedade,
)

BASE_DIR = Path(__file__).resolve().parent

NOME_PROPOSTA = "proposta.pdf"
NOME_LINK_ACEITE = "link_aceite.txt"
NOME_CONFIRMACAO = "confirmacao do pedido.pdf"
NOME_DESMEMBRAMENTO = "desmembramento.pdf"

# Ainda não mapeados no Ploomes — ver docstring do módulo.
CONFIRMACAO_MAPEADA = False
DESMEMBRAMENTO_MAPEADO = False


def baixar_pedido_e_confirmacao(deal_id_derivado: int, log: Callable[[str], None] = print) -> bool:
    """Baixa proposta, pedido(s) de venda e o link de aceite do negócio de
    origem do Deal derivado informado, salvando cada um em seu próprio
    arquivo dentro de downloads/<deal_id_derivado>/. Retorna True se todos
    os documentos já mapeados foram baixados; False se algum faltou (Deal
    inexistente, código do ERP não preenchido, Quote/Order sem DocumentUrl,
    ou os itens ainda não mapeados: confirmação e desmembramento)."""
    pasta = BASE_DIR / "downloads" / str(deal_id_derivado)
    concluido = True

    log(f"Buscando o negócio de origem do Deal derivado {deal_id_derivado}...")
    origem = buscar_negocio_de_origem(deal_id_derivado)
    if origem is None:
        log(f"  Deal {deal_id_derivado} não encontrado.")
        return False
    origem_id = origem["Id"]
    log(f"  Negócio de origem: {origem_id} — {origem.get('Title', '(sem título)')}")

    proposta = buscar_proposta_do_deal(origem_id)
    if proposta is None or not proposta.get("DocumentUrl"):
        log("  proposta.pdf não encontrada (sem Quote nesse negócio, ou sem DocumentUrl).")
        concluido = False
    else:
        caminho = baixar_arquivo_de_url(proposta["DocumentUrl"], pasta, NOME_PROPOSTA)
        log(f"  proposta.pdf salva em: {caminho}")
        link_aceite = montar_link_documento_publico(proposta, "quote")
        if link_aceite:
            (pasta / NOME_LINK_ACEITE).write_text(link_aceite, encoding="utf-8")
            log(f"  link de aceite salvo em: {pasta / NOME_LINK_ACEITE} ({link_aceite})")
        else:
            log("  link de aceite não encontrado (Quote sem Key).")
            concluido = False

    prop_codigo_erp = outra_propriedade(origem, FIELD_CODIGO_ERP_PEDIDO)
    codigo_erp = prop_codigo_erp["StringValue"] if prop_codigo_erp else None
    if not codigo_erp:
        log("  Código do ERP do Pedido não preenchido no Deal de origem — pedido(s) de venda NÃO baixados.")
        concluido = False
    else:
        log(f"  Código do ERP do Pedido: {codigo_erp}")
        pedidos = buscar_pedidos_de_venda_do_deal(origem_id)
        if not pedidos:
            log("  Nenhum pedido de venda (Order) encontrado nesse negócio.")
            concluido = False
        else:
            for pedido in pedidos:
                numero = pedido.get("OrderNumber")
                if not pedido.get("DocumentUrl"):
                    log(f"  pedido {numero} sem DocumentUrl — pulado.")
                    concluido = False
                    continue
                nome_arquivo = f"pedido_{numero}.pdf" if numero else f"pedido_{pedido['Id']}.pdf"
                caminho = baixar_arquivo_de_url(pedido["DocumentUrl"], pasta, nome_arquivo)
                log(f"  {nome_arquivo} salvo em: {caminho}")

    if not CONFIRMACAO_MAPEADA:
        log("  confirmação do pedido: ainda não mapeada no Ploomes — não baixada.")
        concluido = False

    if not DESMEMBRAMENTO_MAPEADO:
        log("  desmembramento: ainda não mapeado no Ploomes — não baixado.")
        concluido = False

    return concluido
