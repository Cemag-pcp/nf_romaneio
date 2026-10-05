"""Termo de garantia — documento padrão anexado em todo e-mail de NF+Romaneio.

Fica em TERMO/ com nome fixo, pra que trocar o documento pela tela de
gerenciamento (gerenciar_arquivos.py) não mude o caminho usado no envio.
"""

from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
PASTA_TERMO = BASE_DIR / "TERMO"
ARQUIVO_TERMO = PASTA_TERMO / "Termo de Garantia.pdf"
