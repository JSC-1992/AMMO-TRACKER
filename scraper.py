import os, json, time
from playwright.sync_api import sync_playwright
from playwright_stealth import Stealth
from google import genai
import requests

STORES = [
    ("Bass Pro Shops (Vaughan)", "https://basspro.ca", "basspro"),
    ("Cabela's (Barrie)", "https://cabelas.ca", "cabelas"),
    ("Rangeview Sports (Newmarket)", "https://rangeviewsports.ca", "big"),
    ("Go Tenda (Richmond Hill)", "https://gotenda.com", "woo"),
    ("Solely Outdoors (Markham)", "https://solelyoutdoors.com", "shopify"),
    ("G4C Gunworks (Markham)", "https://g4cgunstore.com", "woo"),
    ("Al Flaherty's (Toronto)", "https://alflahertys.com", "big"),
    ("Firearms Outlet Canada (Ajax)", "https://firearmsoutletcanada.com", "shopify2"),
    ("Gagnon Sports (Oshawa)", "https://gagnonshootingcentre.com", "shopify2"),
    ("Easthill Outdoors (Orono)", "https://easthilloutdoors.com", "shopify"),
    ("Select Shooting Supplies (Cambridge)", "https://selectshootingsupplies.com", "shopify2"),
    ("Shooter's Choice (Waterloo)", "https://shooterschoice.com", "woo"),
    ("Bullseye North (London)", "https://bullseyenorth.com", "shopify2"),
    ("Wolf's Den (Utopia/Barrie)", "https://wolfsdensports.com", "woo")
]

TERMS = ["federal", "7.5", "22lr", "300+win"]

GROUPS = """
Match each product strictly to one of these 12 Group IDs (for G1-G8, MUST be STEEL shot—ignore lead Game Loads; for G10, MUST be strictly .22 LR—ignore .22 WMR/.22 Mag/.22 Short):
G1: Federal 12ga 2-3/4" 7/8 oz #6 STEEL
G2: Federal 12ga 2-3/4" 1 oz #6 STEEL
G3: Federal 12ga 2-3/4" 1-1/4 oz #6 STEEL
G4: Federal 12ga 2-3/4" 1-1/8 oz #6 STEEL
G5: Federal 12ga 3" 1 oz #2 STEEL
G6: Federal 12ga 3" 1-1/4 oz #2 STEEL
G7: Federal 12ga 3" 1 oz #BB STEEL
G8: Federal 12ga 3" 1-1/4 oz #BB STEEL
G9: Cheapest 12ga 2-3/4" #7.5 Target Load (any brand, any shot weight)
G10: Cheapest .22 LR ONLY (any brand, any grain weight, any round count—NO .22 WMR or .22 Short)
G11: Cheapest .300 Win Mag (any brand, any grain weight)
G12: Federal .300 Win Mag 200 grain (any Federal line)
"""

def make_urls(base, kind):
    q, a = chr(63), chr(38)
    urls = list()
    for term in TERMS:
        if kind == "woo": urls.append(base + "/" + q + "s=" + term + a + "post_type=product")
        elif kind == "big": urls.append(base + "/search.php" + q + "search_query=" + term)
        elif kind == "shopify2": urls.append(base + "/search" + q + "q=" + term)
        elif kind == "basspro": urls.append(base + "/SearchDisplay" + q + "searchTerm=" + term)
        elif kind == "cabelas": urls.append(base + "/search" + q + "q=" + term)
        else: urls.append(base + "/search" + q + "type=product" + a + "q=" + term)
    return urls

def fetch_stealth_browser(name, base, kind):
    chunks = list()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=["--disable-blink-features=AutomationControlled"])
        context = browser.new_context(user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36", ignore_https_errors=True)
        page = context.new_page()
        Stealth().apply_stealth_sync(page)
        for url in make_urls(base, kind):
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=25000)
                page.wait_for_timeout(5000)
                page.evaluate("window.scrollTo(0, document.body.scrollHeight / 2)")
                page.wait_for_timeout(1000)
                data = page.evaluate("""() => {
                    document.querySelectorAll('nav, header, footer, script, style').forEach(e => e.remove());
                    const main = document.querySelector('main, #MainContent, .main-content, #primary');
                    const root = (main && main.innerText.length > 500) ? main : document.body;
                    const txt = root ? root.innerText.replace(/\\n{2,}/g, '\\n').trim() : '';
                    let links = [];
                    (root || document).querySelectorAll('a[href]').forEach(a => {
                        const t = a.innerText.replace(/\\s+/g, ' ').trim();
                        if (t.length > 14 && a.href.includes('http')) links.push(t + ' -> ' + a.href);
                    });
                    return txt.slice(0, 7500) + '\\nLINKS:\\n' + [...new Set(links)].slice(0, 30).join('\\n');
                }""")
                if data and "$" in data:
                    chunks.append(f"=== {url} ===\n{data}")
            except Exception:
                pass
        browser.close()
    joined = "\n\n".join(chunks)
    print(f"[Stealth Browser] {name}: {len(joined)} chars")
    return joined

def parse_deals(name, default_url, text):
    if len(text.strip()) < 50: return list()
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    prompt = (
        f"Review listings from {name} and extract matches for:\n{GROUPS}\nIf none match return: []\n"
        "IMPORTANT RULE FOR SHOTGUN SHELLS (G1-G9): If a listing is a single box (25 rounds) instead of a flat (250 rounds), "
        "multiply the box price by 10 for the Price column and set Pack Size to 'Box x10 (250 rds)'. If it is already a flat/case (250 rds), keep the flat price and set Pack Size to 'Flat (250 rds)'.\n"
        "Return ONLY a raw JSON list of lists where EVERY inner list has EXACTLY 10 strings in this exact order:\n"
        "Col 1: Group ID (MUST be G1, G2, G3, G4, G5, G6, G7, G8, G9, G10, G11, or G12)\n"
        "Col 2: Spec / Weight / Grain ONLY (e.g. '7/8 oz', '1 oz', '1 1/4 oz', '1 1/8 oz', '36 gr', '40 gr', '180 gr', '200 gr')\n"
        "Col 3: Product Name\n"
        "Col 4: Pack Size / Quantity (e.g. 'Flat (250 rds)', 'Box x10 (250 rds)', '50 rds', '100 rds', '500 rds', '20 rds')\n"
        f"Col 5: Retailer (MUST be '{name}')\n"
        "Col 6: Total Price ($ CAD numeric format like $149.99)\n"
        "Col 7: Cost Per Round (e.g. $0.60)\n"
        "Col 8: In Stock ('Yes' or 'No')\n"
        "Col 9: On Sale? ('Yes' or 'No')\n"
        f"Col 10: Link (exact product Link from LINKS if shown, else '{default_url}')\n\n{text[:34000]}"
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
    for name, base, kind in STORES:
        txt = fetch_stealth_browser(name, base, kind)
        if txt:
            try:
                deals = parse_deals(name, base, txt)
                print(f" -> Matched {len(deals)} items at {name}")
                all_rows.extend(deals)
            except Exception as e:
                print(f" -> Error on {name}: {e}")
            time.sleep(6)
    if all_rows:
        r = requests.post(os.environ["SHEET_WEBHOOK_URL"], json=all_rows)
        print(f"Webhook: {r.status_code} - {r.text}")
    print(f"Sent {len(all_rows)} total items.")
