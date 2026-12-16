# -*- coding: utf-8 -*-
"""Regras do painel dos PEEs (/enquadramento): quem grava o quê, e em que formato.

O navegador nunca decide autor, data de gravação, validador nem bacia: o servidor preenche esses campos.
Cada coleção aceita só os campos conhecidos, com tipo e tamanho conferidos.

Perfis (campo perfil do usuário; `usuarios.py igam <usuario>` ou `usuarios.py agencia <usuario> <codigo>`):
  - Agência de Bacia: registra comprovações, por semestre, só nas bacias da sua agência (agencias.json),
    e apaga as próprias enquanto não forem validadas;
  - IGAM: valida ou devolve as comprovações das agências (o gestor sempre; os demais, se estiverem na lista
    de validadores em config/validacao). Registra comprovações só nas bacias com PEE sem agência, e ninguém
    valida a própria comprovação;
  - gestor (IGAM com pee_gestor; `usuarios.py gestor <usuario> sim`): Validação IGAM por ano, prazo pactuado,
    síntese da análise crítica, lista de validadores e apagar qualquer comprovação.
  Usuário sem perfil definido só consulta.
"""
import os, re, json, time, datetime as dt

NIVEIS = (0.25, 0.5, 0.75, 1.0)
# situação da ação em cada ano, na Validação IGAM: no prazo, em atraso, concluída, não executada
SITUACOES = ("", "prazo", "atraso", "concl", "nex")
CHAVE_REGISTRO = re.compile(r"r[0-9a-z]{6,30}")
CHAVE_ANEXO = re.compile(r"[0-9a-f]{32}")
DATA = re.compile(r"\d{4}-\d{2}-\d{2}")
# comprovação do percentual de atendimento por ETE (ações de esgotamento urbano: indicadores ETE e COB)
INDICADORES_ESGOTO = ("ETE", "COB")
CATEGORIAS_ETE = {"declaracao": "Declaração municipal", "relatorio": "Relatório técnico", "art": "ART",
                  "suporte": "Documentos de suporte"}
_SO = re.compile(r"(\d+(?:[.,]\d+)?)\s*%\s*da popula[çc][ãa]o urbana apenas com coleta", re.I)
_CT = re.compile(r"(\d+(?:[.,]\d+)?)\s*%\s*(?:da popula[çc][ãa]o urbana\s*)?com coleta e tratamento", re.I)
_TR = re.compile(r"coleta e transporte para (\d+(?:[.,]\d+)?)\s*%", re.I)

def metas_atendimento(desc):
    """Metas do PEE lidas da descrição da ação: coleta = só coleta + coleta e tratamento; tratamento = coleta e tratamento.
    Mesma leitura da página (metasAtend). None quando o PEE não traz os percentuais."""
    n = lambda m: float(m.group(1).replace(",", "."))
    ct, so, tr = _CT.search(desc or ""), _SO.search(desc or ""), _TR.search(desc or "")
    if ct: return {"coleta": min(100.0, n(ct) + (n(so) if so else 0.0)), "tratamento": n(ct)}
    if tr: return {"coleta": n(tr), "tratamento": n(tr)}
    return None

def nivel_pela_meta(metas, coleta, tratamento):
    """Nível pela meta: atingimento = menor razão declarado/meta; nível = quarto inteiro abaixo (0 a 1)."""
    if not metas or coleta is None or tratamento is None: return None
    rz = [v / metas[k] for k, v in (("coleta", coleta), ("tratamento", tratamento)) if metas[k] > 0]
    if not rz: return None
    return int(min(1.0, *rz) * 4 + 1e-9) / 4

class Recusado(Exception):
    """Gravação recusada: status HTTP e mensagem para a pessoa."""
    def __init__(self, status, msg):
        super().__init__(msg); self.status = status; self.msg = msg

# ------------------------------------------------------------------ catálogo de ações (público; vai no Git)
class Catalogo:
    def __init__(self, caminho):
        self.caminho = caminho; self._m = None; self.acoes = {}; self.bacias = set(); self.dados = {}; self.periodo = {}

    def _carregar(self):
        m = os.path.getmtime(self.caminho)
        if m != self._m:
            with open(self.caminho, encoding="utf-8") as f:
                C = json.load(f)
            self.acoes = {a["id"]: a["b"] for a in C["acoes"]}
            self.dados = {a["id"]: a for a in C["acoes"]}
            # período do PEE de cada bacia: do início das ações ao horizonte final
            ini = {}
            for a in C["acoes"]:
                if isinstance(a.get("ini"), int): ini[a["b"]] = min(ini.get(a["b"], a["ini"]), a["ini"])
            self.periodo = {b: (ini.get(b, (v.get("horiz") or [2020])[0]), max(v.get("horiz") or [2060]))
                            for b, v in C["bacias"].items()}
            self.bacias = set(C["bacias"])
            self._m = m

    def bacia_da_acao(self, acao):
        self._carregar(); return self.acoes.get(acao)

    def acao(self, acao):
        self._carregar(); return self.dados.get(acao) or {}

    def periodo_da_bacia(self, b):
        """(ano de início, ano do horizonte final) do PEE da bacia."""
        self._carregar(); return self.periodo.get(b)

    def tem_bacia(self, b):
        self._carregar(); return b in self.bacias

# ------------------------------------------------------------------ conferência de campos
def texto(d, campo, maximo, obrigatorio=False):
    v = d.get(campo, "")
    if v is None: v = ""
    if not isinstance(v, str): raise Recusado(400, f"campo {campo} inválido")
    v = v.strip()
    if len(v) > maximo: raise Recusado(400, f"{campo}: no máximo {maximo} caracteres")
    if obrigatorio and not v: raise Recusado(400, f"preencha {campo}")
    return v

def nivel(v):
    try: v = float(v)
    except (TypeError, ValueError): raise Recusado(400, "nível inválido")
    if v not in NIVEIS: raise Recusado(400, "nível inválido")
    return v

def agora_ms():
    return int(time.time() * 1000)

# ------------------------------------------------------------------ perfis: IGAM × Agência de Bacia
ARQ_AGENCIAS = os.environ.get("PAINEL_AGENCIAS") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "agencias.json")
_AG = {"m": None, "d": {}}
def agencias():
    """{codigo: {nome, bacias}} de agencias.json (relido quando o arquivo muda)."""
    try: m = os.path.getmtime(ARQ_AGENCIAS)
    except OSError: return {}
    if _AG["m"] != m:
        with open(ARQ_AGENCIAS, encoding="utf-8") as f:
            _AG["d"] = json.load(f).get("agencias") or {}
        _AG["m"] = m
    return _AG["d"]

def agencia_da_bacia(b):
    return next((k for k, v in agencias().items() if b in (v.get("bacias") or [])), None)

def perfil(reg):
    """("igam", None), ("agencia", codigo) ou (None, None) se o perfil não foi definido."""
    if reg.get("pee_gestor") or reg.get("perfil") == "igam": return "igam", None
    if reg.get("perfil") == "agencia" and reg.get("agencia") in agencias(): return "agencia", reg["agencia"]
    return None, None

def pode_registrar(reg, bacia):
    """None se pode; senão, o motivo."""
    p, ag = perfil(reg)
    dona = agencia_da_bacia(bacia)
    if p == "agencia":
        return None if dona == ag else f"sua agência ({agencias()[ag]['nome']}) não atua na bacia {bacia}"
    if p == "igam":
        return None if not dona else f"na bacia {bacia} quem registra é a {agencias()[dona]['nome']}; o IGAM valida"
    return "seu perfil (IGAM ou Agência de Bacia) ainda não foi definido: peça ao gestor do painel"

def semestre_de(d):
    return f"{d.year}-{1 if d.month <= 6 else 2}"

def semestres_abertos(hoje=None):
    """Semestres aceitos na prestação: o em curso e o anterior."""
    h = hoje or dt.date.today()
    ant = f"{h.year}-1" if h.month > 6 else f"{h.year - 1}-2"
    return [semestre_de(h), ant]

def fim_do_semestre(s):
    a, n = map(int, s.split("-"))
    return dt.date(a, 6, 30) if n == 1 else dt.date(a, 12, 31)

def e_validador(u, reg, config):
    if perfil(reg)[0] != "igam": return False
    return bool(reg.get("pee_gestor")) or u in (config.get("validadores") or [])

# ------------------------------------------------------------------ gravações
def preparar(colecao, chave, d, u, reg, ST, cat):
    """Confere permissão e conteúdo; devolve o documento a gravar (ou levanta Recusado)."""
    if not isinstance(d, dict): raise Recusado(400, "documento inválido")
    gestor = bool(reg.get("pee_gestor"))
    docs = ST.pee_listar()
    config = docs["config"].get("validacao") or {}

    if colecao == "registros":
        if not CHAVE_REGISTRO.fullmatch(chave): raise Recusado(400, "código da comprovação inválido")
        if chave in docs["registros"] and isinstance(d.get("acrescentar"), list):
            # anexar documentos a uma comprovação já registrada (só quem registrou, antes da validação)
            r = dict(docs["registros"][chave])
            if r.get("autor") != u: raise Recusado(403, "só quem registrou a comprovação anexa documentos a ela")
            v = docs["validacoes"].get(chave) or {}
            if v.get("status") == "validada": raise Recusado(403, "comprovação já validada: registre outra")
            novos = d["acrescentar"]
            if not novos: raise Recusado(400, "nenhum arquivo para anexar")
            if len(r.get("arquivos") or []) + len(novos) > 20: raise Recusado(400, "no máximo 20 arquivos por comprovação")
            esgoto = (cat.acao(r["acao"]) or {}).get("niv") in INDICADORES_ESGOTO
            ja = {f["id"] for f in r.get("arquivos") or []}
            arqs = list(r.get("arquivos") or [])
            for f in novos:
                fid = f.get("id") if isinstance(f, dict) else None
                meta = ST.anexo_meta(fid) if isinstance(fid, str) and CHAVE_ANEXO.fullmatch(fid) else None
                if not meta or meta.get("autor") != u or fid in ja: raise Recusado(400, "arquivo anexado não encontrado")
                cat_ = f.get("cat") or ""
                if cat_ and (cat_ not in CATEGORIAS_ETE or not esgoto): raise Recusado(400, "tipo de documento inválido")
                arqs.append({"id": fid, "url": f"/enquadramento/anexos/{fid}", "nome": meta["nome"], "tipo": meta["tipo"], "cat": cat_})
                ja.add(fid)
            r["arquivos"] = arqs; r["alterado"] = agora_ms()
            return r
        if chave in docs["registros"]: raise Recusado(409, "comprovação já existe; registre outra")
        acao = d.get("acao")
        bacia = cat.bacia_da_acao(acao) if isinstance(acao, str) else None
        if not bacia: raise Recusado(400, "ação desconhecida")
        motivo = pode_registrar(reg, bacia)
        if motivo: raise Recusado(403, motivo)
        sem = d.get("semestre")
        if sem not in semestres_abertos():
            raise Recusado(400, "semestre de referência inválido: a prestação vale para o semestre em curso ou o anterior ("
                           + " ou ".join(x.replace("-", "/") + "º" for x in semestres_abertos()) + ")")
        data = d.get("data")
        if not (isinstance(data, str) and DATA.fullmatch(data)): raise Recusado(400, "data inválida")
        try: dia = dt.date.fromisoformat(data)
        except ValueError: raise Recusado(400, "data inválida")
        if dia > dt.date.today() or dia.year < 2000: raise Recusado(400, "a data da execução não pode ser futura")
        if dia > fim_do_semestre(sem): raise Recusado(400, "a data da execução passa do fim do semestre de referência")
        arquivos = d.get("arquivos") or []
        if not isinstance(arquivos, list) or len(arquivos) > 20: raise Recusado(400, "no máximo 20 arquivos por comprovação")
        arqs = []
        for f in arquivos:
            fid = f.get("id") if isinstance(f, dict) else None
            meta = ST.anexo_meta(fid) if isinstance(fid, str) and CHAVE_ANEXO.fullmatch(fid) else None
            if not meta or meta.get("autor") != u: raise Recusado(400, "arquivo anexado não encontrado")
            cat_ = f.get("cat") or ""
            if cat_ and cat_ not in CATEGORIAS_ETE: raise Recusado(400, "tipo de documento inválido")
            arqs.append({"id": fid, "url": f"/enquadramento/anexos/{fid}", "nome": meta["nome"], "tipo": meta["tipo"], "cat": cat_})
        niv = nivel(d.get("nivel"))
        doc = {"acao": acao, "bacia": bacia, "nivel": niv, "data": data, "semestre": sem, "agencia": perfil(reg)[1] or "",
               "desc": texto(d, "desc", 5000, obrigatorio=True), "arquivos": arqs, "autor": u, "criado": agora_ms()}
        A = cat.acao(acao)
        esgoto = A.get("niv") in INDICADORES_ESGOTO
        if not esgoto and (d.get("atendimento") or any(a["cat"] for a in arqs)):
            raise Recusado(400, "percentual de atendimento só vale para ações de esgotamento urbano")
        if esgoto:
            t = d.get("atendimento") or {}
            if not isinstance(t, dict): raise Recusado(400, "percentual de atendimento inválido")
            def pct(k):
                v = t.get(k)
                if v is None or v == "": return None
                if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 100:
                    raise Recusado(400, "percentual de atendimento deve ficar entre 0 e 100")
                return round(float(v), 1)
            col, tra = pct("coleta"), pct("tratamento")
            if col is not None and tra is not None and tra > col:
                raise Recusado(400, "o percentual com tratamento não pode passar do percentual com coleta")
            ete = texto(t, "ete", 120)
            if col is not None or tra is not None or ete:
                doc["atendimento"] = {"coleta": col, "tratamento": tra, "ete": ete}
            calc = nivel_pela_meta(metas_atendimento(A.get("desc")), col, tra)
            if calc is not None and calc >= 0.25 and niv != calc:
                raise Recusado(400, f"o nível deve ser {str(calc).replace('.', ',')}, conforme o percentual declarado em relação à meta")
            if niv == 1.0:
                if col is None or tra is None: raise Recusado(400, "no nível 1, informe os percentuais de coleta e de tratamento")
                falta = [n for k, n in CATEGORIAS_ETE.items() if not any(a["cat"] == k for a in arqs)]
                if falta: raise Recusado(400, "no nível 1, anexe: " + ", ".join(falta))
        return doc

    if colecao == "validacoes":
        if not e_validador(u, reg, config): raise Recusado(403, "você não está na lista de validadores")
        r = docs["registros"].get(chave)
        if not r: raise Recusado(404, "comprovação não encontrada")
        if r.get("autor") == u: raise Recusado(403, "ninguém valida a própria comprovação")
        status = d.get("status")
        if status not in ("validada", "devolvida"): raise Recusado(400, "decisão inválida")
        niv = nivel(d.get("nivel")) if status == "validada" else None
        if niv is not None and niv > float(r["nivel"]): raise Recusado(400, "o nível validado não pode passar do declarado")
        parecer = texto(d, "parecer", 5000)
        if (status == "devolvida" or (niv is not None and niv < float(r["nivel"]))) and not parecer:
            raise Recusado(400, "escreva o parecer: ele é obrigatório ao devolver ou reduzir o nível")
        ids = {f["id"] for f in r.get("arquivos") or []}
        conf = d.get("docs") or []
        if not isinstance(conf, list) or not set(conf) <= ids: raise Recusado(400, "documento conferido não pertence à comprovação")
        ant = docs["validacoes"].get(chave)
        hist = list(ant.get("hist") or []) + [{k: ant.get(k) for k in ("status", "nivel", "parecer", "validador", "em")}] if ant and ant.get("status") else []
        return {"acao": r["acao"], "bacia": r["bacia"], "status": status, "nivel": niv, "docs": sorted(set(conf)),
                "orgao": texto(d, "orgao", 120, obrigatorio=True), "processo": texto(d, "processo", 120), "parecer": parecer,
                "validador": u, "em": agora_ms(), "hist": hist[-50:]}

    if not gestor: raise Recusado(403, "só o gestor do painel altera isto")

    if colecao == "ajustes":
        if not cat.bacia_da_acao(chave): raise Recusado(400, "ação desconhecida")
        prazo = d.get("prazo")
        if prazo in (None, "", 0): prazo = None
        else:
            try: prazo = int(prazo)
            except (TypeError, ValueError): raise Recusado(400, "prazo inválido")
            if not 2019 <= prazo <= 2060: raise Recusado(400, "prazo entre 2019 e 2060")
        # Validação IGAM por ano: nível validado, situação e parecer, do início do PEE ao horizonte final
        anos_in = d.get("anos") or {}
        if not isinstance(anos_in, dict) or len(anos_in) > 60: raise Recusado(400, "validação anual inválida")
        ini, fim = cat.periodo_da_bacia(cat.bacia_da_acao(chave)) or (2019, 2060)
        hoje = dt.date.today().year
        ant = (docs["ajustes"].get(chave) or {}).get("anos") or {}
        anos = {}
        for ano, v in anos_in.items():
            try: a_ = int(ano)
            except (TypeError, ValueError): raise Recusado(400, "ano inválido")
            if not ini <= a_ <= fim: raise Recusado(400, f"ano fora do período do PEE ({ini} a {fim})")
            if not isinstance(v, dict): raise Recusado(400, "validação anual inválida")
            niv = v.get("nivel")
            if niv in (None, ""): niv = None
            else:
                try: niv = float(niv)
                except (TypeError, ValueError): raise Recusado(400, "nível inválido")
                if niv not in (0.0,) + NIVEIS: raise Recusado(400, "nível inválido")
            sit = v.get("situacao") or ""
            if sit not in SITUACOES: raise Recusado(400, "situação inválida")
            par = texto(v, "parecer", 2000)
            if niv is None and not sit and not par: continue          # linha vazia: não grava
            if a_ > hoje: raise Recusado(400, f"{a_} ainda não chegou: valide só anos até {hoje}")
            linha = {"nivel": niv, "situacao": sit, "parecer": par}
            velho = ant.get(str(a_)) or {}
            mesmo = all(velho.get(k) == linha[k] for k in linha)
            anos[str(a_)] = {**linha, "validador": velho.get("validador", u) if mesmo else u,
                             "em": velho.get("em", agora_ms()) if mesmo else agora_ms()}
        ult = max(anos, key=int) if anos else None
        nao_exec = anos[ult]["situacao"] == "nex" if ult else bool(d.get("naoExec"))
        return {"prazo": prazo, "naoExec": nao_exec, "obs": texto(d, "obs", 2000), "anos": anos, "em": agora_ms()}

    if colecao == "analises":
        if not cat.tem_bacia(chave): raise Recusado(400, "bacia desconhecida")
        return {"c": texto(d, "c", 20000), "r": texto(d, "r", 20000), "em": agora_ms()}

    if colecao == "config":
        if chave != "validacao": raise Recusado(404, "configuração desconhecida")
        vs = d.get("validadores") or []
        if not isinstance(vs, list) or len(vs) > 200: raise Recusado(400, "lista de validadores inválida")
        existentes = ST.listar_usuarios()
        vs = sorted({v for v in vs if isinstance(v, str) and v in existentes})
        return {"validadores": vs, "orgao": texto(d, "orgao", 120)}

    raise Recusado(404, "coleção desconhecida")

def pode_apagar_registro(chave, u, reg, ST):
    docs = ST.pee_listar()
    r = docs["registros"].get(chave)
    if not r: raise Recusado(404, "comprovação não encontrada")
    if reg.get("pee_gestor"): return
    if r.get("autor") != u: raise Recusado(403, "só quem registrou (ou o gestor) apaga a comprovação")
    v = docs["validacoes"].get(chave) or {}
    if v.get("status") == "validada": raise Recusado(403, "comprovação já validada: só o gestor apaga")

# ------------------------------------------------------------------ anexos
TIPOS = (  # (início dos bytes, tipo) — o tipo vem do conteúdo, não do que o navegador diz
    (b"%PDF-", "application/pdf"),
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"GIF87a", "image/gif"), (b"GIF89a", "image/gif"),
)

def tipo_do_arquivo(b):
    for ini, t in TIPOS:
        if b.startswith(ini): return t
    if b[:4] == b"RIFF" and b[8:12] == b"WEBP": return "image/webp"
    return None

def nome_seguro(nome):
    nome = os.path.basename((nome or "arquivo").replace("\\", "/"))
    nome = re.sub(r"[\x00-\x1f\x7f\"<>]", "", nome).strip() or "arquivo"
    return nome[:200]
