"""Guitar Pro (.gp3 .gp4 .gp5) to Fretwork steps.

Every note keeps its string and fret, rhythm is kept on a grid, bar lines
are kept. Output steps look exactly like the ones the practices use."""
import math

STD = [64, 59, 55, 50, 45, 40]  # MIDI of strings 1..6 (high e to low E), standard tuning
TICKS_QUARTER = 960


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
    for ticks, ev in bars:
        slot = math.gcd(slot, ticks)
        for o in ev:
            slot = math.gcd(slot, o) if o else slot
    slot = math.gcd(slot, TICKS_QUARTER)
    if slot < 120:
        slot = 120
    while TICKS_QUARTER % slot:
        slot = math.gcd(slot, TICKS_QUARTER)
        if slot < 120:
            slot = 120
            break
    spb = TICKS_QUARTER // slot

    steps, k = [], 0
    for ticks, ev in bars:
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
                row.append([s, f, snd] if snd is not None else [s, f])
                if len(note) > 3 and note[3]:
                    hold = max(hold, round(note[3] / slot))
            st = {"n": row, "bar": j == 0}
            if row:
                st["p"] = "d" if (j // unit) % 2 == 0 else "u"
                if hold > 1:
                    st["len"] = int(hold)
            steps.append(st)
    first = bars[0][0] if bars else 4 * TICKS_QUARTER
    while steps and not steps[-1]["n"]:
        steps.pop()
    nn = sum(1 for s in steps if s["n"])
    return steps, spb, first, nn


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
    bars = []  # per bar: (ticks, [(offset, [(string_idx, fret, sound)])])
    for m in tr.measures:
        h = m.header
        ticks = h.timeSignature.numerator * (4 * TICKS_QUARTER // h.timeSignature.denominator.value)
        ev = {}
        for v in m.voices:
            for b in v.beats:
                try:
                    bt = int(b.duration.time)
                except Exception:
                    bt = TICKS_QUARTER
                notes = []
                for n in b.notes:
                    if n.type == guitarpro.NoteType.rest or n.string > 6:
                        continue
                    s = n.string - 1
                    if n.type == guitarpro.NoteType.tie:
                        if s in last:
                            last[s][3] += bt  # a tied note keeps the earlier note ringing
                        continue
                    fret = -1 if n.type == guitarpro.NoteType.dead else int(n.value)
                    sound = fret + off[s] if fret >= 0 and off[s] != 0 and fret + off[s] >= 0 else None
                    note = [s, fret, sound, bt]
                    last[s] = note
                    notes.append(note)
                if notes:
                    ev.setdefault(int(b.start - h.start), []).extend(notes)
        bars.append((ticks, ev))

    steps, spb, first, nn = build_steps(bars)
    if not nn:
        return {"error": "That track has no notes. Pick another track."}
    title = " - ".join(x for x in [(song.artist or "").strip(), (song.title or "").strip()] if x)
    return {"title": title, "bpm": int(song.tempo), "spb": spb, "bpb": max(2, min(12, first // TICKS_QUARTER or 4)),
            "steps": steps, "tracks": tracks, "track": track, "notes": nn}
