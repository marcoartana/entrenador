#!/usr/bin/env python3
"""Escriu dades.json amb les dades d'Intervals.icu que mostra el panell.
Ús: ICU_ATHLETE_ID i ICU_API_KEY com a variables d'entorn; python exporta_dades.py"""
import base64, datetime as dt, json, os, sys, urllib.request

A, K = os.environ.get("ICU_ATHLETE_ID"), os.environ.get("ICU_API_KEY")
if not (A and K):
    sys.exit("Falten ICU_ATHLETE_ID i ICU_API_KEY.")
T = base64.b64encode(f"API_KEY:{K}".encode()).decode()


def get(path):
    r = urllib.request.Request("https://intervals.icu/api/v1" + path, headers={"Authorization": "Basic " + T,
                                                                  "User-Agent": "Mozilla/5.0 (compatible; entrenador-virtual/1.0)"})
    with urllib.request.urlopen(r, timeout=30) as f:
        return json.loads(f.read())


today = dt.date.today()
d = lambda n: (today + dt.timedelta(n)).isoformat()
wf = ("id", "ctl", "atl", "rampRate", "hrv", "restingHR", "sleepSecs", "stress")
out = {
    "generat": dt.datetime.now().isoformat(timespec="seconds"),
    "wellness": [{k: w.get(k) for k in wf} for w in get(f"/athlete/{A}/wellness?oldest={d(-120)}&newest={d(0)}")],
    "acts": [
        {"d": (a.get("start_date_local") or "")[:10], "type": a.get("type"),
         "load": a.get("icu_training_load"), "min": round((a.get("moving_time") or 0) / 60)}
        for a in get(f"/athlete/{A}/activities?oldest={d(-120)}&newest={d(0)}")
    ],
    "ev": [
        {"d": (e.get("start_date_local") or "")[:10], "name": e.get("name"), "desc": e.get("description")}
        for e in get(f"/athlete/{A}/events?oldest=2026-12-01&newest=2027-05-31")
        if str(e.get("external_id", "")).startswith("10picos-")
        and not any(k in (e.get("name") or "") for k in ("Viatge", "Boda", "No disponible"))
    ],
}
out["coach"] = [
    {"d": (x.get("start_date_local") or "")[:10], "name": x.get("name"), "desc": x.get("description")}
    for x in get(f"/athlete/{A}/events?oldest={d(-30)}&newest={d(0)}")
    if str(x.get("external_id", "")).startswith("coach-")
]
json.dump(out, open("dades.json", "w", encoding="utf-8"), ensure_ascii=False)
print("dades.json:", len(out["wellness"]), "dies,", len(out["acts"]), "activitats,", len(out["ev"]), "sessions")
