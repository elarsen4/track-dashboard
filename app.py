from flask import Flask, render_template
import cloudscraper
import requests
from bs4 import BeautifulSoup
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor
from tracks import TRACKS

app = Flask(__name__)

W_CODES = {
    0: "Clear", 1: "Clear", 2: "Ptly Cldy", 3: "Overcast",
    45: "Fog", 48: "Fog", 51: "Drizzle", 53: "Drizzle", 55: "Drizzle",
    61: "Lt Rain", 63: "Rain", 65: "Hvy Rain", 71: "Lt Snow", 73: "Snow",
    80: "Showers", 81: "Showers", 82: "Hvy Shwrs", 95: "T-Storm"
}

def get_live_racing_map():
    """
    Fetches today's live racing table from Horse Racing Nation Entries
    (excludes simulcast-only tracks) and extracts active surfaces & track conditions.
    """
    live_map = {}
    scraper = cloudscraper.create_scraper()
    try:
        target = "https://entries." + "horseracingnation" + ".com/"
        r = scraper.get(target, timeout=12)
        soup = BeautifulSoup(r.text, "html.parser")

        # Parse the main "Tracks" schedule table (Time | Track | Purses | #/race | Dirt | Turf | Synth)
        for table in soup.find_all("table"):
            headers = [th.get_text(strip=True).lower() for th in table.find_all("th")]
            if "track" in headers and ("dirt" in headers or "purses" in headers):
                for row in table.find_all("tr")[1:]:
                    cols = [td.get_text(" ", strip=True) for td in row.find_all("td")]
                    if len(cols) < 2:
                        continue
                    row_text = " ".join(cols).lower()
                    for t in TRACKS:
                        short_name = t["name"].replace(" Park", "").replace(" Downs", "").replace(" Racing", "").lower()
                        if t["name"].lower() in row_text or short_name in row_text:
                            # Build surface summary from Dirt / Turf / Synth columns if available
                            surf_parts = []
                            if len(cols) >= 7:
                                if cols[4].isdigit() and int(cols[4]) > 0:
                                    surf_parts.append(f"Dirt ({cols[4]}R)")
                                if cols[5].isdigit() and int(cols[5]) > 0:
                                    surf_parts.append(f"Turf ({cols[5]}R)")
                                if cols[6].isdigit() and int(cols[6]) > 0:
                                    surf_parts.append(f"Synth ({cols[6]}R)")
                            cond_label = " • ".join(surf_parts) if surf_parts else "Live Racing Today"
                            live_map[t["code"]] = cond_label
                break
    except Exception as e:
        print("HRN schedule error:", e)
    return live_map

def fetch_weather(t):
    w_url = "https://api." + "open-meteo" + ".com/v1/forecast"
    params = {
        "latitude": t["lat"],
        "longitude": t["lon"],
        "hourly": "temperature_2m,precipitation_probability,weathercode",
        "temperature_unit": "fahrenheit",
        "timezone": t["tz"],
        "forecast_days": 1
    }
    try:
        data = requests.get(w_url, params=params, timeout=6).json()
        h = data.get("hourly", {})
        hrs = [12, 13, 14, 15, 16, 17] if t["session"] == "day" else [17, 18, 19, 20, 21, 22]
        out = []
        for i, ts in enumerate(h.get("time", [])):
            hr = int(ts.split("T")[1].split(":")[0])
            if hr in hrs:
                disp = f"{hr - 12}PM" if hr > 12 else f"{hr}PM"
                out.append({
                    "hour": disp,
                    "temp": round(h["temperature_2m"][i]),
                    "pop": h["precipitation_probability"][i],
                    "cond": W_CODES.get(h["weathercode"][i], "Cloudy")
                })
        return out
    except Exception:
        return []

def build_track_card(args):
    t, cond_text = args
    ctry = "CAN" if t["code"] == "WO" else "USA"
    eq_url = "https://www." + "equibase" + f".com/static/latechanges/html/latechanges{t['code']}-{ctry}.html"
    item = t.copy()
    item["condition"] = cond_text
    item["is_off"] = False
    item["eq_url"] = eq_url
    item["weather"] = fetch_weather(t)
    return item

@app.route("/")
def index():
    live_map = get_live_racing_map()
    tasks = [(t, live_map[t["code"]]) for t in TRACKS if t["code"] in live_map]

    with ThreadPoolExecutor(max_workers=10) as pool:
        live_tracks = list(pool.map(build_track_card, tasks))

    today_label = datetime.now().strftime("%b %d, %Y")
    return render_template("index.html", tracks=live_tracks, today=today_label)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
