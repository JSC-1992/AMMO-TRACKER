import os, json, time
from playwright.sync_api import sync_playwright
from playwright_stealth import Stealth
from google import genai
import requests

STORES = [
    ("Go Tenda (Richmond Hill)", "Local (<3h drive)", "https://gotenda.com", ["/?s=federal+steel&post_type=product", "/?s=target+load&post_type=product", "/?s=22lr&post_type=product", "/?s=300+win+mag&post_type=product"]),
    ("Solely Outdoors (Markham)", "Local (<3h drive)", "https://solelyoutdoors.com", ["/search?type=product&q=federal+steel", "/search?type=product&q=target+load", "/search?type=product&q=22lr", "/search?type=product&q=300+win"]),
    ("Firearms Outlet Canada (Ajax)", "Local (<3h drive)", "https://firearmsoutletcanada.com", ["/search?type=product&q=federal+steel", "/search?type=product&q=target+load", "/search?type=product&q=22lr", "/search?type=product&q=300+win"]),
    ("G4C Gunworks (Markham)", "Local (<3h drive)", "https://g4cgunstore.com", ["/?s=federal+steel&post_type=product", "/?s=target+load&post_type=product", "/?s=22lr&post_type=product", "/?s=300+win+mag&post_type=product"]),
    ("Al Flaherty's (Toronto)", "Local (<3h drive)", "https://alflahertys.com", ["/search.php?search_query=federal+steel", "/search.php?search_query=target+load", "/search.php?search_query=22lr", "/search.php?search_query=300+win"]),
    ("Gagnon Sports (Oshawa)", "Local (<3h drive)", "https://gagnonshootingcentre.com", ["/search?type=product&q=federal+steel", "/search?type=product&q=target+load", "/search?type=product&q=22lr", "/search?type=product&q=300+win"]),
    ("Easthill Outdoors (Orono)", "Local (<3h drive)", "https://easthilloutdoors.com", ["/search?type=product&q=federal+steel", "/search?type=product&q=target+load", "/search?type=product&q=22lr", "/search?type=product&q=300+win"]),
    ("Select Shooting Supplies (Cambridge)", "Local (<3h drive)", "https://selectshootingsupplies.com", ["/search?type=product&q=federal+steel", "/search?type=product&q=target+load", "/search?type=product&q=22lr", "/search?type=product&q=300+win"]),
    ("Bullseye North (London)", "Local (<3h drive)", "https://bullseyenorth.com", ["/search?q=federal+steel", "/search?q=target+load", "/search?q=22lr", "/search?q=300+win"]),
    ("Reliable Gun (Vancouver)", "Canada-Wide / Ship", "https://reliablegun.com", ["/search?type=product&q=federal+steel", "/search?type=product&q=target+load", "/search?type=product&q=22lr", "/search?type=product&q=300+win"])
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

def fetch_stealth_browser(name, base, paths):
    chunks = list()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=["--disable-blink-features=AutomationControlled"])
        context = browser.new_context(user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36", ignore_https_errors=True)
        page = context.new_page()
        Stealth().apply_stealth_sync(page)
        for path in paths:
            url = base + path
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=25000)
                page.wait_for_timeout(5500)
                cards = page.evaluate("""() => {
                    const els = document.querySelectorAll('article, .card, .product, .product-item, .product-card, .card-wrapper, .grid__item, li.product');
                    let out = [];
                    els.forEach(e => {
                        const t = e.innerText.replace(/\\s+/g, ' ').trim();
                        const a = e.querySelector('a[href]');
                        if (t.includes('$') && t.length > 15 && t.length < 450) out.push(t + ' | Link: ' + (a ? a.href : ''));
                    });
                    return [...new Set(out)].join('\\n');
                }""")
                if cards:
                    chunks.append(cards)
            except Exception:
                pass
        browser.close()
    joined = "\n".join(chunks)
    print(f"[Stealth Browser] {name}: {len(joined)} chars of product cards")
    return joined

def parse_deals(name, local, default_url, text):
    if len(text.strip()) < 30:
        return list()
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    prompt = (
        f"Review listings from {name} and extract matches for:\n{CRITERIA}\nIf none match return: []\n"
        "Return ONLY raw JSON list of lists with 13 columns (no markdown):\n"
        f'["Category", "Target Load", "Product Name", "Pack Size (Box or Flat/Case)", "{name}", '
        f'"{local}", "Price ($ CAD)", "Cost Per Round", "In Stock (Yes/No)", "On Sale? (Yes/No)", '
        f'"Sale Start / End (dates or Not listed)", "Shipping ($0 Local Pickup if Local else notes)", "Link (product link or {default_url})"]\n\n{text[:32000]}'
    )
    res = client.models.generate_content(model="gemini-3.5-flash-lite", contents=prompt)
    raw = res.text.strip().lstrip("`").rstrip("`").removeprefix("json").strip()
    return json.loads(raw)

if __name__ == "__main__":
    all_rows = list()
    for name, local, base, paths in STORES:
        txt = fetch_stealth_browser(name, base, paths)
        if txt:
            try:
                deals = parse_deals(name, local, base, txt)
                print(f" -> Matched {len(deals)} items at {name}")
                all_rows.extend(deals)
            except Exception as e:
                print(f" -> Error on {name}: {e}")
            time.sleep(6)
    if all_rows:
        r = requests.post(os.environ["SHEET_WEBHOOK_URL"], json=all_rows)
        print(f"Webhook: {r.status_code} - {r.text}")
    print(f"Sent {len(all_rows)} total items.")
    
