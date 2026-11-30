"""Read a tab from Songsterr and turn it into Fretwork steps.

Songsterr pages carry a small JSON block (id="state") that names the song,
revision and tracks. Each track's notes are a JSON file on Songsterr's CDN.
Notes keep their exact string and fret, the rhythm and the bar lines."""
import json
import re
import urllib.request

from gp_import import STD, TICKS_QUARTER, Tup, build_steps, merge_tie, tech_clean

CDN = ("https://dqsljvtekg760.cloudfront.net", "https://d3d3l6a6rcgkaf.cloudfront.net")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"
WHOLE = 4 * TICKS_QUARTER


def parse_state(text):
    """From the page's state JSON text (or whole page HTML) to a small meta dict."""
    if "id=\"state\"" in text or "id='state'" in text:
        m = re.search(r'<script[^>]*id=["\']state["\'][^>]*>(.*?)</script>', text, re.S)
        if not m:
            raise ValueError("Could not find the tab data on that page.")
        text = m.group(1)
    cur = (json.loads(text).get("meta") or {}).get("current") or {}
    sid, rid, img = cur.get("songId"), cur.get("revisionId"), cur.get("image")
    if not (sid and rid and img):
        raise ValueError("That page has no Songsterr tab data. Open a song's tab page first.")
    if not re.fullmatch(r"(?=.{1,100}$)[\w-]+(\.[\w-]+)*", str(img)):
        raise ValueError("Unexpected tab data.")
    tracks = []
    for t in cur.get("tracks") or []:
        if not isinstance(t.get("partId"), int) or t.get("isDrums"):
            continue
        ins = t.get("instrumentId") or 0
        name = (t.get("title") or t.get("name") or t.get("instrument") or f"Part {t['partId'] + 1}")
        tracks.append({"i": t["partId"], "name": str(name)[:80], "ins": ins,
                       "tuning": t.get("tuning") if isinstance(t.get("tuning"), list) else None})
    return {"songId": int(sid), "revisionId": int(rid), "image": str(img),
            "title": " - ".join(x for x in [str(cur.get("artist") or "").strip(), str(cur.get("title") or "").strip()] if x),
            "tracks": tracks}


def _score(t):
    n = t["name"].lower()
    ins = t.get("ins", 0)
    if ins == 1024 or "drum" in n or "bass" in n or ins in range(32, 40) or "vocal" in n:
        return -1
    s = 1
    if ins in range(24, 32) or "guitar" in n:
        s += 4
    if "lead" in n or "solo" in n:
        s += 3
    if ins in (29, 30):
        s += 2
    elif ins in (27, 28):
        s += 1
    return s


def pick_part(tracks):
    ranked = sorted(tracks, key=lambda t: -_score(t))
    return ranked[0]["i"] if ranked and _score(ranked[0]) > 0 else (tracks[0]["i"] if tracks else None)


def _http(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json,*/*", "Referer": "https://www.songsterr.com/", "Origin": "https://www.songsterr.com"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def fetch_part(meta, part_id, getter=_http):
    errs = []
    for base in CDN:
        url = f"{base}/{meta['songId']}/{meta['revisionId']}/{meta['image']}/{part_id}.json"
        try:
            return json.loads(getter(url).decode("utf-8"))
        except Exception as e:  # try the other CDN host
            errs.append(f"{url} -> {e}")
    raise RuntimeError("Could not download the notes from Songsterr: " + " | ".join(errs))


def _beat_ticks(b):
    d = b.get("duration") or [1, 4]
    t = WHOLE * d[0] / d[1]
    n = b.get("tuplet")
    if n and n > 1:
        norm = 1 << (n.bit_length() - 1) if n & (n - 1) else n // 2
        norm = max(2, norm if norm < n else n // 2)
        t = t * norm / n
    return t


def _expand(measures):
    """Play order with repeats and numbered endings."""
    order, start, i = [], 0, 0
    n = len(measures)
    seen_close = {}
    while i < n and len(order) < 800:
        m = measures[i]
        if m.get("repeatStart"):
            start = i
        order.append(i)
        reps = m.get("repeat") or m.get("repeatCount")
        if reps and reps > 1 and seen_close.get(i, 1) < reps:
            p = seen_close.get(i, 1) + 1
            seen_close[i] = p
            sec = []
            for j in range(start, i + 1):
                ae = measures[j].get("alternateEnding")
                if ae:
                    nums = ae if isinstance(ae, list) else [k + 1 for k in range(8) if ae >> k & 1]
                    if p not in nums:
                        continue
                sec.append(j)
            order.extend(sec[:max(0, 800 - len(order))])
            if p < reps:
                # keep looping: re-close this measure on the next pass
                while p < reps and len(order) < 800:
                    p += 1
                    seen_close[i] = p
                    for j in range(start, i + 1):
                        ae = measures[j].get("alternateEnding")
                        if ae:
                            nums = ae if isinstance(ae, list) else [k + 1 for k in range(8) if ae >> k & 1]
                            if p not in nums:
                                continue
                        order.append(j)
        i += 1
    return order


def _techs(n, b, legato, s):
    """Playing techniques of one Songsterr note (bend, hammer/pull, slide, vibrato, palm mute, ...)."""
    t = {}
    try:
        bd = n.get("bend") or {}
        pts = bd.get("points") or []
        if pts:
            top = max(max(p.get("position", 0) for p in pts), 1)
            top = 60 if top <= 60 else top
            t["b"] = [[round(p.get("position", 0) / top, 3), round(p.get("tone", 0) / 50.0, 2)] for p in pts]
        if legato.pop(s, False):
            t["l"] = 1
        if n.get("hp"):
            legato[s] = True
        sl = (n.get("slide") or "").lower()
        if sl == "shift":
            t["sl"] = "s"
        elif sl == "legato":
            t["sl"] = "l"
            legato[s] = True
        elif sl in ("out_down", "downwards"):
            t["so"] = "d"
        elif sl == "out_up":
            t["so"] = "u"
        elif sl in ("into_from_below", "below"):
            t["si"] = "b"
        elif sl == "into_from_above":
            t["si"] = "a"
        if n.get("vibrato") or n.get("wideVibrato") or b.get("vibrato") or b.get("wideVibrato"):
            t["v"] = 2 if (n.get("wideVibrato") or b.get("wideVibrato")) else 1
        if b.get("palmMute"):
            t["pm"] = 1
        if n.get("ghost"):
            t["gh"] = 1
        h = (n.get("harmonic") or "").lower()
        if h:
            t["hm"] = {"natural": "n", "artificial": "a", "pinch": "p", "tap": "t", "tapped": "t"}.get(h, "a")
            if n.get("harmonicFret") is not None:
                t["hf"] = n.get("harmonicFret")
        if n.get("tapped") or n.get("tap"):
            t["tp"] = 1
    except Exception:
        pass
    return tech_clean(t)


def convert_part(rev, tuning=None):
    tuning = (rev.get("tuning") or tuning or STD)[:6]
    off = [tuning[k] - STD[k] if k < len(tuning) else 0 for k in range(6)]
    ms = rev.get("measures") or []
    sig, sigs = [4, 4], []
    for m in ms:
        if m.get("signature"):
            sig = m["signature"]
        sigs.append(sig)
    last = {}
    legato = {}
    bars = []
    for idx in _expand(ms):
        m, sg = ms[idx], sigs[idx]
        ticks = int(round(WHOLE * sg[0] / sg[1]))
        ev = {}
        tup = Tup()
        for v in m.get("voices") or []:
            pos = 0.0
            tup.cur = None
            for b in v.get("beats") or []:
                if b.get("graceNote"):
                    continue
                notes = []
                bt = _beat_ticks(b)
                tup.beat(int(round(pos)), bt, b.get("tuplet"), True if b.get("tupletStart") else None, True if b.get("tupletStop") else None)
                for n in b.get("notes") or []:
                    if n.get("rest") or b.get("rest") or "string" not in n:
                        continue
                    s = n["string"]
                    if not 0 <= s < 6:
                        continue
                    if n.get("tie"):
                        if s in last:
                            merge_tie(last[s], _techs(n, b, {}, s), bt)
                            last[s][3] += bt  # a tied note keeps the earlier note ringing
                        continue
                    if "fret" not in n:
                        continue
                    fret = -1 if n.get("dead") else int(n["fret"])
                    snd = fret + off[s] if fret >= 0 and off[s] and fret + off[s] >= 0 else None
                    note = [s, fret, snd, bt, _techs(n, b, legato, s)]
                    last[s] = note
                    notes.append(note)
                if notes:
                    ev.setdefault(int(round(pos)), []).extend(notes)
                pos += bt
        bars.append((ticks, ev, tup.out()))
    tempo = ((rev.get("automations") or {}).get("tempo") or [{}])[0].get("bpm") or 100
    steps, spb, first, nn = build_steps(bars)
    if not nn:
        return {"error": "That track has no notes. Pick another track."}
    return {"bpm": int(tempo), "spb": spb, "bpb": max(2, min(12, first // TICKS_QUARTER or 4)), "steps": steps, "notes": nn}


def convert(meta, part_id=None, getter=_http):
    if part_id is None or part_id not in [t["i"] for t in meta["tracks"]]:
        part_id = pick_part(meta["tracks"])
    if part_id is None:
        return {"error": "No guitar track found in that Songsterr tab."}
    rev = fetch_part(meta, part_id, getter)
    tr = next(t for t in meta["tracks"] if t["i"] == part_id)
    r = convert_part(rev, tr.get("tuning"))
    if r.get("error"):
        return r
    r.update({"title": meta["title"], "track": part_id, "tracks": [{"i": t["i"], "name": t["name"], "notes": 0} for t in meta["tracks"]]})
    return r
