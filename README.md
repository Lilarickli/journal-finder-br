# Journal Finder BR

Buscador e ranqueador de periódicos científicos brasileiros a partir do **resumo do artigo**, adaptado ao momento do pesquisador (urgência de defesa, meta Qualis, ausência de verba para APC) e com destaque para **chamadas abertas (dossiês temáticos)**.

## Estrutura do projeto

- `index.html`: interface estática e motor de ranqueamento em JavaScript (roda 100% no navegador).
- `data/journals.json`: base de periódicos (já inclui um conjunto inicial para testes imediatos).
- `data/calls.json`: chamadas abertas de periódicos (`tipo=Periódico`).
- `scripts/fetch_data.py`: script Python (sem dependências externas) que atualiza `data/journals.json` via OpenAlex API e cruza com `data/qualis.csv` (opcional).
- `.github/workflows/update-data.yml`: atualização automática semanal via GitHub Actions.

## Testar localmente no seu computador

Como o navegador bloqueia `fetch()` em arquivos abertos via `file://`, rode um servidor local simples na pasta do projeto:

```bash
cd journal-finder-br
python3 -m http.server 8000
```

Depois abra `http://localhost:8000` no navegador.

## Atualizar com mais revistas do Brasil (OpenAlex)

```bash
python3 scripts/fetch_data.py
```

Se quiser incluir os estratos oficiais do **Qualis CAPES**, baixe a planilha da Plataforma Sucupira, salve como `data/qualis.csv` com as colunas `issn,area,estrato` e rode `python3 scripts/fetch_data.py` novamente.

## Publicar de graça no GitHub + Cloudflare Pages

1. Crie um repositório no GitHub (ex.: `journal-finder-br`) e envie esta pasta:
   ```bash
   git init
   git add .
   git commit -m "feat: estrutura inicial do Journal Finder BR"
   git branch -M main
   git remote add origin https://github.com/SEU_USUARIO/journal-finder-br.git
   git push -u origin main
   ```
2. No painel do **Cloudflare** (`dash.cloudflare.com`):
   - Vá em **Workers & Pages** -> **Create** -> **Pages** -> **Connect to Git**.
   - Selecione o repositório `journal-finder-br`.
   - Em **Build settings**:
     - *Framework preset:* `None`
     - *Build command:* *(deixe vazio)*
     - *Build output directory:* `.`
   - Clique em **Save and Deploy**.
3. Seu site ficará no ar gratuitamente em `https://journal-finder-br.pages.dev` e será republicado automaticamente sempre que você ou o GitHub Actions atualizarem os arquivos `.json`.

