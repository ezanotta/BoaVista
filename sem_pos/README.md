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
| Pagamento E Ajustes | Período de Pagamento | `..\PagamentosAjustes` | `PAGAJ_DDMMAAAA.TXT` |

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
- `sql_vinculo_sodexo/`: V0 (backup), V1 (vincula + Salvar, **grava, só com autorização**), V2 (confere), V9 (desfaz linhas em P).
- Documentação: `../docs/Documentacao_SemPOS_Pagamentos_SODEXO.pdf`.
