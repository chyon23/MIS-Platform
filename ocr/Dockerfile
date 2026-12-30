FROM python:3.12-slim
# Tesseract OCR (Apache-2.0) with its Bangla and English models, from Debian's own packages.
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-ben tesseract-ocr-eng \
 && rm -rf /var/lib/apt/lists/*
# OpenCV (Apache-2.0), the build without GUI libraries; numpy pinned with it.
RUN pip install --no-cache-dir opencv-python-headless==4.10.0.84 numpy==2.2.6
# Tesseract's own threads fight the service's parallel requests; one each is faster overall.
ENV OMP_THREAD_LIMIT=1 OPENCV_IO_MAX_IMAGE_PIXELS=40000000
WORKDIR /app
COPY reader.py server.py ./
RUN useradd --system --uid 10003 ocr
USER ocr
EXPOSE 5007
HEALTHCHECK CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:5007/health')"
CMD ["python", "server.py"]
