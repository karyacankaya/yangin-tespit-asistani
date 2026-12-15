# RAG asistanının güvenlik kurallarını test eder (kabul kriterleri: FOG-05, kaynak gösterme).
# Gerçek Gemini'ye, bge-m3'e ya da Chroma'ya BAĞLANMAZ: hepsi sahte (taklit) nesnelerle
# değiştirilir. Bu yüzden internet, API anahtarı ve büyük model gerekmez; CI'da da çalışır.
import sys
import types
from pathlib import Path

import pytest

# chromadb, sentence_transformers ve google-genai ağır paketler; CI'da kurulu değiller.
# Kurulu değilse src.rag'ın import edebilmesi için boş yerine-geçen modüller koyuyoruz.
# (Testlerde zaten gerçek nesneler kullanılmıyor.)
def _yoksa_sahte_modul(ad, **ozellikler):
    try:
        __import__(ad)
    except ImportError:
        modul = types.ModuleType(ad)
        for k, v in ozellikler.items():
            setattr(modul, k, v)
        sys.modules[ad] = modul


class _Kutu:
    """types.GenerateContentConfig gibi sınıfların yerine: aldığı ayarları saklar."""
    def __init__(self, **kw):
        self.__dict__.update(kw)


_yoksa_sahte_modul("chromadb")
_yoksa_sahte_modul("sentence_transformers", SentenceTransformer=object)
try:
    from google import genai  # noqa: F401
    from google.genai import types as _gtypes  # noqa: F401
except ImportError:
    google = sys.modules.setdefault("google", types.ModuleType("google"))
    google.__path__ = []
    genai_mod = types.ModuleType("google.genai")
    types_mod = types.ModuleType("google.genai.types")
    for ad in ("HttpOptions", "HttpRetryOptions", "GenerateContentConfig"):
        setattr(types_mod, ad, _Kutu)
    genai_mod.types = types_mod
    genai_mod.Client = object
    google.genai = genai_mod
    sys.modules["google.genai"] = genai_mod
    sys.modules["google.genai.types"] = types_mod

from src import rag  # noqa: E402

KOK = Path(__file__).resolve().parent.parent


# ---------- Sahte parçalar ----------

class SahteModel:
    """bge-m3 yerine: her soruya aynı vektörü döner."""
    def __init__(self, hata=None):
        self.hata = hata

    def encode(self, cumleler, normalize_embeddings=True):
        if self.hata:
            raise self.hata

        class _V:
            def tolist(self_inner):
                return [[0.1, 0.2, 0.3]]
        return _V()


class SahteKoleksiyon:
    """Chroma yerine: verilen (madde, bina_tipleri) listesini benzerlik sırasıyla döner."""
    def __init__(self, kayitlar):
        self.kayitlar = kayitlar

    def query(self, query_embeddings, n_results):
        kayitlar = self.kayitlar[:n_results]
        return {
            "documents": [[f"Madde {m} metni" for m, _ in kayitlar]],
            "metadatas": [[{"madde": m, "bina_tipleri": t, "eylem_adimi": f"özet {m}"}
                           for m, t in kayitlar]],
        }


class SahteGemini:
    """Gemini istemcisi yerine: ya sabit bir cevap döner ya da hata fırlatır."""
    def __init__(self, cevap="", hata=None):
        self.gonderilen = None
        self.ayarlar = None
        dis = self

        class _Modeller:
            def generate_content(self, model, contents, config):
                dis.gonderilen = contents
                dis.ayarlar = config
                if hata:
                    raise hata
                return types.SimpleNamespace(text=cevap)
        self.models = _Modeller()


VARSAYILAN_KAYITLAR = [
    (76, "otel,avm,kampus"),
    (62, "otel,avm,kampus"),
    (76, "otel,avm,kampus"),   # aynı maddenin ikinci vektörü (iki vektörlü arama)
    (81, "kampus"),            # otel değil: elenmeli
    (75, "otel,avm"),
    (85, "otel"),
    (47, "avm,otel"),
    (136, "otel,avm,kampus"),  # 6. uygun madde: KAC_MADDE=5 olduğu için gitmemeli
]


@pytest.fixture
def kur(monkeypatch):
    """rag._hazir'ı sahte parçalarla doldurur; testten sonra eski hâline döner."""
    def _kur(cevap="", gemini_hatasi=None, model_hatasi=None, kayitlar=VARSAYILAN_KAYITLAR):
        gemini = SahteGemini(cevap=cevap, hata=gemini_hatasi)
        sahte = {
            "model": SahteModel(hata=model_hatasi),
            "koleksiyon": SahteKoleksiyon(kayitlar),
            "gemini": gemini,
            "sistem_promptu": "TEST PROMPTU",
        }
        monkeypatch.setattr(rag, "_hazir", sahte)
        return gemini
    return _kur


# ---------- FOG-05: asistan çökmez, 112 uyarısı verir ----------

def test_gemini_hata_verirse_112_uyarisi(kur):
    kur(gemini_hatasi=TimeoutError("504 DEADLINE_EXCEEDED"))
    sonuc = rag.asistan_cevapla("Asansör kullanılır mı?", "otel", "3. kat")
    assert sonuc == {"cevap": rag.ASISTAN_ULASILAMIYOR, "kaynaklar": []}
    assert "112" in sonuc["cevap"]


def test_kota_dolarsa_112_uyarisi(kur):
    kur(gemini_hatasi=Exception("429 RESOURCE_EXHAUSTED"))
    sonuc = rag.asistan_cevapla("Kademeli tahliye nedir?", "otel", "lobi")
    assert sonuc["cevap"] == rag.ASISTAN_ULASILAMIYOR


def test_arama_modeli_hata_verirse_112_uyarisi(kur):
    kur(model_hatasi=OSError("model indirilemedi"))
    sonuc = rag.asistan_cevapla("Duman var ne yapayım?", "otel", "mutfak")
    assert sonuc == {"cevap": rag.ASISTAN_ULASILAMIYOR, "kaynaklar": []}


def test_anahtar_yoksa_gelistirici_acik_hata_gorur(monkeypatch):
    monkeypatch.setattr(rag, "_hazir", {})
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="GEMINI_API_KEY"):
        rag.asistan_cevapla("test", "otel", "lobi")


# ---------- Kaynaklar: yalnızca gerçekten gönderilen maddeler ----------

def test_uydurma_madde_kaynaklara_girmez(kur):
    kur(cevap="1. Merdiveni kullanın (Madde 62).\n2. Asansöre binmeyin (Madde 999).")
    sonuc = rag.asistan_cevapla("Asansör kullanılır mı?", "otel", "3. kat")
    assert sonuc["kaynaklar"] == [62]


def test_gonderilmeyen_gercek_madde_de_kaynaklara_girmez(kur):
    # 81 bilgi tabanında var ama otel için gönderilmedi; cevapta geçse bile kaynak sayılmaz
    kur(cevap="Kademeli tahliye yapın (Madde 81). Kapıları kapatın (Madde 76).")
    sonuc = rag.asistan_cevapla("Kademeli tahliye nedir?", "otel", "lobi")
    assert sonuc["kaynaklar"] == [76]


def test_kaynaksiz_cevapta_kaynak_listesi_bos(kur):
    kur(cevap="Bu konu bilgi tabanında kayıtlı değil, itfaiyenin talimatına uyun. "
              "Acil durum numarası 112'dir.")
    sonuc = rag.asistan_cevapla("Helikopter pisti nerede?", "otel", "çatı")
    assert sonuc["kaynaklar"] == []


def test_bos_cevap_cokertmez(kur):
    kur(cevap=None)
    sonuc = rag.asistan_cevapla("test", "otel", "lobi")
    assert sonuc == {"cevap": "", "kaynaklar": []}


# ---------- Gemini'ye giden mesaj ----------

def test_bina_tipi_filtresi_ve_madde_sayisi(kur):
    gemini = kur(cevap="ok")
    rag.asistan_cevapla("Yangın var", "Otel", "lobi")   # büyük harf de çalışmalı
    gonderilen = gemini.gonderilen
    for m in (76, 62, 75, 85, 47):
        assert f"[Madde {m}]" in gonderilen
    assert "[Madde 81]" not in gonderilen      # kampüse ait, otelde gönderilmez
    assert "[Madde 136]" not in gonderilen     # 5 madde sınırı
    assert gonderilen.count("[Madde 76]") == 1  # aynı madde iki kez gitmez


def test_sicaklik_sifir_ve_sistem_promptu_gider(kur):
    gemini = kur(cevap="ok")
    rag.asistan_cevapla("Yangın var", "otel", "lobi")
    assert gemini.ayarlar.temperature == 0
    assert gemini.ayarlar.system_instruction == "TEST PROMPTU"


# ---------- Sistem promptu kuralları silinmesin ----------

@pytest.mark.parametrize("kural", [
    "Yalnızca sana verilen yönetmelik maddelerine dayanarak",   # uydurma yok
    "Bu konu bilgi tabanında kayıtlı değil",                    # bilgi yoksa sabit cevap
    "ASLA tahmin yürütmezsin",
    "asansör",                                                  # tehlikeli davranış kuralı
    "112",
])
def test_sistem_promptunda_guvenlik_kurali_var(kural):
    prompt = (KOK / "kb" / "sistem_promptu.txt").read_text(encoding="utf-8")
    assert kural in prompt
