# -*- coding: utf-8 -*-
"""Onde ficam usuários, tentativas de login e dados do painel.

- Supabase: quando SUPABASE_URL e SUPABASE_SECRET_KEY (sb_secret_…) estão definidas (Vercel / produção).
- Arquivos locais: caso contrário (instance/usuarios.json, instance/painel_dados.json; tentativas em memória).

A chave secreta só existe no servidor (variável de ambiente). Nunca vai para o navegador nem para o Git.
"""
import os, json, time, random, threading, hashlib, base64, datetime as dt

BASE = os.path.dirname(os.path.abspath(__file__))
INSTANCE = os.path.join(BASE, "instance")
CAMPOS = ("nome", "hash", "ativo", "versao", "sid", "trocar_senha", "criado", "senha_em")

CAMPOS_DATA = ("criado", "senha_em")

# Painel de Disponibilidade Hídrica: os dados (JSON compactado, ~8 MB) são entregues em partes,
# porque a Vercel não devolve respostas acima de 4,5 MB.
PARTE_BYTES = int(os.environ.get("PAINEL_DISP_PARTE", str(3 * 1024 * 1024)))

def versao_de(dados_gz):
    """Versão = início do SHA-256 dos bytes: o navegador confere a integridade com ela."""
    return hashlib.sha256(dados_gz).hexdigest()[:32]

def _valor(campo, v):
    """Só os campos de data podem vir como número (timestamp); bool é subclasse de int e fica como está."""
    if campo in CAMPOS_DATA and isinstance(v, (int, float)) and not isinstance(v, bool):
        return dt.datetime.fromtimestamp(v, dt.timezone.utc).isoformat()
    return v

# =====================================================================================  arquivos locais
class Arquivo:
    tipo = "arquivo"
    def __init__(self, usuarios_path=None, dados_path=None):
        self.usuarios_path = usuarios_path or os.environ.get("PAINEL_USUARIOS", os.path.join(INSTANCE, "usuarios.json"))
        self.dados_path = dados_path or os.environ.get("PAINEL_DADOS", os.path.join(INSTANCE, "painel_dados.json"))
        self.disp_path = os.environ.get("PAINEL_DISP_DADOS", os.path.join(INSTANCE, "disponibilidade_dados.json.gz"))
        self._cache_disp = (None, None, None)
        self._lock = threading.Lock()
        self._falhas = {}

    def _ler(self):
        if not os.path.exists(self.usuarios_path):
            return {"usuarios": {}}
        with open(self.usuarios_path, encoding="utf-8") as f:
            return json.load(f)

    def _gravar(self, d):
        os.makedirs(os.path.dirname(self.usuarios_path), exist_ok=True)
        tmp = self.usuarios_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.usuarios_path)
        try: os.chmod(self.usuarios_path, 0o600)
        except OSError: pass

    def listar_usuarios(self):
        return self._ler().get("usuarios", {})

    def obter_usuario(self, u):
        return self.listar_usuarios().get(u)

    def criar_usuario(self, u, reg):
        with self._lock:
            d = self._ler(); U = d.setdefault("usuarios", {})
            if u in U: return False
            U[u] = reg; self._gravar(d); return True

    def atualizar_usuario(self, u, **campos):
        with self._lock:
            d = self._ler(); U = d.get("usuarios", {})
            if u not in U: return False
            U[u].update(campos); self._gravar(d); return True

    def remover_usuario(self, u):
        with self._lock:
            d = self._ler()
            if d.get("usuarios", {}).pop(u, None) is None: return False
            self._gravar(d); return True

    # tentativas de login (memória do processo)
    def registrar_falha(self, chave):
        with self._lock:
            agora = time.time()
            if len(self._falhas) > 10000:
                for k in [k for k, ts in self._falhas.items() if not ts or agora - ts[-1] > 3600]:
                    self._falhas.pop(k, None)
            self._falhas.setdefault(chave, []).append(agora)

    def contar_falhas(self, chave, janela_s):
        with self._lock:
            agora = time.time()
            ts = [t for t in self._falhas.get(chave, []) if agora - t < janela_s]
            if ts: self._falhas[chave] = ts
            else: self._falhas.pop(chave, None)
            return len(ts)

    def limpar_falhas(self, chave):
        with self._lock:
            self._falhas.pop(chave, None)

    # dados do painel
    def dados_painel(self):
        """Devolve (versão, texto JSON) da versão mais recente dos dados."""
        m = os.path.getmtime(self.dados_path)
        with open(self.dados_path, encoding="utf-8") as f:
            return m, f.read()

    def publicar_dados(self, texto_json, fonte=""):
        os.makedirs(os.path.dirname(self.dados_path), exist_ok=True)
        with open(self.dados_path, "w", encoding="utf-8") as f:
            f.write(texto_json)

    # dados do painel de disponibilidade (arquivo .json.gz gerado por build_disponibilidade.py)
    def _disp_bytes(self):
        m = os.path.getmtime(self.disp_path)
        if self._cache_disp[0] != m:
            with open(self.disp_path, "rb") as f:
                b = f.read()
            self._cache_disp = (m, versao_de(b), b)
        return self._cache_disp[1], self._cache_disp[2]

    def disp_manifesto(self):
        """{"versao", "partes", "bytes"} ou None se não houver dados."""
        if not os.path.exists(self.disp_path):
            return None
        v, b = self._disp_bytes()
        return {"versao": v, "partes": max(1, -(-len(b) // PARTE_BYTES)), "bytes": len(b)}

    def disp_parte(self, versao, n):
        """Bytes da parte n da versão pedida, ou None (versão trocada ou parte inexistente)."""
        if not os.path.exists(self.disp_path):
            return None
        v, b = self._disp_bytes()
        if versao != v or n < 0 or n * PARTE_BYTES >= max(len(b), 1):
            return None
        return b[n * PARTE_BYTES:(n + 1) * PARTE_BYTES]

# =====================================================================================  Supabase (PostgREST)
def chave_secreta():
    """Chave secreta do Supabase: a nova (sb_secret_…) ou, por compatibilidade, a legada service_role."""
    return os.environ.get("SUPABASE_SECRET_KEY") or os.environ.get("SUPABASE_SERVICE_ROLE_KEY")

def cabecalhos_chave(chave):
    """Chaves novas (sb_secret_/sb_publishable_) não são JWT: vão só no cabeçalho apikey
    (como Bearer são recusadas). Chaves legadas (JWT) vão também no Authorization."""
    h = {"apikey": chave}
    if not chave.startswith("sb_"):
        h["Authorization"] = f"Bearer {chave}"
    return h

class Supabase:
    tipo = "supabase"
    def __init__(self, url=None, chave=None, http=None):
        self.url = (url or os.environ["SUPABASE_URL"]).rstrip("/") + "/rest/v1"
        chave = chave or chave_secreta()
        if not chave:
            raise RuntimeError("Defina SUPABASE_SECRET_KEY (chave sb_secret_… do Supabase).")
        if chave.startswith("sb_publishable_"):
            raise RuntimeError("SUPABASE_SECRET_KEY recebeu a chave PÚBLICA (sb_publishable_…). Use a secreta (sb_secret_…).")
        self.h = {**cabecalhos_chave(chave), "Content-Type": "application/json"}
        if http is None:
            import requests
            http = requests.Session()
        self.http = http
        self._cache_dados = (None, None)
        self._cache_partes = {}

    def _r(self, metodo, tabela, params=None, corpo=None, prefer=None):
        h = dict(self.h)
        if prefer: h["Prefer"] = prefer
        r = self.http.request(metodo, f"{self.url}/{tabela}", params=params, json=corpo, headers=h, timeout=15)
        if r.status_code >= 400:
            # o corpo de erro do PostgREST traz só código e mensagem (nunca a chave)
            try:
                e = r.json(); motivo = f"{e.get('code', '')} {e.get('message', '')}".strip()
            except Exception:
                motivo = ""
            dica = {404: " — a tabela não existe: rode a migração em supabase/migrations no SQL Editor",
                    401: " — chave recusada: confira SUPABASE_SECRET_KEY (sb_secret_…)"}.get(r.status_code, "")
            raise RuntimeError(f"Supabase {metodo} {tabela}: HTTP {r.status_code} {motivo}{dica}")
        return r.json() if r.content else None

    @staticmethod
    def _reg(linha):
        return {k: linha.get(k) for k in CAMPOS}

    def listar_usuarios(self):
        linhas = self._r("GET", "usuarios", {"select": "*", "order": "usuario.asc"})
        return {l["usuario"]: self._reg(l) for l in linhas}

    def obter_usuario(self, u):
        linhas = self._r("GET", "usuarios", {"select": "*", "usuario": f"eq.{u}", "limit": "1"})
        return self._reg(linhas[0]) if linhas else None

    def criar_usuario(self, u, reg):
        if self.obter_usuario(u): return False
        corpo = {"usuario": u, **{k: _valor(k, v) for k, v in reg.items() if k in CAMPOS}}
        self._r("POST", "usuarios", corpo=corpo, prefer="return=minimal")
        return True

    def atualizar_usuario(self, u, **campos):
        corpo = {k: _valor(k, v) for k, v in campos.items() if k in CAMPOS}
        linhas = self._r("PATCH", "usuarios", {"usuario": f"eq.{u}"}, corpo, prefer="return=representation")
        return bool(linhas)

    def remover_usuario(self, u):
        linhas = self._r("DELETE", "usuarios", {"usuario": f"eq.{u}"}, prefer="return=representation")
        return bool(linhas)

    def registrar_falha(self, chave):
        self._r("POST", "tentativas_login", corpo={"chave": chave}, prefer="return=minimal")
        if random.random() < 0.05:   # limpeza ocasional de registros com mais de 1 dia
            limite = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=1)).isoformat()
            self._r("DELETE", "tentativas_login", {"em": f"lt.{limite}"}, prefer="return=minimal")

    def contar_falhas(self, chave, janela_s):
        desde = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=janela_s)).isoformat()
        linhas = self._r("GET", "tentativas_login", {"select": "id", "chave": f"eq.{chave}", "em": f"gte.{desde}", "limit": "100"})
        return len(linhas)

    def limpar_falhas(self, chave):
        self._r("DELETE", "tentativas_login", {"chave": f"eq.{chave}"}, prefer="return=minimal")

    def dados_painel(self):
        ult = self._r("GET", "painel_dados", {"select": "id", "order": "id.desc", "limit": "1"})
        if not ult:
            raise RuntimeError("Nenhum dado do painel publicado no Supabase")
        vid = ult[0]["id"]
        if self._cache_dados[0] != vid:   # baixa os dados (≈0,5 MB) só quando muda a versão
            linhas = self._r("GET", "painel_dados", {"select": "dados", "id": f"eq.{vid}"})
            self._cache_dados = (vid, json.dumps(linhas[0]["dados"], ensure_ascii=False, separators=(",", ":")))
        return self._cache_dados

    def publicar_dados(self, texto_json, fonte=""):
        self._r("POST", "painel_dados", corpo={"fonte": fonte, "dados": json.loads(texto_json)}, prefer="return=minimal")

    # dados do painel de disponibilidade: tabela disponibilidade_partes (base64 de cada parte do .json.gz)
    def disp_manifesto(self):
        ult = self._r("GET", "disponibilidade_partes",
                      {"select": "versao,total,bytes", "parte": "eq.0", "order": "gerado_em.desc", "limit": "1"})
        if not ult:
            return None
        return {"versao": ult[0]["versao"], "partes": ult[0]["total"], "bytes": ult[0]["bytes"]}

    def disp_parte(self, versao, n):
        chave = (versao, n)
        if chave not in self._cache_partes:     # cada parte (~3 MB) é baixada do Supabase uma vez por instância
            linhas = self._r("GET", "disponibilidade_partes",
                             {"select": "conteudo", "versao": f"eq.{versao}", "parte": f"eq.{int(n)}", "limit": "1"})
            if not linhas:
                return None
            if len(self._cache_partes) > 16:
                self._cache_partes.clear()
            self._cache_partes[chave] = base64.b64decode(linhas[0]["conteudo"])
        return self._cache_partes[chave]

    def publicar_disponibilidade(self, dados_gz, fonte=""):
        """Grava a nova versão em partes e só depois apaga as versões anteriores."""
        v = versao_de(dados_gz)
        total = max(1, -(-len(dados_gz) // PARTE_BYTES))
        self._r("DELETE", "disponibilidade_partes", {"versao": f"eq.{v}"}, prefer="return=minimal")   # republicação da mesma versão
        for n in range(total):
            pedaco = dados_gz[n * PARTE_BYTES:(n + 1) * PARTE_BYTES]
            self._r("POST", "disponibilidade_partes", prefer="return=minimal",
                    corpo={"versao": v, "parte": n, "total": total, "bytes": len(dados_gz), "fonte": fonte,
                           "conteudo": base64.b64encode(pedaco).decode("ascii")})
        self._r("DELETE", "disponibilidade_partes", {"versao": f"neq.{v}"}, prefer="return=minimal")
        return v, total

def criar():
    if os.environ.get("SUPABASE_URL") and chave_secreta():
        return Supabase()
    return Arquivo()
