# -*- coding: utf-8 -*-
"""Extrai e padroniza Planilha_Efluente Líquido_e_lançamento.xlsx em formato tidy."""
import sys, re, datetime as dt, unicodedata
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.worksheet.table import Table, TableStyleInfo
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

SRC, OUTDIR = sys.argv[1], sys.argv[2]
wb = openpyxl.load_workbook(SRC)
LOG = []  # (aba, celula, tipo, descricao, acao)

def log(aba, cel, tipo, desc, acao):
    LOG.append(dict(aba_origem=aba, celula_origem=cel, tipo_ocorrencia=tipo, descricao=desc, acao_tomada=acao))

def s(v):
    return re.sub(r"\s+", " ", str(v).replace("\xa0", " ")).strip() if v is not None else ""

def norm(v):
    return unicodedata.normalize("NFKD", s(v).lower()).encode("ascii", "ignore").decode()

# ---------------------------------------------------------------- parâmetros
# cod, nome, grupo, unidade, unidade_origem_obs, tipo_limite, lim_c1_min, lim_c1_max, lim_c2_min, lim_c2_max, origem_limite, obs
P = [
 ("COLI_TERM","Coliformes termotolerantes","Microbiológico","NMP/100 mL","Unidade não informada na planilha; inferida (padrão DN)","max",None,200,None,1000,"Planilha (DN 01/2008 e DN 08/2022)","Classe 1: recreação de contato primário segue CONAMA 274/2000; demais usos 1.000/100 mL (nota da planilha)."),
 ("OLEOS_GRAXAS","Óleos e graxas (vegetal e mineral)","Físico-químico","mg/L","Planilha: '-'","qualitativo",None,None,None,None,"Planilha","Limite 'virtualmente ausentes'. Resultado qualitativo Ausente/Presente avaliado; numérico sem limite numérico."),
 ("DBO","DBO 5,20","Orgânico/Oxigênio","mg/L O2","","max",None,3,None,5,"Planilha",""),
 ("DQO","DQO","Orgânico/Oxigênio","mg/L O2","Planilha: mg/L","sem_limite",None,None,None,None,"—","Planilha (Classe 1) traz 180 mg/L, que é padrão de LANÇAMENTO, não de classe de corpo receptor. Não aplicado na conformidade."),
 ("OD","Oxigênio dissolvido","Orgânico/Oxigênio","mg/L O2","","min",6,None,5,None,"Planilha","Valor mínimo (não inferior a)."),
 ("TURBIDEZ","Turbidez","Físico-químico","UNT","","max",None,40,None,100,"Planilha",""),
 ("PH","pH","Físico-químico","-","","faixa",6,9,6,9,"Planilha","Faixa 6 a 9. Na aba Classe 2 da origem, 6 e 9 estavam lançados como 'DN 01' e 'DN 08'; interpretado como mín./máx."),
 ("SST","Sólidos em suspensão totais","Sólidos","mg/L","","max",None,50,None,100,"Planilha",""),
 ("SDT","Sólidos dissolvidos totais","Sólidos","mg/L","","max",None,500,None,500,"Planilha",""),
 ("SOL_SED","Sólidos sedimentáveis","Sólidos","mL/L","Unidade não informada; inferida","sem_limite",None,None,None,None,"—","Sem padrão definido para corpo receptor."),
 ("COR_VERD","Cor verdadeira","Físico-químico","mg Pt/L","","max",None,None,None,75,"Planilha (realinhado)","Classe 1: nível de cor natural (não numérico). Classe 2: 75 mg Pt/L — na origem estava deslocado para a coluna Condutividade."),
 ("VAZAO","Vazão","Hidrológico","não informada","Sem unidade na origem","sem_limite",None,None,None,None,"—","Sem dados preenchidos na origem."),
 ("TEMP","Temperatura","Físico-químico","°C","Unidade não informada; inferida","sem_limite",None,None,None,None,"—",""),
 ("MAT_FLUT","Materiais flutuantes","Físico-químico","qualitativo","","qualitativo",None,None,None,None,"Planilha","Limite 'virtualmente ausentes'."),
 ("CONDUT","Condutividade elétrica","Físico-químico","µS/cm","Planilha Classe 2 indicava 'mg Pt/L' (deslocado)","sem_limite",None,None,None,None,"—","Sem padrão definido. O valor 75 da Classe 2 pertence à Cor verdadeira."),
 ("FE_DISS","Ferro dissolvido","Inorgânico","mg/L Fe","","max",None,0.3,None,0.3,"Planilha",""),
 ("MN_DISS","Manganês dissolvido","Inorgânico","mg/L Mn","","sem_limite",None,None,None,None,"—","Planilha (Classe 1) traz 1 mg/L, que é padrão de LANÇAMENTO. Para classe vale Manganês total."),
 ("MN_TOT","Manganês total","Inorgânico","mg/L Mn","","max",None,0.1,None,0.1,"Planilha",""),
 ("FENOIS","Fenóis totais (4-aminoantipirina)","Orgânico","mg/L C6H5OH","","max",None,0.003,None,0.003,"Planilha",""),
 ("NITRATO","Nitrato","Nutriente","mg/L N","Planilha Classe 2 indicava μg/L (valores compatíveis com mg/L)","max",None,10,None,10,"Planilha (C1); DN completado (C2)","Limite da Classe 2 ausente na origem; aplicado 10 mg/L N conforme DN."),
 ("N_AMON","Nitrogênio amoniacal total","Nutriente","mg/L N","Planilha Classe 2 indicava μg/L (valores compatíveis com mg/L)","ph_dependente",None,None,None,None,"Planilha (C1); DN completado (C2)","3,7 (pH≤7,5); 2,0 (7,5<pH≤8,0); 1,0 (8,0<pH≤8,5); 0,5 (pH>8,5) mg/L N. Calculado com o pH da mesma amostra."),
 ("SULFETO","Sulfeto (H2S não dissociado)","Inorgânico","mg/L S","Planilha indicava μg/L","max",None,0.002,None,0.002,"Planilha (C1); DN completado (C2)",""),
 ("FOSFATO","Fosfato","Nutriente","mg/L P","Unidade inferida; origem indicava μg/L ou '-'","sem_limite",None,None,None,None,"—","DN fixa limite para Fósforo total, não para fosfato. Não aplicado."),
 ("ABS","Surfactantes aniônicos (ABS)","Orgânico","mg/L LAS","Origem: '-' ou μg/L","max",None,0.5,None,0.5,"DN completado","Planilha marcava 'sem parâmetro definido'; aplicado 0,5 mg/L LAS conforme DN 01/2008 e 08/2022."),
]
PCOLS = ["cod_parametro","parametro","grupo","unidade","obs_unidade","tipo_limite","lim_classe1_min","lim_classe1_max","lim_classe2_min","lim_classe2_max","origem_limite","obs_limite"]
PAR = {p[0]: dict(zip(PCOLS, p)) for p in P}

COLMAP = {
 "CORPO RECEPTOR CLASSE 1": dict(C="COLI_TERM",D="OLEOS_GRAXAS",E="DBO",F="DQO",G="OD",H="TURBIDEZ",I="PH",K="SST",L="SDT",M="SOL_SED",N="COR_VERD",O="VAZAO",P="TEMP",Q="MAT_FLUT",R="CONDUT",S="FE_DISS",T="MN_DISS",U="MN_TOT",V="FENOIS",W="NITRATO",X="N_AMON",Y="SULFETO",Z="FOSFATO",AA="ABS"),
 "CORPO RECEPTOR CLASSE 2": dict(C="COLI_TERM",D="OLEOS_GRAXAS",E="DBO",F="OD",G="TURBIDEZ",H="DQO",I="PH",J="SST",K="SDT",L="SOL_SED",M="COR_VERD",N="VAZAO",O="TEMP",P="MAT_FLUT",Q="CONDUT",R="FE_DISS",S="MN_DISS",T="MN_TOT",U="FENOIS",V="NITRATO",W="N_AMON",X="SULFETO",Y="FOSFATO",Z="ABS"),
}
# conferência: cabeçalho da origem precisa bater com o parâmetro mapeado
HDR_KEY = {"COLI_TERM":"coliformes","OLEOS_GRAXAS":"oleos","DBO":"dbo","DQO":"dqo","OD":"od","TURBIDEZ":"turbidez","PH":"ph","SST":"suspensao","SDT":"dissolvidos totais","SOL_SED":"sediment","COR_VERD":"cor","VAZAO":"vazao","TEMP":"temperatura","MAT_FLUT":"flutuantes","CONDUT":"condutividade","FE_DISS":"ferro","MN_DISS":"manganes dissolvido","MN_TOT":"manganes total","FENOIS":"fenois","NITRATO":"nitrato","N_AMON":"amoniacal","SULFETO":"sulfeto","FOSFATO":"fosfato","ABS":"sulfactantes"}

PONTOS = {
 "corrego grande montante": ("P01","Córrego Grande Montante","Córrego Grande"),
 "a-05": ("P02","A-05","Afluente Córrego Grande 02"),
 "a-04": ("P03","A-04","Afluente Córrego Grande 01"),
 "a-08": ("P04","A-08","Córrego Grande"),
 "barrag. b1, b1-aux e b2 - (jus)": ("P05","Jusante Barragens B1, B1-Aux e B2","Jusante barragens B1/B1-Aux/B2"),
 "corrego olaria (mon-direita)": ("P06","Córrego Olaria Montante Direita","Córrego Olaria"),
 "corrego acoita cavalo": ("P07","Córrego Açoita Cavalo","Córrego Açoita Cavalo"),
 "montante agua mineral igarape": ("P08","Montante Água Mineral Igarapé","Água Mineral Igarapé"),
 "asp10": ("P09","ASP10","Não informado"),
 "barragem queias": ("P10","Barragem Quéias","Barragem Quéias"),
}
def ponto(nome):
    k = norm(nome)
    k = re.sub(r"\s*\(.*afluente.*\)|\s*\(corrego grande\)$", "", k).strip()
    if k not in PONTOS:
        raise ValueError(f"Ponto não mapeado: {nome!r}")
    return PONTOS[k]

STATUS = [
 (r"^n[aã]o monitor", "Não monitorado"),
 (r"^nao apresentou", "Laudo não apresentado"),
 (r"^ponto seco", "Ponto seco"),
 (r"sem vazao", "Sem vazão (coleta não realizada)"),
 (r"^nao encontrado", "Não encontrado nos protocolos"),
]
QUALI = {"ausente":"Ausente","ausentes":"Ausente","presente":"Presente","presentes":"Presente","virtualmente ausentes":"Ausente"}

def fix_campanha(d, aba, cel):
    """Datas a partir de 2021-09 foram gravadas como 2025-MM-AA (AA = ano). Corrige."""
    if not isinstance(d, dt.datetime):
        raise ValueError(f"Data inválida {aba}!{cel}: {d!r}")
    if d.year == 2025 and d.day in (21, 22, 23, 24):
        nd = dt.date(2000 + d.day, d.month, 1)
        log(aba, cel, "Data corrompida", f"Data gravada como {d:%d/%m/%Y} (dia = ano da campanha)", f"Corrigida para {nd:%m/%Y}")
        return nd
    return dt.date(d.year, d.month, 1)

def norma(d):
    return "DN COPAM/CERH 08/2022" if d >= dt.date(2022, 12, 1) else "DN COPAM/CERH 01/2008"

def limite_namon(ph):
    if ph is None: return None
    return 3.7 if ph <= 7.5 else 2.0 if ph <= 8.0 else 1.0 if ph <= 8.5 else 0.5

def parse_valor(v, aba, cel, cod):
    """-> (valor_original_txt, valor_num, valor_quali, status, flag)"""
    if v is None or s(v) == "":
        return ("", None, "", "Sem registro", "")
    if isinstance(v, dt.datetime):
        log(aba, cel, "Valor corrompido", f"Resultado de {cod} convertido em data pelo Excel ({v:%d/%m/%Y})", "Valor numérico anulado; status 'Revisar no laudo'")
        return (v.strftime("%d/%m/%Y"), None, "", "Revisar no laudo", "Valor convertido em data pelo Excel")
    if isinstance(v, (int, float)):
        return (s(v), float(v), "", "Medido", "")
    t = s(v); n = norm(t)
    for pat, st in STATUS:
        if re.search(pat, n):
            return (t, None, "", st, "")
    if n in QUALI:
        return (t, None, QUALI[n], "Medido (qualitativo)", "")
    try:
        return (t, float(t.replace(",", ".")), "", "Medido", "")
    except ValueError:
        log(aba, cel, "Texto não reconhecido", f"{t!r}", "Status 'Revisar no laudo'")
        return (t, None, "", "Revisar no laudo", "Texto não reconhecido")

PLAUS = {"PH": (2, 12), "OD": (0, 15), "TEMP": (5, 35)}

def conformidade(cod, classe, num, quali, status, ph):
    p = PAR[cod]; tl = p["tipo_limite"]
    mn = p[f"lim_classe{classe}_min"]; mx = p[f"lim_classe{classe}_max"]
    if not status.startswith("Medido"):
        return (mn, mx, "Não avaliável")
    if tl == "qualitativo":
        if quali: return (None, None, "Conforme" if quali == "Ausente" else "Não conforme")
        return (None, None, "Sem limite numérico")
    if tl == "sem_limite" or (mn is None and mx is None and tl != "ph_dependente"):
        return (mn, mx, "Sem limite aplicável")
    if num is None:
        return (mn, mx, "Não avaliável")
    if tl == "ph_dependente":
        mx = limite_namon(ph)
        if mx is None: return (None, None, "Não avaliável (sem pH)")
    if mx is not None and num > mx: return (mn, mx, "Não conforme")
    if mn is not None and num < mn: return (mn, mx, "Não conforme")
    return (mn, mx, "Conforme")

# ---------------------------------------------------------------- monitoramento
FATO = []
def extrair(aba, classe, r0, r1):
    ws = wb[aba]; cmap = COLMAP[aba]
    hdr_row = 4 if classe == 1 else 3
    for col, cod in cmap.items():
        h = norm(ws[f"{col}{hdr_row}"].value)
        assert HDR_KEY[cod] in h, f"{aba} {col}{hdr_row}: cabeçalho {h!r} ≠ {cod}"
    data_atual = None; ponto_atual = None
    for r in range(r0, r1 + 1):
        a = ws.cell(r, 1).value; b = ws.cell(r, 2).value
        if a is not None:
            data_atual = fix_campanha(a, aba, f"A{r}")
        if b not in (None, ""):
            ponto_atual = b
        if data_atual is None or ponto_atual is None:
            continue
        cod_p, nome_p, curso = ponto(ponto_atual)
        if classe == 1 and norm(ponto_atual) != norm(nome_p) and "(" in s(ponto_atual):
            pass
        brutos = {cod: parse_valor(ws[f"{col}{r}"].value, aba, f"{col}{r}", cod) for col, cod in cmap.items()}
        if all(v[3] == "Sem registro" for v in brutos.values()):
            continue
        ph = brutos["PH"][1]
        flags_linha = []
        if ph is not None and not (PLAUS["PH"][0] <= ph <= PLAUS["PH"][1]):
            flags_linha.append(f"pH {ph} implausível — possível deslocamento de colunas na linha {r}")
            log(aba, f"linha {r}", "Possível deslocamento", f"pH={ph}; valores da linha parecem deslocados uma coluna", "Mantidos como na origem; marcados com flag")
            ph_eval = None
        else:
            ph_eval = ph
        for col, cod in cmap.items():
            orig, num, quali, st, flag = brutos[cod]
            flags = [flag] if flag else []
            flags += flags_linha
            if cod in PLAUS and num is not None and not (PLAUS[cod][0] <= num <= PLAUS[cod][1]):
                flags.append(f"{cod} fora da faixa plausível")
            if cod == "COLI_TERM" and num is not None and num >= 1e8:
                flags.append("Valor atípico (≥1E8) — conferir laudo")
                log(aba, f"{col}{r}", "Valor atípico", f"Coliformes = {num:,.0f}", "Mantido; marcado com flag")
            mn, mx, conf = conformidade(cod, classe, num, quali, st, ph_eval)
            if flags_linha and conf in ("Conforme", "Não conforme"):
                conf = "Não avaliável (dado suspeito)"
            FATO.append(dict(
                classe_enquadramento=f"Classe {classe}", cod_ponto=cod_p, ponto=nome_p, ponto_nome_origem=s(ponto_atual),
                curso_dagua=curso, data_campanha=data_atual, ano=data_atual.year, mes=data_atual.month,
                trimestre=f"{data_atual.year}-T{(data_atual.month-1)//3+1}", norma_vigente=norma(data_atual),
                cod_parametro=cod, parametro=PAR[cod]["parametro"], grupo_parametro=PAR[cod]["grupo"], unidade=PAR[cod]["unidade"],
                valor_original=orig, valor_numerico=num, resultado_qualitativo=quali, status_resultado=st,
                limite_min=mn, limite_max=mx, conformidade=conf,
                razao_limite=(round(num / mx, 4) if (num is not None and mx and conf in ("Conforme", "Não conforme")) else None),
                flag_qualidade="; ".join(flags), aba_origem=aba.strip(), celula_origem=f"{col}{r}",
            ))

extrair("CORPO RECEPTOR CLASSE 1", 1, 8, 178)
extrair("CORPO RECEPTOR CLASSE 2", 2, 7, 25)
ws2 = wb["CORPO RECEPTOR CLASSE 2"]
for c in ws2[26]:
    if c.value not in (None, ""):
        log("CORPO RECEPTOR CLASSE 2", c.coordinate, "Célula solta", f"{s(c.value)!r} fora do bloco de dados", "Ignorada")
ws1 = wb["CORPO RECEPTOR CLASSE 1"]
for r in range(8, 179):
    j = ws1[f"J{r}"].value
    if j not in (None, ""):
        log("CORPO RECEPTOR CLASSE 1", f"J{r}", "Coluna 'pH mínimo'", f"{s(j)!r}", "Coluna J é limite (pH mínimo), não resultado; ignorada")
for c in ("AB8", "AC8", "AD8"):
    log("CORPO RECEPTOR CLASSE 1", c, "Nota de rodapé", s(ws1[c].value)[:120], "Movida para PARAMETROS.obs_limite / LEIA-ME")
log("planilha antiga classe 2", "A1:X36", "Aba obsoleta", "Versão anterior da Classe 2 (3 campanhas, Barragem Quéias), duplicada na aba atual", "Não extraída")

# ---------------------------------------------------------------- campanhas / pontos
camp = sorted({f["data_campanha"] for f in FATO})
CAMP = []
for d in camp:
    sub = [f for f in FATO if f["data_campanha"] == d]
    med = [f for f in sub if f["status_resultado"].startswith("Medido")]
    CAMP.append(dict(data_campanha=d, ano=d.year, mes=d.month, trimestre=f"{d.year}-T{(d.month-1)//3+1}", rotulo=d.strftime("%m/%Y"),
                     norma_vigente=norma(d), n_pontos=len({f["cod_ponto"] for f in sub}), n_resultados_medidos=len(med),
                     n_nao_conformes=sum(f["conformidade"] == "Não conforme" for f in sub)))
PTS = []
for k, (cod, nome, curso) in PONTOS.items():
    sub = [f for f in FATO if f["cod_ponto"] == cod]
    PTS.append(dict(cod_ponto=cod, ponto=nome, curso_dagua=curso,
                    classe_enquadramento=sub[0]["classe_enquadramento"] if sub else "",
                    nomes_na_origem="; ".join(sorted({f["ponto_nome_origem"] for f in sub})),
                    latitude=None, longitude=None, n_campanhas=len({f["data_campanha"] for f in sub})))

# ---------------------------------------------------------------- lançamento (padrões de efluente)
wl = wb["LANÇAMENTO EFLUENTE "]
LANC = []
cat = tipo = par = modo = None; hdr_sub = ""
for r in range(4, 45):
    A, B, C = (wl[f"{x}{r}"].value for x in "ABC")
    D, E, F, G, H = (wl[f"{x}{r}"].value for x in "DEFGH")
    if A: tipo = s(A)
    cat = "Sistema de tratamento de esgotos sanitários" if r >= 29 else "Efluentes em geral"
    if B: par = s(B); modo = None; hdr_sub = ""
    sub = s(C)
    vals = [s(x) for x in (D, E, F, G)]
    if all(v in ("", "-") for v in vals) and not sub: continue
    if norm(D).startswith("maximo") or norm(D).startswith("minimo"):
        # linha de cabeçalho: vale para as linhas seguintes do mesmo parâmetro
        modo = "Máximo / Mínimo" if norm(D).startswith("maximo") else "Eficiência mínima / Média anual"
        hdr_sub = sub.rstrip(";").replace("DBQO", "DQO"); continue
    if all(v in ("", "-") for v in vals):
        LANC.append(dict(categoria=cat, tipo=tipo, parametro=par, subparametro=sub, tipo_limite="", dn01_lim1=None, dn01_lim2=None, dn08_lim1=None, dn08_lim2=None, unidade=s(H), mudou_entre_DNs="", celula_origem=f"B{r}")); continue
    if modo:
        tl = modo
        if modo.startswith("Efic"): sub = f"{hdr_sub} — {sub}" if sub else hdr_sub
    else:
        tl = "Máximo" if s(D).replace(".", "").isdigit() else "Qualitativo"
    def num(x):
        try: return float(s(x))
        except: return s(x) or None
    d1, d2, f1, f2 = num(D), num(E), num(F), num(G)
    LANC.append(dict(categoria=cat, tipo=tipo, parametro=par, subparametro=sub, tipo_limite=tl,
                     dn01_lim1=d1, dn01_lim2=d2, dn08_lim1=f1, dn08_lim2=f2, unidade=s(H) if s(H) != "-" else "",
                     mudou_entre_DNs="Sim" if (d1, d2) != (f1, f2) else "Não", celula_origem=f"D{r}"))
log("LANÇAMENTO EFLUENTE ", "I4:T44", "Sem dados", "Colunas de monitoramento montante/jusante só têm fórmulas de eficiência, sem resultados", "Extraídos apenas os padrões de lançamento")
log("LANÇAMENTO EFLUENTE ", "A7", "Classificação", "Fenóis totais classificado como 'Parâmetro inorgânico' na origem", "Mantido como na origem")

# ---------------------------------------------------------------- protocolos e pendências
wp = wb["PROTOCOLOS"]
PROT = []; ano_ref = 2020
for r in range(3, 48):
    B, C, D, E, F, G = (wp[f"{x}{r}"].value for x in "BCDEFG")
    if isinstance(B, (int, float)) or (s(B).isdigit() and not C):
        ano_ref = int(s(B)); continue
    if not C: continue
    e = E.date() if isinstance(E, dt.datetime) else None
    f = F.date() if isinstance(F, dt.datetime) else None
    atraso = (e - f).days if (e and f) else None
    calc = ("Tempestivo" if atraso <= 0 else "Intempestivo") if atraso is not None else ""
    if s(G).upper().startswith("TEMPESTIVO") and calc == "Intempestivo":
        log("PROTOCOLOS", f"G{r}", "Inconsistência", f"Marcado TEMPESTIVO, mas entrega {e:%d/%m/%Y} após vencimento {f:%d/%m/%Y}", "Mantido texto original; coluna 'tempestividade_calculada' recalculada")
    PROT.append(dict(ano_referencia=ano_ref, tipo=s(B).capitalize(), documento=s(C), protocolo=s(D), data_entrega=e, data_vencimento=f,
                     dias_atraso=atraso, tempestividade_origem=s(G).capitalize(), tempestividade_calculada=calc, celula_origem=f"C{r}"))

MESES = {"jan":1,"fev":2,"mar":3,"abr":4,"mai":5,"jun":6,"jul":7,"ago":8,"set":9,"out":10,"nov":11,"dez":12}
PEND = []
for r in range(51, 76):
    t = s(wp[f"B{r}"].value)
    if not t: continue
    n = norm(t).replace("_", " ")
    pt = next((v for k, v in [("corrego grande", "P01"), ("a-05", "P02"), ("a-04", "P03"), ("a-08", "P04"), ("barragem b1", "P05"),
                               ("olaria", "P06"), ("acoita", "P07"), ("agua_mineral", "P08"), ("agua mineral", "P08"), ("asp 10", "P09"), ("montante (107510990)", "")] if k in n), "")
    anos = re.findall(r"20\d\d|/(\d\d)\b", n)
    anos = [int(a) if len(a) == 4 else 2000 + int(a) for a in re.findall(r"(20\d\d)", n)] or [2000 + int(a) for a in re.findall(r"/(\d\d)\b", n)]
    meses = sorted({v for k, v in MESES.items() if re.search(rf"\b{k}", n)})
    PEND.append(dict(descricao_origem=t, cod_ponto=pt, meses=", ".join(f"{m:02d}" for m in meses), ano=anos[0] if anos else None,
                     situacao="Visto" if "visto" in n else "Pendente", celula_origem=f"B{r}"))
log("PROTOCOLOS", "F50", "Encaminhamento", s(wp["F50"].value), "Registrado no LEIA-ME")
log("PROTOCOLOS", "B77", "Encaminhamento", s(wp["B77"].value), "Registrado no LEIA-ME")

# ---------------------------------------------------------------- legislação (RESUMO)
wr = wb["RESUMO"]
LEG = []; cap1 = cap2 = None; cur = None
def join(r, cols):
    return " | ".join(s(wr[f"{c}{r}"].value) for c in cols if s(wr[f"{c}{r}"].value))
for r in range(3, wr.max_row + 1):
    b, c, k, l = (s(wr[f"{x}{r}"].value) for x in "BCKL")
    if b: cap1 = b
    if k: cap2 = k
    t1, t2, t3 = join(r, "DEFGHI"), join(r, "MNOPQR"), join(r, "TUVWXY")
    if not (c or l or t1 or t2 or t3): continue
    if c or l or cur is None:
        cur = dict(dn01_capitulo=cap1, dn01_artigo=c, dn01_texto=t1, dn08_capitulo=cap2, dn08_artigo=l, dn08_texto=t2, comparativo=t3, linhas_origem=str(r))
        LEG.append(cur)
    else:
        for key, t in (("dn01_texto", t1), ("dn08_texto", t2), ("comparativo", t3)):
            if t: cur[key] = (cur[key] + " | " + t) if cur[key] else t
        cur["linhas_origem"] = cur["linhas_origem"].split("-")[0] + f"-{r}"
for L in LEG:
    L["texto_identico"] = "Sim" if norm(L["dn01_texto"]) == norm(L["dn08_texto"]) else "Não"

# ---------------------------------------------------------------- dicionário
DIC = [
 ("MONITORAMENTO","classe_enquadramento","texto","Classe do corpo receptor (Classe 1 / Classe 2)","Classe 1"),
 ("MONITORAMENTO","cod_ponto","texto","Código padronizado do ponto (chave p/ PONTOS)","P01"),
 ("MONITORAMENTO","ponto","texto","Nome padronizado do ponto","Córrego Grande Montante"),
 ("MONITORAMENTO","ponto_nome_origem","texto","Nome exatamente como na planilha de origem","A-05 (Afluente Córrego Grande 02)"),
 ("MONITORAMENTO","curso_dagua","texto","Curso d'água/estrutura associada","Córrego Grande"),
 ("MONITORAMENTO","data_campanha","data","1º dia do mês da campanha (AAAA-MM-01)","2020-06-01"),
 ("MONITORAMENTO","ano / mes / trimestre","inteiro/texto","Derivados de data_campanha","2020 / 6 / 2020-T2"),
 ("MONITORAMENTO","norma_vigente","texto","DN aplicável na data (DN 08/2022 a partir de 12/2022)","DN COPAM/CERH 01/2008"),
 ("MONITORAMENTO","cod_parametro","texto","Código do parâmetro (chave p/ PARAMETROS)","DBO"),
 ("MONITORAMENTO","parametro / grupo_parametro / unidade","texto","Nome, grupo e unidade padronizados","DBO 5,20 / Orgânico/Oxigênio / mg/L O2"),
 ("MONITORAMENTO","valor_original","texto","Conteúdo literal da célula de origem","2.1"),
 ("MONITORAMENTO","valor_numerico","decimal","Resultado numérico; vazio quando não há medição numérica","2.1"),
 ("MONITORAMENTO","resultado_qualitativo","texto","Ausente / Presente (óleos, materiais flutuantes)","Ausente"),
 ("MONITORAMENTO","status_resultado","lista","Medido · Medido (qualitativo) · Não monitorado · Laudo não apresentado · Ponto seco · Sem vazão (coleta não realizada) · Não encontrado nos protocolos · Revisar no laudo · Sem registro","Medido"),
 ("MONITORAMENTO","limite_min / limite_max","decimal","Limite aplicado à classe (N amoniacal: calculado pelo pH)","— / 3"),
 ("MONITORAMENTO","conformidade","lista","Conforme · Não conforme · Sem limite aplicável · Sem limite numérico · Não avaliável · Não avaliável (sem pH) · Não avaliável (dado suspeito)","Conforme"),
 ("MONITORAMENTO","razao_limite","decimal","valor_numerico / limite_max (>1 = acima do limite)","0.7"),
 ("MONITORAMENTO","flag_qualidade","texto","Alertas de qualidade do dado","Valor convertido em data pelo Excel"),
 ("MONITORAMENTO","aba_origem / celula_origem","texto","Rastreabilidade até a célula de origem","CORPO RECEPTOR CLASSE 1 / E35"),
 ("PARAMETROS","tipo_limite","lista","max · min · faixa · ph_dependente · qualitativo · sem_limite","max"),
 ("PARAMETROS","origem_limite","texto","De onde veio o limite aplicado","Planilha"),
 ("PONTOS","latitude / longitude","decimal","Não constam na origem — preencher (SIRGAS 2000, graus decimais)",""),
 ("PROTOCOLOS","tempestividade_calculada","texto","Recalculada: entrega ≤ vencimento","Tempestivo"),
 ("LANCAMENTO_PADROES","dn01_lim1 / dn01_lim2","decimal/texto","Limite 1 e 2 (Máx/Mín ou Eficiência mínima/Média anual, ver tipo_limite)","60 / 70"),
 ("LEGISLACAO","texto_identico","Sim/Não","Texto DN 01/2008 igual ao da DN 08/2022 (comparação literal)","Sim"),
]

# ---------------------------------------------------------------- escrita
ARIAL = "Arial"
HFILL = PatternFill("solid", fgColor="1F4E5A"); HFONT = Font(name=ARIAL, bold=True, color="FFFFFF", size=10)
BFONT = Font(name=ARIAL, size=10)
DATEF = "dd/mm/yyyy"

def write_table(wbo, name, rows, cols=None, widths=None, tname=None, datecols=()):
    ws = wbo.create_sheet(name)
    cols = cols or list(rows[0].keys())
    ws.append(cols)
    for c in ws[1]:
        c.fill = HFILL; c.font = HFONT; c.alignment = Alignment(vertical="center", wrap_text=True)
    for r in rows:
        ws.append([r.get(c) for c in cols])
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.font = BFONT
            if cols[c.column - 1] in datecols: c.number_format = DATEF
    for i, col in enumerate(cols, 1):
        L = max([len(s(col))] + [len(s(r.get(col)))for r in rows[:300]])
        ws.column_dimensions[get_column_letter(i)].width = (widths or {}).get(col, min(max(10, L + 2), 60))
    ws.freeze_panes = "A2"
    ref = f"A1:{get_column_letter(len(cols))}{max(2, len(rows) + 1)}"
    t = Table(displayName=tname or ("tbl_" + re.sub(r"\W", "_", name.lower())), ref=ref)
    t.tableStyleInfo = TableStyleInfo(name="TableStyleLight9", showRowStripes=True)
    ws.add_table(t)
    return ws

FCOLS = list(FATO[0].keys())
PROTCOLS = list(PROT[0].keys())

def leia_me(wbo, template=False):
    ws = wbo.create_sheet("LEIA-ME", 0)
    ws.column_dimensions["A"].width = 28; ws.column_dimensions["B"].width = 110
    linhas = [
     ("Arquivo", "TEMPLATE — estrutura padronizada com linhas demonstrativas" if template else "Base padronizada — monitoramento de corpo receptor e padrões de lançamento"),
     ("Origem", "Planilha_Efluente Líquido_e_lançamento.xlsx (abas RESUMO, LANÇAMENTO EFLUENTE, CORPO RECEPTOR CLASSE 1 e 2, PROTOCOLOS)"),
     ("Gerado em", dt.date.today().strftime("%d/%m/%Y")),
     ("Formato", "Tabelas em formato longo (1 linha = 1 resultado de 1 parâmetro, em 1 ponto, em 1 campanha). Cada aba é uma Tabela do Excel nomeada (tbl_*), pronta para Power BI / Looker / Python."),
     ("Chaves", "MONITORAMENTO.cod_ponto → PONTOS.cod_ponto · MONITORAMENTO.cod_parametro → PARAMETROS.cod_parametro · MONITORAMENTO.data_campanha → CAMPANHAS.data_campanha"),
     ("Abas", "MONITORAMENTO (fato) · PARAMETROS · PONTOS · CAMPANHAS · LANCAMENTO_PADROES · PROTOCOLOS · PENDENCIAS_LAUDOS · LEGISLACAO · LOG_PADRONIZACAO · DICIONARIO"),
     ("Regras aplicadas", "1) Datas a partir de set/2021 estavam gravadas como 2025-MM-AA (AA = ano) e foram corrigidas para AAAA-MM-01. "
                          "2) Textos de ausência de dado unificados em status_resultado. 3) Ausente/Presente → resultado_qualitativo. "
                          "4) Conformidade calculada contra o limite da classe; N amoniacal usa o pH da mesma amostra. "
                          "5) Valores que o Excel converteu em data foram anulados e marcados 'Revisar no laudo'. 6) Nada foi apagado: valor_original e celula_origem preservam o dado bruto."),
     ("Limites", "DN 01/2008 e DN 08/2022 têm os mesmos limites de classe para estes parâmetros. Onde a planilha trazia padrão de LANÇAMENTO na tabela de classe (DQO 180, Mn dissolvido 1), o limite não foi aplicado. Ver PARAMETROS.obs_limite."),
     ("Contagem de linhas", "Células vazias dentro dos blocos de campanha entram como status 'Sem registro' (369 linhas, sobretudo Vazão e Manganês dissolvido), para o dashboard medir cobertura do monitoramento. Filtre esse status para contar só resultados existentes."),
     ("Atenção", "Valores repetidos como DBO 2, DQO 4,8, N amoniacal 0,5, ABS 0,1 e fosfato 0,02 parecem ser limites de quantificação (LQ) lançados sem o sinal '<'. A origem não permite confirmar; checar nos laudos."),
     ("Encaminhamentos da origem", s(wp["F50"].value) + " · " + s(wp["B77"].value)),
     ("Notas da DN (origem)", " · ".join(s(ws1[c].value) for c in ("AB8", "AC8", "AD8"))),
    ]
    if template:
        linhas.insert(1, ("Como preencher", "Preencha uma linha por resultado em MONITORAMENTO. Colunas obrigatórias: classe_enquadramento, cod_ponto, data_campanha, cod_parametro, valor_original, status_resultado. "
                                           "As demais podem ser derivadas. Use os códigos das abas PONTOS e PARAMETROS. Células amarelas = linhas demonstrativas (apague-as antes de usar)."))
    for i, (k, v) in enumerate(linhas, 1):
        ws.cell(i, 1, k).font = Font(name=ARIAL, bold=True, size=10)
        c = ws.cell(i, 2, v); c.font = BFONT; c.alignment = Alignment(wrap_text=True, vertical="top")
        ws.cell(i, 1).alignment = Alignment(vertical="top")

def build(path, template=False):
    wbo = openpyxl.Workbook(); wbo.remove(wbo.active)
    def pick(rows, n):
        return rows if not template else rows[:n]
    if template:
        # amostra representativa: um de cada status/conformidade
        alvo = [("Medido", "Conforme"), ("Medido", "Não conforme"), ("Medido", "Sem limite aplicável"),
                ("Medido (qualitativo)", "Conforme"), ("Não monitorado", "Não avaliável"),
                ("Laudo não apresentado", "Não avaliável"), ("Revisar no laudo", "Não avaliável")]
        fato = [next(f for f in FATO if (f["status_resultado"], f["conformidade"]) == k) for k in alvo]
    else:
        fato = FATO
    write_table(wbo, "MONITORAMENTO", fato, FCOLS, tname="tbl_monitoramento", datecols=("data_campanha",))
    write_table(wbo, "PARAMETROS", list(PAR.values()), PCOLS, tname="tbl_parametros", widths={"obs_limite": 70, "obs_unidade": 45})
    write_table(wbo, "PONTOS", pick(PTS, 3), tname="tbl_pontos")
    write_table(wbo, "CAMPANHAS", pick(CAMP, 3), tname="tbl_campanhas", datecols=("data_campanha",))
    write_table(wbo, "LANCAMENTO_PADROES", pick(LANC, 4), tname="tbl_lancamento")
    write_table(wbo, "PROTOCOLOS", pick(PROT, 3), PROTCOLS, tname="tbl_protocolos", datecols=("data_entrega", "data_vencimento"), widths={"documento": 60})
    write_table(wbo, "PENDENCIAS_LAUDOS", pick(PEND, 3), tname="tbl_pendencias")
    lw = write_table(wbo, "LEGISLACAO", pick(LEG, 2), tname="tbl_legislacao", widths={"dn01_texto": 70, "dn08_texto": 70, "comparativo": 70})
    for row in lw.iter_rows(min_row=2):
        for c in row: c.alignment = Alignment(wrap_text=True, vertical="top")
    if not template:
        write_table(wbo, "LOG_PADRONIZACAO", LOG, tname="tbl_log", widths={"descricao": 80, "acao_tomada": 55})
    write_table(wbo, "DICIONARIO", [dict(aba=a, campo=b, tipo=c, descricao=d, exemplo=e) for a, b, c, d, e in DIC], tname="tbl_dicionario", widths={"descricao": 80})
    if template:
        yellow = PatternFill("solid", fgColor="FFF2CC")
        for name in ("MONITORAMENTO", "PONTOS", "CAMPANHAS", "LANCAMENTO_PADROES", "PROTOCOLOS", "PENDENCIAS_LAUDOS", "LEGISLACAO"):
            ws = wbo[name]
            for row in ws.iter_rows(min_row=2):
                for c in row: c.fill = yellow
        ws = wbo["MONITORAMENTO"]
        lists = {"status_resultado": "Medido,Medido (qualitativo),Não monitorado,Laudo não apresentado,Ponto seco,Sem vazão (coleta não realizada),Não encontrado nos protocolos,Revisar no laudo,Sem registro",
                 "classe_enquadramento": "Classe 1,Classe 2", "resultado_qualitativo": "Ausente,Presente"}
        for col, opts in lists.items():
            L = get_column_letter(FCOLS.index(col) + 1)
            assert len(opts) <= 255
            dv = DataValidation(type="list", formula1=f'"{opts}"', allow_blank=True)
            ws.add_data_validation(dv); dv.add(f"{L}2:{L}1000")
        dvp = DataValidation(type="list", formula1=f"PARAMETROS!$A$2:$A${len(PAR)+1}", allow_blank=True)
        ws.add_data_validation(dvp); L = get_column_letter(FCOLS.index("cod_parametro") + 1); dvp.add(f"{L}2:{L}1000")
    leia_me(wbo, template)
    wbo.save(path)

import os, csv
os.makedirs(OUTDIR, exist_ok=True)
full = os.path.join(OUTDIR, "Efluente_CorpoReceptor_PADRONIZADO.xlsx")
tmpl = os.path.join(OUTDIR, "Efluente_CorpoReceptor_TEMPLATE.xlsx")
build(full); build(tmpl, template=True)
with open(os.path.join(OUTDIR, "monitoramento_padronizado.csv"), "w", newline="", encoding="utf-8-sig") as fh:
    w = csv.DictWriter(fh, FCOLS, delimiter=";"); w.writeheader()
    for f in FATO:
        g = dict(f); g["data_campanha"] = f["data_campanha"].isoformat()
        g["valor_numerico"] = "" if f["valor_numerico"] is None else str(f["valor_numerico"]).replace(".", ",")
        for k in ("limite_min", "limite_max", "razao_limite"):
            g[k] = "" if g[k] is None else str(g[k]).replace(".", ",")
        w.writerow(g)

from collections import Counter
print("FATO", len(FATO), "| campanhas", len(CAMP), "| pontos", len(PTS), "| lanc", len(LANC), "| prot", len(PROT), "| pend", len(PEND), "| leg", len(LEG), "| log", len(LOG))
print(Counter(f["status_resultado"] for f in FATO))
print(Counter(f["conformidade"] for f in FATO))
print(Counter(f["classe_enquadramento"] for f in FATO))
print([c["rotulo"] for c in CAMP])
print([ (p["cod_ponto"], p["n_campanhas"], p["nomes_na_origem"]) for p in PTS])
print(Counter(l["tipo_ocorrencia"] for l in LOG))
