import json
import os
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOM = tempfile.TemporaryDirectory()
os.environ["MEMECUT_HOME"] = ROOM.name
import memecut as m

BOX = Path(ROOM.name)


def make(name, *args):
    m.run("ffmpeg", "-v", "error", "-y", *args, BOX / name)
    return BOX / name


def pixel(video, t, x, y):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(video), "-frames:v", "1", "-vf", f"format=rgb24,crop=2:2:{x}:{y}", "-f", "rawvideo", "-"], capture_output=True).stdout
    return tuple(raw[:3])


def near(a, b, by=40):
    return len(a) == 3 and all(abs(x - y) < by for x, y in zip(a, b))


class Time(unittest.TestCase):
    items = [{"kind": "meme", "at": 2., "dur": 1., "cut": True}, {"kind": "meme", "at": 4., "dur": 2., "cut": True}]

    def test_freezes_push_later_moments(self):
        self.assertEqual([m.shift(self.items, t) for t in (1, 2, 3, 4, 5)], [1, 2, 4, 5, 8])
        self.assertEqual(m.shift(self.items, 2, True), 3)

    def test_pieces_cover_everything_once(self):
        zoom = {"kind": "zoom", "at": 3.5, "dur": 1., "by": 1.5, "cut": False}
        p = m.pieces(self.items + [zoom], 6.)
        self.assertAlmostEqual(sum(d for k, _, d, _ in p if k == "play"), 6)
        self.assertAlmostEqual(sum(d for k, _, d, _ in p if k == "hold"), 3)
        self.assertAlmostEqual(sum(d for *_, d, z in p if z == 1.5), 1)

    def test_no_caption_during_a_freeze(self):
        words = [{"w": f"w{n}", "a": n * .3, "b": n * .3 + .29} for n in range(20)]
        for a, b, _ in m.lines_of(words, self.items):
            for i in ((2, 3), (5, 7)):
                self.assertFalse(a < i[1] - 1e-6 and b > i[0] + 1e-6, (a, b))
        self.assertEqual(" ".join(t for *_, t in m.lines_of(words, self.items)), " ".join(w["w"] for w in words))

    def test_lines_whisper_makes_up_are_dropped(self):
        part = lambda t: {"text": t, "tokens": [{"text": " " + x, "offsets": {"from": 0, "to": 100}} for x in t.split()]}
        words = m.words_of({"transcription": [part("Xin chào"), part("Hãy subscribe cho kênh Ghiền Mì Gõ")]})
        self.assertEqual([w["w"] for w in words], ["Xin", "chào"])

    def test_ideas(self):
        say = lambda t, a: {"w": t, "a": a, "b": a + .4}
        ideas = m.suggest([say("Mất", 0), say("tiền.", .5), say("Really", 3), say("funny.", 3.5), say("So", 20), say("funny.", 20.5)])
        self.assertEqual(len(ideas), 2)
        self.assertEqual(ideas[1]["query"], "laugh")


class Film(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.talk = make("talk.mp4", "-f", "lavfi", "-i", "color=red:s=360x640:r=30:d=6", "-f", "lavfi", "-i", "sine=300:d=6", "-shortest", "-pix_fmt", "yuv420p")
        cls.silent = make("silent.mp4", "-f", "lavfi", "-i", "color=red:s=640x360:r=25:d=3", "-pix_fmt", "yuv420p")
        cls.screen = make("screen.mp4", "-f", "lavfi", "-i", "color=0x00FF00:s=200x200:r=30:d=1", "-f", "lavfi", "-i", "sine=900:d=1", "-vf", "drawbox=50:50:100:100:white:fill", "-pix_fmt", "yuv420p")
        cls.meme = m.import_asset(cls.screen, "screen.mp4", m.screen_of(cls.screen), "unknown", False, "https://x")
        cls.song = m.import_asset(make("song.mp3", "-f", "lavfi", "-i", "sine=200:d=2"), "song.mp3")

    def test_green_screen_is_found_and_trimmed(self):
        self.assertIsNotNone(self.meme["key"])
        self.assertIsNone(m.screen_of(self.talk))
        w, h, x, y = self.meme["crop"]
        self.assertTrue(abs(w - 100) < 8 and abs(h - 100) < 8 and abs(x - 50) < 6, self.meme["crop"])

    def test_export(self):
        items = [{"kind": "meme", "asset": self.meme["id"], "at": 2, "dur": 2, "cut": True, "x": .5, "y": .5, "w": .4},
                 {"kind": "zoom", "at": 3, "dur": 1, "by": 1.35}, {"kind": "sound", "asset": self.song["id"], "at": 5, "dur": 1}]
        out = BOX / "a.mp4"
        r = m.export(self.talk, {"items": items, "captions": True, "music": {"asset": self.song["id"]}}, out, [{"w": "xin{chào}", "a": 0, "b": .5}])
        self.assertAlmostEqual(r["dur"], 8, delta=.1)
        self.assertEqual(r["risky"], ["screen"])
        self.assertIn("RISK  screen", out.with_suffix(".rights.txt").read_text())
        self.assertTrue(near(pixel(out, 1, 180, 320), (254, 0, 0)))
        self.assertTrue(near(pixel(out, 3, 180, 320), (255, 255, 255)))
        self.assertTrue(near(pixel(out, 5, 180, 320), (254, 0, 0)))
        r, g, b = pixel(out, 3, 180, 230)
        self.assertGreater(r, g + 80)

    def test_colours_stay_the_same(self):
        for name, tags in (("tagged", ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"]), ("plain", [])):
            video = make(f"{name}.mp4", "-f", "lavfi", "-i", "color=0x287850:s=720x1280:r=30:d=2", "-vf", "scale=out_color_matrix=bt709,format=yuv420p", *tags)
            picture = m.import_asset(make("p.png", "-f", "lavfi", "-i", "color=0xC83CA0:s=100x100", "-frames:v", "1"), "p.png")
            out = BOX / f"{name}-out.mp4"
            m.export(video, {"items": [{"kind": "meme", "asset": picture["id"], "at": 1, "dur": 1, "cut": True, "x": .5, "y": .5, "w": .3}]}, out)
            self.assertTrue(near(pixel(out, .5, 100, 100), pixel(video, .5, 100, 100), 6), name)
            play, hold = pixel(video, .5, 100, 100), pixel(out, 1.5, 100, 100)
            grey = sum(a * b for a, b in zip(play, (.21, .72, .07))) * .8
            self.assertTrue(near(hold, [grey + (c * .8 - grey) * .7 for c in play], 8), (name, hold))
            self.assertTrue(near(pixel(out, 1.5, 360, 640), (200, 60, 160), 8), name)

    def test_very_short_and_silent_sounds(self):
        short = m.import_asset(make("short.wav", "-f", "lavfi", "-i", "sine=500:d=0.15"), "short.wav")
        quiet = m.import_asset(make("quiet.wav", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", "1"), "quiet.wav")
        items = [{"kind": "sound", "asset": a["id"], "at": 1, "dur": 1} for a in (short, quiet)]
        self.assertAlmostEqual(m.export(self.silent, {"items": items}, BOX / "c.mp4")["dur"], 3, delta=.1)

    def test_silent_video_in_another_shape(self):
        out = BOX / "b.mp4"
        r = m.export(self.silent, {"items": [], "size": "9:16", "fit": "whole"}, out)
        self.assertAlmostEqual(r["dur"], 3, delta=.1)
        self.assertEqual((m.probe(out)["w"], m.probe(out)["h"]), (1080, 1920))


class Door(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = m.Server(("127.0.0.1", 0), m.handler(m.Studio(BOX / "p")))
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def ask(self, path, body=None, **headers):
        q = urllib.request.Request(f"http://127.0.0.1:{self.server.server_port}{path}", None if body is None else json.dumps(body).encode(), headers)
        try:
            with urllib.request.urlopen(q) as r:
                return r.status
        except urllib.error.HTTPError as e:
            e.close()
            return e.code

    def test_only_this_computer(self):
        self.assertEqual(self.ask("/state"), 200)
        self.assertEqual(self.ask("/state", Host="evil.example"), 403)
        self.assertEqual(self.ask("/save", {}, Origin="https://evil.example"), 403)

    def test_only_the_two_libraries(self):
        self.assertEqual(self.ask("/fetch", {"url": "http://169.254.169.254/x"}), 400)
        self.assertEqual(self.ask("/asset/..%2f..%2fetc"), 400)


if __name__ == "__main__":
    unittest.main()
