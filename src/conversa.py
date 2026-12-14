"""Conversa sobre as contas: monta o contexto, recorta a memória e chama o modelo.

Estratégia de contexto: os dados das contas são lidos uma vez, guardados e enviados inteiros, em forma de
lista, a cada pergunta. São poucos e estruturados, então não há o que buscar por semelhança (RAG), e a
resposta não depende do que sobrou na memória da conversa. Somas, medianas e mudanças item a item vão calculadas
pelo Python: o modelo escolhe e explica os números, em vez de fazer a conta.
"""
from statistics import median

from src.alertas import anteriores, avaliar, consumos_anteriores, numero, reais
from src.cliente import conversar
from src.config import PROMPT_CONVERSA
from src.esquemas import TIPOS, UNIDADES
from src.historico import ordem
from src.prompts import carregar

MEMORIAS = {"Janela (últimas 4 trocas)": 4, "Completa": None, "Nenhuma": 0}
MEMORIA_PADRAO = "Janela (últimas 4 trocas)"
MAX_CONTAS = 36                                 # um ano dos três serviços: o contexto tem tamanho previsível


def montar_contexto(historico):
    """Transforma as contas salvas em texto: totais por mês, situação de cada conta e seus itens."""
    contas = sorted(historico, key=lambda c: ordem(c["mes_referencia"]))[-MAX_CONTAS:]
    if not contas:
        return "Nenhuma conta salva."
    linhas = ["TOTAL POR MÊS (soma das contas salvas)"]
    for mes in sorted({c["mes_referencia"] for c in contas}, key=ordem):
        linhas.append(f"{mes}: {reais(sum(c['valor_total'] for c in contas if c['mes_referencia'] == mes))}")
    for tipo, nome in TIPOS.items():
        do_tipo = [c for c in contas if c["tipo"] == tipo]
        if not do_tipo:
            linhas.append(f"\n{nome.upper()}: nenhuma conta salva")
            continue
        soma = sum(c["valor_total"] for c in do_tipo)
        linhas.append(f"\n{nome.upper()}: {len(do_tipo)} contas, soma {reais(soma)}, média {reais(soma / len(do_tipo))}")
        for c in do_tipo:
            linhas += _linhas_da_conta(contas, c)
    return "\n".join(linhas)


def _linhas_da_conta(contas, c):
    """Uma conta em texto: valores, itens, mediana dos meses anteriores e alertas."""
    unidade = UNIDADES[c["tipo"]]
    consumo = f", consumo {numero(c['consumo'])} {unidade}" if c["consumo"] is not None else ""
    itens = "; ".join(f"{i['descricao']} {reais(i['valor']) if i['valor'] is not None else '(sem valor)'}" for i in c["itens"])
    linhas = [f"- {c['mes_referencia']}, {c['fornecedor']}: {reais(c['valor_total'])}{consumo}, "
              f"vencimento {c['vencimento']}. Itens: {itens}"]
    valores = [reais(median(p["valor_total"] for p in passadas))] if (passadas := anteriores(contas, c)) else []
    consumos = list(consumos_anteriores(contas, c).values())
    if consumos:
        valores.append(f"{numero(median(consumos))} {unidade}")
    if valores:
        linhas.append(f"  mediana dos meses anteriores: {' e '.join(valores)}")
    if passadas and (mudanca := _mudanca(passadas[-1], c)):
        linhas.append(f"  mudança em relação a {passadas[-1]['mes_referencia']}: {mudanca}")
    return linhas + [f"  alerta ({a['nivel']}): {a['texto']}" for a in avaliar(contas, c) if a["nivel"] != "informação"]


def _mudanca(antes, agora):
    """O que mudou de uma conta para a outra, item a item, já com a diferença calculada."""
    def somar(conta):
        valores = {}
        for i in conta["itens"]:
            valores[i["descricao"]] = valores.get(i["descricao"], 0) + (i["valor"] or 0)
        return valores
    a, b = somar(antes), somar(agora)
    partes = []
    for nome in {**b, **a}:                                  # itens atuais primeiro, depois os que saíram
        diferenca = b.get(nome, 0) - a.get(nome, 0)
        if abs(diferenca) >= 0.01:
            situacao = "item novo" if nome not in a else "item que saiu" if nome not in b else "de " + reais(a[nome]) + " para " + reais(b[nome])
            partes.append(f"{nome} {'+' if diferenca > 0 else '-'}{reais(abs(diferenca))} ({situacao})")
    total = agora["valor_total"] - antes["valor_total"]
    return f"total {'+' if total > 0 else '-'}{reais(abs(total))}: " + "; ".join(partes) if partes else ""


def recortar(mensagens, memoria=MEMORIA_PADRAO):
    """Escolhe quais mensagens da conversa são reenviadas. A API não guarda nada entre uma chamada e outra."""
    trocas = MEMORIAS[memoria]
    if trocas == 0:
        return []
    return list(mensagens) if trocas is None else list(mensagens)[-2 * trocas:]


def responder(pergunta, historico, mensagens=(), memoria=MEMORIA_PADRAO, modelo=None, info=None, prompt=PROMPT_CONVERSA):
    """Gerador com a resposta em pedaços. 'mensagens' são as anteriores: [{'role': ..., 'content': texto}]."""
    sistema, usuario = carregar(prompt)
    sistema = sistema.replace("{contas}", montar_contexto(historico))
    return conversar(usuario.replace("{pergunta}", pergunta), sistema, recortar(mensagens, memoria), modelo, info=info)
