"""Acordar o Jarvis com duas palmas, sem modelo: só olha o volume de cada bloco de 30 ms do microfone.
Uma palma = som forte que começa de repente (depois de silêncio) e some em até ~120 ms.
Fala e música duram mais que isso, então não contam. Duas palmas entre 0,15 s e 0,9 s = acordar.
Ligar/desligar: variável JARVIS_PALMAS=1 (padrão) ou 0. Sensibilidade: JARVIS_PALMA_LIMIAR (pico, padrão 0.30;
suba se acordar sozinho, desça se não ouvir as palmas). Teste sem microfone: python palmas.py
"""
import time

import numpy as np

BLOCOS_MAX_PALMA = 4  # 4 x 30 ms = 120 ms
INTERVALO_MIN, INTERVALO_MAX = 0.15, 0.9


class DetectorPalmas:
    def __init__(self, limiar=0.30):
        self.limiar = limiar
        self.fase = "quieto"  # quieto | batida | longo
        self.blocos = 0
        self.nivel_pico = 0.0
        self.nivel_antes = 0.0
        self.batidas = []

    def ouvir(self, x, nivel, ruido, agora=None):
        """Recebe um bloco de áudio (float -1..1), o volume dele (RMS) e o ruído de fundo. True = duas palmas."""
        agora = time.time() if agora is None else agora
        silencio = max(ruido * 3, 0.004)
        if self.fase == "quieto":
            comeco_seco = self.nivel_antes < max(ruido * 4, 0.01)
            self.nivel_antes = nivel
            if comeco_seco and float(np.max(np.abs(x))) >= self.limiar and nivel > ruido * 10:
                self.fase, self.blocos, self.nivel_pico = "batida", 1, nivel
            return False
        if self.fase == "longo":  # era fala ou música: espera voltar o silêncio
            if nivel < silencio:
                self.fase, self.nivel_antes = "quieto", nivel
            return False
        self.blocos += 1
        self.nivel_pico = max(self.nivel_pico, nivel)
        if nivel < self.nivel_pico / 6 or nivel < silencio:  # o som sumiu rápido: foi uma palma
            self.fase, self.nivel_antes = "quieto", nivel
            self.batidas = [t for t in self.batidas if agora - t <= INTERVALO_MAX] + [agora]
            if len(self.batidas) >= 2 and agora - self.batidas[-2] >= INTERVALO_MIN:
                self.batidas = []
                return True
            return False
        if self.blocos > BLOCOS_MAX_PALMA:
            self.fase, self.batidas = "longo", []
        return False


def _simular(eventos, limiar=0.30, taxa=16000, bloco=480):
    """eventos: lista de (inicio_s, duracao_s, volume). Devolve os instantes em que detectou duas palmas."""
    total = max(i + d for i, d, _ in eventos) + 1.0
    rng = np.random.default_rng(1)
    sinal = rng.normal(0, 0.003, int(total * taxa)).astype(np.float32)
    for inicio, duracao, volume in eventos:
        a, n = int(inicio * taxa), int(duracao * taxa)
        sinal[a:a + n] += rng.normal(0, volume, n).astype(np.float32) * np.exp(-np.arange(n) / (n / 3))
    det, ruido, achou = DetectorPalmas(limiar), 0.003, []
    for k in range(0, len(sinal) - bloco, bloco):
        x = sinal[k:k + bloco]
        nivel = float(np.sqrt(np.mean(x ** 2)))
        if det.ouvir(x, nivel, ruido, agora=k / taxa):
            achou.append(round(k / taxa, 2))
    return achou


if __name__ == "__main__":
    casos = {
        "duas palmas (0,4 s)": [(0.5, 0.04, 0.4), (0.9, 0.04, 0.4)],
        "uma palma": [(0.5, 0.04, 0.4)],
        "palmas longe demais (1,5 s)": [(0.5, 0.04, 0.4), (2.0, 0.04, 0.4)],
        "fala (sílabas de 0,3 s)": [(0.5, 0.3, 0.3), (0.9, 0.3, 0.3), (1.3, 0.3, 0.3)],
        "palmas fracas": [(0.5, 0.04, 0.05), (0.9, 0.04, 0.05)],
    }
    for nome, eventos in casos.items():
        print("%-28s -> %s" % (nome, _simular(eventos) or "nada"))
