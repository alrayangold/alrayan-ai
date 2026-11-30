import json, os, base64, struct, urllib.request
from http.server import BaseHTTPRequestHandler

MODELS = ["gemini-2.5-flash-preview-tts", "gemini-3.1-flash-tts-preview"]

def kv(*cmds):
    """Best-effort Redis REST pipeline; never raises."""
    url, tok = os.environ.get("KV_REST_API_URL"), os.environ.get("KV_REST_API_TOKEN")
    if not url or not tok:
        return None
    try:
        req = urllib.request.Request(url.rstrip("/") + "/pipeline", json.dumps(list(cmds)).encode(),
                                     {"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=3) as r:
            return json.load(r)
    except Exception:
        return None


def log_event(kind, text=""):
    import time
    day = time.strftime("%Y-%m-%d", time.gmtime())
    cmds = [["INCR", "stat:" + kind], ["INCR", "stat:%s:%s" % (kind, day)]]
    if text:
        cmds += [["LPUSH", "recent:" + kind, json.dumps({"t": int(time.time()), "q": text[:300]}, ensure_ascii=False)],
                 ["LTRIM", "recent:" + kind, "0", "49"]]
    kv(*cmds)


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


def session_user(headers):
    """Return the logged-in user dict from the sid cookie, or None (fails closed)."""
    import re as _re
    m = _re.search(r"(?:^|;\s*)sid=([A-Za-z0-9_-]{20,64})", headers.get("Cookie", ""))
    url, tok = os.environ.get("KV_REST_API_URL"), os.environ.get("KV_REST_API_TOKEN")
    if not m or not url or not tok:
        return None
    try:
        req = urllib.request.Request(url.rstrip("/") + "/pipeline", json.dumps([["GET", "sess:" + m.group(1)]]).encode(),
                                     {"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=3) as r:
            s = json.load(r)[0].get("result")
        return json.loads(s) if s else None
    except Exception:
        return None


class handler(BaseHTTPRequestHandler):
    def _send(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_POST(self):
        if not session_user(self.headers):
            return self._send({"error": "لازم تسجّل دخول الأول", "login": True}, 401)
        try:
            n = int(self.headers.get("Content-Length", 0))
            text = str(json.loads(self.rfile.read(n))["text"]).strip()[:350]
            if not text:
                return self._send({"error": "no text"}, 400)
            w = tts(text, "Charon")
            log_event("voice")
            self._send({"wav": w})
        except Exception:
            self._send({"error": "voice unavailable"}, 502)
