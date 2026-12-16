# --- PART 1 ---
import os
import json
import time
import requests
from playwright.sync_api import sync_playwright
from playwright_stealth import Stealth
from google import genai

STORES = [
    ("Bass Pro Shops (Vaughan)", "https://basspro.ca", "basspro"),
    ("Cabela's (Barrie)", "https://cabelas.ca", "cabelas"),
    ("Rangeview Sports (Newmarket)", "https://rangeviewsports.ca", "big"),
    ("Go Tenda (Richmond Hill)", "https://gotenda.com", "woo"),
    ("Solely Outdoors (Markham)", "https://solelyoutdoors.com", "shopify"),
    ("G&C Gunworks (Markham)", "https://g4cgunstore.com", "woo"),
    ("Al Flaherty's (Toronto)", "https://alflahertys.com", "big"),
    ("Firearms Outlet Canada (Ajax)", "https://firearmsoutletcanada.com", "shopify"),
    ("Gagnon Sports (Oshawa)", "https://gagnonsports.com", "shopify"),
    ("Easthill Outdoors (Orono)", "https://easthilloutdoors.com", "shopify"),
    ("Select Shooting Supplies (Cambridge)", "https://selectshootingsupplies.com", "shopify"),
    ("Shooter's Choice (Waterloo)", "https://shooterschoice.com", "woo"),
    ("Bullseye North (London)", "https://bullseyenorth.com", "shopify"),
    ("Wolf's Den (Utopia/Barrie)", "https://wolfsdensports.com", "woo"),
]

TERMS = ["federal steel", "speed shok", "target load", "22lr", "300 win"]

GROUPS = (
    "G1: Federal 12ga 2-3/4 7/8 oz #6 STEEL (STRICTLY FEDERAL STEEL ONLY. NO LEAD/TOP GUN. Fallback if <3: cheapest Federal 12ga STEEL load any shot size/length)\n"
    "G2: Federal 12ga 2-3/4 1 oz #6 STEEL (STRICTLY FEDERAL STEEL ONLY. NO LEAD/TOP GUN. Fallback if <3: cheapest Federal 12ga STEEL load any shot size/length)\n"
    "G3: Federal 12ga 2-3/4 1-1/4 oz #6 STEEL (STRICTLY FEDERAL STEEL ONLY. NO LEAD/TOP GUN. Fallback if <3: cheapest Federal 12ga STEEL load any shot size/length)\n"
    "G4: Federal 12ga 2-3/4 1-1/8 oz #6 STEEL (STRICTLY FEDERAL STEEL ONLY. NO LEAD/TOP GUN. Fallback if <3: cheapest Federal 12ga STEEL load any shot size/length)\n"
    "G5: Federal 12ga 3 1 oz #2 STEEL (STRICTLY FEDERAL STEEL ONLY. NO LEAD/TOP GUN. Fallback if <3: cheapest Federal 12ga #2 STEEL any length/weight)\n"
    "G6: Federal 12ga 3 1-1/4 oz #4 STEEL (STRICTLY FEDERAL STEEL ONLY. NO LEAD/TOP GUN. Fallback if <3: cheapest Federal 12ga #4 STEEL any length/weight)\n"
    "G7: Federal 12ga 3 1-1/4 oz #2 STEEL (STRICTLY FEDERAL STEEL ONLY. NO LEAD/TOP GUN. Fallback if <3: cheapest Federal 12ga #2 STEEL any length/weight)\n"
    "G8: Federal 12ga 3 1-1/4 oz #BB STEEL (STRICTLY FEDERAL STEEL ONLY. NO LEAD/TOP GUN. Fallback if <3: cheapest Federal 12ga #BB STEEL any length/weight)\n"
    "G9: Cheapest 12ga 2-3/4 #7.5 Target Load (ANY brand, 1 oz or 1-1/8 oz. Fallback if <3: cheapest 12ga target/birdshot load any brand)\n"
    "G10: Cheapest .22 LR Only (ANY brand, any grain weight, any round count. Strictly .22 LR - ignore .22 WMR/.22 Mag/.22 Short)\n"
    "G11: Cheapest .300 Win Mag (ANY brand, any grain weight. Fallback if <3: cheapest .300 Win Mag available)\n"
    "G12: Cheapest .300 Win Mag 200 grain (ANY brand. Fallback if <3: cheapest .300 Win Mag in 180gr or any grain weight)\n"
)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Accept": "application/json, text/html, */*",
    "Accept-Language": "en-CA,en;q=0.9",
}

def clean_json_text(text):
    fence = chr(96) * 3
    return text.strip().removeprefix(fence + "json").removeprefix(fence).removesuffix(fence).strip()

def fetch_shopify_json(base):
    chunks = []
    for term in TERMS:
        url = f"{base}/search/suggest.json?q={requests.utils.quote(term)}&resources[type]=product&resources[limit]=25"
        try:
            r = requests.get(url, headers=HEADERS, timeout=15)
            if r.status_code == 200:
                products = r.json().get("resources", {}).get("results", {}).get("products", [])
                lines = []
                for p in products:
                    title = p.get("title", "")
                    price = p.get("price", "")
                    avail = "In Stock" if p.get("available", True) else "Out of Stock"
                    link = base + p.get("url", "")
                    if avail == "In Stock":
                        lines.append(f"{title} | ${price} | {avail} | {link}")
                if lines:
                    chunks.append(f"=== {url} ===\n" + "\n".join(lines))
        except Exception:
            pass
    return "\n".join(chunks)

def fetch_woo_api(base):
    chunks = []
    for term in TERMS:
        url = f"{base}/wp-json/wc/store/v1/products?search={requests.utils.quote(term)}&per_page=25"
        try:
            r = requests.get(url, headers=HEADERS, timeout=15)
            if r.status_code == 200 and isinstance(r.json(), list):
                lines = []
                for p in r.json():
                    if not p.get("is_in_stock", True):
                        continue
                    title = p.get("name", "")
                    raw_p = p.get("prices", {}).get("price", "0")
                    minor = int(p.get("prices", {}).get("currency_minor_unit", 2))
                    price = f"{int(raw_p) / (10 ** minor):.2f}" if str(raw_p).isdigit() else raw_p
                    link = p.get("permalink", base)
                    lines.append(f"{title} | ${price} | In Stock | {link}")
                if lines:
                    chunks.append(f"=== {url} ===\n" + "\n".join(lines))
        except Exception:
            pass
    return "\n".join(chunks)
    # --- PART 2 ---
def make_urls(base, kind):
    urls = []
    for term in TERMS:
        q = requests.utils.quote(term)
        if kind == "woo":
            urls.append(f"{base}/?s={q}&post_type=product")
        elif kind == "big":
            urls.append(f"{base}/search.php?search_query={q}")
        elif kind == "basspro":
            urls.append(f"{base}/SearchDisplay?searchTerm={q}")
        elif kind == "cabelas":
            urls.append(f"{base}/search?q={q}")
        else:
            urls.append(f"{base}/search?q={q}&type=product")
    return urls

def fetch_store_data(name, base, kind):
    if kind == "shopify":
        json_data = fetch_shopify_json(base)
        if len(json_data) > 150:
            print(f"[Shopify JSON] {name}: {len(json_data)} chars")
            return json_data

    if kind == "woo":
        woo_data = fetch_woo_api(base)
        if len(woo_data) > 150:
            print(f"[Woo API] {name}: {len(woo_data)} chars")
            return woo_data

    chunks = []
    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=["--disable-blink-features=AutomationControlled", "--no-sandbox"]
        )
        context = browser.new_context(
            user_agent=HEADERS["User-Agent"],
            viewport={"width": 1920, "height": 1080},
            locale="en-CA",
            ignore_https_errors=True
        )
        page = context.new_page()
        Stealth().apply_stealth_sync(page)

        for url in make_urls(base, kind):
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=30000)
                page.wait_for_timeout(4500)
                page.evaluate("window.scrollTo(0, document.body.scrollHeight / 2)")
                page.wait_for_timeout(1500)
                js_code = (
                    "() => {"
                    "document.querySelectorAll('nav, header, footer, script, style').forEach(e => e.remove());"
                    "const main = document.querySelector('main, #main-content, #primary, .products, .productGrid');"
                    "const root = main && main.innerText.length > 300 ? main : document.body;"
                    "let links = [];"
                    "(root || document).querySelectorAll('a[href]').forEach(a => {"
                    "const t = a.innerText.replace(/\\s+/g, ' ').trim();"
                    "if (t.length > 12 && a.href.includes('http')) links.push(t + ' | ' + a.href);"
                    "});"
                    "return root.innerText.slice(0, 8000) + '\\nLINKS:\\n' + [...new Set(links)].slice(0, 35).join('\\n');"
                    "}"
                )
                data = page.evaluate(js_code)
                if data and "$" in data:
                    chunks.append(f"=== {url} ===\n{data}")
            except Exception:
                pass
        browser.close()

    joined = "\n".join(chunks)
    print(f"[Stealth Browser] {name}: {len(joined)} chars")
    return joined

def extract_store_items(name, default_url, text):
    if len(text.strip()) < 50:
        return []
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    prompt = (
        f"Extract all IN-STOCK ammunition listings from {name} ({default_url}) that match ANY of these categories:\n"
        f"{GROUPS}\n\n"
        "STRICT RULES:\n"
        "1. G1-G8 MUST BE FEDERAL BRAND STEEL SHOT ONLY (e.g., Speed-Shok, Black Cloud, Power-Shok Steel, Upland Steel). NEVER include Federal Top Gun, Lead, Target, Heavy Field Lead, Bismuth, or non-Federal brands in G1-G8.\n"
        "2. G9-G12 can be ANY brand.\n"
        "3. For shotgun shells (G1-G9): if a listing is a single box (25 rds) instead of a flat (250 rds), multiply the box price by 10 for Total Price and set Pack Size to 'Box x10 (250 rds)'. If already a flat/case, use flat price and set Pack Size to 'Flat (250 rds)'.\n"
        "4. Return a JSON list of lists, where each inner list has 10 strings:\n"
        f"[Group ID (G1..G12), Spec/Weight/Grain, Product Name, Pack Size, '{name}', Total Price (e.g. $149.99), Cost Per Round (e.g. $0.60), 'Yes', 'Yes' or 'No' (On Sale), Exact Product Link]\n"
        "If none match, return []\n\n"
        f"DATA:\n{text[:34000]}"
    )

    for attempt in range(2):
        try:
            res = client.models.generate_content(
                model="gemini-3.5-flash-lite",
                contents=prompt,
                config={"response_mime_type": "application/json"}
            )
            return json.loads(clean_json_text(res.text))
        except Exception as e:
            print(f"Gemini extract error on {name}: {e}")
            time.sleep(10)
    return []
    # --- PART 3 ---
def rank_top_3_per_group(all_items):
    if not all_items:
        return []
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    prompt = (
        "You are given all scraped in-stock ammunition items across Ontario retailers within a 3-hour commute.\n"
        "For EACH Group ID from G1 to G12 below, select the 3 CHEAPEST options sorted by Cost Per Round (lowest to highest).\n\n"
        "CRITICAL RULES:\n"
        "- EVERY Group ID (G1 through G12) MUST have 3 items (36 items total). NEVER output 'No local listings found'.\n"
        "- For G1-G8: ALL 3 items MUST be Federal STEEL loads ONLY. NEVER put Top Gun, lead, or non-Federal brands in G1-G8. If fewer than 3 exact matches exist for the exact shell length/weight, fill the remaining slots (out of 3) with the cheapest available Federal STEEL loads in that gauge and note '(Alt Spec)' in the Product Name.\n"
        "- For G9-G12: Any brand is allowed. Pick the 3 lowest Cost Per Round items. If fewer than 3 exact matches exist (e.g. 200gr .300 Win Mag), fill the remaining slots with the cheapest available items in that caliber/gauge.\n"
        "- Return a JSON list of 36 lists, keeping the exact 10-column schema:\n"
        "[Group ID, Spec/Weight/Grain, Product Name, Pack Size, Retailer, Total Price, Cost Per Round, In Stock, On Sale, Link]\n\n"
        f"GROUPS:\n{GROUPS}\n\n"
        f"SCRAPED ITEMS:\n{json.dumps(all_items)}"
    )

    for attempt in range(2):
        try:
            res = client.models.generate_content(
                model="gemini-3.5-flash-lite",
                contents=prompt,
                config={"response_mime_type": "application/json"}
            )
            return json.loads(clean_json_text(res.text))
        except Exception as e:
            print(f"Gemini rank error: {e}")
            time.sleep(10)
    return []

def main():
    raw_pool = []
    for name, base, kind in STORES:
        txt = fetch_store_data(name, base, kind)
        if txt:
            deals = extract_store_items(name, base, txt)
            print(f"Matched {len(deals)} candidate items at {name}")
            if deals:
                raw_pool.extend(deals)
        time.sleep(4)

    print(f"Total candidate items pooled: {len(raw_pool)}")
    final_top_3 = rank_top_3_per_group(raw_pool)
    if final_top_3:
        r = requests.post(os.environ["SHEET_WEBHOOK_URL"], json=final_top_3)
        print(f"Webhook: {r.status_code} - {r.text}")
        print(f"Sent {len(final_top_3)} total items (Top 3 per group).")
    else:
        print("No final items generated to send.")

if __name__ == "__main__":
    main()
