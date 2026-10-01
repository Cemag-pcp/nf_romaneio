"""
Utilitário isolado — só consulta (GET), nada é gravado. Pede o Id do Deal e
traz apenas o link do campo "Link pesquisa de satisfação - Venda", para
validação manual antes de decidir integrar ao fluxo principal.
"""

from ploomes_api import buscar_link_pesquisa_satisfacao_venda

bruto = input("Id do Deal: ").strip()
if not bruto.isdigit():
    print("Id inválido — digite só números.")
else:
    deal_id = int(bruto)
    link = buscar_link_pesquisa_satisfacao_venda(deal_id)
    if link is None:
        print(f"Nenhum link encontrado para o deal {deal_id}.")
    else:
        print(link)
