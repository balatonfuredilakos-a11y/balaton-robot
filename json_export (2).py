import os
import json
from datetime import datetime, timezone
from supabase import create_client

SUPABASE_URL = os.environ["SUPABASE_URL"]
SUPABASE_KEY = os.environ["SUPABASE_KEY"]

supabase = create_client(SUPABASE_URL, SUPABASE_KEY)


def feltoltes(fajlnev):
    with open(fajlnev, "rb") as f:
        supabase.storage.from_("export").upload(
            path=fajlnev,
            file=f,
            file_options={"content-type": "application/json", "upsert": "true"},
        )


def hirek_exportalasa():
    valasz = supabase.table("hirek").select("*").order("id", desc=True).execute()
    fix_hirek = []
    for sor in valasz.data:
        fix_hirek.append({
            "id": int(sor.get("id", 0)),
            "letrehozva": str(sor.get("created_at") or ""),
            "cim": str(sor.get("cim") or "").strip(),
            "osszefoglalo": str(sor.get("osszefoglalo") or "").strip(),
            "kategoria": str(sor.get("kategoria") or "Általános").strip(),
            "forras_url": str(sor.get("forras_url") or "").strip(),
        })
    with open("hirek.json", "w", encoding="utf-8") as f:
        json.dump(fix_hirek, f, ensure_ascii=False, indent=2)
    feltoltes("hirek.json")
    print(f"KÉSZ! {len(fix_hirek)} hír exportálva.")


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
            "forras_url": str(sor.get("forras_url") or "").strip(),
        })
    with open("programok.json", "w", encoding="utf-8") as f:
        json.dump(fix_programok, f, ensure_ascii=False, indent=2)
    feltoltes("programok.json")
    print(f"KÉSZ! {len(fix_programok)} program exportálva.")


def szabvanyos_export(fajlnev, kiadas):
    anyagok = (
        supabase.table("anyagok")
        .select("*, kategoriak(nev,azonosito), forrasok(nev,tipus)")
        .order("bekerult_at", desc=True)
        .execute()
        .data
        or []
    )
    kapcsolatok = (
        supabase.table("anyag_telepulesek")
        .select("anyag_id, elsodleges, telepulesek(id,nev,slug,hir8230)")
        .execute()
        .data
        or []
    )
    telepulesek_anyagonkent = {}
    for kapcsolat in kapcsolatok:
        telepules = kapcsolat.get("telepulesek") or {}
        telepulesek_anyagonkent.setdefault(kapcsolat["anyag_id"], []).append({
            "id": telepules.get("id"),
            "nev": telepules.get("nev"),
            "slug": telepules.get("slug"),
            "hir8230": telepules.get("hir8230"),
            "elsodleges": kapcsolat.get("elsodleges"),
        })

    tetelek = []
    for anyag in anyagok:
        telepulesek = telepulesek_anyagonkent.get(anyag["id"], [])
        if kiadas == "hir8230" and not any(t["hir8230"] for t in telepulesek):
            continue
        if kiadas == "balanews" and not telepulesek:
            continue
        if anyag.get("kivetel_balanews") and kiadas == "balanews":
            continue
        if anyag.get("kivetel_hir8230") and kiadas == "hir8230":
            continue
        kategoria = anyag.get("kategoriak") or {}
        forras = anyag.get("forrasok") or {}
        tetelek.append({
            "id": anyag["id"],
            "tipus": anyag.get("tipus"),
            "cim": anyag.get("cim"),
            "lead": anyag.get("lead"),
            "osszefoglalo": anyag.get("osszefoglalo"),
            "torzs": anyag.get("torzs"),
            "kategoria_id": anyag.get("kategoria_id"),
            "kategoria_nev": kategoria.get("nev"),
            "kategoria_azonosito": kategoria.get("azonosito"),
            "telepulesek": telepulesek,
            "forras_nev": forras.get("nev"),
            "forras_tipus": forras.get("tipus"),
            "forras_url": anyag.get("forras_url"),
            "forras_megjelent_at": anyag.get("forras_megjelent_at"),
            "bekerult_at": anyag.get("bekerult_at"),
            "frissult_at": anyag.get("frissult_at"),
            "allapot": anyag.get("allapot"),
            "jogallas": anyag.get("jogallas"),
            "kep_url": anyag.get("kep_url"),
            "kep_jog": anyag.get("kep_jog"),
            "kiemelt": anyag.get(
                "kiemelt_hir8230" if kiadas == "hir8230" else "kiemelt_balanews"
            ),
            "esemeny_kezdes": anyag.get("esemeny_kezdes"),
            "esemeny_vege": anyag.get("esemeny_vege"),
            "helyszin": anyag.get("helyszin"),
            "szervezo": anyag.get("szervezo"),
        })

    csomag = {
        "meta": {
            "schema_version": "2.0",
            "kiadas": kiadas,
            "exportalva": datetime.now(timezone.utc).isoformat(),
            "nyelv": "hu",
            "darab": len(tetelek),
        },
        "anyagok": tetelek,
    }
    with open(fajlnev, "w", encoding="utf-8") as f:
        json.dump(csomag, f, ensure_ascii=False, indent=2)
    feltoltes(fajlnev)
    print(f"KÉSZ! {len(tetelek)} szabványos anyag exportálva: {fajlnev}")


hirek_exportalasa()
programok_exportalasa()
szabvanyos_export("balanews.json", "balanews")
szabvanyos_export("hir8230.json", "hir8230")


def import_csomag_export():
    """Az informatikus REGIONAL AI NEWS ENGINE formátuma (schema_version 1)."""
    anyagok = (
        supabase.table("anyagok")
        .select("*, kategoriak(nev,azonosito), forrasok(nev,tipus)")
        .eq("allapot", "kozzetett")
        .order("bekerult_at", desc=True)
        .execute()
        .data
        or []
    )
    kapcsolatok = (
        supabase.table("anyag_telepulesek")
        .select("anyag_id, elsodleges, telepulesek(id,nev,slug,hir8230)")
        .execute()
        .data
        or []
    )
    telepulesek_anyagonkent = {}
    for kapcsolat in kapcsolatok:
        telepules = kapcsolat.get("telepulesek") or {}
        telepulesek_anyagonkent.setdefault(kapcsolat["anyag_id"], []).append(telepules)

    articles = []
    for anyag in anyagok:
        telepulesek = telepulesek_anyagonkent.get(anyag["id"], [])
        if not telepulesek:
            continue
        sites = []
        if not anyag.get("kivetel_balanews"):
            sites.append("balanews.hu")
        if any(t.get("hir8230") for t in telepulesek) and not anyag.get("kivetel_hir8230"):
            sites.append("hir8230.hu")
        if not sites:
            continue
        kategoria = anyag.get("kategoriak") or {}
        articles.append({
            "uuid": anyag["id"],
            "source_url": anyag.get("forras_url"),
            "title": anyag.get("cim"),
            "lead": anyag.get("lead") or anyag.get("osszefoglalo"),
            "body": anyag.get("torzs") or anyag.get("osszefoglalo"),
            "category": kategoria.get("nev"),
            "category_id": anyag.get("kategoria_id"),
            "region": "Balaton",
            "settlements": [t.get("nev") for t in telepulesek],
            "language": "hu",
            "published_at": anyag.get("bekerult_at"),
            "sites": sites,
            "type": anyag.get("tipus"),
            "event_start": anyag.get("esemeny_kezdes"),
            "event_end": anyag.get("esemeny_vege"),
            "venue": anyag.get("helyszin"),
            "organizer": anyag.get("szervezo"),
        })

    csomag = {"schema_version": 1, "articles": articles}
    with open("import-csomag.json", "w", encoding="utf-8") as f:
        json.dump(csomag, f, ensure_ascii=False, indent=2)
    feltoltes("import-csomag.json")
    print(f"KÉSZ! {len(articles)} anyag importcsomagban exportálva.")


import_csomag_export()
