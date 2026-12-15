import os
import json
import requests
from bs4 import BeautifulSoup
from google import genai

# --- CONFIGURATION ---
URLS = [
    # 1. Canada-Wide Aggregators (indexes dozens of Canadian retailers at once)
    "https://arsenalforce.ca",
    "https://arsenalforce.ca",
    "https://arsenalforce.ca",
    "https://arsenalforce.ca",
    "https://arsenalforce.ca",
    "https://ammobin.ca",
    "https://ammobin.ca",
    "https://ammobin.ca",

    # 2. Direct Local Shops within ~3 Hours of Bradford (GTA, Orillia, Oshawa, Peterborough, Kitchener/London, Muskoka)
    "https://gotenda.com",               # Richmond Hill (~35 min)
    "https://g4cgunstore.com",               # Markham (~45 min)
    "https://alflahertys.com",                                # Toronto (~55 min)
    "https://solelyoutdoors.com",                             # Markham (~45 min)
    "https://ellwoodepps.com",                    # Orillia (~55 min)
    "https://firearmsoutletcanada.com",                    # Ajax (~1 hr 5 min)
    "https://gagnonshootingcentre.com",      # Oshawa (~1 hr 15 min)
    "https://easthilloutdoors.com",                           # Orono / Clarington (~1 hr 25 min)
    "https://selectshootingsupplies.com",                     # Cambridge (~1 hr 25 min)
    "https://shooterschoice.com",            # Waterloo (~1 hr 35 min)
    "https://bullseyenorth.com",                           # London (~2 hr 20 min)
    "https://theammosource.com"                           # Harrowsmith / Kingston area (~2 hr 50 min)
]

STRICT_CRITERIA = """
ONLY extract products that strictly match one of these 7 requirements (ignore everything else):
1. Hunting load: Federal 12ga 2-3/4" 1 oz #6 Steel (include both single boxes and flats/cases)
2. Hunting load: Federal 12ga 3" 1-1/4 oz #2 Steel (include both single boxes and flats/cases)
3. Hunting load: Federal 12ga 3" 1-1/4 oz #BB Steel (include both single boxes and flats/cases)
4. Cheapest target load: Any brand 12ga 2-3/4" #7.5 lead target load, any shot weight (include both boxes and flats/cases)
5. Cheapest rimfire: Any brand .22 LR, any grain weight, any round count
6. Cheapest centerfire: Any brand .300 Win Mag 180 grain
7. Specific centerfire: Federal .300 Win Mag 200 grain (any Federal line: Power-Shok, Non-Typical, Terminal Ascent, Fusion, Gold Medal)
"""
# ---------------------

def get_page_text(url):
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    }
    response = requests.get(url, headers=headers, timeout=25)
    soup = BeautifulSoup(response.text, "html.parser")
    return soup.get_text(separator=" ", strip=True)[:25000]

def extract_deals_with_gemini(url, page_text):
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    prompt = f"""
    You are a Canadian ammunition deal finder. Review this webpage text ({url}) and apply these strict filters:
    {STRICT_CRITERIA}
    
    If NO products on the page match those 7 items, return an empty list: []
    
    Otherwise, return ONLY a raw JSON list of lists, where each inner list has these exact 13 columns:
    [
      "Category (Hunting, Target, Rimfire, or Centerfire)",
      "Target Load (e.g. 'Federal 2-3/4 #6 Steel', 'Federal 3 #2 Steel', 'Federal 3 #BB Steel', 'Cheapest 7.5 Target', 'Cheapest .22 LR', 'Cheapest .300 Win 180gr', 'Federal .300 Win 200gr')",
      "Product Name",
      "Pack Size ('Box' or 'Flat/Case')",
      "Retailer Name",
      "Pickup Zone ('Local (<3h drive)' if retailer is in Ontario within ~3 hours of Bradford such as GTA, Barrie, Orillia, Oshawa, Clarington, Peterborough, Kitchener/Waterloo, Cambridge, Guelph, Hamilton, Niagara, London, or Kingston/Harrowsmith; otherwise 'Canada-Wide / Ship')",
      "Price (\$ CAD)",
      "Cost Per Round (price divided by round count, e.g. \$0.42)",
      "In Stock ('Yes', 'No', or 'Check Site')",
      "On Sale? ('Yes' if discounted/clearance, else 'No')",
      "Sale Start / End (exact dates if shown on page, else 'Not listed')",
      "Shipping & Handling Notes ('\$0 Local Pickup' for local Ontario shops, or free shipping threshold/flat rate if listed on page, else 'Calc at checkout')",
      "Link (use {url})"
    ]
    Do not include markdown formatting like ```json.
    
    Webpage text:
    {page_text}
    """
    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=prompt,
    )
    clean_json = response.text.strip().removeprefix("```json").removesuffix("```").strip()
    return json.loads(clean_json)

if __name__ == "__main__":
    all_rows = list()
    for url in URLS:
        try:
            text = get_page_text(url)
            deals = extract_deals_with_gemini(url, text)
            print(f"Found {len(deals)} matching items from {url}")
            all_rows.extend(deals)
        except Exception as e:
            print(f"Error scraping {url}: {e}")
    
    if all_rows:
        resp = requests.post(os.environ["SHEET_WEBHOOK_URL"], json=all_rows)
        print(f"Google Sheet response: {resp.status_code} - {resp.text}")
    print(f"Sent {len(all_rows)} matching items to Google Sheet.")
