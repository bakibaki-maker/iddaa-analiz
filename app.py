from flask import Flask, render_template_string, request, jsonify
import requests
import time
import math
from datetime import datetime
from functools import lru_cache

app = Flask(__name__)

API_KEY = "0ce8840e3b9c779226758a10c994d549"
BASE_URL = "https://v3.football.api-sports.io"
HEADERS = {"x-apisports-key": API_KEY}

BIG_LEAGUES = {39, 140, 135, 78, 61, 203, 2, 3, 848}
LEAGUES = {
    39: "Premier League", 140: "La Liga", 135: "Serie A", 78: "Bundesliga",
    61: "Ligue 1", 203: "Süper Lig", 2: "Champions League", 3: "Europa League", 848: "Conference League",
    40: "Championship", 41: "League One", 141: "La Liga 2", 136: "Serie B",
    79: "2. Bundesliga", 62: "Ligue 2", 204: "1. Lig", 98: "J1 League", 169: "Chinese Super League"
}

HOME_ADVANTAGE = {39: 1.12, 140: 1.11, 135: 1.13, 78: 1.10, 61: 1.09, 203: 1.14}

def api_get(url, params=None, retries=3, timeout=12):
    for _ in range(retries):
        try:
            r = requests.get(url, headers=HEADERS, params=params, timeout=timeout)
            if r.status_code == 200: return r.json()
            if r.status_code == 429: time.sleep(2)
        except: time.sleep(1)
    return {}

def get_weather():
    try:
        r = requests.get("https://api.open-meteo.com/v1/forecast?latitude=41.01&longitude=28.97&current=temperature_2m,precipitation,wind_speed_10m", timeout=8)
        if r.status_code == 200:
            data = r.json().get("current", {})
            temp = data.get("temperature_2m", 15)
            rain = data.get("precipitation", 0)
            factor = 1.0
            if rain > 2: factor *= 0.94
            if temp < 5: factor *= 0.95
            return factor, f"{temp}°C, Yağış:{rain}mm"
        return 1.0, "Veri yok"
    except:
        return 1.0, "Hata"

@lru_cache(maxsize=300)
def get_team_stats(team_id, league_id):
    data = api_get(f"{BASE_URL}/teams/statistics", {"team": team_id, "league": league_id, "season": 2026})
    if not data: return None
    resp = data.get("response", {})
    goals = resp.get("goals", {})
    return {
        "avg_for": float(goals.get("for", {}).get("average", {}).get("total", 0) or 0),
        "avg_against": float(goals.get("against", {}).get("average", {}).get("total", 0) or 0),
        "rank": resp.get("rank", 10) or 10,
    }

@lru_cache(maxsize=300)
def get_xg_data(team_id, league_id):
    data = api_get(f"{BASE_URL}/fixtures", {"team": team_id, "league": league_id, "season": 2026, "last": 5})
    fixtures = data.get("response", [])
    xg_for, xg_against = [], []
    for f in fixtures[:5]:
        stats = api_get(f"{BASE_URL}/fixtures/statistics", {"fixture": f["fixture"]["id"]})
        home_xg = away_xg = None
        for ts in stats.get("response", []):
            for stat in ts.get("statistics", []):
                if stat.get("type") == "expected_goals" and stat.get("value"):
                    try:
                        val = float(stat["value"])
                        if ts["team"]["id"] == f["teams"]["home"]["id"]: home_xg = val
                        else: away_xg = val
                    except: pass
        if home_xg and away_xg:
            if f["teams"]["home"]["id"] == team_id:
                xg_for.append(home_xg)
                xg_against.append(away_xg)
            else:
                xg_for.append(away_xg)
                xg_against.append(home_xg)
        time.sleep(0.05)
    return xg_for, xg_against

def get_weighted_xg(team_id, league_id):
    xg_for, xg_against = get_xg_data(team_id, league_id)
    if not xg_for: return None, None
    weights = [1.4, 1.25, 1.1, 1.0, 0.85][:len(xg_for)]
    w_sum = sum(weights)
    avg_for = sum(x * w for x, w in zip(xg_for, weights)) / w_sum
    avg_against = sum(x * w for x, w in zip(xg_against, weights)) / w_sum if xg_against else avg_for
    return avg_for, avg_against

def calculate_lambdas(home_id, away_id, league_id, match_date_str):
    hs = get_team_stats(home_id, league_id)
    as_ = get_team_stats(away_id, league_id)
    if not hs or not as_: return None, None, "Yok", ""

    xg_h = get_weighted_xg(home_id, league_id)
    xg_a = get_weighted_xg(away_id, league_id)

    if xg_h and xg_a and xg_h[0] and xg_a[0]:
        base_h = (xg_h[0] * 0.65 + xg_a[1] * 0.35)
        base_a = (xg_a[0] * 0.65 + xg_h[1] * 0.35)
        note = "xG+Savunma"
    else:
        base_h = (hs["avg_for"] + as_["avg_against"]) / 2
        base_a = (as_["avg_for"] + hs["avg_against"]) / 2
        note = "Gol Ort"

    is_big = league_id in BIG_LEAGUES
    home_boost = HOME_ADVANTAGE.get(league_id, 1.08 if is_big else 1.05)
    weather_factor, weather_info = get_weather()

    lh = base_h * home_boost * weather_factor
    la = base_a * 0.93 * weather_factor
    return lh, la, note, weather_info

HTML = """
<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>İddaa Gol Tahmin</title>
    <style>
        body { font-family: Arial; background: #0f172a; color: #e2e8f0; margin: 0; padding: 15px; }
        h1 { color: #38bdf8; text-align: center; }
        input, button { padding: 10px; margin: 5px; border-radius: 6px; border: none; font-size: 14px; }
        button { background: #2563eb; color: white; cursor: pointer; }
        .match { background: #1e293b; margin: 8px 0; padding: 12px; border-radius: 8px; cursor: pointer; }
        .match:hover { background: #334155; }
        #result { background: #1e293b; padding: 15px; border-radius: 8px; margin-top: 15px; white-space: pre-wrap; }
        .filters { text-align: center; margin: 10px 0; }
    </style>
</head>
<body>
    <h1>İddaa Gol Tahmin</h1>
    <div style="text-align:center">
        <input type="date" id="date">
        <button onclick="loadMatches()">Maçları Getir</button>
    </div>
    <div class="filters">
        <input type="text" id="ligSearch" placeholder="Lig Ara..." onkeyup="filterMatches()">
        <input type="text" id="macSearch" placeholder="Maç Ara..." onkeyup="filterMatches()">
    </div>
    <div id="matches"></div>
    <div id="result"></div>

<script>
let allMatches = [];
document.getElementById('date').valueAsDate = new Date();

async function loadMatches() {
    const date = document.getElementById('date').value;
    document.getElementById('matches').innerHTML = 'Yükleniyor...';
    const res = await fetch('/matches?date=' + date);
    allMatches = await res.json();
    filterMatches();
}

function filterMatches() {
    const ligQ = document.getElementById('ligSearch').value.toLowerCase();
    const macQ = document.getElementById('macSearch').value.toLowerCase();
    let html = '';
    allMatches.forEach(m => {
        if (ligQ && !m.lig.toLowerCase().includes(ligQ)) return;
        if (macQ && !(m.home + ' ' + m.away).toLowerCase().includes(macQ)) return;
        html += `<div class="match" onclick="analyze(${m.home_id}, ${m.away_id}, ${m.league_id}, '${m.date}', '${m.home}', '${m.away}', '${m.lig}')">
            <b>${m.lig}</b> - ${m.saat}<br>${m.home} vs ${m.away}
        </div>`;
    });
    document.getElementById('matches').innerHTML = html || 'Maç bulunamadı';
}

async function analyze(hid, aid, lid, date, home, away, lig) {
    document.getElementById('result').innerHTML = 'Analiz yapılıyor...';
    const res = await fetch(`/analyze?home=${hid}&away=${aid}&league=${lid}&date=${date}`);
    const data = await res.json();
    if (!data.lh) {
        document.getElementById('result').innerHTML = 'Veri alınamadı';
        return;
    }
    let txt = `<b>${home} vs ${away}</b> (${lig})\\n`;
    txt += `Kaynak: ${data.note}\\n`;
    txt += `Hava: ${data.weather}\\n`;
    txt += `Beklenen: ${data.total} | Ev ${data.lh} | Dep ${data.la}\\n\\n`;
    txt += `BTTS: %${data.btts}\\n`;
    txt += `1.5 Üst: %${data.o15}\\n`;
    txt += `2.5 Üst: %${data.o25}\\n`;
    document.getElementById('result').innerHTML = txt;
}
</script>
</body>
</html>
"""

@app.route('/')
def index():
    return render_template_string(HTML)

@app.route('/matches')
def matches():
    date = request.args.get('date', datetime.now().strftime('%Y-%m-%d'))
    result = []
    for lid, name in LEAGUES.items():
        data = api_get(f"{BASE_URL}/fixtures", {"league": lid, "season": 2026, "date": date})
        for f in data.get("response", []):
            result.append({
                "league_id": lid,
                "home_id": f["teams"]["home"]["id"],
                "away_id": f["teams"]["away"]["id"],
                "home": f["teams"]["home"]["name"],
                "away": f["teams"]["away"]["name"],
                "lig": name,
                "saat": f["fixture"]["date"][11:16],
                "date": f["fixture"]["date"]
            })
        time.sleep(0.04)
    return jsonify(result)

@app.route('/analyze')
def analyze():
    home = int(request.args.get('home'))
    away = int(request.args.get('away'))
    league = int(request.args.get('league'))
    date = request.args.get('date')
    res = calculate_lambdas(home, away, league, date)
    if not res or not res[0]:
        return jsonify({"error": True})
    lh, la, note, weather = res
    total = round(lh + la, 2)
    btts = round((1 - math.exp(-lh)) * (1 - math.exp(-la)) * 100, 1)
    o15 = round((1 - (math.exp(-total) * (1 + total))) * 100, 1)
    o25 = round((1 - (math.exp(-total) * (1 + total + total**2/2))) * 100, 1)
    return jsonify({
        "lh": round(lh, 2),
        "la": round(la, 2),
        "total": total,
        "note": note,
        "weather": weather,
        "btts": btts,
        "o15": o15,
        "o25": o25
    })

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000)
