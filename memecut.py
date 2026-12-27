#!/usr/bin/env python3
import argparse
import base64
import hashlib
import html
import http.server
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOME = Path(os.environ.get("MEMECUT_HOME", Path.home() / "memecut"))
CACHE = HOME / "library"
CLIPS = "https://greenscreen.soupup.ai"
SOUNDS = "https://www.myinstants.com"
FREE = {"Pixabay Free License", "Pexels Free License", "Mixkit Free License"}
SIZES = {"9:16": (1080, 1920), "16:9": (1920, 1080), "1:1": (1080, 1080)}
FPS = 30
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


GHOSTS = r"Ghiền Mì Gõ|La La School|Để không bỏ lỡ những video hấp dẫn|Amara\.org"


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
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 memecut"}), timeout=40) as r:
        return r.read(80_000_000)


def search_clips(words):
    found = json.loads(get(f"{CLIPS}/api/search?limit=60&q={urllib.parse.quote(words)}"))["items"]
    return [{"name": i["name"], "dur": i["duration_sec"], "thumb": i["thumb_url"], "url": i["stream_url"], "key": i.get("chroma_hex"), "audio": i["has_audio"], "license": i["license"], "earn": i["license"] in FREE} for i in found if i.get("type") == "video"]


def search_sounds(words):
    page = get(f"{SOUNDS}/en/" + (f"search/?name={urllib.parse.quote_plus(words)}" if words else "index/us/")).decode("utf-8", "replace")
    return [{"name": html.unescape(b).strip(), "url": SOUNDS + a, "license": "unknown", "earn": False} for a, b in re.findall(r"play\('(/media/sounds/[^']+)'.*?class=\"instant-link[^>]*>([^<]*)", page, re.S)][:40]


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


def gain_of(path):
    said = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(path), "-vn", "-af", "volumedetect", "-f", "null", "-"], capture_output=True, text=True, errors="replace").stderr
    mean, peak = (re.search(rf"{x}_volume: (-?[\d.]+) dB", said) for x in ("mean", "max"))
    if not mean or float(peak[1]) < -60:
        return 0.
    return round(max(-24., min(24., -2 - float(peak[1]), -17 - float(mean[1]))), 1)


def import_asset(path, name, key=None, licence="yours", earn=True, link=""):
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
    a = {"id": ident, "name": Path(name).stem.replace("-", " "), "kind": "sound" if sound else "image" if still else "clip", "file": raw.name, "key": key, "license": licence, "earn": earn, "link": link, "crop": None, "gain": gain_of(raw) if info["audio"] else 0., **info}
    if key and a["kind"] == "clip":
        keyed = CACHE / f"{ident}.mov"
        run("ffmpeg", "-v", "error", "-y", "-t", "12", "-i", raw, "-an", "-vf", f"fps={FPS}," + key_formula(key), "-c:v", "qtrle", "-pix_fmt", "argb", keyed)
        seen = run("ffmpeg", "-hide_banner", "-i", keyed, "-vf", "alphaextract,cropdetect=limit=90:round=2:reset=0:skip=0", "-f", "null", "-").stderr
        boxes = re.findall(r"crop=(\d+):(\d+):(\d+):(\d+)", seen)
        if boxes:
            a["crop"] = [int(x) for x in boxes[-1]]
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


def clean(project, length):
    items = []
    for raw in project.get("items", []):
        i = {"kind": str(raw["kind"]), "at": min(max(0., float(raw["at"])), length), "dur": min(60., max(.1, float(raw["dur"])))}
        if i["kind"] in ("meme", "sound"):
            i["asset"] = asset(raw["asset"])
            i["from"] = min(max(0., float(raw.get("from", 0))), max(0., i["asset"]["dur"] - .1))
            i["volume"] = min(2., max(0., float(raw.get("volume", 1))))
        if i["kind"] in ("meme", "text"):
            i.update(x=float(raw.get("x", .5)), y=float(raw.get("y", .5)), w=min(4., max(.02, float(raw.get("w", .6)))))
        if i["kind"] == "text":
            i["picture"] = str(raw.get("picture", ""))
        if i["kind"] == "zoom":
            i["by"] = min(4., max(1., float(raw.get("by", 1.3))))
        i["cut"] = bool(raw.get("cut")) and i["kind"] == "meme"
        items.append(i)
    return sorted(items, key=lambda i: i["at"])


def shift(items, t, after=False):
    return t + sum(i["dur"] for i in items if i["cut"] and (i["at"] < t - 1e-6 or after and i["at"] <= t + 1e-6))


def pieces(items, length):
    zooms = [i for i in items if i["kind"] == "zoom"]
    marks = sorted({0., length} | {i["at"] for i in items if i["cut"]} | {i["at"] for i in zooms} | {min(length, i["at"] + i["dur"]) for i in zooms})
    out = []
    for a, b in zip(marks, marks[1:] + [None]):
        out += [("hold", i["at"], i["dur"], 1.) for i in items if i["cut"] and i["at"] == a]
        if b is not None and b > a:
            out.append(("play", a, b - a, max([i["by"] for i in zooms if i["at"] <= (a + b) / 2 <= i["at"] + i["dur"]], default=1.)))
    return out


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
    return out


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
    info = probe(video)
    length = info["dur"]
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
            end, source, box = start + i["dur"], None, ""
            if i["kind"] == "text":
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
                graph.append(f"[{source}:v]fps={FPS},format=rgba,{box}scale={max(2, round(i['w'] * W))}:-2,setpts=PTS-STARTPTS+{start:.4f}/TB[o{k}]")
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
            graph.append(f"[{m}:a]aresample=48000,aformat=channel_layouts=stereo:sample_fmts=fltp,volume={min(1., max(0., float(music.get('volume', .25))))}[tune]")
            graph.append("[tune][guide]sidechaincompress=threshold=0.03:ratio=8:attack=15:release=300[low]")
            graph.append("[front][low]amix=inputs=2:normalize=0:duration=first[full]")
            voice = "full"
        if project.get("captions") and words:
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
    rows = [f"{'ok  ' if a['earn'] else 'RISK'}  {a['name']}  |  {a['license']}  |  {a['link'] or 'your own file'}" for a in used.values()]
    out.with_suffix(".rights.txt").write_text("\n".join(["Memes and sounds in this video", "", *rows, "",
        "ok: the library names a licence that allows paid use, or it is a file you added yourself. Check the source before you earn from the video.",
        "RISK: no licence is known. A platform may claim, mute or refuse to pay for the video."]) + "\n")
    return {"dur": round(probe(out)["dur"], 2), "risky": [a["name"] for a in used.values() if not a["earn"]], "folder": str(out.parent)}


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

    def state(self):
        v, p, words = self.video(), self.read("project.json", {"items": []}), self.read("words.json", None)
        assets = {}
        for i in {i.get("asset") for i in p["items"]} | {(p.get("music") or {}).get("asset")}:
            try:
                assets[i] = asset(i)
            except ValueError:
                pass
        return {"video": {"url": f"/video?{v.stat().st_mtime_ns}", **probe(v)} if v else None, "project": p, "words": words, "ideas": suggest(words or []), "assets": assets, "folder": str(self.folder)}

    def open(self, path, name):
        ending = Path(name).suffix.lower()
        if ending not in (".mp4", ".mov", ".m4v", ".webm", ".mkv"):
            raise ValueError("Open an mp4, mov, webm or mkv video")
        new = self.folder / f".new{ending}"
        shutil.copyfile(path, new)
        try:
            seen = probe(new)["w"]
        except ValueError:
            seen = 0
        if not seen:
            new.unlink()
            raise ValueError(f"{name} has no picture that ffmpeg can read")
        for old in [*self.folder.glob("video.*"), self.folder / "words.json", self.folder / "project.json"]:
            old.unlink(missing_ok=True)
        new.replace(self.folder / f"video{ending}")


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
                    studio.write("project.json", d)
                    self.reply({})
                elif path == "/words":
                    words = sorted(({"w": str(x["w"])[:80], "a": float(x["a"]), "b": float(x["b"])} for x in d), key=lambda x: x["a"])
                    studio.write("words.json", words)
                    self.reply({"words": words, "ideas": suggest(words)})
                elif path == "/fetch":
                    link = str(d["url"])
                    if not link.startswith((CLIPS + "/gs/", SOUNDS + "/media/sounds/")):
                        raise ValueError("memecut only downloads from its two libraries")
                    key = d.get("key") if re.fullmatch(r"0x[0-9a-fA-F]{6}", str(d.get("key"))) else None
                    self.reply(import_asset(get(link), Path(urllib.parse.urlparse(link).path).name, key, str(d.get("license", "unknown")), d.get("license") in FREE, link))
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
    p.add_argument("--quiet", action="store_true", help="do not open the browser")
    a = p.parse_args()
    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            sys.exit(f"memecut needs {tool}: brew install ffmpeg, or https://ffmpeg.org")
    studio = Studio((a.project or HOME / (a.video.stem if a.video else "untitled")).resolve())
    try:
        if a.video and not studio.video():
            studio.open(a.video, a.video.name)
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
