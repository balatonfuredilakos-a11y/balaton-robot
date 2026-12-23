import os
import requests
from bs4 import BeautifulSoup
import pandas as pd
import json
import time
from openai import OpenAI
from supabase import create_client

OPENAI_API_KEY = os.environ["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"]
SUPABASE_URL = os.environ["SUPABASE_URL"]
SUPABASE_KEY = os.environ["SUPABASE_KEY"]

client = OpenAI(api_key=OPENAI_API_KEY)
supabase = create_client(SUPABASE_URL, SUPABASE_KEY)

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
    except Exception:
        return None

def programok_kinyerese_ai(forras_nev, url, telepules_alap, szoveg, gyerek_fokusz=False):
    extra_utasitas = ""
    if gyerek_fokusz:
        extra_utasitas = "Kifejezetten GYEREK- és CSALÁDI programokat, állandó vagy időszaki gyerekbarát élményeket keress, és a kategória legyen: 'Gyerekprogram'!"
        
    prompt = f"""
    Elemezd az alábbi weboldal ({forras_nev} - {url}) szövegét, és gyűjtsd ki belőle az összes közelgő vagy aktuális BALATONI (vagy Balaton-felvidéki, Veszprém/Hévíz/Zalakaros környéki) programot, rendezvényt, koncertet, fesztivált vagy túrát!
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
          "leiras": "Rövid, 1-2 mondatos kedvcsináló összefoglaló magyarul."
        }}
      ]
    }}
    Ha nincs egyetlen balatoni program sem a szövegben, adj vissza üres listát: {{"programok": []}}.

    Weboldal szövege:
    {szoveg}
    """
    try:
        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
            temperature=0.2
        )
        return json.loads(response.choices[0].message.content).get("programok", [])
    except Exception:
        return []

def excel_feldolgozasa(fajlnev, gyerek_fokusz=False):
    if not os.path.exists(fajlnev):
        print(f"A fájl nem található: {fajlnev}")
        return 0
        
    osszes_uj = 0
    munkalapok = pd.read_excel(fajlnev, sheet_name=None)
    
    for lap_nev, df in munkalapok.items():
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
            
            szoveg = szoveg_kinyerese(url)
            if not szoveg:
                continue
                
            if not telepules and not any(szo in szoveg.lower() for szo in BALATON_KULCSSZAVAK):
                continue
                
            talalt_programok = programok_kinyerese_ai(nev, url, telepules, szoveg, gyerek_fokusz)
            for prog in talalt_programok:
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
                    osszes_uj += 1
                except Exception:
                    pass
            time.sleep(0.4)
    return osszes_uj

uj_altalanos = excel_feldolgozasa("forrasok.xlsx", gyerek_fokusz=False)
uj_gyerek = excel_feldolgozasa("gyerek_forrasok.xlsx", gyerek_fokusz=True)
print(f"KÉSZ! Összesen {uj_altalanos + uj_gyerek} program frissítve (ebből gyerekprogram: {uj_gyerek}).")
