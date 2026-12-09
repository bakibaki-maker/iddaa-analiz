import streamlit as st
import requests
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import json
import os
from sklearn.ensemble import RandomForestClassifier
import warnings
warnings.filterwarnings("ignore")

st.set_page_config(page_title="İddaa Analiz", layout="wide")

API_KEY = st.secrets["API_KEY"]
BASE = "https://v3.football.api-sports.io"
HEADERS = {"x-rapidapi-key": API_KEY}

# Öğrenme dosyası
OGRENME_DOSYA = "ogrenme.json"
if os.path.exists(OGRENME_DOSYA):
    with open(OGRENME_DOSYA, "r", encoding="utf-8") as f:
        ogrenme = json.load(f)
else:
    ogrenme = {"maclar": [], "basari": {}}

def api_get(endpoint, params=None):
    try:
        r = requests.get(f"{BASE}/{endpoint}", headers=HEADERS, params=params, timeout=15)
        return r.json()
    except:
        return {}

@st.cache_data(ttl=3600)
def takim_istatistik(tid, home=None, last=8):
    params = {"team": tid, "last": last}
    if home is True:
        params["venue"] = "home"
    elif home is False:
        params["venue"] = "away"
    data = api_get("fixtures", params)
    if not data.get("response"):
        return 1.2, 1.0, 12, 4.5, 5.2, 1.3, 50
    gf = ga = shots = shots_on = corners = xg = poss = 0
    n = 0
    for m in data["response"]:
        stats = api_get("fixtures/statistics", {"fixture": m["fixture"]["id"]})
        if not stats.get("response"):
            continue
        for s in stats["response"]:
            if s["team"]["id"] == tid:
                for item in s["statistics"]:
                    if item["type"] == "Total Shots":
                        shots += item["value"] or 0
                    elif item["type"] == "Shots on Goal":
                        shots_on += item["value"] or 0
                    elif item["type"] == "Corner Kicks":
                        corners += item["value"] or 0
                    elif item["type"] == "Ball Possession":
                        poss += int(str(item["value"]).replace("%","")) if item["value"] else 50
                    elif item["type"] == "expected_goals":
                        xg += float(item["value"] or 0)
        n += 1
        if m["teams"]["home"]["id"] == tid:
            gf += m["goals"]["home"] or 0
            ga += m["goals"]["away"] or 0
        else:
            gf += m["goals"]["away"] or 0
            ga += m["goals"]["home"] or 0
    if n == 0:
        return 1.2, 1.0, 12, 4.5, 5.2, 1.3, 50
    return gf/n, ga/n, shots/n, shots_on/n, corners/n, xg/n, poss/n

def mc(lh, la, n=800):
    h = np.random.poisson(lh, n)
    a = np.random.poisson(la, n)
    return {
        "1": np.mean(h > a),
        "X": np.mean(h == a),
        "2": np.mean(h < a),
        "2.5Ü": np.mean(h+a > 2.5),
        "2.5A": np.mean(h+a < 2.5),
        "3.5Ü": np.mean(h+a > 3.5),
        "3.5A": np.mean(h+a < 3.5),
        "KGVar": np.mean((h>0)&(a>0)),
        "KGYok": np.mean((h==0)|(a==0)),
        "İY1.5Ü": np.mean((h+a)*0.45 > 1.5),
        "İY1.5A": np.mean((h+a)*0.45 < 1.5),
    }

def analiz(hid, aid):
    hgf, hga, h_sh, h_so, h_c, h_xg, h_poss = takim_istatistik(hid, home=True)
    agf, aga, a_sh, a_so, a_c, a_xg, a_poss = takim_istatistik(aid, home=False)
    carpan = 1.0
    lh = (hgf*0.45 + h_xg*0.35 + aga*0.20) * 1.02 * carpan
    la = (agf*0.45 + a_xg*0.35 + hga*0.20) * carpan
    m = mc(lh, la)
    return m, lh, la, h_sh, a_sh, h_c, a_c

# Arayüz
st.title("İddaa Analiz Programı")

col1, col2 = st.columns(2)
with col1:
    tarih = st.date_input("Tarih", datetime.now())
with col2:
    if st.button("Bülteni Çek"):
        data = api_get("fixtures", {"date": str(tarih)})
        st.session_state.maclar = data.get("response", [])

if "maclar" in st.session_state:
    maclar = st.session_state.maclar
    secilen = st.multiselect(
        "Maç Seç",
        options=[f"{m['teams']['home']['name']} - {m['teams']['away']['name']}" for m in maclar],
        format_func=lambda x: x
    )
    if st.button("Seçilenleri Analiz Et") and secilen:
        for isim in secilen:
            m = next(x for x in maclar if f"{x['teams']['home']['name']} - {x['teams']['away']['name']}" == isim)
            hid = m["teams"]["home"]["id"]
            aid = m["teams"]["away"]["id"]
            sonuc, lh, la, hsh, ash, hc, ac = analiz(hid, aid)
            st.subheader(isim)
            cols = st.columns(4)
            cols[0].metric("1", f"%{sonuc['1']*100:.1f}")
            cols[1].metric("X", f"%{sonuc['X']*100:.1f}")
            cols[2].metric("2", f"%{sonuc['2']*100:.1f}")
            st.write(f"**2.5 Üst:** %{sonuc['2.5Ü']*100:.1f} | **Alt:** %{sonuc['2.5A']*100:.1f}")
            st.write(f"**3.5 Üst:** %{sonuc['3.5Ü']*100:.1f} | **Alt:** %{sonuc['3.5A']*100:.1f}")
            st.write(f"**KG Var:** %{sonuc['KGVar']*100:.1f} | **Yok:** %{sonuc['KGYok']*100:.1f}")
            st.write(f"**Şut:** Ev {hsh:.1f} | Dep {ash:.1f}")
            st.write(f"**Korner:** Ev {hc:.1f} | Dep {ac:.1f}")
            st.divider()
