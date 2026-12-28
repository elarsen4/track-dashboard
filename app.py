from flask import Flask, render_template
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

def check_track(t):
    ctry = "CAN" if t["code"] == "WO" else "USA"
    eq_host = "https://www.equibase" + ".com"
    eq_dir = "/static/latechanges/html/"
    eq_url = eq_host + eq_dir + f"latechanges{t['code']}-{ctry}.html"
    eq_time_url = eq_host + eq_dir + f"latechangesByTime{t['code']}-{ctry}.html"

    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    is_live = False
    cond_text = "Conditions Not Posted Yet"

    try:
        r = requests.get(eq_time_url, headers=headers, timeout=6)
        if r.status_code == 200 and ("Race 1" in r.text or "Late Changes" in r.text):
            today_str = datetime.now().strftime("%B %-d, %Y")
            today_alt = datetime.now().strftime("%b %-d, %Y")
            if today_str in r.text or today_alt in r.text or "Post Time" in r.text:
                is_live = True
                matches = re.findall(
                    r"Current (Dirt|Turf|All Weather) Track Condition - [^<]*?changed to ([A-Za-z ]+)",
                    r.text,
                    re.IGNORECASE
                )
                found = {}
                for surf, val in matches:
                    label = "Tapeta" if surf.lower() == "all weather" else surf.title()
                    found[label] = val.strip().title()
                if found:
                    cond_text = " • ".join(f"{k}: {v}" for k, v in found.items())
    except Exception:
        pass

    item = t.copy()
    item["is_live"] = is_live
    item["condition"] = cond_text
    item["is_off"] = any(w in cond_text.lower() for w in ["sloppy", "muddy", "heavy", "soft", "yielding", "frozen"])
    item["eq_url"] = eq_url
    item["weather"] = fetch_weather(t) if is_live else []
    return item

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

@app.route("/")
def index():
    with ThreadPoolExecutor(max_workers=10) as pool:
        results = list(pool.map(check_track, TRACKS))
    live_tracks = [r for r in results if r["is_live"]]
    today_label = datetime.now().strftime("%b %d, %Y")
    return render_template("index.html", tracks=live_tracks, today=today_label)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
