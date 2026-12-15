import os
import json
import time
import requests
from playwright.sync_api import sync_playwright
from google import genai

# --- CONFIGURATION ---
TARGETS = [
    # 1. Ammobin Canada-Wide (covers dozens of Canadian gun stores in one table)
    {"name": "Ammobin Canada-Wide", "local": "Canada-Wide / Ship", "base": "https://ammobin.ca", "path": "/en/shotgun/12-gauge"},
    {"name": "Ammobin Canada-Wide", "local": "Canada-Wide / Ship", "base": "https://ammobin.ca", "path": "/en/rimfire/22-lr"},
    {"name": "Ammobin Canada-Wide", "local": "Canada-Wide / Ship", "base": "https://ammobin.ca", "path": "/en/centerfire/300-win-mag"},

    # 2. Go Tenda (Richmond Hill - ~35 min from Bradford)
    {"name": "Go Tenda (Richmond Hill)", "local": "Local (<3h drive)", "base": "https://gotenda.com", "path": "/product-category/ammunition/shotgun-ammo/"},
    {"name": "Go Tenda (Richmond Hill)", "local": "Local (<3h drive)", "base": "https://gotenda.com", "path": "/product-category/ammunition/shotgun-ammo/page/2/"},
    {"name": "Go Tenda (Richmond Hill)", "local": "Local (<3h drive)", "base": "https://gotenda.com", "path": "/product-category/ammunition/rimfire-ammo/"},
    {"name": "Go Tenda (Richmond Hill)", "local": "Local (<3h drive)", "base": "https://gotenda.com", "path": "/product-category/ammunition/rifle-ammo/300-win-mag/"},

    # 3. Solely Outdoors (Markham - ~45 min from Bradford)
    {"name": "Solely Outdoors (Markham)", "local": "Local (<3h drive)", "base": "https://solelyoutdoors.com", "path": "/collections/ammunition"},
    {"name": "Solely Outdoors (Markham)", "local": "Local (<3h drive)", "base": "https://solelyoutdoors.com", "path": "/collections/ammunition?page=2"},
    {"name": "Solely Outdoors (Markham)", "local": "Local (<3h drive)", "base": "https://solelyoutdoors.com", "path": "/search?type=product&q=22lr"},
    {"name": "Solely Outdoors (Markham)", "local": "Local (<3h drive)", "base": "https://solelyoutdoors.com", "path": "/search?type=product&q=300+win"},

    # 4. Firearms Outlet Canada (Ajax - ~1 hr 5 min from Bradford)
    {"name": "Firearms Outlet Canada (Ajax)", "local": "Local (<3h drive)", "base": "https://firearmsoutletcanada.com", "path": "/ammunition/shotgun-ammunition?page=1"},
    {"name": "Firearms Outlet Canada (Ajax)", "local": "Local (<3h drive)", "base": "https://firearmsoutletcanada.com", "path": "/ammunition/shotgun-ammunition?page=2"},
    {"name": "Firearms Outlet Canada (Ajax)", "local": "Local (<3h drive)", "base": "https://firearmsoutletcanada.com", "path": "/ammunition/rimfire-ammunition"},
    {"name": "Firearms Outlet Canada (Ajax)", "local": "Local (<3h drive)", "base": "https://firearmsoutletcanada.com", "path": "/ammunition/rifle-ammunition"},

    # 5. G4C Gunworks (Markham - ~45 min from Bradford)
    {"name": "G4C Gunworks (Markham)", "local": "Local (<3h drive)", "base": "https://g4cgunstore.com", "path": "/product-category/ammunition/shotgun-ammunition/"},
    {"name": "G4C Gunworks (Markham)", "local": "Local (<3h drive)", "base": "https://g4cgunstore.com", "path": "/product-category/ammunition/rimfire-ammunition/"},
    {"name": "G4C Gunworks (Markham)", "local": "Local (<3h drive)", "base": "https://g4cgunstore.com", "path": "/product-category/ammunition/rifle-ammunition/"},

    # 6. Al Flaherty's (Toronto - ~55 min from Bradford)
    {"name": "Al Flaherty's (Toronto)", "local": "Local (<3h drive)", "base": "https://alflahertys.com", "path": "/ammunition/shotgun-ammunition/"},
    {"name": "Al Flaherty's (Toronto)", "local": "Local (<3h drive)", "base": "https://alflahertys.com", "path": "/ammunition/rimfire-ammunition/"},
    {"name": "Al Flaherty's (Toronto)", "local": "Local (<3h drive)", "base": "https://alflahertys.com", "path": "/ammunition/centerfire-rifle-ammunition/"},

    # 7. Bullseye North (London - ~2 hr 20 min from Bradford)
    {"name": "Bullseye North (London)", "local": "Local (<3h drive)", "base": "https://bullseyenorth.com", "path": "/shotgun-ammunition"},
    {"name": "Bullseye North (London)", "local": "Local (<3h drive)", "base": "https://bullseyenorth.com", "path": "/rimfire-ammunition"},
    {"name": "Bullseye North (London)", "local": "Local (<3h drive)", "base": "https://bullseyenorth.com", "path": "/centerfire-rifle-ammunition"}
]

STRICT_CRITERIA = """
Extract products that match ANY of these 10 requirements (ignore unrelated calibers/loads):
1. Hunting load: Federal 12ga 2-3/4" 1 oz #6 Steel (boxes or flats/cases)
2. Hunting load: Federal 12ga 2-3/4" 1-1/4 oz #6 Steel (boxes or flats/cases)
3. Hunting load: Federal 12ga 3" 1 oz #2 Steel (boxes or flats/cases)
4. Hunting load: Federal 12ga 3" 1-1/4 oz #2 Steel (boxes or flats/cases)
5. Hunting load: Federal 12ga 3" 1 oz #BB Steel (boxes or flats/cases)
6. Hunting load: Federal 12ga 3" 1-1/4 oz #BB Steel (boxes or flats/cases)
7. Target load: ANY brand 12ga 2-3/4" #7.5 lead target load, any shot weight (extract the cheapest boxes and flats/cases found)
8. Rimfire: ANY brand .22 LR, any grain weight, any round count (extract the cheapest boxes/bricks found)
9. Centerfire: ANY brand .300 Win Mag 180 grain (extract all/cheapest found)
10. Specific centerfire: Federal .300 Win Mag 200 grain (any Federal line: Power-Shok, Non-Typical, Terminal Ascent, Fusion, Gold Medal)
"""
# ---------------------

def scrape_product_cards(targets):
    grouped_by_store = dict()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            viewport={"width": 1280, "height": 1000},
            ignore_https_errors=True
        )
        page = context.new_page()
        for t in targets:
            full_url = t["base"] + t["path"]
            try:
                try:
                    page.goto(full_url, wait_until="commit", timeout=20000)
                except Exception:
                    pass
                page.wait_for_timeout(4500)
                # Scroll down once so lazy-loaded tables (like Ammobin) render
                page.evaluate("window.scrollTo(0, document.body.scrollHeight / 2)")
                page.wait_for_timeout(1500)
                cards = page.evaluate("""() => {
                    const selectors = [
                        '.product', '.product-item', '.product-card', '.grid-product',
                        '.card-wrapper', 'li.product', 'tr', '[data-product-id]'
                    ];
                    let results = [];
                    for (const sel of selectors) {
                        const els = document.querySelectorAll(sel);
                        if (els.length >= 3) {
                            els.forEach(el => {
                                const txt = el.innerText.replace(/\\s+/g, ' ').trim();
                                const a = el.querySelector('a[href]');
                                const href = a ? a.href : '';
                                if (txt.includes('\$') && txt.length > 15 && txt.length < 500) {
                                    results.push(txt + ' | Link: ' + href);
                                }
                            });
                            if (results.length >= 3) break;
                        }
                    }
                    if (results.length === 0) {
                        document.querySelectorAll('nav, header, footer, aside, .sidebar, .widget').forEach(e => e.remove());
                        return document.body ? document.body.innerText.slice(0, 12000) : '';
                    }
                    return [...new Set(results)].join('\\n');
                }""")
                if cards and len(cards.strip()) > 80:
                    print(f"[OK] {t['name']} ({full_url}): {len(cards)} chars")
                    grouped_by_store.setdefault((t["name"], t["local"]), list()).append((full_url, cards))
                else:
                    print(f"[EMPTY] {t['name']} ({full_url})")
            except Exception as e:
                print(f"[SKIP] {t['name']} ({full_url}): {e}")
        browser.close()
    return grouped_by_store

def analyze_with_gemini(store_name, local_label, default_url, raw_cards):
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    prompt = f"""
    You are a Canadian ammunition deal finder. Review these product listings from {store_name} and extract matches for these 10 criteria:
    {STRICT_CRITERIA}
    
    If NO products match, return: []
    
    Otherwise, return ONLY a raw JSON list of lists with these exact 13 columns:
    [
      "Category (Hunting, Target, Rimfire, or Centerfire)",
      "Target Load (e.g. 'Federal 2-3/4 1oz #6 Steel', 'Federal 2-3/4 1-1/4oz #6 Steel', 'Federal 3 1oz #2 Steel', 'Federal 3 1-1/4oz #2 Steel', 'Federal 3 1oz #BB Steel', 'Federal 3 1-1/4oz #BB Steel', 'Cheapest 7.5 Target', 'Cheapest .22 LR', 'Cheapest .300 Win 180gr', 'Federal .300 Win 200gr')",
      "Product Name",
      "Pack Size ('Box' or 'Flat/Case')",
      "Retailer Name (extract actual store name if listed on Ammobin, otherwise '{store_name}')",
      "Pickup Zone ('Local (<3h drive)' if retailer is in Ontario within ~3h of Bradford such as GTA, Newmarket, Barrie, Orillia, Oshawa, Ajax, Markham, Richmond Hill, Toronto, Orono, Cambridge, Kitchener/Waterloo, Guelph, Hamilton, Niagara, London, Peterborough, Kingston; otherwise '{local_label}')",
      "Price (\$ CAD)",
      "Cost Per Round (price divided by round count, e.g. \$0.42)",
      "In Stock ('Yes' or 'No')",
      "On Sale? ('Yes' if discounted/clearance, else 'No')",
      "Sale Start / End (exact dates if shown, else 'Not listed')",
      "Shipping & Handling Notes ('\$0 Local Pickup' if Local (<3h drive), or free shipping threshold/flat rate if listed, else 'Calc at checkout')",
      "Link (exact product Link from the data if shown, otherwise '{default_url}')"
