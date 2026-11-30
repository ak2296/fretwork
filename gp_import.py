"""Guitar Pro (.gp3 .gp4 .gp5) to Fretwork steps.

Every note keeps its string and fret, rhythm is kept on a grid, bar lines
are kept. Output steps look exactly like the ones the practices use."""
import math

STD = [64, 59, 55, 50, 45, 40]  # MIDI of strings 1..6 (high e to low E), standard tuning
TICKS_QUARTER = 960


class Tup:
    """Collects tuplet groups (start, end, n) inside one bar while beats are read in order.
    A group ends when it holds n beats, when its length reaches a whole 1, 2 or 4 beats
    (so a quarter plus an eighth triplet closes correctly), or at an explicit stop flag."""

    def __init__(self):
        self.groups, self.cur = [], None

    def beat(self, pos, dur, n, start=None, stop=None):
        if n and n > 1:
            if self.cur is None or start or (start is None and self.cur[3] >= n):
                self.cur = [pos, pos, n, 0]
                self.groups.append(self.cur)
            self.cur[1] = pos + dur
            self.cur[3] += 1
            if stop or (start is None and stop is None and round(self.cur[1] - self.cur[0]) in (960, 1920, 3840)):
                self.cur = None
        else:
            self.cur = None

    def out(self):
        return [(g[0], g[1], g[2]) for g in self.groups]


def merge_tie(note, tech, bt):
    """A tied note carries on the earlier one: keep its vibrato and the rest of its bend."""
    if not tech or len(note) < 5 or note[4] is None:
        return
    t, d0 = note[4], note[3]
    tot = d0 + bt
    if tech.get("v") and not t.get("v"):
        t["v"] = tech["v"]
    if tech.get("b") and tot > 0:
        f = d0 / tot
        old = [[round(p * f, 3), v] for p, v in t["b"]] if t.get("b") else [[0, 0.0], [round(f, 3), 0.0]]
        t["b"] = old + [[round(f + (1 - f) * p, 3), v] for p, v in tech["b"]]


def tech_clean(t):
    return {k: v for k, v in t.items() if v}


def _guitar_tracks(song):
    out = []
    for i, t in enumerate(song.tracks):
        if getattr(t, "isPercussionTrack", False) or len(t.strings) < 6:
            continue
        n = 0
        for m in t.measures:
            for v in m.voices:
                for b in v.beats:
                    n += len(b.notes)
        out.append({"i": i, "name": (t.name or f"Track {i + 1}").strip(), "notes": n,
                    "strings": len(t.strings)})
    return out


def _pick(tracks):
    if not tracks:
        return None
    good = [t for t in tracks if t["notes"] > 0]
    if not good:
        return tracks[0]["i"]
    pref = [t for t in good if any(k in t["name"].lower() for k in ("lead", "guitar", "solo", "riff", "main"))]
    pool = pref or good
    return max(pool, key=lambda t: t["notes"])["i"]


def build_steps(bars):
    """bars: list of (ticks_in_bar, {offset_ticks: [(string_idx, fret, sound_or_None)]}).
    Returns (steps, spb, first_bar_ticks, note_positions)."""
    while bars and not bars[0][1]:  # drop silent bars at the start
        bars = bars[1:]
    slot = TICKS_QUARTER
    for b in bars:
        slot = math.gcd(slot, int(b[0]))
        for o in b[1]:
            slot = math.gcd(slot, o) if o else slot
    slot = math.gcd(slot, TICKS_QUARTER)
    if slot < 80:  # too fine to show; 80 and up keeps triplets and sixteenths exact
        slot = 120
    spb = TICKS_QUARTER // slot

    steps, k = [], 0
    for b in bars:
        ticks, ev = b[0], b[1]
        groups = b[2] if len(b) > 2 else []
        base = len(steps)
        n_slots = max(1, round(ticks / slot))
        snap = {}
        for o, ns in ev.items():
            snap.setdefault(min(n_slots - 1, round(o / slot)), []).extend(ns)
        pos = sorted(snap)
        gaps = [b - a for a, b in zip(pos, pos[1:])]
        unit = min(gaps) if gaps else spb
        if unit >= spb:  # quarter notes or slower: all downstrokes
            unit = n_slots + 1
        for j in range(n_slots):
            ns = snap.get(j, [])
            seen, row, hold = set(), [], 0
            for note in ns:
                s, f, snd = note[0], note[1], note[2]
                if s in seen:
                    continue
                seen.add(s)
                tech = note[4] if len(note) > 4 and note[4] else None
                row.append([s, f, snd, tech] if tech else ([s, f, snd] if snd is not None else [s, f]))
                if len(note) > 3 and note[3]:
                    hold = max(hold, round(note[3] / slot))
            st = {"n": row, "bar": j == 0}
            if row:
                st["p"] = "d" if (j // unit) % 2 == 0 else "u"
                if hold > 1:
                    st["len"] = int(hold)
            steps.append(st)
        for g0, g1, gn in groups:  # triplet / tuplet brackets
            a = min(n_slots - 1, max(0, round(g0 / slot)))
            z = min(n_slots - 1, max(a, round(g1 / slot) - 1))
            if any(steps[base + k]["n"] for k in range(a, z + 1)):
                steps[base + a]["tu"] = [int(gn), z - a + 1]
    first = bars[0][0] if bars else 4 * TICKS_QUARTER
    while steps and not steps[-1]["n"]:
        steps.pop()
    nn = sum(1 for s in steps if s["n"])
    return steps, spb, first, nn


def _techs(n, b, fret, legato, s, gp):
    """Playing techniques of one note as a small dict (see the runner for the symbols)."""
    e, t = n.effect, {}
    try:
        if e.bend and e.bend.points:
            t["b"] = [[round(p.position / 12.0, 3), p.value / 2.0] for p in e.bend.points]  # semitones
        if legato.pop(s, False):
            t["l"] = 1
        if e.hammer:
            legato[s] = True
        for sl in e.slides or []:
            nm = sl.name
            if nm == "shiftSlideTo":
                t["sl"] = "s"
            elif nm == "legatoSlideTo":
                t["sl"] = "l"
                legato[s] = True
            elif nm == "outDownwards":
                t["so"] = "d"
            elif nm == "outUpwards":
                t["so"] = "u"
            elif nm == "intoFromBelow":
                t["si"] = "b"
            elif nm == "intoFromAbove":
                t["si"] = "a"
        if e.vibrato or b.effect.vibrato:
            t["v"] = 1
        if e.palmMute:
            t["pm"] = 1
        if e.ghostNote:
            t["gh"] = 1
        if e.harmonic:
            k = type(e.harmonic).__name__
            t["hm"] = {"NaturalHarmonic": "n", "ArtificialHarmonic": "a", "PinchHarmonic": "p",
                       "TappedHarmonic": "t", "SemiHarmonic": "a"}.get(k, "a")
        if b.effect.slapEffect.name == "tapping":
            t["tp"] = 1
    except Exception:
        pass
    return tech_clean(t)


def convert(path, track=None):
    import guitarpro
    song = guitarpro.parse(path)
    tracks = _guitar_tracks(song)
    if not tracks:
        return {"error": "No guitar track with six strings found in that file."}
    if track is None or track not in [t["i"] for t in tracks]:
        track = _pick(tracks)
    tr = song.tracks[track]
    tuning = [s.value for s in sorted(tr.strings, key=lambda s: s.number)][:6]
    off = [tuning[k] - STD[k] for k in range(6)]

    last = {}
    legato = {}  # strings whose next note is joined (hammer-on, pull-off or legato slide)
    bars = []  # per bar: (ticks, {offset: [notes]}, tuplet groups)
    for m in tr.measures:
        h = m.header
        ticks = h.timeSignature.numerator * (4 * TICKS_QUARTER // h.timeSignature.denominator.value)
        ev = {}
        tup = Tup()
        for v in m.voices:
            for b in v.beats:
                try:
                    bt = int(b.duration.time)
                except Exception:
                    bt = TICKS_QUARTER
                try:
                    tup.beat(int(b.start - h.start), bt, b.duration.tuplet.enters)
                except Exception:
                    pass
                notes = []
                for n in b.notes:
                    if n.type == guitarpro.NoteType.rest or n.string > 6:
                        continue
                    s = n.string - 1
                    if n.type == guitarpro.NoteType.tie:
                        if s in last:
                            merge_tie(last[s], _techs(n, b, 0, {}, s, guitarpro), bt)
                            last[s][3] += bt  # a tied note keeps the earlier note ringing
                        continue
                    fret = -1 if n.type == guitarpro.NoteType.dead else int(n.value)
                    sound = fret + off[s] if fret >= 0 and off[s] != 0 and fret + off[s] >= 0 else None
                    note = [s, fret, sound, bt, _techs(n, b, fret, legato, s, guitarpro)]
                    last[s] = note
                    notes.append(note)
                if notes:
                    ev.setdefault(int(b.start - h.start), []).extend(notes)
            tup.cur = None
        bars.append((ticks, ev, tup.out()))

    steps, spb, first, nn = build_steps(bars)
    if not nn:
        return {"error": "That track has no notes. Pick another track."}
    title = " - ".join(x for x in [(song.artist or "").strip(), (song.title or "").strip()] if x)
    return {"title": title, "bpm": int(song.tempo), "spb": spb, "bpb": max(2, min(12, first // TICKS_QUARTER or 4)),
            "steps": steps, "tracks": tracks, "track": track, "notes": nn}
