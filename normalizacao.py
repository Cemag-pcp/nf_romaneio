"""Normalização de códigos de produto/modelo pra casar Ploomes com catálogo e manual.

O ProductCode do Ploomes vem com variações de digitação que não podem
quebrar a busca: hífen no lugar do espaço ("CBH6-2E" em vez de "CBH6 2E"),
texto entre aspas no começo ('"fora de linha" CBHM10000-2E'), sufixo entre
colchetes ("[T-31049/0726]"), acento ("ROÇAX"), caixa e espaços repetidos.

Esta função é aplicada tanto no código do produto quanto nas chaves de
catalogo_pecas.py / manuais.py, pra que os dois lados fiquem no mesmo formato.
"""

import re
import unicodedata


def normalizar_codigo(texto: str) -> str:
    if not texto:
        return ""
    sem_ruido = re.sub(r'"[^"]*"|\[[^\]]*\]', " ", texto)
    sem_acento = unicodedata.normalize("NFKD", sem_ruido).encode("ascii", "ignore").decode("ascii")
    return " ".join(sem_acento.upper().replace("-", " ").replace(",", " ").split())
