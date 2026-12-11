from flask import Flask, render_template_string, request, jsonify
import requests
import time
import math
from datetime import datetime, timedelta
from functools import lru_cache
import os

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
LEAGUE_AVG_GOALS = {39: 2.75, 140: 2.55, 135: 2.65, 78: 3.05, 61: 2.70, 203: 2.60}
RHO = -0.05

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
        time.sleep(0.04)
    return xg_for, xg_against

def get_weighted_xg(team_id, league_id):
    xg_for, xg_against = get_xg_data(team_id, league_id)
    if not xg_for: return None, None, "Yok"
    weights = [1.4, 1.25, 1.1, 1.0, 0.85][:len(xg_for)]
    w_sum = sum(weights)
    avg_for = sum(x * w for x, w in zip(xg_for, weights)) / w_sum
    avg_against = sum(x * w for x, w in zip(xg_against, weights)) / w_sum if xg_against else avg_for
    recent = sum(xg_for[:2]) / 2 if len(xg_for) >= 2 else avg_for
    older = sum(xg_for[2:]) / max(1, len(xg_for[2:])) if len(xg_for) > 2 else avg_for
    trend = "Yükseliş" if recent > older + 0.22 else ("Düşüş" if recent < older - 0.22 else "Stabil")
    return avg_for, avg_against, trend

def get_goal_trend(team_id, league_id):
    data = api_get(f"{BASE_URL}/fixtures", {"team": team_id, "league": league_id, "season": 2026, "last": 5})
    fixtures = data.get("response", [])
    goals = [(f["goals"]["home"] or 0) if f["teams"]["home"]["id"] == team_id else (f["goals"]["away"] or 0) for f in fixtures]
    if len(goals) < 3: return "Az veri"
    recent = sum(goals[:2]) / 2
    older = sum(goals[2:]) / max(1, len(goals[2:]))
    return "Yükseliş" if recent > older + 0.35 else ("Düşüş" if recent < older - 0.35 else "Stabil")

def poisson_prob(k, lam):
    return math.exp(-lam) * (lam ** k) / math.factorial(k)

def calculate_lambdas(home_id, away_id, league_id, match_date_str):
    hs = get_team_stats(home_id, league_id)
    as_ = get_team_stats(away_id, league_id)
    if not hs or not as_: return None

    xg_h_for, xg_h_against, trend_xg_h = get_weighted_xg(home_id, league_id)
    xg_a_for, xg_a_against, trend_xg_a = get_weighted_xg(away_id, league_id)
    trend_goal_h = get_goal_trend(home_id, league_id)
    trend_goal_a = get_goal_trend(away_id, league_id)

    if xg_h_for and xg_a_for and xg_h_against and xg_a_against:
        base_h = (xg_h_for * 0.65 + xg_a_against * 0.35)
        base_a = (xg_a_for * 0.65 + xg_h_against * 0.35)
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

    total = lh + la
    conf = 70 if note == "xG+Savunma" else 60
    if is_big: conf += 8

    btts = round((1 - poisson_prob(0, lh)) * (1 - poisson_prob(0, la)) * 100, 1)

    def ou(line):
        under = sum(poisson_prob(g, total) for g in range(int(line)+1))
        return round((1-under)*100, 1), round(under*100, 1)

    o15u, o15a = ou(1.5)
    o25u, o25a = ou(2.5)
    o35u, o35a = ou(3.5)

    ranges = {
        "0-1": round((poisson_prob(0, total) + poisson_prob(1, total))*100, 1),
        "2-3": round((poisson_prob(2, total) + poisson_prob(3, total))*100, 1),
        "4-5": round((poisson_prob(4, total) + poisson_prob(5, total))*100, 1),
        "6+": round(max(0, 1 - (poisson_prob(0, total)+poisson_prob(1, total)+poisson_prob(2, total)+poisson_prob(3, total)+poisson_prob(4, total)+poisson_prob(5, total)))*100, 1)
    }

    return {
        "lh": round(lh, 2),
        "la": round(la, 2),
        "total": round(total, 2),
        "note": note,
        "weather": weather_info,
        "trend_xg_h": trend_xg_h,
        "trend_xg_a": trend_xg_a,
        "trend_goal_h": trend_goal_h,
        "trend_goal_a": trend_goal_a,
        "conf": conf,
        "btts": btts,
        "o15": o15u,
        "o25": o25u,
        "o35": o35u,
        "ranges": ranges,
        "is_big": is_big
    }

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
        input, button { padding: 10px; margin: 5px; border-radius: 6px; border: none; }
        button { background: #2563eb; color: white; cursor: pointer; }
        .match { background: #1e293b; margin: 8px 0; padding: 12px; border-radius: 8px; cursor: pointer; }
        .match:hover { background: #334155; }
        #result { background: #1e293b; padding: 15px; border-radius: 8px; margin-top: 15px; white-space: pre-wrap; line-height: 1.6; }
        .best { color: #4ade80; font-weight: bold; }
        .strong { color: #fbbf24; font-weight: bold; }
    </style>
</head>
<body>
    <h1>İddaa Gol Tahmin</h1>
    <div style="text-align:center">
        <input type="date" id="date">
        <button onclick="loadMatches()">Maçları Getir</button>
    </div>
    <div style="text-align:center">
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
    const d = await res.json();
    if (!d.total) {
        document.getElementById('result').innerHTML = 'Veri alınamadı';
        return;
    }
    let txt = `<b>${home} vs ${away}</b> (${lig})\\n`;
    txt += `Güven: %${d.conf}  |  Kaynak: ${d.note}  |  ${d.is_big ? 'Büyük Lig' : 'Küçük Lig'}\\n`;
    txt += `Hava: ${d.weather}\\n`;
    txt += `xG Trend: Ev ${d.trend_xg_h}  |  Dep ${d.trend_xg_a}\\n`;
    txt += `Gol Trend: Ev ${d.trend_goal_h}  |  Dep ${d.trend_goal_a}\\n`;
    txt += `Beklenen: Toplam ${d.total}  |  Ev ${d.lh}  |  Dep ${d.la}\\n\\n`;
    txt += `=== BTTS ===\\n  Karşılıklı Gol: %${d.btts}\\n\\n`;
    txt += `=== Over/Under ===\\n`;
    txt += `  1.5 Üst: %${d.o15}\\n`;
    txt += `  2.5 Üst: %${d.o25}\\n`;
    txt += `  3.5 Üst: %${d.o35}\\n\\n`;
    txt += `=== Toplam Gol ===\\n`;
    for (let r in d.ranges) {
        txt += `  ${r}: %${d.ranges[r]}\\n`;
    }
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
        time.sleep(0.03)
    return jsonify(result)

@app.route('/analyze')
def analyze():
    home = int(request.args.get('home'))
    away = int(request.args.get('away'))
    league = int(request.args.get('league'))
    date = request.args.get('date')
    res = calculate_lambdas(home, away, league, date)
    if not res:
        return jsonify({"error": True})
    return jsonify(res)

if __name__ == '__main__':
    port = int(os.environ.get("PORT", 5000))
    app.run(host='0.0.0.0', port=port)
