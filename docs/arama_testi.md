# RAG arama testi sonuçları (23 Ekim 2026)

Model: `BAAI/bge-m3` · Veritabanı: Chroma (`kb/chroma_db`, koleksiyon `yonetmelik`) · Kod: `src/rag_deneme.py`

**Benzerlik testi:** "Yangında asansör kullanılır mı?" → asansör cümlesi 0,798, hava cümlesi 0,357. Sistem çalışıyor ✅
**Yüklenen madde sayısı:** 36 (`kb/maddeler.jsonl` satır sayısıyla aynı)

| # | Soru | İlk 3 sonuç (benzerlik) | Değerlendirme |
|---|------|-------------------------|---------------|
| 1 | Yangında asansör kullanılır mı? | 63 asansör (0,65), 62 asansör (0,63), 34 kaçış (0,60) | ✅ Doğru maddeler ilk iki sırada |
| 2 | Elektrik kesilince kaçış yolları nasıl aydınlatılır? | 70, 71, 72 aydınlatma (0,67 / 0,64 / 0,58) | ✅ Üçü de doğru konu |
| 3 | Yangın alarmı çalınca ilk ne yapmalıyım? | 75 alarm (0,66), 128 ekip (0,62), 76 alarm (0,61) | ✅ 75 ve 76 doğru, 128 kısmen ilgili |
| 4 | Küçük bir yangını nasıl söndürürüm? | 75 alarm (0,56), 99 söndürme (0,56), 136 iç düzenleme (0,55) | ⚠️ Doğru madde (99) 2. sırada, skorlar birbirine çok yakın |
| 5 | Koridor dumanla dolarsa ne olur? | 88 duman (0,47), 85 duman (0,45), 34 kaçış (0,45) | ⚠️ Konu doğru ama skorlar düşük; koridor/kaçış yolu dumanına özel madde yok |

**Notlar / sonraki adımlar**
- 5 sorunun 3'ünde doğru madde 1. sırada, 5'inin hepsinde ilk 3 içinde.
- Uzun maddeler (72, 81, 99: 3000+ karakter) tek vektöre sıkışıyor; H8+'da fıkra bazında parçalamak (chunking) skorları iyileştirebilir.
- Metadata'daki `konu` alanıyla filtreleme (ör. soru "duman" içeriyorsa `where={"konu": "duman"}`) denenebilir.
- `kb/chroma_db` klasörü GitHub'a yüklenmedi (.gitignore); `python src/rag_deneme.py` ile 1-2 dakikada yeniden oluşturulur.

---

# Arama düzeltmesi: madde başına iki vektör (6 Aralık 2026)

**Sorun:** 20 soruluk asistan testinde 3. soru ("Yangın alarmı çalınca ilk ne yapmalıyım?") yanlış cevaplandı; beklenen Madde 77 aramada **30. sıradaydı**. Sebep madde uzunluğu değil (Madde 77 yalnızca 472 karakter): Madde 77'nin metni panelin nereye kurulacağını anlatıyor, personelin yapacağı iş ("paneldeki bölge adını not al") yalnızca `eylem_adimi` alanında yazıyor ve bu alan aramaya hiç girmiyordu.

**Düzeltme (`src/rag_deneme.py`, `src/rag.py`):** Her madde iki vektörle saklanıyor: yönetmelik metni ve eylem adımı. Soruya hangisi daha yakınsa madde o skorla sıralanıyor; aynı madde bir kez alınıyor. Gemini'ye yine maddenin kendi metni gönderiliyor.

**Sonuç (15 "bilgi tabanında var" sorusu, Gemini'ye giden ilk 5 madde):**

| | Eski (yalnız metin) | Yeni (metin + eylem adımı) |
|---|---|---|
| Beklenen maddelerin **hepsi** ilk 5'te | 11 / 15 | **14 / 15** |
| 3. soru: Madde 77'nin sırası | 30 | **1** |
| Yukarıdaki 5 deneme sorusunda 1. sıradaki madde | 63, 70, 75, 75, 88 | 63, 70, **77**, **99**, 40 |

Yukarıdaki tabloda ⚠️ işaretli 4. soruda doğru madde (99) artık birinci; 5. soruda birinci sıraya "kaçış merdiveninin girişi dumanlıysa öbür merdivene yönlendir" (Madde 40) geliyor.

Tek eksik 6. soru: beklenen Madde 30 ve 82; Madde 30 birinci sırada geliyor, Madde 82 ilk 5'e girmiyor.

**Dikkat:** Eylem adımlarını ekip yazdı ve test soruları bu adımlara benzer bir dille yazılmış olabilir; bu yüzden yeni sonuç gerçek kullanıcı sorularındaki başarıyı bir miktar olduğundan iyi gösterebilir. Gemini'nin cevapları bu düzeltmeyle yeniden değerlendirilmeli (20 soru tekrar sorulup `docs/asistan_test_seti.xlsx` güncellenmeli).

Chroma'yı yeniden kurmak için: `python src/rag_deneme.py` (eski koleksiyon silinip yeniden oluşturulur).
