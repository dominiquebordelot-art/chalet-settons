"""Recupere les fetes et manifestations autour du lac des Settons via l'API
DATAtourisme et les ecrit dans site/evenements.json (lu par la page).

Cle API via la variable d'environnement DATATOURISME_API_KEY (secret GitHub) :
jamais affichee.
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
    """Rend la meilleure chaine d'une valeur (texte, liste, ou dict {@fr:...})."""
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
        for k, val in v.items(): # toute cle de langue @xx
            if isinstance(k, str) and k.startswith("@") and len(k) == 3:
                s = pick(val)
                if s:
                    return s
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
    """Debut/fin a partir des creneaux datatourisme. Rend ('','') si non date."""
    debs, fins = [], []
    cand = first(obj, "takesPlaceAt", "schema:takesPlaceAt", "nextOpeningDates",
                 "openingHoursSpecification")
    if isinstance(cand, dict):
        cand = [cand]
    if isinstance(cand, list):
        for p in cand:
            if not isinstance(p, dict):
                continue
            d = isodate(pick(first(p, "startDate", "schema:startDate", "validFrom")))
            f = isodate(pick(first(p, "endDate", "schema:endDate", "validThrough"))) or d
            if d:
                debs.append(d)
                fins.append(f or d)
    if not debs:
        d = isodate(pick(first(obj, "startDate", "schema:startDate")))
        f = isodate(pick(first(obj, "endDate", "schema:endDate"))) or d
        if d:
            debs.append(d)
            fins.append(f)
    if not debs:
        return "", ""
    return min(debs), max(fins)


def city_of(obj):
    loc = first(obj, "isLocatedAt", "schema:location")
    if isinstance(loc, list):
        loc = loc[0] if loc else None
    if isinstance(loc, dict):
        addr = first(loc, "address", "schema:address")
        if isinstance(addr, list):
            addr = addr[0] if addr else None
        if isinstance(addr, dict):
            c = pick(first(addr, "addressLocality", "schema:addressLocality"))
            if c:
                return c
            city = first(addr, "hasAddressCity")
            if isinstance(city, list):
                city = city[0] if city else None
            if isinstance(city, dict):
                return deep_label(city, "label", "rdfs:label", "name")
    return ""


def url_of(obj):
    sources = [obj]
    for k in ("hasContact", "hasBookingContact", "hasBeenCreatedBy"):
        c = first(obj, k)
        if isinstance(c, list):
            sources += [x for x in c if isinstance(x, dict)]
        elif isinstance(c, dict):
            sources.append(c)
    for s in sources:
        for k in ("homepage", "foaf:homepage", "schema:url", "url", "hasRelatedWebPage"):
            u = pick(first(s, k))
            if isinstance(u, str) and u.startswith("http"):
                return u
    return ""


KW = [("broc", ("vide-grenier", "vide grenier", "brocante", "puces", "troc", "deballage")),
      ("marche", ("marché", "marche de noel", "marché de noël", "marche hebdo")),
      ("foire", ("foire", "salon", "comice")),
      ("fete", ("fête", "festival", "fete", "concert", "animation", "feu d", "bal"))]
TYPE_TOKENS = [("broc", ("FleaMarket", "GarageSale", "Brocante")),
               ("foire", ("FairOrShow", "TradeFair", "Fair", "Exhibition")),
               ("marche", ("Market",)),
               ("fete", ("Festival", "Celebration", "ShowEvent", "LocalAnimation",
                         "SportsEvent", "Concert", "TheaterEvent"))]


def types_of(obj):
    t = first(obj, "type", "@type", "rdf:type", "types")
    if isinstance(t, str):
        return t
    if isinstance(t, list):
        return " ".join(pick(x) if isinstance(x, dict) else str(x) for x in t)
    if isinstance(t, dict):
        return pick(t)
    return ""


def categorize(titre, obj):
    low = titre.lower()
    for typ, kws in KW:
        if any(k in low for k in kws):
            return typ
    toks = types_of(obj)
    for typ, tks in TYPE_TOKENS:
        if any(tk in toks for tk in tks):
            return typ
    return "fete"


def fetch(url, key):
    req = urllib.request.Request(url, headers={
        "X-API-Key": key, "Accept": "application/json",
        "User-Agent": "calendrier-chalet-settons (usage familial)"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.status, json.loads(r.read().decode("utf-8", "replace"))


def main():
    key = os.environ.get("DATATOURISME_API_KEY", "").strip()
    if not key:
        sys.exit("DATATOURISME_API_KEY absente : ajoutez-la dans les secrets du depot.")
    params = {"geo_distance": f"{LAT},{LON},{RAYON}", "lang": "fr",
              "page_size": "100", "page": "1"}
    url = BASE + "?" + urllib.parse.urlencode(params)
    today = date.today().isoformat()
    vus, out, pages, premier = set(), [], 0, None
    while url and pages < MAX_PAGES:
        pages += 1
        _, data = fetch(url, key)
        objs = data.get("objects") if isinstance(data, dict) else None
        if not isinstance(objs, list):
            objs = []
        for o in objs:
            if not isinstance(o, dict):
                continue
            if premier is None:
                premier = o
            titre = deep_label(o, "label", "rdfs:label", "schema:name", "name", "title")
            deb, fin = dates_of(o)
            if not titre or not deb or fin < today or deb > HORIZON:
                continue
            cle = (titre.lower(), deb)
            if cle in vus:
                continue
            vus.add(cle)
            out.append({"id": "dt" + str(len(out) + 1), "type": categorize(titre, o),
                        "titre": titre[:90], "deb": deb, "fin": fin,
                        "lieu": city_of(o)[:80], "url": url_of(o)})
        meta = data.get("meta") or {}
        nxt = meta.get("next")
        url = nxt if nxt and nxt != url else None
    out.sort(key=lambda v: (v["deb"], v["titre"]))
    if not out and premier is not None: # aide au diagnostic si 0 resultat
        print("Aucun evenement date retenu. 1er objet (extrait):",
              json.dumps(premier, ensure_ascii=False)[:2500])
    FICHIER.write_text(json.dumps({"maj": today, "source": "DATAtourisme",
                                   "licence": "Licence Ouverte Etalab 2.0",
                                   "evenements": out}, ensure_ascii=False, indent=1), "utf-8")
    print(f"{len(out)} animations ecrites ({pages} page(s) lue(s)).")


if __name__ == "__main__":
    main()
