"""H7: RAG bilgi tabanı denemesi.

Ne yapar?
  1) bge-m3 modeli ile kısa bir benzerlik testi yapar.
  2) kb/maddeler.jsonl dosyasındaki maddeleri Chroma'ya (kb/chroma_db) yükler.
  3) 5 deneme sorusu sorar ve en yakın 3 maddeyi ekrana yazar.

Çalıştırma (repo klasöründeyken):  python3 src/rag_deneme.py
"""
import json
from pathlib import Path

import chromadb
from sentence_transformers import SentenceTransformer

REPO = Path(__file__).resolve().parent.parent
JSONL_YOLU = REPO / "kb" / "maddeler.jsonl"
CHROMA_YOLU = REPO / "kb" / "chroma_db"

# ---------------------------------------------------------------
# 1) Modeli yükle (ilk çalıştırmada ~2 GB iner, sonra bilgisayarda kalır)
# ---------------------------------------------------------------
print("Model yükleniyor (ilk seferde birkaç dakika sürebilir)...")
model = SentenceTransformer("BAAI/bge-m3")

# ---------------------------------------------------------------
# 2) Benzerlik testi: soru, asansör cümlesine daha yakın çıkmalı
# ---------------------------------------------------------------
cumleler = [
    "Yangında asansör kullanılır mı?",
    "Asansörler yangın sırasında kullanılmaz.",
    "Bugün hava çok güzel.",
]
vektorler = model.encode(cumleler, normalize_embeddings=True)
benzerlik = model.similarity(vektorler, vektorler)
asansor_skoru = float(benzerlik[0][1])
hava_skoru = float(benzerlik[0][2])
print("\n--- Benzerlik testi ---")
print(f"Soru <-> asansör cümlesi : {asansor_skoru:.3f}")
print(f"Soru <-> hava cümlesi    : {hava_skoru:.3f}")
print("SONUÇ:", "Sistem çalışıyor ✅" if asansor_skoru > hava_skoru else "Bir sorun var ❌")

# ---------------------------------------------------------------
# 3) maddeler.jsonl dosyasını oku ve Chroma'ya yükle
# ---------------------------------------------------------------
maddeler = []
with open(JSONL_YOLU, encoding="utf-8") as f:
    for satir in f:
        if satir.strip():
            maddeler.append(json.loads(satir))

istemci = chromadb.PersistentClient(path=str(CHROMA_YOLU))
# Koleksiyon her çalıştırmada sıfırdan kurulur (eski biçimdeki kayıtlar kalmasın)
if "yonetmelik" in [k.name for k in istemci.list_collections()]:
    istemci.delete_collection("yonetmelik")
koleksiyon = istemci.create_collection("yonetmelik", metadata={"hnsw:space": "cosine"})

# Her madde İKİ vektörle saklanır:
#   "metin": yönetmeliğin kendi metni
#   "eylem": maddenin personel için yazılmış eylem adımı (kb/maddeler.jsonl -> eylem_adimi)
# Neden? Bazı maddelerde personelin yapacağı iş metinde açıkça yazmaz. Örneğin Madde 77 panelin
# nereye kurulacağını anlatır; "paneldeki bölge adını not al" adımı yalnızca eylem_adimi'nda geçer.
# Yalnız metin gömüldüğünde "Alarm çalınca ilk ne yapmalıyım?" sorusunda Madde 77 30. sıradaydı.
# İki vektörün hangisi soruya daha yakınsa o sayılır (src/rag.py aynı maddeyi bir kez alır).
# Gemini'ye her iki durumda da maddenin KENDİ METNİ gönderilir (documents = metin).
print(f"\n{len(maddeler)} madde vektöre çevriliyor (metin + eylem adımı)...")
metinler = [m["metin"] for m in maddeler]
metin_vektorleri = model.encode(metinler, normalize_embeddings=True, show_progress_bar=True)
eylem_vektorleri = model.encode([m["eylem_adimi"] for m in maddeler], normalize_embeddings=True)


def meta(m, parca):
    return {
        "madde": m["madde"],
        "parca": parca,
        "konu": m["konu"],
        "bina_tipleri": ", ".join(m["bina_tipleri"]),  # Chroma liste kabul etmez
        "eylem_adimi": m["eylem_adimi"],
        "kaynak": m["kaynak"],
    }


koleksiyon.add(
    ids=[f"madde_{m['madde']}_metin" for m in maddeler] + [f"madde_{m['madde']}_eylem" for m in maddeler],
    embeddings=metin_vektorleri.tolist() + eylem_vektorleri.tolist(),
    documents=metinler + metinler,
    metadatas=[meta(m, "metin") for m in maddeler] + [meta(m, "eylem") for m in maddeler],
)
print("Koleksiyondaki vektör sayısı:", koleksiyon.count(), f"({len(maddeler)} madde x 2)")

# ---------------------------------------------------------------
# 4) Arama testi: 5 deneme sorusu
# ---------------------------------------------------------------
sorular = [
    "Yangında asansör kullanılır mı?",
    "Elektrik kesilince kaçış yolları nasıl aydınlatılır?",
    "Yangın alarmı çalınca ilk ne yapmalıyım?",
    "Küçük bir yangını nasıl söndürürüm?",
    "Koridor dumanla dolarsa ne olur?",
]
print("\n--- Arama testi ---")
for soru in sorular:
    soru_vektoru = model.encode([soru], normalize_embeddings=True).tolist()
    sonuc = koleksiyon.query(query_embeddings=soru_vektoru, n_results=10)
    print(f"\nSORU: {soru}")
    gorulen = set()
    for bilgi, mesafe in zip(sonuc["metadatas"][0], sonuc["distances"][0]):
        if bilgi["madde"] in gorulen:   # aynı maddenin ikinci vektörü: atla
            continue
        gorulen.add(bilgi["madde"])
        print(f"  {len(gorulen)}. Madde {bilgi['madde']} ({bilgi['konu']}), benzerlik {1 - mesafe:.2f} [{bilgi['parca']}]")
        print(f"     Eylem: {bilgi['eylem_adimi']}")
        if len(gorulen) == 3:
            break