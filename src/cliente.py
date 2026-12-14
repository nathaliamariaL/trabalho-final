"""Cliente de LLM: a única porta de saída para os provedores.

Adaptado do projeto da disciplina. O que faz em toda chamada:
- tenta de novo só em erros temporários, com espera crescente ou a indicada pelo provedor (retry-after);
- passa para o modelo reserva da tarefa quando o principal não responde;
- pede saída estruturada, valida com Pydantic e devolve os erros ao modelo para ele corrigir;
- registra tokens, latência e custo em logs/uso.csv.

Diferenças em relação ao da disciplina: os modelos são escolhidos por tarefa (src/config.py) e o esquema
vai sempre escrito no prompt. Na disciplina, só com o json_schema da API, o modelo omitia campos.
"""
import hashlib
import json
import math
import random
import re
import time
from dataclasses import dataclass
from pathlib import Path

from openai import OpenAI
from pydantic import ValidationError

from src import uso
from src.config import MODELOS, PROVEDORES, ler_chave

REPETIR = {408, 429, 500, 502, 503, 504}        # erros temporários
ESPERA_MAXIMA = 45                              # segundos: acima disso, melhor avisar do que travar a tela
CACHE = {}                                      # respostas desta execução (a mesma conta não é paga duas vezes)
TAMANHO_CACHE = 100

clientes = {nome: OpenAI(api_key=ler_chave(cfg["chave"]), base_url=cfg["base_url"], max_retries=0)
            for nome, cfg in PROVEDORES.items() if ler_chave(cfg["chave"])}


class FalhaNoModelo(RuntimeError):
    """Nenhum modelo respondeu, ou a resposta não serviu. A mensagem já é própria para mostrar na tela."""


@dataclass
class Resposta:
    conteudo: object          # texto, ou objeto Pydantic já validado
    modelo: str
    tok_entrada: int          # soma de todas as chamadas feitas, inclusive as de correção
    tok_saida: int
    latencia: float
    custo: float
    correcoes: int = 0        # quantas vezes o modelo precisou refazer o JSON
    do_cache: bool = False


def _candidatos(tarefa, modelo=None):
    """Pares (provedor, modelo) da tarefa que têm chave. 'modelo' força um só, no formato 'provedor:modelo'."""
    pares = [m.split(":", 1) for m in ([modelo] if modelo else MODELOS[tarefa])]
    pares = [(p, m) for p, m in pares if p in clientes]
    if not pares:
        raise FalhaNoModelo("Nenhuma chave de API encontrada. Copie .env.example para .env e preencha GROQ_API_KEY.")
    return pares


def _mensagem_de_falha(erro):
    """Traduz o erro técnico em uma frase que a pessoa entende."""
    codigo = getattr(erro, "status_code", None)
    if codigo == 429:
        minutos = math.ceil(_espera(erro, 0) / 60)
        return ("O limite de uso gratuito do modelo foi atingido. Tente de novo em "
                + ("um minuto." if minutos <= 1 else f"cerca de {minutos} minutos."))
    if codigo in (401, 403):
        return "A chave de API foi recusada. Confira o arquivo .env."
    if codigo == 413:
        return "O arquivo ficou grande demais para o modelo. Envie uma foto menor ou só a página da conta."
    if codigo is None:
        return "Não foi possível conectar ao modelo. Confira a internet e tente de novo."
    return f"O modelo está indisponível agora (erro {codigo}). Tente de novo em instantes."


def _espera(erro, tentativa):
    """Segundos até a próxima tentativa: retry-after do provedor ou, sem ele, um sorteio que cresce."""
    try:
        return float(erro.response.headers["retry-after"]) + 0.5
    except Exception:
        return random.uniform(0.5, 2 ** (tentativa + 1))


def _chamar(provedor, modelo, etiqueta, tentativas, **args):
    """Uma chamada com novas tentativas para erros temporários. Devolve (resposta da API, hora de início)."""
    for t in range(tentativas):
        inicio = time.time()
        try:
            return clientes[provedor].chat.completions.create(model=modelo, timeout=60, **args), inicio
        except Exception as erro:
            codigo = getattr(erro, "status_code", None)
            uso.registrar(provedor, modelo, 0, 0, time.time() - inicio, f"erro {codigo or type(erro).__name__}", etiqueta)
            espera = _espera(erro, t)
            if codigo not in REPETIR or t == tentativas - 1 or espera > ESPERA_MAXIMA:
                raise
            print(f"[{modelo}] erro {codigo}; nova tentativa em {espera:.1f} s")
            time.sleep(espera)


def _montar(conteudo, sistema, historico=None):
    """Lista de mensagens: sistema, histórico da conversa e a mensagem nova."""
    return ([{"role": "system", "content": sistema}] + list(historico or [])
            + [{"role": "user", "content": conteudo}])


def _ler_json(texto):
    """Lê o objeto JSON da resposta, mesmo cercado de texto ou de blocos de código."""
    achado = re.search(r"\{.*\}", texto or "", re.S)
    if not achado:
        raise ValueError("a resposta não tem um objeto JSON")
    return json.loads(achado.group(0))


def _erros(erro):
    """Erros de validação em uma linha ('campo: problema'), para devolver ao modelo."""
    if isinstance(erro, ValidationError):
        return "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in erro.errors()[:8])
    return f"JSON inválido ({erro})"


def extrair(conteudo, esquema, sistema, modelo=None, max_tokens=1500, tentativas=4, max_correcoes=2,
            usar_cache=True, etiqueta="extracao"):
    """Envia texto e imagens e devolve uma Resposta cujo conteúdo é um objeto da classe Pydantic 'esquema'."""
    sistema += ("\n\nResponda somente com um objeto JSON que siga este JSON Schema, com todas as chaves presentes:\n"
                + json.dumps(esquema.model_json_schema(), ensure_ascii=False))
    mensagens = _montar(conteudo, sistema)
    impressao = hashlib.sha256(json.dumps([modelo, mensagens]).encode()).hexdigest()
    if usar_cache and impressao in CACHE:
        return Resposta(**{**vars(CACHE[impressao]), "latencia": 0.0, "custo": 0.0, "do_cache": True})

    falha = None
    for provedor, nome in _candidatos("visao", modelo):
        conversa, entrada, saida, latencia = list(mensagens), 0, 0, 0.0
        for correcoes in range(max_correcoes + 1):
            try:
                r, inicio = _chamar(provedor, nome, etiqueta, tentativas, messages=conversa, max_tokens=max_tokens,
                                    temperature=0, response_format={"type": "json_object"})
            except Exception as erro:
                falha = _mensagem_de_falha(erro)
                break                                              # tenta o próximo modelo da lista
            tempo, texto = time.time() - inicio, r.choices[0].message.content or ""
            entrada, saida, latencia = entrada + r.usage.prompt_tokens, saida + r.usage.completion_tokens, latencia + tempo
            uso.registrar(provedor, nome, r.usage.prompt_tokens, r.usage.completion_tokens, tempo, etiqueta=etiqueta)
            try:
                objeto = esquema.model_validate(_ler_json(texto))
            except (ValidationError, ValueError) as erro:
                falha = "O modelo não conseguiu organizar os dados desta conta. Tente uma foto mais nítida."
                conversa += [{"role": "assistant", "content": texto},
                             {"role": "user", "content": f"Esse JSON não segue o esquema. Erros: {_erros(erro)}. "
                                                         "Responda de novo só com o objeto JSON corrigido."}]
                continue
            resposta = Resposta(objeto, nome, entrada, saida, latencia, uso.custo(nome, entrada, saida), correcoes)
            if len(CACHE) >= TAMANHO_CACHE:
                CACHE.pop(next(iter(CACHE)))                       # descarta a mais antiga
            CACHE[impressao] = resposta
            return resposta
    raise FalhaNoModelo(falha)


def conversar(pergunta, sistema, historico=None, modelo=None, max_tokens=1500, tentativas=3, info=None,
              etiqueta="conversa"):
    """Gerador com a resposta em pedaços (streaming). Ao final, 'info' recebe modelo, tokens, latência e custo.

    A troca de modelo só acontece antes do primeiro pedaço: depois, o texto já está na tela.
    """
    mensagens, info, falha = _montar(pergunta, sistema, historico), {} if info is None else info, None
    for provedor, nome in _candidatos("conversa", modelo):
        try:
            stream, inicio = _chamar(provedor, nome, etiqueta, tentativas, messages=mensagens, max_tokens=max_tokens,
                                     temperature=0, stream=True, stream_options={"include_usage": True})
        except Exception as erro:
            falha = _mensagem_de_falha(erro)
            continue
        texto, primeiro, tokens = "", None, (0, 0)
        try:
            for pedaco in stream:
                if pedaco.usage:
                    tokens = (pedaco.usage.prompt_tokens, pedaco.usage.completion_tokens)
                delta = pedaco.choices[0].delta.content if pedaco.choices else None
                if delta:
                    primeiro = primeiro or time.time() - inicio
                    texto += delta
                    yield delta
        except Exception as erro:
            uso.registrar(provedor, nome, *tokens, time.time() - inicio, f"interrompida {type(erro).__name__}", etiqueta)
            raise FalhaNoModelo("A resposta foi interrompida no meio. Envie a pergunta de novo.") from erro
        latencia = time.time() - inicio
        uso.registrar(provedor, nome, *tokens, latencia, "ok" if texto else "vazia", etiqueta)
        if not texto:
            falha = "O modelo devolveu uma resposta vazia. Envie a pergunta de novo."
            continue
        info.update(modelo=nome, tok_entrada=tokens[0], tok_saida=tokens[1], latencia=latencia, primeiro=primeiro,
                    custo=uso.custo(nome, *tokens), texto=texto)
        return
    raise FalhaNoModelo(falha)


def transcrever(caminho, etiqueta="transcricao"):
    """Transcreve um áudio em português e devolve o texto."""
    falha = None
    for provedor, nome in _candidatos("transcricao"):
        inicio = time.time()
        try:
            with open(caminho, "rb") as f:
                r = clientes[provedor].audio.transcriptions.create(
                    model=nome, file=(Path(caminho).name, f.read()), language="pt", timeout=120)
        except Exception as erro:
            falha = _mensagem_de_falha(erro)
            uso.registrar(provedor, nome, 0, 0, time.time() - inicio,
                          f"erro {getattr(erro, 'status_code', None) or type(erro).__name__}", etiqueta)
            continue
        uso.registrar(provedor, nome, 0, 0, time.time() - inicio, etiqueta=etiqueta,
                      valor=uso.custo_audio(nome, _duracao(caminho)))
        return r.text.strip()
    raise FalhaNoModelo(falha)


def _duracao(caminho):
    """Segundos de um áudio WAV (o formato do microfone). Em outros formatos, assume o mínimo cobrado, 10 s."""
    try:
        import wave
        with wave.open(str(caminho)) as w:
            return w.getnframes() / w.getframerate()
    except Exception:
        return 10
