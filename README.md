# Journal Finder BR

Buscador e ranqueador de periódicos científicos brasileiros a partir do **título e resumo do artigo**, adaptado ao momento do pesquisador (*Equilibrado*, *Urgência/Defesa*, *Meta PPG/Qualis* ou *Sem verba / APC R$ 0*), com **TF-IDF bilíngue (PT/EN)** e página de transparência metodológica.

## Estrutura do projeto

- `index.html`: interface estática e motor de ranqueamento em JavaScript (roda 100% no navegador).
- `metodologia.html`: página de metodologia e painel em tempo real com a cobertura dos indicadores da base.
- `data/journals.json`: base de periódicos brasileiros (OpenAlex + Qualis 2021–2024 + prazos de decisão + status de subsídio CAPES/PROAP).
- `data/qualis_2021_2024.xlsx`: planilha oficial do Qualis Periódicos 2021–2024 (Plataforma Sucupira) usada no cruzamento por ISSN.
- `data/apc_overrides.json`: correções manuais de taxas em R$ ou US$ não listadas no OpenAlex.
- `data/calls.json`: chamadas abertas de periódicos (em integração).
- `scripts/fetch_data.py`: coleta periódicos brasileiros e resumos recentes via OpenAlex API e cruza com `qualis_2021_2024.xlsx`.
- `scripts/fetch_decision_times.py`: calcula a mediana de dias entre submissão e aceite (SciELO ArticleMeta, PubMed E-utilities e DOAJ).
- `scripts/fetch_calls.py`: coletor de chamadas abertas de periódicos (`tipo=Periódico`) com link oficial externo da revista.
- `.github/workflows/update-data.yml`: atualização automática semanal via GitHub Actions.

## Testar localmente

Como o navegador bloqueia `fetch()` em arquivos abertos via `file://`, rode um servidor local simples na pasta do projeto:

```bash
cd journal-finder-br
python3 -m http.server 8000
```

Depois abra `http://localhost:8000` no navegador.

## Atualizar a base manualmente

```bash
python3 scripts/fetch_data.py
python3 scripts/fetch_decision_times.py
python3 scripts/fetch_calls.py
```

## Publicar de graça no GitHub + GitHub Pages

### Usando o GitHub CLI (`gh`)
```bash
gh repo create journal-finder-br --public --source=. --remote=origin --push
gh api -X POST repos/:owner/journal-finder-br/pages -f source[branch]=main -f source[path]=/
gh workflow run "Atualizar base de periódicos (OpenAlex)"
```

### Ou pelo navegador
1. Crie um repositório público no GitHub chamado `journal-finder-br` e envie esta pasta (`git push -u origin main`).
2. Em **Settings** -> **Pages**, selecione a branch **`main`** e a pasta **`/ (root)`** e clique em **Save**.
3. Na aba **Actions**, execute **Atualizar base de periódicos (OpenAlex)** para atualizar os dados automaticamente.

Seu site ficará no ar gratuitamente em `https://SEU_USUARIO.github.io/journal-finder-br/`.
