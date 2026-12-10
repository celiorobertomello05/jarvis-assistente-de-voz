"""Acha e abre qualquer programa instalado pelo nome falado (atalhos do Menu Iniciar + apps da Loja).
Uso pelo Jarvis: apps.abrir("chrome") -> nome do programa aberto, ou None se não achou.
Teste no terminal: python apps.py listar   |   python apps.py abrir obsidian
"""
import glob
import json
import os
import re
import subprocess
import sys
import threading
import unicodedata

SEM_JANELA = 0x08000000  # CREATE_NO_WINDOW
PASTAS_MENU = [
    os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs"),
    os.path.join(os.environ.get("PROGRAMDATA", ""), r"Microsoft\Windows\Start Menu\Programs"),
]
# Atalhos que não são o programa em si.
RE_IGNORAR = re.compile(r"uninstall|desinstal|manual|documenta|ajuda|help|readme|license|licen[cç]a|"
                        r"o que h[aá] de novo|release notes|module docs|website|\(x86\)", re.I)
# Como o reconhecimento de voz costuma ouvir o nome -> nome real do programa.
APELIDOS = {
    r"cloud|claud[eio]?|cl[oó]vis|cl[aá]udio|clode": "claude",
    r"zap|zapzap|whats|uats": "whatsapp",
    r"roblox|roblox estudio|r[oô]blox studio": "roblox studio",
    r"jogo roblox|roblox player": "roblox player",
    r"vs code|vscode|visual studio code|c[oó]digo": "visual studio code",
    r"word": "word",
    r"excel|planilha": "excel",
    r"power ?point|apresenta[cç][aã]o": "powerpoint",
    r"spotify|m[uú]sica": "spotify",
    r"blender": "blender",
    r"steam": "steam",
}

_cache = {"apps": None}
_trava = threading.Lock()


def normalizar(texto):
    """Minúsculas, sem acento e sem pontuação, para comparar nomes."""
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9 ]+", " ", sem_acento.lower()).strip()


def _atalhos_do_menu():
    achados = {}
    for pasta in PASTAS_MENU:
        for caminho in glob.glob(os.path.join(pasta, "**", "*.lnk"), recursive=True):
            nome = os.path.splitext(os.path.basename(caminho))[0]
            if not RE_IGNORAR.search(nome):
                achados.setdefault(normalizar(nome), (nome, caminho))
    return achados


def _apps_da_loja():
    """Apps da Microsoft Store (ex.: Claude, WhatsApp) não têm .lnk: abrem por shell:AppsFolder."""
    comando = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json -Compress"
    saida = subprocess.run(["powershell", "-NoProfile", "-Command", comando], capture_output=True,
                           text=True, encoding="utf-8", timeout=20, creationflags=SEM_JANELA).stdout
    lista = json.loads(saida or "[]")
    if isinstance(lista, dict):
        lista = [lista]
    achados = {}
    for app in lista:
        nome = app.get("Name") or ""
        if nome and not RE_IGNORAR.search(nome):
            achados.setdefault(normalizar(nome), (nome, "shell:AppsFolder\\" + app.get("AppID", "")))
    return achados


def carregar(recarregar=False):
    """Lê os programas instalados uma vez e guarda na memória."""
    with _trava:
        if _cache["apps"] is None or recarregar:
            apps = {}
            try:
                apps.update(_apps_da_loja())
            except (OSError, ValueError, subprocess.SubprocessError):
                pass  # sem PowerShell, fica só com os atalhos
            apps.update(_atalhos_do_menu())  # atalho .lnk tem prioridade: abre direto o executável
            _cache["apps"] = apps
        return _cache["apps"]


def _nome_real(falado):
    alvo = normalizar(falado)
    for padrao, nome in APELIDOS.items():
        if re.fullmatch(padrao, alvo):
            return nome
    return alvo


def achar(falado):
    """(nome bonito, caminho) do programa que melhor bate com o que foi falado, ou None."""
    alvo = _nome_real(falado)
    if len(alvo) < 2:
        return None
    apps = carregar()
    if alvo in apps:
        return apps[alvo]
    comeca = [chave for chave in apps if chave.startswith(alvo + " ") or chave.startswith(alvo)]
    contem = [chave for chave in apps if re.search(r"\b" + re.escape(alvo) + r"\b", chave)]
    candidatos = comeca or contem
    if not candidatos:
        return None
    return apps[min(candidatos, key=len)]  # o nome mais curto costuma ser o programa principal


def abrir(falado):
    """Abre o programa e devolve o nome dele; None se não achou."""
    achado = achar(falado)
    if not achado:
        return None
    nome, caminho = achado
    os.startfile(caminho)
    return nome


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "abrir":
        resultado = abrir(" ".join(sys.argv[2:]))
        print(resultado or "NAO ACHEI")
    else:
        for chave in sorted(carregar()):
            print(carregar()[chave][0])
