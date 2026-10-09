"""
Interface Tkinter pro fluxo completo de NF+Romaneio. Duas abas (pedido do
usuário 2026-10-01):

  - "Modo real" (abre selecionada por padrão) — só o Id do documento
    derivado + a data da planilha de carga, sem checkbox nenhum: roda as 7
    etapas completas, incluindo o envio do e-mail DE VERDADE pro cliente.
    Pensada pro uso normal, dia a dia.
  - "Modo teste" — Id + data + um checkbox por etapa, pra validar cada
    pedaço do fluxo isoladamente (ex: só conferir o catálogo de um
    produto, sem mexer no Ploomes nem mandar e-mail). Continua exigindo os
    dois checkboxes de e-mail marcados pra enviar de verdade pro cliente —
    por padrão fica tudo em modo de teste (manda só pro e-mail interno).

As duas abas usam o Id do documento derivado (o próprio Deal já derivado,
ex: 15372554 — já tem OriginDealId apontando pro negócio original, não
precisa mais resolver isso aqui) e a data da planilha de carga (DD/MM/AAAA,
entra na montagem do link do checklist, ver etapa 6/7 abaixo) — só um
documento por vez em cada execução. processar_um_documento() roda as
etapas marcadas (fixas em "Modo real", nas checkboxes em "Modo teste"),
cada uma independente das outras:

  1. Preencher campos do checklist e avançar etapas do funil
     (main.executar_com_padroes).
  2. Trazer os documentos NF + Romaneio da NF mais atual do Deal
     (ploomes_api.baixar_danfe_e_romaneio), salvos em downloads/<Id>/.
  3. Trazer os códigos dos produtos direto do cadastro do Ploomes
     (ploomes_api.buscar_produtos_do_pedido — Order mais recente vinculado
     ao Deal, campo ProductCode).
  4. Buscar o catálogo de peças (PDF) de cada produto do pedido
     (catalogo_pecas.buscar_catalogo) — casa o ProductCode do Ploomes com o
     nome de arquivo em "CAT. PEÇAS/" (que só tem o modelo base, ex:
     "FTC4300R.pdf", sem os sufixos de variante/versão/ano). Reaproveita os
     produtos da etapa 3 se ela já tiver rodado nesta execução; senão busca
     no Ploomes na hora, do mesmo jeito que a etapa 3.
  5. Buscar o manual de montagem (PDF) de cada produto do pedido
     (manuais.buscar_manual) — os manuais em "MANUAIS/" agrupam por família +
     número de eixos (ex: "Manual - CBHM 2 EIXOS.pdf"), não por modelo exato
     como o catálogo da etapa 4; ver regras completas no docstring de
     manuais.py. Reaproveita os produtos da etapa 3 se ela já tiver rodado
     nesta execução; senão busca no Ploomes na hora.
  6. Simular o envio do e-mail pro cliente (main.montar_simulacao_email) —
     só MOSTRA no log como o e-mail seria (destinatário, cc, assunto, corpo,
     anexos), NÃO envia nada de verdade. Essa etapa (e a 7) são
     AUTOSSUFICIENTES: buscam DANFE/Romaneio/produtos/catálogo/manual na
     hora se as etapas 2-5 não tiverem rodado nesta execução — não dependem
     delas estarem marcadas. Todo anexo passa antes por
     pdf_compressor.comprimir_se_necessario() — os manuais chegam a 20-27MB
     brutos, o que sozinho já estoura o limite de anexo do Gmail (25MB por
     mensagem); PDFs de até 3MB não são tocados, maiores que isso são
     recomprimidos via Ghostscript (preset /ebook) e cacheados em
     pdf_comprimidos/. O link do checklist da carga (main.
     montar_link_checklist_carga) é montado a partir da data de carga
     informada + o Title do Deal (não é um campo do Ploomes — não existe lá,
     confirmado 2026-10-01; é só uma URL montada). Se faltar DANFE,
     Romaneio, o catálogo/manual de algum produto, OU a data de carga (logo,
     o link do checklist), a simulação MOSTRA um aviso listando o que falta
     — pedido explícito do usuário (2026-10-01): "se não encontrar alguma
     coisa ... não deverá enviar".
  7. Enviar esse mesmo e-mail via SMTP (email_sender.enviar_email) — envio
     real pela API do Ploomes está bloqueado (POST /Emails retorna 401,
     falta permissão do módulo de E-mails pro usuário do token, ver
     [[project_nf_romaneio_ploomes]]), então isso usa SMTP direto com as
     credenciais EMAIL_* do .env. Por padrão roda em modo_teste=True: o
     assunto/corpo/anexos saem idênticos ao que iria pro cliente, mas o
     único destinatário de verdade é email_sender.EMAIL_TESTE_DESTINATARIO
     — o destinatário/cc reais do cliente ficam só registrados no prefixo
     do assunto, pra dar pra conferir sem nenhum risco de mandar pra fora.
     O checkbox extra "Enviar pro e-mail REAL do cliente" (desmarcado por
     padrão, pedido do usuário 2026-10-01) troca pra modo_teste=False —
     manda pro destinatário/cc DE VERDADE, sem como desfazer; por isso exige
     o checkbox de envio junto E tem um aviso extra no diálogo de
     confirmação. Reaproveita a simulação da etapa 6 se ela já tiver rodado
     nesta execução. SE FALTAR QUALQUER COISA (mesma lista da etapa 6), o
     ENVIO É BLOQUEADO — não manda nada, só loga o que está faltando (vale
     nos dois modos).

O Innovaro (innovaro.py) NÃO é mais acionado aqui — o Romaneio já vem
direto da API do Ploomes (mesmo PDF, sem precisar abrir o ERP pra gerar o
relatório). O innovaro.py continua no projeto como script standalone, só
não faz mais parte deste fluxo.

Roda tudo num thread separado (Playwright + chamadas de API bloqueiam) para
não travar a janela; o log de progresso é atualizado na janela via uma
fila (queue.Queue), lida periodicamente pelo thread principal do Tkinter
(widgets não são thread-safe para escrita direta de outro thread).
"""

import queue
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import messagebox, scrolledtext, ttk

from catalogo_pecas import buscar_catalogo
from email_sender import EMAIL_TESTE_DESTINATARIO, enviar_email
from gerenciar_arquivos import JanelaGerenciarArquivos
from main import executar_com_padroes, montar_link_checklist_carga, montar_simulacao_email
from manuais import buscar_manual
from pdf_compressor import comprimir_se_necessario
from pedido_confirmacao import EMAIL_DESTINATARIOS_REAIS, baixar_pedido_e_confirmacao, montar_email_contabilidade
from termo_garantia import ARQUIVO_TERMO
from ploomes_api import (
    baixar_danfe_e_romaneio,
    buscar_deal,
    buscar_numero_nf_do_deal,
    buscar_produtos_do_pedido,
)

BASE_DIR = Path(__file__).resolve().parent
FIM_DO_LOG = object()  # sentinela: sinaliza pro thread principal que terminou


def processar_um_documento(deal_id_derivado: int, data_carga_iso: str | None, opcoes: dict, log) -> bool:
    """Roda o fluxo pra um documento derivado. `data_carga_iso` (formato
    YYYY-MM-DD) vem do campo "Data da planilha de carga" da interface — se
    None, o link do checklist não pode ser montado e o envio do e-mail
    (etapa 7) fica bloqueado. Retorna True se concluiu (mesmo que alguma
    etapa tenha sido pulada por opção do usuário), False se não deu pra
    concluir (documento não encontrado, ou a etapa 1 não conseguiu avançar
    o Deal)."""
    log(f"Buscando documento derivado {deal_id_derivado}...")
    deal = buscar_deal(deal_id_derivado)
    if deal is None:
        log(f"Documento derivado {deal_id_derivado} não encontrado.")
        return False
    log(f"Documento derivado encontrado: {deal['Id']} — {deal.get('Title', '(sem título)')}")

    if opcoes["preencher_e_avancar"]:
        log("--- Etapa 1: preenchendo campos e avançando etapas do funil ---")
        deal = executar_com_padroes(deal["Id"], log=log)
        if deal is None:
            log(f"Etapa 1 não conseguiu concluir para o documento {deal_id_derivado}.")
            return False
    else:
        log("--- Etapa 1 (preencher campos / avançar funil) desmarcada — pulando ---")

    resultado_docs = None

    def docs_do_pedido():
        nonlocal resultado_docs
        if resultado_docs is None:
            pasta_destino = BASE_DIR / "downloads" / str(deal["Id"])
            resultado_docs = baixar_danfe_e_romaneio(deal["Id"], pasta_destino)
        return resultado_docs

    if opcoes["trazer_documentos"]:
        log("--- Etapa 2: buscando e baixando DANFE + Romaneio ---")
        resultado_docs = docs_do_pedido()
        if resultado_docs is None:
            log("Nenhum Document modelo NF encontrado para este Deal.")
        else:
            numero_nf = resultado_docs["numero_nf"]
            log(f"NF encontrada: {numero_nf}.")
            log(
                f"  DANFE salva em: {resultado_docs['danfe']}"
                if resultado_docs["danfe"]
                else "  DANFE não anexada nesse Document."
            )
            log(
                f"  Romaneio salvo em: {resultado_docs['romaneio']}"
                if resultado_docs["romaneio"]
                else "  Romaneio não anexado nesse Document."
            )
    else:
        log("--- Etapa 2 (trazer DANFE + Romaneio) desmarcada — pulando ---")

    produtos_cache = None  # evita rebuscar no Ploomes se as etapas 3 e 4 rodarem juntas

    def produtos_do_pedido() -> list:
        nonlocal produtos_cache
        if produtos_cache is None:
            produtos_cache = buscar_produtos_do_pedido(deal["Id"])
        return produtos_cache

    if opcoes["trazer_nomes_produtos"]:
        log("--- Etapa 3: trazendo os códigos dos produtos direto do Ploomes ---")
        produtos = produtos_do_pedido()
        if not produtos:
            log("Nenhum produto encontrado no Order deste Deal.")
        else:
            for produto in produtos:
                log(f"  {produto['ProductCode']}")
    else:
        log("--- Etapa 3 (trazer nomes dos produtos) desmarcada — pulando ---")

    if opcoes["buscar_catalogo"]:
        log("--- Etapa 4: buscando o catálogo de peças de cada produto ---")
        produtos = produtos_do_pedido()
        if not produtos:
            log("Nenhum produto encontrado no Order deste Deal.")
        else:
            for produto in produtos:
                codigo = produto["ProductCode"]
                candidatos = buscar_catalogo(codigo, produto.get("ProductName", ""))
                if len(candidatos) == 1:
                    log(f"  {codigo} -> {candidatos[0].arquivo}")
                elif not candidatos:
                    log(f"  {codigo} -> nenhum catálogo encontrado")
                else:
                    nomes = ", ".join(c.modelo for c in candidatos)
                    log(f"  {codigo} -> AMBÍGUO entre: {nomes}")
    else:
        log("--- Etapa 4 (buscar catálogo de peças) desmarcada — pulando ---")

    if opcoes["buscar_manual"]:
        log("--- Etapa 5: buscando o manual de montagem de cada produto ---")
        produtos = produtos_do_pedido()
        if not produtos:
            log("Nenhum produto encontrado no Order deste Deal.")
        else:
            for produto in produtos:
                codigo = produto["ProductCode"]
                manual = buscar_manual(codigo)
                if manual is None:
                    log(f"  {codigo} -> nenhum manual encontrado")
                else:
                    log(f"  {codigo} -> {manual.arquivo}")
    else:
        log("--- Etapa 5 (buscar manual de montagem) desmarcada — pulando ---")

    def catalogos_do_pedido() -> tuple:
        """PDFs de catálogo dos produtos do pedido — só entra o catálogo de
        um produto quando a busca deu exatamente 1 candidato (ambíguo ou não
        encontrado vira um item em `problemas`, não dá pra adivinhar qual
        anexar). Um mesmo catálogo entra só UMA vez mesmo que o pedido tenha
        várias linhas do mesmo modelo (comum: pedidos reais com 2-5
        carretas idênticas no mesmo Order) — sem isso o mesmo PDF ia pro
        anexo uma vez por linha, multiplicando à toa o tamanho do e-mail e
        o tempo de envio. Retorna (arquivos, problemas)."""
        vistos = set()
        arquivos = []
        problemas = []
        for produto in produtos_do_pedido():
            candidatos = buscar_catalogo(produto["ProductCode"], produto.get("ProductName", ""))
            if len(candidatos) == 1:
                if candidatos[0].arquivo.exists():
                    if candidatos[0].arquivo not in vistos:
                        vistos.add(candidatos[0].arquivo)
                        arquivos.append(candidatos[0].arquivo)
                else:
                    problemas.append(f"catálogo do produto '{produto['ProductCode']}' não existe no disco")
            else:
                motivo = "ambíguo" if candidatos else "não encontrado"
                problemas.append(f"catálogo do produto '{produto['ProductCode']}' {motivo}")
        return arquivos, problemas

    def manuais_do_pedido() -> tuple:
        """PDFs de manual dos produtos do pedido — só entra quando buscar_manual()
        de fato achou um manual mapeado pra aquele código (senão vira um
        item em `problemas`). Deduplicado pelo mesmo motivo de
        catalogos_do_pedido() (linhas repetidas do mesmo modelo no pedido).
        Retorna (arquivos, problemas)."""
        vistos = set()
        arquivos = []
        problemas = []
        for produto in produtos_do_pedido():
            manual = buscar_manual(produto["ProductCode"])
            if manual is None:
                problemas.append(f"manual do produto '{produto['ProductCode']}' não encontrado")
            elif not manual.arquivo.exists():
                problemas.append(f"manual do produto '{produto['ProductCode']}' não existe no disco")
            elif manual.arquivo not in vistos:
                vistos.add(manual.arquivo)
                arquivos.append(manual.arquivo)
        return arquivos, problemas

    simulacao_cache = None  # evita remontar a simulação se as etapas 6 e 7 rodarem juntas

    def montar_simulacao() -> dict:
        nonlocal simulacao_cache
        if simulacao_cache is None:
            problemas = []

            docs = docs_do_pedido()
            numero_nf = docs["numero_nf"] if docs else buscar_numero_nf_do_deal(deal["Id"])
            danfe = docs.get("danfe") if docs else None
            romaneio = docs.get("romaneio") if docs else None
            if not danfe:
                problemas.append("DANFE não encontrada para este Deal")
            if not romaneio:
                problemas.append("Romaneio não encontrado para este Deal")
            anexos = [p for p in (danfe, romaneio) if p]

            arquivos_catalogo, problemas_catalogo = catalogos_do_pedido()
            anexos += arquivos_catalogo
            problemas += problemas_catalogo

            arquivos_manual, problemas_manual = manuais_do_pedido()
            anexos += arquivos_manual
            problemas += problemas_manual

            if ARQUIVO_TERMO.exists():
                anexos.append(ARQUIVO_TERMO)
            else:
                problemas.append(f"termo de garantia não encontrado em {ARQUIVO_TERMO}")

            anexos = [comprimir_se_necessario(a) for a in anexos]

            if data_carga_iso:
                link_checklist = montar_link_checklist_carga(data_carga_iso, deal.get("Title", ""))
            else:
                link_checklist = "(checklist não gerado — falta a data da planilha de carga)"
                problemas.append("data da planilha de carga não informada (link do checklist não pode ser gerado)")

            simulacao_cache = montar_simulacao_email(deal["Id"], numero_nf, anexos, link_checklist)
            simulacao_cache["problemas"] = problemas
        return simulacao_cache

    if opcoes["simular_email"]:
        log("--- Etapa 6: simulando e-mail para o cliente (NÃO envia de verdade) ---")
        simulacao = montar_simulacao()
        log(f"  Para: {simulacao['para']}")
        log(f"  Cc: {', '.join(simulacao['cc']) if simulacao['cc'] else '(nenhum)'}")
        log(f"  Assunto: {simulacao['assunto']}")
        log("  Corpo:")
        for linha in simulacao["corpo"].splitlines():
            log(f"    {linha}")
        if simulacao["anexos"]:
            log(f"  Anexos: {', '.join(str(a) for a in simulacao['anexos'])}")
        else:
            log("  Anexos: (nenhum — marque também a etapa 2 pra simular com os PDFs de verdade)")
        if simulacao["problemas"]:
            log("  AVISO — faltando (o envio de verdade, etapa 7, seria BLOQUEADO):")
            for problema in simulacao["problemas"]:
                log(f"    - {problema}")
    else:
        log("--- Etapa 6 (simular e-mail) desmarcada — pulando ---")

    if opcoes["enviar_email_teste"]:
        envio_real = opcoes.get("enviar_email_real", False)
        if envio_real:
            log("--- Etapa 7: ENVIANDO E-MAIL DE VERDADE PRO CLIENTE (não é teste) ---")
        else:
            log("--- Etapa 7: enviando e-mail de TESTE via SMTP (NÃO vai pro cliente) ---")
        simulacao = montar_simulacao()
        if simulacao["problemas"]:
            log("  ENVIO BLOQUEADO — faltando:")
            for problema in simulacao["problemas"]:
                log(f"    - {problema}")
        else:
            try:
                enviar_email(
                    para=simulacao["para"],
                    cc=simulacao["cc"],
                    assunto=simulacao["assunto"],
                    corpo=simulacao["corpo"],
                    anexos=simulacao["anexos"],
                    modo_teste=not envio_real,
                )
                if envio_real:
                    cc_fmt = ", ".join(simulacao["cc"]) if simulacao["cc"] else "(nenhum)"
                    log(f"  E-mail enviado DE VERDADE para {simulacao['para']} (cc: {cc_fmt}).")
                else:
                    log(f"  E-mail de teste enviado para {EMAIL_TESTE_DESTINATARIO}.")
                    log(f"  (destinatário/cc reais ficaram só no prefixo do assunto: {simulacao['para']} / cc: {', '.join(simulacao['cc']) if simulacao['cc'] else '(nenhum)'})")
            except Exception as erro:
                log(f"  ERRO ao enviar e-mail: {erro}")
    else:
        log("--- Etapa 7 (enviar e-mail via SMTP) desmarcada — pulando ---")

    return True


def rodar_um_documento(deal_id_derivado: int, data_carga_iso: str | None, opcoes: dict, fila: queue.Queue) -> None:
    """Roda processar_um_documento() pra um único Id — a interface só aceita
    um de cada vez (desde que a data da planilha de carga virou obrigatória
    pra montar o link do checklist, não faz mais sentido processar vários
    Deals na mesma leva com uma única data)."""
    log = fila.put
    try:
        sucesso = processar_um_documento(deal_id_derivado, data_carga_iso, opcoes, log)
        log(f"--- {'SUCESSO' if sucesso else 'FALHOU'} ---")
    except Exception as erro:
        log(f"ERRO: {erro}")
    finally:
        fila.put(FIM_DO_LOG)


def rodar_pedido_confirmacao(deal_id: int, destinatarios: list, fila: queue.Queue) -> None:
    """Roda baixar_pedido_e_confirmacao() pra um Deal e, se `destinatarios`
    não for vazio, monta e manda o e-mail com o que foi baixado pra essa
    lista (primeiro = "para", resto = "cc") — seja o e-mail de teste
    digitado pelo usuário, seja pedido_confirmacao.EMAIL_DESTINATARIOS_REAIS
    no envio definitivo. Log indo pra fila da interface (mesmo padrão de
    rodar_um_documento())."""
    log = fila.put
    try:
        baixar_pedido_e_confirmacao(deal_id, log=log)
        if destinatarios:
            email = montar_email_contabilidade(deal_id, destinatarios)
            if not email["anexos"]:
                log("--- ENVIO BLOQUEADO: nenhum anexo foi baixado pra esse Deal ---")
            else:
                destinatarios_fmt = ", ".join([email["para"], *email["cc"]])
                log(f"--- enviando e-mail via SMTP pra {destinatarios_fmt} ---")
                enviar_email(
                    para=email["para"],
                    cc=email["cc"],
                    assunto=email["assunto"],
                    corpo=email["corpo"],
                    anexos=email["anexos"],
                    modo_teste=False,
                )
                log(f"  E-mail enviado para {destinatarios_fmt}.")
        log("--- FIM ---")
    except Exception as erro:
        log(f"ERRO: {erro}")
    finally:
        fila.put(FIM_DO_LOG)


class Interface:
    def __init__(self, root: tk.Tk):
        self.root = root
        root.title("NF_romaneio")
        self.fila: queue.Queue = queue.Queue()
        self.botoes_execucao: list = []  # desabilitados/reabilitados juntos — só 1 execução por vez

        quadro = tk.Frame(root, padx=10, pady=10)
        quadro.pack(fill="both", expand=True)

        topo = tk.Frame(quadro)
        topo.pack(fill="x")
        tk.Button(
            topo, text="Gerenciar catálogo e manuais...", command=self.ao_clicar_gerenciar_arquivos
        ).pack(side="right")

        self.notebook = ttk.Notebook(quadro)
        self.notebook.pack(fill="x", pady=(8, 0))

        aba_real = tk.Frame(self.notebook, padx=10, pady=10)
        aba_teste = tk.Frame(self.notebook, padx=10, pady=10)
        aba_pedido = tk.Frame(self.notebook, padx=10, pady=10)
        self.notebook.add(aba_real, text="Modo real")
        self.notebook.add(aba_teste, text="Modo teste")
        self.notebook.add(aba_pedido, text="Pedido + confirmação")
        self.notebook.select(aba_real)  # aba "Modo real" é a que abre por padrão

        self._montar_aba_real(aba_real)
        self._montar_aba_teste(aba_teste)
        self._montar_aba_pedido(aba_pedido)

        self.log = scrolledtext.ScrolledText(quadro, width=90, height=22, state="disabled")
        self.log.pack(fill="both", expand=True, pady=(10, 0))

        self.campo_deal_id_real.focus()
        self.root.bind("<Return>", lambda _evento: self._ao_pressionar_enter())

    def _ao_pressionar_enter(self) -> None:
        indice = self.notebook.index(self.notebook.select())
        if indice == 0:
            self.ao_clicar_executar_real()
        elif indice == 1:
            self.ao_clicar_executar_teste()
        else:
            self.ao_clicar_executar_pedido()

    # ------------------------------------------------------------------
    # Aba "Modo real" — só Id + data; roda as 7 etapas completas, incluindo
    # o envio de e-mail DE VERDADE pro cliente. Sem checkbox, sem meio-termo
    # (pedido do usuário 2026-10-01) — pra isso é a aba "Modo teste".
    # ------------------------------------------------------------------

    def _montar_aba_real(self, aba: tk.Frame) -> None:
        tk.Label(aba, text="Id do documento derivado:").grid(row=0, column=0, sticky="w")
        self.campo_deal_id_real = tk.Entry(aba, width=20)
        self.campo_deal_id_real.grid(row=0, column=1, sticky="w", padx=(5, 0))

        tk.Label(aba, text="Data da planilha de carga (DD/MM/AAAA):").grid(
            row=1, column=0, sticky="w", pady=(4, 0)
        )
        self.campo_data_carga_real = tk.Entry(aba, width=20)
        self.campo_data_carga_real.grid(row=1, column=1, sticky="w", padx=(5, 0), pady=(4, 0))

        self.botao_executar_real = tk.Button(
            aba, text="Executar (envio real)", command=self.ao_clicar_executar_real
        )
        self.botao_executar_real.grid(row=0, column=2, rowspan=2, padx=(10, 0))
        self.botoes_execucao.append(self.botao_executar_real)

        tk.Label(
            aba,
            text=(
                "⚠ Roda o fluxo completo (preenche/avança o Deal no Ploomes, busca DANFE/Romaneio/"
                "catálogo/manual) e manda o e-mail DE VERDADE pro cliente. Bloqueia sozinho se faltar "
                "algo (DANFE, Romaneio, catálogo, manual ou a data de carga)."
            ),
            wraplength=560,
            justify="left",
            fg="#a01a1a",
        ).grid(row=2, column=0, columnspan=3, sticky="w", pady=(10, 0))

    def ao_clicar_executar_real(self) -> None:
        validado = self._validar_id_e_data(self.campo_deal_id_real, self.campo_data_carga_real)
        if validado is None:
            return
        deal_id_derivado, bruto_data, data_carga_iso = validado

        opcoes = {
            "preencher_e_avancar": True,
            "trazer_documentos": True,
            "trazer_nomes_produtos": True,
            "buscar_catalogo": True,
            "buscar_manual": True,
            "simular_email": True,
            "enviar_email_teste": True,
            "enviar_email_real": True,
        }

        pergunta = (
            "⚠ ATENÇÃO — MODO REAL: isso vai preencher/avançar o Deal de verdade no Ploomes E mandar "
            f"o e-mail de verdade pro cliente do documento {deal_id_derivado} (data de carga "
            f"{bruto_data}). Isso não tem como desfazer. Confirma?"
        )
        if not messagebox.askyesno("Confirmar MODO REAL", pergunta):
            return

        self._iniciar_execucao(deal_id_derivado, data_carga_iso, opcoes)

    # ------------------------------------------------------------------
    # Aba "Modo teste" — Id + data + checkbox por etapa, pra validar cada
    # pedaço do fluxo isoladamente sem rodar tudo (e sem risco de envio
    # real, a menos que o usuário marque os dois checkboxes de e-mail).
    # ------------------------------------------------------------------

    def _montar_aba_teste(self, aba: tk.Frame) -> None:
        tk.Label(aba, text="Id do documento derivado:").grid(row=0, column=0, sticky="w")
        self.campo_deal_id_teste = tk.Entry(aba, width=20)
        self.campo_deal_id_teste.grid(row=0, column=1, sticky="w", padx=(5, 0))

        tk.Label(aba, text="Data da planilha de carga (DD/MM/AAAA):").grid(
            row=1, column=0, sticky="w", pady=(4, 0)
        )
        self.campo_data_carga_teste = tk.Entry(aba, width=20)
        self.campo_data_carga_teste.grid(row=1, column=1, sticky="w", padx=(5, 0), pady=(4, 0))

        self.botao_executar_teste = tk.Button(aba, text="Executar", command=self.ao_clicar_executar_teste)
        self.botao_executar_teste.grid(row=0, column=2, rowspan=2, padx=(10, 0))
        self.botoes_execucao.append(self.botao_executar_teste)

        quadro_etapas = tk.LabelFrame(aba, text="Etapas a rodar (para validação)", padx=8, pady=5)
        quadro_etapas.grid(row=2, column=0, columnspan=3, sticky="we", pady=(8, 0))

        self.var_preencher_e_avancar = tk.BooleanVar(value=True)
        self.var_trazer_documentos = tk.BooleanVar(value=True)
        self.var_trazer_nomes_produtos = tk.BooleanVar(value=True)
        self.var_buscar_catalogo = tk.BooleanVar(value=True)
        self.var_buscar_manual = tk.BooleanVar(value=True)
        self.var_simular_email = tk.BooleanVar(value=True)
        self.var_enviar_email_teste = tk.BooleanVar(value=False)
        self.var_enviar_email_real = tk.BooleanVar(value=False)

        tk.Checkbutton(
            quadro_etapas,
            text="Apenas preencher os campos e passar etapas do funil",
            variable=self.var_preencher_e_avancar,
        ).pack(anchor="w")
        tk.Checkbutton(
            quadro_etapas,
            text="Trazer os documentos (NF + Romaneio)",
            variable=self.var_trazer_documentos,
        ).pack(anchor="w")
        tk.Checkbutton(
            quadro_etapas,
            text="Trazer códigos dos produtos direto do Ploomes",
            variable=self.var_trazer_nomes_produtos,
        ).pack(anchor="w")
        tk.Checkbutton(
            quadro_etapas,
            text="Buscar o catálogo de peças (PDF) de cada produto",
            variable=self.var_buscar_catalogo,
        ).pack(anchor="w")
        tk.Checkbutton(
            quadro_etapas,
            text="Buscar o manual de montagem (PDF) de cada produto",
            variable=self.var_buscar_manual,
        ).pack(anchor="w")
        tk.Checkbutton(
            quadro_etapas,
            text="Simular envio de e-mail para o cliente (só mostra no log — não envia de verdade)",
            variable=self.var_simular_email,
        ).pack(anchor="w")
        tk.Checkbutton(
            quadro_etapas,
            text=f"Enviar e-mail via SMTP (por padrão, modo TESTE — vai só pra {EMAIL_TESTE_DESTINATARIO})",
            variable=self.var_enviar_email_teste,
        ).pack(anchor="w")
        tk.Checkbutton(
            quadro_etapas,
            text="⚠ Enviar pro e-mail REAL do cliente (desmarcado = sempre modo teste, mesmo com o de cima marcado)",
            variable=self.var_enviar_email_real,
            fg="#a01a1a",
        ).pack(anchor="w", padx=(20, 0))

    def ao_clicar_executar_teste(self) -> None:
        validado = self._validar_id_e_data(self.campo_deal_id_teste, self.campo_data_carga_teste)
        if validado is None:
            return
        deal_id_derivado, bruto_data, data_carga_iso = validado

        opcoes = {
            "preencher_e_avancar": self.var_preencher_e_avancar.get(),
            "trazer_documentos": self.var_trazer_documentos.get(),
            "trazer_nomes_produtos": self.var_trazer_nomes_produtos.get(),
            "buscar_catalogo": self.var_buscar_catalogo.get(),
            "buscar_manual": self.var_buscar_manual.get(),
            "simular_email": self.var_simular_email.get(),
            "enviar_email_teste": self.var_enviar_email_teste.get(),
            "enviar_email_real": self.var_enviar_email_real.get(),
        }
        if not any(opcoes.values()):
            messagebox.showerror("Nada marcado", "Marque ao menos uma das etapas antes de executar.")
            return
        if opcoes["enviar_email_real"] and not opcoes["enviar_email_teste"]:
            messagebox.showerror(
                "Falta marcar o envio",
                "Pra enviar pro e-mail real do cliente, marque também o checkbox "
                "'Enviar e-mail via SMTP' — o de cima é o que dispara a etapa 7; o de baixo só muda "
                "o destinatário de teste pro destinatário real.",
            )
            return

        acoes = []
        if opcoes["preencher_e_avancar"]:
            acoes.append("preencher campos e avançar etapas do funil (grava de verdade no Ploomes)")
        if opcoes["trazer_documentos"]:
            acoes.append("baixar a DANFE + o Romaneio")
        if opcoes["trazer_nomes_produtos"]:
            acoes.append("trazer os códigos dos produtos direto do Ploomes")
        if opcoes["buscar_catalogo"]:
            acoes.append("buscar o catálogo de peças de cada produto")
        if opcoes["buscar_manual"]:
            acoes.append("buscar o manual de montagem de cada produto")
        if opcoes["simular_email"]:
            acoes.append("simular (sem enviar) o e-mail pro cliente")
        if opcoes["enviar_email_teste"] and not opcoes["enviar_email_real"]:
            acoes.append(f"ENVIAR de verdade um e-mail de teste via SMTP pra {EMAIL_TESTE_DESTINATARIO}")
        elif opcoes["enviar_email_teste"] and opcoes["enviar_email_real"]:
            acoes.append("ENVIAR O E-MAIL DE VERDADE PRO CLIENTE (não é teste!)")

        pergunta = (
            f"Isso vai buscar o documento derivado {deal_id_derivado} (data de carga {bruto_data}) e: "
            f"{'; '.join(acoes)}. Confirma?"
        )
        if opcoes["enviar_email_real"]:
            pergunta = (
                "⚠ ATENÇÃO: esta execução vai mandar o e-mail de verdade pro cliente — "
                "destinatário real, não é mais modo de teste. Isso não tem como desfazer.\n\n" + pergunta
            )
        if not messagebox.askyesno("Confirmar", pergunta):
            return

        self._iniciar_execucao(deal_id_derivado, data_carga_iso, opcoes)

    # ------------------------------------------------------------------
    # Aba "Pedido + confirmação" (envio pra contabilidade) — só o Id do Deal
    # DERIVADO; resolve o negócio de origem e baixa proposta, pedido de
    # venda e o link de aceite para downloads/<Id>/ (ver pedido_confirmacao.py).
    # ------------------------------------------------------------------

    def _montar_aba_pedido(self, aba: tk.Frame) -> None:
        tk.Label(aba, text="Id do Deal derivado no Ploomes:").grid(row=0, column=0, sticky="w")
        self.campo_deal_id_pedido = tk.Entry(aba, width=20)
        self.campo_deal_id_pedido.grid(row=0, column=1, sticky="w", padx=(5, 0))

        self.botao_executar_pedido = tk.Button(aba, text="Baixar", command=self.ao_clicar_executar_pedido)
        self.botao_executar_pedido.grid(row=0, column=2, padx=(10, 0))
        self.botoes_execucao.append(self.botao_executar_pedido)

        tk.Label(
            aba,
            text=(
                "Resolve o negócio de origem do Deal derivado e traz proposta.pdf, o link de aceite "
                "e um pedido_<número>.pdf pra cada pedido de venda do negócio que já tiver o Código "
                "do ERP preenchido (no próprio Order) para downloads/<Id>/. A confirmação do pedido "
                "e o desmembramento ainda não estão mapeados no Ploomes."
            ),
            wraplength=560,
            justify="left",
        ).grid(row=1, column=0, columnspan=3, sticky="w", pady=(10, 0))

        quadro_email = tk.LabelFrame(aba, text="E-mail", padx=8, pady=5)
        quadro_email.grid(row=2, column=0, columnspan=3, sticky="we", pady=(10, 0))

        # Padrão (pedido do usuário 2026-10-09): já vem configurado pra mandar
        # de verdade pros responsáveis — quem quiser testar troca o rádio e
        # digita o e-mail de teste antes de clicar em "Baixar".
        self.var_enviar_email_pedido = tk.BooleanVar(value=True)
        self.var_modo_email_pedido = tk.StringVar(value="real")

        tk.Checkbutton(
            quadro_email,
            text="Enviar e-mail via SMTP com o que foi baixado",
            variable=self.var_enviar_email_pedido,
        ).pack(anchor="w")

        quadro_teste = tk.Frame(quadro_email)
        quadro_teste.pack(anchor="w", padx=(20, 0), pady=(4, 0))
        tk.Radiobutton(
            quadro_teste, text="Teste — enviar pro e-mail:", variable=self.var_modo_email_pedido, value="teste"
        ).pack(side="left")
        self.campo_email_teste_pedido = tk.Entry(quadro_teste, width=30)
        self.campo_email_teste_pedido.pack(side="left", padx=(5, 0))

        tk.Radiobutton(
            quadro_email,
            text=f"⚠ Real — enviar pros responsáveis de verdade ({', '.join(EMAIL_DESTINATARIOS_REAIS)})",
            variable=self.var_modo_email_pedido,
            value="real",
            fg="#a01a1a",
        ).pack(anchor="w", padx=(20, 0))

    def ao_clicar_executar_pedido(self) -> None:
        bruto_id = self.campo_deal_id_pedido.get().strip()
        if not bruto_id.isdigit():
            messagebox.showerror("Id inválido", "Digite o Id do Deal (só números).")
            return
        deal_id = int(bruto_id)

        destinatarios = []
        if self.var_enviar_email_pedido.get():
            modo = self.var_modo_email_pedido.get()
            if modo == "real":
                destinatarios = list(EMAIL_DESTINATARIOS_REAIS)
                pergunta = (
                    "⚠ ATENÇÃO: isso vai mandar o e-mail de VERDADE pra "
                    f"{', '.join(destinatarios)} com os documentos do Deal {deal_id}. "
                    "Isso não tem como desfazer. Confirma?"
                )
                if not messagebox.askyesno("Confirmar envio real", pergunta):
                    return
            else:
                email_teste = self.campo_email_teste_pedido.get().strip()
                if "@" not in email_teste:
                    messagebox.showerror("E-mail inválido", "Digite o e-mail de teste que vai receber o envio.")
                    return
                destinatarios = [email_teste]
                pergunta = f"Isso vai baixar os documentos do Deal {deal_id} e mandar o e-mail de teste pra {email_teste}. Confirma?"
                if not messagebox.askyesno("Confirmar", pergunta):
                    return

        self._iniciar_execucao_generica(rodar_pedido_confirmacao, deal_id, destinatarios)

    # ------------------------------------------------------------------
    # Compartilhado pelas abas
    # ------------------------------------------------------------------

    def _validar_id_e_data(self, campo_id: tk.Entry, campo_data: tk.Entry):
        """Valida os campos Id/Data de uma aba. Retorna (deal_id_derivado,
        bruto_data, data_carga_iso) ou None se algum campo for inválido
        (já mostra o messagebox de erro antes de retornar None)."""
        bruto_id = campo_id.get().strip()
        if not bruto_id.isdigit():
            messagebox.showerror("Id inválido", "Digite um único Id de documento derivado (só números).")
            return None
        deal_id_derivado = int(bruto_id)

        bruto_data = campo_data.get().strip()
        try:
            data_carga_iso = datetime.strptime(bruto_data, "%d/%m/%Y").strftime("%Y-%m-%d")
        except ValueError:
            messagebox.showerror(
                "Data inválida",
                "Digite a data da planilha de carga no formato DD/MM/AAAA — ela monta o link do "
                "checklist no e-mail; sem ela, o envio fica bloqueado.",
            )
            return None

        return deal_id_derivado, bruto_data, data_carga_iso

    def _iniciar_execucao(self, deal_id_derivado: int, data_carga_iso: str, opcoes: dict) -> None:
        self._iniciar_execucao_generica(
            rodar_um_documento,
            deal_id_derivado,
            data_carga_iso,
            opcoes,
            mensagem_inicial=f"Iniciando fluxo para o documento {deal_id_derivado}...",
        )

    def _iniciar_execucao_generica(self, alvo, *args, mensagem_inicial: str | None = None) -> None:
        for botao in self.botoes_execucao:
            botao.config(state="disabled")
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")
        self.escrever_log(mensagem_inicial or f"Iniciando para o Deal {args[0]}...")

        threading.Thread(target=alvo, args=(*args, self.fila), daemon=True).start()
        self.root.after(100, self.checar_fila)

    def escrever_log(self, texto: str) -> None:
        self.log.configure(state="normal")
        self.log.insert("end", texto + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def ao_clicar_gerenciar_arquivos(self) -> None:
        JanelaGerenciarArquivos(self.root)

    def checar_fila(self) -> None:
        try:
            while True:
                item = self.fila.get_nowait()
                if item is FIM_DO_LOG:
                    for botao in self.botoes_execucao:
                        botao.config(state="normal")
                    self.escrever_log("--- fim ---")
                    return
                self.escrever_log(str(item))
        except queue.Empty:
            pass
        self.root.after(100, self.checar_fila)


def main() -> None:
    root = tk.Tk()
    Interface(root)
    root.mainloop()


if __name__ == "__main__":
    main()
