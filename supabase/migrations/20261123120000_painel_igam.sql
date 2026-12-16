-- Painel Igam: usuários, tentativas de login e dados do painel.
-- Acesso SOMENTE pelo servidor (chave service_role). RLS ligado e sem políticas:
-- as chaves públicas (anon/authenticated) não leem nem gravam nada.

create table if not exists public.usuarios (
  usuario       text primary key check (usuario = lower(usuario) and length(usuario) between 3 and 64),
  nome          text not null,
  hash          text not null,
  ativo         boolean not null default true,
  versao        integer not null default 1,
  sid           text,
  trocar_senha  boolean not null default false,
  criado        timestamptz not null default now(),
  senha_em      timestamptz not null default now()
);

create table if not exists public.tentativas_login (
  id     bigint generated always as identity primary key,
  chave  text not null,
  em     timestamptz not null default now()
);
create index if not exists tentativas_login_chave_em on public.tentativas_login (chave, em desc);

create table if not exists public.painel_dados (
  id         bigint generated always as identity primary key,
  gerado_em  timestamptz not null default now(),
  fonte      text,
  dados      jsonb not null
);

alter table public.usuarios         enable row level security;
alter table public.tentativas_login enable row level security;
alter table public.painel_dados     enable row level security;

revoke all on public.usuarios, public.tentativas_login, public.painel_dados from anon, authenticated;
revoke all on sequence public.tentativas_login_id_seq, public.painel_dados_id_seq from anon, authenticated;
