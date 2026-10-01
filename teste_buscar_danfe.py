"""
Teste sem input — só consulta (GET), nada é gravado. Confere se
buscar_numero_nf_do_deal() agora acha a NF do deal 17060652 (Document
modelo "NF - Pós", TemplateId 213964), que antes falhava porque a busca
só considerava o modelo "NF" (TemplateId 210492).
"""

from ploomes_api import buscar_numero_nf_do_deal

DEAL_ID = 17060652

numero_nf = buscar_numero_nf_do_deal(DEAL_ID)
if numero_nf is None:
    print(f"Nenhuma NF encontrada para o deal {DEAL_ID}.")
else:
    print(f"NF encontrada para o deal {DEAL_ID}: {numero_nf}")
