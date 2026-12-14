-- Tabelas de backup da rotina diaria (as mesmas criadas em 14/12/2026 pelo G1 e pelo H1).
-- Rodar UMA vez, como CONSINCO, no PL/SQL Developer. Se ja existirem, o erro ORA-00955 e normal.
CREATE TABLE bv_bkp_pos AS
  SELECT CAST(NULL AS VARCHAR2(30)) bkp_lote, SYSDATE bkp_data, p.* FROM fi_tsncartaotranspos p WHERE 1 = 0;
CREATE TABLE bv_bkp_cx AS
  SELECT CAST(NULL AS VARCHAR2(30)) bkp_lote, SYSDATE bkp_data, a.* FROM fi_tsmovtoopedetalhe a WHERE 1 = 0;
CREATE TABLE bv_bkp_conc (bkp_lote VARCHAR2(30), bkp_data DATE, seqdetalhe NUMBER,
  conciliado VARCHAR2(1), origem VARCHAR2(1), usualteracao VARCHAR2(30), dtaalteracao DATE);
CREATE INDEX bv_bkp_conc_ix ON bv_bkp_conc (bkp_lote, seqdetalhe);
