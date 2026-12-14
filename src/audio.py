"""Voz: lê a resposta em voz alta. A transcrição (fala para texto) fica em src/cliente.py.

Usa o edge-tts, gratuito e sem chave. O texto da resposta sai do computador para esse serviço,
por isso a opção vem desligada na tela. Adaptado do projeto da disciplina.
"""
import re
import tempfile

from src.config import VOZ

MAX_CARACTERES = 900                            # respostas longas viram áudios longos: lê só o começo


def texto_para_fala(texto):
    """Tira os símbolos do Markdown, para a voz não ler asteriscos e barras."""
    t = re.sub(r"[*_#>`|]", " ", texto or "")
    t = re.sub(r"\s+", " ", t).strip()
    return t if len(t) <= MAX_CARACTERES else t[:MAX_CARACTERES].rsplit(".", 1)[0] + "."


def sintetizar(texto):
    """Gera um MP3 temporário com a fala e devolve o caminho; None se o serviço não responder."""
    fala = texto_para_fala(texto)
    if not fala:
        return None
    try:
        import edge_tts
        destino = tempfile.NamedTemporaryFile(suffix=".mp3", delete=False).name
        edge_tts.Communicate(fala, VOZ).save_sync(destino)
        return destino
    except Exception as erro:                   # sem internet, ou serviço fora do ar
        print(f"Síntese de fala indisponível: {type(erro).__name__}")
        return None
