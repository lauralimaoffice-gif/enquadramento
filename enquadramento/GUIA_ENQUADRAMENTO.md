# Painel dos PEEs — acompanhamento da efetivação do enquadramento

Painel de acompanhamento das ações dos Programas de Efetivação do Enquadramento (PEEs) das 12 bacias mineiras
com programa de efetivação, com o mapa dos trechos da DO1 (Rio Piranga). Abre em **/enquadramento**, com o mesmo
login dos outros painéis do servidor.

- **Por bacia:** curva de avanço previsto × realizado, status das ações, avanço por componente e lista de ações
  (filtros por componente, programa, município, trecho, horizonte e status).
- **Por ação:** ficha com indicador de 0 a 1 (marcos de 25%), comprovações de execução com arquivos anexos e a
  validação pelo órgão ambiental. A nota da ação só conta depois de validada.
- **Mapa (DO1):** cada trecho é pintado pelo avanço validado das ações dos municípios que contribuem com carga para
  ele (média das notas, com a mesma ponderação do painel). Trecho sem comprovação validada ou sem ação no PEE
  aparece como **0%, não efetivado**. Clique no trecho (ou use o campo "Escolher trecho") para ver metas de classe,
  municípios, investimento e o botão que filtra a lista de ações daquele trecho.

## Usar no computador

```powershell
cd C:\Users\whphe\enquadramento
.venv\Scripts\python.exe painel\servidor\app.py
```

Abra http://127.0.0.1:8080/enquadramento.

## Papéis

| Quem | O que faz |
|---|---|
| Qualquer usuário do painel | vê tudo; registra comprovações (com PDF ou imagem anexados); apaga as próprias enquanto não forem validadas |
| Validador | valida ou devolve comprovações (escolhido pelo gestor na seção "Validação pelo órgão ambiental") |
| Gestor | tudo acima, mais: ajustes de prazo e "não executada", síntese da análise crítica, lista de validadores, apagar qualquer comprovação |

Tornar alguém gestor (ou tirar):

```powershell
.venv\Scripts\python.exe painel\servidor\usuarios.py gestor <usuario> sim
```

O servidor confere cada gravação: autor, datas, validador e bacia são preenchidos por ele, não pelo navegador.
Anexos: só PDF e imagens (o tipo é conferido pelo conteúdo), até 32 MB no computador e 4 MB online (limite da Vercel).

## Onde ficam os dados

| O quê | Arquivo | No Git? |
|---|---|---|
| Página do painel | `painel/servidor/enquadramento.html` | sim |
| Catálogo de ações dos PEEs (dados públicos dos estudos) | `painel/servidor/enquadramento_catalogo.json` | sim |
| Traçado dos trechos da DO1 | `painel/servidor/enquadramento_mapa_DO1.json` | sim |
| Comprovações, validações, ajustes, sínteses | `painel/servidor/instance/enquadramento.json` (online: tabela `pee_docs` do Supabase) | não |
| Arquivos anexados | `painel/servidor/instance/anexos/` (online: tabela `pee_anexos`) | não |

Faça cópia de segurança de `painel/servidor/instance/` de vez em quando: é ali que ficam as comprovações enquanto o painel roda só no computador.

## Gerar o traçado dos trechos de novo

Só é preciso se o estudo ou a base do GeoServer mudarem.

```powershell
.venv\Scripts\python.exe enquadramento\build_mapa_enquadramento.py "C:\Enq_Igam\Docs_Base\Enquadramentos_2026\DOCE\DO1"
```

Precisa de internet (GeoServer do Sisema) e do `pdftotext` (vem com o Git para Windows, em `C:\Program Files\Git\ucrt64\bin`;
ponha essa pasta no PATH). Usa o cache em `enquadramento\.cache` (fora do Git); apague a pasta para ler o PDF e o GeoServer de novo.
O gerador confere que todo trecho do mapa existe no catálogo do painel.

## Fontes e limites

- Ações, indicadores, custos e trechos: quadros de ações dos PEEs (Doce: Produto 06; SF2/SF4: P5; SM1/MU1: R14; GD1/GD2:
  Proposta de Enquadramento). Detalhes no rodapé do painel.
- Traçado: fichas-resumo por trecho do PP06 da DO1 (ENGECORPS/ANA, 2023), Tomo II, Apêndice III, e GeoServer IDE-Sisema.
  Em 7 trechos (DO1-13, 31, 33, 34, 37, 101 e 102) a lista de ottotrechos da ficha repete a de outro trecho ou não existe
  na base; o traçado foi refeito pelo curso d'água entre as coordenadas da ficha. O painel avisa isso no detalhe do trecho.
- Os 18 trechos de rios federais (Uniao-*) não têm ficha no estudo nem traçado no mapa; as ações deles continuam na lista.
- Só a DO1 tem mapa por enquanto. Para outra bacia, gere `enquadramento_mapa_<BACIA>.json` no mesmo formato: o painel mostra
  o mapa sozinho quando o arquivo existe.
