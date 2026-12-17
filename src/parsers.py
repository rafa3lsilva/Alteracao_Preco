from __future__ import annotations

import csv
import io
import re
import unicodedata
import warnings
from typing import Sequence

import openpyxl

from src.models import (
    PALAVRAS_CHAVE_PADRAO,
    ItemDescartado,
    ItemPreco,
    ResultadoExtracao,
    limpar_codigo,
    parse_moeda_br,
)
from src.timezone import hoje_br_str

warnings.filterwarnings("ignore", category=UserWarning, module="openpyxl")

EMPRESA_PADRAO = "SUPERMERCADO JEAN LTDA"
_RE_SECAO = re.compile(r"^\s*Se[çc]?[ãa]?o\s*:\s*(.*)$", flags=re.IGNORECASE)
_RE_PRODUTO_XLSX = re.compile(r"^\s*(\d{1,14})\s*-\s*(.+)$")
_RE_HORA = re.compile(r"^\d{2}:\d{2}$")
_RE_DATA = re.compile(r"\d{2}/\d{2}/\d{4}")


def normalizar_texto_busca(texto: str) -> str:
    """Remove acentos e converte para caixa alta para comparações resilientes."""
    nfkd = unicodedata.normalize("NFKD", str(texto or ""))
    sem_acentos = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return sem_acentos.upper().strip()


def limpar_texto(texto: object) -> str:
    if texto is None:
        return ""
    txt = str(texto).strip()
    return txt.replace("\ufffd", "")


def secao_deve_ser_ignorada(nome_secao: str, palavras_ignoradas: Sequence[str]) -> bool:
    sec_norm = normalizar_texto_busca(nome_secao)
    if not sec_norm:
        return False
    for kw in palavras_ignoradas:
        kw_norm = normalizar_texto_busca(kw)
        if kw_norm and kw_norm in sec_norm:
            return True
    return False


def _decodificar_csv(conteudo_bytes: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return conteudo_bytes.decode(encoding)
        except UnicodeDecodeError:
            continue
    return conteudo_bytes.decode("latin-1", errors="replace")


def extrair_dados_csv(
    conteudo_bytes: bytes,
    palavras_ignoradas: Sequence[str] | None = None,
) -> ResultadoExtracao:
    regras_ignoradas = (
        list(palavras_ignoradas) if palavras_ignoradas is not None else PALAVRAS_CHAVE_PADRAO
    )

    texto = _decodificar_csv(conteudo_bytes)
    linhas = [ln for ln in texto.splitlines() if ln.strip()]

    if not linhas:
        return ResultadoExtracao(
            empresa=EMPRESA_PADRAO,
            data_referencia=hoje_br_str(),
            origem_formato="CSV",
        )

    delimitador = ";" if ";" in linhas[0] else ","
    reader = csv.reader(linhas, delimiter=delimitador)
    header = next(reader, [])

    col_quebra = -1
    col_cod = -1
    col_desc = -1
    col_emb = -1
    col_venda = -1
    col_oferta = -1
    col_hora = -1

    for idx, col_nome in enumerate(header):
        h = normalizar_texto_busca(col_nome)
        if ("QUEBRA" in h or "SECAO" in h) and col_quebra == -1:
            col_quebra = idx
        elif (
            "CODIGO DO PRODUTO" in h or ("CODIGO" in h and "FISCAL" not in h)
        ) and col_cod == -1:
            col_cod = idx
        elif "DESCRICAO" in h and col_desc == -1:
            col_desc = idx
        elif ("EMBALAGEM" in h or h == "EMB" or h == "EMB.") and col_emb == -1:
            col_emb = idx
        elif ("VENDA ATUAL" in h or "PRECO ATUAL" in h) and col_venda == -1:
            col_venda = idx
        elif "OFERTA ATUAL" in h and col_oferta == -1:
            col_oferta = idx
        elif "HORA" in h and col_hora == -1:
            col_hora = idx

    # Fallbacks posicionais compatíveis com o CSV padrão do Varejofácil
    if col_cod == -1 and len(header) > 1:
        col_cod = 1
    if col_desc == -1 and len(header) > 2:
        col_desc = 2
    if col_emb == -1 and len(header) > 3:
        col_emb = 3
    if col_venda == -1 and len(header) > 8:
        col_venda = 8
    if col_oferta == -1 and len(header) > 9:
        col_oferta = 9

    itens_validos: list[ItemPreco] = []
    descartados_secao: list[ItemDescartado] = []
    descartados_preco_zero: list[ItemDescartado] = []

    secao_atual = "GERAL"
    secao_atual_ignorada = secao_deve_ser_ignorada(secao_atual, regras_ignoradas)

    for row in reader:
        if not row or len(row) <= max(col_cod, col_desc):
            continue

        sec_raw = row[col_quebra].strip() if col_quebra != -1 and len(row) > col_quebra else ""
        if sec_raw:
            m_sec = _RE_SECAO.match(sec_raw)
            sec_clean = limpar_texto(m_sec.group(1) if m_sec else sec_raw)
            if sec_clean:
                secao_atual = sec_clean
                secao_atual_ignorada = secao_deve_ser_ignorada(secao_atual, regras_ignoradas)

        raw_cod = row[col_cod].strip() if col_cod != -1 and len(row) > col_cod else ""
        raw_desc = limpar_texto(row[col_desc]) if col_desc != -1 and len(row) > col_desc else ""
        if not raw_cod or not raw_desc:
            continue

        cod = limpar_codigo(raw_cod)

        if secao_atual_ignorada:
            descartados_secao.append(
                ItemDescartado(
                    secao=secao_atual,
                    cod=cod,
                    descricao=raw_desc,
                    motivo="SECAO_IGNORADA",
                )
            )
            continue

        raw_emb = (
            limpar_texto(row[col_emb])
            if col_emb != -1 and len(row) > col_emb and str(row[col_emb]).strip()
            else "UN"
        )
        raw_venda = row[col_venda] if col_venda != -1 and len(row) > col_venda else "0,00"
        raw_oferta = row[col_oferta] if col_oferta != -1 and len(row) > col_oferta else "0,00"
        raw_hora = (
            limpar_texto(row[col_hora]) if col_hora != -1 and len(row) > col_hora else ""
        )

        item = ItemPreco(
            secao=secao_atual,
            cod=cod,
            descricao=raw_desc,
            emb=raw_emb or "UN",
            preco_venda=parse_moeda_br(raw_venda),
            preco_oferta=parse_moeda_br(raw_oferta),
            hora=raw_hora,
        )

        if item.preco_zerado:
            descartados_preco_zero.append(
                ItemDescartado(
                    secao=secao_atual,
                    cod=cod,
                    descricao=raw_desc,
                    motivo="PRECO_ZERADO",
                )
            )
            continue

        itens_validos.append(item)

    return ResultadoExtracao(
        empresa=EMPRESA_PADRAO,
        data_referencia=hoje_br_str(),
        origem_formato="CSV",
        itens_validos=itens_validos,
        descartados_secao=descartados_secao,
        descartados_preco_zero=descartados_preco_zero,
        alertas=[],
    )


def _detectar_mapa_colunas_xlsx(rows: list[tuple]) -> dict[str, int]:
    """Localiza índices exatos de Emb., Venda Atual e Oferta Atual no cabeçalho XLSX."""
    inicio_varejo_atual: int | None = None
    for row in rows[:12]:
        for idx, cell in enumerate(row):
            if cell is not None:
                c_norm = normalizar_texto_busca(str(cell))
                if "VAREJO" in c_norm and "ATUAL" in c_norm:
                    inicio_varejo_atual = idx
                    break
        if inicio_varejo_atual is not None:
            break

    col_emb = -1
    vendas_idx: list[int] = []
    ofertas_idx: list[int] = []

    for row in rows[:12]:
        norms = [normalizar_texto_busca(str(c)) if c is not None else "" for c in row]
        if any("PRODUTO" in n for n in norms) and any(n == "VENDA" for n in norms):
            for idx, n in enumerate(norms):
                if n in ("EMB.", "EMB", "EMBALAGEM") and col_emb == -1:
                    col_emb = idx
                elif n == "VENDA":
                    vendas_idx.append(idx)
                elif n == "OFERTA":
                    ofertas_idx.append(idx)
            break

    col_venda_atual = -1
    col_oferta_atual = -1

    if vendas_idx:
        if inicio_varejo_atual is not None:
            candidatos_v = [i for i in vendas_idx if i >= inicio_varejo_atual]
            col_venda_atual = candidatos_v[0] if candidatos_v else vendas_idx[-1]
        elif len(vendas_idx) >= 2:
            col_venda_atual = vendas_idx[1]
        else:
            col_venda_atual = vendas_idx[0]

    if ofertas_idx:
        if inicio_varejo_atual is not None:
            candidatos_o = [i for i in ofertas_idx if i >= inicio_varejo_atual]
            col_oferta_atual = candidatos_o[0] if candidatos_o else ofertas_idx[-1]
        elif len(ofertas_idx) >= 2:
            col_oferta_atual = ofertas_idx[1]
        else:
            col_oferta_atual = ofertas_idx[0]

    return {
        "emb": col_emb,
        "venda_atual": col_venda_atual,
        "oferta_atual": col_oferta_atual,
        "qtd_vendas": len(vendas_idx),
    }


def extrair_dados_xlsx(
    conteudo_bytes: bytes,
    palavras_ignoradas: Sequence[str] | None = None,
) -> ResultadoExtracao:
    regras_ignoradas = (
        list(palavras_ignoradas) if palavras_ignoradas is not None else PALAVRAS_CHAVE_PADRAO
    )

    wb = openpyxl.load_workbook(io.BytesIO(conteudo_bytes), data_only=True)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))

    empresa = EMPRESA_PADRAO
    data_referencia = hoje_br_str()
    alertas: list[str] = []

    titulo_relatorio = str(rows[0][0]) if rows and rows[0] and rows[0][0] else ""
    if "ANALITICO" not in normalizar_texto_busca(titulo_relatorio) and "analitico" not in ws.title.lower():
        alertas.append(
            "Planilha em formato simplificado detectada. Para descrições completas sem cortes, "
            "prefira exportar em CSV no Varejofácil."
        )

    for row in rows[:6]:
        for cell in row:
            if cell is None:
                continue
            c_str = str(cell).strip()
            c_norm = normalizar_texto_busca(c_str)
            if "SUPERMERCADO" in c_norm:
                empresa = limpar_texto(c_str)
            if "PERIODO" in c_norm or "LOJA:" in c_norm:
                datas = _RE_DATA.findall(c_str)
                if datas:
                    data_referencia = datas[-1]

    mapa = _detectar_mapa_colunas_xlsx(rows)
    col_emb = mapa["emb"]
    col_venda = mapa["venda_atual"]
    col_oferta = mapa["oferta_atual"]

    itens_validos: list[ItemPreco] = []
    descartados_secao: list[ItemDescartado] = []
    descartados_preco_zero: list[ItemDescartado] = []

    secao_atual = "GERAL"
    secao_atual_ignorada = secao_deve_ser_ignorada(secao_atual, regras_ignoradas)

    for row in rows:
        if not any(cell is not None for cell in row):
            continue

        # 1. Verifica se a linha declara uma nova Seção (regex estrita 'Seção:')
        sec_encontrada: str | None = None
        for idx, cell in enumerate(row):
            if cell is None:
                continue
            m_sec = _RE_SECAO.match(str(cell).strip())
            if m_sec:
                resto_mesma_celula = limpar_texto(m_sec.group(1))
                demais_celulas = [
                    limpar_texto(c)
                    for j, c in enumerate(row)
                    if j > idx and c is not None and str(c).strip()
                ]
                partes = [p for p in [resto_mesma_celula, *demais_celulas] if p]
                sec_encontrada = " ".join(partes) if partes else "GERAL"
                break

        if sec_encontrada is not None:
            secao_atual = sec_encontrada
            secao_atual_ignorada = secao_deve_ser_ignorada(secao_atual, regras_ignoradas)
            continue

        # 2. Verifica se a linha é um produto ("00000000000786 - ARROZ TIO URBANO")
        prod_cod: str | None = None
        prod_desc: str | None = None
        for cell in row:
            if cell is None:
                continue
            m_prod = _RE_PRODUTO_XLSX.match(str(cell).strip())
            if m_prod:
                prod_cod = limpar_codigo(m_prod.group(1))
                prod_desc = limpar_texto(m_prod.group(2))
                break

        if not prod_cod or not prod_desc:
            continue

        if secao_atual_ignorada:
            descartados_secao.append(
                ItemDescartado(
                    secao=secao_atual,
                    cod=prod_cod,
                    descricao=prod_desc,
                    motivo="SECAO_IGNORADA",
                )
            )
            continue

        # Embalagem real da coluna mapeada
        emb_val = "UN"
        if col_emb != -1 and len(row) > col_emb and row[col_emb] is not None:
            emb_txt = limpar_texto(row[col_emb])
            if emb_txt:
                emb_val = emb_txt

        # Preço de venda atual e oferta atual (mapeamento por cabeçalho com fallback seguro)
        if col_venda != -1 and len(row) > col_venda:
            preco_venda = parse_moeda_br(row[col_venda])
            preco_oferta = (
                parse_moeda_br(row[col_oferta])
                if col_oferta != -1 and len(row) > col_oferta
                else parse_moeda_br("0,00")
            )
        else:
            money_vals = [str(x).strip() for x in row if x is not None and "R$" in str(x)]
            if len(money_vals) >= 4:
                preco_venda = parse_moeda_br(money_vals[2])
                preco_oferta = parse_moeda_br(money_vals[3])
            elif len(money_vals) >= 3:
                preco_venda = parse_moeda_br(money_vals[2])
                preco_oferta = parse_moeda_br("0,00")
            elif len(money_vals) >= 1:
                preco_venda = parse_moeda_br(money_vals[0])
                preco_oferta = parse_moeda_br("0,00")
            else:
                preco_venda = parse_moeda_br("0,00")
                preco_oferta = parse_moeda_br("0,00")

        # Último horário HH:MM na linha corresponde à alteração atual (não à anterior)
        time_vals = [
            str(x).strip()
            for x in row
            if x is not None and _RE_HORA.match(str(x).strip())
        ]
        hora_atual = time_vals[-1] if time_vals else ""

        item = ItemPreco(
            secao=secao_atual,
            cod=prod_cod,
            descricao=prod_desc,
            emb=emb_val,
            preco_venda=preco_venda,
            preco_oferta=preco_oferta,
            hora=hora_atual,
        )

        if item.preco_zerado:
            descartados_preco_zero.append(
                ItemDescartado(
                    secao=secao_atual,
                    cod=prod_cod,
                    descricao=prod_desc,
                    motivo="PRECO_ZERADO",
                )
            )
            continue

        itens_validos.append(item)

    return ResultadoExtracao(
        empresa=empresa,
        data_referencia=data_referencia,
        origem_formato="XLSX",
        itens_validos=itens_validos,
        descartados_secao=descartados_secao,
        descartados_preco_zero=descartados_preco_zero,
        alertas=alertas,
    )


def extrair_dados_arquivo(
    conteudo_bytes: bytes,
    nome_arquivo: str = "",
    palavras_ignoradas: Sequence[str] | None = None,
) -> ResultadoExtracao:
    """Detecta formato CSV ou XLSX e retorna ResultadoExtracao padronizado."""
    nome_lower = (nome_arquivo or "").lower().strip()
    if nome_lower.endswith(".csv"):
        return extrair_dados_csv(conteudo_bytes, palavras_ignoradas=palavras_ignoradas)

    try:
        return extrair_dados_xlsx(conteudo_bytes, palavras_ignoradas=palavras_ignoradas)
    except Exception:
        return extrair_dados_csv(conteudo_bytes, palavras_ignoradas=palavras_ignoradas)
