# Boa Vista (View) – Transações Sem POS por operadora

Novo robô, baseado no `boavista_diario.py` (POS). Ele entra no View, abre
**Recebíveis > Arquivo de Baixa Consinco**, escolhe **Tipo de Arquivo = Transações Sem POS**
e gera **um TXT por Op. de Cartões**, para cada dia de vendas. No fim sempre faz logout.

| Filtro | Valor |
|---|---|
| Tipo de Arquivo | Transações Sem POS (value 20) |
| Op. de Cartões | uma por vez, lidas da tela (16/12/2026: GETNET, SODEXO, VEROCHEQUE, VRBENEFICIOS) |
| Período de Pagamento | vazio |
| Período de Vendas | o dia (de = até) |
| Demais | padrão |

Arquivos: `arquivos\SEMPOS_<OPERADORA>_<DDMMAAAA>.TXT` (ou a pasta de `--pasta`).
Log e prints de erro: `arquivos\log\`.
Operadora sem transações no dia: o View não mostra "Gerar TXT" e nada é salvo. No fim o robô grava o relatório final `relatorio_sem_pos_<DDMMAAAA>.txt` na pasta dos arquivos, com linhas e valor bruto por operadora e a lista das operadoras sem transações.

## Instalação
Mesma do projeto POS (`pip install playwright` e `python -m playwright install chromium`).
O `.env` precisa de `VIEW_USUARIO` e `VIEW_SENHA`. Procura igual ao projeto POS: `BOAVISTA_ENV`, `.env` nesta pasta, na pasta de cima e por fim `C:\Users\e_zan\OneDrive\Estancia\consinco_acesso\.env`.

## Uso
```
executar_sem_pos.bat                                  (ontem, todas as operadoras)
executar_sem_pos.bat --data 15/12/2026
executar_sem_pos.bat --data 01/12/2026 --ate 15/12/2026
executar_sem_pos.bat --data 15/12/2026 --op GETNET
executar_sem_pos.bat --listar-op                      (só mostra as operadoras)
executar_sem_pos.bat --refazer                        (baixa de novo o que já existe)
```
Esta etapa só baixa os arquivos. A importação no Consinco fica para depois.

## Rotina completa (recomendada): `baixar_view_completo.py`
Um login só, e para cada dia baixa os dois arquivos com **Op. de Cartões = TODAS**, cada um na sua pasta:

| Arquivo | Data usada | Pasta | Nome |
|---|---|---|---|
| Transações Sem POS | Período de Vendas | `..\SemPOS_Todas` | `SEMPOS_TODAS_DDMMAAAA.TXT` |
| Pagamento E Ajustes | Período de Pagamento | `..\PagamentosAjustes` | **nome original do View** (não pode mudar); índice `_arquivos_por_dia.csv` |

Em 16/12/2026 o Sem POS com TODAS foi comparado com o baixado por operadora (01 a 15/12): idêntico linha a linha
(`compara_sem_pos.py`). A operadora fica na coluna 5 de cada linha.

```
executar_view_completo.bat                                (ontem)
executar_view_completo.bat --data 01/12/2026 --ate 15/12/2026
executar_view_completo.bat --so-sem-pos | --so-pagamentos | --refazer
```
Relatórios: um em cada pasta e o log geral em `..\relatorios_view`.
Layout Pagamento E Ajustes: col. 2 B = pagamento / A = ajuste; col. 12 bruto (venda inteira nas parceladas),
col. 13 líquido (use este na baixa; nos ajustes vem só ele, pode ser + ou -), col. 14 taxa, col. 19 banco, col. 23 cód. ajuste.

## Servidor (Windows Server 2022) – tarefa agendada separada
Na pasta do servidor `D:\Scripts\BoaVista` (a mesma da "BoaVista Rotina Diaria", que já tem `.venv`, `ms-playwright` e `.env`):
1. Copie esta pasta para `D:\Scripts\BoaVista\sem_pos`.
2. PowerShell como administrador:
   ```
   cd D:\Scripts\BoaVista\sem_pos
   powershell -ExecutionPolicy Bypass -File .\agendar_view_completo.ps1 -Hora 09:00
   ```
   Confere/cria as pastas `SemPOS_Todas`, `PagamentosAjustes` (cada uma com `log`), `relatorios_view` e `relatorios` dentro de `D:\Scripts\BoaVista` e mostra a estrutura. Cria a tarefa **"BoaVista SemPOS Pagamentos"** (diária, usuário conectado ou não). Não altera a "BoaVista Rotina Diaria";
   recusa o mesmo horário dela.
3. Testar: `Start-ScheduledTask -TaskName 'BoaVista SemPOS Pagamentos'`
   Log: `D:\Scripts\BoaVista\relatorios\execucao_view_completo.log`
   Arquivos: `D:\Scripts\BoaVista\SemPOS_Todas` e `D:\Scripts\BoaVista\PagamentosAjustes`

Cada execução pega os últimos 3 dias até ontem (`--recuperar 3`) e pula o que já existe, então um dia com o servidor
desligado é recuperado no dia seguinte. Para baixar de novo um dia: `executar_view_servidor.bat --data 15/12/2026 --refazer`.

## Consultas e vínculo SODEXO

- `sql_consultas/S1..S11`: consultas **só leitura** usadas para mapear a importação CAP00064 e o caso SODEXO.
- `relatorio_sodexo_ajustados.py`: só leitura; PDF (com senha) + CSV de todas as SODEXO ajustadas (BV_BKP_SODEXO_VINC + situação atual). `--lote SDX_...` filtra; `--sem-senha` só uso interno.
- `sql_vinculo_sodexo/V1c_vincula_sodexo_desempate.sql` + prévia `sql_consultas/S17_previa_desempate_sodexo.sql`: SODEXO com 2+ títulos pela autorização mas só UM com mesma data e valor (lote SDXD_...). O automático (`sodexo_vinculo.py`) já usa esse desempate.
- `sql_vinculo_sodexo/`: V0 (backup), V1 (vincula + Salvar, **grava, só com autorização**), V2 (confere), V9 (desfaz linhas em P).
- Documentação: `../docs/Documentacao_SemPOS_Pagamentos_SODEXO.pdf`.

### SODEXO automático na importação (`sodexo_vinculo.py`)

Depois de importar cada arquivo Sem POS, `importa_view_consinco.py --executar` vincula sozinho as SODEXO
rejeitadas que têm **um único** título certo: mesma loja, código de autorização = NSU do View, mesma
data e valor com diferença de até R$ 0,05, título em aberto e não conciliado. É o mesmo que o V1 e que o
botão "Vincular Transação" da CAP00064, seguido do Salvar (`FIP_EXECUTARPROCESSO`). Backup em
`BV_BKP_SODEXO_VINC` (lote `SDX_AAAAMMDD_HHMMSS`; a tabela é criada se não existir).
Ficam rejeitadas e aparecem no aviso/relatório: ambíguas (2+ títulos), sem título em aberto (ex.: já
quitado à mão) e título com data/valor diferente. Desligar: `--sem-sodexo` ou `BV_SODEXO_AUTO=0` no `.env`.
Só vale para arquivo importado pelo script; para arquivo importado à mão use `V1_vincula_sodexo.sql`.

## Avisos e relatório completo (mesmas regras da rotina POS)

`aviso_view.py` usa o `notificar.py` da pasta de cima e as mesmas chaves do `.env`:

| Canal | O que recebe |
|---|---|
| Discord e Telegram | Resumo com valores **e** o PDF completo (com senha) |
| E-mail | Resumo **sem valores** (R$ ocultos) + PDF completo com a senha `EMAIL_PDF_SENHA` |

O PDF **nunca sai sem senha**: com `EMAIL_PDF_SENHA` vazia, nenhum canal recebe PDF.

- `baixar_view_completo.py` avisa ao fim de cada download (por dia: Sem POS e Pagamentos, linhas e valores). O PDF traz os relatórios das pastas.
- `importa_view_consinco.py` avisa ao fim de cada importação. O PDF (`relatorio_view_pdf.py`) traz o resumo por arquivo, as tabelas loja × situação e operadora × situação, os motivos de rejeição e **todas as linhas rejeitadas**. Com `--pdf-todas-linhas`, traz todas as linhas.
- `--sem-aviso` desliga os avisos. `baixar_view_completo.py --testar-aviso` manda uma mensagem de teste curta. Para testar o PDF COMPLETO sem importar nada: `importa_view_consinco.py --data 28/11/2026 --testar-aviso --so-sem-pos` (só leitura; usa arquivos que já estão no Consinco).
- Precisa de `notificar.py` e `relatorio_pdf.py` em `D:\Scripts\BoaVista` (já existem na rotina POS) e de reportlab, pypdf e cryptography na `.venv`.

## Decisões da reunião de 17/12/2026

- **Pagamento E Ajustes:** o arquivo fica com o **nome original do View**. Os antigos `PAGAJ_*.TXT` são ignorados; baixe de novo com `--so-pagamentos --refazer`. A importação continua **travada** até ser liberada (`--liberar-pagamentos`), e antes disso será validado um dia inteiro com a equipe.
- **Sem POS automático:** `executar_view_servidor.bat` baixa os arquivos e depois roda `importa_view_consinco.py --automatico --executar`, que importa de 27/11 a 30/11/2026 com defasagem D-7. Só entram os dias que ainda não foram importados e cuja **tesouraria está fechada**: turnos do PDV fechados e importados, caixa na tesouraria e todos os caixas acertados, em todas as lojas. No `.env`, `BV_SEMPOS_INICIO`, `BV_SEMPOS_ATE` e `BV_SEMPOS_DEFASAGEM` mudam a janela; deixar `BV_SEMPOS_ATE` vazio tira o limite. `BV_SEM_IMPORTACAO=1` desliga a importação na tarefa.
- **Avisos:** `VIEW_EMAIL_PARA` no `.env` define quem recebe os e-mails destes avisos (por exemplo, o administrativo). Vazio = `EMAIL_PARA`.
- **SODEXO:** `sql_vinculo_sodexo/V1_vincula_sodexo.sql` vincula as 430 vendas. Só deve ser rodado com o ok do responsável. `relatorio_sodexo_revisar.py` faz o PDF com senha das vendas com **dois títulos possíveis**, com todos os dados, e manda por e-mail para conferência manual.
- **Dias sem pagamento:** sábado, domingo e feriado nacional não têm arquivo de Pagamento E Ajustes. Esses dias não são consultados no View e aparecem como "sem pagamento (motivo)", sem contar como falta ou erro. Os feriados nacionais são calculados pelo script, incluindo a Sexta-feira Santa e o 20/11. Outras datas sem pagamento podem ser informadas em `BV_DIAS_SEM_PAGAMENTO=DD/MM/AAAA,...` no `.env`.
