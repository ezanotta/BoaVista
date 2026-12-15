# BoaVista POS → Consinco

Automação diária que:

1. entra no portal **View** (Boa Vista), baixa o arquivo **"Arquivo de Baixa Consinco – Transações POS"** de cada dia e **sai do site** (logout) no fim;
2. **importa** esse arquivo no **Consinco (C5)**, chamando as mesmas procedures PL/SQL da tela *Conciliação de transações de cartão POS* (TSN00008), sem clicar em nada;
3. **confere** arquivo x Consinco loja a loja e gera **relatórios** (TXT, CSV e PDF detalhado);
4. manda o **status da execução** para **Telegram**, **Discord** e **e-mail** (com o relatório em PDF protegido por senha), informando o servidor que rodou, o status do download e do processamento no C5.

Roda todo dia às 07:00 no servidor **10.255.116.30** (Windows Server 2022), pasta `D:\Scripts\BoaVista`, e processa os dias pendentes até ontem (D-1).

## Sumário

1. [Visão geral do fluxo](#1-visão-geral-do-fluxo)
2. [Arquivos do projeto](#2-arquivos-do-projeto)
3. [Configuração (.env)](#3-configuração-env)
4. [Instalação no servidor](#4-instalação-no-servidor)
5. [Agendamento diário](#5-agendamento-diário)
6. [Como usar (linha de comando)](#6-como-usar-linha-de-comando)
7. [Etapa 1: download no portal View](#7-etapa-1-download-no-portal-view)
8. [Etapa 2: importação no Consinco](#8-etapa-2-importação-no-consinco)
9. [Etapa 3: conferência e relatórios](#9-etapa-3-conferência-e-relatórios)
10. [Etapa 4: avisos (Telegram, Discord, e-mail)](#10-etapa-4-avisos-telegram-discord-e-mail)
11. [Regras de negócio importantes](#11-regras-de-negócio-importantes)
12. [Solução de problemas](#12-solução-de-problemas)
13. [Segurança](#13-segurança)
14. [Histórico](#14-histórico)
15. [Rotina diária completa (caixa + Boa Vista + conciliação)](#15-rotina-diária-completa-caixa--boa-vista--conciliação)

---

## 1. Visão geral do fluxo

![Fluxo diário BoaVista POS → Consinco](docs/img/01_fluxo_diario.png)

| Passo | O que acontece | Onde |
|---|---|---|
| 0 | O Agendador de Tarefas dispara a tarefa **BoaVista POS** às 07:00 | Servidor |
| 1 | `executar_boavista.bat` roda `boavista_diario.py --recuperar 7` | Servidor |
| 2 | Para cada dia dos últimos 7 até ontem que **ainda não está no C5**: login no View, filtros, **Gerar TXT**, download, **Sair** | Portal View |
| 3 | Importa o TXT no Consinco (PL/SQL) e confere a quantidade | Oracle / C5 |
| 4 | Relatório por loja (TXT), detalhe (CSV), histórico (CSV) | `relatorios\` |
| 5 | Aviso: Telegram e Discord (texto com valores) e e-mail (texto sem valores + PDF com senha) | Canais |

Se um dia falhar, a execução **para nesse dia** (para não pular dias) e o aviso sai como **FALHA**. Na execução seguinte, o `--recuperar` tenta de novo os dias que ficaram pendentes.

## 2. Arquivos do projeto

| Arquivo | Função |
|---|---|
| `boavista_diario.py` | Programa principal: download no View (Playwright/Chromium), chama a importação, gera relatórios e avisos |
| `importa_pos_consinco.py` | Importação no Consinco: conexão Oracle (`oracledb`) e sequência PL/SQL da tela TSN00008; também roda sozinho |
| `relatorio_pdf.py` | PDF detalhado (resumo por dia/loja, bandeiras, débito por cartão, todas as transações); também gera um período avulso |
| `notificar.py` | Envio para Discord (webhook), Telegram (bot) e e-mail (SMTP, com anexo) |
| `executar_boavista.bat` | Chamado pela tarefa agendada; grava `relatorios\execucao_agendada.log` |
| `agendar_boavista.ps1` | Cria a tarefa agendada **BoaVista POS** (padrão 07:00) |
| `instalar_boavista_servidor.ps1` | Copia do notebook para o servidor (`-Copiar`, `-CopiarEnv`) e instala/verifica no servidor (`-Instalar`) |
| `rotina_diaria.py` | **Rotina diária completa D-1** (seção 15): importa caixa, Boa Vista, vínculo (script A), Concilia Todos, PDF e avisos |
| `rotina_pdf.py` | PDF da rotina (etapas, quadro dia × loja, lotes, divergências, saídas pendentes) |
| `relatorio_parametros_tesouraria.py` | Relatório SOMENTE LEITURA de todos os parâmetros da Tesouraria (PDF, XLSX e CSV) |
| `executar_rotina.bat` | Chamado pela tarefa **BoaVista Rotina Diaria**; grava `relatorios\execucao_rotina.log` |
| `sql\` | `criar_tabelas_backup.sql`, `desfazer_vinculo.sql`, `desfazer_conciliacao.sql`, `listar_lotes.sql` |
| `conferencia.sql` | Consultas de diagnóstico (somente leitura) no Consinco |
| `.env.exemplo` | Modelo do `.env` (só os nomes das chaves) |
| `requirements.txt` | Versões fixas dos pacotes Python |
| `docs/` | Documentação v1 e **v2** (`Documentacao_BoaVista_POS_v2.docx/.pdf/.md`, técnica completa da rotina diária), ilustrações e `diagramas_v2.py` |

Pastas criadas na execução (não vão para o Git): `.venv\`, `ms-playwright\` (Chromium), `relatorios\`, arquivos `EEXTRATO_*.TXT`.

## 3. Configuração (.env)

O `.env` é procurado nesta ordem: variável de ambiente `BOAVISTA_ENV` → `.env` na pasta do script (servidor) → `.env` do projeto `consinco_acesso` (notebook). **Nunca** vai para o Git.

| Chave | Obrigatória | Uso |
|---|---|---|
| `ORACLE_HOST`, `ORACLE_PORT`, `ORACLE_SERVICE` (ou `ORACLE_SID`) | sim | Banco do Consinco (ou `ORACLE_DSN`) |
| `ORACLE_USER`, `ORACLE_PASSWORD` | sim | Usuário do banco |
| `ORACLE_THICK`, `ORACLE_CLIENT_DIR` | não | Só se o banco exigir Instant Client |
| `VIEW_USUARIO`, `VIEW_SENHA` | sim | Login no portal View |
| `VIEW_VISIVEL` | não | `1` mostra o navegador (diagnóstico) |
| `DISCORD_WEBHOOK_URL` | aviso | Webhook do canal do Discord |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | aviso | Bot e chat do Telegram |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_TLS` (`starttls`/`ssl`), `SMTP_USUARIO`, `SMTP_SENHA` | aviso | Servidor de e-mail (Gmail: senha de app) |
| `EMAIL_DE`, `EMAIL_PARA` (separe por `,` ou `;`) | aviso | Remetente e destinatários |
| `EMAIL_PDF_SENHA` | aviso | Senha do PDF anexado ao e-mail |
| `PDF_EMPRESA`, `PDF_ELABORADO_POR` | não | Cabeçalho do PDF |
| `CA_EXTRA_PEM` | não | Certificado extra (proxy com inspeção SSL) |

## 4. Instalação no servidor

![Instalação notebook → servidor](docs/img/03_instalacao.png)

**No notebook** (pasta `Downloads\BoaVista`, PowerShell):

```powershell
powershell -ExecutionPolicy Bypass -File .\instalar_boavista_servidor.ps1 -Copiar -CopiarEnv
```

* `-Copiar`: copia os scripts para `\\10.255.116.30\d$\Scripts\BoaVista` e grava `manifesto.txt` (SHA256 de cada arquivo).
* `-CopiarEnv`: junta no `.env` do servidor **só** as chaves `ORACLE_*`, `VIEW_*`, `DISCORD_*`, `TELEGRAM_*`, `SMTP_*`, `EMAIL_*` e `CA_EXTRA_PEM` (os valores não aparecem na tela).

**No servidor** (pasta `D:\Scripts\BoaVista`, PowerShell como administrador):

```powershell
powershell -ExecutionPolicy Bypass -File .\instalar_boavista_servidor.ps1 -Instalar
```

O `-Instalar` instala o Python 3.12 (se faltar), cria a `.venv`, instala os pacotes fixos abaixo, instala o Chromium do Playwright dentro da pasta (`ms-playwright`) e verifica tudo:

| Pacote | Versão | Para quê |
|---|---|---|
| oracledb | 26.2.0 | Conexão com o Oracle do Consinco |
| playwright | 1.66.0 | Navegador automático no portal View |
| reportlab | 5.1.3 | Geração do PDF |
| pypdf | 7.3.1 | Senha do PDF |
| cryptography | 51.0.1 | Criptografia AES-256 do PDF (exigida pelo pypdf) |

A verificação confere: arquivos x manifesto, Python, `.venv`, pacotes, Chromium, chaves do `.env`, rede (`viewsystem.com.br`, `api.telegram.org`, `discord.com`, host Oracle), pasta `relatorios` gravável e um teste real (`boavista_diario.py --testar`: conexão Oracle + login/logout no View). Resultado em `verificacao_boavista_<data>.txt`.

Teste dos avisos:

```powershell
.\.venv\Scripts\python.exe boavista_diario.py --testar-aviso
```

## 5. Agendamento diário

No servidor, PowerShell **como administrador**:

```powershell
cd D:\Scripts\BoaVista
powershell -ExecutionPolicy Bypass -File .\agendar_boavista.ps1            # 07:00
powershell -ExecutionPolicy Bypass -File .\agendar_boavista.ps1 -Hora 08:00
```

* Cria a tarefa **BoaVista POS**: diária, "executar estando o usuário conectado ou não", privilégio mais alto, limite de 1 hora, não abre uma segunda cópia se a anterior ainda estiver rodando.
* A senha do Windows é pedida numa janela do próprio Windows e fica só no Agendador de Tarefas.
* Rodar agora: `Start-ScheduledTask -TaskName 'BoaVista POS'`
* Acompanhar: `Get-Content 'D:\Scripts\BoaVista\relatorios\execucao_agendada.log' -Tail 40 -Wait -Encoding UTF8`

## 6. Como usar (linha de comando)

No servidor, em `D:\Scripts\BoaVista`, use `.\.venv\Scripts\python.exe` no lugar de `python`.

| Comando | O que faz |
|---|---|
| `python boavista_diario.py` | Ontem (baixa + importa + relatório + aviso) |
| `python boavista_diario.py --data 03/12/2026` | Um dia |
| `python boavista_diario.py --data 04/12/2026 --ate 12/12/2026` | Um período, um dia por vez, com resumo no fim |
| `python boavista_diario.py --recuperar 7` | Modo agendado: só os dias dos últimos 7 (até ontem) que ainda não estão no C5 |
| `--simular` | Baixa e gera relatório, **não grava** no Consinco |
| `--sem-download` | Usa o TXT que já está na pasta |
| `--sem-aviso` | Não manda Telegram/Discord/e-mail |
| `--testar` | Só testa Oracle + login/logout no View |
| `--testar-aviso` | Só manda uma mensagem de teste (com PDF de teste) nos três canais |
| `python relatorio_pdf.py --de 04/12/2026 --ate 12/12/2026 [--senha]` | PDF detalhado de um período a partir dos relatórios já gerados |
| `python importa_pos_consinco.py <pasta> --simular` / `--executar` | Importação avulsa dos TXT de uma pasta |

Regras: `--ate` tem que ser no máximo ontem (D-1). Código de saída `0` = OK, `2` = falha.

## 7. Etapa 1: download no portal View

* Login: `https://viewsystem.com.br/view/pages/inicial/login-view.xhtml` (usuário e senha do `.env`). Empresa: Estancia Supermercados Ltda.
* Tela: **Recebíveis → Arquivo de Baixa Consinco** (`/view/pages/integracao/baixaArquivoConsinco/baixaArquivoConsinco.xhtml`).
* Filtros usados: **Tipo de Arquivo = Transações POS**; **Período de Pagamento vazio**; **Período de Vendas = o dia** (de e até iguais); o resto no padrão.
* **Pesquisar** → **Gerar TXT** → arquivo `EEXTRATO_DDMMAAAA_DDMMAAAA_POS.TXT`. Se o botão "Gerar TXT" não aparecer, o dia não teve vendas.
* **Sempre sai do site (Sair)** no fim, mesmo com erro. A página inicial nova (`ecard-ui/home`) não tem "Sair", então o script volta para a tela JSF antes de sair.
* Se a tela não carregar, tenta **3 vezes** e salva prints `relatorios\view_*.png`.

Layout do TXT (separado por `|`, UTF-8, sem cabeçalho):

| Campo | Conteúdo | Campo | Conteúdo |
|---|---|---|---|
| 1 | NSU | 9 | data prevista |
| 2 | data da venda | 10 | valor bruto |
| 5 | autorização | 11 | valor líquido |
| 6 | parcelas (total) | 12 | taxa |
| 7 | parcela (nº) | 15 | CNPJ da loja |
| 8 | data de crédito | 16 | produto/bandeira |
| | | 17 | 1 = crédito/outros (inclui voucher), 2 = débito |

## 8. Etapa 2: importação no Consinco

Sequência capturada no **SQL Monitor** ao importar pela tela TSN00008 (assinaturas conferidas em `ALL_ARGUMENTS`):

![Sequência PL/SQL da importação](docs/img/02_importacao_c5.png)

* Usuário Consinco: `EZANOTTA`; empresa mãe: `1`; layout `POS`; tipo de arquivo `P`; origem `3`.
* Antes de importar, o script verifica se o dia **já existe** em `FI_TSNCARTAOTRANSPOS`. Se existir, **não importa de novo** (só confere e relata como "JÁ EXISTIA").
* `FIP_INSERELINHAARQUIVO` não levanta erro (só registra log), por isso o script confere no fim a quantidade de transações do dia no C5. Diferente = **erro** e a execução para.
* Tabelas: `FI_TSNCARTAOTRANSPOS` (+ `PARC`), `FI_BAIXACARTAOTRANSACAO`, `FI_BAIXACARTAOARQUIVO`, `MRLX_PDVIMPORTACAO`, `FI_TSPARAMRETORNOPOS`.

## 9. Etapa 3: conferência e relatórios

Em `relatorios\`, a cada dia:

| Arquivo | Conteúdo |
|---|---|
| `relatorio_<dia>_<hora>.txt` | Resumo por loja (arquivo x banco, OK/DIVERGENTE), por tipo e produto, vendas com problema e log da execução |
| `relatorio_<dia>_<hora>_detalhe.csv` | Uma linha por transação, com loja, status no C5 e motivo de rejeição |
| `historico_importacoes.csv` | Acumulado: dia, processamento, loja, quantidades e valores arquivo x banco |
| `boavista_<data_hora>.pdf` | PDF detalhado com senha (o mesmo anexado ao e-mail) |
| `erro_<dia>_<hora>.txt` | Log do dia que falhou |
| `execucao_agendada.log` | Saída de cada execução agendada |

**PDF detalhado** (mesmo formato no e-mail e no `relatorio_pdf.py`):

1. Status da execução (servidor, download, processamento C5)
2. Resumo por dia (processamento, vendas, bruto, líquido, taxa, status no C5)
3. Resumo por loja
4. Bruto por dia e loja
5. Por tipo de cartão
6. Observações calculadas (parceladas, status, CNPJ sem loja, divergências, dias que já existiam)
7. Por loja e bandeira (taxa %)
8. Vendas no débito por cartão (Visa Electron, Maestro, Elo Débito, Pré-pago…)
9. Todas as transações por dia e loja, com subtotais

![PDF: primeira página](docs/img/04_pdf_resumo.png)

![PDF: vendas no débito por cartão](docs/img/05_pdf_debito.png)

![PDF: transações detalhadas](docs/img/06_pdf_transacoes.png)

## 10. Etapa 4: avisos (Telegram, Discord, e-mail)

No fim de toda execução (inclusive em falha de conexão com o Oracle):

```text
✅ BoaVista POS: OK            (ou ✅ nada pendente / ⚠️ DIVERGÊNCIA / ❌ FALHA)
Servidor: <nome do servidor>
Execução: 14/12/2026 07:00
Período: 07/12/2026 a 13/12/2026

Dia 13/12/2026
  Download View : OK (24 vendas)
  Processam. C5 : OK - processamento 3990730
  01 ARACA         9 vd  R$   4.771,43  C5:   9 / R$   4.771,43  OK
  02 CENTRO       15 vd  R$     685,23  C5:  15 / R$     685,23  OK

Relatórios: D:\Scripts\BoaVista\relatorios
```

| Canal | Conteúdo |
|---|---|
| Telegram | Texto completo, com valores |
| Discord | Texto completo, com valores |
| E-mail | Texto **sem valores** + **PDF detalhado com senha** (`EMAIL_PDF_SENHA`, AES-256) |

Status possíveis por dia: Download `OK (N vendas)`, `SEM VENDAS`, `FALHA: …`; C5 `OK - processamento N`, `JÁ EXISTIA (N transações)`, `SIMULAÇÃO`, `não executado`, `FALHA: …`.

## 11. Regras de negócio importantes

* **D-1**: só processa até ontem. Um dia por vez; para no primeiro erro.
* **Sem duplicidade**: dia que já existe no C5 não é reimportado.
* **Vendas parceladas**: o View manda **uma linha por parcela**, repetindo o **bruto total** em cada linha. Os relatórios contam a venda e o bruto **uma vez** (chave NSU + autorização + CNPJ); líquido e taxa somam as parcelas. Ex.: 09/12/2026 teve 28 linhas = 24 vendas.
* **Lojas (CNPJ → empresa no C5)**, confirmadas no Consinco: `…0109` = 01 ARACA, `…0281` = 02 CENTRO, `…0443` = 04 VILLACA, `…0605` = 06 TABOAO.
* A tela TSN00008 filtra pela empresa logada: para ver todas as lojas no Consinco, troque a empresa ou use `conferencia.sql`.
* **Logout no View** sempre que termina de baixar.

## 12. Solução de problemas

| Sintoma | Causa | O que fazer |
|---|---|---|
| `Start-ScheduledTask : The system cannot find the file specified` | A tarefa ainda não foi criada | Rodar `agendar_boavista.ps1` como administrador |
| "tela Arquivo de Baixa Consinco não carregou após 3 tentativas" | View lento/instável | Ver `relatorios\view_*.png`; a próxima execução tenta de novo (`--recuperar`) |
| "Faltam ORACLE_*" | `.env` não salvo ou sem as chaves | Salvar o `.env`, rodar `-CopiarEnv` |
| "quantidade diferente (X no C5 x Y linhas)" | Importação parcial no C5 | Conferir na tela TSN00008 e em `conferencia.sql` antes de reimportar |
| E-mail sem PDF | `EMAIL_PDF_SENHA` vazia ou falta pacote | Preencher a chave; rodar `-Instalar` (pypdf, cryptography, reportlab) |
| `NativeCommandError` no PowerShell | Mensagem do Python na saída de erro | Ler a linha seguinte: o erro real vem depois |
| Discord/Telegram "falhou (SSL…)" | Proxy com inspeção SSL | Configurar `CA_EXTRA_PEM` |

## 13. Segurança

* Senhas, tokens e webhooks ficam **só** no `.env` (fora do Git) e no Agendador de Tarefas (senha do Windows).
* Mensagens de erro mascaram tokens e senhas.
* E-mail sem valores no corpo; valores só no PDF com senha.
* `-CopiarEnv` copia apenas as chaves necessárias e não mostra valores.
* Escrita no Consinco só pelo fluxo da importação (mesmas procedures da tela). `conferencia.sql` é somente leitura.

## 14. Histórico

| Data | Marco |
|---|---|
| 13/12/2026 | Mapeamento do download no View e da importação no Consinco (SQL Monitor) |
| 13/12/2026 | 01/12 importado pela tela (proc 3990718); 02 e 03/12 pelo script (3990719, 3990720) |
| 13/12/2026 | Servidor 10.255.116.30 instalado e verificado; 04 a 07/12 importados (3990721 a 3990724) |
| 13/12/2026 | 08, 10, 11 e 12/12 importados (3990726 a 3990729); 09/12 já estava no C5 |
| 13/12/2026 | Avisos Telegram/Discord/e-mail, PDF detalhado com senha, correção de parceladas |

Período 04 a 12/12/2026: 268 vendas, R$ 27.336,94 bruto, R$ 26.955,88 líquido, R$ 381,06 de taxa, todas com status "I" no C5 e batendo com o arquivo.


## 15. Rotina diária completa (caixa + Boa Vista + conciliação)

`rotina_diaria.py` junta numa execução, para D-1, tudo o que foi feito à mão em 14/12/2026.
As etapas rodam **sempre nesta ordem e nunca em paralelo**. A importação do caixa e a do POS usam a mesma tabela `MRLX_PDVIMPORTACAO`, por isso há também um arquivo de trava, `rotina.lock`.

| # | Etapa | O que grava | Backup / desfazer |
|---|---|---|---|
| 1 | **caixa**: turnos fechados no PDV e não importados (`FIP_TSN_IMPORTACAOFRENTES`, mesmos parâmetros de 14/12) | turnos novos na tesouraria | turnos listados em `relatorios\historico_rotina.csv` (sem desfazer automático) |
| 2 | **boavista**: download no View e importação POS (`boavista_diario.py`) | vendas em `FI_TSNCARTAOTRANSPOS` | já existente |
| 3 | **vinculo** (script A): código de movimento na venda (rede/bandeira com zeros à esquerda) e `FIP_ENCONTRAPOSTSN` nativa | vendas → P e linha POS do caixa ligada | `BV_BKP_POS` e `BV_BKP_CX`, lote `L<loja>_<AAAAMMDD>_<HHMMSS>`, desfazer com `sql\desfazer_vinculo.sql` |
| 4 | **concilia**: o mesmo que Concilia Todos + Salvar (CRC, CRD, TCK, CTD) | `CONCILIADO='S'`, `ORIGEM='A'` | `BV_BKP_CONC`, lote `CONC_L<loja>_<AAAAMMDD>_<HHMMSS>`, desfazer com `sql\desfazer_conciliacao.sql` |
| 5 | **relatório**: somente leitura | — | PDF com senha, e-mail sem R$ no corpo, Discord e Telegram |

**Ordem obrigatória: caixa antes da Boa Vista.** A Boa Vista de um dia só é importada quando o movimento do caixa de todas as lojas abertas já está na tesouraria. Antes de importar, o script confere três coisas:

* nenhum turno do PDV pode estar sem fechamento;
* nenhum turno fechado pode estar ainda sem importar;
* nenhuma loja aberta pode estar sem caixa.

Se faltar algo, o dia fica "AGUARDANDO CAIXA" no relatório e nos avisos, e é tentado de novo na execução seguinte. A mesma regra vale para o `boavista_diario.py` sozinho. A opção `--forcar-sem-caixa` ignora essa regra e não é recomendada.

**Regras**

* Só mexe em turno **não acertado**.
* Cada dia e loja é um lote, com COMMIT próprio. Um erro desfaz só aquele dia e loja.
* Não altera o de-para Conversões nem o cadastro de códigos.
* A loja 4 não abre aos domingos (`BV_FECHADAS_DOMINGO`). Nesses dias aparece como "fechada", sem alerta.
* Janela padrão de 3 dias até ontem (`--dias`). Em cada dia ela só age no que ainda está pendente. Assim, se uma execução falhar, a seguinte recupera.

**Uso** (servidor, `D:\Scripts\BoaVista`):

```
.\.venv\Scripts\python.exe rotina_diaria.py --simular            # nada gravado
.\.venv\Scripts\python.exe rotina_diaria.py --simular --sem-aviso
.\.venv\Scripts\python.exe rotina_diaria.py                      # executa (D-3..D-1, só o pendente)
.\.venv\Scripts\python.exe rotina_diaria.py --data 14/12/2026 --dias 1
.\.venv\Scripts\python.exe rotina_diaria.py --etapas caixa,boavista
```

**Agendamento**: ainda não ativado. Quando for liberado, rode como administrador:

```
powershell -ExecutionPolicy Bypass -File .\agendar_boavista.ps1 -Rotina -Hora 06:30
```

Esse comando cria a tarefa "BoaVista Rotina Diaria" e desativa a antiga "BoaVista POS", para que as duas não rodem juntas.

**Saídas** (em `relatorios\`):

* `rotina_<dia>_<execução>.pdf` (com senha) e `.txt`
* `historico_rotina.csv`
* `execucao_rotina.log`

## 16. Fluxograma para o cliente e relatório de parâmetros

- `docs/img/12_fluxograma_cliente.png`: fluxograma ilustrado da rotina diária, enviado à Tesouraria (gerador: `docs/fluxograma_cliente.py`).
- `relatorio_parametros_tesouraria.py`: abre transação READ ONLY e só faz SELECT. Gera `relatorios\parametros_tesouraria_<ts>\` com PDF, XLSX (se houver openpyxl) e CSV por tabela.

```
.\.venv\Scripts\python.exe relatorio_parametros_tesouraria.py --max-linhas 5000
```

Ainda não executado no servidor (testado só com dados simulados).
