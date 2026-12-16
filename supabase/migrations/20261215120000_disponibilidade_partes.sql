-- Painel de Disponibilidade Hídrica: dados compactados (JSON .gz) guardados em partes de ~3 MB,
-- porque a Vercel não devolve respostas acima de 4,5 MB. O servidor entrega cada parte só a quem está logado.
-- Acesso SOMENTE pelo servidor (chave secreta). RLS ligado e sem políticas, como as demais tabelas.

create table if not exists public.disponibilidade_partes (
  versao     text    not null check (versao ~ '^[0-9a-f]{32}$'),   -- início do SHA-256 do arquivo inteiro
  parte      integer not null check (parte >= 0),
  total      integer not null check (total >= 1),
  bytes      bigint  not null,                                   -- tamanho do arquivo inteiro
  fonte      text,
  conteudo   text    not null,                                   -- base64 da parte
  gerado_em  timestamptz not null default now(),
  primary key (versao, parte)
);

alter table public.disponibilidade_partes enable row level security;
revoke all on public.disponibilidade_partes from anon, authenticated;
