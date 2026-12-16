# Guia do Painel — Efluente e Corpo Receptor

## Como abrir
Dê dois cliques em `Painel_Efluente_CorpoReceptor.html`. O painel abre no Chrome ou no Edge e funciona sem internet, sem instalar nada e sem licença: os dados estão dentro do próprio arquivo. Para compartilhar, envie esse arquivo (cerca de 570 KB) ou publique na VPS como página estática.

**Identidade visual:** padrão do Igam (igam.mg.gov.br): logotipo oficial embutido (`painel/assets/`), azul-petróleo `#3E6071`, fonte Inter. Sem internet, o painel usa a fonte do sistema no lugar da Inter; o resto não muda.

## Como usar
- **Filtros** (faixa cinza no topo) valem para todas as telas: classe, ponto, parâmetro, período (De/Até) e norma vigente.
  - *Incluir limites que só constam da DN*: ligado, usa também os limites que a planilha não traz (ABS; nitrato, N amoniacal e sulfeto na Classe 2). Desligado, conta só o que a planilha define.
  - *Mostrar dados suspeitos*: exibe nos gráficos os resultados marcados como suspeitos (eles nunca entram na contagem de não conformidades).
- **Telas**
  - *Visão geral*: indicadores, não conformidades por campanha, parâmetros que mais violam e a lista de alertas com o enquadramento sugerido.
  - *Conformidade*: mapa de calor ponto × parâmetro (% de não conformidade) e a lista completa das não conformidades. Clique numa célula para abrir a série.
  - *Série histórica*: um parâmetro em até 5 pontos, com a linha do limite. Escala logarítmica automática quando os valores variam muito (coliformes).
  - *Cobertura do monitoramento*: o que foi medido, não monitorado, laudo não apresentado, ponto seco ou sem vazão em cada campanha.
  - *Gestão documental*: protocolos (entrega × vencimento), laudos não apresentados e pendentes.
  - *Qualidade dos dados*: o que precisa ser conferido nos laudos (unidades, linha 39, valores atípicos).
  - *Referência normativa*: padrões de lançamento DN 01/2008 × DN 08/2022, limites de classe, comparativo de artigos e os códigos do Decreto 47.383/2018.
- **Exportar CSV** em cada tabela leva o recorte filtrado para o Excel. **Imprimir / PDF** gera um relatório com todas as telas.

## Acessibilidade (meta: WCAG 2.2 nível AA / eMAG 3.1)
Vale para o painel e para as telas de login e troca de senha.
- **Contraste:** texto ≥ 4,5:1; linhas, barras, bordas de campos e foco ≥ 3:1, nos temas claro e escuro.
- **Teclado:** Tab e Enter (ou Espaço) acionam barras, colunas e células do mapa de conformidade; na série histórica, as setas ← → leem cada campanha; abas com ← →; Esc fecha a dica. O foco tem contorno de 3 px e volta ao mesmo controle quando a tela se redesenha. Há o link "Pular para o conteúdo".
- **Texto alternativo:** cada gráfico tem descrição para leitor de tela e tabela com os valores ("Ver dados em tabela" / "Ver tabela").
- **Rótulos:** todos os campos têm rótulo; na tela de login o erro fica ligado ao campo de senha e, na troca de senha, as regras ficam ligadas ao campo da nova senha.
- **Não só a cor:** resultado não conforme é um losango (os demais são círculos); pontos P06–P10 usam linha tracejada; mapas de calor mostram número ou sigla em cada célula; códigos condicionados têm borda tracejada.
- **Ampliação:** sem rolagem horizontal com zoom de 200%; só as tabelas largas e os mapas de calor rolam dentro da própria caixa.

## Regras dos alertas
| Alerta | Regra |
|---|---|
| Não conforme | resultado fora do limite da classe (N amoniacal: limite pelo pH da mesma amostra) |
| Crítico | excedência grave **ou** reincidência |
| Excedência grave | resultado ≥ 2× o limite máximo (OD abaixo da metade do mínimo) |
| Reincidente | mesmo ponto e parâmetro não conforme em 2 campanhas seguidas |
| Lacuna | parâmetro com limite "não monitorado" ou "não encontrado nos protocolos" |

## Enquadramento (Decreto Estadual nº 47.383/2018)
O painel **sugere** códigos; a tipificação é decisão do agente fiscal. Códigos com borda tracejada dependem de condição.

| Situação | Sugestão | Condição |
|---|---|---|
| Não conformidade no corpo receptor | **115** (Anexo I, Leve) | **114** (Gravíssima) só se comprovado que resultou em poluição/dano; no Anexo II: 218 / 217, e **211** se houver outorga de lançamento descumprida |
| Laudo não apresentado, fora do prazo ou incompleto | **105** (Anexo I, Grave; +0,50% por relatório de automonitoramento) | **235** (Anexo II) se a condicionante estiver na outorga |
| Parâmetro não monitorado | **105** | só se o parâmetro constar do programa de automonitoramento aprovado |
| Dado suspeito | nenhum automático | **127** só se comprovada informação falsa, enganosa ou omissa |

Fonte: texto consolidado do Decreto 47.383/2018 na ALMG (https://www.almg.gov.br/legislacao-mineira/texto/DEC/47383/2018/). O "Decreto 48.383/2018" não existe; o decreto que tipifica as infrações em MG é o 47.383/2018.

## Como atualizar
1. Atualize a base em `docs/Efluente_CorpoReceptor_validado.xlsx` (mesmas abas e colunas).
2. Rode, na pasta `treinamento`:
   ```
   python painel/build_painel.py
   ```
3. O script confere as contagens (linhas, não conformidades, protocolos, pendências) e só gera o painel se elas baterem. O arquivo novo substitui `painel/Painel_Efluente_CorpoReceptor.html`.

Arquivos: `build_painel.py` (prepara os dados, calcula alertas e enquadramento, testa) · `template.html` (telas e gráficos) · `Painel_Efluente_CorpoReceptor.html` (o painel pronto).

## Limitações conhecidas
- Unidades de nitrato, N amoniacal, sulfeto, fosfato e ABS precisam ser confirmadas nos laudos (aba Qualidade dos dados).
- Sem mapa: a planilha não tem coordenadas dos pontos.
- Sem eficiência de tratamento: a aba de lançamento traz só os padrões, não resultados de efluente.
- O porte do empreendimento não consta da planilha, então o painel mostra as faixas de multa mas não calcula o valor.
