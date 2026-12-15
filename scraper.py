import os
import json
import urllib.parse
import requests
from playwright.sync_api import sync_playwright
from google import genai

# --- CONFIGURATION ---
SHOPIFY_STORES = [
    {"name": "Solely Outdoors (Markham)", "base": "https://solelyoutdoors.com", "local": "Local (<3h drive)"},
    {"name": "Firearms Outlet Canada (Ajax)", "base": "https://firearmsoutletcanada.com", "local": "Local (<3h drive)"},
    {"name": "Gagnon Sports (Oshawa)", "base": "https://gagnonshootingcentre.com", "local": "Local (<3h drive)"},
    {"name": "Easthill Outdoors (Orono)", "base": "https://easthilloutdoors.com", "local": "Local (<3h drive)"},
    {"name": "Select Shooting Supplies (Cambridge)", "base": "https://selectshootingsupplies.com", "local": "Local (<3h drive)"},
    {"name": "Reliable Gun (Vancouver)", "base": "https://reliablegun.com", "local": "Canada-Wide / Ship"},
    {"name": "Wolverine Supplies (MB)", "base": "https://wolverinesupplies.com", "local": "Canada-Wide / Ship"}
]

BROWSER_KEYWORDS = [
    "Federal steel 12",
    "12 gauge 7.5 target",
    "22 LR",
    "300 Win Mag 180",
    "Federal 300 Win Mag 200"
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

def fetch_shopify_ammo(store):
    items_summary = list()
    headers = {"User-Agent": "Mozilla/5.0"}
    relevant_terms = ["12ga", "12 ga", "12-ga", "22lr", "22 lr", ".22", "300 win", ".300", "federal", "target", "steel", "7.5", "#2", "#6", "#bb"]
    
    for page in range(1, 6):
        url = f"{store['base']}/products.json?limit=250&page={page}"
        try:
            resp = requests.get(url, headers=headers, timeout=20)
            if resp.status_code != 200:
                print(f"[Shopify] {store['name']} returned HTTP {resp.status_code}")
                break
            products = resp.json().get("products", list())
            if not products:
                break
            for p in products:
                title = p.get("title", "")
                ptype = p.get("product_type", "")
                tags = " ".join(p.get("tags", list()))
                combined = f"{title} {ptype} {tags}".lower()
                is_ammo = any(a in combined for a in ["ammo", "ammunition", "cartridge", "shotshell", "shell", "rimfire", "centerfire", "12ga", "12 ga", "22lr", "22 lr", "300 win"])
                is_target_caliber = any(k in combined for k in relevant_terms)
                if is_ammo and is_target_caliber:
                    for v in p.get("variants", list()):
                        v_title = v.get("title", "")
                        price = v.get("price", "")
                        compare = v.get("compare_at_price", "")
                        avail = "Yes" if v.get("available") else "No"
                        link = f"{store['base']}/products/{p.get('handle')}?variant={v.get('id')}"
                        sale_info = f"ON SALE (Reg: \${compare})" if compare and float(compare) > float(price or 0) else "Regular price"
                        items_summary.append(f"- {title} ({v_title}) | Price: \${price} | {sale_info} | In Stock: {avail} | Link: {link}")
        except Exception as e:
            print(f"[Shopify] {store['name']} error on page {page}: {e}")
            break
    print(f"[Shopify] {store['name']}: {len(items_summary)} candidate variants")
    return "\n".join(items_summary)

def fetch_browser_pages(keywords):
    results = list()
    base_af = "https://arsenalforce.ca"
    path_af = "/products?searchText="
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            viewport={"width": 1280, "height": 900}
        )
        page = context.new_page()
        for kw in keywords:
            q = urllib.parse.quote_plus(kw)
            url = base_af + path_af + q + "&inStock=true"
            try:
                page.goto(url, wait_until="networkidle", timeout=35000)
                page.wait_for_timeout(5000)
                page.evaluate("window.scrollTo(0, document.body.scrollHeight / 2)")
                page.wait_for_timeout(2000)
                text = page.inner_text("body")[:26000]
                print(f"[Browser] ArsenalForce '{kw}': fetched {len(text)} chars")
                results.append((f"ArsenalForce ({kw})", url, text))
            except Exception as e:
                print(f"[Browser] ArsenalForce '{kw}' error: {e}")
        browser.close()
    return results

def analyze_with_gemini(source_name, local_label, default_url, raw_text):
    if not raw_text.strip():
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
      "Retailer Name (extract the actual Canadian store name if listed on ArsenalForce, otherwise use '{source_name}')",
      "Pickup Zone ('Local (<3h drive)' if retailer is in Ontario within ~3h of Bradford such as GTA, Newmarket, Barrie, Orillia, Oshawa, Ajax, Markham, Richmond Hill, Toronto, Orono, Cambridge, Kitchener/Waterloo, Guelph, Hamilton, Niagara, London, Peterborough, Kingston; otherwise '{local_label}')",
      "Price (\$ CAD)",
      "Cost Per Round (price divided by round count, e.g. \$0.42)",
      "In Stock ('Yes' or 'No')",
      "On Sale? ('Yes' if discounted/clearance, else 'No')",
      "Sale Start / End (exact dates if shown, else 'Not listed')",
      "Shipping & Handling Notes ('\$0 Local Pickup' if Local (<3h drive), or free shipping threshold/flat rate if listed, else 'Calc at checkout')",
      "Link (exact product Link from the data if shown, otherwise '{default_url}')"
    ]
    Do not include markdown formatting like ```json.
    
    DATA:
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
    
    for store in SHOPIFY_STORES:
        catalog_text = fetch_shopify_ammo(store)
        if catalog_text:
            try:
                deals = analyze_with_gemini(store["name"], store["local"], store["base"], catalog_text)
                print(f" -> Matched {len(deals)} items at {store['name']}")
                all_rows.extend(deals)
            except Exception as e:
                print(f" -> Gemini error on {store['name']}: {e}")
            
    for source, url, page_text in fetch_browser_pages(BROWSER_KEYWORDS):
        try:
            deals = analyze_with_gemini(source, "Canada-Wide / Ship", url, page_text)
            print(f" -> Matched {len(deals)} items from {source}")
            all_rows.extend(deals)
        except Exception as e:
            print(f" -> Gemini error on {source}: {e}")
            
    if all_rows:
        resp = requests.post(os.environ["SHEET_WEBHOOK_URL"], json=all_rows)
        print(f"Google Sheet webhook status: {resp.status_code} - {resp.text}")
    else:
        print("WARNING: 0 total rows matched across all sources.")
    print(f"Sent {len(all_rows)} total matching items to Google Sheet.")
    
