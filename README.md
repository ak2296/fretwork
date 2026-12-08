# Fretwork

A guitar practice app for Windows.

- **A 9-level course, 131 exercises**: chords and strumming, finger dexterity, scales, two levels of rock and metal rhythm (power chords, palm muting, chugs, gallops, downpicking, tremolo picking, riffs, grooves, barre chords), two levels of lead guitar where every technique has a drill plus licks that use it together with earlier skills (hammer-ons, pull-offs, legato, slides, bends, vibrato, double stops, speed picking, string skipping, sweeping, tapping, octaves, arpeggios) ending in full solos, scales across the neck and modes, and fingerpicking.
- **Scale and mode trainer**: any key, 12 scales and modes, box positions (7 three-notes-per-string shapes or 5 pentatonic shapes), diagonal, along one string, or all positions connected; up and down, groups of 3 or 4, thirds; optional legato. The fretboard shows the whole shape with roots ringed.
- **Speed trainer**: a click that speeds up every few loops until you reach your target tempo; log clean runs and track your best tempo.
- **Songsterr tabs**: search, press Open on a Songsterr result, press **Import this tab**. You get the full tab with every note, rhythm, bars, repeats and tempo; pick the lead track under Edit.
- **Guitar Pro files**: on the Songs tab press **Import a Guitar Pro file you already have** (.gp, .gp3, .gp4, .gp5). Notes, rhythm, note lengths, bars, repeats and tempo are exact and show like the practices; pick the track you want next to the song.
- **Your songs**: search, open a tab or chord page inside the app (a bar on top has Back and Import this tab), press **Import this tab** and you return with it ready to save. Lyrics and page clutter are ignored; tabs and chord sheets (including slash chords) are recognised. Or paste from the clipboard.
- **Progress**: minutes practised per day, course progress per level, best clean tempo for everything you log.

## Download

Get **FretworkSetup.exe** from the [latest release](../../releases/tag/latest) and run it. It installs Fretwork for your user (no admin rights needed), adds it to the Start menu, optionally to the desktop, and to Windows' list of installed apps for uninstalling. **Fretwork.exe** in the same release is the portable version that runs without installing.

Windows may show a SmartScreen warning the first time because the app is not code-signed. Click **More info → Run anyway**.

## How it's built

- `fretwork.html`: the whole app interface (drills, player, songs, progress).
- `fretwork_app.py`: opens the interface in its own window (Edge WebView2) and provides tab search.
- Every push to `main` builds a new `Fretwork.exe` with GitHub Actions and publishes it as the `latest` release.
- To build locally instead, run `Build Fretwork.bat` (needs Python).

## Playing techniques
Imported tabs keep their techniques, show them on the tab and play them: bends (with the amount, pre-bends and releases), hammer-ons and pull-offs (H / P arcs, the second note is not picked), slides (to the next note, into and out of a note), vibrato, palm mute (P.M. bracket), natural, artificial, pinch and tapped harmonics (diamonds), ghost notes, muted notes (x), tapping (T) and triplets or other tuplets (bracket with a number). A **What do the symbols mean?** panel under the tab explains the ones in the song you are playing. Re-import a song you added before to get the techniques.

## Shredder lab (levels 10 to 15)
Six levels aimed at six specific problems, 27 drills that do not repeat the earlier ones:
- **10 Brain to fingers**: rest bars for mental rehearsal, random-order notes, chunked cells, starting on the beat from silence.
- **11 Finger independence**: planted fingers, non-adjacent pairs, building a shape and holding it.
- **12 Speed ceiling**: burst bar then rest bar, one beat on and one off, doubling, sixteenths into thirty-seconds, triplets into sextuplets.
- **13 Landing accuracy**: fret-marker leaps, jumps with a rest to prepare, the same jumps blind, guide-finger glides, random landings.
- **14 Picking hand**: picking on muted strings, even and odd numbers of notes per string, starting on the upstroke.
- **15 Hands together**: fret before the pick, pick that keeps moving through rests, groups of five and seven.

What is evidence and what is not: mental rehearsal (Pascual-Leone 1995, Bernardi 2013) and short rests between short practice bouts (Bönstrup 2019, with the 2025 PNAS caveat that part of that gain may be short-term recovery) come from research on keyboard and piano sequence tasks, not guitar. Finger coupling ("enslaving") is documented anatomy and neuroscience. Random note order, the speed-burst, gear-change and landing methods are common teaching practice (Premier Guitar, tonebase, Guitar World and others), not controlled trials. Nothing here has been tested on a large group of guitarists.

## Sound
Guitar notes are real recordings (clean, overdrive, distortion, acoustic) chosen with the **Sound** picker; **Simple synth** is the old plucked-string sound. Samples: FluidR3_GM by Frank Wen, Creative Commons Attribution 3.0, via [MIDI.js soundfonts](https://github.com/gleitz/midi-js-soundfonts) (MIT). `tools/make_samples.py` rebuilds the embedded samples.
