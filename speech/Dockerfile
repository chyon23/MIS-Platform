FROM python:3.12-slim
# faster-whisper: OpenAI's Whisper models on CTranslate2 (MIT). PyAV inside it decodes webm/ogg/m4a/wav, no ffmpeg needed.
RUN pip install --no-cache-dir faster-whisper==1.2.1
ARG WHISPER_MODEL=medium
ENV WHISPER_MODEL=${WHISPER_MODEL} MODEL_DIR=/models
# The model is downloaded once, at build time; at run time the service never goes online.
RUN python -c "import os; from faster_whisper import WhisperModel; WhisperModel(os.environ['WHISPER_MODEL'], device='cpu', compute_type='int8', download_root='/models')"
ENV HF_HUB_OFFLINE=1
WORKDIR /app
COPY server.py .
RUN useradd --system --uid 10002 speech
USER speech
EXPOSE 5006
HEALTHCHECK --start-period=120s CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:5006/health')"
CMD ["python", "server.py"]
