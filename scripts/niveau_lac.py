"""Relève la cote du lac des Settons publiée par la préfecture de la Nièvre
et l'ajoute à site/niveau-lac.json (une ligne par jour de relevé)."""
import html, json, re, sys, urllib.request
from datetime import date
from pathlib import Path

URL = "https://www.nievre.gouv.fr/Actualites/Barrage-des-Settons/Suivi-des-cotes-lac-lac-des-Settons"
FICHIER = Path(__file__).resolve().parent.parent / "site" / "niveau-lac.json"


def lire(page):
    t = html.unescape(re.sub(r"<[^>]+>", " ", page))
    t = re.sub(r"\s+", " ", t)
    m = re.search(r"cote (?:du )?lac le (\d{1,2})/(\d{1,2})/(\d{4})(?: à (\d{1,2}) ?h ?(\d{2}))? ?: ?(\d{1,2})[.,](\d{1,2}) ?m", t, re.I)
    if not m:
        raise ValueError("cote introuvable : la page de la préfecture a peut-être changé")
    j, mo, a, h, mn, ent, dec = m.groups()
    r = {"date": date(int(a), int(mo), int(j)).isoformat()}
    if h:
        r["heure"] = f"{int(h):02d}h{mn}"
    r["cote"] = float(f"{ent}.{dec}")
    if not 1 <= r["cote"] <= 25:
        raise ValueError(f"cote invraisemblable : {r['cote']}")
    suite = t[m.end():m.end() + 400]
    for cle, fin in (("objectif", r"(?:de|par rapport à) la cote objectif"), ("moyenne", r"(?:de|par rapport à) la cote moyenne")):
        e = re.search(r"(moins|plus) (?:de )?(\d+) ?cm " + fin, suite, re.I)
        if e:
            r[cle] = int(e[2]) * (-1 if e[1].lower() == "moins" else 1)
    return r


def main():
    req = urllib.request.Request(URL, headers={"User-Agent": "calendrier-chalet-settons (usage familial)"})
    with urllib.request.urlopen(req, timeout=60) as rep:
        r = lire(rep.read().decode("utf-8", "replace"))
    d = json.loads(FICHIER.read_text("utf-8"))
    par_jour = {x["date"]: x for x in d["releves"]}
    par_jour[r["date"]] = r
    lignes = ",\n".join("    " + json.dumps(par_jour[k], ensure_ascii=False) for k in sorted(par_jour))
    FICHIER.write_text('{\n  "releves": [\n' + lignes + "\n  ]\n}\n", "utf-8")
    print("Relevé :", r)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        sys.exit(f"Échec du relevé : {e}")
