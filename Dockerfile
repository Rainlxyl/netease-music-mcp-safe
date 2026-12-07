# The official Python index is fixed. The dependency lock targets Linux x86-64.
FROM python:3.13.18-slim-bookworm@sha256:a5a7017efc5969e00ae2b91c8eb0631049a569652aa4ffc4501769049ae45c72
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY deploy/railway-requirements.txt ./requirements.txt
RUN python -m pip install --no-cache-dir --only-binary=:all: --require-hashes -r requirements.txt && python -m pip check
COPY server.py persistence.py netease_session.py image_safety.py LICENSE ./
COPY deploy/railway_entry.py deploy/railway_import.py deploy/railway_initialize.py deploy/railway_fixture.py ./deploy/
EXPOSE 8080
CMD ["python", "-B", "deploy/railway_entry.py"]
