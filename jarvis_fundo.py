"""Jarvis em segundo plano (sem navegador).
- Dormindo: só escuta a palavra "Jarvis". Quase não gasta CPU.
- "Jarvis" -> acorda e passa a ouvir seus pedidos (sem repetir "Jarvis").
- Fale por cima dele: ele cala, cancela o que estava fazendo e escuta você.
- "Jarvis" sozinho, com ele acordado: ele para tudo e diz "Sim, senhor?".
- "Jarvis, dormir" / "sessão acabou" -> volta a dormir (esquece a conversa).
- "Jarvis, desligar completamente" -> fecha o programa.
Cérebro: Claude Code (seu login, sem chave de API). Ouvido: Whisper local. Voz: Windows (Maria / Zira).
Reserva: se o Claude falhar, responde pelo Ollama (qwen2.5:3b). Comandos fixos sem IA: hora, data, abrir apps/pastas.
Variáveis opcionais: JARVIS_RAPIDO=1 (conversa curta pelo Ollama), JARVIS_MODO=medio|total, JARVIS_STT=small|base, JARVIS_MODELO=sonnet|haiku|opus,
JARVIS_INTERROMPER=0.05 (volume para interromper a fala; suba se ele se interromper sozinho).
Para rodar sem janela:  pythonw jarvis_fundo.py
"""
import hashlib
import json
import os
import queue
import re
import shutil
import socket
import struct
import subprocess
import threading
import time
import urllib.request
import wave

import numpy as np
import apps
import comandos
import falas
import ouvido_nuvem
import palmas
import pythoncom
import sounddevice as sd
import win32api
import win32com.client
import win32con
import win32gui
from faster_whisper import WhisperModel

PASTA = os.path.dirname(os.path.abspath(__file__))
LOG = os.path.join(PASTA, "jarvis.log")
MODO = os.environ.get("JARVIS_MODO", "medio").lower()
MODELO_STT = os.environ.get("JARVIS_STT", "small")
MODELO_IA = os.environ.get("JARVIS_MODELO", "")
LIMIAR_INTERROMPER = float(os.environ.get("JARVIS_INTERROMPER", "0.05"))
CLAUDE = shutil.which("claude") or "claude"
SEM_JANELA = 0x08000000  # CREATE_NO_WINDOW
# Cérebro local (Ollama): reserva se o Claude falhar + respostas rápidas para conversa curta.
OLLAMA_EXE = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Ollama", "ollama.exe")
OLLAMA_URL = "http://127.0.0.1:11434"
MODELO_LOCAL = os.environ.get("JARVIS_LOCAL", "qwen2.5:3b")
RAPIDO = os.environ.get("JARVIS_RAPIDO", "0") == "1"  # 1 = conversa curta pelo modelo local (medido: ~4,7 s, mais lento que o Claude)
# Dados pessoais ficam em jarvis_config.json (fora do Git). Modelo: jarvis_config.exemplo.json
CONFIG = {"nome": "o usuário", "tratamento": "senhor", "pasta_obsidian": "", "arquivo_regras": "", "pastas_projetos": []}
try:
    with open(os.path.join(PASTA, "jarvis_config.json"), encoding="utf-8") as _arq:
        CONFIG.update(json.load(_arq))
except (OSError, ValueError):
    pass
VOZ_CLONADA = os.path.join(PASTA, "voz_clonada")  # frases fixas pré-gravadas (opcional, JARVIS_VOZ=clonada)
USAR_VOZ_CLONADA = os.environ.get("JARVIS_VOZ_CLONADA", "1") != "0"
try:
    from openwakeword.model import Model as ModeloWake  # detector offline de "Hey Jarvis" (ouve o som, não o texto)
except Exception:
    ModeloWake = None
USAR_WAKE = ModeloWake is not None and os.environ.get("JARVIS_WAKE", "1") != "0"
LIMIAR_WAKE = float(os.environ.get("JARVIS_WAKE_LIMIAR", "0.4"))  # pico mínimo para confirmar o chamado
LIMIAR_WAKE_DIRETO = 0.6  # acima disso acorda só pelo som, sem esperar a transcrição
USAR_PALMAS = os.environ.get("JARVIS_PALMAS", "1") != "0"  # duas palmas acordam (palmas.py); 0 = desligado
LIMIAR_PALMA = float(os.environ.get("JARVIS_PALMA_LIMIAR", "0.30"))
TAXA = 16000
BLOCO = int(TAXA * 0.03)  # 30 ms

RE_JARVIS = re.compile(r"j[aá]r?v[ií]s|j[aá]rb[aá]s|j[aá]rv[aá]s|g[aá]rvis|j[aá]rv[eé][sz]", re.I)
RE_DORMIR = re.compile(r"sess[ãa]o (acabou|encerrada|terminou)|encerrar (a )?sess[ãa]o|\bdormir\b|\bdescansar\b|"
                       r"\bdesligar\b|\bdesliga\b|\bdesativar\b|\bmorre\b|\bchega\b|\bsil[êe]ncio\b|"
                       r"\btchau\b|at[ée] logo|fica quieto|pode parar|"
                       r"session (is )?(over|ended)|go to sleep", re.I)
RE_DESLIGAR = re.compile(r"desligar completamente|desligar de vez|encerrar o programa|fechar o jarvis", re.I)
TEMPO_DORMIR = 60  # segundos sem pedido para dormir sozinho
FIM_FRASE_DORMINDO = 20  # blocos de 30 ms de silêncio (0,6 s): acorda rápido
FIM_FRASE_ACORDADO = int(os.environ.get("JARVIS_PAUSA_MS", "1100")) // 30  # acordado, espera a pausa natural da fala
# Frase natural (não lista de palavras): lista solta faz o Whisper "ouvir" essas palavras no ruído.
DICA = os.environ.get("JARVIS_DICA", "Conversa em português do Brasil com o assistente Jarvis, que abre programas como o Chrome, o Obsidian e o Roblox Studio.")

SISTEMA = """Você é o Jarvis, assistente de voz de {NOME}, brasileiro, no computador dele (Windows). Chame-o de "{TRATAMENTO}".
Suas respostas serão FALADAS em voz alta, frase por frase, enquanto você escreve: comece direto, sem preâmbulo.
Seja curto (1 a 3 frases), sem markdown, sem listas, sem emojis, sem caminhos longos.
Fale em português do Brasil. Faça o que ele pedir usando suas ferramentas e depois diga em uma frase o que fez.
Se a ação for arriscada (apagar, enviar mensagem, comprar, mexer em configurações) e estiver negada, diga que precisa que ele faça ou mude o modo.
MODO PROFESSOR DE INGLÊS: se ele pedir para praticar inglês, vire professor para iniciante absoluto (nível A0, foco no verbo to be).
Nesse modo responda em linhas: "EN: frase simples em inglês" e depois "PT: tradução e, se ele errou, a correção em uma linha". Termine com uma pergunta simples em inglês.
Se ele pedir para sair do modo inglês, volte ao normal.
Ao entrar no modo professor escreva a marca #EN (o microfone passa a ouvir inglês); ao sair, #PT.
{TRABALHO}{OBSIDIAN}ABRIR PROGRAMAS: você pode abrir qualquer programa, site ou pasta com a ferramenta PowerShell usando Start-Process (ex.: Start-Process chrome "https://www.google.com/search?q=gatos"; Start-Process "obsidian://open"). Para app da Loja (ex.: Claude, WhatsApp) descubra o AppID com Get-StartApps e abra com Start-Process "shell:AppsFolder\\<AppID>". "Cloud" ou "Cláudio" na fala quase sempre é o app Claude. Se ele pedir para abrir e fazer algo (ex.: "abre o Chrome e pesquisa tal coisa"), abra já no endereço certo. Não feche programas nem mexa em configurações sem ele pedir.
A fala dele vem de reconhecimento de voz e pode ter erros de transcrição: seja tolerante.
Se uma mensagem dele chegar no meio de uma tarefa, é porque ele te interrompeu: atenda o pedido novo."""
_trabalho = "TRABALHO COM ARQUIVOS E CÓDIGO: quando ele pedir para trabalhar, refatorar, corrigir ou criar algo em um aplicativo, pasta ou arquivo, "
if CONFIG["arquivo_regras"]:
    _trabalho += "primeiro leia as regras de código dele em %s e siga-as. " % CONFIG["arquivo_regras"]
if CONFIG["pastas_projetos"]:
    _trabalho += "Os projetos ficam em %s. " % ", ".join(CONFIG["pastas_projetos"])
_trabalho += 'Se o nome da pasta for ambíguo, procure com Glob antes de perguntar. Ao receber um pedido de trabalho, a PRIMEIRA frase deve ser a confirmação falada, por exemplo: "Sim, senhor, vou revisar o projeto tal e fazer as alterações que o senhor pediu." (cite o nome do projeto e o que vai fazer, em uma frase só). Em seguida trabalhe dentro da pasta do projeto. Depois de alterar, rode o programa ou os testes para conferir que funciona e corrija se der erro. Git só local (commit sim, push nunca). No fim diga em 1 ou 2 frases o que mudou e o que ficou pendente. Nunca apague arquivos.' + "\n"
_obsidian = ""
if CONFIG["pasta_obsidian"]:
    _obsidian = ("O Obsidian dele fica em %s. Quando ele pedir para ler/continuar um projeto, abra a 00_Indice.md do assunto, "
                 "leia o histórico, resuma em 2 frases e continue de onde parou. No fim registre o que fez na nota de histórico.\n"
                 % CONFIG["pasta_obsidian"])
SISTEMA = (SISTEMA.replace("{NOME}", CONFIG["nome"]).replace("{TRATAMENTO}", CONFIG["tratamento"])
           .replace("{TRABALHO}", _trabalho).replace("{OBSIDIAN}", _obsidian))

estado = {"ativo": False, "lang": "pt", "ultimo": 0.0, "pausado": False, "wake_pico": (0.0, 0.0), "acordou_em": 0.0, "usuario_falando": False}


def log(msg):
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(time.strftime("%H:%M:%S ") + msg + "\n")


# ---------------------------------------------------------------- voz
VOZ_MOTOR = os.environ.get("JARVIS_VOZ", "edge")  # "edge" = voz neural natural (internet) | "clonada" = frases pré-gravadas + Maria | "maria"
VOZES_EDGE = {"pt": os.environ.get("JARVIS_VOZ_EDGE", "pt-BR-AntonioNeural"), "en": "en-US-GuyNeural"}
CACHE_VOZ = os.path.join(PASTA, "voz_cache")


def achar_ffmpeg():
    import shutil
    achado = shutil.which("ffmpeg")
    if achado:
        return achado
    import glob
    for padrao in (os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WinGet\Packages\Gyan.FFmpeg*\**\bin\ffmpeg.exe"),):
        for arq in glob.glob(padrao, recursive=True):
            return arq
    return None


class Voz:
    """Uma única voz por vez: gerador (prepara a próxima frase enquanto a atual toca) + tocador. calar() para na hora."""

    def __init__(self):
        self.fila_texto = queue.Queue()
        self.fila_audio = queue.Queue()
        self.geracao = 0
        self.pendentes = 0
        self.trava = threading.Lock()
        self.ffmpeg = achar_ffmpeg()
        self.edge_ok = VOZ_MOTOR == "edge" and self.ffmpeg is not None
        os.makedirs(CACHE_VOZ, exist_ok=True)
        threading.Thread(target=self._gerar, daemon=True).start()
        threading.Thread(target=self._rodar, daemon=True).start()

    @property
    def falando(self):
        return self.pendentes > 0

    def _fechar(self, n=1):
        with self.trava:
            self.pendentes = max(0, self.pendentes - n)

    @staticmethod
    def _como_texto(texto):
        return " ".join(texto[:-1]) + ", " + texto[-1] + "." if isinstance(texto, list) else texto

    def _sintetizar_edge(self, texto, lang):
        """Voz neural da Microsoft (edge-tts) -> float32 mono 24 kHz, com cache em disco. None se falhar."""
        voz = VOZES_EDGE.get(lang, VOZES_EDGE["pt"])
        arq = os.path.join(CACHE_VOZ, hashlib.md5((voz + "|" + texto).encode("utf-8")).hexdigest()[:16] + ".wav")
        if os.path.exists(arq):
            with wave.open(arq, "rb") as w:
                return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768, w.getframerate()
        import asyncio
        import edge_tts

        async def baixar():
            mp3 = b""
            async for pedaco in edge_tts.Communicate(texto, voz).stream():
                if pedaco["type"] == "audio":
                    mp3 += pedaco["data"]
            return mp3

        mp3 = asyncio.run(asyncio.wait_for(baixar(), 12))
        if not mp3:
            return None
        bruto = subprocess.run([self.ffmpeg, "-hide_banner", "-loglevel", "error", "-i", "pipe:0", "-ac", "1", "-ar", "24000",
                                "-f", "s16le", "-"], input=mp3, capture_output=True, creationflags=SEM_JANELA, timeout=20).stdout
        if not bruto:
            return None
        if len(texto) <= 120:
            with wave.open(arq, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(24000)
                w.writeframes(bruto)
        return np.frombuffer(bruto, dtype=np.int16).astype(np.float32) / 32768, 24000

    def _gerar(self):
        while True:
            texto, lang, geracao = self.fila_texto.get()
            if geracao != self.geracao:
                continue
            dados = None
            if self.edge_ok:
                try:
                    dados = self._sintetizar_edge(self._como_texto(texto), lang)
                except Exception as erro:
                    log("voz edge falhou, usando a Maria: %r" % (erro,))
            self.fila_audio.put((texto, lang, geracao, dados))

    def _rodar(self):
        pythoncom.CoInitialize()
        sapi = win32com.client.Dispatch("SAPI.SpVoice")
        vozes = {}
        todas = sapi.GetVoices()
        for i in range(todas.Count):
            nome = todas.Item(i).GetDescription()
            if "Maria" in nome:
                vozes["pt"] = todas.Item(i)
            if "Zira" in nome:
                vozes["en"] = todas.Item(i)
        sapi.Rate = 1
        while True:
            texto, lang, geracao, dados = self.fila_audio.get()
            try:
                if geracao != self.geracao:
                    continue
                if dados is not None:
                    self._tocar(dados[0], dados[1], geracao)
                elif VOZ_MOTOR == "clonada" and lang == "pt" and self._tocar_clonada(texto, geracao):
                    pass
                else:
                    if lang in vozes:
                        sapi.Voice = vozes[lang]
                    sapi.Speak(self._como_texto(texto), 1)  # 1 = assíncrono
                    while not sapi.WaitUntilDone(40):
                        if geracao != self.geracao:
                            sapi.Speak("", 3)  # 3 = assíncrono + apaga o que estava falando
                            break
            finally:
                if geracao == self.geracao:
                    self._fechar()

    def _tocar(self, dados, taxa, geracao):
        sd.play(dados, taxa)
        fim = time.time() + len(dados) / taxa + 0.25
        while time.time() < fim:
            if geracao != self.geracao:
                sd.stop()
                return
            time.sleep(0.03)

    def _tocar_clonada(self, texto, geracao):
        """Frases pré-gravadas na voz clonada (só com JARVIS_VOZ=clonada). Devolve False se não existirem."""
        pecas = texto if isinstance(texto, list) else [texto]
        arqs = [os.path.join(VOZ_CLONADA, hashlib.md5(p.encode("utf-8")).hexdigest()[:10] + ".wav") for p in pecas]
        if not all(os.path.exists(a) for a in arqs):
            return False
        try:
            trechos, taxa = [], None
            for arq in arqs:
                with wave.open(arq, "rb") as w:
                    taxa = w.getframerate()
                    trechos.append(np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768)
                    trechos.append(np.zeros(int(taxa * 0.04), dtype=np.float32))
            self._tocar(np.concatenate(trechos), taxa, geracao)
            return True
        except Exception as erro:
            log("erro voz clonada: %r" % (erro,))
            return False

    def dizer(self, texto, lang="pt"):
        with self.trava:
            self.pendentes += 1
        self.fila_texto.put((texto, lang, self.geracao))

    def calar(self):
        self.geracao += 1
        for fila in (self.fila_texto, self.fila_audio):
            while True:
                try:
                    fila.get_nowait()
                except queue.Empty:
                    break
        with self.trava:
            self.pendentes = 0
        try:
            sd.stop()
        except Exception:
            pass

    def esperar(self, limite=15):
        fim = time.time() + limite
        while self.falando and time.time() < fim:
            time.sleep(0.05)


# ---------------------------------------------------------------- cérebro (Claude Code)
def permissoes():
    if MODO == "total":
        return ["--permission-mode", "bypassPermissions"]
    return ["--allowedTools",
            "Read,Glob,Grep,WebSearch,WebFetch,Edit,Write,"
            "Bash(start:*),Bash(explorer:*),Bash(dir:*),Bash(ls:*),Bash(date:*),"
            "PowerShell(Start-Process:*),PowerShell(Get-StartApps:*),"
            # programar: rodar e testar o código que ele escreveu (git só local, sem push)
            "Bash(mkdir:*),Bash(python:*),Bash(py:*),Bash(pip install:*),Bash(node:*),Bash(npm install:*),"
            "Bash(npm run:*),Bash(npm test:*),Bash(npx:*),Bash(flutter:*),Bash(dart:*),"
            "Bash(javac:*),Bash(java:*),Bash(mvn:*),"
            "Bash(git status:*),Bash(git diff:*),Bash(git log:*),Bash(git add:*),Bash(git commit:*),"
            "mcp__obsidian__get_vault_file,mcp__obsidian__get_vault_files,"
            "mcp__obsidian__list_vault_files,mcp__obsidian__get_vault_tree,"
            "mcp__obsidian__search_vault_simple,mcp__obsidian__search_vault,"
            "mcp__obsidian__get_vault_overview,mcp__obsidian__get_recent_files,"
            "mcp__obsidian__append_to_vault_file,mcp__obsidian__create_vault_file"]


def cortar(buf):
    """Separa frases completas do texto que vai chegando. Devolve [(frase, fim_de_linha)], resto."""
    partes = []
    while True:
        m = re.search(r"\n|[.!?…](?=\s)", buf)
        if not m:
            return partes, buf
        fim = m.end()
        partes.append((buf[:fim].strip(), buf[m.start()] == "\n"))
        buf = buf[fim:]


class Cerebro:
    """Mantém um Claude Code aberto enquanto o Jarvis está acordado e recebe a resposta aos pedaços."""

    def __init__(self):
        self.proc = None
        self.sid = None
        self.trava = threading.Lock()

    def iniciar(self):
        with self.trava:
            if self.proc and self.proc.poll() is None:
                return
            args = [CLAUDE, "-p", "--input-format", "stream-json", "--output-format", "stream-json",
                    "--verbose", "--include-partial-messages", "--append-system-prompt", SISTEMA] + permissoes()
            if MODELO_IA:
                args += ["--model", MODELO_IA]
            if self.sid:
                args += ["--resume", self.sid]
            self.proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
                                         cwd=os.path.expanduser("~"), creationflags=SEM_JANELA)

    def parar(self):
        with self.trava:
            p, self.proc = self.proc, None
        if p and p.poll() is None:
            p.kill()

    def esquecer(self):
        self.parar()
        self.sid = None

    def perguntar(self, texto, ao_trecho, cancelado):
        self.iniciar()
        p = self.proc
        msg = {"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": texto}]}}
        p.stdin.write(json.dumps(msg) + "\n")
        p.stdin.flush()
        buf, falou = "", False
        for linha in p.stdout:
            if cancelado.is_set():
                return
            try:
                d = json.loads(linha)
            except ValueError:
                continue
            if d.get("session_id"):
                self.sid = d["session_id"]
            tipo = d.get("type")
            if tipo == "stream_event":
                ev = d.get("event", {})
                delta = ev.get("delta", {})
                if ev.get("type") == "content_block_delta" and delta.get("type") == "text_delta":
                    partes, buf = cortar(buf + delta.get("text", ""))
                    for frase, fim_linha in partes:
                        ao_trecho(frase, fim_linha)
                        falou = True
            elif tipo == "result":
                if buf.strip():
                    ao_trecho(buf.strip(), True)
                    falou = True
                if not falou:
                    ao_trecho(d.get("result") or "Pronto, senhor.", True)
                return
        if not cancelado.is_set():
            raise RuntimeError("o Claude fechou")


SISTEMA_LOCAL = ("Você é o Jarvis, assistente de voz de %s, brasileiro. Chame-o de %s. " % (CONFIG["nome"], CONFIG["tratamento"]) +
                 "Responda em português do Brasil, em no máximo 2 frases curtas, sem markdown, listas ou emojis. "
                 "Se não souber, diga que não sabe; não invente.")


class Local:
    """Cérebro reserva/rápido: Ollama com modelo pequeno. Só liga o servidor quando precisa e o desliga ao dormir."""

    def __init__(self):
        self.proc = None
        self.hist = []

    def disponivel(self):
        return os.path.exists(OLLAMA_EXE)

    def _vivo(self):
        try:
            urllib.request.urlopen(OLLAMA_URL, timeout=1).read()
            return True
        except Exception:
            return False

    def _ligar(self):
        if self._vivo():
            return
        self.proc = subprocess.Popen([OLLAMA_EXE, "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                     creationflags=SEM_JANELA)
        for _ in range(60):
            if self._vivo():
                return
            time.sleep(0.25)
        raise RuntimeError("Ollama não ligou")

    def aquecer(self):
        """Liga o servidor e carrega o modelo na memória enquanto o senhor fala."""
        try:
            self._ligar()
            self._chamar("/api/generate", {"model": MODELO_LOCAL, "prompt": "", "keep_alive": "10m"}).read()
        except Exception as erro:
            log("aquecer ollama falhou: %r" % (erro,))

    def _chamar(self, caminho, corpo):
        req = urllib.request.Request(OLLAMA_URL + caminho, data=json.dumps(corpo).encode("utf-8"),
                                     headers={"Content-Type": "application/json"})
        return urllib.request.urlopen(req, timeout=120)

    def perguntar(self, texto, ao_trecho, cancelado):
        self._ligar()
        msgs = [{"role": "system", "content": SISTEMA_LOCAL}] + self.hist[-6:] + [{"role": "user", "content": texto}]
        resp = self._chamar("/api/chat", {"model": MODELO_LOCAL, "messages": msgs, "stream": True, "keep_alive": "10m",
                                          "options": {"num_ctx": 2048, "num_predict": 120, "temperature": 0.5}})
        buf, total = "", ""
        for linha in resp:
            if cancelado.is_set():
                resp.close()
                return
            d = json.loads(linha)
            pedaco = d.get("message", {}).get("content", "")
            total += pedaco
            partes, buf = cortar(buf + pedaco)
            for frase, fim_linha in partes:
                ao_trecho(frase, fim_linha)
            if d.get("done"):
                break
        if buf.strip():
            ao_trecho(buf.strip(), True)
        self.hist += [{"role": "user", "content": texto}, {"role": "assistant", "content": total.strip()}]

    def esquecer(self):
        self.hist = []

    def liberar(self):
        """Ao dormir: descarrega o modelo e fecha o servidor se foi o Jarvis que o ligou."""
        self.hist = []
        p, self.proc = self.proc, None
        if p and p.poll() is None:
            p.kill()


# Pedidos que precisam de ferramentas (arquivos, Obsidian, internet, código, inglês) vão sempre para o Claude.
RE_ACAO = re.compile(r"arquiv|pasta|projeto|c[oó]digo|refator|program|aplicativ|\bapp\b|obsidian|\bnota|abr[aei]|cri[ae]|"
                     r"apag|exclu|edit|\bler\b|leia|escrev|salv|pesquis|internet|not[ií]cia|ingl[eê]s|english|professor|"
                     r"pratic|continu|hist[oó]rico|faculdade|trabalh|roblox|flutter|python|java|git|instal|corrig|"
                     r"mande|envie|e-?mail|document|planilha|v[ií]deo|lembre|agenda", re.I)


def usar_local(texto):
    return (RAPIDO and local.disponivel() and estado["lang"] == "pt" and len(texto.split()) <= 14
            and not RE_ACAO.search(texto))


voz = Voz()
cerebro = Cerebro()
local = Local()
trabalho = {"thread": None, "cancelado": None, "texto": "", "falou": False, "inicio": 0.0, "interrompido": False}
JUNTAR_PEDIDO_S = 15  # se o senhor completa o pedido antes de eu responder, junto as duas partes


def ocupado():
    t = trabalho["thread"]
    return t is not None and t.is_alive()


def cancelar_trabalho():
    c = trabalho["cancelado"]
    if c is not None and not c.is_set() and ocupado():
        c.set()
        cerebro.parar()  # mantém o id da conversa: o próximo pedido continua de onde estava
        log("pedido anterior cancelado")
        if estado["ativo"]:  # já abre o Claude de novo (a partida leva ~5,6 s); o próximo pedido não espera
            threading.Thread(target=cerebro.iniciar, daemon=True).start()


def interromper():
    """O senhor falou por cima: cala, para o raciocínio e espera a frase inteira (ela vira o novo pedido)."""
    voz.calar()
    trabalho["interrompido"] = True
    cancelar_trabalho()
    estado["ultimo"] = time.time()
    log("interrompido pelo senhor")


def iniciar_trabalho(texto):
    if (trabalho["texto"] and (ocupado() or trabalho["interrompido"]) and not trabalho["falou"]
            and time.time() - trabalho["inicio"] < JUNTAR_PEDIDO_S):
        texto = trabalho["texto"] + " " + texto  # ele ainda não respondeu: é o mesmo pedido, completado
        log("juntei com o pedido anterior")
    cancelar_trabalho()
    cancelado = threading.Event()
    linha = {"lang": "pt"}

    def ao_trecho(frase, fim_linha):
        if cancelado.is_set():
            return
        if "#EN" in frase:
            estado["lang"] = "en"
        if "#PT" in frase:
            estado["lang"] = "pt"
        frase = re.sub(r"#EN|#PT|[*_`#]", "", frase).strip()
        m = re.match(r"^(EN|PT):\s*(.*)$", frase, re.S)
        if m:
            linha["lang"] = "en" if m.group(1) == "EN" else "pt"
            frase = m.group(2).strip()
        if frase:
            log("diz: " + frase[:150])
            trabalho["falou"] = True
            voz.dizer(frase, linha["lang"])
        if fim_linha:
            linha["lang"] = "pt"

    def rodar():
        try:
            if usar_local(texto):  # conversa curta: modelo local responde mais rápido
                try:
                    log("cérebro: local")
                    local.perguntar(texto, ao_trecho, cancelado)
                    return
                except Exception as erro:
                    if cancelado.is_set():
                        return
                    log("erro local, indo para o Claude: %r" % (erro,))
            try:
                cerebro.perguntar(texto, ao_trecho, cancelado)
            except (RuntimeError, OSError):
                if cancelado.is_set():
                    return
                cerebro.parar()
                cerebro.perguntar(texto, ao_trecho, cancelado)
        except Exception as erro:
            if not cancelado.is_set():
                log("erro claude: %r" % (erro,))
                cerebro.parar()
                try:
                    if not local.disponivel():
                        raise RuntimeError("sem modelo local")
                    voz.dizer("O Claude não respondeu, senhor. Vou usar o modelo local.")
                    local.perguntar(texto, ao_trecho, cancelado)
                except Exception as erro2:
                    log("erro local reserva: %r" % (erro2,))
                    voz.dizer("Desculpe, senhor, não consegui executar.")
        finally:
            estado["ultimo"] = time.time()

    t = threading.Thread(target=rodar, daemon=True)
    trabalho.update(thread=t, cancelado=cancelado, texto=texto, falou=False, inicio=time.time(), interrompido=False)
    t.start()


# ---------------------------------------------------------------- comandos fixos (sem IA, resposta na hora)
DIAS = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo"]
MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
         "novembro", "dezembro"]
HOME = os.path.expanduser("~")
# Só abre estas coisas (lista fixa e segura). O que não estiver aqui vai para o Claude.
ABRIR = {
    "chrome|navegador|google": ("o navegador", ["cmd", "/c", "start", "", "chrome"]),
    "vs code|vscode|visual studio code|código": ("o VS Code", ["cmd", "/c", "start", "", "code"]),
    "obsidian": ("o Obsidian", ["cmd", "/c", "start", "", "obsidian://open"]),
    "bloco de notas": ("o Bloco de Notas", ["notepad"]),
    "calculadora": ("a calculadora", ["calc"]),
    "explorador|explorer": ("o Explorador", ["explorer"]),
    "downloads": ("a pasta Downloads", ["explorer", os.path.join(HOME, "Downloads")]),
    "desktop|área de trabalho": ("a Área de Trabalho", ["explorer", os.path.join(HOME, "Desktop")]),
    "documentos": ("a pasta Documentos", ["explorer", os.path.join(HOME, "Documents")]),
    "terminal": ("o terminal", ["cmd", "/c", "start", "", "powershell"]),
}
RE_HORA = re.compile(r"que horas|horas s[aã]o|hora (é|certa)", re.I)
RE_DATA = re.compile(r"que dia (é )?hoje|data de hoje|dia da semana|que data", re.I)
RE_ABRIR = re.compile(r"^(por favor )?(abr[aeiu]r?|abre|iniciar?|inicia)\s+(o |a |os |as |meu |minha |um |uma )?(.+)$", re.I)


def comando_fixo(texto):
    """Devolve a frase a falar se o pedido for um comando fixo já executado; senão None."""
    t = texto.strip(" ,.:;!?")
    extra = comandos.tratar(t)  # pesquisar no Google/YouTube, volume, fechar programa (comandos.py)
    if extra:
        return extra
    if len(t.split()) > 10:  # cabe "abre o chrome, o obsidian e o claude"
        return None
    if RE_HORA.search(t):
        agora = time.localtime()
        return falas.pecas_hora(agora.tm_hour, agora.tm_min)  # lista de pedaços (voz clonada) ou texto (Maria)
    if RE_DATA.search(t):
        a = time.localtime()
        return "Hoje é %s, %d de %s, senhor." % (DIAS[a.tm_wday], a.tm_mday, MESES[a.tm_mon - 1])
    m = RE_ABRIR.match(t)
    if m:
        return abrir_varios(m.group(4))
    return None


RE_SEPARA_APPS = re.compile(r"\s*(?:,|\be\b|\btamb[eé]m\b)\s*(?:o |a |os |as |meu |minha )?", re.I)


def achar_para_abrir(alvo):
    """Função que abre um programa: primeiro a lista fixa, depois qualquer programa instalado."""
    alvo = alvo.strip(" ,.").lower()
    for chaves, (nome, cmd) in ABRIR.items():
        if re.fullmatch(chaves, alvo):
            def abrir_fixo(cmd=cmd, nome=nome):
                subprocess.Popen(cmd, creationflags=SEM_JANELA)
                return nome
            return abrir_fixo
    if apps.achar(alvo):
        return lambda: apps.abrir(alvo)
    return None


def abrir_varios(texto_alvos):
    """'chrome, obsidian e claude' -> abre os três. Se algum pedaço não for programa
    (ex.: 'chrome e pesquisa gatos'), devolve None para o Claude cuidar do pedido inteiro."""
    alvos = [a for a in RE_SEPARA_APPS.split(texto_alvos) if a.strip(" ,.")]
    aberturas = [achar_para_abrir(a) for a in alvos]
    if not aberturas or None in aberturas:
        return None
    nomes = [abertura() for abertura in aberturas]
    if len(nomes) == 1:
        return "Abrindo %s, senhor." % nomes[0]
    return "Abrindo %s e %s, senhor." % (", ".join(nomes[:-1]), nomes[-1])


# ---------------------------------------------------------------- comandos
def dormir(auto=False):
    cancelar_trabalho()
    trabalho["texto"] = ""
    voz.calar()
    cerebro.esquecer()
    local.liberar()
    estado.update(ativo=False, lang="pt")
    log("dormindo")
    voz.dizer("Sessão encerrada por inatividade." if auto else "Até logo, senhor. Estarei por aqui.")


def dormir_em_silencio():
    cancelar_trabalho()
    trabalho["texto"] = ""
    voz.calar()
    cerebro.esquecer()
    local.liberar()
    estado.update(ativo=False, lang="pt")


RE_PARAR = re.compile(r"(pode )?(para|pare|parar|chega|sil[eê]ncio|cala a boca|fica quieto|espera|aguarda)( a[ií])?"
                      r"( (por favor|jarvis|senhor))?", re.I)
RE_SAUDACAO = re.compile(r"^(e a[ií]|ei|oi|ol[aá]|hey|ok|e)\b[ ,.!?]*", re.I)  # "E Jarvis" = só chamou (log 00:51)


def sem_nome(texto, achou):
    """O pedido sem a palavra Jarvis, esteja ela no começo ('Jarvis, que horas são') ou no fim ('Que horas são, Jarvis?')."""
    resto = (texto[:achou.start()] + " " + texto[achou.end():]).strip(" ,.:;!?")
    return RE_SAUDACAO.sub("", resto).strip(" ,.:;!?")


def tratar(texto):
    if estado["pausado"]:
        return
    achou = RE_JARVIS.search(texto)
    curto = len(texto.split()) <= 6
    # só conta como chamado se "Jarvis" vier no começo da frase (ou a frase for curta): evita acordar quando ele só é citado
    if achou and not estado["ativo"]:
        # dormindo, só acorda com "Jarvis" sozinho (até "ei/oi/ok Jarvis") ou "Jarvis" + pedido conhecido (hora, data, abrir)
        resto = sem_nome(texto, achou)
        sozinho = len(texto.split()) <= 3
        pedido = bool(RE_HORA.search(resto) or RE_DATA.search(resto) or RE_ABRIR.search(resto))
        pico, quando = estado["wake_pico"]
        confirmado = (pico >= LIMIAR_WAKE and time.time() - quando < 6) if USAR_WAKE else True
        if (achou.start() > 14 and not pedido) or not (sozinho or pedido) or not confirmado:
            achou = None
    if RE_DESLIGAR.search(texto) and (achou or estado["ativo"]):
        cancelar_trabalho()
        voz.calar()
        cerebro.parar()
        local.liberar()
        voz.dizer("Desligando. Até mais, senhor.")
        voz.esperar()
        bandeja.remover()
        log("desligado")
        os._exit(0)
    if not estado["ativo"]:
        if not achou:
            return
        cmd = sem_nome(texto, achou)
        if cmd and RE_DORMIR.search(cmd) and curto:
            return  # "Jarvis, dormir" com ele já dormindo: nada a fazer
        estado.update(ativo=True, ultimo=time.time())
        log("acordou")
        threading.Thread(target=cerebro.iniciar, daemon=True).start()  # aquece enquanto você fala
        if RAPIDO and local.disponivel():
            threading.Thread(target=local.aquecer, daemon=True).start()
        if not cmd:
            voz.dizer("Olá, senhor. Tudo bem? Como posso ajudar?")
            return
        texto = cmd
    elif achou:
        resto = sem_nome(texto, achou)
        if not resto and time.time() - estado["acordou_em"] < 6:
            return  # o detector de som já acordou ele; é o mesmo chamado
        if not resto:  # chamou "Jarvis" com ele acordado: para tudo e escuta
            cancelar_trabalho()
            voz.calar()
            voz.dizer("Sim, senhor?")
            estado["ultimo"] = time.time()
            return
        texto = resto
    if RE_DORMIR.search(texto) and curto:
        dormir()
        return
    if RE_PARAR.fullmatch(texto.strip(" ,.:;!?")):  # "para", "chega", "silêncio": só cala, sem perguntar nada ao Claude
        cancelar_trabalho()
        trabalho["texto"] = ""
        voz.calar()
        estado["ultimo"] = time.time()
        log("parei a pedido do senhor")
        return
    estado["ultimo"] = time.time()
    log("pedido: " + texto)
    voz.calar()
    if estado["lang"] == "pt":
        resposta = comando_fixo(texto)
        if resposta:
            cancelar_trabalho()
            trabalho["texto"] = ""
            log("comando fixo: " + (" ".join(resposta) if isinstance(resposta, list) else resposta))
            voz.dizer(resposta)
            return
    iniciar_trabalho(texto)


# ---------------------------------------------------------------- ícone na bandeja do Windows
ESTADOS_ICONE = {"pausado": (200, 40, 40), "dormindo": (130, 130, 130), "ouvindo": (0, 150, 255), "trabalhando": (255, 160, 0)}
DICAS_ICONE = {"pausado": "Jarvis: PAUSADO (não está escutando)", "dormindo": "Jarvis: dormindo (diga Jarvis)", "ouvindo": "Jarvis: ouvindo",
               "trabalhando": "Jarvis: trabalhando"}


def fazer_ico(caminho, rgb):
    """Escreve um .ico 32x32 (círculo colorido) sem precisar de biblioteca de imagem."""
    n = 32
    centro = (n - 1) / 2
    pix = bytearray()
    for y in range(n - 1, -1, -1):
        for x in range(n):
            d = ((x - centro) ** 2 + (y - centro) ** 2) ** 0.5
            alfa = 255 if d <= 14 else (128 if d <= 15 else 0)
            pix += bytes((rgb[2], rgb[1], rgb[0], alfa))
    mascara = bytes(4 * n)
    dados = struct.pack("<IiiHHIIiiII", 40, n, n * 2, 1, 32, 0, len(pix) + len(mascara), 0, 0, 0, 0) + bytes(pix) + mascara
    with open(caminho, "wb") as f:
        f.write(struct.pack("<HHH", 0, 1, 1) + struct.pack("<BBBBHHII", n, n, 0, 0, 1, 32, len(dados), 22) + dados)


class Bandeja:
    """Ícone ao lado do relógio: mostra o estado e tem o menu 'Desligar o Jarvis' (botão direito)."""
    MSG = win32con.WM_USER + 20

    def __init__(self):
        self.hwnd = None
        self.estado = "dormindo"

    def iniciar(self):
        threading.Thread(target=self._rodar, daemon=True).start()

    def _rodar(self):
        try:
            pasta = os.path.join(PASTA, "icones")
            os.makedirs(pasta, exist_ok=True)
            self.icones = {}
            for nome, rgb in ESTADOS_ICONE.items():
                caminho = os.path.join(pasta, nome + ".ico")
                fazer_ico(caminho, rgb)
                self.icones[nome] = win32gui.LoadImage(0, caminho, win32con.IMAGE_ICON, 32, 32, win32con.LR_LOADFROMFILE)
            wc = win32gui.WNDCLASS()
            wc.hInstance = win32api.GetModuleHandle(None)
            wc.lpszClassName = "JarvisBandeja"
            wc.lpfnWndProc = {self.MSG: self._evento, win32con.WM_COMMAND: self._comando}
            classe = win32gui.RegisterClass(wc)
            self.hwnd = win32gui.CreateWindow(classe, "Jarvis", 0, 0, 0, 0, 0, 0, 0, wc.hInstance, None)
            win32gui.Shell_NotifyIcon(win32gui.NIM_ADD, (self.hwnd, 0, win32gui.NIF_ICON | win32gui.NIF_MESSAGE | win32gui.NIF_TIP,
                                                         self.MSG, self.icones["dormindo"], DICAS_ICONE["dormindo"]))
            threading.Thread(target=self._vigiar, daemon=True).start()
            win32gui.PumpMessages()
        except Exception as erro:
            log("bandeja falhou: %r" % (erro,))

    def _vigiar(self):
        while True:
            time.sleep(0.5)
            try:
                self._tique(self.hwnd)
            except Exception as erro:
                log("bandeja: %r" % (erro,))

    def _tique(self, hwnd):
        if estado["pausado"]:
            novo = "pausado"
        elif not estado["ativo"]:
            novo = "dormindo"
        elif ocupado() or voz.falando:
            novo = "trabalhando"
        else:
            novo = "ouvindo"
        if novo != self.estado:
            self.estado = novo
            win32gui.Shell_NotifyIcon(win32gui.NIM_MODIFY, (hwnd, 0, win32gui.NIF_ICON | win32gui.NIF_TIP, self.MSG,
                                                            self.icones[novo], DICAS_ICONE[novo]))

    def _evento(self, hwnd, msg, wparam, lparam):
        if lparam == win32con.WM_RBUTTONUP:
            menu = win32gui.CreatePopupMenu()
            win32gui.AppendMenu(menu, win32con.MF_STRING, 3, "Voltar a escutar" if estado["pausado"] else "Pausar (não escutar)")
            win32gui.AppendMenu(menu, win32con.MF_STRING, 2, "Abrir o log")
            win32gui.AppendMenu(menu, win32con.MF_STRING, 1, "Desligar o Jarvis")
            win32gui.SetForegroundWindow(hwnd)
            x, y = win32gui.GetCursorPos()
            win32gui.TrackPopupMenu(menu, win32con.TPM_LEFTALIGN, x, y, 0, hwnd, None)
            win32gui.PostMessage(hwnd, win32con.WM_NULL, 0, 0)
        return 0

    def _comando(self, hwnd, msg, wparam, lparam):
        escolha = win32api.LOWORD(wparam)
        if escolha == 3:
            estado["pausado"] = not estado["pausado"]
            if estado["pausado"]:
                dormir_em_silencio()
            log("pausado" if estado["pausado"] else "voltou a escutar")
        elif escolha == 2:
            os.startfile(LOG)
        elif escolha == 1:
            log("desligado pelo ícone da bandeja")
            cancelar_trabalho()
            voz.calar()
            cerebro.parar()
            local.liberar()
            self.remover()
            os._exit(0)
        return 0

    def remover(self):
        if self.hwnd:
            try:
                win32gui.Shell_NotifyIcon(win32gui.NIM_DELETE, (self.hwnd, 0))
            except Exception:
                pass


bandeja = Bandeja()


# ---------------------------------------------------------------- ouvido
fila_audio = queue.Queue()


def vale_transcrever(wake):
    """Dormindo ou pausado, não transcreve a conversa ao redor: só quando o detector de som ouviu 'Hey Jarvis'."""
    if estado["pausado"]:
        return False
    if estado["ativo"] or wake is None:
        return True
    pico, quando = estado["wake_pico"]
    return pico >= LIMIAR_WAKE and time.time() - quando < 8


def transcritor(modelo):
    pendente = ""  # pedaço de frase guardado enquanto o senhor ainda fala
    while True:
        try:
            audio = fila_audio.get(timeout=0.4)
        except queue.Empty:
            if pendente and not estado["usuario_falando"]:
                texto, pendente = pendente, ""
                tratar(texto)
            continue
        lang = "en" if (estado["ativo"] and estado["lang"] == "en") else "pt"
        t0, onde = time.time(), "nuvem"
        # acordado: tenta a nuvem (ouvido_nuvem.py, mais rápida e precisa); falhou -> Whisper local
        texto = ouvido_nuvem.transcrever(audio, TAXA, lang, log=log) if estado["ativo"] else None
        if texto is None:
            onde = "local"
            try:
                segs, _ = modelo.transcribe(audio, language=lang, vad_filter=True, beam_size=1,
                                            condition_on_previous_text=False, initial_prompt=DICA)
                texto = " ".join(s.text for s in segs).strip()
            except Exception as erro:
                log("erro ao ouvir: %r" % (erro,))
                continue
        if not texto:
            log("transcrição vazia (%.1f s, %s)" % (len(audio) / TAXA, onde))  # DIAGNÓSTICO temporário
            continue
        log("ouvi: %s  [%s %.1f s]" % (texto, onde, time.time() - t0))
        texto = (pendente + " " + texto).strip() if pendente else texto
        pendente = ""
        if estado["ativo"] and (estado["usuario_falando"] or not fila_audio.empty()):
            pendente = texto  # ainda está falando: espera o resto antes de responder
            continue
        tratar(texto)


def main():
    trava = socket.socket()
    try:
        trava.bind(("127.0.0.1", 8766))  # impede dois Jarvis ao mesmo tempo
    except OSError:
        log("já existe um Jarvis rodando; saindo")
        return
    log("iniciando (ouvido %s, modo %s)" % (MODELO_STT, MODO))
    bandeja.iniciar()
    threading.Thread(target=apps.carregar, daemon=True).start()  # lista de programas pronta antes do 1º "abre"
    # 6 threads: medido 2,8 s por frase contra 3,9 s no padrão (i5-1334U, 2026-12-10)
    modelo = WhisperModel(MODELO_STT, device="cpu", compute_type="int8",
                          cpu_threads=int(os.environ.get("JARVIS_STT_THREADS", "6")))
    threading.Thread(target=transcritor, args=(modelo,), daemon=True).start()
    fala, previa, silencio, forte, ruido, voz_forte = [], [], 0, 0, 0.01, 0
    fraco, fraco_t = 0.0, time.time()  # DIAGNÓSTICO temporário
    wake = None
    if USAR_WAKE:
        try:
            wake = ModeloWake(wakeword_models=["hey_jarvis"], inference_framework="onnx")
            log("detector de 'Hey Jarvis' ligado (limiar %.2f)" % LIMIAR_WAKE)
        except Exception as erro:
            log("detector de 'Hey Jarvis' indisponível: %r" % (erro,))
    pcm = np.zeros(0, dtype=np.int16)
    palmas_det = palmas.DetectorPalmas(LIMIAR_PALMA) if USAR_PALMAS else None
    if palmas_det is not None:
        log("palmas ligadas (limiar %.2f)" % LIMIAR_PALMA)
    with sd.InputStream(samplerate=TAXA, channels=1, dtype="float32", blocksize=BLOCO) as mic:
        log("pronto, dormindo")
        while True:
            dados, _ = mic.read(BLOCO)
            x = dados[:, 0].copy()
            nivel = float(np.sqrt(np.mean(x ** 2)))
            estado["usuario_falando"] = bool(fala)
            if wake is not None:
                if estado["ativo"] or estado["pausado"]:
                    pcm = pcm[:0]
                else:
                    pcm = np.concatenate([pcm, (x * 32767).astype(np.int16)])
                    while len(pcm) >= 1280:
                        ponto, pcm = float(list(wake.predict(pcm[:1280]).values())[0]), pcm[1280:]
                        if ponto >= 0.3:
                            estado["wake_pico"] = (max(ponto, estado["wake_pico"][0] if time.time() - estado["wake_pico"][1] < 3 else 0), time.time())
                        if ponto >= LIMIAR_WAKE_DIRETO and time.time() - estado["acordou_em"] > 4:
                            estado["acordou_em"] = time.time()
                            log("detector ouviu 'Hey Jarvis' (%.2f)" % ponto)
                            wake.reset()
                            threading.Thread(target=tratar, args=("Jarvis",), daemon=True).start()
            if (palmas_det is not None and not estado["ativo"] and not estado["pausado"] and not voz.falando
                    and palmas_det.ouvir(x, nivel, ruido) and time.time() - estado["acordou_em"] > 4):
                estado["acordou_em"] = time.time()
                estado["wake_pico"] = (1.0, time.time())  # conta como chamado confirmado
                log("ouvi duas palmas")
                threading.Thread(target=tratar, args=("Jarvis",), daemon=True).start()
            if voz.falando and not fala:
                # Enquanto ele fala, só uma voz forte e contínua (~0,25 s) conta como interrupção;
                # assim o som da própria caixa não o interrompe.
                # Contagem rígida (voz forte contínua): com tolerância a pausas a própria voz dele na caixa
                # o interrompia (log 20:41:37). Logo depois de acordar (palmas / "Hey Jarvis") não interrompe.
                if nivel > max(LIMIAR_INTERROMPER, ruido * 8) and time.time() - estado["acordou_em"] > 2.5:
                    forte += 1
                    previa.append(x)
                else:
                    forte, previa = 0, []
                if forte >= 8:
                    interromper()
                    fala, previa, forte, silencio = previa, [], 0, 0
                continue
            if (voz.falando and fala and estado["ativo"] and voz_forte >= 8 and silencio < 5
                    and time.time() - estado["acordou_em"] > 2.5):
                interromper()  # ele ia responder com o senhor ainda falando: cala e escuta até o fim
            if not fala:
                ruido = 0.95 * ruido + 0.05 * nivel
                if estado["ativo"] and not voz.falando:  # DIAGNÓSTICO temporário: som que não chegou a virar fala
                    fraco = max(fraco, nivel)
                    if time.time() - fraco_t > 10:
                        if fraco > 0.005:
                            log("som abaixo do limiar: %.3f (limiar %.3f)" % (fraco, max(0.015, ruido * 3)))
                        fraco, fraco_t = 0.0, time.time()
            if nivel > max(0.015, ruido * 3):
                fala.append(x)
                silencio = 0
                voz_forte += 1
            elif fala:
                fala.append(x)
                silencio += 1
                fim = FIM_FRASE_ACORDADO if estado["ativo"] else FIM_FRASE_DORMINDO
                if silencio > fim or len(fala) > 500:  # fim da frase ou ~15 s de fala
                    audio = np.concatenate(fala)
                    fala, silencio, voz_forte = [], 0, 0
                    if estado["ativo"]:  # DIAGNÓSTICO temporário (2026-12-10): tirar quando o "não responde" for resolvido
                        log("trecho %.1f s, volume máx %.3f, ruído %.4f" % (len(audio) / TAXA, float(np.abs(audio).max()), ruido))
                    if len(audio) > TAXA * 0.3 and vale_transcrever(wake):
                        fila_audio.put(audio)
            if (estado["ativo"] and not fala and not ocupado() and not voz.falando
                    and time.time() - estado["ultimo"] > TEMPO_DORMIR):
                dormir(auto=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as erro:
        log("ERRO FATAL: %r" % (erro,))
        raise
