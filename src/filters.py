from __future__ import annotations

import hashlib
from typing import Literal, Sequence

from src.models import ItemPreco, limpar_codigo, parse_moeda_br
from src.parsers import normalizar_texto_busca


def normalizar_chave_comparacao(chave: str) -> str:
    """
    Normaliza chaves novas ('786#OFERTA#5.19', '786#NORMAL#5.75') e chaves legadas
    ('786#R$ 5,75' ou '786#11:25#R$ 5,75') para o formato canônico 'cod#TIPO#valor'.
    """
    raw = str(chave or "").strip()
    if not raw:
        return ""

    partes = [p.strip() for p in raw.split("#")]
    if not partes or not partes[0]:
        return ""

    cod = limpar_codigo(partes[0])

    # Formato novo canônico: cod#OFERTA|NORMAL#valor
    if len(partes) >= 3 and partes[1].upper() in ("OFERTA", "NORMAL"):
        tipo = partes[1].upper()
        valor = parse_moeda_br(partes[2])
        return f"{cod}#{tipo}#{valor:.2f}"

    # Formato legado: cod#R$ X,XX ou cod#HH:MM#R$ X,XX
    if len(partes) >= 2:
        valor = parse_moeda_br(partes[-1])
        return f"{cod}#NORMAL#{valor:.2f}"

    return raw


def calcular_fingerprint_itens(data_ref: str, itens: Sequence[ItemPreco]) -> str:
    """Calcula hash SHA-256 determinístico (independente da ordem) para trava anti-duplicidade."""
    chaves_ordenadas = sorted(normalizar_chave_comparacao(it.chave_item) for it in itens)
    payload = f"{data_ref.strip()}|" + "|".join(chaves_ordenadas)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def filtrar_itens_operacao(
    itens_validos: Sequence[ItemPreco],
    chaves_ja_impressas: set[str],
    modo: Literal["ineditos", "consolidado"] = "ineditos",
    secoes_selecionadas: Sequence[str] | None = None,
    termo_busca: str = "",
    apenas_ofertas: bool = False,
) -> tuple[list[ItemPreco], list[ItemPreco]]:
    """
    Retorna (itens_candidatos_modo, itens_filtrados_visiveis):
    - itens_candidatos_modo: após filtrar inéditos (se modo == 'ineditos')
    - itens_filtrados_visiveis: após aplicar filtro de seções, ofertas e busca textual
    """
    chaves_norm = {normalizar_chave_comparacao(k) for k in chaves_ja_impressas if k}

    if modo == "ineditos":
        candidatos = [
            it
            for it in itens_validos
            if normalizar_chave_comparacao(it.chave_item) not in chaves_norm
        ]
    else:
        candidatos = list(itens_validos)

    secoes_set = set(secoes_selecionadas) if secoes_selecionadas is not None else None
    busca_norm = normalizar_texto_busca(termo_busca) if termo_busca else ""

    visiveis: list[ItemPreco] = []
    for it in candidatos:
        if secoes_set is not None and it.secao not in secoes_set:
            continue
        if apenas_ofertas and not it.em_oferta:
            continue
        if busca_norm:
            cod_norm = normalizar_texto_busca(it.cod)
            desc_norm = normalizar_texto_busca(it.descricao)
            if busca_norm not in cod_norm and busca_norm not in desc_norm:
                continue
        visiveis.append(it)

    return candidatos, visiveis


def agrupar_por_secao(itens: Sequence[ItemPreco]) -> dict[str, list[ItemPreco]]:
    """Agrupa itens preservando a ordem original das seções e produtos."""
    agrupado: dict[str, list[ItemPreco]] = {}
    for it in itens:
        agrupado.setdefault(it.secao, []).append(it)
    return agrupado
