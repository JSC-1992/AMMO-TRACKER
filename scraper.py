import os, json, time, requests
from playwright.sync_api import sync_playwright
from google import genai

STORES = [
    ("Ammobin Canada-Wide", "Canada-Wide / Ship", "https://ammobin.ca", ["/en/shotgun/12-gauge", "/en/rimfire/22-lr", "/en/centerfire/300-win-mag"]),
    ("Go Tenda (Richmond Hill)", "Local (<3h drive)", "https://gotenda.com", ["/product-category/ammunition/shotgun-ammo/", "/product-category/ammunition/shotgun-ammo/page/2/", "/product-category/ammunition/rimfire-ammo/", "/product-category/ammunition/rifle-ammo/300-win-mag/"]),
    ("Solely Outdoors (Markham)", "Local (<3h drive)", "https://solelyoutdoors.com", ["/collections/ammunition", "/collections/ammunition?page=2", "/search?type=product&q=22lr", "/search?type=product&q=300+win"]),
    ("Firearms Outlet Canada (Ajax)", "Local (<3h drive)", "https://firearmsoutletcanada.com", ["/ammunition/shotgun-ammunition?page=1", "/ammunition/shotgun-ammunition?page=2", "/ammunition/rimfire-ammunition", "/ammunition/rifle-ammunition"]),
    ("G4C Gunworks (Markham)", "Local (<3h drive)", "https://g4cgunstore.com", ["/product-category/ammunition/shotgun-ammunition/", "/product-category/ammunition/rimfire-ammunition/", "/product-category/ammunition/rifle-ammunition/"]),
    ("Al Flaherty's (Toronto)", "Local (<3h drive)", "https://alflahertys.com", ["/ammunition/shotgun-ammunition/", "/ammunition/rimfire-ammunition/", "/ammunition/centerfire-rifle-ammunition/"]),
    ("Bullseye North (London)", "Local (<3h drive)", "https://bullseyenorth.com", ["/shotgun-ammunition", "/rimfire-ammunition", "/centerfire-rifle-ammunition"])
]

CRITERIA = (
    "Extract products matching ANY of these 10 loads (ignore unrelated items):\n"
    "1. Federal 12ga 2-3/4in 1oz #6 Steel (box or flat)\n2. Federal 12ga 2-3/4in 1-1/4oz #6 Steel (box or flat)\n"
    "3. Federal 12ga 3in 1oz #2 Steel (box or flat)\n4. Federal 12ga 3in 1-1/4oz #2 Steel (box or flat)\n"
    "5. Federal 12ga 3in 1oz #BB Steel (box or flat)\n6. Federal 12ga 3in 1-1/4oz #BB Steel (box or flat)\n"
    "7. Cheapest ANY brand 12ga 2-3/4in #7.5 target load (boxes and flats)\n"
    "8. Cheapest ANY brand .22 LR (any weight/count)\n9. Cheapest ANY brand .300 Win Mag 180gr\n"
    "10. Federal .300 Win Mag 200gr (any Federal line)\n"
)

def scrape_all():
    grouped = dict()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_context(user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124.0.0.0 Safari/537.36", ignore_https_errors=True).new_page()
        for name, local, base, paths in STORES:
            for path in paths:
                url = base + path
                try:
                    try: page.goto(url, wait_until="commit", timeout=20000)
                    except Exception: pass
                    page.wait_for_timeout(4500)
                    page.evaluate("window.scrollTo(0, document.body.scrollHeight / 2)")
                    page.wait_for_timeout(1500)
                    cards = page.evaluate("""() => {
                        const sels = ['.product', '.product-item', '.product-card', '.grid-product', '.card-wrapper', 'li.product', 'tr', '[data-product-id]'];
                        let out = [];
                        for (const s of sels) {
                            const els = document.querySelectorAll(s);
                            if (els.length >= 3) {
                                els.forEach(e => {
                                    const t = e.innerText.replace(/\\s+/g, ' ').trim();
                                    const a = e.querySelector('a[href]');
                                    if (t.includes('$') && t.length > 15 && t.length < 500) out.push(t + ' | Link: ' + (a ? a.href : ''));
                                });
                                if (out.length >= 3) break;
                            }
                        }
                        if (!out.length) {
                            document.querySelectorAll('nav, header, footer, aside').forEach(e => e.remove());
                            return document.body ? document.body.innerText.slice(0, 12000) : '';
                        }
                        return [...new Set(out)].join('\\n');
                    }""")
                    if cards and len(cards.strip()) > 80:
                        print(f"[OK] {name} ({url}): {len(cards)} chars")
                        grouped.setdefault((name, local), list()).append((url, cards))
                except Exception as e:
                    print(f"[SKIP] {name} ({url}): {e}")
        browser.close()
    return grouped

def parse_deals(name, local, default_url, text):
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    prompt = (
        f"Review listings from {name} and extract matches for:\n{CRITERIA}\nIf none match return: []\n"
        "Return ONLY raw JSON list of lists with 13 columns (no markdown):\n"
        f'["Category", "Target Load", "Product Name", "Pack Size (Box or Flat/Case)", "Retailer (actual store if Ammobin else {name})", '
        f'"Pickup Zone (Local (<3h drive) if Ontario within ~3h of Bradford else {local})", "Price ($ CAD)", "Cost Per Round", '
        f'"In Stock (Yes/No)", "On Sale? (Yes/No)", "Sale Start / End (dates or Not listed)", "Shipping ($0 Local Pickup if Local else notes)", "Link (product link or {default_url})"]\n\n{text[:34000]}'
    )
    res = client.models.generate_content(model="gemini-3.5-flash-lite", contents=prompt)
    raw = res.text.strip().lstrip("`").rstrip("`").removeprefix("json").strip()
    return json.loads(raw)

if __name__ == "__main__":
    all_rows = list()
    for (name, local), chunks in scrape_all().items():
        try:
            deals = parse_deals(name, local, chunks[0][0], "\n\n".join([f"URL: {u}\n{c}" for u, c in chunks]))
            print(f" -> Matched {len(deals)} items at {name}")
            all_rows.extend(deals)
        except Exception as e:
            print(f" -> Error on {name}: {e}")
        time.sleep(7)
    if all_rows:
        r = requests.post(os.environ["SHEET_WEBHOOK_URL"], json=all_rows)
        print(f"Webhook: {r.status_code} - {r.text}")
    print(f"Sent {len(all_rows)} total items.")
    
