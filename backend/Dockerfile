# Pinned by digest so rebuilds use the exact reviewed base image.
# Update the tag and digest together when moving Python versions.
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements-lock.txt .
# requirements-lock.txt is the hashed lockfile for requirements.txt
# (pip-compile --generate-hashes; regenerate it in the same commit as any
# direct pin change). --require-hashes verifies each download, and
# --only-binary refuses source distributions, so no package build scripts
# run during the image build.
RUN pip install --no-cache-dir --only-binary=:all: --require-hashes -r requirements-lock.txt

COPY app/ ./app/

# Run as an unprivileged user; the app only reads its own code.
RUN useradd --create-home --uid 10001 appuser \
    && chown -R appuser:appuser /app
USER appuser

ENV PORT=8080
EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import os,urllib.request;urllib.request.urlopen('http://127.0.0.1:'+os.environ.get('PORT','8080')+'/api/health',timeout=4)"

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080}"]
