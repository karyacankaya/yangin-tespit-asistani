# Yangın Tespit ve Müdahale Asistanı - Docker imajı
#
# Kurulum (repo klasöründeyken):
#   docker build -t yangin-asistani .
# Çalıştırma (.env dosyasındaki GEMINI_API_KEY konteynere verilir):
#   docker run --rm -p 8501:8501 --env-file .env yangin-asistani
# Sonra tarayıcıda: http://localhost:8501
#
# models/ klasöründe sensor_model.joblib ve fire_smoke.pt varsa imaja girer.
# Yoksa uygulama senaryolardaki kayıtlı model çıktılarıyla çalışır (README'deki gibi).

FROM python:3.13-slim

# YOLO (opencv) için gereken sistem kütüphaneleri
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# torch'un yalnızca CPU sürümü: GPU sürümü imajı birkaç GB büyütür, burada gerekmez
RUN pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu

# Önce sadece requirements: kod değişince paketler baştan kurulmaz (Docker önbelleği)
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

# Bilgi tabanını imajın içinde kur: bge-m3 iner (~2,2 GB), kb/maddeler.jsonl Chroma'ya yüklenir.
# Böylece konteyner açılınca Chroma hazır olur; API anahtarı bu adımda gerekmez.
RUN python src/rag_deneme.py

EXPOSE 8501
HEALTHCHECK CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8501/_stcore/health')"

CMD ["streamlit", "run", "app/main.py", "--server.port=8501", "--server.address=0.0.0.0", "--server.headless=true"]
