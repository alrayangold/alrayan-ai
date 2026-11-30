import json, os, urllib.request, urllib.error
from http.server import BaseHTTPRequestHandler

SYSTEM = ("أنت «الريان AI»، المساعد الذكي لوكالة الريان جولد بلس بإشراف محمد ياسر محمد. "
          "تتكلم باللهجة المصرية ببساطة وبشكل ودود، وتشرح خطوة بخطوة، "
          "ولا تخترع معلومات، وتقول بصراحة لو مش عارف. "
          "تساعد في البرمجة والتصميم والكتابة والدراسة وحل المشكلات.")


def ask(history):
    key = os.environ.get("GEMINI_API_KEY", "")
    model = os.environ.get("MODEL", "gemini-2.0-flash")
    url = "https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent?key=%s" % (model, key)
    contents = [{"role": "user" if m["role"] == "user" else "model",
                 "parts": [{"text": str(m["text"])[:4000]}]} for m in history[-20:]]
    payload = {"system_instruction": {"parts": [{"text": SYSTEM}]}, "contents": contents}
    req = urllib.request.Request(url, json.dumps(payload).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=50) as r:
        data = json.load(r)
    return data["candidates"][0]["content"]["parts"][0]["text"]


class handler(BaseHTTPRequestHandler):
    def _send(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_POST(self):
        if not os.environ.get("GEMINI_API_KEY"):
            return self._send({"error": "مفتاح GEMINI_API_KEY مش متظبط على السيرفر"}, 500)
        try:
            n = int(self.headers.get("Content-Length", 0))
            history = json.loads(self.rfile.read(n))["history"]
            self._send({"reply": ask(history)})
        except urllib.error.HTTPError as e:
            self._send({"error": "خطأ من خدمة الذكاء الاصطناعي (%s)" % e.code}, 502)
        except Exception:
            self._send({"error": "حصل خطأ، جرّب تاني"}, 500)
