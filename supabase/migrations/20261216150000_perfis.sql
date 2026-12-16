-- Perfis do painel dos PEEs: IGAM (valida) × Agência de Bacia (registra nas bacias da sua agência).
-- Agências e bacias de cada uma: painel/servidor/agencias.json. Definir: usuarios.py igam|agencia <usuario> ...
alter table public.usuarios add column if not exists perfil text check (perfil in ('igam', 'agencia'));
alter table public.usuarios add column if not exists agencia text check (agencia ~ '^[a-z0-9_-]{2,40}$');
