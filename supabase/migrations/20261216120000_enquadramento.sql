-- Painel dos PEEs (Efetivação do Enquadramento): usuários, tentativas de login, comprovações e anexos.
-- Acesso SOMENTE pelo servidor (chave secreta sb_secret_…). RLS ligado e sem políticas:
-- as chaves públicas (anon/authenticated) não leem nem gravam nada.

create table if not exists public.usuarios (
  usuario       text primary key check (usuario = lower(usuario) and length(usuario) between 3 and 64),
  nome          text not null,
  hash          text not null,
  ativo         boolean not null default true,
  versao        integer not null default 1,
  sid           text,
  trocar_senha  boolean not null default false,
  pee_gestor    boolean not null default false,   -- gestor do painel (usuarios.py gestor <usuario> sim|nao)
  criado        timestamptz not null default now(),
  senha_em      timestamptz not null default now()
);

create table if not exists public.tentativas_login (
  id     bigint generated always as identity primary key,
  chave  text not null,
  em     timestamptz not null default now()
);
create index if not exists tentativas_login_chave_em on public.tentativas_login (chave, em desc);

-- comprovações de execução das ações, validações pelo órgão ambiental, ajustes do gestor,
-- sínteses da análise crítica e configuração, como documentos JSON por coleção
create table if not exists public.pee_docs (
  colecao       text not null check (colecao in ('registros', 'validacoes', 'ajustes', 'analises', 'config')),
  chave         text not null check (chave ~ '^[A-Za-z0-9_.-]{1,120}$'),
  dados         jsonb not null,
  atualizado_em timestamptz not null default now(),
  primary key (colecao, chave)
);

-- arquivos anexados às comprovações (base64; a Vercel limita cada envio a 4,5 MB)
create table if not exists public.pee_anexos (
  chave     text primary key check (chave ~ '^[0-9a-f]{32}$'),
  meta      jsonb  not null,            -- nome original, tipo, autor, data
  bytes     bigint not null,
  conteudo  text   not null,            -- base64 do arquivo
  criado_em timestamptz not null default now()
);

alter table public.usuarios         enable row level security;
alter table public.tentativas_login enable row level security;
alter table public.pee_docs         enable row level security;
alter table public.pee_anexos       enable row level security;

revoke all on public.usuarios, public.tentativas_login, public.pee_docs, public.pee_anexos from anon, authenticated;
revoke all on sequence public.tentativas_login_id_seq from anon, authenticated;

-- projetos novos do Supabase não concedem acesso automático: só a chave secreta do servidor (service_role)
grant select, insert, update, delete
  on public.usuarios, public.tentativas_login, public.pee_docs, public.pee_anexos to service_role;
grant usage, select on sequence public.tentativas_login_id_seq to service_role;
