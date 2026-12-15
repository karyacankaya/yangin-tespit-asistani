# 🔥 Yangın Tespit ve Müdahale Asistanı

[![testler](https://github.com/karyacankaya/yangin-tespit-asistani/actions/workflows/test.yml/badge.svg)](https://github.com/karyacankaya/yangin-tespit-asistani/actions/workflows/test.yml)

🌐 **Canlı uygulama:** https://yangin-tespit-asistani.streamlit.app/

**Kalabalık binalarda sensör + kamera verisini birleştirip yangını erken tespit eden ve personele adım adım müdahale rehberliği yapan yapay zekâ asistanı.**

---

## 👥 Ekip

- Büşra Şen
- Halime Karya Çankaya
- Gizem Beklen
- Ecem Topcu

---

## 📁 Klasör Yapısı

```
yangin-tespit-asistani/
├── app/            # Streamlit web arayüzü (main.py)
├── src/            # Çekirdek kod: sensor.py, vision.py, fusion.py, rag.py, agent.py, multimodal.py
├── notebooks/      # 01-02 sensör, 03-04 D-Fire ve YOLO (Colab), 05 CLIP, 06 tokenizasyon, 07 füzyon eşikleri
├── kb/             # Bilgi tabanı: maddeler.jsonl, prosedur_adimlari.jsonl, sistem_promptu.txt
├── scenarios/      # S1, S2, S3 senaryoları (gerçek veriden) + kareler/ + senaryo_uret.py
├── models/         # Eğitilmiş model dosyaları (GitHub'a yüklenmez, bkz. models/README.md)
├── tests/          # Otomatik testler (pytest)
└── docs/           # Vize belgeleri (Use Case, Kabul Kriterleri, Test Senaryoları) ve diyagramlar
```

> 📦 **Veri setleri ve model dosyaları GitHub'da değildir.** Boyutları nedeniyle ekibin ortak Google Drive klasöründe tutulur:
> [Ortak Drive klasörü](https://drive.google.com/drive/folders/1ROSX4iXgNkw5IpC1Be5XCxi3V6MiOJqO) → `csv dosyası/`, `Modeller/`, `veri seti/DFire/`, `grafikler/`

---

## 🚀 Çalıştırma

```bash
pip install -r requirements.txt
# Drive > Modeller klasöründeki sensor_model.joblib ve fire_smoke.pt dosyalarını models/ içine koyun
streamlit run app/main.py
```

Model dosyaları yoksa uygulama yine açılır; senaryo dosyalarındaki kayıtlı model çıktılarıyla çalışır.

Notebook 05 ve 07 D-Fire'ın val ve test görüntülerini kullanır. Drive > `veri seti/DFire/` klasörünü proje klasörünün **yanına** (`../DFire/data/`) koyun ya da yolu `DFIRE_KLASORU` ortam değişkeniyle verin.

### Docker ile çalıştırma

```bash
docker build -t yangin-asistani .
docker run --rm -p 8501:8501 --env-file .env yangin-asistani
```

Tarayıcıda `http://localhost:8501` açılır. İmaj kurulurken bge-m3 indirilir ve bilgi tabanı (Chroma) imajın içinde hazırlanır; ilk kurulum uzun sürer ve imaj birkaç GB'tır. `.env` dosyasında `GEMINI_API_KEY` olmalıdır.

## 🧪 Testler

```bash
python -m pytest
```

Füzyon kuralları, asistanın güvenlik kuralları (Gemini kapalıyken 112 uyarısı, uydurma madde numarasının kaynak sayılmaması; gerçek Gemini'ye bağlanmadan), senaryoların beklenen seviyeleri (S1 hiç alarm yok, S2 ŞÜPHELİ'de kalır, S3 DOĞRULANMIŞ olur) ve — model dosyaları varsa — sensör, görüntü ve CLIP modelleri test edilir. Model dosyası olmayan testler hata vermez, atlanır (SKIPPED).

## 🤖 Modeller (özet)

| Model | Veri | Sonuç |
|---|---|---|
| Sensör: Random Forest (50 ağaç, derinlik 4) | Smoke Detection (62.630 satır, 12 kanal) | Test: recall 0,989, ROC-AUC 0,991, eşik 0,8 |
| Görüntü: YOLOv8n (50 epoch, 416 px) | D-Fire (sınıf 0 = duman, 1 = alev) | Test: mAP@0.5 0,731 (duman 0,804, alev 0,658); 200 yangınsız görüntüde yanlış alarm %2,5; 200 yangınlı görüntüde yakalama %93 |
| İkinci görüş: CLIP ViT-B/32 (sıfır-atış) | Eğitim yok | Veto olarak yakalamayı düşürdüğü için kullanılmadı; ŞÜPHELİ ekranında operatöre sahne notu verir (notebook 05) |
| Füzyon eşikleri | Sensör test bölmesi + D-Fire test bölmesi, aynı etiketle eşleştirilmiş | Şimdiki eşiklerle yanlış alarm %54,8; şüphe eşiği sensör 0,88 / kamera 0,25 olarak ayrılırsa %5,0, yakalama 0,998 (notebook 07) |

Ayrıntılı sürüm tablosu: [models/README.md](models/README.md).

---

*Bu proje, **Veri Madenciliği ve İş Zekâsı** dersi kapsamında Güz 2026 döneminde geliştirilmektedir.*
