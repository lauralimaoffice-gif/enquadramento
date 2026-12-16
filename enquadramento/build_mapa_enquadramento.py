# -*- coding: utf-8 -*-
"""Gera o Mapa de Efetivação do Enquadramento da CH DO1 (Rio Piranga): HTML interativo, um clique por trecho.

Uso:
    python enquadramento/build_mapa_enquadramento.py  <pasta_DO1>  [saida.html]

<pasta_DO1>: pasta com o Tomo II do estudo (6_ECA_DO1-TOMOII.pdf), por exemplo
    C:/Enq_Igam/Docs_Base/Enquadramentos_2026/DOCE/DO1
Precisa do pdftotext (Poppler; vem com o Git para Windows em /ucrt64/bin) e de internet (GeoServer do Sisema).

Fontes:
  - Ações, municípios contribuintes, metas e investimento: Tomo II, Apêndice III (fichas-resumo por município e por trecho)
    do PP06 – Proposta de Enquadramento e Programa de Efetivação da DO1 (ENGECORPS/ANA, 2023; DN CERH-MG nº 88/2023).
  - Geometria dos trechos: GeoServer do Sisema (IDE-Sisema), camadas de IQA por ottotrecho e de enquadramento DO1.
  - Andamento das ações: planilha acoes_DO1.xlsx (criada aqui na 1ª vez; você preenche a coluna status).

Percentual de efetivação de um trecho = ações concluídas ÷ ações previstas no PEE para os municípios que contribuem
com carga para o trecho (fichas-resumo por trecho). Fora do Git: só o cache.

Saída padrão: painel/servidor/enquadramento.html, a página que o servidor do painel mostra em /enquadramento
(com o mesmo login). Os dados do PEE são públicos e vão embutidos na página.
"""
import sys, os, re, json, math, subprocess, unicodedata, datetime as dt, collections, time
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if len(sys.argv) < 2:
    sys.exit(__doc__)
PASTA = sys.argv[1]
OUT = sys.argv[2] if len(sys.argv) > 2 else os.path.join(ROOT, "painel", "servidor", "enquadramento.html")
TPL = os.path.join(HERE, "template.html")
LOGO = os.path.join(ROOT, "painel", "assets", "igam-logo.svg")
CACHE = os.path.join(HERE, ".cache")
PLANILHA = os.path.join(HERE, "acoes_DO1.xlsx")
GEOSERVER = "https://geoserver.meioambiente.mg.gov.br/IDE/ows"
CAMADA_ENQ = "IDE:ide_2019_do_enq_corpos_dagua_do1_lin"
CAMADA_IQA = "IDE:ide_2201_mg_indice_qualidade_agua_lin"
STATUS = ["Não informado", "Não iniciada", "Em andamento", "Concluída"]
os.makedirs(CACHE, exist_ok=True)

falhas = []
def tst(cond, nome):
    print(("ok - " if cond else "FALHOU - ") + nome)
    if not cond: falhas.append(nome)

def chave(s):
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower())

def km(a, b):   # (lat, lon)
    dy = (a[0] - b[0]) * 111.2; dx = (a[1] - b[1]) * 111.2 * math.cos(math.radians(a[0]))
    return math.hypot(dx, dy)

def linhas(geom):
    return geom["coordinates"] if geom["type"] == "MultiLineString" else [geom["coordinates"]]

def wfs(**params):
    base = {"service": "WFS", "version": "1.1.0", "request": "GetFeature", "outputFormat": "application/json", "srsName": "EPSG:4326"}
    for tent in range(3):
        try:
            r = requests.post(GEOSERVER, data={**base, **params}, timeout=180)
            r.raise_for_status()
            return r.json()["features"]
        except Exception as e:
            print("  GeoServer, tentativa", tent + 1, e); time.sleep(3)
    sys.exit("O GeoServer do Sisema não respondeu. Tente de novo mais tarde.")

def em_cache(nome, gerar):
    p = os.path.join(CACHE, nome)
    if os.path.exists(p):
        return json.load(open(p, encoding="utf-8"))
    v = gerar()
    json.dump(v, open(p, "w", encoding="utf-8"), ensure_ascii=False)
    return v

# ------------------------------------------------------------------ 1. fichas do PEE (Tomo II)
def ler_fichas():
    pdf = next((os.path.join(PASTA, f) for f in os.listdir(PASTA) if re.search(r"TOMO\s*-?_?II", f, re.I)), None)
    if not pdf: sys.exit(f"Tomo II não encontrado em {PASTA}")
    txt_path = os.path.join(CACHE, "tomo2.txt")
    subprocess.run(["pdftotext", "-enc", "UTF-8", "-layout", pdf, txt_path], check=True)
    txt = open(txt_path, encoding="utf-8").read()
    for pat in [r"[^\n]*Revisão e Atualização do PDRH Piranga[^\n]*", r"[^\n]*Produto 06 – Proposta de Enquadramento e Programa de Efetivação da DO1[^\n]*",
                r"[^\n]*1454-ANA-06-RH-RT-0002[^\n]*", r"[^\n]*Tomo II – Apêndices – Apêndice III[^\n]*", r"\n\s*-\d+-\s*\n", r"[^\n]*Figura \d+ - Localização[^\n]*"]:
        txt = re.sub(pat, "\n", txt)
    ini_mun = txt.rindex("APÊNDICE III.1 – FICHAS-RESUMO POR MUNICÍPIOS")
    ini_tr = txt.rindex("APÊNDICE III.2 – FICHAS-RESUMO POR TRECHOS")
    mun_txt, tr_txt = txt[ini_mun:ini_tr], txt[ini_tr:]
    limpa = lambda s: re.sub(r"\s+", " ", s).strip()

    def brl(v, unid):
        v = float(v.replace(".", "").replace(",", "."))
        u = (unid or "").lower()
        return round(v * (1e6 if u.startswith("milh") else 1e3 if u.startswith("mil") else 1), 2)

    muns = []
    for b in [b for b in re.split(r"\n\s*\d+\.\s+MUNICÍPIO D[EO]S?\s+", "\n" + mun_txt)[1:] if "\n" in b]:
        nome, corpo = b.split("\n", 1)
        m = re.search(r"contribuintes? aos? seguintes? trechos?\s+modelados?:(.*?)\.\s*\n", corpo, re.S)
        acoes, prazo = [], None
        a_txt = corpo.split("Ações propostas", 1)[1] if "Ações propostas" in corpo else ""
        for p in re.split(r"((?:Curto|Médio|Longo) Prazo \(\d{4}\):)", a_txt):
            if re.match(r"(?:Curto|Médio|Longo) Prazo", p):
                prazo = p.rstrip(":"); continue
            for n, t in re.findall(r"(?:^|\n)\s*(\d+)\)\s*(.*?)(?=\n\s*\d+\)\s|\Z)", p, re.S):
                t = limpa(t)
                cms = list(re.finditer(r"\(R\$\s*([\d.,]+)\s*(milhões|milhão|mil)?\)", t))
                custo = brl(cms[-1].group(1), cms[-1].group(2)) if cms else None
                if cms: t = t[:cms[-1].start()]
                acoes.append(dict(n=int(n), prazo=prazo, acao=t.strip().rstrip(",;.").strip(), custo=custo))
        atual = re.search(r"Atualmente,(.*?)\.\s", corpo, re.S)
        nome = " ".join(w if w.lower() not in ("de", "do", "da", "dos", "das") else w.lower() for w in nome.strip().title().split())
        muns.append(dict(municipio=nome, acoes=acoes, situacao_atual=limpa(atual.group(1)) if atual else "",
                         trechos_citados=sorted(set(re.findall(r"(DO1-\d+[a-z]?|Uniao-\d+[a-z]?)", limpa(m.group(1)) if m else "")))))

    trs = []
    for b in re.split(r"\n\s*\d+\.\s+Trecho\s+", "\n" + tr_txt)[1:]:
        tid = b.split("\n", 1)[0].strip()
        c = limpa(b)
        rio = re.match(r".*?✓\s*(.*?)\s*-\s*Coordenada Inicial", c)
        co = re.search(r"Coordenada Inicial \(lat\./long\.\):\s*(-\s?[\d,]+);\s*(-\s?[\d,]+)\s*/\s*Coordenada Final\s*\(lat\./long\.\):\s*(-\s?[\d,]+);\s*(-\s?[\d,]+)", c)
        mu = re.search(r"Município\(s\) Contribuinte\(s\):\s*(.*?);\s*✓", c)
        ct = re.search(r"Cotrecho\(s\)[^:]*:\s*(.*?);\s*✓", c)
        me = re.search(r"Metas Intermediárias e Final[^:]*:\s*(\S+) \(2027\), (\S+) \(2032\) e (\S+) \(2042\)", c)
        inv = re.search(r"Investimento Estimado:\s*(.*?)\.(?:\s|$)", c)
        f = lambda s: float(s.replace(" ", "").replace(",", "."))
        trs.append(dict(id=tid, rio=rio.group(1).strip() if rio else "",
                        ini=[f(co.group(1)), f(co.group(2))] if co else None, fim=[f(co.group(3)), f(co.group(4))] if co else None,
                        municipios=[x.strip() for x in (mu.group(1).replace(" e ", ", ") if mu else "").split(",") if x.strip()],
                        cotrechos=[int(x) for x in re.findall(r"\d+", ct.group(1))] if ct else [],
                        metas=[me.group(1), me.group(2), me.group(3)] if me else None,
                        investimento=inv.group(1) if inv else ""))
    return dict(municipios=muns, trechos=trs)

print("lendo as fichas do PEE (Tomo II)...")
PEE = em_cache("pee_do1.json", ler_fichas)
MUN = {chave(m["municipio"]): m for m in PEE["municipios"]}
tst(len(PEE["trechos"]) == 61 and len(PEE["municipios"]) == 78, f"fichas: {len(PEE['trechos'])} trechos e {len(PEE['municipios'])} municípios (esperado 61 e 78)")
tst(sum(len(m["acoes"]) for m in PEE["municipios"]) == 300, "300 ações nas fichas por município")
tst(all(m["acoes"] and [a["n"] for a in m["acoes"]] == list(range(1, len(m["acoes"]) + 1)) for m in PEE["municipios"]), "ações numeradas 1..n em todo município")
tst(all(a["custo"] for m in PEE["municipios"] for a in m["acoes"]), "toda ação tem custo")
tst(all(t["ini"] and t["metas"] and t["municipios"] for t in PEE["trechos"]), "todo trecho tem coordenadas, metas e municípios")
sem_ficha = sorted({x for t in PEE["trechos"] for x in t["municipios"] if chave(x) not in MUN})
tst(not sem_ficha, f"municípios dos trechos com ficha própria {sem_ficha or ''}")

# ------------------------------------------------------------------ 2. geometria (GeoServer)
def baixar_cotrechos():
    ids = sorted({c for t in PEE["trechos"] for c in t["cotrechos"]})
    out = {}
    for i in range(0, len(ids), 200):
        for f in wfs(typeName=CAMADA_IQA, propertyName="cotrecho,cobacia,cocursodag,nooriginal,geom",
                     CQL_FILTER=f"cotrecho IN ({','.join(map(str, ids[i:i + 200]))})"):
            out[str(f["properties"]["cotrecho"])] = dict(geom=f["geometry"], nome=f["properties"]["nooriginal"])
        print(f"  cotrechos {min(i + 200, len(ids))}/{len(ids)}")
    return out

def refazer(t):
    """Lista de cotrechos da ficha errada: pega no curso d'água os ottotrechos entre as coordenadas inicial e final (Otto Pfafstetter)."""
    (la1, lo1), (la2, lo2) = t["ini"], t["fim"]; m = 0.03
    fs = wfs(typeName=CAMADA_ENQ, bbox=f"{min(lo1, lo2) - m},{min(la1, la2) - m},{max(lo1, lo2) + m},{max(la1, la2) + m},EPSG:4326")
    rio = chave(t["rio"].replace("Rua ", "Rio ").split(" ou ")[0])
    dist = lambda f, p: min(km(p, (y, x)) for l in linhas(f["geometry"]) for x, y in l)
    def melhor(p):
        cand = sorted(fs, key=lambda f: dist(f, p))[:8]
        return ([f for f in cand if rio and rio in chave(f["properties"]["nooriginal"])] or cand)[0]
    a, b = melhor(t["ini"]), melhor(t["fim"])
    lo, hi = sorted([a["properties"]["cobacia"], b["properties"]["cobacia"]])
    if a["properties"]["cocursodag"] == b["properties"]["cocursodag"]:
        sel = [f for f in fs if f["properties"]["cocursodag"] == a["properties"]["cocursodag"] and lo <= f["properties"]["cobacia"] <= hi]
    else:   # o código do curso d'água muda ao longo do rio: segue pelo nome
        nm = chave(a["properties"]["nooriginal"])
        sel = [f for f in fs if chave(f["properties"]["nooriginal"]) == nm and lo <= f["properties"]["cobacia"] <= hi]
    return [f["geometry"] for f in sel]

print("geometria dos trechos (GeoServer do Sisema)...")
COT = em_cache("cotrechos.json", baixar_cotrechos)

def montar_geometrias():
    geo = {}
    for t in PEE["trechos"]:
        gs = [COT[str(c)]["geom"] for c in t["cotrechos"] if str(c) in COT]
        P = [(y, x) for g in gs for l in linhas(g) for x, y in l]
        perto = P and min(km(t["ini"], p) for p in P) < 2 and min(km(t["fim"], p) for p in P) < 2
        fonte = "ficha"
        if not perto:   # ficha com lista de cotrechos de outro trecho, ou cotrechos fora da camada
            gs, fonte = refazer(t), "refeita"
        geo[t["id"]] = dict(fonte=fonte, linhas=[l for g in gs for l in linhas(g)])
        if fonte == "refeita": print(f"  {t['id']}: lista de cotrechos da ficha não confere; geometria refeita pelo rio e pelas coordenadas")
    return geo
GEO = em_cache("geometrias.json", montar_geometrias)

def simplifica(l, tol=0.0004):
    out = [l[0]]
    for p in l[1:-1]:
        if abs(p[0] - out[-1][0]) + abs(p[1] - out[-1][1]) >= tol: out.append(p)
    out.append(l[-1])
    return [[round(x, 5), round(y, 5)] for x, y in out]

for t in PEE["trechos"]:
    L = GEO[t["id"]]["linhas"]
    P = [(y, x) for l in L for x, y in l]
    d = (min(km(t["ini"], p) for p in P), min(km(t["fim"], p) for p in P)) if P else (999, 999)
    t["_dist"] = d
tst(all(max(t["_dist"]) < 2 for t in PEE["trechos"]), "geometria de todo trecho passa a menos de 2 km do início e do fim da ficha")
print("  refeitos:", [k for k, v in GEO.items() if v["fonte"] == "refeita"])

def contorno():
    fs = wfs(typeName="IDE:ide_1108_mg_circunscricoes_hidrograficas_pol", CQL_FILTER="sigla='DO1'")
    g = fs[0]["geometry"]
    polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
    return dict(nome=fs[0]["properties"]["nome"], area=fs[0]["properties"]["area_km2"],
                aneis=[simplifica(anel, 0.003) for poly in polys for anel in poly[:1] if len(anel) > 20])
CONT = em_cache("contorno_do1.json", contorno)

# ------------------------------------------------------------------ 3. planilha de andamento das ações
from openpyxl import Workbook, load_workbook
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.styles import Font, Alignment, PatternFill

trechos_do_mun = collections.defaultdict(list)
for t in PEE["trechos"]:
    for x in t["municipios"]:
        trechos_do_mun[chave(x)].append(t["id"])
linhas_acao = []
for m in PEE["municipios"]:
    for a in m["acoes"]:
        linhas_acao.append(dict(id=f"{chave(m['municipio'])[:12].upper()}-{a['n']}", municipio=m["municipio"], n=a["n"], prazo=a["prazo"],
                                acao=a["acao"], custo=a["custo"], trechos=", ".join(trechos_do_mun.get(chave(m["municipio"]), []))))
tst(len({l["id"] for l in linhas_acao}) == len(linhas_acao), "código único para cada ação")

COLS = ["id", "municipio", "prazo", "n", "acao", "custo_rs", "trechos_do_pee", "status", "data_atualizacao", "fonte_da_informacao", "observacao"]
estado = {}
if os.path.exists(PLANILHA):
    ws = load_workbook(PLANILHA, data_only=True)["Ações"]
    cab = [c.value for c in ws[1]]
    for row in ws.iter_rows(min_row=2, values_only=True):
        r = dict(zip(cab, row))
        if r.get("id"):
            st = (r.get("status") or "Não informado").strip()
            if st not in STATUS:
                falhas.append(f"status inválido na planilha ({r['id']}): {st}"); print("FALHOU - status inválido:", r["id"], st)
            d = r.get("data_atualizacao")
            estado[r["id"]] = dict(status=st, data=d.strftime("%d/%m/%Y") if isinstance(d, (dt.date, dt.datetime)) else (str(d) if d else ""),
                                   fonte=r.get("fonte_da_informacao") or "", obs=r.get("observacao") or "")
    print(f"planilha lida: {PLANILHA} ({sum(1 for v in estado.values() if v['status'] != 'Não informado')} ações com status informado)")

novas = [l for l in linhas_acao if l["id"] not in estado]
if not os.path.exists(PLANILHA) or novas:
    # cria (ou completa) a planilha, mantendo o que já foi preenchido
    wb = Workbook(); ws = wb.active; ws.title = "Ações"
    ws.append(COLS)
    for l in linhas_acao:
        e = estado.get(l["id"], {})
        ws.append([l["id"], l["municipio"], l["prazo"], l["n"], l["acao"], l["custo"], l["trechos"], e.get("status", "Não informado"),
                   e.get("data", ""), e.get("fonte", ""), e.get("obs", "")])
    dv = DataValidation(type="list", formula1='"' + ",".join(STATUS) + '"', allow_blank=False, showErrorMessage=True,
                        errorTitle="Status", error="Use: " + ", ".join(STATUS))
    ws.add_data_validation(dv); dv.add(f"H2:H{len(linhas_acao) + 1}")
    for c in ws[1]: c.font = Font(bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor="0B4F8A")
    for col, w in zip("ABCDEFGHIJK", [16, 22, 18, 5, 90, 14, 30, 16, 16, 30, 40]): ws.column_dimensions[col].width = w
    for row in ws.iter_rows(min_row=2):
        row[4].alignment = Alignment(wrap_text=True, vertical="top"); row[5].number_format = 'R$ #,##0'
    ws.freeze_panes = "B2"; ws.auto_filter.ref = ws.dimensions
    leia = wb.create_sheet("Leia-me")
    for linha in ["Andamento das ações do Programa de Efetivação do Enquadramento (PEE) – CH DO1 Rio Piranga",
                  "Fonte das ações: Tomo II, Apêndice III.1 (fichas-resumo por município) do PP06 – DN CERH-MG nº 88/2023.",
                  "Preencha a coluna 'status' (lista): Não informado, Não iniciada, Em andamento ou Concluída.",
                  "Registre a data, a fonte da informação (ex.: ofício, relatório do CBH, visita) e observações.",
                  "Depois rode de novo: python enquadramento/build_mapa_enquadramento.py <pasta_DO1>",
                  "Percentual de efetivação do trecho = ações concluídas ÷ ações previstas para os municípios contribuintes do trecho.",
                  "Não apague nem renomeie a coluna 'id': é ela que liga a ação ao mapa."]:
        leia.append([linha])
    leia.column_dimensions["A"].width = 120
    wb.save(PLANILHA)
    print(("planilha criada: " if not estado else f"planilha completada com {len(novas)} ações novas: ") + PLANILHA)

# ------------------------------------------------------------------ 4. dados do mapa e percentuais
D = dict(ch="DO1", nome=CONT["nome"], area=CONT["area"], gerado_em=dt.date.today().strftime("%d/%m/%Y"),
         fonte="PP06 – Proposta de Enquadramento e Programa de Efetivação da CH do Rio Piranga (ENGECORPS/ANA, 2023), Tomo II, Apêndice III; "
               "DN CERH-MG nº 88/2023; geometria: GeoServer IDE-Sisema",
         wms=dict(url="https://geoserver.meioambiente.mg.gov.br/IDE/wms", camada=CAMADA_ENQ),
         status=STATUS, contorno=CONT["aneis"], trechos=[], municipios={})
for m in PEE["municipios"]:
    D["municipios"][m["municipio"]] = dict(situacao=m["situacao_atual"], acoes=[
        dict(id=l["id"], n=l["n"], prazo=l["prazo"], acao=l["acao"], custo=l["custo"], **estado.get(l["id"], dict(status="Não informado", data="", fonte="", obs="")))
        for l in linhas_acao if l["municipio"] == m["municipio"]])
nome_mun = {chave(m): m for m in D["municipios"]}
for t in PEE["trechos"]:
    munis = [nome_mun[chave(x)] for x in t["municipios"]]
    acs = [a for mu in munis for a in D["municipios"][mu]["acoes"]]
    cont = collections.Counter(a["status"] for a in acs)
    D["trechos"].append(dict(id=t["id"], rio=t["rio"].replace("Rua Mainart", "Rio Mainart"), ini=t["ini"], fim=t["fim"], metas=t["metas"],
                             investimento=t["investimento"], municipios=munis, geo=GEO[t["id"]]["fonte"],
                             linhas=[simplifica(l) for l in GEO[t["id"]]["linhas"] if len(l) > 1],
                             total=len(acs), concluidas=cont["Concluída"], andamento=cont["Em andamento"],
                             informadas=len(acs) - cont["Não informado"],
                             pct=round(100 * cont["Concluída"] / len(acs), 1) if acs else None))
tst(all(t["total"] > 0 for t in D["trechos"]), "todo trecho tem ações previstas")
tst(sum(len(m["acoes"]) for m in D["municipios"].values()) == len(linhas_acao), "todas as ações chegam ao mapa")

raw = json.dumps(D, ensure_ascii=False, separators=(",", ":"))
tst("</script" not in raw.lower(), "dados sem '</script' (não quebram a página)")
html = open(TPL, encoding="utf-8").read()
tst(html.count("/*__DADOS__*/null") == 1 and "<!--__SESSAO__-->" in html, "marcadores de dados e de sessão no template")
logo = open(LOGO, encoding="utf-8").read() if os.path.exists(LOGO) else ""
html = html.replace("/*__DADOS__*/null", raw).replace("<!--__LOGO__-->", logo)
open(OUT, "w", encoding="utf-8").write(html)
print(f"\nmapa gerado: {OUT} ({len(html) / 1e6:.1f} MB)")
if falhas:
    sys.exit(f"{len(falhas)} verificação(ões) falharam: " + "; ".join(falhas))
