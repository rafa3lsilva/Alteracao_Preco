# Gerador de Relatório de Alteração de Preços (100% Web)

Aplicação web construída com **Streamlit**, **ReportLab** e **Google Sheets** para processar exportações do **Varejofácil** (`.csv` ou `.xlsx`), controlar lotes contínuos de alterações ao longo do dia e gerar relatórios em PDF otimizados para conferência física de gôndola.

## Principais Recursos

- **Detecção automática de ofertas:** lê `Venda Atual` e `Oferta Atual`, destaca o preço vigente com selo `[OFERTA]` no PDF e identifica entrada ou saída de promoção entre lotes.
- **Lotes contínuos na nuvem:** gere 1º, 2º, 3º ou quantos lotes precisar no dia imprimindo apenas as novidades, com trava anti-duplicidade, reimpressão de lotes anteriores na barra lateral e botão para desfazer o último lote.
- **Filtros interativos e transparência:** filtre por seção, busque por código/descrição, desmarque itens pontuais antes de imprimir, visualize exatamente o que foi descartado automaticamente (Hortifrúti, Açougue, Frigorífico e `R$ 0,00`) e gerencie as palavras-chave ignoradas pela própria interface.
- **PDF de prancheta:** coluna `CONF.` (`[ ]`) para marcação à caneta, opção de quebrar página por seção e rodapé no horário de Brasília (`America/Sao_Paulo`).

## Arquitetura do Projeto

```text
├── app.py                   # Interface Web Streamlit
├── .streamlit/config.toml   # Tema nativo de alto contraste
├── src/
│   ├── timezone.py          # Fuso horário oficial America/Sao_Paulo
│   ├── models.py            # Entidades tipadas e regra de Oferta
│   ├── parsers.py           # Extratores CSV e XLSX (Varejofácil)
│   ├── filters.py           # Motor de lotes incrementais e filtros
│   ├── cloud_storage.py     # Persistência Google Sheets com cache
│   └── pdf_generator.py     # Layout A4 ReportLab com check físico
└── tests/                   # Suíte automatizada (pytest + AppTest)
```

## Publicação no Streamlit Community Cloud

1. Suba o repositório para o **GitHub** e conecte-o em [share.streamlit.io](https://share.streamlit.io).
2. Defina o arquivo principal como **`app.py`**.
3. Configure as credenciais da conta de serviço Google na seção **Settings → Secrets** (`[connections.gsheets]`).
4. Clique em **Deploy**. As abas `lotes_itens` e `configuracoes` são criadas automaticamente na planilha conectada.

## Execução para Desenvolvimento e Testes

```powershell
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

Para executar a suíte de testes automatizados:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/ -v
```

Consulte o manual operacional completo em [TUTORIAL_SISTEMA.md](TUTORIAL_SISTEMA.md).
