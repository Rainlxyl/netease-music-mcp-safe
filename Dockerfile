# Candidate only: verify base manifest and Linux wheel closure before deployment.
FROM python:3.13.18-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY deploy/railway-requirements.txt ./requirements.txt
RUN python -m pip install --no-cache-dir --only-binary=:all: -r requirements.txt
COPY server.py persistence.py netease_session.py image_safety.py LICENSE ./
COPY deploy/railway_entry.py ./deploy/railway_entry.py
EXPOSE 8080
CMD ["python", "-B", "deploy/railway_entry.py"]
