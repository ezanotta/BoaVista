---
title: "BoaVista → Consinco: Sem POS, Pagamento E Ajustes e vínculo SODEXO"
subtitle: "O que foi feito até 17/12/2026 e o plano para corrigir as vendas SODEXO rejeitadas (para aprovação)"
author: "Estancia Supermercados · Elaborado e executado por: Emerson Zanotta - EZConnectIT"
date: "17/12/2026"
---

Este documento complementa a documentação técnica v2 (rotina diária POS, 14/12/2026). Ele trata de outros dois arquivos do portal View: **Transações Sem POS** (vendas em TEF) e **Pagamento E Ajustes**. Também explica por que as vendas **SODEXO** ficam rejeitadas na conciliação e o que propomos para corrigir.

Os itens marcados como **confirmado** foram verificados no banco, no SQL Monitor ou pela tela. **Nada foi gravado em massa no Consinco** além da importação de 27/11 e 28/11 e de um único vínculo manual de teste (item 5).

**Decisão pedida à gerência:** autorizar ou não o script **V1** (item 7), que vincula e concilia 430 vendas SODEXO rejeitadas (R$ 41.914,78).

**Sumário**

1. Resumo
2. Download no View (Sem POS e Pagamento E Ajustes)
3. Importação no Consinco (tela CAP00064)
4. Resultado das importações de 27/11 e 28/11
5. Caso SODEXO: causa e teste manual
6. Prévia: quais vendas dá para vincular
7. Plano do vínculo: scripts V0, V1, V2 e V9
8. Riscos, cuidados e como desfazer
9. Pendências e próximos passos
10. Arquivos entregues

## 1. Resumo

| Tema | Situação |
|---|---|
| Download Sem POS (todas as operadoras) | Pronto e testado de 01 a 15/12. Uma pasta por tipo |
| Download Pagamento E Ajustes | Pronto e testado de 01 a 15/12 (por data de pagamento) |
| Tarefa agendada no servidor | Script pronto ("BoaVista SemPOS Pagamentos", 09:00, separada da Rotina Diária). **Instalação ainda não confirmada** |
| Importação Sem POS no Consinco | Mapeada pelo SQL Monitor. Script testado no servidor em 28/11 (**confirmado**) |
| Importação Pagamento E Ajustes | **Bloqueada no script** até capturar o SQL Monitor dessa importação |
| SODEXO rejeitada | Causa encontrada (**confirmado**). Vínculo manual testado com sucesso. Script em massa **aguardando aprovação** |

## 2. Download no View (Sem POS e Pagamento E Ajustes)

![Download no View](img/13_download_view.png)

**Tela:** Recebíveis > Arquivo de Baixa Consinco, com **Op. de Cartões = TODAS**.

| Arquivo | Tipo de Arquivo | Filtro de data | Pasta no servidor | Nome |
|---|---|---|---|---|
| Transações Sem POS | 20 | Período de **Vendas** (1 dia) | `D:\Scripts\BoaVista\SemPOS_Todas` | `SEMPOS_TODAS_DDMMAAAA.TXT` |
| Pagamento E Ajustes | 37 | Período de **Pagamento** (1 dia) | `D:\Scripts\BoaVista\PagamentosAjustes` | `PAGAJ_DDMMAAAA.TXT` |

**Conferência feita:** baixamos o Sem POS de 01 a 15/12 de duas formas, uma operadora por vez (GETNET, SODEXO, VEROCHEQUE, VR BENEFÍCIOS) e com TODAS. O resultado foi idêntico dia a dia: 73.960 linhas e R$ 5.770.094,13. Por isso o robô usa TODAS. O relatório da pasta ainda separa por operadora e avisa quando uma operadora não teve transação no dia. Em 15/12, por exemplo, a VEROCHEQUE chegou atrasada no View.

Pagamento E Ajustes de 01 a 15/12: 11 arquivos, valor líquido R$ 5.649.853,50. Fim de semana não tem pagamento, então não gera arquivo.

**Regras do robô (`baixar_view_completo.py`):**

* um único login no View para os dois arquivos, com **logout sempre** no final;
* `--recuperar 3` baixa só os dias que ainda não estão na pasta;
* um log e um relatório por pasta, mais um log geral em `relatorios_view`;
* o agendador (`agendar_view_completo.ps1`) cria uma tarefa **separada** da Rotina Diária, recusa o mesmo horário dela e cria e confere as pastas.

## 3. Importação no Consinco (tela CAP00064)

![Importação CAP00064](img/14_importacao_cap00064.png)

A sequência foi capturada pelo SQL Monitor, tanto na importação feita pela tela quanto no clique do disquete (**confirmado**):

1. **Importar:** as linhas do TXT vão para a área temporária e o C5 chama `PKG_FITITULONSU.FIP_GRAVAPADRAO`. As linhas ficam com status **I**.
2. **Salvar (disquete):** `PKG_FITITULONSU.FIP_EXECUTARPROCESSO`. É aqui que a conciliação acontece:
   * **Sem POS (registro C):** quando acha o título do cartão, a linha fica **C** e o título fica conciliado. O título continua em aberto.
   * **Pagamento (registro B):** quando acha o título, a linha fica **Q** e o título é quitado.
   * Quando não acha, a linha fica **R** (rejeitada), com o motivo gravado.

O script `importa_view_consinco.py` repete a mesma sequência da tela. Ele tem modo **simular** (não grava nada) e modo **executar**. Ele pula o arquivo ou o dia que já foi importado, e o próprio C5 também barra uma reimportação ("NSU já conciliado"). Para Pagamento E Ajustes, o script exige uma liberação extra (`--liberar-pagamentos`), que **ainda não foi dada**.

## 4. Resultado das importações de 27/11 e 28/11

| Dia (Sem POS) | Como | Conciliadas (C) | Rejeitadas (R) |
|---|---|---|---|
| 27/11 | Pela tela (EZANOTTA) | 5.975 · R$ 667.790,34 | 148 · R$ 19.909,08 |
| 28/11 | Pelo script no servidor, 16/12 21:17 | 5.063 · R$ 469.927,37 | 106 · R$ 10.105,93 (**todas SODEXO**) |

**Atenção, equipe (MSANTOS):** os dias 27/11 e 28/11 de Sem POS já foram importados e não devem ser importados de novo à mão.

## 5. Caso SODEXO: causa e teste manual

![Caso SODEXO](img/15_caso_sodexo.png)

**Causa (confirmado):** o View manda, no campo NSU, o número da própria SODEXO (6 dígitos). O título do C5 foi criado pelo TEF com outro NSU (8 dígitos). O C5 procura pelo NSU, não acha e rejeita. Achamos que o número da SODEXO está gravado no título no campo **Cód. Autorização**.

O de-para da tela Conversões (rede 00019 → 181, bandeiras 10028/10029/10030) **está correto e não foi mexido**.

**Teste manual em 16/12 (confirmado):** na CAP00064 > Vincular Transação, vinculamos a venda da loja 2, NSU 522210, R$ 588,05 ao título NSU 19009476. Na pergunta da tela, escolhemos **"Vincular Transação"**. A outra opção, "Atualizar Transação", regravaria NSU, vencimento e rede do título com os dados do arquivo, e por isso não foi usada.

![Tela do vínculo manual (CAP00064)](img/19_tela_vincular.png)

O SQL Monitor mostrou que a tela faz só isto:

1. `UPDATE FI_TITULO`: grava apenas o usuário e a data da alteração;
2. `UPDATE FI_BAIXACARTAOTRANSACAO` na linha rejeitada: título escolhido, status **P** ("vinculada manualmente, aguardando processamento"), forma de vínculo **M**, usuário e data;
3. no disquete, o mesmo `FIP_EXECUTARPROCESSO` da importação.

Depois do teste, a linha ficou **C** e o título ficou **CONCILIADO = S** em 16/12, com o arquivo SEMPOS_TODAS_28112026.TXT. Conferimos isso por consulta (S10).

## 6. Prévia: quais vendas dá para vincular

A consulta **S11** (só leitura) procurou, para cada SODEXO rejeitada, um título da mesma loja com Cód. Autorização = NSU da View, mesma data, mesmo valor (± R$ 0,05), em aberto e não conciliado. São as mesmas condições que a tela usa para listar títulos.

| Arquivo | VINCULAR (1 título exato) | REVISAR (2 títulos possíveis) |
|---|---|---|
| EEXTRATO_24112026_24112026_SEM_POS.TXT | 78 · R$ 4.747,71 | 1 · R$ 9,61 |
| EEXTRATO_26112026_26112026_SEM_POS.TXT | 107 · R$ 8.737,54 | 2 · R$ 81,72 |
| SEMPOS_TODAS_27112026.TXT | 143 · R$ 19.429,91 | 3 · R$ 151,18 |
| SEMPOS_TODAS_28112026.TXT | 102 · R$ 8.999,62 | 3 · R$ 518,26 |
| **Total** | **430 · R$ 41.914,78** | **9 · R$ 760,77** |

**Fora do plano:** o arquivo "EEXTRATO_24112026_24112026_SEM_POS **(4)**.TXT" tem mais 293 SODEXO rejeitadas (R$ 23.514,46), com vendas de outubro e novembro. Em 285 delas não existe título aberto da mesma autorização, e nas outras 8 a data ou o valor não batem. Parece uma cópia de arquivo importada de novo. Essas linhas não serão tocadas.

## 7. Plano do vínculo: scripts V0, V1, V2 e V9

![Plano do vínculo](img/16_plano_vinculo.png)

| Script | Grava? | O que faz |
|---|---|---|
| **V0_cria_backup.sql** | Cria só uma tabela nova | Cria `BV_BKP_SODEXO_VINC`, onde fica guardado como cada linha estava antes. Roda uma vez |
| **V1_vincula_sodexo.sql** | **Sim** | Para cada venda "VINCULAR": guarda o backup, faz os mesmos dois UPDATEs da tela e, no fim, roda o Salvar (`FIP_EXECUTARPROCESSO`) de cada arquivo. Tudo fica num lote `SDX_AAAAMMDD_HHMI` |
| **V2_confere.sql** | Não | Mostra, por lote e arquivo, quantas linhas ficaram C, P ou R e se os títulos ficaram conciliados |
| **V9_desfazer.sql** | Sim (reversão) | Volta ao estado anterior as linhas do lote que ainda estiverem em P |

**Proposta de execução, em duas etapas:**

1. Rodar V0 e depois V1 **só com o arquivo de 28/11** (102 vendas, R$ 8.999,62), que é o mesmo arquivo do teste manual. Conferir com V2.
2. Se o resultado estiver certo, rodar V1 nos outros três arquivos (328 vendas).

As 9 vendas "REVISAR" ficam para conferência na própria tela, escolhendo o título certo.

## 8. Riscos, cuidados e como desfazer

* **O que muda no banco:** o vínculo na linha do arquivo (FI_BAIXACARTAOTRANSACAO), o usuário e a data de alteração do título (FI_TITULO, como a tela faz) e, pelo processo nativo do C5, a marca de conciliado do título (FI_TITULONSU). **Não muda** valor, vencimento, NSU, rede, bandeira, de-para nem cadastro.
* **Escolha do título:** só entra no script a venda com **um único** título possível e com loja, autorização, data e valor batendo. Na dúvida, a venda fica de fora.
* **Desfazer:** antes do Salvar, ou em linhas que ficaram em P, o V9 restaura tudo a partir do backup. Uma linha que já virou **C** só se desfaz pela tela, desconciliando, como aconteceria num vínculo manual errado.
* **Não rodar junto com a importação manual:** o Salvar usa uma trava do próprio C5 (FI_LOCKPROC). O ideal é rodar quando ninguém estiver importando na CAP00064.
* **O Salvar reprocessa o arquivo inteiro:** as outras linhas I, R ou P do mesmo arquivo também são processadas, exatamente como acontece quando alguém clica no disquete na tela.
* **Usuário:** os registros ficam em nome de EZANOTTA.

## 9. Pendências e próximos passos

1. **Aprovação da gerência** para rodar o V1 (primeiro 28/11, depois os demais).
2. Conferir na tela as 9 vendas com dois títulos possíveis.
3. Decidir o que fazer com o arquivo "(4)" (293 rejeitadas sem título aberto).
4. Depois de aprovado, incluir o vínculo SODEXO na importação diária (Sem POS → importa → vincula SODEXO → Salvar), sempre com prévia e backup.
5. Capturar o SQL Monitor da importação de **Pagamento E Ajustes** pela tela antes de liberar essa importação no script.
6. Confirmar a instalação da tarefa "BoaVista SemPOS Pagamentos" no servidor.
7. Avisar a equipe (MSANTOS) que 27/11 e 28/11 de Sem POS já foram importados.

## 10. Arquivos entregues

| Arquivo | Onde |
|---|---|
| `baixar_view_completo.py`, `executar_view_servidor.bat`, `agendar_view_completo.ps1` | repositório `sem_pos/` e servidor `D:\Scripts\BoaVista\sem_pos` |
| `importa_view_consinco.py` (importação com simulação) | idem |
| Consultas S1 a S11 (só leitura) | `boavista/validacao/semPOS_pagamentos/` |
| V0, V1, V2, V9 (vínculo SODEXO) | `boavista/validacao/semPOS_pagamentos/vinculo_sodexo/` |
