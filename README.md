# Painel Igam — Efluente e Corpo Receptor

Painel de acompanhamento do monitoramento de corpo receptor (Classes 1 e 2), conformidade com as
DN COPAM/CERH 01/2008 e 08/2022, gestão documental (protocolos e laudos) e enquadramento sugerido
pelo Decreto Estadual nº 47.383/2018. Identidade visual do Igam. Acesso só com login.

> **Este repositório contém apenas código.** As planilhas, o painel gerado (que embute os dados),
> os usuários e as chaves ficam fora do Git (ver `.gitignore`). Mantenha o repositório **privado**:
> os scripts citam nomes de pontos de monitoramento e células da planilha de origem.

## Estrutura
| Caminho | O que é |
|---|---|
| `docs/dados_padronizados/padronizar.py` | extrai e padroniza a planilha de origem (formato longo) |
| `docs/dados_padronizados/consolidar_validado.py` | consolida duas extrações e gera a base validada |
| `painel/build_painel.py` | lê a base validada, calcula alertas/enquadramento, testa contagens e gera o painel |
| `painel/template.html` | telas e gráficos (HTML/JS sem dependências externas) |
| `painel/assets/` | logotipos oficiais do Igam |
| `painel/servidor/` | servidor Flask com login, troca de senha obrigatória no 1º acesso e gestão de usuários |
| `painel/GUIA_DO_PAINEL.md` · `painel/servidor/LEIA-ME.md` | guias de uso e administração |
| `disponibilidade/` | gerador e template do Painel de Disponibilidade Hídrica |
| `painel/servidor/enquadramento*` · `painel/servidor/pee.py` | Painel dos PEEs (`/enquadramento`): acompanhamento das ações dos Programas de Efetivação do Enquadramento, com comprovações, validação pelo órgão ambiental e o mapa dos trechos da DO1 |
| `enquadramento/` | gerador do traçado dos trechos (`build_mapa_enquadramento.py`) e guia do painel dos PEEs |

## Rodar localmente
```
pip install -r painel/servidor/requirements.txt
python painel/build_painel.py          # precisa de docs/Efluente_CorpoReceptor_validado.xlsx (não versionado)
python painel/servidor/usuarios.py lote lista.txt
python painel/servidor/app.py          # http://127.0.0.1:8080
```

## Ambientes
- **Produção** = branch `main` → endereço oficial da Vercel + Supabase de produção. Só entra por pull request aprovado pelo responsável.
- **Homologação** = branch `homologacao` → link de *Preview* da Vercel + Supabase de homologação. É onde os colaboradores propõem e testam.
- Fluxo completo e regras em [`CONTRIBUTING.md`](CONTRIBUTING.md). Testes automáticos em `tests/` (dados fictícios) rodam em todo PR.

## Como funciona online (Vercel + Supabase)
```
navegador ──HTTPS──> Vercel (index.py → Flask) ──sb_secret──> Supabase (Postgres)
                       │ painel_sem_dados.html (no Git, sem dados)     ├ usuarios          (hash scrypt, ativo, versão, sid, troca obrigatória)
                       │ + dados só após login                         ├ tentativas_login  (bloqueio após 5 erros, vale entre instâncias)
                                                                       └ painel_dados      (jsonb, uma linha por versão publicada)
```
- As três tabelas têm RLS ligado e nenhuma política: a chave pública do Supabase (`sb_publishable_…`) não lê nada.
  Só o servidor, com a chave secreta (`sb_secret_…`) guardada nas variáveis da Vercel, acessa.
  A chave secreta vai só no cabeçalho `apikey` (as chaves novas não são JWT; como `Bearer` são recusadas).
- A integração GitHub do Supabase aplica `supabase/migrations/*.sql` a cada push na `main`.
- Sem as variáveis do Supabase, o servidor usa arquivos locais (`painel/servidor/instance/`) — modo do computador.

## Deploy — passo a passo
1. **Tabelas:** o push na `main` aplica as migrações. Confira em Supabase → Table Editor (`usuarios`, `tentativas_login`, `painel_dados`, `disponibilidade_partes`, `pee_docs`, `pee_anexos`).
   Sem a integração GitHub ligada, aplique pela CLI do Supabase: `supabase login`, `supabase link --project-ref <ref>` e
   `supabase db push --remote`. A migração `…_permissoes_service_role.sql` é necessária em projetos novos
   (eles não liberam as tabelas para a chave secreta; sem ela a publicação dá HTTP 403).
2. **Variáveis no seu terminal (PowerShell)**, só para publicar — copie a **Secret key** (`sb_secret_…`) em Supabase → Project Settings → API Keys:
   ```
   $env:SUPABASE_URL="https://mfacmekrurrhnxrnhrpk.supabase.co"
   $env:SUPABASE_SECRET_KEY="<cole aqui, não salve em arquivo>"
   ```
3. **Publicar dados e usuários:**
   ```
   python painel/build_painel.py
   python painel/servidor/publicar_supabase.py dados
   python disponibilidade/build_disponibilidade.py "<Relatorio_Regularizacao_de_Usos_dd_mm_aaaa.xlsx>"
   python painel/servidor/publicar_supabase.py disponibilidade
   python painel/servidor/publicar_supabase.py usuarios
   python painel/servidor/publicar_supabase.py verificar
   ```
4. **Vercel:** importe o repositório e defina em *Environment Variables* (Production):
   `SUPABASE_URL`, `SUPABASE_SECRET_KEY`, `PAINEL_SECRET_KEY` (64 caracteres aleatórios:
   `python -c "import secrets; print(secrets.token_hex(32))"`), `PAINEL_HTTPS=1`, `PAINEL_PROXY=1`. Modelo em `.env.example`.
   Sem elas o servidor se recusa a subir (de propósito).
5. **Atualizar os dados depois:** `build_painel.py` + `publicar_supabase.py dados` (Corpo Receptor) e
   `build_disponibilidade.py` + `publicar_supabase.py disponibilidade` (Disponibilidade Hídrica). Não precisa novo deploy.
   Painel dos PEEs: comprovações e validações são gravadas pelo próprio painel. O catálogo de ações e o traçado dos trechos
   (`painel/servidor/enquadramento_*.json`) vão com o deploy; gestores: `python painel/servidor/usuarios.py gestor <usuario> sim`.
6. **Usuários depois:** com as variáveis do passo 2 no terminal, `usuarios.py` grava direto no Supabase.
