FROM python:3.12-slim

# links the published image to the repository
LABEL org.opencontainers.image.source=https://github.com/Alma252/freelance-marketplace

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

# separate layer: installed again only when requirements.txt changes
ARG PIP_INDEX_URL=https://pypi.org/simple
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY database/ database/
COPY FreelanceMarketplace/ FreelanceMarketplace/
WORKDIR /app/FreelanceMarketplace

# the key is only needed to load the settings here; it is not stored in the image
RUN DJANGO_SECRET_KEY=build-only python manage.py collectstatic --noinput -v 0

# the application does not run as root and can write only to /data (uploads)
RUN useradd --system --uid 10001 --no-create-home app && install -d -o app /data
ENV PRIVATE_MEDIA_ROOT=/data
VOLUME /data
USER app

EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=3 \
  CMD ["python", "-c", "import urllib.request as r; r.urlopen('http://127.0.0.1:8000/health/', timeout=4)"]

# threads: a slow answer of the AI model must not block the other visitors
CMD ["gunicorn", "FreelanceMarketplace.wsgi", "--bind", "0.0.0.0:8000", \
     "--worker-class", "gthread", "--workers", "2", "--threads", "8", "--timeout", "240", \
     "--worker-tmp-dir", "/dev/shm", "--access-logfile", "-"]
