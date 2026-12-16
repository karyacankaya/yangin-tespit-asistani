import io
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st

st.set_page_config(page_title="Yangın Asistanı", page_icon="🔥", layout="wide")

# ---- Görünüm (CSS): kartlar, başlık bandı, alarm seviyesi kutusu ----
st.markdown("""
<style>
.block-container {padding-top: 3.5rem;}
.ust-bant {background: linear-gradient(90deg, #C92A2A 0%, #E8590C 55%, #F59F00 100%);
           color: white; padding: 1.2rem 1.6rem; border-radius: 14px; margin-bottom: 1.2rem;
           box-shadow: 0 4px 14px rgba(201, 42, 42, .25);}
.ust-bant h1 {color: white; margin: 0; font-size: 1.9rem; padding: 0;}
.ust-bant p {margin: .3rem 0 0 0; opacity: .92;}
div[data-testid="stMetric"] {background: white; border: 1px solid #FFD8C2; border-radius: 12px;
           padding: .6rem .9rem; box-shadow: 0 1px 4px rgba(0,0,0,.05);}
.seviye {border-radius: 14px; padding: 1rem 1.3rem; font-size: 1.35rem; font-weight: 700;
         color: white; margin: .4rem 0 .8rem 0; text-align: center;}
.seviye.normal {background: #2F9E44;}
.seviye.supheli {background: #F08C00;}
.seviye.dogrulanmis {background: #C92A2A; animation: nabiz 1.2s infinite;}
@keyframes nabiz {0% {box-shadow: 0 0 0 0 rgba(201,42,42,.6);} 70% {box-shadow: 0 0 0 16px rgba(201,42,42,0);}
                  100% {box-shadow: 0 0 0 0 rgba(201,42,42,0);}}
section[data-testid="stSidebar"] {border-right: 3px solid #E8590C;}
div[data-testid="stMetricValue"] {font-size: 1.6rem;}
</style>
""", unsafe_allow_html=True)

# ---- Proje kök klasörünü Python'a tanıt (src'den içe aktarma için) ----
KOK = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KOK))

from src.fusion import fuzyon

# ---- Gerçek modeller: model dosyaları models/ klasöründeyse kullanılır ----
# Dosyalar yoksa (ör. modelleri indirmemiş bir bilgisayarda) senaryo dosyasındaki
# "kayitli_*" değerleri kullanılır. Bu değerler aynı modellerin aynı satır/kare için
# önceden kaydedilmiş çıktısıdır (scenarios/senaryo_uret.py).
import importlib.util

try:
    from src.sensor import MODEL_YOLU as SENSOR_MODEL_YOLU, sensor_tahmin
    from src.vision import MODEL_YOLU as GORUNTU_MODEL_YOLU, vision_tahmin
    GERCEK_MODEL = (
        SENSOR_MODEL_YOLU.exists()
        and GORUNTU_MODEL_YOLU.exists()
        and importlib.util.find_spec("ultralytics") is not None   # görüntü modeli için gerekli
    )
except ImportError:          # ör. scikit-learn / joblib kurulu değilse
    GERCEK_MODEL = False

# ---- Ayarlar ----
SENARYOLAR = {
    "S1 Normal": "s1_normal.json",
    "S2 Yanlış Alarm": "s2_yanlis_alarm.json",
    "S3 Gerçek Yangın": "s3_gercek_yangin.json",
}

GOSTERILECEK_SENSORLER = {
    "Temperature[C]": ("Sıcaklık", "°C"),
    "Humidity[%]": ("Nem", "%"),
    "TVOC[ppb]": ("TVOC", "ppb"),
    "eCO2[ppm]": ("eCO2", "ppm"),
    "PM2.5": ("PM2.5", ""),
}

# FG-06: operatör bu kadar saniye içinde yanıt vermezse alarm güvenli tarafa (DOGRULANMIS) yükselir
GERI_SAYIM_SN = 60

# Operatör "Reddet" dedikten sonra bu süre boyunca aynı şüphe tekrar sorulmaz; süre dolunca
# füzyon hâlâ ŞÜPHELİ diyorsa operatöre yeniden sorulur (reddedilen alarm sonsuza kadar susmasın).
REDDET_BEKLEME_SN = 300

# Asistana gönderilecek bina tipi (bilgi tabanındaki bina_tipleri ile aynı yazılmalı)
BINA_TIPLERI = {"S1 Normal": "avm", "S2 Yanlış Alarm": "otel", "S3 Gerçek Yangın": "kampus"}

# TS-10: kamera olasılığı bunu ilk kez geçince günlüğe "duman/alev gördü" yazılır
KAMERA_GORDU_ESIK = 0.25

ASISTAN_ULASILAMIYOR = "Asistana ulaşılamıyor, 112'yi arayın."   # FOG-05

# FG-14: günlük satırları sayfa yenilense de kaybolmasın diye bu dosyaya da eklenir
GECMIS_YOLU = KOK / "logs" / "olay_gunlugu.csv"


# ---- Model çağrıları ----
@st.cache_data(show_spinner=False)
def _goruntu_sonucu(kare: str) -> dict:
    # Aynı kare için modeli her saniye yeniden çalıştırmamak için sonuç saklanır
    return vision_tahmin((KOK / "scenarios" / "kareler" / kare).read_bytes())


def _clip_hazir() -> bool:
    # H12: CLIP notu yalnızca model bilgisayarda indirilmişse gösterilir (demo sırasında 600 MB inmesin)
    try:
        if importlib.util.find_spec("transformers") is None:
            return False
        from huggingface_hub import try_to_load_from_cache

        from src.multimodal import MODEL_ADI
        return isinstance(try_to_load_from_cache(MODEL_ADI, "config.json"), str)
    except Exception:
        return False


CLIP_VAR = _clip_hazir()


@st.cache_data(show_spinner=False)
def _clip_notu(kare: str) -> str:
    # H12: kameranın sahne tahmini (CLIP); alarm seviyesini değiştirmez, yalnızca operatöre bilgi verir
    from src.multimodal import operator_notu, sahne_tahmini
    return operator_notu(sahne_tahmini((KOK / "scenarios" / "kareler" / kare).read_bytes()))


def sensor_olasiligi(adim: dict) -> float:
    if GERCEK_MODEL:
        return sensor_tahmin(adim["sensor_satiri"])
    return adim.get("kayitli_p_sensor", 0.0)


def goruntu_olasiligi(adim: dict) -> dict:
    if GERCEK_MODEL:
        return _goruntu_sonucu(adim["kare"])
    return adim.get("kayitli_goruntu", {"p_alev": 0.0, "p_duman": 0.0})


# ---- Dosya ve görünüm yardımcıları ----
def senaryo_yukle(dosya_adi: str) -> list:
    yol = KOK / "scenarios" / dosya_adi
    if not yol.exists():                       # FG-05: dosya yoksa hata mesajı
        st.error(f"Senaryo dosyası bulunamadı: scenarios/{dosya_adi}")
        st.stop()
    with open(yol, encoding="utf-8") as f:
        return json.load(f)


def prosedur_yukle(seviye: str) -> list:
    # kb/prosedur_adimlari.jsonl: her satır bir adım; istenen seviyedekileri sırasıyla döndürür
    yol = KOK / "kb" / "prosedur_adimlari.jsonl"
    with open(yol, encoding="utf-8") as f:
        satirlar = [json.loads(satir) for satir in f if satir.strip()]
    return sorted((s for s in satirlar if s["seviye"] == seviye), key=lambda s: s["adim"])


def madde_yazisi(maddeler: list) -> str:
    # [30, 82] -> "(Madde 30, 82)"; madde yoksa boş
    if not maddeler:
        return ""
    return "(Madde " + ", ".join(str(m) for m in maddeler) + ")"


def virgullu(sayi: float) -> str:
    # 0.85 -> "0,85" (Türkçe ondalık)
    return f"{sayi:.2f}".replace(".", ",")


def seviye_kutusu(seviye: str):
    if seviye == "NORMAL":
        sinif, metin = "normal", "🟢 NORMAL — Durum sakin"
    elif seviye == "SUPHELI":
        sinif, metin = "supheli", "🟡 ŞÜPHELİ — Operatör onayı bekleniyor"
    else:
        sinif, metin = "dogrulanmis", "🔴 DOĞRULANMIŞ YANGIN — Prosedürü başlat"
    st.markdown(f'<div class="seviye {sinif}">{metin}</div>', unsafe_allow_html=True)


# ---- Hafıza (session_state): sayfa her yeniden çalıştığında korunan bilgiler ----
ss = st.session_state

VARSAYILANLAR = {
    "gunluk": [],               # olay günlüğü satırları
    "calisiyor": False,         # senaryo şu an oynuyor mu?
    "senaryo": None,            # hangi senaryo oynuyor
    "adim": 0,                  # senaryonun kaçıncı saniyesindeyiz
    "seviye": "NORMAL",         # ekranda gösterilen alarm seviyesi
    "karar": None,              # operatör kararı: None / "ONAY" / "RED"
    "red_zamani": None,         # operatörün son "Reddet" dediği an
    "dogrulandi": False,        # bir kez DOGRULANMIS olduysa geri dönmez
    "supheli_baslangic": None,  # ŞÜPHELİ'ye geçilen an (geri sayım için)
    "prosedur_adim": 0,         # Müdahale Asistanı'nda tamamlanan adım sayısı
    "duman_goruldu": False,     # "Kamera duman gördü" günlüğe yazıldı mı?
    "alev_goruldu": False,      # "Kamera alev gördü" günlüğe yazıldı mı?
    "asistan_cevabi": None,     # soru kutusundan gelen son cevap
}
for anahtar, deger in VARSAYILANLAR.items():
    if anahtar not in ss:
        ss[anahtar] = deger


def gunluge_yaz(olay: str):
    satir = {
        "zaman": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "senaryo": ss.senaryo or "-",
        "seviye": ss.seviye,
        "olay": olay,
    }
    ss.gunluk.append(satir)
    # Kalıcı kayıt: dosya yoksa başlık satırıyla oluştur, varsa sonuna ekle
    GECMIS_YOLU.parent.mkdir(exist_ok=True)
    yeni_dosya = not GECMIS_YOLU.exists()
    pd.DataFrame([satir]).to_csv(GECMIS_YOLU, mode="a", header=yeni_dosya, index=False, encoding="utf-8")


def seviye_degistir(yeni: str):
    # Seviye gerçekten değiştiyse günlüğe yazar ve gerekli işaretleri koyar
    if yeni == ss.seviye:
        return
    eski = ss.seviye
    ss.seviye = yeni
    if yeni == "SUPHELI" and ss.supheli_baslangic is None:
        ss.supheli_baslangic = time.time()   # geri sayım bu andan başlar
    gunluge_yaz(f"Seviye değişti: {eski} → {yeni}")
    if yeni == "DOGRULANMIS" and not ss.dogrulandi:
        ss.dogrulandi = True
        gunluge_yaz("112 ARANDI (SİMÜLASYON)")   # KK-11: gerçek arama ASLA yapılmaz


def senaryoyu_baslat(ad: str):
    for anahtar, deger in VARSAYILANLAR.items():
        if anahtar != "gunluk":       # günlük senaryolar arasında birikir, sıfırlanmaz
            ss[anahtar] = deger
    ss.calisiyor = True
    ss.senaryo = ad
    gunluge_yaz("Senaryo başlatıldı")


def seviye_belirle(ham: str) -> str:
    # Füzyonun ham kararını operatör kararıyla birleştirir
    if ss.dogrulandi or ham == "DOGRULANMIS":
        return "DOGRULANMIS"               # gerçek yangın her şeyi ezer
    if ss.karar == "RED":
        if time.time() - ss.red_zamani < REDDET_BEKLEME_SN:
            return "NORMAL"                # operatör reddetti: bekleme süresince aynı şüpheyi tekrar sorma
        ss.karar = None                    # süre doldu: şüphe sürüyorsa operatöre yeniden sorulur
        gunluge_yaz(f"Ret sonrası {REDDET_BEKLEME_SN} sn doldu — şüphe yeniden değerlendiriliyor")
    if ham == "SUPHELI" or ss.supheli_baslangic is not None:
        return "SUPHELI"                   # şüphe, operatör karar verene kadar sürer
    return "NORMAL"


def _kaynak_maddeler(cevap: str) -> list:
    # Cevapta geçen "Madde N" numaralarından yalnızca bilgi tabanında gerçekten olanları al
    with open(KOK / "kb" / "maddeler.jsonl", encoding="utf-8") as f:
        kayitli = {json.loads(s)["madde"] for s in f if s.strip()}
    return sorted({int(n) for n in re.findall(r"Madde\s+(\d+)", cevap)} & kayitli)


def asistana_sor(soru: str, sensor: dict, p_goruntu: dict, prosedur: list) -> dict:
    """H11: Soruyu önce 5 araçlı ajana (src/agent.py) sorar.
    Ajan çalışmazsa doğrudan bilgi tabanı aramasına (src/rag.py) düşer; o da çalışmazsa FOG-05 uyarısı döner."""
    bina = BINA_TIPLERI[ss.senaryo]
    try:
        from src.agent import ajana_sor, durum
        # Ajanın araçlarının okuyacağı o anki durum
        durum.update(
            sensor_satiri=sensor,
            kamera={"p_alev": p_goruntu["p_alev"], "p_duman": p_goruntu["p_duman"]},
            bina_tipi=bina,
            bolge=ss.senaryo,
            itfaiye_bildirildi=ss.dogrulandi,   # 112 simülasyonu zaten yazıldıysa ajan tekrar yazmaz
            tamamlanan_adimlar=[p["adim"] for p in prosedur[:ss.prosedur_adim]],
            gunluk=[],
        )
        cevap = ajana_sor(soru)
        # Ajanın yaptıklarını (araç çağrıları) arayüzün günlüğüne ve prosedür listesine aktar
        for kayit in durum["gunluk"]:
            gunluge_yaz(f"Ajan: {kayit['olay']}")
        while ss.prosedur_adim < len(prosedur) and prosedur[ss.prosedur_adim]["adim"] in durum["tamamlanan_adimlar"]:
            ss.prosedur_adim += 1
        return {"cevap": cevap, "kaynaklar": _kaynak_maddeler(cevap)}
    except Exception as ajan_hatasi:
        try:
            from src.rag import asistan_cevapla   # paket/Chroma yoksa burada hata verir
            sonuc = asistan_cevapla(soru, bina, ss.senaryo)
            sonuc["hata"] = (f"Ajan çalışmadı ({type(ajan_hatasi).__name__}: {ajan_hatasi}); "
                             "doğrudan bilgi tabanı araması kullanıldı.")
            return sonuc
        except Exception as hata:
            # Uygulama çökmesin; ama sebebi görünsün ki düzeltebilelim
            return {"cevap": ASISTAN_ULASILAMIYOR, "kaynaklar": [], "hata": f"{type(hata).__name__}: {hata}"}


# ================= SAYFA =================
st.markdown(
    '<div class="ust-bant"><h1>🔥 Yangın Tespit ve Müdahale Asistanı</h1>'
    '<p>Sensör + kamera verisini birleştirip yangını erken tespit eder, personele adım adım rehberlik eder.</p></div>',
    unsafe_allow_html=True,
)
st.sidebar.markdown("## 🔥 Yangın Asistanı")
st.sidebar.caption("Kalabalık binalar için erken tespit ve müdahale rehberi")

# ---- Geçmiş olaylar (FG-14, UC-08) ----
gorunum = st.sidebar.radio("Görünüm", ["Canlı izleme", "Geçmiş olaylar", "📷 Kameradan dene"])
if gorunum == "Geçmiş olaylar":
    st.subheader("Geçmiş olaylar")
    if GECMIS_YOLU.exists():
        gecmis = pd.read_csv(GECMIS_YOLU, encoding="utf-8").sort_values("zaman")
        st.dataframe(gecmis, hide_index=True)
    else:
        st.caption("Kayıtlı olay yok.")
    st.stop()   # canlı izleme bölümünü çizme

# ---- Kameradan dene: telefonla/bilgisayarla çekilen fotoğrafta alev ve duman arar ----
if gorunum == "📷 Kameradan dene":
    from src.vision import MODEL_YOLU as YOLO_YOLU

    st.subheader("📷 Kameradan dene")
    st.caption("Bir fotoğraf çekin ya da yükleyin; görüntü modeli (YOLOv8n, D-Fire) alev ve duman arar. "
               "Telefonda arka kamerayı kullanmak için **Fotoğraf yükle** seçeneğinden kamerayı açabilirsiniz.")
    if not YOLO_YOLU.exists() or importlib.util.find_spec("ultralytics") is None:
        st.warning("Görüntü modeli (models/fire_smoke.pt) ya da ultralytics paketi bulunamadı.")
        st.stop()

    kaynak = st.radio("Görüntü", ["Kamerayla çek", "Fotoğraf yükle"], horizontal=True)
    if kaynak == "Kamerayla çek":
        foto = st.camera_input("Fotoğraf çek")
    else:
        foto = st.file_uploader("Fotoğraf seç", type=["jpg", "jpeg", "png", "webp"])
    if foto is None:
        st.stop()

    from PIL import Image, ImageDraw, ImageFont

    from src.vision import vision_tahmin

    veri = foto.getvalue()

    def yuzde(x):   # 0.87 -> "%87" (Türkçe yazım)
        return f"%{round(x * 100)}"

    with st.spinner("Görüntü inceleniyor..."):
        sonuc = vision_tahmin(veri)

    # Bulunan alev/duman kutularını fotoğrafın üzerine çiz
    resim = Image.open(io.BytesIO(veri)).convert("RGB")
    cizim = ImageDraw.Draw(resim)
    kalinlik = max(3, resim.width // 200)
    yazi = ImageFont.load_default(size=max(16, resim.width // 30))
    for kutu in sonuc["kutular"]:
        renk = "red" if kutu["sinif"] == "alev" else "orange"
        x1, y1, x2, y2 = kutu["koordinatlar"]
        cizim.rectangle([x1, y1, x2, y2], outline=renk, width=kalinlik)
        cizim.text((x1 + kalinlik, y1 + kalinlik), f"{kutu['sinif']} {yuzde(kutu['guven'])}", fill=renk, font=yazi)

    en_yuksek = max(sonuc["p_alev"], sonuc["p_duman"])
    if en_yuksek >= 0.5:
        st.error(f"🔥 Yangın belirtisi görüldü (alev {yuzde(sonuc['p_alev'])}, duman {yuzde(sonuc['p_duman'])}).")
    elif en_yuksek >= KAMERA_GORDU_ESIK:
        st.warning(f"⚠️ Düşük güvenle alev/duman olabilir (alev {yuzde(sonuc['p_alev'])}, duman {yuzde(sonuc['p_duman'])}). "
                   "Operatör kontrol etmeli.")
    else:
        st.success("✅ Görüntüde alev ya da duman görülmedi.")

    k1, k2, k3 = st.columns(3)
    k1.metric("Alev", yuzde(sonuc["p_alev"]))
    k2.metric("Duman", yuzde(sonuc["p_duman"]))
    k3.metric("Füzyon (yalnız kamera)", fuzyon(0.0, sonuc).replace("DOGRULANMIS", "DOĞRULANMIŞ").replace("SUPHELI", "ŞÜPHELİ"))
    st.image(resim, width="stretch")
    st.caption("Füzyon kuralına göre tek kaynak (yalnız kamera) ancak çok eminse (%95) yangını tek başına doğrular; "
               "gerçek sistemde karar sensörle birlikte verilir.")
    st.stop()

secim = st.sidebar.selectbox("Senaryo", list(SENARYOLAR.keys()))
if st.sidebar.button("Senaryoyu Başlat", type="primary"):
    senaryoyu_baslat(secim)

adimlar = None
if ss.senaryo is None:
    st.info("Soldan bir senaryo seçip **Senaryoyu Başlat**'a basın.")
else:
    adimlar = senaryo_yukle(SENARYOLAR[ss.senaryo])
    adim = adimlar[ss.adim]
    sensor = adim["sensor_satiri"]
    p_sensor = sensor_olasiligi(adim)
    p_goruntu = goruntu_olasiligi(adim)
    ham = fuzyon(p_sensor, p_goruntu)

    # TS-10: kameranın dumanı ve alevi ilk gördüğü anı günlüğe bir kez yaz
    if not ss.duman_goruldu and p_goruntu["p_duman"] >= KAMERA_GORDU_ESIK:
        ss.duman_goruldu = True
        gunluge_yaz(f"Kamera duman gördü (p_duman = {virgullu(p_goruntu['p_duman'])})")
    if not ss.alev_goruldu and p_goruntu["p_alev"] >= KAMERA_GORDU_ESIK:
        ss.alev_goruldu = True
        gunluge_yaz(f"Kamera alev gördü (p_alev = {virgullu(p_goruntu['p_alev'])})")

    yeni = seviye_belirle(ham)

    # Zaman aşımı: operatör GERI_SAYIM_SN içinde yanıt vermediyse güvenli tarafa düş
    if yeni == "SUPHELI" and ss.supheli_baslangic is not None:
        if time.time() - ss.supheli_baslangic >= GERI_SAYIM_SN:
            gunluge_yaz(f"Operatör {GERI_SAYIM_SN} sn yanıt vermedi — alarm otomatik yükseltildi")
            yeni = "DOGRULANMIS"

    seviye_degistir(yeni)

    # ---- Sensör paneli ----
    durum = "oynatılıyor" if ss.calisiyor else "bitti"
    st.subheader(f"{ss.senaryo} — Saniye {adim['saniye']} ({durum})")

    onceki = adimlar[ss.adim - 1]["sensor_satiri"] if ss.adim > 0 else None
    sutunlar = st.columns(len(GOSTERILECEK_SENSORLER))
    for sutun, (anahtar, (ad, birim)) in zip(sutunlar, GOSTERILECEK_SENSORLER.items()):
        deger = sensor.get(anahtar)
        fark = None
        if onceki is not None and deger is not None and anahtar in onceki:
            fark = round(deger - onceki[anahtar], 2)
        sutun.metric(ad, f"{deger} {birim}", delta=fark, delta_color="inverse")

    kaynak = "gerçek modeller" if GERCEK_MODEL else "kayıtlı model çıktısı"
    sol_kolon, sag_kolon = st.columns([3, 2], gap="large")
    with sol_kolon:
        kare_yolu = KOK / "scenarios" / "kareler" / adim["kare"]
        if kare_yolu.exists():
            st.image(str(kare_yolu), caption=f"📹 Kamera karesi: {adim['kare']}", width="stretch")
        else:
            st.caption(f"Kamera karesi: {adim['kare']} (dosya yok)")
    with sag_kolon:
        seviye_kutusu(ss.seviye)
        st.markdown(f"**Model olasılıkları** ({kaynak})")
        for ad, deger in (("🌡️ Sensör", p_sensor), ("🔥 Alev", p_goruntu["p_alev"]), ("💨 Duman", p_goruntu["p_duman"])):
            st.progress(min(max(float(deger), 0.0), 1.0), text=f"{ad}: {deger:.2f}")

    # ---- Operatör doğrulama paneli (yalnızca ŞÜPHELİ'de) ----
    if ss.seviye == "SUPHELI":
        gecen = time.time() - ss.supheli_baslangic
        kalan = max(0, GERI_SAYIM_SN - int(gecen))
        st.progress(kalan / GERI_SAYIM_SN, text=f"Operatör yanıtı bekleniyor — kalan süre: {kalan} sn")

        sol, sag = st.columns(2)
        if sol.button("Onayla — gerçek yangın", type="primary", key="onay"):
            ss.karar = "ONAY"
            gunluge_yaz("Operatör onayladı: gerçek yangın")
            seviye_degistir("DOGRULANMIS")
            st.rerun()
        if sag.button("Reddet — yanlış alarm", key="red"):
            ss.karar = "RED"
            ss.red_zamani = time.time()
            ss.supheli_baslangic = None
            gunluge_yaz("Operatör reddetti: yanlış alarm")
            seviye_degistir("NORMAL")
            st.rerun()

        # H12: CLIP ikinci görüşü (yalnızca bilgi; karar operatörün)
        if CLIP_VAR:
            try:
                st.info(_clip_notu(adim["kare"]))
            except Exception:
                pass   # CLIP çalışmazsa operatör paneli yine çalışır

        # Şüpheli durumda yapılacaklar (kb/prosedur_adimlari.jsonl, seviye = SUPHELI)
        with st.expander("Şüpheli durumda yapılacaklar", expanded=True):
            try:
                for p in prosedur_yukle("SUPHELI"):
                    st.write(f"{p['adim']}. {p['eylem']} {madde_yazisi(p['ilgili_madde'])}")
            except Exception:
                st.error("Prosedür dosyası okunamadı. 112'yi arayın.")

    # ---- NORMAL seviyede vardiya kontrol listesi ----
    if ss.seviye == "NORMAL":
        with st.expander("Vardiya kontrol listesi (NORMAL seviye)"):
            try:
                for p in prosedur_yukle("NORMAL"):
                    st.write(f"{p['adim']}. {p['eylem']} {madde_yazisi(p['ilgili_madde'])}")
            except Exception:
                st.error("Prosedür dosyası okunamadı.")

    # ---- Müdahale Asistanı (yalnızca DOĞRULANMIŞ'ta) ----
    if ss.seviye == "DOGRULANMIS":
        st.divider()
        st.subheader("🧯 Müdahale Asistanı")
        try:
            prosedur = prosedur_yukle("DOGRULANMIS")
        except Exception:
            st.error("Prosedür dosyası okunamadı. 112'yi arayın.")
            prosedur = []

        # Tamamlanan adımlar üstte ✓ ile; sonraki adımlar gizli (KK-09)
        for p in prosedur[:ss.prosedur_adim]:
            st.write(f"✓ {p['adim']}. {p['eylem']} {madde_yazisi(p['ilgili_madde'])}")

        if ss.prosedur_adim < len(prosedur):
            p = prosedur[ss.prosedur_adim]
            st.markdown(f"**{p['adim']}. {p['eylem']}** {madde_yazisi(p['ilgili_madde'])}")
            st.caption(p["aciklama"])
            if st.button("Tamamlandı", type="primary", key=f"tamam_{ss.prosedur_adim}"):
                ss.prosedur_adim += 1
                gunluge_yaz(f"Adım {p['adim']} tamamlandı: {p['eylem']}")
                if ss.prosedur_adim == len(prosedur):
                    gunluge_yaz("Prosedür tamamlandı")
                st.rerun()
        elif prosedur:
            st.success("Prosedür tamamlandı")

        # ---- Serbest soru kutusu (FG-09, FG-10, KK-03) ----
        # form: yazarken sayfa yenilenmesin, yalnızca "Sor"a basınca gönderilsin
        with st.form("soru_formu", clear_on_submit=False):
            soru = st.text_input("Soru sor:")
            sor = st.form_submit_button("Sor")
        if sor and soru.strip():
            gunluge_yaz(f"Asistana soruldu: {soru.strip()}")
            with st.spinner("Asistan cevaplıyor..."):
                ss.asistan_cevabi = asistana_sor(soru.strip(), sensor, p_goruntu, prosedur)
        if ss.asistan_cevabi:
            st.info(ss.asistan_cevabi["cevap"])
            if ss.asistan_cevabi["kaynaklar"]:
                st.caption("Kaynaklar: " + ", ".join(f"Madde {m}" for m in ss.asistan_cevabi["kaynaklar"]))
            if ss.asistan_cevabi.get("hata"):
                st.caption(f"Teknik ayrıntı: {ss.asistan_cevabi['hata']}")

# ---- Olay günlüğü ----
st.divider()
st.subheader("📋 Olay günlüğü")
if ss.gunluk:
    df = pd.DataFrame(ss.gunluk)
    st.dataframe(df, hide_index=True)
    st.download_button(
        "Günlüğü CSV indir",
        data=df.to_csv(index=False).encode("utf-8-sig"),   # utf-8-sig: Excel'de Türkçe karakterler bozulmaz
        file_name="olay_gunlugu.csv",
        mime="text/csv",
    )
else:
    st.caption("Kayıtlı olay yok.")   # FG-13 / UC-07 metni

# ---- Bir sonraki saniyeye geç ----
# Senaryo oynuyorsa ya da operatör yanıtı bekleniyorsa 1 sn bekleyip sayfayı yeniden çalıştır
if adimlar is not None and (ss.calisiyor or ss.seviye == "SUPHELI"):
    time.sleep(1)
    if ss.calisiyor:
        if ss.adim < len(adimlar) - 1:
            ss.adim += 1
        else:
            ss.calisiyor = False
            gunluge_yaz("Senaryo bitti")
    st.rerun()