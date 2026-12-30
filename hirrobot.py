import os
import json
import random
import re
import unicodedata

from datetime import datetime, timedelta, timezone
import requests
import feedparser
from bs4 import BeautifulSoup
from pydantic import BaseModel
from openai import OpenAI
from supabase import create_client
from urllib.parse import urlparse, urljoin
from szabvany import Szabvanyosito

# --- AI-kliensek -----------------------------------------------------------
# Elsődleges: Meta Model API, Muse Ember 1.1 (olcsó tömegmunka).
# Tartalék: OpenAI gpt-4o-mini, csak ha az Ember-hívás hibázik,
# hogy a robot egy API-hiba miatt ne álljon le teljesen.
ai_kliens = OpenAI(
    base_url="https://api.meta.ai/v1",
    api_key=os.environ["MODEL_API_KEY"],
)
tartalék_kliens = (
    OpenAI(api_key=os.environ["OPENAI_API_KEY"])
    if os.environ.get("OPENAI_API_KEY")
    else None
)
EMBER_MODELL = "muse-ember-1.1"
# Alacsony gondolkodási szint: kategorizáláshoz és feldolgozáshoz elég,
# és így a legolcsóbb. Értékek: minimal / low / medium / high.
EMBER_GONDOLKODAS = "low"

adatbazis = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"])
szabvany = Szabvanyosito(adatbazis)

class FeldolgozottHir(BaseModel):
    cim: str
    lead: str
    osszefoglalo: str
    torzs: str
    kategoria: str
    # A forrás megjelenési dátuma ISO formátumban, ha a szövegből
    # egyértelműen kiderül; különben null. Kitalálni tilos.
    megjelent_datum: str | None = None

class OnkormanyzatiHirLista(BaseModel):
    hirek: list[FeldolgozottHir]

# Szigorú JSON-sémák az Ember strukturált válaszához
HIR_SCHEMA = {
    "type": "object",
    "properties": {
        "cim": {"type": "string"},
        "lead": {"type": "string"},
        "osszefoglalo": {"type": "string"},
        "torzs": {"type": "string"},
        "kategoria": {"type": "string"},
        "megjelent_datum": {"type": ["string", "null"]},
    },
    "required": ["cim", "lead", "osszefoglalo", "torzs", "kategoria", "megjelent_datum"],
    "additionalProperties": False,
}
ONKORMANYZATI_SCHEMA = {
    "type": "object",
    "properties": {
        "hirek": {"type": "array", "items": HIR_SCHEMA},
    },
    "required": ["hirek"],
    "additionalProperties": False,
}

def ai_feldolgozas(rendszer_utasitas: str, felhasznaloi_szoveg: str,
                   modell_osztály, schema: dict, schema_nev: str):
    """Strukturált AI-feldolgozás Emberrel, OpenAI-tartalékkal."""
    uzenetek = [
        {"role": "system", "content": rendszer_utasitas},
        {"role": "user", "content": felhasznaloi_szoveg},
    ]
    try:
        valasz = ai_kliens.responses.create(
            model=EMBER_MODELL,
            reasoning={"effort": EMBER_GONDOLKODAS},
            input=uzenetek,
            text={
                "format": {
                    "type": "json_schema",
                    "name": schema_nev,
                    "schema": schema,
                    "strict": True,
                }
            },
        )
        return modell_osztály.model_validate(json.loads(valasz.output_text))
    except Exception as e:
        print(f"   [EMBER HIBA, tartalék OpenAI] {e}")
        if tartalék_kliens is None:
            raise
        valasz = tartalék_kliens.responses.parse(
            model="gpt-4o-mini",
            input=uzenetek,
            text_format=modell_osztály,
        )
        return valasz.output_parsed

def telepulesek_betoltese():
    try:
        sorok = (
            adatbazis.table("telepulesek")
            .select("nev,slug,hir8230")
            .order("nev")
            .execute()
            .data
            or []
        )
        if sorok:
            return sorok
    except Exception as e:
        print(f"[HIBA] Települések betöltése sikertelen: {e}")
    return [{"nev": "Balatonfüred", "slug": "balatonfured", "hir8230": True}]


TELEPULES_SOROK = telepulesek_betoltese()
TELEPULESEK = [sor["nev"] for sor in TELEPULES_SOROK]
ONKORMANYZATI_OLDALAK = {
    sor["nev"]: f"https://{sor['slug']}.hu" for sor in TELEPULES_SOROK
}
# Ismert eltérések a településnév-alapú domainhez képest
ONKORMANYZATI_OLDALAK.update({
    "Balatonfüred": "https://balatonfured.hu",
    "Alsóörs": "https://alsoors.hu",
    "Felsőörs": "https://felsoors.hu",
})

PORTAL_RSS_EK = [
    "https://hirbalaton.hu",
    "https://balatontipp.hu",
    "https://likebalaton.hu",
    "https://veol.hu",
    "https://sonline.hu",
    "https://zaol.hu",
    "https://vehir.hu"
]

def feloldott_link(url: str) -> str:
    """Google Hírek átirányító link feloldása a kiadó saját cikkoldalára.

    Ha a feloldás nem sikerül, az eredeti link marad, és az anyag
    ellenőrzésre kerül a nem közvetlen forráslink miatt.
    """
    if "news.google." not in urlparse(url).netloc:
        return url
    # A Google Hírek linkje kódolt, egyszerű átirányítás-követéssel
    # nem oldódik fel; erre való a googlenewsdecoder csomag.
    try:
        from googlenewsdecoder import gnewsdecoder
        eredmeny = gnewsdecoder(url, interval=1)
        if eredmeny.get("status") and eredmeny.get("decoded_url"):
            return eredmeny["decoded_url"]
    except Exception as hiba:
        print(f" [LINKFELOLDÁS HIBA] {url}: {hiba}")
    try:
        valasz = requests.get(
            url,
            timeout=10,
            allow_redirects=True,
            headers={"User-Agent": "Mozilla/5.0"},
        )
        vegso = valasz.url
        if vegso and "news.google." not in urlparse(vegso).netloc:
            return vegso
    except Exception as hiba:
        print(f" [LINKFELOLDÁS HIBA] {url}: {hiba}")
    return url

def mar_letezik_e(url_vagy_azonosito: str) -> bool:
    eredmeny = adatbazis.table("hirek").select("id").eq("forras_url", url_vagy_azonosito).execute()
    return len(eredmeny.data) > 0

def cikk_feldolgozasa_ai_val(nyers_cim: str, nyers_szoveg: str, telepules_tipp: str = "") -> FeldolgozottHir:
    return ai_feldolgozas(
        rendszer_utasitas=(
            "Te a HÍR8230.hu és a BalaNews szerkesztője vagy. Önálló, forrásalapú "
            "hírfeldolgozást készíts, ne cikkátírást. Először csak a tényeket "
            "vond ki: ki, mit, mikor, hol, miért, hogyan, milyen következménnyel. "
            "A cím legyen 100%-ban egyedi megfogalmazású, informatív és "
            "figyelemfelkeltő, de ne hasonlítson nagyon az eredeti címre, és ne "
            "legyen félrevezető vagy szenzációhajhász. A lead legyen saját "
            "megfogalmazású, 200-250 karakter. Az összefoglaló 2-3 mondat. "
            "A cikktörzs önálló szerkezetű és megfogalmazású legyen, ne kövesse "
            "az eredeti mondat- és bekezdésszerkezetét, tilos a szinonimacserés "
            "átírás. A lényeges tényeket, számokat, neveket, dátumokat és "
            "helyszíneket pontosan őrizd meg. Ne találj ki információt, "
            "nyilatkozatot vagy háttéradatot. Idézetet csak indokolt esetben, "
            "idézőjelben adj. Google Discoverre alkalmas, világos, helyi "
            "vonatkozást kiemelő szöveget írj. Kategóriaként add meg a település "
            "nevét és a témát (pl. 'Balatonfüred - Közélet'). "
            f"A mai dátum: {datetime.now(timezone.utc):%Y-%m-%d}. "
            "A megjelent_datum mezőbe a forrás megjelenési dátumát írd ISO "
            "formátumban (pl. 2026-12-25), csak ha a szövegből egyértelműen "
            "kiderül; ha nem derül ki, null legyen, kitalálni tilos."
        ),
        felhasznaloi_szoveg=f"Település: {telepules_tipp}\nEredeti cím: {nyers_cim}\nSzöveg: {nyers_szoveg}",
        modell_osztály=FeldolgozottHir,
        schema=HIR_SCHEMA,
        schema_nev="feldolgozott_hir",
    )

def mentes_adatbazisba(hir: FeldolgozottHir, url: str, megjelent_at: str | None = None):
    url = feloldott_link(url)
    adat = {
        "cim": hir.cim,
        "osszefoglalo": hir.osszefoglalo,
        "kategoria": hir.kategoria,
        "forras_url": url
    }
    adatbazis.table("hirek").upsert(adat, on_conflict="forras_url").execute()
    telepules_nev = hir.kategoria.split(" - ")[0].strip()
    forras_nev = urlparse(url).netloc.replace("www.", "") or "Ismeretlen forrás"
    eredmeny = szabvany.mentes(
        tipus="hir",
        cim=hir.cim,
        lead=hir.lead,
        osszefoglalo=hir.osszefoglalo,
        torzs=hir.torzs,
        kategoria_szoveg=hir.kategoria,
        telepules_nevek=[telepules_nev],
        forras_url=url,
        forras_nev=forras_nev,
        forras_tipus="online",
        forras_megjelent_at=megjelent_at or hir.megjelent_datum,
        automatikus_kozzetetes=True,
    )
    print(f"   [MENTVE] ({hir.kategoria}) {hir.cim} | szabványos: {eredmeny.get('allapot')}")

def turizmus_mentes(hir: FeldolgozottHir, url: str, jelleg: str, megjelent_at: str | None = None):
    """Turizmus hír mentése 13. kategóriába, hazai/nemzetközi jelöléssel."""
    url = feloldott_link(url)
    adatbazis.table("hirek").upsert(
        {"cim": hir.cim, "osszefoglalo": hir.osszefoglalo,
         "kategoria": "Turizmus hírek", "forras_url": url},
        on_conflict="forras_url",
    ).execute()
    forras_nev = urlparse(url).netloc.replace("www.", "") or "Ismeretlen forrás"
    eredmeny = szabvany.mentes(
        tipus="hir",
        cim=hir.cim,
        lead=hir.lead,
        osszefoglalo=hir.osszefoglalo,
        torzs=hir.torzs,
        kategoria_id=13,
        telepules_nevek=[],
        forras_url=url,
        forras_nev=forras_nev,
        forras_tipus="online",
        forras_megjelent_at=megjelent_at or hir.megjelent_datum,
        automatikus_kozzetetes=False,
        turizmus_jelleg=jelleg,
    )
    print(f"   [TURIZMUS {jelleg}] {hir.cim} | szabványos: {eredmeny.get('allapot')}")

def onkormanyzat_olvasasa(telepules: str, url: str) -> int:
    mentve = 0
    try:
        valasz = requests.get(url, timeout=10, headers={"User-Agent": "Mozilla/5.0"})
        soup = BeautifulSoup(valasz.text, "html.parser")
        oldal_linkek = []
        for a in soup.find_all("a", href=True):
            href = urljoin(url, a["href"])
            szoveg = " ".join(a.get_text().split())
            if href.startswith("http") and szoveg and href.rstrip("/") != url.rstrip("/"):
                oldal_linkek.append((szoveg, href))
        for elem in soup(["script", "style", "nav", "footer"]):
            elem.decompose()
        nyers_szoveg = " ".join(soup.get_text().split())[:6000]

        ai_valasz = ai_feldolgozas(
            rendszer_utasitas=(
                f"Ez {telepules} önkormányzatának hivatalos weboldala. "
                f"A mai dátum: {datetime.now(timezone.utc):%Y-%m-%d}. "
                "Szedd ki belőle a legfrissebb, valódi helyi híreket, közleményeket "
                "vagy programokat (pl. ügyfélfogadás, áramszünet, pályázat, "
                "rendezvény), legfeljebb 2-t. CSAK olyat vegyél bele, amelynek a "
                "megjelenési dátuma az elmúlt 7 napban van, vagy a tartalma "
                "egyértelműen a következő napokra vonatkozik. Régi, hónapokkal "
                "vagy évekkel ezelőtti hírt NE vegyél bele, akkor sem, ha a "
                "főoldalon szerepel! Általános menüpontokat NE vegyél bele! "
                "A megjelent_datum mezőbe a megjelenés dátumát írd ISO "
                "formátumban, ha az oldalon szerepel; ha nem szerepel, null. "
                "Önálló feldolgozást készíts: 100%-ban egyedi cím, saját 200-250 karakteres "
                "lead, 2-3 mondatos összefoglaló, önálló cikktörzs. Ne másold az eredeti "
                "megfogalmazást, ne találj ki adatot. "
                f"A kategória legyen: '{telepules} - Önkormányzat'."
            ),
            felhasznaloi_szoveg=nyers_szoveg,
            modell_osztály=OnkormanyzatiHirLista,
            schema=ONKORMANYZATI_SCHEMA,
            schema_nev="onkormanyzati_hir_lista",
        )

        def normalizalt(szoveg: str) -> str:
            szoveg = unicodedata.normalize("NFKD", szoveg or "")
            szoveg = szoveg.encode("ascii", "ignore").decode("ascii").lower()
            return re.sub(r"[^a-z0-9]+", " ", szoveg)

        for hir in ai_valasz.hirek:
            cim_szavak = {
                szo for szo in normalizalt(hir.cim).split() if len(szo) > 3
            }
            legjobb_link = None
            legjobb_pont = 0
            for link_szoveg, href in oldal_linkek:
                # A link szövege és a cím (slug) része is számít,
                # ékezet nélkül összehasonlítva.
                jelolt = normalizalt(link_szoveg) + " " + normalizalt(urlparse(href).path)
                pont = sum(1 for szo in cim_szavak if szo in jelolt)
                if pont > legjobb_pont:
                    legjobb_pont = pont
                    legjobb_link = href
            egyedi_url = (
                legjobb_link
                if legjobb_link and legjobb_pont >= 2
                else f"{url}#{requests.utils.quote(hir.cim[:40])}"
            )
            if not mar_letezik_e(egyedi_url):
                mentes_adatbazisba(hir, egyedi_url)
                mentve += 1
    except Exception as e:
        print(f"   [INFO] {telepules} oldala nem érhető el most ({e})")
    return mentve

def rss_datum(entry) -> str | None:
    """RSS-bejegyzés megjelenési dátuma ISO formátumban, ha van."""
    parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    if not parsed:
        return None
    return datetime(*parsed[:6], tzinfo=timezone.utc).isoformat()


def regi_e(iso_datum: str | None, max_nap: int = 7) -> bool:
    if not iso_datum:
        return False
    try:
        ido = datetime.fromisoformat(iso_datum)
    except ValueError:
        return False
    return ido < datetime.now(timezone.utc) - timedelta(days=max_nap)


def teljes_hirgyujtes(max_uj_hir: int = 35):
    mentett_darab = 0

    print("=== 1. FÁZIS: Önkormányzati weblapok ellenőrzése (8 település) ===")
    kivalasztott_onk = random.sample(list(ONKORMANYZATI_OLDALAK.items()), min(15, len(ONKORMANYZATI_OLDALAK)))
    for telepules, url in kivalasztott_onk:
        if mentett_darab >= max_uj_hir:
            break
        print(f" -> {telepules} ({url}) vizsgálata...")
        mentett_darab += onkormanyzat_olvasasa(telepules, url)

    print("\n=== 2. FÁZIS: Google Hírek település-keresések ===")
    google_alap = "https://" + "news.google" + ".com/rss/search?q="
    kevert_telepulesek = random.sample(TELEPULESEK, len(TELEPULESEK))

    for telepules in kevert_telepulesek:
        if mentett_darab >= max_uj_hir:
            break
        kereso_szoveg = requests.utils.quote(f'"{telepules}" when:1d')
        rss_url = f"{google_alap}{kereso_szoveg}&hl=hu&gl=HU&ceid=HU:hu"
        feed = feedparser.parse(rss_url)

        for entry in feed.entries[:2]:
            if mentett_darab >= max_uj_hir or mar_letezik_e(entry.link):
                continue
            datum = rss_datum(entry)
            if regi_e(datum):
                print(f"   [REGI, KIHAGYVA] {entry.title} ({datum})")
                continue
            try:
                tiszta_szoveg = BeautifulSoup(entry.get("summary", ""), "html.parser").get_text()
                kesz_hir = cikk_feldolgozasa_ai_val(entry.title, tiszta_szoveg, telepules)
                mentes_adatbazisba(kesz_hir, entry.link, megjelent_at=datum)
                mentett_darab += 1
            except Exception as e:
                print(f"   [HIBA] {entry.title}: {e}")

    print("\n=== 3. FÁZIS: Balatoni és megyei portálok RSS-ei ===")
    for portal_url in PORTAL_RSS_EK:
        if mentett_darab >= max_uj_hir:
            break
        feed = feedparser.parse(portal_url)
        for entry in feed.entries[:10]:
            if mentett_darab >= max_uj_hir or mar_letezik_e(entry.link):
                continue
            datum = rss_datum(entry)
            if regi_e(datum):
                print(f"   [REGI, KIHAGYVA] {entry.title} ({datum})")
                continue
            tiszta_szoveg = BeautifulSoup(entry.get("summary", ""), "html.parser").get_text()
            teljes_tartalom = f"{entry.title} {tiszta_szoveg}".lower()
            talalt_telepules = next((t for t in TELEPULESEK if t.lower() in teljes_tartalom), "Balaton")
            if talalt_telepules != "Balaton" or "balaton" in teljes_tartalom:
                try:
                    kesz_hir = cikk_feldolgozasa_ai_val(entry.title, tiszta_szoveg, talalt_telepules)
                    mentes_adatbazisba(kesz_hir, entry.link, megjelent_at=datum)
                    mentett_darab += 1
                except Exception as e:
                    print(f"   [HIBA] {entry.title}: {e}")

    print("\n=== 4. FÁZIS: Turizmus hírek (hazai és nemzetközi) ===")
    turizmus_keresesek = [
        ("hazai", "turizmus Magyarország when:1d", "hu", "HU"),
        ("hazai", "Balaton turizmus szálloda when:1d", "hu", "HU"),
        ("nemzetkozi", "tourism travel industry news when:1d", "en", "US"),
        ("nemzetkozi", "UN Tourism travel trends when:2d", "en", "US"),
    ]
    turizmus_mentve = 0
    for jelleg, kereses, nyelv, orszag in turizmus_keresesek:
        if turizmus_mentve >= 8:
            break
        rss_url = (
            f"{google_alap}{requests.utils.quote(kereses)}"
            f"&hl={nyelv}&gl={orszag}&ceid={orszag}:{nyelv}"
        )
        feed = feedparser.parse(rss_url)
        for entry in feed.entries[:2]:
            if turizmus_mentve >= 8 or mar_letezik_e(entry.link):
                continue
            datum = rss_datum(entry)
            if regi_e(datum):
                continue
            try:
                tiszta_szoveg = BeautifulSoup(entry.get("summary", ""), "html.parser").get_text()
                kesz_hir = cikk_feldolgozasa_ai_val(
                    entry.title,
                    tiszta_szoveg + " [Turizmus hír: magyar nyelvű, önálló feldolgozást készíts, külföldi forrásnál fordítsd le a lényeget magyarra.]",
                    "Turizmus",
                )
                turizmus_mentes(kesz_hir, entry.link, jelleg, megjelent_at=datum)
                turizmus_mentve += 1
            except Exception as e:
                print(f"   [TURIZMUS HIBA] {entry.title}: {e}")
    mentett_darab += turizmus_mentve

    print(f"\n=== KÉSZ! Összesen {mentett_darab} új hír került a Supabase adatbázisba. ===")

teljes_hirgyujtes(max_uj_hir=35)
