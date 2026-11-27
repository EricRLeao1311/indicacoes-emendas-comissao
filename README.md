# Indicações de Emendas de Comissão 2025

Relatório interativo (GitHub Pages) das indicações de emendas de comissão da Câmara dos Deputados e do Senado Federal em 2025, no padrão visual da Central das Emendas.

- **Dado principal:** planilhas consolidadas de indicações (Câmara e Senado).
- **Complementos:** execução (empenho ao CNPJ indicado, na mesma emenda) pelos documentos de emendas do Portal da Transparência; partido, UF e foto pelas APIs de dados abertos da Câmara e do Senado; logos dos partidos pela Wikipédia (Câmara quando não há); mapa das UFs pela API de malhas do IBGE.
- Indicações canceladas ficam fora dos totais.

## Atualizar

```
python scripts/indicacoes.py <1-Consolidado-CD.xlsx> <1-Consolidado-SF.xlsx> <pasta com docs.parquet e emendas.parquet>
```
O script espera os JSONs das APIs em `api/` ao lado dele e grava em `site/data/`; copie o conteúdo de `site/` para a raiz do repositório.
