# -*- coding: utf-8 -*-
"""Publica no Supabase o que hoje está no computador.

  python painel/servidor/publicar_supabase.py usuarios    # usuários de instance/usuarios.json (só os que ainda não existem lá)
  python painel/servidor/publicar_supabase.py verificar   # confere tabelas, contagens e que a chave pública NÃO lê nada

Precisa das variáveis SUPABASE_URL e SUPABASE_SECRET_KEY (chave sb_secret_…, definida só no seu terminal;
nunca em arquivo do repositório). Para o teste de bloqueio, defina também SUPABASE_PUBLISHABLE_KEY (sb_publishable_…).
"""
import os, sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
import armazenamento

def main(argv):
    if len(argv) < 2 or argv[1] not in ("usuarios", "verificar"):
        sys.exit(__doc__)
    if not (os.environ.get("SUPABASE_URL") and armazenamento.chave_secreta()):
        sys.exit("Defina SUPABASE_URL e SUPABASE_SECRET_KEY neste terminal antes de rodar.")
    sb = armazenamento.Supabase()
    local = armazenamento.Arquivo()
    cmd = argv[1]
    if cmd == "usuarios":
        remoto = sb.listar_usuarios()
        n = 0
        for u, reg in local.listar_usuarios().items():
            if u in remoto:
                print(f"  já existe no Supabase, mantido: {u}"); continue
            sb.criar_usuario(u, reg); n += 1; print(f"  enviado: {u}")
        print(f"{n} usuário(s) enviado(s). Senhas seguem só como hash; quem não trocou a inicial continua com troca obrigatória.")
    else:
        U = sb.listar_usuarios()
        pend = sum(1 for v in U.values() if v.get("trocar_senha"))
        print(f"usuarios: {len(U)} ({pend} com 1º acesso pendente)")
        print("tentativas_login: ok" if sb.contar_falhas("verificacao", 60) >= 0 else "")
        docs = sb.pee_listar()
        print("pee_docs: " + ", ".join(f"{c} {len(v)}" for c, v in docs.items()))
        anon = os.environ.get("SUPABASE_PUBLISHABLE_KEY") or os.environ.get("SUPABASE_ANON_KEY")
        if anon:
            import requests
            for t in ("usuarios", "tentativas_login", "pee_docs", "pee_anexos"):
                r = requests.get(f"{sb.url}/{t}", params={"select": "*", "limit": "1"},
                                 headers=armazenamento.cabecalhos_chave(anon), timeout=15)
                vazio = r.status_code >= 400 or r.json() == []
                print(f"chave pública em {t}: {'BLOQUEADA (ok)' if vazio else 'LÊ DADOS — CORRIGIR!'}")
        else:
            print("(defina SUPABASE_PUBLISHABLE_KEY para conferir que a chave pública não lê as tabelas)")

if __name__ == "__main__":
    main(sys.argv)
