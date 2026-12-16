# Passo a passo para publicar o painel online

O painel sai do seu computador para a internet com dois serviços:

- o **Supabase** guarda os dados: usuários, comprovações e anexos;
- a **Vercel** roda o site e dá o endereço `https://….vercel.app`.

Tempo estimado: de 1 a 2 horas. Você faz os cliques e as senhas; nenhuma chave passa pelo chat.

> **Antes de começar:** decida a conta, pessoal ou do IGAM. Os planos gratuitos servem para teste:
> o Supabase Free pausa o projeto depois de 7 dias sem uso, e a Vercel Hobby é para uso não comercial.
> Para uso oficial, use Vercel Pro (US$ 20/mês) e Supabase Pro (US$ 25/mês). Detalhes em `enquadramento/GUIA_TECNICO.html`, seção 7.

---

## 1. Supabase: criar o banco (15 min)

1. Entre em <https://supabase.com> e clique em **New project**.
   - Name: `painel-pees`
   - Database password: gere uma senha forte e guarde-a no seu gerenciador de senhas.
   - Region: **South America (São Paulo)**, para manter os dados no Brasil.
2. Quando o projeto ficar pronto, abra **SQL Editor › New query**.
3. Cole e rode, **nesta ordem**, o conteúdo de cada arquivo:
   1. `supabase/migrations/20261216120000_enquadramento.sql`
   2. `supabase/migrations/20261216150000_perfis.sql`

   Cada um deve terminar em "Success. No rows returned".
4. Em **Project Settings › API Keys**, anote:
   - o **Project URL** (`https://xxxx.supabase.co`);
   - a **Secret key** (`sb_secret_…`). Ela é como uma senha mestra: nunca a envie por e-mail ou chat, nem a salve em arquivo do repositório.

## 2. Enviar os usuários ao Supabase (10 min)

No PowerShell, na pasta do projeto, rode um comando por vez:

```powershell
cd C:\Users\whphe\enquadramento
```

```powershell
$env:SUPABASE_URL="https://xxxx.supabase.co"
```

```powershell
$env:SUPABASE_SECRET_KEY = Read-Host "Cole a Secret key"
```

```powershell
.venv\Scripts\python painel\servidor\publicar_supabase.py usuarios
```

```powershell
.venv\Scripts\python painel\servidor\publicar_supabase.py verificar
```

O `verificar` deve terminar sem erros. Se quiser criar usuários novos já direto no Supabase, use o `usuarios.py` neste mesmo terminal:

```powershell
.venv\Scripts\python painel\servidor\usuarios.py adicionar nome@meioambiente.mg.gov.br "Nome Completo"
```

Depois defina o perfil de cada usuário com `usuarios.py igam <usuário>` ou `usuarios.py agencia <usuário> agevap`.

> As comprovações e anexos que você registrou no computador (`instance/`) **não** vão junto: o online começa sem registros.
> Se precisar levá-los, peça a migração antes de publicar.

## 3. Gerar a chave das sessões (1 min)

```powershell
.venv\Scripts\python -c "import secrets; print(secrets.token_hex(32))"
```

Copie o resultado, com 64 caracteres. Ele será a `PAINEL_SECRET_KEY` do passo 4.

## 4. Vercel: publicar o site (20 min)

1. Entre em <https://vercel.com> com a sua conta do GitHub.
2. Clique em **Add New › Project** e importe o repositório `lauralimaoffice-gif/enquadramento`.
   Se ele não aparecer, autorize a Vercel a ver o repositório em **Adjust GitHub App Permissions**.
3. Em **Framework Preset**, escolha **Other**. Não mude os comandos de build: o `vercel.json` já diz como rodar.
4. Abra **Environment Variables** e cadastre as 5 variáveis abaixo, marcando o ambiente **Production**:

   | Nome | Valor |
   | --- | --- |
   | `SUPABASE_URL` | o Project URL do passo 1 |
   | `SUPABASE_SECRET_KEY` | a Secret key do passo 1 |
   | `PAINEL_SECRET_KEY` | os 64 caracteres do passo 3 |
   | `PAINEL_HTTPS` | `1` |
   | `PAINEL_PROXY` | `1` |

5. Clique em **Deploy**. Em 1 ou 2 minutos aparece o endereço, por exemplo `https://enquadramento-xxxx.vercel.app`.

## 5. Conferir (10 min)

1. Abra `https://<seu endereço>/enquadramento`. Deve aparecer a tela de login.
2. Entre com o seu usuário e confira os gráficos, o mapa da DO1 e o botão **Guia do usuário**.
3. Num usuário de teste de Agência, registre uma comprovação com um PDF pequeno (até 4 MB) e depois exclua-a.
4. No Supabase, em **Table Editor › pee_docs**, a comprovação deve ter aparecido e sumido.

## 6. Depois de publicado

- **Atualizações:** cada envio ao ramo `main` no GitHub publica sozinho uma nova versão.
- **Entregar acessos:** crie os usuários com `usuarios.py` (passo 2) e entregue a senha inicial de cada um por canal seguro. A senha vale 7 dias e precisa ser trocada no primeiro acesso.
- **Backup:** no Supabase Pro, o backup diário já vem ligado. Teste uma restauração uma vez, que é a pendência 7 do dossiê de segurança.
- **Endereço próprio** (ex.: `painel.igam.mg.gov.br`): peça à TI um registro DNS e adicione-o em Vercel › Settings › Domains.
- **Atualizar o guia do usuário** com o endereço online e o contato de suporte, que hoje estão "a definir".

## Se algo der errado

| Sintoma | Causa provável |
| --- | --- |
| Erro 500 logo ao abrir | Falta uma das 5 variáveis, ou um valor tem espaço sobrando. Corrija em Settings › Environment Variables e clique em **Redeploy**. |
| "Usuário ou senha inválidos" para todos | Os usuários não foram enviados (passo 2), ou a Vercel aponta para outro projeto Supabase. |
| Login funciona, mas não salva | As migrações do passo 1 não rodaram as duas, ou rodaram fora de ordem. |
| Anexo recusado | O arquivo passa de 4 MB (limite da Vercel) ou não é PDF ou imagem de verdade. |
