"""Tradução entre os dados e a tela: textos, tabelas e formulário. Não usa Gradio nem chama o modelo.

Fica fora de app/ para a interface só ligar componentes, e para estas funções poderem ser testadas.
"""
import re

import pandas as pd
from pydantic import ValidationError

from src.alertas import avaliar, numero, reais
from src.esquemas import TIPOS, UNIDADES, Conta
from src.historico import ja_existe, ordem  # noqa: F401  (ja_existe é usada pela interface)
from src.validacao import conferir

SIMBOLO = {"alto": "🔴", "atenção": "🟡", "informação": "ℹ️"}
CORES = {"Energia": "#d97706", "Água": "#0284c7", "Internet": "#7c3aed"}
ROTULOS = {"tipo": "Serviço", "mes_referencia": "Mês de referência", "vencimento": "Vencimento", "valor_total": "Total a pagar",
           "consumo": "Consumo do mês", "itens": "Itens cobrados", "historico": "Histórico de consumo"}


# ---------- Aba 1 ----------
def _campo(valor):
    """Número para texto editável no formato brasileiro: 1234.5 -> '1234,50'."""
    return "" if valor is None else f"{valor:.2f}".replace(".", ",")


def para_formulario(conta):
    """Valores dos campos de conferência, na ordem do formulário."""
    return (conta["tipo"] if conta["tipo"] in TIPOS else None, conta["fornecedor"] or "", conta["mes_referencia"] or "",
            conta["vencimento"] or "", _campo(conta["valor_total"]),
            "" if conta["consumo"] is None else numero(conta["consumo"]),
            [[i["descricao"], _campo(i["valor"])] for i in conta["itens"]] or [["", ""]],
            [[h["mes"], "" if h["consumo"] is None else numero(h["consumo"])] for h in conta["historico"]] or [["", ""]])


def do_formulario(tipo, fornecedor, mes, vencimento, total, consumo, itens, impresso):
    """O caminho de volta: dos campos editados para um dicionário de conta já validado."""
    conta = Conta.model_validate({
        "tipo": tipo, "fornecedor": (fornecedor or "").strip() or None, "mes_referencia": mes, "vencimento": vencimento,
        "valor_total": total, "consumo": consumo,
        "itens": [{"descricao": str(d).strip(), "valor": v} for d, v in itens if str(d or "").strip()],
        "historico": [{"mes": m, "consumo": c} for m, c in impresso if str(m or "").strip()]})
    return conta.model_dump()


def erro_do_formulario(erro):
    """Erro de validação em uma frase com o nome do campo da tela."""
    if not isinstance(erro, ValidationError):
        return str(erro)
    campo = ROTULOS.get(erro.errors()[0]["loc"][0], "Um campo")
    return f"{campo}: valor em formato inválido. Use MM/AAAA no mês, DD/MM/AAAA na data e só números nos valores."


def resumo_da_leitura(leitura):
    """O que o aplicativo entendeu e onde a pessoa deve olhar."""
    if leitura.conta.tipo == "outro":
        return "### Isto não parece ser uma conta de luz, água ou internet\nNada foi salvo. Confira o arquivo e envie outro."
    if leitura.problemas:
        return "### ⚠️ Confira com atenção\n" + "\n".join(f"- {p}" for p in leitura.problemas) + \
               "\n\nCorrija abaixo o que for preciso, olhando a conta, antes de salvar."
    return "### Leitura concluída\nOs valores fecham entre si. Compare com a conta e, se estiver certo, salve."


def linha_de_uso(r, leitura):
    """Consumo da leitura em uma linha."""
    if r.do_cache:
        return f"_{r.modelo} · resposta guardada desta sessão, sem nova chamada_"
    extra = f" · {r.correcoes} correção(ões) do formato" if r.correcoes else ""
    return f"_{r.modelo} · lido como {leitura} · {r.tok_entrada} + {r.tok_saida} tokens · {r.latencia:.1f} s · US$ {r.custo:.5f}{extra}_"


def lista_de_alertas(alertas):
    """Alertas em lista Markdown."""
    return "\n".join(f"- {SIMBOLO[a['nivel']]} {a['texto']}" for a in alertas)


def resultado_do_salvamento(historico, conta, trocou):
    """Mensagem depois de salvar: confirmação, alertas e o que ainda está incompleto."""
    acao = "atualizada (já havia uma deste mês)" if trocou else "salva"
    texto = f"### {TIPOS[conta['tipo']]} de {conta['mes_referencia']} {acao}\n"
    texto += lista_de_alertas(avaliar(historico, conta)) or "- 🟢 Dentro do padrão dos meses anteriores"
    if pendentes := conferir(Conta.model_validate(conta)):
        texto += "\n\nSalva mesmo assim com: " + "; ".join(pendentes) + "."
    return texto


# ---------- Aba 2 ----------
def _nome(conta):
    """'Energia 11/2026 · Fornecedor', usado para escolher uma conta."""
    return f"{TIPOS[conta['tipo']]} {conta['mes_referencia']} · {conta['fornecedor'] or 'sem fornecedor'}"


def opcoes(historico):
    """Opções (texto, posição) para apagar uma conta, da mais nova para a mais antiga."""
    return [(_nome(c), i) for i, c in enumerate(historico)][::-1]


def painel(historico):
    """Total do último mês e alertas das contas mais recentes de cada serviço."""
    if not historico:
        return "### Nenhuma conta salva ainda\nEnvie uma conta na primeira aba ou carregue as contas de exemplo."
    ultimo = max((c["mes_referencia"] for c in historico), key=ordem)
    do_mes = [c for c in historico if c["mes_referencia"] == ultimo]
    partes = [f"### {ultimo}: {reais(sum(c['valor_total'] for c in do_mes))} em {len(do_mes)} {'conta' if len(do_mes) == 1 else 'contas'}"]
    for c in do_mes:
        alertas = [a for a in avaliar(historico, c) if a["nivel"] != "informação"]
        partes.append(f"**{TIPOS[c['tipo']]}**\n" + (lista_de_alertas(alertas) or "- 🟢 Nada fora do padrão"))
    return "\n\n".join(partes)


def _situacao(historico, conta):
    """Os alertas da conta em versão curta: só o que houve, sem os números (que estão no painel e ao salvar)."""
    alertas = avaliar(historico, conta)
    avisos = [a for a in alertas if a["nivel"] != "informação"]
    if avisos:
        return "; ".join(f"{SIMBOLO[a['nivel']]} {a['texto'].split(':')[0]}" for a in avisos)
    return "Sem meses para comparar" if alertas else "🟢 No padrão"


def tabela(historico):
    """Uma linha por conta, com a situação ao lado."""
    linhas = []
    for c in reversed(historico):
        linhas.append({
            "Mês": c["mes_referencia"], "Serviço": TIPOS[c["tipo"]], "Fornecedor": c["fornecedor"] or "",
            "Total": reais(c["valor_total"]), "Vencimento": c["vencimento"] or "",
            "Consumo": f"{numero(c['consumo'])} {UNIDADES[c['tipo']]}" if c["consumo"] is not None else "",
            "Situação": _situacao(historico, c)})
    return pd.DataFrame(linhas, columns=["Mês", "Serviço", "Fornecedor", "Total", "Vencimento", "Consumo", "Situação"])


def graficos(historico):
    """Três tabelas para os gráficos: valor por serviço, consumo de energia e consumo de água."""
    def mes(c):
        return "/".join(reversed(c["mes_referencia"].split("/")))      # AAAA/MM fica em ordem no eixo
    valor = pd.DataFrame([{"mês": mes(c), "valor (R$)": c["valor_total"], "serviço": TIPOS[c["tipo"]]} for c in historico],
                         columns=["mês", "valor (R$)", "serviço"])
    consumos = [pd.DataFrame([{"mês": mes(c), "consumo": c["consumo"]} for c in historico
                              if c["tipo"] == tipo and c["consumo"] is not None], columns=["mês", "consumo"])
                for tipo in ("energia", "agua")]
    return valor, *consumos


# ---------- Aba 3 ----------
def mensagens_de_texto(historico_chat):
    """Histórico do Gradio no formato da API. Mensagens de áudio saem: a transcrição está na resposta seguinte."""
    mensagens = []
    for m in historico_chat:
        partes = m["content"] if isinstance(m["content"], list) else [m["content"]]
        textos = [p if isinstance(p, str) else p.get("text", "") for p in partes if isinstance(p, (str, dict))]
        texto = "\n".join(t for t in textos if t).strip()
        fala = re.match(r"_Entendi:_ «(.*?)»\s*", texto, re.S)
        if fala:                                                       # pergunta falada: vira mensagem da pessoa
            if mensagens and mensagens[-1]["role"] == "user":
                mensagens.pop()
            mensagens.append({"role": "user", "content": fala.group(1)})
            texto = texto[fala.end():]
        if texto or m["role"] == "user":
            mensagens.append({"role": m["role"], "content": texto or "(áudio)"})
    return mensagens


def sem_latex(texto):
    """Escapa o cifrão: dois 'R$' na mesma linha viram fórmula matemática no chat."""
    return re.sub(r"(?<!\\)\$", r"\\$", texto)


def linha_de_conversa(info, reenviadas):
    """Consumo da resposta em uma linha."""
    return (f"_{info['modelo']} · {reenviadas} mensagens anteriores reenviadas · {info['tok_entrada']} + {info['tok_saida']} tokens · "
            f"começou em {info['primeiro']:.1f} s, terminou em {info['latencia']:.1f} s · US$ {info['custo']:.5f}_")
