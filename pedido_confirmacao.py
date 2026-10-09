"""
Automação "Pedido + confirmação" (envio pra contabilidade): recebe o Id do
Deal DERIVADO do Ploomes (o que o usuário acompanha no dia a dia, ex:
17140884) e traz os documentos do negócio pra downloads/<Id>/, cada um no
seu próprio arquivo:

  - proposta.pdf — Quotes.DocumentUrl.
  - pedido_<OrderNumber>.pdf — Orders.DocumentUrl, UM arquivo POR Order do
    negócio (um negócio pode ter mais de um pedido de venda — ex: um por
    carreta/carga desmembrada) — mas SÓ dos Orders cujo PRÓPRIO "Código do
    ERP do Pedido" (FIELD_CODIGO_ERP_PEDIDO_ORDER, no Order, não no Deal —
    corrigido 2026-10-09 depois que o filtro por Deal deixou passar um
    pedido sem código) estiver preenchido; os demais são pulados e avisados
    no log, não entram no e-mail.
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
    baixar_arquivo_de_url,
    buscar_negocio_de_origem,
    buscar_pedidos_de_venda_do_deal,
    buscar_proposta_do_deal,
    codigo_erp_do_pedido,
    montar_link_documento_publico,
)

BASE_DIR = Path(__file__).resolve().parent

NOME_PROPOSTA = "proposta.pdf"
NOME_LINK_ACEITE = "link_aceite.txt"
NOME_CONFIRMACAO = "confirmacao do pedido.pdf"
NOME_DESMEMBRAMENTO = "desmembramento.pdf"

# Ainda não mapeados no Ploomes — ver docstring do módulo.
CONFIRMACAO_MAPEADA = False
DESMEMBRAMENTO_MAPEADO = False

# Destinatários de verdade do envio definitivo (confirmado pelo usuário
# 2026-10-09) — os responsáveis que devem receber o e-mail pra valer.
EMAIL_DESTINATARIOS_REAIS = ["vendas.pedidos@cemag.com.br", "faturamento@cemag.com.br"]

CORPO_EMAIL_PEDIDO_CONFIRMACAO = """Prezados!

Formalizamos que o pedido foi confirmado.
Segue proposta e pedido(s) de venda em anexo.

Link de aceite da proposta: {link_aceite}"""


def baixar_pedido_e_confirmacao(deal_id_derivado: int, log: Callable[[str], None] = print) -> bool:
    """Baixa proposta, pedido(s) de venda e o link de aceite do negócio de
    origem do Deal derivado informado, salvando cada um em seu próprio
    arquivo dentro de downloads/<deal_id_derivado>/. Só baixa o pedido de
    venda cujo PRÓPRIO Order tiver o Código do ERP preenchido — os demais
    são pulados (não é erro, só ainda não sincronizaram com o ERP). Retorna
    True se todos os documentos já mapeados foram baixados; False se algum
    faltou (Deal inexistente, nenhum pedido com Código do ERP, Quote/Order
    sem DocumentUrl, ou os itens ainda não mapeados: confirmação e
    desmembramento)."""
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

    pedidos = buscar_pedidos_de_venda_do_deal(origem_id)
    if not pedidos:
        log("  Nenhum pedido de venda (Order) encontrado nesse negócio.")
        concluido = False
    else:
        baixados = 0
        for pedido in pedidos:
            numero = pedido.get("OrderNumber")
            codigo_erp = codigo_erp_do_pedido(pedido)
            if codigo_erp is None:
                log(f"  pedido {numero}: sem Código do ERP preenchido — NÃO baixado (ainda não sincronizado com o ERP).")
                continue
            if not pedido.get("DocumentUrl"):
                log(f"  pedido {numero} (ERP {codigo_erp}) sem DocumentUrl — pulado.")
                concluido = False
                continue
            nome_arquivo = f"pedido_{numero}.pdf" if numero else f"pedido_{pedido['Id']}.pdf"
            caminho = baixar_arquivo_de_url(pedido["DocumentUrl"], pasta, nome_arquivo)
            log(f"  {nome_arquivo} salvo em: {caminho} (ERP {codigo_erp})")
            baixados += 1
        if baixados == 0:
            log("  Nenhum pedido de venda com Código do ERP preenchido — nada baixado.")
            concluido = False

    if not CONFIRMACAO_MAPEADA:
        log("  confirmação do pedido: ainda não mapeada no Ploomes — não baixada.")
        concluido = False

    if not DESMEMBRAMENTO_MAPEADO:
        log("  desmembramento: ainda não mapeado no Ploomes — não baixado.")
        concluido = False

    return concluido


def montar_email_contabilidade(deal_id_derivado: int, destinatarios: list) -> dict:
    """Monta (sem enviar) o e-mail a partir do que já foi baixado em
    downloads/<deal_id_derivado>/ por baixar_pedido_e_confirmacao() — rode
    essa função antes. Anexa proposta.pdf e todo pedido_*.pdf encontrado na
    pasta; o link de aceite entra no corpo (lido de link_aceite.txt, se
    existir). `destinatarios` é a lista de e-mails que vão receber (o
    primeiro como "para", o resto como "cc") — passe EMAIL_DESTINATARIOS_REAIS
    pro envio definitivo, ou uma lista com o e-mail de teste informado pelo
    usuário. Retorna {"para", "cc", "assunto", "corpo", "anexos"}; "anexos"
    vem vazio se a pasta não existir ou não tiver nada baixado ainda."""
    pasta = BASE_DIR / "downloads" / str(deal_id_derivado)

    anexos = []
    proposta = pasta / NOME_PROPOSTA
    if proposta.exists():
        anexos.append(proposta)
    anexos += sorted(pasta.glob("pedido_*.pdf")) if pasta.exists() else []

    link_aceite_arquivo = pasta / NOME_LINK_ACEITE
    link_aceite = (
        link_aceite_arquivo.read_text(encoding="utf-8").strip()
        if link_aceite_arquivo.exists()
        else "(link de aceite não disponível)"
    )

    return {
        "para": destinatarios[0],
        "cc": destinatarios[1:],
        "assunto": f"Pedido confirmado - Deal {deal_id_derivado}",
        "corpo": CORPO_EMAIL_PEDIDO_CONFIRMACAO.format(link_aceite=link_aceite),
        "anexos": anexos,
    }
