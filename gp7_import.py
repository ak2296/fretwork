"""Guitar Pro 7 and 8 files (.gp): a zip archive holding Content/score.gpif (XML).

Notes keep their string and fret, rhythm, bar lines, repeats and tempo."""
import re
import xml.etree.ElementTree as ET
import zipfile

from gp_import import STD, TICKS_QUARTER, Tup, build_steps, merge_tie, tech_clean
from songsterr_import import _expand

WHOLE = 4 * TICKS_QUARTER
VALUES = {"whole": 1, "half": 2, "quarter": 4, "eighth": 8, "16th": 16, "32nd": 32, "64th": 64, "128th": 128}


def _ints(el):
    return [int(x) for x in (el.text or "").split()] if el is not None else []


def _text(el, path, default=None):
    f = el.find(path)
    return f.text.strip() if f is not None and f.text else default


def _prop(el, name):
    for p in el.findall("./Properties/Property"):
        if p.get("name") == name:
            return p
    return None


def _flt(n, name):
    p = _prop(n, name)
    if p is None:
        return None
    f = p.find("Float")
    try:
        return float(f.text) if f is not None and f.text else None
    except ValueError:
        return None


def _on(n, name):
    return _prop(n, name) is not None and _prop(n, name).find("Enable") is not None


def _techs(n, bt, legato, s):
    """Playing techniques of one .gp note."""
    t = {}
    try:
        if _on(n, "Bended"):
            o, mid, d = _flt(n, "BendOriginValue") or 0.0, _flt(n, "BendMiddleValue"), _flt(n, "BendDestinationValue") or 0.0
            oo = _flt(n, "BendOriginOffset")
            m1, m2 = _flt(n, "BendMiddleOffset1"), _flt(n, "BendMiddleOffset2")
            do = _flt(n, "BendDestinationOffset")
            pts = [[(oo if oo is not None else 0) / 100.0, o / 50.0]]
            if mid is not None:
                pts.append([(m1 if m1 is not None else 50) / 100.0, mid / 50.0])
                if m2 is not None and m2 != m1:
                    pts.append([m2 / 100.0, mid / 50.0])
            pts.append([(do if do is not None else 100) / 100.0, d / 50.0])
            t["b"] = [[round(max(0, min(1, a)), 3), round(b, 2)] for a, b in pts]
        if legato.pop(s, False):
            t["l"] = 1
        if _on(n, "HopoOrigin"):
            legato[s] = True
        sp = _prop(n, "Slide")
        if sp is not None:
            fl = int(float(_text(sp, "Flags", "0")))
            if fl & 1:
                t["sl"] = "s"
            elif fl & 2:
                t["sl"] = "l"
                legato[s] = True
            elif fl & 4:
                t["so"] = "d"
            elif fl & 8:
                t["so"] = "u"
            if fl & 16:
                t["si"] = "b"
            elif fl & 32:
                t["si"] = "a"
        v = _text(n, "Vibrato") or _text(bt, "Vibrato")
        if v:
            t["v"] = 2 if v.lower().startswith("wide") else 1
        if _on(n, "PalmMuted"):
            t["pm"] = 1
        if (_text(n, "AntiAccent") or "").lower() == "normal":
            t["gh"] = 1
        hp = _prop(n, "HarmonicType")
        if hp is not None:
            h = (_text(hp, "HType") or "").lower()
            if h:
                t["hm"] = {"natural": "n", "artificial": "a", "pinch": "p", "tap": "t"}.get(h, "a")
            hf = _flt(n, "HarmonicFret")
            if hf:
                t["hf"] = hf
        if _on(n, "Tapped"):
            t["tp"] = 1
    except Exception:
        pass
    return tech_clean(t)


def _load(path):
    with zipfile.ZipFile(path) as z:
        name = next((n for n in z.namelist() if n.lower().endswith("score.gpif")), None)
        if not name:
            raise ValueError("This .gp file has no score data.")
        return ET.fromstring(z.read(name))


def _tracks(root):
    out = []
    for i, t in enumerate(root.findall("./Tracks/Track")):
        tid = int(t.get("id", i))
        name = (_text(t, "Name") or f"Track {i + 1}").strip()
        tun = _prop(t, "Tuning")
        pitches = _ints(tun.find("Pitches")) if tun is not None else []
        drums = "drum" in (_text(t, "InstrumentSet/Type") or "").lower() or (t.find("./Staves/Staff") is None and False)
        out.append({"i": i, "id": tid, "name": name, "pitches": pitches, "drums": drums, "el": t})
    return out


def convert(path, track=None):
    root = _load(path)
    tracks = _tracks(root)
    guitar = [t for t in tracks if not t["drums"] and len(t["pitches"]) >= 6]
    if not guitar:
        return {"error": "No guitar track with six strings found in that file."}
    rhythms = {int(r.get("id")): r for r in root.findall("./Rhythms/Rhythm")}
    beats = {int(b.get("id")): b for b in root.findall("./Beats/Beat")}
    notes = {int(n.get("id")): n for n in root.findall("./Notes/Note")}
    voices = {int(v.get("id")): v for v in root.findall("./Voices/Voice")}
    bars_by_id = {int(b.get("id")): b for b in root.findall("./Bars/Bar")}
    masters = root.findall("./MasterBars/MasterBar")

    # count notes per track for the picker and default choice
    def bars_of(ti):
        out = []
        for mb in masters:
            ids = _ints(mb.find("Bars"))
            out.append(bars_by_id.get(ids[ti]) if ti < len(ids) else None)
        return out

    def count(ti):
        n = 0
        for b in bars_of(ti):
            if b is None:
                continue
            for vid in _ints(b.find("Voices")):
                v = voices.get(vid)
                for bid in _ints(v.find("Beats")) if v is not None else []:
                    bt = beats.get(bid)
                    n += len(_ints(bt.find("Notes"))) if bt is not None else 0
        return n

    info = [{"i": t["i"], "name": t["name"], "notes": count(t["i"])} for t in guitar]
    if track is None or track not in [t["i"] for t in guitar]:
        pref = [x for x in info if x["notes"] and any(k in x["name"].lower() for k in ("lead", "guitar", "solo", "riff", "main"))]
        pool = pref or [x for x in info if x["notes"]] or info
        track = max(pool, key=lambda x: x["notes"])["i"]
    tr = next(t for t in guitar if t["i"] == track)
    pitches = tr["pitches"][:6]  # lowest string first
    # string index 0 = highest string (like Fretwork): GPIF string 0 is the lowest
    nstr = len(pitches)
    off = [pitches[nstr - 1 - k] - STD[k] if k < 6 else 0 for k in range(6)]

    # measure descriptions for repeat expansion
    meas = []
    sigs = []
    sig = (4, 4)
    for mb in masters:
        t = _text(mb, "Time")
        if t and "/" in t:
            a, b = t.split("/")
            sig = (int(a), int(b))
        sigs.append(sig)
        rep = mb.find("Repeat")
        d = {}
        if rep is not None:
            if rep.get("start") == "true":
                d["repeatStart"] = True
            if rep.get("end") == "true":
                d["repeat"] = int(rep.get("count") or 2)
        ae = mb.find("AlternateEndings")
        if ae is not None and ae.text:
            d["alternateEnding"] = [int(x) for x in re.findall(r"\d+", ae.text)]
        meas.append(d)

    barlist = bars_of(track)
    legato = {}
    last = {}
    out = []
    for idx in _expand(meas):
        b = barlist[idx]
        n_, d_ = sigs[idx]
        ticks = int(round(WHOLE * n_ / d_))
        ev = {}
        tp = Tup()
        if b is not None:
            for vid in _ints(b.find("Voices")):
                v = voices.get(vid)
                if v is None:
                    continue
                pos = 0.0
                tp.cur = None
                for bid in _ints(v.find("Beats")):
                    bt = beats.get(bid)
                    if bt is None:
                        continue
                    r = rhythms.get(int(bt.find("Rhythm").get("ref"))) if bt.find("Rhythm") is not None else None
                    dur = TICKS_QUARTER
                    tn = 0
                    if r is not None:
                        den = VALUES.get((_text(r, "NoteValue") or "quarter").lower(), 4)
                        dur = WHOLE / den
                        dots = r.find("AugmentationDot")
                        if dots is not None:
                            c = int(dots.get("count") or 1)
                            dur *= 2 - 1 / (2 ** c)
                        tup = r.find("PrimaryTuplet")
                        if tup is not None and int(tup.get("num") or 1) > 0:
                            dur *= int(tup.get("den") or 1) / int(tup.get("num") or 1)
                            tn = int(tup.get("num") or 1)
                    if bt.find("GraceNotes") is not None:
                        continue
                    tp.beat(int(round(pos)), dur, tn)
                    row = []
                    for nid in _ints(bt.find("Notes")):
                        n = notes.get(nid)
                        if n is None:
                            continue
                        sp, fp = _prop(n, "String"), _prop(n, "Fret")
                        if sp is None or fp is None:
                            continue
                        s_gp = int(_text(sp, "String"))
                        s = nstr - 1 - s_gp
                        if not 0 <= s < 6:
                            continue
                        tie = n.find("Tie")
                        if tie is not None and tie.get("destination") == "true":
                            if s in last:
                                merge_tie(last[s], _techs(n, bt, {}, s), dur)
                                last[s][3] += dur
                            continue
                        dead = _prop(n, "Muted") is not None
                        fret = -1 if dead else int(_text(fp, "Fret"))
                        snd = fret + off[s] if fret >= 0 and off[s] and fret + off[s] >= 0 else None
                        note = [s, fret, snd, dur, _techs(n, bt, legato, s)]
                        last[s] = note
                        row.append(note)
                    if row:
                        ev.setdefault(int(round(pos)), []).extend(row)
                    pos += dur
        out.append((ticks, ev, tp.out()))

    tempo = 100
    for a in root.findall("./MasterTrack/Automations/Automation"):
        if (_text(a, "Type") or "").lower() == "tempo":
            try:
                tempo = int(float((_text(a, "Value") or "100").split()[0]))
            except Exception:
                pass
            break
    steps, spb, first, nn = build_steps(out)
    if not nn:
        return {"error": "That track has no notes. Pick another track."}
    title = " - ".join(x for x in [(_text(root, "Score/Artist") or "").strip(), (_text(root, "Score/Title") or "").strip()] if x)
    return {"title": title, "bpm": tempo, "spb": spb, "bpb": max(2, min(12, first // TICKS_QUARTER or 4)),
            "steps": steps, "tracks": info, "track": track, "notes": nn}
