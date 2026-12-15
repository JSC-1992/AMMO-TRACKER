import os
import json
import time
import urllib.parse
import requests
from playwright.sync_api import sync_playwright
from google import genai

# --- CONFIGURATION ---
STORES = [
    {"name": "Solely Outdoors (Markham)", "base": "https://solelyoutdoors.com", "type": "shopify", "local": "Local (<3h drive)"},
    {"name": "Go Tenda (Richmond Hill)", "base": "https://gotenda.com", "type": "woo", "local": "Local (<3h drive)"},
    {"name": "G4C Gunworks (Markham)", "base": "https://g4cgunstore.com", "type": "woo", "local": "Local (<3h drive)"},
    {"name": "Firearms Outlet Canada (Ajax)", "base": "https://firearmsoutletcanada.com", "type": "shopify", "local": "Local (<3h drive)"},
    {"name": "Rangeview Sports (Newmarket)", "base": "https://rangeviewsports.ca", "type": "bigcommerce", "local": "Local (<3h drive)"},
    {"name": "Al Flaherty's (Toronto)", "base": "https://alflahertys.com", "type": "bigcommerce", "local": "Local (<3h drive)"},
    {"name": "Gagnon Sports (Oshawa)", "base": "https://gagnonshootingcentre.com", "type": "woo", "local": "Local (<3h drive)"},
    {"name": "Easthill Outdoors (Orono)", "base": "https://easthilloutdoors.com", "type": "shopify", "local": "Local (<3h drive)"},
    {"name": "Select Shooting Supplies (Cambridge)", "base": "https://selectshootingsupplies.com", "type": "shopify", "local": "Local (<3h drive)"},
    {"name": "Bullseye North (London)", "base": "https://bullseyenorth.com", "type": "woo", "local": "Local (<3h drive)"}
]

KEYWORDS = [
    "Federal steel",
    "7.5 target",
    "22lr",
    "300 win mag"
]

STRICT_CRITERIA = """
ONLY extract products that strictly match one of these 10 requirements (ignore everything else):
1. Hunting load: Federal 12ga 2-3/4" 1 oz #6 Steel (include both single boxes and flats/cases)
2. Hunting load: Federal 12ga 2-3/4" 1-1/4 oz #6 Steel (include both single boxes and flats/cases)
3. Hunting load: Federal 12ga 3" 1 oz #2 Steel (include both single boxes and flats/cases)
4. Hunting load: Federal 12ga 3" 1-1/4 oz #2 Steel (include both single boxes and flats/cases)
5. Hunting load: Federal 12ga 3" 1 oz #BB Steel (include both single boxes and flats/cases)
6. Hunting load: Federal 12ga 3" 1-1/4 oz #BB Steel (include both single boxes and flats/cases)
7. Cheapest target load: Any brand 12ga 2-3/4" #7.5 lead target load, any shot weight (include both boxes and flats/cases)
8. Cheapest rimfire: Any brand .22 LR, any grain weight, any round count
9. Cheapest centerfire: Any brand .300 Win Mag 180 grain
10. Specific centerfire: Federal .300 Win Mag 200 grain (any Federal line: Power-Shok, Non-Typical, Terminal Ascent, Fusion, Gold Medal)
"""
# ---------------------

def build_search_url(store, kw):
    q = urllib.parse.quote_plus(kw)
    if store["type"] == "woo":
        return store["base"] + "/?s=" + q + "&post_type=product"
    elif store["type"] == "bigcommerce":
        return store["base"] + "/search.php?search_query=" + q
    else:
        return store["base"] + "/search?type=product&q=" + q

def scrape_store_pages(stores, keywords):
    grouped_results = list()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            viewport={"width": 1280, "height": 900},
            ignore_https_errors=True
        )
        page = context.new_page()
        for store in stores:
            store_chunks = list()
            for kw in keywords:
                url = build_search_url(store, kw)
                try:
                    try:
                        page.goto(url, wait_until="commit", timeout=20000)
                    except Exception:
                        pass
                    page.wait_for_timeout(4500)
                    # Strip navigation menus and footers so product cards aren't cut off
                    text = page.evaluate("""() => {
                        document.querySelectorAll('nav, header, footer, script, style').forEach(el => el.remove());
                        return document.body ? document.body.innerText : '';
                    }""")[:8500]
                    links = page.eval_on_selector_all(
                        "a[href]",
                        "els => els.map(e => e.innerText.trim().replace(/\\s+/g, ' ') + ' -> ' + e.href).filter(s => s.length > 18).slice(0, 25)"
                    )
                    if len(text.strip()) > 100:
                        store_chunks.append(f"=== SEARCH '{kw}' ({page.url}) ===\n{text}\nLINKS:\n" + "\n".join(links))
                        print(f"[OK] {store['name']} '{kw}': {len(text)} chars")
                    else:
                        print(f"[EMPTY] {store['name']} '{kw}'")
                except Exception as e:
                    print(f"[SKIP] {store['name']} '{kw}': {e}")
            if store_chunks:
                grouped_results.append((store, "\n\n".join(store_chunks)))
        browser.close()
    return grouped_results

def analyze_store_with_gemini(store, combined_text):
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    prompt = f"""
    You are a Canadian ammunition deal finder. Review all 4 keyword search results from {store['name']} and apply these strict filters:
    {STRICT_CRITERIA}
    
    If NO products match those 10 items, return an empty list: []
    
    Otherwise, return ONLY a raw JSON list of lists, where each inner list has these exact 13 columns:
    [
      "Category (Hunting, Target, Rimfire, or Centerfire)",
      "Target Load (e.g. 'Federal 2-3/4 1oz #6 Steel', 'Federal 2-3/4 1-1/4oz #6 Steel', 'Federal 3 1oz #2 Steel', 'Federal 3 1-1/4oz #2 Steel', 'Federal 3 1oz #BB Steel', 'Federal 3 1-1/4oz #BB Steel', 'Cheapest 7.5 Target', 'Cheapest .22 LR', 'Cheapest .300 Win 180gr', 'Federal .300 Win 200gr')",
      "Product Name",
      "Pack Size ('Box' or 'Flat/Case')",
      "Retailer Name (use '{store['name']}')",
      "Pickup Zone (use '{store['local']}')",
      "Price (\$ CAD)",
      "Cost Per Round (price divided by round count, e.g. \$0.42)",
      "In Stock ('Yes' or 'No')",
      "On Sale? ('Yes' if discounted/clearance, else 'No')",
      "Sale Start / End (exact dates if shown, else 'Not listed')",
      "Shipping & Handling Notes ('\$0 Local Pickup' if Local (<3h drive), or free shipping threshold/flat rate if listed, else 'Calc at checkout')",
      "Link (exact product URL from LINKS if shown, otherwise '{store['base']}')"
    ]
    Do not include markdown formatting like ```json.
    
    {combined_text[:34000]}
    """
    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=prompt,
    )
    clean_json = response.text.strip().removeprefix("```json").removesuffix("```").strip()
    return json.loads(clean_json)

if __name__ == "__main__":
    all_rows = list()
    grouped = scrape_store_pages(STORES, KEYWORDS)
    
    for store, combined_text in grouped:
        try:
            deals = analyze_store_with_gemini(store, combined_text)
            print(f" -> Matched {len(deals)} items at {store['name']}")
            all_rows.extend(deals)
        except Exception as e:
            print(f" -> Gemini error on {store['name']}: {e}")
        time.sleep(6)
            
    if all_rows:
        resp = requests.post(os.environ["SHEET_WEBHOOK_URL"], json=all_rows)
        print(f"Google Sheet webhook status: {resp.status_code} - {resp.text}")
    else:
        print("WARNING: 0 total rows matched across all sources.")
    print(f"Sent {len(all_rows)} total matching items to Google Sheet.")
    
