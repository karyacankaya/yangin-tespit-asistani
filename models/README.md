# models/

Eğitilmiş model dosyaları boyutları nedeniyle GitHub'a yüklenmez (`.gitignore`).
Ekibin ortak Drive klasöründeki **Modeller** klasöründen indirip buraya koyun:

| Dosya | Ne işe yarar | Kullanan kod |
|---|---|---|
| `sensor_model.joblib` | Sensör modeli (Random Forest, 12 sensör kanalı) | `src/sensor.py` |
| `fire_smoke.pt` | Görüntü modeli (YOLOv8n, D-Fire; sınıf 0 = duman, 1 = alev) | `src/vision.py` |

Dosyalar yoksa uygulama yine açılır; senaryo dosyalarındaki kayıtlı model çıktılarıyla çalışır.

## Model sürümleri

Sistemde kullanılan her modelin hangi veriyle, ne zaman ve hangi ayarla eğitildiği. Bir model yeniden eğitilirse bu tabloya yeni bir satır eklenir; eski dosya silinmez, Drive'da tarihli adla saklanır.

| Model | Dosya / kaynak | Veri | Eğitim | Sonuç (test) | Notebook |
|---|---|---|---|---|---|
| Sensör: Random Forest (50 ağaç, derinlik 4) | `sensor_model.joblib` (Drive > Modeller) | Smoke Detection, 62.630 satır; oturum içinde zamana göre %60 / %20 / %20 | Ekim 2026 (Drive'a 23 Ekim'de yüklendi), scikit-learn 1.9.1, eşik 0,8 doğrulamada seçildi | recall 0,989 · ROC-AUC 0,991 | `notebooks/02_sensor_modeller.ipynb` |
| Görüntü: YOLOv8n | `fire_smoke.pt` (Drive > Modeller) | D-Fire, eğitim klasöründe 14.153 görüntü (YOLO 14.122'sini okudu), val 3.101 | 27 Ekim 2026, Colab T4, 50 epoch, 416 px, batch 16 | mAP@0.5 0,731 (duman 0,804, alev 0,658); 200 yangınsız görüntüde yanlış alarm %2,5 | `notebooks/04_yolo_egitim.ipynb` |
| Çok-modlu ikinci görüş: CLIP ViT-B/32 | `openai/clip-vit-base-patch32` (Hugging Face, ilk çalıştırmada iner) | Eğitim yok (sıfır-atış) | — | Veto olarak reddedildi; operatöre not olarak kullanılıyor | `notebooks/05_clip_ikinci_gorus.ipynb` |
| Gömme modeli: bge-m3 | `BAAI/bge-m3` (Hugging Face, ilk çalıştırmada iner, yaklaşık 2,2 GB) | Eğitim yok; 36 madde `kb/chroma_db`'ye yüklenir (Drive > Modeller > `chroma_db.zip`) | — | Arama testi: `docs/arama_testi.md` | `src/rag_deneme.py` |

**Füzyon eşikleri** model değil, kural sabitleridir (`src/fusion.py`); ölçümü `notebooks/07_fuzyon_esik.ipynb` içindedir.

## Bilinen ayrıntılar

- Eğitimdeki yaml'da sınıf adları ters yazıldığı için ilk `fire_smoke.pt` dosyasının içindeki ad sözlüğü terstir (`{0: 'fire', 1: 'smoke'}`); adları düzeltilmiş kopya notebook 04 Bölüm 4'te üretildi. Ağırlıklar iki dosyada da aynıdır ve `src/vision.py` adlara değil sınıf numarasına baktığı için hangisi kullanılırsa kullanılsın sonuç değişmez.
- Drive'daki `DFire/runs/fire_smoke_model-2` klasörü aynı ayarlarla yanlışlıkla yeniden başlatılıp yarıda kalmış bir eğitimdir; sistem bunu kullanmaz.
- `sensor_model.joblib` başka bir scikit-learn sürümüyle açılırsa uyarı verebilir ya da hiç açılmayabilir; `requirements.txt`'deki sürüm kullanılmalıdır.
