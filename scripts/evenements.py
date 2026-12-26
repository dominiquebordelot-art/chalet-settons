"""DIAGNOSTIC DATES : recupere les evenements DATAtourisme autour du lac et
affiche dans le journal ou/comment les dates sont stockees. Ecrit aussi
site/evenements.json avec ce qui peut etre extrait. Cle jamais affichee.
"""
import json, os, re, sys, urllib.parse, urllib.request
from datetime import date, timedelta
from pathlib import Path

LAT, LON, RAYON = 47.185, 4.065, "30km"
BASE = "https://api.datatourisme.fr/v1/entertainmentAndEvent"
FICHIER = Path(__file__).resolve().parent.parent / "site" / "evenements.json"
MAX_PAGES = 15
DATE_HINTS = ("takesplace", "date", "schedul", "opening", "valid", "period", "occurr")


def pick(v):
    if v is None:
        return ""
    if isinstance(v, str):
        return v.strip()
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, list):
        for x in v:
            s = pick(x)
            if s:
                return s
        return ""
    if isinstance(v, dict):
        for k in ("@fr", "fr", "@value", "value", "label", "rdfs:label", "@en", "en"):
            if v.get(k) not in (None, "", [], {}):
                s = pick(v[k])
                if s:
                    return s
        for k, val in v.items():
            if isinstance(k, str) and k.startswith("@") and len(k) == 3:
                s = pick(val)
                if s:
                    return s
        return ""
    return str(v)


def fetch(url, key):
    req = urllib.request.Request(url, headers={
        "X-API-Key": key, "Accept": "application/json",
        "User-Agent": "calendrier-chalet-settons (usage familial)"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def main():
    key = os.environ.get("DATATOURISME_API_KEY", "").strip()
    if not key:
        sys.exit("DATATOURISME_API_KEY absente : ajoutez-la dans les secrets du depot.")
    params = {"geo_distance": f"{LAT},{LON},{RAYON}", "lang": "fr",
              "page_size": "100", "page": "1"}
    url = BASE + "?" + urllib.parse.urlencode(params)
    total, pages = 0, 0
    date_keys = {} # cle -> nombre d'objets qui la portent
    exemple_date = None # 1er objet portant une cle "date"
    next_vus = []
    while url and pages < MAX_PAGES:
        pages += 1
        data = fetch(url, key)
        objs = data.get("objects") if isinstance(data, dict) else None
        objs = objs if isinstance(objs, list) else []
        total += len(objs)
        for o in objs:
            if not isinstance(o, dict):
                continue
            for k in o:
                kl = k.lower()
                if kl in ("lastupdate", "lastupdatedatatourisme"):
                    continue
                if any(h in kl for h in DATE_HINTS):
                    date_keys[k] = date_keys.get(k, 0) + 1
                    if exemple_date is None:
                        exemple_date = o
        meta = data.get("meta") or {}
        nxt = meta.get("next")
        next_vus.append(repr(meta.get("next"))[:80])
        url = nxt if nxt and nxt != url else None

    print("=== DIAGNOSTIC DATES ===")
    print("pages lues:", pages, "| total objets:", total)
    print("meta.next (par page):", next_vus)
    print("cles liees aux dates (cle -> nb objets):", json.dumps(date_keys, ensure_ascii=False))
    if exemple_date is not None:
        titre = pick(exemple_date.get("label")) or pick(exemple_date.get("rdfs:label"))
        print("exemple titre:", titre)
        for k in exemple_date:
            if any(h in k.lower() for h in DATE_HINTS) and k.lower() not in ("lastupdate", "lastupdatedatatourisme"):
                print(f" {k} =", json.dumps(exemple_date[k], ensure_ascii=False)[:700])
    else:
        print("Aucune cle de date trouvee sur aucun objet.")
        print("cles du 1er objet:", list((data.get('objects') or [{}])[0]) if total else "aucun objet")
    print("=== FIN DIAGNOSTIC DATES ===")

    # on n'ecrase pas par du vide : on garde le fichier existant tel quel
    if not FICHIER.exists():
        FICHIER.write_text(json.dumps({"maj": date.today().isoformat(), "source": "DATAtourisme",
                                       "licence": "Licence Ouverte Etalab 2.0", "evenements": []},
                                      ensure_ascii=False, indent=1), "utf-8")
    print("diagnostic termine.")


if __name__ == "__main__":
    main()
