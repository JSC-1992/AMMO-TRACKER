import os
import json
import requests
from bs4 import BeautifulSoup
from google import genai

# --- CONFIGURATION ---
# Add direct category or caliber URLs from Canadian retailers
URLS = [
    "https://gotenda.com",
    "https://gotenda.com",
    "https://cabelas.ca"
]
# ---------------------

def get_page_text(url):
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    }
    response = requests.get(url, headers=headers, timeout=20)
    soup = BeautifulSoup(response.text, "html.parser")
    return soup.get_text(separator=" ", strip=True)[:20000]

def extract_deals_with_gemini(url, page_text):
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    prompt = f"""
    Extract ammunition products and prices from this webpage text ({url}).
    Return ONLY a raw JSON list of lists, where each inner list has these exact 7 columns:
    [
      "Category (e.g. Rifle, Rimfire, Shotgun, Handgun)",
      "Product Name",
      "Retailer Name",
      "Price (numeric or \$ amount)",
      "Rounds (number of rounds in box/case, or 'Unknown')",
      "Cost Per Round (calculated price divided by rounds, e.g. \$0.45, or 'Unknown')",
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
            print(f"Found {len(deals)} items from {url}")
            all_rows.extend(deals)
        except Exception as e:
            print(f"Error scraping {url}: {e}")
    
    if all_rows:
        resp = requests.post(os.environ["SHEET_WEBHOOK_URL"], json=all_rows)
        print(f"Google Sheet response: {resp.status_code} - {resp.text}")
    print(f"Sent {len(all_rows)} items to Google Sheet.")
