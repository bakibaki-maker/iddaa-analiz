import streamlit as st
import requests
import numpy as np
from scipy.stats import nbinom
import json
import os
from datetime import datetime, timedelta
from sklearn.isotonic import IsotonicRegression
from openai import OpenAI

st.set_page_config(page_title="Gol Korner Şut Tahmin", layout="wide")

API_KEY = st.sidebar.text_input("API-Football Anahtarı", type="password", value="0ce8840e3b9c779226758a10c994d549")
XAI_KEY = "xai-ME9fmlBLshfnlqnhUN3pMIehDRmzX8ck3Yf7eavKRvgkWPWRvpRJP6nFhGweLlxIH7EhSUrHcNivvKLq"

if not API_KEY:
    st.stop()

HEADERS = {"x-apisports-key": API_KEY}
BASE = "https://v3.football.api-sports.io"
OGRENME = "ogrenme.json"
SECILEN = "secilen.json"
KALIBRASYON = "kalibrasyon.json"

client = OpenAI(api_key=XAI_KEY, base_url="https://api.x.ai/v1")

if "son_analiz" not in st.session_state:
    st.session_state.son_analiz = None
if "toplu_sonuclar" not in st.session_state:
    st.session_state.toplu_sonuclar = None

LIG_ISIMLERI = {
    "Süper Lig": "Türkiye Süper Lig",
    "Super Lig": "Türkiye Süper Lig",
    "1. Lig": "Türkiye 1. Lig",
    "2. Lig": "Türkiye 2. Lig",
    "3. Lig": "Türkiye 3. Lig",
    "Premier League": "İngiltere Premier Lig",
    "Championship": "İngiltere Championship",
    "La Liga": "İspanya La Liga",
    "Segunda División": "İspanya 2. Lig",
    "Bundesliga": "Almanya Bundesliga",
    "2. Bundesliga": "Almanya 2. Bundesliga",
    "Serie A": "İtalya Serie A",
    "Serie B": "İtalya Serie B",
    "Ligue 1": "Fransa Ligue 1",
    "Ligue 2": "Fransa Ligue 2",
    "Eredivisie": "Hollanda Eredivisie",
    "Eerste Divisie": "Hollanda 2. Lig",
    "Primeira Liga": "Portekiz Primeira Liga",
    "Liga Portugal": "Portekiz Primeira Liga",
    "Jupiler Pro League": "Belçika Pro Lig",
    "Pro League": "Belçika Pro Lig",
    "UEFA Champions League": "UEFA Şampiyonlar Ligi",
    "UEFA Europa League": "UEFA Avrupa Ligi",
    "UEFA Europa Conference League": "UEFA Konferans Ligi",
    "Champions League": "UEFA Şampiyonlar Ligi",
    "Europa League": "UEFA Avrupa Ligi",
    "Conference League": "UEFA Konferans Ligi",
}

def lig_adi_duzelt(orijinal):
    return LIG_ISIMLERI.get(orijinal, orijinal)

@st.cache_data(ttl=300)
def api(endpoint, params=None):
    try:
        r = requests.get(f"{BASE}/{endpoint}", headers=HEADERS, params=params or {}, timeout=20)
        if r.status_code != 200:
            return []
        return r.json().get("response", [])
    except:
        return []

def yukle(dosya, v):
    if os.path.exists(dosya):
        try:
            with open(dosya, encoding="utf-8") as f:
                return json.load(f)
        except:
            pass
    return v

def kaydet(dosya, veri):
    with open(dosya, "w", encoding="utf-8") as f:
        json.dump(veri, f, ensure_ascii=False, indent=2)

def ogrenme_carpan(oyun="genel"):
    o = yukle(OGRENME, {})
    veri = o.get(oyun, {"dogru":0, "toplam":0})
    if veri.get("toplam", 0) < 8:
        return 1.0
    b = veri["dogru"] / veri["toplam"]
    if b >= 0.60:
        return 1.04
    if b <= 0.40:
        return 0.96
    return 1.0

def ogrenme_kaydet(oyun, dogru):
    o = yukle(OGRENME, {})
    if oyun not in o:
        o[oyun] = {"dogru": 0, "toplam": 0}
    o[oyun]["toplam"] += 1
    if dogru:
        o[oyun]["dogru"] += 1
    kaydet(OGRENME, o)

def secilen_kaydet(fid, hid, aid, lid, tahmin):
    s = yukle(SECILEN, {})
    s[str(fid)] = {"hid": hid, "aid": aid, "lid": lid, "tahmin": tahmin, "tarih": datetime.now().isoformat()}
    kaydet(SECILEN, s)

def nb_over(mu, r, line, n=5000):
    if mu <= 0:
        return 0.0
    p = r / (r + mu)
    samples = nbinom.rvs(r, p, size=n)
    return round(np.mean(samples > line) * 100, 1)

def dixon_coles_tau(h, a, rho=0.08):
    if h == 0 and a == 0:
        return 1 - h * a * rho
    if h == 0 and a == 1:
        return 1 + h * rho
    if h == 1 and a == 0:
        return 1 + a * rho
    if h == 1 and a == 1:
        return 1 - rho
    return 1.0

def takim_veri(team_id, league_id, home=None):
    params = {"team": team_id, "last": 15, "league": league_id}
    maclar = api("fixtures", params)
    gol = yedik = n = sut = isabet = kor = kor_yedik = iy_gol = iy_sut = iy_kor = xg = kart = 0
    ikinci_gol = ikinci_sut = ikinci_kor = 0
    son5_gol = son5_n = 0
    veri_var = False
    veri_sayisi = 0
    xg_var = kor_var = sut_var = False
    for i, m in enumerate(maclar):
        if m["fixture"]["status"]["short"] != "FT":
            continue
        if m["league"]["id"] != league_id:
            continue
        ev = m["teams"]["home"]["id"] == team_id
        if home is not None and ev != home:
            continue
        g = m["goals"]
        gol_ekle = (g.get("home") or 0) if ev else (g.get("away") or 0)
        yedik_ekle = (g.get("away") or 0) if ev else (g.get("home") or 0)
        agirlik = 2.6 if i < 5 else 1.0
        gol += gol_ekle * agirlik
        yedik += yedik_ekle * agirlik
        n += agirlik
        if i < 5:
            son5_gol += gol_ekle
            son5_n += 1
        stats = api("fixtures/statistics", {"fixture": m["fixture"]["id"]})
        if stats:
            veri_var = True
            veri_sayisi += 1
        for s in stats:
            if s["team"]["id"] != team_id:
                continue
            for stt in s.get("statistics", []):
                t = stt.get("type","")
                v = stt.get("value")
                if not v:
                    continue
                try:
                    val = float(str(v).replace("%",""))
                except:
                    continue
                if "Total Shots" in t:
                    sut += val * agirlik
                    sut_var = True
                elif "Shots on Goal" in t or "Shots on Target" in t:
                    isabet += val * agirlik
                elif "Corner" in t:
                    kor += val * agirlik
                    kor_var = True
                elif "expected_goals" in t.lower() or "xg" in t.lower():
                    xg += val * agirlik
                    xg_var = True
                elif "Goals" in t and "1st" in t:
                    iy_gol += val * agirlik
                elif "Shots" in t and "1st" in t:
                    iy_sut += val * agirlik
                elif "Corner" in t and "1st" in t:
                    iy_kor += val * agirlik
                elif "Goals" in t and "2nd" in t:
                    ikinci_gol += val * agirlik
                elif "Shots" in t and "2nd" in t:
                    ikinci_sut += val * agirlik
                elif "Corner" in t and "2nd" in t:
                    ikinci_kor += val * agirlik
                elif "Yellow Cards" in t or "Yellow Card" in t:
                    kart += val * agirlik
        for s in stats:
            if s["team"]["id"] == team_id:
                continue
            for stt in s.get("statistics", []):
                t = stt.get("type","")
                v = stt.get("value")
                if not v:
                    continue
                try:
                    val = float(str(v).replace("%",""))
                except:
                    continue
                if "Corner" in t:
                    kor_yedik += val * agirlik
    if n < 3 or not veri_var:
        return {"gol": 1.4 if home else 1.1, "yedik": 1.2 if home else 1.4, "sut": 13.5 if home else 11, "isabet": 4.8 if home else 4.1, "kor": 5.5 if home else 4.6, "kor_yedik": 5.0 if home else 5.4, "iy_gol": None, "iy_sut": None, "iy_kor": None, "ikinci_gol": None, "ikinci_sut": None, "ikinci_kor": None, "xg": 1.4 if home else 1.1, "kart": 1.8 if home else 1.6, "uyari": True, "guven": 40, "veri_sayisi": 0, "son5": 1.3, "xg_var": False, "kor_var": False, "sut_var": False}
    gol_ort = min(gol / n, 2.6)
    return {
        "gol": gol_ort, "yedik": min(yedik / n, 2.4),
        "sut": min(sut / n, 18) if sut else 13.5,
        "isabet": min(isabet / n, 7) if isabet else 4.5,
        "kor": min(kor / n, 8) if kor else 5.2,
        "kor_yedik": min(kor_yedik / n, 8) if kor_yedik else 5.2,
        "iy_gol": min(iy_gol / n, 1.2) if iy_gol else None,
        "iy_sut": min(iy_sut / n, 9) if iy_sut else None,
        "iy_kor": min(iy_kor / n, 4.5) if iy_kor else None,
        "ikinci_gol": min(ikinci_gol / n, 1.4) if ikinci_gol else None,
        "ikinci_sut": min(ikinci_sut / n, 10) if ikinci_sut else None,
        "ikinci_kor": min(ikinci_kor / n, 5) if ikinci_kor else None,
        "xg": min(xg / n, 2.5) if xg > 0 else gol_ort * 0.9,
        "kart": min(kart / n, 3.5) if kart else 1.8,
        "uyari": not veri_var,
        "guven": min(95, 45 + int(veri_sayisi * 4) + int(n * 2)),
        "veri_sayisi": veri_sayisi,
        "son5": round(son5_gol / son5_n, 2) if son5_n > 0 else gol_ort,
        "xg_var": xg_var, "kor_var": kor_var, "sut_var": sut_var
    }

def lig_ortalama(league_id):
    maclar = api("fixtures", {"league": league_id, "season": 2025, "last": 50})
    toplam_gol = toplam_kor = toplam_kart = n = 0
    for m in maclar:
        if m["fixture"]["status"]["short"] != "FT":
            continue
        g = m["goals"]
        toplam_gol += (g.get("home") or 0) + (g.get("away") or 0)
        n += 1
        stats = api("fixtures/statistics", {"fixture": m["fixture"]["id"]})
        for s in stats:
            for stt in s.get("statistics", []):
                t = stt.get("type","")
                v = stt.get("value")
                if not v: continue
                try: val = float(str(v).replace("%",""))
                except: continue
                if "Corner" in t: toplam_kor += val
                elif "Yellow" in t: toplam_kart += val
    if n < 10:
        return {"gol": 2.65, "kor": 10.4, "kart": 3.9}
    return {"gol": round(toplam_gol / n, 2), "kor": round(toplam_kor / n, 2) if toplam_kor else 10.4, "kart": round(toplam_kart / n, 2) if toplam_kart else 3.9}

def h2h_veri(hid, aid):
    maclar = api("fixtures/headtohead", {"h2h": f"{hid}-{aid}", "last": 10})
    if len(maclar) < 1: return None
    ev_gol = dep_gol = ev_kor = dep_kor = ev_sut = dep_sut = n = 0
    for m in maclar:
        if m["fixture"]["status"]["short"] != "FT": continue
        g = m["goals"]
        if m["teams"]["home"]["id"] == hid:
            ev_gol += g.get("home") or 0
            dep_gol += g.get("away") or 0
        else:
            ev_gol += g.get("away") or 0
            dep_gol += g.get("home") or 0
        n += 1
        stats = api("fixtures/statistics", {"fixture": m["fixture"]["id"]})
        for s in stats:
            for stt in s.get("statistics", []):
                t = stt.get("type","")
                v = stt.get("value")
                if not v: continue
                try: val = float(str(v).replace("%",""))
                except: continue
                if "Corner" in t:
                    if s["team"]["id"] == hid: ev_kor += val
                    else: dep_kor += val
                elif "Total Shots" in t:
                    if s["team"]["id"] == hid: ev_sut += val
                    else: dep_sut += val
    if n < 1: return None
    return {"ev_gol": min(ev_gol / n, 2.5), "dep_gol": min(dep_gol / n, 2.3),
            "ev_kor": min(ev_kor / n, 7.5) if ev_kor else None,
            "dep_kor": min(dep_kor / n, 6.5) if dep_kor else None,
            "ev_sut": min(ev_sut / n, 16) if ev_sut else None,
            "dep_sut": min(dep_sut / n, 14) if dep_sut else None, "n": n}

def simule(lh, la, ev_sut, dep_sut, ev_is, dep_is, ev_kor, dep_kor, ev_iy_gol, dep_iy_gol, ev_iy_sut, dep_iy_sut, ev_iy_kor, dep_iy_kor, ev_kart, dep_kart, ev_ikinci_gol, dep_ikinci_gol, ev_ikinci_sut, dep_ikinci_sut, ev_ikinci_kor, dep_ikinci_kor, tempo=1.0, rho=0.08, n=3000):
    lh = max(min(lh * tempo, 2.6), 0.5)
    la = max(min(la * tempo, 2.4), 0.4)
    h = np.random.poisson(lh, n)
    a = np.random.poisson(la, n)
    for i in range(n):
        tau = dixon_coles_tau(h[i], a[i], rho)
        if np.random.random() > tau:
            h[i] = np.random.poisson(lh)
            a[i] = np.random.poisson(la)
    iy_h = np.random.poisson(max(ev_iy_gol * tempo, 0.3), n)
    iy_a = np.random.poisson(max(dep_iy_gol * tempo, 0.25), n)
    ikinci_h = np.random.poisson(max(ev_ikinci_gol * tempo, 0.4), n)
    ikinci_a = np.random.poisson(max(dep_ikinci_gol * tempo, 0.35), n)
    toplam = h + a
    iy_toplam = iy_h + iy_a
    toplam_sut = max((ev_sut + dep_sut) * tempo, 1)
    iy_sut = max((ev_iy_sut + dep_iy_sut) * tempo, 1)
    ikinci_sut = max((ev_ikinci_sut + dep_ikinci_sut) * tempo, 1)
    toplam_is = max((ev_is + dep_is) * tempo, 1)
    toplam_kor = max((ev_kor + dep_kor) * tempo, 1)
    iy_kor = max((ev_iy_kor + dep_iy_kor) * tempo, 1)
    ikinci_kor = max((ev_ikinci_kor + dep_ikinci_kor) * tempo, 1)
    toplam_kart = max((ev_kart + dep_kart) * tempo, 0.5)
    r_kor = 4.5
    r_sut = 6.0
    return {
        "0.5Ü": round(np.mean(toplam > 0)*100,1), "0.5A": round(np.mean(toplam < 1)*100,1),
        "1.5Ü": round(np.mean(toplam > 1)*100,1), "1.5A": round(np.mean(toplam < 2)*100,1),
        "2.5Ü": round(np.mean(toplam > 2)*100,1), "2.5A": round(np.mean(toplam < 3)*100,1),
        "3.5Ü": round(np.mean(toplam > 3)*100,1), "3.5A": round(np.mean(toplam < 4)*100,1),
        "4.5Ü": round(np.mean(toplam > 4)*100,1), "4.5A": round(np.mean(toplam < 5)*100,1),
        "KG": round(np.mean((h>0)&(a>0))*100,1), "KG Yok": round(np.mean((h==0)|(a==0))*100,1),
        "2.5A_KG": round(np.mean((toplam < 3) & (h>0) & (a>0))*100,1),
        "2.5Ü_KG": round(np.mean((toplam > 2) & (h>0) & (a>0))*100,1),
        "2.5A_KGYok": round(np.mean((toplam < 3) & ((h==0)|(a==0)))*100,1),
        "2.5Ü_KGYok": round(np.mean((toplam > 2) & ((h==0)|(a==0)))*100,1),
        "İY0.5Ü": round(np.mean(iy_toplam > 0)*100,1), "İY0.5A": round(np.mean(iy_toplam < 1)*100,1),
        "İY1.5Ü": round(np.mean(iy_toplam > 1)*100,1), "İY1.5A": round(np.mean(iy_toplam < 2)*100,1),
        "İY2.5Ü": round(np.mean(iy_toplam > 2)*100,1), "İY2.5A": round(np.mean(iy_toplam < 3)*100,1),
        "İYKG": round(np.mean((iy_h>0)&(iy_a>0))*100,1), "İYKG Yok": round(np.mean((iy_h==0)|(iy_a==0))*100,1),
        "ev0.5Ü": round(np.mean(h > 0)*100,1), "ev0.5A": round(np.mean(h < 1)*100,1),
        "ev1.5Ü": round(np.mean(h > 1)*100,1), "ev1.5A": round(np.mean(h < 2)*100,1),
        "ev2.5Ü": round(np.mean(h > 2)*100,1), "ev2.5A": round(np.mean(h < 3)*100,1),
        "dep0.5Ü": round(np.mean(a > 0)*100,1), "dep0.5A": round(np.mean(a < 1)*100,1),
        "dep1.5Ü": round(np.mean(a > 1)*100,1), "dep1.5A": round(np.mean(a < 2)*100,1),
        "dep2.5Ü": round(np.mean(a > 2)*100,1), "dep2.5A": round(np.mean(a < 3)*100,1),
        "evİY0.5Ü": round(np.mean(iy_h > 0)*100,1), "evİY0.5A": round(np.mean(iy_h < 1)*100,1),
        "depİY0.5Ü": round(np.mean(iy_a > 0)*100,1), "depİY0.5A": round(np.mean(iy_a < 1)*100,1),
        "İY_2Y_KG_EE": round(np.mean((iy_h>0)&(iy_a>0)&(ikinci_h>0)&(ikinci_a>0))*100,1),
        "İY_2Y_KG_EH": round(np.mean((iy_h>0)&(iy_a>0)&((ikinci_h==0)|(ikinci_a==0)))*100,1),
        "İY_2Y_KG_HE": round(np.mean(((iy_h==0)|(iy_a==0))&(ikinci_h>0)&(ikinci_a>0))*100,1),
        "İY_2Y_KG_HH": round(np.mean(((iy_h==0)|(iy_a==0))&((ikinci_h==0)|(ikinci_a==0)))*100,1),
        "aralık_0_1": round(np.mean(toplam <= 1)*100,1),
        "aralık_2_3": round(np.mean((toplam >= 2) & (toplam <= 3))*100,1),
        "aralık_4_5": round(np.mean((toplam >= 4) & (toplam <= 5))*100,1),
        "aralık_6+": round(np.mean(toplam >= 6)*100,1),
        "kor7.5Ü": nb_over(toplam_kor, r_kor, 7.5), "kor7.5A": round(100 - nb_over(toplam_kor, r_kor, 7.5),1),
        "kor8.5Ü": nb_over(toplam_kor, r_kor, 8.5), "kor8.5A": round(100 - nb_over(toplam_kor, r_kor, 8.5),1),
        "kor9.5Ü": nb_over(toplam_kor, r_kor, 9.5), "kor9.5A": round(100 - nb_over(toplam_kor, r_kor, 9.5),1),
        "kor10.5Ü": nb_over(toplam_kor, r_kor, 10.5), "kor10.5A": round(100 - nb_over(toplam_kor, r_kor, 10.5),1),
        "kor11.5Ü": nb_over(toplam_kor, r_kor, 11.5), "kor11.5A": round(100 - nb_over(toplam_kor, r_kor, 11.5),1),
        "İYkor3.5Ü": nb_over(iy_kor, r_kor, 3.5), "İYkor3.5A": round(100 - nb_over(iy_kor, r_kor, 3.5),1),
        "İYkor4.5Ü": nb_over(iy_kor, r_kor, 4.5), "İYkor4.5A": round(100 - nb_over(iy_kor, r_kor, 4.5),1),
        "İYkor5.5Ü": nb_over(iy_kor, r_kor, 5.5), "İYkor5.5A": round(100 - nb_over(iy_kor, r_kor, 5.5),1),
        "2Ykor4.5Ü": nb_over(ikinci_kor, r_kor, 4.5), "2Ykor4.5A": round(100 - nb_over(ikinci_kor, r_kor, 4.5),1),
        "2Ykor5.5Ü": nb_over(ikinci_kor, r_kor, 5.5), "2Ykor5.5A": round(100 - nb_over(ikinci_kor, r_kor, 5.5),1),
        "kor_aralık_0_8": round(100 - nb_over(toplam_kor, r_kor, 8),1),
        "kor_aralık_9_11": round(nb_over(toplam_kor, r_kor, 8) - nb_over(toplam_kor, r_kor, 11),1),
        "kor_aralık_12+": nb_over(toplam_kor, r_kor, 11.5),
        "ev_kor5.5Ü": nb_over(ev_kor, r_kor, 5.5), "ev_kor5.5A": round(100 - nb_over(ev_kor, r_kor, 5.5),1),
        "dep_kor4.5Ü": nb_over(dep_kor, r_kor, 4.5), "dep_kor4.5A": round(100 - nb_over(dep_kor, r_kor, 4.5),1),
        "sut15Ü": nb_over(toplam_sut, r_sut, 15), "sut15A": round(100 - nb_over(toplam_sut, r_sut, 15),1),
        "sut17Ü": nb_over(toplam_sut, r_sut, 17), "sut17A": round(100 - nb_over(toplam_sut, r_sut, 17),1),
        "sut19Ü": nb_over(toplam_sut, r_sut, 19), "sut19A": round(100 - nb_over(toplam_sut, r_sut, 19),1),
        "sut21Ü": nb_over(toplam_sut, r_sut, 21), "sut21A": round(100 - nb_over(toplam_sut, r_sut, 21),1),
        "İYsut7Ü": nb_over(iy_sut, r_sut, 7), "İYsut7A": round(100 - nb_over(iy_sut, r_sut, 7),1),
        "İYsut9Ü": nb_over(iy_sut, r_sut, 9), "İYsut9A": round(100 - nb_over(iy_sut, r_sut, 9),1),
        "2Ysut8Ü": nb_over(ikinci_sut, r_sut, 8), "2Ysut8A": round(100 - nb_over(ikinci_sut, r_sut, 8),1),
        "2Ysut10Ü": nb_over(ikinci_sut, r_sut, 10), "2Ysut10A": round(100 - nb_over(ikinci_sut, r_sut, 10),1),
        "is5Ü": round(np.mean(np.random.binomial(int(toplam_sut), 0.35, n) > 5)*100,1),
        "is5A": round(100 - np.mean(np.random.binomial(int(toplam_sut), 0.35, n) > 5)*100,1),
        "is7Ü": round(np.mean(np.random.binomial(int(toplam_sut), 0.35, n) > 7)*100,1),
        "is7A": round(100 - np.mean(np.random.binomial(int(toplam_sut), 0.35, n) > 7)*100,1),
        "is9Ü": round(np.mean(np.random.binomial(int(toplam_sut), 0.35, n) > 9)*100,1),
        "is9A": round(100 - np.mean(np.random.binomial(int(toplam_sut), 0.35, n) > 9)*100,1),
        "kart3.5Ü": round(np.mean(np.random.poisson(toplam_kart, n) > 3)*100,1),
        "kart3.5A": round(np.mean(np.random.poisson(toplam_kart, n) < 4)*100,1),
        "kart4.5Ü": round(np.mean(np.random.poisson(toplam_kart, n) > 4)*100,1),
        "kart4.5A": round(np.mean(np.random.poisson(toplam_kart, n) < 5)*100,1),
        "kart5.5Ü": round(np.mean(np.random.poisson(toplam_kart, n) > 5)*100,1),
        "kart5.5A": round(np.mean(np.random.poisson(toplam_kart, n) < 6)*100,1),
        "ev_sut": round(ev_sut,1), "dep_sut": round(dep_sut,1), "toplam_sut": round(toplam_sut,1),
        "ev_is": round(ev_is,1), "dep_is": round(dep_is,1), "toplam_is": round(toplam_is,1),
        "ev_kor": round(ev_kor,1), "dep_kor": round(dep_kor,1), "toplam_kor": round(toplam_kor,1),
        "ev_gol": round(lh,2), "dep_gol": round(la,2), "toplam_gol": round(lh+la,2),
        "toplam_kart": round(toplam_kart,1)
    }

def kalibre_et(olasilik_yuzde, pazar):
    kal = yukle(KALIBRASYON, {})
    if pazar not in kal or len(kal[pazar]) < 10:
        return olasilik_yuzde
    x = np.array([p[0] for p in kal[pazar]])
    y = np.array([p[1] for p in kal[pazar]])
    ir = IsotonicRegression(out_of_bounds="clip")
    ir.fit(x, y)
    return round(ir.predict([olasilik_yuzde / 100])[0] * 100, 1)

def tamamla_ust_alt(r):
    ciftler = [
        ("2.5Ü", "2.5A"), ("3.5Ü", "3.5A"), ("İY1.5Ü", "İY1.5A"),
        ("kor9.5Ü", "kor9.5A"), ("sut19Ü", "sut19A"), ("kart4.5Ü", "kart4.5A"),
        ("KG", "KG Yok")
    ]
    for u, a in ciftler:
        if u in r and a in r:
            toplam = r[u] + r[a]
            if toplam > 0:
                r[u] = round(r[u] / toplam * 100, 1)
                r[a] = round(r[a] / toplam * 100, 1)
    return r

def analiz(hid, aid, league_id, fid=None):
    c_gol = ogrenme_carpan("gol")
    c_kor = ogrenme_carpan("korner")
    c_sut = ogrenme_carpan("sut")
    c_kart = ogrenme_carpan("kart")
    ev = takim_veri(hid, league_id, True)
    dep = takim_veri(aid, league_id, False)
    guven = min(ev.get("guven", 60), dep.get("guven", 60))
    detay = []
    if ev.get("xg_var") and dep.get("xg_var"):
        guven = min(guven + 10, 96)
        detay.append("xG var")
    else:
        detay.append("xG yok")
    if ev.get("kor_var") and dep.get("kor_var"):
        guven = min(guven + 6, 96)
        detay.append("Korner var")
    else:
        detay.append("Korner yok")
    if ev.get("sut_var") and dep.get("sut_var"):
        guven = min(guven + 5, 96)
        detay.append("Şut var")
    else:
        detay.append("Şut yok")
    if ev.get("veri_sayisi", 0) >= 8 and dep.get("veri_sayisi", 0) >= 8:
        guven = min(guven + 4, 96)
        detay.append("Veri yeterli")
    else:
        detay.append("Veri az")
    lig = lig_ortalama(league_id)
    uyari = ev.get("uyari", False) or dep.get("uyari", False)
    xg_faktor = (ev["xg"] + dep["xg"]) / 2
    son5_faktor_ev = ev.get("son5", ev["gol"]) / max(ev["gol"], 0.1)
    son5_faktor_dep = dep.get("son5", dep["gol"]) / max(dep["gol"], 0.1)
    tempo = np.random.normal(1.0, 0.08)
    rho = 0.08
    lh = ((ev["gol"]*0.35 + ev["xg"]*0.30 + dep["yedik"]*0.16) * 1.12 * min(son5_faktor_ev, 1.45)) * c_gol
    la = ((dep["gol"]*0.35 + dep["xg"]*0.30 + ev["yedik"]*0.16) * min(son5_faktor_dep, 1.45)) * c_gol
    lh = lh * (lig["gol"] / 2.65)
    la = la * (lig["gol"] / 2.65)
    h2h = h2h_veri(hid, aid)
    h2h_agirlik = min(0.32, h2h["n"] * 0.08) if h2h else 0
    if h2h and h2h_agirlik > 0:
        lh = lh * (1 - h2h_agirlik) + h2h["ev_gol"] * h2h_agirlik
        la = la * (1 - h2h_agirlik) + h2h["dep_gol"] * h2h_agirlik
    lh = max(min(lh, 2.5), 0.6)
    la = max(min(la, 2.3), 0.5)
    ev_kor = (ev["kor"] * 0.52 + dep["kor_yedik"] * 0.38 + xg_faktor * 0.16) * c_kor * (lig["kor"] / 10.4)
    dep_kor = (dep["kor"] * 0.52 + ev["kor_yedik"] * 0.38 + xg_faktor * 0.16) * c_kor * (lig["kor"] / 10.4)
    if h2h and h2h.get("ev_kor") and h2h.get("dep_kor") and h2h_agirlik > 0:
        ev_kor = ev_kor * (1 - h2h_agirlik*0.7) + h2h["ev_kor"] * (h2h_agirlik*0.7)
        dep_kor = dep_kor * (1 - h2h_agirlik*0.7) + h2h["dep_kor"] * (h2h_agirlik*0.7)
    ev_sut = (ev["sut"] * 0.62 + ev["xg"] * 1.9) * c_sut
    dep_sut = (dep["sut"] * 0.62 + dep["xg"] * 1.9) * c_sut
    if h2h and h2h.get("ev_sut") and h2h.get("dep_sut") and h2h_agirlik > 0:
        ev_sut = ev_sut * (1 - h2h_agirlik*0.6) + h2h["ev_sut"] * (h2h_agirlik*0.6)
        dep_sut = dep_sut * (1 - h2h_agirlik*0.6) + h2h["dep_sut"] * (h2h_agirlik*0.6)
    kart_faktor = 1.0
    if lid_check_derbi(league_id):
        kart_faktor = 1.12
    ev_kart = ev["kart"] * c_kart * kart_faktor * (lig["kart"] / 3.9)
    dep_kart = dep["kart"] * c_kart * kart_faktor * (lig["kart"] / 3.9)
    if ev.get("iy_gol") is not None:
        ev_iy_gol = ev["iy_gol"]
    else:
        ev_iy_gol = lh * 0.41
    if dep.get("iy_gol") is not None:
        dep_iy_gol = dep["iy_gol"]
    else:
        dep_iy_gol = la * 0.39
    if ev.get("ikinci_gol") is not None:
        ev_ikinci_gol = ev["ikinci_gol"]
    else:
        ev_ikinci_gol = lh * 0.52
    if dep.get("ikinci_gol") is not None:
        dep_ikinci_gol = dep["ikinci_gol"]
    else:
        dep_ikinci_gol = la * 0.50
    if ev.get("iy_sut") is not None:
        ev_iy_sut = ev["iy_sut"]
    else:
        ev_iy_sut = ev_sut * 0.43
    if dep.get("iy_sut") is not None:
        dep_iy_sut = dep["iy_sut"]
    else:
        dep_iy_sut = dep_sut * 0.41
    if ev.get("ikinci_sut") is not None:
        ev_ikinci_sut = ev["ikinci_sut"]
    else:
        ev_ikinci_sut = ev_sut * 0.48
    if dep.get("ikinci_sut") is not None:
        dep_ikinci_sut = dep["ikinci_sut"]
    else:
        dep_ikinci_sut = dep_sut * 0.46
    if ev.get("iy_kor") is not None:
        ev_iy_kor = ev["iy_kor"]
    else:
        ev_iy_kor = ev_kor * 0.42
    if dep.get("iy_kor") is not None:
        dep_iy_kor = dep["iy_kor"]
    else:
        dep_iy_kor = dep_kor * 0.40
    if ev.get("ikinci_kor") is not None:
        ev_ikinci_kor = ev["ikinci_kor"]
    else:
        ev_ikinci_kor = ev_kor * 0.50
    if dep.get("ikinci_kor") is not None:
        dep_ikinci_kor = dep["ikinci_kor"]
    else:
        dep_ikinci_kor = dep_kor * 0.48
    sonuc = simule(lh, la, ev_sut, dep_sut, ev["isabet"], dep["isabet"], ev_kor, dep_kor,
                   ev_iy_gol, dep_iy_gol, ev_iy_sut, dep_iy_sut, ev_iy_kor, dep_iy_kor,
                   ev_kart, dep_kart, ev_ikinci_gol, dep_ikinci_gol, ev_ikinci_sut, dep_ikinci_sut, ev_ikinci_kor, dep_ikinci_kor, tempo, rho)
    sonuc["uyari"] = uyari
    sonuc["guven"] = guven
    sonuc["guven_detay"] = " | ".join(detay)
    for k in list(sonuc.keys()):
        if isinstance(sonuc[k], (int, float)) and ("Ü" in k or "A" in k or k in ["KG", "KG Yok"]):
            sonuc[k] = kalibre_et(sonuc[k], k)
    sonuc = tamamla_ust_alt(sonuc)
    return sonuc

def lid_check_derbi(league_id):
    derbi_ligler = [39, 140, 135, 78, 61, 203]
    return league_id in derbi_ligler

def otomatik_guncelle():
    secilen = yukle(SECILEN, {})
    if not secilen:
        return 0
    sayac = 0
    kal = yukle(KALIBRASYON, {})
    for fid, bilgi in list(secilen.items()):
        m = api("fixtures", {"id": int(fid)})
        if not m or m[0]["fixture"]["status"]["short"] != "FT":
            continue
        g = m[0]["goals"]
        if g.get("home") is None:
            continue
        ev_gol = g.get("home") or 0
        dep_gol = g.get("away") or 0
        toplam = ev_gol + dep_gol
        r = bilgi["tahmin"]
        if r.get("2.5Ü", 0) >= 55 and toplam > 2:
            ogrenme_kaydet("gol_2.5", True)
            gercek = 1
        elif r.get("2.5Ü", 0) <= 45 and toplam < 3:
            ogrenme_kaydet("gol_2.5", True)
            gercek = 0
        else:
            ogrenme_kaydet("gol_2.5", False)
            gercek = 1 if toplam > 2 else 0
        if "2.5Ü" not in kal:
            kal["2.5Ü"] = []
        kal["2.5Ü"].append([r.get("2.5Ü", 50)/100, gercek])
        if r.get("3.5Ü", 0) >= 55 and toplam > 3:
            ogrenme_kaydet("gol_3.5", True)
        elif r.get("3.5Ü", 0) <= 45 and toplam < 4:
            ogrenme_kaydet("gol_3.5", True)
        else:
            ogrenme_kaydet("gol_3.5", False)
        if r.get("KG", 0) >= 55 and ev_gol > 0 and dep_gol > 0:
            ogrenme_kaydet("kg", True)
        elif r.get("KG", 0) <= 45 and (ev_gol == 0 or dep_gol == 0):
            ogrenme_kaydet("kg", True)
        else:
            ogrenme_kaydet("kg", False)
        if r.get("İY1.5Ü", 0) >= 55 and (ev_gol + dep_gol) > 1:
            ogrenme_kaydet("iy_1.5", True)
        elif r.get("İY1.5Ü", 0) <= 45:
            ogrenme_kaydet("iy_1.5", True)
        else:
            ogrenme_kaydet("iy_1.5", False)
        if r.get("ev1.5Ü", 0) >= 55 and ev_gol > 1:
            ogrenme_kaydet("ev_1.5", True)
        elif r.get("ev1.5Ü", 0) <= 45 and ev_gol < 2:
            ogrenme_kaydet("ev_1.5", True)
        else:
            ogrenme_kaydet("ev_1.5", False)
        if r.get("dep1.5Ü", 0) >= 55 and dep_gol > 1:
            ogrenme_kaydet("dep_1.5", True)
        elif r.get("dep1.5Ü", 0) <= 45 and dep_gol < 2:
            ogrenme_kaydet("dep_1.5", True)
        else:
            ogrenme_kaydet("dep_1.5", False)
        stats = api("fixtures/statistics", {"fixture": int(fid)})
        if stats:
            toplam_kor = toplam_sut = toplam_kart = 0
            for s in stats:
                for stt in s.get("statistics", []):
                    t = stt.get("type","")
                    v = stt.get("value")
                    if not v: continue
                    try: val = float(str(v).replace("%",""))
                    except: continue
                    if "Corner" in t: toplam_kor += val
                    elif "Total Shots" in t: toplam_sut += val
                    elif "Yellow" in t: toplam_kart += val
            if r.get("kor9.5Ü", 0) >= 55 and toplam_kor > 9:
                ogrenme_kaydet("korner_9.5", True)
            elif r.get("kor9.5Ü", 0) <= 45 and toplam_kor < 10:
                ogrenme_kaydet("korner_9.5", True)
            else:
                ogrenme_kaydet("korner_9.5", False)
            if r.get("sut19Ü", 0) >= 55 and toplam_sut > 19:
                ogrenme_kaydet("sut_19", True)
            elif r.get("sut19Ü", 0) <= 45 and toplam_sut < 20:
                ogrenme_kaydet("sut_19", True)
            else:
                ogrenme_kaydet("sut_19", False)
            if r.get("kart4.5Ü", 0) >= 55 and toplam_kart > 4:
                ogrenme_kaydet("kart_4.5", True)
            elif r.get("kart4.5Ü", 0) <= 45 and toplam_kart < 5:
                ogrenme_kaydet("kart_4.5", True)
            else:
                ogrenme_kaydet("kart_4.5", False)
        del secilen[fid]
        sayac += 1
    kaydet(SECILEN, secilen)
    kaydet(KALIBRASYON, kal)
    return sayac

def basari_goster():
    o = yukle(OGRENME, {})
    st.sidebar.subheader("Detaylı Öğrenme Başarı Oranları")
    oyunlar = ["gol_2.5", "gol_3.5", "kg", "iy_1.5", "ev_1.5", "dep_1.5", "korner_9.5", "sut_19", "kart_4.5"]
    for oyun in oyunlar:
        veri = o.get(oyun, {"dogru":0, "toplam":0})
        if veri["toplam"] > 0:
            oran = round(veri["dogru"] / veri["toplam"] * 100, 1)
            st.sidebar.write(f"{oyun}: %{oran} ({veri['dogru']}/{veri['toplam']})")
        else:
            st.sidebar.write(f"{oyun}: Veri yok")

def en_yuksek_oranlari_sirala(r):
    pazarlar = [
        ("2.5 Üst", r.get("2.5Ü", 0)),
        ("2.5 Alt", r.get("2.5A", 0)),
        ("3.5 Üst", r.get("3.5Ü", 0)),
        ("3.5 Alt", r.get("3.5A", 0)),
        ("KG Var", r.get("KG", 0)),
        ("KG Yok", r.get("KG Yok", 0)),
        ("İY 1.5 Üst", r.get("İY1.5Ü", 0)),
        ("İY 1.5 Alt", r.get("İY1.5A", 0)),
        ("Korner 9.5 Üst", r.get("kor9.5Ü", 0)),
        ("Korner 9.5 Alt", r.get("kor9.5A", 0)),
        ("Şut 19 Üst", r.get("sut19Ü", 0)),
        ("Şut 19 Alt", r.get("sut19A", 0)),
        ("Kart 4.5 Üst", r.get("kart4.5Ü", 0)),
        ("Kart 4.5 Alt", r.get("kart4.5A", 0)),
    ]
    sirali = sorted(pazarlar, key=lambda x: x[1], reverse=True)
    return sirali[:8]

def yorum_uret(r):
    yorumlar = []
    toplam_gol = r.get("toplam_gol", 0)
    if toplam_gol < 2.2:
        yorumlar.append("Toplam gol beklentisi düşük olduğu için Alt pazarları ön plana çıkıyor.")
    elif toplam_gol > 2.8:
        yorumlar.append("Yüksek gol beklentisi Üst pazarlarını destekliyor.")
    if r.get("2.5A", 0) > 60:
        yorumlar.append("2.5 Alt yüksek çıkmasının nedeni: Takımların son maçlardaki gol ortalamalarının ve xG değerlerinin düşük olması.")
    if r.get("KG Yok", 0) > 55:
        yorumlar.append("KG Yok yüksek: Bir takımın savunması güçlü veya rakibin hücum gücü sınırlı.")
    if r.get("kor9.5A", 0) > 60:
        yorumlar.append("Korner Alt: İki takımın da korner ortalaması lig ortalamasının altında.")
    if not yorumlar:
        yorumlar.append("Beklentiler dengeli, yüksek güvenli bir pazar öne çıkmıyor.")
    return " | ".join(yorumlar)

def tahmin_goster(r, ad):
    st.title(ad)
    st.info(f"Güvenilirlik: %{r.get('guven', 70)} ({r.get('guven_detay', '')})")
    if r.get("uyari"):
        st.warning("⚠️ Uyarı: Detaylı istatistik gelmedi, güvenilirlik düşük.")
    
    st.subheader("En Yüksek Olasılıklar")
    sirali = en_yuksek_oranlari_sirala(r)
    for i, (pazar, oran) in enumerate(sirali, 1):
        renk = "red" if oran >= 65 else "orange" if oran >= 55 else "black"
        st.markdown(f"**{i}. {pazar}** — <span style='color:{renk}; font-weight:bold;'>%{oran}</span>", unsafe_allow_html=True)
    
    st.subheader("Neden Bu Şekilde Sonuçlandı?")
    st.write(yorum_uret(r))
    
    col1, col2 = st.columns(2)
    with col1:
        st.subheader("Toplam Gol")
        st.write(f"0.5 Üst %{r['0.5Ü']} Alt %{r['0.5A']}")
        st.write(f"1.5 Üst %{r['1.5Ü']} Alt %{r['1.5A']}")
        st.write(f"2.5 Üst %{r['2.5Ü']} Alt %{r['2.5A']}")
        st.write(f"3.5 Üst %{r['3.5Ü']} Alt %{r['3.5A']}")
        st.write(f"4.5 Üst %{r['4.5Ü']} Alt %{r['4.5A']}")
        st.subheader("2.5 + KG")
        st.write(f"Alt & Var %{r['2.5A_KG']} | Üst & Var %{r['2.5Ü_KG']}")
        st.write(f"Alt & Yok %{r['2.5A_KGYok']} | Üst & Yok %{r['2.5Ü_KGYok']}")
        st.subheader("İlk Yarı Gol")
        st.write(f"0.5 Üst %{r['İY0.5Ü']} Alt %{r['İY0.5A']}")
        st.write(f"1.5 Üst %{r['İY1.5Ü']} Alt %{r['İY1.5A']}")
        st.write(f"2.5 Üst %{r['İY2.5Ü']} Alt %{r['İY2.5A']}")
    with col2:
        st.subheader("Ev Sahibi Gol")
        st.write(f"0.5 Üst %{r['ev0.5Ü']} Alt %{r['ev0.5A']}")
        st.write(f"1.5 Üst %{r['ev1.5Ü']} Alt %{r['ev1.5A']}")
        st.write(f"2.5 Üst %{r['ev2.5Ü']} Alt %{r['ev2.5A']}")
        st.subheader("Deplasman Gol")
        st.write(f"0.5 Üst %{r['dep0.5Ü']} Alt %{r['dep0.5A']}")
        st.write(f"1.5 Üst %{r['dep1.5Ü']} Alt %{r['dep1.5A']}")
        st.write(f"2.5 Üst %{r['dep2.5Ü']} Alt %{r['dep2.5A']}")
        st.subheader("İlk Yarı Takım")
        st.write(f"Ev 0.5 Üst %{r['evİY0.5Ü']} Alt %{r['evİY0.5A']}")
        st.write(f"Dep 0.5 Üst %{r['depİY0.5Ü']} Alt %{r['depİY0.5A']}")
    st.subheader("Karşılıklı Gol")
    st.write(f"Var %{r['KG']} | Yok %{r['KG Yok']}")
    st.write(f"İY Var %{r['İYKG']} | İY Yok %{r['İYKG Yok']}")
    st.subheader("İY / 2Y KG")
    st.write(f"Evet/Evet %{r['İY_2Y_KG_EE']} | Evet/Hayır %{r['İY_2Y_KG_EH']}")
    st.write(f"Hayır/Evet %{r['İY_2Y_KG_HE']} | Hayır/Hayır %{r['İY_2Y_KG_HH']}")
    st.subheader("Gol Aralığı")
    st.write(f"0-1 %{r['aralık_0_1']} | 2-3 %{r['aralık_2_3']} | 4-5 %{r['aralık_4_5']} | 6+ %{r['aralık_6+']}")
    st.subheader("Korner (NB)")
    st.write(f"7.5 Üst %{r['kor7.5Ü']} Alt %{r['kor7.5A']}")
    st.write(f"8.5 Üst %{r['kor8.5Ü']} Alt %{r['kor8.5A']}")
    st.write(f"9.5 Üst %{r['kor9.5Ü']} Alt %{r['kor9.5A']}")
    st.write(f"10.5 Üst %{r['kor10.5Ü']} Alt %{r['kor10.5A']}")
    st.write(f"11.5 Üst %{r['kor11.5Ü']} Alt %{r['kor11.5A']}")
    st.write(f"İY 3.5 Üst %{r['İYkor3.5Ü']} Alt %{r['İYkor3.5A']}")
    st.write(f"İY 4.5 Üst %{r['İYkor4.5Ü']} Alt %{r['İYkor4.5A']}")
    st.write(f"İY 5.5 Üst %{r['İYkor5.5Ü']} Alt %{r['İYkor5.5A']}")
    st.write(f"2Y 4.5 Üst %{r['2Ykor4.5Ü']} Alt %{r['2Ykor4.5A']}")
    st.write(f"2Y 5.5 Üst %{r['2Ykor5.5Ü']} Alt %{r['2Ykor5.5A']}")
    st.write(f"Aralık 0-8 %{r['kor_aralık_0_8']} | 9-11 %{r['kor_aralık_9_11']} | 12+ %{r['kor_aralık_12+']}")
    st.write(f"Ev 5.5 Üst %{r['ev_kor5.5Ü']} Alt %{r['ev_kor5.5A']}")
    st.write(f"Dep 4.5 Üst %{r['dep_kor4.5Ü']} Alt %{r['dep_kor4.5A']}")
    st.subheader("Şut (NB)")
    st.write(f"15 Üst %{r['sut15Ü']} Alt %{r['sut15A']}")
    st.write(f"17 Üst %{r['sut17Ü']} Alt %{r['sut17A']}")
    st.write(f"19 Üst %{r['sut19Ü']} Alt %{r['sut19A']}")
    st.write(f"21 Üst %{r['sut21Ü']} Alt %{r['sut21A']}")
    st.write(f"İY 7 Üst %{r['İYsut7Ü']} Alt %{r['İYsut7A']}")
    st.write(f"İY 9 Üst %{r['İYsut9Ü']} Alt %{r['İYsut9A']}")
    st.write(f"2Y 8 Üst %{r['2Ysut8Ü']} Alt %{r['2Ysut8A']}")
    st.write(f"2Y 10 Üst %{r['2Ysut10Ü']} Alt %{r['2Ysut10A']}")
    st.write(f"İsabet 5 Üst %{r['is5Ü']} Alt %{r['is5A']}")
    st.write(f"İsabet 7 Üst %{r['is7Ü']} Alt %{r['is7A']}")
    st.write(f"İsabet 9 Üst %{r['is9Ü']} Alt %{r['is9A']}")
    st.write(f"Ortalama Ev {r['ev_sut']} | Dep {r['dep_sut']} | Toplam {r['toplam_sut']}")
    st.write(f"İsabet Ev {r['ev_is']} | Dep {r['dep_is']} | Toplam {r['toplam_is']}")
    st.subheader("Sarı Kart")
    st.write(f"3.5 Üst %{r['kart3.5Ü']} Alt %{r['kart3.5A']}")
    st.write(f"4.5 Üst %{r['kart4.5Ü']} Alt %{r['kart4.5A']}")
    st.write(f"5.5 Üst %{r['kart5.5Ü']} Alt %{r['kart5.5A']}")
    st.write(f"Ortalama Toplam Kart: {r['toplam_kart']}")
    st.write(f"Beklenen: Ev {r['ev_gol']} Dep {r['dep_gol']} Toplam {r['toplam_gol']} | Korner Toplam {r['toplam_kor']}")

# ===================== ANA ARAYÜZ =====================
tab1, tab2, tab3 = st.tabs(["Maç Listesi & Tahmin", "Toplu Analiz & Grok", "Maç Sohbet (Grok)"])

with tab1:
    st.title("Gol Korner Şut Tahmin")
    if "otomatik_guncellendi" not in st.session_state:
        with st.spinner("Öğrenme otomatik güncelleniyor..."):
            n = otomatik_guncelle()
        if n > 0:
            st.success(f"{n} maç otomatik güncellendi.")
        st.session_state.otomatik_guncellendi = True
    basari_goster()

    bugun = datetime.today()
    yarin = bugun + timedelta(days=1)
    pazartesi = bugun + timedelta(days=(7 - bugun.weekday()) % 7 or 7)

    col1, col2, col3 = st.columns(3)
    with col1:
        if st.button("Bugün"):
            st.session_state.secili_tarih = bugun
    with col2:
        if st.button("Yarın"):
            st.session_state.secili_tarih = yarin
    with col3:
        if st.button("Pazartesi"):
            st.session_state.secili_tarih = pazartesi

    tarih = st.date_input("Tarih", st.session_state.get("secili_tarih", bugun))
    tarih_str = tarih.strftime("%Y-%m-%d")

    if st.button("Maçları Getir"):
        maclar = api("fixtures", {"date": tarih_str})
        uefa_ligler = [2, 3, 848]
        for lid in uefa_ligler:
            uefa = api("fixtures", {"date": tarih_str, "league": lid, "season": 2025})
            if uefa:
                maclar.extend(uefa)
        seen = set()
        unique = []
        for m in maclar:
            fid = m["fixture"]["id"]
            if fid not in seen:
                seen.add(fid)
                unique.append(m)
        st.session_state.maclar = unique
        st.success(f"{len(unique)} maç bulundu")

    if "maclar" in st.session_state and st.session_state.maclar:
        maclar = st.session_state.maclar
        lig_sayisi = {}
        for m in maclar:
            orijinal = m["league"]["name"]
            duzeltilmis = lig_adi_duzelt(orijinal)
            lig_sayisi[duzeltilmis] = lig_sayisi.get(duzeltilmis, 0) + 1
        lig_listesi = sorted(lig_sayisi.keys())
        arama = st.text_input("Lig ara...", placeholder="Örn: Süper Lig, Premier, Bundesliga, 1. Lig")
        if arama:
            filtreli_ligler = [lig for lig in lig_listesi if arama.lower() in lig.lower()]
        else:
            filtreli_ligler = lig_listesi
        secilen_ligler = st.multiselect(
            "Ligleri Seç",
            options=filtreli_ligler,
            default=[],
            format_func=lambda x: f"{x} ({lig_sayisi.get(x, 0)} maç)"
        )

        if secilen_ligler:
            tarama_maclari = [m for m in maclar if lig_adi_duzelt(m["league"]["name"]) in secilen_ligler]
        else:
            tarama_maclari = maclar

        st.subheader("Toplu Analiz")
        if st.button("Seçili Liglerdeki Tüm Maçları Analiz Et"):
            if not tarama_maclari:
                st.warning("Analiz edilecek maç yok. Lig seçin.")
            else:
                st.info(f"{len(tarama_maclari)} maç analiz ediliyor...")
                sonuclar = []
                progress = st.progress(0)
                for i, m in enumerate(tarama_maclari):
                    progress.progress((i+1)/len(tarama_maclari))
                    try:
                        r = analiz(m["teams"]["home"]["id"], m["teams"]["away"]["id"], m["league"]["id"])
                        saat = datetime.fromtimestamp(m["fixture"]["timestamp"]).strftime("%H:%M")
                        ad = f"{saat} | {m['teams']['home']['name']} - {m['teams']['away']['name']}"
                        sonuclar.append({
                            "ad": ad,
                            "3.5Ü": r.get("3.5Ü", 0),
                            "3.5A": r.get("3.5A", 0),
                            "2.5Ü": r.get("2.5Ü", 0),
                            "KG": r.get("KG", 0),
                            "kor9.5A": r.get("kor9.5A", 0),
                            "fid": m["fixture"]["id"],
                            "hid": m["teams"]["home"]["id"],
                            "aid": m["teams"]["away"]["id"],
                            "lid": m["league"]["id"]
                        })
                    except:
                        continue
                progress.empty()
                st.session_state.toplu_sonuclar = sonuclar
                st.success(f"{len(sonuclar)} maç analiz edildi. 'Toplu Analiz & Grok' sekmesine geç.")

        st.markdown("---")
        col_f, col_t = st.columns(2)
        with col_f:
            filtrele = st.button("Filtrele")
        with col_t:
            if st.button("Temizle"):
                st.rerun()
        if filtrele or secilen_ligler:
            if not secilen_ligler:
                filtrelenmis = maclar
            else:
                filtrelenmis = [m for m in maclar if lig_adi_duzelt(m["league"]["name"]) in secilen_ligler]
            st.write(f"**{len(filtrelenmis)} maç gösteriliyor**")
            for m in filtrelenmis:
                fid = m["fixture"]["id"]
                hid = m["teams"]["home"]["id"]
                aid = m["teams"]["away"]["id"]
                lid = m["league"]["id"]
                saat = datetime.fromtimestamp(m["fixture"]["timestamp"]).strftime("%H:%M")
                ev_adi = m["teams"]["home"]["name"]
                dep_adi = m["teams"]["away"]["name"]
                ad = f"{saat} | {ev_adi} - {dep_adi}"
                url = f"?fid={fid}&hid={hid}&aid={aid}&lid={lid}&ad={ad.replace(' ', '%20')}"
                st.markdown(f'<a href="{url}" target="_blank" style="text-decoration:none;"><button style="width:100%; padding:10px; margin:5px 0; background:#1f77b4; color:white; border:none; border-radius:5px; cursor:pointer;">{ad}</button></a>', unsafe_allow_html=True)
        else:
            st.info("Lig seçip Filtrele butonuna basın.")

with tab2:
    st.header("Toplu Analiz & Grok İkinci Görüş")
    if st.session_state.toplu_sonuclar:
        sonuclar = st.session_state.toplu_sonuclar
        st.success(f"{len(sonuclar)} maç analiz edildi.")
        for s in sonuclar:
            st.write(f"**{s['ad']}** — 3.5 Üst: %{s['3.5Ü']} | 3.5 Alt: %{s['3.5A']} | 2.5 Üst: %{s['2.5Ü']} | KG: %{s['KG']}")
        
        if st.button("Grok ile Kıyasla (İkinci Görüş)"):
            mac_listesi = "\n".join([
                f"{s['ad']} | 3.5Ü %{s['3.5Ü']} | 3.5A %{s['3.5A']} | 2.5Ü %{s['2.5Ü']} | KG %{s['KG']}"
                for s in sonuclar
            ])
            prompt = f"Aşağıdaki maçların program tahminlerini (özellikle 3.5 yüzdelerini) incele. Kendi bağımsız analizini yap ve ikinci görüş ver. Hangilerinde programla hemfikirsin, hangilerinde farklı düşünüyorsun?\n{mac_listesi}"
            with st.spinner("Grok kıyaslama yapıyor..."):
                try:
                    response = client.chat.completions.create(
                        model="grok-4-fast",
                        messages=[
                            {"role": "system", "content": "Sen bağımsız bir futbol analizcisisin. Verilen program tahminlerini incele, kendi yorumunu yap ve ikinci görüş ver. Türkçe cevap ver."},
                            {"role": "user", "content": prompt}
                        ],
                        temperature=0.4
                    )
                    st.markdown(response.choices[0].message.content)
                except Exception as e:
                    st.error(f"Hata: {str(e)}")
    else:
        st.info("Önce ana sayfadan 'Seçili Liglerdeki Tüm Maçları Analiz Et' butonuna bas.")

with tab3:
    st.header("Maç Sohbet (Grok) - Bağımsız Tahmin")
    if st.session_state.son_analiz:
        st.success(f"Son analiz edilen maç: {st.session_state.son_analiz['ad']}")
        st.caption("Grok artık kendi başına araştırıp tahmin yapıyor. 'karşılaştır' dersen programla kıyaslar.")
    else:
        st.info("Henüz analiz edilmiş maç yok. İstersen direkt maç ismi yazarak bağımsız tahmin alabilirsin.")

    if "messages" not in st.session_state:
        st.session_state.messages = [
            {"role": "system", "content": "Sen bağımsız bir futbol analizcisisin. Programın sayılarını kullanmak zorunda değilsin. Takımların taktiklerini, oyun tarzlarını, form durumlarını ve güncel bilgileri kendi bilginle değerlendir. Kendi tahminini yap. Kullanıcı 'karşılaştır' derse programın verdiği sayıları da dikkate alıp kıyaslama yap. Türkçe cevap ver. Sakatlık bilgisini ancak çok güncel ve kesin ise kullan."}
        ]
    
    for msg in st.session_state.messages:
        if msg["role"] != "system":
            with st.chat_message(msg["role"]):
                st.markdown(msg["content"])
    
    if prompt := st.chat_input("Maç ismi yaz veya 'karşılaştır' de"):
        ek_bilgi = ""
        if st.session_state.son_analiz and ("karşılaştır" in prompt.lower() or "karsilastir" in prompt.lower()):
            r = st.session_state.son_analiz["r"]
            ad = st.session_state.son_analiz["ad"]
            ek_bilgi = f"\n\n(Programın son analizi referans için: {ad} | 2.5Ü %{r.get('2.5Ü',0)} | KG %{r.get('KG',0)} | Korner9.5A %{r.get('kor9.5A',0)} | Beklenen gol {r.get('toplam_gol',0)})"
        
        full_prompt = prompt + ek_bilgi
        st.session_state.messages.append({"role": "user", "content": full_prompt})
        with st.chat_message("user"):
            st.markdown(prompt)
        
        with st.chat_message("assistant"):
            with st.spinner("Araştırıp yorumluyorum..."):
                try:
                    response = client.chat.completions.create(
                        model="grok-4-fast",
                        messages=st.session_state.messages,
                        temperature=0.4
                    )
                    cevap = response.choices[0].message.content
                    st.markdown(cevap)
                    st.session_state.messages.append({"role": "assistant", "content": cevap})
                except Exception as e:
                    st.error(f"Hata: {str(e)}")

query = st.query_params
if "fid" in query and "hid" in query and "aid" in query and "lid" in query and "ad" in query:
    fid = int(query["fid"])
    hid = int(query["hid"])
    aid = int(query["aid"])
    lid = int(query["lid"])
    ad = query["ad"]
    with st.spinner("Tahmin hesaplanıyor..."):
        r = analiz(hid, aid, lid, fid)
        secilen_kaydet(fid, hid, aid, lid, r)
        st.session_state.son_analiz = {"ad": ad, "r": r}
    tahmin_goster(r, ad)
    st.stop()

st.caption("Artık seçili liglerdeki tüm maçların 3.5 yüzdeleri geliyor ve tek tuşla Grok ikinci görüş veriyor.")
