"""Pedaços de fala para montar a hora com a voz clonada (usado por jarvis_fundo.py e teste_voz/gerar_frases.py).
Só Python puro, sem bibliotecas."""

_UNID = ["zero", "um", "dois", "três", "quatro", "cinco", "seis", "sete", "oito", "nove", "dez", "onze", "doze",
         "treze", "quatorze", "quinze", "dezesseis", "dezessete", "dezoito", "dezenove"]
_DEZ = {20: "vinte", 30: "trinta", 40: "quarenta", 50: "cinquenta"}


def numero(n, feminino=False):
    """0..59 por extenso. feminino: uma/duas (para horas)."""
    if n < 20:
        palavra = _UNID[n]
    else:
        dez, uni = n // 10 * 10, n % 10
        palavra = _DEZ[dez] if uni == 0 else _DEZ[dez] + " e " + _UNID[uni]
    if feminino:
        palavra = palavra.replace("dois", "duas")
        if palavra == "um" or palavra.endswith(" um"):
            palavra = palavra[:-2] + "uma"
    return palavra


def pecas_hora(hora, minuto):
    """Lista de pedaços falados: ['São', 'onze', 'e', 'cinquenta e dois', 'senhor']."""
    if hora == 1:
        inicio = ["É", "uma"]
    else:
        inicio = ["São", numero(hora, True)]
    if minuto == 0:
        return inicio + ["hora" if hora == 1 else "horas", "senhor"]
    return inicio + ["e", numero(minuto), "senhor"]


def todas_as_pecas_hora():
    """Todos os pedaços distintos que a hora pode usar (para gerar os áudios uma vez)."""
    vistos = []
    for h in range(24):
        for m in range(60):
            for p in pecas_hora(h, m):
                if p not in vistos:
                    vistos.append(p)
    return vistos
