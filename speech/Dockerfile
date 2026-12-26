FROM python:3.12-slim
# faster-whisper: Whisper models on CTranslate2 (MIT). PyAV inside it decodes webm/ogg/m4a/wav, no ffmpeg needed.
RUN pip install --no-cache-dir faster-whisper==1.2.1
# Default: Bangla-trained Whisper medium (Bengali.AI Kaggle 1st place weights, CTranslate2 int8, Apache-2.0).
# Pinned to one commit and checked by sha256, so a later change on Hugging Face cannot swap the model.
# model.bin is CTranslate2's own binary format (not a pickle): loading it runs no code.
ARG WHISPER_REPO=SayedShaun/bengali-whisper-medium-ct2
ARG WHISPER_REVISION=32da13b97a574b1265c90cced9c90b440fe4b557
ARG WHISPER_SHA256=117fdfa939fc03f0a611ea350c35f7972eec399acec25a735ab43c8113a5713d
RUN python -c "from huggingface_hub import snapshot_download; snapshot_download('${WHISPER_REPO}', revision='${WHISPER_REVISION}', local_dir='/models/whisper')" \
 && rm -rf /models/whisper/.cache \
 && if [ -n "${WHISPER_SHA256}" ]; then echo "${WHISPER_SHA256}  /models/whisper/model.bin" | sha256sum -c -; fi
# faster-whisper 1.2.1 passes av.open(metadata_errors=...), removed in PyAV 15: pin 14.2 (the last 14.x with a prebuilt wheel).
RUN pip install --no-cache-dir --only-binary=:all: av==14.2.0
# At run time the service never goes online.
ENV WHISPER_MODEL=/models/whisper HF_HUB_OFFLINE=1
WORKDIR /app
COPY server.py .
RUN useradd --system --uid 10002 speech
USER speech
EXPOSE 5006
HEALTHCHECK --start-period=120s CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:5006/health')"
CMD ["python", "server.py"]
