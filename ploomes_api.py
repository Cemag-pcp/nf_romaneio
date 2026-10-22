"""
Cliente mínimo para a API do Ploomes — Deals e campos customizados (OtherProperties).

Usado pelo main.py para preencher, via API, os campos customizados de um Deal:
"Previsão de envio", "Pedido incluso na lista de carga?", "Número de série
inserido no Pedido?" (checklist da etapa "Programação") e "Data da Entrega" /
"E-mail enviado para Revenda?" (checklist da etapa "Entrega").

Cada campo customizado de um Deal é uma linha própria em OtherProperties, com
seu próprio Id (diferente do Id do Deal). Para descobrir se a linha já existe,
busca-se o Deal com $expand=OtherProperties. A escrita em si (criar OU
atualizar) é sempre um PATCH aninhado no próprio Deal — PATCH /Deals(id) com
{"OtherProperties": [...]}.

Testado e confirmado por tentativa e erro: o servidor do Ploomes IGNORA
SILENCIOSAMENTE esse PATCH aninhado se o objeto da linha não vier completo
(responde 200 como se tivesse dado certo, mas nada muda). É preciso mandar
TODOS os campos de valor da linha (Id, FieldId, FieldKey, DealId e todos os
*Value*), com None nos que não se aplicam — só assim o Ploomes realmente
grava. Formas mais "limpas" que também não funcionaram: POST em
/OtherProperties (405), PATCH em /OtherProperties(<Id>) direto (404), e
PATCH/POST em /Deals(<Id>)/OtherProperties (404).

"Responsável pelo Pós-Venda" é diferente dos demais: não é um campo
customizado (Field/OtherProperties), é o Owner nativo do próprio Deal
(campo "Responsável", FieldKey "deal_owner" — confirmado consultando
/Checklists?$expand=Fields, que é a fonte oficial de quais campos o
checklist da etapa exige). Por isso é atualizado com PATCH direto em
/Deals(<Id>), no campo OwnerId — não em /Contacts nem em /OtherProperties,
apesar do HTML da tela sugerir 'Contacts' para esse campo especificamente.

O botão "Avançar para a próxima etapa" também é feito com PATCH direto no
Deal, no campo nativo StageId. A API não expõe uma Action dedicada para isso
(a única Action "Move" do metadata é de anexos, não de Deals) — o campo
StageId aponta para uma linha de /DealsStages, que tem Ordination (posição
no Pipeline) e LastPipelineStage (se é a última etapa). Se o checklist da
etapa atual não estiver completo (campos Required não preenchidos), a API
recusa com 401 e corpo {"value": "There is a pending checklist to be
completed"} — nesse caso o PATCH do StageId não tem efeito nenhum.

O DANFE (PDF da NF) de um Deal não é um OtherProperty do Deal — é um anexo
de um Document (entidade separada, EntityId "document_"), ligado via
Document.DealId. buscar_numero_nf_do_deal() busca esse Document (filtrando
por TemplateId, o "Modelo" = NF) e devolve o valor do campo "Número da NFe"
(FIELD_NUMERO_NFE) — o número de verdade da nota fiscal (ex: "000031727").
NÃO é o Document.DocumentNumber: esse é um identificador interno do Ploomes
(coincide com o nome dos arquivos Danfe_<DocumentNumber>.pdf /
Romaneio_<DocumentNumber>.pdf), mas é o número do pedido, não o da NF-e —
confirmado após o usuário apontar que o assunto do e-mail estava saindo com
o número errado (2026-10-09).
"""

import os
from pathlib import Path
from typing import Optional

import requests
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

BASE_URL = "https://public-api2.ploomes.com"
TOKEN = os.getenv("PLOOMES_TOKEN", "")

FIELD_PREVISAO_ENVIO = 205090
FIELD_PEDIDO_LISTA_CARGA = 190241
FIELD_NUMERO_SERIE_INSERIDO = 209301
FIELD_DATA_ENTREGA = 209749
FIELD_EMAIL_ENVIADO_REVENDA = 209810

# "Link pesquisa de satisfação - Venda" (confirmado via /Fields, contains(Name,'satisfa')).
# Valor em StringValue, formato "https://run2.ploomes.com:4433/cemag/pesquisa/venda/?DealId=<id>&ContactId=<id>".
# Existem campos irmãos para outros fluxos (não usados aqui): 223178 "Garantia PF", 224085 "Garantia PJ".
FIELD_LINK_PESQUISA_SATISFACAO_VENDA = 224086

# StageId da etapa "Entrega" no Pipeline 41629 — checklist dessa etapa exige
# FIELD_DATA_ENTREGA e FIELD_EMAIL_ENVIADO_REVENDA (confirmado consultando
# /Checklists?$expand=Fields do checklist "Entrega", Id 33622).
STAGE_ENTREGA_ID = 185054

# TemplateId dos Documents cujo "Modelo" é NF — existe mais de um (confirmado
# via /DocumentTemplates): 210492 = "NF" (visto no deal 16442350, Document Id
# 1372352, DocumentNumber 103894998), 213964 = "NF - Pós" (visto no deal
# 17060652, Document Id 1475109, DocumentNumber 106176594 — mesma NF do deal
# de origem 17060600, só que com modelo diferente). Manter essa lista
# atualizada se aparecer outro modelo de NF em algum deal futuro.
TEMPLATE_IDS_NF = (210492, 213964)

# FieldId dos campos customizados do Document que guardam os PDFs anexados
# (confirmado via /Fields — mesmos em ambos os TEMPLATE_IDS_NF).
FIELD_PDF_NF = 232083  # "PDF da NF (anexo)" — a DANFE
FIELD_PDF_ROMANEIO = 232084  # "PDF do Romaneio (anexo)"
FIELD_NUMERO_NFE = 232082  # "Número da NFe" — o número de verdade da nota (ex: "000031727")

# Campo de arquivo "Pedido (Anexo)" do Deal (FieldId 208606) — o pedido.pdf.
FIELD_PEDIDO_ANEXO = 208606

# "Código do ERP do Pedido" do DEAL (FieldId 209252, StringValue) — NÃO é
# usado como filtro da automação "Pedido + confirmação" (ver
# FIELD_CODIGO_ERP_PEDIDO_ORDER abaixo); fica só documentado aqui porque
# tem o mesmo nome e já foi tentado como filtro por engano (2026-10-09): o
# campo do Deal vem igual pra todos os pedidos do negócio, então não serve
# pra decidir QUAL pedido específico já tem código no ERP.
FIELD_CODIGO_ERP_PEDIDO = 209252

# "Código do ERP do Pedido" do ORDER (FieldId 236923, guardado em
# IntegerValue) — esse sim é o filtro de verdade: só manda pra contabilidade
# o pedido de venda cujo PRÓPRIO Order tiver essa linha preenchida (ver
# ploomes_api.codigo_erp_do_pedido). Confirmado com um caso real (2026-10-09):
# do mesmo Deal, o Order 4241697 (sem a linha) não devia ter sido mandado,
# só o 4241699 (IntegerValue=106252380).
FIELD_CODIGO_ERP_PEDIDO_ORDER = 236923

# FieldKey de cada campo acima — necessário para criar uma linha nova de
# OtherProperties (quando o Deal ainda não tem uma para aquele FieldId).
FIELD_KEYS = {
    FIELD_PREVISAO_ENVIO: "deal_5A9DFB60-53C1-439E-9A91-D8F124F6EF27",
    FIELD_PEDIDO_LISTA_CARGA: "deal_2DDAC3A7-B7E0-4AA7-9A1E-C482DBF849F8",
    FIELD_NUMERO_SERIE_INSERIDO: "deal_57F514B2-CCF2-4DE5-B288-760DF072301A",
    FIELD_DATA_ENTREGA: "deal_708D8B45-9075-47DF-9CDD-BE5A5214FD2F",
    FIELD_EMAIL_ENVIADO_REVENDA: "deal_8FC21A84-D821-49F6-B630-84BB68B82182",
}

# Todos os campos de valor de uma linha de OtherProperties (DealFieldValueSimpleView).
# O PATCH aninhado precisa vir com todos eles presentes (None nos que não se
# aplicam) — ver nota no topo do arquivo.
_CAMPOS_VALOR = [
    "StringValue", "BigStringValue", "IntegerValue", "DecimalValue", "DateTimeValue", "BoolValue",
    "ObjectValueId", "ObjectValueName", "UserValueId", "UserValueName", "UserValueAvatarUrl",
    "ProductValueId", "ProductValueName", "AttachmentValueId", "AttachmentValueName",
    "ContactValueId", "ContactValueName", "ContactValueTypeId", "ContactValueRegister",
    "CurrencyValueId", "AttachmentItemValueId", "AttachmentItemValueName",
]

# Não é um FieldId de OtherProperties — é o Owner nativo do Deal (Id 1049 na
# entidade Fields, EntityId 2, Key "deal_owner"), guardado aqui só como documentação.
FIELD_RESPONSAVEL_POS_VENDA = 1049

# Usuário padrão para "Responsável pelo Pós-Venda" (Users.Id 121031).
DEFAULT_USER_ID_RESPONSAVEL_POS_VENDA = 121031
DEFAULT_USER_NOME_RESPONSAVEL_POS_VENDA = "Integração - App vendas"

# Endereço que deve entrar em cópia em todo e-mail de NF+Romaneio pro
# cliente, além do Responsável que o Ploomes já preenche por padrão ao
# clicar em "Enviar e-mail" na tela do Deal.
EMAIL_COPIA_PEDIDOS = "vendas.pedidos@cemag.com.br"
EMAIL_COPIA_ADICIONAL = "Sonia@cemag.com.br"
EMAIL_COPIA_VENDAS = "vendas@cemag.com.br"


def _headers() -> dict:
    if not TOKEN:
        caminho_env = BASE_DIR / ".env"
        if not caminho_env.exists():
            raise RuntimeError(
                f"Arquivo .env não encontrado em: {caminho_env}\n"
                "Causa comum: salvou como '.env.txt' sem perceber (o Windows esconde a extensão "
                "por padrão) — confira no Explorer com 'Mostrar extensões de arquivo' ligado, ou "
                "rode 'dir /a' nessa pasta pelo terminal. Copie .env.example para .env e preencha."
            )
        raise RuntimeError(
            f"PLOOMES_TOKEN não configurado em {caminho_env} (arquivo existe, mas a variável "
            "está vazia, ausente, ou com o nome escrito errado — confira linha por linha)."
        )
    return {"User-Key": TOKEN}


def buscar_negocio_derivado(deal_id: int) -> Optional[dict]:
    """Busca o Deal cujo OriginDealId é `deal_id` — o 'negócio derivado' do
    Deal informado (o Deal que se originou dele). Se houver mais de um,
    retorna o mais recente (CreateDate desc). Retorna None se nenhum Deal
    se originou desse."""
    resp = requests.get(
        f"{BASE_URL}/Deals",
        params={"$filter": f"OriginDealId eq {deal_id}", "$orderby": "CreateDate desc"},
        headers=_headers(),
        timeout=30,
    )
    resp.raise_for_status()
    valores = resp.json().get("value", [])
    return valores[0] if valores else None


def buscar_documento_nf_do_deal(deal_id: int) -> Optional[dict]:
    """Busca o Document modelo NF (algum dos TEMPLATE_IDS_NF) vinculado ao
    Deal, com OtherProperties expandido (pra extrair os PDFs anexados via
    outra_propriedade_documento()). Se houver mais de um, retorna sempre o
    mais atual (Date desc). Retorna None se o Deal não tiver nenhum Document
    desses modelos."""
    filtro_templates = " or ".join(f"TemplateId eq {tid}" for tid in TEMPLATE_IDS_NF)
    resp = requests.get(
        f"{BASE_URL}/Documents",
        params={
            "$filter": f"DealId eq {deal_id} and ({filtro_templates})",
            "$expand": "OtherProperties",
            "$orderby": "Date desc",
        },
        headers=_headers(),
        timeout=30,
    )
    resp.raise_for_status()
    valores = resp.json().get("value", [])
    return valores[0] if valores else None


def outra_propriedade_documento(documento: dict, field_id: int) -> Optional[dict]:
    """Localiza, dentro de documento['OtherProperties'], a linha de um FieldId."""
    for prop in documento.get("OtherProperties", []):
        if prop.get("FieldId") == field_id:
            return prop
    return None


def buscar_numero_nf_do_deal(deal_id: int) -> Optional[str]:
    """Busca o "Número da NFe" (FIELD_NUMERO_NFE) do Document modelo NF mais
    atual vinculado ao Deal — o número de verdade da nota fiscal (ex:
    "000031727"). NÃO é o Document.DocumentNumber (esse é o número do
    pedido, usado só no nome dos arquivos Danfe_<...>.pdf/Romaneio_<...>.pdf).
    Retorna None se o Deal não tiver Document NF, ou se o campo estiver vazio."""
    documento = buscar_documento_nf_do_deal(deal_id)
    if documento is None:
        return None
    prop_numero_nfe = outra_propriedade_documento(documento, FIELD_NUMERO_NFE)
    return prop_numero_nfe["StringValue"] if prop_numero_nfe else None


def buscar_produtos_do_pedido(deal_id: int) -> list:
    """Busca os produtos do Order (Pedido/Orçamento) mais recente vinculado
    ao Deal, direto do cadastro do Ploomes — não depende de abrir nem
    parsear a DANFE. $expand=Products no próprio Deal sempre volta vazio (os
    produtos ficam no Order, não no Deal); Deal.LastOrderId aponta pro Order
    mais recente, mas aqui busca-se por DealId + orderby CreateDate desc
    direto em /Orders, mesmo padrão usado em buscar_documento_nf_do_deal(),
    pra não depender desse campo específico. Cada item da lista retornada
    tem ProductId, ProductCode (código completo, sem o corte que a largura
    da coluna impõe na DANFE), ProductName, Quantity, UnitPrice e Total.
    Lista vazia se o Deal não tiver nenhum Order."""
    resp = requests.get(
        f"{BASE_URL}/Orders",
        params={
            "$filter": f"DealId eq {deal_id}",
            "$expand": "Products",
            "$orderby": "CreateDate desc",
        },
        headers=_headers(),
        timeout=30,
    )
    resp.raise_for_status()
    valores = resp.json().get("value", [])
    return valores[0]["Products"] if valores else []


def buscar_anexo(attachment_id: int) -> Optional[dict]:
    """Busca metadados de um Attachment pelo Id (FileName, Url, ContentType,
    ContentLength). O `Url` aponta direto pro blob storage do Ploomes —
    confirmado acessível sem token/autenticação adicional."""
    resp = requests.get(
        f"{BASE_URL}/Attachments",
        params={"$filter": f"Id eq {attachment_id}"},
        headers=_headers(),
        timeout=30,
    )
    resp.raise_for_status()
    valores = resp.json().get("value", [])
    return valores[0] if valores else None


def baixar_anexo(attachment_id: int, pasta_destino: Path, nome_arquivo: Optional[str] = None) -> Path:
    """Baixa o arquivo de um Attachment e salva em pasta_destino/<nome_arquivo>
    (ou o FileName original do Ploomes, se nome_arquivo não for informado).
    Retorna o caminho do arquivo salvo."""
    anexo = buscar_anexo(attachment_id)
    if anexo is None:
        raise RuntimeError(f"Attachment {attachment_id} não encontrado.")
    pasta_destino.mkdir(parents=True, exist_ok=True)
    caminho = pasta_destino / (nome_arquivo or anexo["FileName"])
    resp = requests.get(anexo["Url"], timeout=60)
    resp.raise_for_status()
    caminho.write_bytes(resp.content)
    return caminho


def baixar_danfe_e_romaneio(deal_id: int, pasta_destino: Path) -> Optional[dict]:
    """Baixa o PDF da DANFE e do Romaneio da NF mais atual do Deal, salvando
    em pasta_destino. Retorna {"numero_nf", "danfe", "romaneio"} (caminhos
    None nos que não tiverem anexo) ou None se o Deal não tiver Document NF."""
    documento = buscar_documento_nf_do_deal(deal_id)
    if documento is None:
        return None

    prop_danfe = outra_propriedade_documento(documento, FIELD_PDF_NF)
    prop_romaneio = outra_propriedade_documento(documento, FIELD_PDF_ROMANEIO)
    prop_numero_nfe = outra_propriedade_documento(documento, FIELD_NUMERO_NFE)

    danfe_id = prop_danfe["AttachmentValueId"] if prop_danfe else None
    romaneio_id = prop_romaneio["AttachmentValueId"] if prop_romaneio else None

    return {
        "numero_nf": prop_numero_nfe["StringValue"] if prop_numero_nfe else None,
        "danfe": baixar_anexo(danfe_id, pasta_destino) if danfe_id else None,
        "romaneio": baixar_anexo(romaneio_id, pasta_destino) if romaneio_id else None,
    }


def baixar_anexo_do_campo(deal_id: int, field_id: int, pasta_destino: Path, nome_arquivo: str) -> Optional[Path]:
    """Baixa o anexo guardado num campo de arquivo (tipo Attachment) do Deal,
    salvando como pasta_destino/nome_arquivo. Retorna None se o Deal não existir
    ou o campo estiver vazio."""
    deal = buscar_deal(deal_id)
    if deal is None:
        return None
    prop = outra_propriedade(deal, field_id)
    if not prop or not prop.get("AttachmentValueId"):
        return None
    return baixar_anexo(prop["AttachmentValueId"], pasta_destino, nome_arquivo)


# Automação "Pedido + confirmação" (pedido_confirmacao.py): a proposta e o
# pedido de venda NÃO ficam em campo de arquivo do Deal — são PDFs gerados
# por template em duas entidades próprias do Ploomes:
#   - Quotes (a Proposta) — filtra por DealId, usa o campo DocumentUrl.
#   - Orders (o Pedido de venda) — mesma coisa, TemplateId 216826 "Pedido de
#     venda - Pós" nos casos vistos (confirmado no Deal 17140872/Order 4241698).
# Os dois ficam no Deal de ORIGEM (OriginDealId), não no Deal derivado que o
# usuário digita na interface (confirmado 2026-10-09) — por isso
# buscar_negocio_de_origem() resolve essa cadeia primeiro.
#
# O link do aceite que o cliente deu na proposta é montado com o campo `Key`
# da Quote: "https://documents.ploomes.com/?k=<Key>&entity=quote" — formato
# confirmado pelo usuário com um link real do Ploomes (2026-10-09). O mesmo
# padrão deve valer para o Order com entity=order, mas isso ainda não foi
# confirmado na tela do Ploomes.
URL_DOCUMENTO_PUBLICO = "https://documents.ploomes.com/?k={key}&entity={entidade}"


def buscar_negocio_de_origem(deal_id: int) -> Optional[dict]:
    """Segue deal['OriginDealId'] e devolve o Deal de origem (onde ficam a
    Proposta e o Pedido de venda). Se o Deal não tiver origem (já é ele
    mesmo o de origem), devolve o próprio Deal. Retorna None se `deal_id`
    não existir."""
    deal = buscar_deal(deal_id)
    if deal is None:
        return None
    if not deal.get("OriginDealId"):
        return deal
    return buscar_deal(deal["OriginDealId"]) or deal


def buscar_proposta_do_deal(deal_id: int) -> Optional[dict]:
    """Busca a Quote (Proposta) mais atual vinculada ao Deal. Retorna o
    registro completo (Id, Key, DocumentUrl, ExternallyAccepted, ...) ou
    None se o Deal não tiver nenhuma."""
    resp = requests.get(
        f"{BASE_URL}/Quotes",
        params={"$filter": f"DealId eq {deal_id}", "$orderby": "Date desc"},
        headers=_headers(),
        timeout=30,
    )
    resp.raise_for_status()
    valores = resp.json().get("value", [])
    return valores[0] if valores else None


def buscar_pedidos_de_venda_do_deal(deal_id: int) -> list:
    """Busca TODOS os Orders (Pedido de venda) vinculados ao Deal, com
    OtherProperties expandido — um negócio pode ter mais de um pedido de
    venda (ex: um por carreta/carga desmembrada), e nem todo Order tem o
    "Código do ERP do Pedido" preenchido (ver FIELD_CODIGO_ERP_PEDIDO_ORDER).
    Cada item tem o registro completo (Id, OrderNumber, Key, DocumentUrl,
    TemplateId, OtherProperties, ...). Lista vazia se o Deal não tiver
    nenhum."""
    resp = requests.get(
        f"{BASE_URL}/Orders",
        params={"$filter": f"DealId eq {deal_id}", "$expand": "OtherProperties", "$orderby": "OrderNumber"},
        headers=_headers(),
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json().get("value", [])


def codigo_erp_do_pedido(pedido: dict) -> Optional[int]:
    """Lê o "Código do ERP do Pedido" DO PRÓPRIO ORDER (FieldId 236923,
    guardado em IntegerValue — NÃO StringValue, confirmado 2026-10-09 depois
    que o campo do Deal (209252) deixou passar um pedido sem código: o Order
    4241697 não tinha a linha; o 4241699 tinha, com IntegerValue=106252380).
    Retorna None se o Order não tiver essa linha preenchida — é esse o
    filtro de verdade pra saber se aquele pedido específico já está
    sincronizado com o ERP e vale pra mandar pra contabilidade."""
    prop = outra_propriedade(pedido, FIELD_CODIGO_ERP_PEDIDO_ORDER)
    return prop["IntegerValue"] if prop else None


def montar_link_documento_publico(registro: dict, entidade: str) -> Optional[str]:
    """Monta o link público de visualização/aceite de uma Quote ou Order
    (entidade="quote" ou "order") a partir do seu campo Key. None se não
    tiver Key."""
    chave = registro.get("Key")
    return URL_DOCUMENTO_PUBLICO.format(key=chave, entidade=entidade) if chave else None


def baixar_arquivo_de_url(url: str, pasta_destino: Path, nome_arquivo: str) -> Path:
    """Baixa um arquivo de uma URL direta (ex: Quotes/Orders.DocumentUrl, que
    já aponta pro blob storage do Ploomes sem precisar passar pela entidade
    Attachments) e salva em pasta_destino/nome_arquivo."""
    pasta_destino.mkdir(parents=True, exist_ok=True)
    caminho = pasta_destino / nome_arquivo
    resp = requests.get(url, timeout=60)
    resp.raise_for_status()
    caminho.write_bytes(resp.content)
    return caminho


def buscar_email_responsavel_deal(deal_id: int) -> Optional[dict]:
    """Busca o Responsável (Owner nativo) do Deal e resolve seu e-mail em
    /Users — o destinatário que o Ploomes já pré-preenche ao clicar em
    "Enviar e-mail" na tela do Deal. Retorna {"Id", "Name", "Email"} ou None
    se o Deal não existir ou não tiver Owner."""
    deal = buscar_deal(deal_id)
    if deal is None or not deal.get("OwnerId"):
        return None
    resp = requests.get(
        f"{BASE_URL}/Users",
        params={"$filter": f"Id eq {deal['OwnerId']}", "$select": "Id,Name,Email"},
        headers=_headers(),
        timeout=30,
    )
    resp.raise_for_status()
    valores = resp.json().get("value", [])
    return valores[0] if valores else None


def buscar_contato_deal(deal_id: int) -> Optional[dict]:
    """Busca o Contato (Cliente) vinculado ao Deal — o destinatário real do
    e-mail de NF+Romaneio. Retorna {"Id", "Name", "Email"} ou None se o Deal
    não existir ou não tiver Contato."""
    deal = buscar_deal(deal_id)
    if deal is None or not deal.get("ContactId"):
        return None
    resp = requests.get(
        f"{BASE_URL}/Contacts",
        params={"$filter": f"Id eq {deal['ContactId']}", "$select": "Id,Name,Email"},
        headers=_headers(),
        timeout=30,
    )
    resp.raise_for_status()
    valores = resp.json().get("value", [])
    return valores[0] if valores else None


def buscar_deal(deal_id: int) -> Optional[dict]:
    """Busca um Deal pelo Id, com OtherProperties expandido. Retorna None se não existir."""
    resp = requests.get(
        f"{BASE_URL}/Deals",
        params={"$filter": f"Id eq {deal_id}", "$expand": "OtherProperties"},
        headers=_headers(),
        timeout=30,
    )
    resp.raise_for_status()
    valores = resp.json().get("value", [])
    return valores[0] if valores else None


def buscar_link_pesquisa_satisfacao_venda(deal_id: int) -> Optional[str]:
    """Busca o valor do campo "Link pesquisa de satisfação - Venda" do Deal.
    Retorna None se o Deal não existir ou não tiver essa linha em OtherProperties."""
    deal = buscar_deal(deal_id)
    if deal is None:
        return None
    prop = outra_propriedade(deal, FIELD_LINK_PESQUISA_SATISFACAO_VENDA)
    return prop["StringValue"] if prop else None


def outra_propriedade(deal: dict, field_id: int) -> Optional[dict]:
    """Localiza, dentro de deal['OtherProperties'], a linha (com seu próprio Id) de um FieldId."""
    for prop in deal.get("OtherProperties", []):
        if prop.get("FieldId") == field_id:
            return prop
    return None


def upsert_propriedade(deal: dict, field_id: int, **valores) -> None:
    """Cria ou atualiza a linha do campo, via PATCH aninhado no Deal.

    Monta o objeto da linha completo (todos os _CAMPOS_VALOR, com None nos
    que não se aplicam) — um PATCH parcial é aceito (200) mas ignorado pelo
    servidor sem gravar nada. Se a linha já existir, inclui o Id para
    atualizar em vez de criar uma duplicata.
    """
    prop = outra_propriedade(deal, field_id)
    linha = {chave: None for chave in _CAMPOS_VALOR}
    linha.update(valores)
    if prop is not None:
        linha["Id"] = prop["Id"]
        linha["FieldId"] = prop["FieldId"]
        linha["FieldKey"] = prop["FieldKey"]
        linha["DealId"] = prop["DealId"]
    else:
        linha["FieldId"] = field_id
        linha["FieldKey"] = FIELD_KEYS[field_id]
        linha["DealId"] = deal["Id"]

    resp = requests.patch(
        f"{BASE_URL}/Deals({deal['Id']})",
        json={"OtherProperties": [linha]},
        headers=_headers(),
        timeout=30,
    )
    resp.raise_for_status()


def buscar_usuarios(nome_parcial: str) -> list:
    """Busca usuários do Ploomes cujo nome contenha o texto informado."""
    resp = requests.get(
        f"{BASE_URL}/Users",
        params={"$filter": f"contains(Name,'{nome_parcial}')", "$select": "Id,Name,Email"},
        headers=_headers(),
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json().get("value", [])


def atualizar_responsavel_deal(deal_id: int, user_id: int) -> None:
    """PATCH no Deal, define o Owner nativo ("Responsável" / "Responsável pelo Pós-Venda")."""
    resp = requests.patch(
        f"{BASE_URL}/Deals({deal_id})",
        json={"OwnerId": user_id},
        headers=_headers(),
        timeout=30,
    )
    resp.raise_for_status()


def buscar_etapas_pipeline(pipeline_id: int) -> list:
    """Lista as etapas (DealsStages) de um Pipeline, ordenadas por Ordination."""
    resp = requests.get(
        f"{BASE_URL}/DealsStages",
        params={"$filter": f"PipelineId eq {pipeline_id}"},
        headers=_headers(),
        timeout=30,
    )
    resp.raise_for_status()
    etapas = resp.json().get("value", [])
    return sorted(etapas, key=lambda e: e["Ordination"])


def avancar_etapa(deal_id: int, nova_stage_id: int) -> None:
    """PATCH no Deal, move para outra etapa do Pipeline (campo nativo StageId)."""
    resp = requests.patch(
        f"{BASE_URL}/Deals({deal_id})",
        json={"StageId": nova_stage_id},
        headers=_headers(),
        timeout=30,
    )
    resp.raise_for_status()
