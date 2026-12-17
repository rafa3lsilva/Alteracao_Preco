from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Sequence

import gspread
import streamlit as st
from google.oauth2.service_account import Credentials

from src.filters import calcular_fingerprint_itens, normalizar_chave_comparacao
from src.models import (
    PALAVRAS_CHAVE_PADRAO,
    ItemPreco,
    LoteRegistrado,
    limpar_codigo,
    parse_moeda_br,
)
from src.timezone import agora_br, hora_br_str

ABA_LOTES = "lotes_itens"
ABA_CONFIG = "configuracoes"

CABECALHO_LOTES = [
    "lote_id",
    "data_ref",
    "criado_em",
    "numero_lote",
    "status",
    "fingerprint",
    "empresa",
    "secao",
    "chave_item",
    "codigo",
    "descricao",
    "emb",
    "preco_venda",
    "preco_oferta",
    "em_oferta",
    "preco_vigente",
]

CABECALHO_CONFIG = ["chave", "valor_json", "atualizado_em"]
CHAVE_CONFIG_IGNORADAS = "palavras_chave_ignoradas"


@dataclass
class EstadoDiaCloud:
    conectado: bool
    erro: str | None = None
    lotes_ativos: list[LoteRegistrado] = field(default_factory=list)
    chaves_impressas_normalizadas: set[str] = field(default_factory=set)

    @property
    def proximo_numero_lote(self) -> int:
        if not self.lotes_ativos:
            return 1
        return max(lote.numero_lote for lote in self.lotes_ativos) + 1


@st.cache_resource(show_spinner=False)
def obter_planilha_gsheets() -> tuple[Any | None, str | None]:
    """Autentica no Google Sheets uma única vez por processo via st.secrets."""
    try:
        if (
            not hasattr(st, "secrets")
            or "connections" not in st.secrets
            or "gsheets" not in st.secrets["connections"]
        ):
            return (
                None,
                "Configuração `[connections.gsheets]` não encontrada em `st.secrets`.",
            )

        cfg = st.secrets["connections"]["gsheets"]
        spreadsheet_url = cfg.get("spreadsheet")
        if not spreadsheet_url:
            return None, "URL da planilha (`spreadsheet`) ausente em `[connections.gsheets]`."

        scopes = [
            "https://www.googleapis.com/auth/spreadsheets",
            "https://www.googleapis.com/auth/drive",
        ]
        creds_info = {
            "type": cfg.get("type", "service_account"),
            "project_id": cfg.get("project_id"),
            "private_key_id": cfg.get("private_key_id"),
            "private_key": cfg.get("private_key"),
            "client_email": cfg.get("client_email"),
            "client_id": cfg.get("client_id"),
            "auth_uri": cfg.get("auth_uri", "https://accounts.google.com/o/oauth2/auth"),
            "token_uri": cfg.get("token_uri", "https://oauth2.googleapis.com/token"),
            "auth_provider_x509_cert_url": cfg.get("auth_provider_x509_cert_url"),
            "client_x509_cert_url": cfg.get("client_x509_cert_url"),
        }
        creds = Credentials.from_service_account_info(creds_info, scopes=scopes)
        client = gspread.authorize(creds)
        spreadsheet = client.open_by_url(spreadsheet_url)
        return spreadsheet, None
    except Exception as exc:
        return None, f"Falha ao conectar no Google Sheets: {exc}"


def _garantir_aba(spreadsheet: Any, titulo: str, cabecalho: list[str]) -> Any:
    try:
        ws = spreadsheet.worksheet(titulo)
    except gspread.exceptions.WorksheetNotFound:
        ws = spreadsheet.add_worksheet(title=titulo, rows=1000, cols=max(len(cabecalho), 10))
        ws.append_row(cabecalho, value_input_option="RAW")
        return ws

    valores_cabecalho = ws.row_values(1)
    if not valores_cabecalho:
        ws.append_row(cabecalho, value_input_option="RAW")
    return ws


def garantir_estrutura_abas(spreadsheet: Any) -> tuple[Any, Any]:
    """Garante existência das abas estruturadas 'lotes_itens' e 'configuracoes'."""
    ws_lotes = _garantir_aba(spreadsheet, ABA_LOTES, CABECALHO_LOTES)
    ws_config = _garantir_aba(spreadsheet, ABA_CONFIG, CABECALHO_CONFIG)
    return ws_lotes, ws_config


def _linhas_para_dicts(rows: list[list[str]], cabecalho_esperado: list[str]) -> list[dict[str, str]]:
    if not rows:
        return []
    header = [str(c).strip() for c in rows[0]]
    colunas = header if header else cabecalho_esperado
    resultado: list[dict[str, str]] = []
    for row in rows[1:]:
        if not any(str(c).strip() for c in row):
            continue
        item = {}
        for idx, col in enumerate(colunas):
            item[col] = str(row[idx]).strip() if idx < len(row) else ""
        resultado.append(item)
    return resultado


def _carregar_estado_dia_da_planilha(spreadsheet: Any, data_ref: str) -> EstadoDiaCloud:
    ws_lotes, _ = garantir_estrutura_abas(spreadsheet)
    rows = ws_lotes.get_all_values()
    registros = _linhas_para_dicts(rows, CABECALHO_LOTES)

    lotes_map: dict[str, LoteRegistrado] = {}
    chaves_impressas: set[str] = set()

    for reg in registros:
        if reg.get("data_ref", "").strip() != data_ref.strip():
            continue
        if reg.get("status", "").strip().upper() != "ATIVO":
            continue

        lote_id = reg.get("lote_id", "").strip()
        if not lote_id:
            continue

        try:
            numero_lote = int(reg.get("numero_lote", "1") or "1")
        except ValueError:
            numero_lote = 1

        if lote_id not in lotes_map:
            lotes_map[lote_id] = LoteRegistrado(
                lote_id=lote_id,
                numero_lote=numero_lote,
                data_ref=data_ref,
                horario=reg.get("criado_em", "--:--"),
                empresa=reg.get("empresa", "SUPERMERCADO JEAN LTDA") or "SUPERMERCADO JEAN LTDA",
                fingerprint=reg.get("fingerprint", ""),
                itens=[],
            )

        item = ItemPreco(
            secao=reg.get("secao", "GERAL") or "GERAL",
            cod=limpar_codigo(reg.get("codigo", "")),
            descricao=reg.get("descricao", ""),
            emb=reg.get("emb", "UN") or "UN",
            preco_venda=parse_moeda_br(reg.get("preco_venda", "0")),
            preco_oferta=parse_moeda_br(reg.get("preco_oferta", "0")),
            hora=reg.get("criado_em", ""),
        )
        lotes_map[lote_id].itens.append(item)

        chave_raw = reg.get("chave_item", "") or item.chave_item
        chaves_impressas.add(normalizar_chave_comparacao(chave_raw))

    lotes_ativos = sorted(lotes_map.values(), key=lambda l: (l.numero_lote, l.horario))

    # Compatibilidade de leitura com a aba legada (sheet1) caso o deploy ocorra no meio do dia
    if not lotes_ativos:
        try:
            sheet1 = spreadsheet.sheet1
            if sheet1.title not in (ABA_LOTES, ABA_CONFIG):
                legacy_rows = sheet1.get_all_values()
                legacy_dicts = _linhas_para_dicts(legacy_rows, [])
                for reg in legacy_dicts:
                    if reg.get("data", "").strip() == data_ref.strip():
                        k_leg = reg.get("chave_item", "").strip()
                        if k_leg:
                            chaves_impressas.add(normalizar_chave_comparacao(k_leg))
        except Exception:
            pass

    return EstadoDiaCloud(
        conectado=True,
        erro=None,
        lotes_ativos=lotes_ativos,
        chaves_impressas_normalizadas=chaves_impressas,
    )


def _carregar_palavras_da_planilha(spreadsheet: Any) -> list[str]:
    _, ws_config = garantir_estrutura_abas(spreadsheet)
    rows = ws_config.get_all_values()
    registros = _linhas_para_dicts(rows, CABECALHO_CONFIG)

    for reg in registros:
        if reg.get("chave") == CHAVE_CONFIG_IGNORADAS:
            try:
                lista = json.loads(reg.get("valor_json", "[]"))
                if isinstance(lista, list):
                    limpas = [str(x).strip().upper() for x in lista if str(x).strip()]
                    return limpas
            except json.JSONDecodeError:
                break

    # Inicializa configuração padrão na nuvem na primeira execução
    agora_iso = agora_br().strftime("%d/%m/%Y %H:%M:%S")
    ws_config.append_row(
        [
            CHAVE_CONFIG_IGNORADAS,
            json.dumps(PALAVRAS_CHAVE_PADRAO, ensure_ascii=False),
            agora_iso,
        ],
        value_input_option="RAW",
    )
    return list(PALAVRAS_CHAVE_PADRAO)


def _salvar_palavras_na_planilha(
    spreadsheet: Any, novas_palavras: Sequence[str]
) -> tuple[bool, str]:
    _, ws_config = garantir_estrutura_abas(spreadsheet)
    limpas: list[str] = []
    vistas: set[str] = set()
    for p in novas_palavras:
        p_norm = str(p).strip().upper()
        if p_norm and p_norm not in vistas:
            limpas.append(p_norm)
            vistas.add(p_norm)

    payload_json = json.dumps(limpas, ensure_ascii=False)
    agora_str = agora_br().strftime("%d/%m/%Y %H:%M:%S")

    rows = ws_config.get_all_values()
    linha_alvo: int | None = None
    for idx, row in enumerate(rows[1:], start=2):
        if row and str(row[0]).strip() == CHAVE_CONFIG_IGNORADAS:
            linha_alvo = idx
            break

    if linha_alvo is not None:
        ws_config.batch_update(
            [
                {
                    "range": f"B{linha_alvo}:C{linha_alvo}",
                    "values": [[payload_json, agora_str]],
                }
            ]
        )
    else:
        ws_config.append_row(
            [CHAVE_CONFIG_IGNORADAS, payload_json, agora_str],
            value_input_option="RAW",
        )

    return True, f"Regras atualizadas na nuvem ({len(limpas)} palavras-chave)."


def _registrar_novo_lote_na_planilha(
    spreadsheet: Any,
    data_ref: str,
    empresa: str,
    itens: Sequence[ItemPreco],
) -> tuple[bool, str, int | None]:
    if not itens:
        return False, "Nenhum item selecionado para registrar.", None

    estado_fresco = _carregar_estado_dia_da_planilha(spreadsheet, data_ref)
    fingerprint = calcular_fingerprint_itens(data_ref, itens)

    for lote in estado_fresco.lotes_ativos:
        if lote.fingerprint == fingerprint:
            return (
                False,
                f"Este conjunto exato já está salvo no {lote.numero_lote}º lote.",
                lote.numero_lote,
            )

    numero_lote = estado_fresco.proximo_numero_lote
    horario = hora_br_str()
    lote_id = f"{data_ref.replace('/', '')}-L{numero_lote:02d}-{horario.replace(':', '')}"

    ws_lotes, _ = garantir_estrutura_abas(spreadsheet)
    novas_linhas: list[list[str]] = []
    for it in itens:
        novas_linhas.append(
            [
                lote_id,
                data_ref,
                horario,
                str(numero_lote),
                "ATIVO",
                fingerprint,
                empresa,
                it.secao,
                it.chave_item,
                it.cod,
                it.descricao,
                it.emb,
                f"{it.preco_venda:.2f}",
                f"{it.preco_oferta:.2f}",
                "SIM" if it.em_oferta else "NAO",
                f"{it.preco_vigente:.2f}",
            ]
        )

    ws_lotes.append_rows(novas_linhas, value_input_option="RAW")
    return True, f"{numero_lote}º lote registrado na nuvem ({len(itens)} itens).", numero_lote


def _desfazer_ultimo_lote_na_planilha(spreadsheet: Any, data_ref: str) -> tuple[bool, str]:
    ws_lotes, _ = garantir_estrutura_abas(spreadsheet)
    rows = ws_lotes.get_all_values()
    if len(rows) <= 1:
        return False, "Nenhum lote ativo encontrado para esta data."

    lotes_linhas: dict[str, tuple[int, list[int]]] = {}
    for row_idx, row in enumerate(rows[1:], start=2):
        if len(row) < 5:
            continue
        r_lote_id = str(row[0]).strip()
        r_data = str(row[1]).strip()
        r_num_raw = str(row[3]).strip()
        r_status = str(row[4]).strip().upper()
        if r_data == data_ref.strip() and r_status == "ATIVO" and r_lote_id:
            try:
                r_num = int(r_num_raw)
            except ValueError:
                r_num = 1
            if r_lote_id not in lotes_linhas:
                lotes_linhas[r_lote_id] = (r_num, [])
            lotes_linhas[r_lote_id][1].append(row_idx)

    if not lotes_linhas:
        return False, "Nenhum lote ativo encontrado para desfazer."

    ultimo_lote_id, (ultimo_num, linhas_alvo) = max(
        lotes_linhas.items(), key=lambda kv: (kv[1][0], kv[0])
    )
    updates = [{"range": f"E{idx}", "values": [["CANCELADO"]]} for idx in linhas_alvo]
    ws_lotes.batch_update(updates)
    return (
        True,
        f"{ultimo_num}º lote desfeito ({len(linhas_alvo)} itens voltaram para a fila).",
    )


def _resetar_lotes_dia_na_planilha(spreadsheet: Any, data_ref: str) -> tuple[bool, str]:
    ws_lotes, _ = garantir_estrutura_abas(spreadsheet)
    rows = ws_lotes.get_all_values()
    if len(rows) <= 1:
        return False, "Nenhum registro ativo encontrado para esta data."

    linhas_alvo: list[int] = []
    for row_idx, row in enumerate(rows[1:], start=2):
        if len(row) < 5:
            continue
        r_data = str(row[1]).strip()
        r_status = str(row[4]).strip().upper()
        if r_data == data_ref.strip() and r_status == "ATIVO":
            linhas_alvo.append(row_idx)

    if not linhas_alvo:
        return False, "Nenhum registro ativo encontrado para resetar."

    updates = [{"range": f"E{idx}", "values": [["CANCELADO"]]} for idx in linhas_alvo]
    ws_lotes.batch_update(updates)
    return True, f"Memória do dia {data_ref} resetada ({len(linhas_alvo)} itens cancelados)."


# ----------------- API PÚBLICA COM CACHE STREAMLIT -----------------


@st.cache_data(ttl="5m", max_entries=32, show_spinner=False)
def carregar_estado_dia(data_ref: str) -> EstadoDiaCloud:
    spreadsheet, erro = obter_planilha_gsheets()
    if spreadsheet is None:
        return EstadoDiaCloud(conectado=False, erro=erro)
    try:
        return _carregar_estado_dia_da_planilha(spreadsheet, data_ref)
    except Exception as exc:
        return EstadoDiaCloud(
            conectado=False,
            erro=f"Erro ao ler lotes do Google Sheets: {exc}",
        )


@st.cache_data(ttl="10m", max_entries=4, show_spinner=False)
def carregar_palavras_ignoradas() -> list[str]:
    spreadsheet, _ = obter_planilha_gsheets()
    if spreadsheet is None:
        return list(PALAVRAS_CHAVE_PADRAO)
    try:
        return _carregar_palavras_da_planilha(spreadsheet)
    except Exception:
        return list(PALAVRAS_CHAVE_PADRAO)


def registrar_novo_lote(
    data_ref: str, empresa: str, itens: Sequence[ItemPreco]
) -> tuple[bool, str, int | None]:
    spreadsheet, erro = obter_planilha_gsheets()
    if spreadsheet is None:
        return False, erro or "Google Sheets indisponível.", None
    try:
        ok, msg, num = _registrar_novo_lote_na_planilha(spreadsheet, data_ref, empresa, itens)
        carregar_estado_dia.clear()
        return ok, msg, num
    except Exception as exc:
        return False, f"Erro ao salvar lote na nuvem: {exc}", None


def desfazer_ultimo_lote(data_ref: str) -> tuple[bool, str]:
    spreadsheet, erro = obter_planilha_gsheets()
    if spreadsheet is None:
        return False, erro or "Google Sheets indisponível."
    try:
        ok, msg = _desfazer_ultimo_lote_na_planilha(spreadsheet, data_ref)
        carregar_estado_dia.clear()
        return ok, msg
    except Exception as exc:
        return False, f"Erro ao desfazer último lote: {exc}"


def resetar_lotes_dia(data_ref: str) -> tuple[bool, str]:
    spreadsheet, erro = obter_planilha_gsheets()
    if spreadsheet is None:
        return False, erro or "Google Sheets indisponível."
    try:
        ok, msg = _resetar_lotes_dia_na_planilha(spreadsheet, data_ref)
        carregar_estado_dia.clear()
        return ok, msg
    except Exception as exc:
        return False, f"Erro ao resetar dia na nuvem: {exc}"


def salvar_palavras_ignoradas(novas_palavras: Sequence[str]) -> tuple[bool, str]:
    spreadsheet, erro = obter_planilha_gsheets()
    if spreadsheet is None:
        return False, erro or "Google Sheets indisponível."
    try:
        ok, msg = _salvar_palavras_na_planilha(spreadsheet, novas_palavras)
        carregar_palavras_ignoradas.clear()
        return ok, msg
    except Exception as exc:
        return False, f"Erro ao salvar regras na nuvem: {exc}"
