# NF_romaneio

Automação do fluxo de NF + Romaneio de Carga: busca o Deal no Ploomes, baixa
a DANFE e o Romaneio, acha o catálogo de peças e o manual de montagem de
cada produto do pedido, e monta/envia o e-mail de teste pro cliente — tudo
via interface Tkinter (`interface.py`).

## Pré-requisitos

- Python 3.10+ (desenvolvido com 3.12).
- **Opcional, mas recomendado:** [Ghostscript](https://ghostscript.com/releases/gsdnld.html)
  instalado e no PATH (`gswin64c` no Windows). Usado só se um catálogo/
  manual novo, maior que 3MB, for adicionado em `CAT. PEÇAS/` ou `MANUAIS/`
  sem já vir comprimido — os arquivos que já estão no repositório foram
  pré-comprimidos (`_comprimir_tudo.py`) e não precisam dele. Sem
  Ghostscript instalado, um PDF grande demais simplesmente não é
  recomprimido (vai do jeito que está, podendo estourar o limite de anexo
  de e-mail).

## Instalação e uso (cliente — recomendado)

```
git clone https://github.com/Cemag-pcp/nf_romaneio.git
cd nf_romaneio
```

Copie `.env.example` para `.env` e preencha as credenciais (ver os
comentários de cada variável no próprio arquivo — `PLOOMES_TOKEN` é
obrigatório; as `EMAIL_*` são obrigatórias só se for usar a Etapa 7, envio
de teste; as `INNOVARO_*` só valem pro script standalone `innovaro.py`).

Depois é só dar duplo clique em **`setup_projeto.bat`** — ele atualiza o
repositório (`git pull`), cria/ativa o ambiente virtual, instala as
dependências e já abre o programa. Nas próximas vezes, é só rodar ele de
novo (pula os passos que já estão prontos).

## Instalação manual (sem o .bat)

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python interface.py
```

`playwright` está no `requirements.txt` mas só é usado por `innovaro.py`
(script standalone, fora do fluxo principal) — não precisa rodar
`playwright install` pra usar a interface normal.

## Uso

```
python interface.py
```

Preencha o Id do documento derivado (o Deal já derivado no Ploomes) e a
data da planilha de carga, marque as etapas que quer rodar e clique em
Executar. Detalhes de cada etapa estão no docstring no topo de
`interface.py`.

## Estrutura

- `interface.py` — GUI Tkinter, orquestra as 7 etapas.
- `main.py` — campos do checklist do funil no Ploomes, montagem do corpo do
  e-mail e do link do checklist da carga.
- `ploomes_api.py` — cliente mínimo da API do Ploomes.
- `catalogo_pecas.py` / `manuais.py` — casam o código do produto do pedido
  com o PDF certo em `CAT. PEÇAS/` / `MANUAIS/`.
- `pdf_compressor.py` — recomprime anexo grande via Ghostscript (ver
  "Pré-requisitos" acima).
- `email_sender.py` — envio real via SMTP (sempre em modo de teste por
  enquanto — nunca manda pro cliente de verdade).
- `danfe_itens.py` — parser dos itens da DANFE (não usado pela interface
  atualmente, mantido como utilitário standalone).
- `innovaro.py` — script standalone de automação do ERP Innovaro, fora do
  fluxo principal.
