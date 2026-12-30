"""Speech to text with Whisper (faster-whisper). Internal service: the API sends audio, gets text back.

Audio is processed in memory and never stored or sent anywhere; the model was downloaded when the image was built.
POST /transcribe  body: the audio file (webm, ogg, m4a, mp3, wav)  ->  {"text", "language", "seconds"}
"""
import io
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import onnxruntime
from faster_whisper import WhisperModel

onnxruntime.disable_telemetry_events()  # the voice-activity filter runs on onnxruntime, which reports usage by default

MAX_AUDIO = 10 * 1024 * 1024
MAX_SECONDS = 180
LANGUAGE = os.environ.get("WHISPER_LANGUAGE", "bn") or None  # empty = detect; DSRs mostly speak Bangla
# Half the logical CPUs: on hyper-threaded machines all of them made a 13 s recording take 57 s instead of 12-27 s
THREADS = int(os.environ.get("WHISPER_THREADS") or max(1, (os.cpu_count() or 2) // 2))
model = WhisperModel(os.environ["WHISPER_MODEL"], device="cpu", compute_type="int8", cpu_threads=THREADS)
one_at_a_time = threading.Lock()  # one transcription uses all cores; a queue beats running several at once


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/health":
            self._reply(200, {"ok": True, "model": os.environ["WHISPER_MODEL"]})
        else:
            self._reply(404, {"error": "not found"})

    def do_POST(self):
        if self.path != "/transcribe":
            return self._reply(404, {"error": "not found"})
        length = int(self.headers.get("Content-Length") or 0)
        if not 0 < length <= MAX_AUDIO:
            return self._reply(413, {"error": "audio too large or empty"})
        audio = io.BytesIO(self.rfile.read(length))
        try:  # product names from the API (hex: headers are ASCII), so names are written the way the list has them
            prompt = bytes.fromhex(self.headers.get("X-Prompt", ""))[:2000].decode("utf-8", "ignore") or None
        except ValueError:
            prompt = None
        try:
            with one_at_a_time:
                segments, info = model.transcribe(audio, language=LANGUAGE, beam_size=5, vad_filter=True,
                                                  initial_prompt=prompt)
                if info.duration > MAX_SECONDS:
                    return self._reply(413, {"error": f"audio longer than {MAX_SECONDS} seconds"})
                text = " ".join(s.text.strip() for s in segments).strip()
        except Exception as e:  # unreadable audio: tell the API instead of dropping the connection
            return self._reply(422, {"error": f"could not read the audio: {str(e)[:200]}"})
        self._reply(200, {"text": text, "language": info.language, "seconds": round(info.duration, 1)})

    def _reply(self, code, body):
        data = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, fmt, *args):  # one short line per request, never the audio or the text
        print(f"{self.address_string()} {fmt % args}", flush=True)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("PORT", "5006"))), Handler).serve_forever()
