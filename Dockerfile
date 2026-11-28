# The hosted game server: plain Python plus eth-account for the test-network
# timestamps (ledger/). Saves, the relay log and the cost record live on the
# volume mounted at /data.
FROM python:3.13-slim
WORKDIR /app
RUN pip install --no-cache-dir "eth-account==0.14.0"
COPY . .
ENV PYTHONUNBUFFERED=1
EXPOSE 8080
CMD ["python", "-m", "web", "--host", "0.0.0.0", "--port", "8080", \
     "--save", "/data/player-public.json", "--archive-stale", \
     "--auth", "github,google", "--accounts-dir", "/data/accounts", "--owner", "github:1638422", \
     "--public-url", "https://creature-dive.fly.dev", "--contact", "henningsenandrew@gmail.com", \
     "--dice", "public", "--ledger-dir", "/data/ledger"]
