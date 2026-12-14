---
title: "BoaVista POS → Consinco: documentação técnica (versão 2)"
subtitle: "Rotina diária D-1: importação do caixa, Boa Vista, vínculo com o caixa (script A), Concilia Todos, relatórios e avisos"
author: "Estancia Supermercados · Elaborado e executado por: Emerson Zanotta - EZConnectIT"
date: "14/12/2026"
---

Esta versão substitui a documentação de 13/12/2026 e acrescenta o que foi levantado e construído em 14/12/2026:

1. a importação automática do caixa (turnos do PDV) na tesouraria;
2. a regra de que o caixa do dia entra **antes** da Boa Vista;
3. o vínculo de cada venda Boa Vista com o lançamento do caixa (script A);
4. o "Concilia Todos" dos cartões, igual ao da tela Acerto do Operador;
5. a rotina diária que faz tudo isso em ordem (`rotina_diaria.py`), com backup por lote e desfazer;
6. o dicionário das tabelas, packages, procedures e views do Consinco (C5) que usamos ou descobrimos.

Os itens marcados como **confirmado** foram verificados no banco, no código-fonte do pacote (ALL_SOURCE) ou no SQL Monitor. Os marcados como **hipótese** ainda dependem de conferência.

**Sumário**

1. Visão geral
2. Rotina diária (`rotina_diaria.py`)
3. Etapa 1: importação do caixa
4. Regra: caixa antes da Boa Vista
5. Etapa 2: download no View e importação POS
6. Etapa 3: vínculo venda × caixa (script A)
7. Etapa 4: Concilia Todos
8. Backup, lotes e como desfazer
9. Relatório PDF e avisos
10. Dicionário do Consinco: tabelas
11. Dicionário do Consinco: packages, procedures e views
12. Scripts Python
13. Scripts SQL
14. Configuração (.env)
15. Instalação, teste e agendamento
16. Divergências conhecidas e pendências
17. Segurança
18. Histórico

## 1. Visão geral

![Rotina diária D-1](img/07_rotina_diaria.png)

| Ordem | Etapa | O que faz | Grava no C5? |
|---|---|---|---|
| 1 | Caixa | Importa na tesouraria os turnos fechados no PDV e ainda não importados | Sim (turnos novos) |
| 2 | Boa Vista | Baixa o TXT do View e importa no C5, **só se o caixa do dia estiver completo** | Sim (vendas, status I) |
| 3 | Vínculo (script A) | Grava o código de movimento na venda e chama a conciliação nativa | Sim, com backup |
| 4 | Concilia Todos | Marca como conciliados os cartões (CRC, CRD, TCK, CTD) dos turnos não acertados | Sim, com backup |
| 5 | Relatório | Lê divergências, gera PDF com senha, envia e-mail, Discord e Telegram | Não (só leitura) |

O que **não** muda:

* o de-para da tela Conversões (FI_RELACIONAMENTOREDE / FI_RELACIONAMENTOBANDEIRA);
* o cadastro de códigos de movimento;
* a finalizadora do PDV;
* turnos já acertados.

O acerto do caixa continua com a tesouraria.

## 2. Rotina diária (`rotina_diaria.py`)

**Local:** servidor 10.255.116.30 (Windows Server 2022), pasta `D:\Scripts\BoaVista`, Python da `.venv`.

**Período:** por padrão olha os últimos 3 dias até ontem (`--dias 3`). Por exemplo, uma execução às 06:30 do dia 15/12 olha de 12 a 14/12. O PDF mostra a janela analisada no cabeçalho. Em cada dia e loja, só age no que ainda está pendente. Assim, se uma execução falhar, a seguinte recupera.

**Trava:** o arquivo `rotina.lock` impede duas execuções ao mesmo tempo. Uma trava com mais de 4 horas é considerada abandonada. As etapas rodam sempre na ordem 1 → 2 → 3 → 4, uma de cada vez, porque a importação do caixa e a do POS usam a mesma tabela MRLX_PDVIMPORTACAO.

**Lote:** cada dia e loja gravado é um lote com COMMIT próprio. Um erro faz ROLLBACK só daquele dia e loja, e as outras etapas continuam.

| Comando | O que faz |
|---|---|
| `rotina_diaria.py --simular` | Mostra o que faria. **Nada é gravado no Consinco** (o download no View acontece, com logout) |
| `rotina_diaria.py --simular --sem-aviso` | Simula sem mandar e-mail, Discord ou Telegram |
| `rotina_diaria.py` | Executa D-3 a D-1, só o pendente |
| `rotina_diaria.py --data 13/12/2026 --dias 1` | Executa só um dia |
| `rotina_diaria.py --etapas caixa,boavista` | Executa só as etapas escolhidas (a ordem continua fixa) |
| `--sem-download` | Usa o TXT do View que já está na pasta |
| `--forcar-sem-caixa` | Importa a Boa Vista mesmo com o caixa incompleto (**não recomendado**) |

**Códigos de saída:** 0 significa OK ou ATENÇÃO. 2 significa FALHA. Na tarefa agendada, a saída vai para `relatorios\execucao_rotina.log`.

**Situações:**

* OK: tudo certo.
* ATENÇÃO: há divergência ou pendência, por exemplo venda sem código ou caixa aguardando.
* FALHA: uma etapa deu erro.
* SIMULAÇÃO: execução sem gravar.

## 3. Etapa 1: importação do caixa

**Confirmado em 14/12.** O PDV de todas as lojas é o `ACRUX-PDV`. Os turnos fechados ficam na MFL_FINANCEIRO, que o Consinco lê direto do banco (não de arquivo).

Pendente é um turno que atende a todas estas condições:

* tem evento `tipoevento = 'F'`;
* tem `seqturno > 0` e `seqoperador <> 0`;
* não tem registro na FI_TSMOVTOOPERADOR com o mesmo operador, PDV, loja, data e turno.

**Chamada, a mesma usada e testada em 14/12, primeiro na loja 4 em 02/12 e depois nas lojas 1, 2 e 6:**

```
PKG_NOVATESOURARIA.FIP_TSN_IMPORTACAOFRENTES(
    dia, <lista de PDVs da loja em MFL_CHECKOUT>, loja, 1 /*empresa mãe*/,
    'EZANOTTA', 'N' /*importação total*/, 'N' /*tabela temporária*/,
    'ACRUX-PDV', 'JOB', :sucesso, :erro)
```

**Como funciona por dentro (confirmado no código-fonte):**

1. Para o Acrux fora do layout padrão (`FIV_TSN_SOFTPDV.LAYOUTPADRAOACRUX = 'N'` em todas as lojas), a procedure chama FIP_ALIMENTAMRLX_PDVIMPORTACAO.
2. Depois chama EXCLUIINCONSISTENCIAS.
3. Por fim chama FIP_TSN_IMPORTADADOSPDVC5, que lê a MFL_FINANCEIRO e importa só turnos ainda não presentes na FI_TSMOVTOOPERADOR, e só se o dia não estiver fechado. Ela grava FI_TSMOVTOOPERADOR e, por FIP_TSN_ATUALIZAIMPORTACAO, FI_TSMOVTOOPEDETALHE.

**Cuidados:**

* FIP_ALIMENTAMRLX_PDVIMPORTACAO faz `DELETE FROM MRLX_PDVIMPORTACAO` na tabela inteira. Essa é a mesma tabela usada pela importação POS, por isso as duas nunca rodam juntas.
* Com importação total = 'S' e origem 'ACERTOOP', a procedure chama FIP_TSN_EXCLUIMOVIMENTO, que apaga movimento. A rotina usa sempre 'N' e 'JOB'.
* FIP_TSN_IMPORTAUTOMATICA não faz nada para o Acrux não padrão. Segundo o próprio comentário no pacote, ela foi feita para Zanthus.

**Registro:** os turnos importados (PDV, turno e operador) vão para `relatorios\historico_rotina.csv`. Essa etapa **não** tem desfazer automático.

## 4. Regra: caixa antes da Boa Vista

![Regra caixa antes da Boa Vista](img/08_regra_caixa_antes.png)

Pedido do usuário em 14/12/2026: a importação da Boa Vista estava acontecendo antes do movimento do caixa.

Agora a função `situacao_caixa` do `boavista_diario.py` só libera a importação da Boa Vista de um dia quando, em todas as lojas da lista (BV_LOJAS):

* não há turno do PDV sem evento de fechamento;
* não há turno fechado ainda não importado;
* nenhuma loja aberta está sem caixa.

A loja 4 não abre aos domingos (BV_FECHADAS_DOMINGO).

Quando falta algo, o dia aparece como **AGUARDANDO CAIXA** no PDF e nos avisos, com o motivo por loja, e a próxima execução tenta de novo. A regra vale tanto na rotina quanto no `boavista_diario.py` rodando sozinho.

A tarefa antiga "BoaVista POS" fazia só a importação da Boa Vista. Ela deve ficar **desativada**.

## 5. Etapa 2: download no View e importação POS

Essa etapa não mudou desde a versão 1: é o `boavista_diario.py`, com o mesmo download e a mesma sequência PL/SQL da tela TSN00008, capturada no SQL Monitor em 13/12.

![Importação no Consinco](img/02_importacao_c5.png)

**Download:** login no View, depois Recebíveis → Arquivo de Baixa Consinco. Os filtros são Período de Vendas = o dia e Tipo de Arquivo = Transações POS. Clica em Gerar TXT e faz **logout** no fim, mesmo quando dá erro. O arquivo gerado é `EEXTRATO_DDMMAAAA_DDMMAAAA_POS.TXT`, separado por pipe e em UTF-8. Em venda parcelada, vem uma linha por parcela.

**Sequência no C5:**

1. `ALTER SESSION NLS_NUMERIC_CHARACTERS='.,'`
2. `PKG_FINANCEIRO.FIP_BUSCASEQFI(seq)`, que gera o nº de processamento (sequência S_FINANCEIRO).
3. Para cada linha do arquivo: `PKG_FINEXXERATITCARTAO.FIP_INSERELINHAARQUIVO(arquivo, linha, nº, 'P', usuário)`. Grava em MRLX_PDVIMPORTACAO e não levanta erro, só registra log.
4. `PKG_FINEXXERATITCARTAO.FIP_GRAVANEXXERAPOS(usuário, 'POS', arquivo, nº proc)`, seguido de COMMIT.
5. `PKG_FITITULONSU.FIP_BUSCANROEMPRESA(usuário, nº proc)`, seguido de COMMIT.
6. `PKG_FITITULONSU.FIP_CONSISTELINHASARQUIVO(usuário, 3, nº proc)`, seguido de COMMIT.
7. `PKG_TSNINTTRANSACAOPOS.FIP_INCLUIMOVIMENTOPOS(data, 1)`, seguido de COMMIT. Grava em FI_TSNCARTAOTRANSPOS uma linha por venda, com as parcelas em FI_TSNCARTAOTRANSPOSPARC.

**Conferências:**

* O script não reimporta um dia que já tem venda no C5.
* A quantidade no C5 tem de bater com as linhas ou com as vendas do arquivo.

**Mapa CNPJ → loja (confirmado):**

| CNPJ termina em | Loja |
|---|---|
| ...0109 | 01 ARAÇA |
| ...0281 | 02 CENTRO |
| ...0443 | 04 VILLACA |
| ...0605 | 06 TABOÃO |

## 6. Etapa 3: vínculo venda × caixa (script A)

![Script A](img/10_script_a.png)

**Por que existe (confirmado em 14/12):** a conciliação nativa completa (`FIP_EXECUTAINTEGRACAO`) passaria pela FIP_BUSCACODMOV.

* Essa procedure converte rede e bandeira pelo de-para 'BOA VISTA' como texto.
* O de-para tem destinos sem zeros à esquerda, por exemplo rede 00009→181, 00065→271 e bandeira 00001→1.
* O cadastro FI_TSCODMOVIMENTO usa '00181' e '00001'.

Resultado: no teste real da loja 2 em 05/12, as 33 vendas foram para R com "Código de Movimento não encontrado". O usuário decidiu **não alterar o de-para**, por receio de afetar o TEF. Por isso o código é gravado pelo script.

**O que a etapa faz, por dia e loja:**

1. Só age quando há turno **não acertado** naquele dia e loja.
2. Para cada venda em I ou R sem código, busca em FI_TSCODMOVIMENTO usando:
   * `LPAD(rede,5,'0')` e `LPAD(bandeira,5,'0')`;
   * a forma de pagamento da FI_TSPARAMRETORNOPOS (CRD, TCK ou CRC);
   * a faixa de parcelas;
   * status 'S', sem carteira e sem busca por CNPJ;
   * em caso de empate, prioridade para CODMOVPADRAO.
3. Grava o backup do dia e loja em BV_BKP_POS (vendas) e BV_BKP_CX (linhas OUT POS do caixa).
4. Atualiza a venda: STATUS 'P', TIPO, CODMOVIMENTO, NROFORMAPAGTO, FORMAVINCULOCODMOV 'M', rede e bandeira com zeros, usuário 127 (EZANOTTA).
5. Chama a nativa `PKG_TSNINTTRANSACAOPOS.FIP_ENCONTRAPOSTSN(dia, 1, loja, 127, NULL, NULL)`.
6. Faz COMMIT. Se der erro, faz ROLLBACK só desse dia e loja.

**FIP_ENCONTRAPOSTSN (confirmado no código e em teste):** para cada venda P ou G sem vínculo, procura no caixa uma linha que atenda a tudo isto:

* TIPO 'OUT';
* código listado em FI_TSPARAMRETPOSCODMOV (12 POS DÉBITO, 13 POS CRÉDITO);
* mesma data, loja e **valor**;
* ainda não ligada;
* em turno não acertado.

Ela pega a de maior SEQDETALHE. Ao ligar, **altera a linha do caixa**:

* TIPO e CODMOVIMENTO passam a ser os da venda (exemplo: OUT 12 → CRC 213);
* rede, bandeira, BIN, NSU e parcelas passam a ser os da venda;
* CONCILIADO = 'S' e ORIGEM I → A, que é a mesma reclassificação que a tesouraria fazia no acerto;
* a venda recebe o SEQDETALHE do caixa.

O NSU e a autorização não servem de chave, porque o caixa grava 0. A chave é dia + loja + valor.

## 7. Etapa 4: Concilia Todos

**Confirmado pelo SQL Monitor em 14/12 na tela Acerto do Operador de PDV (FITSNACEROPE):**

* "Concilia Todos" e o botão verde só marcam em memória.
* Quem grava é o **Salvar** (disquete). Ele faz UPDATE em FI_TSMOVTOOPERADOR (USUALTERACAO) e um UPDATE por linha em FI_TSMOVTOOPEDETALHE: CONCILIADO = 'S', ORIGEM = 'A', USUALTERACAO e DTAALTERACAO = hoje. Os demais campos são reescritos iguais. Depois vem o COMMIT.

A rotina faz o mesmo, por dia e loja, nas linhas que atendem a tudo isto:

* TIPO CRC, CRD, TCK ou CTD;
* CONCILIADO = 'N';
* VERSAO = 'N';
* turno não acertado.

Antes de alterar, grava o backup em BV_BKP_CONC e confere se a quantidade alterada é igual à do backup. Se não for, faz ROLLBACK daquele dia e loja.

As linhas OUT (POS 12/13), dinheiro, cancelamento, descontos, convênios e boletos **não** são tocadas.

**Execução de 14/12:**

* 36.049 linhas de 08 a 13/12, somando R$ 2.795.413,71, em 372 turnos.
* Foi gravado primeiro num lote único, `CONC_20261214_1549`.
* Depois foi separado em 23 lotes por dia e loja (`CONC_L<loja>_<dia>_1549`) pelo H2.

## 8. Backup, lotes e como desfazer

| Etapa | Tabela de backup | Nome do lote | Desfazer |
|---|---|---|---|
| Vínculo | BV_BKP_POS (vendas do dia e loja), BV_BKP_CX (linhas OUT POS) | `L<loja>_<AAAAMMDD>_<HHMMSS>` (14/12: `L<loja>_<AAAAMMDD>`) | `sql\desfazer_vinculo.sql` |
| Concilia Todos | BV_BKP_CONC (SEQDETALHE, CONCILIADO, ORIGEM, USUALTERACAO, DTAALTERACAO) | `CONC_L<loja>_<AAAAMMDD>_<HHMMSS>` | `sql\desfazer_conciliacao.sql` |
| Caixa | (não tem) | turnos em `historico_rotina.csv` | não tem desfazer automático |

**Como desfazer:**

1. Rode `sql\listar_lotes.sql` (só leitura) para ver os lotes, ou consulte a seção 6 do PDF.
2. No arquivo de desfazer, troque `TROQUE_PELO_LOTE` pelo nome do lote.
3. Rode no PL/SQL Developer, em Command Window, depois de `set serveroutput on`.

Faça isso **antes do acerto do caixa**.

As tabelas de backup foram criadas em 14/12, no esquema CONSINCO. O script `sql\criar_tabelas_backup.sql` recria as tabelas se for preciso.

## 9. Relatório PDF e avisos

![PDF da rotina (ilustração com dados fictícios do teste)](img/11_pdf_rotina_exemplo.png)

**O PDF** fica em `relatorios\rotina_<dia>_<execução>.pdf`, protegido com AES-256 e a senha EMAIL_PDF_SENHA. Ele traz:

1. Etapas e situação.
2. Situação por dia e loja: caixas, acertados, turnos sem importar, vendas Boa Vista, ligadas e pendências. A loja fechada aparece como "fechada (domingo)".
3. O que foi feito, com os lotes.
4. Divergências:
   * vendas Boa Vista sem vínculo, com o motivo provável. O motivo diz se é voucher (ajuste suspenso), bandeira 00196 ou 00197, outra rede ou bandeira sem código, ou venda com código mas sem par de mesmo valor no caixa;
   * lançamentos POS do caixa sem venda Boa Vista.
5. Lançamentos ainda não conciliados, por loja, dia, tipo e código.
6. Como desfazer, com os lotes desta execução.
7. Log.

Depois vem o detalhe das vendas Boa Vista (relatorio_pdf.py), igual ao da versão 1. O cabeçalho traz "Elaborado e executado por: Emerson Zanotta - EZConnectIT".

**Avisos (notificar.py):**

* Discord e Telegram recebem o texto com valores.
* O e-mail vai para os endereços de EMAIL_PARA com o **corpo sem valores em R$** e o PDF com senha anexo.
* O token de sessão do View é mascarado (`/token/***`) em todo log e relatório.

## 10. Dicionário do Consinco: tabelas

![Tabelas e ligações](img/09_tabelas.png)

| Tabela | Uso | Colunas que importam |
|---|---|---|
| MFL_FINANCEIRO | Movimento financeiro do PDV (Acrux), por turno | NROEMPRESA, NROCHECKOUT, SEQTURNO, SEQOPERADOR, DTAABERTURA, TIPOEVENTO ('F' = fechado) |
| MFL_CHECKOUT | PDVs da loja (lista passada para a importação) | NROEMPRESA, NROCHECKOUT |
| FI_TSMOVTOOPERADOR | Caixa (turno) na tesouraria | NROEMPRESA, DTAMOVIMENTO, NROPDV, CODOPERADOR, NROTURNO, ACERTADO |
| FI_TSMOVTOOPEDETALHE | Lançamentos do turno | SEQDETALHE, TIPO, CODMOVIMENTO, VALOR, NSU, CODREDETEF, CODBANDEIRATEF, CODBINTEF, QTDPARCELATEF, CONCILIADO, ORIGEM (I importado / A alterado), VERSAO, USUALTERACAO, DTAALTERACAO, GEROUTITULO, NROCUPOM |
| FI_TSNMOVIMENTODETALHADOIMP | Staging do movimento do PDV importado (IMPORTADO = 'S') | mostra que o PDV já manda POS como 12/13 em todas as lojas |
| MRLX_PDVIMPORTACAO | Área de importação **compartilhada** (POS e caixa) | apagada inteira pela importação do caixa |
| FI_TSNCARTAOTRANSPOS | Venda POS importada (1 por venda) | SEQTRANSACAOPOS, NROEMPRESA, DTAMOVIMENTO, NSU, VLRTOTAL, STATUS (I, P, R, G), TIPO, CODMOVIMENTO, NROFORMAPAGTO, MOTIVOREJEICAO, FORMAVINCULOCODMOV (M/A), REDECONVERTIDA, BANDEIRACONV, TIPOCARTAO, TOTPARCELA, SEQDETALHE |
| FI_TSNCARTAOTRANSPOSPARC | Parcelas da venda | SEQLINHANSU |
| FI_BAIXACARTAOTRANSACAO / FI_BAIXACARTAOARQUIVO | Linhas e arquivo do retorno importado | NROPROCESSAMENTO, DTAMOVIMENTO, ARQUIVO |
| FI_TSCODMOVIMENTO | Cadastro de códigos de movimento da tesouraria | CODMOVIMENTO, TIPO, DESCRICAO, CODREDETEF, CODBANDEIRATEF (5 dígitos), NROFORMAPAGTO, PARCVLRINI/FIM, CODMOVPADRAO, STATUS |
| FI_TSPARAMRETORNOPOS | Parâmetros do retorno POS | NROFORMAPAGTOCRC/CRD/TCK, TIPOIMPORTACAOARQ = 'P', GERATITULOPROCPOS = 'N' (geração de título desligada) |
| FI_TSPARAMRETPOSCODMOV | Códigos do caixa que podem ser POS | CODMOVIMENTOPOS (12 POS DÉBITO, 13 POS CRÉDITO) |
| FI_TSCADTIPPAGTO | Descrição dos tipos de pagamento | TIPO, DESCRICAO |
| FI_RELACIONAMENTOREDE / FI_RELACIONAMENTOBANDEIRA | De-para da tela Conversões (registro 'BOA VISTA') | **não alterar**: lido por PKG_FITITULONSU (importação) e PKG_FINEXXERATITCARTAO |
| BV_BKP_POS, BV_BKP_CX, BV_BKP_CONC | Backups criados pelo projeto | BKP_LOTE, BKP_DATA + colunas copiadas |
| PDV_DOCTOPAGTO, MRL_FORMAPAGTOADM | Consultadas e **não** usadas | vazias para estes dias, ou sem os códigos 12/13 |

**Códigos de movimento citados:**

* CRC 201, 203, 213 (crédito) e CRD 101, 102, 103, 107 (débito), conforme a bandeira. O 107 é o Master Voucher.
* 12 POS DÉBITO e 13 POS CRÉDITO.
* 23 POS PIX, 25 POS E-COMMERCE e 35 POS CRÉDITO PARCELADO, que não fazem parte do retorno Boa Vista conciliado.
* Vouchers no cadastro como débito: 109 Visa Voucher, 107 Master Voucher, 108 Elo Voucher.

## 11. Dicionário do Consinco: packages, procedures e views

| Objeto | Assinatura ou uso | Onde |
|---|---|---|
| PKG_FINANCEIRO.FIP_BUSCASEQFI | (pnSeq IN/OUT NUMBER), sequência S_FINANCEIRO | Etapa 2 |
| PKG_FINEXXERATITCARTAO.FIP_INSERELINHAARQUIVO | (psNomeArquivo, psLinha, pnNumLinha, psTipoArquivo, psUsuario) | Etapa 2 |
| PKG_FINEXXERATITCARTAO.FIP_GRAVANEXXERAPOS | (psUsuario, psLayout, psNomeArquivo, pnNroProcessamento) | Etapa 2 |
| PKG_FITITULONSU.FIP_BUSCANROEMPRESA | (psUsuario, pnNroProc) | Etapa 2 |
| PKG_FITITULONSU.FIP_CONSISTELINHASARQUIVO | (psUsuario, pnOrigem, pnNroProc) | Etapa 2 |
| PKG_TSNINTTRANSACAOPOS.FIP_INCLUIMOVIMENTOPOS | (pdDtaMovimento DATE, pnNroEmpresaMae) | Etapa 2 |
| PKG_TSNINTTRANSACAOPOS.FIP_EXECUTAINTEGRACAO | (data, seqUsuario): INCLUIMOVIMENTOPOS → BUSCACODMOV → GERATITULOPOS → ENCONTRAPOSTSN → COMMIT | **não usada** |
| PKG_TSNINTTRANSACAOPOS.FIP_BUSCACODMOV | (data, empresa mãe, empresa, seqUsuario): I → P/R, pelo de-para | **não usada** (rejeita por causa dos zeros) |
| PKG_TSNINTTRANSACAOPOS.FIP_GERATITULOPOS | gera título, lançamento em conta corrente, taxa e FI_TITULONSU (→ G) | **não usada** (GERATITULOPROCPOS = 'N') |
| PKG_TSNINTTRANSACAOPOS.FIP_ENCONTRAPOSTSN | (dia, empresa mãe, empresa, seqUsuario, NULL, NULL): liga venda P/G ao caixa | Etapa 3 |
| FIP_TSN_ENCONTRAPOSTSNCUST | gancho customizável, **vazio** | não usado |
| FIF_BUSCAMOVIMENTOPOS / FIF_BUSCACONVERSAO | busca da linha do caixa e conversão pelo de-para (usadas por dentro das nativas) | lidas no código |
| PKG_NOVATESOURARIA.FIF_TSN_VERIFICACODMOV | compara rede e bandeira como texto com FI_TSCODMOVIMENTO | lida no código |
| PKG_NOVATESOURARIA.FIP_TSN_IMPORTACAOFRENTES | (data, pdvs, empresa, empmae, usuário, importacaoTotal, insereTabTemp, softpdv, origem, sucesso OUT, erro OUT) | Etapa 1 |
| PKG_NOVATESOURARIA.FIP_TSN_IMPORTADADOSPDVC5 / FIP_TSN_ATUALIZAIMPORTACAO / FIP_ALIMENTAMRLX_PDVIMPORTACAO / EXCLUIINCONSISTENCIAS | chamadas por dentro da importação do caixa | Etapa 1 |
| PKG_NOVATESOURARIA.FIP_TSN_IMPORTAUTOMATICA | só para Zanthus ou Acrux de layout padrão | **não se aplica** |
| PKG_NOVATESOURARIA.FIP_TSN_EXCLUIMOVIMENTO | apaga movimento (importação total + ACERTOOP) | **evitar** |
| Trigger TSN_BD_MOVTOOPEDETALHE | em FI_TSMOVTOOPEDETALHE | levantada, não alterada |
| View FIV_TSNMOVTABIMPORTACAO | lê MRLX_PDVIMPORTACAO | consulta |
| View FIV_TSN_SOFTPDV | LAYOUTPADRAOACRUX ('N' em todas as lojas) | consulta |

**Telas do Consinco envolvidas:**

* TSN00008 (Conciliação de transações de cartão POS, com a importação);
* Conversões (de-para);
* FITSNACEROPE (Acerto do Operador de PDV).

## 12. Scripts Python

| Arquivo | Função |
|---|---|
| `rotina_diaria.py` | **Rotina completa D-1** (seções 2 a 9) |
| `rotina_pdf.py` | Monta o PDF da rotina |
| `boavista_diario.py` | Download no View, importação POS, relatório por loja e a regra caixa antes da Boa Vista (`situacao_caixa`). Também roda sozinho |
| `importa_pos_consinco.py` | Conexão Oracle e sequência PL/SQL da TSN00008 |
| `relatorio_pdf.py` | PDF detalhado das vendas Boa Vista. Também gera um período avulso |
| `notificar.py` | Discord, Telegram e e-mail (SMTP com anexo). Nunca interrompe a execução |
| `conciliacao_caixa.py` | Simulação só de leitura, de 14/12 (fora do servidor) |
| `executar_rotina.bat` / `executar_boavista.bat` | Chamados pelo Agendador. Gravam o log em `relatorios\` |
| `agendar_boavista.ps1` | `-Rotina` cria "BoaVista Rotina Diaria" e desativa "BoaVista POS" |
| `instalar_boavista_servidor.ps1` | `-Copiar`, `-CopiarEnv` e `-Instalar` (Python, .venv, pacotes, Chromium e verificação) |

**Pacotes fixos:** oracledb 26.2.0, playwright 1.66.0, reportlab 5.1.3, pypdf 7.3.1, cryptography 51.0.1.

## 13. Scripts SQL

Todos são rodados pelo usuário no PL/SQL Developer, como CONSINCO.

| Pasta / arquivo | Tipo | Conteúdo |
|---|---|---|
| `sql\criar_tabelas_backup.sql` | grava (DDL) | BV_BKP_POS, BV_BKP_CX, BV_BKP_CONC |
| `sql\listar_lotes.sql` | leitura | lotes de vínculo e de conciliação |
| `sql\desfazer_vinculo.sql` | grava | desfaz um lote de vínculo |
| `sql\desfazer_conciliacao.sql` | grava | desfaz um lote do Concilia Todos |
| `conferencia.sql` | leitura | diagnóstico da importação POS |
| `validacao\validar_*` (partes 1 a 14) | leitura | investigação de 14/12 (importação, caixa, finalizadora, pacote) |
| `validacao\caixa_A/B/B2/B3/C/C2` | A e C leitura, B grava | importação dos turnos pendentes em 14/12 |
| `validacao\rejeicao_*`, `verificar_loja2_0512*` | leitura | diagnóstico da rejeição |
| `validacao\conciliar_D_*` | grava | teste nativo BUSCACODMOV + ENCONTRAPOSTSN (05/12: 33 R) |
| `validacao\ajuste_F_*` | grava | ajuste do de-para: **preparado e NÃO rodado, não rodar** |
| `validacao\scriptA\G0`–`G5`, `G9` | G1/G3 gravam | script A manual (05/12 e 08 a 12/12), conferências e desfazer |
| `validacao\scriptA\NAO_RODAR\G7_*` | — | voucher como crédito: suspenso pelo usuário |
| `validacao\conciliaCaixa\H0`–`H3`, `H9` | H1/H2 gravam | Concilia Todos manual, separação de lotes, saídas pendentes e desfazer |
| `validacao\acerto_turno_antes_depois.sql` | leitura | retrato de um turno antes e depois do acerto |

## 14. Configuração (.env)

O `.env` fica na pasta do script no servidor e nunca vai para o Git. Os valores nunca aparecem em log.

| Chaves | Uso |
|---|---|
| ORACLE_HOST, ORACLE_PORT, ORACLE_SERVICE (ou SID ou DSN), ORACLE_USER, ORACLE_PASSWORD | Conexão C5 (usuário CONSINCO) |
| VIEW_USUARIO, VIEW_SENHA | Portal View |
| DISCORD_WEBHOOK_URL, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID | Avisos |
| SMTP_HOST, SMTP_PORT, SMTP_TLS, SMTP_USUARIO, SMTP_SENHA, EMAIL_DE, EMAIL_PARA | E-mail |
| EMAIL_PDF_SENHA | Senha do PDF |
| PDF_EMPRESA, PDF_ELABORADO_POR | Cabeçalho do PDF (padrão "Emerson Zanotta - EZConnectIT") |
| BV_LOJAS (1,2,4,6), BV_FECHADAS_DOMINGO (4) | Lojas da rotina e loja fechada aos domingos |
| BV_USUARIO (EZANOTTA), BV_SEQUSUARIO (127), BV_EMPRESA_MAE (1), BV_SOFTPDV (ACRUX-PDV) | Parâmetros do C5 |
| BV_SCHEMA_BKP | Dono das tabelas BV_BKP_*, se não for o usuário da conexão |

## 15. Instalação, teste e agendamento

![Instalação notebook → servidor](img/03_instalacao.png)

1. **Desativar a tarefa antiga.** Como administrador, rode `Disable-ScheduledTask -TaskName "BoaVista POS"`, se ela existir.
2. **Copiar.** No notebook, rode `instalar_boavista_servidor.ps1 -Copiar`. Ele copia também `sql\`.
3. **Simular.** Rode `.\.venv\Scripts\python.exe rotina_diaria.py --simular --sem-aviso` e confira o log e o PDF. A simulação de 14/12 no servidor rodou até o PDF.
4. **Executar um dia, com liberação.** Rode `rotina_diaria.py --data 13/12/2026 --dias 1`.
5. **Agendar, só depois de validar.** Rode `agendar_boavista.ps1 -Rotina -Hora 06:30`. Isso cria a tarefa "BoaVista Rotina Diaria" para todo dia, executando estando o usuário conectado ou não, com limite de 2 horas e sem instância dupla.

Para acompanhar a execução agendada, rode `Get-Content D:\Scripts\BoaVista\relatorios\execucao_rotina.log -Tail 40 -Wait -Encoding UTF8`.

## 16. Divergências conhecidas e pendências

**Situação em 14/12, de 08 a 12/12, todas as lojas:** 149 vendas Boa Vista, R$ 17.232,90. 135 receberam código e 121 foram ligadas ao caixa (R$ 7.247,26).

| Grupo | O que é | Qtd / valor | Situação |
|---|---|---|---|
| (a) | Venda com par no caixa, mas sem código | 12 / R$ 649,21 | Ver os motivos abaixo |
| (b) | Venda só na Boa Vista | 16 / R$ 9.336,43 | Inclui as vendas de NSU longo da loja 1 (R$ 7.058,21), cuja origem não se sabe |
| (c) | Lançamento POS só no caixa | 8 / R$ 1.604,94 | Conferir com os operadores |

**Motivos do grupo (a) e perguntas para a tesouraria:**

1. **Vouchers.** As bandeiras 01401, 01402 e 01403 chegam como crédito, mas no cadastro estão como débito (109, 107, 108). O ajuste no script foi **suspenso** pelo usuário em 14/12, então eles seguem sem código.
2. **Bandeiras 00197 (débito) e 00196 (crédito).** Não têm código no cadastro.
3. **Visa crédito parcelado.** O código 204 está cadastrado com a bandeira 00002 (Master).

**Outros pontos:**

* Os lançamentos POS PIX (23), POS E-COMMERCE (25) e boletos continuam com a tesouraria.
* Dinheiro, cancelamentos, descontos e convênios não são conciliados pela rotina.
* Caso conhecido de 05/12, loja 2: a venda de R$ 1.036,00 (NSU 24829) existe só na Boa Vista. O lançamento de R$ 26,69 (cupom 2085, PDV 19) existe só no caixa.
* **Execução real de 13/12, rodada em 14/12 às 17:39 com janela de 11 a 13/12:** foram importadas 6 vendas Boa Vista, somando R$ 395,64.
  * Ligaram ao caixa 2 vendas Maestro da loja 2 (R$ 6,00) e uma Visa da loja 6 (R$ 51,72).
  * Ficaram sem código os 2 Master Voucher (loja 1 R$ 84,78 e loja 2 R$ 166,08), que é o caso já suspenso.
  * Também ficou sem código uma **Elo Débito de R$ 87,06 na loja 1**. Esse é um caso novo, ainda **a verificar**: a hipótese é que falte no cadastro um código para essa rede e bandeira.
  * Divergências na janela: 11 vendas Boa Vista sem vínculo (R$ 3.987,24) e 11 lançamentos POS do caixa sem venda (R$ 1.539,07).
* **Hipótese a confirmar:** se um turno ficar aberto por esquecimento no PDV, a Boa Vista daquele dia fica em AGUARDANDO CAIXA até o turno ser fechado.

## 17. Segurança

* Senhas só no `.env` do servidor. Os scripts nunca imprimem os valores.
* O token de sessão do View é mascarado nos logs. Para os relatórios antigos, foi enviado em 14/12 um comando PowerShell que mascara o token (execução a confirmar).
* O e-mail não leva valores no corpo. Os valores ficam só no PDF com senha (AES-256).
* Toda gravação no C5 tem backup por lote, salvo a importação do caixa, que fica registrada no CSV.
* O repositório `ezanotta/BoaVista` estava **público** no primeiro envio (13/12). Avalie torná-lo privado.

## 18. Histórico

| Data | Marco |
|---|---|
| 13/12/2026 | Download no View e importação POS mapeados (SQL Monitor). 01 a 12/12 importados. Servidor instalado. Avisos e PDF com senha |
| 14/12/2026 | Validação: vendas paradas em I. A conciliação nativa nunca rodava. O PDV já manda POS como 12/13, e a tesouraria reclassificava no acerto |
| 14/12/2026 | Turnos pendentes importados na tesouraria (loja 4 de 02 a 12/12; lojas 1, 2 e 6 até 13/12) |
| 14/12/2026 | Rejeição da BUSCACODMOV explicada (de-para sem zeros). Script A: loja 2 em 05/12 (29 ligadas) e de 08 a 12/12 (121 ligadas) |
| 14/12/2026 | Concilia Todos capturado no SQL Monitor e automatizado: 36.049 linhas, 23 lotes |
| 14/12/2026 | Rotina diária completa, regra caixa antes da Boa Vista, PDF da rotina e esta documentação |
| 14/12/2026 | 1ª execução real da rotina (13/12): 6 vendas importadas, 3 ligadas. Elo Débito da loja 1 sem código (a verificar) |

Elaborado e executado por: Emerson Zanotta - EZConnectIT.
