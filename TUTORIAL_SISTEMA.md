# Manual Operacional Web — Alteração de Preços (Varejofácil)

Este manual descreve como exportar a listagem no **Varejofácil** e operar o painel Web para conferência e troca de etiquetas na loja.

---

## Parte 1: Como Exportar no Varejofácil

1. Acesse o menu: **`Home` → `Venda` → `Relatórios preço`** (*Listagem de preços*).
2. Preencha os filtros obrigatórios:

| Campo | Configuração | Observação |
| :--- | :--- | :--- |
| **Loja** | `1 - SUPERMERCADO JEAN LTDA` | Sua loja |
| **Origem** | `REAJUSTE INDIVIDUAL` e `NOTA FISCAL` | Origens de alteração |
| **Tipo** | **Produtos com Preços Alterados** | Obrigatório |
| **Período Inicial / Final** | Data de hoje | Data da conferência |
| **Formato** | **Analítico** *(ou CSV)* | Prefira **CSV** para descrições completas sem cortes |
| **Quebra** | **Seção** | Obrigatório |
| **Preços** | **Varejo** | Preço de gôndola |
| **Ordem / Direção** | **Descrição** / **Ascendente** | Ordem alfabética |
| **Exibir** | Em Linha, Fora de Linha, Com Preço, Sem Preço | Todas marcadas |

3. Clique em **`Exportar`** no canto superior direito e salve em **`.csv`** (recomendado) ou **`.xlsx`**.

---

## Parte 2: Rotina Diária no Painel Web

### 1. Envio do arquivo e conferência rápida
1. Abra o link do painel Web no navegador e envie o arquivo `.csv` ou `.xlsx`.
2. O painel exibe imediatamente 4 indicadores: **Prontos para imprimir**, **Em oferta no lote**, **Já impressos hoje** e **Descartados automaticamente**.
3. Caso queira conferir o que foi filtrado automaticamente (Hortifrúti, Açougue, Frigorífico e itens com preço `R$ 0,00`), abra o bloco **Transparência dos filtros automáticos**.

### 2. Lotes contínuos ao longo do dia (1º, 2º, 3º lote...)
- **Modo padrão (`Próximo lote — apenas inéditos`):**
  - No **1º lote**, gera todas as alterações válidas do arquivo e salva a base na nuvem (Google Sheets) ao clicar em **Baixar PDF**.
  - Nas próximas exportações do dia (**2º lote, 3º lote...**), o sistema compara automaticamente com todos os lotes ativos de hoje e mantém **apenas as novidades**, incluindo produtos que **entraram ou saíram de oferta**.
- **Modo consulta (`Consolidado do dia`):** gera o relatório completo do arquivo sem gravar um novo lote na nuvem.

### 3. Filtros interativos e impressão parcial
- **Filtrar seções:** você pode selecionar apenas parte das seções (por exemplo, imprimir *Perfumaria* e *Limpeza* agora). Somente os itens impressos entram no lote atual; as demais seções permanecem pendentes para o próximo lote.
- **Desmarcar itens pontuais:** use a coluna **Imprimir** na tabela para retirar qualquer item com erro de cadastro antes de baixar o PDF.
- **Quebrar página por seção:** ative a opção para iniciar cada setor em uma nova folha A4 quando for distribuir as listas entre diferentes repositores.

### 4. Reimpressão, desfazer último lote e regras de seções
Na barra lateral (**Memória e lotes**):
- **Reimprimir PDF:** cada lote salvo hoje possui seu próprio botão de reimpressão direta pela nuvem (mesmo em outro computador).
- **Desfazer último lote:** cancela apenas o lote mais recente (com diálogo de confirmação) e devolve os itens dele para a fila de pendentes.
- **Resetar memória do dia:** cancela todos os lotes ativos da data selecionada sem apagar o histórico de outros dias.
- **Seções ignoradas:** permite adicionar ou remover palavras-chave filtradas automaticamente pela própria tela Web.

---

## Parte 3: Leitura do PDF na Gôndola

- **Coluna `CONF.` (`[ ]`):** quadradinho para o conferente ticar à caneta cada etiqueta verificada.
- **Preço Normal:** exibe apenas o preço vigente de gôndola para evitar confusão com valores antigos.
- **Preço em Oferta:** exibe o preço promocional destacado com a tag **`[OFERTA]`** e a referência `Normal: R$ ...` logo abaixo.
