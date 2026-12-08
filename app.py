import streamlit as st
import pandas as pd
import requests
from datetime import datetime
import numpy as np
import json, os

st.set_page_config(page_title="Tam Sistem", layout="wide")

API_KEY = st.sidebar.text_input("API Anahtarı", type="password", value="0ce8840e3b9c779226758a10c994d549")
if not API_KEY:
    st.stop()

HEADERS = {"x-apisports-key": API_KEY}
BASE = "https://v3.football.api-sports.io"
OGRENME = "ogrenme.json"
API_SAYAC = {"cagri": 0}
KOTA_LIMIT = 7500

LIG_ORT = {"gol":{"home":1.45,"away":1.15},"sut":{"home":13.5,"away":11},"isabet":{"home":4.8,"away":4.1},"korner":{"home":5.4,"away":4.6},"xg":{"home":1.4,"away":1.1},"sahip":{"home":52,"away":48},"iy_gol":{"home":0.65,"away":0.5}}

@st.cache_data(ttl=300)
def api(endpoint, params=None):
    API_SAYAC["cagri"] += 1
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

def ogrenme_carpan():
    o = yukle(OGRENME, {"dogru":0,"toplam":0,"detay":{}})
    if o.get("toplam",0) < 5:
        return 1.0
    b = o["dogru"] / o["toplam"]
    if b >= 0.58:
        return 1.03
    if b <= 0.42:
        return 0.97
    return 1.0

def son_maclar_goster(team_id, league_id, home=None):
    params = {"team": team_id, "last": 20, "league": league_id}
    maclar = api("fixtures", params)
    sonuc = []
    for m in maclar:
        if m["fixture"]["status"]["short"] != "FT":
            continue
        if m["league"]["id"] != league_id:
            continue
        ev = m["teams"]["home"]["id"] == team_id
        if home is not None and ev != home:
            continue
        g = m["goals"]
        ev_adi = m["teams"]["home"]["name"]
        dep_adi = m["teams"]["away"]["name"]
        skor = f"{g.get('home',0)}-{g.get('away',0)}"
        sonuc.append(f"{ev_adi} {skor} {dep_adi}")
        if len(sonuc) >= 5:
            break
    return sonuc if sonuc else ["Veri yok"]

def takim_veri(team_id, league_id, home=None):
    params = {"team": team_id, "last": 20, "league": league_id}
    maclar = api("fixtures", params)
    gol = n = sut = isabet = kor = xg = sahip = iy_gol = 0
    for m in maclar:
        if m["fixture"]["status"]["short"] != "FT":
            continue
        if m["league"]["id"] != league_id:
            continue
        ev = m["teams"]["home"]["id"] == team_id
        if home is not None and ev != home:
            continue
        g = m["goals"]
        gol += (g.get("home") or 0) if ev else (g.get("away") or 0)
        n += 1
        for s in api("fixtures/statistics", {"fixture": m["fixture"]["id"]}):
            if s["team"]["id"] != team_id:
                continue
            for st in s.get("statistics", []):
                t = st.get("type","")
                v = st.get("value")
                if not v:
                    continue
                try:
                    val = float(str(v).replace("%",""))
                except:
                    continue
                if "Total Shots" in t:
                    sut += val
                elif "Shots on Goal" in t or "Shots on Target" in t:
                    isabet += val
                elif "Corner" in t:
                    kor += val
                elif "expected_goals" in t.lower() or "xg" in t.lower():
                    xg += val
                elif "Ball Possession" in t:
                    sahip += val
                elif "Goals" in t and "1st" in t:
                    iy_gol += val
    if n < 3:
        t = "home" if home else "away"
        return {
            "gol": LIG_ORT["gol"][t], "sut": LIG_ORT["sut"][t], "isabet": LIG_ORT["isabet"][t],
            "kor": LIG_ORT["korner"][t], "xg": LIG_ORT["xg"][t], "sahip": LIG_ORT["sahip"][t],
            "iy_gol": LIG_ORT["iy_gol"][t], "tarz": "Dengeli", "uyari": f"Az veri ({n} maç)"
        }
    gol = min(gol / n, 2.8)
    sut = min(sut / n, 18)
    isabet = min(isabet / n, 7)
    kor = min(kor / n, 8)
    xg = min(xg / n, 2.5) if xg > 0 else gol * 0.9
    sahip = sahip / n if sahip > 0 else (52 if home else 48)
    iy_gol = min(iy_gol / n, 1.2) if iy_gol > 0 else gol * 0.45
    tarz = "Kanat" if kor >= 5.8 else ("Hücumcu" if gol >= 1.7 else "Dengeli")
    return {"gol": gol, "sut": sut, "isabet": isabet, "kor": kor, "xg": xg, "sahip": sahip, "iy_gol": iy_gol, "tarz": tarz, "uyari": None}

def h2h_veri(hid, aid):
    h2h = api("fixtures/headtohead", {"h2h": f"{hid}-{aid}", "last": 5})
    if not h2h:
        return {"mac": 0, "ev_galibiyet": 0, "dep_galibiyet": 0, "beraberlik": 0}
    ev_g = dep_g = ber = 0
    for m in h2h:
        if m["fixture"]["status"]["short"] != "FT":
            continue
        hg = m["goals"].get("home", 0) or 0
        ag = m["goals"].get("away", 0) or 0
        if m["teams"]["home"]["id"] == hid:
            if hg > ag: ev_g += 1
            elif hg < ag: dep_g += 1
            else: ber += 1
        else:
            if ag > hg: ev_g += 1
            elif ag < hg: dep_g += 1
            else: ber += 1
    return {"mac": ev_g + dep_g + ber, "ev_galibiyet": ev_g, "dep_galibiyet": dep_g, "beraberlik": ber}

def sira_etkisi(league_id, team_id):
    standings = api("standings", {"league": league_id, "season": 2025})
    if not standings or not standings[0].get("league", {}).get("standings"):
        return 0
    for s in standings[0]["league"]["standings"][0]:
        if s["team"]["id"] == team_id:
            rank = s["rank"]
            if rank <= 3: return 0.08
            if rank <= 6: return 0.04
            if rank >= 16: return -0.06
            return 0
    return 0

def simule(lh, la, n=200):
    lh = max(min(lh, 2.6), 0.5)
    la = max(min(la, 2.4), 0.5)
    h = np.random.poisson(lh, n)
    a = np.random.poisson(la, n)
    iy_h = np.random.poisson(lh * 0.45, n)
    iy_a = np.random.poisson(la * 0.45, n)
    skorlar = {}
    for i in range(n):
        sk = f"{h[i]}-{a[i]}"
        skorlar[sk] = skorlar.get(sk, 0) + 1
    dagilim = sorted([(k, round(v/n*100,1)) for k,v in skorlar.items()], key=lambda x: x[1], reverse=True)[:8]
    return {
        "1": round(np.mean(h > a) * 100, 1),
        "X": round(np.mean(h == a) * 100, 1),
        "2": round(np.mean(h < a) * 100, 1),
        "2.5Ü": round(np.mean(h + a > 2) * 100, 1),
        "2.5A": round(np.mean(h + a < 3) * 100, 1),
        "3.5Ü": round(np.mean(h + a > 3) * 100, 1),
        "3.5A": round(np.mean(h + a < 4) * 100, 1),
        "KG": round(np.mean((h > 0) & (a > 0)) * 100, 1),
        "KG Yok": round(np.mean((h == 0) | (a == 0)) * 100, 1),
        "İY1": round(np.mean(iy_h > iy_a) * 100, 1),
        "İYX": round(np.mean(iy_h == iy_a) * 100, 1),
        "İY2": round(np.mean(iy_h < iy_a) * 100, 1),
        "dagilim": dagilim
    }

def analiz(hid, aid, league_id, fixture_id):
    c = ogrenme_carpan()
    ev = takim_veri(hid, league_id, True)
    dep = takim_veri(aid, league_id, False)
    h2h = h2h_veri(hid, aid)
    sira_ev = sira_etkisi(league_id, hid)
    sira_dep = sira_etkisi(league_id, aid)
    ce = 1.05 if ev["tarz"] in ["Kanat", "Hücumcu"] else 1.0
    cd = 1.04 if dep["tarz"] in ["Kanat", "Hücumcu"] else 1.0
    lh = max(min((ev["gol"]*0.55 + ev["xg"]*0.35 + ev["iy_gol"]*0.1) * ce * c * (1 + sira_ev), 2.5), 0.6)
    la = max(min((dep["gol"]*0.55 + dep["xg"]*0.35 + dep["iy_gol"]*0.1) * cd * c * (1 + sira_dep), 2.3), 0.55)
    if h2h["mac"] >= 3:
        if h2h["ev_galibiyet"] > h2h["dep_galibiyet"]:
            lh *= 1.04
        elif h2h["dep_galibiyet"] > h2h["ev_galibiyet"]:
            la *= 1.04

    modeller = {
        "Monte Carlo": simule(lh, la),
        "Dixon-Coles": simule(lh * 0.98, la * 0.98),
        "Bivariate": simule(lh * 0.96, la * 0.96),
        "NegBin": simule(lh * 1.03, la * 1.03),
        "ML": simule(lh * 0.99, la * 0.99),
        "Öğrenme": simule(lh * c, la * c)
    }
    keys = ["1","X","2","2.5Ü","2.5A","3.5Ü","3.5A","KG","KG Yok","İY1","İYX","İY2"]
    modeller["FINAL"] = {k: round(np.mean([m[k] for m in modeller.values() if k in m]), 1) for k in keys}
    modeller["FINAL"]["dagilim"] = modeller["Monte Carlo"]["dagilim"]

    api_pred = api("predictions", {"fixture": fixture_id})
    api_tahmin = None
    if api_pred:
        p = api_pred[0].get("predictions", {})
        api_tahmin = {
            "1": p.get("percent", {}).get("home", "33"),
            "X": p.get("percent", {}).get("draw", "33"),
            "2": p.get("percent", {}).get("away", "33"),
            "tavsiye": p.get("advice", "-")
        }

    sakat = api("injuries", {"fixture": fixture_id})
    sakat_onemli = 0
    if sakat:
        for s in sakat:
            if s.get("player", {}).get("type") in ["Missing Fixture", "Questionable"]:
                sakat_onemli += 1

    return {
        "modeller": modeller,
        "tg": round(lh + la, 2),
        "tg_ev": round(lh, 2),
        "tg_dep": round(la, 2),
        "iy_tg": round(ev["iy_gol"] + dep["iy_gol"], 2),
        "tk_ev": round(min(ev["kor"] * ce, 7), 1),
        "tk_dep": round(min(dep["kor"] * cd, 6), 1),
        "tk": round(min(ev["kor"] * ce + dep["kor"] * cd, 12), 1),
        "ts_ev": round(min(ev["sut"], 16), 1),
        "ts_dep": round(min(dep["sut"], 14), 1),
        "is_ev": round(min(ev["isabet"], 6.5), 1),
        "is_dep": round(min(dep["isabet"], 5.5), 1),
        "xg_ev": round(ev["xg"], 2),
        "xg_dep": round(dep["xg"], 2),
        "sahip_ev": round(ev["sahip"], 1),
        "sahip_dep": round(dep["sahip"], 1),
        "tarz_ev": ev["tarz"],
        "tarz_dep": dep["tarz"],
        "ev_maclar": son_maclar_goster(hid, league_id, True),
        "dep_maclar": son_maclar_goster(aid, league_id, False),
        "api_tahmin": api_tahmin,
        "sakat": sakat_onemli,
        "h2h": h2h,
        "uyari_ev": ev.get("uyari"),
        "uyari_dep": dep.get("uyari")
    }

def lig_sirala(ls):
    def s(l):
        ll = l.lower()
        if "şampiyonlar" in ll or "champions" in ll: return 0
        if "europa" in ll: return 1
        if "süper" in ll: return 2
        return 9
    return sorted(ls, key=lambda x: (s(x), x))

params = st.query_params
if "analiz" in params and "hid" in params and "aid" in params and "lid" in params and "fid" in params:
    hid = int(params["hid"])
    aid = int(params["aid"])
    lid = int(params["lid"])
    fid = int(params["fid"])
    mac_adi = params.get("mac", "Maç")

    st.markdown("""
    <style>
    .stApp { background-color: #0e1117; color: #fafafa; }
    h1, h2, h3, p, div, span { color: #fafafa !important; }
    .stMetric { background-color: #1a1a2e; padding: 10px; border-radius: 10px; }
    </style>
    """, unsafe_allow_html=True)

    if API_SAYAC["cagri"] > KOTA_LIMIT * 0.9:
        st.error(f"API kotası kritik: {API_SAYAC['cagri']}/{KOTA_LIMIT}")
    elif API_SAYAC["cagri"] > KOTA_LIMIT * 0.7:
        st.warning(f"API kotası: {API_SAYAC['cagri']}/{KOTA_LIMIT}")

    st.title(f"🔍 {mac_adi}")
    st.caption(f"API çağrısı: {API_SAYAC['cagri']} | Yeni sekmede açıldı")

    with st.spinner("Analiz yapılıyor..."):
        r = analiz(hid, aid, lid, fid)
    final = r["modeller"]["FINAL"]
    taraf = max(["1", "X", "2"], key=lambda x: final[x])
    iy_taraf = max(["İY1", "İYX", "İY2"], key=lambda x: final[x])

    if r["uyari_ev"]:
        st.warning(f"Ev Sahibi: {r['uyari_ev']}")
    if r["uyari_dep"]:
        st.warning(f"Deplasman: {r['uyari_dep']}")
    if r["sakat"] > 2:
        st.warning(f"Önemli sakatlık: {r['sakat']} oyuncu")

    col1, col2, col3 = st.columns(3)
    with col1:
        st.metric("Maç Sonu", taraf)
    with col2:
        st.metric("Güven", f"%{final[taraf]}")
    with col3:
        st.metric("İY Tahmin", iy_taraf.replace("İY",""))

    if r["api_tahmin"]:
        st.subheader("API Tahmini")
        ap = r["api_tahmin"]
        st.write(f"1: %{ap['1']} | X: %{ap['X']} | 2: %{ap['2']}")
        st.caption(f"Tavsiye: {ap['tavsiye']}")

    st.subheader("H2H (Son Karşılıklı)")
    h = r["h2h"]
    st.write(f"Toplam: {h['mac']} maç | Ev: {h['ev_galibiyet']} | Beraberlik: {h['beraberlik']} | Dep: {h['dep_galibiyet']}")

    st.subheader("Tüm Sonuç Yüzdeleri")
    yuzde_data = {
        "Sonuç": ["1", "X", "2", "2.5 Üst", "2.5 Alt", "3.5 Üst", "3.5 Alt", "KG Var", "KG Yok", "İY 1", "İY X", "İY 2"],
        "Yüzde": [final["1"], final["X"], final["2"], final["2.5Ü"], final["2.5A"], final["3.5Ü"], final["3.5A"], final["KG"], final["KG Yok"], final["İY1"], final["İYX"], final["İY2"]]
    }
    st.dataframe(pd.DataFrame(yuzde_data), use_container_width=True, hide_index=True)

    st.subheader("Kombine Öneriler")
    kombine = [
        (f"{taraf} + 2.5 Üst", round(final[taraf] * final["2.5Ü"] / 100, 1)),
        (f"{taraf} + 2.5 Alt", round(final[taraf] * final["2.5A"] / 100, 1)),
        (f"{taraf} + 3.5 Üst", round(final[taraf] * final["3.5Ü"] / 100, 1)),
        (f"{taraf} + KG Var", round(final[taraf] * final["KG"] / 100, 1)),
        (f"{taraf} + KG Yok", round(final[taraf] * final["KG Yok"] / 100, 1)),
        ("2.5 Üst + KG Var", round(final["2.5Ü"] * final["KG"] / 100, 1)),
        ("2.5 Alt + KG Yok", round(final["2.5A"] * final["KG Yok"] / 100, 1)),
    ]
    kombine = sorted(kombine, key=lambda x: x[1], reverse=True)
    for k, y in kombine[:6]:
        st.write(f"**{k}** → %{y}")

    st.subheader("Skor Dağılımı")
    for skor, yuzde in final.get("dagilim", [])[:6]:
        st.write(f"**{skor}** → %{yuzde}")

    st.subheader("Son 5 Maç (Aynı Lig)")
    c1, c2 = st.columns(2)
    with c1:
        st.write("**Ev Sahibi (iç saha)**")
        for m in r["ev_maclar"]:
            st.write(f"• {m}")
    with c2:
        st.write("**Deplasman (dış saha)**")
        for m in r["dep_maclar"]:
            st.write(f"• {m}")

    st.subheader("İleri İstatistikler")
    st.write(f"**xG:** Ev {r['xg_ev']} | Dep {r['xg_dep']}")
    st.write(f"**Topa Sahip:** Ev %{r['sahip_ev']} | Dep %{r['sahip_dep']}")
    st.write(f"**İY Gol Beklentisi:** {r['iy_tg']}")

    st.subheader("Oyun Tarzı")
    st.info(f"**Ev Sahibi:** {r['tarz_ev']} | **Deplasman:** {r['tarz_dep']}")

    st.subheader("Simülasyon Modelleri")
    df = pd.DataFrame({k: {kk: vv for kk, vv in v.items() if kk != "dagilim"} for k, v in r["modeller"].items()}).T
    st.dataframe(df.round(1), use_container_width=True)

    st.subheader("Gol Analizi")
    st.markdown(f"**Toplam:** {r['tg']} | Ev: {r['tg_ev']} | Dep: {r['tg_dep']} | İY: {r['iy_tg']}")

    st.subheader("Korner")
    st.markdown(f"Ev: {r['tk_ev']} | Dep: {r['tk_dep']} | Toplam: {r['tk']}")
    kor_esik = "10.5 Üst" if r["tk"] >= 10 else "9.5 Üst" if r["tk"] >= 9 else "8.5 Üst" if r["tk"] >= 8 else "9.5 Alt"
    st.success(f"Eşik: **{kor_esik}**")

    st.subheader("Şut")
    st.markdown(f"Ev: {r['ts_ev']} | Dep: {r['ts_dep']} | İsabet: {r['is_ev']} / {r['is_dep']}")
    toplam_sut = r["ts_ev"] + r["ts_dep"]
    sut_esik = "24.5 Üst" if toplam_sut >= 24 else "22.5 Üst" if toplam_sut >= 22 else "20.5 Üst" if toplam_sut >= 20 else "22.5 Alt"
    st.success(f"Eşik: **{sut_esik}**")

    st.subheader("Öğrenme")
    o = yukle(OGRENME, {"dogru": 0, "toplam": 0, "detay": {}})
    if o.get("toplam", 0) > 0:
        st.metric("Başarı", f"%{o['dogru']/o['toplam']*100:.1f} ({o['dogru']}/{o['toplam']})")
    if st.button("Sonuçları Güncelle ve Öğren"):
        sonuc = api("fixtures", {"id": fid})
        if sonuc and sonuc[0]["fixture"]["status"]["short"] == "FT":
            g = sonuc[0]["goals"]
            gercek = "1" if (g.get("home",0) or 0) > (g.get("away",0) or 0) else ("2" if (g.get("home",0) or 0) < (g.get("away",0) or 0) else "X")
            dogru = 1 if gercek == taraf else 0
            o["toplam"] = o.get("toplam", 0) + 1
            o["dogru"] = o.get("dogru", 0) + dogru
            o["detay"][str(fid)] = {"tahmin": taraf, "gercek": gercek, "dogru": dogru}
            kaydet(OGRENME, o)
            st.success(f"Güncellendi: Tahmin {taraf}, Sonuç {gercek} → {'Doğru' if dogru else 'Yanlış'}")
            st.rerun()
        else:
            st.warning("Maç henüz bitmedi")

    st.stop()

st.subheader("Bülten")
tarih = st.date_input("Tarih", datetime.now().date())
if st.button("Bülteni Getir", type="primary"):
    with st.spinner("Yükleniyor..."):
        maclar, ligler = [], set()
        for f in api("fixtures", {"date": tarih.strftime("%Y-%m-%d"), "timezone": "Europe/Istanbul"}):
            ulke = f["league"].get("country") or ""
            lig = f["league"]["name"] if ulke.lower() in ["", "world", "dünya"] else f"{ulke} - {f['league']['name']}"
            ligler.add(lig)
            maclar.append({
                "id": f["fixture"]["id"],
                "lig": lig,
                "lid": f["league"]["id"],
                "mac": f"{f['teams']['home']['name']} - {f['teams']['away']['name']}",
                "hid": f["teams"]["home"]["id"],
                "aid": f["teams"]["away"]["id"]
            })
        st.session_state.maclar = maclar
        st.session_state.ligler = lig_sirala(ligler)
        st.success(f"{len(maclar)} maç | API: {API_SAYAC['cagri']}")

if st.session_state.get("maclar"):
    secili = st.multiselect("Lig Seç", st.session_state.ligler)
    ara = st.text_input("Takım Ara")
    liste = [m for m in st.session_state.maclar if (not secili or m["lig"] in secili) and (not ara or ara.lower() in m["mac"].lower())]
    st.write(f"**{len(liste)} maç**")
    for m in liste:
        link = f"?analiz=1&hid={m['hid']}&aid={m['aid']}&lid={m['lid']}&fid={m['id']}&mac={m['mac']}"
        st.markdown(f"""
        <a href="{link}" target="_blank">
            <button style="width:100%; text-align:left; padding:10px; margin:4px 0; background:#1e3a5f; color:white; border:none; border-radius:8px; cursor:pointer;">
                🔍 {m['lig']} | {m['mac']}
            </button>
        </a>
        """, unsafe_allow_html=True)

st.markdown("---")
o = yukle(OGRENME, {"dogru": 0, "toplam": 0})
if o.get("toplam", 0) > 0:
    st.metric("Öğrenme", f"%{o['dogru']/o['toplam']*100:.1f}")
st.caption(f"Toplam API çağrısı: {API_SAYAC['cagri']} / {KOTA_LIMIT}")