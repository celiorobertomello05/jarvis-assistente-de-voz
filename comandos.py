"""Comandos fixos extras do Jarvis (sem IA, resposta na hora): pesquisar no Google/YouTube, volume e fechar programa.
Uso pelo Jarvis: comandos.tratar("fecha o chrome") -> frase para falar, ou None se não for comando daqui.
Fechar é educado (WM_CLOSE, como clicar no X): se houver trabalho sem salvar, o programa pergunta antes. Nunca força.
Teste sem executar nada: python comandos.py
"""
import os
import re
import time
import urllib.parse
import webbrowser

import psutil
import win32api
import win32con
import win32gui
import win32process

import apps

SIMULAR = False  # True = só diz o que faria (para testes)
ARTIGO = r"(?:o |a |os |as |um |uma |meu |minha )?"

# ---------------------------------------------------------------- pesquisa
RE_PESQUISA_SITE_ANTES = re.compile(r"^(?:pesquis[ae]r?|procur[ae]r?|busc[ae]r?|bot[ae])\s+(?:no |na )?(google|youtube)\s+(?:por |sobre )?(.+)$", re.I)
RE_PESQUISA_SITE_DEPOIS = re.compile(r"^(?:pesquis[ae]r?|procur[ae]r?|busc[ae]r?|toc[ae]r?|coloc[ae]r?|p[õo]e)\s+(.+?)\s+(?:no |na )(google|youtube)$", re.I)
SITES = {
    "google": ("no Google", "https://www.google.com/search?q="),
    "youtube": ("no YouTube", "https://www.youtube.com/results?search_query="),
}


def pesquisar(site, termo):
    onde, url = SITES[site.lower()]
    termo = termo.strip(" ,.:;!?")
    if not SIMULAR:
        webbrowser.open(url + urllib.parse.quote_plus(termo))
    return "Pesquisando %s %s, senhor." % (termo, onde)


# ---------------------------------------------------------------- volume (teclas de mídia do Windows: cada toque = 2%)
RE_VOLUME = re.compile(r"volume|som\b|mudo|sil[eê]ncia|desmuta|tira o mudo", re.I)
RE_VOL_SUBIR = re.compile(r"aument|sobe|subir|mais alto|aumenta", re.I)
RE_VOL_DESCER = re.compile(r"diminu|abaix|baix[ao]|desce|descer|mais baixo", re.I)
RE_VOL_MUDO = re.compile(r"\bmudo\b|sil[eê]ncia|desmuta|tira o mudo|corta o som", re.I)
RE_VOL_MAX = re.compile(r"m[aá]ximo|tudo", re.I)
RE_VOL_NUM = re.compile(r"(\d{1,3})\s*(?:%|por ?cento)?")


def _teclar(tecla, vezes):
    if SIMULAR:
        return
    for _ in range(vezes):
        win32api.keybd_event(tecla, 0, 0, 0)
        win32api.keybd_event(tecla, 0, win32con.KEYEVENTF_KEYUP, 0)
        time.sleep(0.01)


def volume(t):
    if RE_VOL_MUDO.search(t):
        _teclar(win32con.VK_VOLUME_MUTE, 1)
        return "Pronto, senhor."  # a mesma tecla liga e desliga o mudo
    num = RE_VOL_NUM.search(t)
    if num and not RE_VOL_SUBIR.search(t) and not RE_VOL_DESCER.search(t):
        alvo = max(0, min(100, int(num.group(1))))
        _teclar(win32con.VK_VOLUME_DOWN, 50)  # zera e sobe até o valor pedido
        _teclar(win32con.VK_VOLUME_UP, alvo // 2)
        return "Volume em %d por cento, senhor." % alvo
    if RE_VOL_MAX.search(t):
        _teclar(win32con.VK_VOLUME_UP, 50)
        return "Volume no máximo, senhor."
    passos = int(num.group(1)) // 2 if num else 5  # padrão: 10%
    if RE_VOL_SUBIR.search(t):
        _teclar(win32con.VK_VOLUME_UP, passos)
        return "Aumentei o volume, senhor."
    if RE_VOL_DESCER.search(t):
        _teclar(win32con.VK_VOLUME_DOWN, passos)
        return "Abaixei o volume, senhor."
    return None


# ---------------------------------------------------------------- fechar programa (sem forçar)
RE_FECHAR = re.compile(r"^(?:por favor )?(?:fech[ae]r?|encerr[ae]r?|sai[ar]? do)\s+" + ARTIGO + r"(.+)$", re.I)
RE_SEPARA = re.compile(r"\s*(?:,|\be\b|\btamb[eé]m\b)\s*" + ARTIGO, re.I)
NUNCA_FECHAR = {"explorer.exe": "Progman Shell_TrayWnd WorkerW", "pythonw.exe": "", "python.exe": ""}
EXE_DO_APELIDO = {"visual studio code": "code", "roblox studio": "robloxstudiobeta", "word": "winword",
                  "excel": "excel", "powerpoint": "powerpnt", "explorador": "explorer", "navegador": "chrome",
                  "bloco de notas": "notepad", "calculadora": "calculatorapp"}


def _janelas():
    """[(hwnd, título normalizado, nome do .exe sem extensão)] das janelas visíveis com título."""
    lista = []

    def ver(hwnd, _):
        if not win32gui.IsWindowVisible(hwnd) or win32gui.GetWindow(hwnd, win32con.GW_OWNER):
            return True
        titulo = win32gui.GetWindowText(hwnd)
        if not titulo:
            return True
        try:
            exe = psutil.Process(win32process.GetWindowThreadProcessId(hwnd)[1]).name().lower()
        except (psutil.Error, OSError):
            return True
        classe = win32gui.GetClassName(hwnd)
        if exe in NUNCA_FECHAR and (not NUNCA_FECHAR[exe] or classe in NUNCA_FECHAR[exe].split()):
            return True
        lista.append((hwnd, apps.normalizar(titulo), exe[:-4] if exe.endswith(".exe") else exe, titulo))
        return True

    win32gui.EnumWindows(ver, None)
    return lista


def janelas_de(falado):
    """Janelas do programa falado: pelo nome do .exe ou por palavra no título ('... - Google Chrome')."""
    alvo = apps._nome_real(falado)
    if len(alvo) < 2:
        return []
    exe_alvo = EXE_DO_APELIDO.get(alvo, alvo.replace(" ", ""))
    achadas = []
    for hwnd, titulo, exe, bruto in _janelas():
        if exe == exe_alvo or exe.startswith(exe_alvo) or re.search(r"(?:^| - )" + re.escape(alvo) + r"$", titulo) \
                or re.search(r"\b" + re.escape(alvo) + r"\b", titulo.split(" - ")[-1]):
            achadas.append((hwnd, bruto))
    return achadas


def fechar(texto_alvos):
    nomes_fechados, nao_achei = [], []
    alvos = [a.strip(" ,.") for a in RE_SEPARA.split(texto_alvos) if a.strip(" ,.")]
    for alvo in alvos:
        conhecido = apps.achar(alvo)
        nome = conhecido[0] if conhecido else alvo
        janelas = janelas_de(alvo)
        if not janelas:
            if conhecido or apps._nome_real(alvo) in EXE_DO_APELIDO:
                nao_achei.append(nome)
            continue
        for hwnd, _ in janelas:
            if not SIMULAR:
                win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
        nomes_fechados.append(nome)
    if len(nomes_fechados) + len(nao_achei) < len(alvos):
        return None  # algum pedaço não é programa ("fecha a porta"): o Claude cuida
    if not nomes_fechados:
        return "Não achei %s aberto, senhor." % " nem ".join(nao_achei)
    frase = "Fechando %s, senhor." % " e ".join(nomes_fechados)
    if nao_achei:
        frase += " Não achei %s aberto." % " nem ".join(nao_achei)
    return frase


# ---------------------------------------------------------------- entrada
def tratar(texto):
    """Frase a falar se for um destes comandos (já executado); None se não for."""
    t = texto.strip(" ,.:;!?")
    if len(t.split()) > 20:
        return None
    m = RE_PESQUISA_SITE_ANTES.match(t)
    if m:
        return pesquisar(m.group(1), m.group(2))
    m = RE_PESQUISA_SITE_DEPOIS.match(t)
    if m:
        return pesquisar(m.group(2), m.group(1))
    m = RE_FECHAR.match(t)
    if m and len(t.split()) <= 8:
        return fechar(m.group(1))
    if RE_VOLUME.search(t) and len(t.split()) <= 8:
        return volume(t)
    return None


if __name__ == "__main__":
    SIMULAR = True
    for frase in ["Pesquisa no Google receita de bolo", "pesquisa gatos fofos no YouTube", "coloca Linkin Park no YouTube",
                  "aumenta o volume", "abaixa o volume", "volume em 30", "volume no máximo", "deixa no mudo",
                  "fecha o chrome", "fecha o word e o bloco de notas", "fecha o claude", "fecha a porta da cozinha",
                  "que horas são", "pesquisa quem foi Santos Dumont"]:
        print("%-36s -> %s" % (frase, tratar(frase)))
    print("janelas abertas:", [(exe, bruto[:40]) for _, _, exe, bruto in _janelas()][:15])
