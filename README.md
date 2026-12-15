# Conta Clara

Aplicativo que lê contas de luz, água e internet — em foto ou PDF —, organiza os valores por mês e alerta quando identifica algo fora do padrão. Também responde a perguntas sobre as contas por texto ou áudio.

Trabalho final da disciplina Desenvolvimento de Aplicações Interativas com LLMs Multimodais, da PUC Minas.

Autoria: Nathália Maria Lima Oliveira.

![Conta lida e pronta para conferir](docs/leitura.png)

## O que ele faz

1. **Enviar conta:** o modelo de visão lê a foto ou o PDF e retorna os dados organizados. O aplicativo verifica se os valores fecham — por exemplo, se a soma dos itens corresponde ao total —, indica os pontos que exigem atenção e só salva após a confirmação da pessoa usuária. Se a soma dos itens não corresponder ao total, a conta só poderá ser salva após a correção.
2. **Minhas contas:** reúne tabela, gráficos e alertas. Cada conta é comparada à mediana dos seis meses anteriores.
3. **Perguntar:** permite conversar sobre as contas salvas, com entrada por texto ou áudio, resposta por voz opcional e seleção do tipo de memória.

| Alertas do mês | Conversa | Aviso de erro: limite de uso |
|---|---|---|
| ![Alertas](docs/contas.png) | ![Conversa](docs/conversa.png) | ![Limite de uso atingido](docs/erro_limite.png) |

## Como instalar e rodar

Precisa do Python 3.10 ou mais novo (testado no 3.13, Windows 11) e de uma chave gratuita do Groq: <https://console.groq.com/keys>.

Baixe o projeto:

```powershell
git clone https://github.com/nathaliamariaL/trabalho-final.git
cd trabalho-final
```

Crie o ambiente virtual e instale as dependências:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
copy .env.example .env
```

No Linux ou no macOS, troque `.venv\Scripts\python` por `.venv/bin/python` e `copy` por `cp`.

Abra o `.env` e preencha `GROQ_API_KEY`. Depois:

```powershell
.venv\Scripts\python app/app.py
```

Acesse <http://127.0.0.1:7860>. Para experimentar, clique em **Carregar contas de exemplo** na segunda aba e depois leia `luz_consumo_alto.jpg` na primeira.

O plano gratuito do Groq permite até 200 mil tokens por dia no modelo de visão, o que equivale a aproximadamente 70 contas. Quando o limite é atingido, o aplicativo informa em quanto tempo é possível tentar novamente. Com `GEMINI_API_KEY` ou `OPENAI_API_KEY` no `.env`, o respectivo provedor é usado como reserva.

## Como funciona

```mermaid
flowchart LR
    A[Foto ou PDF] --> B[documentos.py<br>texto do PDF ou imagem reduzida]
    B --> C[Modelo de visão<br>qwen3.8-27b]
    C --> D[Pydantic<br>formato]
    D --> E[validacao.py<br>os valores fecham?]
    E --> F{{Pessoa confere<br>e corrige}}
    F --> G[(Navegador<br>histórico cifrado)]
    G --> H[alertas.py<br>cálculo em Python]
    G --> I[conversa.py<br>contas + memória]
    J[Pergunta em texto<br>ou áudio] --> I
    I --> K[gpt-oss-120b] --> L[Resposta em texto<br>ou voz]
```

| Pasta | Conteúdo |
|---|---|
| `app/` | Interface em Gradio. Só orquestra: não tem regra nem chama modelo direto. |
| `src/` | `cliente.py` (chamadas, novas tentativas, reserva, registro de uso), `documentos.py`, `extracao.py`, `esquemas.py`, `validacao.py`, `alertas.py`, `historico.py`, `conversa.py`, `audio.py`, `tela.py`, `config.py`, `prompts.py`, `uso.py` |
| `prompts/` | Prompts versionados. O início de cada versão diz o que mudou. |
| `dados/exemplos/` | Contas fictícias, criadas por `avaliacao/gerar_contas.py`. |
| `avaliacao/` | Gabarito, scripts que medem e resultados em CSV. |
| `testes/` | Testes das regras, sem usar a API. |

## Testes e avaliação

```powershell
.venv\Scripts\python -m unittest discover testes
.venv\Scripts\python avaliacao/avaliar_extracao.py
.venv\Scripts\python avaliacao/avaliar_conversa.py
```

- `testes`: regras de conferência, alertas, histórico e formulário. Não gasta cota.
- `avaliar_extracao.py`: lê 21 documentos e compara com o gabarito, campo a campo. Se a cota acabar, rode de novo: ele continua de onde parou.
- `avaliar_conversa.py`: 13 perguntas com a resposta esperada, incluindo premissa falsa, assunto fora do tema e tentativa de burlar as instruções.

<!-- RESULTADOS -->
| Medição | Resultado | Custo médio |
|---|---|---|
| Leitura, prompt v1 | 159 de 161 campos; 19 de 21 documentos sem erro | US$ 0,0032 por conta |
| Conversa, gpt-oss-120b, prompt v1 | 12 de 13 | US$ 0,0008 por pergunta |
| Conversa, gpt-oss-120b, prompt v2 (em uso) | 13 de 13 | US$ 0,0011 por pergunta |
| Conversa, gpt-oss-20b, prompt v2 | 12 de 13 | US$ 0,0006 por pergunta |

São conjuntos pequenos e os prompts v2 foram ajustados depois de ver os erros neles. Os números servem para comparar versões, não para prever o acerto com contas reais.

## Privacidade e segurança

- As contas do repositório são fictícias. Antes de enviar uma conta real, cubra nome, CPF, endereço e código do cliente: a imagem vai para a API do provedor. Em PDF com texto, CPF, e-mail e CEP são mascarados antes do envio; em imagem, não.
- As contas salvas ficam só no navegador, cifradas com uma chave local (`dados/privados/`, fora do repositório). Para apagá-las, use **Apagar todas**.
- A resposta em voz envia o texto da resposta ao serviço de voz da Microsoft (`edge-tts`). Vem desligada.
- As chaves ficam só no `.env`, que está no `.gitignore`.

## Limitações

- O modelo pode trocar um dígito sem que a conferência perceba, sobretudo no gráfico de consumo em fotos ruins. Por isso a pessoa confere antes de salvar.
- Só foi avaliado com contas fictícias. Os modelos das concessionárias reais variam mais.
- O aplicativo lê no máximo duas páginas por PDF.
- O histórico não passa de um navegador para outro.

## Créditos

- Partes de `src/` (`cliente.py`, `uso.py`, `prompts.py`, `audio.py`, `documentos.py`) foram adaptadas do projeto usado na disciplina.
- Bibliotecas: Gradio, OpenAI SDK, Pydantic, PyMuPDF, Pillow, pandas, python-dotenv e edge-tts.
- O uso de IA no desenvolvimento está em [REGISTRO_IA.md](REGISTRO_IA.md).
