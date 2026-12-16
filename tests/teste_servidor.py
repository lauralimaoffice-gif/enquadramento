# -*- coding: utf-8 -*-
"""Testes automáticos do servidor do painel dos PEEs (login, CSRF, bloqueio, 1º acesso, troca de senha, sessão).

  python tests/teste_servidor.py arquivo    # armazenamento em arquivos locais
  python tests/teste_servidor.py supabase   # Supabase simulado em memória (mesma API REST)

Usam DADOS FICTÍCIOS e senhas geradas na hora: nada do Igam é lido nem gravado.
Rodam no GitHub Actions em toda proposta de alteração (pull request).
"""
import os, sys, json, re, io, secrets, tempfile, time, contextlib, urllib.parse
from types import SimpleNamespace
MODO = sys.argv[1] if len(sys.argv) > 1 else "arquivo"      # "arquivo" ou "supabase"
SRV = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "painel", "servidor")
tmp = tempfile.mkdtemp()
os.environ["PAINEL_USUARIOS"] = os.path.join(tmp, "usuarios.json")
# página fictícia do painel dos PEEs, aberta só com login
os.environ["PAINEL_ENQ_TEMPLATE"] = os.path.join(tmp, "enq.html")
open(os.environ["PAINEL_ENQ_TEMPLATE"], "w", encoding="utf-8").write(
    '<html><head><meta name="csrf" content="__CSRF__"><meta name="anexo-mb" content="__ANEXO_MB__"></head>'
    '<header><!--__SESSAO__--></header><script src="https://unpkg.com/leaflet.js"></script><script>ENQ_FICTICIO</script></html>')
# painel dos PEEs: catálogo e traçado fictícios; comprovações e anexos em pasta temporária
os.environ["PAINEL_ENQ_CATALOGO"] = os.path.join(tmp, "catalogo.json")
os.environ["PAINEL_AGENCIAS"] = os.path.join(tmp, "agencias.json")
json.dump({"agencias": {"agtest": {"nome": "Agência Fictícia", "bacias": ["DO1"]}, "outra": {"nome": "Outra Agência", "bacias": ["SF2"]}}},
          open(os.environ["PAINEL_AGENCIAS"], "w", encoding="utf-8"))
json.dump({"bacias": {"DO1": {"nome": "Bacia Fictícia", "horiz": [2027, 2032, 2042]}, "SF2": {"nome": "Outra"}, "SF4": {"nome": "Sem agência"}}, "niveis": {}, "trechos": {"DO1": {"DO1-1": {"nome": "DO1-1 – Rio Fictício"}}},
           "acoes": [{"id": "DO1-ficticia-CU", "b": "DO1", "tr": ["DO1-1"], "ini": 2024},
                     {"id": "SF2-ficticia", "b": "SF2"}, {"id": "SF4-ficticia", "b": "SF4"},
                     {"id": "DO1-ete-ficticia", "b": "DO1", "niv": "ETE", "tr": ["DO1-1"],
                      "desc": "Atendimento de 50% da população urbana apenas com coleta de esgoto, 40% com coleta e tratamento."}]}, open(os.environ["PAINEL_ENQ_CATALOGO"], "w", encoding="utf-8"))
os.environ["PAINEL_ENQ_MAPAS"] = tmp
json.dump({"ch": "DO1", "trechos": [{"id": "DO1-1", "linhas": [[[-43.0, -20.0], [-43.1, -20.1]]]}]},
          open(os.path.join(tmp, "enquadramento_mapa_DO1.json"), "w", encoding="utf-8"))
os.environ["PAINEL_PEE_DADOS"] = os.path.join(tmp, "pee.json")
os.environ["PAINEL_PEE_ANEXOS"] = os.path.join(tmp, "anexos")
os.environ["PAINEL_ANEXO_MAX_MB"] = "1"
os.environ["PAINEL_SECRET_KEY"] = secrets.token_hex(32)
os.environ["PAINEL_SENHA_STDIN"] = "1"
senha = secrets.token_urlsafe(18)          # senha de teste gerada; nunca impressa
sys.path.insert(0, SRV)
import armazenamento

class FakePostgREST:
    """Imita o subconjunto da API REST do Supabase usado pelo servidor (eq, gte, lt, order, limit, Prefer)."""
    def __init__(self): self.t = {"usuarios": [], "tentativas_login": [], "pee_docs": [], "pee_anexos": []}; self.seq = 0; self.chamadas = []
    def _filtra(self, linhas, params):
        out = list(linhas)
        for k, v in (params or {}).items():
            if k in ("select", "order", "limit"): continue
            op, _, val = v.partition(".")
            f = {"eq": lambda a: str(a) == val, "neq": lambda a: str(a) != val, "gte": lambda a: str(a) >= val, "lt": lambda a: str(a) < val}[op]
            out = [l for l in out if f(l.get(k))]
        if params and "order" in params:
            col, _, d = params["order"].partition("."); out.sort(key=lambda l: l[col], reverse=d == "desc")
        if params and "limit" in params: out = out[:int(params["limit"])]
        return out
    def request(self, metodo, url, params=None, json=None, headers=None, timeout=None):
        self.chamadas.append((metodo, url.rsplit("/", 1)[1]))
        assert headers["apikey"]
        if headers["apikey"].startswith("sb_") and "Authorization" in headers:   # como o Supabase real: chave nova não é JWT
            return SimpleNamespace(status_code=401, content=b"", json=lambda: None)
        tab = url.rsplit("/", 1)[1]; T = self.t[tab]; agora = __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat()
        rep = (headers.get("Prefer") or "") == "return=representation"
        if metodo == "GET":
            corpo = self._filtra(T, params)
            sel = (params or {}).get("select", "*")
            if sel != "*": corpo = [{c: l.get(c) for c in sel.split(",")} for l in corpo]
        elif metodo == "POST":
            l = dict(json); self.seq += 1
            if tab != "usuarios": l["id"] = self.seq
            if tab == "usuarios" and any(x["usuario"] == l["usuario"] for x in T): return SimpleNamespace(status_code=409, content=b"", json=lambda: None)
            l.setdefault("em", agora); l.setdefault("gerado_em", agora); T.append(l); corpo = None
        elif metodo == "PATCH":
            alvo = self._filtra(T, params); [l.update(json) for l in alvo]; corpo = alvo if rep else None
        elif metodo == "DELETE":
            alvo = self._filtra(T, params); self.t[tab] = [l for l in T if l not in alvo]; corpo = alvo if rep else None
        txt = __import__("json").dumps(corpo).encode() if corpo is not None else b""
        return SimpleNamespace(status_code=200, content=txt, json=lambda: __import__("json").loads(txt))

if MODO == "supabase":
    FAKE = FakePostgREST()
    ST_TESTE = armazenamento.Supabase(url="https://exemplo.supabase.co", chave="sb_secret_chave_de_teste", http=FAKE)
    armazenamento.criar = lambda: ST_TESTE
import usuarios as CLI
import app as A
print(f"== modo {MODO}: armazenamento {A.ST.tipo}")

def cli(*args, stdin=None):
    out = io.StringIO(); code = 0
    old = sys.stdin; sys.stdin = io.StringIO(stdin or "")
    try:
        with contextlib.redirect_stdout(out):
            CLI.main(["usuarios.py", *args], st=A.ST)
    except SystemExit as e:
        code = 1; out.write(str(e))
    finally:
        sys.stdin = old
    return code, out.getvalue().strip()

def limpar_tentativas():
    if A.ST.tipo == "arquivo": A.ST._falhas.clear()
    else: FAKE.t["tentativas_login"].clear()

print(cli("adicionar", "teste.igam", "Usuário <b>Teste</b>", stdin=senha + "\n"))
print(cli("adicionar", "curto", "x", stdin="abc\n"))
P = "/enquadramento"
c = A.app.test_client()
res = []
def ok(nome, cond): res.append((nome, bool(cond))); print(("OK  " if cond else "FALHOU ") + nome)
def csrf(cl):
    h = cl.get("/login").get_data(as_text=True)
    return re.search(r'name="csrf" value="([^"]+)"', h).group(1)

r = c.get(P); ok("sem login, o painel redireciona para /login", r.status_code == 302 and r.headers["Location"].endswith("/login"))
r = c.get("/login"); ok("tela de login abre (200) com logo e CSRF", r.status_code == 200 and b"<svg" in r.data and b'name="csrf"' in r.data)
ok("tela de login com o nome do painel dos PEEs e sem o painel", "Efetivação do Enquadramento".encode() in r.data and b"ENQ_FICTICIO" not in r.data)
r = c.post("/login", data={"usuario": "teste.igam", "senha": senha}); ok("login sem token CSRF é recusado (400)", r.status_code == 400)
t = csrf(c); r = c.post("/login", data={"csrf": t, "usuario": "teste.igam", "senha": "errada-123456"})
ok("senha errada: 401 e mensagem genérica", r.status_code == 401 and "Usuário ou senha incorretos".encode() in r.data)
t = csrf(c); r = c.post("/login", data={"csrf": t, "usuario": "naoexiste", "senha": "qualquer-123"})
ok("usuário inexistente: mesma mensagem genérica", r.status_code == 401 and "Usuário ou senha incorretos".encode() in r.data)
t = csrf(c); r = c.post("/login", data={"csrf": t, "usuario": "teste.igam", "senha": senha})
ok("login correto redireciona para o painel", r.status_code == 302 and r.headers["Location"].endswith("/"))
ok("a raiz abre o painel dos PEEs", c.get("/").headers.get("Location", "").endswith("/enquadramento"))
ck = "; ".join(r.headers.getlist("Set-Cookie"))
ok("cookie de sessão próprio do painel, HttpOnly e SameSite", "enquadramento_sessao=" in ck and "HttpOnly" in ck and "SameSite=Lax" in ck)
r = c.get(P); body = r.get_data(as_text=True)
ok("painel entregue após login", r.status_code == 200 and "ENQ_FICTICIO" in body)
ok("botão Sair presente", 'action="/sair"' in body)
ok("nome do usuário escapado (sem HTML injetado)", "Usuário &lt;b&gt;Teste&lt;/b&gt;" in body and "<b>Teste</b>" not in body)
h = r.headers
ok("cabeçalhos de segurança", h.get("Cache-Control") == "no-store" and h.get("X-Frame-Options") == "DENY" and "frame-ancestors 'none'" in h.get("Content-Security-Policy", "") and h.get("X-Content-Type-Options") == "nosniff")
_n = re.search(r"script-src 'nonce-([^']+)'", h.get("Content-Security-Policy", ""))
ok("CSP sem 'unsafe-inline' nos scripts; o script do painel leva o nonce da resposta",
   _n and "script-src 'unsafe-inline'" not in h["Content-Security-Policy"] and f'<script nonce="{_n.group(1)}"' in body and body.count("<script") == body.count("<script nonce="))
ok("nonce muda a cada resposta", _n and _n.group(1) not in c.get(P).headers.get("Content-Security-Policy", ""))
# sessão parada além do limite de inatividade cai
with c.session_transaction() as _s: _s["visto_em"] = time.time() - A.INATIVIDADE - 5
ok("sessão inativa além do limite volta ao login", c.get(P).status_code == 302)
t = csrf(c); c.post("/login", data={"csrf": t, "usuario": "teste.igam", "senha": senha}); body = c.get(P).get_data(as_text=True)
for p in ["/enquadramento.html", "/enquadramento_catalogo.json", "/disponibilidade", "/disponibilidade/dados", "/instance/usuarios.json", "/static/x", "/../usuarios.json", "/servidor/app.py"]:
    ok(f"caminho {p} não é servido", c.get(p).status_code == 404)
r = c.post("/sair", data={}); ok("sair sem CSRF é recusado", r.status_code == 400)
t = re.search(r'name="csrf" value="([^"]+)"', body).group(1)
r = c.post("/sair", data={"csrf": t}); ok("sair encerra a sessão", r.status_code == 302 and c.get(P).status_code == 302)
# troca de senha derruba sessão aberta
c2 = A.app.test_client(); t = csrf(c2); c2.post("/login", data={"csrf": t, "usuario": "teste.igam", "senha": senha})
ok("segunda sessão ativa", c2.get(P).status_code == 200)
senha2 = secrets.token_urlsafe(18); print(cli("senha", "teste.igam", stdin=senha2 + "\n"))
ok("troca de senha derruba a sessão aberta", c2.get(P).status_code == 302)
# desativado não entra
print(cli("desativar", "teste.igam"))
c3 = A.app.test_client(); t = csrf(c3); r = c3.post("/login", data={"csrf": t, "usuario": "teste.igam", "senha": senha2})
ok("usuário desativado não entra", r.status_code == 401)
print(cli("ativar", "teste.igam"))
# sessão expirada
c4 = A.app.test_client(); t = csrf(c4); c4.post("/login", data={"csrf": t, "usuario": "teste.igam", "senha": senha2})
with c4.session_transaction() as s: s["login_em"] = time.time() - 9 * 3600
ok("sessão com mais de 8 h expira", c4.get(P).status_code == 302)
# bloqueio por tentativas
c5 = A.app.test_client()
for i in range(5):
    t = csrf(c5); c5.post("/login", data={"csrf": t, "usuario": "teste.igam", "senha": "errada-%d-xxxxx" % i})
t = csrf(c5); r = c5.post("/login", data={"csrf": t, "usuario": "teste.igam", "senha": senha2})
ok("após 5 erros, bloqueia por 15 min (até com a senha certa)", r.status_code == 429)
# ---------------- primeiro acesso (lote com senha inicial) ----------------
lote = os.path.join(tmp, "lote.txt")
open(lote, "w", encoding="utf-8").write("Fulana.Teste@MeioAmbiente.mg.gov.br\nciclano.x@ambientalpro.com.br\n")
_code, _out = cli("lote", lote)
_ini = dict(re.findall(r"criado: (\S+) .*senha inicial: (\S+)", _out))   # a saída do teste não é impressa: tem senhas
inicial = _ini.get("fulana.teste@meioambiente.mg.gov.br", "")
ok("lote gera uma senha inicial diferente para cada pessoa", len(_ini) == 2 and len(set(_ini.values())) == 2 and all(len(v) >= 16 for v in _ini.values()))
U = A.ST.listar_usuarios()
ok("senha inicial do lote não fica gravada em texto", inicial and inicial not in json.dumps(U))
# senha inicial vencida: quem acerta a senha recebe aviso; o e-mail não é revelado a quem erra
import datetime as _dt
_velho = (_dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(days=8)).isoformat()
A.ST.atualizar_usuario("ciclano.x@ambientalpro.com.br", senha_em=_velho)
limpar_tentativas(); _cx = A.app.test_client(); _t = csrf(_cx)
_r = _cx.post("/login", data={"csrf": _t, "usuario": "ciclano.x@ambientalpro.com.br", "senha": _ini["ciclano.x@ambientalpro.com.br"]})
ok("senha inicial com mais de 7 dias não entra (403, pede nova)", _r.status_code == 403 and "expirou" in _r.get_data(as_text=True) and _cx.get(P).status_code == 302)
_t = csrf(_cx); _r = _cx.post("/login", data={"csrf": _t, "usuario": "ciclano.x@ambientalpro.com.br", "senha": "errada-123456"})
ok("senha errada em conta com inicial vencida: mensagem genérica", _r.status_code == 401)
ok("listar mostra senha inicial expirada", "EXPIRADA" in cli("listar")[1])
ok("lote cria usuários em minúsculas com troca obrigatória", U.get("fulana.teste@meioambiente.mg.gov.br", {}).get("trocar_senha") is True and "ciclano.x@ambientalpro.com.br" in U)
ok("nome montado a partir do e-mail", U["fulana.teste@meioambiente.mg.gov.br"]["nome"] == "Fulana Teste")
limpar_tentativas()
c6 = A.app.test_client(); t = csrf(c6)
r = c6.post("/login", data={"csrf": t, "usuario": "FULANA.TESTE@meioambiente.mg.gov.br", "senha": inicial})
ok("login com e-mail em maiúsculas funciona e leva à troca de senha", r.status_code == 302 and r.headers["Location"].endswith("/trocar-senha"))
r = c6.get(P); ok("painel bloqueado até trocar a senha", r.status_code == 302 and r.headers["Location"].endswith("/trocar-senha"))
r = c6.get("/trocar-senha"); tt = r.get_data(as_text=True)
ok("tela de troca avisa que é primeiro acesso", r.status_code == 200 and "primeiro acesso" in tt and "ENQ_FICTICIO" not in tt)
t = re.search(r'name="csrf" value="([^"]+)"', tt).group(1)
def troca(atual, nova, conf=None):
    return c6.post("/trocar-senha", data={"csrf": t, "atual": atual, "nova": nova, "confirma": nova if conf is None else conf})
ok("troca sem CSRF é recusada", c6.post("/trocar-senha", data={"atual": inicial, "nova": "x", "confirma": "x"}).status_code == 400)
ok("senha atual errada é recusada", "senha atual está incorreta" in troca("errada12345", "NovaSenha2026x").get_data(as_text=True))
ok("repetir a senha inicial é recusado", troca(inicial, inicial).status_code == 400)
ok("confirmação diferente é recusada", "não confere" in troca(inicial, "NovaSenha2026x", "Outra2026xxx").get_data(as_text=True))
ok("senha só com números é recusada", "letras e números" in troca(inicial, "1357924680").get_data(as_text=True))
ok("senha curta é recusada", "pelo menos 10" in troca(inicial, "abc123").get_data(as_text=True))
ok("senha igual ao e-mail é recusada", troca(inicial, "fulana.teste").status_code == 400)
r = troca(inicial, "Rio-Doce-2026"); ok("troca válida leva ao painel", r.status_code == 302 and r.headers["Location"].endswith("/"))
ok("painel abre depois da troca", c6.get(P).status_code == 200)
U = A.ST.listar_usuarios()
ok("marca de primeiro acesso removida", U["fulana.teste@meioambiente.mg.gov.br"]["trocar_senha"] is False)
c7 = A.app.test_client(); t7 = csrf(c7)
ok("senha inicial não funciona mais", c7.post("/login", data={"csrf": t7, "usuario": "fulana.teste@meioambiente.mg.gov.br", "senha": inicial}).status_code == 401)
anon = A.app.test_client()
# ---------------- página do painel dos PEEs ----------------
r = A.app.test_client().get("/enquadramento")
ok("enquadramento sem login vai para o login", r.status_code == 302 and "/login" in r.headers["Location"])
r = c6.get("/enquadramento"); b = r.get_data(as_text=True)
ok("enquadramento abre logado, com Sair e sem links para outros painéis",
   r.status_code == 200 and "ENQ_FICTICIO" in b and "/sair" in b and "/disponibilidade" not in b and 'href="/"' not in b)
ok("página do enquadramento com nonce nos dois scripts (Leaflet e mapa)", len(re.findall(r'<script nonce="[^"]+"', b)) == 2)
csp = r.headers.get("Content-Security-Policy", "")
ok("CSP do painel dos PEEs libera só o GeoServer do Sisema (mapa-base e classes) e o Leaflet, e só busca dados no próprio servidor",
   "img-src 'self' data: https://geoserver.meioambiente.mg.gov.br https://unpkg.com;" in csp
   and "https://unpkg.com;" in csp.split("style-src")[1] and "connect-src 'self'" in csp and "frame-ancestors 'none'" in csp)
ok("página do painel dos PEEs leva o token CSRF da sessão e o limite de anexo", 'name="csrf" content="__CSRF__"' not in b
   and re.search(r'name="csrf" content="[A-Za-z0-9_-]{20,}"', b) and 'name="anexo-mb" content="1"' in b)
# ---------------- painel dos PEEs: comprovações, validação, anexos e permissões ----------------
import pee as pee_regras
def token_pee(cl):
    return re.search(r'name="csrf" content="([^"]+)"', cl.get("/enquadramento").get_data(as_text=True)).group(1)
def put(cl, tok, col, chave, d):
    return cl.put(f"/enquadramento/api/doc/{col}/{chave}", json=d, headers={"X-CSRF": tok})
print(cli("gestor", "teste.igam", "sim"))
import datetime as _dt0
HOJE = _dt0.date.today().isoformat(); SEM, SEM_ANT = pee_regras.semestres_abertos()
limpar_tentativas(); cg = A.app.test_client(); t = csrf(cg); cg.post("/login", data={"csrf": t, "usuario": "teste.igam", "senha": senha2})
tg, tf = token_pee(cg), token_pee(c6)        # gestor (teste.igam) e técnica comum (fulana)
ok("dados do painel dos PEEs sem login: 401", all(anon.get(u).status_code == 401 for u in
   ("/enquadramento/catalogo.json", "/enquadramento/mapa/DO1.json", "/enquadramento/api/estado", "/enquadramento/anexos/" + "0" * 32)))
r = anon.get("/enquadramento/guia.pdf")
ok("guia do usuário sem login vai para o login", r.status_code == 302 and "/login" in r.headers["Location"])
r = c6.get("/enquadramento/guia.pdf")
ok("guia do usuário abre logado, em PDF, inline", r.status_code == 200 and r.data[:5] == b"%PDF-" and r.mimetype == "application/pdf"
   and r.headers["Content-Disposition"].startswith("inline"))
ok("página real do painel tem o botão do guia do usuário",
   'href="/enquadramento/guia.pdf"' in open(os.path.join(os.path.dirname(SRV), "servidor", "enquadramento.html"), encoding="utf-8").read())
ok("catálogo e traçado abrem logado", c6.get("/enquadramento/catalogo.json").get_json()["acoes"][0]["id"] == "DO1-ficticia-CU"
   and c6.get("/enquadramento/mapa/DO1.json").get_json()["trechos"][0]["id"] == "DO1-1")
ok("traçado: nome de bacia inválido ou inexistente dá 404", c6.get("/enquadramento/mapa/..%2fsecret_key.json").status_code == 404
   and c6.get("/enquadramento/mapa/XX9.json").status_code == 404)
e = c6.get("/enquadramento/api/estado").get_json()
ok("estado diz quem é a pessoa e o papel dela", e["eu"]["id"] == "fulana.teste@meioambiente.mg.gov.br" and not e["eu"]["gestor"] and not e["eu"]["validador"]
   and cg.get("/enquadramento/api/estado").get_json()["eu"]["gestor"] is True)
ok("estado não expõe hash nem sessão dos usuários", "hash" not in json.dumps(e) and "sid" not in json.dumps(e) and "scrypt" not in json.dumps(e))
# anexos
PDF = b"%PDF-1.4\n% teste\n"
def anexo(cl, tok, nome):
    return (cl.post("/enquadramento/api/anexos", data={"arquivo": (io.BytesIO(PDF), nome)}, content_type="multipart/form-data",
                    headers={"X-CSRF": tok}).get_json() or {}).get("id")
r = c6.post("/enquadramento/api/anexos", data={"arquivo": (io.BytesIO(PDF), "laudo.pdf")}, content_type="multipart/form-data")
ok("anexo sem CSRF é recusado (400)", r.status_code == 400)
r = c6.post("/enquadramento/api/anexos", data={"arquivo": (io.BytesIO(PDF), "../../laudo<x>.pdf")}, content_type="multipart/form-data", headers={"X-CSRF": tf})
an = r.get_json() or {}
ok("PDF anexado: código aleatório, tipo pelo conteúdo", r.status_code == 200 and re.fullmatch(r"[0-9a-f]{32}", an.get("id", "")) and an.get("contentType") == "application/pdf")
r = c6.post("/enquadramento/api/anexos", data={"arquivo": (io.BytesIO(b"<script>alert(1)</script>"), "x.pdf")}, content_type="multipart/form-data", headers={"X-CSRF": tf})
ok("arquivo que não é PDF nem imagem é recusado (415), mesmo com nome .pdf", r.status_code == 415)
r = c6.post("/enquadramento/api/anexos", data={"arquivo": (io.BytesIO(PDF + b"0" * (1024 * 1024)), "grande.pdf")}, content_type="multipart/form-data", headers={"X-CSRF": tf})
ok("anexo acima do limite é recusado", r.status_code == 413)
r = cg.get(f"/enquadramento/anexos/{an.get('id')}")
ok("anexo abre logado, com nome limpo, sem script (CSP sandbox)", r.status_code == 200 and r.data == PDF and r.mimetype == "application/pdf"
   and "laudo%3Cx%3E.pdf" not in r.headers.get("Content-Disposition", "") and "laudox.pdf" in r.headers.get("Content-Disposition", "")
   and "sandbox" in r.headers.get("Content-Security-Policy", "") and "script-src" not in r.headers.get("Content-Security-Policy", ""))
# perfis: sem perfil só consulta; agência registra só nas bacias dela; IGAM só nas bacias sem agência
_sp = {"acao": "DO1-ficticia-CU", "nivel": 0.5, "data": HOJE, "semestre": SEM, "desc": "x", "arquivos": []}
r = put(c6, tf, "registros", "rperfil01", _sp)
ok("usuário sem perfil não registra comprovação (403)", r.status_code == 403 and "perfil" in r.get_json()["erro"])
ok("perfil de agência desconhecida é recusado pela linha de comando", cli("agencia", "fulana.teste@meioambiente.mg.gov.br", "nao-existe")[0] != 0)
print(cli("agencia", "fulana.teste@meioambiente.mg.gov.br", "agtest"))
ok("listar mostra o perfil de cada usuário", "Agência: agtest" in cli("listar")[1] and "IGAM" in cli("listar")[1])
e = c6.get("/enquadramento/api/estado").get_json()
ok("estado diz o perfil, a agência, as agências e os semestres abertos", e["eu"]["perfil"] == "agencia" and e["eu"]["agencia"] == "agtest"
   and e["agencias"]["agtest"]["bacias"] == ["DO1"] and e["semestres"] == [SEM, SEM_ANT])
ok("agência não registra em bacia de outra agência nem em bacia sem agência (403)",
   put(c6, tf, "registros", "rperfil02", {**_sp, "acao": "SF2-ficticia"}).status_code == 403
   and put(c6, tf, "registros", "rperfil03", {**_sp, "acao": "SF4-ficticia"}).status_code == 403)
ok("IGAM não registra em bacia que tem agência (403)", put(cg, tg, "registros", "rperfil04", _sp).status_code == 403)
ok("só o gestor troca o modo de acesso (403 para a agência)", c6.post("/enquadramento/modo", data={"csrf": tf, "modo": "agtest"}).status_code == 403)
ok("modo inválido ou sem CSRF é recusado", cg.post("/enquadramento/modo", data={"csrf": tg, "modo": "xx"}).status_code == 400
   and cg.post("/enquadramento/modo", data={"modo": "agtest"}).status_code == 400)
r = cg.post("/enquadramento/modo", data={"csrf": tg, "modo": "agtest"})
_e = cg.get("/enquadramento/api/estado").get_json()["eu"]
ok("gestor no modo Agência: perfil da agência, sem validar nem gerir", r.status_code == 302 and _e["perfil"] == "agencia" and _e["agencia"] == "agtest"
   and not _e["gestor"] and not _e["validador"] and "Modo Agência" in cg.get("/enquadramento").get_data(as_text=True))
r = put(cg, tg, "registros", "rmodo01", _sp)
ok("no modo Agência, o gestor registra na bacia da agência e não gere (403)", r.status_code == 200 and r.get_json()["doc"]["agencia"] == "agtest"
   and put(cg, tg, "analises", "DO1", {"c": "x"}).status_code == 403)
cg.delete("/enquadramento/api/doc/registros/rmodo01", headers={"X-CSRF": tg})
cg.post("/enquadramento/modo", data={"csrf": tg, "modo": ""})
_e = cg.get("/enquadramento/api/estado").get_json()["eu"]
ok("gestor volta ao modo IGAM", _e["perfil"] == "igam" and _e["gestor"] is True)
ok("semestre fora da prestação (antigo, futuro ou ausente) é recusado",
   put(c6, tf, "registros", "rperfil05", {**_sp, "semestre": "2019-1"}).status_code == 400
   and put(c6, tf, "registros", "rperfil06", {**_sp, "semestre": str(int(SEM[:4]) + 1) + "-1"}).status_code == 400
   and put(c6, tf, "registros", "rperfil07", {k: v for k, v in _sp.items() if k != "semestre"}).status_code == 400)
_fim_ant = pee_regras.fim_do_semestre(SEM_ANT)
ok("no semestre anterior, a data da execução não passa do fim dele",
   put(c6, tf, "registros", "rperfil08", {**_sp, "semestre": SEM_ANT, "data": (_fim_ant + _dt0.timedelta(days=1)).isoformat()}).status_code == 400
   and put(c6, tf, "registros", "rperfil09", {**_sp, "semestre": SEM_ANT, "data": _fim_ant.isoformat()}).status_code == 200)
r = put(cg, tg, "registros", "rperfil10", {**_sp, "acao": "SF4-ficticia"})
ok("IGAM registra em bacia sem agência, sem agência no registro", r.status_code == 200 and r.get_json()["doc"]["agencia"] == "")
ok("ninguém valida a própria comprovação (403)",
   put(cg, tg, "validacoes", "rperfil10", {"status": "validada", "nivel": 0.5, "orgao": "IGAM"}).status_code == 403)
for _k in ("rperfil09", "rperfil10"): cg.delete(f"/enquadramento/api/doc/registros/{_k}", headers={"X-CSRF": tg})
# comprovação
reg = {"acao": "DO1-ficticia-CU", "nivel": 0.5, "data": HOJE, "semestre": SEM, "desc": "Licença de instalação emitida", "autor": "outra.pessoa",
       "criado": 1, "bacia": "XX9", "arquivos": [{"id": an.get("id"), "url": "https://malicioso.example/x"}]}
ok("comprovação sem CSRF é recusada (400)", c6.put("/enquadramento/api/doc/registros/rteste001", json=reg).status_code == 400)
r = put(c6, tf, "registros", "rteste001", reg); d = (r.get_json() or {}).get("doc", {})
ok("comprovação gravada com autor, agência, semestre, bacia, data e link do anexo definidos pelo servidor",
   r.status_code == 200 and d.get("autor") == "fulana.teste@meioambiente.mg.gov.br" and d.get("bacia") == "DO1" and d.get("criado", 0) > 1
   and d.get("agencia") == "agtest" and d.get("semestre") == SEM
   and d["arquivos"][0]["url"] == f"/enquadramento/anexos/{an.get('id')}" and d["arquivos"][0]["nome"] == "laudox.pdf")
ok("comprovação repetida (mesmo código) é recusada (409)", put(c6, tf, "registros", "rteste001", reg).status_code == 409)
_an2 = (c6.post("/enquadramento/api/anexos", data={"arquivo": (io.BytesIO(PDF), "oficio.pdf")}, content_type="multipart/form-data", headers={"X-CSRF": tf}).get_json() or {}).get("id")
r = put(c6, tf, "registros", "rteste001", {"acrescentar": [{"id": _an2}]})
ok("quem registrou anexa documento depois, na própria comprovação", r.status_code == 200 and len(r.get_json()["doc"]["arquivos"]) == 2
   and r.get_json()["doc"]["autor"] == "fulana.teste@meioambiente.mg.gov.br" and r.get_json()["doc"]["semestre"] == SEM)
ok("anexar de novo o mesmo arquivo, arquivo de outra pessoa ou categoria de ETE em ação comum é recusado",
   put(c6, tf, "registros", "rteste001", {"acrescentar": [{"id": _an2}]}).status_code == 400
   and put(cg, tg, "registros", "rteste001", {"acrescentar": [{"id": _an2}]}).status_code == 403
   and put(c6, tf, "registros", "rteste001", {"acrescentar": [{"id": anexo(c6, tf, "x.pdf"), "cat": "art"}]}).status_code == 400)
ok("comprovação de ação inexistente, nível inválido ou data futura é recusada",
   put(c6, tf, "registros", "rteste002", {**reg, "acao": "nao-existe"}).status_code == 400
   and put(c6, tf, "registros", "rteste003", {**reg, "nivel": 0.6}).status_code == 400
   and put(c6, tf, "registros", "rteste004", {**reg, "data": "2999-01-01"}).status_code == 400)
ok("anexo de outra pessoa não pode ser usado na comprovação", put(cg, tg, "registros", "rteste005", {**reg, "acao": "SF4-ficticia"}).status_code == 400)
ok("coleção desconhecida ou código inválido: 404", put(c6, tf, "usuarios", "x", {}).status_code == 404
   and c6.put("/enquadramento/api/doc/registros/a%2Fb", json=reg, headers={"X-CSRF": tf}).status_code == 404)
# validação e papéis
val = {"status": "validada", "nivel": 0.5, "orgao": "IGAM", "docs": [an.get("id")], "validador": "outra.pessoa", "em": 1}
ok("técnica fora da lista de validadores não valida (403)", put(c6, tf, "validacoes", "rteste001", val).status_code == 403)
ok("técnica não mexe em ajustes, síntese nem lista de validadores (403)",
   put(c6, tf, "ajustes", "DO1-ficticia-CU", {"prazo": 2030}).status_code == 403 and put(c6, tf, "analises", "DO1", {"c": "x"}).status_code == 403
   and put(c6, tf, "config", "validacao", {"validadores": ["fulana.teste@meioambiente.mg.gov.br"]}).status_code == 403)
ok("nível validado acima do declarado é recusado", put(cg, tg, "validacoes", "rteste001", {**val, "nivel": 0.75}).status_code == 400)
ok("devolver sem parecer é recusado", put(cg, tg, "validacoes", "rteste001", {**val, "status": "devolvida"}).status_code == 400)
r = put(cg, tg, "validacoes", "rteste001", {**val, "status": "devolvida", "parecer": "Falta o número da licença"})
r = put(cg, tg, "validacoes", "rteste001", val); v = (r.get_json() or {}).get("doc", {})
ok("gestor valida; validador e data vêm do servidor; histórico guarda a devolução",
   r.status_code == 200 and v.get("validador") == "teste.igam" and v.get("em", 0) > 1 and v["hist"][0]["status"] == "devolvida")
ok("técnica não apaga comprovação já validada (403)", c6.delete("/enquadramento/api/doc/registros/rteste001", headers={"X-CSRF": tf}).status_code == 403)
r = put(cg, tg, "config", "validacao", {"validadores": ["fulana.teste@meioambiente.mg.gov.br", "nao.existe"], "orgao": "IGAM"})
ok("gestor define validadores; nomes que não são usuários são descartados", r.status_code == 200 and r.get_json()["doc"]["validadores"] == ["fulana.teste@meioambiente.mg.gov.br"])
ok("agência na lista de validadores continua sem validar: só o IGAM valida (403)", put(c6, tf, "validacoes", "rteste001", val).status_code == 403
   and c6.get("/enquadramento/api/estado").get_json()["eu"]["validador"] is False)
ok("gestor grava ajuste e síntese", put(cg, tg, "ajustes", "DO1-ficticia-CU", {"prazo": 2031, "naoExec": False, "obs": "repactuado"}).status_code == 200
   and put(cg, tg, "analises", "DO1", {"c": "constatações", "r": "recomendações"}).status_code == 200
   and put(cg, tg, "ajustes", "DO1-ficticia-CU", {"prazo": 1900}).status_code == 400)
r = put(c6, tf, "registros", "rteste006", {**reg, "arquivos": []})
ok("técnica apaga a própria comprovação ainda não validada", r.status_code == 200
   and c6.delete("/enquadramento/api/doc/registros/rteste006", headers={"X-CSRF": tf}).status_code == 200)
ok("gestor apaga qualquer comprovação (e a validação dela)", cg.delete("/enquadramento/api/doc/registros/rteste001", headers={"X-CSRF": tg}).status_code == 200
   and "rteste001" not in json.dumps(cg.get("/enquadramento/api/estado").get_json()["colecoes"]))
# percentual de atendimento por ETE (metas fictícias: coleta 90%, coleta e tratamento 40%)
base_ete = {"acao": "DO1-ete-ficticia", "data": HOJE, "semestre": SEM, "desc": "Declaração da prefeitura", "arquivos": []}
ok("percentual de atendimento recusado em ação que não é de esgoto",
   put(c6, tf, "registros", "rteste101", {**reg, "arquivos": [], "atendimento": {"coleta": 50, "tratamento": 20}}).status_code == 400)
ok("nível que não confere com o percentual declarado diante da meta é recusado (45/90 e 20/40 = 50% da meta → 0,5)",
   put(c6, tf, "registros", "rteste102", {**base_ete, "nivel": 0.75, "atendimento": {"coleta": 45, "tratamento": 20}}).status_code == 400)
r = put(c6, tf, "registros", "rteste103", {**base_ete, "nivel": 0.5, "atendimento": {"coleta": 45, "tratamento": 20, "ete": "ETE Fictícia"}})
ok("nível ajustado pela meta é aceito e o percentual fica gravado", r.status_code == 200
   and r.get_json()["doc"]["atendimento"] == {"coleta": 45.0, "tratamento": 20.0, "ete": "ETE Fictícia"})
ok("tratamento acima da coleta ou percentual fora de 0–100 é recusado",
   put(c6, tf, "registros", "rteste104", {**base_ete, "nivel": 0.25, "atendimento": {"coleta": 20, "tratamento": 30}}).status_code == 400
   and put(c6, tf, "registros", "rteste105", {**base_ete, "nivel": 0.25, "atendimento": {"coleta": 120, "tratamento": 30}}).status_code == 400)
ok("nível 1 sem os quatro documentos é recusado",
   put(c6, tf, "registros", "rteste106", {**base_ete, "nivel": 1, "atendimento": {"coleta": 90, "tratamento": 40},
       "arquivos": [{"id": anexo(c6, tf, "declaracao.pdf"), "cat": "declaracao"}]}).status_code == 400)
ok("tipo de documento desconhecido é recusado",
   put(c6, tf, "registros", "rteste107", {**base_ete, "nivel": 0.5, "atendimento": {"coleta": 45, "tratamento": 20},
       "arquivos": [{"id": anexo(c6, tf, "x.pdf"), "cat": "outro"}]}).status_code == 400)
docs4 = [{"id": anexo(c6, tf, f"{k}.pdf"), "cat": k} for k in ("declaracao", "relatorio", "art", "suporte")]
r = put(c6, tf, "registros", "rteste108", {**base_ete, "nivel": 1, "atendimento": {"coleta": 92, "tratamento": 41}, "arquivos": docs4})
ok("nível 1 com meta atingida e os quatro documentos é aceito, com o tipo de cada documento",
   r.status_code == 200 and [f["cat"] for f in r.get_json()["doc"]["arquivos"]] == ["declaracao", "relatorio", "art", "suporte"])
# Validação IGAM por ano (gestor): período do PEE fictício 2024 a 2042
import datetime as _d2
_ano = _d2.date.today().year
r = put(cg, tg, "ajustes", "DO1-ficticia-CU", {"prazo": 2031, "obs": "repactuado",
        "anos": {"2024": {"nivel": 0.25, "situacao": "prazo", "parecer": "LP obtida"}, str(_ano): {"nivel": 0.5, "situacao": "atraso", "parecer": ""},
                 "2025": {"nivel": None, "situacao": "", "parecer": ""}}})
j = (r.get_json() or {}).get("doc", {})
ok("gestor grava a validação IGAM por ano; validador e data vêm do servidor; linha vazia não é gravada",
   r.status_code == 200 and set(j.get("anos", {})) == {"2024", str(_ano)} and j["anos"]["2024"]["validador"] == "teste.igam" and j["anos"]["2024"]["em"] > 1)
ok("validação IGAM: ano fora do PEE, ano futuro, nível ou situação inválidos são recusados",
   put(cg, tg, "ajustes", "DO1-ficticia-CU", {"anos": {"2020": {"nivel": 0.5}}}).status_code == 400
   and put(cg, tg, "ajustes", "DO1-ficticia-CU", {"anos": {str(_ano + 1): {"nivel": 0.5}}}).status_code == 400
   and put(cg, tg, "ajustes", "DO1-ficticia-CU", {"anos": {"2024": {"nivel": 0.3}}}).status_code == 400
   and put(cg, tg, "ajustes", "DO1-ficticia-CU", {"anos": {"2024": {"situacao": "talvez"}}}).status_code == 400)
r = put(cg, tg, "ajustes", "DO1-ficticia-CU", {"anos": {str(_ano): {"nivel": 0, "situacao": "nex", "parecer": "Sem execução"}}})
ok("situação \"não executada\" no último ano validado marca a ação como não executada; nível 0 é aceito",
   r.status_code == 200 and r.get_json()["doc"]["naoExec"] is True and r.get_json()["doc"]["anos"][str(_ano)]["nivel"] == 0.0)
ok("técnica não grava a validação IGAM (403)", put(c6, tf, "ajustes", "DO1-ficticia-CU", {"anos": {"2024": {"nivel": 1}}}).status_code == 403)
ok("busca de usuários só para o gestor", c6.get("/enquadramento/api/usuarios?q=fulana").status_code == 403
   and cg.get("/enquadramento/api/usuarios?q=fulana").get_json()["usuarios"][0]["id"] == "fulana.teste@meioambiente.mg.gov.br")
if MODO == "supabase":
    _mig = open(os.path.join(os.path.dirname(SRV), "..", "supabase", "migrations", "20261216120000_enquadramento.sql"), encoding="utf-8").read()
    ok("chave pública: nenhuma tabela do painel com acesso (RLS na migração)",
       all(f"{x} enable row level security" in re.sub(r"\s+", " ", _mig) for x in ("usuarios", "tentativas_login", "pee_docs", "pee_anexos")))

# ---------------- cookie copiado antes de sair não vale mais ----------------
cookie = c6.get_cookie("enquadramento_sessao").value
body = c6.get(P).get_data(as_text=True); t = re.search(r'name="csrf" value="([^"]+)"', body).group(1)
c6.post("/sair", data={"csrf": t})
c8 = A.app.test_client(); c8.set_cookie("enquadramento_sessao", cookie)
ok("cookie copiado antes do Sair não abre o painel", c8.get(P).status_code == 302)
ok("cookie copiado antes do Sair não lê nem grava no painel dos PEEs", c8.get("/enquadramento/api/estado").status_code == 401
   and c8.put("/enquadramento/api/doc/registros/rteste009", json={}, headers={"X-CSRF": tf}).status_code == 401)
_code, _out = cli("resetar", "fulana.teste@meioambiente.mg.gov.br")
_nova = (re.search(r"Nova senha inicial: (\S+)", _out) or [None, ""])[1]
U = A.ST.listar_usuarios()
ok("resetar volta a exigir troca com senha aleatória nova", U["fulana.teste@meioambiente.mg.gov.br"]["trocar_senha"] is True and len(_nova) >= 16 and _nova not in json.dumps(U))
print(cli("listar"))
_txt = json.dumps(A.ST.listar_usuarios(), ensure_ascii=False)
ok("armazenamento de usuários não guarda senha em texto", senha not in _txt and senha2 not in _txt and inicial not in _txt)
if MODO == "supabase":
    ok("chave nova (sb_secret_) vai só no apikey, sem Bearer", "Authorization" not in ST_TESTE.h and ST_TESTE.h["apikey"].startswith("sb_secret_"))
    ok("chave legada (JWT) continua indo também como Bearer", "Authorization" in armazenamento.cabecalhos_chave("eyJ.legado.jwt"))
    try:
        armazenamento.Supabase(url="https://x.supabase.co", chave="sb_publishable_xyz", http=FAKE); _pub = False
    except RuntimeError: _pub = True
    ok("chave pública colocada no lugar da secreta é recusada", _pub)
    tabs = {t for _, t in FAKE.chamadas}
    ok("Supabase: usuários, tentativas e comprovações vêm das tabelas", {"usuarios", "tentativas_login", "pee_docs", "pee_anexos"} <= tabs)
import shutil; shutil.rmtree(tmp)
print(f"\n{sum(r for _, r in res)}/{len(res)} testes passaram")
sys.exit(0 if all(r for _, r in res) else 1)
