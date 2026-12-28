from flask import Flask, render_template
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
    Fetches today's live racing tracks & available track conditions from
    Horse Racing Nation's daily entries/results feed (unblocked on Render).
    """
    live_map = {}
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }
    try:
        hrn_url = "https://entries.horseracingnation" + ".com/"
        r = requests.get(hrn_url, headers=headers, timeout=10)
        soup = BeautifulSoup(r.text, "html.parser")

        for row in soup.find_all(["tr", "div", "li"]):
            txt = row.get_text(" ", strip=True)
            if len(txt) > 250:
                continue
            txt_low = txt.lower()
            for t in TRACKS:
                short_name = t["name"].replace(" Park", "").replace(" Downs", "").replace(" Racing", "").lower()
                if t["name"].lower() in txt_low or short_name in txt_low:
                    # Exclude simulcast-only listings
                    if "simulcast" in txt_low:
                        continue
                    cond = live_map.get(t["code"], "Live Card Today")
                    for c in ["Fast", "Sloppy", "Muddy", "Good", "Firm", "Yielding", "Soft", "Frozen", "Tapeta", "Synthetic"]:
                        if c.lower() in txt_low:
                            cond = f"Track: {c}"
                            break
                    live_map[t["code"]] = cond
    except Exception as e:
        print("HRN fetch error:", e)
    return live_map

def fetch_weather(t):
    w_url = "https://api.open-meteo" + ".com/v1/forecast"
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
    eq_url = "https://www.equibase" + f".com/static/latechanges/html/latechanges{t['code']}-{ctry}.html"
    item = t.copy()
    item["condition"] = cond_text
    item["is_off"] = any(w in cond_text.lower() for w in ["sloppy", "muddy", "heavy", "soft", "yielding", "frozen"])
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
