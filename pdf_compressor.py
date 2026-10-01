"""
Compressão de PDF via Ghostscript (gswin64c), usada pra anexo de e-mail que
passaria do limite de tamanho — os manuais de montagem em "MANUAIS/" chegam
a 20-27MB brutos (imagens de fundo/textura salvas sem compressão eficiente),
o que estoura o limite do Gmail (25MB por mensagem, e ainda tem ~33% de
overhead da codificação base64 do anexo). Testado no manual mais pesado
(26,5MB): o preset "/ebook" do Ghostscript recomprime as imagens embutidas
(JPEG, ~150dpi) e derruba pra ~1,7MB sem perda perceptível de legibilidade
(conferido visualmente, capa e página com diagrama técnico).

Os PDFs comprimidos ficam cacheados em pdf_comprimidos/ — só recomprime de
novo se o original tiver sido modificado depois do cache (mtime).
"""

import shutil
import subprocess
from pathlib import Path
from typing import Optional

BASE_DIR = Path(__file__).resolve().parent
PASTA_CACHE = BASE_DIR / "pdf_comprimidos"

# Abaixo disso não compensa gastar tempo comprimindo (DANFE/Romaneio já são
# pequenos por natureza; a maioria dos catálogos também).
_LIMITE_SEM_COMPRIMIR = 3 * 1024 * 1024  # 3MB


def _executavel_ghostscript() -> Optional[str]:
    for nome in ("gswin64c", "gswin32c", "gs"):
        caminho = shutil.which(nome)
        if caminho:
            return caminho
    return None


def comprimir_se_necessario(caminho_pdf) -> Path:
    """Retorna o caminho do PDF pronto pra anexar: o original se já for
    pequeno (<=3MB) ou se o Ghostscript não estiver instalado na máquina, ou
    a versão comprimida (cacheada) caso contrário. Nunca lança exceção por
    falha de compressão — se der errado, devolve o original (melhor anexar
    grande do que não anexar nada)."""
    caminho_pdf = Path(caminho_pdf)
    if caminho_pdf.stat().st_size <= _LIMITE_SEM_COMPRIMIR:
        return caminho_pdf

    executavel = _executavel_ghostscript()
    if executavel is None:
        return caminho_pdf

    PASTA_CACHE.mkdir(exist_ok=True)
    destino = PASTA_CACHE / caminho_pdf.name
    if destino.exists() and destino.stat().st_mtime >= caminho_pdf.stat().st_mtime:
        return destino

    try:
        resultado = subprocess.run(
            [
                executavel,
                "-sDEVICE=pdfwrite",
                "-dCompatibilityLevel=1.4",
                "-dPDFSETTINGS=/ebook",
                "-dNOPAUSE",
                "-dQUIET",
                "-dBATCH",
                f"-sOutputFile={destino}",
                str(caminho_pdf),
            ],
            capture_output=True,
            text=True,
            timeout=120,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except (subprocess.SubprocessError, OSError):
        return caminho_pdf

    if resultado.returncode != 0 or not destino.exists():
        return caminho_pdf
    return destino
