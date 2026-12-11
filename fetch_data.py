#!/usr/bin/env python3
"""
Coletor multi-área de periódicos científicos brasileiros para o Journal Finder BR.
Usa apenas a biblioteca padrão do Python (sem dependências externas).

Fontes:
- OpenAlex API (periódicos com country_code:BR, todas as áreas + tópicos + resumos recentes)
- Tabela Qualis 2021-2024 opcional em data/qualis_2021_2024.csv ou data/qualis.csv (exportação Sucupira)
- Sobrescritas manuais de taxas em data/apc_overrides.json (ex.: taxas em BRL não listadas no OpenAlex)
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import re
import statistics
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

USER_AGENT = "JournalFinderBR/1.0 (mailto:contato@exemplo.org)"
OPENALEX_BASE = "https://api.openalex.org"

CAPES_TRANSFORMATIVE_PUBLISHERS = (
    "elsevier",
    "springer",
    "nature",
    "wiley",
    "ieee",
    "american chemical society",
    "royal society",
    "association for computing machinery",
)


def fetch_json(url: str, timeout: int = 30) -> dict:
    """Faz requisição GET e retorna JSON."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def reconstruct_abstract(inverted_index: dict | None) -> str:
    """Reconstrói texto de abstract a partir do formato inverted_index do OpenAlex."""
    if not inverted_index:
        return ""
    words: dict[int, str] = {}
    for word, positions in inverted_index.items():
        for pos in positions:
            words[pos] = word
    return " ".join(words[i] for i in sorted(words.keys()))


def normalize_issn(issn: str) -> str:
    """Padroniza ISSN para formato XXXX-XXXX."""
    clean = re.sub(r"[^0-9Xx]", "", issn or "").upper()
    if len(clean) == 8:
        return f"{clean[:4]}-{clean[4:]}"
    return clean


def _read_xlsx_rows(xlsx_path: Path) -> list[dict[str, str]]:
    """Lê a primeira planilha de um arquivo .xlsx usando apenas a stdlib do Python."""
    rows: list[list[str]] = []
    with zipfile.ZipFile(xlsx_path, "r") as zf:
        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in root.iter():
                if si.tag.endswith("}si"):
                    texts = [t.text or "" for t in si.iter() if t.tag.endswith("}t")]
                    shared_strings.append("".join(texts))

        sheet_name = next(
            (n for n in sorted(zf.namelist()) if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")),
            None,
        )
        if not sheet_name:
            return []

        sheet_root = ET.fromstring(zf.read(sheet_name))
        for row_el in sheet_root.iter():
            if not row_el.tag.endswith("}row"):
                continue
            current_row: list[str] = []
            for c_el in row_el:
                if not c_el.tag.endswith("}c"):
                    continue
                cell_type = c_el.attrib.get("t", "")
                val = ""
                if cell_type == "inlineStr":
                    val = "".join(t.text or "" for t in c_el.iter() if t.tag.endswith("}t"))
                else:
                    v_el = next((ch for ch in c_el if ch.tag.endswith("}v")), None)
                    if v_el is not None and v_el.text is not None:
                        if cell_type == "s":
                            idx = int(v_el.text)
                            val = shared_strings[idx] if idx < len(shared_strings) else ""
                        else:
                            val = v_el.text
                current_row.append(val.strip())
            if any(current_row):
                rows.append(current_row)

    if not rows:
        return []
    headers = [h.strip().lower() for h in rows[0]]
    return [
        {headers[i]: (r[i] if i < len(r) else "") for i in range(len(headers)) if headers[i]}
        for r in rows[1:]
    ]


def load_qualis_map(data_dir: Path) -> dict[str, dict[str, str]]:
    """
    Carrega mapeamento opcional de Qualis CAPES (2021-2024) a partir de
    data/qualis_2021_2024.xlsx, data/qualis_2021_2024.csv ou data/qualis.csv.
    """
    qualis_by_issn: dict[str, dict[str, str]] = {}
    file_path = next(
        (
            p
            for p in (
                data_dir / "qualis_2021_2024.xlsx",
                data_dir / "qualis_2021_2024.csv",
                data_dir / "qualis.csv",
            )
            if p.exists()
        ),
        None,
    )
    if file_path is None:
        return qualis_by_issn

    if file_path.suffix.lower() == ".xlsx":
        records = _read_xlsx_rows(file_path)
    else:
        with file_path.open("r", encoding="utf-8-sig") as f:
            sample = f.read(2048)
            f.seek(0)
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
            records = [
                {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
                for row in csv.DictReader(f, dialect=dialect)
            ]

    for norm_keys in records:
        issn = normalize_issn(norm_keys.get("issn", ""))
        area = (
            norm_keys.get("área de avaliação")
            or norm_keys.get("area de avaliacao")
            or norm_keys.get("area")
            or norm_keys.get("área")
            or "Geral"
        )
        estrato = norm_keys.get("estrato") or norm_keys.get("qualis") or ""
        if issn and estrato:
            qualis_by_issn.setdefault(issn, {})[area] = estrato
    return qualis_by_issn


def classify_subsidy(publisher: str, free_to_publish: bool) -> dict[str, str]:
    """Classifica elegibilidade a subsídio CAPES (PADICT/Acordos Transformativos) ou PROAP/faculdade."""
    if free_to_publish:
        return {
            "type": "diamante",
            "label": "Sem taxa (Acesso Aberto Diamante)",
        }
    pub_lower = (publisher or "").lower()
    if any(p in pub_lower for p in CAPES_TRANSFORMATIVE_PUBLISHERS):
        return {
            "type": "capes_acordo",
            "label": "Possível subsídio CAPES (Acordo Transformativo / Portaria 224/2026) — checar elegibilidade da revista e vínculo institucional",
        }
    return {
        "type": "proap_faculdade",
        "label": "Sem acordo CAPES direto — verificar subsídio via PROAP/PPG ou edital da sua faculdade",
    }


def load_apc_overrides(json_path: Path) -> dict[str, dict]:
    """Carrega correções manuais de taxa (ex.: taxas em R$) indexadas por ISSN."""
    if not json_path.exists():
        return {}
    try:
        return json.loads(json_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def fetch_scielo_acceptance_days(issns: list[str], sample_size: int = 12) -> int | None:
    """
    Calcula a mediana de dias entre submissão (received) e aceite (accepted)
    nos últimos artigos indexados no SciELO ArticleMeta para o ISSN.
    """
    diffs: list[int] = []
    for issn in issns[:2]:
        ids_url = (
            f"http://articlemeta.scielo.org/api/v1/article/identifiers/"
            f"?collection=scl&issn={urllib.parse.quote(issn)}&limit={sample_size}"
        )
        try:
            ids_data = fetch_json(ids_url, timeout=10)
            objects = ids_data.get("objects") or []
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError):
            continue

        for obj in objects[:sample_size]:
            code = obj.get("code")
            if not code:
                continue
            art_url = f"http://articlemeta.scielo.org/api/v1/article/?collection=scl&code={urllib.parse.quote(code)}"
            try:
                art = fetch_json(art_url, timeout=10)
                article_meta = art.get("article") or {}
                # Campos padrão SciELO (v111 = data recebimento, v113 = data aceite; ou ISO strings)
                rec_raw = (
                    (article_meta.get("v111") or [{}])[0].get("_")
                    if isinstance(article_meta.get("v111"), list)
                    else None
                )
                acc_raw = (
                    (article_meta.get("v113") or [{}])[0].get("_")
                    if isinstance(article_meta.get("v113"), list)
                    else None
                )
                if not rec_raw or not acc_raw:
                    continue
                rec_clean = re.sub(r"[^0-9]", "", str(rec_raw))[:8]
                acc_clean = re.sub(r"[^0-9]", "", str(acc_raw))[:8]
                if len(rec_clean) == 8 and len(acc_clean) == 8:
                    d_rec = dt.date(int(rec_clean[:4]), int(rec_clean[4:6]), int(rec_clean[6:8]))
                    d_acc = dt.date(int(acc_clean[:4]), int(acc_clean[4:6]), int(acc_clean[6:8]))
                    delta = (d_acc - d_rec).days
                    if 1 <= delta <= 1095:
                        diffs.append(delta)
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError, KeyError, IndexError):
                continue
        if diffs:
            return int(round(statistics.median(diffs)))
    return None


def fetch_doaj_metadata(issns: list[str]) -> int | None:
    """Consulta a API do DOAJ para obter o tempo médio até publicação (em dias)."""
    for issn in issns[:2]:
        url = f"https://doaj.org/api/search/journals/issn:{urllib.parse.quote(issn)}"
        try:
            data = fetch_json(url, timeout=10)
            results = data.get("results") or []
            if not results:
                continue
            weeks = results[0].get("bibjson", {}).get("publication_time_weeks")
            if isinstance(weeks, (int, float)) and weeks > 0:
                return int(round(weeks * 7))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError):
            continue
    return None


def fetch_recent_abstracts(source_id: str, limit: int = 12) -> str:
    """Busca títulos e resumos recentes de artigos originais de um periódico no OpenAlex."""
    short_id = source_id.rstrip("/").split("/")[-1]
    params = urllib.parse.urlencode(
        {
            "filter": f"primary_location.source.id:{short_id},publication_year:>2022,type:article",
            "per-page": str(limit),
            "sort": "publication_date:desc",
            "select": "title,abstract_inverted_index",
        }
    )
    url = f"{OPENALEX_BASE}/works?{params}"
    try:
        data = fetch_json(url, timeout=20)
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
        return ""

    snippets: list[str] = []
    for work in data.get("results", []):
        title = (work.get("title") or "").strip()
        abstract = reconstruct_abstract(work.get("abstract_inverted_index"))
        if title or abstract:
            snippets.append(f"{title}. {abstract}".strip())
    return " ".join(snippets)[:4500]


def fetch_brazilian_journals(max_journals: int = 200, fetch_abstracts: bool = True) -> list[dict]:
    """Coleta periódicos brasileiros de todas as áreas no OpenAlex ordenados por volume de publicação."""
    qualis_map = load_qualis_map(DATA_DIR)
    apc_overrides = load_apc_overrides(DATA_DIR / "apc_overrides.json")
    journals: list[dict] = []
    page = 1
    per_page = 50

    while len(journals) < max_journals:
        params = urllib.parse.urlencode(
            {
                "filter": "country_code:BR,type:journal",
                "sort": "works_count:desc",
                "per-page": str(per_page),
                "page": str(page),
            }
        )
        url = f"{OPENALEX_BASE}/sources?{params}"
        data = fetch_json(url)
        results = data.get("results", [])
        if not results:
            break

        for src in results:
            if len(journals) >= max_journals:
                break

            issns = [normalize_issn(i) for i in (src.get("issn") or []) if i]
            issn_l = normalize_issn(src.get("issn_l") or "")
            if issn_l and issn_l not in issns:
                issns.insert(0, issn_l)

            qualis: dict[str, str] = {}
            override: dict = {}
            for code in issns:
                if code in qualis_map:
                    qualis.update(qualis_map[code])
                if code in apc_overrides and not override:
                    override = apc_overrides[code]

            topics = [
                t.get("display_name", "")
                for t in (src.get("topics") or [])[:10]
                if t.get("display_name")
            ]

            primary_field = "Multidisciplinar"
            if src.get("topics"):
                field_obj = src["topics"][0].get("field") or {}
                domain_obj = src["topics"][0].get("domain") or {}
                primary_field = field_obj.get("display_name") or domain_obj.get("display_name") or "Multidisciplinar"

            apc_usd = override.get("apc_usd", src.get("apc_usd"))
            apc_brl = override.get("apc_brl")
            is_oa = bool(src.get("is_oa"))

            if "free_to_publish" in override:
                free_to_publish = bool(override["free_to_publish"])
            else:
                free_to_publish = is_oa and (apc_usd is None or apc_usd == 0) and (apc_brl is None or apc_brl == 0)

            recent_text = ""
            if fetch_abstracts and src.get("id"):
                recent_text = fetch_recent_abstracts(src["id"], limit=12)
                time.sleep(0.1)

            summary_stats = src.get("summary_stats") or {}
            publisher = src.get("host_organization_name") or ""
            is_in_doaj = bool(src.get("is_in_doaj"))
            decision_days = fetch_scielo_acceptance_days(issns)
            if decision_days is None and is_in_doaj:
                decision_days = fetch_doaj_metadata(issns)
            journals.append(
                {
                    "id": src.get("id", ""),
                    "name": src.get("display_name", "Sem título"),
                    "issn": issns,
                    "homepage": src.get("homepage_url") or "",
                    "publisher": publisher,
                    "is_oa": is_oa,
                    "is_in_doaj": is_in_doaj,
                    "apc_usd": apc_usd,
                    "apc_brl": apc_brl,
                    "free_to_publish": free_to_publish,
                    "subsidy": classify_subsidy(publisher, free_to_publish),
                    "works_count": src.get("works_count", 0),
                    "mean_citedness_2yr": round(float(summary_stats.get("2yr_mean_citedness") or 0.0), 2),
                    "field": primary_field,
                    "topics": topics,
                    "qualis_2021_2024": qualis,
                    "qualis": qualis,
                    "median_decision_days": decision_days,
                    "recent_corpus": recent_text,
                }
            )

        page += 1
        time.sleep(0.15)

    return journals


def main() -> None:
    print("Coletando periódicos brasileiros de todas as áreas via OpenAlex...")
    journals = fetch_brazilian_journals(max_journals=200, fetch_abstracts=True)
    payload = {
        "updated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "source": "OpenAlex (country_code:BR, type:journal - todas as áreas)",
        "count": len(journals),
        "journals": journals,
    }
    out_file = DATA_DIR / "journals.json"
    out_file.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Salvo {len(journals)} periódicos em {out_file}")


if __name__ == "__main__":
    main()
