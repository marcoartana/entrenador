#!/usr/bin/env python3
"""
Carrega el pla de La 10 Picos (pla_10picos.json) al calendari d'Intervals.icu.

PER DEFECTE:
  - Mode simulació (no escriu res): mostra el que faria.
  - Crea NOTES al calendari, no entrenaments. Les notes NO se sincronitzen
    amb MyWhoosh, així que no hi ha duplicats ni sessions buides allà.
    El nom de la sessió de MyWhoosh queda al títol, per buscar-la a mà.

Ús:
  export ICU_ATHLETE_ID=i123456        # Intervals.icu > Settings > Developer Settings
  export ICU_API_KEY=la_teua_clau
  python carrega_pla_intervals.py                 # simulació
  python carrega_pla_intervals.py --apply         # escriu al calendari
  python carrega_pla_intervals.py --apply --delete  # esborra el que va carregar aquest script

Cada esdeveniment porta un external_id "10picos-<data>-<tipus>", de manera que
tornar a executar --apply l'actualitza en lloc de duplicar-lo. Només es toca
el que té aquest prefix; mai res que hages posat tu.

NOTA: escrit sense poder provar-lo contra el teu compte. Fes primer la
simulació i després --apply amb el pla a la mà, i revisa el calendari.
"""
import argparse, json, os, sys
import urllib.request, urllib.error, base64

BASE = "https://intervals.icu/api/v1"
PREFIX = "10picos-"
HERE = os.path.dirname(os.path.abspath(__file__))

LABEL = {
    "rodet": "Rodet",
    "llarga": "Eixida llarga",
    "carretera": "Carretera",
    "test": "TEST FTP",
    "viatge": "Viatge/boda",
    "marxa": "LA MARXA",
}


def build_event(e, as_workouts):
    kind = e["kind"]
    day = e["date"]
    title = e["name"]
    if kind == "rodet":
        title = f"{title}"  # nom exacte de la sessió de MyWhoosh
        desc = (f"Sessió de MyWhoosh, carpeta {e['folder']} · {e['duration']} · TSS {e['tss']}. "
                "Busca-la pel nom.")
    elif kind == "test":
        desc = "Test d'FTP. Actualitza l'FTP a MyWhoosh després."
    else:
        desc = ""
    if e.get("minutes") and kind != "rodet":
        desc = (desc + " " if desc else "") + f"Durada prevista: {e['minutes']} min."
    ev = {
        "start_date_local": f"{day}T00:00:00",
        "name": f"[{LABEL[kind]}] {title}",
        "description": desc,
        "external_id": f"{PREFIX}{day}-{kind}",
    }
    if as_workouts and kind in ("rodet", "llarga", "carretera", "test", "marxa"):
        ev["category"] = "WORKOUT"
        ev["type"] = "VirtualRide" if kind in ("rodet", "test") else "Ride"
        if e.get("minutes"):
            ev["moving_time"] = e["minutes"] * 60
    else:
        ev["category"] = "NOTE"
    return ev


def call(method, url, key, payload=None):
    token = base64.b64encode(f"API_KEY:{key}".encode()).decode()
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode() if payload is not None else None,
        method=method,
        headers={"Authorization": f"Basic {token}", "Content-Type": "application/json",
                 "User-Agent": "Mozilla/5.0 (compatible; entrenador-virtual/1.0)"},
    )
    try:
        with urllib.request.urlopen(req) as r:
            return json.loads(r.read() or "null")
    except urllib.error.HTTPError as ex:
        sys.exit(f"Error {ex.code}: {ex.read().decode()[:500]}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="escriu de veres")
    ap.add_argument("--delete", action="store_true", help="esborra el que va carregar aquest script")
    ap.add_argument(
        "--as-workouts",
        action="store_true",
        help="crea entrenaments (category WORKOUT) en lloc de notes. "
        "Atenció: poden passar a MyWhoosh sense estructura.",
    )
    args = ap.parse_args()

    athlete = os.environ.get("ICU_ATHLETE_ID")
    key = os.environ.get("ICU_API_KEY")
    plan = json.load(open(os.path.join(HERE, "pla_10picos.json"), encoding="utf-8"))
    events = [build_event(e, args.as_workouts) for e in plan]

    if args.delete:
        if not (athlete and key):
            sys.exit("Falten ICU_ATHLETE_ID i ICU_API_KEY.")
        oldest, newest = plan[0]["date"], plan[-1]["date"]
        found = call("GET", f"{BASE}/athlete/{athlete}/events?oldest={oldest}&newest={newest}", key)
        mine = [x for x in found if str(x.get("external_id", "")).startswith(PREFIX)]
        print(f"{len(mine)} esdeveniments amb prefix {PREFIX}")
        if args.apply:
            for x in mine:
                call("DELETE", f"{BASE}/athlete/{athlete}/events/{x['id']}", key)
            print("Esborrats.")
        else:
            print("Simulació: afegeix --apply per esborrar-los.")
        return

    print(f"{len(events)} esdeveniments ({'entrenaments' if args.as_workouts else 'notes'}):")
    for ev in events:
        print(ev["start_date_local"][:10], ev["category"], ev["name"])

    if not args.apply:
        print("\nSimulació: no s'ha escrit res. Afegeix --apply per carregar-ho.")
        return
    if not (athlete and key):
        sys.exit("Falten ICU_ATHLETE_ID i ICU_API_KEY.")
    res = call("POST", f"{BASE}/athlete/{athlete}/events/bulk?upsert=true", key, events)
    print(f"Fet: {len(res) if isinstance(res, list) else res} esdeveniments creats/actualitzats.")


if __name__ == "__main__":
    main()
