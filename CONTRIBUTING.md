# Como propor alterações no Painel Igam

O painel tem dois ambientes:

| Ambiente | Branch | Endereço | Banco (Supabase) | Quem publica |
|---|---|---|---|---|
| **Homologação** | `homologacao` | link de *Preview* da Vercel para a branch | projeto de homologação | colaboradores |
| **Produção** | `main` | endereço oficial da Vercel | projeto de produção | só o responsável, aprovando o PR |

## Fluxo
1. Crie uma branch a partir de `homologacao`, com um nome curto: `git checkout homologacao && git pull && git checkout -b ajuste-grafico-od`.
2. Faça a alteração e rode os testes no seu computador:
   ```
   pip install -r requirements.txt
   python tests/teste_servidor.py arquivo
   python tests/teste_servidor.py supabase
   ```
3. Envie a branch e abra um **pull request para `homologacao`**. Os testes rodam sozinhos no GitHub.
4. Ao juntar na `homologacao`, a Vercel publica o ambiente de homologação. Teste lá.
5. Quando estiver bom, abra um **pull request de `homologacao` para `main`**. Só entra em produção depois
   da aprovação do responsável (@henriquegsantos149) e com os testes verdes.

## Regras
- **Nunca** envie para o Git: planilhas, PDFs, o painel gerado com dados, `instance/`, senhas ou chaves. O `.gitignore` bloqueia, e o teste automático recusa o PR se algo assim aparecer.
- Mudança em tabela do Supabase = **novo** arquivo em `supabase/migrations/` (nunca edite um arquivo antigo).
- Usuários e senhas do painel não são colaboradores do GitHub: são cadastrados pelo responsável com `painel/servidor/usuarios.py`.
