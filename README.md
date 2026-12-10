# Jarvis — assistente de voz em português para Windows

Um assistente de voz que fica rodando em segundo plano no Windows, escuta em português do Brasil e responde falando.
Você chama com **"Hey Jarvis"** ou com **duas palmas**, faz o pedido e ele executa: abre e fecha programas,
pesquisa no Google e no YouTube, mexe no volume, diz a hora e conversa sobre qualquer assunto usando o
**Claude Code** como cérebro.

> Projeto pessoal e de estudo, feito por um estudante de Engenharia de Software com a ajuda do Claude (Anthropic).
> É simples de propósito: um punhado de arquivos Python que dá para ler e mudar.

## O que ele faz

| Função | Como pedir (exemplos) |
|---|---|
| Acordar | "Hey Jarvis" ou duas palmas |
| Hora e data | "que horas são?", "que dia é hoje?" |
| Abrir programas (qualquer um instalado) | "abre o Chrome", "abre o Chrome, o Obsidian e o WhatsApp" |
| Fechar programas (sem forçar: se houver algo sem salvar, o programa pergunta) | "fecha o Word", "fecha o Chrome e o bloco de notas" |
| Pesquisar | "pesquisa no Google receita de bolo", "coloca Linkin Park no YouTube" |
| Volume | "aumenta o volume", "abaixa o volume", "volume em 30", "mudo" |
| Parar de falar | "para", "chega", "silêncio" — ou simplesmente fale por cima dele |
| Conversar / tarefas no PC | qualquer outra coisa vai para o Claude Code (pode ler arquivos, programar, abrir sites) |
| Praticar inglês | "vamos praticar inglês" (vira professor de nível iniciante) |
| Dormir / desligar | "pode dormir" / "desligar completamente" (ou pelo ícone na bandeja) |

Ele também:

- dorme sozinho após 60 s sem pedidos e, dormindo, **não transcreve a conversa da sala**;
- espera você terminar a frase (1,1 s de silêncio) e junta pedaços quando você faz uma pausa no meio;
- para de falar e de "pensar" quando você fala por cima, e escuta a frase inteira antes de responder;
- mostra o estado num ícone colorido na bandeja do Windows (cinza = dormindo, azul = ouvindo, laranja = trabalhando, vermelho = pausado).

## Como funciona

```
microfone ──► detector "Hey Jarvis" (openWakeWord) / duas palmas (palmas.py)
                 │ acordou
                 ▼
          fala ► texto: ElevenLabs Scribe na nuvem (~0,7 s)  ou  Whisper small local (~3 s, reserva)
                 │
                 ├─► comandos fixos, resposta na hora (hora, abrir, fechar, pesquisar, volume)
                 │
                 └─► Claude Code (`claude -p`, com o login do usuário)  ─► reserva: Ollama local
                                  │
                                  ▼
                 texto ► voz: Microsoft Antônio neural (edge-tts)  ─► reserva: voz "Maria" do Windows
```

| Arquivo | O que tem |
|---|---|
| `jarvis_fundo.py` | programa principal: microfone, estados (dormindo/ouvindo), cérebro, voz, ícone na bandeja |
| `apps.py` | acha qualquer programa instalado pelo nome falado (Menu Iniciar + apps da Microsoft Store) |
| `comandos.py` | pesquisar no Google/YouTube, volume e fechar programa |
| `palmas.py` | detector de duas palmas (sem modelo de IA, só pelo volume do som) |
| `ouvido_nuvem.py` | reconhecimento de voz na nuvem (ElevenLabs), com volta automática para o Whisper local |
| `falas.py` | hora por extenso |

## Requisitos

- Windows 10 ou 11 com microfone e caixa de som (feito e testado num notebook i5 sem placa de vídeo).
- [Python 3.11 ou mais novo](https://www.python.org/downloads/).
- [ffmpeg](https://www.gyan.dev/ffmpeg/builds/) (`winget install Gyan.FFmpeg`).
- [Claude Code](https://docs.claude.com/en/docs/claude-code) instalado e com login feito (`claude` no terminal). É o "cérebro" das conversas.
- Internet para a voz neural e para o reconhecimento na nuvem (sem internet ele usa a voz do Windows e o Whisper local).
- Opcional: [Ollama](https://ollama.com) com `qwen2.5:3b`, como cérebro reserva se o Claude falhar.
- Opcional: conta grátis no [ElevenLabs](https://elevenlabs.io) para o reconhecimento de voz mais rápido e preciso.

## Instalação

```powershell
git clone https://github.com/celiorobertomello05/jarvis-assistente-de-voz.git
cd jarvis-assistente-de-voz
python -m pip install -r requirements.txt
python -c "import openwakeword.utils as u; u.download_models(['hey_jarvis'])"
copy jarvis_config.exemplo.json jarvis_config.json
```

Abra o `jarvis_config.json` e coloque o seu nome (e, se quiser, a pasta do seu Obsidian e dos seus projetos).

### Reconhecimento na nuvem (opcional, recomendado)

1. Crie uma chave em elevenlabs.io → Developers → API Keys, com a permissão **Speech to Text** ligada.
2. Salve a chave como variável de usuário do Windows (ela não fica em nenhum arquivo do projeto):

```powershell
setx ELEVENLABS_API_KEY "sua_chave_aqui"
```

Sem a chave, o Jarvis usa só o Whisper local. O áudio só vai para a nuvem com o Jarvis **acordado**.

## Como usar

```powershell
pythonw jarvis_fundo.py
```

Ou dê dois cliques em `iniciar_jarvis.bat`. Para abrir junto com o Windows, coloque um atalho desse `.bat`
na pasta que abre com `Win + R` → `shell:startup`.

Na primeira vez ele baixa o modelo Whisper `small` (~500 MB), então demora um pouco. O que ele ouve e faz fica
no arquivo `jarvis.log`.

## Ajustes (variáveis de ambiente, todas opcionais)

| Variável | Padrão | Para quê |
|---|---|---|
| `JARVIS_PALMAS` | `1` | `0` desliga o acordar por palmas |
| `JARVIS_PALMA_LIMIAR` | `0.30` | suba se acordar sozinho com barulhos, desça se não ouvir as palmas |
| `JARVIS_STT_NUVEM` | `1` | `0` usa só o Whisper local |
| `JARVIS_TERMOS` | lista de nomes | palavras que a nuvem deve reconhecer bem, separadas por `;` |
| `JARVIS_STT` | `small` | modelo Whisper local (`base` é mais rápido e erra mais) |
| `JARVIS_PAUSA_MS` | `1100` | silêncio que marca o fim da sua frase |
| `JARVIS_INTERROMPER` | `0.05` | volume para interromper a fala dele |
| `JARVIS_VOZ_EDGE` | `pt-BR-AntonioNeural` | outra voz neural (ex.: `pt-BR-FranciscaNeural`) |
| `JARVIS_MODELO` | padrão do Claude Code | `sonnet`, `haiku` ou `opus` |
| `JARVIS_MODO` | `medio` | `total` libera todas as ferramentas do Claude (cuidado) |

## Segurança

- No modo padrão o Claude só pode ler arquivos, pesquisar na web, editar/criar arquivos, abrir programas e rodar
  alguns comandos de programação. Nada de apagar, enviar mensagens ou `git push`.
- "Fechar programa" nunca força: é o mesmo que clicar no X.
- Chaves de API ficam em variáveis do Windows, nunca no código. `jarvis_config.json` e `jarvis.log` ficam fora do Git.

## Como foi feito

Tudo começou com um chat de prática de inglês e virou um assistente de voz. O desenvolvimento foi feito em
conversa com o **Claude** (Claude Code, da Anthropic): eu dizia o que queria e testava por voz, e o Claude
escrevia e ajustava o código, media o desempenho e registrava as decisões no meu Obsidian. Algumas etapas:

1. Versão no navegador → versão em segundo plano, com ícone na bandeja.
2. Cérebro: Claude Code com o login do próprio usuário (sem chave de API), com Ollama como reserva.
3. Voz: testamos clonagem de voz (Chatterbox, XTTS, VoiceStudio, ElevenLabs). Na CPU do notebook nenhuma
   ficou rápida o bastante para conversa (~9 s de processamento por 1 s de fala), então ficou a voz neural
   Antônio da Microsoft.
4. Acordar: palavra transcrita → detector de som "Hey Jarvis" (openWakeWord) → também duas palmas.
5. Ouvido: Whisper `small` local (medido: 2,8 s por frase com 6 threads; `medium` levava 9,7 s) e depois
   ElevenLabs Scribe na nuvem (~0,7 s e menos erros), com o local de reserva.
6. Interrupção, junção de frases, comandos fixos para não depender da IA no que é simples.

## Ideias para o futuro

Lembretes e listas, memória com busca no Obsidian (RAG), bateria e desempenho do PC, ler PDFs, editar código
por voz só em pastas autorizadas, modo totalmente offline.

## Licença

MIT — use, estude e modifique à vontade.
