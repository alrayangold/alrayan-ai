import json, os, re, base64, struct, urllib.request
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


def tts_edge(text, voice="ar-EG-ShakirNeural", tries=2, rate=None, pitch=None):
    """Free Microsoft Edge neural TTS (primary: no quota, multi-voice). Returns base64 mp3."""
    import asyncio, io, time as _te, edge_tts
    last = None
    for att in range(tries):
        if att:
            _te.sleep(1.2)
        try:
            async def _run():
                buf = io.BytesIO()
                kw = {}
                if rate:
                    kw["rate"] = rate
                if pitch:
                    kw["pitch"] = pitch
                c = edge_tts.Communicate(text, voice, **kw)
                async for chunk in c.stream():
                    if chunk.get("type") == "audio":
                        buf.write(chunk["data"])
                return buf.getvalue()
            mp3 = asyncio.run(asyncio.wait_for(_run(), timeout=20))
            if len(mp3) < 2000:
                raise ValueError("edge empty")
            return base64.b64encode(mp3).decode()
        except Exception as e:
            last = e
            try:
                log_event("voice_fail", "edge:" + type(e).__name__ + " " + str(e)[:90])
            except Exception:
                pass
    raise last or Exception("edge")


def tts(text, voice, rounds=1):
    key = os.environ.get("GEMINI_API_KEY", "")
    last = None
    for _ in range(rounds):
      for model in MODELS:
        url = "https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent?key=%s" % (model, key)
        payload = {
            "contents": [{"parts": [{"text": "Say this in a warm male Egyptian Arabic voice (Cairo accent), naturally: " + text}]}],
            "generationConfig": {"responseModalities": ["AUDIO"],
                                 "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}}},
        }
        req = urllib.request.Request(url, json.dumps(payload).encode(), {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=12) as r:
                data = json.load(r)
            pcm = base64.b64decode(data["candidates"][0]["content"]["parts"][0]["inlineData"]["data"])
            if len(pcm) < 2000:
                raise ValueError("empty audio")
            hdr = b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, 24000, 48000, 2, 16) + b"data" + struct.pack("<I", len(pcm))
            return base64.b64encode(hdr + pcm).decode()
        except Exception as e:
            last = e
            try:
                log_event("voice_fail", type(e).__name__ + ": " + str(e)[:100])
            except Exception:
                pass
            import time as _t2
            _t2.sleep(1.5)
    raise last


def tts_pollinations(text):
    """Last-resort free TTS via pollinations openai-audio. Returns base64 mp3."""
    import urllib.parse
    url = "https://text.pollinations.ai/" + urllib.parse.quote("Say in Arabic, naturally: " + text[:280]) + "?model=openai-audio&voice=nova"
    key = os.environ.get("POLLINATIONS_KEY", "")
    hdr = {"Authorization": "Bearer " + key} if key else {}
    req = urllib.request.Request(url, headers=hdr)
    with urllib.request.urlopen(req, timeout=18) as r:
        mp3 = r.read()
    if len(mp3) < 2000:
        raise ValueError("polli empty")
    return base64.b64encode(mp3).decode()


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


DEFAULT_CFG = {"services": {"chat": True, "image": True, "builder": True, "voice": True},
               "limits": {"free": {"chat": 30, "image": 5, "builder": 3, "voice": 30},
                          "paid": {"chat": -1, "image": 50, "builder": 30, "voice": -1}}}
SVC_AR = {"chat": "الشات", "image": "الصور", "builder": "صانع المواقع", "voice": "الصوت"}


def gate(headers, svc):
    """Session + ban + service switch + daily plan limit. Returns (http_code, arabic_message); (0, "") means allowed."""
    import time as _t
    sess = session_user(headers)
    if not sess or not sess.get("sub") or not sess.get("u"):
        return 401, "لازم تسجّل دخول الأول"
    url, tok = os.environ.get("KV_REST_API_URL"), os.environ.get("KV_REST_API_TOKEN")

    def pipe(cmds):
        req = urllib.request.Request(url.rstrip("/") + "/pipeline", json.dumps(cmds).encode(),
                                     {"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=3) as r:
            return json.load(r)
    sub = sess["sub"]
    day = _t.strftime("%Y-%m-%d", _t.gmtime(_t.time() + 7200))
    key = "use:%s:%s:%s" % (sub, svc, day)
    try:
        r = pipe([["GET", "uflag:" + sub], ["GET", "cfg"], ["EXISTS", "user:" + sess["u"]], ["INCR", key],
                  ["EXPIRE", key, "172800", "NX"], ["INCR", "usetot:%s:%s" % (sub, svc)]])
        flags = json.loads(r[0].get("result") or "{}")
        cfg = json.loads(r[1].get("result") or "{}")
        exists, used = int(r[2].get("result") or 0), int(r[3].get("result") or 0)
        services = {**DEFAULT_CFG["services"], **(cfg.get("services") or {})}
        plan = "paid" if flags.get("plan") == "paid" and (not flags.get("until") or float(flags["until"]) > _t.time()) else "free"
        limit = int(({**DEFAULT_CFG["limits"][plan], **((cfg.get("limits") or {}).get(plan) or {})}).get(svc, 0))
        try:
            _ol = (flags.get("limits") or {}).get(svc)
            if _ol is not None:
                limit = max(-1, int(_ol))
        except Exception:
            pass
        back = lambda: pipe([["DECR", key], ["DECR", "usetot:%s:%s" % (sub, svc)]])
        if not exists:
            pipe([["DEL", key, "usetot:%s:%s" % (sub, svc)]])
            return 401, "الحساب مش موجود، سجّل دخول تاني"
        if flags.get("banned"):
            back()
            return 403, "حسابك موقوف. تواصل مع صاحب الموقع."
        if not services.get(svc, True):
            back()
            return 503, "خدمة %s متوقفة مؤقتًا. جرّب بعدين." % SVC_AR.get(svc, svc)
        if limit >= 0 and used > limit:
            back()
            return 429, "وصلت الحد اليومي لخدمة %s (%d في اليوم%s). جرّب بكرة%s." % (
                SVC_AR.get(svc, svc), limit, " في الباقة المجانية" if plan == "free" else "",
                " أو اطلب الترقية للباقة المدفوعة" if plan == "free" else "")
        return 0, ""
    except Exception:
        return 503, "الخدمة مش متاحة دلوقتي، جرّب تاني"


class handler(BaseHTTPRequestHandler):
    def _send(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_POST(self):
        _c, _m = gate(self.headers, "voice")
        if _c:
            return self._send({"error": _m, "login": _c == 401}, _c)
        try:
            n = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(n))
            text = str(body.get("text", "")).strip()[:900]
            voice = str(body.get("voice", "") or "")[:40]
            if not re.match(r"^[a-zA-Z0-9-]{5,40}$", voice or "x"):
                voice = ""
            rate = str(body.get("rate", "") or "")[:8]
            if not re.match(r"^[+-]\d{1,2}%$", rate or "x"):
                rate = None
            pitch = str(body.get("pitch", "") or "")[:9]
            if not re.match(r"^[+-]\d{1,3}Hz$", pitch or "x"):
                pitch = None
            if not text:
                return self._send({"error": "no text"}, 400)
            w, mime, eng = None, "audio/mpeg", ""
            try:
                w = tts_edge(text, voice or "ar-EG-ShakirNeural", rate=rate, pitch=pitch)
                eng = "edge"
            except Exception:
                try:
                    if voice and voice != "ar-EG-ShakirNeural":
                        w = tts_edge(text, "ar-EG-ShakirNeural", tries=1, rate=rate, pitch=pitch)
                        eng = "edge2"
                except Exception:
                    pass
            if not w:
                try:
                    w = tts(text, "Charon")
                    mime, eng = "audio/wav", "gemini"
                except Exception:
                    pass
            if not w:
                try:
                    w = tts_pollinations(text)
                    eng = "pollinations"
                except Exception:
                    pass
            if not w:
                raise ValueError("all tts engines failed")
            log_event("voice")
            self._send({"wav": w, "mime": mime, "engine": eng})
        except Exception as _e:
            _w = (type(_e).__name__ + " " + str(_e))[:140].replace("\n", " ")
            self._send({"error": "voice unavailable", "why": _w}, 502)
