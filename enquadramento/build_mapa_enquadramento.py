# -*- coding: utf-8 -*-
"""Gera a geometria dos trechos da CH DO1 (Rio Piranga) para o mapa do painel dos PEEs (/enquadramento).

Uso:
    python enquadramento/build_mapa_enquadramento.py  <pasta_DO1>  [saida.json]

<pasta_DO1>: pasta com o Tomo II do estudo (6_ECA_DO1-TOMOII.pdf), por exemplo
    C:/Enq_Igam/Docs_Base/Enquadramentos_2026/DOCE/DO1
Precisa do pdftotext (Poppler; vem com o Git para Windows em /ucrt64/bin) e de internet (GeoServer do Sisema).

Como funciona:
  - Lê as fichas-resumo por trecho do Tomo II, Apêndice III, do PP06 – Proposta de Enquadramento e Programa de
    Efetivação da DO1 (ENGECORPS/ANA, 2023; DN CERH-MG nº 88/2023): código, rio, coordenadas e ottotrechos.
  - Baixa o traçado no GeoServer do Sisema (IDE-Sisema), camadas de IQA por ottotrecho e de enquadramento DO1.
    Quando a lista de ottotrechos da ficha não confere, refaz o traçado pelo rio entre as coordenadas da ficha.

Saída padrão: painel/servidor/enquadramento_mapa_DO1.json (vai para o Git). O painel junta o traçado ao catálogo de
ações pelo código do trecho; ações, metas e andamento (comprovações validadas) vêm do painel. Fora do Git: o cache.
"""
import sys, os, re, json, math, subprocess, unicodedata, datetime as dt, collections, time
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if len(sys.argv) < 2:
    sys.exit(__doc__)
PASTA = sys.argv[1]
OUT = sys.argv[2] if len(sys.argv) > 2 else os.path.join(ROOT, "painel", "servidor", "enquadramento_mapa_DO1.json")
CACHE = os.path.join(HERE, ".cache")
GEOSERVER = "https://geoserver.meioambiente.mg.gov.br/IDE/ows"
CAMADA_ENQ = "IDE:ide_2019_do_enq_corpos_dagua_do1_lin"
CAMADA_IQA = "IDE:ide_2201_mg_indice_qualidade_agua_lin"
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

# ------------------------------------------------------------------ 3. geometria para o painel dos PEEs
# O painel (/enquadramento) junta esta geometria ao catálogo de ações (painel/servidor/enquadramento_catalogo.json)
# pelo código do trecho. Ações, metas, municípios e andamento vêm do painel; aqui só o traçado.
CAT = os.path.join(ROOT, "painel", "servidor", "enquadramento_catalogo.json")
D = dict(ch="DO1", nome=CONT["nome"], area=CONT["area"], gerado_em=dt.date.today().strftime("%d/%m/%Y"),
         fonte="Traçado: GeoServer IDE-Sisema (ottotrechos das fichas-resumo do PP06, Tomo II, Apêndice III – ENGECORPS/ANA, 2023)",
         wms=dict(url="https://geoserver.meioambiente.mg.gov.br/IDE/wms", camada=CAMADA_ENQ),
         contorno=CONT["aneis"], trechos=[])
for t in PEE["trechos"]:
    D["trechos"].append(dict(id=t["id"], rio=t["rio"].replace("Rua Mainart", "Rio Mainart"), ini=t["ini"], fim=t["fim"],
                             geo=GEO[t["id"]]["fonte"], linhas=[simplifica(l) for l in GEO[t["id"]]["linhas"] if len(l) > 1]))
tst(all(t["linhas"] for t in D["trechos"]), "todo trecho tem traçado")
if os.path.exists(CAT):
    with open(CAT, encoding="utf-8") as f:
        cat = set(json.load(f)["trechos"].get("DO1", {}))
    ids = {t["id"] for t in D["trechos"]}
    tst(ids <= cat, f"todo trecho do mapa existe no catálogo do painel {sorted(ids - cat) or ''}")
else:
    print("aviso: catálogo do painel não encontrado; não deu para conferir os códigos dos trechos")

texto = json.dumps(D, ensure_ascii=False, separators=(",", ":"))
os.makedirs(os.path.dirname(OUT), exist_ok=True)
with open(OUT, "w", encoding="utf-8") as f:
    f.write(texto)
print(f"\ngeometria gerada: {OUT} ({len(texto) / 1e6:.1f} MB, {len(D['trechos'])} trechos)")
if falhas:
    sys.exit(f"{len(falhas)} verificação(ões) falharam: " + "; ".join(falhas))
