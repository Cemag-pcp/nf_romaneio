"""
Preenchimento de campos customizados de um Deal no Ploomes via API.

Fluxo: usuário informa o Id do Deal de ORIGEM -> script busca o 'negócio
derivado' (o Deal cujo OriginDealId é o Id informado — ver
buscar_negocio_derivado() em ploomes_api.py) e passa a trabalhar nele daqui
pra frente -> script busca no Ploomes e mostra o título para confirmação ->
para cada campo do checklist "Programação"
("Previsão de envio", "Pedido incluso na lista de carga?", "Número de série
inserido no Pedido?" e "Responsável pelo Pós-Venda"), o usuário aceita o
valor padrão com Enter, digita outro valor para sobrescrever, ou digita "-"
para pular (não tocar no campo) -> se o Deal já estiver na etapa "Entrega"
ou for chegar até ela avançando, pergunta também os campos do checklist
"Entrega" ("Data da Entrega" e "E-mail enviado para Revenda?") -> script
mostra um resumo e pede confirmação final -> só então envia as escritas.

Valores padrão: "Sim" para os campos booleanos, o dia do próprio pedido
(Deal.StartDate) para "Previsão de envio", esse mesmo dia + 5 dias corridos
(sem pular fim de semana) para "Data da Entrega", e o usuário "Integração -
App vendas" para "Responsável pelo Pós-Venda".

A consulta (GET) é sempre feita para localizar o Deal e as linhas dos campos;
a escrita só acontece nos campos que o usuário de fato preencheu, e somente
após a confirmação final.

Os campos customizados do Deal (OtherProperties) são sempre escritos via
PATCH aninhado em /Deals(id) — ver upsert_propriedade() em ploomes_api.py.
Já "Responsável pelo Pós-Venda" é o Owner nativo do próprio Deal (confirmado
consultando o checklist oficial da etapa via /Checklists?$expand=Fields),
então é um PATCH direto em /Deals(id), no campo OwnerId.

Depois dos campos, se o Deal não estiver na última etapa do Pipeline, o
script também pergunta se deve avançar até a etapa final (padrão Sim) —
passando por TODAS as etapas intermediárias, uma de cada vez (mesmo efeito
de clicar "Avançar para a próxima etapa" repetidamente). Se o checklist de
alguma etapa intermediária não estiver completo, a API recusa aquele passo
específico e o script para ali, mantendo os avanços já feitos até então.
"""

import re
from datetime import datetime, timedelta
from typing import Optional
from urllib.parse import quote

import requests

from ploomes_api import (
    DEFAULT_USER_ID_RESPONSAVEL_POS_VENDA,
    DEFAULT_USER_NOME_RESPONSAVEL_POS_VENDA,
    EMAIL_COPIA_ADICIONAL,
    EMAIL_COPIA_PEDIDOS,
    EMAIL_COPIA_VENDAS,
    FIELD_DATA_ENTREGA,
    FIELD_EMAIL_ENVIADO_REVENDA,
    FIELD_NUMERO_SERIE_INSERIDO,
    FIELD_PEDIDO_LISTA_CARGA,
    FIELD_PREVISAO_ENVIO,
    STAGE_ENTREGA_ID,
    atualizar_responsavel_deal,
    avancar_etapa,
    buscar_contato_deal,
    buscar_deal,
    buscar_email_responsavel_deal,
    buscar_etapas_pipeline,
    buscar_negocio_derivado,
    buscar_usuarios,
    upsert_propriedade,
)

# Corpo padrão do e-mail de NF+Romaneio pro cliente — copiado do modelo real
# do Ploomes ("Venda -  NF + Romaneio para Contato do Cliente", Id 13840),
# já que esse modelo não é legível pela API (usuário do token sem permissão
# de leitura nele — ver [[project_nf_romaneio_ploomes]]).
CORPO_EMAIL_NF_ROMANEIO = """Olá {primeiro_nome}!

Em breve, você receberá seu pedido Cemag.
Seguem em anexo a NF, Romaneio de Carga, Manual de Montagem e Termo de Garantia.

Por gentileza, responda a nossa pesquisa de satisfação para que possamos avaliar a qualidade dos nossos serviços/produtos. É de GRANDE importância para nós a sua participação, segue o link para preenchimento:

{link_pesquisa_satisfacao}

Segue link com o checklist da carga para ajudar na conferência do material:

{link_checklist_carga}

Em caso de dúvidas, nos colocamos a disposição.

Atenciosamente,"""


# URL do relatório de expedição — o "cliente" na querystring é o Title do
# Deal (ex.: "Scardua-ItaranaES"), sem espaço entre cidade e UF. Confirmado
# (2026-10-01) contra um link de exemplo: quote("PME-ManhuaçuMG") bate
# exatamente com "PME-Manhua%C3%A7uMG". O Title real do Deal sempre vem com
# um sufixo " - <número do pedido>" (ex.: "Ortigas-PresidenteDutraMA -
# 106160118", confirmado em vários Deals) que NÃO aparece no link de
# exemplo — por isso é removido antes de montar o parâmetro "cliente".
URL_PESQUISA_SATISFACAO = "https://vendascemag.onrender.com/pesquisa1/{deal_id}/automacao"
URL_BASE_CHECKLIST_CARGA = "https://www.cmgprod.com.br/expedicao/relatorios/impressao/"
_SUFIXO_NUMERO_PEDIDO_RE = re.compile(r"\s*-\s*\d+\s*$")


def montar_link_checklist_carga(data_carga_iso: str, titulo_deal: str) -> str:
    """Monta o link do checklist/relatório de expedição da carga a partir da
    data (formato YYYY-MM-DD) e do Title do Deal — não é um campo do
    Ploomes, é só uma URL montada (pedido do usuário 2026-10-01)."""
    nome_cliente = _SUFIXO_NUMERO_PEDIDO_RE.sub("", titulo_deal)
    return f"{URL_BASE_CHECKLIST_CARGA}?data={data_carga_iso}&cliente={quote(nome_cliente)}"


def montar_simulacao_email(deal_id: int, numero_nf, anexos: list, link_checklist_carga: str) -> dict:
    """Monta (sem enviar) o e-mail de NF+Romaneio pro cliente, do jeito que
    seria mandado de verdade: destinatário = Contato do Deal, cc =
    Responsável + EMAIL_COPIA_PEDIDOS, assunto com o número da NF, corpo
    padrão com o link de pesquisa de satisfação e o link do checklist da
    carga (montar_link_checklist_carga — chamado por quem invoca esta
    função, já que depende da data de carga informada pelo usuário). Não
    grava nem envia nada — só monta os dados pra visualização/validação."""
    contato = buscar_contato_deal(deal_id)
    responsavel = buscar_email_responsavel_deal(deal_id)
    link_satisfacao = URL_PESQUISA_SATISFACAO.format(deal_id=deal_id)

    primeiro_nome = contato["Name"].split()[0] if contato and contato.get("Name") else "Cliente"
    corpo = CORPO_EMAIL_NF_ROMANEIO.format(
        primeiro_nome=primeiro_nome,
        link_pesquisa_satisfacao=link_satisfacao,
        link_checklist_carga=link_checklist_carga,
    )

    cc = [responsavel["Email"] if responsavel else None, EMAIL_COPIA_PEDIDOS, EMAIL_COPIA_ADICIONAL, EMAIL_COPIA_VENDAS]
    cc = [e for e in cc if e]

    return {
        "para": contato["Email"] if contato and contato.get("Email") else "(Contato sem e-mail cadastrado)",
        "cc": cc,
        "assunto": f"NF e Romaneio de Carga - NF-e: {numero_nf if numero_nf else '(sem NF encontrada para este Deal)'}",
        "corpo": corpo,
        "anexos": anexos,
    }


def pedir_deal_id() -> int:
    while True:
        bruto = input("Id do Deal de origem: ").strip()
        if bruto.isdigit():
            return int(bruto)
        print("Digite um número válido.")


def pedir_data(pergunta: str, padrao: datetime) -> Optional[datetime]:
    padrao_str = padrao.strftime("%d/%m/%Y")
    bruto = input(f"{pergunta} [Enter = {padrao_str}] (DD/MM/AAAA, '-' para pular): ").strip()
    if bruto == "-":
        return None
    if bruto == "":
        return padrao
    try:
        return datetime.strptime(bruto, "%d/%m/%Y")
    except ValueError:
        print("Data inválida, usando o padrão.")
        return padrao


def data_para_iso(data: Optional[datetime]) -> Optional[str]:
    return data.strftime("%Y-%m-%dT00:00:00-03:00") if data is not None else None


def data_do_pedido(deal: dict) -> datetime:
    """Data do próprio pedido (Deal.StartDate) — base para os padrões de
    'Previsão de envio' (mesmo dia) e 'Data da Entrega' (+5 dias corridos)."""
    return datetime.fromisoformat(deal["StartDate"])


def pedir_bool(pergunta: str, padrao: bool) -> Optional[bool]:
    rotulo = "Sim" if padrao else "Não"
    bruto = input(f"{pergunta} [Enter = {rotulo}] (s/n, '-' para pular): ").strip().lower()
    if bruto == "-":
        return None
    if bruto == "":
        return padrao
    if bruto in ("s", "sim"):
        return True
    if bruto in ("n", "nao", "não"):
        return False
    print("Resposta não reconhecida, usando o padrão.")
    return padrao


def pedir_responsavel_pos_venda() -> Optional[dict]:
    """Pergunta o nome do responsável e retorna o usuário escolhido (com Id e Name), ou None."""
    bruto = input(
        f"Novo 'Responsável pelo Pós-Venda' [Enter = {DEFAULT_USER_NOME_RESPONSAVEL_POS_VENDA}] "
        "(nome/parte do nome para trocar, '-' para pular): "
    ).strip()
    if bruto == "-":
        return None
    if bruto == "":
        return {"Id": DEFAULT_USER_ID_RESPONSAVEL_POS_VENDA, "Name": DEFAULT_USER_NOME_RESPONSAVEL_POS_VENDA}

    usuarios = buscar_usuarios(bruto)
    if not usuarios:
        print("Nenhum usuário encontrado com esse nome, pulando este campo.")
        return None
    if len(usuarios) == 1:
        return usuarios[0]

    print("Mais de um usuário encontrado:")
    for u in usuarios:
        print(f"  {u['Id']} - {u['Name']}")
    escolha = input("Digite o Id do usuário desejado (Enter para pular): ").strip()
    if not escolha.isdigit():
        print("Pulando este campo.")
        return None
    escolha_id = int(escolha)
    for u in usuarios:
        if u["Id"] == escolha_id:
            return u
    print("Id não corresponde a nenhum dos resultados, pulando este campo.")
    return None


def etapas_seguintes(deal: dict) -> list:
    """Retorna as etapas do Pipeline do Deal que vêm depois da atual, em
    ordem (pode ser mais de uma) — lista vazia se já estiver na última etapa
    (ou a etapa atual não for encontrada)."""
    etapas = buscar_etapas_pipeline(deal["PipelineId"])
    for i, etapa in enumerate(etapas):
        if etapa["Id"] == deal["StageId"]:
            return etapas[i + 1:]
    return []


def executar_com_padroes(deal_id: int, log=print) -> Optional[dict]:
    """Roda o mesmo fluxo do main() interativo, mas sem nenhum prompt — usa
    direto os valores padrão de cada campo (Sim/Sim/dia do pedido/+5 dias
    corridos/usuário padrão) e avança todas as etapas possíveis, sem pedir
    confirmação. Pensado para chamada automatizada (ex: interface.py) — quem
    chama essa função é responsável por confirmar com o usuário ANTES de
    chamar, já que aqui a escrita acontece direto. Retorna o Deal (dict) se
    encontrado, None se não."""
    deal = buscar_deal(deal_id)
    if deal is None:
        log(f"Deal {deal_id} não encontrado.")
        return None

    log(f"Deal encontrado: {deal['Id']} — {deal.get('Title', '(sem título)')}")

    proximas_etapas = etapas_seguintes(deal)
    ja_esta_ou_vai_chegar_em_entrega = deal["StageId"] == STAGE_ENTREGA_ID or any(
        e["Id"] == STAGE_ENTREGA_ID for e in proximas_etapas
    )

    data_pedido = data_do_pedido(deal)
    nova_previsao = data_pedido
    nova_data_entrega = data_pedido + timedelta(days=5) if ja_esta_ou_vai_chegar_em_entrega else None
    novo_responsavel = {"Id": DEFAULT_USER_ID_RESPONSAVEL_POS_VENDA, "Name": DEFAULT_USER_NOME_RESPONSAVEL_POS_VENDA}

    campos_deal = [
        ("Previsão de envio", FIELD_PREVISAO_ENVIO, "DateTimeValue", data_para_iso(nova_previsao)),
        ("Pedido incluso na lista de carga?", FIELD_PEDIDO_LISTA_CARGA, "BoolValue", True),
        ("Número de série inserido no Pedido?", FIELD_NUMERO_SERIE_INSERIDO, "BoolValue", True),
        ("Data da Entrega", FIELD_DATA_ENTREGA, "DateTimeValue", data_para_iso(nova_data_entrega)),
        ("E-mail enviado para Revenda?", FIELD_EMAIL_ENVIADO_REVENDA, "BoolValue", True if ja_esta_ou_vai_chegar_em_entrega else None),
    ]
    campos_deal = [c for c in campos_deal if c[3] is not None]

    for nome, field_id, chave, valor in campos_deal:
        upsert_propriedade(deal, field_id, **{chave: valor})
        log(f"'{nome}' atualizado.")

    atualizar_responsavel_deal(deal["Id"], novo_responsavel["Id"])
    log(f"'Responsável pelo Pós-Venda' atualizado para {novo_responsavel['Name']}.")

    if proximas_etapas:
        for etapa in proximas_etapas:
            try:
                avancar_etapa(deal["Id"], etapa["Id"])
            except requests.exceptions.HTTPError as erro:
                detalhe = erro.response.text if erro.response is not None else str(erro)
                log(f"Não foi possível avançar para '{etapa['Name']}' ({detalhe}). Parando aqui.")
                break
            log(f"Etapa avançada para '{etapa['Name']}'.")
    else:
        log("Deal já está na última etapa do Pipeline — nada para avançar.")

    log("Fluxo Ploomes concluído.")
    return deal


def executar_fluxo(origem_deal_id: int, log=print) -> Optional[dict]:
    """Primeira etapa do fluxo automatizado: resolve o Id de ORIGEM informado
    pra o 'negócio derivado' (o Deal que se originou dele), e só então roda
    executar_com_padroes() nesse Deal derivado. Retorna o Deal derivado (já
    processado) ou None se não achou nenhum negócio derivado."""
    log(f"Buscando negócio derivado de {origem_deal_id}...")
    deal_derivado = buscar_negocio_derivado(origem_deal_id)
    if deal_derivado is None:
        log(f"Nenhum negócio derivado encontrado para {origem_deal_id}.")
        return None

    log(f"Negócio derivado encontrado: {deal_derivado['Id']} — {deal_derivado.get('Title', '(sem título)')}")
    return executar_com_padroes(deal_derivado["Id"], log=log)


def main() -> None:
    origem_deal_id = pedir_deal_id()
    deal_derivado = buscar_negocio_derivado(origem_deal_id)
    if deal_derivado is None:
        print(f"Nenhum negócio derivado encontrado para {origem_deal_id}.")
        return
    print(f"Negócio derivado encontrado: {deal_derivado['Id']} — {deal_derivado.get('Title', '(sem título)')}")

    deal = buscar_deal(deal_derivado["Id"])
    if deal is None:
        print(f"Deal {deal_derivado['Id']} não encontrado.")
        return

    print(f"Deal encontrado: {deal['Id']} — {deal.get('Title', '(sem título)')}")

    proximas_etapas = etapas_seguintes(deal)
    ja_esta_ou_vai_chegar_em_entrega = deal["StageId"] == STAGE_ENTREGA_ID or any(
        e["Id"] == STAGE_ENTREGA_ID for e in proximas_etapas
    )

    data_pedido = data_do_pedido(deal)
    nova_previsao = pedir_data("Nova 'Previsão de envio'", data_pedido)
    novo_lista_carga = pedir_bool("'Pedido incluso na lista de carga?'", padrao=True)
    novo_numero_serie = pedir_bool("'Número de série inserido no Pedido?'", padrao=True)
    novo_responsavel = pedir_responsavel_pos_venda()

    nova_data_entrega = None
    novo_email_revenda = None
    if ja_esta_ou_vai_chegar_em_entrega:
        nova_data_entrega = pedir_data("Nova 'Data da Entrega'", data_pedido + timedelta(days=5))
        novo_email_revenda = pedir_bool("'E-mail enviado para Revenda?'", padrao=True)

    avancar = False
    if proximas_etapas:
        caminho = " -> ".join(e["Name"] for e in proximas_etapas)
        avancar = bool(pedir_bool(f"Avançar até a etapa final ({caminho})", padrao=True))
    else:
        print("Deal já está na última etapa do Pipeline (ou etapa atual não encontrada) — nada para avançar.")

    campos_deal = [
        ("Previsão de envio", FIELD_PREVISAO_ENVIO, "DateTimeValue", data_para_iso(nova_previsao)),
        ("Pedido incluso na lista de carga?", FIELD_PEDIDO_LISTA_CARGA, "BoolValue", novo_lista_carga),
        ("Número de série inserido no Pedido?", FIELD_NUMERO_SERIE_INSERIDO, "BoolValue", novo_numero_serie),
        ("Data da Entrega", FIELD_DATA_ENTREGA, "DateTimeValue", data_para_iso(nova_data_entrega)),
        ("E-mail enviado para Revenda?", FIELD_EMAIL_ENVIADO_REVENDA, "BoolValue", novo_email_revenda),
    ]
    campos_deal = [c for c in campos_deal if c[3] is not None]

    if not campos_deal and novo_responsavel is None and not avancar:
        print("Nada para atualizar.")
        return

    print("\nResumo das alterações:")
    for nome, _field_id, _chave, valor in campos_deal:
        print(f"  {nome} -> {valor}")
    if novo_responsavel is not None:
        print(f"  Responsável pelo Pós-Venda -> {novo_responsavel['Name']} (Id {novo_responsavel['Id']})")
    if avancar:
        print(f"  Etapas -> {' -> '.join(e['Name'] for e in proximas_etapas)}")

    confirmacao = input("\nConfirma o envio ao Ploomes? (s/n): ").strip().lower()
    if confirmacao not in ("s", "sim"):
        print("Cancelado.")
        return

    for nome, field_id, chave, valor in campos_deal:
        upsert_propriedade(deal, field_id, **{chave: valor})
        print(f"'{nome}' atualizado.")

    if novo_responsavel is not None:
        atualizar_responsavel_deal(deal["Id"], novo_responsavel["Id"])
        print(f"'Responsável pelo Pós-Venda' atualizado para {novo_responsavel['Name']}.")

    if avancar:
        for etapa in proximas_etapas:
            try:
                avancar_etapa(deal["Id"], etapa["Id"])
            except requests.exceptions.HTTPError as erro:
                detalhe = erro.response.text if erro.response is not None else str(erro)
                print(f"Não foi possível avançar para '{etapa['Name']}' ({detalhe}). Parando aqui.")
                break
            print(f"Etapa avançada para '{etapa['Name']}'.")

    print("\nConcluído.")


if __name__ == "__main__":
    main()
