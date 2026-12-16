# Mapa de Efetivação do Enquadramento — CH DO1 (Rio Piranga)

Mapa interativo dos 61 trechos do Programa de Efetivação do Enquadramento (PEE) da DO1. Clique em um trecho
(ou escolha na lista ao lado, pelo teclado) para ver:

- o **percentual de efetivação**: ações concluídas ÷ ações previstas para os municípios que contribuem com carga para o trecho;
- as metas de classe para 2027, 2032 e 2042 e o investimento estimado;
- as ações de cada município contribuinte, com custo e status.

## Gerar o mapa

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python.exe build_mapa_enquadramento.py "C:\Enq_Igam\Docs_Base\Enquadramentos_2026\DOCE\DO1"
```

Precisa de internet (GeoServer do Sisema) e do `pdftotext` (vem com o Git para Windows, em `C:\Program Files\Git\ucrt64\bin`; ponha essa pasta no PATH).
Na primeira vez, baixa a geometria e cria `acoes_DO1.xlsx`. As outras vezes usam o cache (`.cache`);
apague essa pasta para ler o PDF e o GeoServer de novo.

Resultado: `Mapa_Enquadramento_DO1.html`. Abra pelo navegador. O mapa-base e a camada de classes vêm da internet.

## Informar o andamento das ações

1. Abra `acoes_DO1.xlsx` e preencha a coluna **status** (lista: Não informado, Não iniciada, Em andamento, Concluída),
   com data, fonte da informação e observação.
2. Rode o gerador de novo. O mapa recalcula os percentuais.

No próprio mapa também é possível mudar o status. A mudança fica só naquele navegador. Use **Exportar andamento (CSV)** para levar o resultado à planilha.

## Fontes e limites

- Ações, municípios, metas e investimento: PP06 – Proposta de Enquadramento e Programa de Efetivação da DO1 (ENGECORPS/ANA, 2023),
  Tomo II, Apêndice III (fichas-resumo por município e por trecho); DN CERH-MG nº 88/2023.
- Geometria: GeoServer IDE-Sisema (camada de IQA por ottotrecho, a partir dos cotrechos de cada ficha).
- Em 7 trechos (DO1-13, 31, 33, 34, 37, 101 e 102), a lista de cotrechos da ficha repete a de outro trecho ou não existe na base.
  O traçado foi refeito pelo curso d'água da camada de enquadramento DO1, entre as coordenadas de início e fim da ficha.
  O mapa avisa isso no detalhe do trecho.
- Uma ação municipal conta para todos os trechos que o município alcança. "Em andamento" não entra no percentual.
- Trechos de rios federais (Uniao-*) não têm ficha no estudo e não aparecem.

## Dados fora do Git

Só o cache fica fora do repositório (veja `.gitignore`). A planilha de status (`acoes_DO1.xlsx`) e o mapa gerado (`Mapa_Enquadramento_DO1.html`) são versionados junto com o gerador, o template e este guia: depois de atualizar a planilha e gerar o mapa de novo, faça commit dos dois.
