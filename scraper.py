import os, json, time
from playwright.sync_api import sync_playwright
from playwright_stealth import Stealth
from google import genai
import requests

STORES = [
    ("Go Tenda (Richmond Hill)", "Local (<3h drive)", "https://gotenda.com", "woo"),
    ("Easthill Outdoors (Orono)", "Local (<3h drive)", "https://easthilloutdoors.com", "shopify"),
    ("Solely Outdoors (Markham)", "Local (<3h drive)", "https://solelyoutdoors.com", "shopify"),
    ("Firearms Outlet Canada (Ajax)", "Local (<3h drive)", "https://firearmsoutletcanada.com", "shopify2"),
    ("Gagnon Sports (Oshawa)", "Local (<3h drive)", "https://gagnonshootingcentre.com", "shopify2"),
    ("Select Shooting Supplies (Cambridge)", "Local (<3h drive)", "https://selectshootingsupplies.com", "shopify2"),
    ("G4C Gunworks (Markham)", "Local (<3h drive)", "https://g4cgunstore.com", "woo"),
    ("Al Flaherty's (Toronto)", "Local (<3h drive)", "https://alflahertys.com", "big"),
    ("Bullseye North (London)", "Local (<3h drive)", "https://bullseyenorth.com", "shopify2"),
    ("Reliable Gun (Vancouver)", "Canada-Wide / Ship", "https://reliablegun.com", "shopify2")
]

TERMS = ["federal+steel", "target+load", "22lr", "300+win"]

CRITERIA = (
    "Extract products matching ANY of these 10 loads (ignore unrelated items):\n"
    "1. Federal 12ga 2-3/4in 1oz #6 Steel (box or flat)\n2. Federal 12ga 2-3/4in 1-1/4oz #6 Steel (box or flat)\n"
    "3. Federal 12ga 3in 1oz #2 Steel (box or flat)\n4. Federal 12ga 3in 1-1/4oz #2 Steel (box or flat)\n"
    "5. Federal 12ga 3in 1oz #BB Steel (box or flat)\n6. Federal 12ga 3in 1-1/4oz #BB Steel (box or flat)\n"
    "7. Cheapest ANY brand 12ga 2-3/4in #7.5 target load (boxes and flats)\n"
    "8. Cheapest ANY brand .22 LR (any weight/count)\n9. Cheapest ANY brand .300 Win Mag 180gr\n"
    "10. Federal .300 Win Mag 200gr (any Federal line)\n"
)

def make_url(base, kind, term):
    q, a = chr(63), chr(38)
    if kind == "woo": return base + "/" + q + "s=" + term + a + "post_type=product"
    if kind == "big": return base + "/search.php" + q + "search_query=" + term
    if kind == "shopify2": return base + "/search" + q + "q=" + term
    return base + "/search" + q + "type=product" + a + "q=" + term

def fetch_stealth_browser(name, base, kind):
    chunks = list()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=["--disable-blink-features=AutomationControlled"])
        context = browser.new_context(user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36", ignore_https_errors=True)
        page = context.new_page()
        Stealth().apply_stealth_sync(page)
        for term in TERMS:
            url = make_url(base, kind, term)
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=25000)
                page.wait_for_timeout(5500)
                cards = page.evaluate("""() => {
                    document.querySelectorAll('nav, header, footer, script, style').forEach(e => e.remove());
                    let out = [];
                    document.querySelectorAll('a[href]').forEach(a => {
                        const box = a.closest('li, article, [class*="product"], [class*="card"], [class*="grid"]');
                        if (!box) return;
                        const t = box.innerText.replace(/\\s+/g, ' ').trim();
                        if (t.includes('$') && t.length > 20 && t.length < 260 && a.href.includes('http')) {
                            out.push(t + ' | Link: ' + a.href);
                        }
                    });
                    return [...new Set(out)].join('\\n');
                }""")
                if cards: chunks.append(cards)
            except Exception:
                pass
        browser.close()
    joined = "\n".join(chunks)
    print(f"[Stealth Browser] {name}: {len(joined)} chars")
    return joined

def parse_deals(name, local, default_url, text):
    if len(text.strip()) < 30: return list()
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    prompt = (
        f"Review listings from {name} and extract matches for:\n{CRITERIA}\nIf none match return: []\n"
        "Return ONLY a raw JSON list of lists where EVERY inner list has EXACTLY 13 strings in this exact column order:\n"
        "Col 1: Category (Hunting, Target, Rimfire, or Centerfire)\n"
        "Col 2: Target Load (which of the 10 loads it matches)\n"
        "Col 3: Product Name\n"
        "Col 4: Pack Size (MUST be 'Flat/Case' if 250+ rounds/case/brick, otherwise 'Box')\n"
        f"Col 5: Retailer (MUST be '{name}')\n"
        f"Col 6: Pickup Zone (MUST be '{local}')\n"
        "Col 7: Price ($ CAD)\n"
        "Col 8: Cost Per Round (e.g. $0.42)\n"
        "Col 9: In Stock ('Yes' or 'No')\n"
        "Col 10: On Sale? ('Yes' or 'No')\n"
        "Col 11: Sale Start / End (dates if shown, else 'Not listed')\n"
        "Col 12: Shipping ($0 Local Pickup if Local, else shipping info)\n"
        f"Col 13: Link (exact product Link from text, else '{default_url}')\n\n{text[:32000]}"
    )
    for attempt in range(2):
        try:
            res = client.models.generate_content(model="gemini-3.5-flash-lite", contents=prompt)
            raw = res.text.strip().lstrip("`").rstrip("`").removeprefix("json").strip()
            return json.loads(raw)
        except Exception as e:
            if "503" in str(e) and attempt == 0: time.sleep(10)
            else: raise e
    return list()

if __name__ == "__main__":
    all_rows = list()
    for name, local, base, kind in STORES:
        txt = fetch_stealth_browser(name, base, kind)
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

