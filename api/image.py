import json, os, urllib.request, urllib.parse
from http.server import BaseHTTPRequestHandler


def to_english(prompt):
    key = os.environ.get("GEMINI_API_KEY", "")
    model = os.environ.get("MODEL", "gemini-3.1-flash-lite")
    url = "https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent?key=%s" % (model, key)
    ask = ("Rewrite this image idea as one short, vivid English image-generation prompt. "
           "Output only the prompt, nothing else:\n" + prompt)
    payload = {"contents": [{"role": "user", "parts": [{"text": ask}]}]}
    req = urllib.request.Request(url, json.dumps(payload).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=8) as r:
        data = json.load(r)
    return data["candidates"][0]["content"]["parts"][0]["text"].strip()[:500]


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
            prompt = str(json.loads(self.rfile.read(n))["prompt"])[:1000].strip()
            if not prompt:
                return self._send({"error": "اكتب وصف الصورة"}, 400)
            try:
                en = to_english(prompt)
            except Exception:
                en = prompt
            seed = int.from_bytes(os.urandom(3), "big")
            url = "https://image.pollinations.ai/prompt/%s?width=768&height=768&nologo=true&seed=%d" % (
                urllib.parse.quote(en), seed)
            self._send({"url": url, "prompt": en})
        except Exception:
            self._send({"error": "حصل خطأ، جرّب تاني"}, 500)
