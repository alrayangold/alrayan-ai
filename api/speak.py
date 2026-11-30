import json, os, base64, struct, urllib.request
from http.server import BaseHTTPRequestHandler

MODELS = ["gemini-2.5-flash-preview-tts", "gemini-3.1-flash-tts-preview"]


def tts(text, voice):
    key = os.environ.get("GEMINI_API_KEY", "")
    last = None
    for model in MODELS:
        url = "https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent?key=%s" % (model, key)
        payload = {
            "contents": [{"parts": [{"text": "Say this in a warm male Egyptian Arabic voice (Cairo accent), naturally: " + text}]}],
            "generationConfig": {"responseModalities": ["AUDIO"],
                                 "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}}},
        }
        req = urllib.request.Request(url, json.dumps(payload).encode(), {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                data = json.load(r)
            pcm = base64.b64decode(data["candidates"][0]["content"]["parts"][0]["inlineData"]["data"])
            if len(pcm) < 2000:
                raise ValueError("empty audio")
            hdr = b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, 24000, 48000, 2, 16) + b"data" + struct.pack("<I", len(pcm))
            return base64.b64encode(hdr + pcm).decode()
        except Exception as e:
            last = e
    raise last


class handler(BaseHTTPRequestHandler):
    def _send(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length", 0))
            text = str(json.loads(self.rfile.read(n))["text"]).strip()[:350]
            if not text:
                return self._send({"error": "no text"}, 400)
            self._send({"wav": tts(text, "Charon")})
        except Exception:
            self._send({"error": "voice unavailable"}, 502)
