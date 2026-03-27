import streamlit as st
import requests
import pandas as pd
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib.units import cm
import io
from datetime import datetime

# --- TURKCE ILAC SOZLUGU ---
TURKCE_ILACLAR = {
    "coraspin": "aspirin", "majezik": "ibuprofen", "voltaren": "diclofenac",
    "arveles": "dexketoprofen", "apranax": "naproxen", "nurofen": "ibuprofen",
    "paranox": "paracetamol", "minoset": "paracetamol", "tylol": "paracetamol",
    "coumadin": "warfarin", "xarelto": "rivaroxaban", "eliquis": "apixaban",
    "plavix": "clopidogrel", "beloc": "metoprolol", "concor": "bisoprolol",
    "norvasc": "amlodipine", "enapril": "enalapril",
    "glucophage": "metformin", "januvia": "sitagliptin",
    "jardiance": "empagliflozin", "ozempic": "semaglutide",
    "crestor": "rosuvastatin", "lipitor": "atorvastatin", "zocor": "simvastatin",
    "nexium": "esomeprazole", "losec": "omeprazole", "controloc": "pantoprazole",
    "augmentin": "amoxicillin", "klacid": "clarithromycin", "cipro": "ciprofloxacin",
    "prozac": "fluoxetine", "zoloft": "sertraline", "lustral": "sertraline",
    "lasix": "furosemide", "aldactone": "spironolactone",
}

KONTRENDIKE = ["contraindicated","do not use","must not","fatal","life-threatening","avoid combination"]
MAJOR = ["major","serious","severe","significant","closely monitor","bleeding","hemorrhage","toxicity","increased risk"]
MINOR = ["minor","mild","moderate","caution","may increase","may decrease"]

TURK_ACIKLAMA = {
    "kontrendike": "Bu kombinasyon KONTRENDIKEDIR. Birlikte kullanilmamalidir.",
    "major": "MAJOR etkilesim. Ciddi yan etki riski, yakin klinik izlem gerekir.",
    "minor": "Minor etkilesim. Dikkatli kullanim onerilir.",
    "belirsiz": "Etkilesim sinyali mevcut, klinik onemi belirlenemedi."
}

ALTERNATIF = {
    ("aspirin","warfarin"): "Antiplatelet gerekiyorsa klopidogrel degerlendirilebilir.",
    ("ibuprofen","warfarin"): "NSAID yerine parasetamol tercih edilebilir.",
    ("aspirin","ibuprofen"): "Ibuprofen aspirinden en az 2 saat sonra alinabilir.",
}

# --- FONKSİYONLAR ---
def marka_to_etken(ilac_adi):
    aranan = ilac_adi.strip().lower()
    if aranan in TURKCE_ILACLAR:
        return TURKCE_ILACLAR[aranan], ilac_adi
    try:
        r = requests.get(
            "https://rxnav.nlm.nih.gov/REST/rxcui.json",
            params={"name": ilac_adi, "search": 2}, timeout=10
        )
        rxcui = r.json().get("idGroup", {}).get("rxnormId", [])
        if rxcui:
            r2 = requests.get(
                f"https://rxnav.nlm.nih.gov/REST/rxcui/{rxcui[0]}/property.json",
                params={"propName": "RxNorm Name"}, timeout=10
            )
            prop = r2.json().get("propConceptGroup", {}).get("propConcept", [])
            if prop:
                return prop[0].get("propValue", ilac_adi).lower(), ilac_adi
    except Exception:
        pass
    return aranan, ilac_adi

def ciddiyet_skoru(metin):
    metin = metin.lower()
    for k in KONTRENDIKE:
        if k in metin: return "kontrendike"
    for k in MAJOR:
        if k in metin: return "major"
    for k in MINOR:
        if k in metin: return "minor"
    return "belirsiz"

def etkilesim_kontrol(etken1, etken2, marka1, marka2):
    url = "https://api.fda.gov/drug/label.json"
    params = {"search": f'openfda.generic_name:"{etken1}"', "limit": 1}
    try:
        r = requests.get(url, params=params, timeout=10)
        data = r.json()
        if "results" not in data:
            return None
        metin_liste = data["results"][0].get("drug_interactions", [])
        if not metin_liste:
            return None
        metin = metin_liste[0].lower()
        if etken2.lower() not in metin:
            return None
        skor = ciddiyet_skoru(metin)
        anahtar = tuple(sorted([etken1.lower(), etken2.lower()]))
        alternatif = ALTERNATIF.get(anahtar, "Alternatif icin klinisyen degerlendirmesi onerilir.")
        return {
            "marka1": marka1.upper(), "marka2": marka2.upper(),
            "etken1": etken1.upper(), "etken2": etken2.upper(),
            "ciddiyet": skor, "aciklama": TURK_ACIKLAMA[skor],
            "alternatif": alternatif
        }
    except Exception:
        return None

def tara(ilac_listesi):
    donusum = {}
    for ilac in ilac_listesi:
        etken, marka = marka_to_etken(ilac)
        donusum[ilac] = {"etken": etken, "marka": marka}
    sonuclar, temiz = [], []
    for i in range(len(ilac_listesi)):
        for j in range(i + 1, len(ilac_listesi)):
            ilac1, ilac2 = ilac_listesi[i], ilac_listesi[j]
            s = etkilesim_kontrol(
                donusum[ilac1]["etken"], donusum[ilac2]["etken"], ilac1, ilac2
            )
            if s:
                sonuclar.append(s)
            else:
                temiz.append((ilac1.upper(), ilac2.upper()))
    return sonuclar, temiz, donusum

# --- PDF OLUSTURMA ---
def pdf_olustur(sonuclar, temiz, donusum, ilac_listesi):
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4,
                            rightMargin=2*cm, leftMargin=2*cm,
                            topMargin=2*cm, bottomMargin=2*cm)
    styles = getSampleStyleSheet()
    story = []

    # Baslik
    baslik_style = ParagraphStyle("baslik", parent=styles["Title"],
                                  fontSize=18, textColor=colors.HexColor("#1a1a2e"),
                                  spaceAfter=6)
    altyazi_style = ParagraphStyle("altyazi", parent=styles["Normal"],
                                   fontSize=10, textColor=colors.gray, spaceAfter=20)
    bolum_style = ParagraphStyle("bolum", parent=styles["Heading2"],
                                 fontSize=13, textColor=colors.HexColor("#2E75B6"),
                                 spaceBefore=16, spaceAfter=8)
    normal_style = ParagraphStyle("normal", parent=styles["Normal"],
                                  fontSize=10, spaceAfter=4)

    story.append(Paragraph("PharmAlert", baslik_style))
    story.append(Paragraph("YZ Destekli Ilac Etkilesimi Uyari Raporu", altyazi_style))
    story.append(Paragraph(f"Rapor Tarihi: {datetime.now().strftime('%d.%m.%Y %H:%M')}", normal_style))
    story.append(Paragraph(f"Taranan Ilac Sayisi: {len(ilac_listesi)}", normal_style))
    story.append(Paragraph(f"Toplam Kombinasyon: {len(ilac_listesi)*(len(ilac_listesi)-1)//2}", normal_style))
    story.append(Spacer(1, 0.4*cm))

    # Ilac tanımlama tablosu
    story.append(Paragraph("1. Ilac Tanimlama", bolum_style))
    don_data = [["Girilen Ad", "Etken Madde", "Kaynak"]]
    for ilac, d in donusum.items():
        kaynak = "Turkce sozluk" if ilac.lower() in TURKCE_ILACLAR else "RxNorm"
        don_data.append([ilac.upper(), d["etken"].upper(), kaynak])
    don_tablo = Table(don_data, colWidths=[5.5*cm, 5.5*cm, 5*cm])
    don_tablo.setStyle(TableStyle([
        ("BACKGROUND", (0,0), (-1,0), colors.HexColor("#2E75B6")),
        ("TEXTCOLOR", (0,0), (-1,0), colors.white),
        ("FONTNAME", (0,0), (-1,0), "Helvetica-Bold"),
        ("FONTSIZE", (0,0), (-1,-1), 9),
        ("ROWBACKGROUNDS", (0,1), (-1,-1), [colors.white, colors.HexColor("#EBF3FB")]),
        ("GRID", (0,0), (-1,-1), 0.5, colors.HexColor("#CCCCCC")),
        ("PADDING", (0,0), (-1,-1), 6),
    ]))
    story.append(don_tablo)
    story.append(Spacer(1, 0.4*cm))

    # Etkilesim sonuclari
    story.append(Paragraph("2. Etkilesim Sonuclari", bolum_style))

    if sonuclar:
        renk_map = {
            "kontrendike": colors.HexColor("#C00000"),
            "major": colors.HexColor("#E26B0A"),
            "minor": colors.HexColor("#F0C000"),
            "belirsiz": colors.HexColor("#808080"),
        }
        etk_data = [["Ilac 1", "Ilac 2", "Etken 1", "Etken 2", "Ciddiyet"]]
        for s in sonuclar:
            etk_data.append([
                s["marka1"], s["marka2"],
                s["etken1"], s["etken2"],
                s["ciddiyet"].upper()
            ])
        etk_tablo = Table(etk_data, colWidths=[3.2*cm, 3.2*cm, 3.2*cm, 3.2*cm, 3.2*cm])
        etk_tablo.setStyle(TableStyle([
            ("BACKGROUND", (0,0), (-1,0), colors.HexColor("#2E75B6")),
            ("TEXTCOLOR", (0,0), (-1,0), colors.white),
            ("FONTNAME", (0,0), (-1,0), "Helvetica-Bold"),
            ("FONTSIZE", (0,0), (-1,-1), 9),
            ("ROWBACKGROUNDS", (0,1), (-1,-1), [colors.white, colors.HexColor("#FFF3E0")]),
            ("GRID", (0,0), (-1,-1), 0.5, colors.HexColor("#CCCCCC")),
            ("PADDING", (0,0), (-1,-1), 6),
        ]))
        # Ciddiyet sutunu renklendir
        for i, s in enumerate(sonuclar, start=1):
            etk_tablo.setStyle(TableStyle([
                ("TEXTCOLOR", (4,i), (4,i), renk_map.get(s["ciddiyet"], colors.black)),
                ("FONTNAME", (4,i), (4,i), "Helvetica-Bold"),
            ]))
        story.append(etk_tablo)
        story.append(Spacer(1, 0.3*cm))

        # Detay aciklamalar
        story.append(Paragraph("3. Etkilesim Detaylari ve Alternatif Oneriler", bolum_style))
        for s in sonuclar:
            story.append(Paragraph(
                f"<b>{s['marka1']} + {s['marka2']} ({s['etken1']} + {s['etken2']})</b>",
                normal_style
            ))
            story.append(Paragraph(f"Ciddiyet: {s['ciddiyet'].upper()}", normal_style))
            story.append(Paragraph(f"Aciklama: {s['aciklama']}", normal_style))
            story.append(Paragraph(f"Alternatif: {s['alternatif']}", normal_style))
            story.append(Spacer(1, 0.2*cm))
    else:
        story.append(Paragraph("Taranan kombinasyonlarda kayitli etkilesim tespit edilmedi.", normal_style))

    # Temiz kombinasyonlar
    if temiz:
        story.append(Paragraph("4. Etkilesim Saptanmayan Kombinasyonlar", bolum_style))
        for t in temiz:
            story.append(Paragraph(f"- {t[0]} + {t[1]}", normal_style))

    # Uyari notu
    story.append(Spacer(1, 0.6*cm))
    uyari_style = ParagraphStyle("uyari", parent=styles["Normal"],
                                 fontSize=8, textColor=colors.gray,
                                 borderPad=6, borderColor=colors.gray,
                                 borderWidth=0.5)
    story.append(Paragraph(
        "UYARI: Bu rapor klinik karar destegi amaclidir. "
        "Teshis ve tedavi karari hekime aittir. "
        "Uretici: InOnU Universitesi, Biyoistatistik ve Tip Bilisimi ABD.",
        uyari_style
    ))

    doc.build(story)
    buffer.seek(0)
    return buffer


# --- ARAYUZ ---
st.set_page_config(page_title="PharmAlert", page_icon="", layout="centered")
st.title("PharmAlert")
st.caption("YZ Destekli Ilac Etkilesimi Uyari Sistemi - Inonu Universitesi")
st.divider()

st.subheader("Hastanin Ilac Listesi")
st.info("Her satira bir ilac yazin. Turkce marka adi (Coraspin, Majezik) veya etken madde (aspirin, ibuprofen) kullanabilirsiniz.")

ilac_girisi = st.text_area(
    label="Ilaclar",
    placeholder="Coraspin\nCoumadin\nMajezik\nGlucophage",
    height=150
)

tara_btn = st.button("Etkilesimleri Tara", use_container_width=True, type="primary")

if tara_btn:
    ilaclar = [i.strip() for i in ilac_girisi.strip().splitlines() if i.strip()]

    if len(ilaclar) < 2:
        st.warning("En az 2 ilac girin.")
    else:
        st.divider()

        with st.spinner("Ilaclar tanimlaniyor ve etkilesimler sorgulanıyor..."):
            sonuclar, temiz, donusum = tara(ilaclar)

        # Ilac tanımlama
        st.subheader("Ilac Tanimlama")
        don_rows = []
        for ilac, d in donusum.items():
            kaynak = "Turkce sozluk" if ilac.lower() in TURKCE_ILACLAR else "RxNorm / dogrudan"
            don_rows.append({"Girilen Ad": ilac.upper(), "Etken Madde": d["etken"].upper(), "Kaynak": kaynak})
        st.dataframe(pd.DataFrame(don_rows), use_container_width=True, hide_index=True)

        st.divider()
        st.subheader(f"Tarama Sonuclari - {len(ilaclar)} ilac, {len(ilaclar)*(len(ilaclar)-1)//2} kombinasyon")

        if sonuclar:
            st.error(f"{len(sonuclar)} etkilesim tespit edildi!")
            for s in sonuclar:
                etiket = {"kontrendike": "KONTRENDIKE", "major": "MAJOR",
                          "minor": "MINOR", "belirsiz": "BELIRSIZ"}.get(s["ciddiyet"], "")
                with st.expander(f"{s['marka1']} + {s['marka2']} ({s['etken1']} + {s['etken2']}) --- {etiket}"):
                    st.markdown(f"**Klinik Aciklama:** {s['aciklama']}")
                    st.markdown(f"**Alternatif Oneri:** {s['alternatif']}")
        else:
            st.success("Etkilesim tespit edilmedi.")

        if temiz:
            with st.expander(f"Etkilesim saptanmayan {len(temiz)} kombinasyon"):
                for t in temiz:
                    st.write(f"{t[0]} + {t[1]}")

        # Ozet tablo
        if sonuclar:
            st.divider()
            st.subheader("Ozet Tablo")
            df = pd.DataFrame(sonuclar)
            df = df[["marka1","marka2","etken1","etken2","ciddiyet","aciklama","alternatif"]]
            df.columns = ["Ilac 1","Ilac 2","Etken 1","Etken 2","Ciddiyet","Aciklama","Alternatif"]
            st.dataframe(df[["Ilac 1","Ilac 2","Etken 1","Etken 2","Ciddiyet"]], use_container_width=True, hide_index=True)

        # İndirme butonları
        st.divider()
        st.subheader("Raporu Indir")
        col1, col2 = st.columns(2)

        with col1:
            if sonuclar:
                csv = df.to_csv(index=False, encoding="utf-8-sig").encode("utf-8-sig")
                st.download_button(
                    "CSV olarak indir",
                    csv, "pharmalert_raporu.csv", "text/csv",
                    use_container_width=True
                )

        with col2:
            pdf_buffer = pdf_olustur(sonuclar, temiz, donusum, ilaclar)
            st.download_button(
                "PDF olarak indir",
                pdf_buffer, "pharmalert_raporu.pdf", "application/pdf",
                use_container_width=True
            )

st.divider()
st.caption("Bu sistem klinik karar destegi amaclidir. Teshis ve tedavi karari hekime aittir.")

