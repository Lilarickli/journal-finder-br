#!/usr/bin/env python3
"""
Enriquece data/journals.json com o prazo mediano de decisão/aceite (em dias)
sem precisar rebaixar os resumos do OpenAlex.

Fontes em cascata:
1. SciELO ArticleMeta (mediana de dias entre received e accepted)
2. PubMed E-utilities (mediana de dias entre received e accepted)
3. DOAJ API (publication_time_weeks * 7)
"""

from __future__ import annotations

import datetime as dt
import json
import re
import statistics
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
USER_AGENT = "JournalFinderBR/1.0"


def fetch_text(url: str, timeout: int = 10) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def fetch_json(url: str, timeout: int = 10) -> dict:
    return json.loads(fetch_text(url, timeout=timeout))


def from_scielo(issns: list[str], sample_size: int = 10) -> int | None:
    diffs: list[int] = []
    for issn in issns[:2]:
        ids_url = (
            f"https://articlemeta.scielo.org/api/v1/article/identifiers/"
            f"?collection=scl&issn={urllib.parse.quote(issn)}&limit={sample_size}"
        )
        try:
            objects = fetch_json(ids_url, timeout=8).get("objects") or []
        except Exception:
            continue

        for obj in objects[:sample_size]:
            code = obj.get("code")
            if not code:
                continue
            art_url = f"https://articlemeta.scielo.org/api/v1/article/?collection=scl&code={urllib.parse.quote(code)}"
            try:
                art = fetch_json(art_url, timeout=8)
                meta = art.get("article") or art
                rec = meta.get("v111")
                acc = meta.get("v113")
                rec_val = rec[0].get("_") if isinstance(rec, list) and rec else None
                acc_val = acc[0].get("_") if isinstance(acc, list) and acc else None
                if not rec_val or not acc_val:
                    continue
                r_str = re.sub(r"[^0-9]", "", str(rec_val))[:8]
                a_str = re.sub(r"[^0-9]", "", str(acc_val))[:8]
                if len(r_str) == 8 and len(a_str) == 8:
                    d_rec = dt.date(int(r_str[:4]), int(r_str[4:6]), int(r_str[6:8]))
                    d_acc = dt.date(int(a_str[:4]), int(a_str[4:6]), int(a_str[6:8]))
                    delta = (d_acc - d_rec).days
                    if 1 <= delta <= 1095:
                        diffs.append(delta)
            except Exception:
                continue
        if diffs:
            return int(round(statistics.median(diffs)))
    return None


def from_pubmed(issns: list[str], sample_size: int = 12) -> int | None:
    diffs: list[int] = []
    for issn in issns[:2]:
        search_url = (
            "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi?"
            + urllib.parse.urlencode({"db": "pubmed", "term": f"{issn}[ISSN]", "retmax": str(sample_size), "retmode": "json"})
        )
        try:
            pmids = fetch_json(search_url, timeout=8).get("esearchresult", {}).get("idlist", [])
            if not pmids:
                continue
            efetch_url = (
                "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?"
                + urllib.parse.urlencode({"db": "pubmed", "id": ",".join(pmids), "retmode": "xml"})
            )
            root = ET.fromstring(fetch_text(efetch_url, timeout=12))
            for art in root.findall(".//PubmedArticle"):
                dates: dict[str, dt.date] = {}
                for pd in art.findall(".//PubMedPubDate"):
                    status = pd.attrib.get("PubStatus")
                    if status in ("received", "accepted"):
                        y = pd.findtext("Year")
                        m = pd.findtext("Month") or "1"
                        d = pd.findtext("Day") or "1"
                        if y and y.isdigit():
                            dates[status] = dt.date(int(y), int(m), int(d))
                if "received" in dates and "accepted" in dates:
                    delta = (dates["accepted"] - dates["received"]).days
                    if 1 <= delta <= 1095:
                        diffs.append(delta)
        except Exception:
            continue
        if diffs:
            return int(round(statistics.median(diffs)))
    return None


def from_doaj(issns: list[str]) -> int | None:
    for issn in issns[:2]:
        url = f"https://doaj.org/api/search/journals/issn:{urllib.parse.quote(issn)}"
        try:
            results = fetch_json(url, timeout=8).get("results") or []
            if not results:
                continue
            weeks = results[0].get("bibjson", {}).get("publication_time_weeks")
            if isinstance(weeks, (int, float)) and weeks > 0:
                return int(round(weeks * 7))
        except Exception:
            continue
    return None


def main() -> None:
    j_path = DATA_DIR / "journals.json"
    if not j_path.exists():
        print("data/journals.json não encontrado.")
        return

    payload = json.loads(j_path.read_text(encoding="utf-8"))
    journals = payload.get("journals", [])
    updated = 0

    for i, j in enumerate(journals, 1):
        issns = j.get("issn") or []
        if not issns:
            continue
        days = from_scielo(issns)
        if days is None:
            days = from_pubmed(issns)
        if days is None and j.get("is_in_doaj"):
            days = from_doaj(issns)

        if days is not None:
            j["median_decision_days"] = days
            updated += 1
        if i % 20 == 0:
            print(f"Processados {i}/{len(journals)} periódicos (prazos encontrados: {updated})...")
        time.sleep(0.08)

    payload["updated_at"] = dt.datetime.now(dt.timezone.utc).isoformat()
    j_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Concluído! Prazos preenchidos para {updated}/{len(journals)} periódicos.")


if __name__ == "__main__":
    main()

