# The hosted game server. Standard library only, so the image is just Python
# plus the repository. Saves live on the volume mounted at /data.
FROM python:3.13-slim
WORKDIR /app
COPY . .
ENV PYTHONUNBUFFERED=1
EXPOSE 8080
CMD ["python", "-m", "web", "--host", "0.0.0.0", "--port", "8080", \
     "--save", "/data/player.json", "--archive-stale", "--password-env", "CD_PASSWORD"]
