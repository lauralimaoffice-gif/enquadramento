# -*- coding: utf-8 -*-
"""Consolida as extrações Claude (docs/dados_padronizados) e Codex (codex/), validando contra a planilha original.
Uso: python consolidar_validado.py <origem.xlsx> <claude.xlsx> <codex.xlsx> <saida.xlsx>
"""
import sys, re, datetime as dt, unicodedata
import numpy as np, pandas as pd, openpyxl
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.worksheet.table import Table, TableStyleInfo
from openpyxl.utils import get_column_letter

SRC, CL, CX, OUT = sys.argv[1:5]
src = openpyxl.load_workbook(SRC)
def s(v): return re.sub(r"[ \t\xa0]+", " ", str(v)).strip() if v is not None else ""
def norm(v): return unicodedata.normalize("NFKD", s(v).lower()).encode("ascii", "ignore").decode()

sheets = ["MONITORAMENTO","PARAMETROS","PONTOS","CAMPANHAS","LANCAMENTO_PADROES","PROTOCOLOS","PENDENCIAS_LAUDOS","LEGISLACAO","LOG_PADRONIZACAO","DICIONARIO"]
cl = {sh: pd.read_excel(CL, sh) for sh in sheets}
cx = {sh: pd.read_excel(CX, sh) for sh in sheets}
VAL = []   # divergências Claude × Codex e decisão
LOGN = []  # novas entradas de log
def val(aba, escopo, n, claude, codex, evidencia, decisao):
    VAL.append(dict(aba=aba, escopo=escopo, n_registros=n, versao_claude=claude, versao_codex=codex, evidencia_na_origem=evidencia, decisao_final=decisao))

# =============================================================== MONITORAMENTO
m = cl["MONITORAMENTO"].copy(); mx_ = cx["MONITORAMENTO"]
k = ["aba_origem", "celula_origem"]
j = m.merge(mx_, on=k, suffixes=("", "_cx"), validate="1:1")
assert len(j) == len(m) == len(mx_) == 4560
for c in ["valor_original", "status_resultado", "resultado_qualitativo", "cod_parametro", "cod_ponto"]:
    assert (j[c].fillna("").astype(str).str.strip() == j[c + "_cx"].fillna("").astype(str).str.strip()).all(), c
nws = int((j.valor_original.fillna("").astype(str) != j.valor_original_cx.fillna("").astype(str)).sum())
val("MONITORAMENTO", "espaços em valor_original", nws, "espaços extras removidos", "espaços da origem mantidos (ex.: ' ausentes ')",
    "Células como CLASSE 1!Q18 têm espaço antes/depois", "Claude (aparado) — o valor é o mesmo; espaço atrapalha filtros do painel")
assert np.allclose(j.valor_numerico.astype(float), j.valor_numerico_cx.astype(float), equal_nan=True)
assert (j.data_campanha == j.data_campanha_cx).all()
val("MONITORAMENTO", "valor_original, valor_numerico, data_campanha, status_resultado, resultado_qualitativo, cod_ponto, cod_parametro",
    4560, "idêntico", "idêntico", "40 células sorteadas conferidas contra a origem (verificador independente); 0 células perdidas ou duplicadas", "Sem divergência — mantido")

is_c1 = m.classe_enquadramento == "Classe 1"; is_c2 = ~is_c1
num = m.valor_numerico.notna()

# 1) Unidades: seguir a origem quando ela declara a unidade
m.loc[m.cod_parametro == "DQO", "unidade"] = "mg/L"
m.loc[m.cod_parametro == "FOSFATO", "unidade"] = "não informada"
val("MONITORAMENTO / PARAMETROS", "unidade de DQO", int((m.cod_parametro == "DQO").sum()), "mg/L O2", "mg/L",
    "CLASSE 1!F7 = 'mg/L'; CLASSE 2 sem unidade", "mg/L (como declarado na origem)")
val("MONITORAMENTO / PARAMETROS", "unidade de Fosfato", int((m.cod_parametro == "FOSFATO").sum()), "mg/L P (inferida)", "não informada",
    "CLASSE 1!Z7 = '-'; CLASSE 2!Y6 = 'μg/L'; sem limite aplicável", "não informada + alerta (unidade não é necessária para conformidade)")

# 2) Alertas de unidade (adotado da versão Codex) — mas a conformidade continua sendo avaliada em mg/L
UF = {("Classe 1", "SULFETO"): "Unidade da origem divergente (μg/L em CLASSE 1!Y7; o limite em Y6 está em mg/L S). Avaliado em mg/L — confirmar no laudo.",
      ("Classe 1", "ABS"): "Unidade não declarada na origem (CLASSE 1!AA7 = '-'). Avaliado em mg/L LAS — confirmar no laudo.",
      ("Classe 1", "FOSFATO"): "Unidade não declarada na origem (CLASSE 1!Z7 = '-'). Confirmar no laudo.",
      ("Classe 2", "NITRATO"): "Unidade da origem divergente (μg/L em CLASSE 2!V6; linha de unidades deslocada). Avaliado em mg/L N — confirmar no laudo.",
      ("Classe 2", "N_AMON"): "Unidade da origem divergente (μg/L em CLASSE 2!W6; linha de unidades deslocada). Avaliado em mg/L N — confirmar no laudo.",
      ("Classe 2", "SULFETO"): "Unidade da origem divergente (μg/L em CLASSE 2!X6). Confirmar no laudo.",
      ("Classe 2", "FOSFATO"): "Unidade da origem divergente (μg/L em CLASSE 2!Y6). Confirmar no laudo.",
      ("Classe 2", "ABS"): "Unidade da origem divergente (μg/L em CLASSE 2!Z6; linha de unidades deslocada). Avaliado em mg/L LAS — confirmar no laudo."}
def add_flag(mask, txt):
    cur = m.loc[mask, "flag_qualidade"].fillna("")
    m.loc[mask, "flag_qualidade"] = np.where(cur == "", txt, cur + "; " + txt)
nflag = 0
for (cls, cod), txt in UF.items():
    mk = (m.classe_enquadramento == cls) & (m.cod_parametro == cod) & num
    add_flag(mk, txt); nflag += int(mk.sum())
cx_unit = mx_.flag_qualidade.fillna("").str.contains("Unidade").sum()
val("MONITORAMENTO", "alertas de unidade (Sulfeto C1; ABS e Fosfato C1/C2; Nitrato, N amoniacal C2)", nflag,
    "sem alerta; avaliado em mg/L", f"{cx_unit} alertas; conformidade 'Não avaliável (dado suspeito)' e sem limite",
    "CLASSE 2!D6:Z6 está deslocada (ex.: 'UNT' sob OD em F6; 'mg Pt/L' sob Condutividade em Q6, cujo limite 75 é o de Cor). "
    "Valores (nitrato 0,1–2,3; N amon 0,5) têm a mesma ordem de grandeza da Classe 1, declarada em mg/L N. O limite de sulfeto na própria origem (CLASSE 1!Y6) está em mg/L S.",
    "Alerta da Codex mantido; conformidade avaliada em mg/L (versão Claude). Assim o painel não esconde excedências e a dúvida fica visível.")

# 3) Origem do limite aplicado por linha (transparência p/ o painel)
DN_ONLY = {("Classe 1", "ABS"), ("Classe 2", "ABS"), ("Classe 2", "NITRATO"), ("Classe 2", "N_AMON"), ("Classe 2", "SULFETO")}
def origem_lim(r):
    if r.conformidade in ("Sem limite aplicável",) or (pd.isna(r.limite_max) and pd.isna(r.limite_min) and r.cod_parametro not in ("N_AMON", "OLEOS_GRAXAS", "MAT_FLUT")):
        return ""
    if (r.classe_enquadramento, r.cod_parametro) in DN_ONLY: return "DN (não consta na planilha)"
    if r.classe_enquadramento == "Classe 2" and r.cod_parametro == "COR_VERD": return "Planilha (realinhado)"
    return "Planilha"
m["origem_limite"] = m.apply(origem_lim, axis=1)
nabs = int(((m.cod_parametro == "ABS") & num).sum())
val("MONITORAMENTO", "limite de ABS (surfactantes)", nabs, "0,5 mg/L LAS aplicado (DN)", "PARAMETROS com 0,5, mas MONITORAMENTO sem limite (inconsistência interna)",
    "CLASSE 1!AA5:AA6 = 'Sem parâmetro definido' / '-'", "Limite DN aplicado, com nova coluna origem_limite = 'DN (não consta na planilha)'; filtrável no painel")

# 4) Linha 39 da Classe 1 (deslocamento) e casos atípicos
r39 = (m.aba_origem == "CORPO RECEPTOR CLASSE 1") & m.celula_origem.str.fullmatch(r"[A-Z]+39")
m.loc[r39 & m.conformidade.isin(["Conforme", "Não conforme", "Não avaliável (sem pH)"]), "conformidade"] = "Não avaliável (dado suspeito)"
w1 = src["CORPO RECEPTOR CLASSE 1"]
val("MONITORAMENTO", "CLASSE 1 linha 39 (Jusante Barragens, 03/2021)", int(r39.sum()),
    "linha inteira 'Não avaliável (dado suspeito)'; X39 'sem pH'", "avaliada normalmente: pH 12,1 e OD/Mn 'Não conforme'",
    f"H39={w1['H39'].value} repete G39={w1['G39'].value} (OD); I39 pH={w1['I39'].value}; K39 SST={w1['K39'].value} tem cara de pH; L39 SDT={w1['L39'].value} (outras campanhas do ponto: 70–129)",
    "Linha inteira como dado suspeito (inclusive X39). Evita falsas não conformidades de pH no painel.")
y145 = (m.aba_origem == "CORPO RECEPTOR CLASSE 1") & (m.celula_origem == "Y145")
m.loc[y145, "conformidade"] = "Não avaliável (dado suspeito)"
add_flag(y145, "Valor atípico: único 0,5 na coluna de sulfeto (demais 0,002); se for μg/L seria conforme — conferir laudo")
val("MONITORAMENTO", "CLASSE 1!Y145 sulfeto = 0,5 (A-04, 03/2024)", 1, "Não conforme", "Não avaliável (dado suspeito)",
    "Coluna Y só tem 0,002 ou textos; 0,5 é o valor típico da coluna vizinha X (N amoniacal)", "Não avaliável (dado suspeito) + alerta")
aa93 = (m.aba_origem == "CORPO RECEPTOR CLASSE 1") & (m.celula_origem == "AA93")
add_flag(aa93, "Valor atípico: ABS 5,7 contra mediana 0,1 da coluna — conferir laudo")
val("MONITORAMENTO", "CLASSE 1!AA93 ABS = 5,7 (Jusante Barragens, 12/2022)", 1, "Não conforme", "Não avaliável (dado suspeito)",
    "Único valor > 0,3 na coluna AA (90 vezes 0,1)", "Mantido 'Não conforme' (o valor existe na origem) + alerta de valor atípico")

# 5) razão ao limite coerente com a conformidade final
m.loc[~m.conformidade.isin(["Conforme", "Não conforme"]), "razao_limite"] = np.nan

# 6) Pontos: curso d'água de P05
m.loc[m.cod_ponto == "P05", "curso_dagua"] = "Barragens B1, B1-Aux e B2"
val("MONITORAMENTO / PONTOS", "curso_dagua de P05", int((m.cod_ponto == "P05").sum()), "Jusante barragens B1/B1-Aux/B2", "Barragens B1, B1-Aux e B2",
    "Origem: 'Barrag. B1, B1-Aux e B2 - (Jus)' — 'jusante' é posição do ponto, não o curso d'água", "Codex no curso_dagua; nome do ponto padronizado mantido ('Jusante Barragens B1, B1-Aux e B2')")
val("MONITORAMENTO / PONTOS", "nome padronizado do ponto (P05, P06)", int(m.cod_ponto.isin(["P05", "P06"]).sum()),
    "Jusante Barragens B1, B1-Aux e B2 / Córrego Olaria Montante Direita", "texto da origem (abreviado)", "ponto_nome_origem guarda o texto literal",
    "Nome padronizado por extenso (Claude); texto original segue em ponto_nome_origem")
val("PONTOS", "curso_dagua de P09 (ASP10)", 1, "Não informado", "vazio", "Origem não informa", "'Não informado' (evita vazio no filtro do painel)")

cols = list(cl["MONITORAMENTO"].columns)
cols.insert(cols.index("conformidade"), "origem_limite")
m = m[cols]
for c in ["limite_min", "limite_max", "razao_limite", "valor_numerico"]:
    m[c] = m[c].astype(float)

# =============================================================== PARAMETROS
p = cl["PARAMETROS"].copy()
p.loc[p.cod_parametro == "DQO", "unidade"] = "mg/L"; p.loc[p.cod_parametro == "DQO", "obs_unidade"] = "Como declarado na origem (CLASSE 1!F7)"
p.loc[p.cod_parametro == "FOSFATO", "unidade"] = "não informada"
p.loc[p.cod_parametro == "SULFETO", "obs_unidade"] = "Origem indica μg/L (Y7, X6), mas o limite em Y6 está em mg/L S; avaliado em mg/L com alerta"
p.loc[p.cod_parametro == "ABS", "obs_unidade"] = "Origem: '-' (C1) e μg/L (C2, linha deslocada); avaliado em mg/L LAS com alerta"
p.loc[p.cod_parametro == "N_AMON", "origem_limite"] = "Planilha (C1); DN, não consta na planilha (C2)"
p.loc[p.cod_parametro == "NITRATO", "origem_limite"] = "Planilha (C1); DN, não consta na planilha (C2)"
p.loc[p.cod_parametro == "SULFETO", "origem_limite"] = "Planilha (C1); DN, não consta na planilha (C2)"
p.loc[p.cod_parametro == "ABS", "origem_limite"] = "DN, não consta na planilha"

# =============================================================== PONTOS / CAMPANHAS
pts = cl["PONTOS"].copy()
pts.loc[pts.cod_ponto == "P05", "curso_dagua"] = "Barragens B1, B1-Aux e B2"
camp = cl["CAMPANHAS"].copy()
nc = m[m.conformidade == "Não conforme"].groupby("data_campanha").size()
nm = m[m.status_resultado.str.startswith("Medido")].groupby("data_campanha").size()
camp["n_nao_conformes"] = camp.data_campanha.map(nc).fillna(0).astype(int)
camp["n_resultados_medidos"] = camp.data_campanha.map(nm).fillna(0).astype(int)
val("CAMPANHAS", "n_nao_conformes", 3, "28 / 21 / 18 (03/2021, 09/2022, 03/2024)", "32 / 20 / 17",
    "Consequência das decisões sobre linha 39, Y145 e AA93", "Recalculado a partir do MONITORAMENTO final")

# =============================================================== LANÇAMENTO
wl = src["LANÇAMENTO EFLUENTE "]
lan = cl["LANCAMENTO_PADROES"].copy()
lan = lan[lan.celula_origem != "B21"].copy()   # linha-título 'Fabricação de celulose Kraft' sem valores
for c in ("D22", "D23", "D24"):
    i = lan.celula_origem == c
    lan.loc[i, "subparametro"] = "Fabricação de celulose Kraft branqueada — " + lan.loc[i, "subparametro"].astype(str)
lan.loc[lan.parametro == "PH", "parametro"] = "pH"
val("LANCAMENTO_PADROES", "DQO celulose Kraft (D22:D24) e linha-título B21", 4, "subparâmetro sem 'Kraft'; linha B21 vazia",
    "'Fabricação de celulose Kraft branqueada — ...'; sem linha vazia", "LANÇAMENTO EFLUENTE!C21 é o título das linhas C22:C24", "Codex")
val("LANCAMENTO_PADROES", "rótulo da eficiência (D17, D18, D26, D27, D36, D39)", 6,
    "'Eficiência mínima / Média anual'; subparâmetro 'Eficiência de redução da DBO/DQO — ...'", "'Mínimo / Média anual'; 'Eficiência de redução — ...'",
    "Cabeçalhos D16/D25/D35/D38 = 'Mínimo' / 'Média anual' sob 'Eficiência de redução da DBO/DQO'", "Claude (explicita que é eficiência e de qual parâmetro)")
val("LANCAMENTO_PADROES", "unidade '-' (D9, D11, D30, D41)", 4, "vazio", "'-'", "Origem H = '-'", "vazio (adimensional)")

# =============================================================== PROTOCOLOS / PENDÊNCIAS
prot = cl["PROTOCOLOS"].copy(); pend = cl["PENDENCIAS_LAUDOS"].copy()
val("PROTOCOLOS", "documento C28", 1, "quebra de linha trocada por espaço", "quebra de linha mantida", "PROTOCOLOS!C28 tem quebra de linha", "Claude (texto em uma linha para o painel)")
val("PROTOCOLOS", "tempestividade 2024 (18 protocolos)", 18, "Intempestivo (recalculado)", "Intempestivo (recalculado)",
    "Entrega 10/03/2025 > vencimento 14/02/2025, mas G = 'TEMPESTIVO'", "Sem divergência entre as versões; inconsistência é da origem — confirmar a data de vencimento")

# =============================================================== LEGISLAÇÃO (refeita da origem, linha a linha)
wr = src["RESUMO"]
merged = {}
for rg in wr.merged_cells.ranges:
    for r in range(rg.min_row, rg.max_row + 1):
        for c in range(rg.min_col, rg.max_col + 1):
            merged[(r, c)] = (rg.min_row, rg.min_col)
def mv(r, col):
    c = openpyxl.utils.column_index_from_string(col)
    rr, cc = merged.get((r, c), (r, c))
    return s(wr.cell(rr, cc).value)
def own(r, col):  # valor só se a célula é âncora (evita repetir textos mesclados)
    c = openpyxl.utils.column_index_from_string(col)
    return s(wr.cell(r, c).value) if merged.get((r, c), (r, c)) == (r, c) else ""
def bloco(r, label_col, cols, hdr_row):
    txt = own(r, label_col)
    partes = [f"{mv(hdr_row, c)} — {own(r, c)}" for c in cols if own(r, c)]
    return "\n".join([t for t in [txt] + partes if t])
LEG = []
for r in range(3, wr.max_row + 1):
    matriz = 7 <= r <= 17   # Art. 4: usos × classes (cabeçalho na linha 6)
    if matriz:
        t1, t2, t3 = bloco(r, "D", "EFGHI", 6), bloco(r, "M", "NOPQR", 6), bloco(r, "T", "UVWXY", 6)
    else:
        t1 = " | ".join(x for x in (own(r, c) for c in "DEFGHI") if x)
        t2 = " | ".join(x for x in (own(r, c) for c in "MNOPQR") if x)
        t3 = " | ".join(x for x in (own(r, c) for c in "TUVWXY") if x)
    a1, a2 = mv(r, "C"), mv(r, "L")
    if not (t1 or t2 or t3): continue
    cap = lambda v: v if norm(v).startswith("cap") else ""   # B3:C3 e K3:L3 são 'Art. 1' mesclado, não capítulo
    LEG.append(dict(dn01_capitulo=cap(mv(r, "B")), dn01_artigo=a1, dn01_texto=t1, dn08_capitulo=cap(mv(r, "K")), dn08_artigo=a2, dn08_texto=t2,
                    comparativo=t3, linha_origem=r, texto_identico="Sim" if norm(t1) == norm(t2) and t1 else ("Não" if (t1 or t2) else "")))
leg = pd.DataFrame(LEG)
val("LEGISLACAO", "granularidade e matriz do Art. 4", len(leg), f"{len(cl['LEGISLACAO'])} linhas; artigos agrupados; matriz de classes achatada com ' | '",
    f"{len(cx['LEGISLACAO'])} linhas; uma por linha da origem; matriz como 'Classe — valor'; capítulo vazio fora da 1ª linha",
    "RESUMO: capítulos e artigos são células mescladas (ex.: B5:B17, C6:C17); Art. 4 é matriz usos × classes (cabeçalho linha 6)",
    "Refeita da origem: uma linha por linha da origem (como a Codex), capítulo/artigo propagados só dentro das mesclas, matriz 'Classe — valor'")

# =============================================================== LOG
log_cl = cl["LOG_PADRONIZACAO"].copy()
for v in VAL:
    if v["decisao_final"].startswith("Sem divergência"): continue
    LOGN.append(dict(aba_origem=v["aba"], celula_origem=v["escopo"], tipo_ocorrencia="Validação Claude × Codex", descricao=v["evidencia_na_origem"], acao_tomada=v["decisao_final"]))
log = pd.concat([log_cl, pd.DataFrame(LOGN)], ignore_index=True)

# =============================================================== DICIONÁRIO
dic = cl["DICIONARIO"].copy()
dic = pd.concat([dic, pd.DataFrame([
    dict(aba="MONITORAMENTO", campo="origem_limite", tipo="lista", descricao="Planilha · Planilha (realinhado) · DN (não consta na planilha) · vazio (sem limite)", exemplo="Planilha"),
    dict(aba="LEGISLACAO", campo="linha_origem", tipo="inteiro", descricao="Linha da aba RESUMO de onde veio o registro", exemplo="6"),
    dict(aba="VALIDACAO", campo="decisao_final", tipo="texto", descricao="Como a divergência entre as extrações foi resolvida, com base na origem", exemplo="Codex"),
])], ignore_index=True)

# =============================================================== escrita
ARIAL = "Arial"; HFILL = PatternFill("solid", fgColor="1F4E5A"); HFONT = Font(name=ARIAL, bold=True, color="FFFFFF", size=10); BFONT = Font(name=ARIAL, size=10)
wbo = openpyxl.Workbook(); wbo.remove(wbo.active)
def put(name, df, tname, datecols=(), widths=None, wrap=()):
    ws = wbo.create_sheet(name); cols = list(df.columns); ws.append(cols)
    for c in ws[1]: c.fill = HFILL; c.font = HFONT; c.alignment = Alignment(vertical="center", wrap_text=True)
    for row in df.itertuples(index=False):
        ws.append([None if (isinstance(v, float) and np.isnan(v)) or v is pd.NaT else (v.to_pydatetime() if isinstance(v, pd.Timestamp) else v) for v in row])
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.font = BFONT; h = cols[c.column - 1]
            if h in datecols: c.number_format = "dd/mm/yyyy"
            if h in wrap: c.alignment = Alignment(wrap_text=True, vertical="top")
    for i, col in enumerate(cols, 1):
        L = max([len(col)] + [len(s(v)) for v in df[col].head(300)])
        ws.column_dimensions[get_column_letter(i)].width = (widths or {}).get(col, min(max(10, L + 2), 60))
    ws.freeze_panes = "A2"
    t = Table(displayName=tname, ref=f"A1:{get_column_letter(len(cols))}{max(2, len(df) + 1)}")
    t.tableStyleInfo = TableStyleInfo(name="TableStyleLight9", showRowStripes=True); ws.add_table(t)

leia = [
 ("Arquivo", "Base CONSOLIDADA E VALIDADA — monitoramento de corpo receptor e padrões de lançamento"),
 ("Como foi feita", "Duas extrações independentes (Claude: docs/dados_padronizados; Codex: codex/) comparadas célula a célula pela chave aba_origem + celula_origem. "
                    "Cada divergência foi decidida conferindo a planilha original. A aba VALIDACAO lista todas, com a evidência e a decisão."),
 ("Origem", "Planilha_Efluente Líquido_e_lançamento.xlsx"),
 ("Gerado em", dt.date.today().strftime("%d/%m/%Y")),
 ("Formato", "Tabelas Excel nomeadas (tbl_*). MONITORAMENTO: 1 linha = 1 parâmetro × 1 ponto × 1 campanha (4.560 linhas, 19 campanhas, 10 pontos)."),
 ("Chaves", "MONITORAMENTO.cod_ponto → PONTOS · cod_parametro → PARAMETROS · data_campanha → CAMPANHAS"),
 ("Regras", "Datas 2025-MM-AA corrigidas para 20AA-MM-01. Textos de ausência unificados em status_resultado. Conformidade contra o limite da classe; N amoniacal pelo pH da mesma amostra. "
            "valor_original e celula_origem preservam o dado bruto."),
 ("Limites", "origem_limite indica se o limite veio da planilha ou da DN (quando a planilha não traz). Filtre 'DN (não consta na planilha)' para ver só o que a planilha define. "
             "Padrões de lançamento lançados na tabela de classe (DQO 180, Mn dissolvido 1) não foram aplicados ao corpo receptor."),
 ("Alertas", "flag_qualidade marca unidade divergente/não declarada na origem, valores atípicos e a linha 39 da Classe 1 (deslocada). Linhas 'Não avaliável (dado suspeito)' ficam fora da contagem de não conformidades."),
 ("Sem registro", "369 células vazias dentro dos blocos de campanha (sobretudo Vazão e Mn dissolvido) entram como 'Sem registro' para medir cobertura. Filtre para contar só resultados."),
 ("Atenção", "Valores repetidos (DBO 2, DQO 4,8, N amoniacal 0,5, ABS 0,1, fosfato 0,02) parecem limites de quantificação sem '<'. Confirmar nos laudos."),
 ("Encaminhamentos da origem", "LAVRAR AUTOS PELAS AUSÊNCIAS DESTES RELATÓRIOS · Solicitar justificativa para a ausência de acreditação do laboratório responsável pelas análises de ruídos e qualidade do ar."),
]
ws = wbo.create_sheet("LEIA-ME"); ws.column_dimensions["A"].width = 26; ws.column_dimensions["B"].width = 120
for i, (a, b) in enumerate(leia, 1):
    ws.cell(i, 1, a).font = Font(name=ARIAL, bold=True, size=10); ws.cell(i, 1).alignment = Alignment(vertical="top")
    c = ws.cell(i, 2, b); c.font = BFONT; c.alignment = Alignment(wrap_text=True, vertical="top")
put("VALIDACAO", pd.DataFrame(VAL), "tbl_validacao", widths={"escopo": 40, "versao_claude": 40, "versao_codex": 40, "evidencia_na_origem": 70, "decisao_final": 60},
    wrap=("escopo", "versao_claude", "versao_codex", "evidencia_na_origem", "decisao_final"))
put("MONITORAMENTO", m, "tbl_monitoramento", datecols=("data_campanha",))
put("PARAMETROS", p, "tbl_parametros", widths={"obs_limite": 70, "obs_unidade": 50})
put("PONTOS", pts, "tbl_pontos")
put("CAMPANHAS", camp, "tbl_campanhas", datecols=("data_campanha",))
put("LANCAMENTO_PADROES", lan, "tbl_lancamento")
put("PROTOCOLOS", prot, "tbl_protocolos", datecols=("data_entrega", "data_vencimento"), widths={"documento": 60})
put("PENDENCIAS_LAUDOS", pend, "tbl_pendencias")
put("LEGISLACAO", leg, "tbl_legislacao", widths={"dn01_texto": 70, "dn08_texto": 70, "comparativo": 70}, wrap=("dn01_texto", "dn08_texto", "comparativo"))
put("LOG_PADRONIZACAO", log, "tbl_log", widths={"descricao": 80, "acao_tomada": 60})
put("DICIONARIO", dic, "tbl_dicionario", widths={"descricao": 80})
wbo.save(OUT)

from collections import Counter
print("OUT", OUT); print("VAL", len(VAL), "| unit flags", nflag, "| codex unit flags", cx_unit)
print(Counter(m.conformidade)); print(Counter(m.origem_limite)); print("LEG", len(leg), "LAN", len(lan))
