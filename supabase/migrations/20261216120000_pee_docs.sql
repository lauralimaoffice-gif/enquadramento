-- Painel dos PEEs (/enquadramento): comprovações de execução das ações, validações pelo órgão ambiental,
-- ajustes do gestor, sínteses da análise crítica e configuração, como documentos JSON por coleção.
-- Arquivos anexados às comprovações em pee_anexos (base64; a Vercel limita cada envio a 4,5 MB).
-- Acesso SOMENTE pelo servidor (chave secreta). RLS ligado e sem políticas, como as demais tabelas.

create table if not exists public.pee_docs (
  colecao       text not null check (colecao in ('registros', 'validacoes', 'ajustes', 'analises', 'config')),
  chave         text not null check (chave ~ '^[A-Za-z0-9_.-]{1,120}$'),
  dados         jsonb not null,
  atualizado_em timestamptz not null default now(),
  primary key (colecao, chave)
);

create table if not exists public.pee_anexos (
  chave     text primary key check (chave ~ '^[0-9a-f]{32}$'),
  meta      jsonb  not null,            -- nome original, tipo, autor, data
  bytes     bigint not null,
  conteudo  text   not null,            -- base64 do arquivo
  criado_em timestamptz not null default now()
);

alter table public.pee_docs enable row level security;
alter table public.pee_anexos enable row level security;
revoke all on public.pee_docs, public.pee_anexos from anon, authenticated;
grant select, insert, update, delete on public.pee_docs, public.pee_anexos to service_role;

-- gestor do painel dos PEEs (usuarios.py gestor <usuario> sim|nao)
alter table public.usuarios add column if not exists pee_gestor boolean not null default false;
