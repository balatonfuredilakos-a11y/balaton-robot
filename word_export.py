"""
Word-export a Balaton hír- és programrobothoz.

Minden futásnál elkészíti az előző 3 órában bekerült anyagok
Word-dokumentumát, és feltölti a Supabase "export" tárhelyére:

- hirek-3oras.docx            (mindig a legfrissebb futás, felülíródik)
- hirek-EEEE-HH-NN-OOPP.docx  (dátumozott példány, megmarad)

Csak a Python beépített könyvtárait használja a docx-íráshoz,
így nem kell új csomagot telepíteni a workflow-ban.
"""

import os
import zipfile
from datetime import datetime, timedelta, timezone
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from supabase import create_client

SUPABASE_URL = os.environ["SUPABASE_URL"]
SUPABASE_KEY = os.environ["SUPABASE_KEY"]

supabase = create_client(SUPABASE_URL, SUPABASE_KEY)

BUDAPEST = ZoneInfo("Europe/Budapest")
DOCX_CONTENT_TYPE = (
    "application/vnd.openxmlformats-officedocument"
    ".wordprocessingml.document"
)

ALLAPOT_NEVEK = {
    "kozzetett": "Közzétéve",
    "ellenorzes": "Ellenőrzésre vár",
    "elutasitva": "Elutasítva",
    "archivalt": "Archiválva",
}

TIPUS_NEVEK = {
    "hir": "Hír",
    "program": "Program",
    "kozerdeku": "Közérdekű",
    "felhivas": "Felhívás",
}


def szoveg(ertek):
    return str(ertek or "").strip()


def datum_szoveg(ertek):
    """ISO időpontból magyar, budapesti idejű szöveg."""
    nyers = szoveg(ertek)
    if not nyers:
        return ""
    try:
        ido = datetime.fromisoformat(nyers.replace("Z", "+00:00"))
    except ValueError:
        return nyers
    if ido.tzinfo is None:
        ido = ido.replace(tzinfo=timezone.utc)
    return ido.astimezone(BUDAPEST).strftime("%Y. %m. %d. %H:%M")


# ---------------------------------------------------------------- docx-írás

def bekezdes(szoveg_resz, stilus=None, felkover=False, dolt=False,
             meret=None, szin=None):
    """Egy Word-bekezdés XML-je."""
    tulajdonsagok = []
    if stilus:
        tulajdonsagok.append(f'<w:pStyle w:val="{stilus}"/>')
    ppr = ""
    if tulajdonsagok:
        ppr = "<w:pPr>" + "".join(tulajdonsagok) + "</w:pPr>"

    futas_tulajdonsagok = []
    if felkover:
        futas_tulajdonsagok.append("<w:b/>")
    if dolt:
        futas_tulajdonsagok.append("<w:i/>")
    if meret:
        # A Word fél pontban számol: 22 = 11 pt
        futas_tulajdonsagok.append(f'<w:sz w:val="{meret * 2}"/>')
    if szin:
        futas_tulajdonsagok.append(f'<w:color w:val="{szin}"/>')
    rpr = ""
    if futas_tulajdonsagok:
        rpr = "<w:rPr>" + "".join(futas_tulajdonsagok) + "</w:rPr>"

    return (
        f"<w:p>{ppr}<w:r>{rpr}"
        f'<w:t xml:space="preserve">{escape(szoveg_resz)}</w:t>'
        "</w:r></w:p>"
    )


STILUSOK_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:docDefaults>
    <w:rPrDefault><w:rPr>
      <w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:cs="Calibri"/>
      <w:sz w:val="22"/>
      <w:lang w:val="hu-HU"/>
    </w:rPr></w:rPrDefault>
    <w:pPrDefault><w:pPr>
      <w:spacing w:after="120" w:line="276" w:lineRule="auto"/>
    </w:pPr></w:pPrDefault>
  </w:docDefaults>
  <w:style w:type="paragraph" w:default="1" w:styleId="Normal">
    <w:name w:val="Normal"/>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Title">
    <w:name w:val="Title"/>
    <w:pPr><w:spacing w:after="80"/></w:pPr>
    <w:rPr><w:b/><w:sz w:val="52"/><w:color w:val="0E5A63"/></w:rPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Heading1">
    <w:name w:val="heading 1"/>
    <w:pPr><w:keepNext/><w:spacing w:before="360" w:after="120"/></w:pPr>
    <w:rPr><w:b/><w:sz w:val="34"/><w:color w:val="0E5A63"/></w:rPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Heading2">
    <w:name w:val="heading 2"/>
    <w:pPr><w:keepNext/><w:spacing w:before="280" w:after="80"/></w:pPr>
    <w:rPr><w:b/><w:sz w:val="27"/><w:color w:val="E8762D"/></w:rPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Heading3">
    <w:name w:val="heading 3"/>
    <w:pPr><w:keepNext/><w:spacing w:before="240" w:after="60"/></w:pPr>
    <w:rPr><w:b/><w:sz w:val="24"/></w:rPr>
  </w:style>
</w:styles>
"""

TARTALOM_TIPUSOK_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
  <Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
</Types>
"""

KAPCSOLATOK_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>
"""

DOKUMENTUM_KAPCSOLATOK_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
</Relationships>
"""


def docx_irasa(fajlnev, bekezdesek):
    torzs = "".join(bekezdesek)
    dokumentum = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/'
        'wordprocessingml/2006/main">'
        f"<w:body>{torzs}"
        '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
        '<w:pgMar w:top="1134" w:right="1134" w:bottom="1134" '
        'w:left="1134"/></w:sectPr>'
        "</w:body></w:document>"
    )
    with zipfile.ZipFile(fajlnev, "w", zipfile.ZIP_DEFLATED) as csomag:
        csomag.writestr("[Content_Types].xml", TARTALOM_TIPUSOK_XML)
        csomag.writestr("_rels/.rels", KAPCSOLATOK_XML)
        csomag.writestr("word/document.xml", dokumentum)
        csomag.writestr("word/styles.xml", STILUSOK_XML)
        csomag.writestr("word/_rels/document.xml.rels",
                        DOKUMENTUM_KAPCSOLATOK_XML)


# ------------------------------------------------------------------- adatok

def anyagok_letoltese(kezdettol):
    anyagok = (
        supabase.table("anyagok")
        .select("*, kategoriak(nev,azonosito), forrasok(nev,tipus)")
        .gte("bekerult_at", kezdettol.isoformat())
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
        if telepules.get("nev"):
            telepulesek_anyagonkent.setdefault(
                kapcsolat["anyag_id"], []
            ).append(telepules)
    for anyag in anyagok:
        anyag["_telepulesek"] = telepulesek_anyagonkent.get(anyag["id"], [])
    return anyagok


def anyag_bekezdesei(anyag):
    sorok = []
    sorok.append(bekezdes(szoveg(anyag.get("cim")) or "Cím nélkül",
                          stilus="Heading3"))

    meta_reszek = []
    tipus = TIPUS_NEVEK.get(szoveg(anyag.get("tipus")),
                            szoveg(anyag.get("tipus")))
    if tipus:
        meta_reszek.append(tipus)
    kategoria = anyag.get("kategoriak") or {}
    if kategoria.get("nev"):
        sorszam = anyag.get("kategoria_id")
        meta_reszek.append(
            f"{sorszam}. {kategoria['nev']}" if sorszam else kategoria["nev"]
        )
    telepules_nevek = [t["nev"] for t in anyag.get("_telepulesek", [])]
    if telepules_nevek:
        meta_reszek.append(", ".join(telepules_nevek))
    allapot = ALLAPOT_NEVEK.get(szoveg(anyag.get("allapot")),
                                szoveg(anyag.get("allapot")))
    if allapot:
        meta_reszek.append(allapot)
    bekerult = datum_szoveg(anyag.get("bekerult_at"))
    if bekerult:
        meta_reszek.append(f"Bekerült: {bekerult}")
    if meta_reszek:
        sorok.append(bekezdes(" · ".join(meta_reszek),
                              dolt=True, meret=9, szin="66727C"))

    if szoveg(anyag.get("tipus")) == "program":
        esemeny_reszek = []
        kezdes = datum_szoveg(anyag.get("esemeny_kezdes"))
        if kezdes:
            esemeny_reszek.append(f"Kezdés: {kezdes}")
        vege = datum_szoveg(anyag.get("esemeny_vege"))
        if vege:
            esemeny_reszek.append(f"Befejezés: {vege}")
        if szoveg(anyag.get("helyszin")):
            esemeny_reszek.append(f"Helyszín: {szoveg(anyag['helyszin'])}")
        if szoveg(anyag.get("szervezo")):
            esemeny_reszek.append(f"Szervező: {szoveg(anyag['szervezo'])}")
        if esemeny_reszek:
            sorok.append(bekezdes(" · ".join(esemeny_reszek), felkover=True))

    lead = szoveg(anyag.get("lead"))
    if lead:
        sorok.append(bekezdes(lead, felkover=True))

    torzs = szoveg(anyag.get("torzs")) or szoveg(anyag.get("osszefoglalo"))
    for resz in torzs.split("\n"):
        if resz.strip():
            sorok.append(bekezdes(resz.strip()))

    forras = anyag.get("forrasok") or {}
    forras_reszek = []
    if forras.get("nev"):
        forras_reszek.append(f"Forrás: {forras['nev']}")
    if szoveg(anyag.get("forras_url")):
        forras_reszek.append(szoveg(anyag["forras_url"]))
    if forras_reszek:
        sorok.append(bekezdes(" – ".join(forras_reszek),
                              meret=9, szin="66727C"))

    sorok.append(bekezdes(""))
    return sorok


def dokumentum_bekezdesei(anyagok, most_budapest, kezdettol_budapest):
    sorok = []
    sorok.append(bekezdes("BalaNews – HÍR8230", stilus="Title"))
    sorok.append(bekezdes(
        "Háromóránkénti hír- és programgyűjtés", stilus="Heading1"))
    sorok.append(bekezdes(
        f"Időszak: {kezdettol_budapest:%Y. %m. %d. %H:%M} – "
        f"{most_budapest:%Y. %m. %d. %H:%M} (budapesti idő)"
    ))

    kozzetett = [a for a in anyagok if a.get("allapot") == "kozzetett"]
    ellenorzes = [a for a in anyagok if a.get("allapot") == "ellenorzes"]
    egyeb = [a for a in anyagok
             if a.get("allapot") not in ("kozzetett", "ellenorzes")]
    hirek = [a for a in anyagok if a.get("tipus") != "program"]
    programok = [a for a in anyagok if a.get("tipus") == "program"]

    sorok.append(bekezdes(
        f"Összesen {len(anyagok)} anyag érkezett be ebben az időszakban: "
        f"{len(hirek)} hír és {len(programok)} program. "
        f"Közzétéve: {len(kozzetett)}, ellenőrzésre vár: {len(ellenorzes)}"
        + (f", egyéb állapotban: {len(egyeb)}." if egyeb else ".")
    ))

    if not anyagok:
        sorok.append(bekezdes(
            "Ebben az időszakban nem érkezett új anyag. "
            "A robot futott, de csak már ismert híreket talált."))
        return sorok

    def csoport(cim, tetelek):
        if not tetelek:
            return
        sorok.append(bekezdes(f"{cim} ({len(tetelek)})", stilus="Heading1"))
        # Kategória-sorszám szerint, azon belül a legfrissebb elöl.
        rendezve = sorted(
            tetelek,
            key=lambda a: (a.get("kategoria_id") or 99,),
        )
        aktualis_kategoria = None
        for anyag in rendezve:
            kategoria = anyag.get("kategoriak") or {}
            kategoria_nev = kategoria.get("nev") or "Kategória nélkül"
            if kategoria_nev != aktualis_kategoria:
                aktualis_kategoria = kategoria_nev
                sorszam = anyag.get("kategoria_id")
                cimke = (f"{sorszam}. {kategoria_nev}" if sorszam
                         else kategoria_nev)
                sorok.append(bekezdes(cimke, stilus="Heading2"))
            sorok.extend(anyag_bekezdesei(anyag))

    csoport("Közzétett anyagok", kozzetett)
    csoport("Ellenőrzésre váró anyagok", ellenorzes)
    csoport("Egyéb állapotú anyagok", egyeb)
    return sorok


def feltoltes(fajlnev, celnev):
    with open(fajlnev, "rb") as f:
        supabase.storage.from_("export").upload(
            path=celnev,
            file=f,
            file_options={"content-type": DOCX_CONTENT_TYPE,
                          "upsert": "true"},
        )


def main():
    most = datetime.now(timezone.utc)
    # Kis ráhagyás, hogy a futás elején bekerült anyag se maradjon ki.
    kezdettol = most - timedelta(hours=3, minutes=15)
    anyagok = anyagok_letoltese(kezdettol)

    most_budapest = most.astimezone(BUDAPEST)
    kezdettol_budapest = kezdettol.astimezone(BUDAPEST)
    bekezdesek = dokumentum_bekezdesei(
        anyagok, most_budapest, kezdettol_budapest)

    docx_irasa("hirek-3oras.docx", bekezdesek)
    feltoltes("hirek-3oras.docx", "hirek-3oras.docx")

    datumozott = f"hirek-{most_budapest:%Y-%m-%d-%H%M}.docx"
    feltoltes("hirek-3oras.docx", datumozott)

    print(f"KÉSZ! {len(anyagok)} anyag Word-dokumentumban exportálva: "
          f"hirek-3oras.docx és {datumozott}")


if __name__ == "__main__":
    main()
