# -*- coding: utf-8 -*-
"""Gera o Painel de Acompanhamento (HTML autônomo, offline) a partir da base validada.

Uso:  python painel/build_painel.py  [caminho_xlsx]  [saida_html]
Padrão: docs/Efluente_CorpoReceptor_validado.xlsx -> painel/Painel_Efluente_CorpoReceptor.html

Tudo que o painel mostra sai daqui: o HTML só filtra e soma. Os testes no fim
garantem que as contagens batem com o xlsx.
"""
import sys, os, json, re, datetime as dt
import numpy as np, pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
XLSX = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "docs", "Efluente_CorpoReceptor_validado.xlsx")
OUT = sys.argv[2] if len(sys.argv) > 2 else os.path.join(ROOT, "painel", "Painel_Efluente_CorpoReceptor.html")
TPL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "template.html")

sh = {n: pd.read_excel(XLSX, n) for n in ["MONITORAMENTO", "PARAMETROS", "PONTOS", "CAMPANHAS", "LANCAMENTO_PADROES",
                                         "PROTOCOLOS", "PENDENCIAS_LAUDOS", "LEGISLACAO"]}
m = sh["MONITORAMENTO"].copy()

def nz(v):
    if v is None: return None
    if isinstance(v, float) and np.isnan(v): return None
    if isinstance(v, (pd.Timestamp, dt.datetime, dt.date)): return v.strftime("%Y-%m-%d")
    if isinstance(v, (np.integer,)): return int(v)
    if isinstance(v, (np.floating,)): return float(v)
    return v

# ------------------------------------------------------------------ Decreto 47.383/2018 (texto consolidado ALMG)
FONTE_DEC = "https://www.almg.gov.br/legislacao-mineira/texto/DEC/47383/2018/"
CODIGOS = {
 "105": dict(anexo="I", classificacao="Grave", incidencia="Por ato, com acréscimo",
   descricao="Descumprir ou cumprir fora do prazo condicionante aprovada nas licenças ambientais, inclusive planos de controle ambiental, de medidas mitigadoras, de monitoramento, ou equivalentes.",
   obs="Acréscimo de 30% (trinta por cento) sobre o valor base da multa por cada condicionante descumprida, a partir da segunda; No caso da condicionante relativa ao cumprimento do programa de auto monitoramento, também será aplicado um acréscimo de 0,50% (zero vírgula cinquenta por cento) por relatório não entregue, entregue fora do prazo ou incompleto."),
 "114": dict(anexo="I", classificacao="Gravíssima", incidencia="Por ato",
   descricao="Causar intervenção de qualquer natureza que resulte em poluição, degradação ou dano aos recursos hídricos, às espécies vegetais e animais, aos ecossistemas e habitats ou ao patrimônio natural ou cultural, ou que prejudique a saúde, a segurança e o bem estar da população.", obs=""),
 "115": dict(anexo="I", classificacao="Leve", incidencia="Por ato",
   descricao="Causar intervenção de qualquer natureza que possa resultar em poluição, degradação ou dano aos recursos hídricos, às espécies vegetais e animais, aos ecossistemas e habitats ou ao patrimônio natural ou cultural, ou que prejudique a saúde, a segurança e o bem estar da população.", obs=""),
 "127": dict(anexo="I", classificacao="Gravíssima", incidencia="Por ato",
   descricao="Violar, adulterar, elaborar ou apresentar informação, dados, estudo, laudo ou relatório ambiental total ou parcialmente falso, enganoso ou omisso, seja nos sistemas oficiais de controle, seja no licenciamento, na outorga, na autorização para intervenção ambiental ou em qualquer outro procedimento administrativo ambiental.",
   obs="Caso seja comprovado que a infração ocorreu por imprudência, imperícia ou negligência do autor, a multa-base será reduzida à metade."),
 "211": dict(anexo="II", classificacao="Grave", incidencia="Por ato",
   descricao="Emitir ou lançar efluentes líquidos sem a devida outorga ou em desconformidade com a mesma.", obs=""),
 "217": dict(anexo="II", classificacao="Gravíssima", incidencia="Por ato",
   descricao="Causar intervenção que resulte em danos aos recursos hídricos.", obs=""),
 "218": dict(anexo="II", classificacao="Leve", incidencia="Por ato",
   descricao="Causar intervenção que possa resultar em danos aos recursos hídricos.", obs=""),
 "235": dict(anexo="II", classificacao="Leve", incidencia="Por ato, com acréscimo",
   descricao="Descumprir condicionante aprovada na outorga, inclusive planos de monitoramento ou equivalentes.",
   obs="Acréscimo de 30% (trinta por cento) sobre o valor base da multa por cada condicionante descumprida, a partir da segunda."),
}
# Regras de enquadramento SUGERIDO — a decisão é do agente fiscal
ENQ = {
 "nc": dict(titulo="Não conformidade no corpo receptor", principal=["115"], condicionado=["114"], hidrico=["218", "217", "211"],
   criterio="115 quando a alteração da qualidade PODE resultar em poluição (nexo com o empreendimento ainda não comprovado). "
            "114 somente se comprovado que a intervenção RESULTOU em poluição/dano (laudo, vistoria, comparação montante × jusante). "
            "No Anexo II (recursos hídricos), os equivalentes são 218 / 217; 211 se houver outorga de lançamento e o efluente estiver em desconformidade com ela."),
 "doc": dict(titulo="Laudo/relatório não apresentado ou fora do prazo", principal=["105"], condicionado=[], hidrico=["235"],
   criterio="105 quando o monitoramento é condicionante da licença (acréscimo de 0,50% por relatório não entregue, fora do prazo ou incompleto). "
            "235 se a condicionante de monitoramento estiver na outorga."),
 "lacuna": dict(titulo="Parâmetro não monitorado", principal=["105"], condicionado=[], hidrico=["235"],
   criterio="Cabe 105 (relatório incompleto) apenas se o parâmetro constar do programa de automonitoramento aprovado — conferir a condicionante."),
 "revisao": dict(titulo="Dado em revisão", principal=[], condicionado=["127"], hidrico=[],
   criterio="Não há enquadramento automático. 127 só se ficar comprovado que a informação apresentada é falsa, enganosa ou omissa."),
}
MULTAS_I = dict(colunas=["Porte inferior", "Classe 1", "Classe 2", "Classe 3", "Classe 4", "Classe 5", "Classe 6"],
  Leve=[[50, 100], [150, 300], [300, 600], [450, 900], [900, 1800], [1350, 2700], [2700, 5400]],
  Grave=[[250, 500], [750, 1500], [1500, 3000], [2250, 4500], [4500, 9000], [6750, 13500], [13500, 27000]],
  Gravíssima=[[1250, 2500], [3750, 7500], [7500, 15000], [11250, 22500], [22500, 45000], [33750, 67500], [67500, 135000]])
MULTAS_II = dict(colunas=["Pequeno", "Médio", "Grande"],
  Leve=[[192.25, 384.50], [1192.01, 2384.02], [2870.88, 5740.04]],
  Grave=[[954.08, 1908.16], [5955.28, 11910.56], [21522.24, 43044.48]],
  Gravíssima=[[4770.44, 9540.88], [35725.72, 71451.44], [143473.46, 286946.92]])

# ------------------------------------------------------------------ dimensões
pts = sh["PONTOS"]
camp = sh["CAMPANHAS"].sort_values("data_campanha").reset_index(drop=True)
camp_idx = {d.strftime("%Y-%m-%d"): i for i, d in enumerate(camp.data_campanha)}
par = sh["PARAMETROS"]
PORDER = list(par.cod_parametro)
STATUS = ["Medido", "Medido (qualitativo)", "Não monitorado", "Laudo não apresentado", "Não encontrado nos protocolos",
          "Ponto seco", "Sem vazão (coleta não realizada)", "Revisar no laudo", "Sem registro"]
CONF = ["Conforme", "Não conforme", "Sem limite aplicável", "Sem limite numérico", "Não avaliável", "Não avaliável (dado suspeito)", "Não avaliável (sem pH)"]
assert set(m.status_resultado) <= set(STATUS), set(m.status_resultado) - set(STATUS)
assert set(m.conformidade) <= set(CONF), set(m.conformidade) - set(CONF)

def flag_tipos(t):
    t = t if isinstance(t, str) else ""
    out = []
    if "Unidade" in t: out.append("unidade")
    if "deslocamento" in t: out.append("deslocamento")
    if "atípico" in t: out.append("atipico")
    if "convertido em data" in t: out.append("data")
    return out

m["ci"] = m.data_campanha.dt.strftime("%Y-%m-%d").map(camp_idx)
m["cls"] = m.classe_enquadramento.str[-1].astype(int)
m["nc_all"] = m.conformidade == "Não conforme"
m["nc_pla"] = m.nc_all & (m.origem_limite != "DN (não consta na planilha)")
m["dn_only"] = m.origem_limite == "DN (não consta na planilha)"
# excedência grave: >= 2x o máximo, ou OD < metade do mínimo
v, lmx, lmn = m.valor_numerico, m.limite_max, m.limite_min
m["grave"] = m.nc_all & (((lmx.notna()) & (v >= 2 * lmx) & (m.cod_parametro != "PH")) |
                         ((m.cod_parametro == "OD") & lmn.notna() & (v < 0.5 * lmn)))
# reincidência: NC no mesmo ponto+parâmetro na campanha anterior OU na seguinte (sequência de 19 campanhas)
def reinc(col):
    key = m.set_index(["cod_ponto", "cod_parametro", "ci"])[col]
    prev = [key.get((p, q, c - 1), False) for p, q, c in zip(m.cod_ponto, m.cod_parametro, m.ci)]
    nxt = [key.get((p, q, c + 1), False) for p, q, c in zip(m.cod_ponto, m.cod_parametro, m.ci)]
    return m[col] & (pd.Series(prev, index=m.index) | pd.Series(nxt, index=m.index))
m["re_all"] = reinc("nc_all"); m["re_pla"] = reinc("nc_pla")
tl = dict(zip(par.cod_parametro, par.tipo_limite))
has_lim = m.apply(lambda r: tl[r.cod_parametro] != "sem_limite" and not (r.cod_parametro == "COR_VERD" and r.cls == 1), axis=1)
m["lacuna"] = m.status_resultado.isin(["Não monitorado", "Não encontrado nos protocolos"]) & has_lim
m["laudo_na"] = m.status_resultado == "Laudo não apresentado"
m["suspeito"] = m.conformidade == "Não avaliável (dado suspeito)"
m["revisao"] = m.flag_qualidade.notna() | (m.status_resultado == "Revisar no laudo")
m["montante"] = m.ponto.str.contains("Montante")

# linhas compactas
COLS = ["cls", "ponto", "ci", "par", "vo", "vn", "q", "st", "lmin", "lmax", "cf", "dn", "flag", "ft", "cel", "nc", "ncp", "gr", "re", "rep", "lac", "lna", "sus", "rev"]
pidx = {c: i for i, c in enumerate(pts.cod_ponto)}
rows = []
for r in m.itertuples(index=False):
    rows.append([int(r.cls), pidx[r.cod_ponto], int(r.ci), PORDER.index(r.cod_parametro), nz(r.valor_original if not isinstance(r.valor_original, float) else (None if np.isnan(r.valor_original) else str(r.valor_original))),
                 nz(r.valor_numerico), nz(r.resultado_qualitativo), STATUS.index(r.status_resultado), nz(r.limite_min), nz(r.limite_max),
                 CONF.index(r.conformidade), int(r.dn_only), nz(r.flag_qualidade), flag_tipos(r.flag_qualidade), r.celula_origem,
                 int(r.nc_all), int(r.nc_pla), int(r.grave), int(r.re_all), int(r.re_pla), int(r.lacuna), int(r.laudo_na), int(r.suspeito), int(r.revisao)])

def recs(df, cols=None):
    df = df if cols is None else df[cols]
    return [{k: nz(v) for k, v in rec.items()} for rec in df.to_dict("records")]

prot = sh["PROTOCOLOS"]; pend = sh["PENDENCIAS_LAUDOS"]
DATA = dict(
    gerado_em=dt.date.today().strftime("%d/%m/%Y"), fonte=os.path.basename(XLSX),
    cols=COLS, rows=rows, status=STATUS, conf=CONF,
    pontos=recs(pts, ["cod_ponto", "ponto", "curso_dagua", "classe_enquadramento", "nomes_na_origem"]),
    campanhas=[dict(data=d.strftime("%Y-%m-%d"), rotulo=d.strftime("%m/%Y"), norma=n) for d, n in zip(camp.data_campanha, camp.norma_vigente)],
    parametros=recs(par),
    protocolos=recs(prot), pendencias=recs(pend),
    lancamento=recs(sh["LANCAMENTO_PADROES"]), legislacao=recs(sh["LEGISLACAO"]),
    codigos=CODIGOS, enquadramento=ENQ, multas_I=MULTAS_I, multas_II=MULTAS_II, fonte_decreto=FONTE_DEC,
    encaminhamentos=["LAVRAR AUTOS PELAS AUSÊNCIAS DESTES RELATÓRIOS (aba PROTOCOLOS, F50)",
                     "Solicitar justificativa para a ausência de acreditação do laboratório responsável pelas análises de ruídos e qualidade do ar (aba PROTOCOLOS, B77)"],
)

# ------------------------------------------------------------------ testes de contagem (painel × xlsx)
def check(nome, got, exp):
    ok = got == exp
    print(f"{'OK ' if ok else 'ERRO'} {nome}: {got} (esperado {exp})")
    if not ok: raise SystemExit(f"Teste falhou: {nome}")
check("linhas", len(rows), 4560)
check("campanhas", len(DATA["campanhas"]), 19)
check("pontos", len(DATA["pontos"]), 10)
check("não conformes (todas)", sum(r[15] for r in rows), int((m.conformidade == "Não conforme").sum()))
check("não conformes = 356", sum(r[15] for r in rows), 356)
check("CAMPANHAS.n_nao_conformes", sum(r[15] for r in rows), int(camp.n_nao_conformes.sum()))
check("medidos", sum(1 for r in rows if STATUS[r[7]].startswith("Medido")), int(camp.n_resultados_medidos.sum()))
check("suspeitos", sum(r[22] for r in rows), int((m.conformidade == "Não avaliável (dado suspeito)").sum()))
check("laudo não apresentado", sum(r[21] for r in rows), 72)
check("protocolos", len(prot), 41)
check("protocolos intempestivos", int((prot.tempestividade_calculada == "Intempestivo").sum()), 18)
check("pendências pendentes", int((pend.situacao == "Pendente").sum()), 22)
assert all(r[17] <= r[15] and r[18] <= r[15] and r[16] <= r[15] for r in rows), "grave/reincidência fora de NC"
print("grave:", sum(r[17] for r in rows), "| reincidentes:", sum(r[18] for r in rows), "| NC só planilha:", sum(r[16] for r in rows),
      "| lacunas:", sum(r[20] for r in rows), "| revisão:", sum(r[23] for r in rows))

# ------------------------------------------------------------------ saída
tpl = open(TPL, encoding="utf-8").read()
# logotipos oficiais do Igam embutidos (o painel segue funcionando offline)
ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
for marca, arq in (("<!--__LOGO__-->", "igam-logo.svg"), ("<!--__LOGO_BRANCO__-->", "igam-logo-branco.svg")):
    svg = open(os.path.join(ASSETS, arq), encoding="utf-8").read()
    svg = re.sub(r"<\?xml.*?\?>", "", svg).strip()
    svg = svg.replace("<svg ", '<svg aria-hidden="true" focusable="false" ', 1)
    assert marca in tpl, f"marcador {marca} não encontrado no template"
    tpl = tpl.replace(marca, svg)
assert "<!--__SESSAO__-->" in tpl, "marcador de sessão (usado pelo servidor com login) sumiu do template"
assert tpl.count("/*__DATA__*/null") == 1, "marcador /*__DATA__*/null não encontrado no template"
dados_json = json.dumps(DATA, ensure_ascii=False, separators=(",", ":"))
html = tpl.replace("/*__DATA__*/null", dados_json.replace("</", "<\\/"))
# servidor com login: HTML sem dados (vai para o Git) + dados à parte (NÃO vão para o Git)
SRV = os.path.join(os.path.dirname(os.path.abspath(__file__)), "servidor")
open(os.path.join(SRV, "painel_sem_dados.html"), "w", encoding="utf-8").write(tpl)
os.makedirs(os.path.join(SRV, "instance"), exist_ok=True)
DADOS_OUT = os.path.join(SRV, "instance", "painel_dados.json")
open(DADOS_OUT, "w", encoding="utf-8").write(dados_json)
assert "const DATA=/*__DATA__*/null" in tpl and '"rows":' not in tpl, "painel_sem_dados.html não pode conter dados"
print("Dados para o servidor:", DADOS_OUT, f"({os.path.getsize(DADOS_OUT)/1024:.0f} KB) — publicar no Supabase com servidor/publicar_supabase.py")
# telas do servidor (login, troca de senha) usam o mesmo logotipo
SRVDIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "servidor")
logo = re.sub(r"<\?xml.*?\?>", "", open(os.path.join(ASSETS, "igam-logo.svg"), encoding="utf-8").read()).strip()
logo = logo.replace("<svg ", '<svg aria-hidden="true" focusable="false" ', 1)
for src_nome, dst_nome in (("login_template.html", "login.html"), ("trocar_senha_template.html", "trocar_senha.html")):
    src = os.path.join(SRVDIR, src_nome)
    if os.path.exists(src):
        dst = os.path.join(SRVDIR, "templates", dst_nome)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        # {% raw %} impede o Jinja de interpretar o SVG
        open(dst, "w", encoding="utf-8").write(open(src, encoding="utf-8").read().replace("<!--__LOGO__-->", "{% raw %}" + logo + "{% endraw %}"))
open(OUT, "w", encoding="utf-8").write(html)
print("Painel gerado:", OUT, f"({os.path.getsize(OUT)/1024:.0f} KB)")
