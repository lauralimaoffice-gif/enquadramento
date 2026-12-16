# Painel de Disponibilidade Hídrica — guia rápido

Painel offline (um único HTML) para apoiar decisões sobre disponibilidade hídrica a partir do
**Relatório de Regularização de Usos** (SIAM/SOUT, aba *Requerimentos*).

## Gerar
```
python disponibilidade/build_disponibilidade.py "<caminho>\Relatorio_Regularizacao_de_Usos_DD_MM_AAAA.xlsx"
```
- Saída: `disponibilidade/Painel_Disponibilidade_Hidrica.html` (~10 MB, abre no Chrome/Edge sem internet).
- A data de posição vem do nome do arquivo (`DD_MM_AAAA`).
- A 1ª leitura do xlsx leva ~4 min; depois usa o cache `.cache_*.pkl` (refeito se o xlsx mudar).
- O script confere unidades, situação, coordenadas, regra das ottobacias e totais antes de gerar.
- O HTML gerado e o cache **não vão para o Git** (contêm os dados).

## Acesso com login
O painel usa o mesmo servidor e os mesmos usuários do Painel Corpo Receptor (`painel/servidor/`):
```
python painel/servidor/app.py        # http://127.0.0.1:8080/disponibilidade
python painel/servidor/usuarios.py adicionar nome@dominio "Nome"   # cria usuário; a senha é digitada no terminal
```
- Sem login, `/disponibilidade` volta para a tela de login. Quem estiver logado vê no topo o nome, o link para o outro painel, **Trocar senha** e **Sair**.
- Se o servidor só tiver este painel, `/` leva direto para `/disponibilidade`.
- O gerador cria três arquivos:
  | Arquivo | O que é | Vai para o Git? |
  |---|---|---|
  | `disponibilidade/Painel_Disponibilidade_Hidrica.html` | painel offline com os dados embutidos (~10 MB) | **não** |
  | `painel/servidor/disponibilidade_sem_dados.html` | a página do servidor, **sem dados** (~170 KB) | sim (vai para a Vercel) |
  | `painel/servidor/instance/disponibilidade_dados.json.gz` | os dados compactados (~7,7 MB) | **não** |
- No servidor, a página abre sem dados e, **depois do login**, o navegador baixa os dados em 3 partes de até 3 MB (`/disponibilidade/dados`). Cada parte exige sessão válida; o navegador confere o SHA-256 do conjunto antes de abrir.
- **Online (Vercel):** os dados ficam na tabela `disponibilidade_partes` do Supabase (RLS ligado, sem acesso pela chave pública). Para publicar ou atualizar, depois do gerador:
  ```powershell
  .venv\Scripts\python.exe painel\servidor\publicar_supabase.py disponibilidade
  ```
  Não precisa de novo deploy: o painel online passa a usar a versão nova.
- **O login só protege o que passa pelo servidor.** O arquivo HTML offline continua tendo todos os dados: não envie nem publique esse arquivo.

## Telas
| Tela | Para que serve |
|---|---|
| Visão geral | indicadores, vazão por bacia/CH/finalidade/requerimento/regional, sazonalidade, evolução anual. Clique nas barras para filtrar. |
| Mapa | pontos ou densidade de vazão; selecionar área filtra tudo; clique num uso → ficha → "Analisar este ponto". |
| Balanço por CH | demanda superficial × vazão outorgável (Q7,10 × %). Informe/importe a Q7,10 por CH (CSV `CH;Q710_m3s;pct`). |
| Análise de ponto | soma a demanda a montante pela ottobacia (Pfafstetter) e os poços num raio; simula um novo pedido. |
| Vencimentos e fila | calendário de validades, processos em análise, maiores pedidos e vencimentos. |
| Registros | tabela do recorte com busca e exportação CSV. |
| Qualidade dos dados | vazões atípicas, insignificantes acima do limite, sem ottobacia, etc. |
| Método e fontes | regras de cálculo e limitações. |

## Acessibilidade (meta: WCAG 2.2 nível AA / eMAG 3.1)
| Regra | Como o painel atende |
|---|---|
| Contraste | Texto ≥ 4,5:1; barras, pontos, bordas de campos e foco ≥ 3:1 (paleta conferida nos temas claro e escuro). |
| Teclado | Tudo funciona com Tab, Enter e Esc: barras e colunas dos gráficos, linhas das tabelas, abas (também com ← →) e mapa (setas movem, + e − ampliam, Enter abre o uso na mira, Esc fecha). Foco sempre visível (contorno de 3 px) e link "Pular para o conteúdo". |
| Texto alternativo | Cada gráfico tem descrição para leitor de tela e o botão "Ver dados em tabela"; o mapa descreve o recorte e as categorias; o resultado dos filtros é anunciado. |
| Rótulos | Todo campo tem rótulo ligado a ele (inclusive Q7,10 e % de cada CH, busca e arquivo de importação). |
| Não só a cor | Segunda série dos gráficos hachurada; mapa com símbolo por categoria ao aproximar; classificações com texto e símbolo (✓ ! ▲ ✕); item filtrado marcado com ✓. |
| Ampliação | Sem rolagem horizontal nem corte com zoom de 200% (conferido em todas as telas); só as tabelas largas rolam dentro da própria caixa. |

Os filtros do topo valem para todas as telas.

**Busca por número e licenciamento (filtros do topo):**
- *Nº do processo* e *Nº da portaria*: acha por parte do número; barras, pontos e zeros à esquerda não precisam ser iguais (`250/2001` acha `00250/2001`). Se o número só existir em outra situação (ex.: Vencido), o painel avisa.
- *Licenciamento ambiental*: Todos · Vinculados · Não vinculados (coluna "Vinculado ao Licenciamento" da planilha). A ficha do uso mostra o número do licenciamento, e o CSV dos Registros traz as duas colunas. A Q7,10 informada fica salva só no navegador de quem digitou.
