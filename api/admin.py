import json, os, hmac, time, urllib.request, urllib.parse
from http.server import BaseHTTPRequestHandler

SVCS = ["chat", "image", "builder", "voice", "pedit", "vedit", "vision"]
DEFAULT_TPL = {"subject": "كود التحقق من وكالة الريان جولد بلس",
             "body": "أهلاً بيك،\nده كود التحقق من وكالة الريان جولد بلس:\n\n{CODE}\n\nالكود صالح 30 دقيقة.\nالكود ده سري، متديهوش لأي حد.\nلو إنت مسجلتش في وكالة الريان جولد بلس، تجاهل الرسالة.\n\nوكالة الريان جولد بلس"}

DEFAULT_REM_TPL = {"subject": "⏰ باقتك في نت كونكت بتخلص {LEFT}",
                   "body": "أهلاً بيك {NAME}،\n\nباقتك ({PKG}) في نت كونكت هتخلص {LEFT} — يوم {DATE} الساعة {TIME} بتوقيت مصر.\n\nجدّد دلوقتي عشان خدمتك متقفلش، والمدة الجديدة بتتضاف على الباقي من باقتك:\nhttps://alrayan-ai.vercel.app/topup\n\nتابع اشتراكك من لوحتك:\nhttps://alrayan-ai.vercel.app/dashboard\n\nوكالة الريان جولد بلس"}

DEFAULT_CFG = {"services": {"embed": True, "chat": True, "image": True, "builder": True, "voice": True, "pedit": True, "vedit": True, "vision": True},
               "limits": {"free": {"chat": 30, "image": 5, "builder": 3, "voice": 30, "pedit": 10, "vedit": 3, "vision": 5},
                          "paid": {"chat": -1, "image": 50, "builder": 30, "voice": -1, "pedit": 100, "vedit": 30, "vision": 50}}}


def gmail_send(to, subject, text):
    """Send via Gmail API using the OAuth refresh token. Raises on any failure."""
    import base64
    from email.mime.text import MIMEText
    from email.header import Header
    from email.utils import formataddr
    cid, sec, rt = os.environ.get("GMAIL_CLIENT_ID"), os.environ.get("GMAIL_CLIENT_SECRET"), os.environ.get("GMAIL_REFRESH_TOKEN")
    frm = os.environ.get("GMAIL_FROM")
    if not (cid and sec and rt and frm):
        raise RuntimeError("gmail not configured")
    tok = json.load(urllib.request.urlopen(urllib.request.Request(
        "https://oauth2.googleapis.com/token",
        urllib.parse.urlencode({"client_id": cid, "client_secret": sec, "refresh_token": rt, "grant_type": "refresh_token"}).encode()),
        timeout=5))["access_token"]
    m = MIMEText(text, "plain", "utf-8")
    m["To"] = to
    m["From"] = formataddr((str(Header("وكالة الريان جولد بلس", "utf-8")), frm))
    m["Reply-To"] = frm
    m["Subject"] = str(Header(subject, "utf-8"))
    raw = base64.urlsafe_b64encode(m.as_bytes()).decode()
    urllib.request.urlopen(urllib.request.Request(
        "https://gmail.googleapis.com/gmail/v1/users/me/messages/send", json.dumps({"raw": raw}).encode(),
        {"Authorization": "Bearer " + tok, "Content-Type": "application/json"}), timeout=6).read()


def kv(*cmds):
    url, tok = os.environ.get("KV_REST_API_URL"), os.environ.get("KV_REST_API_TOKEN")
    if not url or not tok:
        return None
    try:
        req = urllib.request.Request(url.rstrip("/") + "/pipeline", json.dumps(list(cmds)).encode(),
                                     {"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=8) as r:
            return json.load(r)
    except Exception:
        return None


def ping_gemini():
    key = os.environ.get("GEMINI_API_KEY", "")
    if not key:
        return "no key"
    model = os.environ.get("MODEL", "gemini-3.1-flash-lite")
    try:
        url = "https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent?key=%s" % (model, key)
        payload = {"contents": [{"role": "user", "parts": [{"text": "ping"}]}]}
        req = urllib.request.Request(url, json.dumps(payload).encode(), {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=8):
            return "ok"
    except Exception as e:
        return "error %s" % getattr(e, "code", "")


def today():
    return time.strftime("%Y-%m-%d", time.gmtime(time.time() + 7200))


def mask(ident):
    return ident[:6] + "****" + ident[-3:] if ident.startswith("+") else ident


def all_users():
    """All user records (ident, dict) found by SCAN."""
    cur, keys = "0", []
    for _ in range(40):
        r = kv(["SCAN", cur, "MATCH", "user:*", "COUNT", "500"])
        if not r:
            break
        cur, ks = r[0]["result"][0], r[0]["result"][1]
        keys += ks
        if cur == "0":
            break
    out = []
    for i in range(0, len(keys), 100):
        chunk = keys[i:i + 100]
        r = kv(["MGET"] + chunk)
        if not r:
            continue
        for k, v in zip(chunk, r[0]["result"]):
            try:
                out.append((k[5:], json.loads(v)))
            except Exception:
                pass
    return out


def get_cfg():
    r = kv(["GET", "cfg"])
    try:
        c = json.loads(r[0].get("result") or "{}")
    except Exception:
        c = {}
    return {"services": {**DEFAULT_CFG["services"], **(c.get("services") or {})},
            "limits": {p: {**DEFAULT_CFG["limits"][p], **((c.get("limits") or {}).get(p) or {})} for p in ("free", "paid")}}


READ_ACTS = {"stats", "users", "adslist", "toplist", "topbuyers", "getcfg", "codes", "soclist",
             "mailtplget", "remtplget", "actlog", "dailyrep", "dailyrep_send", "ownerrep_get"}


def _brief(body):
    for k in ("id", "site", "user", "username", "sub", "name", "code", "plan", "phone", "sid"):
        v = body.get(k)
        if isinstance(v, (str, int)) and str(v).strip():
            return "%s=%s" % (k, str(v)[:80])
    return ""


def alog(user, act, body):
    item = json.dumps({"t": int(time.time()), "u": str(user)[:40], "a": str(act)[:40], "d": _brief(body)}, ensure_ascii=False)
    kv(["LPUSH", "adminlog", item], ["LTRIM", "adminlog", "0", "499"])


CERT_DEFAULTS = {'title': 'شهادة إتمام وتقدير', 'issuer': 'صادرة من الريان AI', 'tagline': 'يلا نتعلم', 'body': 'تقديرًا لاجتهاده وإتمامه التدريبات التعليمية في', 'seal': 'وكالة الريان جولد بلس | التقني محمد ياسر محمد', 'accent': '#d8b25c'}

class handler(BaseHTTPRequestHandler):
    def _send(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_POST(self):
        admin = os.environ.get("ADMIN_PASSWORD", "")
        if not admin:
            return self._send({"error": "admin not configured"}, 503)
        try:
            n = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(n))
            pw = str(body.get("password", ""))
            user = str(body.get("username", ""))
        except Exception:
            return self._send({"error": "bad request"}, 400)
        if str(body.get("action", "")).startswith("hk_"):
            return self._send(hacker_do(body, self))
        fails = kv(["GET", "admin:fail"])
        try:
            if fails and int(fails[0].get("result") or 0) >= 10:
                return self._send({"error": "too many attempts, try again in 15 minutes"}, 429)
        except Exception:
            pass
        ok_pw = hmac.compare_digest(pw.encode(), admin.encode())
        ok_user = hmac.compare_digest(user.encode(), os.environ.get("ADMIN_USER", "mm").encode())
        if not (ok_pw and ok_user):
            kv(["INCR", "admin:fail"], ["EXPIRE", "admin:fail", "900"])
            return self._send({"error": "wrong username or password"}, 401)
        act = body.get("action", "stats")
        if act == "adduser_email":
            import secrets as _sec, hashlib as _hl, re as _re
            em = str(body.get("email", "")).strip().lower()
            if not _re.fullmatch(r"[a-z0-9._%+\-]{1,64}@[a-z0-9.\-]{1,200}\.[a-z]{2,24}", em):
                return self._send({"error": "اكتب إيميل صحيح"}, 400)
            u = {"sub": _sec.token_hex(8), "name": em, "name_raw": em, "email": em,
                 "created": int(time.time()), "via": "admin"}
            r = kv(["SET", "user:" + em, json.dumps(u, ensure_ascii=False), "NX"])
            if not r or r[0].get("result") != "OK":
                return self._send({"error": "الإيميل ده متضاف قبل كده"}, 409)
            kv(["INCR", "stat:users"])
            tok = _sec.token_urlsafe(32)
            kv(["SET", "ml:" + _hl.sha256(tok.encode()).hexdigest(), em, "EX", "1800"],
               ["SET", "mlx:" + em, "1", "EX", "2592000"])
            link = "https://alrayan-ai.vercel.app/?ml=" + tok
            subj = "دخول حسابك في وكالة الريان جولد بلس"
            txt = ("أهلاً،\n\nالإدارة أضافت إيميلك. دوس على اللينك ده لدخول حسابك. "
                   "اللينك صالح مرة واحدة ولمدة 30 دقيقة:\n\n" + link + "\n\nوكالة الريان جولد بلس")
            mode = "queued"
            try:
                gmail_send(em, subj, txt)
                mode = "sent"
            except Exception:
                key, frm = os.environ.get("BREVO_API_KEY"), os.environ.get("MAIL_FROM")
                if key and frm:
                    try:
                        payload = {"sender": {"email": frm, "name": "وكالة الريان جولد بلس"},
                                   "to": [{"email": em}], "subject": subj, "textContent": txt}
                        req = urllib.request.Request("https://api.brevo.com/v3/smtp/email", json.dumps(payload).encode(),
                                                     {"api-key": key, "Content-Type": "application/json"})
                        urllib.request.urlopen(req, timeout=6).read()
                        mode = "sent"
                    except Exception:
                        mode = "queued"
                if mode == "queued":
                    kv(["LPUSH", "mailq", json.dumps({"i": _sec.token_hex(6), "to": em, "code": link,
                                                      "t": int(time.time())})], ["LTRIM", "mailq", "0", "199"])
            cnt = kv(["GET", "stat:users"])
            alog(user, "adduser_email", {"email": em})
            return self._send({"ok": True, "email": em, "mode": mode,
                               "users": (cnt[0].get("result") if cnt else None)})

        if act in ("certcfg_get", "certcfg_set"):
            if act == "certcfg_get":
                try:
                    r = kv(["GET", "cert:config"])
                    cfg = json.loads(r[0].get("result") or "{}")
                    return self._send({"config": {**CERT_DEFAULTS, **cfg}})
                except Exception:
                    return self._send({"error": "تعذّر تحميل إعدادات الشهادة"}, 503)
            cfg = body.get("config")
            if not isinstance(cfg, dict):
                return self._send({"error": "بيانات غير صالحة"}, 400)
            import re as _re
            clean = {k: str(cfg.get(k, v)).strip()[:(240 if k == "body" else 100)] for k, v in CERT_DEFAULTS.items()}
            if not _re.fullmatch(r"#[a-fA-F0-9]{6}", clean["accent"]):
                return self._send({"error": "لون غير صالح"}, 400)
            text = " ".join(clean.values())
            if any(word in text for word in ("مباحث", "شرطة", "حكوم", "معتمد", "وزار", "أكبر مؤسسة", "اكبر مؤسسة", "بالتعاون")):
                return self._send({"error": "استخدم اسم الوكالة والريان AI فقط، من غير جهة رسمية أو اعتماد أو شريك غير موثق"}, 400)
            r = kv(["SET", "cert:config", json.dumps(clean, ensure_ascii=False)])
            if not r or r[0].get("result") != "OK":
                return self._send({"error": "الحفظ فشل، جرّب تاني"}, 503)
            alog(user, "certcfg_set", {"name": "certificate template"})
            return self._send({"ok": True, "config": clean})

        if act in ("dailyrep", "dailyrep_send"):
            now = int(time.time())
            day = time.strftime("%Y-%m-%d", time.gmtime())
            yday = time.strftime("%Y-%m-%d", time.gmtime(now - 86400))
            kinds = ("chat", "image", "voice")
            cmds = [["GET", "stat:%s:%s" % (k, day)] for k in kinds]
            cmds += [["GET", "stat:%s:%s" % (k, yday)] for k in kinds]
            cmds += [["GET", "stat:users"], ["GET", "stat:req"], ["LRANGE", "recent:build", "0", "49"],
                     ["LRANGE", "recent:chat", "0", "9"], ["LRANGE", "adminlog", "0", "49"]]
            res = kv(*cmds) or []

            def g(i):
                return res[i].get("result") if i < len(res) else None

            def num(i):
                try:
                    return int(g(i) or 0)
                except Exception:
                    return 0

            def jl(i):
                out = []
                for x in (g(i) or []):
                    try:
                        out.append(json.loads(x))
                    except Exception:
                        pass
                return out
            today = {k: num(i) for i, k in enumerate(kinds)}
            yest = {k: num(3 + i) for i, k in enumerate(kinds)}
            b24 = [b for b in jl(8) if int(b.get("t", 0)) >= now - 86400]
            a24 = [a for a in jl(10) if int(a.get("t", 0)) >= now - 86400]
            import re as _rx
            qs = []
            for _x in jl(9):
                _q = _rx.sub(r"^(\s*\[[^\]]*\])+\s*", "", str(_x.get("q", ""))).strip()
                if _q:
                    qs.append(_q[:80])
                if len(qs) >= 5:
                    break
            L = ["📊 تقرير الريان AI — " + day,
                 "",
                 "👥 إجمالي المستخدمين: %d" % num(6),
                 "💬 محادثات النهارده: %d (أمس: %d)" % (today["chat"], yest["chat"]),
                 "🖼️ صور النهارده: %d (أمس: %d)" % (today["image"], yest["image"]),
                 "🎙️ صوت النهارده: %d (أمس: %d)" % (today["voice"], yest["voice"]),
                 "🌐 مواقع/أدوات اتبنت في 24 ساعة: %d" % len(b24),
                 "📩 طلبات زوار المواقع (إجمالي): %d" % num(7),
                 "🔐 عمليات أدمن في 24 ساعة: %d" % len(a24)]
            if qs:
                L += ["", "أكثر الأسئلة:"] + ["• " + q for q in qs]
            L += ["", "— وكالة الريان جولد بلس"]
            text = "\n".join(L)
            if act == "dailyrep":
                return self._send({"ok": True, "day": day, "today": today, "yesterday": yest,
                                   "users": num(6), "reqs": num(7), "builds24": len(b24),
                                   "admin24": len(a24), "recent_q": qs, "text": text})
            to = str(body.get("email", "")).strip().lower()[:200]
            if not to:
                r0 = kv(["GET", "ownerrep"])
                to = str(((r0[0].get("result") if r0 else "") or "")).strip().lower()[:200]
            if not to or "@" not in to:
                return self._send({"error": "مفيش إيميل متسجل للتقرير اليومي — سجّله الأول"}, 400)
            if not body.get("force"):
                _lr = kv(["GET", "ownerrep_last"])
                if str(((_lr[0].get("result") if _lr else "") or "")) == day:
                    return self._send({"ok": True, "skipped": "already sent today", "day": day, "to": to})
            subj = "تقرير الريان AI اليومي — " + day
            sent = False
            try:
                gmail_send(to, subj, text)
                sent = True
            except Exception:
                pass
            if not sent:
                key, frm = os.environ.get("BREVO_API_KEY"), os.environ.get("MAIL_FROM")
                if key and frm:
                    try:
                        payload = {"sender": {"email": frm, "name": "وكالة الريان جولد بلس"},
                                   "to": [{"email": to}], "replyTo": {"email": frm, "name": "وكالة الريان جولد بلس"},
                                   "subject": subj, "textContent": text}
                        urllib.request.urlopen(urllib.request.Request(
                            "https://api.brevo.com/v3/smtp/email", json.dumps(payload).encode(),
                            {"api-key": key, "Content-Type": "application/json"}), timeout=8).read()
                        sent = True
                    except Exception:
                        pass
            if not sent:
                return self._send({"error": "الإرسال فشل — اتأكد من إعدادات الإيميل على السيرفر"}, 502)
            kv(["SET", "ownerrep_last", day],
               ["LPUSH", "adminlog", json.dumps({"t": int(time.time()), "u": str(user)[:40], "a": "dailyrep_send",
                                                 "d": "to=" + to}, ensure_ascii=False)], ["LTRIM", "adminlog", "0", "499"])
            return self._send({"ok": True, "to": to, "day": day, "text": text})
        if act == "ownerrep_set":
            import re as _re
            em = str(body.get("email", "")).strip().lower()[:200]
            if em and not _re.fullmatch(r"[a-z0-9._%+\-]{1,64}@[a-z0-9.\-]{1,200}\.[a-z]{2,24}", em):
                return self._send({"error": "اكتب إيميل صحيح"}, 400)
            kv(["SET", "ownerrep", em])
            return self._send({"ok": True, "email": em})
        if act == "ownerrep_get":
            r0 = kv(["GET", "ownerrep"])
            return self._send({"email": str(((r0[0].get("result") if r0 else "") or ""))})
        if act == "actlog":
            raw = (kv(["LRANGE", "adminlog", "0", "199"]) or [{}])[0].get("result") or []
            items = []
            for x in raw:
                try:
                    items.append(json.loads(x))
                except Exception:
                    pass
            return self._send({"items": items})
        if act not in READ_ACTS:
            try:
                alog(user, act, body)
            except Exception:
                pass
        try:
            if act == "users":
                return self._send(self.users())
            if act == "clearrl":
                deleted = 0
                cursor = "0"
                for _ in range(20):
                    r = kv(["SCAN", cursor, "MATCH", "rl:signup:*", "COUNT", "200"])
                    if not r:
                        break
                    res = r[0].get("result") or ["0", []]
                    cursor = str(res[0])
                    keys = [k for k in (res[1] or []) if isinstance(k, str)]
                    if keys:
                        kv(["DEL"] + keys)
                        deleted += len(keys)
                    if cursor == "0":
                        break
                return self._send({"ok": True, "deleted": deleted})
            if act == "adslist":
                raw = (kv(["HGETALL", "ads"]) or [{}])[0].get("result") or []
                ads = []
                for i in range(0, len(raw), 2):
                    try:
                        ads.append(json.loads(raw[i + 1]))
                    except Exception:
                        pass
                c = kv(["GET", "adcfg"])
                try:
                    cfgj = json.loads(c[0].get("result") or "{}")
                except Exception:
                    cfgj = {}
                dflt = {"seconds": 15, "reward": 1, "user_cap": 5, "ip_cap": 15}
                return self._send({"ads": sorted(ads, key=lambda x: x.get("order", 0)), "cfg": {k: int(cfgj.get(k, v)) for k, v in dflt.items()}, "now": int(time.time())})
            if act == "adsave":
                import secrets as _s, re as _re
                ad = body.get("ad") or {}
                aid = str(ad.get("id") or "")
                if not _re.fullmatch(r"[0-9a-f]{8}", aid):
                    if int(kv(["HLEN", "ads"])[0].get("result") or 0) >= 12:
                        return self._send({"error": "الحد الأقصى 12 إعلان"}, 400)
                    aid = _s.token_hex(4)
                link = str(ad.get("link", "")).strip()[:500]
                img = str(ad.get("img", "")).strip()
                if link and not link.startswith("https://"):
                    return self._send({"error": "الرابط لازم يبدأ بـ https://"}, 400)
                if img and not (img.startswith("https://") or (img.startswith("data:image/jpeg;base64,") and len(img) < 140000)):
                    return self._send({"error": "الصورة لازم رابط https أو صورة مرفوعة صغيرة"}, 400)
                if len(img) > 500 and not img.startswith("data:"):
                    return self._send({"error": "رابط الصورة طويل"}, 400)
                video = str(ad.get("video", "")).strip()[:500]
                if video and not video.startswith("https://"):
                    return self._send({"error": "رابط الفيديو لازم يبدأ بـ https://"}, 400)
                phone = _re.sub(r"[^0-9+]", "", str(ad.get("phone", "")))[:20]
                rec = {"id": aid, "title": str(ad.get("title", "")).strip()[:80], "text": str(ad.get("text", "")).strip()[:300],
                       "img": img, "link": link, "video": video, "phone": phone, "on": bool(ad.get("on")), "order": max(0, min(999, int(ad.get("order", 0)))),
                       "start": int(ad["start"]) if ad.get("start") else None, "end": int(ad["end"]) if ad.get("end") else None}
                if not rec["title"] and not rec["text"] and not rec["img"] and not rec["video"]:
                    return self._send({"error": "اكتب عنوان أو نص أو صورة أو فيديو"}, 400)
                kv(["HSET", "ads", aid, json.dumps(rec, ensure_ascii=False)])
                return self._send({"ok": True, "id": aid})
            if act == "addel":
                kv(["HDEL", "ads", str(body.get("id", ""))])
                return self._send({"ok": True})
            if act == "adcfgset":
                c = body.get("cfg") or {}
                new = {"seconds": max(5, min(60, int(c.get("seconds", 15)))), "reward": max(1, min(5, int(c.get("reward", 1)))),
                       "user_cap": max(0, min(50, int(c.get("user_cap", 5)))), "ip_cap": max(0, min(200, int(c.get("ip_cap", 15))))}
                kv(["SET", "adcfg", json.dumps(new)])
                return self._send({"ok": True, "cfg": new})
            if act == "toplist":
                ids = (kv(["LRANGE", "top:list", "0", "99"]) or [{}])[0].get("result") or []
                reqs = []
                if ids:
                    vals = (kv(["MGET"] + ["top:" + i for i in ids]) or [{}])[0].get("result") or []
                    for i, v in zip(ids, vals):
                        if v:
                            try:
                                reqs.append(json.loads(v))
                            except Exception:
                                pass
                raw = (kv(["HGETALL", "toppkg"]) or [{}])[0].get("result") or []
                pkgs = []
                for i in range(0, len(raw) - 1, 2):
                    try:
                        pkgs.append(json.loads(raw[i + 1]))
                    except Exception:
                        pass
                pkgs.sort(key=lambda p: p.get("price", 0))
                try:
                    c = json.loads((kv(["GET", "topcfg"]) or [{}])[0].get("result") or "{}")
                except Exception:
                    c = {}
                return self._send({"reqs": sorted(reqs, key=lambda r: -r.get("ts", 0)), "pkgs": pkgs,
                                   "wallet": str(c.get("wallet") or "01092897494"),
                                   "trial_on": bool(c.get("trial_on", True)),
                                   "trial_days": max(1, min(30, int(c.get("trial_days", 2) or 2))),
                                   "msgs": [str(m)[:80] for m in (c.get("msgs") or [])][:12],
                                   "ann": {"text": str((c.get("ann") or {}).get("text", ""))[:120], "on": bool((c.get("ann") or {}).get("on"))},
                                   "buyers": [{"name": str(b.get("name", ""))[:40], "pkg": str(b.get("pkg", ""))[:60]}
                                              for b in (c.get("buyers") or []) if isinstance(b, dict) and str(b.get("name", "")).strip()][:20]})
            if act == "topwallet":
                import re as _re
                w = _re.sub(r"\D", "", str(body.get("wallet", "")).translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")))
                if not _re.fullmatch(r"01[0125]\d{8}", w):
                    return self._send({"error": "اكتب رقم محفظة مصري صحيح (11 رقم يبدأ بـ 01)"}, 400)
                try:
                    c = json.loads((kv(["GET", "topcfg"]) or [{}])[0].get("result") or "{}")
                except Exception:
                    c = {}
                c["wallet"] = w
                kv(["SET", "topcfg", json.dumps(c, ensure_ascii=False)])
                return self._send({"ok": True, "wallet": w})
            if act == "toptrial":
                try:
                    c = json.loads((kv(["GET", "topcfg"]) or [{}])[0].get("result") or "{}")
                except Exception:
                    c = {}
                c["trial_on"] = bool(body.get("on"))
                kv(["SET", "topcfg", json.dumps(c, ensure_ascii=False)])
                return self._send({"ok": True, "trial_on": c["trial_on"]})
            if act == "topdays":
                try:
                    td = int(body.get("days"))
                except Exception:
                    return self._send({"error": "اكتب عدد أيام صحيح"}, 400)
                if td < 1 or td > 30:
                    return self._send({"error": "عدد الأيام من 1 لـ 30"}, 400)
                try:
                    c = json.loads((kv(["GET", "topcfg"]) or [{}])[0].get("result") or "{}")
                except Exception:
                    c = {}
                c["trial_days"] = td
                kv(["SET", "topcfg", json.dumps(c, ensure_ascii=False)])
                return self._send({"ok": True, "trial_days": td})
            if act == "topmsgs":
                ms = body.get("msgs") or []
                if not isinstance(ms, list):
                    return self._send({"error": "صيغة غلط"}, 400)
                clean = []
                for m in ms[:12]:
                    m = str(m).strip()[:80]
                    if m:
                        clean.append(m)
                try:
                    c = json.loads((kv(["GET", "topcfg"]) or [{}])[0].get("result") or "{}")
                except Exception:
                    c = {}
                c["msgs"] = clean
                kv(["SET", "topcfg", json.dumps(c, ensure_ascii=False)])
                return self._send({"ok": True, "msgs": clean})
            if act == "annset":
                txt = str(body.get("text", "")).strip()[:120]
                try:
                    c = json.loads((kv(["GET", "topcfg"]) or [{}])[0].get("result") or "{}")
                except Exception:
                    c = {}
                c["ann"] = {"text": txt, "on": bool(body.get("on")) and bool(txt)}
                kv(["SET", "topcfg", json.dumps(c, ensure_ascii=False)])
                return self._send({"ok": True, "ann": c["ann"]})
            if act == "topbuyers":
                bs = body.get("buyers") or []
                if not isinstance(bs, list):
                    return self._send({"error": "صيغة غلط"}, 400)
                clean = []
                for b in bs[:20]:
                    if not isinstance(b, dict):
                        continue
                    nm = str(b.get("name", "")).strip()[:40]
                    pk = str(b.get("pkg", "")).strip()[:60]
                    if nm:
                        clean.append({"name": nm, "pkg": pk})
                try:
                    c = json.loads((kv(["GET", "topcfg"]) or [{}])[0].get("result") or "{}")
                except Exception:
                    c = {}
                c["buyers"] = clean
                kv(["SET", "topcfg", json.dumps(c, ensure_ascii=False)])
                return self._send({"ok": True, "buyers": clean})
            if act == "pkgsave":
                import secrets as _s, re as _re
                p = body.get("pkg") or {}
                pid = str(p.get("id") or "")
                if not _re.fullmatch(r"[0-9a-f]{8}", pid):
                    if int((kv(["HLEN", "toppkg"]) or [{}])[0].get("result") or 0) >= 20:
                        return self._send({"error": "الحد الأقصى 20 باقة"}, 400)
                    pid = _s.token_hex(4)
                name = str(p.get("name", "")).strip()[:80]
                if not name:
                    return self._send({"error": "اكتب اسم الباقة"}, 400)
                lims = {}
                for k, v in (p.get("limits") or {}).items():
                    if k in SVCS:
                        try:
                            lims[k] = max(-1, min(1000000, int(v)))
                        except Exception:
                            pass
                rec = {"id": pid, "name": name, "price": max(0, min(1000000, int(p.get("price", 0)))),
                       "days": max(0, min(3650, int(p.get("days", 0)))), "desc": str(p.get("desc", "")).strip()[:300],
                       "on": bool(p.get("on")), "limits": lims}
                kv(["HSET", "toppkg", pid, json.dumps(rec, ensure_ascii=False)])
                return self._send({"ok": True, "id": pid})
            if act == "pkgdel":
                kv(["HDEL", "toppkg", str(body.get("id", ""))])
                return self._send({"ok": True})
            if act == "topact":
                import re as _re
                rid = str(body.get("id", ""))
                if not _re.fullmatch(r"[0-9a-f]{12}", rid):
                    return self._send({"error": "bad id"}, 400)
                raw = (kv(["GET", "top:" + rid]) or [{}])[0].get("result")
                if not raw:
                    return self._send({"error": "الطلب مش موجود"}, 404)
                rec = json.loads(raw)
                if rec.get("status") != "pending":
                    return self._send({"error": "الطلب ده اتعامل معاه قبل كده"}, 409)
                dec = str(body.get("decision", ""))
                phone = str(rec.get("phone", ""))
                if dec == "accept":
                    us = (kv(["GET", "user:" + phone]) or [{}])[0].get("result")
                    if not us:
                        return self._send({"error": "مفيش حساب متسجل بالرقم ده في الموقع. ارفض الطلب أو خليه يسجّل الأول"}, 400)
                    sub = json.loads(us)["sub"]
                    try:
                        fl = json.loads((kv(["GET", "uflag:" + sub]) or [{}])[0].get("result") or "{}")
                    except Exception:
                        fl = {}
                    days = int(rec.get("days", 0))
                    now = time.time()
                    if days > 0:
                        if fl.get("plan") == "paid" and not fl.get("until"):
                            until = None
                        else:
                            base = max(now, float(fl["until"])) if fl.get("plan") == "paid" and fl.get("until") else now
                            until = int(base + days * 86400)
                        fl["plan"] = "paid"
                        if until:
                            fl["until"] = until
                        else:
                            fl.pop("until", None)
                    lims = rec.get("limits") or {}
                    if lims:
                        fl["limits"] = {k: int(v) for k, v in lims.items() if k in SVCS}
                    else:
                        fl.pop("limits", None)
                    fl["pkg_name"] = str(rec.get("pname", ""))[:80]
                    fl["pkg_since"] = int(now)
                    kv(["SET", "uflag:" + sub, json.dumps(fl, ensure_ascii=False)])
                    rec["status"] = "accepted"
                    code = str(body.get("code", "")).strip()[:60]
                    if code:
                        rec["code"] = code
                elif dec == "reject":
                    rec["status"] = "rejected"
                    rec["reason"] = str(body.get("reason", "")).strip()[:200]
                else:
                    return self._send({"error": "bad decision"}, 400)
                kv(["SET", "top:" + rid, json.dumps(rec, ensure_ascii=False)],
                   ["DEL", "toppend:%s:%s" % (phone, str(rec.get("pkg", "")))])
                return self._send({"ok": True, "status": rec["status"]})
            if act == "soclist":
                raw = (kv(["HGETALL", "social:posts"]) or [{}])[0].get("result") or []
                posts = []
                for i in range(0, len(raw), 2):
                    try:
                        posts.append(json.loads(raw[i + 1]))
                    except Exception:
                        pass
                posts.sort(key=lambda p: (p.get("when") or 9999999999, p.get("created", 0)))
                return self._send({"posts": posts})
            if act == "socsave":
                import secrets as _s, re as _re
                p = body.get("post") or {}
                pid = str(p.get("id") or "")
                if not _re.fullmatch(r"[0-9a-f]{8}", pid):
                    if int((kv(["HLEN", "social:posts"]) or [{}])[0].get("result") or 0) >= 300:
                        return self._send({"error": "max 300 posts"}, 400)
                    pid = _s.token_hex(4)
                video = str(p.get("video", "")).strip()[:500]
                if video and not video.startswith("https://"):
                    return self._send({"error": "video link must start with https://"}, 400)
                plats = [x for x in (p.get("platforms") or []) if x in ("youtube", "instagram", "facebook", "tiktok", "x")]
                done = {k: bool(v) for k, v in (p.get("done") or {}).items() if k in ("youtube", "instagram", "facebook", "tiktok", "x")}
                rec = {"id": pid, "title": str(p.get("title", "")).strip()[:100], "text": str(p.get("text", "")).strip()[:5000],
                       "tags": str(p.get("tags", "")).strip()[:500], "video": video, "platforms": plats, "done": done,
                       "when": int(p["when"]) if p.get("when") else None, "created": int(p.get("created") or time.time())}
                if not rec["title"] and not rec["text"]:
                    return self._send({"error": "write a title or text"}, 400)
                kv(["HSET", "social:posts", pid, json.dumps(rec, ensure_ascii=False)])
                return self._send({"ok": True, "id": pid})
            if act == "socdel":
                import re as _re
                pid = str(body.get("id", ""))
                if _re.fullmatch(r"[0-9a-f]{8}", pid):
                    kv(["HDEL", "social:posts", pid])
                return self._send({"ok": True})
            if act == "mailtplget":
                r = kv(["GET", "mailtpl"])
                try:
                    tpl = json.loads(r[0].get("result") or "{}")
                except Exception:
                    tpl = {}
                return self._send({"tpl": {"subject": str(tpl.get("subject") or DEFAULT_TPL["subject"]),
                                           "body": str(tpl.get("body") or DEFAULT_TPL["body"])},
                                   "def": DEFAULT_TPL, "custom": bool(tpl.get("body"))})
            if act == "mailtplset":
                t = body.get("tpl") or {}
                subject = str(t.get("subject", "")).strip()[:150]
                txt = str(t.get("body", "")).strip()[:2000]
                if not subject:
                    return self._send({"error": "اكتب عنوان الرسالة"}, 400)
                if "{CODE}" not in txt:
                    return self._send({"error": "الرسالة لازم تحتوي على {CODE} في المكان اللي يظهر فيه الكود"}, 400)
                kv(["SET", "mailtpl", json.dumps({"subject": subject, "body": txt}, ensure_ascii=False)])
                return self._send({"ok": True})
            if act == "remtplget":
                r = kv(["GET", "remtpl"])
                try:
                    tpl = json.loads(r[0].get("result") or "{}")
                except Exception:
                    tpl = {}
                return self._send({"tpl": {"subject": str(tpl.get("subject") or DEFAULT_REM_TPL["subject"]),
                                           "body": str(tpl.get("body") or DEFAULT_REM_TPL["body"])},
                                   "def": DEFAULT_REM_TPL, "custom": bool(tpl.get("body"))})
            if act == "remtplset":
                t = body.get("tpl") or {}
                subject = str(t.get("subject", "")).strip()[:150]
                txt = str(t.get("body", "")).strip()[:2000]
                if not subject:
                    return self._send({"error": "اكتب عنوان الرسالة"}, 400)
                if "{LEFT}" not in txt:
                    return self._send({"error": "الرسالة لازم تحتوي على {LEFT} في مكان الوقت المتبقي"}, 400)
                kv(["SET", "remtpl", json.dumps({"subject": subject, "body": txt}, ensure_ascii=False)])
                return self._send({"ok": True})
            if act == "mailtest":
                import secrets as _s, re as _re
                email = str(body.get("email", "")).strip().lower()[:200]
                if not _re.fullmatch(r"[a-z0-9._%+\-]{1,64}@[a-z0-9.\-]{1,200}\.[a-z]{2,24}", email):
                    return self._send({"error": "اكتب إيميل صحيح"}, 400)
                code = "%06d" % _s.randbelow(10 ** 6)
                try:
                    r = kv(["GET", "mailtpl"])
                    tpl = json.loads(r[0].get("result") or "{}")
                except Exception:
                    tpl = {}
                tsubj = str(tpl.get("subject") or "").strip() or DEFAULT_TPL["subject"]
                ttxt = str(tpl.get("body") or "").strip() or DEFAULT_TPL["body"]
                try:
                    gmail_send(email, tsubj.replace("{CODE}", code), ttxt.replace("{CODE}", code))
                    return self._send({"ok": True, "mode": "sent"})
                except Exception:
                    pass
                key, frm = os.environ.get("BREVO_API_KEY"), os.environ.get("MAIL_FROM")
                if key and frm:
                    try:
                        r = kv(["GET", "mailtpl"])
                        tpl = json.loads(r[0].get("result") or "{}")
                    except Exception:
                        tpl = {}
                    subject = str(tpl.get("subject") or "").strip() or DEFAULT_TPL["subject"]
                    txt = str(tpl.get("body") or "").strip() or DEFAULT_TPL["body"]
                    try:
                        payload = {"sender": {"email": frm, "name": "وكالة الريان جولد بلس"}, "to": [{"email": email}],
                                   "replyTo": {"email": frm, "name": "وكالة الريان جولد بلس"},
                                   "subject": subject.replace("{CODE}", code), "textContent": txt.replace("{CODE}", code)}
                        req = urllib.request.Request("https://api.brevo.com/v3/smtp/email", json.dumps(payload).encode(),
                                                     {"api-key": key, "Content-Type": "application/json"})
                        urllib.request.urlopen(req, timeout=6).read()
                        return self._send({"ok": True, "mode": "sent"})
                    except Exception:
                        pass
                item = json.dumps({"i": _s.token_hex(6), "to": email, "code": code, "t": int(time.time())})
                kv(["LPUSH", "mailq", item], ["LTRIM", "mailq", "0", "199"])
                return self._send({"ok": True, "mode": "queued"})
            if act == "remtest":
                import re as _re
                email = str(body.get("email", "")).strip().lower()[:200]
                if not _re.fullmatch(r"[a-z0-9._%+\-]{1,64}@[a-z0-9.\-]{1,200}\.[a-z]{2,24}", email):
                    return self._send({"error": "اكتب إيميل صحيح"}, 400)
                try:
                    r = kv(["GET", "remtpl"])
                    tpl = json.loads(r[0].get("result") or "{}")
                except Exception:
                    tpl = {}
                uts = time.time() + 86400
                rep = {"{NAME}": "محمد", "{المميز}": "محمد", "{الاسم}": "محمد", "{PKG}": "نت 30 يوم", "{LEFT}": "بكرة",
                       "{DATE}": time.strftime("%d/%m/%Y", time.gmtime(uts + 7200)), "{TIME}": time.strftime("%H:%M", time.gmtime(uts + 7200))}
                subj = str(tpl.get("subject") or "").strip() or DEFAULT_REM_TPL["subject"]
                txt = str(tpl.get("body") or "").strip() or DEFAULT_REM_TPL["body"]
                for k_, v_ in rep.items():
                    subj = subj.replace(k_, v_)
                    txt = txt.replace(k_, v_)

                try:
                    gmail_send(email, subj, txt)
                    return self._send({"ok": True, "mode": "sent"})
                except Exception:
                    pass
                key, frm = os.environ.get("BREVO_API_KEY"), os.environ.get("MAIL_FROM")
                if key and frm:
                    try:
                        payload = {"sender": {"email": frm, "name": "وكالة الريان جولد بلس"}, "to": [{"email": email}],
                                   "replyTo": {"email": frm, "name": "وكالة الريان جولد بلس"},
                                   "subject": subj, "textContent": txt}
                        req = urllib.request.Request("https://api.brevo.com/v3/smtp/email", json.dumps(payload).encode(),
                                                     {"api-key": key, "Content-Type": "application/json"})
                        urllib.request.urlopen(req, timeout=6).read()
                        return self._send({"ok": True, "mode": "sent"})
                    except Exception:
                        pass
                return self._send({"error": "الإرسال فشل، جرّب تاني"}, 502)
            if act == "newcode":
                import secrets
                days = max(1, min(365, int(body.get("days", 30))))
                cnt = max(1, min(20, int(body.get("count", 1))))
                al = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
                new = ["".join(secrets.choice(al) for _ in range(12)) for _ in range(cnt)]
                cmds = []
                for c in new:
                    cmds += [["SET", "code:" + c, json.dumps({"days": days, "created": int(time.time())}), "EX", "7776000"], ["LPUSH", "codes:list", c]]
                cmds.append(["LTRIM", "codes:list", "0", "199"])
                kv(*cmds)
                return self._send({"new": ["-".join([c[:4], c[4:8], c[8:]]) for c in new], "days": days})
            if act == "codes":
                r = kv(["LRANGE", "codes:list", "0", "99"])
                cs = r[0]["result"] if r else []
                vals = kv(["MGET"] + ["code:" + c for c in cs])[0]["result"] if cs else []
                out = []
                for c, v in zip(cs, vals):
                    d = json.loads(v) if v else {}
                    out.append({"code": "-".join([c[:4], c[4:8], c[8:]]), "days": d.get("days"), "created": d.get("created"),
                                "used_by": d.get("used_by"), "used_at": d.get("used_at"),
                                "status": "expired" if not v else ("used" if d.get("used_by") else "unused")})
                return self._send({"codes": out})
            if act == "getcfg":
                return self._send(get_cfg())
            if act == "setcfg":
                c = body.get("cfg") or {}
                new = {"services": {s: bool((c.get("services") or {}).get(s, True)) for s in SVCS + ["embed"]},
                       "limits": {p: {s: max(-1, min(1000000, int(((c.get("limits") or {}).get(p) or {}).get(s, 0)))) for s in SVCS}
                                  for p in ("free", "paid")}}
                kv(["SET", "cfg", json.dumps(new)])
                return self._send(get_cfg())
            if act in ("setplan", "ban", "delete"):
                return self._send(self.manage(act, str(body.get("sub", "")), body))
        except Exception:
            return self._send({"error": "server error"}, 500)
        self.stats()

    def users(self):
        us = sorted(all_users(), key=lambda x: -x[1].get("created", 0))[:300]
        day = today()
        keys = []
        for ident, u in us:
            s = u.get("sub")
            keys.append("uflag:" + s)
            keys += ["use:%s:%s:%s" % (s, v, day) for v in SVCS]
            keys += ["usetot:%s:%s" % (s, v) for v in SVCS]
        vals = []
        for i in range(0, len(keys), 180):
            r = kv(["MGET"] + keys[i:i + 180])
            vals += (r[0]["result"] if r else [None] * len(keys[i:i + 180]))
        rows = []
        for idx, (ident, u) in enumerate(us):
            b = idx * (1 + 2 * len(SVCS))
            try:
                fl = json.loads(vals[b] or "{}")
            except Exception:
                fl = {}
            rows.append({"sub": u.get("sub"), "name": mask(ident), "created": u.get("created", 0),
                         "plan": "paid" if fl.get("plan") == "paid" else "free", "until": fl.get("until"), "banned": bool(fl.get("banned")),
                         "today": {v: int(vals[b + 1 + j] or 0) for j, v in enumerate(SVCS)},
                         "total": {v: int(vals[b + 1 + len(SVCS) + j] or 0) for j, v in enumerate(SVCS)}})
        return {"users": rows, "count": len(us)}

    def manage(self, act, sub, body):
        import re
        if not re.fullmatch(r"[0-9a-f]{16}", sub):
            return {"error": "bad sub"}
        fl_raw = kv(["GET", "uflag:" + sub])
        try:
            fl = json.loads(fl_raw[0].get("result") or "{}")
        except Exception:
            fl = {}
        if act == "setplan":
            fl["plan"] = "paid" if body.get("plan") == "paid" else "free"
            fl.pop("until", None)
            hrs = int(body.get("hours") or 0)
            if fl["plan"] == "paid" and 0 < hrs <= 24 * 365:
                fl["until"] = time.time() + hrs * 3600
                fl["pkg_name"] = str(body.get("pkg") or fl.get("pkg_name") or "باقة تجريبية")[:80]
                fl["pkg_since"] = int(time.time())
            kv(["SET", "uflag:" + sub, json.dumps(fl)])
        elif act == "ban":
            fl["banned"] = bool(body.get("banned"))
            kv(["SET", "uflag:" + sub, json.dumps(fl)])
        elif act == "delete":
            ident = next((i for i, u in all_users() if u.get("sub") == sub), None)
            if not ident:
                return {"error": "not found"}
            try:
                allm = (kv(["HGETALL", "imgs:" + sub]) or [{}])[0].get("result") or []
                metas = [json.loads(allm[i + 1]) for i in range(0, len(allm), 2)]
                if metas and os.environ.get("BLOB_READ_WRITE_TOKEN"):
                    rq = urllib.request.Request("https://vercel.com/api/blob/delete", json.dumps({"urls": [m["url"] for m in metas]}).encode(),
                                                {"Authorization": "Bearer " + os.environ["BLOB_READ_WRITE_TOKEN"], "x-api-version": "12", "Content-Type": "application/json"}, method="POST")
                    urllib.request.urlopen(rq, timeout=15).read()
                if metas:
                    kv(["DECRBY", "stat:imgbytes", str(sum(m.get("n", 0) for m in metas))])
            except Exception:
                pass
            kv(["DEL", "imgs:" + sub])
            kv(["DEL", "user:" + ident, "uflag:" + sub, "hmeta:" + sub, "hdata:" + sub] +
               ["usetot:%s:%s" % (sub, v) for v in SVCS] + ["use:%s:%s:%s" % (sub, v, today()) for v in SVCS],
               ["DECR", "stat:users"])
        return {"ok": True}

    def stats(self):
        days = [time.strftime("%Y-%m-%d", time.gmtime(time.time() - 86400 * i)) for i in range(7)]
        cmds = [["GET", "stat:" + k] for k in ("chat", "image", "voice")]
        cmds += [["GET", "stat:chat:" + d] for d in days]
        cmds += [["LRANGE", "recent:chat", "0", "19"], ["LRANGE", "recent:image", "0", "19"], ["GET", "stat:users"], ["GET", "stat:build"]]
        res = kv(*cmds)
        out = {"storage": res is not None, "gemini": ping_gemini(),
               "model": os.environ.get("MODEL", "gemini-3.1-flash-lite")}
        if res:
            g = lambda i: res[i].get("result")
            out["totals"] = {"chat": int(g(0) or 0), "image": int(g(1) or 0), "voice": int(g(2) or 0),
                             "users": int(g(12) or 0), "build": int(g(13) or 0)}
            out["days"] = [{"day": d, "chat": int(g(3 + i) or 0)} for i, d in enumerate(days)]
            out["recent_chat"] = [json.loads(x) for x in (g(10) or [])]
            out["recent_image"] = [json.loads(x) for x in (g(11) or [])]
        self._send(out)

# ===== لوحة أكواد الاشتراك (hacker-admin) — نفس دالة الدخول، مفيش function جديدة =====
HK_SALT = "alr-hacker-gold-2026"
HK_CFG = "hacker:cfg"
HK_DEFAULT_PW = "Osamavcx"
HK_MAX_MIN = 525600 * 5


def _hk_hash(p):
    import hashlib
    return hashlib.sha256((HK_SALT + "|" + str(p)).encode()).hexdigest()


def _hk_load():
    r = kv(["GET", HK_CFG])
    try:
        raw = r[0].get("result")
        if raw:
            d = json.loads(raw)
            if isinstance(d, dict) and d.get("pw"):
                if not isinstance(d.get("codes"), dict):
                    d["codes"] = {}
                return d
    except Exception:
        pass
    return {"pw": _hk_hash(HK_DEFAULT_PW), "codes": {}}


def _hk_save(d):
    kv(["SET", HK_CFG, json.dumps(d, ensure_ascii=False)])


def _hk_norm(v):
    """الكود القديم كان رقم واحد (وقت الانتهاء). الجديد: {"u": حتى, "n": عدد المستخدمين, "c": المستخدم}."""
    if isinstance(v, dict):
        return {"u": int(v.get("u") or 0), "n": int(v.get("n") or 0), "c": int(v.get("c") or 0)}
    return {"u": int(v or 0), "n": 0, "c": 0}


def _hk_offset(ts):
    import calendar
    t = time.gmtime(ts + 7200)
    y = t.tm_year
    oct_last = max(dd for dd in range(25, 32) if time.gmtime(calendar.timegm((y, 10, dd, 0, 0, 0, 0, 0, 0))).tm_wday == 3)
    apr_last = max(dd for dd in range(24, 31) if time.gmtime(calendar.timegm((y, 4, dd, 0, 0, 0, 0, 0, 0))).tm_wday == 4)
    start = calendar.timegm((y, 4, apr_last, 0, 0, 0, 0, 0, 0))
    end = calendar.timegm((y, 10, oct_last + 1, 0, 0, 0, 0, 0, 0))
    return 3 if start <= ts < end else 2


def _hk_code(minutes):
    import hashlib
    until = int(time.time()) + int(minutes) * 60
    st = time.strftime("%Y%m%d%H%M", time.gmtime(until + _hk_offset(until) * 3600))
    chk = hashlib.sha256((HK_SALT + "|" + st).encode()).hexdigest().upper()[:4]
    return "ALR-" + st + "-" + chk, until


def hacker_do(body, req):
    act = str(body.get("action") or "hk_auth")[3:]
    ip = (req.headers.get("x-forwarded-for") or req.headers.get("x-real-ip") or "?").split(",")[0].strip()[:40]
    fk = "hacker:fail:" + ip
    d = _hk_load()

    def too_many():
        r = kv(["GET", fk])
        try:
            return int(r[0].get("result") or 0) >= 12
        except Exception:
            return False

    def bump():
        kv(["INCR", fk], ["EXPIRE", fk, "900"])

    if act == "auth":
        v = str(body.get("value") or "").strip()
        if not v:
            return {"ok": False, "why": "empty"}
        if too_many():
            return {"ok": False, "why": "busy"}
        if hmac.compare_digest(_hk_hash(v).encode(), str(d["pw"]).encode()):
            return {"ok": True, "owner": True}
        raw = v.upper()
        ent = (d.get("codes") or {}).get(raw)
        if ent is not None:
            e = _hk_norm(ent)
            until, lim, used = e["u"], e["n"], e["c"]
            if until * 1000 <= int(time.time() * 1000):
                return {"ok": False, "why": "expired", "until": until * 1000}
            if lim and used >= lim:
                return {"ok": False, "why": "used", "until": until * 1000, "left": 0}
            e["c"] = used + 1
            d["codes"][raw] = e
            _hk_save(d)
            return {"ok": True, "owner": False, "until": until * 1000,
                    "left": (lim - e["c"]) if lim else None, "limit": lim or None}
        bump()
        return {"ok": False, "why": "tampered" if raw.startswith("ALR-") else "wrong"}

    pw = str(body.get("password") or "")
    if not hmac.compare_digest(_hk_hash(pw).encode(), str(d["pw"]).encode()):
        bump()
        return {"ok": False, "why": "auth"}

    if act == "issue":
        try:
            minutes = int(body.get("minutes") or 0)
        except Exception:
            minutes = 0
        if minutes <= 0 or minutes > HK_MAX_MIN:
            return {"ok": False, "why": "minutes"}
        try:
            users = int(body.get("users") or 0)
        except Exception:
            users = 0
        if users < 0 or users > 10000:
            users = 0
        code, until = _hk_code(minutes)
        now = int(time.time())
        d["codes"] = {k: v for k, v in (d.get("codes") or {}).items() if _hk_norm(v)["u"] > now - 86400}
        d["codes"][code] = {"u": until, "n": users, "c": 0}
        _hk_save(d)
        return {"ok": True, "code": code, "until": until * 1000, "minutes": minutes, "users": users}

    if act == "pass":
        nxt = str(body.get("next") or "")
        if len(nxt) < 4 or len(nxt) > 64:
            return {"ok": False, "why": "short"}
        d["pw"] = _hk_hash(nxt)
        _hk_save(d)
        return {"ok": True}

    if act == "list":
        now = int(time.time())
        rows = []
        for k, v in (d.get("codes") or {}).items():
            e = _hk_norm(v)
            if e["u"] > now:
                rows.append({"code": k, "until": e["u"] * 1000, "limit": e["n"], "used": e["c"]})
        rows.sort(key=lambda x: x["until"])
        return {"ok": True, "codes": rows}

    if act == "del":
        c = str(body.get("code") or "").strip().upper()
        if c in (d.get("codes") or {}):
            d["codes"].pop(c, None)
            _hk_save(d)
        return {"ok": True}

    return {"ok": False, "why": "unknown"}
