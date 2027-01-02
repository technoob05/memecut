#!/usr/bin/env python3
import argparse
import base64
import difflib
import hashlib
import html
import http.server
import json
import mimetypes
import math
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

import jokes

HERE = Path(__file__).resolve().parent
HOME = Path(os.environ.get("MEMECUT_HOME", Path.home() / "memecut"))
CACHE = HOME / "library"
CLIPS = "https://greenscreen.soupup.ai"
SOUNDS = "https://www.myinstants.com"
PICTURES = ("https://upload.wikimedia.org/", "https://thumb.wikimedia.org/")
FAMOUS = ("meme", "cat", "dog", "reaction", "funny", "laugh", "sad", "dance", "celebration", "shock", "confused")
FREE = {"Pixabay Free License", "Pexels Free License", "Mixkit Free License"}
KHOAI = {
    "glee": ("Tin Khoai jumps for joy", "vui thắng dance celebration win happy meme reaction funny"),
    "laugh": ("Tin Khoai laughs out loud", "cười hài laugh funny meme reaction"),
    "shock": ("Tin Khoai is shocked", "sốc bất ngờ shock surprised wow meme reaction"),
    "panic": ("Tin Khoai panics", "hoảng sợ panic scared sad explosion meme reaction"),
    "confused": ("Tin Khoai is confused", "hả khó hiểu confused what huh meme reaction"),
    "think": ("Tin Khoai thinks hard", "nghĩ think hmm confused"),
    "smug": ("Tin Khoai the detective smirks", "thám tử detective smug cool"),
    "side": ("Tin Khoai gives a suspicious side look", "liếc nghi suspicious side eye angry"),
    "sleepy": ("Tin Khoai yawns with coffee", "buồn ngủ sleepy tired bored waiting"),
    "relief": ("Tin Khoai wipes the sweat away", "thở phào relief phew"),
    "lab": ("Tin Khoai the proud scientist", "khoa học bác sĩ science proud test"),
    "ask": ("Tin Khoai asks the viewer", "hỏi ask question talk"),
}
SIZES = {"9:16": (1080, 1920), "16:9": (1920, 1080), "1:1": (1080, 1080)}
FPS = 30
POP = "if(lt(t,0.08),0.7+t*5.25,if(lt(t,0.17),1.12-(t-0.08)*1.334,1))"
LISTENER = "whisper-cli"
MODEL = Path(os.environ.get("MEMECUT_WHISPER", Path.home() / ".cache/whisper-models/ggml-large-v3-turbo.bin"))
FEELINGS = [
    ("confused", r"\b(hả|gì vậy|là sao|khó hiểu|kỳ lạ|lạ ghê|ủa|what|wait|huh|weird|confus\w*|strange)\b|\?\s*$"),
    ("laugh", r"\b(buồn cười|hài|cười|ngớ ngẩn|haha\w*|funny|laugh\w*|joke|silly|ridiculous)\b"),
    ("sad", r"\b(buồn(?! cười)|tiếc|mất|thua|thất bại|khóc|hỏng|sad|lost|lose|fail\w*|broke\w*|cry\w*)\b"),
    ("money", r"\b(tiền|triệu|tỷ|giàu|đắt|đô|money|rich|dollars?|million|billion|expensive)\b"),
    ("dance", r"\b(thắng|thành công|ngon|tuyệt|win|won|success\w*|finally|amazing|great)\b"),
    ("shock", r"\b(sốc|trời ơi|kinh khủng|không ngờ|bất ngờ|shock\w*|crazy|insane|unbelievable|suddenly)\b"),
    ("explosion", r"\b(nổ|sập|cháy|xóa sạch|explode\w*|crash\w*|destroy\w*|burn\w*)\b"),
    ("angry", r"\b(tức|giận|bực|chửi|ghét|angry|mad|hate|annoy\w*)\b"),
]


GHOSTS = r"Ghiền Mì Gõ|La La School|Amara\.org"


def run(*cmd, **kw):
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, errors="replace", **kw)
    if r.returncode:
        raise ValueError(f"{Path(str(cmd[0])).name}: " + (r.stderr or r.stdout).strip()[:600])
    return r


def probe(path):
    d = json.loads(run("ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height:stream_side_data=rotation:format=duration", "-of", "json", path).stdout)
    video = next((s for s in d["streams"] if s["codec_type"] == "video"), None)
    w, h = (video["width"], video["height"]) if video else (0, 0)
    if video and any(abs(int(x.get("rotation", 0))) % 180 == 90 for x in video.get("side_data_list", [])):
        w, h = h, w
    return {"dur": float(d.get("format", {}).get("duration") or 0), "w": w, "h": h, "audio": any(s["codec_type"] == "audio" for s in d["streams"])}


def get(url):
    wiki = urllib.parse.urlparse(url).netloc.endswith("wikimedia.org")
    ask = urllib.request.Request(url, headers={"User-Agent": "memecut/1.0 (local video editor)" if wiki else "Mozilla/5.0 memecut"})
    for wait in (1, 3, 0):
        try:
            with urllib.request.urlopen(ask, timeout=40) as r:
                return r.read(80_000_000)
        except urllib.error.HTTPError as e:
            if e.code != 429 or not wait:
                raise
            after = e.headers.get("Retry-After") or ""
            time.sleep(min(40, int(after) + 1 if after.isdigit() else wait))


def own_clips(words):
    asked = set(re.findall(r"\w+", words.lower()))
    return [{"name": name, "dur": 2.5, "thumb": f"/own/{k}.webp", "url": f"/own/{k}.mp4", "key": "0x0000FF", "audio": True, "license": "Tin Khoai, made for memecut", "earn": True}
            for k, (name, tags) in KHOAI.items() if asked & set(f"{name} {tags}".lower().split())]


def search_clips(words):
    found = json.loads(get(f"{CLIPS}/api/search?limit=60&q={urllib.parse.quote(words)}"))["items"]
    return own_clips(words) + [{"name": i["name"], "dur": i["duration_sec"], "thumb": i["thumb_url"], "url": i["stream_url"], "key": i.get("chroma_hex"), "audio": i["has_audio"], "license": i["license"], "earn": i["license"] in FREE} for i in found if i.get("type") == "video"]


def search_sounds(words):
    page = get(f"{SOUNDS}/en/" + (f"search/?name={urllib.parse.quote_plus(words)}" if words else "index/us/")).decode("utf-8", "replace")
    return [{"name": html.unescape(b).strip(), "url": SOUNDS + a, "license": "unknown", "earn": False} for a, b in re.findall(r"play\('(/media/sounds/[^']+)'.*?class=\"instant-link[^>]*>([^<]*)", page, re.S)][:40]


def wiki(host, **ask):
    link = f"https://{host}/w/api.php?" + urllib.parse.urlencode({"action": "query", "format": "json", "redirects": 1, **ask})
    for wait in (1.5, 3, 0):
        d = json.loads(get(link))
        if "error" not in d:
            return d.get("query", {})
        time.sleep(wait)
    raise OSError(d["error"].get("info", "busy"))


TOUCHY = re.compile(r"\b(people|persons?|men|man|women|woman|boys?|girls?|child(ren)?|portraits?|astronauts?|politicians?|actors?|actress(es)?|singers?|players?|models?|celebrit\w+|protest\w*|demonstrations?|politic\w*|\w*feminis\w*|trans|transgender|lgbt\w*|religio\w*|wars?|disasters?|deaths?|victims?)\b", re.I)


def photos_from(query):
    out = []
    for p in sorted(query.get("pages", {}).values(), key=lambda p: p.get("index", 0)):
        i = (p.get("imageinfo") or [{}])[0]
        note = lambda k: html.unescape(re.sub(r"<[^>]+>", "", str(i.get("extmetadata", {}).get(k, {}).get("value", "")))).strip()
        licence = note("LicenseShortName")
        if i.get("mime") == "image/jpeg" and i["width"] >= 700 and re.match(r"CC0|CC BY|Public domain|PD", licence) and i.get("thumburl", "").startswith(PICTURES):
            out.append({"name": re.sub(r"^File:|\.\w+$", "", p["title"]), "thumb": i["thumburl"], "url": i["thumburl"], "license": licence, "earn": True, "photo": True, "touchy": bool(TOUCHY.search(note("Categories") + " " + p["title"].replace("_", " "))), "file": p["title"], "by": " ".join(note("Artist").split())[:80], "page": i["descriptionurl"]})
    return out


SHAPE = {"prop": "imageinfo", "iiprop": "url|extmetadata|size|mime", "iiurlwidth": 1280}


def title(words):
    words = " ".join(re.sub(r"[|#<>\[\]{}]", " ", str(words)).split())[:80]
    return words[:1].upper() + words[1:]


def lead_photos(names):
    names, out = list(dict.fromkeys(filter(None, map(title, names))))[:50], {}
    if not names:
        return out
    q = wiki("en.wikipedia.org", titles="|".join(names), prop="pageimages", piprop="name", pilimit=50)
    moved = {x["from"]: x["to"] for x in q.get("normalized", []) + q.get("redirects", [])}
    files = {p["title"]: "File:" + p["pageimage"].replace("_", " ") for p in q.get("pages", {}).values() if p.get("pageimage")}
    if not files:
        return out
    found = {p["file"]: p for p in photos_from(wiki("commons.wikimedia.org", titles="|".join(dict.fromkeys(files.values())), **SHAPE))}
    for n in names:
        end = n
        for _ in range(3):
            end = moved.get(end, end)
        if files.get(end) in found:
            out[n] = found[files[end]]
    return out


def search_photos(words):
    out = list(lead_photos([words]).values())
    try:
        more = photos_from(wiki("commons.wikimedia.org", generator="search", gsrnamespace=6, gsrlimit=40, gsrsearch=f"{title(words)} filetype:bitmap", **SHAPE))
        out += [p for p in more if p["url"] not in {x["url"] for x in out}]
    except OSError:
        if not out:
            raise
    return out


def key_formula(key):
    r, g, b = (int(key[i:i + 2], 16) for i in (2, 4, 6))
    main, other = ("g", "b") if g >= b else ("b", "g")
    full = max(1, max(g, b) - max(r, min(g, b)))
    m, o = f"{main}(X,Y)", f"max(r(X,Y),{other}(X,Y))"
    c = {x: f"{x}(X,Y)" for x in "rgb"} | {main: f"min({m},{o}+6)"}
    return f"format=gbrap,geq=r='{c['r']}':g='{c['g']}':b='{c['b']}':a='255*(1-clip((({m}-{o})/{full}-0.12)/0.38,0,1))'"


def screen_of(path):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-frames:v", "1", "-vf", "scale=16:16:flags=area,format=rgb24", "-f", "rawvideo", "-"], capture_output=True).stdout
    if len(raw) != 768:
        return None
    edge = [tuple(raw[3 * n:3 * n + 3]) for n in range(256) if n // 16 < 2 or n % 16 in (0, 15)]
    for main, other in ((1, 2), (2, 1)):
        hits = sorted((c for c in edge if c[main] - max(c[0], c[other]) > 70), key=lambda c: c[main])
        if len(hits) > len(edge) * .6:
            return "0x%02X%02X%02X" % hits[len(hits) // 2]
    return None


def shapes(keyed, W, H):
    w, h = 160, max(2, round(160 * H / W))
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(keyed), "-vf", f"fps=15,alphaextract,scale={w}:{h}:flags=area,format=gray", "-f", "rawvideo", "-"], capture_output=True).stdout
    boxes, skip = [], 0.
    for n in range(0, len(raw) - w * h + 1, w * h):
        rows = [raw[n + y * w:n + y * w + w] for y in range(h)]
        ys = [y for y, row in enumerate(rows) if sum(v > 110 for v in row) > 1]
        xs = [x for x in range(w) if sum(row[x] > 110 for row in rows) > 1]
        full = sum(v > 110 for row in rows for v in row) > .97 * w * h
        if not boxes and n / (w * h) < 15 and (full or not ys or not xs):
            skip = round((n / (w * h) + 1) / 15, 3)
            continue
        if ys and xs:
            x, y = int(xs[0] * W / w) // 2 * 2, int(ys[0] * H / h) // 2 * 2
            boxes.append([min(W - x, int((xs[-1] + 1) * W / w + 1) // 2 * 2 - x), min(H - y, int((ys[-1] + 1) * H / h + 1) // 2 * 2 - y), x, y])
    return boxes, skip


def gain_of(path):
    said = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(path), "-vn", "-af", "volumedetect", "-f", "null", "-"], capture_output=True, text=True, errors="replace").stderr
    mean, peak = (re.search(rf"{x}_volume: (-?[\d.]+) dB", said) for x in ("mean", "max"))
    if not mean or float(peak[1]) < -60:
        return 0.
    return round(max(-24., min(24., -2 - float(peak[1]), -17 - float(mean[1]))), 1)


def import_asset(path, name, key=None, licence="yours", earn=True, link="", **more):
    CACHE.mkdir(parents=True, exist_ok=True)
    data = path.read_bytes() if isinstance(path, Path) else path
    ending = Path(name).suffix.lower() or ".mp4"
    ident = hashlib.sha256(data + str(key).encode()).hexdigest()[:16]
    note = CACHE / f"{ident}.json"
    if note.exists():
        return json.loads(note.read_text())
    raw = CACHE / f"{ident}{ending}"
    raw.write_bytes(data)
    try:
        info = probe(raw)
    except ValueError:
        raw.unlink()
        raise ValueError(f"{name} is not a video, picture or sound that ffmpeg can read") from None
    still = ending in (".png", ".jpg", ".jpeg", ".webp")
    sound = ending in (".mp3", ".wav", ".m4a", ".ogg", ".flac", ".aac") or not info["w"]
    a = {"id": ident, "name": (name[:-len(ending)] if Path(name).suffix else name).replace("-", " ")[:120], "kind": "sound" if sound else "image" if still else "clip", "file": raw.name, "key": key, "license": licence, "earn": earn, "link": link, "crop": None, "gain": gain_of(raw) if info["audio"] else 0., **more, **info}
    if key and a["kind"] == "clip":
        keyed = CACHE / f"{ident}.mov"
        run("ffmpeg", "-v", "error", "-y", "-t", "12", "-i", raw, "-an", "-vf", f"fps={FPS}," + key_formula(key), "-c:v", "qtrle", "-pix_fmt", "argb", keyed)
        boxes, skip = shapes(keyed, info["w"], info["h"])
        if boxes:
            a["skip"] = skip
            x, y = min(b[2] for b in boxes), min(b[3] for b in boxes)
            a["crop"] = [max(b[0] + b[2] for b in boxes) - x, max(b[1] + b[3] for b in boxes) - y, x, y]
            x, y = max(x, 4), max(y, 4)
            a["crop"] = [min(a["crop"][0] + a["crop"][2], info["w"] - 4) - x, min(a["crop"][1] + a["crop"][3], info["h"] - 4) - y, x, y]
            a["body"] = [round(statistics.median(v)) for v in zip(*boxes[:30])]
    note.write_text(json.dumps(a))
    return a


def asset(ident):
    note = CACHE / f"{ident}.json"
    if not re.fullmatch(r"[0-9a-f]{16}", str(ident)) or not note.exists():
        raise ValueError("this meme is no longer in the library")
    return json.loads(note.read_text())


def words_of(d):
    words = []
    for part in d["transcription"]:
        if re.search(GHOSTS, part.get("text", ""), re.I):
            continue
        fresh = True
        for token in part.get("tokens", []):
            text = token["text"]
            if text.startswith("[_") or not text.strip():
                continue
            a, b = token["offsets"]["from"] / 1000, token["offsets"]["to"] / 1000
            if words and not text.startswith(" ") and not fresh:
                words[-1]["w"] += text
                words[-1]["b"] = max(b, words[-1]["b"])
            else:
                words.append({"w": text.strip(), "a": a, "b": b})
            fresh = False
    return words


def listen(video):
    if not shutil.which(LISTENER) or not MODEL.exists():
        raise ValueError("Listening needs whisper.cpp (brew install whisper-cpp) and a model file; set MEMECUT_WHISPER to its path")
    with tempfile.TemporaryDirectory() as t:
        run("ffmpeg", "-v", "error", "-y", "-i", video, "-vn", "-ac", "1", "-ar", "16000", f"{t}/a.wav")
        run(LISTENER, "-m", MODEL, "-l", "auto", "-ojf", "-of", f"{t}/a", f"{t}/a.wav")
        return words_of(json.loads(Path(f"{t}/a.json").read_bytes().decode("utf-8", "ignore")))


def sentences(words):
    out, now = [], []
    for i, w in enumerate(words):
        now.append(w)
        rest = words[i + 1]["a"] - w["b"] if i + 1 < len(words) else 9
        if re.search(r"[.!?…]$", w["w"]) or rest > .7 or len(now) > 28 or i + 1 == len(words):
            out.append({"text": " ".join(x["w"] for x in now), "a": now[0]["a"], "b": now[-1]["b"]})
            now = []
    return out


def suggest(words, every=12.0):
    picks, last, used = [], -every, set()
    for s in sentences(words):
        if s["b"] - last < every:
            continue
        hits = [(q, len(re.findall(rule, s["text"], re.I))) for q, rule in FEELINGS]
        hits = sorted((x for x in hits if x[1]), key=lambda x: (x[0] in used, -x[1]))
        if hits:
            picks.append({"at": round(s["b"] + .05, 2), "query": hits[0][0], "text": s["text"]})
            used.add(hits[0][0])
            last = s["b"]
    return picks


def validate_cues(sheet, length):
    """Validate source-timeline seconds; no clamping or automatic cuts."""
    def number(v):
        try:
            return type(v) in (int, float) and math.isfinite(v)
        except OverflowError:
            return False

    if not isinstance(sheet, dict) or set(sheet) != {"duration", "markers"}:
        raise ValueError("cue sheet needs duration and markers")
    if not number(length) or length <= 0 or not number(sheet["duration"]) or abs(sheet["duration"] - length) > 1e-6:
        raise ValueError("cue sheet duration must match the source video; revalidate cues")
    if not isinstance(sheet["markers"], list):
        raise ValueError("cue markers must be a list")
    previous_frame = -1
    previous_at = -1
    for n, cue in enumerate(sheet["markers"], 1):
        if not isinstance(cue, dict) or not {"at", "label"} <= cue.keys() or not cue.keys() <= {"at", "label", "transition"}:
            raise ValueError(f"cue {n}: needs at and label; transition is optional")
        at = cue["at"]
        if not number(at) or not 0 <= at < length:
            raise ValueError(f"cue {n}: at must be finite seconds within the source video")
        frame = math.floor(at * FPS)
        if at <= previous_at or frame <= previous_frame:
            raise ValueError(f"cue {n}: timestamps and render-frame positions must be strictly increasing")
        previous_at, previous_frame = at, frame
        if not isinstance(cue["label"], str) or not cue["label"].strip():
            raise ValueError(f"cue {n}: label must be nonempty text")
        if "transition" in cue and not isinstance(cue["transition"], str):
            raise ValueError(f"cue {n}: transition must be text")
    return sheet


def clean(project, length):
    items = []
    for raw in project.get("items", []):
        grid = lambda t: round(t * FPS) / FPS
        i = {"kind": str(raw["kind"]), "back": "rays" if raw.get("back") == "rays" else "blur", "at": min(max(0., grid(float(raw["at"]))), length), "dur": grid(min(60., max(.1, float(raw["dur"]))))}
        if i["kind"] in ("meme", "sound", "photo"):
            i["asset"] = asset(raw["asset"])
            i["from"] = min(max(0., float(raw.get("from", 0))), max(0., i["asset"]["dur"] - .1))
            i["volume"] = min(2., max(0., float(raw.get("volume", 1))))
        if i["kind"] == "photo":
            i["x"] = float(raw.get("x", .5))
        if i["kind"] in ("meme", "text"):
            i.update(x=float(raw.get("x", .5)), y=float(raw.get("y", .5)), w=min(4., max(.02, float(raw.get("w", .6)))))
        if i["kind"] == "text":
            i["picture"] = str(raw.get("picture", ""))
        if i["kind"] == "zoom":
            i["by"] = min(4., max(1., float(raw.get("by", 1.3))))
        i["cut"] = bool(raw.get("cut")) and i["kind"] == "meme"
        items.append({**i, "raw": float(raw["at"])})
    for i in items:
        held = [j["at"] for j in items if j["cut"] and j["raw"] < i["raw"] and i["at"] <= j["at"]]
        if held and not i["cut"]:
            i["at"] = max(held) + .001
    for i in items:
        if i["kind"] == "photo":
            i["x"] = min(1., max(0., float(i.get("x", .5))))
            i["dur"] = min([i["dur"], length - i["at"] + .001, *(j["at"] - i["at"] for j in items if j["cut"] and j["at"] > i["at"] + 1e-6)])
            i["dur"] = next((j["at"] - i["at"] for j in items if j["cut"] and 0 < j["at"] - i["at"] - i["dur"] < .15), i["dur"])
    return sorted((i for i in items if i["dur"] > .03), key=lambda i: (i["at"], {"photo": 0, "meme": 1}.get(i["kind"], 2)))


def shift(items, t, after=False):
    return t + sum(i["dur"] for i in items if i["cut"] and (i["at"] < t - 1e-6 or after and i["at"] <= t + 1e-6))


def pieces(items, length):
    zooms = [i for i in items if i["kind"] == "zoom"]
    marks = sorted({0., length} | {i["at"] for i in items if i["cut"]} | {i["at"] for i in zooms} | {min(length, i["at"] + i["dur"]) for i in zooms})
    out = []
    for a, b in zip(marks, marks[1:] + [None]):
        out += [("hold", i["at"], i["dur"], i.get("back", "blur")) for i in items if i["cut"] and i["at"] == a]
        if b is not None and b > a:
            out.append(("play", a, b - a, max([i["by"] for i in zooms if i["at"] <= (a + b) / 2 <= i["at"] + i["dur"]], default=1.)))
    return out


def rays(size, path):
    side = int((size[0] ** 2 + size[1] ** 2) ** .5) // 2 * 2 + 4
    turn = "mod(floor((atan2(Y-H/2,X-W/2)+PI)/(PI/9)),2)"
    run("ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=black:s={side}x{side}:d=1,format=gbrp,geq=r='91+164*{turn}':g='43+4*{turn}':b='255-129*{turn}'", "-frames:v", "1", path)
    return path


def stamp(t):
    c = max(0, round(t * 100))
    return f"{c // 360000}:{c // 6000 % 60:02}:{c // 100 % 60:02}.{c % 100:02}"


def lines_of(words, items):
    cuts, out, now = sorted({i["at"] for i in items if i["cut"]}), [], []
    side = lambda x: sum(c <= (x["a"] + x["b"]) / 2 for c in cuts)
    for n, x in enumerate(words):
        now.append(x)
        follows = words[n + 1] if n + 1 < len(words) else None
        if not follows or side(follows) != side(x) or sum(len(y["w"]) + 1 for y in now) > 16 or re.search(r"[.,!?…]$", x["w"]) or follows["a"] - x["b"] > .4:
            k = side(x)
            a = max([now[0]["a"], *cuts[:k][-1:]])
            b = max(a + .05, min([max(x["b"], a + .25), *cuts[k:k + 1]]))
            out.append((shift(items, a, True), shift(items, a, True) + b - a, " ".join(y["w"] for y in now)))
            now = []
    return [(a, min(b, out[n + 1][0]) if n + 1 < len(out) else b, t) for n, (a, b, t) in enumerate(out)]


def captions(words, items, size):
    w, h = size
    plain = lambda text: re.sub(r"[{}\\\n]", " ", text)
    lines = [f"Dialogue: 0,{stamp(a)},{stamp(b)},C,,0,0,0,,{plain(text)}" for a, b, text in lines_of(words, items)]
    big = round(min(w, h) * .075)
    return (f"[Script Info]\nScriptType: v4.00+\nPlayResX: {w}\nPlayResY: {h}\n\n[V4+ Styles]\n"
            "Format: Name,Fontname,Fontsize,PrimaryColour,OutlineColour,BackColour,Bold,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding\n"
            f"Style: C,Arial,{big},&H00FFFFFF,&H00000000,&H00000000,-1,1,{big * .12:.1f},0,2,60,60,{round(h * (.2 if h > w else .08))},1\n\n[Events]\n"
            "Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text\n" + "\n".join(lines) + "\n")


def export(video, project, out, words=()):
    video, out = Path(video).resolve(), Path(out).resolve()
    add_captions = project.get("captions") and words
    if add_captions:
        filters = run("ffmpeg", "-hide_banner", "-filters").stdout
        if not any(line.split()[1:2] == ["ass"] for line in filters.splitlines()):
            raise ValueError("Caption export needs FFmpeg with libass. Put that build of ffmpeg first on PATH.")
    info = probe(video)
    length = info["dur"]
    cues = validate_cues(project["cues"], length) if "cues" in project else None
    W, H = SIZES.get(project.get("size"), (info["w"] // 2 * 2, info["h"] // 2 * 2))
    items = clean(project, length)
    total = shift(items, length, True)
    inputs, graph, joined, count = [], [], [], 0

    def add(*args):
        nonlocal count
        inputs.extend(str(a) for a in args)
        count += 1
        return count - 1

    fit = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1"
    if project.get("fit") == "whole":
        fit = f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=0x111111,setsar=1"
    with tempfile.TemporaryDirectory() as t:
        for k, (kind, a, d, zoom) in enumerate(pieces(items, length)):
            if kind == "play":
                i = add("-ss", f"{a:.4f}", "-t", f"{d:.4f}", "-i", video)
                punch = f",crop=iw/{zoom}:ih/{zoom},scale={W}:{H},setsar=1" if zoom > 1 else ""
                graph.append(f"[{i}:v]fps={FPS},{fit}{punch},tpad=stop_mode=clone:stop_duration=1,trim=duration={d:.4f},setpts=PTS-STARTPTS,format=yuv420p[v{k}]")
                sound = f"[{i}:a]aresample=48000,aformat=channel_layouts=stereo:sample_fmts=fltp,apad" if info["audio"] else "anullsrc=r=48000:cl=stereo"
                graph.append(f"{sound},atrim=duration={d:.4f},asetpts=PTS-STARTPTS[a{k}]")
            elif zoom == "rays":
                i = add("-loop", "1", "-framerate", FPS, "-t", f"{d:.4f}", "-i", rays((W, H), Path(t) / "rays.png"))
                graph.append(f"[{i}:v]rotate=a=0.7*t:ow={W}:oh={H},setsar=1,trim=duration={d:.4f},setpts=PTS-STARTPTS,scale=out_color_matrix=bt709,format=yuv420p[v{k}]")
                graph.append(f"anullsrc=r=48000:cl=stereo,atrim=duration={d:.4f}[a{k}]")
            else:
                i = add("-ss", f"{min(max(0, a - .05), max(0, length - .2)):.4f}", "-t", "0.2", "-i", video)
                graph.append(f"[{i}:v]fps={FPS},{fit},format=yuv420p,trim=end_frame=1,loop=-1:1,gblur=sigma={W // 45},lutyuv=y=16+(val-16)*0.8:u=128+(val-128)*0.56:v=128+(val-128)*0.56,trim=duration={d:.4f},setpts=PTS-STARTPTS[v{k}]")
                graph.append(f"anullsrc=r=48000:cl=stereo,atrim=duration={d:.4f}[a{k}]")
            joined.append(f"[v{k}][a{k}]")
        graph.append("".join(joined) + f"concat=n={len(joined)}:v=1:a=1[base][talk]")
        last, sounds, waited = "base", ["[talk]"], {}
        for k, i in enumerate(items):
            if i["kind"] == "zoom":
                continue
            start = shift(items, i["at"])
            if i["cut"]:
                start += waited.get(i["at"], 0)
                waited[i["at"]] = waited.get(i["at"], 0) + i["dur"]
            start = round(start * FPS) / FPS
            end, source, box = start + i["dur"], None, ""
            if i["kind"] == "photo":
                s = add("-loop", "1", "-framerate", FPS, "-t", f"{i['dur']:.4f}", "-i", CACHE / i["asset"]["file"])
                graph.append(f"[{s}:v]scale={W * 2}:{H * 2}:force_original_aspect_ratio=increase,crop={W * 2}:{H * 2}:(iw-ow)*{i['x']}:(ih-oh)/2,setsar=1,trim=end_frame=1,zoompan=z='1.02+0.13*on/{max(1, i['dur'] * FPS):.2f}':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d={max(1, round(i['dur'] * FPS))}:s={W}x{H}:fps={FPS},colorchannelmixer=rr=0.85:gg=0.85:bb=0.85,setpts=PTS-STARTPTS+{max(0, start - .002):.4f}/TB[o{k}]")
                graph.append(f"[{last}][o{k}]overlay=eof_action=pass:enable='between(t,{start - .001:.4f},{end - .001:.4f})'[b{k}]")
                last = f"b{k}"
            elif i["kind"] == "text":
                m = re.fullmatch(r"data:image/png;base64,([A-Za-z0-9+/=]+)", i["picture"])
                if not m:
                    continue
                picture = Path(t) / f"t{k}.png"
                picture.write_bytes(base64.b64decode(m[1]))
                source = add("-loop", "1", "-framerate", FPS, "-t", f"{i['dur']:.4f}", "-i", picture)
            elif i["kind"] == "meme":
                a = i["asset"]
                keyed = CACHE / f"{a['id']}.mov"
                path = keyed if keyed.exists() else CACHE / a["file"]
                box = "crop={}:{}:{}:{},".format(*a["crop"]) if a.get("crop") else ""
                repeat = ("-loop", "1", "-framerate", FPS) if a["kind"] == "image" else ("-stream_loop", "-1", "-ss", f"{i['from']:.4f}")
                source = add(*repeat, "-t", f"{i['dur']:.4f}", "-i", path)
            if source is not None:
                graph.append(f"[{source}:v]fps={FPS},format=rgba,{box}scale=w='max(2,2*trunc({i['w'] * W / 2:.2f}*{POP}))':h=-2:eval=frame,setpts=PTS-STARTPTS+{max(0, start - .002):.4f}/TB[o{k}]")
                graph.append(f"[{last}][o{k}]overlay=x={i['x'] * W:.1f}-w/2:y={i['y'] * H:.1f}-h/2:eof_action=pass:enable='between(t,{start - .001:.4f},{end - .001:.4f})'[b{k}]")
                last = f"b{k}"
            if i["kind"] in ("meme", "sound") and i["asset"]["audio"] and i["volume"] > 0:
                s = add(*(("-stream_loop", "-1") if i["kind"] == "meme" else ()), "-ss", f"{i['from']:.4f}", "-t", f"{i['dur']:.4f}", "-i", CACHE / i["asset"]["file"])
                graph.append(f"[{s}:a]aresample=48000,aformat=channel_layouts=stereo:sample_fmts=fltp,volume={i['volume'] * 10 ** (i['asset'].get('gain', 0) / 20):.4f},afade=t=out:st={max(0, i['dur'] - .08):.3f}:d=0.08,adelay={round(start * 1000)}:all=1[s{k}]")
                sounds.append(f"[s{k}]")
        graph.append("".join(sounds) + f"amix=inputs={len(sounds)}:normalize=0:duration=first[mixed]")
        voice, music = "mixed", project.get("music") or {}
        if music.get("asset") and asset(music["asset"])["audio"]:
            m = add("-stream_loop", "-1", "-t", f"{total:.4f}", "-i", CACHE / asset(music["asset"])["file"])
            graph.append("[mixed]asplit[front][guide]")
            holds, passed = [], 0.
            for kind, _, d, _ in pieces(items, length):
                if kind == "hold":
                    holds.append(f"between(t,{max(0, passed - .1):.3f},{passed + d:.3f})")
                passed += d
            quiet = "+".join(holds) or "0"
            graph.append(f"[{m}:a]aresample=48000,aformat=channel_layouts=stereo:sample_fmts=fltp,volume={min(1., max(0., float(music.get('volume', .25))))},volume='if({quiet},0,1)':eval=frame[tune]")
            graph.append("[tune][guide]sidechaincompress=threshold=0.03:ratio=8:attack=15:release=300[low]")
            graph.append("[front][low]amix=inputs=2:normalize=0:duration=first[full]")
            voice = "full"
        if add_captions:
            (Path(t) / "c.ass").write_text(captions(words, items, (W, H)))
            graph.append(f"[{last}]ass=c.ass[capped]")
            last = "capped"
        graph.append(f"[{voice}]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[sound]")
        script = Path(t) / "graph.txt"
        script.write_text(";\n".join(graph))
        temporary = out.with_name(f".{out.stem}.part.mp4")
        try:
            run("ffmpeg", "-v", "error", "-y", *inputs, "-/filter_complex", script, "-map", f"[{last}]", "-map", "[sound]", "-t", f"{total:.4f}", "-r", FPS, "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", temporary, cwd=t)
            temporary.replace(out)
        finally:
            temporary.unlink(missing_ok=True)
    used = {i["asset"]["id"]: i["asset"] for i in items if "asset" in i}
    if music.get("asset"):
        used[music["asset"]] = asset(music["asset"])
    rows = [f"{'ok  ' if a['earn'] else 'RISK'}  {a['name']}  |  {a['license']}{', by ' + a['by'] if a.get('by') else ''}  |  {a.get('page') or a['link'] or 'your own file'}" for a in used.values()]
    out.with_suffix(".rights.txt").write_text("\n".join(["Memes and sounds in this video", "", *rows, "",
        "ok: the library names a licence that allows paid use, or it is a file you added yourself. Check the source before you earn from the video. Name the author of every CC BY picture in the post.",
        "RISK: no licence is known. A platform may claim, mute or refuse to pay for the video."]) + "\n")
    return {"dur": round(probe(out)["dur"], 2), "risky": [a["name"] for a in used.values() if not a["earn"]], "folder": str(out.parent), **({"cues": cues} if cues is not None else {})}


def famous(earn):
    seen = {c["name"]: c for c in own_clips("tin")}
    for q in FAMOUS:
        for c in search_clips(q):
            if c["dur"] < 30 and (c["earn"] or not earn):
                seen.setdefault(c["name"], c)
    return seen


def fetch(c):
    for note in CACHE.glob("*.json"):
        a = json.loads(note.read_text())
        if a.get("link") == c["url"] and a.get("key") == c.get("key"):
            return a
    more = {k: str(c[k])[:300] for k in ("by", "page") if c.get(k)}
    if c.get("photo"):
        more["photo"] = True
    ending = Path(urllib.parse.urlparse(c["url"]).path).suffix
    data = (HERE / "khoai" / Path(c["url"]).name).read_bytes() if c["url"].startswith("/own/") else get(c["url"])
    return import_asset(data, (str(c["name"]) if c.get("name") else Path(urllib.parse.urlparse(c["url"]).path).stem) + ending, c.get("key"), c["license"], c["earn"], c["url"], **more)


def funny(beats, words, length, clips, size, bare=False):
    W, H = size
    items, assets, missed, used = [], {}, 0, set()
    tones = {"yellow": "#ffd21f", "white": "#fff7e0", "red": "#ff3b3b"}
    ready, extra = jokes.timed(beats, words, length), 5
    try:
        leads = lead_photos([b.get("search", "") for b in ready if b["show"] == "photo"])
    except (OSError, ValueError):
        leads = {}
    for n, b in enumerate(ready):
        say, a = str(b.get("say") or "").strip()[:60], None
        try:
            if b["show"] == "photo":
                c = leads.get(title(b.get("search", "")))
                if (not c or c["url"] in used or c["touchy"]) and extra:
                    extra -= 1
                    c = next((c for c in search_photos(b.get("search", "")) if c["url"] not in used and not c["touchy"]), None)
                if c and not c["touchy"]:
                    used.add(c["url"])
                    a = fetch(c)
                    items.append({"kind": "photo", "asset": a["id"], "at": b["at"], "dur": b["dur"]})
            elif b["show"] == "meme":
                near = difflib.get_close_matches(str(b.get("search", "")), list(clips), 1, .5)
                if near:
                    a = fetch(clips[near[0]])
                    cw, ch, cx, cy = a.get("crop") or (a["w"], a["h"], 0, 0)
                    bw, bh, bx, by = a.get("body") or (cw, ch, cx, cy)
                    k = min(.5 * H / bh, .85 * W / bw, 1.7 * W / cw)
                    x, y = .5 - (bx + bw / 2 - cx - cw / 2) * k / W, (.6 if say else .5) - (by + bh / 2 - cy - ch / 2) * k / H
                    items.append({"kind": "meme", "asset": a["id"], "at": b["at"], "dur": min(b["dur"], max(1, a["dur"] - a.get("skip", 0))), "cut": True, "back": b.get("back"), "from": a.get("skip", 0), "volume": 1, "x": round(x, 3), "y": round(y, 3), "w": round(cw * k / W, 3)})
        except (OSError, ValueError):
            a = None
        if a:
            assets[a["id"]] = a
        elif b["show"] in ("photo", "meme"):
            missed += 1
            if b["show"] == "meme":
                continue
        if b["show"] == "zoom":
            items.append({"kind": "zoom", "at": b["at"], "dur": b["dur"], "by": 1.3})
        if say:
            items.append({"kind": "text", "text": say.upper(), "at": b["at"], "dur": items[-1]["dur"] if b["show"] == "meme" else b["dur"], "x": .5, "y": .17 if H > W else .2, "w": min(.9, .13 * len(say) + .2) if H > W else min(.8, .05 * len(say) + .15), "colour": tones.get(b.get("tone"), tones["yellow"]), "tilt": -3 if n % 2 else 2})
        if b.get("sound") in jokes.SOUNDS and b["show"] != "meme":
            s = import_asset(HERE / "sounds" / f"{b['sound']}.mp3", f"{b['sound']}.mp3", None, "CC0", True)
            assets[s["id"]] = s
            items.append({"kind": "sound", "asset": s["id"], "at": b["at"], "dur": s["dur"], "volume": .55})
    if bare:
        shots = [i for i in items if i["kind"] in ("photo", "meme")]
        for i, follows in zip(shots, shots[1:] + [None]):
            if i["kind"] == "photo":
                i["dur"] = round(max(i["dur"], (follows["at"] if follows else length) - i["at"]), 3)
        last = None
        for i, follows in list(zip(shots, shots[1:] + [None])):
            if i["kind"] == "meme" and last and (follows["at"] if follows else length) - i["at"] > .1:
                end = follows["at"] if follows else length
                items.append({"kind": "photo", "asset": last["asset"], "at": i["at"] + .001, "dur": round(end - i["at"], 3)})
            last = i if i["kind"] == "photo" else last
        covered = lambda t: any(i["kind"] == "photo" and i["at"] <= t + .01 < i["at"] + i["dur"] for i in items)
        for i in items:
            if i["kind"] == "text" and not covered(i["at"]) and not any(j["kind"] == "meme" and j["at"] == i["at"] for j in items):
                i.update(y=.44, w=min(.92, i["w"] * 1.25))
    tune = import_asset(HERE / "sounds/heist.mp3", "heist.mp3", None, "CC0", True)
    assets[tune["id"]] = tune
    return {"items": items, "assets": assets, "music": {"asset": tune["id"], "volume": .25}, "missed": missed + len(beats) - len(ready)}


class Studio:
    def __init__(self, folder):
        self.folder = folder
        self.lock = threading.Lock()
        folder.mkdir(parents=True, exist_ok=True)

    def video(self):
        return next(iter(sorted(self.folder.glob("video.*"))), None)

    def read(self, name, otherwise):
        f = self.folder / name
        return json.loads(f.read_text()) if f.exists() else otherwise

    def write(self, name, data):
        new = self.folder / f".{name}.new"
        new.write_text(json.dumps(data, ensure_ascii=False, indent=1))
        new.replace(self.folder / name)

    def save_project(self, project):
        if "cues" in project:
            v = self.video()
            if not v:
                raise ValueError("Open a video before saving cue markers")
            validate_cues(project["cues"], probe(v)["dur"])
        self.write("project.json", project)

    def state(self):
        v, p, words = self.video(), self.read("project.json", {"items": []}), self.read("words.json", None)
        info = probe(v) if v else None
        if "cues" in p:
            if info is None:
                raise ValueError("Open a video before using cue markers")
            validate_cues(p["cues"], info["dur"])
        assets = {}
        for i in {i.get("asset") for i in p["items"]} | {(p.get("music") or {}).get("asset")}:
            try:
                assets[i] = asset(i)
            except ValueError:
                pass
        return {"video": {"url": f"/video?{v.stat().st_mtime_ns}", **info} if v else None, "project": p, "words": words, "ideas": suggest(words or []), "assets": assets, "folder": str(self.folder)}

    def open(self, path, name):
        ending = Path(name).suffix.lower()
        voice = ending in (".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg")
        if not voice and ending not in (".mp4", ".mov", ".m4v", ".webm", ".mkv"):
            raise ValueError("Open a video (mp4, mov, webm, mkv) or a voice recording (mp3, wav, m4a)")
        ending = ".mp4" if voice else ending
        new = self.folder / f".new{ending}"
        if voice:
            run("ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"gradients=s=1080x1920:r={FPS}:c0=0x15121f:c1=0x2c2147:x0=0:y0=0:x1=1080:y1=1920:speed=0.00001", "-i", path, "-af", "areverse,silenceremove=start_periods=1:start_threshold=-45dB,areverse,apad=pad_dur=0.4", "-map", "0:v", "-map", "1:a:0", "-shortest", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", new)
        else:
            shutil.copyfile(path, new)
        try:
            seen = probe(new)["w"]
        except ValueError:
            seen = 0
        if not seen:
            new.unlink()
            raise ValueError(f"{name} has no picture that ffmpeg can read")
        for old in [*self.folder.glob("video.*"), self.folder / "voice", self.folder / "words.json", self.folder / "project.json"]:
            old.unlink(missing_ok=True)
        new.replace(self.folder / f"video{ending}")
        if voice:
            (self.folder / "voice").touch()


def handler(studio):
    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def safe(self):
            here = {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}
            origin = self.headers.get("Origin")
            return self.headers.get("Host") in here and (not origin or origin.removeprefix("http://") in here)

        def reply(self, body, kind="application/json", code=200):
            body = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def file(self, path):
            size = path.stat().st_size
            m = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range") or "")
            a, b = 0, size - 1
            if m and m[1]:
                a, b = int(m[1]), min(int(m[2] or b), b)
            elif m and m[2]:
                a = max(0, size - int(m[2]))
            if a > b:
                return self.reply(b"", code=416)
            self.send_response(206 if m else 200)
            self.send_header("Content-Type", mimetypes.guess_type(path.name)[0] or "application/octet-stream")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(b - a + 1))
            if m:
                self.send_header("Content-Range", f"bytes {a}-{b}/{size}")
            self.end_headers()
            with path.open("rb") as f:
                f.seek(a)
                left = b - a + 1
                while left and (part := f.read(min(left, 1 << 20))):
                    self.wfile.write(part)
                    left -= len(part)

        def answer(self, work):
            try:
                if not self.safe():
                    self.close_connection = True
                    return self.reply({"error": "only this computer may use memecut"}, code=403)
                work()
            except (BrokenPipeError, ConnectionResetError):
                self.close_connection = True
            except (ValueError, KeyError, TypeError) as e:
                self.reply({"error": str(e)}, code=400)
            except OSError as e:
                self.reply({"error": f"No answer: {e}"}, code=502)

        def do_GET(self):
            u = urllib.parse.urlparse(self.path)
            q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}

            def work():
                if u.path == "/":
                    self.reply((HERE / "app.html").read_bytes(), "text/html; charset=utf-8")
                elif u.path == "/state":
                    self.reply(studio.state())
                elif u.path == "/video" and studio.video():
                    self.file(studio.video())
                elif u.path == "/clips":
                    self.reply(search_clips(q.get("q") or "meme"))
                elif u.path == "/sounds":
                    self.reply(search_sounds(q.get("q", "")))
                elif u.path == "/photos":
                    self.reply(search_photos(q.get("q") or "raccoon"))
                elif u.path == "/font":
                    self.file(HERE / "fonts/Anton-Regular.ttf")
                elif m := re.fullmatch(r"/own/(\w+)\.(mp4|webp)", u.path):
                    if m[1] not in KHOAI:
                        return self.reply({"error": "not here"}, code=404)
                    self.file(HERE / "khoai" / f"{m[1]}.{m[2]}")
                elif u.path == "/mine":
                    self.reply([json.loads(p.read_text()) for p in sorted(CACHE.glob("*.json"), key=lambda p: -p.stat().st_mtime)])
                elif u.path.startswith("/asset/"):
                    self.file(CACHE / asset(u.path[7:])["file"])
                elif u.path == "/result" and (studio.folder / "memecut.mp4").exists():
                    self.file(studio.folder / "memecut.mp4")
                else:
                    self.reply({"error": "not here"}, code=404)
            self.answer(work)

        def do_POST(self):
            path = urllib.parse.urlparse(self.path).path
            name = Path(urllib.parse.unquote(self.headers.get("X-Name", ""))).name
            length = int(self.headers.get("Content-Length") or 0)

            def work():
                if path in ("/open", "/add"):
                    with tempfile.NamedTemporaryFile(suffix=Path(name).suffix) as f:
                        left = length
                        while left and (part := self.rfile.read(min(left, 1 << 20))):
                            f.write(part)
                            left -= len(part)
                        f.flush()
                        if path == "/add":
                            return self.reply(import_asset(Path(f.name), name, screen_of(f.name) if Path(name).suffix.lower() in (".mp4", ".mov", ".webm", ".m4v", ".mkv") else None))
                        with studio.lock:
                            studio.open(f.name, name)
                        return self.reply(studio.state())
                d = json.loads(self.rfile.read(length) or "{}")
                if path == "/save":
                    with studio.lock:
                        studio.save_project(d)
                    self.reply({})
                elif path == "/words":
                    words = sorted(({"w": str(x["w"])[:80], "a": float(x["a"]), "b": float(x["b"])} for x in d), key=lambda x: x["a"])
                    studio.write("words.json", words)
                    self.reply({"words": words, "ideas": suggest(words)})
                elif path == "/fetch":
                    link = str(d["url"])
                    own = next((c for c in own_clips("tin") if c["url"] == link), None)
                    if own:
                        return self.reply(fetch(own))
                    if not link.startswith((CLIPS + "/gs/", SOUNDS + "/media/sounds/", *PICTURES)):
                        raise ValueError("memecut only downloads from its libraries")
                    key = d.get("key") if re.fullmatch(r"0x[0-9a-fA-F]{6}", str(d.get("key"))) else None
                    licence = str(d.get("license", "unknown"))
                    self.reply(fetch({**d, "url": link, "key": key, "license": licence, "earn": licence in FREE or link.startswith(PICTURES)}))
                elif path in ("/task", "/funny"):
                    words = studio.read("words.json", [])
                    if not words:
                        raise ValueError("Let memecut listen to the video first")
                    clips = famous(bool(d.get("earn")))
                    task = jokes.prompt(words, clips)
                    if path == "/task":
                        return self.reply({"task": task})
                    info = probe(studio.video())
                    beats = jokes.read(d.get("answer") or jokes.ask(task))
                    studio.write("jokes.json", {"beats": beats})
                    self.reply(funny(beats, words, info["dur"], clips, SIZES.get(d.get("size"), (info["w"], info["h"])), (studio.folder / "voice").exists()))
                elif path in ("/listen", "/export"):
                    if not studio.video():
                        raise ValueError("Open a video first")
                    with studio.lock:
                        if path == "/listen":
                            words = listen(studio.video())
                            studio.write("words.json", words)
                            self.reply({"words": words, "ideas": suggest(words)})
                        else:
                            self.reply(export(studio.video(), d, studio.folder / "memecut.mp4", studio.read("words.json", [])))
                else:
                    self.reply({"error": "not here"}, code=404)
            self.answer(work)
    return Handler


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], ConnectionError):
            super().handle_error(request, client_address)


def main():
    p = argparse.ArgumentParser(description="Put moving memes into a video, in your browser, on your own computer.")
    p.add_argument("video", nargs="?", type=Path)
    p.add_argument("--project", type=Path, help="folder for this edit (default: ~/memecut/NAME)")
    p.add_argument("--port", type=int, default=8770)
    p.add_argument("--export", action="store_true", help="render the project without opening the editor")
    p.add_argument("--import-cues", type=Path, help="validate a local cue JSON file and save it into project.json; no render")
    p.add_argument("--quiet", action="store_true", help="do not open the browser")
    a = p.parse_args()
    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            sys.exit(f"memecut needs {tool}: brew install ffmpeg, or https://ffmpeg.org")
    studio = Studio((a.project or HOME / (a.video.stem if a.video else "untitled")).resolve())
    try:
        if a.video and not studio.video():
            studio.open(a.video, a.video.name)
        if a.import_cues:
            project = studio.read("project.json", {"items": []})
            project["cues"] = json.loads(a.import_cues.read_text(encoding="utf-8"))
            studio.save_project(project)
            if not a.export:
                print(json.dumps({"cues": project["cues"], "folder": str(studio.folder)}, ensure_ascii=False))
                return
        if a.export:
            print(json.dumps(export(studio.video(), studio.read("project.json", {}), studio.folder / "memecut.mp4", studio.read("words.json", [])), ensure_ascii=False))
            return
    except (ValueError, OSError) as e:
        sys.exit(str(e))
    server = Server(("127.0.0.1", a.port), handler(studio))
    link = f"http://127.0.0.1:{server.server_port}"
    print(f"memecut: {link}  (files in {studio.folder}, stop with Ctrl+C)", flush=True)
    if not a.quiet:
        webbrowser.open(link)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
