"""
Automação do ERP Innovaro — busca e abre o relatório "Romaneio de entrega
por situação do pedido" via pesquisa global do sistema.

Segue BOAS_PRATICAS_INNOVARO_PLAYWRIGHT.md (raiz de automacao_adm/): Chrome
instalado (não o Chromium do Playwright), conteúdo dentro de iframe, duas
formas de esperar o ERP ("ocupado"/"ocioso"), CDP (cdp_helpers.py) como
plano B pra qualquer tela com poucos elementos no DOM mas bastante conteúdo
visual (Shadow DOM fechado — não presumir "canvas virtual").

A pesquisa global (seção 23 do doc) é preferida à navegação por árvore de
menu: mais rápida, e não exige saber o caminho de módulos de antemão.
Detalhe crítico: `.fill()` não dispara a busca (só atualiza o `value` sem
os eventos de teclado que o componente escuta) — só `keyboard.type()` funciona.
"""

import os
import re
import time
from pathlib import Path

from dotenv import load_dotenv
from playwright.sync_api import sync_playwright, Page, TimeoutError as PlaywrightTimeout

import cdp_helpers as cdp_h

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

ERP_URL = os.getenv("INNOVARO_URL", "http://192.168.3.140/sistema")
ERP_USER = os.getenv("INNOVARO_USERNAME", "")
ERP_PASS = os.getenv("INNOVARO_PASSWORD", "")
SLOW_MO = int(os.getenv("INNOVARO_SLOW_MO_MS", "250"))
VIEWPORT_WIDTH = int(os.getenv("INNOVARO_VIEWPORT_WIDTH", "1366"))
VIEWPORT_HEIGHT = int(os.getenv("INNOVARO_VIEWPORT_HEIGHT", "800"))

NOME_RELATORIO = "Romaneio de entrega por situação do pedido"
CAMINHO_RELATORIO = "Venda > Consultas"


def login(page: Page, username: str, password: str) -> None:
    page.goto(ERP_URL, wait_until="domcontentloaded")
    page.wait_for_timeout(1000)

    try:
        page.get_by_role("textbox", name="Usuário").fill(username)
        page.get_by_role("textbox", name="Senha").fill(password)
        page.get_by_role("button", name="Entrar", exact=True).click()
    except PlaywrightTimeout:
        page.locator("#username").fill(username)
        page.locator("#password").fill(password)
        page.locator("#submit-login").click()

    page.get_by_role("button", name="Menu", exact=True).wait_for(timeout=30000)


def abrir_menu_principal(page: Page) -> None:
    fechar = page.get_by_role("button", name="Fechar menu", exact=True)
    if fechar.is_visible():
        return
    page.get_by_role("button", name="Menu", exact=True).click()
    fechar.wait_for(timeout=15000)
    page.wait_for_timeout(500)


def obter_frame_ativo(page: Page):
    """`iframe.content_frame` (propriedade) devolveu um FrameLocator (sem
    `.evaluate()`) nesta versão do Playwright instalada — usar
    `element_handle().content_frame()` (método), que é o que de fato
    devolve um Frame de verdade (ver seção 6 e 25 do doc)."""
    iframe = page.locator("iframe").last
    iframe.wait_for(timeout=30000)
    frame = iframe.element_handle().content_frame()
    if frame is None:
        raise RuntimeError("Não foi possível acessar o iframe ativo do Innovaro.")
    return frame


def abrir_pesquisa_sistema(page: Page) -> None:
    campo = page.get_by_role("textbox", name="Pesquisa do sistema")
    if campo.is_visible():
        return
    page.get_by_role("button", name="Pesquisar", exact=True).click()
    campo.wait_for(state="visible", timeout=10000)


def pesquisar_no_sistema(page: Page, termo: str) -> None:
    """`.fill()` não dispara a busca — precisa ser `keyboard.type()` (ver seção 23 do doc)."""
    abrir_pesquisa_sistema(page)
    campo = page.get_by_role("textbox", name="Pesquisa do sistema")
    campo.click()
    page.keyboard.press("Control+A")
    page.keyboard.press("Backspace")
    page.wait_for_timeout(200)
    page.keyboard.type(termo, delay=40)
    page.wait_for_timeout(1500)  # debounce — resultado vem por rede


def abrir_resultado_pesquisa(page: Page, nome_processo: str, caminho_exato: str = None, timeout_ms: int = 15000) -> str:
    """Abre o primeiro resultado cujo nome bate com nome_processo (case-insensitive).

    Se `caminho_exato` for informado, restringe pelo caminho de menu
    (breadcrumb) também — necessário quando o mesmo nome aparece em mais de
    um módulo (ver seção 23 do doc). Retorna o texto completo do item
    (nome + caminho), útil pra descobrir o caminho exato na primeira
    exploração de uma tela nova.
    """
    item = page.get_by_role("listitem").filter(
        has=page.get_by_text(re.compile(re.escape(nome_processo), re.IGNORECASE))
    )
    if caminho_exato is not None:
        item = item.filter(has=page.get_by_text(caminho_exato, exact=True))
    item.first.wait_for(state="visible", timeout=timeout_ms)
    texto = item.first.inner_text()
    item.first.click()
    return texto


def fechar_abas_de(page: Page, prefixo_nome: str) -> None:
    """Fecha todas as abas cujo nome começa com prefixo_nome (ver seção 14 do doc —
    a pesquisa do sistema sempre abre uma aba NOVA, mesmo se já houver uma aberta)."""
    while True:
        tab = page.get_by_role("tab", name=re.compile(rf"^{re.escape(prefixo_nome)}", re.IGNORECASE))
        if tab.count() == 0:
            break
        try:
            tab.first.get_by_role("button", name="Fechar").click()
            page.wait_for_timeout(300)
        except Exception:
            break


def preencher_campo_relatorio(page: Page, cdp, nome_campo: str, valor: str) -> None:
    """Preenche um campo do formulário de filtros do relatório (Shadow DOM
    fechado, confirmado por exploração: nodes_normal=15 vs nodes_cdp=440 —
    ver seção 24/25 do doc). Sempre via CDP + keyboard.type() real, nunca
    setando .value direto — o framework exige eventos de teclado confiáveis."""
    node = cdp_h.find_node(cdp, lambda tag, a: tag in ("INPUT", "TEXTAREA") and a.get("name") == nome_campo)
    if node is None:
        raise RuntimeError(f"Campo '{nome_campo}' não encontrado no formulário do relatório.")
    cdp_h.focus_node(cdp, node)
    page.keyboard.press("Control+A")
    page.keyboard.type(valor, delay=40)
    page.wait_for_timeout(300)


def aguardar_acao_completar(page: Page, timeout_ocupado_ms: int = 5000, timeout_total_ms: int = 120000, wait_ms: int = 500) -> None:
    """Espera em duas fases (ver seção 25 do doc): primeiro confirma que a
    barra de progresso ficou OCUPADA (a ação começou a processar de
    verdade), só depois espera ela voltar a ficar OCIOSA. Checar
    aguardar_erp_pronto() direto, sem essa primeira fase, pode ver o estado
    ANTERIOR (ocioso, de antes do clique) e seguir em frente cedo demais."""
    barra = page.locator('[role="progressbar"]').first
    inicio = time.time()
    while (time.time() - inicio) * 1000 < timeout_ocupado_ms:
        try:
            if barra.count() == 0:
                break
            classes = barra.get_attribute("class") or ""
            if "mdc-linear-progress--closed" not in classes:
                break  # ficou ocupado — ação começou a processar de verdade
        except Exception:
            break
        page.wait_for_timeout(100)
    aguardar_erp_pronto(page, wait_ms=wait_ms, timeout_ms=timeout_total_ms)


def aguardar_erp_pronto(page: Page, wait_ms: int = 500, timeout_ms: int = 60000) -> None:
    page.wait_for_load_state("domcontentloaded")
    try:
        page.wait_for_load_state("networkidle", timeout=5000)
    except Exception:
        pass

    barra = page.locator('[role="progressbar"]').first
    inicio = time.time()
    while (time.time() - inicio) * 1000 < timeout_ms:
        if barra.count() == 0:
            break
        classes = barra.get_attribute("class") or ""
        if "mdc-linear-progress--closed" in classes:
            break
        page.wait_for_timeout(300)
    else:
        raise TimeoutError("ERP não terminou de processar dentro do tempo esperado.")

    if wait_ms > 0:
        page.wait_for_timeout(wait_ms)


def executar_fluxo_innovaro(chave_busca: str, log=print, manter_aberto_seg: int = 3600) -> None:
    """Login -> busca e abre o relatório -> preenche 'chaveDeCriacao' com
    `chave_busca` -> clica "Executar" -> espera processar. Deixa o
    navegador aberto até `manter_aberto_seg` (ou até a janela ser fechada
    manualmente) — pensado tanto pro uso via CLI (main()) quanto para
    chamada automatizada (ex: interface.py), por isso recebe `log` em vez
    de usar print() direto."""
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=False, slow_mo=SLOW_MO)
        context = browser.new_context(viewport={"width": VIEWPORT_WIDTH, "height": VIEWPORT_HEIGHT})
        page = context.new_page()

        log("Fazendo login no Innovaro...")
        login(page, ERP_USER, ERP_PASS)

        log(f"Buscando relatório '{NOME_RELATORIO}'...")
        fechar_abas_de(page, NOME_RELATORIO)
        pesquisar_no_sistema(page, NOME_RELATORIO)
        abrir_resultado_pesquisa(page, NOME_RELATORIO, caminho_exato=CAMINHO_RELATORIO)
        aguardar_erp_pronto(page, wait_ms=2000)

        cdp = context.new_cdp_session(page)
        cdp.send("DOM.enable")
        log(f"Preenchendo 'Chave de Criação' com {chave_busca!r}...")
        preencher_campo_relatorio(page, cdp, "chaveDeCriacao", chave_busca)

        # Botão "Executar" não tem aria-label, só texto visível — clicar via
        # busca de texto (CDP), sobe até o <button> mais próximo (ver
        # cdp_helpers.click_text e seção 25 do doc).
        log("Clicando em 'Executar'...")
        cdp_h.click_text(cdp, "Executar")
        aguardar_acao_completar(page)
        log("Relatório gerado.")

        # TODO: próximos passos (ler a tabela de resultado) — ainda não definidos.

        log("Navegador aberto para inspeção manual — aguardando até a janela ser fechada.")
        inicio = time.time()
        while browser.is_connected() and (time.time() - inicio) < manter_aberto_seg:
            try:
                page.wait_for_timeout(2000)
            except Exception:
                break  # navegador fechado no meio da espera

        if browser.is_connected():
            browser.close()
        else:
            log("Navegador foi fechado (pela janela) — encerrando.")


def main() -> None:
    executar_fluxo_innovaro("103894998")


if __name__ == "__main__":
    main()
