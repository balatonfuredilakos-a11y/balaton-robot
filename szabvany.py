"""Közös szabványosító modul a BalaNews / HÍR8230 robotokhoz.

Használat:
    from szabvany import Szabvanyosito
    szabvany = Szabvanyosito(supabase)
    eredmeny = szabvany.mentes(
        tipus="hir",
        cim="...",
        osszefoglalo="...",
        kategoria_szoveg="Balatonfüred - Önkormányzat",
        telepules_nevek=["Balatonfüred"],
        forras_url="https://...",
        forras_nev="Balatonfüred Önkormányzat",
        forras_tipus="onkormanyzat",
    )

Szabályok:
- Egy anyag csak a 12 rögzített főkategória egyikét kaphatja.
- Település csak a telepulesek törzstáblából választható.
- Nem közvetlen forráslink, ismeretlen település vagy bizonytalan
  kategória esetén az anyag "ellenorzes" állapotba kerül.
- Közzététel csak közvetlen linkkel és településkapcsolattal történhet.
"""

from __future__ import annotations

import hashlib

from datetime import datetime, timedelta, timezone
import re
import unicodedata
from urllib.parse import urlparse


KATEGORIA_KULCSSZAVAK = [
    (1, ["onkormanyzat", "kozelet", "kepviselo", "polgarmester", "testulet"]),
    (2, ["kozlekedes", "utlezaras", "forgalom", "busz", "vonat", "komp"]),
    (3, ["biztonsag", "bunugy", "rendors", "tuzolt", "baleset", "traffipax"]),
    (4, ["kultura", "kulturalis", "program", "koncert", "fesztival", "kiallitas"]),
    (5, ["sport", "merkozes", "bajnoksag", "verseny"]),
    (6, ["gazdasag", "vallalkozas", "palyazat", "beruhazas", "munkahely"]),
    (7, ["turizmus", "vendeglatas", "szallas", "strand", "latogato"]),
    (8, ["boraszat", "gasztronomia", "bor", "etterem", "szuret"]),
    (9, ["oktatas", "csalad", "iskola", "ovoda", "gyerek"]),
    (10, ["kornyezet", "balaton viz", "vizallas", "termeszet", "hulladek"]),
    (11, ["egeszsegugy", "egeszseg", "orvos", "korhaz", "gyogyszertar"]),
    (12, ["kozerdeku", "ugyintezes", "hatarido", "felhivas"]),
]


def normalizalt_szoveg(szoveg: str | None) -> str:
    if not szoveg:
        return ""
    szoveg = unicodedata.normalize("NFKD", szoveg)
    szoveg = szoveg.encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"\s+", " ", szoveg).strip()


def kozvetlen_link(url: str | None) -> bool:
    """Igaz, ha a link valószínűleg közvetlen cikkoldalra mutat."""
    if not url:
        return False
    parsed = urlparse(url.strip())
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return False
    if "news.google." in parsed.netloc:
        return False
    # A főoldal + #cím típusú, robot által gyártott link nem közvetlen.
    if parsed.fragment and parsed.path in ("", "/"):
        return False
    if parsed.path in ("", "/") and not parsed.query:
        return False
    return True


def kategoria_azonositas(kategoria_szoveg: str | None, cim: str = "") -> int | None:
    szoveg = normalizalt_szoveg(f"{kategoria_szoveg or ''} {cim}")
    for kategoria_id, kulcsszavak in KATEGORIA_KULCSSZAVAK:
        if any(kulcsszo in szoveg for kulcsszo in kulcsszavak):
            return kategoria_id
    return None


def idopont_ertelmezes(ertek: str | None) -> datetime | None:
    """ISO időpont értelmezése; hibás vagy hiányzó értéknél None."""
    if not ertek:
        return None
    try:
        ido = datetime.fromisoformat(str(ertek).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if ido.tzinfo is None:
        ido = ido.replace(tzinfo=timezone.utc)
    return ido


# A hír forrásdátuma legfeljebb ennyi napos lehet, különben régi hírként
# be sem kerül az adatbázisba.
HIR_MAX_ELETKOR_NAP = 7


def tartalom_hash(forras_url: str | None, cim: str) -> str:
    alap = f"{(forras_url or '').strip()}|{normalizalt_szoveg(cim)}"
    return hashlib.md5(alap.encode("utf-8")).hexdigest()


class Szabvanyosito:
    def __init__(self, supabase):
        self.supabase = supabase
        sorok = (
            supabase.table("telepulesek")
            .select("id,nev,slug,hir8230")
            .execute()
            .data
            or []
        )
        self.telepulesek = {normalizalt_szoveg(s["nev"]): s for s in sorok}

    def telepules_kereses(self, nevek: list[str] | None) -> list[dict]:
        talalatok = []
        latott = set()
        for nev in nevek or []:
            # Régi formátum: "Balatonfüred - Önkormányzat"
            tiszta_nev = (nev or "").split(" - ")[0].strip()
            telepules = self.telepulesek.get(normalizalt_szoveg(tiszta_nev))
            if telepules and telepules["id"] not in latott:
                talalatok.append(telepules)
                latott.add(telepules["id"])
        return talalatok

    def forras_mentes(self, nev: str | None, tipus: str | None, url: str | None):
        if not nev:
            return None, False
        parsed = urlparse(url or "")
        alap_url = f"{parsed.scheme}://{parsed.netloc}" if parsed.netloc else None
        meglevo = (
            self.supabase.table("forrasok")
            .select("id,megbizhato")
            .eq("nev", nev)
            .eq("alap_url", alap_url)
            .limit(1)
            .execute()
            .data
        )
        if meglevo:
            return meglevo[0]["id"], bool(meglevo[0].get("megbizhato"))
        megbizhato = tipus in ("onkormanyzat", "hivatalos", "hatosag")
        uj = (
            self.supabase.table("forrasok")
            .insert({
                "nev": nev,
                "tipus": tipus or "egyeb",
                "alap_url": alap_url,
                "megbizhato": megbizhato,
            })
            .execute()
            .data
        )
        return (uj[0]["id"], megbizhato) if uj else (None, False)

    def mentes(
        self,
        *,
        tipus: str,
        cim: str,
        osszefoglalo: str | None = None,
        torzs: str | None = None,
        lead: str | None = None,
        kategoria_szoveg: str | None = None,
        kategoria_id: int | None = None,
        telepules_nevek: list[str] | None = None,
        forras_url: str | None = None,
        forras_nev: str | None = None,
        forras_tipus: str | None = None,
        eredeti_cim: str | None = None,
        forras_megjelent_at: str | None = None,
        esemeny_kezdes: str | None = None,
        esemeny_vege: str | None = None,
        helyszin: str | None = None,
        szervezo: str | None = None,
        nyers: dict | None = None,
        automatikus_kozzetetes: bool = False,
        szerzo_id: str | None = None,
        turizmus_jelleg: str | None = None,
    ) -> dict:
        cim = (cim or "").strip()
        if not cim:
            return {"allapot": "hiba", "ok": "ures_cim"}

        # --- Dátumkapuk: régi hír és lejárt program be sem kerül ---
        most = datetime.now(timezone.utc)
        if tipus == "program":
            program_vege = idopont_ertelmezes(esemeny_vege) or idopont_ertelmezes(
                esemeny_kezdes
            )
            if program_vege is not None and program_vege < most:
                return {"allapot": "lejart_program", "ok": "lejart_program"}
        else:
            megjelent = idopont_ertelmezes(forras_megjelent_at)
            if megjelent is not None and megjelent < most - timedelta(
                days=HIR_MAX_ELETKOR_NAP
            ):
                return {"allapot": "regi_hir", "ok": "regi_hir"}

        hash_ertek = tartalom_hash(forras_url, cim)
        meglevo = (
            self.supabase.table("anyagok")
            .select("id,allapot")
            .eq("tartalom_hash", hash_ertek)
            .limit(1)
            .execute()
            .data
        )
        if meglevo:
            return {"allapot": "duplikalt", "id": meglevo[0]["id"]}

        telepulesek = self.telepules_kereses(telepules_nevek)
        vegso_kategoria = kategoria_id or kategoria_azonositas(kategoria_szoveg, cim)
        kozvetlen = kozvetlen_link(forras_url)

        ellenorzesi_okok = []
        # Turizmus hír (13. kategória) település nélkül is megjelenhet
        # a BalaNewsban és a BalaLife-on; HÍR8230-ba nem kerül.
        if not telepulesek and vegso_kategoria != 13:
            ellenorzesi_okok.append("ismeretlen_telepules")
        if vegso_kategoria is None:
            ellenorzesi_okok.append("bizonytalan_kategoria")
        if not kozvetlen:
            ellenorzesi_okok.append("nem_kozvetlen_forraslink")
        if tipus == "program" and not esemeny_kezdes:
            ellenorzesi_okok.append("hianyzo_programkezdes")

        if tipus != "program":
            megjelent = idopont_ertelmezes(forras_megjelent_at)
            if megjelent is None:
                # Dátum nélkül nem tudjuk, friss-e: automatikusan nem jelenhet meg.
                ellenorzesi_okok.append("ismeretlen_megjelenesi_datum")
            elif megjelent > most + timedelta(days=1):
                ellenorzesi_okok.append("jovobeli_megjelenesi_datum")

        forras_id, megbizhato_forras = self.forras_mentes(
            forras_nev, forras_tipus, forras_url
        )
        allapot = (
            "kozzetett"
            if automatikus_kozzetetes and megbizhato_forras and not ellenorzesi_okok
            else "ellenorzes"
        )
        adat = {
            "tipus": tipus,
            "cim": cim,
            "lead": lead,
            "osszefoglalo": osszefoglalo,
            "torzs": torzs,
            "kategoria_id": vegso_kategoria,
            "forras_id": forras_id,
            "forras_url": forras_url,
            "eredeti_cim": eredeti_cim,
            "forras_megjelent_at": forras_megjelent_at,
            "allapot": allapot,
            # Saját publikálási idő: csak közzétételkor bélyegződik,
            # ellenőrzésre várónál üres marad. A forrás eredeti
            # megjelenése és a robot bekerülési ideje ettől külön mező.
            "publikalt_at": most.isoformat() if allapot == "kozzetett" else None,
            "modositva_at": most.isoformat() if allapot == "kozzetett" else None,
            "szerzo_id": szerzo_id,
            "turizmus_jelleg": turizmus_jelleg if vegso_kategoria == 13 else None,
            "jogallas": "sajat_osszefoglalo_forraslinkkel",
            "esemeny_kezdes": esemeny_kezdes,
            "esemeny_vege": esemeny_vege,
            "helyszin": helyszin,
            "szervezo": szervezo,
            "tartalom_hash": hash_ertek,
            "nyers": {
                **(nyers or {}),
                "regi_kategoria": kategoria_szoveg,
                "ellenorzesi_okok": ellenorzesi_okok,
            },
        }
        mentett = self.supabase.table("anyagok").insert(adat).execute().data
        if not mentett:
            return {"allapot": "hiba", "ok": "mentes_sikertelen"}

        anyag_id = mentett[0]["id"]
        if telepulesek:
            kapcsolatok = [
                {
                    "anyag_id": anyag_id,
                    "telepules_id": telepules["id"],
                    "elsodleges": index == 0,
                }
                for index, telepules in enumerate(telepulesek)
            ]
            self.supabase.table("anyag_telepulesek").insert(kapcsolatok).execute()

        return {
            "allapot": allapot,
            "id": anyag_id,
            "telepulesek": [t["nev"] for t in telepulesek],
            "hir8230": any(t["hir8230"] for t in telepulesek),
            "ellenorzesi_okok": ellenorzesi_okok,
        }
