FROM python:3.12-slim
WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends gcc && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY src/ .

# Run both: HTTP server (port 3000) + Kairos scheduler
CMD ["sh", "-c", "python scheduler.py & uvicorn server:app --host 0.0.0.0 --port ${PORT:-3000}"]