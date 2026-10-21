"""
Tela (Toplevel) pra gerenciar os PDFs de catálogo de peças e manual de
montagem usados pelas Etapas 4/5 do fluxo principal (interface.py).

NÃO deixa o usuário digitar um nome de arquivo livre pros modelos JÁ
conhecidos: cada catálogo/manual só é reconhecido pela busca
(catalogo_pecas.buscar_catalogo / manuais.buscar_manual) se o nome do
arquivo for EXATAMENTE um dos que essas duas regras sabem procurar — ver os
docstrings delas. Por isso a lista de modelos conhecidos (catalogo_pecas.CATALOGO
/ manuais.MODELOS_MANUAL, já com os caminhos certos) só permite adicionar
(copiar um PDF escolhido pro nome certo), substituir, ou remover — nunca
escolher o nome.

Adicionar um modelo CATALOGO NOVO (que catalogo_pecas.py ainda não conhece)
é feito pelo botão "Adicionar modelo novo" (pedido do usuário 2026-10-20) —
um diálogo estruturado monta o nome certo (modelo base + eixos + variante)
e chama catalogo_pecas.adicionar_modelo_customizado(), que grava em
modelos_customizados.json (fora do código) e já atualiza a busca na hora,
sem precisar reiniciar o app.

Manuais de montagem também têm esse botão (pedido do usuário 2026-10-21),
mas o diálogo é mais simples: manuais.buscar_manual() usa regras fixas de
família/eixos pros "slots" genéricos (CBHM 1E/2E, CBH 1E/2E, FTC genérico,
FA genérico, F 2E — ver docstring de manuais.py; esses NÃO dá pra
generalizar, risco de colidir com as regras fixas), mas os CÓDIGOS EXATOS
(FTC4300R, FA5, ...) são só pares código->arquivo — por isso o diálogo pede
só o código exato, e chama manuais.adicionar_manual_customizado(), que
grava em manuais_customizados.json (fora do código).
"""

import os
import shutil
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import catalogo_pecas
import manuais
from catalogo_pecas import CATALOGO, PASTA_CATALOGO, SIGLAS_VARIANTE
from manuais import MODELOS_MANUAL, PASTA_MANUAIS
from termo_garantia import ARQUIVO_TERMO, PASTA_TERMO

COR_PRESENTE = "#1a7a1a"
COR_FALTANDO = "#a01a1a"


def _tamanho_legivel(caminho: Path) -> str:
    tamanho = float(caminho.stat().st_size)
    for unidade in ("B", "KB", "MB", "GB"):
        if tamanho < 1024 or unidade == "GB":
            return f"{tamanho:.0f}{unidade}" if unidade == "B" else f"{tamanho:.1f}{unidade}"
        tamanho /= 1024
    return f"{tamanho:.1f}GB"


class _QuadroRolavel(tk.Frame):
    """Frame com scrollbar vertical — a aba do catálogo tem 21 linhas, não
    cabe inteira numa janela de altura razoável."""

    def __init__(self, master):
        super().__init__(master)
        canvas = tk.Canvas(self, highlightthickness=0)
        barra = ttk.Scrollbar(self, orient="vertical", command=canvas.yview)
        self.interior = tk.Frame(canvas)

        self.interior.bind(
            "<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all"))
        )
        canvas.create_window((0, 0), window=self.interior, anchor="nw")
        canvas.configure(yscrollcommand=barra.set)

        canvas.pack(side="left", fill="both", expand=True)
        barra.pack(side="right", fill="y")


class JanelaGerenciarArquivos(tk.Toplevel):
    def __init__(self, master):
        super().__init__(master)
        self.title("Gerenciar catálogo e manuais")
        self.geometry("760x600")

        tk.Label(
            self,
            text=(
                "Cada modelo abaixo só aceita o PDF certo no lugar certo — o nome do arquivo é fixo "
                "(regras de catalogo_pecas.py / manuais.py). Pra adicionar um modelo novo que não "
                "esteja na lista, é preciso alterar o código."
            ),
            wraplength=720,
            justify="left",
            anchor="w",
            padx=10,
            pady=6,
        ).pack(fill="x")

        notebook = ttk.Notebook(self)
        notebook.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        aba_catalogo = tk.Frame(notebook)
        aba_manuais = tk.Frame(notebook)
        aba_termo = tk.Frame(notebook)
        notebook.add(aba_catalogo, text=f"Catálogo de Peças ({len(CATALOGO)})")
        notebook.add(aba_manuais, text=f"Manuais de Montagem ({len(MODELOS_MANUAL)})")
        notebook.add(aba_termo, text="Termo de Garantia")

        self._montar_lista(
            aba_catalogo, [(c.modelo, c.arquivo) for c in CATALOGO], PASTA_CATALOGO,
            tipo_novo_modelo="catalogo",
        )
        self._montar_lista(
            aba_manuais, MODELOS_MANUAL, PASTA_MANUAIS,
            tipo_novo_modelo="manual",
        )
        self._montar_termo(aba_termo)

    def _montar_termo(self, pai: tk.Frame) -> None:
        tk.Label(
            pai,
            text=(
                "Este documento é anexado em TODO e-mail de NF+Romaneio. Sem ele, o envio fica "
                "bloqueado. Pra editar: clique em 'Abrir pra editar', ajuste o PDF no programa de "
                "sua preferência, salve, e depois use 'Adicionar/Substituir' pra trocar pelo arquivo "
                "editado."
            ),
            wraplength=700,
            justify="left",
            anchor="w",
            padx=10,
            pady=10,
        ).pack(fill="x")

        linha_quadro = tk.Frame(pai)
        linha_quadro.pack(fill="x", padx=6)
        self._montar_linha(
            linha_quadro,
            "Termo de Garantia",
            ARQUIVO_TERMO,
            PASTA_TERMO,
            abrir_para_editar=True,
            aviso_remocao=(
                "Sem o termo de garantia, NENHUM e-mail de NF+Romaneio será enviado. "
                "Tem certeza?"
            ),
        )

    def _montar_lista(
        self, pai: tk.Frame, itens: list, pasta_destino: Path, tipo_novo_modelo: str | None = None
    ) -> None:
        cabecalho = tk.Frame(pai)
        cabecalho.pack(fill="x", padx=6, pady=(6, 2))
        tk.Label(cabecalho, text="Modelo", width=42, anchor="w", font=("", 9, "bold")).pack(side="left")
        tk.Label(cabecalho, text="Status", width=16, anchor="w", font=("", 9, "bold")).pack(side="left")

        quadro = _QuadroRolavel(pai)
        quadro.pack(fill="both", expand=True, padx=6, pady=(0, 6))

        for modelo, caminho in itens:
            self._montar_linha(quadro.interior, modelo, caminho, pasta_destino)

        if tipo_novo_modelo:
            linha_novo = tk.Frame(pai)
            linha_novo.pack(fill="x", padx=6, pady=(0, 8))
            if tipo_novo_modelo == "catalogo":
                comando = lambda: self._abrir_dialogo_novo_catalogo(quadro.interior, pasta_destino)
            else:
                comando = lambda: self._abrir_dialogo_novo_manual(quadro.interior, pasta_destino)
            tk.Button(linha_novo, text="+ Adicionar modelo novo...", command=comando).pack(side="left")

    def _abrir_dialogo_novo_catalogo(self, pai_lista: tk.Frame, pasta_destino: Path) -> None:
        dialogo = tk.Toplevel(self)
        dialogo.title("Adicionar modelo novo ao catálogo")
        dialogo.geometry("420x260")
        dialogo.transient(self)
        dialogo.grab_set()

        quadro = tk.Frame(dialogo, padx=14, pady=14)
        quadro.pack(fill="both", expand=True)

        tk.Label(
            quadro,
            text=(
                "O 'Modelo base' é o início do código do produto no Ploomes (ex.: CBH8, FTC5000). "
                "Marque '2 eixos' e/ou escolha a variante só se existirem mais de um catálogo pra "
                "esse mesmo modelo base."
            ),
            wraplength=390,
            justify="left",
        ).pack(fill="x", pady=(0, 10))

        tk.Label(quadro, text="Modelo base (ex.: CBH8):", anchor="w").pack(fill="x")
        campo_modelo = tk.Entry(quadro)
        campo_modelo.pack(fill="x", pady=(2, 10))
        campo_modelo.focus()

        var_2eixos = tk.BooleanVar(value=False)
        tk.Checkbutton(quadro, text="2 eixos (2E)", variable=var_2eixos).pack(anchor="w")

        tk.Label(quadro, text="Variante (opcional):", anchor="w").pack(fill="x", pady=(10, 2))
        var_variante = tk.StringVar(value="(nenhuma)")
        opcoes_variante = ["(nenhuma)"] + sorted(SIGLAS_VARIANTE.values())
        ttk.Combobox(
            quadro, textvariable=var_variante, values=opcoes_variante, state="readonly"
        ).pack(fill="x")

        def confirmar() -> None:
            modelo_base = campo_modelo.get().strip().upper()
            if not modelo_base:
                messagebox.showerror("Modelo em branco", "Digite o modelo base (ex.: CBH8).", parent=dialogo)
                return

            partes = [modelo_base]
            if var_2eixos.get():
                partes.append("2E")
            nome_completo = " ".join(partes)
            if var_variante.get() != "(nenhuma)":
                nome_completo += f" - {var_variante.get()}"

            origem = filedialog.askopenfilename(
                title=f"Escolher o PDF de '{nome_completo}'",
                filetypes=[("PDF", "*.pdf")],
                parent=dialogo,
            )
            if not origem:
                return

            try:
                entrada = catalogo_pecas.adicionar_modelo_customizado(nome_completo)
            except ValueError as erro:
                messagebox.showerror("Modelo já existe", str(erro), parent=dialogo)
                return

            pasta_destino.mkdir(parents=True, exist_ok=True)
            try:
                shutil.copyfile(origem, entrada.arquivo)
            except OSError as erro:
                messagebox.showerror("Erro ao copiar o arquivo", str(erro), parent=dialogo)
                return

            self._montar_linha(pai_lista, entrada.modelo, entrada.arquivo, pasta_destino)
            messagebox.showinfo(
                "Modelo adicionado",
                f"'{entrada.modelo}' adicionado — já funciona nesta execução, sem precisar reiniciar.",
                parent=dialogo,
            )
            dialogo.destroy()

        botoes = tk.Frame(quadro)
        botoes.pack(fill="x", pady=(16, 0))
        tk.Button(botoes, text="Cancelar", command=dialogo.destroy).pack(side="right", padx=(6, 0))
        tk.Button(botoes, text="Adicionar", command=confirmar).pack(side="right")

    def _abrir_dialogo_novo_manual(self, pai_lista: tk.Frame, pasta_destino: Path) -> None:
        dialogo = tk.Toplevel(self)
        dialogo.title("Adicionar modelo novo aos manuais")
        dialogo.geometry("420x210")
        dialogo.transient(self)
        dialogo.grab_set()

        quadro = tk.Frame(dialogo, padx=14, pady=14)
        quadro.pack(fill="both", expand=True)

        tk.Label(
            quadro,
            text=(
                "Use só pra um código que precisa de manual PRÓPRIO, diferente do genérico da "
                "família dele (como já acontece com FTC4300R, FA5, FT10500-2E, CTH4500, ROÇAX1800). "
                "O código deve ser o início exato do código do produto no Ploomes."
            ),
            wraplength=390,
            justify="left",
        ).pack(fill="x", pady=(0, 10))

        tk.Label(quadro, text="Código exato (ex.: FTC8000):", anchor="w").pack(fill="x")
        campo_codigo = tk.Entry(quadro)
        campo_codigo.pack(fill="x", pady=(2, 10))
        campo_codigo.focus()

        def confirmar() -> None:
            codigo = campo_codigo.get().strip().upper()
            if not codigo:
                messagebox.showerror("Código em branco", "Digite o código exato (ex.: FTC8000).", parent=dialogo)
                return

            origem = filedialog.askopenfilename(
                title=f"Escolher o PDF do manual de '{codigo}'",
                filetypes=[("PDF", "*.pdf")],
                parent=dialogo,
            )
            if not origem:
                return

            try:
                entrada = manuais.adicionar_manual_customizado(codigo)
            except ValueError as erro:
                messagebox.showerror("Código já existe", str(erro), parent=dialogo)
                return

            pasta_destino.mkdir(parents=True, exist_ok=True)
            try:
                shutil.copyfile(origem, entrada.arquivo)
            except OSError as erro:
                messagebox.showerror("Erro ao copiar o arquivo", str(erro), parent=dialogo)
                return

            self._montar_linha(pai_lista, entrada.modelo, entrada.arquivo, pasta_destino)
            messagebox.showinfo(
                "Manual adicionado",
                f"'{entrada.modelo}' adicionado — já funciona nesta execução, sem precisar reiniciar.",
                parent=dialogo,
            )
            dialogo.destroy()

        botoes = tk.Frame(quadro)
        botoes.pack(fill="x", pady=(16, 0))
        tk.Button(botoes, text="Cancelar", command=dialogo.destroy).pack(side="right", padx=(6, 0))
        tk.Button(botoes, text="Adicionar", command=confirmar).pack(side="right")

    def _montar_linha(
        self,
        pai: tk.Frame,
        modelo: str,
        caminho: Path,
        pasta_destino: Path,
        abrir_para_editar: bool = False,
        aviso_remocao: str | None = None,
    ) -> None:
        linha = tk.Frame(pai)
        linha.pack(fill="x", pady=1)

        tk.Label(linha, text=modelo, width=42, anchor="w").pack(side="left")
        rotulo_status = tk.Label(linha, width=16, anchor="w")
        rotulo_status.pack(side="left")
        botao_remover = tk.Button(linha, text="Remover")
        botao_adicionar = tk.Button(linha, text="Adicionar/Substituir")
        botao_abrir = tk.Button(linha, text="Abrir pra editar")

        def atualizar() -> None:
            if caminho.exists():
                rotulo_status.config(text=f"presente ({_tamanho_legivel(caminho)})", fg=COR_PRESENTE)
                botao_remover.config(state="normal")
            else:
                rotulo_status.config(text="faltando", fg=COR_FALTANDO)
                botao_remover.config(state="disabled")

        def adicionar() -> None:
            origem = filedialog.askopenfilename(
                title=f"Escolher o PDF de '{modelo}'",
                filetypes=[("PDF", "*.pdf")],
            )
            if not origem:
                return
            if caminho.exists() and not messagebox.askyesno(
                "Substituir arquivo",
                f"Já existe um PDF pra '{modelo}'. Substituir pelo novo?",
            ):
                return
            pasta_destino.mkdir(parents=True, exist_ok=True)
            try:
                shutil.copyfile(origem, caminho)
            except OSError as erro:
                messagebox.showerror("Erro ao copiar o arquivo", str(erro))
                return
            atualizar()

        def remover() -> None:
            pergunta = aviso_remocao or f"Remover o PDF de '{modelo}'?"
            if not messagebox.askyesno("Remover arquivo", pergunta):
                return
            try:
                caminho.unlink()
            except OSError as erro:
                messagebox.showerror("Erro ao remover o arquivo", str(erro))
                return
            atualizar()

        def abrir() -> None:
            if not caminho.exists():
                messagebox.showerror("Arquivo não encontrado", f"Não existe nada em {caminho} pra abrir.")
                return
            os.startfile(caminho)

        botao_adicionar.config(command=adicionar)
        botao_remover.config(command=remover)
        botao_adicionar.pack(side="left", padx=(4, 2))
        botao_remover.pack(side="left")
        if abrir_para_editar:
            botao_abrir.config(command=abrir)
            botao_abrir.pack(side="left", padx=(4, 0))

        atualizar()
