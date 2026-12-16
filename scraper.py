# === SCRAPER.PY PART 1 ===
import os
import json
import time
import xml.etree.ElementTree as ET
import requests
from playwright.sync_api import sync_playwright
from google import genai

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Accept": "application/json, text/html, application/xml, */*",
    "Accept-Language": "en-CA,en;q=0.9",
}

TERMS = ["federal", "speed-shok", "speed shok", "upland steel", "7.5", "target", "22lr", "300 win"]

GROUPS = (
    "G1: 12 GAUGE HUNTING LOAD - 2 3/4\" STEEL | Federal 2 3/4\" 7/8 oz #6 Steel - STRICTLY Federal 12ga 2-3/4\" 7/8 oz #6 Steel ONLY\n"
    "G2: 12 GAUGE HUNTING LOAD - 2 3/4\" STEEL | Federal 2 3/4\" 1 oz #6 Steel - STRICTLY Federal 12ga 2-3/4\" 1 oz #6 Steel ONLY\n"
    "G3: 12 GAUGE HUNTING LOAD - 2 3/4\" STEEL | Federal 2 3/4\" 1 1/4 oz #6 Steel - STRICTLY Federal 12ga 2-3/4\" 1-1/4 oz #6 Steel ONLY\n"
    "G4: 12 GAUGE HUNTING LOAD - 2 3/4\" STEEL | Federal 2 3/4\" 1 1/8 oz #6 Steel - STRICTLY Federal 12ga 2-3/4\" 1-1/8 oz #6 Steel ONLY\n"
    "G5: 12 GAUGE HUNTING LOAD - 3\" STEEL | Federal 3\" 1 oz #2 Steel - STRICTLY Federal 12ga 3\" 1 oz #2 Steel ONLY\n"
    "G6: 12 GAUGE HUNTING LOAD - 3\" STEEL | Federal 3\" 1 1/4 oz #2 Steel - STRICTLY Federal 12ga 3\" 1-1/4 oz #2 Steel ONLY\n"
    "G7: 12 GAUGE HUNTING LOAD - 3\" STEEL | Federal 3\" 1 oz #BB Steel - STRICTLY Federal 12ga 3\" 1 oz #BB Steel ONLY\n"
    "G8: 12 GAUGE HUNTING LOAD - 3\" STEEL | Federal 3\" 1 1/4 oz #BB Steel - STRICTLY Federal 12ga 3\" 1-1/4 oz #BB Steel ONLY\n"
    "G9: CHEAPEST 12 GAUGE TARGET LOAD | 12ga 2 3/4\" #7.5 Target Load (ANY brand) - Group by each distinct Shot Weight + Pack Quantity available\n"
    "G10: CHEAPEST RIMFIRE | .22 LR Only (ANY brand, strictly .22 LR) - Group by each distinct Grain Weight + Pack Quantity available\n"
    "G11: CHEAPEST CENTERFIRE | .300 Win Mag (ANY brand) - Group by each distinct Grain Weight + Pack Quantity available\n"
    "G12: CHEAPEST CENTERFIRE (200 GRAIN SPECIFIC) | .300 Win Mag (200 gr Specific) - ANY brand, strictly 200 grain\n"
)

def clean_json_text(text):
    fence = chr(96) * 3
    return text.strip().removeprefix(fence + "json").removeprefix(fence).removesuffix(fence).strip()

def fetch_public_sitemap_urls(base):
    """Reads public XML product sitemaps to discover matching product pages politely."""
    keywords = ("federal", "speed-shok", "upland-steel", "target", "7-5", "22-lr", "22lr", "300-win")
    matched_urls = []
    for path in ["/sitemap_products_1.xml", "/product-sitemap.xml", "/sitemap.xml"]:
        try:
            r = requests.get(base + path, headers=HEADERS, timeout=15)
            if r.status_code == 200 and "<urlset" in r.text:
                root = ET.fromstring(r.text)
                for loc in root.iter():
                    if loc.tag.endswith("loc") and loc.text:
                        u = loc.text.strip()
                        if any(k in u.lower() for k in keywords):
                            matched_urls.append(u)
                if matched_urls:
                    break
        except Exception:
            pass
    return list(dict.fromkeys(matched_urls))[:12]

def scrape_woo_store(name, base):
    lines = []
    for term in TERMS:
        try:
            url = f"{base}/wp-json/wc/store/v1/products?search={requests.utils.quote(term)}&per_page=50"
            r = requests.get(url, headers=HEADERS, timeout=15)
            if r.status_code == 200 and isinstance(r.json(), list):
                for p in r.json():
                    if not p.get("is_in_stock", True):
                        continue
                    title = p.get("name", "")
                    raw_p = p.get("prices", {}).get("price", "0")
                    minor = int(p.get("prices", {}).get("currency_minor_unit", 2))
                    price = f"{int(raw_p) / (10 ** minor):.2f}" if str(raw_p).isdigit() else raw_p
                    lines.append(f"{title} | ${price} | In Stock | {p.get('permalink', base)}")
        except Exception:
            pass
    unique_lines = list(dict.fromkeys(lines))
    out = "\n".join(unique_lines)
    print(f"[Public WooAPI] {name}: {len(out)} chars ({len(unique_lines)} items)")
    return out

# === SCRAPER.PY PART 2 ===
def scrape_store_pages(name, base, search_urls):
    sitemap_urls = fetch_public_sitemap_urls(base)
    urls_to_visit = list(dict.fromkeys(search_urls + sitemap_urls))[:10]
    chunks = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent=HEADERS["User-Agent"],
            viewport={"width": 1920, "height": 1080},
            locale="en-CA"
        )
        page = context.new_page()
        for url in urls_to_visit:
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=25000)
                page.wait_for_timeout(3500)
                data = page.evaluate(
                    "() => {"
                    "document.querySelectorAll('nav, header, footer, script, style').forEach(e => e.remove());"
                    "let links = [];"
                    "document.querySelectorAll('a[href]').forEach(a => {"
                    "const t = a.innerText.replace(/\\s+/g, ' ').trim();"
                    "if (t.length > 10 && a.href.includes('http')) links.push(t + ' | ' + a.href);"
                    "});"
                    "return document.body.innerText.slice(0, 8500) + '\\nLINKS:\\n' + [...new Set(links)].slice(0, 35).join('\\n');"
                    "}"
                )
                if data and "$" in data:
                    chunks.append(f"=== {url} ===\n{data}")
                time.sleep(2)
            except Exception:
                pass
        browser.close()

    joined = "\n".join(chunks)
    print(f"[Store & Sitemap Pages] {name}: {len(joined)} chars (sitemap hits: {len(sitemap_urls)})")
    return joined

def shopify_search_urls(base):
    return [f"{base}/search?q={requests.utils.quote(t)}&type=product" for t in TERMS]

def woo_search_urls(base):
    return [f"{base}/?s={requests.utils.quote(t)}&post_type=product" for t in TERMS]

def big_search_urls(base):
    return [f"{base}/search.php?search_query={requests.utils.quote(t)}" for t in TERMS]

def get_all_store_sources():
    return [
        ("Shooter's Choice (Waterloo)", "https://shooterschoice.com", lambda: scrape_woo_store("Shooter's Choice (Waterloo)", "https://shooterschoice.com")),
        ("Wolf's Den (Utopia/Barrie)", "https://wolfsdensports.com", lambda: scrape_woo_store("Wolf's Den (Utopia/Barrie)", "https://wolfsdensports.com")),
        ("Tenda Canada (Richmond Hill)", "https://gotenda.com", lambda: scrape_store_pages("Tenda Canada (Richmond Hill)", "https://gotenda.com", woo_search_urls("https://gotenda.com"))),
        ("Solely Outdoors (Markham)", "https://solelyoutdoors.com", lambda: scrape_store_pages("Solely Outdoors (Markham)", "https://solelyoutdoors.com", shopify_search_urls("https://solelyoutdoors.com"))),
        ("Firearms Outlet Canada (Ajax)", "https://firearmsoutletcanada.com", lambda: scrape_store_pages("Firearms Outlet Canada (Ajax)", "https://firearmsoutletcanada.com", shopify_search_urls("https://firearmsoutletcanada.com"))),
        ("Easthill Outdoors (Orono)", "https://easthilloutdoors.com", lambda: scrape_store_pages("Easthill Outdoors (Orono)", "https://easthilloutdoors.com", shopify_search_urls("https://easthilloutdoors.com"))),
        ("Gagnon Sports (Oshawa)", "https://gagnonsports.com", lambda: scrape_store_pages("Gagnon Sports (Oshawa)", "https://gagnonsports.com", shopify_search_urls("https://gagnonsports.com"))),
        ("Goble's Firearms (London)", "https://gobles.ca", lambda: scrape_store_pages("Goble's Firearms (London)", "https://gobles.ca", shopify_search_urls("https://gobles.ca"))),
        ("Select Shooting Supplies (Cambridge)", "https://selectshootingsupplies.com", lambda: scrape_store_pages("Select Shooting Supplies (Cambridge)", "https://selectshootingsupplies.com", shopify_search_urls("https://selectshootingsupplies.com"))),
        ("Bullseye North (London)", "https://bullseyenorth.com", lambda: scrape_store_pages("Bullseye North (London)", "https://bullseyenorth.com", shopify_search_urls("https://bullseyenorth.com"))),
        ("Lanz Shooting Supplies (West Lincoln)", "https://lanzshootingsupplies.com", lambda: scrape_store_pages("Lanz Shooting Supplies (West Lincoln)", "https://lanzshootingsupplies.com", shopify_search_urls("https://lanzshootingsupplies.com"))),
        ("Victory Ridge Sports (Barrie)", "https://victoryridgesports.ca", lambda: scrape_store_pages("Victory Ridge Sports (Barrie)", "https://victoryridgesports.ca", shopify_search_urls("https://victoryridgesports.ca"))),
        ("Target Sports Canada (Gormley)", "https://targetsportscanada.com", lambda: scrape_store_pages("Target Sports Canada (Gormley)", "https://targetsportscanada.com", shopify_search_urls("https://targetsportscanada.com"))),
        ("Rangeview Sports (Newmarket)", "https://rangeviewsports.ca", lambda: scrape_store_pages("Rangeview Sports (Newmarket)", "https://rangeviewsports.ca", big_search_urls("https://rangeviewsports.ca"))),
        ("Al Flaherty's (Toronto)", "https://alflahertys.com", lambda: scrape_store_pages("Al Flaherty's (Toronto)", "https://alflahertys.com", big_search_urls("https://alflahertys.com"))),
        ("G&C Gunworks (Markham)", "https://g4cgunstore.com", lambda: scrape_store_pages("G&C Gunworks (Markham)", "https://g4cgunstore.com", woo_search_urls("https://g4cgunstore.com"))),
        ("Cabela's / Bass Pro (Barrie/Vaughan)", "https://cabelas.ca", lambda: scrape_store_pages("Cabela's / Bass Pro (Barrie/Vaughan)", "https://cabelas.ca", [
            "https://cabelas.ca",
            "https://cabelas.ca",
            "https://cabelas.ca"
        ])),
        ("Canadian Tire Ontario", "https://canadiantire.ca", lambda: scrape_store_pages("Canadian Tire Ontario", "https://canadiantire.ca", [
            "https://canadiantire.ca",
            "https://canadiantire.ca",
            "https://canadiantire.ca"
        ])),
        ("Princess Auto Ontario", "https://princessauto.com", lambda: scrape_store_pages("Princess Auto Ontario", "https://princessauto.com", [
            "https://princessauto.com",
            "https://princessauto.com",
            "https://princessauto.com"
        ])),
    ]
# === SCRAPER.PY PART 3 ===
def call_gemini_json(prompt, prefer_pro=False):
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    models_to_try = (
        ["gemini-3.6-flash", "gemini-3.1-flash-lite", "gemini-3.5-flash-lite"]
        if prefer_pro
        else ["gemini-3.1-flash-lite", "gemini-3.5-flash-lite", "gemini-3.6-flash"]
    )
    for idx, model_name in enumerate(models_to_try):
        try:
            res = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config={"response_mime_type": "application/json"}
            )
            return json.loads(clean_json_text(res.text))
        except Exception as e:
            print(f"Attempt {idx+1} ({model_name}) error: {e}")
            time.sleep(8 * (idx + 1))
    return []

def extract_store_items(name, default_url, text):
    if len(text.strip()) < 50:
        return []
    prompt = (
        f"Extract ALL IN-STOCK ammunition listings from {name} ({default_url}) that match ANY of these categories:\n"
        f"{GROUPS}\n\n"
        "STRICT RULES:\n"
        "1. G1-G8 MUST BE FEDERAL BRAND STEEL SHOT ONLY (e.g. Speed-Shok, Upland Steel, Black Cloud). NEVER include Top Gun, lead, bismuth, or non-Federal brands in G1-G8.\n"
        "2. Match shell length (2 3/4\" vs 3\"), shot weight, and shot size (#6, #2, #BB) accurately to G1-G8.\n"
        "3. G9 (12ga 2 3/4\" #7.5 Target Load): ANY brand. Must be 12ga 2-3/4\" #7.5 target/birdshot. Extract exact shot weight (e.g. 1 oz, 1 1/8 oz) and exact pack quantity (e.g. 25 rds, 250 rds).\n"
        "4. G10 (.22 LR): ANY brand. Strictly .22 LR (ignore .22 WMR/.22 Mag). Extract exact grain weight (e.g. 36 gr, 40 gr) and exact pack quantity (e.g. 50 rds, 325 rds, 500 rds, 525 rds).\n"
        "5. G11-G12 (.300 Win Mag): ANY brand. Extract exact grain weight (e.g. 150 gr, 180 gr, 200 gr) and exact pack quantity (e.g. 20 rds).\n"
        "6. Return a JSON list of lists, where each inner list has 10 strings:\n"
        f"[Group ID (G1..G12), Spec/Weight/Grain, Product Name, Pack Size (exact round count), '{name}', Total Price (e.g. $49.99), Cost Per Round (e.g. $0.10), 'Yes', 'Yes' or 'No' (On Sale), Exact Product Link]\n"
        "If none match, return []\n\n"
        f"DATA:\n{text[:34000]}"
    )
    return call_gemini_json(prompt, prefer_pro=False)

def build_final_sheet_rows(all_items):
    prompt = (
        "You are organizing scraped IN-STOCK Ontario ammunition deals into final spreadsheet rows.\n"
        "STRICT RULE: NEVER mismatch shell lengths (never put 3\" in a 2 3/4\" group), NEVER mismatch shot sizes (never put #2/#4/#BB in a #6 group), and NEVER mix calibers!\n\n"
        "RULES BY GROUP:\n"
        "1. G1 through G4 (Category: '12 GAUGE HUNTING LOAD - 2 3/4\" STEEL'):\n"
        "   - G1: Federal 2 3/4\" 7/8 oz #6 Steel\n"
        "   - G2: Federal 2 3/4\" 1 oz #6 Steel\n"
        "   - G3: Federal 2 3/4\" 1 1/4 oz #6 Steel\n"
        "   - G4: Federal 2 3/4\" 1 1/8 oz #6 Steel\n"
        "2. G5 through G8 (Category: '12 GAUGE HUNTING LOAD - 3\" STEEL'):\n"
        "   - G5: Federal 3\" 1 oz #2 Steel\n"
        "   - G6: Federal 3\" 1 1/4 oz #2 Steel\n"
        "   - G7: Federal 3\" 1 oz #BB Steel\n"
        "   - G8: Federal 3\" 1 1/4 oz #BB Steel\n"
        "   - For EACH group G1..G8, output up to 3 CHEAPEST exact matching Federal STEEL options (sorted by Cost Per Round). If 0 exact matches exist at any store, output 1 row with Rank 'N/A', the exact Category above, the exact Load Label above, Spec, Product Name 'N/A', and 'N/A' for remaining fields.\n"
        "3. G9 (Category: 'CHEAPEST 12 GAUGE TARGET LOAD'):\n"
        "   - Strictly 12ga 2 3/4\" #7.5 target loads. Group by EVERY distinct combination of (Shot Weight + Pack Quantity) found in G9 (e.g. '1 oz / 250 rds', '1 1/8 oz / 250 rds').\n"
        "   - For EACH distinct weight/quantity combination, output up to 3 CHEAPEST options sorted by Cost Per Round. Use Load Label: '12ga 2 3/4\" #7.5 Target (<Weight> / <Pack Size>)'.\n"
        "4. G10 (Category: 'CHEAPEST RIMFIRE'):\n"
        "   - Group by EVERY distinct combination of (Grain Weight + Pack Quantity) found in G10 (e.g. '36 gr / 525 rds', '40 gr / 500 rds').\n"
        "   - For EACH distinct combination, output up to 3 CHEAPEST options sorted by Cost Per Round. Use Load Label: '.22 LR (<Grain> / <Pack Size>)'.\n"
        "5. G11 (Category: 'CHEAPEST CENTERFIRE'):\n"
        "   - Group by EVERY distinct combination of (Grain Weight + Pack Quantity) found in G11 (e.g. '150 gr / 20 rds', '180 gr / 20 rds', '200 gr / 20 rds').\n"
        "   - For EACH distinct combination, output up to 3 CHEAPEST options sorted by Cost Per Round. Use Load Label: '.300 Win Mag (<Grain> / <Pack Size>)'.\n"
        "6. G12 (Category: 'CHEAPEST CENTERFIRE - 200 GRAIN SPECIFIC'):\n"
        "   - Output up to 3 CHEAPEST .300 Win Mag 200 grain options. If completely sold out at every store (0 matches), output 1 row with Rank 'N/A', Category 'CHEAPEST CENTERFIRE - 200 GRAIN SPECIFIC', Load Label '.300 Win Mag (200 gr Specific)', Spec '200 gr', Product Name 'N/A', and 'N/A' for remaining fields.\n\n"
        "OUTPUT FORMAT: Return ONLY a raw JSON list of lists, where each inner list has EXACTLY 12 strings in this order:\n"
        "[Rank ('#1', '#2', '#3', or 'N/A'), Category, Load Label, Spec/Weight/Grain, Product Name, Pack Size, Retailer, Total Price, Cost Per Round, In Stock, On Sale, Link]\n\n"
        f"GROUPS:\n{GROUPS}\n\n"
        f"SCRAPED ITEMS:\n{json.dumps(all_items)}"
    )
    return call_gemini_json(prompt, prefer_pro=True)

def main():
    raw_pool = list()
    for name, base, fetch_fn in get_all_store_sources():
        txt = fetch_fn()
        if txt:
            deals = extract_store_items(name, base, txt)
            print(f"Matched {len(deals)} candidate items at {name}")
            if deals:
                raw_pool.extend(deals)
        time.sleep(3)

    print(f"Total candidate items pooled: {len(raw_pool)}")
    final_rows = build_final_sheet_rows(raw_pool)
    if final_rows:
        r = requests.post(os.environ["SHEET_WEBHOOK_URL"], json=final_rows)
        print(f"Webhook: {r.status_code} - {r.text}")
        print(f"Sent {len(final_rows)} total rows.")
    else:
        print("No final rows generated to send.")

if __name__ == "__main__":
    main()
