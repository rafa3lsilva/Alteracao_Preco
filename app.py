from __future__ import annotations

import hashlib
from collections import Counter
from datetime import date, datetime

import pandas as pd
import streamlit as st

from src.cloud_storage import (
    carregar_estado_dia,
    carregar_palavras_ignoradas,
    desfazer_ultimo_lote,
    registrar_novo_lote,
    resetar_lotes_dia,
    salvar_palavras_ignoradas,
)
from src.filters import (
    agrupar_por_secao,
    filtrar_itens_operacao,
    normalizar_chave_comparacao,
)
from src.models import PALAVRAS_CHAVE_PADRAO, ItemPreco, LoteRegistrado, ResultadoExtracao
from src.parsers import extrair_dados_arquivo
from src.pdf_generator import gerar_pdf_bytes
from src.timezone import hoje_br_date

st.set_page_config(
    page_title="Alteração de preços",
    page_icon=":material/sell:",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ----------------- ESTADO INICIAL -----------------
st.session_state.setdefault("data_ref_date", hoje_br_date())
st.session_state.setdefault("itens_desmarcados", set())
st.session_state.setdefault("ultimo_arquivo_hash", None)
st.session_state.setdefault("editor_rev", 0)
st.session_state.setdefault("toast_pendente", None)

if st.session_state["toast_pendente"]:
    msg_toast, icon_toast = st.session_state["toast_pendente"]
    st.session_state["toast_pendente"] = None
    st.toast(msg_toast, icon=icon_toast)


# ----------------- FUNÇÕES CACHEADAS -----------------
@st.cache_data(max_entries=10, show_spinner=False)
def extrair_arquivo_cacheado(
    conteudo_bytes: bytes,
    nome_arquivo: str,
    palavras_ignoradas: tuple[str, ...],
) -> ResultadoExtracao:
    return extrair_dados_arquivo(
        conteudo_bytes=conteudo_bytes,
        nome_arquivo=nome_arquivo,
        palavras_ignoradas=palavras_ignoradas,
    )


@st.cache_data(max_entries=24, show_spinner=False)
def gerar_pdf_cacheado(
    empresa: str,
    data_ref: str,
    itens_tuple: tuple[ItemPreco, ...],
    titulo_lote: str,
    forcar_quebra_secao: bool,
) -> bytes:
    secoes = agrupar_por_secao(itens_tuple)
    return gerar_pdf_bytes(
        empresa=empresa,
        data_ref=data_ref,
        secoes_itens=secoes,
        titulo_lote=titulo_lote,
        forcar_quebra_secao=forcar_quebra_secao,
    )


def _parse_data_br_para_date(data_str: str) -> date | None:
    try:
        return datetime.strptime(data_str.strip(), "%d/%m/%Y").date()
    except ValueError:
        return None


# ----------------- MODAIS DE CONFIRMAÇÃO -----------------
@st.dialog("Desfazer último lote")
def dialog_desfazer_ultimo_lote(data_ref: str, ultimo_lote: LoteRegistrado) -> None:
    st.warning(
        f"Você está prestes a desfazer o **{ultimo_lote.numero_lote}º lote** "
        f"de **{data_ref}** (gerado às `{ultimo_lote.horario}` com **{len(ultimo_lote.itens)} itens**)."
    )
    st.caption(
        "Os itens desse lote voltarão imediatamente para a fila de pendentes. "
        "Os demais lotes e datas anteriores permanecem intactos."
    )
    with st.container(horizontal=True, horizontal_alignment="right"):
        if st.button("Cancelar", width="content"):
            st.rerun()
        if st.button("Confirmar", type="primary", icon=":material/undo:", width="content"):
            ok, msg = desfazer_ultimo_lote(data_ref)
            st.session_state["toast_pendente"] = (
                msg,
                ":material/check_circle:" if ok else ":material/error:",
            )
            st.rerun()


@st.dialog("Resetar memória do dia")
def dialog_resetar_dia(data_ref: str, qtd_lotes: int, qtd_itens: int) -> None:
    st.error(
        f"Todos os **{qtd_lotes} lote(s)** ativos de **{data_ref}** "
        f"({qtd_itens} itens) serão cancelados."
    )
    st.caption(
        "Apenas os registros desta data serão marcados como cancelados na nuvem. "
        "O histórico de outros dias não é afetado."
    )
    with st.container(horizontal=True, horizontal_alignment="right"):
        if st.button("Cancelar", width="content"):
            st.rerun()
        if st.button(
            "Confirmar reset",
            type="primary",
            icon=":material/delete_sweep:",
            width="content",
        ):
            ok, msg = resetar_lotes_dia(data_ref)
            st.session_state["toast_pendente"] = (
                msg,
                ":material/check_circle:" if ok else ":material/error:",
            )
            st.rerun()


@st.dialog("Gerenciar seções ignoradas")
def dialog_gerenciar_secoes_ignoradas(palavras_atuais: list[str]) -> None:
    st.caption(
        "Seções que contenham qualquer uma das palavras abaixo são descartadas "
        "automaticamente do relatório (a comparação ignora acentos e maiúsculas)."
    )
    texto_inicial = "\n".join(palavras_atuais)
    texto_editado = st.text_area(
        "Palavras-chave ignoradas (uma por linha)",
        value=texto_inicial,
        height=240,
        key="input_palavras_ignoradas",
    )
    with st.container(horizontal=True, horizontal_alignment="right"):
        if st.button("Restaurar padrão", icon=":material/restart_alt:", width="content"):
            ok, msg = salvar_palavras_ignoradas(PALAVRAS_CHAVE_PADRAO)
            extrair_arquivo_cacheado.clear()
            st.session_state["toast_pendente"] = (
                msg,
                ":material/check_circle:" if ok else ":material/error:",
            )
            st.rerun()
        if st.button("Salvar regras", type="primary", icon=":material/save:", width="content"):
            novas = [ln.strip() for ln in texto_editado.splitlines() if ln.strip()]
            ok, msg = salvar_palavras_ignoradas(novas)
            extrair_arquivo_cacheado.clear()
            st.session_state["toast_pendente"] = (
                msg,
                ":material/check_circle:" if ok else ":material/error:",
            )
            st.rerun()


# ----------------- CARREGAMENTO CLOUD -----------------
palavras_ignoradas = carregar_palavras_ignoradas()
data_ref_atual: date = st.session_state["data_ref_date"]
data_ref_str = data_ref_atual.strftime("%d/%m/%Y")
estado_dia = carregar_estado_dia(data_ref_str)

# ----------------- SIDEBAR -----------------
with st.sidebar:
    st.title(":material/history: Memória e lotes")

    if estado_dia.conectado:
        st.caption(":green-badge[Google Sheets conectado]")
    else:
        st.error(
            estado_dia.erro
            or "Não foi possível conectar ao Google Sheets. Verifique `[connections.gsheets]` em `st.secrets`."
        )

    nova_data = st.date_input(
        "Data de referência",
        value=data_ref_atual,
        format="DD/MM/YYYY",
        key="widget_data_ref",
    )
    if nova_data != data_ref_atual:
        st.session_state["data_ref_date"] = nova_data
        st.rerun()

    st.divider()

    lotes_ativos = estado_dia.lotes_ativos
    total_itens_dia = sum(len(l.itens) for l in lotes_ativos)

    if lotes_ativos:
        st.markdown(
            f"**{len(lotes_ativos)} lote(s) ativo(s)** em `{data_ref_str}` "
            f"({total_itens_dia} itens impressos)"
        )
        data_limpa = data_ref_str.replace("/", "-")
        for lote in reversed(lotes_ativos):
            with st.container(border=True):
                st.markdown(f"**{lote.numero_lote}º lote** • `{lote.horario}`")
                qtd_of_lote = sum(1 for it in lote.itens if it.em_oferta)
                detalhe_of = f" • {qtd_of_lote} oferta(s)" if qtd_of_lote else ""
                st.caption(f"{len(lote.itens)} item(ns){detalhe_of}")
                pdf_reimp = gerar_pdf_cacheado(
                    empresa=lote.empresa,
                    data_ref=lote.data_ref,
                    itens_tuple=tuple(lote.itens),
                    titulo_lote=f"REIMPRESSÃO — {lote.numero_lote}º LOTE",
                    forcar_quebra_secao=False,
                )
                st.download_button(
                    label="Reimprimir PDF",
                    data=pdf_reimp,
                    file_name=f"REIMPRESSAO_LOTE_{lote.numero_lote}_{data_limpa}.pdf",
                    mime="application/pdf",
                    icon=":material/print:",
                    key=f"reprint_{lote.lote_id}",
                    width="stretch",
                )
    elif estado_dia.chaves_impressas_normalizadas:
        st.info(
            f"Encontrados **{len(estado_dia.chaves_impressas_normalizadas)} itens** "
            f"no histórico legado de `{data_ref_str}`."
        )
    else:
        st.info(f"Nenhum lote registrado para `{data_ref_str}`.")

    st.divider()

    if st.button(
        "Desfazer último lote",
        icon=":material/undo:",
        disabled=not lotes_ativos or not estado_dia.conectado,
        width="stretch",
    ):
        dialog_desfazer_ultimo_lote(data_ref_str, lotes_ativos[-1])

    if st.button(
        "Resetar memória do dia",
        icon=":material/delete_sweep:",
        disabled=not lotes_ativos or not estado_dia.conectado,
        width="stretch",
    ):
        dialog_resetar_dia(data_ref_str, len(lotes_ativos), total_itens_dia)

    st.divider()

    if st.button(
        f"Seções ignoradas ({len(palavras_ignoradas)})",
        icon=":material/tune:",
        disabled=not estado_dia.conectado,
        width="stretch",
    ):
        dialog_gerenciar_secoes_ignoradas(palavras_ignoradas)

    with st.expander("Como funciona a rotina", icon=":material/menu_book:"):
        st.markdown(
            "- **Lotes contínuos:** cada nova geração filtra automaticamente o que já foi impresso hoje (1º, 2º, 3º lote...).\n"
            "- **Ofertas detectadas:** itens em promoção saem com selo `[OFERTA]` e entram novamente na fila ao entrar ou sair de oferta.\n"
            "- **Seleção parcial:** desmarcar uma seção ou item deixa-o pendente para o próximo lote."
        )

# ----------------- CONTEÚDO PRINCIPAL -----------------
st.title(":material/sell: Relatório de alteração de preços")
st.caption(
    "Conferência de gôndola 100% Web para exportações do Varejofácil, com detecção de ofertas, "
    "lotes incrementais na nuvem e reimpressão sob demanda."
)

uploaded_file = st.file_uploader(
    "Carregue o arquivo exportado do Varejofácil (.csv ou .xlsx)",
    type=["csv", "xlsx"],
    help="Prefira o formato CSV para descrições completas sem cortes.",
)

if uploaded_file is None:
    st.info(
        "Envie o arquivo `.csv` ou `.xlsx` exportado do Varejofácil no campo acima para iniciar a conferência.",
        icon=":material/upload_file:",
    )
    col_exp, col_vant = st.columns(2)
    with col_exp:
        with st.container(border=True):
            st.subheader(":material/checklist: Como exportar no Varejofácil")
            st.markdown(
                "1. Acesse **Home → Venda → Relatórios preço** (*Listagem de preços*).\n"
                "2. **Loja:** `1` (*SUPERMERCADO JEAN LTDA*).\n"
                "3. **Origem:** `REAJUSTE INDIVIDUAL` e `NOTA FISCAL`.\n"
                "4. **Tipo:** **Produtos com Preços Alterados** (*obrigatório*).\n"
                "5. **Período:** Data de hoje (*inicial e final*).\n"
                "6. **Quebra:** **Seção** (*obrigatório*).\n"
                "7. **Exportar:** escolha **CSV** (recomendado para nomes completos) ou **Excel (`.xlsx`)**."
            )
    with col_vant:
        with st.container(border=True):
            st.subheader(":material/bolt: Recursos desta versão Web")
            st.markdown(
                "- **Selo de oferta na gôndola:** destaca o preço promocional e detecta entrada ou saída de oferta entre lotes.\n"
                "- **Coluna de conferência no PDF:** quadradinho `[ ]` em cada produto para marcação à caneta.\n"
                "- **Lotes ilimitados no dia:** gere quantos lotes precisar; o sistema imprime apenas as novidades.\n"
                "- **Reimpressão e desfazer:** reimprima qualquer lote do dia na barra lateral ou desfaça o último lote em 1 clique."
            )
    st.stop()

# ----------------- PROCESSAMENTO DO ARQUIVO -----------------
file_bytes = uploaded_file.getvalue()
file_hash = hashlib.sha256(file_bytes).hexdigest()

try:
    resultado = extrair_arquivo_cacheado(
        conteudo_bytes=file_bytes,
        nome_arquivo=uploaded_file.name,
        palavras_ignoradas=tuple(palavras_ignoradas),
    )
except Exception as exc:
    st.error(f"Erro ao processar o arquivo `{uploaded_file.name}`: {exc}")
    st.stop()

# Ao trocar de arquivo, limpa seleções manuais e sincroniza data se XLSX informar data válida
if st.session_state["ultimo_arquivo_hash"] != file_hash:
    st.session_state["ultimo_arquivo_hash"] = file_hash
    st.session_state["itens_desmarcados"] = set()
    st.session_state["editor_rev"] += 1
    if resultado.origem_formato == "XLSX":
        data_arq = _parse_data_br_para_date(resultado.data_referencia)
        if data_arq and data_arq != st.session_state["data_ref_date"]:
            st.session_state["data_ref_date"] = data_arq
            st.rerun()

for alerta in resultado.alertas:
    st.warning(alerta, icon=":material/warning:")

# ----------------- CONTROLES DE MODO E FILTROS -----------------
proximo_num = estado_dia.proximo_numero_lote
chaves_ja_impressas = estado_dia.chaves_impressas_normalizadas

with st.container(border=True):
    modo_raw = st.segmented_control(
        "Modo de geração",
        options=["ineditos", "consolidado"],
        default="ineditos",
        format_func=lambda m: (
            f"Próximo lote ({proximo_num}º lote — apenas inéditos)"
            if m == "ineditos"
            else "Consolidado do dia (consulta sem gravar)"
        ),
        key="modo_geracao",
    )
    modo = modo_raw or "ineditos"

    candidatos_modo, _ = filtrar_itens_operacao(
        itens_validos=resultado.itens_validos,
        chaves_ja_impressas=chaves_ja_impressas,
        modo=modo,
    )

    secoes_disponiveis = list(dict.fromkeys(it.secao for it in candidatos_modo))

    secoes_selecionadas = st.multiselect(
        "Filtrar seções para este PDF",
        options=secoes_disponiveis,
        default=secoes_disponiveis,
        placeholder="Selecione uma ou mais seções",
        key=f"secoes_{file_hash[:8]}_{modo}_{len(secoes_disponiveis)}",
    )

    c_busca, c_of, c_quebra = st.columns([3, 1.3, 1.5], vertical_alignment="bottom")
    with c_busca:
        termo_busca = st.text_input(
            "Buscar por código ou descrição",
            placeholder="Ex.: 31555 ou ORAL B",
            key="busca_item",
        )
    with c_of:
        apenas_ofertas = st.toggle("Apenas ofertas", value=False, key="toggle_ofertas")
    with c_quebra:
        forcar_quebra_secao = st.toggle(
            "Quebrar página por seção",
            value=False,
            key="toggle_quebra_secao",
        )

_, itens_visiveis = filtrar_itens_operacao(
    itens_validos=resultado.itens_validos,
    chaves_ja_impressas=chaves_ja_impressas,
    modo=modo,
    secoes_selecionadas=secoes_selecionadas,
    termo_busca=termo_busca,
    apenas_ofertas=apenas_ofertas,
)

# Contagem de itens do arquivo já impressos hoje
qtd_ja_impressos_arquivo = sum(
    1
    for it in resultado.itens_validos
    if normalizar_chave_comparacao(it.chave_item) in chaves_ja_impressas
)
total_descartados = len(resultado.descartados_secao) + len(resultado.descartados_preco_zero)

# ----------------- TABELA INTERATIVA DE REVISÃO -----------------
chaves_visiveis = [it.chave_item for it in itens_visiveis]
desmarcados_set: set[str] = st.session_state["itens_desmarcados"]

if itens_visiveis:
    with st.container(horizontal=True, horizontal_alignment="right"):
        if st.button("Marcar todos visíveis", icon=":material/select_all:", width="content"):
            for k in chaves_visiveis:
                desmarcados_set.discard(k)
            st.session_state["editor_rev"] += 1
            st.rerun()
        if st.button("Desmarcar visíveis", icon=":material/deselect:", width="content"):
            for k in chaves_visiveis:
                desmarcados_set.add(k)
            st.session_state["editor_rev"] += 1
            st.rerun()

    df_tabela = pd.DataFrame(
        [
            {
                "imprimir": it.chave_item not in desmarcados_set,
                "secao": it.secao,
                "cod": it.cod,
                "descricao": it.descricao,
                "tipo_preco": "OFERTA" if it.em_oferta else "Normal",
                "preco_gondola": float(it.preco_vigente),
                "preco_normal": float(it.preco_venda) if it.em_oferta else None,
                "emb": it.emb,
            }
            for it in itens_visiveis
        ]
    )

    df_editado = st.data_editor(
        df_tabela,
        column_config={
            "imprimir": st.column_config.CheckboxColumn("Imprimir", default=True, width="small"),
            "secao": st.column_config.TextColumn("Seção"),
            "cod": st.column_config.TextColumn("Código", width="small"),
            "descricao": st.column_config.TextColumn("Descrição completa", width="large"),
            "tipo_preco": st.column_config.TextColumn("Status", width="small"),
            "preco_gondola": st.column_config.NumberColumn("Preço gôndola", format="R$ %.2f"),
            "preco_normal": st.column_config.NumberColumn("Preço normal", format="R$ %.2f"),
            "emb": st.column_config.TextColumn("Emb.", width="small"),
        },
        disabled=["secao", "cod", "descricao", "tipo_preco", "preco_gondola", "preco_normal", "emb"],
        hide_index=True,
        key=f"editor_itens_{st.session_state['editor_rev']}_{file_hash[:8]}_{modo}",
    )

    for chave, marcado in zip(chaves_visiveis, df_editado["imprimir"].tolist()):
        if marcado:
            desmarcados_set.discard(chave)
        else:
            desmarcados_set.add(chave)

itens_para_pdf = [it for it in itens_visiveis if it.chave_item not in desmarcados_set]
qtd_ofertas_pdf = sum(1 for it in itens_para_pdf if it.em_oferta)

# ----------------- MÉTRICAS OPERACIONAIS -----------------
k1, k2, k3, k4 = st.columns(4)
with k1:
    with st.container(border=True):
        st.metric("Prontos para imprimir", f"{len(itens_para_pdf)} itens")
with k2:
    with st.container(border=True):
        st.metric("Em oferta no lote", f"{qtd_ofertas_pdf} itens")
with k3:
    with st.container(border=True):
        st.metric("Já impressos hoje", f"{qtd_ja_impressos_arquivo} itens")
with k4:
    with st.container(border=True):
        st.metric("Descartados auto.", f"{total_descartados} itens")

# ----------------- TRANSPARÊNCIA DE DESCARTES -----------------
if total_descartados > 0:
    with st.expander(
        f"Transparência dos filtros automáticos ({total_descartados} itens descartados)",
        icon=":material/filter_alt:",
    ):
        col_sec, col_zero = st.columns(2)
        with col_sec:
            st.markdown(f"**Por seção ignorada ({len(resultado.descartados_secao)} itens)**")
            if resultado.descartados_secao:
                contagem_sec = Counter(d.secao for d in resultado.descartados_secao)
                for sec_nome, qtd in contagem_sec.items():
                    st.markdown(f"- `{sec_nome}`: **{qtd}** item(ns)")
            else:
                st.caption("Nenhum item descartado por seção ignorada.")
        with col_zero:
            st.markdown(f"**Por preço zerado `R$ 0,00` ({len(resultado.descartados_preco_zero)} itens)**")
            if resultado.descartados_preco_zero:
                df_zeros = pd.DataFrame(
                    [
                        {"Seção": d.secao, "Código": d.cod, "Descrição": d.descricao}
                        for d in resultado.descartados_preco_zero
                    ]
                )
                st.dataframe(df_zeros, hide_index=True)
            else:
                st.caption("Nenhum item com preço zerado encontrado.")

# ----------------- DOWNLOAD DO PDF E REGISTRO DO LOTE -----------------
st.divider()

if not itens_para_pdf:
    if modo == "ineditos" and qtd_ja_impressos_arquivo > 0 and not candidatos_modo:
        st.success(
            "Nenhuma nova alteração pendente! Todos os itens válidos deste arquivo "
            f"já foram impressos nos lotes anteriores de `{data_ref_str}`.",
            icon=":material/task_alt:",
        )
    else:
        st.warning(
            "Nenhum item selecionado para gerar o PDF com os filtros atuais.",
            icon=":material/info:",
        )
else:
    if modo == "ineditos":
        titulo_lote = (
            "1º LOTE DO DIA"
            if proximo_num == 1
            else f"{proximo_num}º LOTE — NOVAS ALTERAÇÕES"
        )
        nome_pdf = f"LOTE_{proximo_num}_{data_ref_str.replace('/', '-')}.pdf"
        rotulo_btn = f"Baixar PDF do {proximo_num}º lote ({len(itens_para_pdf)} itens)"
    else:
        titulo_lote = "CONSOLIDADO DO DIA"
        nome_pdf = f"CONSOLIDADO_{data_ref_str.replace('/', '-')}.pdf"
        rotulo_btn = f"Baixar PDF consolidado ({len(itens_para_pdf)} itens)"

    pdf_bytes = gerar_pdf_cacheado(
        empresa=resultado.empresa,
        data_ref=data_ref_str,
        itens_tuple=tuple(itens_para_pdf),
        titulo_lote=titulo_lote,
        forcar_quebra_secao=forcar_quebra_secao,
    )

    def _on_download_pdf() -> None:
        if modo == "ineditos" and estado_dia.conectado:
            ok, msg, _ = registrar_novo_lote(
                data_ref=data_ref_str,
                empresa=resultado.empresa,
                itens=itens_para_pdf,
            )
            st.session_state["toast_pendente"] = (
                msg,
                ":material/cloud_done:" if ok else ":material/info:",
            )

    if modo == "ineditos" and not estado_dia.conectado:
        st.warning(
            "Google Sheets desconectado: o PDF será baixado normalmente, mas o lote não será salvo na nuvem.",
            icon=":material/cloud_off:",
        )

    st.download_button(
        label=rotulo_btn,
        data=pdf_bytes,
        file_name=nome_pdf,
        mime="application/pdf",
        type="primary",
        icon=":material/download:",
        on_click=_on_download_pdf,
        width="stretch",
    )
