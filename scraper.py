import os
import json
import urllib.parse
import requests
from bs4 import BeautifulSoup
from google import genai

# --- CONFIGURATION ---
STORES = [
    # Local Ontario Shops within ~3 Hours of Bradford (for \$0 local pickup)
    {"name": "Rangeview Sports (Newmarket)", "base": "https://rangeviewsports.ca", "type": "bigcommerce", "local": "Local (<3h drive)"},
    {"name": "Go Tenda (Richmond Hill)", "base": "https://gotenda.com", "type": "woo", "local": "Local (<3h drive)"},
    {"name": "G4C Gunworks (Markham)", "base": "https://g4cgunstore.com", "type": "woo", "local": "Local (<3h drive)"},
    {"name": "Solely Outdoors (Markham)", "base": "https://solelyoutdoors.com", "type": "shopify", "local": "Local (<3h drive)"},
    {"name": "Al Flaherty's (Toronto)", "base": "https://alflahertys.com", "type": "bigcommerce", "local": "Local (<3h drive)"},
    {"name": "Firearms Outlet Canada (Ajax)", "base": "https://firearmsoutletcanada.com", "type": "shopify", "local": "Local (<3h drive)"},
    {"name": "Gagnon Sports (Oshawa)", "base": "https://gagnonshootingcentre.com", "type": "shopify", "local": "Local (<3h drive)"},
    {"name": "Easthill Outdoors (Orono)", "base": "https://easthilloutdoors.com", "type": "shopify", "local": "Local (<3h drive)"},
    {"name": "Select Shooting Supplies (Cambridge)", "base": "https://selectshootingsupplies.com", "type": "shopify", "local": "Local (<3h drive)"},
    {"name": "Bullseye North (London)", "base": "https://bullseyenorth.com", "type": "woo", "local": "Local (<3h drive)"},
    
    # Other Canadian Retailers (Ship)
    {"name": "Reliable Gun (Vancouver)", "base": "https://reliablegun.com", "type": "shopify", "local": "Canada-Wide / Ship"},
    {"name": "Wolverine Supplies (MB)", "base": "https://wolverinesupplies.com", "type": "shopify", "local": "Canada-Wide / Ship"},
    {"name": "Prophet River (AB)", "base": "https://prophetriver.com", "type": "bigcommerce", "local": "Canada-Wide / Ship"}
]

# Broader search terms so store search bars don't miss "12 Gauge" vs "12ga"
KEYWORDS = [
    "Federal steel",
    "target load",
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

def build_search_url(store, keyword):
    q = urllib.parse.quote_plus(keyword)
    if store["type"] == "woo":
        return f"{store['base']}/?s={q}&post_type=product"
    elif store["type"] == "bigcommerce":
        return f"{store['base']}/search.php?search_query={q}"
    else:
        return f"{store['base']}/search?type=product&q={q}"

def get_page_data(url, base_url):
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    }
    response = requests.get(url, headers=headers, timeout=20)
    soup = BeautifulSoup(response.text, "html.parser")
    
    # Grab product links along with visible text so Gemini can return direct product URLs
    links = list()
    for a in soup.find_all("a", href=True):
        txt = a.get_text(strip=True)
        if len(txt) > 10:
            full_link = urllib.parse.urljoin(base_url, a["href"])
            links.append(f"{txt} -> {full_link}")
    
    visible_text = soup.get_text(separator=" ", strip=True)[:18000]
    link_dump = "\n".join(links[:80])[:7000]
    return f"PAGE TEXT:\n{visible_text}\n\nPRODUCT LINKS:\n{link_dump}"

def extract_deals_with_gemini(store, search_url, page_data):
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    prompt = f"""
    You are a Canadian ammunition deal finder. Review these search results from {store['name']} ({search_url}) and apply these strict filters:
    {STRICT_CRITERIA}
    
    If NO products on the page match those 10 items, return an empty list: []
    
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
      "In Stock ('Yes', 'No', or 'Check Site')",
      "On Sale? ('Yes' if discounted/clearance, else 'No')",
      "Sale Start / End (exact dates if shown on page, else 'Not listed')",
      "Shipping & Handling Notes ('\$0 Local Pickup' if Local (<3h drive), or free shipping threshold/flat rate if listed, else 'Calc at checkout')",
      "Link (exact product URL from PRODUCT LINKS if available, otherwise '{search_url}')"
    ]
    Do not include markdown formatting like ```json.
    
    {page_data}
    """
    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=prompt,
    )
    clean_json = response.text.strip().removeprefix("```json").removesuffix("```").strip()
    return json.loads(clean_json)

if __name__ == "__main__":
    all_rows = list()
    for store in STORES:
        for kw in KEYWORDS:
            search_url = build_search_url(store, kw)
            try:
                data = get_page_data(search_url, store["base"])
                deals = extract_deals_with_gemini(store, search_url, data)
                if deals:
                    print(f"Found {len(deals)} items at {store['name']} for '{kw}'")
                    all_rows.extend(deals)
            except Exception as e:
                print(f"Error scraping {store['name']} for '{kw}': {e}")
    
    if all_rows:
        resp = requests.post(os.environ["SHEET_WEBHOOK_URL"], json=all_rows)
        print(f"Google Sheet response: {resp.status_code} - {resp.text}")
    print(f"Sent {len(all_rows)} total matching items to Google Sheet.")
    
