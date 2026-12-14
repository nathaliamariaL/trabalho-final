"""Alertas: compara cada conta com os meses anteriores e diz o que fugiu do padrão.

São cálculos em Python, sem o modelo: o resultado é sempre o mesmo e dá para explicar.
A referência é a mediana dos últimos meses, porque um único mês estranho quase não a desloca.
"""
from statistics import median

from src.esquemas import UNIDADES
from src.historico import ordem

MESES_BASE = 6                                  # quantos meses anteriores formam o padrão
MINIMO_MESES = 2                                # com menos que isso não há padrão para comparar
ACIMA, MUITO_ACIMA, ABAIXO = 0.25, 0.50, -0.40  # variações que geram alerta
PRECO = 0.15                                    # aumento do preço por kWh ou m³ que gera alerta


def reais(valor):
    """1234.5 -> 'R$ 1.234,50'."""
    return "R$ " + f"{valor:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")


def numero(valor):
    """318.0 -> '318'; 12.5 -> '12,5'."""
    return f"{valor:g}".replace(".", ",")


def distancia(conta, mes):
    """Quantos meses antes da conta está 'mes' (1 = mês anterior)."""
    ano, atual = ordem(conta["mes_referencia"])
    a, m = ordem(mes)
    return (ano - a) * 12 + atual - m


def anteriores(historico, conta):
    """As contas do mesmo tipo e fornecedor de até 6 meses antes, da mais antiga para a mais nova."""
    mesmas = [c for c in historico if c["tipo"] == conta["tipo"]
              and (c["fornecedor"] or "").strip().lower() == (conta["fornecedor"] or "").strip().lower()
              and 1 <= distancia(conta, c["mes_referencia"]) <= MESES_BASE]
    return sorted(mesmas, key=lambda c: ordem(c["mes_referencia"]))


def consumos_anteriores(historico, conta):
    """Consumos por mês: os do gráfico impresso na conta, trocados pelos das contas salvas quando existem."""
    por_mes = {h["mes"]: h["consumo"] for h in conta["historico"]
               if h["consumo"] is not None and 1 <= distancia(conta, h["mes"]) <= MESES_BASE}
    por_mes.update({c["mes_referencia"]: c["consumo"] for c in anteriores(historico, conta) if c["consumo"] is not None})
    return por_mes


def comparar(atual, valores):
    """Devolve (mediana, variação) ou None quando faltam meses para comparar."""
    if atual is None or len(valores) < MINIMO_MESES or median(valores) <= 0:
        return None
    base = median(valores)
    return base, atual / base - 1


def _alerta(nome, atual, comparacao, formatar):
    """Alerta de uma medida (valor ou consumo), ou None se ela estiver dentro do padrão."""
    base, variacao = comparacao
    if ABAIXO < variacao < ACIMA:
        return None
    if variacao >= MUITO_ACIMA:
        nivel, situacao = "alto", "muito acima do"
    elif variacao >= ACIMA:
        nivel, situacao = "atenção", "acima do"
    else:
        nivel, situacao = "atenção", "bem abaixo do"
    return {"nivel": nivel, "texto": f"{nome} {situacao} padrão: {formatar(atual)}, contra {formatar(base)} "
                                     f"nos meses anteriores ({variacao:+.0%})"}


def avaliar(historico, conta):
    """Devolve a lista de alertas da conta: [{'nivel': 'alto' | 'atenção' | 'informação', 'texto': ...}]."""
    alertas, passadas = [], anteriores(historico, conta)
    unidade = UNIDADES[conta["tipo"]]
    valor = comparar(conta["valor_total"], [c["valor_total"] for c in passadas])
    consumo = comparar(conta["consumo"], list(consumos_anteriores(historico, conta).values()))
    if consumo:
        alertas.append(_alerta("Consumo", conta["consumo"], consumo, lambda v: f"{numero(v)} {unidade}"))
    if valor:
        alertas.append(_alerta("Valor", conta["valor_total"], valor, reais))
    if valor is None and consumo is None:
        alertas.append({"nivel": "informação", "texto": "Ainda não há meses suficientes para comparar "
                                                        f"(são precisos pelo menos {MINIMO_MESES} anteriores)"})

    # Preço por unidade: separa "gastei mais" de "ficou mais caro"
    if conta["consumo"] and conta["valor_total"] is not None:
        preco = comparar(conta["valor_total"] / conta["consumo"],
                         [c["valor_total"] / c["consumo"] for c in passadas if c["consumo"]])
        if preco and preco[1] >= PRECO:
            alertas.append({"nivel": "atenção", "texto": f"Cada {unidade} ficou {preco[1]:.0%} mais caro do que nos "
                                                         "meses anteriores: o aumento não vem só do consumo"})

    # Multa e juros são sempre avisados; item novo, só quando há contas anteriores para comparar
    conhecidos = {i["descricao"].strip().lower() for c in passadas for i in c["itens"]}
    for item in conta["itens"]:
        nome = item["descricao"].strip()
        valor_item = f" ({reais(item['valor'])})" if item["valor"] is not None else ""
        if any(p in nome.lower() for p in ("multa", "juros")):
            alertas.append({"nivel": "atenção", "texto": f"Cobrança por atraso: {nome}{valor_item}"})
        elif passadas and nome.lower() not in conhecidos:
            alertas.append({"nivel": "atenção", "texto": f"Item que não aparecia antes: {nome}{valor_item}"})
    return [a for a in alertas if a]
