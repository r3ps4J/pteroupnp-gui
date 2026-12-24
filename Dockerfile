FROM python:3.13-slim

# miniupnpc is a C extension and needs gcc to build from source
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# gcc is only needed to build miniupnpc, remove it after to keep the image lean
RUN apt-get purge -y gcc && apt-get autoremove -y

COPY core.py app.py ./

ENV PYTHONUNBUFFERED=1
ENV DB_PATH=/data/pteroupnp.db
VOLUME /data

EXPOSE 8501
CMD ["streamlit", "run", "app.py", "--server.port=8501", "--server.address=0.0.0.0", "--server.headless=true"]
