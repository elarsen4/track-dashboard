from flask import Flask, render_template, jsonify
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

HRN_URL = "https://entries.horseracingnation" + ".com/"
ESPN_URL = "https://www.espn" + ".com/horse-racing/"
WEATHER_URL = "https://api.open-meteo" + ".com/v1/forecast"

def get_live_racing_map():
    live_map = {}
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
    }

    # Source 1: Horse Racing Nation Entries (live tracks table)
    try:
        r = requests.get(HRN_URL, headers=headers, timeout=10)
        if r.status_code == 200 and "track" in r.text.lower():
            soup = BeautifulSoup(r.text, "html.parser")
            for table in soup.find_all("table"):
                ths = [th.get_text(strip=True).lower() for th in table.find_all("th")]
                if "track" in ths:
                    for row in table.find_all("tr")[1:]:
                        cols = [td.get_text(" ", strip=True) for td in row.find_all("td")]
                        if len(cols) < 2:
                            continue
                        row_text = " ".join(cols).lower()
                        for t in TRACKS:
                            short = t["name"].replace(" Park", "").replace(" Downs", "").replace(" Racing", "").lower()
                            if t["name"].lower() in row_text or short in row_text:
                                surf = []
                                if len(cols) >= 7:
                                    if cols[4].isdigit() and int(cols[4]) > 0:
                                        surf.append(f"Dirt ({cols[4]}R)")
                                    if cols[5].isdigit() and int(cols[5]) > 0:
                                        surf.append(f"Turf ({cols[5]}R)")
                                    if cols[6].isdigit() and int(cols[6]) > 0:
                                        surf.append(f"Synth ({cols[6]}R)")
                                live_map[t["code"]] = " • ".join(surf) if surf else "Live Card Today"
                    break
    except Exception as e:
        print("HRN error:", e)

    # Source 2: Fallback to ESPN Horse Racing
    if not live_map:
        try:
            r2 = requests.get(ESPN_URL, headers=headers, timeout=10)
            txt = r2.text.lower()
            for t in TRACKS:
                short = t["name"].replace(" Park", "").replace(" Downs", "").replace(" Racing", "").lower()
                if t["name"].lower() in txt or short in txt:
                    live_map[t["code"]] = "Live Racing Today"
        except Exception as e:
            print("ESPN error:", e)

    return live_map

def fetch_weather(t):
    params = {
        "latitude": t["lat"],
        "longitude": t["lon"],
        "hourly": "temperature_2m,precipitation_probability,weathercode",
        "temperature_unit": "fahrenheit",
        "timezone": t["tz"],
        "forecast_days": 1
    }
    try:
        data = requests.get(WEATHER_URL, params=params, timeout=6).json()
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
    eq_url = "https://www.equibase" + f".com/static/latechanges/html/latechanges{t['code']}-{ctry}.html"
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

@app.route("/debug")
def debug():
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124.0.0.0"}
    info = {}
    for name, url in [("hrn", HRN_URL), ("espn", ESPN_URL)]:
        try:
            r = requests.get(url, headers=headers, timeout=8)
            info[name] = {"status": r.status_code, "url": url, "snippet": r.text[:250]}
        except Exception as e:
            info[name] = {"error": str(e)}
    info["matched"] = get_live_racing_map()
    return jsonify(info)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
