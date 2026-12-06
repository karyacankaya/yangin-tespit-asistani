"""H12 — Çok-modlu ikinci görüş (CLIP, sıfır-atış): kamera karesinin ne tür bir sahne olduğunu tahmin eder.

YOLO yalnızca "alev / duman kutusu var mı" diye bakar. Buhar, sis, bulut veya parlak ışık gibi
yangına benzeyen sahnelerde yanılabilir (bkz. notebooks/04_yolo_egitim.ipynb, Bölüm 6).
CLIP ise görüntüyü bir dizi metin tarifiyle ("bir buhar fotoğrafı", "bir duman fotoğrafı"...)
karşılaştırır ve hangisine daha çok benzediğini söyler. Bu model hiç ek eğitim almadı (sıfır-atış).

Sistemdeki rolü: ŞÜPHELİ seviyesinde operatöre bir NOT gösterir ("sahne büyük olasılıkla buhar").
Alarm seviyesini DEĞİŞTİRMEZ; son kararı operatör verir. Neden veto olarak kullanılmadığı
notebooks/05_clip_ikinci_gorus.ipynb içinde ölçülmüştür.

Kullanım (başka bir dosyadan):
    from src.multimodal import sahne_tahmini, operator_notu
    sonuc = sahne_tahmini(open("kare.jpg", "rb").read())
    print(operator_notu(sonuc))

Deneme (repo klasöründeyken):  python src/multimodal.py scenarios/kareler/AoF06856.jpg

Model (openai/clip-vit-base-patch32, yaklaşık 600 MB) ilk çalıştırmada Hugging Face'ten iner.
"""
import io
import sys

from PIL import Image

MODEL_ADI = "openai/clip-vit-base-patch32"

# Türkçe sahne adı -> CLIP'e verilen İngilizce tarif (CLIP İngilizce metinle eğitildi).
# Tarifler ölçümden ÖNCE yazıldı ve sonuçlara bakılarak değiştirilmedi.
SAHNELER = {
    "alev": "a photo of fire with flames",
    "duman": "a photo of smoke from a fire",
    "buhar": "a photo of steam or water vapor",
    "sis": "a photo of fog or mist",
    "bulut": "a photo of clouds in the sky",
    "parlak ışık": "a photo of bright lights or reflections at night",
    "olağan sahne": "a photo of an ordinary scene with nothing burning",
}
YANGIN_SAHNELERI = ("alev", "duman")

_hazir = {}  # model ve işlemci ilk çağrıda bir kez yüklenir


def _yukle():
    if not _hazir:
        import torch  # ağır kütüphaneler yalnızca gerektiğinde yüklenir
        from transformers import CLIPModel, CLIPProcessor

        model = CLIPModel.from_pretrained(MODEL_ADI).eval()
        islemci = CLIPProcessor.from_pretrained(MODEL_ADI)
        metin = islemci(text=list(SAHNELER.values()), return_tensors="pt", padding=True)
        _hazir.update(torch=torch, model=model, islemci=islemci, metin=metin)
    return _hazir


def sahne_tahmini(goruntu_bytes: bytes) -> dict:
    """Bir kameradan gelen karenin sahne tahminini döndürür.

    Dönen sözlük:
        {
            "sahne":       en olası sahnenin Türkçe adı (ör. "buhar"),
            "guven":       o sahnenin olasılığı (0-1),
            "p_yangin":    alev + duman sahnelerinin toplam olasılığı (0-1),
            "olasiliklar": {sahne adı: olasılık, ...}
        }
    """
    h = _yukle()
    torch = h["torch"]
    goruntu = Image.open(io.BytesIO(goruntu_bytes)).convert("RGB")
    with torch.no_grad():
        girdi = h["islemci"](images=goruntu, return_tensors="pt")
        cikti = h["model"](pixel_values=girdi["pixel_values"], **h["metin"])
        # Görüntünün her tarifle benzerliği -> softmax ile olasılık (toplamı 1)
        olasilik = cikti.logits_per_image.softmax(dim=-1)[0]
    olasiliklar = {ad: round(float(p), 3) for ad, p in zip(SAHNELER, olasilik)}
    sahne = max(olasiliklar, key=olasiliklar.get)
    return {
        "sahne": sahne,
        "guven": olasiliklar[sahne],
        "p_yangin": round(sum(olasiliklar[s] for s in YANGIN_SAHNELERI), 3),
        "olasiliklar": olasiliklar,
    }


def operator_notu(sonuc: dict) -> str:
    """ŞÜPHELİ ekranında operatöre gösterilecek tek satırlık not."""
    return (
        f"İkinci görüş (CLIP): sahne büyük olasılıkla **{sonuc['sahne']}** (%{sonuc['guven'] * 100:.0f}). "
        f"Yangın benzeri sahne olasılığı %{sonuc['p_yangin'] * 100:.0f}. "
        "Bu not alarm seviyesini değiştirmez; karar operatöründür."
    )


if __name__ == "__main__":
    dosya = sys.argv[1] if len(sys.argv) > 1 else "scenarios/kareler/AoF06856.jpg"
    with open(dosya, "rb") as f:
        sonuc = sahne_tahmini(f.read())
    print(dosya, "->", sonuc)
    print(operator_notu(sonuc))
