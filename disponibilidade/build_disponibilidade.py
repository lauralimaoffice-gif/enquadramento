# -*- coding: utf-8 -*-
"""Gera o Painel de Disponibilidade Hídrica (HTML autônomo, offline) a partir do
Relatório de Regularização de Usos (exportação do SIAM/SOUT, aba "Requerimentos").

Uso:
    python disponibilidade/build_disponibilidade.py  <relatorio.xlsx>  [saida.html]

Saídas:
  disponibilidade/Painel_Disponibilidade_Hidrica.html   HTML offline com os dados embutidos (fora do Git)
  painel/servidor/disponibilidade_sem_dados.html        página SEM dados para o servidor com login (vai para o Git/Vercel)
  painel/servidor/instance/disponibilidade_dados.json.gz dados compactados para o servidor (fora do Git);
      online, publique-os no Supabase com:  python painel/servidor/publicar_supabase.py disponibilidade
A leitura do xlsx (~170 MB) leva alguns minutos; o resultado fica em cache
(disponibilidade/.cache_<nome>.pkl) e só é relido se o xlsx mudar.

O HTML só filtra e soma. Aqui ficam: padronização das vazões em L/s, agrupamento dos
status, finalidades, marcação de vazões atípicas e os testes que garantem que os totais
embutidos batem com a planilha.
"""
import sys, os, re, json, gzip, base64, datetime as dt
import numpy as np, pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if len(sys.argv) < 2:
    sys.exit(__doc__)
XLSX = sys.argv[1]
OUT = sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, "Painel_Disponibilidade_Hidrica.html")
TPL = os.path.join(HERE, "template.html")
LOGO = os.path.join(ROOT, "painel", "assets", "igam-logo.svg")

MESES = ["Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez"]
LIMIAR_ATIPICA_LS = 10000.0   # 10 m³/s num único uso: tratado como provável erro de unidade (pode ser incluído no painel)

# ------------------------------------------------------------------ leitura (com cache)
cache = os.path.join(HERE, ".cache_" + re.sub(r"\W+", "_", os.path.splitext(os.path.basename(XLSX))[0]) + ".pkl")
if os.path.exists(cache) and os.path.getmtime(cache) >= os.path.getmtime(XLSX):
    df = pd.read_pickle(cache)
    print("lido do cache:", cache)
else:
    print("lendo", XLSX, "(alguns minutos)...")
    df = pd.read_excel(XLSX, sheet_name=0, dtype=object, engine="openpyxl")
    df.to_pickle(cache)
N = len(df)
print("registros:", N)

# data de referência do relatório: dd_mm_aaaa no nome do arquivo
mref = re.search(r"(\d{2})_(\d{2})_(\d{4})", os.path.basename(XLSX))
REF = dt.date(int(mref.group(3)), int(mref.group(2)), int(mref.group(1))) if mref else dt.date.today()

def col(nome):
    """Coluna pelo nome, tolerante a acentos/espaços diferentes."""
    def norm(s): return re.sub(r"[^a-z0-9]", "", str(s).lower().encode("ascii", "ignore").decode())
    alvo = norm(nome)
    for c in df.columns:
        if norm(c) == alvo: return c
    raise KeyError(nome)

def txt(c):
    return df[col(c)].fillna("").astype(str).str.strip()

def num(c):
    s = df[col(c)]
    s = s.map(lambda v: str(v).replace(",", ".") if isinstance(v, str) else v)
    return pd.to_numeric(s, errors="coerce")

def categ(serie, ordem=None):
    """(lista de rótulos, índices int) — ordem por frequência, salvo 'ordem' explícita."""
    vc = serie.value_counts()
    rot = ordem if ordem else list(vc.index)
    pos = {r: i for i, r in enumerate(rot)}
    return rot, serie.map(pos).fillna(-1).astype(int).to_numpy()

# ------------------------------------------------------------------ vazões em L/s
FATOR = {"m³/s": 1000.0, "m3/s": 1000.0, "m³/h": 1 / 3.6, "m3/h": 1 / 3.6, "L/s": 1.0, "l/s": 1.0}
uni = txt("Unidade Vazão")
fator = uni.map(FATOR)
Qm = np.column_stack([num(f"Vazão - {m}").to_numpy(float) for m in MESES]) * fator.to_numpy(float)[:, None]

def horas(v):
    if v is None or (isinstance(v, float) and np.isnan(v)) or v == "": return np.nan
    if isinstance(v, dt.time): return v.hour + v.minute / 60
    if isinstance(v, dt.timedelta): return v.total_seconds() / 3600
    s = str(v).strip()
    m = re.match(r"^(\d+):(\d{2})", s)
    if m: return int(m.group(1)) + int(m.group(2)) / 60
    try: return float(s.replace(",", "."))
    except ValueError: return np.nan

Hm = np.column_stack([df[col(f"Horas/dia - {m}")].map(horas).to_numpy(float) for m in MESES])
Vm = np.column_stack([num(f"Volume - {m}").to_numpy(float) for m in MESES])
Qmax = np.nanmax(np.where(np.isnan(Qm), -1, Qm), axis=1)
Qmax[Qmax < 0] = np.nan
vol_ano = np.nansum(Vm, axis=1)

# ------------------------------------------------------------------ situação (agrupamento dos 28 status)
status = txt("Status")
ENCERRADO = {"Arquivado", "Cancelado", "Indeferido", "Inepto", "Renúncia", "Desistência", "Arquivamento aprovado",
             "Aguardando publicação - Processo Arquivado", "Aguardando publicação - Processo Indeferido",
             "Aguardando publicação - Reconsideração Indeferida"}
def grupo(s):
    if s == "Deferido": return 0
    if s == "Vencido": return 2
    if s in ENCERRADO: return 3
    return 1   # em análise / tramitação
sg = status.map(grupo).to_numpy()
SITUACOES = ["Vigente", "Em análise", "Vencido", "Encerrado"]

validade = pd.to_datetime(txt("Data de Validade"), format="%d/%m/%Y", errors="coerce")
publicacao = pd.to_datetime(txt("Data de Publicação"), format="%d/%m/%Y", errors="coerce")
formaliz = pd.to_datetime(txt("Data de Formalização"), format="%d/%m/%Y", errors="coerce")
def ymd(s): return s.dt.strftime("%Y%m%d").fillna("0").astype(int).to_numpy()
def ym(s): return s.dt.strftime("%Y%m").fillna("0").astype(int).to_numpy()

# ------------------------------------------------------------------ finalidades (multivaloradas -> bitmask)
fin_split = txt("Finalidades").str.split(";").map(lambda l: sorted({x.strip() for x in l if x.strip()}))
fin_cont = fin_split.explode().dropna().value_counts()
FINS = [f for f in fin_cont.index][:30]
fin_pos = {f: i for i, f in enumerate(FINS)}
fin_mask = fin_split.map(lambda l: sum(1 << fin_pos[f] for f in l if f in fin_pos)).astype(np.int64).to_numpy()

# ------------------------------------------------------------------ localização e hidrografia
lat = num("Latitude").to_numpy(float); lon = num("Longitude").to_numpy(float)
tu = (txt("Tipo de Uso") == "Subterrâneo").astype(int).to_numpy()
corpo = txt("Corpo Hídrico")
aquifero = corpo.where(corpo.str.startswith("Unidade Aquífera:"), "").str.replace("Unidade Aquífera:", "", regex=False).str.strip()
curso = corpo.where(corpo.str.startswith("Curso D'água:"), "").str.replace("Curso D'água:", "", regex=False).str.strip()
nome_corpo = np.where(aquifero != "", aquifero, curso)

def ottocod(c):
    return df[col(c)].map(lambda v: "" if v is None or (isinstance(v, float) and np.isnan(v)) else str(int(v)) if isinstance(v, (int, float, np.integer, np.floating)) else str(v).strip())
cob = ottocod("Cobacia"); ccd = ottocod("Cocursodag")

def curso_de(cobacia):
    """Código do curso d'água (Pfafstetter): a ottobacia até o último dígito par."""
    for i in range(len(cobacia) - 1, -1, -1):
        if cobacia[i] in "02468": return cobacia[: i + 1]
    return ""

# ------------------------------------------------------------------ categorias
cats = {}
def put(nome, serie, ordem=None):
    rot, idx = categ(serie, ordem); cats[nome] = rot; return idx

idx_tr = put("tr", txt("Tipo de Requerimento"))
idx_mu = put("mu", txt("Modo de Uso"))
idx_st = put("st", status)
idx_reg = put("reg", txt("Regional").replace("", "(sem regional)"))
idx_bf = put("bf", txt("Bacia Federal"))
idx_ch = put("ch", txt("Circunscrição Hidrográfica"), sorted(txt("Circunscrição Hidrográfica").unique()))
idx_mun = put("mun", txt("Município da Intervenção"), sorted(txt("Município da Intervenção").unique()))
idx_cap = put("cap", txt("Captação em"))
idx_corpo = put("corpo", pd.Series(nome_corpo).replace("", "(não informado)"))
idx_loc = put("loc", txt("Localizado em"))
ueg = txt("UEG").str.extract(r"^(UEG\s*-\s*\d+\s+[^–-]+?)\s+[–-]\s+")[0].fillna(txt("UEG"))
idx_ueg = put("ueg", ueg)
# vínculo com licenciamento ambiental: 1 = Sim, 0 = Não, -1 = não informado
vlic = txt("Vínculado ao Licenciamento")
lic = np.where(vlic == "Sim", 1, np.where(vlic == "Não", 0, -1))
idx_nlic = put("nlic", txt("Número do Licenciamento").replace({"Não se aplica": "", "-": ""}))

atip = (np.nan_to_num(Qmax) > LIMIAR_ATIPICA_LS).astype(int)

# monthly flows: stored only where the 12 months differ
varia = np.nanmax(Qm, axis=1, initial=-1) != np.nanmin(np.where(np.isnan(Qm), np.inf, Qm), axis=1)
varia &= ~np.isnan(Qmax)
qm_sparse = {int(i): [None if np.isnan(x) else round(float(x), 4) for x in Qm[i]] for i in np.where(varia)[0]}
# horas/dia médias (para volume diário de poços)
with np.errstate(all="ignore"):
    import warnings; warnings.simplefilter("ignore", RuntimeWarning)
    hmed = np.nanmean(Hm, axis=1)

def r(a, nd):
    return [None if (isinstance(x, float) and np.isnan(x)) else (round(float(x), nd) if nd else int(round(float(x)))) for x in a]

D = {
    "n": N,
    "ref": REF.strftime("%Y-%m-%d"),
    "fonte": os.path.basename(XLSX),
    "gerado": dt.datetime.now().strftime("%d/%m/%Y %H:%M"),
    "limiarAtipica": LIMIAR_ATIPICA_LS,
    "meses": MESES,
    "situacoes": SITUACOES,
    "fins": FINS,
    "cats": cats,
    "c": {
        "port": txt("Nº da Portaria").tolist(),
        "proc": txt("Nº do Processo").tolist(),
        "tr": idx_tr.tolist(), "mu": idx_mu.tolist(), "st": idx_st.tolist(), "sg": sg.tolist(),
        "reg": idx_reg.tolist(), "bf": idx_bf.tolist(), "ch": idx_ch.tolist(), "mun": idx_mun.tolist(),
        "cap": idx_cap.tolist(), "corpo": idx_corpo.tolist(), "loc": idx_loc.tolist(), "ueg": idx_ueg.tolist(),
        "tu": tu.tolist(),
        "lat": r(lat, 4), "lon": r(lon, 4),
        "q": r(Qmax, 4),
        "h": r(hmed, 2),
        "vol": r(vol_ano, 0),
        "fin": fin_mask.tolist(),
        "val": ymd(validade).tolist(),
        "pub": ym(publicacao).tolist(),
        "form": ym(formaliz).tolist(),
        "cob": cob.tolist(), "cc": ccd.tolist(),
        "atip": atip.tolist(),
        "lic": lic.tolist(), "nlic": idx_nlic.tolist(),
        "area": r(num("Área Irrigada (ha)").to_numpy(float), 2),
    },
    "qm": qm_sparse,
}

# ------------------------------------------------------------------ testes (o painel só é gerado se tudo bater)
def tst(cond, msg):
    if not cond: sys.exit("FALHOU: " + msg)
    print("ok -", msg)

tst(len(D["c"]["q"]) == N and all(len(v) == N for v in D["c"].values()), "todas as colunas têm uma entrada por registro")
tst(int((sg == 0).sum()) == int((status == "Deferido").sum()), "vigentes = status Deferido")
tst(int(np.isin(sg, [0, 1, 2, 3]).sum()) == N, "todo status caiu num grupo de situação")
tst(int((lic == 1).sum()) == int((vlic == "Sim").sum()) and int((lic == 0).sum()) == int((vlic == "Não").sum()),
    f"vínculo com licenciamento: {int((lic == 1).sum()):,} Sim, {int((lic == 0).sum()):,} Não, {int((lic == -1).sum()):,} não informado")
tst(set(fator.dropna().index) | set(uni[fator.isna()].index) == set(range(N)), "toda unidade de vazão reconhecida ou 'Não se aplica'")
tst(set(uni[fator.isna()].unique()) <= {"Não se aplica", ""}, "unidades sem fator são só 'Não se aplica': " + str(set(uni[fator.isna()].unique())))
tst(np.all(np.isnan(Qmax[uni.isin(["Não se aplica", ""]).to_numpy()])), "uso sem unidade não tem vazão")
m = (cob != "").to_numpy()
tst(all(a.startswith(b) for a, b in zip(cob[m], ccd[m])), "cobacia começa pelo cocursodag em todos os registros")
tst(all(curso_de(a) == b for a, b in zip(cob[m], ccd[m])), "cocursodag = cobacia até o último dígito par (regra usada na análise de montante)")
tst(np.all((lat[~np.isnan(lat)] > -23.5) & (lat[~np.isnan(lat)] < -14) & (lon[~np.isnan(lon)] > -51.5) & (lon[~np.isnan(lon)] < -39.5)), "coordenadas dentro de MG")
tot_planilha = float(np.nansum(np.where(sg == 0, Qmax, 0) * (atip == 0)))
tot_json = float(sum(q for q, s, a in zip(D["c"]["q"], D["c"]["sg"], D["c"]["atip"]) if q is not None and s == 0 and a == 0))
tst(abs(tot_planilha - tot_json) / tot_planilha < 1e-5, f"vazão vigente (sem atípicas) {tot_planilha/1000:,.2f} m³/s bate com o embutido")
for i, v in list(qm_sparse.items())[:2000]:
    if max(x for x in v if x is not None) - Qmax[i] > 1e-3: sys.exit(f"FALHOU: vazão mensal > máxima no registro {i}")
print("ok - vazões mensais coerentes com a máxima")

# ------------------------------------------------------------------ resumo
print(f"\nReferência: {REF:%d/%m/%Y} | vigentes {int((sg==0).sum()):,} | em análise {int((sg==1).sum()):,} | vencidos {int((sg==2).sum()):,} | encerrados {int((sg==3).sum()):,}")
print(f"Atípicas (> {LIMIAR_ATIPICA_LS:,.0f} L/s): {int(atip.sum())} (vigentes: {int(((atip==1)&(sg==0)).sum())})")

# ------------------------------------------------------------------ montar HTML
raw = json.dumps(D, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
gz = gzip.compress(raw, 9, mtime=0)   # mtime=0: mesmo conteúdo gera os mesmos bytes (mesma versão)
b64 = base64.b64encode(gz).decode("ascii")
tpl = open(TPL, encoding="utf-8").read()
logo = open(LOGO, encoding="utf-8").read() if os.path.exists(LOGO) else ""
tst(tpl.count("/*__DADOS__*/") == 1 and "<!--__SESSAO__-->" in tpl, "template com os marcadores de dados e de sessão")
tpl = tpl.replace("<!--__LOGO__-->", logo)
html = tpl.replace("/*__DADOS__*/", b64)
with open(OUT, "w", encoding="utf-8") as f:
    f.write(html)
print(f"\nJSON {len(raw)/1e6:.1f} MB -> gzip {len(gz)/1e6:.1f} MB (base64 {len(b64)/1e6:.1f} MB)")
print("painel offline gerado:", OUT)

# servidor com login: página sem dados (vai para o Git) + dados à parte (NÃO vão para o Git)
SRV = os.path.join(ROOT, "painel", "servidor")
sem = tpl.replace("/*__DADOS__*/", "")
tst('<script id="dados" type="application/octet-stream"></script>' in sem and len(sem) < 1_000_000,
    "página do servidor sem dados embutidos")
with open(os.path.join(SRV, "disponibilidade_sem_dados.html"), "w", encoding="utf-8") as f:
    f.write(sem)
os.makedirs(os.path.join(SRV, "instance"), exist_ok=True)
DADOS_GZ = os.path.join(SRV, "instance", "disponibilidade_dados.json.gz")
with open(DADOS_GZ, "wb") as f:
    f.write(gz)
print("servidor:", os.path.join(SRV, "disponibilidade_sem_dados.html"), "+", DADOS_GZ)
print("online: python painel/servidor/publicar_supabase.py disponibilidade")
