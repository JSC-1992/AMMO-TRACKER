import os
import json
import urllib.parse
import requests
from playwright.sync_api import sync_playwright
from google import genai

# --- CONFIGURATION ---
# Direct store search URLs rendered via real headless Chrome (bypasses Cloudflare & 404s)
STORE_SEARCHES = [
    # Canada-wide price aggregator
    {"name": "Ammobin Canada-Wide", "local": "Canada-Wide / Ship", "url": "https://ammobin.ca"},
    {"name": "Ammobin Canada-Wide", "local": "Canada-Wide / Ship", "url": "https://ammobin.ca"},
    {"name": "Ammobin Canada-Wide", "local": "Canada-Wide / Ship", "url": "https://ammobin.ca"},

    # Solely Outdoors (Markham - ~45 min from Bradford)
    {"name": "Solely Outdoors (Markham)", "local": "Local (<3h drive)", "url": "https://solelyoutdoors.com"},
    {"name": "Solely Outdoors (Markham)", "local": "Local (<3h drive)", "url": "https://solelyoutdoors.com"},
    {"name": "Solely Outdoors (Markham)", "local": "Local (<3h drive)", "url": "https://solelyoutdoors.com"},
    {"name": "Solely Outdoors (Markham)", "local": "Local (<3h drive)", "url": "https://solelyoutdoors.com"},

    # Go Tenda (Richmond Hill - ~35 min from Bradford)
    {"name": "Go Tenda (Richmond Hill)", "local": "Local (<3h drive)", "url": "https://gotenda.com"},
    {"name": "Go Tenda (Richmond Hill)", "local": "Local (<3h drive)", "url": "https://gotenda.com"},
    {"name": "Go Tenda (Richmond Hill)", "local": "Local (<3h drive)", "url": "https://gotenda.com"},
    {"name": "Go Tenda (Richmond Hill)", "local": "Local (<3h drive)", "url": "https://gotenda.com"},

    # G4C Gunworks (Markham - ~45 min from Bradford)
    {"name": "G4C Gunworks (Markham)", "local": "Local (<3h drive)", "url": "https://g4cgunstore.com"},
    {"name": "G4C Gunworks (Markham)", "local": "Local (<3h drive)", "url": "https://g4cgunstore.com"},
    {"name": "G4C Gunworks (Markham)", "local": "Local (<3h drive)", "url": "https://g4cgunstore.com"},
    {"name": "G4C Gunworks (Markham)", "local": "Local (<3h drive)", "url": "https://g4cgunstore.com"},

    # Firearms Outlet Canada (Ajax - ~1 hr 5 min from Bradford)
    {"name": "Firearms Outlet Canada (Ajax)", "local": "Local (<3h drive)", "url": "https://firearmsoutletcanada.com"},
    {"name": "Firearms Outlet Canada (Ajax)", "local": "Local (<3h drive)", "url": "https://firearmsoutletcanada.com"},
    {"name": "Firearms Outlet Canada (Ajax)", "local": "Local (<3h drive)", "url": "https://firearmsoutletcanada.com"},
    {"name": "Firearms Outlet Canada (Ajax)", "local": "Local (<3h drive)", "url": "https://firearmsoutletcanada.com"},

    # Rangeview Sports (Newmarket - ~20 min from Bradford)
    {"name": "Rangeview Sports (Newmarket)", "local": "Local (<3h drive)", "url": "https://rangeviewsports.ca"},
    {"name": "Rangeview Sports (Newmarket)", "local": "Local (<3h drive)", "url": "https://rangeviewsports.ca"},
    {"name": "Rangeview Sports (Newmarket)", "local": "Local (<3h drive)", "url": "https://rangeviewsports.ca"},
    {"name": "Rangeview Sports (Newmarket)", "local": "Local (<3h drive)", "url": "https://rangeviewsports.ca"},

    # Al Flaherty's (Toronto - ~55 min from Bradford)
    {"name": "Al Flaherty's (Toronto)", "local": "Local (<3h drive)", "url": "https://alflahertys.com"},
    {"name": "Al Flaherty's (Toronto)", "local": "Local (<3h drive)", "url": "https://alflahertys.com"},
    {"name": "Al Flaherty's (Toronto)", "local": "Local (<3h drive)", "url": "https://alflahertys.com"},
    {"name": "Al Flaherty's (Toronto)", "local": "Local (<3h drive)", "url": "https://alflahertys.com"}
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

def scrape_all_with_browser(targets):
    results = list()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            viewport={"width": 1280, "height": 900}
        )
        page = context.new_page()
        for t in targets:
            try:
                page.goto(t["url"], wait_until="domcontentloaded", timeout=25000)
                page.wait_for_timeout(3500)
                # Extract visible text AND product anchor URLs
                text = page.inner_text("body")[:20000]
                links = page.eval_on_selector_all(
                    "a[href]",
                    "els => els.map(e => e.innerText.trim() + ' -> ' + e.href).filter(s => s.length > 15).slice(0, 60)"
                )
                combined = f"PAGE TEXT:\n{text}\n\nLINKS:\n" + "\n".join(links)[:6000]
                print(f"[OK] {t['name']} ({t['url']}): {len(text)} chars")
                results.append((t["name"], t["local"], t["url"], combined))
            except Exception as e:
                print(f"[SKIP] {t['name']} ({t['url']}): {e}")
        browser.close()
    return results

def analyze_with_gemini(source_name, local_label, default_url, raw_text):
    if len(raw_text.strip()) < 200:
        return list()
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    prompt = f"""
    You are a Canadian ammunition deal finder. Review this product data from {source_name} and apply these strict filters:
    {STRICT_CRITERIA}
    
    If NO products match those 10 items, return an empty list: []
    
    Otherwise, return ONLY a raw JSON list of lists, where each inner list has these exact 13 columns:
    [
      "Category (Hunting, Target, Rimfire, or Centerfire)",
      "Target Load (e.g. 'Federal 2-3/4 1oz #6 Steel', 'Federal 2-3/4 1-1/4oz #6 Steel', 'Federal 3 1oz #2 Steel', 'Federal 3 1-1/4oz #2 Steel', 'Federal 3 1oz #BB Steel', 'Federal 3 1-1/4oz #BB Steel', 'Cheapest 7.5 Target', 'Cheapest .22 LR', 'Cheapest .300 Win 180gr', 'Federal .300 Win 200gr')",
      "Product Name",
      "Pack Size ('Box' or 'Flat/Case')",
      "Retailer Name (extract actual Canadian store name if listed on Ammobin, otherwise use '{source_name}')",
      "Pickup Zone ('Local (<3h drive)' if retailer is in Ontario within ~3h of Bradford such as GTA, Newmarket, Barrie, Orillia, Oshawa, Ajax, Markham, Richmond Hill, Toronto, Orono, Cambridge, Kitchener/Waterloo, Guelph, Hamilton, Niagara, London, Peterborough, Kingston; otherwise '{local_label}')",
      "Price (\$ CAD)",
      "Cost Per Round (price divided by round count, e.g. \$0.42)",
      "In Stock ('Yes' or 'No')",
      "On Sale? ('Yes' if discounted/clearance, else 'No')",
      "Sale Start / End (exact dates if shown, else 'Not listed')",
      "Shipping & Handling Notes ('\$0 Local Pickup' if Local (<3h drive), or free shipping threshold/flat rate if listed, else 'Calc at checkout')",
      "Link (exact product URL from LINKS if shown, otherwise '{default_url}')"
    ]
    Do not include markdown formatting like ```json.
    
    {raw_text[:28000]}
    """
    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=prompt,
    )
    clean_json = response.text.strip().removeprefix("```json").removesuffix("```").strip()
    return json.loads(clean_json)

if __name__ == "__main__":
    all_rows = list()
    scraped = scrape_all_with_browser(STORE_SEARCHES)
    
    for source_name, local_label, url, page_data in scraped:
        try:
            deals = analyze_with_gemini(source_name, local_label, url, page_data)
            if deals:
                print(f" -> Matched {len(deals)} items from {source_name}")
                all_rows.extend(deals)
        except Exception as e:
            print(f" -> Gemini error on {source_name}: {e}")
            
    if all_rows:
        resp = requests.post(os.environ["SHEET_WEBHOOK_URL"], json=all_rows)
        print(f"Google Sheet webhook status: {resp.status_code} - {resp.text}")
    else:
        print("WARNING: 0 total rows matched across all sources.")
    print(f"Sent {len(all_rows)} total matching items to Google Sheet.")
