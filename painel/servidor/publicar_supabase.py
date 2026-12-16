# -*- coding: utf-8 -*-
"""Publica no Supabase o que hoje está no computador.

  python painel/servidor/publicar_supabase.py dados       # dados do painel (instance/painel_dados.json, gerado pelo build_painel.py)
  python painel/servidor/publicar_supabase.py disponibilidade  # dados do painel de disponibilidade
                                                          # (instance/disponibilidade_dados.json.gz, gerado pelo build_disponibilidade.py)
  python painel/servidor/publicar_supabase.py usuarios    # usuários de instance/usuarios.json (só os que ainda não existem lá)
  python painel/servidor/publicar_supabase.py verificar   # confere tabelas, contagens e que a chave pública NÃO lê nada

Precisa das variáveis SUPABASE_URL e SUPABASE_SECRET_KEY (chave sb_secret_…, definida só no seu terminal;
nunca em arquivo do repositório). Para o teste de bloqueio, defina também SUPABASE_PUBLISHABLE_KEY (sb_publishable_…).
"""
import os, sys, json

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
import armazenamento

def main(argv):
    if len(argv) < 2 or argv[1] not in ("dados", "disponibilidade", "usuarios", "verificar"):
        sys.exit(__doc__)
    if not (os.environ.get("SUPABASE_URL") and armazenamento.chave_secreta()):
        sys.exit("Defina SUPABASE_URL e SUPABASE_SECRET_KEY neste terminal antes de rodar.")
    sb = armazenamento.Supabase()
    local = armazenamento.Arquivo()
    cmd = argv[1]
    if cmd == "dados":
        _, texto = local.dados_painel()
        d = json.loads(texto)
        sb.publicar_dados(texto, fonte=f"{d.get('fonte')} · gerado em {d.get('gerado_em')}")
        vid, _ = sb.dados_painel()
        print(f"Dados publicados (versão {vid}, {len(d['rows'])} registros). O painel online já usa esta versão.")
    elif cmd == "disponibilidade":
        if not os.path.exists(local.disp_path):
            sys.exit(f"Arquivo não encontrado: {local.disp_path}\nRode antes: python disponibilidade/build_disponibilidade.py <relatorio.xlsx>")
        with open(local.disp_path, "rb") as f:
            gz = f.read()
        v, total = sb.publicar_disponibilidade(gz, fonte=os.path.basename(local.disp_path))
        m = sb.disp_manifesto()
        ok = m and m["versao"] == v and b"".join(sb.disp_parte(v, n) for n in range(m["partes"])) == gz
        print(f"Disponibilidade publicada: versão {v}, {total} parte(s), {len(gz)/1e6:.1f} MB"
              + (" — conferida byte a byte." if ok else " — ATENÇÃO: a leitura de volta não conferiu!"))
        if not ok:
            sys.exit(1)
    elif cmd == "usuarios":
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
        try:
            vid, texto = sb.dados_painel(); print(f"painel_dados: versão {vid}, {len(json.loads(texto)['rows'])} registros")
        except RuntimeError as e:
            print(f"painel_dados: {e}")
        try:
            m = sb.disp_manifesto()
            print(f"disponibilidade_partes: versão {m['versao']}, {m['partes']} parte(s), {m['bytes']/1e6:.1f} MB" if m
                  else "disponibilidade_partes: vazia (rode: publicar_supabase.py disponibilidade)")
        except RuntimeError as e:
            print(f"disponibilidade_partes: {e}")
        print("tentativas_login: ok" if sb.contar_falhas("verificacao", 60) >= 0 else "")
        anon = os.environ.get("SUPABASE_PUBLISHABLE_KEY") or os.environ.get("SUPABASE_ANON_KEY")
        if anon:
            import requests
            for t in ("usuarios", "tentativas_login", "painel_dados", "disponibilidade_partes"):
                r = requests.get(f"{sb.url}/{t}", params={"select": "*", "limit": "1"},
                                 headers=armazenamento.cabecalhos_chave(anon), timeout=15)
                vazio = r.status_code >= 400 or r.json() == []
                print(f"chave pública em {t}: {'BLOQUEADA (ok)' if vazio else 'LÊ DADOS — CORRIGIR!'}")
        else:
            print("(defina SUPABASE_PUBLISHABLE_KEY para conferir que a chave pública não lê as tabelas)")

if __name__ == "__main__":
    main(sys.argv)
