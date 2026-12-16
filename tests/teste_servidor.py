# -*- coding: utf-8 -*-
"""Testes automáticos do servidor do painel (login, CSRF, bloqueio, 1º acesso, troca de senha, sessão).

  python tests/teste_servidor.py arquivo    # armazenamento em arquivos locais
  python tests/teste_servidor.py supabase   # Supabase simulado em memória (mesma API REST)

Usam DADOS FICTÍCIOS e senhas geradas na hora: nada do Igam é lido nem gravado.
Rodam no GitHub Actions em toda proposta de alteração (pull request).
"""
import os, sys, json, re, io, secrets, tempfile, time, contextlib, urllib.parse, gzip, hashlib
from types import SimpleNamespace
MODO = sys.argv[1] if len(sys.argv) > 1 else "arquivo"      # "arquivo" ou "supabase"
SRV = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "painel", "servidor")
tmp = tempfile.mkdtemp()
# dados fictícios do painel (estrutura mínima; os dados reais nunca entram no repositório)
DADOS_FICTICIOS = json.dumps({"gerado_em": "01/01/2026", "fonte": "ficticio.xlsx", "cols": [], "rows": [[1, 0, 0, 0]],
                              "pontos": [{"cod_ponto": "P00", "ponto": "Ponto Fictício"}]}, ensure_ascii=False)
os.environ["PAINEL_DADOS"] = os.path.join(tmp, "painel_dados.json")
open(os.environ["PAINEL_DADOS"], "w", encoding="utf-8").write(DADOS_FICTICIOS)
os.environ["PAINEL_USUARIOS"] = os.path.join(tmp, "usuarios.json")
# painel de disponibilidade fictício: página sem dados + dados .gz baixados em partes depois do login
os.environ["PAINEL_DISP_TEMPLATE"] = os.path.join(tmp, "disp.html")
open(os.environ["PAINEL_DISP_TEMPLATE"], "w", encoding="utf-8").write(
    '<html><header><!--__SESSAO__--></header><script id="dados" type="application/octet-stream"></script><script>DISP_FICTICIO</script></html>')
# bytes aleatórios (não comprimem): com partes de 1000 bytes viram 3 partes, como no painel real (3 MB cada)
DISP_GZ = gzip.compress(json.dumps({"ficticio": secrets.token_urlsafe(2600)}).encode(), mtime=0)
os.environ["PAINEL_DISP_PARTE"] = "1000"
os.environ["PAINEL_DISP_DADOS"] = os.path.join(tmp, "disp.json.gz")
open(os.environ["PAINEL_DISP_DADOS"], "wb").write(DISP_GZ)
# mapa do enquadramento fictício: página com dados públicos embutidos, aberta só com login
os.environ["PAINEL_ENQ_TEMPLATE"] = os.path.join(tmp, "enq.html")
open(os.environ["PAINEL_ENQ_TEMPLATE"], "w", encoding="utf-8").write(
    '<html><head><meta name="csrf" content="__CSRF__"><meta name="anexo-mb" content="__ANEXO_MB__"></head>'
    '<header><!--__SESSAO__--></header><script src="https://unpkg.com/leaflet.js"></script><script>ENQ_FICTICIO</script></html>')
# painel dos PEEs: catálogo e traçado fictícios; comprovações e anexos em pasta temporária
os.environ["PAINEL_ENQ_CATALOGO"] = os.path.join(tmp, "catalogo.json")
json.dump({"bacias": {"DO1": {"nome": "Bacia Fictícia"}}, "niveis": {}, "trechos": {"DO1": {"DO1-1": {"nome": "DO1-1 – Rio Fictício"}}},
           "acoes": [{"id": "DO1-ficticia-CU", "b": "DO1", "tr": ["DO1-1"]}]}, open(os.environ["PAINEL_ENQ_CATALOGO"], "w", encoding="utf-8"))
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
    def __init__(self): self.t = {"usuarios": [], "tentativas_login": [], "painel_dados": [], "disponibilidade_partes": [], "pee_docs": [], "pee_anexos": []}; self.seq = 0; self.chamadas = []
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
    # dados do painel publicados no "Supabase"
    ST_TESTE.publicar_dados(DADOS_FICTICIOS, "teste")
    # versão antiga e depois a atual: a publicação nova apaga as partes da anterior
    ST_TESTE.publicar_disponibilidade(gzip.compress(b'{"antigo":1}', mtime=0), "antiga")
    ST_TESTE.publicar_disponibilidade(DISP_GZ, "teste")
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
c = A.app.test_client()
res = []
def ok(nome, cond): res.append((nome, bool(cond))); print(("OK  " if cond else "FALHOU ") + nome)
def csrf(cl):
    h = cl.get("/login").get_data(as_text=True)
    return re.search(r'name="csrf" value="([^"]+)"', h).group(1)

r = c.get("/"); ok("sem login, / redireciona para /login", r.status_code == 302 and r.headers["Location"].endswith("/login"))
r = c.get("/login"); ok("tela de login abre (200) com logo e CSRF", r.status_code == 200 and b"<svg" in r.data and b'name="csrf"' in r.data)
ok("tela de login não contém dados do painel", b"const DATA" not in r.data)
r = c.post("/login", data={"usuario": "teste.igam", "senha": senha}); ok("login sem token CSRF é recusado (400)", r.status_code == 400)
t = csrf(c); r = c.post("/login", data={"csrf": t, "usuario": "teste.igam", "senha": "errada-123456"})
ok("senha errada: 401 e mensagem genérica", r.status_code == 401 and "Usuário ou senha incorretos".encode() in r.data)
t = csrf(c); r = c.post("/login", data={"csrf": t, "usuario": "naoexiste", "senha": "qualquer-123"})
ok("usuário inexistente: mesma mensagem genérica", r.status_code == 401 and "Usuário ou senha incorretos".encode() in r.data)
t = csrf(c); r = c.post("/login", data={"csrf": t, "usuario": "teste.igam", "senha": senha})
ok("login correto redireciona para o painel", r.status_code == 302 and r.headers["Location"].endswith("/"))
ck = "; ".join(r.headers.getlist("Set-Cookie"))
ok("cookie de sessão HttpOnly e SameSite", "HttpOnly" in ck and "SameSite=Lax" in ck)
r = c.get("/"); body = r.get_data(as_text=True)
ok("painel entregue após login (dados presentes)", r.status_code == 200 and "const DATA={" in body)
ok("botão Sair presente", 'action="/sair"' in body)
ok("nome do usuário escapado (sem HTML injetado)", "Usuário &lt;b&gt;Teste&lt;/b&gt;" in body and "<b>Teste</b>" not in body)
h = r.headers
ok("cabeçalhos de segurança", h.get("Cache-Control") == "no-store" and h.get("X-Frame-Options") == "DENY" and "frame-ancestors 'none'" in h.get("Content-Security-Policy", "") and h.get("X-Content-Type-Options") == "nosniff")
_n = re.search(r"script-src 'nonce-([^']+)'", h.get("Content-Security-Policy", ""))
ok("CSP sem 'unsafe-inline' nos scripts; o script do painel leva o nonce da resposta",
   _n and "script-src 'unsafe-inline'" not in h["Content-Security-Policy"] and f'<script nonce="{_n.group(1)}"' in body and body.count("<script") == body.count("<script nonce="))
ok("nonce muda a cada resposta", _n and _n.group(1) not in c.get("/").headers.get("Content-Security-Policy", ""))
# sessão parada além do limite de inatividade cai
with c.session_transaction() as _s: _s["visto_em"] = time.time() - A.INATIVIDADE - 5
ok("sessão inativa além do limite volta ao login", c.get("/").status_code == 302)
t = csrf(c); c.post("/login", data={"csrf": t, "usuario": "teste.igam", "senha": senha}); body = c.get("/").get_data(as_text=True)
for p in ["/Painel_Efluente_CorpoReceptor.html", "/instance/usuarios.json", "/static/x", "/../usuarios.json", "/servidor/app.py"]:
    ok(f"caminho {p} não é servido", c.get(p).status_code == 404)
r = c.post("/sair", data={}); ok("sair sem CSRF é recusado", r.status_code == 400)
t = re.search(r'name="csrf" value="([^"]+)"', body).group(1)
r = c.post("/sair", data={"csrf": t}); ok("sair encerra a sessão", r.status_code == 302 and c.get("/").status_code == 302)
# troca de senha derruba sessão aberta
c2 = A.app.test_client(); t = csrf(c2); c2.post("/login", data={"csrf": t, "usuario": "teste.igam", "senha": senha})
ok("segunda sessão ativa", c2.get("/").status_code == 200)
senha2 = secrets.token_urlsafe(18); print(cli("senha", "teste.igam", stdin=senha2 + "\n"))
ok("troca de senha derruba a sessão aberta", c2.get("/").status_code == 302)
# desativado não entra
print(cli("desativar", "teste.igam"))
c3 = A.app.test_client(); t = csrf(c3); r = c3.post("/login", data={"csrf": t, "usuario": "teste.igam", "senha": senha2})
ok("usuário desativado não entra", r.status_code == 401)
print(cli("ativar", "teste.igam"))
# sessão expirada
c4 = A.app.test_client(); t = csrf(c4); c4.post("/login", data={"csrf": t, "usuario": "teste.igam", "senha": senha2})
with c4.session_transaction() as s: s["login_em"] = time.time() - 9 * 3600
ok("sessão com mais de 8 h expira", c4.get("/").status_code == 302)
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
ok("senha inicial com mais de 7 dias não entra (403, pede nova)", _r.status_code == 403 and "expirou" in _r.get_data(as_text=True) and _cx.get("/").status_code == 302)
_t = csrf(_cx); _r = _cx.post("/login", data={"csrf": _t, "usuario": "ciclano.x@ambientalpro.com.br", "senha": "errada-123456"})
ok("senha errada em conta com inicial vencida: mensagem genérica", _r.status_code == 401)
ok("listar mostra senha inicial expirada", "EXPIRADA" in cli("listar")[1])
ok("lote cria usuários em minúsculas com troca obrigatória", U.get("fulana.teste@meioambiente.mg.gov.br", {}).get("trocar_senha") is True and "ciclano.x@ambientalpro.com.br" in U)
ok("nome montado a partir do e-mail", U["fulana.teste@meioambiente.mg.gov.br"]["nome"] == "Fulana Teste")
limpar_tentativas()
c6 = A.app.test_client(); t = csrf(c6)
r = c6.post("/login", data={"csrf": t, "usuario": "FULANA.TESTE@meioambiente.mg.gov.br", "senha": inicial})
ok("login com e-mail em maiúsculas funciona e leva à troca de senha", r.status_code == 302 and r.headers["Location"].endswith("/trocar-senha"))
r = c6.get("/"); ok("painel bloqueado até trocar a senha", r.status_code == 302 and r.headers["Location"].endswith("/trocar-senha"))
r = c6.get("/trocar-senha"); tt = r.get_data(as_text=True)
ok("tela de troca avisa que é primeiro acesso", r.status_code == 200 and "primeiro acesso" in tt and "const DATA" not in tt)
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
ok("painel abre depois da troca", c6.get("/").status_code == 200)
U = A.ST.listar_usuarios()
ok("marca de primeiro acesso removida", U["fulana.teste@meioambiente.mg.gov.br"]["trocar_senha"] is False)
c7 = A.app.test_client(); t7 = csrf(c7)
ok("senha inicial não funciona mais", c7.post("/login", data={"csrf": t7, "usuario": "fulana.teste@meioambiente.mg.gov.br", "senha": inicial}).status_code == 401)
# ---------------- painel de disponibilidade: mesmo login ----------------
r = A.app.test_client().get("/disponibilidade")
ok("disponibilidade sem login vai para o login", r.status_code == 302 and "/login" in r.headers["Location"])
r = c6.get("/disponibilidade"); b = r.get_data(as_text=True)
ok("disponibilidade abre logado, com Sair e link para o outro painel", r.status_code == 200 and "DISP_FICTICIO" in b and "/sair" in b and 'href="/"' in b)
ok("página de disponibilidade vai sem dados e com nonce nos dois scripts", len(re.findall(r'<script nonce="[^"]+"', b)) == 2 and DISP_GZ.hex()[:40] not in b)
ok("painel principal mostra link para disponibilidade", 'href="/disponibilidade"' in c6.get("/").get_data(as_text=True))
csp = r.headers.get("Content-Security-Policy", "")
ok("disponibilidade sai com os cabeçalhos de segurança", "frame-ancestors 'none'" in csp and r.headers.get("Cache-Control") == "no-store")
ok("só a página de disponibilidade pode buscar no próprio servidor (connect-src)", "connect-src 'self'" in csp and "connect-src 'none'" in c6.get("/").headers.get("Content-Security-Policy", ""))
# dados em partes
anon = A.app.test_client()
ok("dados de disponibilidade sem login: 401 e nada de dados", anon.get("/disponibilidade/dados").status_code == 401)
r = c6.get("/disponibilidade/dados"); m = r.get_json() or {}
ok("manifesto: versão = SHA-256, 3+ partes, tamanho certo", r.status_code == 200 and m.get("partes") == -(-len(DISP_GZ) // 1000) >= 3 and m.get("bytes") == len(DISP_GZ)
   and hashlib.sha256(DISP_GZ).hexdigest().startswith(m.get("versao", "x")))
partes = [c6.get(f"/disponibilidade/dados/{m.get('versao')}/{n}") for n in range(m.get("partes", 0))]
ok("as partes juntas são exatamente os dados publicados", b"".join(p.get_data() for p in partes) == DISP_GZ and all(p.status_code == 200 for p in partes))
ok("cada parte sai sem cache e como binário", all(p.headers.get("Cache-Control") == "no-store" and p.mimetype == "application/octet-stream" for p in partes))
ok("parte sem login: 401", anon.get(f"/disponibilidade/dados/{m.get('versao')}/0").status_code == 401)
ok("versão errada, parte inexistente ou formato inválido: 404",
   c6.get("/disponibilidade/dados/" + "0" * 32 + "/0").status_code == 404 and c6.get(f"/disponibilidade/dados/{m.get('versao')}/{m.get('partes', 0)}").status_code == 404
   and c6.get("/disponibilidade/dados/..%2f..%2fsecret_key/0").status_code == 404)
if MODO == "supabase":
    ok("publicação nova apagou as partes da versão anterior", {l["versao"] for l in FAKE.t["disponibilidade_partes"]} == {m.get("versao")})
    ok("chave pública: tabela de disponibilidade sem acesso (RLS na migração)",
       "disponibilidade_partes enable row level security" in open(os.path.join(os.path.dirname(SRV), "..", "supabase", "migrations", "20261215120000_disponibilidade_partes.sql"), encoding="utf-8").read())

# ---------------- mapa do enquadramento: mesmo login ----------------
r = A.app.test_client().get("/enquadramento")
ok("enquadramento sem login vai para o login", r.status_code == 302 and "/login" in r.headers["Location"])
r = c6.get("/enquadramento"); b = r.get_data(as_text=True)
ok("enquadramento abre logado, com Sair e links para os outros dois painéis",
   r.status_code == 200 and "ENQ_FICTICIO" in b and "/sair" in b and 'href="/"' in b and 'href="/disponibilidade"' in b and 'href="/enquadramento"' not in b)
ok("página do enquadramento com nonce nos dois scripts (Leaflet e mapa)", len(re.findall(r'<script nonce="[^"]+"', b)) == 2)
csp = r.headers.get("Content-Security-Policy", "")
ok("CSP do painel dos PEEs libera só o mapa-base, o GeoServer e o Leaflet, e só busca dados no próprio servidor",
   "img-src 'self' data: https://tile.openstreetmap.org https://geoserver.meioambiente.mg.gov.br https://unpkg.com;" in csp
   and "https://unpkg.com;" in csp.split("style-src")[1] and "connect-src 'self'" in csp and "frame-ancestors 'none'" in csp)
ok("página do painel dos PEEs leva o token CSRF da sessão e o limite de anexo", 'name="csrf" content="__CSRF__"' not in b
   and re.search(r'name="csrf" content="[A-Za-z0-9_-]{20,}"', b) and 'name="anexo-mb" content="1"' in b)
ok("os outros painéis não ganham as origens do mapa", "openstreetmap" not in c6.get("/").headers.get("Content-Security-Policy", "")
   and "openstreetmap" not in c6.get("/disponibilidade").headers.get("Content-Security-Policy", ""))
ok("painel principal e disponibilidade mostram link para o enquadramento",
   'href="/enquadramento"' in c6.get("/").get_data(as_text=True) and 'href="/enquadramento"' in c6.get("/disponibilidade").get_data(as_text=True))

# ---------------- painel dos PEEs: comprovações, validação, anexos e permissões ----------------
def token_pee(cl):
    return re.search(r'name="csrf" content="([^"]+)"', cl.get("/enquadramento").get_data(as_text=True)).group(1)
def put(cl, tok, col, chave, d):
    return cl.put(f"/enquadramento/api/doc/{col}/{chave}", json=d, headers={"X-CSRF": tok})
print(cli("gestor", "teste.igam", "sim"))
limpar_tentativas(); cg = A.app.test_client(); t = csrf(cg); cg.post("/login", data={"csrf": t, "usuario": "teste.igam", "senha": senha2})
tg, tf = token_pee(cg), token_pee(c6)        # gestor (teste.igam) e técnica comum (fulana)
ok("dados do painel dos PEEs sem login: 401", all(anon.get(u).status_code == 401 for u in
   ("/enquadramento/catalogo.json", "/enquadramento/mapa/DO1.json", "/enquadramento/api/estado", "/enquadramento/anexos/" + "0" * 32)))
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
# comprovação
reg = {"acao": "DO1-ficticia-CU", "nivel": 0.5, "data": "2026-01-10", "desc": "Licença de instalação emitida", "autor": "outra.pessoa",
       "criado": 1, "bacia": "XX9", "arquivos": [{"id": an.get("id"), "url": "https://malicioso.example/x"}]}
ok("comprovação sem CSRF é recusada (400)", c6.put("/enquadramento/api/doc/registros/rteste001", json=reg).status_code == 400)
r = put(c6, tf, "registros", "rteste001", reg); d = (r.get_json() or {}).get("doc", {})
ok("comprovação gravada com autor, bacia, data e link do anexo definidos pelo servidor",
   r.status_code == 200 and d.get("autor") == "fulana.teste@meioambiente.mg.gov.br" and d.get("bacia") == "DO1" and d.get("criado", 0) > 1
   and d["arquivos"][0]["url"] == f"/enquadramento/anexos/{an.get('id')}" and d["arquivos"][0]["nome"] == "laudox.pdf")
ok("comprovação repetida (mesmo código) é recusada (409)", put(c6, tf, "registros", "rteste001", reg).status_code == 409)
ok("comprovação de ação inexistente, nível inválido ou data futura é recusada",
   put(c6, tf, "registros", "rteste002", {**reg, "acao": "nao-existe"}).status_code == 400
   and put(c6, tf, "registros", "rteste003", {**reg, "nivel": 0.6}).status_code == 400
   and put(c6, tf, "registros", "rteste004", {**reg, "data": "2999-01-01"}).status_code == 400)
ok("anexo de outra pessoa não pode ser usado na comprovação", put(cg, tg, "registros", "rteste005", reg).status_code == 400)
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
ok("depois disso a técnica valida", put(c6, tf, "validacoes", "rteste001", val).status_code == 200
   and c6.get("/enquadramento/api/estado").get_json()["eu"]["validador"] is True)
ok("gestor grava ajuste e síntese", put(cg, tg, "ajustes", "DO1-ficticia-CU", {"prazo": 2031, "naoExec": False, "obs": "repactuado"}).status_code == 200
   and put(cg, tg, "analises", "DO1", {"c": "constatações", "r": "recomendações"}).status_code == 200
   and put(cg, tg, "ajustes", "DO1-ficticia-CU", {"prazo": 1900}).status_code == 400)
r = put(c6, tf, "registros", "rteste006", {**reg, "arquivos": []})
ok("técnica apaga a própria comprovação ainda não validada", r.status_code == 200
   and c6.delete("/enquadramento/api/doc/registros/rteste006", headers={"X-CSRF": tf}).status_code == 200)
ok("gestor apaga qualquer comprovação (e a validação dela)", cg.delete("/enquadramento/api/doc/registros/rteste001", headers={"X-CSRF": tg}).status_code == 200
   and "rteste001" not in json.dumps(cg.get("/enquadramento/api/estado").get_json()["colecoes"]))
ok("busca de usuários só para o gestor", c6.get("/enquadramento/api/usuarios?q=fulana").status_code == 403
   and cg.get("/enquadramento/api/usuarios?q=fulana").get_json()["usuarios"][0]["id"] == "fulana.teste@meioambiente.mg.gov.br")
if MODO == "supabase":
    ok("chave pública: tabelas do painel dos PEEs sem acesso (RLS na migração)",
       all(x in open(os.path.join(os.path.dirname(SRV), "..", "supabase", "migrations", "20261216120000_pee_docs.sql"), encoding="utf-8").read()
           for x in ("pee_docs enable row level security", "pee_anexos enable row level security")))

# ---------------- cookie copiado antes de sair não vale mais ----------------
cookie = c6.get_cookie("painel_sessao").value
body = c6.get("/").get_data(as_text=True); t = re.search(r'name="csrf" value="([^"]+)"', body).group(1)
c6.post("/sair", data={"csrf": t})
c8 = A.app.test_client(); c8.set_cookie("painel_sessao", cookie)
ok("cookie copiado antes do Sair não abre o painel", c8.get("/").status_code == 302)
ok("cookie copiado antes do Sair não baixa dados de disponibilidade", c8.get("/disponibilidade/dados").status_code == 401)
ok("cookie copiado antes do Sair não abre o mapa do enquadramento", c8.get("/enquadramento").status_code == 302)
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
    ok("Supabase: usuários, tentativas e dados vêm das tabelas", {"usuarios", "tentativas_login", "painel_dados"} <= tabs)
    n = len([1 for m, t in FAKE.chamadas if m == "GET" and t == "painel_dados"])
    c9 = A.app.test_client(); limpar_tentativas(); t9 = csrf(c9)
    c9.post("/login", data={"csrf": t9, "usuario": "teste.igam", "senha": senha2})
    antes = len([1 for m, t in FAKE.chamadas if t == "painel_dados" and m == "GET"]); c9.get("/"); c9.get("/")
    depois = len([1 for m, t in FAKE.chamadas if t == "painel_dados" and m == "GET"])
    ok("Supabase: dados do painel em cache (2 aberturas = só 2 consultas leves de versão)", depois - antes == 2)
import shutil; shutil.rmtree(tmp)
print(f"\n{sum(r for _, r in res)}/{len(res)} testes passaram")
sys.exit(0 if all(r for _, r in res) else 1)
