import os
import json
import requests
from bs4 import BeautifulSoup
from google import genai
import gspread

# --- CONFIGURATION ---
URLS = [
    "https://gotenda.com",
    "https://cabelas.ca"
]
SHEET_NAME = "Ammo Tracker"  # Change this if your Google Sheet has a different name
# ---------------------

def get_page_text(url):
    headers = {"User-Agent": "Mozilla/5.0"}
    response = requests.get(url, headers=headers, timeout=15)
    soup = BeautifulSoup(response.text, "html.parser")
    return soup.get_text(separator=" ", strip=True)[:15000]

def extract_deals_with_gemini(url, page_text):
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    prompt = f"""
    Extract ammunition products, prices, and sale status from this webpage text ({url}).
    Return ONLY a raw JSON list of lists, where each inner list has:
    [Product Name, Caliber, Price, In Stock (Yes/No), Store URL]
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

def update_google_sheet(rows):
    creds_json = json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"])
    gc = gspread.service_account_from_dict(creds_json)
    sheet = gc.open(SHEET_NAME).sheet1
    if rows:
        sheet.append_rows(rows)

if __name__ == "__main__":
    all_rows = list()
    for url in URLS:
        try:
            text = get_page_text(url)
            deals = extract_deals_with_gemini(url, text)
            all_rows.extend(deals)
        except Exception as e:
            print(f"Error scraping {url}: {e}")
    
    update_google_sheet(all_rows)
    print(f"Added {len(all_rows)} items to {SHEET_NAME}.")
  
