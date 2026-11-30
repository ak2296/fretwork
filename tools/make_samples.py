"""Embed guitar samples into fretwork.html (run once; needs a clone of gleitz/midi-js-soundfonts).

Usage: python tools/make_samples.py path/to/midi-js-soundfonts
Samples: FluidR3_GM by Frank Wen, Creative Commons Attribution 3.0, via MIDI.js soundfonts (MIT)."""
import base64, json, os, re, sys

SRC = sys.argv[1]
TONES = {"clean": "electric_guitar_clean", "crunch": "overdriven_guitar", "dist": "distortion_guitar", "acoustic": "acoustic_guitar_steel"}
NAMES = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]
out = {}
for key, folder in TONES.items():
    d = {}
    for midi in range(40, 90, 3):
        name = f"{NAMES[midi % 12]}{midi // 12 - 1}"
        with open(os.path.join(SRC, "FluidR3_GM", folder + "-mp3", name + ".mp3"), "rb") as f:
            d[str(midi)] = base64.b64encode(f.read()).decode()
    out[key] = d
blob = json.dumps(out, separators=(",", ":"))
here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "fretwork.html")
h = open(here, encoding="utf-8").read()
tag = '<script id="samples" type="application/json">' + blob + "</script>"
if "<!--SAMPLES-->" in h:
    h = re.sub(r"<!--SAMPLES-->.*?<!--/SAMPLES-->", lambda m: "<!--SAMPLES-->" + tag + "<!--/SAMPLES-->", h, flags=re.S)
else:
    h = h.replace("<script>\n{", "<!--SAMPLES-->" + tag + "<!--/SAMPLES-->\n<script>\n{", 1)
open(here, "w", encoding="utf-8").write(h)
print("embedded", len(blob) // 1024, "KB")
