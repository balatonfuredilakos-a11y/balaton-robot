import os
import requests
from bs4 import BeautifulSoup
import pandas as pd
import json
import re
import time

from datetime import datetime, timezone
from openai import OpenAI
from supabase import create_client
from szabvany import Szabvanyosito

SUPABASE_URL = os.environ["SUPABASE_URL"]
SUPABASE_KEY = os.environ["SUPABASE_KEY"]

# --- AI-kliensek -----------------------------------------------------------
# Elsődleges: Meta Model API, Muse Ember 1.1 (olcsó tömegmunka).
# Tartalék: OpenAI gpt-4o-mini, csak ha az Ember-hívás hibázik.
client = OpenAI(
    base_url="https://api.meta.ai/v1",
    api_key=os.environ["MODEL_API_KEY"],
)
tartalék_client = (
    OpenAI(api_key=os.environ["OPENAI_API_KEY"])
    if os.environ.get("OPENAI_API_KEY")
    else None
)
EMBER_MODELL = "muse-ember-1.1"
EMBER_GONDOLKODAS = "low"

supabase = create_client(SUPABASE_URL, SUPABASE_KEY)
szabvany = Szabvanyosito(supabase)

BALATON_KULCSSZAVAK = [
    "balaton", "füred", "siófok", "keszthely", "tihany", "badacsony",
    "almádi", "boglár", "lelle", "földvár", "szárszó", "szemes", "fenyves",
    "máriafürdő", "berény", "ederics", "györök", "vonyarc", "gyenesdiás",
    "hévíz", "zalakaros", "tapolca", "szigliget", "révfülöp", "zánka",
    "akali", "udvari", "örvényes", "asófő", "csopak", "paloznak", "alsóörs",
    "felsőörs", "lovas", "kenese", "fűzfő", "akarattya", "világos", "zamárdi",
    "szántód", "fonyód", "veszprém", "káli", "köveskál", "káptalantóti",
    "marcali", "ábrahámhegy", "balatonendréd", "balatoncsicsó", "pécsely",
    "monostorapáti", "kisapáti", "nemesgulács", "barnag", "herend", "kéthely",
    "kereki", "alsópáhok", "rezi", "salföld", "zalakomár", "dörgicse", "hegymagas",
    "nemesvita", "sármellék", "kapolcs", "mencshely"
]

latogatott_url_ek = set()

def szoveg_kinyerese(url):
    try:
        headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
        valasz = requests.get(url, headers=headers, timeout=10)
        valasz.raise_for_status()
        soup = BeautifulSoup(valasz.text, 'html.parser')
        for elem in soup(["script", "style", "nav", "footer", "header"]):
            elem.decompose()
        return soup.get_text(separator=' ', strip=True)[:12000]
    except Exception as e:
        print(f"   [LETOLTESI HIBA] {url}: {e}")
        return None

HONAPOK = {
    "januar": 1, "februar": 2, "marcius": 3, "aprilis": 4, "majus": 5,
    "junius": 6, "julius": 7, "augusztus": 8, "szeptember": 9,
    "oktober": 10, "november": 11, "december": 12,
}

def datum_ertelmezes(datum_szoveg: str | None) -> str | None:
    """Magyar dátumszöveg értelmezése ISO kezdéssé, ha az AI nem adott.

    Csak egyértelmű dátumot alakít át; bizonytalannál None marad,
    és a program ellenőrzésre kerül.
    """
    if not datum_szoveg:
        return None
    szoveg = str(datum_szoveg).lower()
    import unicodedata
    szoveg = unicodedata.normalize("NFKD", szoveg)
    szoveg = szoveg.encode("ascii", "ignore").decode("ascii")
    ora, perc = 0, 0
    ido = re.search(r"(\d{1,2})[:.](\d{2})", szoveg)
    if ido:
        ora, perc = int(ido.group(1)), int(ido.group(2))
    # 2026. december 24. vagy 2026 december 24
    talalat = re.search(r"(20\d{2})\.?\s+([a-z]+)\s+(\d{1,2})", szoveg)
    if talalat and talalat.group(2) in HONAPOK:
        ev, honap, nap = int(talalat.group(1)), HONAPOK[talalat.group(2)], int(talalat.group(3))
        return f"{ev:04d}-{honap:02d}-{nap:02d}T{ora:02d}:{perc:02d}:00+01:00"
    # 2026.12.24. vagy 2026-12-24
    talalat = re.search(r"(20\d{2})[.\-](\d{1,2})[.\-](\d{1,2})", szoveg)
    if talalat:
        ev, honap, nap = int(talalat.group(1)), int(talalat.group(2)), int(talalat.group(3))
        if 1 <= honap <= 12 and 1 <= nap <= 31:
            return f"{ev:04d}-{honap:02d}-{nap:02d}T{ora:02d}:{perc:02d}:00+01:00"
    return None

def programok_kinyerese_ai(forras_nev, url, telepules_alap, szoveg, gyerek_fokusz=False):
    extra_utasitas = ""
    if gyerek_fokusz:
        extra_utasitas = "Kifejezetten GYEREK- és CSALÁDI programokat, állandó vagy időszaki gyerekbarát élményeket keress, és a kategória legyen: 'Gyerekprogram'!"

    prompt = f"""
    A mai dátum: {datetime.now(timezone.utc):%Y-%m-%d}. Elemezd az alábbi weboldal ({forras_nev} - {url}) szövegét, és gyűjtsd ki belőle az összes közelgő vagy aktuális BALATONI (vagy Balaton-felvidéki, Veszprém/Hévíz/Zalakaros környéki) programot, rendezvényt, koncertet, fesztivált vagy túrát! CSAK olyan programot adj vissza, amely ma vagy a jövőben lesz. Már lezajlott, lejárt programot NE adj vissza, akkor sem, ha az oldalon még szerepel!
    {extra_utasitas}
    Ha a forrás alapértelmezett települése meg van adva ({telepules_alap}), és a programnál nincs külön város írva, használd azt.
    Csak valódi, konkrét programokat vagy élményhelyszíneket adj vissza (szálláshirdetéseket hagyd ki!).

    Válaszolj KIZÁRÓLAG egy érvényes JSON objektummal az alábbi formátumban:
    {{
      "programok": [
        {{
          "cim": "Program pontos neve",
          "datum": "Dátum és időpont (ha nincs pontos vagy állandó helyszín, írd: Állandó / Aktuális)",
          "telepules": "Település neve (pl. Balatonfüred)",
          "kategoria": "Válassz egyet: Gyerekprogram, Koncert, Fesztivál, Gasztronómia, Családi, Kultúra, Sport, Túra, Egyéb",
          "leiras": "Rövid, 1-2 mondatos kedvcsináló összefoglaló magyarul.",
          "kezdes": "Kezdés ISO formátumban, pl. 2026-12-24T18:00:00+01:00, ha nem ismert: null",
          "vege": "Befejezés ISO formátumban, ha nem ismert: null",
          "helyszin": "Pontos helyszín, ha ismert, különben üres",
          "szervezo": "Szervező, ha ismert, különben üres"
        }}
      ]
    }}
    Ha nincs egyetlen balatoni program sem a szövegben, adj vissza üres listát: {{"programok": []}}.

    Weboldal szövege:
    {szoveg}
    """
    try:
        response = client.responses.create(
            model=EMBER_MODELL,
            reasoning={"effort": EMBER_GONDOLKODAS},
            input=[{"role": "user", "content": prompt}],
            text={"format": {"type": "json_object"}},
        )
        return json.loads(response.output_text).get("programok", [])
    except Exception as e:
        print(f"   [EMBER HIBA, tartalék OpenAI] {forras_nev} ({url}): {e}")
        if tartalék_client is None:
            return []
    try:
        response = tartalék_client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
            temperature=0.2
        )
        return json.loads(response.choices[0].message.content).get("programok", [])
    except Exception as e:
        print(f"   [AI HIBA] {forras_nev} ({url}): {e}")
        return []

def excel_feldolgozasa(fajlnev, gyerek_fokusz=False):
    if not os.path.exists(fajlnev):
        print(f"A fájl nem található: {fajlnev}")
        return 0

    osszes_uj = 0
    munkalapok = pd.read_excel(fajlnev, sheet_name=None)

    feldolgozott_forras = 0
    for lap_nev, df in munkalapok.items():
        if lap_nev != "MASTER":
            continue
        print(f"--- Fájl: {fajlnev} | Munkalap: {lap_nev} ---")
        for _, sor in df.iterrows():
            url = str(sor.get("Forrás URL") or sor.get("Weboldal") or sor.get("URL") or "").strip()
            nev = str(sor.get("Forrás neve") or sor.get("Név") or "").strip()
            telepules = str(sor.get("Település") or "").strip()

            if telepules == "nan":
                telepules = ""
            if not url or not url.startswith("http"):
                continue
            if any(k in url.lower() for k in ["facebook.com", "instagram.com", "youtube.com"]):
                continue
            if url in latogatott_url_ek:
                continue
            latogatott_url_ek.add(url)

            if feldolgozott_forras >= 25:
                print("   [LIMIT] Ebben a futásban 25 forrás feldolgozva.")
                return osszes_uj
            feldolgozott_forras += 1
            print(f" -> Forrás {feldolgozott_forras}/25: {nev or url}")
            szoveg = szoveg_kinyerese(url)
            if not szoveg:
                continue

            if not telepules and not any(szo in szoveg.lower() for szo in BALATON_KULCSSZAVAK):
                continue

            talalt_programok = programok_kinyerese_ai(nev, url, telepules, szoveg, gyerek_fokusz)
            print(f"    Talált program: {len(talalt_programok)}")
            for prog in talalt_programok:
                if not prog.get("kezdes"):
                    prog["kezdes"] = datum_ertelmezes(prog.get("datum"))
                # Lejárt program be sem kerül az adatbázisba.
                vege_szoveg = prog.get("vege") or prog.get("kezdes")
                if vege_szoveg:
                    try:
                        vege_ido = datetime.fromisoformat(
                            str(vege_szoveg).replace("Z", "+00:00")
                        )
                        if vege_ido.tzinfo is None:
                            vege_ido = vege_ido.replace(tzinfo=timezone.utc)
                        if vege_ido < datetime.now(timezone.utc):
                            print(f"   [LEJART, KIHAGYVA] {prog['cim']} ({vege_szoveg})")
                            continue
                    except ValueError:
                        pass
                egyedi_url = f"{url}#{prog['cim'][:30].replace(' ', '_')}"
                kategoria = "Gyerekprogram" if gyerek_fokusz else prog["kategoria"]
                adat = {
                    "cim": prog["cim"],
                    "datum": prog["datum"],
                    "telepules": prog["telepules"] or telepules or "Balaton",
                    "kategoria": kategoria,
                    "leiras": prog["leiras"],
                    "forras_url": egyedi_url
                }
                try:
                    supabase.table("programok").upsert(adat, on_conflict="forras_url").execute()
                    eredmeny = szabvany.mentes(
                        tipus="program",
                        cim=prog["cim"],
                        osszefoglalo=prog["leiras"],
                        kategoria_szoveg=kategoria,
                        telepules_nevek=[adat["telepules"]],
                        forras_url=url,
                        forras_nev=nev or url,
                        forras_tipus="programforras",
                        esemeny_kezdes=prog.get("kezdes"),
                        esemeny_vege=prog.get("vege"),
                        helyszin=prog.get("helyszin") or None,
                        szervezo=prog.get("szervezo") or None,
                        nyers={"regi_datum": prog["datum"], "regi_kategoria": kategoria},
                        automatikus_kozzetetes=True,
                    )
                    print(f"   [PROGRAM] {prog['cim']} | szabványos: {eredmeny.get('allapot')}")
                    osszes_uj += 1
                except Exception as e:
                    print(f"   [HIBA] Program mentése sikertelen: {prog.get('cim')} | {e}")
            time.sleep(0.4)
    return osszes_uj

uj_altalanos = excel_feldolgozasa("forrasok.xlsx", gyerek_fokusz=False)
uj_gyerek = excel_feldolgozasa("gyerek_forrasok.xlsx", gyerek_fokusz=True)
print(f"KÉSZ! Összesen {uj_altalanos + uj_gyerek} program frissítve (ebből gyerekprogram: {uj_gyerek}).")
