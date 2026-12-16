# Painel dos PEEs — Efetivação do Enquadramento (Igam)

Painel de acompanhamento das ações dos Programas de Efetivação do Enquadramento (PEEs) das 12 bacias
mineiras com programa de efetivação: avanço previsto × realizado, comprovações de execução, validação pelo
IGAM, comprovações semestrais das Agências de Bacia, Validação IGAM por ano e o mapa de efetivação dos trechos da DO1 (Rio Piranga).
Identidade visual do Igam. Acesso só com login.

> **Este repositório contém só código e dados públicos dos estudos** (catálogo de ações e traçado dos trechos).
> Usuários, comprovações, anexos e chaves ficam fora do Git (ver `.gitignore`).
> Os painéis de efluente/corpo receptor e de disponibilidade hídrica ficam em outro repositório.

## Estrutura
| Caminho | O que é |
|---|---|
| `painel/servidor/app.py` | servidor Flask: login, troca de senha obrigatória no 1º acesso, página e API do painel |
| `painel/servidor/pee.py` | regras das comprovações, validações, ajustes e anexos |
| `painel/servidor/armazenamento.py` | onde ficam os dados: arquivos em `instance/` (computador) ou Supabase (online) |
| `painel/servidor/enquadramento.html` | página do painel (HTML/JS; Leaflet para o mapa) |
| `painel/servidor/enquadramento_catalogo.json` | catálogo de ações, trechos e níveis dos PEEs |
| `painel/servidor/enquadramento_mapa_DO1.json` | traçado dos trechos da DO1 |
| `painel/servidor/usuarios.py` · `publicar_supabase.py` | gestão de usuários e envio dos usuários ao Supabase |
| `painel/assets/` | logotipo do Igam |
| `enquadramento/` | gerador do traçado (`build_mapa_enquadramento.py`), estações (`estacoes_monitoramento.py`), guia do painel (`GUIA_ENQUADRAMENTO.md`), **guia técnico** (`GUIA_TECNICO.html`: arquitetura, tecnologias, fontes, limitações e custos) e fontes do guia do usuário (`guia_usuario/`) |
| `painel/servidor/LEIA-ME.md` | administração do servidor e dos usuários |

## Rodar localmente
```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python painel\servidor\usuarios.py adicionar nome@dominio "Nome"
.venv\Scripts\python painel\servidor\usuarios.py gestor nome@dominio sim
.venv\Scripts\python painel\servidor\app.py          # http://127.0.0.1:8080
```

## Ambientes
- **Produção** = branch `main` → endereço oficial da Vercel + Supabase de produção.
- **Homologação** = branch `homologacao` → link de *Preview* da Vercel + Supabase de homologação.
- Fluxo completo e regras em [`CONTRIBUTING.md`](CONTRIBUTING.md). Testes automáticos em `tests/` (dados fictícios) rodam em todo PR.

## Como funciona online (Vercel + Supabase)
```
navegador ──HTTPS──> Vercel (index.py → Flask) ──sb_secret──> Supabase (Postgres)
                       │ enquadramento.html, catálogo e traçado    ├ usuarios          (hash scrypt, ativo, versão, sid, troca obrigatória, gestor, perfil)
                       │ (no Git: dados públicos dos estudos)       ├ tentativas_login  (bloqueio após 5 erros, vale entre instâncias)
                       │ comprovações via /enquadramento/api        ├ pee_docs          (comprovações, validações, ajustes, sínteses, config)
                                                                   └ pee_anexos        (PDF e imagens das comprovações, base64)
```
- As tabelas têm RLS ligado e nenhuma política: a chave pública do Supabase (`sb_publishable_…`) não lê nada.
  Só o servidor, com a chave secreta (`sb_secret_…`) guardada nas variáveis da Vercel, acessa.
  A chave secreta vai só no cabeçalho `apikey` (as chaves novas não são JWT; como `Bearer` são recusadas).
- Sem as variáveis do Supabase, o servidor usa arquivos locais (`painel/servidor/instance/`) — modo do computador.

## Deploy — passo a passo
1. **Supabase:** crie um projeto próprio para este painel e aplique `supabase/migrations/*.sql`
   (pela integração GitHub do Supabase, ou pela CLI: `supabase login`, `supabase link --project-ref <ref>`, `supabase db push`).
   Confira em Table Editor: `usuarios`, `tentativas_login`, `pee_docs`, `pee_anexos`.
2. **Variáveis no seu terminal (PowerShell)**, só para publicar — copie a **Secret key** (`sb_secret_…`) em Supabase → Project Settings → API Keys:
   ```
   $env:SUPABASE_URL="https://<projeto>.supabase.co"
   $env:SUPABASE_SECRET_KEY="<cole aqui, não salve em arquivo>"
   ```
3. **Usuários:** `python painel/servidor/publicar_supabase.py usuarios` e depois `python painel/servidor/publicar_supabase.py verificar`.
4. **Vercel:** importe o repositório e defina em *Environment Variables* (Production):
   `SUPABASE_URL`, `SUPABASE_SECRET_KEY`, `PAINEL_SECRET_KEY` (64 caracteres aleatórios:
   `python -c "import secrets; print(secrets.token_hex(32))"`), `PAINEL_HTTPS=1`, `PAINEL_PROXY=1`. Modelo em `.env.example`.
   Sem elas o servidor se recusa a subir (de propósito).
5. **Depois:** comprovações e validações são gravadas pelo próprio painel. O catálogo de ações e o traçado dos trechos
   vão com o deploy. Gestores: `python painel/servidor/usuarios.py gestor <usuario> sim` (com as variáveis do passo 2, grava no Supabase).
