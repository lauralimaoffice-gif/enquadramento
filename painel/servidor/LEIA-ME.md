# Servidor do painel com login

O painel tem dados restritos do Igam. Por isso ele não é publicado como arquivo: um pequeno
servidor (Flask) só entrega o painel depois de usuário e senha corretos. Sem login, ninguém
recebe os dados.

> O arquivo `painel/Painel_Efluente_CorpoReceptor.html` continua tendo todos os dados dentro.
> **Não envie esse arquivo por e-mail nem o publique em pasta pública.** Online, quem entrega
> o painel é sempre este servidor.

## O que ele faz
- Tela de login no padrão do Igam. O usuário é o **e-mail** (maiúsculas não importam).
- **Primeiro acesso:** quem entra com a senha inicial cai direto na tela "Trocar senha" e só vê o painel depois de criar uma senha pessoal (mínimo 10 caracteres, com letras e números, diferente da inicial e do e-mail; senhas óbvias como `1234567890` são recusadas).
- Depois do login: o painel com o nome do usuário, **Trocar senha** e **Sair**.
- Senhas guardadas só como *hash* (scrypt). Nem o administrador consegue ler a senha.
- Sessão dura no máximo 8 horas e cai após 30 minutos sem uso. **Sair** invalida a sessão (até uma cópia do cookie para de funcionar) e encerra o acesso desse usuário em todos os aparelhos. Trocar a senha ou desativar o usuário também derruba as sessões abertas.
- 5 senhas erradas para um mesmo usuário (ou 30 vindas de um mesmo endereço de rede) bloqueiam novas tentativas por 15 minutos.
- Proteção contra envio de formulário por outro site (CSRF), cookies que o JavaScript não lê, e cabeçalhos que impedem o painel de ser embutido em outra página, guardado em cache ou de enviar dados para fora.

## Usuários
Cadastrados em 23/11/2026, todos com a senha inicial e troca obrigatória no primeiro acesso: 10 contas
(Ambiental Pro e servidores do Igam em `@meioambiente.mg.gov.br`). Para ver quem já fez o primeiro acesso:
```
python painel/servidor/usuarios.py listar
```
> **Senha inicial:** `lote` e `resetar` geram uma senha aleatória **diferente para cada pessoa** e a mostram
> uma única vez no terminal (não fica gravada). Entregue cada uma por canal individual. Ela **vale 7 dias**;
> depois disso o login é recusado e é preciso rodar `resetar` de novo. Acompanhe com `listar`
> (mostra "1º acesso pendente" e "senha inicial EXPIRADA").

Outros comandos (`adicionar` e `senha` pedem a senha duas vezes, sem mostrar na tela; `lote` e `resetar` geram a senha):
```
python painel/servidor/usuarios.py lote lista.txt                 # vários de uma vez, senha inicial individual + troca obrigatória
python painel/servidor/usuarios.py adicionar nome@dominio "Nome"   # senha definitiva, sem troca obrigatória
python painel/servidor/usuarios.py resetar nome@dominio            # esqueceu a senha: nova senha inicial aleatória + troca obrigatória
python painel/servidor/usuarios.py senha nome@dominio
python painel/servidor/usuarios.py desativar nome@dominio
python painel/servidor/usuarios.py ativar nome@dominio
python painel/servidor/usuarios.py remover nome@dominio
```
Arquivo do `lote`: uma pessoa por linha, `email;Nome completo` (ou só o e-mail).
Os usuários ficam em `painel/servidor/instance/usuarios.json`. A chave das sessões fica em
`painel/servidor/instance/secret_key` (criada sozinha na primeira execução). Não compartilhe a pasta `instance`.

## Testar no computador
```
python painel/servidor/app.py
```
Abra http://127.0.0.1:8080 no navegador e entre com um usuário cadastrado.

## Onde ficam usuários e dados
- **Online (Vercel):** no Supabase (tabelas `usuarios`, `tentativas_login`, `painel_dados`, `disponibilidade_partes`). Passo a passo de deploy no `README.md` da raiz.
- **No computador:** em `instance/` (usuarios.json, painel_dados.json, disponibilidade_dados.json.gz, secret_key).
- Os comandos de `usuarios.py` gravam no Supabase quando `SUPABASE_URL` e `SUPABASE_SECRET_KEY` estão definidas no terminal; senão, no arquivo local.

## Atualizar os dados
`python painel/build_painel.py` gera o painel sem dados (`painel_sem_dados.html`, vai para o Git) e os dados (`instance/painel_dados.json`, nunca vai para o Git).
Online: depois rode `python painel/servidor/publicar_supabase.py dados`. O painel passa a usar a versão nova sem novo deploy.

Disponibilidade Hídrica: `python disponibilidade/build_disponibilidade.py <relatorio.xlsx>` gera `disponibilidade_sem_dados.html` (vai para o Git) e `instance/disponibilidade_dados.json.gz` (nunca vai). Online: `python painel/servidor/publicar_supabase.py disponibilidade`. Os dados são entregues em partes de 3 MB (limite da Vercel: 4,5 MB por resposta), só para quem está logado.

Painel dos PEEs (`/enquadramento`): página, catálogo de ações e traçado dos trechos vão para o Git (dados públicos dos estudos). Comprovações, validações, ajustes e sínteses são gravados pelo servidor (`/enquadramento/api/...`, com CSRF no cabeçalho `X-CSRF`), com as regras de `pee.py`: autor, datas e validador vêm do servidor; anexos só PDF/imagem, tipo conferido pelo conteúdo, abertos com CSP `sandbox`. Gestor: `python painel/servidor/usuarios.py gestor <usuario> sim`. A CSP da página libera, só ali, o mapa-base (OpenStreetMap), o GeoServer do Sisema e o Leaflet (unpkg, com SRI). Guia: `enquadramento/GUIA_ENQUADRAMENTO.md`.

## Testes
Testes automáticos (login, CSRF, bloqueio, primeiro acesso, troca de senha, cookie copiado depois de Sair, cabeçalhos) passaram em 23/11/2026: 43 no modo arquivo e 45 com o Supabase simulado. A partida na Vercel recusa subir sem `PAINEL_SECRET_KEY`, `PAINEL_HTTPS=1` e as variáveis do Supabase.

## Variáveis de ambiente
| Variável | Para quê | Padrão |
|---|---|---|
| `SUPABASE_URL` · `SUPABASE_SECRET_KEY` | usar o Supabase (obrigatórias na Vercel; chave `sb_secret_…`) | arquivos locais |
| `PAINEL_TEMPLATE` | HTML do painel sem dados | `painel/servidor/painel_sem_dados.html` |
| `PAINEL_DADOS` | dados no modo local | `painel/servidor/instance/painel_dados.json` |
| `PAINEL_USUARIOS` | usuários no modo local | `painel/servidor/instance/usuarios.json` |
| `PAINEL_SECRET_KEY` | chave das sessões (obrigatória na Vercel) | gerada em `instance/secret_key` |
| `PAINEL_HTTPS=1` | cookie Secure + HSTS (obrigatório online) | desligado |
| `PAINEL_PROXY=1` | atrás de proxy reverso | desligado |
| `PAINEL_SESSAO_HORAS` | duração máxima da sessão | 8 |
| `PAINEL_INATIVIDADE_MIN` | encerra a sessão após esse tempo sem uso | 30 |
| `PAINEL_DISP_TEMPLATE` | página do Painel de Disponibilidade sem dados | `painel/servidor/disponibilidade_sem_dados.html` |
| `PAINEL_DISP_DADOS` | dados da disponibilidade no modo local | `painel/servidor/instance/disponibilidade_dados.json.gz` |
| `PAINEL_ENQ_TEMPLATE` | página do painel dos PEEs | `painel/servidor/enquadramento.html` |
| `PAINEL_ENQ_CATALOGO` | catálogo de ações dos PEEs | `painel/servidor/enquadramento_catalogo.json` |
| `PAINEL_ENQ_MAPAS` | pasta dos traçados `enquadramento_mapa_<BACIA>.json` | `painel/servidor/` |
| `PAINEL_PEE_DADOS` | comprovações, validações e ajustes no modo local | `painel/servidor/instance/enquadramento.json` |
| `PAINEL_PEE_ANEXOS` | arquivos anexados no modo local | `painel/servidor/instance/anexos/` |
| `PAINEL_ANEXO_MAX_MB` | tamanho máximo de cada anexo | 32 no computador, 4 na Vercel |
