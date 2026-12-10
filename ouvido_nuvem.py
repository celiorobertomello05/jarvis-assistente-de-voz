"""Reconhecimento de voz na nuvem (ElevenLabs Scribe): mais rápido e mais preciso que o Whisper small local.
Só é usado com o Jarvis ACORDADO (dormindo nada sai do computador). Qualquer falha -> None, e o Jarvis usa o Whisper local.
Chave: variável de usuário do Windows ELEVENLABS_API_KEY, com a permissão "Speech to Text" ligada no site.
Desligar: JARVIS_STT_NUVEM=0. Modelo: JARVIS_SCRIBE (padrão scribe_v2).
Teste: python ouvido_nuvem.py arquivo.mp3
"""
import io
import os
import sys
import time
import wave
import winreg

import numpy as np
import requests

URL = "https://api.elevenlabs.io/v1/speech-to-text"
MODELO = os.environ.get("JARVIS_SCRIBE", "scribe_v2")
LIGADO = os.environ.get("JARVIS_STT_NUVEM", "1") != "0"
# Palavras que o senhor usa: ajudam a nuvem a acertar nomes (testado 2026-12-10: com ruído, "Tanta Gostosura" virou
# "Santa Gostosura" e "Tuter" virou "Flutter"). Trocar sem mexer no código: JARVIS_TERMOS="a;b;c".
TERMOS = [t.strip() for t in os.environ.get("JARVIS_TERMOS", "Jarvis;Claude;Chrome;Obsidian;Roblox Studio;Roblox;Luau;"
          "Flutter;Dart;Supabase;Santa Gostosura;WhatsApp;Steam;Discord;VS Code;YouTube;Google;Python;Java").split(";")
          if t.strip()]
LIMITE_S = 5  # demorou mais que isso: desiste e usa o local
PAUSA_APOS_ERRO_S = 300  # chave sem permissão / sem crédito: tenta de novo só daqui a 5 min

_sessao = requests.Session()
_estado = {"bloqueado_ate": 0.0, "ultimo_erro": ""}


def _chave():
    chave = os.environ.get("ELEVENLABS_API_KEY")
    if chave:
        return chave
    try:  # lê do registro: pega a chave mesmo se ela foi criada depois do Jarvis abrir
        return winreg.QueryValueEx(winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment"), "ELEVENLABS_API_KEY")[0]
    except OSError:
        return None


def _wav(audio, taxa):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(taxa)
        w.writeframes((np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes())
    return buf.getvalue()


def disponivel():
    return LIGADO and time.time() >= _estado["bloqueado_ate"] and bool(_chave())


def transcrever(audio=None, taxa=16000, lang="pt", arquivo=None, log=None):
    """Texto falado, ou None se a nuvem não puder agora (o chamador usa o Whisper local)."""
    if not disponivel():
        return None
    dados = open(arquivo, "rb").read() if arquivo else _wav(audio, taxa)
    try:
        r = _sessao.post(URL, headers={"xi-api-key": _chave()},
                         data=[("model_id", MODELO), ("language_code", "por" if lang == "pt" else "eng"),
                               ("tag_audio_events", "false")] + [("keyterms", t) for t in TERMOS],
                         files={"file": ("fala.wav" if not arquivo else os.path.basename(arquivo), dados)},
                         timeout=LIMITE_S)
    except requests.RequestException as erro:
        if log:
            log("nuvem falhou (%s), usando o Whisper local" % type(erro).__name__)
        return None
    if r.status_code in (401, 402, 403, 429):  # sem permissão, sem crédito ou limite: pausa para não insistir
        _estado["bloqueado_ate"] = time.time() + PAUSA_APOS_ERRO_S
        try:
            motivo = r.json().get("detail", {}).get("status", "") or str(r.status_code)
        except ValueError:
            motivo = str(r.status_code)
        if log and motivo != _estado["ultimo_erro"]:
            log("nuvem recusou (%s); Whisper local por 5 min" % motivo)
        _estado["ultimo_erro"] = motivo
        return None
    if not r.ok:
        if log:
            log("nuvem erro %d, usando o Whisper local" % r.status_code)
        return None
    _estado["ultimo_erro"] = ""
    return (r.json().get("text") or "").strip()


if __name__ == "__main__":
    t = time.time()
    print(repr(transcrever(arquivo=sys.argv[1], log=print)), "%.2f s" % (time.time() - t))
