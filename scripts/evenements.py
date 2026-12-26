"""Récupère les fêtes et manifestations autour du lac des Settons via l'API
DATAtourisme et les écrit dans site/evenements.json (lu par la page).

La clé API (gratuite, à demander sur https://www.datatourisme.fr/utiliser-les-donnees/)
est fournie par la variable d'environnement DATATOURISME_API_KEY, stockée comme
secret du dépôt GitHub : elle n'apparaît jamais dans le code ni sur la page.

Première version : le format exact des objets de l'API peut varier ; le script
est tolérant et n'écrit que ce qu'il reconnaît. En cas de doute, envoyer un
exemple de réponse pour affiner la correspondance des champs.
"""
import json, os, re, sys, urllib.parse, urllib.request
from datetime import date, timedelta
from pathlib import Path

LAT, LON, RAYON = 47.185, 4.065, "30km"
DEPTS = "58,21,71,89"               # Nièvre + Côte-d'Or + Saône-et-Loire + Yonne
BASE = "https://api.datatourisme.fr/v1/entertainmentAndEvent"
FICHIER = Path(__file__).resolve().parent.parent / "site" / "evenements.json"
HORIZON = date.today() + timedelta(days=430)   # ~14 mois
MAX_PAGES = 15


def pick(v):
    """Extrait une chaîne lisible d'un champ qui peut être str, dict ou liste."""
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
    for k in ("hasBookingContact", "hasContact", "foaf:homepage", "schema:url", "url", "mainRepresentation"):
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
        out = [pick(x) if isinstance(x, (dict,)) else str(x) for x in t]
    elif isinstance(t, dict):
        out = [pick(t)]
    return " ".join(out)


def categorize(titre, obj):
    low = titre.lower()
    for typ, kws in KW:
        if any(k in low for k in kws):
            return typ
    toks = types_of(obj)
    for typ, tks in TYPE_TOKENS:
        if any(tk.lower() in toks.lower() for tk in tks):
            return typ
    return "fete"


def fetch(url, key):
    req = urllib.request.Request(url, headers={"X-API-Key": key, "Accept": "application/json",
                                               "User-Agent": "calendrier-chalet-settons (usage familial)"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def main():
    key = os.environ.get("DATATOURISME_API_KEY", "").strip()
    if not key:
        sys.exit("DATATOURISME_API_KEY absente : ajoutez-la dans les secrets du dépôt GitHub.")
    params = {
        "geo_distance": f"{LAT},{LON},{RAYON}",
        "filters": f"isLocatedAt.address.hasAddressCity.isPartOfDepartment.insee[in]={DEPTS}",
        "lang": "fr", "page_size": "100", "page": "1",
    }
    url = BASE + "?" + urllib.parse.urlencode(params)
    today = date.today().isoformat()
    vus, out, pages = set(), [], 0
    while url and pages < MAX_PAGES:
        pages += 1
        data = fetch(url, key)
        objs = data.get("objects") or data.get("member") or data.get("hydra:member") or []
        for o in objs:
            if not isinstance(o, dict):
                continue
            try:
                titre = deep_label(o, "rdfs:label", "label", "schema:name", "name", "title")
                deb, fin = dates_of(o)
                if not titre or not deb:
                    continue
                if fin < today or deb > HORIZON.isoformat():
                    continue
                typ = categorize(titre, o)
                lieu = city_of(o)
                k = (titre.lower(), deb)
                if k in vus:
                    continue
                vus.add(k)
                out.append({"id": "dt" + str(len(out) + 1), "type": typ, "titre": titre[:80],
                            "deb": deb, "fin": fin, "lieu": lieu[:80], "url": url_of(o)})
            except Exception as e:
                print("objet ignoré:", e)
        meta = data.get("meta") or {}
        nxt = meta.get("next") or (data.get("hydra:view") or {}).get("hydra:next")
        url = nxt if nxt and nxt != url else None
    out.sort(key=lambda v: (v["deb"], v["titre"]))
    FICHIER.write_text(json.dumps({"maj": today, "source": "DATAtourisme",
                                   "licence": "Licence Ouverte Etalab 2.0", "evenements": out},
                                  ensure_ascii=False, indent=1), "utf-8")
    print(f"{len(out)} animations écrites ({pages} page(s) lue(s)).")


if __name__ == "__main__":
    main()
