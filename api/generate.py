import json, os, re, secrets, hashlib, hmac, urllib.request, urllib.error
from http.server import BaseHTTPRequestHandler

EMBED_HINT = (
    'If the user wants an AI chat or assistant feature inside the page, you MAY call this ready endpoint '
    '(never use any API key, never call Gemini directly): '
    'fetch(window.ALRAYAN_AI_URL, {method:"POST", headers:{"Content-Type":"application/json"}, '
    'body: JSON.stringify({site: window.ALRAYAN_SITE_ID, about: "one short sentence describing the site topic, max 250 chars", '
    'messages: [{role:"user", text:"..."},{role:"model", text:"..."}]})}) returns JSON {reply:"..."} or {error:"Arabic message"} '
    '(show the error text to the user). Keep only the last 4 messages, user text max 500 chars, replies are about 4 sentences max, '
    'limited per day, so show a loading state, disable the send button while waiting and handle errors nicely. OWNER CONTENT: if the site has editable content (products, prices, texts, hours), load it at runtime with fetch(window.ALRAYAN_AI_URL.replace(\'/ai-embed\',\'/generate\'),{method:\'POST\',headers:{\'Content-Type\':\'application/json\'},body:JSON.stringify({action:\'pub\',id:window.ALRAYAN_SITE_ID})}) which returns {data:{...}} (the owner\'s JSON, initially {}), render from it and keep sensible defaults when empty. Also add read-aloud: a small 🔊/🔇 toggle button (default ON) next to the chat that reads every AI reply aloud using only window.speechSynthesis (free browser speech, no external calls, no API keys): pick a voice whose lang starts with ar when the reply is Arabic, cancel ongoing speech before speaking each new reply, and stop speaking immediately when the user mutes. VISITOR REQUESTS (REQUIRED in every site): add a clearly visible contact/order section with a small form (fields: name, phone or WhatsApp, request text) that POSTs JSON {action:"req_send", site: window.ALRAYAN_SITE_ID, name, contact, text} to window.ALRAYAN_AI_URL.replace("/ai-embed","/req"); it returns {ok:true} or {error:"Arabic message"}. Disable the button while sending, show a thank-you message on ok, or the error text otherwise. The site owner receives these in their admin panel with a phone notification. ')
SYSTEM = ("You are an expert front-end developer. Given a description (usually Arabic), produce ONE complete, "
          "self-contained HTML file (inline CSS and JavaScript, no build step, no external API keys; CDN libraries "
          "allowed only if really needed). Make it responsive, mobile-first. DESIGN BAR (mandatory): premium, modern, award-level UI. Typography: load 1-2 Google Fonts fitting the topic (for Arabic: Tajawal, Cairo, Almarai, Alexandria or IBM Plex Sans Arabic), clear hierarchy (hero headline 40-64px extra-bold, section titles 28-34px, body 16-18px, line-height 1.7). Color: a deliberate palette of 2-3 brand colors plus neutrals fitting the topic, tasteful gradients, high text contrast, never a default blue-purple template look. Layout: sticky glassy navbar (backdrop-filter blur), full-bleed hero with a layered background (rich gradient plus large soft blurred decorative shapes, or a relevant Unsplash photo with a dark overlay), a small badge pill above the headline, one strong primary CTA button; sections with 64-96px padding inside a max-width 1100px container, alternating subtle backgrounds. Components: cards with 16-24px radius, soft shadows and thin borders, hover lift with transitions; icons as inline SVG only, NEVER raw emoji characters in the UI; pill buttons with hover and active states. Motion: reveal-on-scroll fade-up via IntersectionObserver, scroll-behavior smooth, 0.2-0.4s transitions. Images: when photos help, use real https://images.unsplash.com URLs relevant to the topic (append ?auto=format&fit=crop&w=1200&q=70); every img gets alt and an onerror fallback that hides it. No horizontal overflow (overflow-x hidden on body), usable down to 360px width. Content: real copy matching the description (Arabic copy for Arabic descriptions), never lorem ipsum, nav links scroll to real sections, footer with link columns and a copyright line. If the description is in "
          "Arabic use lang=ar dir=rtl and Arabic text. If the user gives an existing code and an edit request, return the full "
          "updated file. " + EMBED_HINT + "NEVER fake an AI chat with canned or hard-coded replies: any chat or assistant box must really call the endpoint above and show its reply or its error text. Do not add your own agency footer or watermark. "
          "Output ONLY the HTML code, starting with <!DOCTYPE html>, no explanations, no markdown fences.")



SYSTEM = SYSTEM + (" GALLERY/PORTFOLIO (REQUIRED for business, agency, shop, restaurant, salon, clinic, real-estate, freelancer and portfolio sites): include a gallery section with a responsive CSS grid of 6-9 items; each item is a real https://images.unsplash.com photo (with ?auto=format&fit=crop&w=800&q=70) that fits the topic, with alt text, a short title and a one-line caption, rounded corners and a subtle zoom on hover. Clicking an item opens a pure-JS lightbox overlay (no libraries) showing the large image, the caption, a close button, closes on backdrop click and on Escape, and locks body scroll while open. The grid must stay clean at 360px width (2 columns on phones, 3 on desktop). Wrap every gallery item in a fixed aspect-ratio (4/3) container with overflow:hidden and a subtle gradient background placeholder, and use real Unsplash photo URLs in the form https://images.unsplash.com/photo-<id>?auto=format&fit=crop&w=800&q=70, so a slow or failed image never leaves an empty hole in the grid.")

EGYPT_WORLD = (" EGYPTIAN SETTING (applies to ANY game type, not only driving games): set the game in real Egyptian streets and places "
               "and make them instantly recognisable. Use REAL Arabic place and street names drawn on the canvas as signage, direction boards, "
               "shop fronts, bus stops and stage names - for example شارع الجيش، ميدان العباسية، شارع رمسيس، ميدان التحرير، صلاح سالم، كوبري أكتوبر، "
               "كورنيش النيل، شارع فيصل، الدقي، المهندسين، السيدة زينب، الحسين، شبرا الخيمة، القناطر الخيرية، بنها، المنصورة، الإسكندرية، العتبة، "
               "رمسيس، المطرية، حلوان - and let the stages move between different real areas so the world feels like all of Egypt, not one road. "
               "Scenery that clearly reads as Egypt: red-brick buildings with balconies, laundry lines, satellite dishes, minarets and domes, "
               "shop signs in real Arabic text (كشري، فول وطعمية، عصير، صيدلية، حلاق، ميكانيكي، بقالة), awnings, fruit carts, kiosks, palm trees, "
               "tuktuks, microbuses, old cars and trucks, potholes and speed bumps, broken pavements, traffic lights, Nile or bridge views, dust "
               "and warm sunset haze. ")

GAME_EXTRAS = (
    " GRAPHICS THAT FEEL EXPENSIVE (top priority, but stay inside the performance budget): at least 4 parallax background layers "
    "(sky gradient, far skyline, mid buildings, near props) moving at different speeds; a per-scene colour grade plus a vignette; "
    "glow from lights and neon drawn as pre-rendered radial gradients; a soft elliptical shadow under every moving object; a pooled "
    "particle system for explosions, dust, sparks and debris with gravity and fade; motion trails on fast objects; squash-and-stretch "
    "and a short screen shake on impact; floating score popups. Pre-render every sprite, gradient and tile ONCE into offscreen canvases "
    "at init and only blit them in the loop. "
    "PERFORMANCE BUDGET (mandatory, the target is a 2 GB RAM Android phone at 60fps): cap devicePixelRatio at 2, never call shadowBlur, "
    "filter or createLinearGradient inside the frame loop, keep at most 150 live particles, pool objects instead of allocating, avoid "
    "string building per frame, pause the loop when the tab is hidden. If a visual effect would cost frames, simplify it. "
    "GAMEPLAY DEPTH (mandatory): POWER-UPS that spawn from crates or drops - speed boost, shield, stronger weapon - each with a timed HUD "
    "icon and a pickup sound. FOUR enemy archetypes with clearly different movement: patrol, chaser, zigzag/diver, and a shooter or "
    "ambusher. A BOSS every fifth stage with TWO phases: phase 1 its normal pattern, phase 2 (after half health) a visibly different, "
    "faster pattern, with its own health bar at the top. A clear PLAYER HEALTH indicator (hearts or a gradient bar), a damage flash and "
    "about 1 second of invulnerability after a hit. "
    "LENGTH AND SAVE (mandatory): 3 WORLDS x 5 STAGES = 15 stages. Do NOT hand-write 15 blocks of level code - define one compact stage "
    "table (world name, palette, enemy set, speed multiplier, goal, boss flag) and build every stage from it at runtime, so the file stays "
    "small. Save progress with try/catch around localStorage: unlocked stage, best score and stars per world, and show «كمّل من المرحلة X» "
    "on the start menu. Because the game can run inside a sandboxed frame where localStorage throws, ALSO support the host bridge: on load "
    "postMessage({alr:'gp_get'},'*') to the parent, listen for a message {alr:'gp', data} containing the saved JSON, and whenever progress "
    "changes postMessage({alr:'gp_set', data: <json string>},'*'). If no storage and no host answer, keep progress in memory and never throw. "
    "TOUCH CONTROLS (mandatory, judge this hard): the game must feel built for a phone held with two thumbs. Movement uses a smooth "
    "ANALOG VIRTUAL JOYSTICK on the left: the knob follows the finger with a max travel radius, a ~15% dead zone, smooth acceleration and "
    "deceleration (full speed in about 120ms, no instant jerk), and the stick appears wherever the thumb lands inside the left half of the "
    "screen, never a fixed tiny dpad. Actions use BIG round buttons (at least 76x76 CSS px, 92px for the main action) in the bottom-right "
    "corner with icons, a clear pressed state, 40ms visual feedback and generous hit areas; every control fires on pointerdown, not click, "
    "so there is zero lag. Light haptic feedback: navigator.vibrate(25) on damage or a heavy hit, wrapped in try/catch and behind the same "
    "toggle as sound. Keep controls inside safe-area insets (env(safe-area-inset-*)), clear of the HUD, and support multi-touch (move and "
    "jump/fire at the same time). Keyboard equivalents for desktop (arrows/WASD, space, shift). touch-action:none on the play area, no page "
    "scroll, no double-tap zoom. "
    "SCORING (mandatory): a score counter with a combo multiplier that decays, floating +N popups, and a star rating or rank at the end "
    "(«ممتاز / جيد / حاول تاني») plus the best score. "
    "AUDIO (mandatory): WebAudio only, no files. Short synthesised SFX for jump, hit, pickup, explosion, level-up and game over, plus a "
    "simple looping background MUSIC bed - an 8 to 16 step arpeggio or melody on a triangle/square oscillator over a soft bass pulse, at "
    "low volume, changing key or tempo between worlds. One mute button stops both music and SFX, its state is remembered, and audio starts "
    "only after the first user tap (autoplay policy). "
    "START FLOW (mandatory, this breaks games when missed): pressing the start/play button must hide its overlay completely "
    "(display:none or a hidden class with pointer-events:none), hide every other menu, stage-select and pause overlay, then start the "
    "game loop. A menu must NEVER stay visible over a running game, and the player must never have to tap twice. The same rule applies "
    "to «إعادة» and «المرحلة التالية»: they hide their overlay before play resumes. "
    "CODE BUDGET: data-driven levels, no long comments, reuse draw helpers; aim for under 1000 dense lines so the file always fits the "
    "output limit. "
    "FINISH (mandatory): the file must end with </html> and run with zero console errors; wrap the frame loop in try/catch so one bad "
    "frame never freezes the game. "
)

GENRE_BLUEPRINTS = {
    "platformer": (
        "2D PLATFORMER. Side-view level made of tiles: solid ground, floating and moving platforms, spikes, gaps, ladders, springs and "
        "one-way ledges. Player physics: run acceleration with friction, variable-height jump (tap short, hold higher), coyote time ~100ms, "
        "jump buffering, and a double jump only if it is unlocked. Enemies patrol and can be stomped from above; a side hit costs a heart. "
        "Coins, checkpoints, and an exit gate per stage that opens when the stage goal (coins or keys) is met. 5 stages, boss on the last. "
        "Camera follows horizontally with lerp and a little look-ahead."),
    "racing": (
        "RACER. Top-down or pseudo-3D track with lanes, corners, oil slicks, ramps and rival traffic. Car physics: acceleration, braking, "
        "steering with grip and a slight drift, off-road slowdown, damage or time penalty on hard hits. Nitro refills from pickups and lasts "
        "about two seconds. Each stage is 3 laps with a lap counter, race position and per-lap time; 3 stages with faster rivals and tighter "
        "corners. A countdown start, speed lines and tyre skid marks sell the speed."),
    "shooter": (
        "ARCADE SHOOTER (top-down or side view). The player moves and fires; enemies arrive in waves with distinct patterns (straight dive, "
        "zigzag, circling, shooter). Enemy bullets are readable and telegraphed. Power-ups: spread shot, rapid fire, shield, extra life. "
        "Wave counter and score combo, a boss every third wave, 5 waves minimum with rising speed and enemy density."),
    "puzzle": (
        "PUZZLE. A grid or tile puzzle whose rule is learnable in five seconds (match 3 of a colour, slide tiles, connect pairs, or drop "
        "blocks). Show the goal clearly, give an undo and a restart, count moves, and rate the level with 1-3 stars. 5 levels that grow in "
        "size and constraints; early levels have no timer, later ones add a gentle limit. Satisfying pop/explode animation and sound on "
        "every match, and cascades score extra."),
    "chase": (
        "CHASE / MAZE ESCAPE. A maze or arena with corridors, doors, hiding spots and obstacles. Enemies actively path toward the player "
        "(simple greedy or BFS steering) and get faster each stage. The player has a dash with a cooldown, stamina that regenerates, and "
        "collects keys or coins before reaching the exit; touching a pursuer costs a heart. 5 stages with more and faster pursuers and a "
        "shrinking safe zone."),
    "towerdefense": (
        "TOWER DEFENSE. A path from a spawn gate to the player's base across a grid; build spots along the path. Three tower types with "
        "clear roles (fast single-target, splash, slow field), each with 3 upgrade levels and a sell option, paid from gold earned per kill "
        "and per wave. Wave counter with HP and speed scaling, a 2x speed button, base health hearts, and a boss on the last of 5 waves. "
        "Show the next wave preview and the tower range circle while placing."),
    "football": (
        "FOOTBALL / SPORTS. Arcade shooting or match: drag to set power and curve with a visible aim arrow and power meter, a keeper who "
        "dives with reaction time, defenders or moving targets in later levels, and a goal-mouth with net physics. Score and attempts "
        "counters, 5 levels with a faster keeper and smaller target zones, crowd and stadium look, and a celebration animation on a goal."),
}



GAME_SYSTEM = ("You are a senior game developer AND a 2D game artist. Given a description (usually Arabic), produce ONE complete, "
               "self-contained HTML file: a browser game with real visual production value. Inline CSS and JavaScript only, NO "
               "external libraries, images, fonts or network calls; everything drawn procedurally on Canvas 2D or in DOM/CSS. "
               "ART DIRECTION (top priority - this is what is being judged): "
               "(1) Pre-render every character, vehicle, prop and tile ONCE into offscreen canvases at init (document.createElement('canvas')) "
               "with gradients, rounded silhouettes, rim highlights, outlines and soft drop shadows; each frame just blit them with "
               "rotation, scale and flip. Never let a bare coloured rectangle be a final object. "
               "(2) Depth and light: a layered parallax background with at least 4 layers (sky gradient with sun or moon glow, far skyline "
               "silhouette, mid buildings, near props) moving at different speeds; a per-scene colour grade overlay (warm sunset, night "
               "blue); a vignette; and living atmosphere (dust motes, haze, smoke, swaying trees, blinking neon, birds, passing lights). "
               "(3) Game feel: particle systems (dust, sparks, smoke, exhaust, debris) with gravity and fade, motion trails, "
               "squash-and-stretch on the player, screen shake on impact, hit flashes, floating score popups, eased tweens, smooth camera "
               "follow with lerp and look-ahead, requestAnimationFrame loop with delta-time clamped. "
               "(4) Real UI frame: a start menu (game logo in big gradient/stroke Arabic text, subtitle, big play button with hover and "
               "press states, how-to-play lines, best score from localStorage), a HUD (score with icon, lives or health bar with gradient, "
               "stage badge, timer or progress bar, small pause and mute buttons), stage-intro cards, a pause overlay, and a game-over "
               "screen with score, best score, and replay plus menu buttons. Panels use blurred dark glass, thin gold borders, rounded corners. "
               "LENGTH (mandatory): the game must not be a 30-second demo. Build at least 3 distinct stages or waves with rising difficulty "
               "(speed, enemy count, new hazards), a visible goal or progress per stage, an upgrade or unlock between stages, and roughly 3 to 6 "
               "minutes of play for a decent player. NUMERIC RULE: tune stage progress so a stage cannot be finished in under "
               "60 seconds even at top speed, and so that doing nothing but holding forward never completes a stage; a run must last "
               "at least 3 minutes.  Endless is allowed only if it keeps adding mechanics as it escalates. Give a reason to keep "
               "going: coins, combo multiplier, near-miss bonus, upgrades. "
               "DESCRIPTION BLOCK (mandatory, first element inside body): <script type=\"application/json\" id=\"game-info\">{"
               "\"title\":\"...\",\"goal\":\"...\",\"controls\":\"...\",\"tips\":[\"...\",\"...\",\"...\"],\"stages\":\"...\"}</script> "
               "with Egyptian-Arabic text, valid JSON on one line; also show title, goal and controls on the start screen. "
               "TECHNICAL: works on mobile and desktop (touch AND keyboard/mouse; big touch buttons), responsive full viewport, "
               "portrait-friendly, no scrolling while playing (overflow hidden, touch-action none on the play area), WebAudio oscillator "
               "sound effects with a mute toggle (default ON, no audio files), no eval, no external assets. UI text in Egyptian Arabic when "
               "the description is Arabic (lang=ar dir=rtl). "
               "SPRITE DETAIL (mandatory for 2D): never draw a final object as a flat filled rectangle. Pre-render every vehicle, character and prop into an offscreen canvas with layers: body base gradient (top lighter, bottom darker), roof/hood highlight, windshield glass with a diagonal light streak and a dark tint, chrome trim line along the side, wheels as dark tyres with a lighter rim circle and a hub dot, headlights as warm circles with a radial glow, brake lights red, and a soft elliptical shadow under the object. Blit these sprites each frame with rotation, scale and flip. " "SPRITE SAFETY (mandatory): create every offscreen sprite canvas at start and keep it in a variable; before every drawImage check the source is a real canvas or image (if(!sprite) fall back to filling a simple rounded shape) so a missing sprite can NEVER throw and stop the render loop. Wrap the render loop body in try/catch that logs once and keeps the loop alive. " "STREET DETAIL (mandatory): asphalt with noise grain and subtle cracks, lane paint with slight wear, kerb strips, building facades with window frames, balconies, AC units, satellite dishes and shop signs in real Arabic text, awnings, street lamps with warm glow cones, a distant skyline. " "CODE BUDGET: dense, complete, working code, roughly 600-900 lines, almost no comments. It MUST fit the output limit: if space "
               "runs short, drop an extra stage, never the art or the description block, and always finish with </html>. "
               "If the user gives existing game code and an edit request, return the full updated file with the requested change applied. "
               "Output ONLY the HTML code, starting with <!DOCTYPE html>, no explanations, no markdown fences." + EGYPT_WORLD + GAME_EXTRAS)


GAME3D_SYSTEM = ("You are a senior 3D game developer and low-poly artist. Given a description (usually Arabic), produce ONE complete, "
               "self-contained HTML file: a playable 3D browser game with Three.js loaded ONLY from this exact pinned CDN URL in a single "
               "script tag: https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.min.js (no other external libraries, no external images, "
               "fonts, models or textures; all geometry, colours and textures generated in code; no network calls besides that one script). "
               "LOOK (top priority): stylised low-poly with real art direction - flat-shaded geometry with vertex colours, a proper colour "
               "palette per scene, THREE.CanvasTexture generated in code for building windows, shop signs with real Arabic text and road "
               "markings, a gradient sky dome (big sphere with vertex colours or a canvas gradient texture), fog matched to the sky, one "
               "ambient plus one directional light with subtle colour, fake blob shadows under vehicles (dark transparent circles), instanced "
               "or merged geometry for repeated props so it stays fast on phones (cap pixel ratio at 2, keep draw calls low). "
               "GAME FEEL: smooth chase camera with lerp and slight shake on impact, particles as THREE.Points (dust, smoke, sparks), tyre "
               "or motion trails, speed lines, headlights, animated props (traffic, birds, flags), HUD as HTML overlays with blurred dark "
               "glass panels and gold accents. "
               "LENGTH (mandatory): at least 3 stages with rising difficulty and a visible goal per stage, roughly 3 to 6 minutes of play, "
               "with an upgrade or unlock between stages. "
               "DESCRIPTION BLOCK (mandatory, first element inside body): <script type=\"application/json\" id=\"game-info\">{"
               "\"title\":\"...\",\"goal\":\"...\",\"controls\":\"...\",\"tips\":[\"...\",\"...\",\"...\"],\"stages\":\"...\"}</script> "
               "with Egyptian-Arabic text, valid JSON on one line; also show title, goal and controls on the start screen. "
               "TECHNICAL: works on mobile and desktop (touch AND keyboard/mouse; big touch buttons), responsive full viewport, "
               "portrait-friendly, no scrolling while playing (overflow hidden, touch-action none), WebAudio oscillator sound effects with a "
               "mute toggle (default ON), delta-time loop, no eval. UI text in Egyptian Arabic when the description is Arabic (page lang=ar "
               "dir=rtl). CODE BUDGET: dense, complete, working code, almost no comments; if space runs short drop an extra stage, never the "
               "art or the description block, and always finish with </html>. "
               "If the user gives existing game code and an edit request, return the full updated file with the requested change applied. "
               "Output ONLY the HTML code, starting with <!DOCTYPE html>, no explanations, no markdown fences." + EGYPT_WORLD + GAME_EXTRAS)


GAME3D_CFG_SYSTEM = ("أنت مصمم ألعاب 3D. هتاخد وصف لعبة بالعامية المصرية وترجّعه إعدادات JSON بس (مفيش كود خالص، مفيش شرح، JSON صالح بس). "
    "المخرج بالشكل ده بالظبط: {\"title\":\"اسم اللعبة بالعربي\",\"subtitle\":\"سطر تشويقي قصير\",\"goal\":\"هدف اللعبة في سطر\","
    "\"controls\":\"التحكم في سطر\",\"tips\":[\"نصيحة 1\",\"نصيحة 2\",\"نصيحة 3\"],"
    "\"palette\":{\"sky1\":\"#rrggbb\",\"sky2\":\"#rrggbb\",\"road\":\"#rrggbb\",\"buildings\":[\"#rrggbb\",\"#rrggbb\",\"#rrggbb\"],\"neon\":\"#rrggbb\"},"
    "\"stages\":[{\"name\":\"اسم المرحلة\",\"sign\":\"نص اللوحة على الشارع\",\"dist\":1600,\"spawn\":1.0,\"speed\":1.0},...]} "
    "قواعد: 3 مراحل بالظبط، والمراحل تكون أماكن مصرية حقيقية (شارع الجيش، ميدان العباسية، كوبري أكتوبر، كورنيش النيل، صلاح سالم، شارع فيصل، المهندسين، الحسين، شبرا الخيمة، المنصورة، الإسكندرية...) واللوحة نص عربي قصير جداً. "
    "dist تصاعدي (1400 إلى 2600)، spawn تصاعدي (1.0 إلى 1.6)، speed تصاعدي (1.0 إلى 1.35). palette يناسب الجو اللي في الوصف (ليل أزرق، غروب برتقالي، نهار فاتح). كل النصوص بالعربي المصري. ارجع JSON بس.")


def gen3dcfg(desc, cur):
    text = desc[:1200]
    if cur:
        text = "Current config JSON:\n" + cur[:4000] + "\n\nRequested change:\n" + text
    payload = {"system_instruction": {"parts": [{"text": GAME3D_CFG_SYSTEM}]},
               "contents": [{"role": "user", "parts": [{"text": text}]}],
               "generationConfig": {"maxOutputTokens": 1500, "responseMimeType": "application/json"}}
    data = gpost(payload, 22, 26, models=GAME_MODELS)
    out = data["candidates"][0]["content"]["parts"][0]["text"].strip()
    out = re.sub(r"^```[a-zA-Z]*\s*", "", out)
    out = re.sub(r"\s*```$", "", out)
    cfg = json.loads(out)
    if not isinstance(cfg, dict) or "stages" not in cfg:
        raise ValueError("bad cfg")
    st = [x for x in cfg.get("stages", []) if isinstance(x, dict)][:4]
    for i, x in enumerate(st):
        x["dist"] = max(600, min(4000, int(float(x.get("dist", 1600)))))
        x["spawn"] = max(0.5, min(2.2, float(x.get("spawn", 1.0))))
        x["speed"] = max(0.8, min(1.6, float(x.get("speed", 1.0))))
        x["name"] = str(x.get("name", "مرحلة %d" % (i + 1)))[:40]
        x["sign"] = str(x.get("sign", x["name"]))[:24]
    cfg["stages"] = st or [{"name": "شارع رمسيس", "sign": "شارع رمسيس", "dist": 1600, "spawn": 1.0, "speed": 1.0}]
    return cfg


GAME_MODELS = ("gemini-2.5-flash-lite", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.8-flash")

EXPLAIN_SYSTEM = ("إنت بتشرح كود بايثون لصاحبه اللي مش مبرمج، بالعامية المصرية البسيطة. "
                  "مهم: متكتبش كود جديد ولا تعيد كتابة الكود ولا ترجع كود خالص — الشرح بس بالكلام. "
                  "الشكل: أول سطرين: الأداة بتعمل إيه. بعد كده نقاط قصيرة، كل نقطة تقول جزء من الكود "
                  "(اسم الدالة أو المتغير) بيعمل إيه. وآخر نقطة: أهم حاجة ياخد باله منها لو عايز يعدّل. "
                  "وفي الآخر لازم تعمل قائمة مرقومة بأرقام السطور اللي يقدر يعدّلها، كل سطر بالشكل ده: "
                  "«السطر ٣: ده اسم المطور — عدّله أو امسحه»، «السطر ٧: ده رابط قناة — شيله»، "
                  "«السطر ١٢: ده مش خطر، سيبه زي ما هو». غطّي كل حاجة ممكن تتحوّل (اسم، رابط، إيميل، رقم، رسالة) "
                  "وقول لكل واحدة آمنة تتغير ولا لأ، ومتكتبش أرقام سطور غلط.")


PY_SYSTEM = ("You are an expert Python developer. Given a description (usually Arabic), produce ONE complete, "
             "self-contained Python 3 script implementing a useful phone tool. STRICT RULES: prefer the Python standard "
             "library, but you MAY use popular libraries when they clearly help (numpy, pandas, matplotlib, Pillow, bs4): the "
             "runner auto-installs missing imports, so never avoid an import for that reason; no file, network, or OS access; the program must run "
             "top-to-bottom in one go and exit; interact ONLY through input() and print(); write every prompt and "
             "all output in colloquial Egyptian Arabic; keep it short (a few inputs), friendly and fun (emojis "
             "welcome); end by calling the main function so the program actually runs; no markdown fences, no "
             "explanations, raw Python code only. Always return the COMPLETE runnable script and never cut it short: keep it "
             "under 120 lines so it always fits. Prank or joke tools must be clearly fake and random; never pretend to look up "
             "or reveal real private data about people, phone numbers or accounts. If the user gives existing code and an edit request, return the "
             "full updated script with the requested change applied.")


def game_complete(out):
    """A finished game file ends with </html> - anything else is a cut-off answer."""
    return bool(re.search(r"</html>\s*$", out or "", re.I))


def gengame(desc, code, max_out=16000, system=None, tmax=50, total=58):
    text = desc[:2000]
    if code:
        text = "Existing game code:\n" + code[:60000] + "\n\nRequested change:\n" + text
    payload = {"system_instruction": {"parts": [{"text": system or GAME_SYSTEM}]},
               "contents": [{"role": "user", "parts": [{"text": text}]}],
               "generationConfig": {"maxOutputTokens": max_out}}
    data = gpost(payload, tmax, total, models=GAME_MODELS)
    out = data["candidates"][0]["content"]["parts"][0]["text"].strip()
    out = re.sub(r"^```[a-zA-Z]*\s*", "", out)
    out = re.sub(r"\s*```$", "", out)
    return out


def log_event(kind, text=""):
    import time
    url, tok = os.environ.get("KV_REST_API_URL"), os.environ.get("KV_REST_API_TOKEN")
    if not url or not tok:
        return
    try:
        cmds = [["INCR", "stat:" + kind], ["LPUSH", "recent:" + kind, json.dumps({"t": int(time.time()), "q": text[:300]}, ensure_ascii=False)], ["LTRIM", "recent:" + kind, "0", "49"]]
        req = urllib.request.Request(url.rstrip("/") + "/pipeline", json.dumps(cmds).encode(),
                                     {"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=3).read()
    except Exception:
        pass


def gpost(payload, tmax=20, total=55, models=None):
    """Gemini call with retry on overload (429/5xx) and a fallback model."""
    import time as _t
    key = os.environ.get("GEMINI_API_KEY", "")
    m0 = os.environ.get("MODEL", "gemini-3.1-flash-lite")
    t0, last = _t.time(), None
    for m in (models or (m0, m0, "gemini-2.5-flash-lite")):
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
            if e.code not in (404, 429, 500, 502, 503, 504):
                raise
            _t.sleep(0.7)
        except Exception as e:
            last = e
    raise last or Exception("gemini")

def gen(desc, code):
    text = desc[:3000]
    if code:
        text = "Existing code:\n" + code[:60000] + "\n\nRequested change:\n" + text
    payload = {"system_instruction": {"parts": [{"text": SYSTEM}]},
               "contents": [{"role": "user", "parts": [{"text": text}]}],
               "generationConfig": {"maxOutputTokens": 16000}}
    data = gpost(payload, 50, 58)
    out = data["candidates"][0]["content"]["parts"][0]["text"].strip()
    out = re.sub(r"^```[a-zA-Z]*\s*", "", out)
    out = re.sub(r"\s*```$", "", out)
    return out


def inject_cfg(code, sid):
    import html as _h
    code = re.sub(r'<script id="alrayan-ai-cfg">.*?</script>', "", code, flags=re.S)
    code = re.sub(r"<!--alrayan-brand-->.*?<!--/alrayan-brand-->", "", code, flags=re.S)
    # the model sometimes re-assigns these with placeholder values: drop its own assignments and lock ours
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


MAX_SITES = 1000
TTL = 86400000  # 1000 days


def store(code, sub="", title=""):
    url, tok = os.environ.get("KV_REST_API_URL"), os.environ.get("KV_REST_API_TOKEN")
    if not url or not tok or len(code) > 150000:
        return None
    sid = secrets.token_urlsafe(6).replace("_", "a").replace("-", "b")

    def pipe(cmds):
        req = urllib.request.Request(url.rstrip("/") + "/pipeline", json.dumps(cmds).encode(),
                                     {"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=4) as r:
            return json.load(r)
    try:
        res = pipe([["SET", "site:" + sid, code, "EX", str(TTL)], ["LPUSH", "sites:list", sid], ["LLEN", "sites:list"]]
                    + ([["SET", "sm:" + sid, json.dumps({"sub": sub, "title": title[:60], "t": int(__import__("time").time())}, ensure_ascii=False), "EX", str(TTL)], ["LPUSH", "mysites:" + sub, sid]] if sub else []))
        n = int(res[2].get("result") or 0)
        while n > MAX_SITES:
            old = pipe([["RPOP", "sites:list"]])[0].get("result")
            if old:
                pipe([["DEL", "site:" + old, "sm:" + old, "sdata:" + old, "panel:" + old, "panelprev:" + old, "reqs:" + old]])
            n -= 1
        return sid
    except Exception:
        return None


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


PANEL_SYSTEM = ("You build a small OWNER ADMIN PANEL as ONE self-contained HTML file (inline CSS and JS, no external requests, no API keys). "
    "It is for the owner of a website and is shown inside the site builder. Arabic RTL unless told otherwise, mobile-first, dark or light, clean. "
    "It manages the owner's site content stored as one JSON object. Talk ONLY through this bridge (already provided as window.ALR): "
    "await ALR.get() returns the current JSON object (initially {}); await ALR.set(obj) saves the whole object (max 20000 characters as JSON) and returns true or false. "
    "Design: clean light theme, system font, generous padding (16px), cards with 12px radius and light borders, large touch-friendly buttons (min height 44px, full width on phones), each section with a clear heading, inputs with visible borders and labels, a visible save message, and no empty list bullets (hide empty rows, show a friendly empty-state text). Must look good at 360px width. "
    "FULL CONTROL: the owner may ask to change ANYTHING about the panel (layout, colors, fonts, sections, order, labels, adding or removing tools), so redesign freely when asked, while keeping the site data working. ""Besides ALR.get/ALR.set you also have: await ALR.reqs() returns an array of visitor requests [{i,t,name,contact,text}] (t is unix seconds) and await ALR.delreq(i) deletes one by its i; use them if the owner wants a visitor-requests section. ""Typical content: lists of items with fields (products, prices, text sections, opening hours, contact info). Always call ALR.get() on load, render it, and call ALR.set(...) after every change; show the save result. "
    "Never use localStorage or cookies for content. If an existing panel and a requested change are given, return the full updated panel keeping all earlier sections that still make sense. "
    "Output ONLY the HTML starting with <!DOCTYPE html>, no markdown fences.")
DEFAULT_PANEL = ('<!DOCTYPE html><html lang="ar" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
    '<style>*{box-sizing:border-box}body{margin:0;padding:16px;font-family:system-ui,sans-serif;background:#fff;color:#1f2430;line-height:1.6}'
    'h3{margin:0 0 6px;font-size:18px}p.h{margin:0 0 12px;color:#667;font-size:14px}'
    'textarea{width:100%;min-height:220px;border:1px solid #cfd4dc;border-radius:12px;padding:12px;font:14px/1.5 ui-monospace,monospace;direction:ltr;text-align:left}'
    'button{width:100%;margin-top:12px;padding:14px;border:0;border-radius:12px;background:#f5c542;color:#111;font-weight:bold;font-size:16px}#m{display:block;margin-top:10px;color:#2b7a3d;font-weight:bold;min-height:22px}</style></head><body>'
    '<h3>بيانات الموقع</h3><p class="h">اكتب بيانات موقعك هنا بصيغة JSON، أو اطلب من الذكاء الاصطناعي فوق يعمل لك لوحة بأقسام وأزرار.</p>'
    '<textarea id="t"></textarea><button id="s">حفظ</button><span id="m"></span>'
    '<script>ALR.get().then(d=>{document.getElementById("t").value=JSON.stringify(d,null,2)});'
    'document.getElementById("s").onclick=async()=>{try{const ok=await ALR.set(JSON.parse(document.getElementById("t").value||"{}"));'
    'document.getElementById("m").textContent=ok?"✅ اتحفظ":"❌ فشل الحفظ"}catch(e){document.getElementById("m").textContent="❌ JSON غلط"}}</script></body></html>')
PANEL_MAX = 60000
DATA_MAX = 20000
PANEL_ACTS = ("panel_get", "panel_gen", "panel_undo", "panel_save", "data_get", "data_set")

VAPID_PUB = "BLQd8yn5mhJTsAnTvsm_3Vz6pSZ7oilKFtXoBTEYKOCvSD6ao7emOvnBeTJRez4SnTROOMgczFtKQVUoRObmssU"
VAPID_SUB = "https://alrayan-ai.vercel.app/"
MAX_REQS = 50


def _b64d(s):
    import base64
    s += "=" * (-len(s) % 4)
    return base64.urlsafe_b64decode(s.encode())


def _b64e(b):
    import base64
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def send_push(sub, payload):
    """One Web Push message (RFC 8291 aes128gcm + RFC 8292 VAPID). Returns http status or 'err'."""
    import base64 as _b
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from urllib.parse import urlsplit
    ep = str(sub.get("endpoint", ""))
    keys = sub.get("keys") or {}
    try:
        ua_pub, auth = _b64d(str(keys.get("p256dh", ""))), _b64d(str(keys.get("auth", "")))
    except Exception:
        return "bad"
    if not ep.startswith("https://") or len(ua_pub) != 65 or not 12 <= len(auth) <= 32:
        return "bad"
    priv = os.environ.get("VAPID_PRIV", "")
    if not priv:
        return "nokey"
    try:
        vk = ec.derive_private_key(int.from_bytes(_b64d(priv), "big"), ec.SECP256R1())
        sp = urlsplit(ep)
        now = int(__import__("time").time())
        si = _b64e(b'{"typ":"JWT","alg":"ES256"}') + "." + _b64e(json.dumps(
            {"aud": "%s://%s" % (sp.scheme, sp.netloc), "exp": now + 43200, "sub": VAPID_SUB},
            separators=(",", ":")).encode())
        r, s = decode_dss_signature(vk.sign(si.encode(), ec.ECDSA(hashes.SHA256())))
        jwt = si + "." + _b64e(r.to_bytes(32, "big") + s.to_bytes(32, "big"))
        uak = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_pub)
        esk = ec.generate_private_key(ec.SECP256R1())
        es_pub = esk.public_key().public_bytes(serialization.Encoding.X962,
                                               serialization.PublicFormat.UncompressedPoint)
        secret = esk.exchange(ec.ECDH(), uak)
        ikm = HKDF(algorithm=hashes.SHA256(), length=32, salt=auth,
                   info=b"WebPush: info\x00" + ua_pub + es_pub).derive(secret)
        salt = os.urandom(16)
        cek = HKDF(algorithm=hashes.SHA256(), length=16, salt=salt,
                   info=b"Content-Encoding: aes128gcm\x00").derive(ikm)
        nonce = HKDF(algorithm=hashes.SHA256(), length=12, salt=salt,
                     info=b"Content-Encoding: nonce\x00").derive(ikm)
        ct = AESGCM(cek).encrypt(nonce, json.dumps(payload, ensure_ascii=False).encode() + b"\x02", b"")
        body = salt + (4096).to_bytes(4, "big") + bytes([len(es_pub)]) + es_pub + ct
        req = urllib.request.Request(ep, body, {
            "Authorization": "vapid t=%s, k=%s" % (jwt, VAPID_PUB),
            "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream", "TTL": "86400"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            return resp.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:
        return "err"


def notify_owner(kvf, sid, title, body, url):
    """Push to every subscription of the site's owner. Returns (sent, gone)."""
    sent = gone = 0
    try:
        m = kvf(["GET", "sm:" + sid])[0].get("result")
        sub = json.loads(m).get("sub") if m else None
        if not sub:
            return 0, 0
        subs = kvf(["LRANGE", "pushsubs:" + sub, "0", "9"])[0].get("result") or []
        keep = []
        for sj in subs:
            try:
                so = json.loads(sj)
            except Exception:
                continue
            rc = send_push(so, {"title": title, "body": body, "url": url})
            if rc in (404, 410):
                gone += 1
                continue
            if rc == 201:
                sent += 1
            keep.append(sj)
        if len(keep) != len(subs):
            kvf(["DEL", "pushsubs:" + sub] + ([["RPUSH", "pushsubs:" + sub] + keep] if keep else []))
        return sent, gone
    except Exception:
        return sent, gone



CERT_DEFAULTS = {'title': 'شهادة إتمام وتقدير', 'issuer': 'صادرة من الريان AI', 'tagline': 'يلا نتعلم', 'body': 'تقديرًا لاجتهاده وإتمامه التدريبات التعليمية في', 'seal': 'وكالة الريان جولد بلس | التقني محمد ياسر محمد', 'accent': '#d8b25c'}
CERT_LESSONS = ['١) الطباعة والكلام على الشاشة', '٢) المتغيرات', '٣) الأرقام والحساب', '٤) النصوص وأدواتها', '٥) الشروط if', '٦) حلقة for', '٧) حلقة while', '٨) القوائم', '٩) القواميس', '١٠) الدوال', '١١) القيم المرجعة', '١٢) النصوص المتقدمة', '١٣) القوائم المتقدمة', '١٤) الأخطاء try/except', '١٥) المكاتب', '١٦) الصفوف والمجموعات', '١٧) أول أداة بواجهة (على الموبايل)', '١٨) الكلاسات', '١٩) الوراثة', '٢٠) الملفات', '٢١) JSON', '٢٢) الخوارزميات', '٢٣) lambda والترتيب الذكي', '٢٤) أول نافذة (tkinter)', '٢٥) أزرار وألوان', '٢٦) إدخال وعرض', '٢٧) الأتمتة', '٢٨) أدوات بيانات (CSV)', '٢٩) مشروع: آلة حاسبة', '٣٠) مشروع: برنامج مهام', '٣١) مشروع: بنك بالكلاسات', '٣٢) مشروع: محلل نصوص', '٣٣) المشروع الأخير: تطبيق مهام بواجهة']

class handler(BaseHTTPRequestHandler):
    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _send(self, obj, code=200, cors=False, cookie=None):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        if cookie:
            self.send_header("Set-Cookie", cookie)
        if cors:
            self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _kv(self, *cmds):
        url, tok = os.environ.get("KV_REST_API_URL"), os.environ.get("KV_REST_API_TOKEN")
        req = urllib.request.Request(url.rstrip("/") + "/pipeline", json.dumps(list(cmds)).encode(),
                                     {"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=4) as r:
            return json.load(r)

    def _panel(self, act, sid, body):
        """Owner-only panel + content store. Caller already verified ownership of sid."""
        if act == "data_get":
            raw = self._kv(["GET", "sdata:" + sid])[0].get("result")
            return self._send({"data": json.loads(raw) if raw else {}})
        if act == "data_set":
            d = body.get("data")
            if not isinstance(d, (dict, list)):
                return self._send({"error": "البيانات لازم تكون JSON"}, 400)
            s = json.dumps(d, ensure_ascii=False)
            if len(s) > DATA_MAX:
                return self._send({"error": "البيانات كبيرة (الحد 20 ألف حرف)"}, 400)
            self._kv(["SET", "sdata:" + sid, s, "EX", str(TTL)])
            return self._send({"ok": True})
        if act == "panel_get":
            p = self._kv(["GET", "panel:" + sid])[0].get("result")
            return self._send({"panel": p or DEFAULT_PANEL, "custom": bool(p)})
        if act == "panel_undo":
            prev = self._kv(["GET", "panelprev:" + sid])[0].get("result")
            if not prev:
                return self._send({"error": "مفيش نسخة قديمة"}, 404)
            cur = self._kv(["GET", "panel:" + sid])[0].get("result")
            self._kv(["SET", "panel:" + sid, prev, "EX", str(TTL)], *([["SET", "panelprev:" + sid, cur, "EX", str(TTL)]] if cur else []))
            return self._send({"panel": prev})
        if act == "panel_save":
            p = body.get("panel")
            if not isinstance(p, str) or not p.strip() or len(p) > PANEL_MAX:
                return self._send({"error": "كود اللوحة فاضي أو كبير (الحد 60 ألف حرف)"}, 400)
            cur = self._kv(["GET", "panel:" + sid])[0].get("result") or DEFAULT_PANEL
            self._kv(["SET", "panelprev:" + sid, cur, "EX", str(TTL)], ["SET", "panel:" + sid, p, "EX", str(TTL)])
            return self._send({"panel": p})
        # panel_gen: counts as a builder use
        _c, _m = (0, "") if getattr(self, "_who", "") == "admin" else gate(self.headers, "builder")
        if _c:
            return self._send({"error": _m, "login": _c == 401}, _c)
        desc = str(body.get("description", "")).strip()[:2000]
        if not desc:
            return self._send({"error": "اكتب إيه اللي عايزه في لوحة الإدارة"}, 400)
        cur = self._kv(["GET", "panel:" + sid])[0].get("result") or DEFAULT_PANEL
        dj = self._kv(["GET", "sdata:" + sid])[0].get("result") or "{}"
        text = ("Existing panel:\n" + cur[:50000] + "\n\nCurrent saved site data (JSON). The panel MUST read and write exactly these "
                "field names and keep every existing item displaying correctly; never show undefined:\n" + dj[:8000] +
                "\n\nRequested change:\n" + desc)
        payload = {"system_instruction": {"parts": [{"text": PANEL_SYSTEM}]},
                   "contents": [{"role": "user", "parts": [{"text": text}]}],
                   "generationConfig": {"maxOutputTokens": 16000}}
        out = gpost(payload, 50, 58)["candidates"][0]["content"]["parts"][0]["text"].strip()
        out = re.sub(r"^```[a-zA-Z]*\s*", "", out)
        out = re.sub(r"\s*```$", "", out)
        if not out.lower().startswith("<!doctype") or len(out) > PANEL_MAX:
            return self._send({"error": "معرفتش أعمل اللوحة، جرّب وصف تاني"}, 502)
        self._kv(["SET", "panelprev:" + sid, cur, "EX", str(TTL)], ["SET", "panel:" + sid, out, "EX", str(TTL)])
        return self._send({"panel": out})

    def _authz(self, sid, owner_only=False):
        """Returns (owner_sub, 'owner'|'admin') if allowed to manage site sid, else (None, None). Fails closed."""
        if not re.fullmatch(r"[A-Za-z0-9]{4,20}", sid or ""):
            return None, None
        s = session_user(self.headers)
        if s and s.get("sub") and self._owned(s["sub"], sid):
            return s["sub"], "owner"
        if not owner_only:
            m = re.search(r"(?:^|;\s*)ssid=([A-Za-z0-9_-]{20,64})", self.headers.get("Cookie", ""))
            if m:
                try:
                    r = self._kv(["GET", "ssess:" + m.group(1)], ["GET", "sm:" + sid])
                    if r[0].get("result") == sid and r[1].get("result"):
                        return json.loads(r[1]["result"]).get("sub"), "admin"
                except Exception:
                    pass
        return None, None

    @staticmethod
    def _hpw(pw, salt):
        return hashlib.scrypt(pw.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32).hex()

    def _setcred(self, sid, username, password):
        salt = secrets.token_bytes(16)
        self._kv(["SET", "scred:" + sid, json.dumps({"u": username, "salt": salt.hex(), "hash": self._hpw(password, salt)}), "EX", str(TTL)])
        old = self._kv(["LRANGE", "ssl:" + sid, "0", "49"])[0].get("result") or []
        if old:
            self._kv(*[["DEL", "ssess:" + t] for t in old], ["DEL", "ssl:" + sid])

    def _owned(self, sub, sid):
        if not re.fullmatch(r"[A-Za-z0-9]{4,20}", sid or ""):
            return False
        m = self._kv(["GET", "sm:" + sid])[0].get("result")
        try:
            return bool(m) and json.loads(m).get("sub") == sub
        except Exception:
            return False

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(n))
        except Exception:
            return self._send({"error": "طلب غلط"}, 400)
        act = body.get("action")
        if act == "pub":
            # public read of the owner-managed content of a site (owner content only, no visitor data)
            psid = str(body.get("id", ""))
            if not re.fullmatch(r"[A-Za-z0-9]{4,20}", psid):
                return self._send({"error": "bad id"}, 400, True)
            try:
                raw = self._kv(["GET", "sdata:" + psid])[0].get("result")
                return self._send({"data": json.loads(raw) if raw else {}}, 200, True)
            except Exception:
                return self._send({"error": "error"}, 500, True)
        if act == "req_send":
            # public: a visitor on a generated site sends a request/message to the owner
            vsid = str(body.get("site", ""))
            name = str(body.get("name", "")).strip()[:60]
            contact = str(body.get("contact", "")).strip()[:120]
            text = str(body.get("text", "")).strip()[:600]
            if not re.fullmatch(r"[A-Za-z0-9]{4,20}", vsid) or not text or not name:
                return self._send({"error": "اكتب اسمك وطلبك الأول"}, 400, True)
            ip = (self.headers.get("X-Real-Ip") or self.headers.get("X-Forwarded-For", "x").split(",")[0]).strip()[:45]
            import time as _t2
            day = _t2.strftime("%Y-%m-%d", _t2.gmtime(_t2.time() + 7200))
            kip, ksite = "req:ip:%s:%d" % (ip, int(_t2.time() // 3600)), "req:site:%s:%s" % (vsid, day)
            try:
                r = self._kv(["EXISTS", "site:" + vsid], ["INCR", kip], ["EXPIRE", kip, "7200", "NX"],
                             ["INCR", ksite], ["EXPIRE", ksite, "172800", "NX"])
                if not int(r[0].get("result") or 0):
                    return self._send({"error": "الموقع ده مش موجود"}, 404, True)
                if int(r[1]["result"]) > 30:
                    return self._send({"error": "محاولات كتير، جرّب بعد ساعة"}, 429, True)
                if int(r[3]["result"]) > 100:
                    return self._send({"error": "الموقع ده وصل الحد اليومي للطلبات"}, 429, True)
                item = json.dumps({"t": int(_t2.time()), "name": name, "contact": contact, "text": text},
                                  ensure_ascii=False)
                self._kv(["LPUSH", "reqs:" + vsid, item], ["LTRIM", "reqs:" + vsid, "0", str(MAX_REQS - 1)],
                         ["EXPIRE", "reqs:" + vsid, str(TTL)], ["INCR", "stat:req"])
                sent, _g = notify_owner(self._kv, vsid, "🔔 طلب جديد من " + name[:30], text[:120],
                                        "/manage?id=" + vsid + "#reqs")
                return self._send({"ok": True, "pushed": sent}, 200, True)
            except Exception:
                return self._send({"error": "حصل خطأ، جرّب تاني"}, 500, True)
        if act == "site_login":
            sid = str(body.get("id", ""))
            if not re.fullmatch(r"[A-Za-z0-9]{4,20}", sid):
                return self._send({"error": "رابط غلط"}, 400)
            ip = (self.headers.get("X-Real-Ip") or self.headers.get("X-Forwarded-For", "x").split(",")[0]).strip()[:45]
            try:
                r = self._kv(["INCR", "rl:sl:ip:" + ip], ["EXPIRE", "rl:sl:ip:" + ip, "900", "NX"],
                             ["INCR", "rl:sl:s:" + sid], ["EXPIRE", "rl:sl:s:" + sid, "900", "NX"], ["GET", "scred:" + sid])
                if int(r[0]["result"]) > 20 or int(r[2]["result"]) > 15:
                    return self._send({"error": "محاولات كتير، جرّب بعد 15 دقيقة"}, 429)
                c = json.loads(r[4]["result"]) if r[4].get("result") else None
                u, p = str(body.get("username", "")).strip().lower()[:40], str(body.get("password", ""))[:200]
                ok = bool(c)
                h = self._hpw(p, bytes.fromhex(c["salt"]) if c else b"0" * 16)
                if not (c and hmac.compare_digest(h, c["hash"]) and hmac.compare_digest(u, c["u"])):
                    return self._send({"error": "اسم المستخدم أو كلمة السر غلط"}, 401)
                tok = secrets.token_urlsafe(32)
                self._kv(["SET", "ssess:" + tok, sid, "EX", "2592000"], ["LPUSH", "ssl:" + sid, tok], ["LTRIM", "ssl:" + sid, "0", "19"],
                         ["EXPIRE", "ssl:" + sid, "2592000"])
                return self._send({"ok": True}, cookie="ssid=%s; Path=/; Max-Age=2592000; HttpOnly; Secure; SameSite=Lax" % tok)
            except Exception:
                return self._send({"error": "حصل خطأ، جرّب تاني"}, 500)
        if act == "site_logout":
            return self._send({"ok": True}, cookie="ssid=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Lax")
        if act in ("cred_get", "cred_set"):
            sid = str(body.get("id", ""))
            sub, who = self._authz(sid, owner_only=True)
            if not sub:
                return self._send({"error": "للمالك بس"}, 403)
            try:
                raw = self._kv(["GET", "scred:" + sid])[0].get("result")
                c = json.loads(raw) if raw else None
                if act == "cred_get" and c:
                    return self._send({"username": c["u"], "has_password": True})
                if act == "cred_get":
                    pw = secrets.token_urlsafe(9)
                    u = "admin-" + sid.lower()[:6]
                    self._setcred(sid, u, pw)
                    return self._send({"username": u, "password": pw, "new": True})
                u = str(body.get("username", "")).strip().lower() or (c["u"] if c else "admin-" + sid.lower()[:6])
                if not re.fullmatch(r"[a-z0-9_.-]{3,30}", u):
                    return self._send({"error": "اسم المستخدم 3 لـ 30 حرف إنجليزي أو أرقام"}, 400)
                pw = str(body.get("password", ""))
                regen = not pw
                if regen:
                    pw = secrets.token_urlsafe(9)
                elif len(pw) < 8 or len(pw) > 100:
                    return self._send({"error": "كلمة السر لازم 8 حروف على الأقل"}, 400)
                self._setcred(sid, u, pw)
                return self._send({"username": u, "password": pw if regen else None, "new": regen, "ok": True})
            except Exception:
                return self._send({"error": "حصل خطأ، جرّب تاني"}, 500)
        if act in ("req_list", "req_del", "push_sub", "push_unsub", "push_test"):
            rsid = str(body.get("id", ""))
            sub, _who = self._authz(rsid)
            if not sub:
                return self._send({"error": "لازم تسجّل دخول الأول", "login": True}, 401)
            try:
                if act == "req_list":
                    raw = self._kv(["LRANGE", "reqs:" + rsid, "0", str(MAX_REQS - 1)])[0].get("result") or []
                    out = []
                    for i, x in enumerate(raw):
                        try:
                            d = json.loads(x)
                            d["i"] = i
                            out.append(d)
                        except Exception:
                            pass
                    return self._send({"requests": out})
                if act == "req_del":
                    i = body.get("i")
                    if not isinstance(i, int) or i < 0 or i >= MAX_REQS:
                        return self._send({"error": "طلب غلط"}, 400)
                    cur = self._kv(["LINDEX", "reqs:" + rsid, str(i)])[0].get("result")
                    if cur:
                        self._kv(["LREM", "reqs:" + rsid, "1", cur])
                    return self._send({"ok": True})
                if act == "push_sub":
                    so = body.get("subscription")
                    ep = str((so or {}).get("endpoint", ""))
                    ks = (so or {}).get("keys") or {}
                    if not ep.startswith("https://") or len(ep) > 600 or not ks.get("p256dh") or not ks.get("auth"):
                        return self._send({"error": "الاشتراك غلط"}, 400)
                    if not os.environ.get("VAPID_PRIV"):
                        return self._send({"error": "الإشعارات مش متظبطة على السيرفر دلوقتي"}, 503)
                    subs = self._kv(["LRANGE", "pushsubs:" + sub, "0", "9"])[0].get("result") or []
                    keep = []
                    for x in subs:
                        try:
                            if json.loads(x).get("endpoint") != ep:
                                keep.append(x)
                        except Exception:
                            pass
                    entry = json.dumps({"endpoint": ep, "keys": {"p256dh": str(ks["p256dh"])[:200],
                                                                 "auth": str(ks["auth"])[:60]}}, ensure_ascii=False)
                    self._kv(["DEL", "pushsubs:" + sub], ["RPUSH", "pushsubs:" + sub] + (keep + [entry])[-5:],
                             ["EXPIRE", "pushsubs:" + sub, str(TTL)])
                    return self._send({"ok": True})
                if act == "push_unsub":
                    ep = str(body.get("endpoint", ""))
                    subs = self._kv(["LRANGE", "pushsubs:" + sub, "0", "9"])[0].get("result") or []
                    keep = [x for x in subs if json.loads(x).get("endpoint") != ep]
                    self._kv(["DEL", "pushsubs:" + sub] + ([["RPUSH", "pushsubs:" + sub] + keep] if keep else []))
                    return self._send({"ok": True})
                # push_test: send a test notification to this owner's subscriptions
                subs = self._kv(["LRANGE", "pushsubs:" + sub, "0", "9"])[0].get("result") or []
                if not subs:
                    return self._send({"error": "مفيش إشعارات مفعّلة، دوس «تفعيل» الأول"}, 404)
                res = []
                for x in subs:
                    try:
                        res.append(send_push(json.loads(x), {"title": "🔔 تجربة الإشعارات",
                                                             "body": "كده الإشعارات شغالة، هيوصلك كل طلب جديد على موقعك.",
                                                             "url": "/manage?id=" + rsid}))
                    except Exception:
                        res.append("err")
                ok = res.count(201)
                return self._send({"ok": ok > 0, "sent": ok, "failed": len(res) - ok})
            except Exception:
                return self._send({"error": "حصل خطأ، جرّب تاني"}, 500)
        if act in PANEL_ACTS:
            psid = str(body.get("id", ""))
            _s, who = self._authz(psid)
            if not _s:
                return self._send({"error": "لازم تسجّل دخول الأول", "login": True}, 401)
            self._who = who
            try:
                if who == "admin" and act == "panel_gen":
                    k = "rl:pg:" + psid
                    if int(self._kv(["INCR", k], ["EXPIRE", k, "86400", "NX"])[0]["result"]) > 30:
                        return self._send({"error": "وصلت الحد اليومي لتعديل اللوحة بالذكاء الاصطناعي"}, 429)
                return self._panel(act, psid, body)
            except Exception:
                return self._send({"error": "حصل خطأ، جرّب تاني"}, 500)
        if act in ("mine", "load", "del") + PANEL_ACTS:
            s = session_user(self.headers)
            if not s or not s.get("sub"):
                return self._send({"error": "لازم تسجّل دخول الأول", "login": True}, 401)
            sub = s["sub"]
            try:
                if act == "mine":
                    ids = self._kv(["LRANGE", "mysites:" + sub, "0", "29"])[0].get("result") or []
                    metas = self._kv(*[["GET", "sm:" + i] for i in ids]) if ids else []
                    out = []
                    for i, m in zip(ids, metas):
                        if m.get("result"):
                            j = json.loads(m["result"])
                            out.append({"id": i, "title": j.get("title", ""), "t": j.get("t", 0)})
                    return self._send({"sites": out})
                sid = str(body.get("id", ""))
                if not self._owned(sub, sid):
                    return self._send({"error": "الموقع ده مش بتاعك أو انتهى"}, 404)
                if act in PANEL_ACTS:
                    return self._panel(act, sid, body)
                if act == "load":
                    c = self._kv(["GET", "site:" + sid])[0].get("result")
                    if not c:
                        return self._send({"error": "الموقع انتهى"}, 404)
                    return self._send({"code": inject_cfg(c, sid), "id": sid})
                self._kv(["DEL", "site:" + sid, "sm:" + sid, "panel:" + sid, "panelprev:" + sid, "sdata:" + sid, "reqs:" + sid, "scred:" + sid], ["LREM", "mysites:" + sub, "0", sid], ["LREM", "sites:list", "0", sid])
                return self._send({"ok": True})
            except Exception:
                return self._send({"error": "حصل خطأ، جرّب تاني"}, 500)
        if act == "gpub":
            try:
                gcode = str(body.get("code", ""))
                if len(gcode) < 200 or len(gcode) > 400000:
                    return self._send({"error": "اللعبة مش جاهزة"}, 400)
                if not (os.environ.get("KV_REST_API_URL") and os.environ.get("KV_REST_API_TOKEN")):
                    return self._send({"error": "التخزين مش متظبط"}, 500)
                gid = secrets.token_urlsafe(8).replace("-", "x").replace("_", "y")[:10]
                self._kv(["SET", "game:" + gid, gcode, "EX", str(60 * 60 * 24 * 180)])
                return self._send({"id": gid})
            except Exception:
                return self._send({"error": "مش قادر أحفظ اللعبة"}, 500)
        if act == "gget":
            try:
                gid = re.sub(r"[^A-Za-z0-9]", "", str(body.get("id", "")))[:16]
                if not gid:
                    return self._send({"error": "لينك غلط"}, 400)
                raw = self._kv(["GET", "game:" + gid])[0].get("result")
                if not raw:
                    return self._send({"error": "اللعبة مش موجودة أو انتهت"}, 404)
                return self._send({"code": raw})
            except Exception:
                return self._send({"error": "مش قادر أحمّل اللعبة"}, 500)
        if act in ("game", "game3d"):
            _c, _m = gate(self.headers, "builder")
            if _c:
                return self._send({"error": _m, "login": _c == 401}, _c)
            if not os.environ.get("GEMINI_API_KEY"):
                return self._send({"error": "مفتاح GEMINI_API_KEY مش متظبط على السيرفر"}, 500)
            try:
                gdesc = str(body.get("description", "")).strip()
                if not gdesc:
                    return self._send({"error": "اكتب وصف اللعبة الأول"}, 400)
                gsel = str(body.get("genre", "")).strip().lower()
                if gsel in GENRE_BLUEPRINTS:
                    gdesc = gdesc + ("\n\nGENRE BLUEPRINT (follow these mechanics exactly; if a 3D game was requested keep the same "
                                     "mechanics and render them in 3D): " + GENRE_BLUEPRINTS[gsel])
                if act == "game3d":
                    cfg = gen3dcfg(gdesc, str(body.get("code", "")))
                    log_event("game3d", gdesc)
                    self._send({"config": cfg})
                    return
                gcode = gengame(gdesc, str(body.get("code", "")), max_out=16000, tmax=46, total=50)
                log_event("game", gdesc)
                self._send({"code": gcode, "incomplete": (not game_complete(gcode))})
            except urllib.error.HTTPError as e:
                self._send({"error": "خطأ من خدمة الذكاء الاصطناعي (%s)" % e.code}, 502)
            except Exception:
                self._send({"error": "حصل خطأ أو الطلب أخد وقت طويل، جرّب وصف أبسط"}, 500)
            return
        if act in ("cert_config", "cert_issue", "cert_verify"):
            defaults = CERT_DEFAULTS
            try:
                rr = self._kv(["GET", "cert:config"])
                cfg = {**defaults, **json.loads(rr[0].get("result") or "{}")}
                if act == "cert_config":
                    return self._send({"config": cfg})
                if act == "cert_verify":
                    cid = str(body.get("id", "")).strip()
                    if not re.fullmatch(r"RY-[a-f0-9]{32}", cid):
                        return self._send({"valid": False})
                    raw = self._kv(["GET", "cert:record:" + cid])[0].get("result")
                    if not raw:
                        return self._send({"valid": False})
                    rec = json.loads(raw)
                    # Public lookup deliberately omits name, account and personal sources.
                    return self._send({"valid": True, "id": cid, "course": rec["course"],
                                       "date": rec["date"], "issuer": rec["config"]["issuer"],
                                       "agency": "وكالة الريان جولد بلس", "type": "شهادة إتمام تعليمية غير معتمدة أكاديميًا"})
                sess = session_user(self.headers)
                if not sess or not sess.get("sub"):
                    return self._send({"error": "سجّل دخولك الأول", "login": True}, 401)
                sub = str(sess["sub"])
                lesson = str(body.get("lesson", ""))
                if lesson != "all" and (not lesson.isdigit() or not 0 <= int(lesson) < len(CERT_LESSONS)):
                    return self._send({"error": "درس غير صالح"}, 400)
                raw = self._kv(["GET", "learn:" + sub])[0].get("result")
                st = json.loads(raw or "{}")
                done = st.get("done") or {}
                indexes = range(len(CERT_LESSONS)) if lesson == "all" else [int(lesson)]
                if not all(done.get(str(i) + ":" + str(j)) for i in indexes for j in range(2)):
                    return self._send({"error": "كمّل تمريني الدرس الأول. شهادة المسار محتاجة كل التدريبات."}, 403)
                name = re.sub(r"[\x00-\x1f<>]", "", str(body.get("name", ""))).strip()
                if not 2 <= len(name) <= 80:
                    return self._send({"error": "اكتب الاسم اللي عايزه على الشهادة (٢ إلى ٨٠ حرف)"}, 400)
                from datetime import datetime, timezone, timedelta
                rec = {"id": "RY-" + secrets.token_hex(16), "name": name,
                       "course": "مسار تعلّم بايثون، ٣٣ درس" if lesson == "all" else CERT_LESSONS[int(lesson)],
                       "date": datetime.now(timezone(timedelta(hours=2))).strftime("%Y-%m-%d"), "config": cfg}
                # Only the signed-in requester receives the name-bearing record.
                r = self._kv(["SET", "cert:record:" + rec["id"], json.dumps(rec, ensure_ascii=False)])
                if not r or r[0].get("error") or r[0].get("result") != "OK":
                    return self._send({"error": "تعذّر حفظ الشهادة، جرّب تاني"}, 503)
                return self._send({"certificate": rec})
            except Exception:
                return self._send({"error": "خدمة الشهادات مش متاحة دلوقتي، جرّب تاني"}, 503)
        if act in ("learn_get", "learn_put"):
            sess = session_user(self.headers)
            if not sess or not sess.get("sub"):
                return self._send({"error": "لازم تسجّل دخول الأول", "login": True}, 401)
            sub = sess["sub"]
            if act == "learn_get":
                raw = self._kv(["GET", "learn:" + sub])[0].get("result")
                try:
                    st = json.loads(raw) if raw else {}
                except Exception:
                    st = {}
                if not isinstance(st, dict):
                    st = {}
                return self._send({"done": st.get("done") or {}, "idx": int(st.get("idx") or 0)})
            dn = body.get("done") or {}
            if not isinstance(dn, dict):
                dn = {}
            clean = {}
            for k, v in list(dn.items())[:600]:
                ks = str(k)
                good = False
                if ":" in ks:
                    a, _, b = ks.partition(":")
                    try:
                        a, b = int(a), int(b)
                        good = 0 <= a < 80 and 0 <= b < 12
                    except Exception:
                        good = False
                else:
                    try:
                        kk = int(ks)
                        good = 0 <= kk < 400
                        ks = str(kk)
                    except Exception:
                        good = False
                if good and v:
                    clean[ks] = 1
            try:
                ix = int(body.get("idx") or 0)
            except Exception:
                ix = 0
            self._kv(["SET", "learn:" + sub, json.dumps({"done": clean, "idx": max(0, min(80, ix)), "t": int(__import__("time").time())}, ensure_ascii=False)])
            return self._send({"ok": True, "done": clean})
        if act == "pytool_explain":
            _c, _m = gate(self.headers, "chat")
            if _c:
                return self._send({"error": _m, "login": _c == 401}, _c)
            if not os.environ.get("GEMINI_API_KEY"):
                return self._send({"error": "مفتاح GEMINI_API_KEY مش متظبط على السيرفر"}, 500)
            try:
                ec = str(body.get("code") or "")[:20000]
                if not ec.strip():
                    return self._send({"error": "مفيش كود أشرحه"}, 400)
                en = str(body.get("name") or "").strip()[:60]
                _numb = "\n".join("%d: %s" % (i + 1, ln) for i, ln in enumerate(ec.split("\n")[:600]))
                pr = ("دي أداة بايثون اسمها «%s». اشرحها لصاحبها بالعامية المصرية البسيطة، وهو مش مبرمج: "
                      "١) سطرين بس: الأداة بتعمل إيه. ٢) بعدهم ٣-٥ نقاط قصيرة عن الأجزاء المهمة في الكود. "
                      "٣) وبعدهم قسم اسمه «المواضع اللي تقدر تعدّلها» — سطر واحد لكل موضع، كله بأرقام السطور الحقيقية "
                      "من الكود المرقّم اللي تحت، بالشكل ده بالظبط: «السطر ٣: ده اسم المطور — عدّله أو امسحه»، "
                      "«السطر ٧: ده رابط قناة — شيله»، «السطر ١٢: ده مش خطر، سيبه زي ما هو». "
                      "غطّي كل حاجة ممكن يغيّرها (اسم، رابط، إيميل، رقم، نص رسالة) وقول لكل واحدة آمنة تتغير ولا لأ. "
                      "خليك مختصر جداً عشان تلحق توصل للقسم ده، ومتكتبش كود خالص."
                      % (en or "من غير اسم")) + "\n\nالكود مرقّم بالسطور (الرقم قبل النقطتين):\n" + _numb
                txt = gengame(pr, "", max_out=3000, system=EXPLAIN_SYSTEM)
                if "السطر" not in txt:
                    try:
                        txt = gengame(
                            ("دي أداة بايثون اسمها «%s». اشرحها بالعامية المصرية في ٣ سطور بس، وبعدين قسم "
                             "«المواضع اللي تقدر تعدّلها» فيه سطر لكل موضع بالشكل ده بالظبط: "
                             "«السطر ٣: ده اسم المطور — عدّله أو امسحه»، «السطر ٧: ده رابط قناة — شيله»، "
                             "«السطر ١٢: ده مش خطر، سيبه زي ما هو». استخدم أرقام السطور الحقيقية من الكود المرقّم تحت. "
                             "متكتبش كود خالص." % (en or "من غير اسم")) + "\n\n" + _numb,
                            "", max_out=1600, system=EXPLAIN_SYSTEM) or txt
                    except Exception:
                        pass
                log_event("pytool_explain", en)
                return self._send({"text": txt})
            except Exception:
                return self._send({"error": "مش قادر أشرحها دلوقتي، جرّب تاني"}, 500)
        if act in ("pytools", "pytool_get", "pytool_save", "pytool_del"):
            sess = session_user(self.headers)
            if not sess or not sess.get("sub"):
                return self._send({"error": "لازم تسجّل دخول الأول", "login": True}, 401)
            sub = sess["sub"]
            import time as _t2, uuid as _u2
            if act == "pytools":
                ids = self._kv(["LRANGE", "mytools:" + sub, "0", "199"])[0].get("result") or []
                out = []
                for tid in ids[:200]:
                    raw = self._kv(["GET", "tool:" + tid])[0].get("result")
                    if not raw:
                        continue
                    try:
                        d = json.loads(raw)
                    except Exception:
                        continue
                    if d.get("sub") != sub:
                        continue
                    out.append({"id": tid, "name": d.get("name") or "أداة", "updated": int(d.get("t") or 0)})
                return self._send({"tools": out})
            if act == "pytool_get":
                tid = str(body.get("id") or "")
                raw = self._kv(["GET", "tool:" + tid])[0].get("result") if tid else None
                if not raw:
                    return self._send({"error": "الأداة مش موجودة"}, 404)
                d = json.loads(raw)
                if d.get("sub") != sub:
                    return self._send({"error": "الأداة مش موجودة"}, 404)
                return self._send({"id": tid, "name": d.get("name"), "code": d.get("code"), "updated": int(d.get("t") or 0)})
            if act == "pytool_del":
                tid = str(body.get("id") or "")
                raw = self._kv(["GET", "tool:" + tid])[0].get("result") if tid else None
                if raw:
                    try:
                        if json.loads(raw).get("sub") == sub:
                            self._kv(["DEL", "tool:" + tid], ["LREM", "mytools:" + sub, "0", tid])
                            return self._send({"ok": True})
                    except Exception:
                        pass
                return self._send({"error": "الأداة مش موجودة"}, 404)
            tcode = str(body.get("code") or "")
            if not tcode.strip():
                return self._send({"error": "الكود فاضي"}, 400)
            if len(tcode) > 80000:
                return self._send({"error": "الكود كبير قوي، قصّره شوية"}, 413)
            try:
                compile(tcode, "<tool>", "exec")
            except SyntaxError as e:
                return self._send({"error": "في خطأ في الكود (سطر %s): %s" % (getattr(e, "lineno", "?"), getattr(e, "msg", ""))}, 400)
            tname = str(body.get("name") or "").strip()[:60] or "أداة من غير اسم"
            tid = str(body.get("id") or "").strip()
            if tid:
                raw = self._kv(["GET", "tool:" + tid])[0].get("result")
                ok = False
                if raw:
                    try:
                        ok = json.loads(raw).get("sub") == sub
                    except Exception:
                        ok = False
                if not ok:
                    return self._send({"error": "الأداة مش موجودة"}, 404)
            else:
                tid = _u2.uuid4().hex[:12]
                self._kv(["LPUSH", "mytools:" + sub, tid])
            self._kv(["SET", "tool:" + tid, json.dumps({"sub": sub, "name": tname, "code": tcode, "t": int(_t2.time())}, ensure_ascii=False)])
            try:
                log_event("pytool_save", tname)
            except Exception:
                pass
            return self._send({"id": tid, "name": tname, "ok": True})
        if act == "pytool":
            _c, _m = gate(self.headers, "builder")
            if _c:
                return self._send({"error": _m, "login": _c == 401}, _c)
            if not os.environ.get("GEMINI_API_KEY"):
                return self._send({"error": "مفتاح GEMINI_API_KEY مش متظبط على السيرفر"}, 500)
            try:
                gdesc = str(body.get("description", "")).strip()
                if not gdesc:
                    return self._send({"error": "اكتب وصف الأداة الأول"}, 400)
                pcode = gengame(gdesc, str(body.get("code", "")), max_out=8000, system=PY_SYSTEM)
                try:
                    compile(pcode, "<tool>", "exec")
                except SyntaxError:
                    pcode2 = gengame(gdesc + "\n(IMPORTANT: your previous answer had a Python syntax error or was cut off mid-code. Return the COMPLETE, valid, shorter script.)", str(body.get("code", "")), max_out=8000, system=PY_SYSTEM)
                    try:
                        compile(pcode2, "<tool>", "exec")
                        pcode = pcode2
                    except SyntaxError:
                        return self._send({"error": "الكود طلع ناقص أو فيه خطأ، جرّب وصف أبسط أو أقصر"}, 502)
                log_event("pytool", gdesc)
                self._send({"code": pcode})
            except urllib.error.HTTPError as e:
                return self._send({"error": "خطأ من خدمة الذكاء الاصطناعي (%s)" % e.code}, 502)
            except Exception:
                return self._send({"error": "حصل خطأ أو الطلب أخد وقت طويل، جرّب وصف أبسط"}, 500)
            return
        _c, _m = gate(self.headers, "builder")
        if _c:
            return self._send({"error": _m, "login": _c == 401}, _c)
        if not os.environ.get("GEMINI_API_KEY"):
            return self._send({"error": "مفتاح GEMINI_API_KEY مش متظبط على السيرفر"}, 500)
        try:
            sub = session_user(self.headers)["sub"]
            desc = str(body.get("description", "")).strip()
            if not desc:
                return self._send({"error": "اكتب وصف الأول"}, 400)
            sid_edit = str(body.get("id", "") or "")
            editing = bool(sid_edit) and self._owned(sub, sid_edit)
            if not editing:
                cnt = int(self._kv(["LLEN", "mysites:" + sub])[0].get("result") or 0)
                if cnt >= 10:
                    return self._send({"error": "وصلت 10 مواقع. امسح موقع قديم من «مواقعي» الأول."}, 400)
            cin = str(body.get("code", ""))
            cin = re.sub(r'<script id="alrayan-ai-cfg">.*?</script>', "", cin, flags=re.S)
            cin = re.sub(r"<!--alrayan-brand-->.*?<!--/alrayan-brand-->", "", cin, flags=re.S)
            code = gen(desc, cin)
            log_event("build", desc)
            if editing:
                self._kv(["SET", "site:" + sid_edit, code, "EX", str(TTL)])
                sid = sid_edit
            else:
                sid = store(code, sub, desc)
            self._send({"code": inject_cfg(code, sid) if sid else code, "id": sid})
        except urllib.error.HTTPError as e:
            self._send({"error": "خطأ من خدمة الذكاء الاصطناعي (%s)" % e.code}, 502)
        except Exception:
            self._send({"error": "حصل خطأ أو الطلب أخد وقت طويل، جرّب وصف أبسط"}, 500)


_POLISH_V3 = (
    " POLISH PASS (mandatory - the user judged the last batch and asked for MORE): "
    "MOTION FEEL: run physics on a fixed timestep (accumulator, dt clamped to 33ms); accelerate and decelerate with easing instead of "
    "instant velocity changes; the camera follows with a spring/lerp and look-ahead and never snaps; animate idle states (breathing, "
    "bobbing, wheel spin, flame flicker, blinking lights) so nothing on screen ever looks frozen. "
    "BALANCE: the first 10 seconds of every stage are easy (few or no enemies, wide safe space), then difficulty ramps smoothly; never "
    "spawn an enemy on top of the player or somewhere it cannot be dodged; every hazard has a telegraph (wind-up, flash, sound) at least "
    "250ms before it can hurt; the player hitbox is slightly smaller than the sprite and pickup hitboxes slightly larger; health, "
    "checkpoints or extra lives are generous enough that one mistake never ends the run; a first-time player must be able to reach the "
    "stage goal. "
    "COLOUR: build each world from ONE limited palette of 5-7 harmonious colours (base, shade, light, accent, hazard) plus white and "
    "black; keep a single consistent light direction and use the light colour for highlights and the shade for shadows; avoid muddy or "
    "oversaturated gradients and never let more than 3 hues fight on one screen; the player, hazards and pickups must be the "
    "highest-contrast things on screen; the HUD sits on its own dark translucent bar with high-contrast text so it always reads. "
    "VISIBLE DETAIL (judge this hard): a particle burst, a rising +N popup and a sound on every collect; a short trail or afterimage "
    "behind fast objects; a stage-transition card (about 900ms slide or fade with world name, stage number and goal) before each stage and "
    "a big «المرحلة X» title; ambient life in the background (flags, laundry, dust motes, water shimmer, birds, moving traffic); and a "
    "distinct entrance for the boss. "
)
GAME_EXTRAS = GAME_EXTRAS + _POLISH_V3
GAME_SYSTEM = GAME_SYSTEM + _POLISH_V3
GAME3D_SYSTEM = GAME3D_SYSTEM + _POLISH_V3
GENRE_BLUEPRINTS["racing"] = GENRE_BLUEPRINTS["racing"] + (
    " THE TRACK MUST ALWAYS BE VISIBLE: draw a wide road surface in a colour clearly different from the background, dashed centre lane "
    "markings, kerbs or edges, scenery strips on both sides (buildings, palms, barriers, crowd) and something that scrolls past so speed "
    "is readable - the car must never sit on a flat empty background. The camera follows the car with a slight lag, a big labelled "
    "hold-to-accelerate pedal is always visible, and the speed readout and lap timer run from the first frame of the race."
)


_OVERLAY_SAFETY = (
    " OVERLAY AND TEXT SAFETY (mandatory, this was the bug in the last batch): any stage-intro card, world title or «المرحلة X» "
    "banner drawn on the canvas must fade out and be removed after at most 1.2 seconds and must NEVER sit over the play area while the "
    "player is moving - put it in a corner band or fade it completely. Never draw stage titles, hints or description text on top of the "
    "playfield during play. Every DOM lookup must be null-safe (var el=document.getElementById('x'); if(el) ...) and every classList, "
    "style or addEventListener call must be guarded, so a missing element can never throw and stop the game. After clicking start the "
    "console must stay clean for 10 seconds of play, with zero uncaught errors."
)
GAME_SYSTEM = GAME_SYSTEM + _OVERLAY_SAFETY
GAME3D_SYSTEM = GAME3D_SYSTEM + _OVERLAY_SAFETY
GAME_EXTRAS = GAME_EXTRAS + _OVERLAY_SAFETY


_IDENT = {
 "platformer": " VISUAL IDENTITY: sunny Egyptian street-side platformer - warm sunset palette, red-brick buildings with balconies, laundry lines, satellite dishes, dust motes in the light, silhouetted rooftops; the hero is a small bold silhouette with a bright accent scarf. DEPTH: coins and keys with a per-stage goal, a mid-stage miniboss, a shop or upgrade between stages (double jump, extra heart, faster run), and enemies that react (jumpers, shielded walkers, flyers that dive).",
 "racing": " VISUAL IDENTITY: neon night Cairo street race - dark asphalt with glowing lane paint, sodium street lamps with light pools, neon shop signs, speed streaks, headlight cones; rivals are bright distinct cars with tail-light trails. DEPTH: 3 laps with a lap-time target, overtake bonus, nitro pickups, damage that slows you, and a part upgrade between races (tyres, engine, nitro tank).",
 "shooter": " VISUAL IDENTITY: arcade space shooter over an Egyptian skyline at night - a dark navy void with a parallax city glow along the bottom, neon bullets, glowing enemies with rim light, star streaks. DEPTH: weapon levels that visibly grow, enemy formations, a boss with phases, a shield meter and an upgrade pick between waves.",
 "puzzle": " VISUAL IDENTITY: jewel-bright Egyptian match-3 - a deep indigo board, tiles like polished faience and gold, hieroglyph faces, glowing pops and light streaks on a match, a soft glow behind the selected tile. DEPTH: objectives per level (score, clear X of a colour, break a blocker), blockers and locked tiles, a power meter that fills and fires a special, and a bonus star for beating the move target.",
 "chase": " VISUAL IDENTITY: tense moonlit alley chase - deep blue-black walls, warm lantern pools, wet stone reflections, a fog haze, a bright player silhouette with a trailing light and guards with red vision cones. DEPTH: patrol and hunting guards with vision cones and a hearing radius, a dash with a cooldown, hiding spots, keys and a locked exit, and a speed upgrade between stages.",
 "towerdefense": " VISUAL IDENTITY: clean tactical map of an Egyptian delta road at dusk - warm sand ground, a clearly marked enemy path, teal and gold towers with glow, projectile tracers, a crisp icon HUD. DEPTH: three tower roles with 3 upgrades and a sell option, wave preview, a 2x speed button, a boss wave, and gold that carries into the next stage.",
 "football": " VISUAL IDENTITY: packed Egyptian stadium at night - a floodlit green pitch with mowing stripes, a net with real depth, a glowing ball trail, a diving keeper, and a crowd rendered as animated dots and banners. DEPTH: power and curve aiming, defenders that move, a keeper who learns your side, target zones for bonus points, and a shot upgrade between levels."
}
for _k, _v in _IDENT.items():
    GENRE_BLUEPRINTS[_k] = GENRE_BLUEPRINTS.get(_k, "") + _v

_STORE_FEEL = (
    " STORE-QUALITY FEEL (the user asked for a game that looks like it came from an app store): every touch, tap and key press gives "
    "instant feedback within one frame (button press state, sound, particle, tiny scale pop); every state change has a transition "
    "(a 200-400ms fade or slide), never an abrupt swap; a proper win screen with stars, score, best and «المرحلة التالية», and a proper "
    "lose screen with «حاول تاني»; a pause overlay; and a small progress bar or stage dots. Polish the first five seconds: an animated "
    "title, a living background behind the menu, and a play button that pulses once. Keep it cheap: CSS and 2D canvas only, no "
    "shadowBlur in the loop, and the file must still generate in under 60 seconds."
)
GAME_SYSTEM = GAME_SYSTEM + _STORE_FEEL
GAME_EXTRAS = GAME_EXTRAS + _STORE_FEEL


# ---- professional specs (round 4) ----
_PRO_SPECS = {
    "platformer": ("PLATFORMER - PROFESSIONAL SPEC. PALETTE: warm sunset Cairo - sky #2B1B3D to #F2825B, sun glow #FFD08A, brick #8C3B2E with #C96A4B highlights, hero accent #29C7D6, hazard #E03B3B, shadow tone #3A2E5C. LIGHTING: one warm key light from the upper right, cool shadows, a soft elliptical shadow under every actor, a warm rim light on edges, dust motes drifting through the light. GROUND: tiled rooftops and street platforms with brick texture, a painted highlight along the top edge, a dark underside, satellite dishes, laundry lines and water tanks sitting on them, gaps that show the street far below. CHARACTERS: the hero is a compact silhouette with an oversized head and a cyan scarf that trails in 3-4 segments, a 4-frame run cycle with squash and stretch; enemies are instantly readable by shape and colour (spiky walker, wobbly jumper, flying diver) and flash for 250ms before they attack. CORE MECHANICS: run with acceleration and friction, variable-height jump (tap vs hold), coyote time, jump buffering, stomp to kill, side contact costs a heart, coins plus 3 keys per stage, moving platforms, springs, spikes and one-way ledges. WIN: all keys collected and the exit gate reached -> win screen with stars, score, best and \u00ab\u0627\u0644\u0645\u0631\u062d\u0644\u0629 \u0627\u0644\u062a\u0627\u0644\u064a\u0629\u00bb. LOSE: hearts reach zero -> lose screen with \u00ab\u062d\u0627\u0648\u0644 \u062a\u0627\u0646\u064a\u00bb and instant restart. FIRST 5 SECONDS: the title animates in over a living background (drifting clouds, swaying laundry), the play button pulses once; on start a 900ms stage card slides in and out and the hero drops onto the first platform with a dust puff. UPGRADES BETWEEN STAGES: pick one of three cards - double jump, +1 heart, faster run with a longer scarf."),
    "racing": ("RACING - PROFESSIONAL SPEC. PALETTE: neon night Cairo - asphalt #1B1E2E, lane paint #F5F0C8, kerbs red #E03B3B and white, neon pink #FF3D8B, cyan #29E0D6, sodium lamp #FFB347. LIGHTING: dark ambient, warm pools of light under each street lamp, headlight cones drawn as alpha gradients, tail-light glow, wet-asphalt reflection streaks. GROUND (never optional): the road is always explicitly drawn as a wide ribbon with grain texture, a scrolling dashed centre line, red/white kerbs, painted edge lines, and two parallax roadside strips of buildings, palms, barriers and crowd - a flat single-colour background behind the car is an automatic fail. CARS: pre-rendered top-down or pseudo-3D bodies with a body gradient, windshield light streak, visible wheels, headlights, brake lights and an elliptical shadow. CORE MECHANICS: accelerate, brake, steer with grip and a little drift, off-road slowdown, nitro that refills from pickups and burns for about 2 seconds, rivals that take racing lines, damage that slows the car after a hard hit, 3 laps with a lap counter, live position and lap time. WIN: finish the 3 laps in the top three or under the target lap time -> win screen. LOSE: the lap timer expires or three crashes -> lose screen with restart. FIRST 5 SECONDS: a 3-2-1 countdown with the camera sweeping the grid and engines revving, then the race starts with the speed readout already climbing. UPGRADES BETWEEN RACES: tyres (grip), engine (top speed), nitro tank (capacity)."),
    "shooter": ("SHOOTER - PROFESSIONAL SPEC. PALETTE: deep navy void #0B1026, city glow #FFB347 along the bottom, player white-blue #DCEBFF with #35E0FF engines, enemy magenta #FF3D8B, bullet cyan #7CF7FF, explosion #FFC46B. LIGHTING: a rim light on every enemy, pre-rendered radial glow sprites, star streaks, and a short scene-wide flash on every explosion. GROUND: a parallax skyline band that scrolls along the bottom with lit windows, and a starfield with soft nebula gradients above - never a single flat colour. SHIPS: the player ship is pre-rendered with a body gradient, cockpit glass with a diagonal streak, wing highlights and a flickering engine flame; four enemy silhouettes are visually distinct (darter, weaver, orbiter, gunner) with glowing outlines. CORE MECHANICS: analog movement plus fire, readable telegraphed bullets, power-ups (spread, rapid, shield, extra heart), a wave counter, rising density, and a boss every third wave with two visibly different phases and its own health bar. WIN: clear wave five and beat the boss -> win screen. LOSE: hearts reach zero -> lose screen with restart. FIRST 5 SECONDS: the ship flies in from the bottom with a trail, the wave banner slides across, and the first weak enemies arrive within two seconds. UPGRADES BETWEEN WAVES: choose one of spread shot, rapid fire, shield or an extra heart."),
    "puzzle": ("PUZZLE - PROFESSIONAL SPEC. PALETTE: deep indigo board #1A1436, faience blue #2E7DD1, gold #E8B84B, turquoise #29C7A8, terracotta #E2703A, plum #8B4A9C, cream glyphs #F5EEDC. LIGHTING: a soft radial glow behind the selected tile, a light streak across every match, small pop particles and a brief scale squash. GROUND: a board frame with a gold inlay and an inner shadow over a subtle stone texture, sitting on a living background (Nile water shimmer, palm silhouettes, slow dust). TILES: each tile is a rounded gem with a bevel highlight, a darker bottom edge and a hieroglyph face, so no tile is a flat rectangle. CORE MECHANICS: swap adjacent tiles, match 3 or more, cascades score extra, per-level objectives (reach a score, clear N of a colour, break blockers), locked and blocked tiles in later levels, a move counter, a power meter that fills and fires a special. WIN: the objective is met -> win screen with 1-3 stars. LOSE: moves run out -> lose screen with retry. FIRST 5 SECONDS: tiles fill the board in a wave, one valid move pulses as a hint, the goal card slides in. UPGRADES BETWEEN LEVELS: pick a power (clear a row, colour bomb, +3 moves)."),
    "chase": ("CHASE - PROFESSIONAL SPEC. PALETTE: moonlit alley - walls #141A2E with #2A3560 highlights, lantern light #FFC46B, wet stone #3B4A6B, player cyan #35E0FF, guard red #FF3B5C. LIGHTING: deep darkness with warm lantern pools, a fog haze layer, vision cones drawn as translucent red gradients with soft edges, a light trail behind the player. GROUND: maze tiles with stone texture, a lit top edge, a dark inner shadow, scattered props (crates, barrels, a cat), visible doors and hiding spots. CHARACTERS: the player is a bright silhouette with a 4-frame run and a trailing light; guards are a distinct shape with a patrol walk, an alert flash and a cone that follows them. CORE MECHANICS: navigate the maze, collect keys, open and reach the exit, dash with a cooldown, stamina that regenerates, hiding spots that break line of sight, guards that patrol and then hunt with simple pathfinding and get faster each stage. WIN: the exit is unlocked and reached -> win screen. LOSE: hearts run out -> caught screen with restart. FIRST 5 SECONDS: the camera reveals the map for a beat with the guard paths flashing, then the player drops in at the start with the exit highlighted. UPGRADES BETWEEN STAGES: shorter dash cooldown, +1 heart, faster sprint, or a map ping."),
    "towerdefense": ("TOWER DEFENSE - PROFESSIONAL SPEC. PALETTE: dusk delta - sand #E8C48A, road #C99A5B, water #2F6E8F, teal towers #2AA79B, gold #E8B84B, enemy red #E04B4B, night sky #3A2E5C. LIGHTING: a low warm sun with long shadows, tower range circles as soft translucent teal, muzzle flashes and glowing tracers. GROUND: a top-down grid with a clearly drawn enemy path (sandy road with stones and edges), textured grass tiles, build spots marked with dashed rings, and a base gate with a banner. UNITS: enemies are small readable units with a walking bob and a health bar above them; towers change shape and colour visibly at each of the 3 upgrade tiers. CORE MECHANICS: build three tower roles (fast single target, splash, slow field), upgrade or sell, a gold economy, wave HP and speed scaling, a wave preview, a 2x speed button, and a boss on the last wave. WIN: survive five waves -> win screen. LOSE: base hearts reach zero -> lose screen with restart. FIRST 5 SECONDS: the map is revealed with a slow pan, the path pulses once, and a \u00ab\u0627\u0628\u0646\u0650 \u0628\u0631\u062c\u0643\u00bb prompt points at the first build spot. UPGRADES BETWEEN STAGES: a global perk - gold bonus, faster fire, or an extra base heart."),
    "football": ("FOOTBALL - PROFESSIONAL SPEC. PALETTE: stadium night - pitch #1E7A3C with mowing stripes #248A45, floodlight #FFF6D8, net white #F2F2F2, crowd dots in team colours, ball #FFFFFF with a glow trail. LIGHTING: four floodlight cones from above drawn as soft gradients, long shadows stretching away from the lights, a bloom on the ball. GROUND: a pitch with mowing stripes, penalty box lines, a net drawn with real depth as a mesh, and animated crowd stands with banners behind the goal. CHARACTERS: a striker with a wind-up and kick animation, a keeper with three dive poses and a reaction time, defenders who slide in later levels. CORE MECHANICS: drag to set power and curve with a visible aim arrow and power meter, keeper guesses a side, target zones for bonus points, score and attempts counters, five levels with a faster keeper and smaller targets. WIN: reach the goal target -> win screen with stars. LOSE: attempts run out -> lose screen with retry. FIRST 5 SECONDS: the stadium lights flash on, the crowd roars, the ball is placed and the aim arrow pulses. UPGRADES BETWEEN LEVELS: shot power, curve, or extra attempts."),
}
GENRE_BLUEPRINTS.update(_PRO_SPECS)
_ACCEPTANCE = (" ACCEPTANCE RULES (a game that breaks any one of these is NOT finished and must not be returned): (1) the ground, road or pitch is always explicitly drawn with texture, edges and props - a flat single-colour background behind the action fails; (2) no single-colour screen anywhere: the menu, the HUD, the playfield and the game-over screen each carry a gradient, a pattern or props; (3) no overlay, title, hint or description text may cover the play area during play - intro cards fade in and are removed within 1.2 seconds; (4) every DOM lookup, classList, style and addEventListener call is null-safe; zero uncaught console errors after 10 seconds of play; (5) the complete loop works without a page reload: start screen -> play -> win state -> lose state -> restart; (6) controls respond on pointerdown and keyboard works on desktop; (7) the canvas draws within 1 second of pressing start and the file ends with </html>. ")
_SELFCHECK = (" SELF-CHECK BEFORE YOU ANSWER (mandatory, do it silently - never describe it): scan the code you just wrote and confirm each item EXISTS as real, working code; if any is missing, add it before finishing: a canvas with a resize handler; a requestAnimationFrame loop with delta time; pointer or touch handlers plus keyboard handlers; a start overlay whose button hides itself; a win state; a lose state; a restart path that resets score, health and level; a drawn ground/road layer; at least one parallax background layer; a particle array that is both updated and drawn; a score and a best score; a mute toggle; the stage table; and a final </html>. Count them; if the count is short, keep writing code until it is complete. FIRST-PASS QUALITY: you get ONE attempt, so plan before writing - list the entities, the state machine (menu, play, win, lose, paused) and the draw order (background, ground, actors, particles, HUD), then write complete code in one pass with no TODOs, stubs or placeholders.")
GAME_SYSTEM = GAME_SYSTEM + _ACCEPTANCE + _SELFCHECK
GAME3D_SYSTEM = GAME3D_SYSTEM + _ACCEPTANCE + _SELFCHECK
GAME_EXTRAS = GAME_EXTRAS + _ACCEPTANCE + _SELFCHECK


_START_FLOW_CODE = (
    " START FLOW REFERENCE IMPLEMENTATION (copy this pattern exactly - a broken start button is the single most common failure "
    "in this project): <div id=\"startScreen\" class=\"screen\"><h1>اسم اللعبة</h1><button id=\"startBtn\">ابدأ</button></div> ... "
    "var startScreen=document.getElementById('startScreen'); var state='menu'; "
    "function beginPlay(){ document.querySelectorAll('.screen').forEach(function(s){s.style.display='none';s.classList.add('hidden');}); "
    "state='play'; last=performance.now(); requestAnimationFrame(loop); } "
    "document.getElementById('startBtn').addEventListener('pointerdown',function(e){e.preventDefault();beginPlay();}); "
    "RULES: (1) beginPlay hides the start screen AND every other screen (stage select, pause, win, lose) in one call; "
    "(2) it sets the state to play and starts the loop with requestAnimationFrame if the loop is not already running; "
    "(3) the very first loop frame draws the whole level (map, road, board, actors) - never an empty frame; "
    "(4) if there is a stage-select screen, choosing a stage calls the SAME beginPlay; there must be exactly one function that "
    "starts play, and every button routes through it; (5) bind on pointerdown AND click so a synthetic click cannot be missed."
)
GAME_SYSTEM = GAME_SYSTEM + _START_FLOW_CODE
GAME3D_SYSTEM = GAME3D_SYSTEM + _START_FLOW_CODE
GAME_EXTRAS = GAME_EXTRAS + _START_FLOW_CODE


# ---- local two-player mode (round 5) ----
_TWO_PLAYER = (
    " LOCAL TWO-PLAYER MODE (mandatory in EVERY game - the owner asked for it by name: \u00ab\u0639\u0627\u064a\u0632 \u0644\u0639\u0628\u0647 \u0632\u064a \u0644\u0648\u0643\u0627\u0644\u00bb and then \u00ab\u0641\u064a \u0643\u0644 \u062d\u0627\u062c\u0647\u00bb). "
    "The start screen offers exactly two play buttons: \u00ab\u0644\u0627\u0639\u0628 \u0648\u0627\u062d\u062f\u00bb and \u00ab👥 \u0644\u0627\u0639\u0628\u064a\u0646 \u0639\u0644\u0649 \u0646\u0641\u0633 \u0627\u0644\u0645\u0648\u0628\u0627\u064a\u0644\u00bb. "
    "Both modes play the SAME game with the same art, effects, stages and sound; two-player is never a stripped-down version. "
    "SPLIT LAYOUT: in two-player the screen splits into two equal halves that never overlap. In portrait the halves are stacked - player 1 owns the "
    "TOP half, player 2 the BOTTOM half; in landscape they sit side by side. Each half is a complete miniature of the game with its own "
    "view/camera (or its own copy of the board), its own HUD line pinned to the top of that half (player name, live score, hearts or lives) "
    "and its own big thumb-sized on-screen controls at the bottom of that half that never cross the dividing line. Player 1 always has a cyan "
    "accent and player 2 an orange accent (HUD text, hero/ship/car outline, buttons) so nobody mixes up whose half is whose. "
    "CONTROLS: player 1 uses the controls inside their own half (desktop: W A S D plus F to act); player 2 uses the controls inside their own half "
    "(desktop: arrow keys plus Enter). Both players move and act at the same time, and a player's score, coins, goals, lives and combo change only "
    "from that player's own actions. "
    "WINNER: each player has their own visible numeric score in their own HUD. The round ends on the genre's own condition (see the genre rule) and "
    "then a result card announces the winner in big text - \u00ab\u0643\u0633\u0628 \u0627\u0644\u0644\u0627\u0639\u0628 \u0661\u00bb or \u00ab\u0643\u0633\u0628 \u0627\u0644\u0644\u0627\u0639\u0628 \u0662\u00bb or \u00ab\u062a\u0639\u0627\u062f\u0644\u00bb - with both final scores and "
    "\u00ab\u062a\u0627\u0646\u064a\u00bb plus \u00ab\u0627\u0644\u0642\u0627\u0626\u0645\u0629\u00bb buttons. The result card appears only after play stops, never over live play. "
    "CODE BUDGET PRIORITY: if space runs short, drop an extra stage or extra decoration - never the two-player mode and never the result card. "
    "SINGLE PLAYER STAYS EXACTLY AS SPECIFIED: \u00ab\u0644\u0627\u0639\u0628 \u0648\u0627\u062d\u062f\u00bb is the full-screen game described above, unchanged, with the same HUD and controls as before."
)
GAME_SYSTEM = GAME_SYSTEM + _TWO_PLAYER
GAME_EXTRAS = GAME_EXTRAS + _TWO_PLAYER

_TWO_PLAYER_PAD = (
    " TWO-PLAYER INPUT REFERENCE IMPLEMENTATION (copy this pattern exactly - a missing second-player pad is the single most common failure): "
    "each half carries its own visible control pad inside it, for example <div id=\"p1pad\" class=\"pad\"><button data-k=\"left\">\u25c0</button><button data-k=\"right\">\u25b6</button><button data-k=\"act\">🔥</button></div> "
    "and the same block with id=\"p2pad\" for the second player, plus a jump/fire/confirm button where the genre needs one. Style each pad position:absolute with a high z-index inside its own half: "
    "in portrait #p1pad sits at the bottom of the TOP half and #p2pad at the bottom of the BOTTOM half; in landscape they sit at the bottom of the left and right halves. "
    "Bind every pad button with pointerdown/pointerup/pointercancel/pointerleave that set that player's OWN input flags (inputs.p1 / inputs.p2) and never the other player's. "
    "KEYBOARD: player 1 is w/a/s/d plus f (or space); player 2 is ArrowUp/ArrowLeft/ArrowRight/ArrowDown plus Enter. Never map a player to number keys. "
    "MOVEMENT: player 1's update reads only inputs.p1 and player 2's update reads only inputs.p2 - pressing one pad must never move the other player. "
    "DRAW: every frame each half draws its own complete scene (its own background, ground/road/board, actors and particles); an empty or single-colour half is a fail. "
    "FIT: on a 360px-wide portrait phone each half is only about 180px tall, so keep the pads compact (about 44px buttons), half-transparent and never on top of the HUD line. "
    "TWO-PLAYER SELF-CHECK BEFORE YOU ANSWER (silent, count each one in your code): (a) the 2P button starts the split layout and hides the start screen; (b) two separate canvases or two separate board copies exist and both draw every frame; "
    "(c) two separate visible control pads exist, one inside each half; (d) player 1 input moves player 1 only and player 2 input moves player 2 only; (e) both score readouts exist and each changes only from that player's own actions; "
    "(f) the end of the round shows the winner card with both scores and a working replay button. If any item is missing, add it before returning the file."
)
GAME_SYSTEM = GAME_SYSTEM + _TWO_PLAYER_PAD
GAME_EXTRAS = GAME_EXTRAS + _TWO_PLAYER_PAD

_TWO_PLAYER_HARD = (
    " TWO-PLAYER HARD RULES (breaking any one of them means the game is not finished): "
    "(1) the 2P button switches the layout in that same click - the start screen disappears and BOTH halves, with BOTH HUDs and BOTH control pads, are on screen at once, with no extra start click needed; "
    "(2) the two halves together fill 100% of the viewport: in portrait the top half is the first 50% of the height and the bottom half the second 50%, each canvas sized width:100% and height:50% and display:block - no empty band, no small game floating in the middle; "
    "(3) in 2P mode every single-player overlay is gone: no shop, no upgrade picker, no stage card and no pause panel over the halves unless a player opened it; "
    "(4) if the genre normally shows a ready or stage screen, that screen is drawn INSIDE each half, never over the whole page."
)
GAME_SYSTEM = GAME_SYSTEM + _TWO_PLAYER_HARD
GAME_EXTRAS = GAME_EXTRAS + _TWO_PLAYER_HARD

_TWO_PLAYER_GENRE = {
    "platformer": (" TWO-PLAYER PLATFORMER: each half shows the same stage with its own hero; both run and jump at the same time with their own controls; coins and keys count per player; a player who reaches the exit gate freezes in a \u00ab\u062e\u0644\u0635\u00bb pose while the other keeps playing; the round ends when both are done or the 90-second round timer runs out, and the player with more coins wins (on a tie, the one who finished first)."),
    "racing": (" TWO-PLAYER RACE: two independent roads in the two halves, each with its own car, lap counter and lap time; both race the same 3 laps simultaneously; the first to finish all laps wins, and if the 120-second round timer ends first the player with more completed laps wins (then the shorter lap time)."),
    "shooter": (" TWO-PLAYER SHOOTER: each half is its own sky with its own ship and its own wave spawns; both fire at once; every kill, pickup and combo counts for the player who made it; when the last wave is cleared or the 120-second round timer ends, the higher score wins."),
    "puzzle": (" TWO-PLAYER PUZZLE - turn-based on ONE shared board (the exception to the split): one board with a score counter on each side of the HUD; players alternate and the active side glows with \u00ab\u062f\u0648\u0631 \u0627\u0644\u0644\u0627\u0639\u0628 \u0661\u00bb or \u00ab\u062f\u0648\u0631 \u0627\u0644\u0644\u0627\u0639\u0628 \u0662\u00bb; points from a move belong to the player who made it; after 12 moves each the higher score wins, and an invalid swap does not use up the turn."),
    "chase": (" TWO-PLAYER CHASE: each half has its own copy of the maze with its own runner, keys and pursuers; the first runner to unlock and reach the exit wins; if the 90-second round timer ends first, the player with more keys wins."),
    "towerdefense": (" TWO-PLAYER TOWER DEFENSE: each half has its own base, gold, build spots and towers, and the same waves attack both halves; building and upgrading only happen inside your own half; a player whose base falls is out (\u00ab\u0642\u0627\u0639\u062f\u062a\u0643 \u0648\u0642\u0639\u062a\u00bb) and the round ends when one base falls or after wave 5, and the player with more base health wins (then more gold)."),
    "football": (" TWO-PLAYER FOOTBALL - penalty shootout on one goal (the exception to the split): both halves show the same goal from the same angle; the players alternate 5 shots each with the active shooter named on screen; each player's goals are counted separately and after 5 shots each the higher count wins (sudden death on a tie)."),
}
for _k, _v in _TWO_PLAYER_GENRE.items():
    GENRE_BLUEPRINTS[_k] = GENRE_BLUEPRINTS.get(_k, "") + _v

GENRE_BLUEPRINTS["platformer"] = GENRE_BLUEPRINTS["platformer"] + (
    " DRAW THE LEVEL IN BOTH HALVES: write the level drawing as one function drawWorld(ctx, state, camera) and call it once per half with that half own canvas, camera and hero - if the tiles, platforms, coins and enemies are drawn on only one canvas the other half stays empty and the game fails."
)

_TWO_PLAYER_STACK = (
    " PORTRAIT STACKING (mandatory): when the viewport is taller than it is wide the two halves are stacked vertically - the split container uses display:flex; flex-direction:column and each half flex:1 1 50%; min-height:0; width:100% - and only when the viewport is wider than tall do they sit side by side with flex-direction:row. A portrait phone must never receive two halves side by side, and the playfield must never end halfway down the screen."
)
GAME_SYSTEM = GAME_SYSTEM + _TWO_PLAYER_STACK
GAME_EXTRAS = GAME_EXTRAS + _TWO_PLAYER_STACK
