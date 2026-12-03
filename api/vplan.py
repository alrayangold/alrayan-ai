import json, os, re, urllib.request, urllib.error, urllib.parse
from http.server import BaseHTTPRequestHandler

SYSTEM_BASE = ("You write narrated explainer videos. Given a topic (usually Arabic), output ONLY JSON: "
          '{"title":"short title","tone":"one of: calm, excited, funny, dramatic",'
          '"characters":[{"name":"short recurring character name","g":"m or f","look":"complete English visual description: age, skin, hair, face, outfit and its colors"}],'
          '"scenes":[{"narration":"2-4 sentences in genuine colloquial Egyptian Arabic exactly as spoken in Cairo streets, slang allowed and encouraged, strictly no Modern Standard Arabic (فصحى) words or structures, around 320 characters, max 340 characters, plain text, no emojis",'
          '"image":"vivid English image prompt for this scene, no text in the image",'
          '"lines":[{"who":"narrator or short character name","g":"m or f","say":"this speaker exact words in genuine colloquial Egyptian Arabic exactly as spoken in Cairo streets, slang allowed and encouraged, strictly no Modern Standard Arabic (فصحى) words or structures, 1-2 sentences, plain text"}]}]}. '
          "Pick the tone that fits the topic. Define 1 to 3 recurring characters that fit the story (skip characters entirely for abstract topics with no people). "
          "In EVERY scene image prompt where a character appears, repeat that character's full look text word-for-word so the character looks identical in every scene. "
          "Include \"lines\" ONLY when the scene is a dialogue between two or more characters: "
          "split the narration into spoken lines in order (a line's words must be part of the narration), give each character a consistent name across scenes, "
          "and set g from the character (female for أم, ست, بنت, female names; male otherwise). Omit \"lines\" for plain narration scenes. "
          "Use exactly the requested number of scenes, a clear story from hook to ending, and keep the facts honest and simple.")
STYLE_SYS = {
    "cartoon": " Art direction for every image prompt: vibrant flat vector cartoon illustration, bold clean outlines, rich saturated colors with deep blue and gold accents, Egyptian atmosphere (streets, markets, pyramids, Nile) when it fits the topic, soft cel shading, no text or words in the image.",
    "realistic": " Art direction for every image prompt: cinematic realistic photograph, rich natural detail, warm cinematic lighting, shallow depth of field, no text or words in the image.",
    "tiktok": " IMPORTANT TikTok short-form format: IGNORE the '2-4 sentences, around 320 characters' narration rule above. Each scene's narration is 1-2 very short punchy sentences in genuine colloquial Egyptian Arabic exactly as spoken in Cairo streets, slang allowed and encouraged, strictly no Modern Standard Arabic (فصحى) words or structures, 25 to 55 characters, max 70 characters. Scene 1 is a strong hook that grabs attention in the first second. Fast pacing, energetic excited tone, simple bold language, and the last scene ends with a quick punchline or call to action. Use a single narrator voice; omit lines (no dialogue) unless the topic really needs it. Art direction for every image prompt: vertical phone-shot cinematic realistic look, bold vibrant colors, high contrast, dramatic lighting, no text or words in the image.",
}
STYLE_IMG = {
    "cartoon": ", vibrant flat vector cartoon illustration, bold clean outlines, rich saturated colors, deep blue and gold palette, Egyptian vibe, soft cel shading, no text, vertical 9:16",
    "realistic": ", cinematic realistic photo, warm cinematic light, rich detail, no text, vertical 9:16",
    "tiktok": ", vertical phone-shot cinematic realistic look, bold vibrant colors, high contrast, dramatic lighting, no text, vertical 9:16",
}


def gpost(payload, tmax=20, total=55):
    """Gemini call with retry on overload (429/5xx) and a fallback model."""
    import time as _t
    key = os.environ.get("GEMINI_API_KEY", "")
    m0 = os.environ.get("MODEL", "gemini-3.1-flash-lite")
    t0, last = _t.time(), None
    fails = []
    for m in (m0, m0, "gemini-3.5-flash-lite", "gemini-3.8-flash"):
        left = total - (_t.time() - t0)
        if left < 4:
            break
        url = "https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent?key=%s" % (m, key)
        try:
            req = urllib.request.Request(url, json.dumps(payload).encode(), {"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=min(tmax, left - 1)) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            last = e
            try:
                body_ = e.read().decode()[:160]
            except Exception:
                body_ = ""
            fails.append("%s:%s" % (m, e.code))
            if e.code == 404:
                last = urllib.error.HTTPError(e.url, 404, "%s not found: %s" % (m, body_), e.headers, None)
                continue
            if e.code not in (429, 500, 502, 503, 504):
                raise
            _t.sleep(0.7)
        except Exception as e:
            last = e
            fails.append("%s:err" % m)
    if last is not None and getattr(last, "code", None) in (404, 429) and fails:
        last = urllib.error.HTTPError(getattr(last, "url", ""), last.code, " | ".join(fails)[:140], getattr(last, "headers", None), None)
    raise last or Exception("gemini")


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

    def _clip(self, body):
        if not session_user(self.headers):
            return self._send({"error": "لازم تسجّل دخول الأول", "login": True}, 401)
        key = os.environ.get("PIXABAY_API_KEY", "")
        q = str(body.get("q", "")).strip()[:200]
        if not key or not q:
            return self._send({"clips": []})
        try:
            url = ("https://pixabay.com/api/videos/?key=" + key + "&safesearch=true&per_page=5&q=" +
                   urllib.parse.quote(q))
            req = urllib.request.Request(url, None, {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36",
                "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=9) as r:
                data = json.load(r)
            out = []
            for h in (data.get("hits") or [])[:5]:
                vids = h.get("videos") or {}
                pick = vids.get("medium") or vids.get("small") or vids.get("tiny") or vids.get("large") or {}
                u = pick.get("url")
                if u:
                    out.append({"url": u, "w": int(pick.get("width") or 0), "h": int(pick.get("height") or 0),
                                "dur": float(h.get("duration") or 0)})
            res = {"clips": out}
            if not out:
                res["err"] = "no-hits"
            self._send(res)
        except urllib.error.HTTPError as e:
            self._send({"clips": [], "err": "http-%s" % e.code})
        except Exception as e:
            self._send({"clips": [], "err": str(type(e).__name__)[:40]})

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(n) or b"{}")
        except Exception:
            return self._send({"error": "طلب مش مفهوم"}, 400)
        if str(body.get("action", "")) == "clip":
            return self._clip(body)
        _c, _m = gate(self.headers, "builder")
        if _c:
            return self._send({"error": _m, "login": _c == 401}, _c)
        if not os.environ.get("GEMINI_API_KEY"):
            return self._send({"error": "مفتاح GEMINI_API_KEY مش متظبط على السيرفر"}, 500)
        try:
            topic = str(body.get("topic", "")).strip()[:600]
            if not topic:
                return self._send({"error": "اكتب موضوع الفيديو"}, 400)
            _stl = str(body.get("style", "cartoon")).lower()
            style = "tiktok" if _stl.startswith("tik") else ("cartoon" if _stl.startswith("cart") else "realistic")
            scenes = max(2, min(6 if style == "tiktok" else 5, int(body.get("scenes", 4))))
            payload = {"system_instruction": {"parts": [{"text": SYSTEM_BASE + STYLE_SYS[style]}]},
                       "contents": [{"role": "user", "parts": [{"text": "Topic: %s\nNumber of scenes: %d" % (topic, scenes)}]}],
                       "generationConfig": {"responseMimeType": "application/json", "maxOutputTokens": 4000}}
            data = gpost(payload, 25, 55)
            txt = data["candidates"][0]["content"]["parts"][0]["text"].strip()
            txt = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", txt)
            plan = json.loads(txt)
            out = []
            for s in plan.get("scenes", [])[:scenes]:
                if not (s.get("narration") and s.get("image")):
                    continue
                sfx = STYLE_IMG[style]
                sc = {"narration": str(s.get("narration", ""))[:340], "image": (str(s.get("image", ""))[:600] + sfx)}
                lines2 = []
                for ln in (s.get("lines") or [])[:8]:
                    say_ = str(ln.get("say", "")).strip()[:220]
                    if say_:
                        lines2.append({"who": (str(ln.get("who", "narrator"))[:24] or "narrator"),
                                       "g": "f" if str(ln.get("g", "")).lower().startswith("f") else "m",
                                       "say": say_})
                if len(lines2) > 1:
                    sc["lines"] = lines2
                out.append(sc)
            if len(out) < 2:
                return self._send({"error": "معرفتش أجهز السيناريو، جرّب موضوع تاني"}, 502)
            tone = str(plan.get("tone", "calm"))[:12]
            if tone not in ("calm", "excited", "funny", "dramatic"):
                tone = "calm"
            chars = []
            for c in (plan.get("characters") or [])[:4]:
                nm = str(c.get("name", "")).strip()[:24]
                if nm:
                    chars.append({"name": nm, "g": "f" if str(c.get("g", "")).lower().startswith("f") else "m",
                                  "look": str(c.get("look", ""))[:220]})
            self._send({"title": str(plan.get("title", ""))[:80], "tone": tone, "characters": chars, "scenes": out})
        except urllib.error.HTTPError as e:
            msg = str(e.reason)[:120] if e.code == 404 else str(e.code)
            self._send({"error": "خطأ من خدمة الذكاء الاصطناعي (%s)" % msg}, 502)
        except Exception:
            self._send({"error": "حصل خطأ، جرّب تاني"}, 500)
