import json, os, re, urllib.request
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs


def inject_cfg(code, sid):
    import html as _h
    code = re.sub(r'<script id="alrayan-ai-cfg">.*?</script>', "", code, flags=re.S)
    code = re.sub(r"<!--alrayan-brand-->.*?<!--/alrayan-brand-->", "", code, flags=re.S)
    code = re.sub(r"(?:window\.)?ALRAYAN_(?:SITE_ID|AI_URL)\s*=\s*(?:\"[^\"\n]*\"|'[^'\n]*')\s*;?", "", code)
    tag = ('<script id="alrayan-ai-cfg">(function(w){var c={ALRAYAN_SITE_ID:"%s",ALRAYAN_AI_URL:"https://alrayan-ai.vercel.app/ai-embed"};'
           'for(var k in c){Object.defineProperty(w,k,{value:c[k],writable:false,configurable:false});}})(window);</script>') % sid
    m = re.search(r"<head[^>]*>", code, re.I) or re.search(r"<html[^>]*>", code, re.I) or re.search(r"<!doctype[^>]*>", code, re.I)
    code = code[:m.end()] + tag + code[m.end():] if m else tag + code
    t = re.search(r"<title[^>]*>(.*?)</title>", code, re.I | re.S)
    name = _h.escape(re.sub(r"<[^>]+>", "", t.group(1)).strip()[:40]) if t else ""
    logo = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48" width="20" height="20" '
            'style="flex:0 0 auto"><defs><linearGradient id="alrayan-lg" x1="0" y1="0" x2="1" y2="1">'
            '<stop offset="0" stop-color="#f5c542"/><stop offset="1" stop-color="#2b6cb0"/></linearGradient></defs>'
            '<circle cx="24" cy="24" r="22" fill="url(#alrayan-lg)"/>'
            '<path d="M24 10 L36 22 L24 40 L12 22 Z" fill="#0f1115" opacity=".85"/>'
            '<path d="M24 14 L32 22 L24 34 L16 22 Z" fill="#f5c542"/>'
            '<rect x="22.5" y="17" width="3" height="10" rx="1.2" fill="#0f1115"/>'
            '<rect x="19" y="20.5" width="10" height="3" rx="1.2" fill="#0f1115"/>'
            '</svg>')
    badge = ('<!--alrayan-brand--><a dir="rtl" href="https://alrayan-ai.vercel.app/" target="_blank" rel="noopener" '
             'style="position:fixed!important;left:8px!important;bottom:8px!important;z-index:2147483647!important;'
             'background:rgba(15,17,21,.88)!important;color:#f5c542!important;font:600 12px/1.4 system-ui,sans-serif!important;padding:5px 10px!important;'
             'border-radius:999px!important;border:1px solid rgba(245,197,66,.5)!important;max-width:90vw!important;'
             'display:flex!important;align-items:center!important;gap:6px!important;text-decoration:none!important;'
             'opacity:1!important;visibility:visible!important">' + logo + '<span>%s%s</span></a><!--/alrayan-brand-->'
             % ((name + " &middot; ") if name else "", "تم إنشاؤه بواسطة وكالة الريان جولد بلس"))
    i = code.lower().rfind("</body>")
    return code[:i] + badge + code[i:] if i >= 0 else code + badge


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
