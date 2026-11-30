#!/usr/bin/env python3
"""
Entrenador diari (regles fixes, gratis). Llig Intervals.icu i ajusta el pla.

Què fa cada matí:
  1. Mira la teua forma: TSB (CTL-ATL), HRV, pols en repòs, son i ritme de pujada.
  2. Mira ahir: si t'has passat d'entrenament o has entrenat un dia de descans.
  3. Decideix per a AVUI: mantenir, baixar a una sessió d'Endurance del catàleg,
     o descansar. Només toca el dia d'avui, mai el passat.
  4. Escriu una nota "[Entrenador]" a avui amb el resum i, si cal, actualitza la
     nota de la sessió d'avui. Si no, només mostra l'informe.

Regles que no es toquen: tests d'FTP, la marxa, viatges, ni res que no porte
l'external_id "10picos-". Les sessions no fetes NO es recuperen.

Ús:
  export ICU_ATHLETE_ID=i123456 ICU_API_KEY=...
  python ajust_diari.py                 # només informe
  python ajust_diari.py --apply         # escriu a Intervals.icu
  python ajust_diari.py --date 2027-01-20   # simula un altre dia (només informe)

AVÍS: escrit sense poder provar-lo contra el teu compte. Els noms dels camps
(ctl, atl, hrv, restingHR, sleepSecs, icu_training_load) són els habituals de
l'API d'Intervals.icu; si algun no hi és, la regla corresponent s'ignora.
"""
import argparse, base64, datetime as dt, json, os, re, statistics, sys
import urllib.error, urllib.request

BASE = "https://intervals.icu/api/v1"
PREFIX = "10picos-"
HERE = os.path.dirname(os.path.abspath(__file__))

# ---- llindars (ajusta'ls al teu gust) ----
TSB_ALT = -25        # TSB per sota: límit de la zona òptima (compta 2 punts)
TSB_MOLT_ALT = -30   # TSB per sota: "Alt risc" d'Intervals.icu (compta 3 punts)
RAMP_MAX = 7.0       # pujada de CTL per setmana per damunt: massa ràpid
HRV_RATIO = 0.85     # HRV per sota d'aquest % de la teua mitjana de 28 dies
RHR_EXTRA = 5        # bpm per damunt de la teua mitjana
SON_MIN_H = 6.0      # hores de son mínimes
EXCES_TSS = 25       # TSS real per damunt del previst => passada
DIA_LLIURE_TSS = 40  # TSS en un dia de descans => entrenament no previst
BAIXAR_TSS = 0.7     # la sessió substituta té com a molt el 70 % del TSS previst
# sessions que no triarem mai com a substitució
EXCLOURE = re.compile(
    r"(Mitochondria|Season Base|AC \+|Lactate|Explosive|Spiked|Sprint|Surge|x 1min|"
    r"Best Effort|Intensive|Pacing|30/30|Ramps|Tri |What are|What is|Intervals -|Free ride|…)",
    re.I,
)


# ---------------------------------------------------------------- API
def api(method, path, key, payload=None):
    token = base64.b64encode(f"API_KEY:{key}".encode()).decode()
    req = urllib.request.Request(
        BASE + path,
        data=json.dumps(payload).encode() if payload is not None else None,
        method=method,
        headers={"Authorization": f"Basic {token}", "Content-Type": "application/json",
                 "User-Agent": "Mozilla/5.0 (compatible; entrenador-virtual/1.0)"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read() or "null")
    except urllib.error.HTTPError as ex:
        sys.exit(f"Error {ex.code} a {path}: {ex.read().decode()[:400]}")


# ---------------------------------------------------------------- lògica pura
def parse_session(ev):
    """Extrau tipus, nom de sessió, carpeta, TSS i minuts d'una nota del pla."""
    name = ev.get("name", "")
    m = re.match(r"\[(.*?)\]\s*(.*)", name)
    label, title = (m.group(1), m.group(2)) if m else ("", name)
    desc = ev.get("description") or ""
    tss = re.search(r"TSS (\d+)", desc)
    folder = re.search(r"carpeta ([A-Za-z ]+?) ·", desc)
    dur = re.search(r"· (\d\d):(\d\d):(\d\d) ·", desc)
    minutes = None
    if dur:
        minutes = int(dur.group(1)) * 60 + int(dur.group(2))
    else:
        d2 = re.search(r"Durada prevista: (\d+) min", desc)
        if d2:
            minutes = int(d2.group(1))
    return {
        "label": label,
        "title": title,
        "tss": int(tss.group(1)) if tss else None,
        "folder": folder.group(1).strip() if folder else None,
        "minutes": minutes,
        "ajustada": desc.startswith("AJUSTADA"),
    }


def wellness_points(wellness, today):
    """Retorna (punts, [motius], resum). Ignora allò que no hi és."""
    pts, why, info = 0, [], []
    rows = [w for w in wellness if w.get("id") and w["id"] <= today.isoformat()]
    rows.sort(key=lambda w: w["id"])
    if not rows:
        return 0, [], ["Sense dades de benestar."]
    withctl = [w for w in rows if w.get("ctl") is not None and w.get("atl") is not None]
    if withctl:
        w = withctl[-1]
        tsb = w["ctl"] - w["atl"]
        info.append(f"CTL {w['ctl']:.0f} · ATL {w['atl']:.0f} · TSB {tsb:.0f}")
        if tsb < TSB_MOLT_ALT:
            pts += 3; why.append(f"TSB {tsb:.0f}: fatiga molt alta")
        elif tsb < TSB_ALT:
            pts += 2; why.append(f"TSB {tsb:.0f}: fatiga alta")
        ramp = w.get("rampRate")
        if ramp is not None and ramp > RAMP_MAX:
            pts += 1; why.append(f"CTL puja {ramp:.1f} per setmana: massa ràpid")

    def base(field):
        vals = [w[field] for w in rows[:-1][-28:] if w.get(field)]
        return vals

    last = rows[-1]
    hrv_base = base("hrv")
    if last.get("hrv") and len(hrv_base) >= 10:
        mean = statistics.mean(hrv_base)
        info.append(f"HRV {last['hrv']:.0f} (mitjana {mean:.0f})")
        if last["hrv"] < HRV_RATIO * mean:
            pts += 1; why.append("HRV baixa respecte a la teua mitjana")
    rhr_base = base("restingHR")
    if last.get("restingHR") and len(rhr_base) >= 10:
        mean = statistics.mean(rhr_base)
        info.append(f"Pols en repòs {last['restingHR']:.0f} (mitjana {mean:.0f})")
        if last["restingHR"] > mean + RHR_EXTRA:
            pts += 1; why.append("Pols en repòs alt")
    if last.get("sleepSecs"):
        h = last["sleepSecs"] / 3600
        info.append(f"Son {h:.1f} h")
        if h < SON_MIN_H:
            pts += 1; why.append(f"Només {h:.1f} h de son")
    return pts, why, info


def load_by_day(acts):
    out = {}
    for a in acts:
        d = (a.get("start_date_local") or "")[:10]
        if d:
            out[d] = out.get(d, 0) + (a.get("icu_training_load") or 0)
    return out


def yesterday_check(yday, planned_yday, load_day):
    """Retorna (punts, [motius], [avisos]) segons com va ahir."""
    pts, why, notes = 0, [], []
    real = load_day.get(yday, 0)
    if planned_yday:
        p = parse_session(planned_yday)
        if p["label"] in ("Rodet", "Eixida llarga", "Carretera") and real < 5:
            notes.append(f"Ahir no es va fer «{p['title']}»: no es recupera.")
        if p["tss"] and real > p["tss"] + EXCES_TSS:
            pts += 1
            why.append(f"Ahir TSS {real:.0f} per damunt del previst ({p['tss']})")
    else:
        if real >= DIA_LLIURE_TSS:
            pts += 1
            why.append(f"Ahir, dia sense sessió, vas fer TSS {real:.0f}")
    return pts, why, notes


def pick_swap(planned, catalog):
    """Sessió d'Endurance més pròxima per baix al TSS previst, i no més llarga."""
    maxtss = planned["tss"] * BAIXAR_TSS if planned["tss"] else 45
    maxmin = (planned["minutes"] or 70) + 1
    cands = [
        c for c in catalog
        if c["folder"] == "Endurance" and c["tss"] and not EXCLOURE.search(c["name"])
        and c["minutes"] <= maxmin and c["tss"] <= maxtss
    ]
    if not cands:
        return None
    return max(cands, key=lambda c: (c["tss"], c["minutes"]))


def decide(today_event, points, reasons, catalog):
    """Retorna dict amb action = keep | swap | rest | note i el text."""
    if not today_event:
        return {"action": "none", "text": "Avui no hi ha sessió planificada."}
    p = parse_session(today_event)
    if p["ajustada"]:
        return {"action": "none", "text": "La sessió d'avui ja estava ajustada."}
    fixed = p["label"] in ("TEST FTP", "LA MARXA", "Dia lliure", "Viatge/boda")
    if fixed:
        if points >= 2:
            return {"action": "note",
                    "text": f"«{p['title']}»: no es toca, però vas amb fatiga. "
                            "Valora si és bon dia o si convé moure-ho tu mateix."}
        return {"action": "keep", "text": f"Avui: «{p['title']}». Endavant."}
    if points >= 3:
        return {"action": "rest", "text": "Avui descans: massa senyals de fatiga."}
    if points == 2:
        if p["label"] == "Rodet" and p["folder"] in ("Sweet Spot", "Tempo"):
            s = pick_swap(p, catalog)
            if s:
                return {"action": "swap", "swap": s,
                        "text": f"Canvi per fatiga: «{p['title']}» -> «{s['name']}» "
                                f"(Endurance, {s['duration']}, TSS {s['tss']})."}
        return {"action": "note",
                "text": f"Vas carregat: fes «{p['title']}» més suau o més curt si no et sents bé."}
    if points == 1:
        return {"action": "keep", "text": f"Avui: «{p['title']}». Un senyal de fatiga: escolta el cos."}
    return {"action": "keep", "text": f"Avui: «{p['title']}». Tot en ordre."}


# ---------------------------------------------------------------- execució
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--date", help="AAAA-MM-DD (només per provar)")
    args = ap.parse_args()

    athlete, key = os.environ.get("ICU_ATHLETE_ID"), os.environ.get("ICU_API_KEY")
    if not (athlete and key):
        sys.exit("Falten ICU_ATHLETE_ID i ICU_API_KEY.")
    today = dt.date.fromisoformat(args.date) if args.date else dt.date.today()
    apply = args.apply and not args.date
    catalog = json.load(open(os.path.join(HERE, "cataleg_mywhoosh.json"), encoding="utf-8"))

    d = lambda n: (today + dt.timedelta(n)).isoformat()
    wellness = api("GET", f"/athlete/{athlete}/wellness?oldest={d(-35)}&newest={d(0)}", key)
    acts = api("GET", f"/athlete/{athlete}/activities?oldest={d(-14)}&newest={d(0)}", key)
    events = api("GET", f"/athlete/{athlete}/events?oldest={d(-3)}&newest={d(1)}", key)
    mine = [e for e in events if str(e.get("external_id", "")).startswith(PREFIX)]
    by_day = {}
    for e in mine:
        by_day[(e.get("start_date_local") or "")[:10]] = e

    pts, why, info = wellness_points(wellness, today)
    ypts, ywhy, ynotes = yesterday_check(d(-1), by_day.get(d(-1)), load_by_day(acts))
    pts += ypts
    why += ywhy
    dec = decide(by_day.get(d(0)), pts, why, catalog)
    if load_by_day(acts).get(d(0), 0) >= 5 and dec["action"] in ("swap", "rest", "note"):
        dec = {"action": "keep", "text": "Avui ja has entrenat: res a ajustar."}

    lines = [f"# Entrenador · {today.isoformat()}", ""]
    lines += ["**Estat:** " + (" · ".join(info) if info else "sense dades")]
    lines += ["**Senyals de fatiga:** " + (f"{pts} ({'; '.join(why)})" if why else "cap")]
    lines += ynotes
    lines += ["", f"**Avui:** {dec['text']}"]
    report = "\n".join(lines)
    print(report)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(report + "\n")

    if not apply:
        print("\n(Informe: no s'ha escrit res. Afegeix --apply.)")
        return

    # nota diària amb el resum
    api("POST", f"/athlete/{athlete}/events/bulk?upsert=true", key, [{
        "category": "NOTE",
        "start_date_local": f"{d(0)}T00:00:00",
        "name": "[Entrenador] " + dec["text"][:80],
        "description": report,
        "external_id": f"coach-{d(0)}",
    }])
    ev = by_day.get(d(0))
    if ev and dec["action"] in ("swap", "rest"):
        p = parse_session(ev)
        old = f"{p['title']} (carpeta {p['folder']}, TSS {p['tss']})" if p["folder"] else p["title"]
        if dec["action"] == "swap":
            s = dec["swap"]
            upd = {
                "name": f"[Rodet] {s['name']}",
                "description": f"AJUSTADA per fatiga. Abans: {old}. "
                               f"Sessió de MyWhoosh, carpeta Endurance · {s['duration']} · TSS {s['tss']}. "
                               "Busca-la pel nom.",
            }
        else:
            upd = {"name": f"[Descans] (abans: {p['title']})",
                   "description": f"AJUSTADA per fatiga. Abans: {old}. No es recupera."}
        api("PUT", f"/athlete/{athlete}/events/{ev['id']}", key, upd)
        print("Sessió d'avui actualitzada.")


if __name__ == "__main__":
    main()
