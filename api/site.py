import json, os, re, urllib.request
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs


def inject_cfg(code, sid):
    code = re.sub(r'<script id="alrayan-ai-cfg">.*?</script>', "", code, flags=re.S)
    tag = '<script id="alrayan-ai-cfg">window.ALRAYAN_SITE_ID="%s";window.ALRAYAN_AI_URL="https://alrayan-ai.vercel.app/ai-embed";</script>' % sid
    m = re.search(r"<head[^>]*>", code, re.I) or re.search(r"<html[^>]*>", code, re.I) or re.search(r"<!doctype[^>]*>", code, re.I)
    return code[:m.end()] + tag + code[m.end():] if m else tag + code


class handler(BaseHTTPRequestHandler):
    def _out(self, code, body, ctype="text/html; charset=utf-8"):
        b = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Security-Policy", "sandbox allow-scripts allow-forms allow-modals allow-popups")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Robots-Tag", "noindex")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        sid = (parse_qs(urlparse(self.path).query).get("id") or [""])[0]
        url, tok = os.environ.get("KV_REST_API_URL"), os.environ.get("KV_REST_API_TOKEN")
        if not re.fullmatch(r"[A-Za-z0-9]{4,20}", sid) or not url or not tok:
            return self._out(404, "<h1>Not found</h1>")
        try:
            req = urllib.request.Request(url.rstrip("/") + "/pipeline", json.dumps([["GET", "site:" + sid]]).encode(),
                                         {"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=4) as r:
                res = json.load(r)[0].get("result")
        except Exception:
            return self._out(500, "<h1>Error</h1>")
        if not res:
            return self._out(404, "<h1 dir='rtl'>الصفحة دي مش موجودة أو انتهت</h1>")
        self._out(200, inject_cfg(res, sid))
