import io
import subprocess
import sys
from pathlib import Path
from PIL import Image
from playwright.sync_api import sync_playwright

here = Path(__file__).resolve().parent.parent / "boink" / "art"
pictures, out = Path(sys.argv[1]).resolve(), Path(sys.argv[2])
sounds = Path(__file__).resolve().parent / "sounds"
CAST = {"glee": ("vui-qua", "ding"), "laugh": ("cuoi-lan", "crowd"), "shock": ("soc", "boom"), "panic": ("hoang-loan", "riser"), "confused": ("hoi-cham", "scratch"), "think": ("suy-nghi", "pop"),
        "smug": ("tham-tu", "slam"), "side": ("liec-xeo", "scratch"), "sleepy": ("buon-ngu", "pop"), "relief": ("tho-phao", "whoosh"), "lab": ("bac-si-khoai", "ding"), "ask": ("dang-noi", "pop")}
wanted = sys.argv[3].split(",") if len(sys.argv) > 3 else list(CAST)
(out / "nen-xanh").mkdir(parents=True, exist_ok=True)
(out / "trong-suot").mkdir(exist_ok=True)
N = 75
with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome")
    pg = b.new_page(viewport={"width": 640, "height": 640}, device_scale_factor=1.6875)
    pg.goto(f"file://{here.resolve()}/khoai.html?img=file://{pictures}")
    for name in wanted:
        title, sound = CAST[name]
        frames = []
        film = out / "nen-xanh" / f"khoai-{title}.mp4"
        ff = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "1080x1080", "-r", "30", "-i", "-", "-i", str(sounds / f"{sound}.mp3"), "-af", "volume=.8,apad", "-t", "2.5",
                               "-c:v", "libx264", "-preset", "fast", "-crf", "16", "-pix_fmt", "yuv420p", "-c:a", "aac", "-movflags", "+faststart", str(film)], stdin=subprocess.PIPE)
        for i in range(N):
            pose = "ask-open" if name == "ask" and i // 4 % 2 else name
            pg.evaluate("a=>show(...a)", [pose, i])
            im = Image.open(io.BytesIO(pg.screenshot(type="png", omit_background=True))).convert("RGBA")
            screen = Image.new("RGBA", im.size, (0, 0, 255, 255))
            screen.alpha_composite(im)
            ff.stdin.write(screen.convert("RGB").tobytes())
            if i % 2 == 0:
                frames.append(im.resize((512, 512)))
        ff.stdin.close()
        ff.wait()
        frames[0].save(out / "trong-suot" / f"khoai-{title}.webp", save_all=True, append_images=frames[1:], duration=66, loop=0, quality=80)
        print(name, film.stat().st_size // 1000, "KB", flush=True)
    b.close()
