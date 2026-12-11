#!/usr/bin/env python3
"""
Coletor de chamadas abertas de periódicos a partir do Radar de Chamadas (tipo=Periódico).
Extrai apenas chamadas de periódicos e salva sempre o link oficial externo da revista.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"


def scrape_radar_calls() -> list[dict]:
    """
    Coleta chamadas de tipo=Periódico no Radar de Chamadas usando Playwright,
    extraindo apenas links externos oficiais das revistas.
    """
    try:
        from playwright.sync_api import sync_playwright  # type: ignore
    except ImportError:
        print("Playwright não instalado; instale com: pip install playwright && playwright install chromium")
        return []

    calls: list[dict] = []
    seen_urls: set[str] = set()
    target_url = "https://radar-de-chamadas.netlify.app/?tipo=Peri%C3%B3dico"

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.goto(target_url, wait_until="networkidle", timeout=30000)
        page.wait_for_timeout(2000)

        cards = page.evaluate(
            """() => {
                const out = [];
                const els = document.querySelectorAll('article, [class*="card"], [class*="Card"]');
                for (const el of els) {
                    const text = (el.innerText || '').trim();
                    const links = Array.from(el.querySelectorAll('a[href]'))
                        .map(a => a.href)
                        .filter(h => h.startsWith('http') && !h.includes('radar-de-chamadas.netlify.app'));
                    if (text && links.length > 0) {
                        out.push({ text, url: links[0] });
                    }
                }
                return out;
            }"""
        )
        browser.close()

    for card in cards:
        url = card["url"].strip()
        if url in seen_urls:
            continue
        seen_urls.add(url)

        lines = [ln.strip() for ln in card["text"].splitlines() if ln.strip()]
        if not lines:
            continue
        title = lines[0][:180]
        journal_name = lines[1][:140] if len(lines) > 1 else lines[0][:140]
        summary = " ".join(lines[2:])[:320]
        date_match = re.search(r"\b(\d{2}/\d{2}/\d{4}|\d{4}-\d{2}-\d{2})\b", card["text"])
        deadline = None
        if date_match:
            raw_d = date_match.group(1)
            if "/" in raw_d:
                dd, mm, yyyy = raw_d.split("/")
                deadline = f"{yyyy}-{mm}-{dd}"
            else:
                deadline = raw_d

        calls.append(
            {
                "journal_name": journal_name,
                "issn": "",
                "title": title,
                "summary": summary,
                "deadline": deadline,
                "area": "Geral",
                "url": url,
            }
        )
    return calls


def main() -> None:
    calls_path = DATA_DIR / "calls.json"
    collected = scrape_radar_calls()
    payload = {
        "updated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "source": "Radar de Chamadas (tipo=Periódico — links externos oficiais)",
        "count": len(collected),
        "calls": collected,
    }
    calls_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Salvo {len(collected)} chamadas em {calls_path}")


if __name__ == "__main__":
    main()
