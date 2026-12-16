# -*- coding: utf-8 -*-
"""Servidor do Painel Corpo Receptor com login (usuário e senha).

O painel só é entregue depois do login. O HTML no repositório não tem dados
(`painel_sem_dados.html`); os dados vêm do armazenamento (Supabase em produção,
arquivo local no computador) e são juntados ao HTML só para quem está logado.

Variáveis de ambiente:
  SUPABASE_URL, SUPABASE_SECRET_KEY  usam o Supabase (sem elas: arquivos em instance/); chave sb_secret_…
  PAINEL_SECRET_KEY   chave das sessões (obrigatória na Vercel; no computador é gerada em instance/)
  PAINEL_HTTPS=1      cookie Secure + HSTS (obrigatório online)
  PAINEL_PROXY=1      atrás de proxy (Vercel, Caddy, Nginx): usa o IP real no limite de tentativas
  PAINEL_SESSAO_HORAS duração máxima da sessão (padrão: 8)
  PAINEL_INATIVIDADE_MIN  encerra a sessão após esse tempo sem uso (padrão: 30)

Painel de Disponibilidade Hídrica (/disponibilidade): a página vai sem dados; depois do login o
navegador baixa os dados compactados em partes (/disponibilidade/dados), do arquivo
instance/disponibilidade_dados.json.gz ou, online, da tabela disponibilidade_partes do Supabase.

Painel dos PEEs (/enquadramento): acompanhamento das ações dos Programas de Efetivação do Enquadramento,
com o mapa dos trechos da DO1. Página (enquadramento.html), catálogo de ações (enquadramento_catalogo.json) e
traçado dos trechos (enquadramento_mapa_DO1.json, de enquadramento/build_mapa_enquadramento.py) vão para o Git:
são dados públicos dos estudos. Comprovações, validações, ajustes e anexos são gravados pelo servidor
(/enquadramento/api/...), com as regras de pee.py. O mapa-base (OpenStreetMap), a camada de classes
(GeoServer do Sisema) e o Leaflet (unpkg, com SRI) vêm da internet.

Rodar localmente:  python painel/servidor/app.py   ->  http://127.0.0.1:8080
"""
import os, re, sys, secrets, time, hashlib, datetime as dt
from flask import Flask, request, session, redirect, url_for, render_template, abort, Response, g
from markupsafe import escape
from werkzeug.security import check_password_hash, generate_password_hash

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
from politica import normalizar_usuario, validar_nova_senha, senha_inicial_expirada
import armazenamento
import pee

INSTANCE = os.path.join(BASE, "instance")
NA_VERCEL = bool(os.environ.get("VERCEL"))
TEMPLATE_PAINEL = os.environ.get("PAINEL_TEMPLATE", os.path.join(BASE, "painel_sem_dados.html"))
# Painel de Disponibilidade Hídrica: página sem dados (gerada por disponibilidade/build_disponibilidade.py, vai para o Git)
DISP_TEMPLATE = os.environ.get("PAINEL_DISP_TEMPLATE", os.path.join(BASE, "disponibilidade_sem_dados.html"))
# Mapa de Efetivação do Enquadramento (gerado por enquadramento/build_mapa_enquadramento.py, vai para o Git)
ENQ_TEMPLATE = os.environ.get("PAINEL_ENQ_TEMPLATE", os.path.join(BASE, "enquadramento.html"))
ENQ_CATALOGO = os.environ.get("PAINEL_ENQ_CATALOGO", os.path.join(BASE, "enquadramento_catalogo.json"))
ENQ_MAPAS = os.environ.get("PAINEL_ENQ_MAPAS", BASE)          # enquadramento_mapa_<bacia>.json
CAT = pee.Catalogo(ENQ_CATALOGO)
# anexos das comprovações: a Vercel recusa envios acima de 4,5 MB
ANEXO_MAX = int(float(os.environ.get("PAINEL_ANEXO_MAX_MB", "4" if os.environ.get("VERCEL") else "32")) * 1024 * 1024)
# o que o mapa busca fora do servidor (somado à CSP só na página /enquadramento)
ENQ_ESTILOS = "https://unpkg.com"
# mapa-base do OpenStreetMap: os pedidos de mapa levam a origem do painel (Referer), como exige a política de uso do OSM
ENQ_IMAGENS = "https://tile.openstreetmap.org https://geoserver.meioambiente.mg.gov.br https://unpkg.com"
VERSAO_OK = re.compile(r"[0-9a-f]{32}")
HORAS = float(os.environ.get("PAINEL_SESSAO_HORAS", "8"))
INATIVIDADE = float(os.environ.get("PAINEL_INATIVIDADE_MIN", "30")) * 60
ST = armazenamento.criar()

def _secret_key():
    k = os.environ.get("PAINEL_SECRET_KEY")
    if k:
        if len(k) < 32:
            raise RuntimeError("PAINEL_SECRET_KEY curta: use 64 caracteres aleatórios (secrets.token_hex(32)).")
        return k
    if NA_VERCEL:
        raise RuntimeError("Defina PAINEL_SECRET_KEY nas variáveis de ambiente da Vercel.")
    os.makedirs(INSTANCE, exist_ok=True)
    p = os.path.join(INSTANCE, "secret_key")
    if not os.path.exists(p):
        with open(p, "w", encoding="utf-8") as f:
            f.write(secrets.token_hex(32))
        try: os.chmod(p, 0o600)
        except OSError: pass
    return open(p, encoding="utf-8").read().strip()

app = Flask(__name__, template_folder=os.path.join(BASE, "templates"), static_folder=None)
if os.environ.get("PAINEL_PROXY") == "1":
    from werkzeug.middleware.proxy_fix import ProxyFix
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
app.config.update(
    SECRET_KEY=_secret_key(),
    SESSION_COOKIE_NAME="painel_sessao",
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("PAINEL_HTTPS") == "1",
    PERMANENT_SESSION_LIFETIME=dt.timedelta(hours=HORAS),
    MAX_CONTENT_LENGTH=16 * 1024,
)
if NA_VERCEL and not app.config["SESSION_COOKIE_SECURE"]:
    raise RuntimeError("Na Vercel, defina PAINEL_HTTPS=1.")
if NA_VERCEL and ST.tipo != "supabase":
    raise RuntimeError("Na Vercel, defina SUPABASE_URL e SUPABASE_SECRET_KEY (o disco da Vercel não guarda usuários).")

# ------------------------------------------------------------------ usuários
USUARIO_OK = re.compile(r"[a-z0-9._@+-]{3,64}")
# hash fictício: mantém o tempo de resposta igual quando o usuário não existe
_HASH_FALSO = "scrypt:32768:8:1$x0x0x0x0x0x0x0x0$" + "0" * 128

def obter(u):
    return ST.obter_usuario(u) if u and USUARIO_OK.fullmatch(u) else None

def autenticar(usuario, senha):
    u = obter(normalizar_usuario(usuario))
    ativo = bool(u and u.get("ativo", True))
    ok = check_password_hash(u["hash"] if ativo else _HASH_FALSO, senha)
    return ativo and ok, (u or {})

# ------------------------------------------------------------------ limite de tentativas
# 5 erros num mesmo usuário, ou 30 vindos de um mesmo endereço de rede (vários servidores
# do Igam podem sair pelo mesmo IP), bloqueiam novas tentativas por 15 minutos.
JANELA = 15 * 60
MAX_FALHAS = {"u": 5, "ip": 30}

def _chaves(usuario):
    ip = ["ip:" + (request.remote_addr or "?")]
    # nome fora do formato não vira chave no banco: conta só no limite do endereço de rede
    return ip + ["u:" + usuario.lower()] if USUARIO_OK.fullmatch(usuario or "") else ip

def rotulo(usuario):
    """Identifica o usuário nos logs sem gravar o e-mail (LGPD): prefixo do SHA-256."""
    return "u#" + hashlib.sha256((usuario or "").encode()).hexdigest()[:12]

def bloqueado(usuario):
    return any(ST.contar_falhas(k, JANELA) >= MAX_FALHAS[k.split(":")[0]] for k in _chaves(usuario))

def registrar_falha(usuario):
    for k in _chaves(usuario):
        ST.registrar_falha(k)

def limpar_falhas(usuario):
    ST.limpar_falhas("u:" + usuario.lower())   # o contador do IP continua

# ------------------------------------------------------------------ CSRF (token na sessão)
def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]

def checar_csrf():
    t = request.form.get("csrf", "") or request.headers.get("X-CSRF", "")
    if not t or not secrets.compare_digest(t, session.get("csrf", "")):
        abort(400)

app.jinja_env.globals["csrf_token"] = csrf_token

# ------------------------------------------------------------------ sessão
def usuario_logado():
    """Devolve (usuario, registro) da sessão válida, ou (None, None)."""
    u = session.get("usuario")
    agora = time.time()
    if not u or agora - session.get("login_em", 0) > HORAS * 3600:
        return None, None
    if agora - session.get("visto_em", session.get("login_em", 0)) > INATIVIDADE:
        return None, None   # parado tempo demais
    reg = obter(u)
    if not reg or not reg.get("ativo", True) or reg.get("versao", 0) != session.get("versao"):
        return None, None   # removido, desativado ou senha trocada
    if not reg.get("sid") or not secrets.compare_digest(reg.get("sid", ""), session.get("sid", "")):
        return None, None   # clicou em Sair: cópias antigas do cookie deixam de valer
    if agora - session.get("visto_em", 0) > 60:   # renova o relógio de inatividade (no máx. 1x/min)
        session["visto_em"] = agora
    return u, reg

# ------------------------------------------------------------------ painel (HTML sem dados + dados do armazenamento)
_cache_tpl = {"mtime": None, "html": None}

def painel_template():
    m = os.path.getmtime(TEMPLATE_PAINEL)
    if _cache_tpl["mtime"] != m:
        with open(TEMPLATE_PAINEL, encoding="utf-8") as f:
            _cache_tpl["html"] = f.read()
        _cache_tpl["mtime"] = m
    return _cache_tpl["html"]

def com_nonce(html, n):
    """Marca os <script> do painel com o nonce desta resposta (a CSP só executa scripts com ele)."""
    return html.replace("<script", f'<script nonce="{g.nonce}"', n)

def painel_html():
    _, dados = ST.dados_painel()
    # nonce antes de juntar os dados, para não tocar no conteúdo deles
    return com_nonce(painel_template(), 1).replace("/*__DATA__*/null", dados.replace("</", "<\\/"), 1)

def tem_corpo_receptor():
    """Sem consulta extra: no modo arquivo olha se o arquivo existe; no Supabase, assume que sim."""
    caminho = getattr(ST, "dados_path", None)
    return os.path.exists(caminho) if caminho else True

def tem_disponibilidade():
    """Página no servidor e, no modo arquivo, dados gerados (no Supabase, assume que sim, como o outro painel)."""
    if not os.path.exists(DISP_TEMPLATE):
        return False
    caminho = getattr(ST, "disp_path", None)
    return os.path.exists(caminho) if caminho else True

def tem_enquadramento():
    return os.path.exists(ENQ_TEMPLATE)

_caches = {}

def ler_pagina(caminho):
    """Conteúdo do arquivo, relido só quando ele muda."""
    m = os.path.getmtime(caminho)
    c = _caches.get(caminho)
    if not c or c[0] != m:
        with open(caminho, encoding="utf-8") as f:
            c = _caches[caminho] = (m, f.read())
    return c[1]

def disponibilidade_html():
    return ler_pagina(DISP_TEMPLATE)

def enquadramento_html():
    return ler_pagina(ENQ_TEMPLATE)

def outros_paineis(atual):
    """Links para os painéis disponíveis neste servidor, menos o que está aberto."""
    todos = [("/", "Efluente e corpo receptor", tem_corpo_receptor),
             ("/disponibilidade", "Disponibilidade hídrica", tem_disponibilidade),
             ("/enquadramento", "Efetivação do enquadramento", tem_enquadramento)]
    return [(href, nome) for href, nome, tem in todos if href != atual and tem()]

def logado_para_dados():
    """Para as rotas de dados (chamadas pelo navegador): usuário logado e sem troca de senha pendente."""
    u, reg = usuario_logado()
    return bool(u and not reg.get("trocar_senha"))

def barra_sessao(u, reg, outros=()):
    """Nome do usuário, links para os outros painéis, Trocar senha e Sair."""
    nome = escape(reg.get("nome") or u)
    links = "".join(f'<a href="{href}">{escape(rotulo)}</a>' for href, rotulo in outros)
    return (f'<nav class="sessao" aria-label="Sessão"><span>{nome}</span>{links}<a href="/trocar-senha">Trocar senha</a>'
            f'<form method="post" action="/sair"><input type="hidden" name="csrf" value="{escape(csrf_token())}">'
            f'<button class="btn" type="submit">Sair</button></form></nav>')

def exigir_login():
    """(usuario, registro) ou uma resposta de redirecionamento (login / troca obrigatória)."""
    u, reg = usuario_logado()
    if not u:
        session.clear()
        return None, redirect(url_for("login"))
    if reg.get("trocar_senha"):          # primeiro acesso: o painel só abre depois da troca
        return None, redirect(url_for("trocar_senha"))
    return (u, reg), None

# ------------------------------------------------------------------ rotas
@app.get("/login")
def login():
    if usuario_logado()[0]:
        return redirect(url_for("painel"))
    return render_template("login.html", erro=None)

@app.post("/login")
def login_post():
    checar_csrf()
    usuario = normalizar_usuario(request.form.get("usuario"))[:64]   # e-mail: maiúsculas não importam
    senha = (request.form.get("senha") or "")[:256]
    if bloqueado(usuario):
        app.logger.warning("login bloqueado: usuario=%s ip=%s", rotulo(usuario), request.remote_addr)
        return render_template("login.html", erro="Muitas tentativas. Aguarde 15 minutos e tente de novo."), 429
    ok, reg = autenticar(usuario, senha)
    if not ok:
        registrar_falha(usuario)
        app.logger.warning("falha de login: usuario=%s ip=%s", rotulo(usuario), request.remote_addr)
        return render_template("login.html", erro="Usuário ou senha incorretos."), 401
    limpar_falhas(usuario)
    if senha_inicial_expirada(reg):     # só quem acertou a senha chega aqui: não revela se o e-mail existe
        app.logger.info("senha inicial expirada: usuario=%s", rotulo(usuario))
        return render_template("login.html", erro="Sua senha inicial expirou. Peça uma nova ao administrador do painel."), 403
    session.clear()                      # evita fixação de sessão
    session.permanent = True
    sid = reg.get("sid")
    if not sid:
        sid = secrets.token_urlsafe(24)
        ST.atualizar_usuario(usuario, sid=sid)
    session.update(usuario=usuario, login_em=time.time(), visto_em=time.time(), versao=reg.get("versao", 0), sid=sid)
    csrf_token()
    app.logger.info("login: usuario=%s ip=%s", rotulo(usuario), request.remote_addr)
    return redirect(url_for("trocar_senha" if reg.get("trocar_senha") else "painel"))

def _tela_troca(u, reg, erro=None, status=200):
    return render_template("trocar_senha.html", erro=erro, obrigatoria=bool(reg.get("trocar_senha")),
                           nome=reg.get("nome") or u), status

@app.get("/trocar-senha")
def trocar_senha():
    u, reg = usuario_logado()
    if not u:
        session.clear()
        return redirect(url_for("login"))
    return _tela_troca(u, reg)

@app.post("/trocar-senha")
def trocar_senha_post():
    checar_csrf()
    u, reg = usuario_logado()
    if not u:
        session.clear()
        return redirect(url_for("login"))
    atual = (request.form.get("atual") or "")[:256]
    nova = (request.form.get("nova") or "")[:256]
    conf = (request.form.get("confirma") or "")[:256]
    if bloqueado(u):
        return _tela_troca(u, reg, "Muitas tentativas. Aguarde 15 minutos e tente de novo.", 429)
    if not check_password_hash(reg.get("hash") or _HASH_FALSO, atual):
        registrar_falha(u)
        return _tela_troca(u, reg, "A senha atual está incorreta.", 400)
    if nova != conf:
        return _tela_troca(u, reg, "A confirmação não confere com a nova senha.", 400)
    erro = validar_nova_senha(u, nova, reg.get("hash"))
    if erro:
        return _tela_troca(u, reg, erro, 400)
    versao = reg.get("versao", 0) + 1
    ST.atualizar_usuario(u, hash=generate_password_hash(nova), trocar_senha=False, versao=versao,
                         senha_em=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"))
    session["versao"] = versao          # mantém esta sessão; outras sessões do usuário caem
    session["login_em"] = time.time()
    app.logger.info("senha trocada: usuario=%s ip=%s", rotulo(u), request.remote_addr)
    return redirect(url_for("painel"))

@app.post("/sair")
def sair():
    checar_csrf()
    u, _ = usuario_logado()
    if u:   # troca o identificador da sessão: qualquer cópia do cookie para de funcionar
        ST.atualizar_usuario(u, sid=secrets.token_urlsafe(24))
    session.clear()
    return redirect(url_for("login"))

@app.get("/")
def painel():
    ok, resp = exigir_login()
    if resp:
        return resp
    u, reg = ok
    if not tem_corpo_receptor():   # sem dados do corpo receptor aqui: abre o primeiro outro painel que houver
        if tem_disponibilidade():
            return redirect(url_for("disponibilidade"))
        if tem_enquadramento():
            return redirect(url_for("enquadramento"))
    html = painel_html().replace("<!--__SESSAO__-->", barra_sessao(u, reg, outros_paineis("/")), 1)
    return Response(html, mimetype="text/html")

@app.get("/disponibilidade")
def disponibilidade():
    ok, resp = exigir_login()
    if resp:
        return resp
    u, reg = ok
    if not tem_disponibilidade():
        return Response("Painel de disponibilidade ainda não gerado neste servidor "
                        "(rode disponibilidade/build_disponibilidade.py).", status=503, mimetype="text/plain")
    html = com_nonce(disponibilidade_html(), 2).replace("<!--__SESSAO__-->", barra_sessao(u, reg, outros_paineis("/disponibilidade")), 1)
    g.connect = "'self'"     # esta página baixa os dados do próprio servidor
    return Response(html, mimetype="text/html")

@app.get("/disponibilidade/dados")
def disponibilidade_manifesto():
    if not logado_para_dados():
        return {"erro": "sessão expirada"}, 401
    m = ST.disp_manifesto()
    if not m:
        return {"erro": "dados de disponibilidade ainda não publicados"}, 503
    return m

@app.get("/disponibilidade/dados/<versao>/<int:n>")
def disponibilidade_parte(versao, n):
    if not logado_para_dados():
        return {"erro": "sessão expirada"}, 401
    if not VERSAO_OK.fullmatch(versao) or n > 64:
        abort(404)
    b = ST.disp_parte(versao, n)
    if b is None:
        abort(404)   # versão trocada no meio do download: o navegador recomeça
    return Response(b, mimetype="application/octet-stream")

@app.get("/enquadramento")
def enquadramento():
    ok, resp = exigir_login()
    if resp:
        return resp
    u, reg = ok
    if not tem_enquadramento():
        return Response("Painel do enquadramento não encontrado neste servidor (painel/servidor/enquadramento.html).",
                        status=503, mimetype="text/plain")
    # 2 scripts: o Leaflet (unpkg, com SRI) e o do painel
    html = (com_nonce(enquadramento_html(), 2)
            .replace("<!--__SESSAO__-->", barra_sessao(u, reg, outros_paineis("/enquadramento")), 1)
            .replace("__CSRF__", str(escape(csrf_token())), 1)
            .replace("__ANEXO_MB__", str(ANEXO_MAX // (1024 * 1024)), 1))
    g.connect = "'self'"                       # catálogo, traçado e comprovações vêm do próprio servidor
    g.estilos, g.imagens = ENQ_ESTILOS, ENQ_IMAGENS
    return Response(html, mimetype="text/html")

# ---------- painel dos PEEs: dados e gravações (só logado; gravações com CSRF no cabeçalho X-CSRF)
def _logado_ou_401():
    u, reg = usuario_logado()
    if not u or reg.get("trocar_senha"):
        abort(Response('{"erro":"sessão expirada"}', status=401, mimetype="application/json"))
    return u, reg

def _recusa(e):
    return {"erro": e.msg}, e.status

@app.get("/enquadramento/catalogo.json")
def enquadramento_catalogo():
    _logado_ou_401()
    return Response(ler_pagina(ENQ_CATALOGO), mimetype="application/json")

@app.get("/enquadramento/mapa/<bacia>.json")
def enquadramento_mapa(bacia):
    _logado_ou_401()
    if not re.fullmatch(r"[A-Z]{2}[0-9]", bacia):
        abort(404)
    caminho = os.path.join(ENQ_MAPAS, f"enquadramento_mapa_{bacia}.json")
    if not os.path.exists(caminho):
        abort(404)
    return Response(ler_pagina(caminho), mimetype="application/json")

@app.get("/enquadramento/api/estado")
def enquadramento_estado():
    u, reg = _logado_ou_401()
    docs = ST.pee_listar()
    usuarios = ST.listar_usuarios()
    cfg = docs["config"].get("validacao") or {}
    return {"colecoes": docs,
            "eu": {"id": u, "nome": reg.get("nome") or u, "gestor": bool(reg.get("pee_gestor")),
                   "validador": pee.e_validador(u, reg, cfg)},
            "nomes": {k: (v.get("nome") or k) for k, v in usuarios.items()}}

@app.put("/enquadramento/api/doc/<colecao>/<chave>")
def enquadramento_gravar(colecao, chave):
    request.max_content_length = 256 * 1024
    u, reg = _logado_ou_401()
    checar_csrf()
    if colecao not in armazenamento.COLECOES_PEE or not re.fullmatch(r"[A-Za-z0-9_.-]{1,120}", chave):
        abort(404)
    try:
        doc = pee.preparar(colecao, chave, request.get_json(silent=True), u, reg, ST, CAT)
    except pee.Recusado as e:
        return _recusa(e)
    ST.pee_gravar(colecao, chave, doc)
    return {"ok": True, "doc": doc}

@app.delete("/enquadramento/api/doc/registros/<chave>")
def enquadramento_apagar(chave):
    u, reg = _logado_ou_401()
    checar_csrf()
    try:
        pee.pode_apagar_registro(chave, u, reg, ST)
    except pee.Recusado as e:
        return _recusa(e)
    ST.pee_apagar("registros", chave)
    ST.pee_apagar("validacoes", chave)
    return {"ok": True}

@app.post("/enquadramento/api/anexos")
def enquadramento_anexar():
    request.max_content_length = ANEXO_MAX + 64 * 1024
    u, reg = _logado_ou_401()
    checar_csrf()
    f = request.files.get("arquivo")
    if not f:
        return {"erro": "nenhum arquivo enviado"}, 400
    conteudo = f.read(ANEXO_MAX + 1)
    if len(conteudo) > ANEXO_MAX:
        return {"erro": f"arquivo acima de {ANEXO_MAX // (1024 * 1024)} MB"}, 413
    tipo = pee.tipo_do_arquivo(conteudo)
    if not tipo:
        return {"erro": "envie PDF ou imagem (PNG, JPEG, GIF, WebP)"}, 415
    chave = secrets.token_hex(16)
    meta = {"nome": pee.nome_seguro(f.filename), "tipo": tipo, "autor": u, "em": pee.agora_ms(), "bytes": len(conteudo)}
    ST.anexo_gravar(chave, meta, conteudo)
    return {"id": chave, "url": f"/enquadramento/anexos/{chave}", "contentType": tipo}

@app.get("/enquadramento/anexos/<chave>")
def enquadramento_anexo(chave):
    _logado_ou_401()
    if not pee.CHAVE_ANEXO.fullmatch(chave):
        abort(404)
    r = ST.anexo_obter(chave)
    if not r:
        abort(404)
    meta, conteudo = r
    tipo = meta.get("tipo") if meta.get("tipo") in {t for _, t in pee.TIPOS} | {"image/webp"} else "application/octet-stream"
    resp = Response(conteudo, mimetype=tipo)
    nome = meta.get("nome") or "arquivo"
    from urllib.parse import quote
    resp.headers["Content-Disposition"] = f"inline; filename*=UTF-8''{quote(nome)}"
    g.anexo = True
    return resp

@app.get("/enquadramento/api/usuarios")
def enquadramento_usuarios():
    u, reg = _logado_ou_401()
    if not reg.get("pee_gestor"):
        return {"erro": "só o gestor"}, 403
    q = (request.args.get("q") or "").strip().lower()
    out = [{"id": k, "name": v.get("nome") or k} for k, v in ST.listar_usuarios().items()
           if v.get("ativo", True) and (not q or q in k.lower() or q in (v.get("nome") or "").lower())]
    return {"usuarios": out[:20]}

@app.get("/saude")
def saude():
    return "ok"

@app.before_request
def gerar_nonce():
    g.nonce = secrets.token_urlsafe(18)

def _extra(nome):
    """Origens a mais na CSP, só para a página que pediu (g.estilos / g.imagens)."""
    v = getattr(g, nome, None)
    return " " + v if v else ""

@app.after_request
def cabecalhos(resp):
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["Cache-Control"] = "no-store"
    resp.headers["Content-Security-Policy"] = (
        f"default-src 'none'; script-src 'nonce-{getattr(g, 'nonce', None) or secrets.token_urlsafe(18)}'; style-src 'unsafe-inline' https://fonts.googleapis.com{_extra('estilos')}; "
        f"font-src https://fonts.gstatic.com; img-src 'self' data:{_extra('imagens')}; connect-src {getattr(g, 'connect', None) or "'none'"}; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
    if getattr(g, "anexo", False):   # PDF ou imagem anexada: nada de script, nada de formulário
        resp.headers["Content-Security-Policy"] = "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; sandbox; frame-ancestors 'none'"
    if app.config["SESSION_COOKIE_SECURE"]:
        resp.headers["Strict-Transport-Security"] = "max-age=31536000"
    return resp

if __name__ == "__main__":
    # somente para teste local; online o servidor roda na Vercel (index.py na raiz)
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", "8080")), debug=False)
