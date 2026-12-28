from flask import Flask, render_template, jsonify
import requests
import re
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

HRN_READER = "https://jina.ai" + ".com/"
WEATHER_URL = "https://api.open-meteo" + ".com/v1/forecast"

def get_live_racing_map():
    """
    Fetches today's live racing table via r.jina.ai edge reader
    to bypass Render's datacenter IP block on Horse Racing Nation.
    """
    live_map = {}
    headers = {"User-Agent": "Mozilla/5.0", "X-Return-Format": "markdown"}
    try:
        r = requests.get(HRN_READER, headers=headers, timeout=15)
        if r.status_code == 200:
            # Parse markdown table rows under "## Tracks" (Time | Track | Purses | #/race | Dirt | Turf | Synth)
            in_tracks_table = False
            for line in r.text.splitlines():
                low = line.lower()
                if "## tracks" in low:
                    in_tracks_table = True
                    continue
                if in_tracks_table and line.startswith("## "):
                    break
                if in_tracks_table and "|" in line:
                    cols = [c.strip() for c in line.split("|") if c.strip()]
                    if len(cols) >= 2:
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
    except Exception as e:
        print("Reader fetch error:", e)
    return live_map

def get_equibase_condition(t, fallback_label):
    """Attempts to read official Dirt/Turf rating from Equibase Late Changes via edge reader."""
    ctry = "CAN" if t["code"] == "WO" else "USA"
    eq_reader = "https://jina.ai" + f".com/static/latechanges/html/latechangesByTime{t['code']}-{ctry}.html"
    try:
        r = requests.get(eq_reader, headers={"User-Agent": "Mozilla/5.0"}, timeout=8)
        if r.status_code == 200:
            matches = re.findall(
                r"Current (Dirt|Turf|All Weather) Track Condition - [^\n]*?changed to ([A-Za-z ]+)",
                r.text,
                re.IGNORECASE
            )
            found = {}
            for surf, val in matches:
                label = "Tapeta" if surf.lower() == "all weather" else surf.title()
                found[label] = val.strip().title()
            if found:
                return " • ".join(f"{k}: {v}" for k, v in found.items())
    except Exception:
        pass
    return fallback_label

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
    t, fallback_label = args
    ctry = "CAN" if t["code"] == "WO" else "USA"
    eq_url = "https://www.equibase" + f".com/static/latechanges/html/latechanges{t['code']}-{ctry}.html"
    cond_text = get_equibase_condition(t, fallback_label)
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

@app.route("/debug")
def debug():
    try:
        r = requests.get(HRN_READER, headers={"User-Agent": "Mozilla/5.0"}, timeout=12)
        return jsonify({
            "status": r.status_code,
            "matched": get_live_racing_map(),
            "snippet": r.text[:400]
        })
    except Exception as e:
        return jsonify({"error": str(e)})

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
