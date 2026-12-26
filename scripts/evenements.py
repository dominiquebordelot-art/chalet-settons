"""Récupère les fêtes et manifestations autour du lac des Settons via l'API
DATAtourisme et les écrit dans site/evenements.json (lu par la page).

Clé API via la variable d'environnement DATATOURISME_API_KEY (secret GitHub) :
jamais affichée. Version avec DIAGNOSTIC : affiche dans le journal la structure
de la réponse pour pouvoir ajuster la correspondance des champs.
"""
import json, os, re, sys, urllib.parse, urllib.request
from datetime import date, timedelta
from pathlib import Path

LAT, LON, RAYON = 47.185, 4.065, "30km"
BASE = "https://api.datatourisme.fr/v1/entertainmentAndEvent"
FICHIER = Path(__file__).resolve().parent.parent / "site" / "evenements.json"
HORIZON = (date.today() + timedelta(days=430)).isoformat()
MAX_PAGES = 15


def pick(v):
    if v is None:
        return ""
    if isinstance(v, str):
        return v.strip()
    if isinstance(v, list):
        for x in v:
            s = pick(x)
            if s:
                return s
        return ""
    if isinstance(v, dict):
        for k in ("fr", "@value", "value", "label", "rdfs:label"):
            if k in v:
                s = pick(v[k])
                if s:
                    return s
        if v.get("@language") in (None, "fr") and "@value" in v:
            return pick(v["@value"])
        return ""
    return str(v)


def first(obj, *keys):
    for k in keys:
        if isinstance(obj, dict) and obj.get(k) not in (None, "", [], {}):
            return obj[k]
    return None


def deep_label(obj, *keys):
    return pick(first(obj, *keys))


def isodate(s):
    m = re.search(r"\d{4}-\d{2}-\d{2}", str(s))
    return m.group(0) if m else ""


def dates_of(obj):
    cand = first(obj, "takesPlaceAt", "schema:takesPlaceAt", "nextOpeningDates", "openingHoursSpecification")
    debs, fins = [], []
    if isinstance(cand, dict):
        cand = [cand]
    if isinstance(cand, list):
        for p in cand:
            if not isinstance(p, dict):
                continue
            d = isodate(pick(first(p, "startDate", "schema:startDate", "validFrom")))
            f = isodate(pick(first(p, "endDate", "schema:endDate", "validThrough"))) or d
            if d:
                debs.append(d); fins.append(f or d)
    if not debs:
        d = isodate(pick(first(obj, "startDate", "schema:startDate")))
        f = isodate(pick(first(obj, "endDate", "schema:endDate"))) or d
        if d:
            debs.append(d); fins.append(f)
    if not debs:
        return "", ""
    return min(debs), max(fins)


def city_of(obj):
    loc = first(obj, "isLocatedAt", "schema:location")
    if isinstance(loc, list):
        loc = loc[0] if loc else None
    if isinstance(loc, dict):
        addr = first(loc, "schema:address", "address")
        if isinstance(addr, list):
            addr = addr[0] if addr else None
        if isinstance(addr, dict):
            c = deep_label(addr, "schema:addressLocality", "addressLocality")
            if c:
                return c
            city = first(addr, "hasAddressCity")
            if isinstance(city, dict):
                return deep_label(city, "rdfs:label", "label", "name")
    return ""


def url_of(obj):
    for k in ("hasBookingContact", "hasContact", "foaf:homepage", "schema:url", "url"):
        v = first(obj, k)
        u = pick(v) if not isinstance(v, (dict, list)) else pick(first(v if isinstance(v, dict) else (v[0] if v else {}), "foaf:homepage", "schema:url", "url"))
        if isinstance(u, str) and u.startswith("https://"):
            return u
    return ""


KW = [("broc", ("vide-grenier", "vide grenier", "brocante", "puces", "troc")),
      ("marche", ("marché", "marche de noel", "marché de noël")),
      ("foire", ("foire", "salon", "comice")),
      ("fete", ("fête", "festival", "fete", "concert", "animation", "feu d"))]
TYPE_TOKENS = [("broc", ("SaleEvent", "FleaMarket", "GarageSale", "Brocante")),
               ("foire", ("FairOrShow", "TradeFair", "Fair", "Exhibition")),
               ("marche", ("Market",)),
               ("fete", ("Festival", "Celebration", "ShowEvent", "LocalAnimation", "SportsEvent", "Concert"))]


def types_of(obj):
    t = first(obj, "@type", "rdf:type", "type", "types")
    out = []
    if isinstance(t, str):
        out = [t]
    elif isinstance(t, list):
        out = [pick(x) if isinstance(x, dict) else str(x) for x in t]
    elif isinstance(t, dict):
        out = [pick(t)]
    return " ".join(out)


def categorize(titre, obj):
    low = titre.lower()
    for typ, kws in KW:
        if any(k in low for k in kws):
            return typ
    toks = types_of(obj).lower()
    for typ, tks in TYPE_TOKENS:
        if any(tk.lower() in toks for tk in tks):
            return typ
    return "fete"


def fetch(url, key):
    req = urllib.request.Request(url, headers={"X-API-Key": key, "Accept": "application/json",
                                               "User-Agent": "calendrier-chalet-settons (usage familial)"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.status, json.loads(r.read().decode("utf-8", "replace"))


def objects_of(data):
    for k in ("objects", "member", "hydra:member", "data", "results", "@graph"):
        v = data.get(k) if isinstance(data, dict) else None
        if isinstance(v, list):
            return k, v
    return None, []


def main():
    key = os.environ.get("DATATOURISME_API_KEY", "").strip()
    if not key:
        sys.exit("DATATOURISME_API_KEY absente : ajoutez-la dans les secrets du depot GitHub.")
    params = {"geo_distance": f"{LAT},{LON},{RAYON}", "lang": "fr", "page_size": "100", "page": "1"}
    url = BASE + "?" + urllib.parse.urlencode(params)
    today = date.today().isoformat()
    vus, out, pages, diag = set(), [], 0, True
    while url and pages < MAX_PAGES:
        pages += 1
        status, data = fetch(url, key)
        key_obj, objs = objects_of(data)
        if diag:
            diag = False
            print("=== DIAGNOSTIC (1re page) ===")
            print("HTTP:", status)
            print("cles de la reponse:", list(data)[:12] if isinstance(data, dict) else type(data).__name__)
            print("objets trouves sous la cle:", key_obj, "->", len(objs))
            if objs and isinstance(objs[0], dict):
                print("cles du 1er objet:", list(objs[0])[:40])
                print("1er objet (extrait):", json.dumps(objs[0], ensure_ascii=False)[:1800])
            else:
                print("reponse (extrait):", json.dumps(data, ensure_ascii=False)[:1800])
            print("=== FIN DIAGNOSTIC ===")
        for o in objs:
            if not isinstance(o, dict):
                continue
            try:
                titre = deep_label(o, "rdfs:label", "label", "schema:name", "name", "title")
                deb, fin = dates_of(o)
                if not titre or not deb or fin < today or deb > HORIZON:
                    continue
                k = (titre.lower(), deb)
                if k in vus:
                    continue
                vus.add(k)
                out.append({"id": "dt" + str(len(out) + 1), "type": categorize(titre, o),
                            "titre": titre[:80], "deb": deb, "fin": fin,
                            "lieu": city_of(o)[:80], "url": url_of(o)})
            except Exception as e:
                print("objet ignore:", e)
        meta = data.get("meta") or {}
        nxt = meta.get("next") or (data.get("hydra:view") or {}).get("hydra:next")
        url = nxt if nxt and nxt != url else None
    out.sort(key=lambda v: (v["deb"], v["titre"]))
    FICHIER.write_text(json.dumps({"maj": today, "source": "DATAtourisme",
                                   "licence": "Licence Ouverte Etalab 2.0", "evenements": out},
                                  ensure_ascii=False, indent=1), "utf-8")
    print(f"{len(out)} animations ecrites ({pages} page(s) lue(s)).")


if __name__ == "__main__":
    main()
