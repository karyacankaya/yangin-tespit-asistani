# H12: CLIP ikinci görüş (src/multimodal.py) testleri.
# CLIP modeli (yaklaşık 600 MB) bilgisayarda indirilmiş değilse testler atlanır (SKIPPED);
# böylece testler model indirmeden de hızlı çalışır. Modeli indirmek için bir kez:
#     python src/multimodal.py
import importlib.util
from pathlib import Path

import pytest

KOK = Path(__file__).resolve().parent.parent


def _clip_hazir() -> bool:
    if importlib.util.find_spec("transformers") is None or importlib.util.find_spec("torch") is None:
        return False
    from huggingface_hub import try_to_load_from_cache

    from src.multimodal import MODEL_ADI
    return isinstance(try_to_load_from_cache(MODEL_ADI, "config.json"), str)


pytestmark = pytest.mark.skipif(not _clip_hazir(), reason="CLIP modeli indirilmemiş ya da transformers yok")


def _kare(ad):
    return (KOK / "scenarios" / "kareler" / ad).read_bytes()


def test_bicim_ve_olasiliklar():
    from src.multimodal import SAHNELER, sahne_tahmini
    sonuc = sahne_tahmini(_kare("AoF06858.jpg"))
    assert set(sonuc["olasiliklar"]) == set(SAHNELER)
    assert abs(sum(sonuc["olasiliklar"].values()) - 1.0) < 0.01
    assert 0.0 <= sonuc["p_yangin"] <= 1.0
    assert sonuc["guven"] == max(sonuc["olasiliklar"].values())


def test_s2_sis_karesi_yangin_sanilmaz():
    # S2'nin sis karesi: CLIP sahneyi "sis" olarak tanımalı, yangın olasılığı düşük olmalı
    from src.multimodal import sahne_tahmini
    sonuc = sahne_tahmini(_kare("AoF06856.jpg"))
    assert sonuc["sahne"] == "sis"
    assert sonuc["p_yangin"] < 0.1


def test_s3_duman_karesi_duman_olarak_taninir():
    from src.multimodal import sahne_tahmini
    sonuc = sahne_tahmini(_kare("WEB11798.jpg"))
    assert sonuc["sahne"] == "duman"
    assert sonuc["p_yangin"] > 0.9


def test_operator_notu_karari_degistirmedigini_soyler():
    from src.multimodal import operator_notu, sahne_tahmini
    notu = operator_notu(sahne_tahmini(_kare("AoF06884.jpg")))
    assert "sis" in notu
    assert "karar operatöründür" in notu
