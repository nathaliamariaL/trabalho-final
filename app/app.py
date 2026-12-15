"""Interface do Conta Clara: lê contas de energia, água e internet, compara com os meses anteriores e conversa sobre elas.

Aqui só há telas e a ligação entre elas e src/: nenhuma regra nem chamada direta a modelo.
As contas salvas ficam no navegador de cada pessoa (gr.BrowserState), nunca em variável global.

    python app/app.py        (a partir da pasta raiz do projeto)
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import gradio as gr  # noqa: E402

from src import tela  # noqa: E402
from src.audio import sintetizar  # noqa: E402
from src.cliente import FalhaNoModelo, transcrever  # noqa: E402
from src.config import PASTA_DADOS, segredo_do_navegador  # noqa: E402
from src.conversa import MEMORIA_PADRAO, MEMORIAS, recortar, responder  # noqa: E402
from src.documentos import ArquivoInvalido  # noqa: E402
from src.esquemas import TIPOS  # noqa: E402
from src.extracao import ler_conta  # noqa: E402
from src.historico import apagar, de_exemplo, salvar  # noqa: E402

EXEMPLOS = [str(PASTA_DADOS / "exemplos" / nome) for nome in (
    "luz_consumo_alto.jpg", "agua_vazamento.jpg", "internet_digital.pdf", "luz_total_manchado.png", "cupom_de_mercado.png")]
PERGUNTAS = ["Quanto gastei em outubro de 2026, somando tudo?", "Por que minha última conta de energia mudou?",
             "Qual serviço mais pesa no meu orçamento?", "Qual foi a data de vencimento da última conta de água?"]
AVISO = ("**Antes de enviar:** a conta vai para a API de um provedor de IA (Groq). Cubra nome, CPF, endereço e código do cliente, "
         "ou use os exemplos, que são fictícios. "
         "O arquivo enviado é apagado em até duas horas; os dados que você salvar ficam só neste navegador.")


# ---------- Aba 1: enviar ----------
def ler(arquivo):
    """Lê o arquivo e preenche o formulário de conferência."""
    if not arquivo:
        raise gr.Error("Escolha um arquivo ou clique em um dos exemplos.")
    try:
        leitura = ler_conta(arquivo)
    except ArquivoInvalido as erro:
        raise gr.Error(str(erro))
    except FalhaNoModelo as erro:
        raise gr.Error(str(erro))
    conta = leitura.conta.model_dump()
    eh_conta = conta["tipo"] in TIPOS
    return (leitura.documento.vista, tela.resumo_da_leitura(leitura), gr.update(visible=eh_conta),
            *tela.para_formulario(conta), tela.linha_de_uso(leitura.resposta, leitura.documento.leitura), "")


def limpar_formulario():
    """Ao trocar o arquivo, esconde a leitura anterior para ninguém salvar a conta errada."""
    return None, "", gr.update(visible=False), "", ""


def salvar_conferida(historico, *campos):
    """Salva a conta com os valores conferidos pela pessoa e mostra os alertas."""
    try:
        conta = tela.do_formulario(*campos)
        trocou = tela.ja_existe(historico, conta)
        historico = salvar(historico, conta)
    except ValueError as erro:
        raise gr.Error(tela.erro_do_formulario(erro))
    return historico, tela.resultado_do_salvamento(historico, conta, trocou)


# ---------- Aba 2: minhas contas ----------
def atualizar(historico):
    """Redesenha a aba Minhas contas a partir do histórico."""
    return (tela.painel(historico), tela.tabela(historico), *tela.graficos(historico),
            gr.update(choices=tela.opcoes(historico), value=None))


def carregar_exemplo(historico):
    """Junta as contas fictícias às que já existem."""
    for conta in de_exemplo():
        historico = salvar(historico, conta)
    gr.Info("15 contas fictícias, de junho a outubro de 2026.", title="Exemplo carregado")
    return historico


# ---------- Aba 3: conversa ----------
def conversar(mensagem, historico_chat, contas, memoria, em_voz):
    """Responde em streaming. Um áudio vira texto primeiro, e a pessoa vê o que foi entendido."""
    texto = (mensagem.get("text") or "").strip()
    prefixo = ""
    try:
        if mensagem.get("files"):
            yield "_Ouvindo o áudio..._", None, ""
            fala = transcrever(mensagem["files"][0])
            prefixo, texto = f"_Entendi:_ «{fala}»\n\n", f"{texto} {fala}".strip()
            yield tela.sem_latex(prefixo + "_Pensando..._"), None, ""     # mostra o que entendeu antes de responder
        if not texto:
            raise gr.Error("Escreva ou grave uma pergunta.")
        anteriores, resposta, info = tela.mensagens_de_texto(historico_chat), prefixo, {}
        for pedaco in responder(texto, contas, anteriores, memoria, info=info):
            resposta += pedaco
            yield tela.sem_latex(resposta), None, ""
    except FalhaNoModelo as erro:
        raise gr.Error(str(erro))
    if em_voz:                                  # a voz só fica pronta depois da resposta inteira: avisa a espera
        yield tela.sem_latex(resposta), None, "_Gerando a voz da resposta (alguns segundos)..._"
    audio = sintetizar(info["texto"]) if em_voz else None
    if em_voz and audio is None:
        gr.Warning("A voz não está disponível agora; a resposta segue em texto.", title="Sem áudio")
    yield tela.sem_latex(resposta), audio, tela.linha_de_conversa(info, len(recortar(anteriores, memoria)))


with gr.Blocks(title="Conta Clara", delete_cache=(3600, 3600)) as demo:
    contas = gr.BrowserState([], storage_key="conta-clara", secret=segredo_do_navegador())
    gr.Markdown("# Conta Clara\nEnvie contas de luz, água e internet. O aplicativo lê os valores, você confere, "
                "e ele avisa quando algo foge do padrão dos meses anteriores.")

    with gr.Tab("1. Enviar conta"):
        gr.Markdown(AVISO)
        with gr.Row():
            with gr.Column(scale=2):
                arquivo = gr.File(label="Conta em foto ou PDF", file_types=[".jpg", ".jpeg", ".png", ".webp", ".pdf"], height=130)
                botao_ler = gr.Button("Ler conta", variant="primary")
                gr.Examples([[e] for e in EXEMPLOS], arquivo, label="Contas fictícias para testar")
                vista = gr.Image(label="O que o modelo recebeu", interactive=False)
            with gr.Column(scale=3):
                situacao = gr.Markdown()
                with gr.Group(visible=False) as formulario:
                    with gr.Row():
                        tipo = gr.Dropdown([(nome, t) for t, nome in TIPOS.items()], label="Serviço")
                        fornecedor = gr.Textbox(label="Fornecedor")
                    with gr.Row():
                        mes = gr.Textbox(label="Mês de referência", placeholder="MM/AAAA")
                        vencimento = gr.Textbox(label="Vencimento", placeholder="DD/MM/AAAA")
                    with gr.Row():
                        total = gr.Textbox(label="Total a pagar (R$)")
                        consumo = gr.Textbox(label="Consumo do mês (kWh ou m³)")
                    itens = gr.Dataframe(headers=["Descrição", "Valor (R$)"], datatype="str", type="array",
                                         label="Itens cobrados", interactive=True, column_count=2)
                    impresso = gr.Dataframe(headers=["Mês", "Consumo"], datatype="str", type="array",
                                            label="Histórico de consumo impresso na conta", interactive=True, column_count=2)
                    botao_salvar = gr.Button("Conferi, pode salvar", variant="primary")
                resultado = gr.Markdown()
                uso_leitura = gr.Markdown()

    with gr.Tab("2. Minhas contas"):
        painel = gr.Markdown()
        with gr.Row():
            botao_exemplo = gr.Button("Carregar contas de exemplo")
            escolha = gr.Dropdown([], label="Conta para apagar", scale=2)
            botao_apagar = gr.Button("Apagar a escolhida")
            botao_apagar_tudo = gr.Button("Apagar todas", variant="stop")
        tabela = gr.Dataframe(label="Contas salvas", interactive=False, wrap=True,
                              column_widths=["8%", "9%", "19%", "11%", "12%", "10%", "31%"])
        with gr.Row():
            grafico_valor = gr.LinePlot(x="mês", y="valor (R$)", color="serviço", title="Valor por mês",
                                        x_title="", height=280, color_map=tela.CORES)
            grafico_energia = gr.BarPlot(x="mês", y="consumo", title="Energia (kWh)", x_title="", y_title="kWh",
                                         y_lim=[0, None], height=280)
            grafico_agua = gr.BarPlot(x="mês", y="consumo", title="Água (m³)", x_title="", y_title="m³",
                                      y_lim=[0, None], height=280)

    with gr.Tab("3. Perguntar"):
        voz_saida = gr.Audio(label="Resposta em voz", autoplay=True, interactive=False, render=False)
        uso_conversa = gr.Markdown(render=False)
        gr.ChatInterface(
            conversar, multimodal=True, api_visibility="private",
            chatbot=gr.Chatbot(height=430, label="Conversa"),
            textbox=gr.MultimodalTextbox(file_types=["audio"], sources=["microphone", "upload"],
                                         placeholder="Pergunte sobre as contas salvas, escrevendo ou gravando"),
            additional_inputs=[contas,
                               gr.Radio(list(MEMORIAS), value=MEMORIA_PADRAO, label="Memória da conversa", render=False,
                                        info="Só muda o que o assistente lembra do chat. As contas salvas vão sempre."),
                               gr.Checkbox(False, label="Ouvir a resposta", render=False,
                                           info="O texto da resposta vai para o serviço de voz da Microsoft.")],
            additional_inputs_accordion=gr.Accordion("Memória e voz", open=False, render=False),
            additional_outputs=[voz_saida, uso_conversa])
        with gr.Accordion("Ideias de perguntas", open=False):
            gr.Markdown("\n".join(f"- {p}" for p in PERGUNTAS))
        uso_conversa.render()
        voz_saida.render()

    campos = [tipo, fornecedor, mes, vencimento, total, consumo, itens, impresso]
    tela_contas = [painel, tabela, grafico_valor, grafico_energia, grafico_agua, escolha]
    arquivo.change(limpar_formulario, None, [vista, situacao, formulario, uso_leitura, resultado])
    botao_ler.click(ler, arquivo, [vista, situacao, formulario, *campos, uso_leitura, resultado], api_visibility="private")
    botao_salvar.click(salvar_conferida, [contas, *campos], [contas, resultado], api_visibility="private")
    botao_exemplo.click(carregar_exemplo, contas, contas, api_visibility="private")
    botao_apagar.click(apagar, [contas, escolha], contas, api_visibility="private")
    botao_apagar_tudo.click(lambda: [], None, contas, api_visibility="private",
                            js="() => { if (!confirm('Apagar todas as contas deste navegador?')) throw new Error('cancelado'); }")
    gr.on([demo.load, contas.change], atualizar, contas, tela_contas, api_visibility="private")


if __name__ == "__main__":
    demo.launch(theme=gr.themes.Soft(primary_hue="teal"))
