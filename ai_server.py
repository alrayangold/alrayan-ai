import json, os, urllib.request, urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

API_KEY = os.environ.get("GEMINI_API_KEY", "")
MODEL = os.environ.get("MODEL", "gemini-2.0-flash")
SYSTEM = (
    "أنت «الريان AI»، المساعد الذكي لوكالة الريان جولد بلس بإشراف محمد ياسر محمد. "
    "تتكلم باللهجة المصرية ببساطة وبشكل ودود، وتشرح خطوة بخطوة، "
    "ولا تخترع معلومات، وتقول بصراحة لو مش عارف. "
    "تساعد في البرمجة والتصميم والكتابة والدراسة وحل المشكلات."
)
HERE = os.path.dirname(os.path.abspath(__file__))


def ask_gemini(history):
    url = ("https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent?key=%s"
           % (MODEL, API_KEY))
    contents = [{"role": "user" if m["role"] == "user" else "model",
                 "parts": [{"text": str(m["text"])[:4000]}]} for m in history[-20:]]
    payload = {"system_instruction": {"parts": [{"text": SYSTEM}]}, "contents": contents}
    req = urllib.request.Request(url, json.dumps(payload).encode(),
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = json.load(r)
    return data["candidates"][0]["content"]["parts"][0]["text"]


class H(BaseHTTPRequestHandler):
    def send_json(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        b = open(os.path.join(HERE, "index.html"), "rb").read()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_POST(self):
        if self.path != "/chat":
            return self.send_json({"error": "not found"}, 404)
        if not API_KEY:
            return self.send_json({"error": "مفتاح GEMINI_API_KEY مش متظبط على السيرفر"}, 500)
        try:
            n = int(self.headers.get("Content-Length", 0))
            history = json.loads(self.rfile.read(n))["history"]
            self.send_json({"reply": ask_gemini(history)})
        except urllib.error.HTTPError as e:
            self.send_json({"error": "خطأ من خدمة الذكاء الاصطناعي (%s)" % e.code}, 502)
        except Exception:
            self.send_json({"error": "حصل خطأ، جرّب تاني"}, 500)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    print("شغال على http://localhost:%d" % port)
    ThreadingHTTPServer(("0.0.0.0", port), H).serve_forever()
