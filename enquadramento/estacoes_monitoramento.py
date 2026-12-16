# -*- coding: utf-8 -*-
"""Inclui no mapa do painel dos PEEs as estações de monitoramento da qualidade das águas do IGAM.

Uso:
    python enquadramento/estacoes_monitoramento.py  [BACIA ...]      (padrão: DO1)

Lê a camada "Índice de Qualidade da Água – média anual" do GeoServer do Sisema (IDE-Sisema,
IDE:ide_2201_mg_indice_qualidade_agua_pto: estações da rede de monitoramento do IGAM, com o IQA de cada ano)
e grava a lista no campo "estacoes" de painel/servidor/enquadramento_mapa_<BACIA>.json, que já precisa existir
(gerado por build_mapa_enquadramento.py). O painel mostra as estações por cima dos trechos, coloridas pelo IQA
do último ano com dado. Rode de novo quando o IGAM publicar o IQA de um ano novo.
"""
import sys, os, re, json, time, datetime as dt
import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEOSERVER = "https://geoserver.meioambiente.mg.gov.br/IDE/ows"
CAMADA = "IDE:ide_2201_mg_indice_qualidade_agua_pto"
CLASSES = ("Excelente", "Bom", "Médio", "Ruim", "Muito Ruim")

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

def classe(v):
    """Classe do IQA a partir do texto da camada ('Bom', 'Medio', 'Muito Ruim'…) ou do valor (0–100)."""
    if isinstance(v, (int, float)):
        return "Excelente" if v > 90 else "Bom" if v > 70 else "Médio" if v > 50 else "Ruim" if v > 25 else "Muito Ruim"
    t = (v or "").strip().lower().replace("é", "e")
    for c in CLASSES:
        if t == c.lower().replace("é", "e"):
            return c
    return None    # "Coleta Nao Realizada", vazio etc.

def iqa_por_ano(p):
    anos = {}
    for k, v in p.items():
        m = re.fullmatch(r"iqa(\d{4})(?:_v|_fa)?", k)
        if not m or v in (None, ""):
            continue
        a = m.group(1); d = anos.setdefault(a, {})
        if isinstance(v, (int, float)):
            d["v"] = round(float(v), 1)
        c = classe(v)
        if c:
            d.setdefault("c", c)
    for a, d in list(anos.items()):
        if "v" in d:
            d["c"] = classe(d["v"])          # com valor, a classe sai do valor
        if not d.get("c"):
            del anos[a]
    return dict(sorted(anos.items()))

def estacoes(bacia):
    fs = wfs(typeName=CAMADA, CQL_FILTER=f"ch_est='{bacia}'")
    out = []
    for f in fs:
        p = f["properties"]; lon, lat = f["geometry"]["coordinates"][:2]
        cod = (p.get("estação_") or p.get("estação") or p.get("estacao_1") or "").strip()
        out.append(dict(cod=cod, lat=round(lat, 6), lon=round(lon, 6),
                        desc=(p.get("des_b_nova") or p.get("desc_b_ant") or "").strip(),
                        curso=(p.get("noriocomp") or p.get("curs_b_ant") or "").strip(),
                        mun=(p.get("mun_b_nova") or "").strip(), tipo=(p.get("tipo_de_am") or "").strip(),
                        classe=(p.get("enq_b_ant") or "").strip(), desde=(p.get("datadeesta") or "")[:4],
                        iqa=iqa_por_ano(p)))
    out.sort(key=lambda e: e["cod"])
    return out

if __name__ == "__main__":
    for b in (sys.argv[1:] or ["DO1"]):
        caminho = os.path.join(ROOT, "painel", "servidor", f"enquadramento_mapa_{b}.json")
        if not os.path.exists(caminho):
            print(f"{b}: {caminho} não existe (gere antes o traçado)"); continue
        with open(caminho, encoding="utf-8") as f:
            D = json.load(f)
        E = estacoes(b)
        if not E:
            sys.exit(f"{b}: nenhuma estação encontrada no GeoServer; o arquivo não foi alterado")
        D["estacoes"] = E
        D["estacoes_fonte"] = ("Estações de monitoramento da qualidade das águas do IGAM e IQA anual "
                               f"(GeoServer IDE-Sisema, {CAMADA.split(':')[1]}; consulta em {dt.date.today():%d/%m/%Y})")
        with open(caminho, "w", encoding="utf-8") as f:
            f.write(json.dumps(D, ensure_ascii=False, separators=(",", ":")))
        ult = max((a for e in E for a in e["iqa"]), default="—")
        print(f"{b}: {len(E)} estações gravadas em {caminho} (IQA até {ult})")
