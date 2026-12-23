import os
import json
from supabase import create_client

SUPABASE_URL = os.environ["SUPABASE_URL"]
SUPABASE_KEY = os.environ["SUPABASE_KEY"]

supabase = create_client(SUPABASE_URL, SUPABASE_KEY)

def hirek_exportalasa():
    valasz = supabase.table("hirek").select("*").order("id", desc=True).execute()
    
    fix_hirek = []
    for sor in valasz.data:
        fix_hirek.append({
            "id": int(sor.get("id", 0)),
            "letrehozva": str(sor.get("created_at") or ""),
            "cim": str(sor.get("cim") or "").strip(),
            "osszefoglalo": str(sor.get("osszefoglalo") or "").strip(),
            "kategoria": str(sor.get("kategoria") or sor.get("kategória") or "Általános").strip(),
            "forras_url": str(sor.get("forras_url") or sor.get("forrás_url") or "").strip()
        })

    fajlnev = "hirek.json"
    with open(fajlnev, "w", encoding="utf-8") as f:
        json.dump(fix_hirek, f, ensure_ascii=False, indent=2)

    with open(fajlnev, "rb") as f:
        supabase.storage.from_("export").upload(
            path="hirek.json",
            file=f,
            file_options={"content-type": "application/json", "upsert": "true"}
        )
    print(f"KÉSZ! {len(fix_hirek)} hír szigorú formátumban exportálva és feltöltve.")

def programok_exportalasa():
    valasz = supabase.table("programok").select("*").order("id", desc=True).execute()
    
    fix_programok = []
    for sor in valasz.data:
        fix_programok.append({
            "id": int(sor.get("id", 0)),
            "letrehozva": str(sor.get("created_at") or ""),
            "cim": str(sor.get("cim") or "").strip(),
            "datum": str(sor.get("datum") or "Aktuális").strip(),
            "telepules": str(sor.get("telepules") or "Balaton").strip(),
            "kategoria": str(sor.get("kategoria") or "Egyéb").strip(),
            "leiras": str(sor.get("leiras") or "").strip(),
            "forras_url": str(sor.get("forras_url") or "").strip()
        })

    fajlnev = "programok.json"
    with open(fajlnev, "w", encoding="utf-8") as f:
        json.dump(fix_programok, f, ensure_ascii=False, indent=2)

    with open(fajlnev, "rb") as f:
        supabase.storage.from_("export").upload(
            path="programok.json",
            file=f,
            file_options={"content-type": "application/json", "upsert": "true"}
        )
    print(f"KÉSZ! {len(fix_programok)} program szigorú formátumban exportálva és feltöltve.")

hirek_exportalasa()
programok_exportalasa()
