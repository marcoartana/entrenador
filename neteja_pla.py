"""Esborra d'Intervals.icu les notes del pla (external_id 10picos-...) que ja no
són a pla_10picos.json. Només toca el futur. Per defecte NOMÉS informa;
amb --apply esborra de veritat."""
import base64, json, os, sys, urllib.error, urllib.request
from datetime import date

BASE = "https://intervals.icu/api/v1/athlete/{}"
MAX_ESBORRATS = 15  # seguretat: si n'hi ha més, no esborra res


def esperats(pla):
    return {f"10picos-{e['date']}-{e['kind']}" for e in pla}


def sobrants(events, ids_esperats, avui):
    """Notes del pla (prefix 10picos-), d'avui endavant, que ja no toquen."""
    out = []
    for ev in events:
        xid = ev.get("external_id") or ""
        dia = (ev.get("start_date_local") or "")[:10]
        if xid.startswith("10picos-") and dia >= avui and xid not in ids_esperats:
            out.append(ev)
    return out


def api(path, metode="GET"):
    atleta = os.environ["ICU_ATHLETE_ID"].strip()
    clau = os.environ["ICU_API_KEY"].strip()
    if atleta.isdigit():  # Intervals.icu espera "i123456"
        atleta = "i" + atleta
    url = BASE.format(atleta) + path
    req = urllib.request.Request(url, method=metode)
    token = base64.b64encode(f"API_KEY:{clau}".encode()).decode()
    req.add_header("Authorization", "Basic " + token)
    req.add_header("User-Agent", "entrenador-10picos/1.0")
    req.add_header("Accept", "application/json")
    try:
        with urllib.request.urlopen(req) as r:
            txt = r.read().decode()
    except urllib.error.HTTPError as e:
        cos = e.read().decode(errors="replace")[:300]
        sys.exit(f"ERROR HTTP {e.code} en {metode} {url}\nResposta: {cos}")
    return json.loads(txt) if txt else None


def main():
    aplica = "--apply" in sys.argv
    pla = json.load(open("pla_10picos.json", encoding="utf-8"))
    ids = esperats(pla)
    avui = date.today().isoformat()
    fins = max(e["date"] for e in pla)
    events = api(f"/events?oldest={avui}&newest={fins}")
    existents = {ev.get("external_id") for ev in events}
    if not (ids & existents):
        sys.exit("Cap nota esperada trobada a Intervals.icu: no esborre res "
                 "(potser el format d'external_id és diferent).")
    llista = sobrants(events, ids, avui)
    for ev in llista:
        print(("ESBORRA" if aplica else "ESBORRARIA"),
              ev["start_date_local"][:10], ev.get("name"), ev["external_id"])
    if len(llista) > MAX_ESBORRATS:
        sys.exit(f"{len(llista)} notes per esborrar (límit {MAX_ESBORRATS}): aturat.")
    if aplica:
        for ev in llista:
            api(f"/events/{ev['id']}", "DELETE")
    print(f"{len(llista)} notes {'esborrades' if aplica else 'detectades'}.")


if __name__ == "__main__":
    main()
