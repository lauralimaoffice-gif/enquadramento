# -*- coding: utf-8 -*-
"""Regras do painel dos PEEs (/enquadramento): quem grava o quê, e em que formato.

O navegador nunca decide autor, data de gravação, validador nem bacia: o servidor preenche esses campos.
Cada coleção aceita só os campos conhecidos, com tipo e tamanho conferidos.

Papéis:
  - qualquer usuário logado: registra comprovações e apaga as próprias enquanto não forem validadas;
  - validador: valida ou devolve comprovações (lista em config/validacao, editada pelo gestor);
  - gestor (campo pee_gestor do usuário; `usuarios.py gestor <usuario> sim`): ajustes de prazo,
    "não executada", síntese da análise crítica, lista de validadores e apagar qualquer comprovação.
"""
import os, re, json, time, datetime as dt

NIVEIS = (0.25, 0.5, 0.75, 1.0)
CHAVE_REGISTRO = re.compile(r"r[0-9a-z]{6,30}")
CHAVE_ANEXO = re.compile(r"[0-9a-f]{32}")
DATA = re.compile(r"\d{4}-\d{2}-\d{2}")

class Recusado(Exception):
    """Gravação recusada: status HTTP e mensagem para a pessoa."""
    def __init__(self, status, msg):
        super().__init__(msg); self.status = status; self.msg = msg

# ------------------------------------------------------------------ catálogo de ações (público; vai no Git)
class Catalogo:
    def __init__(self, caminho):
        self.caminho = caminho; self._m = None; self.acoes = {}; self.bacias = set()

    def _carregar(self):
        m = os.path.getmtime(self.caminho)
        if m != self._m:
            with open(self.caminho, encoding="utf-8") as f:
                C = json.load(f)
            self.acoes = {a["id"]: a["b"] for a in C["acoes"]}
            self.bacias = set(C["bacias"])
            self._m = m

    def bacia_da_acao(self, acao):
        self._carregar(); return self.acoes.get(acao)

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

def e_validador(u, reg, config):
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
        if chave in docs["registros"]: raise Recusado(409, "comprovação já existe; registre outra")
        acao = d.get("acao")
        bacia = cat.bacia_da_acao(acao) if isinstance(acao, str) else None
        if not bacia: raise Recusado(400, "ação desconhecida")
        data = d.get("data")
        if not (isinstance(data, str) and DATA.fullmatch(data)): raise Recusado(400, "data inválida")
        try: dia = dt.date.fromisoformat(data)
        except ValueError: raise Recusado(400, "data inválida")
        if dia > dt.date.today() or dia.year < 2000: raise Recusado(400, "a data da execução não pode ser futura")
        arquivos = d.get("arquivos") or []
        if not isinstance(arquivos, list) or len(arquivos) > 20: raise Recusado(400, "no máximo 20 arquivos por comprovação")
        arqs = []
        for f in arquivos:
            fid = f.get("id") if isinstance(f, dict) else None
            meta = ST.anexo_meta(fid) if isinstance(fid, str) and CHAVE_ANEXO.fullmatch(fid) else None
            if not meta or meta.get("autor") != u: raise Recusado(400, "arquivo anexado não encontrado")
            arqs.append({"id": fid, "url": f"/enquadramento/anexos/{fid}", "nome": meta["nome"], "tipo": meta["tipo"]})
        return {"acao": acao, "bacia": bacia, "nivel": nivel(d.get("nivel")), "data": data,
                "desc": texto(d, "desc", 5000, obrigatorio=True), "arquivos": arqs, "autor": u, "criado": agora_ms()}

    if colecao == "validacoes":
        if not e_validador(u, reg, config): raise Recusado(403, "você não está na lista de validadores")
        r = docs["registros"].get(chave)
        if not r: raise Recusado(404, "comprovação não encontrada")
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
        return {"prazo": prazo, "naoExec": bool(d.get("naoExec")), "obs": texto(d, "obs", 2000), "em": agora_ms()}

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
