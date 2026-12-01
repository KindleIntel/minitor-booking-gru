import json
import os
import re
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError

PAGE_URL = "https://ri.bb.com.br/publicacoes-e-comunicados/fatos-relevantes-comunicados-e-avisos/"
STATE_FILE = Path("ri_state.json")
MAX_HISTORY = 800

def telegram_notify(message):
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    chat_id = os.environ["TELEGRAM_CHAT_ID"]
    data = urllib.parse.urlencode({"chat_id": chat_id, "text": message}).encode()
    request = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=data,
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=25) as response:
        result = json.loads(response.read().decode("utf-8"))
    if not result.get("ok"):
        raise RuntimeError("Telegram recusou a notificação do monitor RI.")

def collect_publications(page):
    return page.evaluate("""() => {
      const categoryNames = [
        {name: "Fato Relevante", re: /fatos?\\s+relevantes?/i},
        {name: "Comunicado ao Mercado", re: /comunicados?\\s+ao\\s+mercado/i}
      ];
      const headings = Array.from(document.querySelectorAll("h1,h2,h3,h4,h5,[role='heading']"));
      const dateRe = /\\b(\\d{2}[\\/.-]\\d{2}[\\/.-]\\d{4}|\\d{4}-\\d{2}-\\d{2})\\b/;
      const isDocument = (href) =>
        /\\.(pdf|docx?|xlsx?|pptx?)(?:[?#]|$)/i.test(href) ||
        /mziq\\.com\\/mzfilemanager|filemanager-cdn\\.mziq\\.com/i.test(href);

      const rows = [];
      for (const a of Array.from(document.querySelectorAll("a[href]"))) {
        const href = (a.href || "").trim();
        if (!href || !isDocument(href)) continue;

        const ancestors = [];
        let node = a;
        for (let level = 0; node && level < 7; level++, node = node.parentElement) {
          const value = (node.innerText || node.textContent || "").replace(/\\s+/g, " ").trim();
          if (value) ancestors.push(value);
        }
        const context = ancestors.join(" | ");

        let category = null;
        // Prefer the closest preceding section heading. This prevents a broad
        // wrapper containing multiple categories from assigning the wrong type.
        let preceding = null;
        for (const h of headings) {
          const relation = h.compareDocumentPosition(a);
          if (relation & Node.DOCUMENT_POSITION_FOLLOWING) {
            const label = (h.innerText || h.textContent || "").replace(/\\s+/g, " ").trim();
            if (categoryNames.some(c => c.re.test(label))) preceding = label;
          }
        }
        if (preceding) {
          const match = categoryNames.find(c => c.re.test(preceding));
          if (match) category = match.name;
        }
        if (!category) {
          for (const value of ancestors) {
            const match = categoryNames.find(c => c.re.test(value));
            if (match) { category = match.name; break; }
          }
        }
        if (!category) continue;

        const linkText = (a.innerText || a.textContent || "").replace(/\\s+/g, " ").trim();
        const titleAttr = (a.getAttribute("title") || a.getAttribute("aria-label") || "").trim();
        let title = linkText || titleAttr;
        if (!title || /^(pdf|download|baixar|visualizar|abrir)$/i.test(title)) {
          title = ancestors.find(v => v.length > 8 && v.length < 500 && dateRe.test(v)) || title || "Documento publicado pelo Banco do Brasil";
        }
        const dateMatch = context.match(dateRe);
        const date = dateMatch ? dateMatch[1] : "Data não identificada";
        title = title.replace(dateRe, "").replace(/\\s*[-|–:]\\s*/g, " ").replace(/\\s+/g, " ").trim();
        title = title || "Documento publicado pelo Banco do Brasil";

        rows.push({
          category,
          date,
          title: title.slice(0, 240),
          url: href
        });
      }
      const unique = new Map();
      for (const row of rows) {
        const key = row.url || [row.category, row.date, row.title].join("|");
        if (!unique.has(key)) unique.set(key, row);
      }
      return Array.from(unique.entries()).map(([key, row]) => ({key, ...row}));
    }""")

def fetch_publications():
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(locale="pt-BR", timezone_id="America/Sao_Paulo")
        try:
            page.goto(PAGE_URL, wait_until="domcontentloaded", timeout=60000)
            try:
                page.wait_for_load_state("networkidle", timeout=25000)
            except PlaywrightTimeoutError:
                pass
            page.wait_for_timeout(6000)

            # A página disponibiliza um seletor de ano. Prioriza o ano corrente.
            selects = page.locator("select")
            for index in range(min(selects.count(), 5)):
                select = selects.nth(index)
                try:
                    options = select.locator("option").evaluate_all(
                        "(els) => els.map(o => ({value:o.value, text:(o.textContent||'').trim()}))"
                    )
                    year = str(datetime.now().year)
                    choice = next((o for o in options if year in (o["text"] + " " + o["value"])), None)
                    if choice and choice["value"]:
                        select.select_option(value=choice["value"], timeout=5000)
                        page.wait_for_timeout(3500)
                        break
                except Exception:
                    continue

            page.wait_for_timeout(2500)
            items = collect_publications(page)
            if not items:
                excerpt = (page.locator("body").inner_text(timeout=5000) or "")[:1200]
                raise RuntimeError(
                    "A página do BB RI abriu, mas nenhum documento de Fatos Relevantes/"
                    "Comunicados ao Mercado foi identificado. O histórico não foi alterado. "
                    f"Trecho da página: {excerpt}"
                )
            return items
        finally:
            browser.close()

def main():
    items = fetch_publications()
    old = json.loads(STATE_FILE.read_text(encoding="utf-8")) if STATE_FILE.exists() else None
    current = {item["key"]: item for item in items}
    keys = list(current.keys())

    # Primeira execução: cadastra as publicações existentes sem gerar alertas antigos.
    if old is None:
        state = {
            "seen": keys[-MAX_HISTORY:],
            "last_check_utc": datetime.now(timezone.utc).isoformat(),
            "baseline_initialized": True,
        }
        STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\\n", encoding="utf-8")
        print(f"RI_BASELINE_INITIALIZADO: {len(items)} publicações; nenhum alerta antigo enviado.")
        return

    previous = set(old.get("seen", []))
    new_items = [item for item in items if item["key"] not in previous]
    new_items.sort(key=lambda x: x["date"], reverse=True)

    if new_items:
        lines = [
            "🚨 NOVA PUBLICAÇÃO – BANCO DO BRASIL RI",
            "Monitoramento de Fatos Relevantes e Comunicados ao Mercado",
            "",
        ]
        for item in new_items[:12]:
            lines.extend([
                f"Tipo: {item['category']}",
                f"Data: {item['date']}",
                f"Título: {item['title']}",
                item["url"],
                "",
            ])
        if len(new_items) > 12:
            lines.append(f"E mais {len(new_items) - 12} publicação(ões). Consulte a página oficial.")
        lines.extend(["Página oficial:", PAGE_URL])
        # Só atualiza o estado depois de o Telegram confirmar o recebimento.
        telegram_notify("\\n".join(lines))
        print(f"RI_NOVAS_PUBLICACOES: {len(new_items)}; alerta enviado ao Telegram.")
    else:
        print("RI_SEM_NOVAS_PUBLICACOES")

    merged = list(dict.fromkeys(old.get("seen", []) + keys))[-MAX_HISTORY:]
    state = {
        "seen": merged,
        "last_check_utc": datetime.now(timezone.utc).isoformat(),
        "baseline_initialized": True,
    }
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\\n", encoding="utf-8")
    print(f"RI_PUBLICACOES_MONITORADAS: {len(items)}; novas: {len(new_items)}")

if __name__ == "__main__":
    main()
