FROM python:3.12-slim
# Pango/HarfBuzz shape Bangla text correctly; fonts-noto-core includes Noto Sans Bengali.
RUN apt-get update \
 && apt-get install -y --no-install-recommends libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fonts-noto-core \
 && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir weasyprint==70.0
WORKDIR /app
COPY server.py .
RUN useradd --system --uid 10001 renderer
USER renderer
EXPOSE 5005
HEALTHCHECK CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:5005/health')"
CMD ["python", "server.py"]
