-- Projetos novos do Supabase não concedem acesso automático às tabelas criadas por migração.
-- Libera as tabelas do painel SOMENTE para a chave secreta do servidor (service_role).
-- anon/authenticated continuam sem nenhum acesso (revoke nas migrações anteriores + RLS sem políticas).

grant select, insert, update, delete
  on public.usuarios, public.tentativas_login, public.painel_dados, public.disponibilidade_partes
  to service_role;

grant usage, select on sequence public.tentativas_login_id_seq, public.painel_dados_id_seq to service_role;
