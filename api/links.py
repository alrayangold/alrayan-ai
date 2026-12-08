import json, os, re, time, hmac, html, secrets, urllib.request, urllib.parse
from http.server import BaseHTTPRequestHandler

CODE_RE = re.compile(r"^[A-Za-z0-9_-]{3,32}$")
MAX_URL = 2000
WAIT = 5
RESERVED = {
    "admin", "admin-api", "api", "links", "l", "s", "chat", "image", "speak", "generate", "req",
    "account", "auth", "history", "topup", "topup-api", "dashboard", "status", "builder", "games",
    "py", "learn", "certificate", "library", "tools", "manage", "editor", "quran", "assistant",
    "privacy", "terms", "about", "contact", "img", "imgs", "vplan", "ai-embed", "ads", "index",
    "assets", "static", "favicon.ico", "manifest.json", "sw.js", "robots.txt", "new", "www",
}


def kv(*cmds):
    url, tok = os.environ.get("KV_REST_API_URL"), os.environ.get("KV_REST_API_TOKEN")
    if not url or not tok:
        return None
    try:
        req = urllib.request.Request(url.rstrip("/") + "/pipeline", json.dumps(list(cmds)).encode(),
                                     {"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=6) as r:
            return json.load(r)
    except Exception:
        return None


def num(v, d=0):
    try:
        return int(float(v))
    except Exception:
        return d


def active_ads(now):
    r = kv(["HGETALL", "ads"])
    if not r:
        return []
    raw = r[0].get("result") or []
    out = []
    for i in range(0, len(raw) - 1, 2):
        try:
            a = json.loads(raw[i + 1])
        except Exception:
            continue
        if not isinstance(a, dict) or not a.get("on"):
            continue
        st, en = num(a.get("start")), num(a.get("end"))
        if st and st > now:
            continue
        if en and en < now:
            continue
        out.append(a)
    out.sort(key=lambda a: num(a.get("order")))
    return out


def clean_url(u):
    u = (u or "").strip()
    if not u or len(u) > MAX_URL:
        return None
    if not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", u):
        u = "https://" + u
    try:
        p = urllib.parse.urlparse(u)
    except Exception:
        return None
    if p.scheme not in ("http", "https") or not p.netloc or "." not in p.netloc:
        return None
    if any(c in u for c in " \t\r\n<>\"'"):
        return None
    return u


def host_of(u):
    try:
        return (urllib.parse.urlparse(u).netloc or "").replace("www.", "")
    except Exception:
        return ""


CSS = """
*{box-sizing:border-box}
body{margin:0;font-family:Cairo,system-ui,-apple-system,"Segoe UI",Tahoma,sans-serif;background:#0b0b0d;color:#f2f2f4;line-height:1.85;min-height:100vh;
background-image:radial-gradient(circle at 50% -10%,rgba(245,197,66,.16),transparent 55%)}
.wrap{max-width:560px;margin:0 auto;padding:22px 16px 40px}
.top{display:flex;align-items:center;gap:10px;justify-content:center;margin-bottom:18px}
.top img{width:36px;height:36px;border-radius:11px}
.top b{font-size:18px;color:#f5c542;letter-spacing:.3px}
.card{background:#141418;border:1px solid #2a2a31;border-radius:18px;padding:16px;margin:14px 0;box-shadow:0 6px 24px rgba(0,0,0,.45)}
.ad{display:block;text-decoration:none;color:inherit;position:relative;border-color:rgba(245,197,66,.45)}
.ad .tag{position:absolute;top:10px;left:10px;background:rgba(245,197,66,.15);color:#f5c542;font-size:11px;
border:1px solid rgba(245,197,66,.5);border-radius:999px;padding:1px 9px}
.ad img{width:100%;max-height:220px;object-fit:cover;border-radius:12px;display:block;margin-bottom:10px}
.ad video{width:100%;max-height:240px;border-radius:12px;display:block;margin-bottom:10px;background:#000}
.ad b{display:block;font-size:17px;color:#fff;margin:2px 0 4px}
.ad p{margin:0;color:#bdbdc6;font-size:14px}
.adbtn{display:inline-block;margin-top:10px;background:linear-gradient(135deg,#f5c542,#d9a520);color:#171410;
font-weight:800;padding:9px 16px;border-radius:11px;font-size:14px;text-decoration:none}
.callbtn{display:inline-block;margin-top:10px;margin-inline-start:8px;background:#1d1d23;color:#f5c542;border:1px solid #3a3a44;
font-weight:700;padding:9px 16px;border-radius:11px;font-size:14px;text-decoration:none}
.go{text-align:center}
.dest{font-size:14px;color:#bdbdc6}
.dest b{color:#f5c542;word-break:break-all}
.bar{height:8px;background:#22222a;border-radius:99px;overflow:hidden;margin:12px 0 8px}
.bar i{display:block;height:100%;width:0;background:linear-gradient(90deg,#f5c542,#ffdf7a);transition:width .95s linear}
.msg{font-size:14px;color:#9a9aa5;margin-bottom:10px}
.btn{display:block;background:linear-gradient(135deg,#f5c542,#d9a520);color:#171410;font-weight:900;font-size:17px;
padding:14px;border-radius:14px;text-decoration:none;box-shadow:0 6px 18px rgba(245,197,66,.22)}
.btn.ghost{background:#1d1d23;color:#f5c542;border:1px solid #3a3a44;box-shadow:none;font-weight:700;font-size:15px}
.foot{text-align:center;color:#6d6d78;font-size:12px;margin-top:18px}
.foot a{color:#8a8a96;text-decoration:none}
h1{font-size:22px;margin:6px 0 4px;color:#fff}
.small{font-size:13px;color:#9a9aa5}
"""


def ad_html(ad):
    if not ad:
        return ""
    img = str(ad.get("img") or "").strip()
    video = str(ad.get("video") or "").strip()
    link = str(ad.get("link") or "").strip()
    phone = str(ad.get("phone") or "").strip()
    title = str(ad.get("title") or "").strip()
    text = str(ad.get("text") or "").strip()
    inner = '<span class="tag">إعلان</span>'
    if img.startswith(("http://", "https://", "data:image/")):
        inner += '<img src="%s" alt="">' % html.escape(img, quote=True)
    elif video.lower().startswith("http") and ".mp4" in video.lower():
        inner += '<video src="%s" controls muted playsinline preload="metadata"></video>' % html.escape(video, quote=True)
    if title:
        inner += "<b>%s</b>" % html.escape(title)
    if text:
        inner += "<p>%s</p>" % html.escape(text)
    if link.startswith(("http://", "https://")):
        inner += '<span class="adbtn">زيارة الإعلان ←</span>'
        wrap = '<a class="card ad" href="%s" target="_blank" rel="noopener noreferrer">%s</a>' % (
            html.escape(link, quote=True), inner)
    else:
        wrap = '<div class="card ad">%s</div>' % inner
    if re.fullmatch(r"\+?[0-9][0-9\s\-]{6,19}", phone):
        wrap += '<div style="text-align:center"><a class="callbtn" href="tel:%s">اتصل بنا</a></div>' % html.escape(
            re.sub(r"[^0-9+]", "", phone))
    return wrap


def page_go(link, ad, code):
    target = link.get("u", "")
    h = host_of(target)
    return """<!DOCTYPE html><html lang="ar" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#0b0b0d"><meta name="robots" content="noindex">
<title>جاري التحويل | الريان AI</title><link rel="icon" href="/icon.png">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Cairo:wght@400;600;700;900&display=swap">
<style>%s</style></head><body><div class="wrap">
<div class="top"><img src="/icon.png" alt=""><b>الريان AI</b></div>
%s
<div class="card go">
<div class="dest">هتتحول دلوقتي إلى <b>%s</b></div>
<div class="bar"><i id="bar"></i></div>
<div class="msg" id="msg">استنى %d ثواني…</div>
<a class="btn" id="go" href="%s">متابعة للرابط ←</a>
</div>
<div class="foot">اللينك ده معمول على <a href="https://alrayan-ai.vercel.app/">الريان AI</a></div>
</div><script>
(function(){var t=%s,n=%d,bar=document.getElementById("bar"),msg=document.getElementById("msg"),done=false;
function go(){if(done)return;done=true;location.replace(t);}
bar.style.width="8%%";
var iv=setInterval(function(){n--;if(n<=0){clearInterval(iv);msg.textContent="جاري التحويل…";go();return;}
msg.textContent="استنى "+n+" ثواني…";bar.style.width=Math.round((1-n/%d)*100)+"%%";},1000);
document.getElementById("go").addEventListener("click",function(e){e.preventDefault();go();});
})();
</script></body></html>""" % (CSS, ad_html(ad), html.escape(h or target), WAIT,
                             html.escape(target, quote=True),
                             json.dumps(target).replace("</", "<\\/"), WAIT, WAIT)


def page_missing():
    return """<!DOCTYPE html><html lang="ar" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#0b0b0d"><meta name="robots" content="noindex">
<title>اللينك مش موجود | الريان AI</title><link rel="icon" href="/icon.png">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Cairo:wght@400;700;900&display=swap">
<style>%s</style></head><body><div class="wrap">
<div class="top"><img src="/icon.png" alt=""><b>الريان AI</b></div>
<div class="card" style="text-align:center">
<h1>اللينك ده مش موجود</h1>
<p class="small">يمكن اللينك اتكتب غلط، أو صاحبه مسحه.</p>
<a class="btn" href="https://alrayan-ai.vercel.app/">الرئيسية</a>
</div></div></body></html>""" % CSS


class handler(BaseHTTPRequestHandler):
    def _out(self, code, body, ctype="text/html; charset=utf-8", extra=None):
        b = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store, max-age=0")
        self.send_header("X-Robots-Tag", "noindex")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _json(self, obj, code=200):
        self._out(code, json.dumps(obj, ensure_ascii=False), "application/json; charset=utf-8")

    def do_GET(self):
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        code = (q.get("code") or [""])[0].strip()
        if not CODE_RE.match(code):
            return self._out(404, page_missing())
        r = kv(["HGET", "slnk", code], ["INCR", "slnkc:" + code])
        if not r or not r[0].get("result"):
            return self._out(404, page_missing())
        try:
            link = json.loads(r[0]["result"])
        except Exception:
            return self._out(404, page_missing())
        target = clean_url(link.get("u"))
        if not target:
            return self._out(404, page_missing())
        ads = active_ads(int(time.time()))
        self._out(200, page_go(link, ads[0] if ads else None, code))

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(n) or b"{}") if 0 < n < 4000 else {}
            if not isinstance(body, dict):
                body = {}
        except Exception:
            return self._json({"error": "طلب غير صالح"}, 400)
        user = str(body.get("username", ""))
        pw = str(body.get("password", ""))
        adm_u = os.environ.get("ADMIN_USER", "mm")
        adm_p = os.environ.get("ADMIN_PASSWORD", "")
        if not adm_p:
            return self._json({"error": "الخدمة مش متظبطة"}, 503)
        f = kv(["GET", "lnk:fail"])
        try:
            if f and num(f[0].get("result")) >= 10:
                return self._json({"error": "محاولات كتير، استنى ربع ساعة وجرب تاني"}, 429)
        except Exception:
            pass
        if not (hmac.compare_digest(pw.encode(), adm_p.encode()) and hmac.compare_digest(user.encode(), adm_u.encode())):
            kv(["INCR", "lnk:fail"], ["EXPIRE", "lnk:fail", "900"])
            return self._json({"error": "اسم المستخدم أو كلمة السر غلط"}, 401)
        kv(["DEL", "lnk:fail"])
        act = str(body.get("action", "list"))

        if act == "login":
            return self._json({"ok": True})

        if act == "list":
            r = kv(["HGETALL", "slnk"])
            raw = (r[0].get("result") or []) if r else []
            items = []
            for i in range(0, len(raw) - 1, 2):
                try:
                    j = json.loads(raw[i + 1])
                except Exception:
                    continue
                items.append({"code": raw[i], "u": j.get("u", ""), "t": num(j.get("t"))})
            items.sort(key=lambda x: -x["t"])
            items = items[:300]
            if items:
                r2 = kv(*[["GET", "slnkc:" + it["code"]] for it in items])
                for k, it in enumerate(items):
                    try:
                        it["c"] = num(r2[k].get("result"))
                    except Exception:
                        it["c"] = 0
            return self._json({"ok": True, "links": items, "wait": WAIT})

        if act == "create":
            url = clean_url(body.get("url"))
            if not url:
                return self._json({"error": "اكتب لينك صحيح يبدأ بـ http أو https"}, 400)
            want = str(body.get("name", "")).strip()
            if want:
                if not CODE_RE.match(want):
                    return self._json({"error": "الاسم لازم يكون من 3 لـ 32 حرف إنجليزي أو رقم أو - و _"}, 400)
                if want.lower() in RESERVED:
                    return self._json({"error": "الاسم ده محجوز في الموقع، اختار اسم تاني"}, 409)
                codes = [want]
            else:
                codes = ["".join(secrets.choice("abcdefghijkmnpqrstuvwxyz23456789") for _ in range(6)) for _ in range(6)]
            rec = json.dumps({"u": url, "t": int(time.time())}, ensure_ascii=False)
            for c in codes:
                r = kv(["HSETNX", "slnk", c, rec])
                if r and num(r[0].get("result")) == 1:
                    return self._json({"ok": True, "code": c, "u": url})
            if want:
                return self._json({"error": "الاسم ده مستخدم قبل كده، اختار اسم تاني"}, 409)
            return self._json({"error": "معرفتش أعمل الاسم، جرب تاني"}, 500)

        if act == "del":
            code = str(body.get("code", "")).strip()
            if not CODE_RE.match(code):
                return self._json({"error": "اسم غير صالح"}, 400)
            kv(["HDEL", "slnk", code], ["DEL", "slnkc:" + code])
            return self._json({"ok": True})

        return self._json({"error": "إجراء غير معروف"}, 400)
