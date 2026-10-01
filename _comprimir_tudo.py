"""Script único: comprime TODOS os PDFs de CAT. PEÇAS/ e MANUAIS/ in-place
via Ghostscript, movendo os originais pra uma pasta de backup antes de
sobrescrever. Rodar uma vez, localmente (onde o Ghostscript está instalado),
antes de subir o deploy — depois disso os arquivos versionados já são os
comprimidos, sem depender do Ghostscript em produção."""

import shutil
import subprocess
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
BACKUP_DIR = BASE_DIR / "_originais_sem_comprimir"
PASTAS = [BASE_DIR / "CAT. PEÇAS", BASE_DIR / "MANUAIS"]

GS = shutil.which("gswin64c") or shutil.which("gswin32c") or shutil.which("gs")
if GS is None:
    raise SystemExit("Ghostscript não encontrado no PATH.")


def comprimir(origem: Path, destino: Path) -> bool:
    resultado = subprocess.run(
        [
            GS,
            "-sDEVICE=pdfwrite",
            "-dCompatibilityLevel=1.4",
            "-dPDFSETTINGS=/ebook",
            "-dNOPAUSE",
            "-dQUIET",
            "-dBATCH",
            f"-sOutputFile={destino}",
            str(origem),
        ],
        capture_output=True,
        text=True,
        timeout=180,
    )
    return resultado.returncode == 0 and destino.exists()


total_antes = 0
total_depois = 0

for pasta in PASTAS:
    backup_pasta = BACKUP_DIR / pasta.name
    backup_pasta.mkdir(parents=True, exist_ok=True)
    for pdf in sorted(pasta.glob("*.pdf")):
        tamanho_antes = pdf.stat().st_size
        tmp = pdf.with_suffix(".tmp_comprimido.pdf")
        ok = comprimir(pdf, tmp)
        if not ok:
            print(f"FALHOU: {pdf.name}")
            continue
        tamanho_depois = tmp.stat().st_size
        if tamanho_depois >= tamanho_antes:
            print(f"IGNORADO (compressão não ajudou): {pdf.name}")
            tmp.unlink()
            continue
        backup_destino = backup_pasta / pdf.name
        shutil.move(str(pdf), str(backup_destino))
        shutil.move(str(tmp), str(pdf))
        total_antes += tamanho_antes
        total_depois += tamanho_depois
        print(f"{pdf.name}: {tamanho_antes/1024/1024:.1f}MB -> {tamanho_depois/1024/1024:.1f}MB")

print()
print(f"TOTAL: {total_antes/1024/1024:.1f}MB -> {total_depois/1024/1024:.1f}MB")
