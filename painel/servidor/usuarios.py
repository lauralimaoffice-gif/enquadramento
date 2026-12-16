# -*- coding: utf-8 -*-
"""Gerencia os usuários do painel. A senha é digitada sem aparecer na tela e
gravada só como hash (scrypt). Ninguém, nem o administrador, consegue ler a senha depois.

Onde grava: no Supabase se SUPABASE_URL e SUPABASE_SECRET_KEY estiverem definidas;
senão, em instance/usuarios.json (ou PAINEL_USUARIOS).

  python painel/servidor/usuarios.py adicionar  <usuario> "<Nome completo>"   (senha definitiva)
  python painel/servidor/usuarios.py lote       <arquivo.txt>                 (senha INICIAL aleatória por pessoa, troca obrigatória)
  python painel/servidor/usuarios.py resetar    <usuario>                     (nova senha inicial aleatória + troca obrigatória)
  python painel/servidor/usuarios.py senha      <usuario>                     (troca a senha; derruba as sessões abertas)
  python painel/servidor/usuarios.py desativar  <usuario>   |  ativar <usuario>  |  remover <usuario>
  python painel/servidor/usuarios.py gestor     <usuario> sim|nao   (gestor do painel dos PEEs: Validação IGAM, síntese, validadores)
  python painel/servidor/usuarios.py igam       <usuario>           (perfil IGAM: valida as comprovações das agências)
  python painel/servidor/usuarios.py agencia    <usuario> <codigo>  (perfil Agência de Bacia; códigos em agencias.json)
  python painel/servidor/usuarios.py agencias                       (lista as agências e as bacias de cada uma)
  python painel/servidor/usuarios.py listar

Arquivo do lote: uma pessoa por linha, "email" ou "email;Nome completo".
"""
import os, sys, re, getpass, secrets, datetime as dt
from werkzeug.security import generate_password_hash

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
import pee
from politica import MIN_SENHA, DIAS_SENHA_INICIAL, normalizar_usuario, senha_inicial_expirada, gerar_senha_inicial
import armazenamento

def pedir_senha(rotulo, inicial=False):
    # PAINEL_SENHA_STDIN=1 lê a senha da entrada padrão (automação); o normal é digitar.
    if os.environ.get("PAINEL_SENHA_STDIN") == "1":
        s = sys.stdin.readline().rstrip("\r\n"); c = s
    else:
        s = getpass.getpass(f"{'Senha INICIAL' if inicial else 'Senha'} para {rotulo} (mín. {MIN_SENHA} caracteres): ")
        c = getpass.getpass("Repita a senha: ")
    if s != c:
        sys.exit("As senhas não conferem. Nada foi alterado.")
    if len(s) < MIN_SENHA:
        sys.exit(f"Senha curta: use pelo menos {MIN_SENHA} caracteres. Nada foi alterado.")
    return generate_password_hash(s)  # scrypt (padrão do Werkzeug)

def nome_do_email(email):
    local, _, dom = email.partition("@")
    nome = " ".join(p.capitalize() for p in re.split(r"[._-]+", local) if p)
    if dom and "meioambiente.mg.gov.br" not in dom:
        nome += f" ({dom.split('.')[0].capitalize()})"
    return nome

def valido(u):
    if not re.fullmatch(r"[a-z0-9._@+-]{3,64}", u):
        sys.exit(f"Usuário inválido: {u!r} (3 a 64 caracteres: letras, números, . _ @ + -).")
    return u

def novo_registro(nome, h, trocar, agora):
    return dict(nome=nome, hash=h, ativo=True, versao=1, sid=secrets.token_urlsafe(24),
                trocar_senha=trocar, criado=agora, senha_em=agora)

def main(argv, st=None):
    if len(argv) < 2:
        sys.exit(__doc__)
    st = st or armazenamento.criar()
    cmd, args = argv[1], argv[2:]
    agora = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    print(f"[armazenamento: {st.tipo}]")

    if cmd == "agencias":
        for k, v in pee.agencias().items(): print(f"{k:12} {v['nome']:50} {', '.join(v.get('bacias') or [])}")
        return

    if cmd == "listar":
        U = st.listar_usuarios()
        if not U: print("Nenhum usuário cadastrado."); return
        for k, v in sorted(U.items()):
            sit = ("DESATIVADO" if not v.get("ativo", True) else "senha inicial EXPIRADA" if senha_inicial_expirada(v)
                   else "1º acesso pendente" if v.get("trocar_senha") else "ativo")
            p, ag = pee.perfil(v)
            pf = "IGAM" if p == "igam" else f"Agência: {ag}" if p == "agencia" else "sem perfil"
            print(f"{k:42} {(v.get('nome') or ''):34} {sit:20} {pf:22}{'  · gestor PEE' if v.get('pee_gestor') else ''}")
        pend = sum(1 for v in U.values() if v.get("trocar_senha"))
        print(f"\n{len(U)} usuário(s); {pend} ainda não trocaram a senha inicial.")
        return

    if cmd == "lote":
        if not args: sys.exit(__doc__)
        existentes = st.listar_usuarios()
        novos = []
        for l in open(args[0], encoding="utf-8-sig"):
            l = l.strip()
            if not l or l.startswith("#"): continue
            email, _, nome = l.partition(";")
            u = valido(normalizar_usuario(email))
            if u in existentes: print(f"  já existe, mantido sem alteração: {u}"); continue
            novos.append((u, nome.strip() or nome_do_email(u)))
        if not novos: print("Nenhum usuário novo."); return
        # uma senha diferente para cada pessoa: quem conhece a de um colega não entra na conta de outro
        for u, nome in novos:
            ini = gerar_senha_inicial()
            st.criar_usuario(u, novo_registro(nome, generate_password_hash(ini), True, agora))
            print(f"  criado: {u}  ({nome})  senha inicial: {ini}")
        print(f"{len(novos)} usuário(s) criado(s). Entregue a cada pessoa só a sua senha, por canal individual.\n"
              f"Ela vale {DIAS_SENHA_INICIAL} dias e precisa ser trocada no primeiro acesso. Estas senhas não ficam gravadas em lugar nenhum.")
        return

    if not args: sys.exit(__doc__)
    u = valido(normalizar_usuario(args[0]))
    reg = st.obter_usuario(u)
    if cmd == "adicionar":
        if reg: sys.exit(f"Usuário {u} já existe. Use 'senha' ou 'resetar'.")
        st.criar_usuario(u, novo_registro(args[1] if len(args) > 1 else nome_do_email(u), pedir_senha(u), False, agora))
        print(f"Usuário {u} criado.")
        return
    if not reg: sys.exit(f"Usuário {u} não existe.")
    if cmd in ("senha", "resetar"):
        ini = gerar_senha_inicial() if cmd == "resetar" else None
        st.atualizar_usuario(u, hash=generate_password_hash(ini) if ini else pedir_senha(u), versao=reg.get("versao", 0) + 1,
                             sid=secrets.token_urlsafe(24), trocar_senha=cmd == "resetar", senha_em=agora)
        if ini:
            print(f"Senha de {u} redefinida. Nova senha inicial: {ini}\n"
                  f"Vale {DIAS_SENHA_INICIAL} dias e precisa ser trocada no próximo acesso. Sessões abertas foram encerradas.")
        else:
            print(f"Senha de {u} trocada. Sessões abertas foram encerradas.")
    elif cmd == "gestor":
        if len(args) < 2 or args[1] not in ("sim", "nao"): sys.exit("Use: gestor <usuario> sim|nao")
        st.atualizar_usuario(u, pee_gestor=args[1] == "sim")
        print(f"{u} {'agora é' if args[1] == 'sim' else 'deixou de ser'} gestor do painel dos PEEs.")
    elif cmd == "igam":
        st.atualizar_usuario(u, perfil="igam", agencia=None)
        print(f"{u} agora tem o perfil IGAM.")
    elif cmd == "agencia":
        ags = pee.agencias()
        if len(args) < 2 or args[1] not in ags: sys.exit("Use: agencia <usuario> <codigo>   códigos: " + ", ".join(ags))
        if reg.get("pee_gestor"): sys.exit(f"{u} é gestor do painel (IGAM). Tire antes: gestor {u} nao")
        st.atualizar_usuario(u, perfil="agencia", agencia=args[1])
        print(f"{u} agora tem o perfil Agência de Bacia: {ags[args[1]]['nome']} ({', '.join(ags[args[1]]['bacias'])}).")
    elif cmd in ("desativar", "ativar"):
        st.atualizar_usuario(u, ativo=cmd == "ativar", versao=reg.get("versao", 0) + 1)
        print(f"Usuário {u} {'ativado' if cmd == 'ativar' else 'desativado'}.")
    elif cmd == "remover":
        st.remover_usuario(u); print(f"Usuário {u} removido.")
    else:
        sys.exit(__doc__)

if __name__ == "__main__":
    main(sys.argv)
