"""Fretwork - guitar practice app for Windows.

Opens Fretwork in its own window (uses the Edge WebView2 engine built into
Windows 10/11) and adds tab search, which a browser page cannot do.
"""
import json
import os
import re
import pathlib
import sys
import threading
import time
import urllib.parse
import urllib.request

import webview

APP_NAME = "Fretwork"


def resource(name):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, name)


def data_dir():
    root = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    path = os.path.join(root, APP_NAME)
    os.makedirs(path, exist_ok=True)
    return path


def _get_json(url):
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0) Fretwork/1.0",
                 "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=12) as r:
        return json.loads(r.read().decode("utf-8"))


def _clean_title(t):
    t = re.sub(r"\s*@\s*Ultimate-Guitar\.com.*$", "", t or "", flags=re.I)
    t = re.sub(r"\s*\((ver|version)\s*\d+\)", "", t, flags=re.I)
    t = re.sub(r"\s+(official\s+)?(chords|tabs?|bass tabs?|ukulele chords|guitar pro|power tab)\b", "", t, flags=re.I)
    m = re.match(r"\s*(.+?)\s+by\s+(.+?)\s*$", t)
    return f"{m.group(2)} - {m.group(1)}" if m else t.strip()


def _read_clipboard():
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes
        u, k = ctypes.windll.user32, ctypes.windll.kernel32
        u.GetClipboardData.restype = wintypes.HANDLE
        k.GlobalLock.argtypes = [wintypes.HGLOBAL]
        k.GlobalLock.restype = ctypes.c_void_p
        k.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
        if not u.OpenClipboard(None):
            return ""
        try:
            h = u.GetClipboardData(13)  # CF_UNICODETEXT
            if not h:
                return ""
            ptr = k.GlobalLock(h)
            try:
                return ctypes.wstring_at(ptr) if ptr else ""
            finally:
                k.GlobalUnlock(h)
        finally:
            u.CloseClipboard()
    try:
        import tkinter
        r = tkinter.Tk()
        r.withdraw()
        try:
            return r.clipboard_get()
        finally:
            r.destroy()
    except Exception:
        return ""


BAR_JS = r"""
(function(){
 if(window.__fwBar&&document.getElementById('fw-bar'))return;
 window.__fwBar=1;window.__fwCmd=null;
 var h=document.createElement('div');h.id='fw-bar';
 var s=h.attachShadow({mode:'open'});
 s.innerHTML='<style>:host{all:initial}.b{position:fixed;top:0;left:0;right:0;height:44px;z-index:2147483647;display:flex;gap:8px;align-items:center;padding:0 12px;background:#14161a;color:#f2efe9;font:600 14px system-ui,sans-serif;border-bottom:2px solid #e8a33d;box-sizing:border-box}button{font:inherit;cursor:pointer;border:1px solid #4a4e57;background:#23262c;color:inherit;border-radius:6px;padding:6px 12px;min-height:32px}button:hover{border-color:#e8a33d}button.p{background:#e8a33d;color:#111;border-color:#e8a33d}.t{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-weight:400;opacity:.85}</style><div class="b"><button id="bk">\u2190 Back to Fretwork</button><button id="pb" title="Go back one page on this website">Previous page</button><span class="t" id="t">Open the tab or chord page you want, then press Import.</span><button id="im" class="p">Import this tab</button></div>';
 s.getElementById('bk').onclick=function(){window.__fwCmd='back'};
 s.getElementById('pb').onclick=function(){history.back()};
 s.getElementById('im').onclick=function(){window.__fwCmd='import'};
 window.__fwMsg=function(m){s.getElementById('t').textContent=m};
 document.documentElement.appendChild(h);
 document.documentElement.style.setProperty('margin-top','44px','important');
})();
"""


def _log(msg):
    try:
        import time as _t
        with open(os.path.join(data_dir(), "fretwork.log"), "a", encoding="utf-8") as f:
            f.write(_t.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    except Exception:
        pass


class Api:
    """Functions the page can call as window.pywebview.api.<name>().

    Names starting with _ are kept private (not exposed to the page).
    Fretwork uses ONE window. Opening a tab page loads it in that window with a
    small Fretwork bar on top (Back / Import). Import reads the page text only
    when you press the button, then returns to Fretwork with the text ready."""

    def __init__(self):
        self._win = None
        self._mode = "app"
        self._pending = None
        self._poller = None
        self._home = None

    def _attach(self, window):
        self._win = window
        window.events.loaded += self._on_loaded

    def _app_url(self, frag=""):
        # Return to the exact address the app started from (same origin keeps saved songs and progress)
        base = (self._home or pathlib.Path(resource("fretwork.html")).resolve().as_uri()).split("#")[0]
        return base + frag

    def _on_loaded(self):
        if self._mode == "web":
            try:
                self._win.evaluate_js(BAR_JS)
            except Exception:
                pass

    def _poll(self):
        while True:
            time.sleep(0.35)
            if self._mode != "web":
                continue
            try:
                cmd = self._win.evaluate_js("(function(){var c=window.__fwCmd;window.__fwCmd=null;return c||''})()")
            except Exception:
                continue
            if cmd == "back":
                self._go_app("#songs")
            elif cmd == "import":
                self._do_import()
            elif cmd == "gp":
                r = self.import_gp()
                if r.get("cancelled"):
                    continue
                if r.get("error"):
                    try:
                        self._win.evaluate_js("window.__fwMsg&&window.__fwMsg(" + json.dumps(r["error"]) + ")")
                    except Exception:
                        pass
                    continue
                self._pending = {"gp": r}
                self._go_app("#songs")

    def _go_app(self, frag):
        self._mode = "app"
        self._win.load_url(self._app_url(frag))

    def _browser_get(self, url, timeout=30):
        """Download a URL from inside the browser pane (the page itself asks, like a normal visitor)."""
        self._win.evaluate_js(
            "window.__fwR=null;fetch(" + json.dumps(url) + ").then(function(r){if(!r.ok)throw new Error('HTTP '+r.status);return r.text()})"
            ".then(function(t){window.__fwR=t}).catch(function(e){window.__fwR='__FWERR__ '+e});0")
        t0 = time.time()
        while time.time() - t0 < timeout:
            time.sleep(0.3)
            v = self._win.evaluate_js("window.__fwR")
            if v is not None:
                if v.startswith("__FWERR__"):
                    raise RuntimeError(v[10:])
                return v.encode("utf-8")
        raise RuntimeError("download timed out")

    def _getter(self, url):
        try:
            return self._browser_get(url)
        except Exception as e:
            _log("browser download failed for " + url + ": " + str(e))
            import songsterr_import
            try:
                return songsterr_import._http(url)
            except Exception as e2:
                raise RuntimeError(f"browser said: {e}; direct said: {e2}")

    def _do_import_songsterr(self):
        import songsterr_import
        try:
            url = self._win.get_current_url() or ""
            raw = self._win.evaluate_js("(document.getElementById('state')||{}).textContent||''") or ""
            m = re.search(r"-s(\d+)(?:[/?#t-]|$)", url.split("?")[0])
            meta = None
            if raw:
                try:
                    meta = songsterr_import.parse_state(raw)
                except Exception as e:
                    _log("state parse failed: " + str(e))
            if meta is None or (m and int(m.group(1)) != meta["songId"]):
                # Songsterr is a single-page site: the saved state may be from an earlier song. Reload this page's data.
                _log(f"state mismatch or missing (url id {m.group(1) if m else None}, state id {meta and meta['songId']}); refetching {url}")
                meta = songsterr_import.parse_state(self._browser_get(url).decode("utf-8", "replace"))
            _log(f"songsterr meta: song {meta['songId']} rev {meta['revisionId']} image {meta['image']} tracks {[t['i'] for t in meta['tracks']]}")
            r = songsterr_import.convert(meta, None, self._getter)
        except Exception as e:
            import traceback
            _log("songsterr import failed: " + traceback.format_exc())
            r = {"error": f"Could not read the tab from Songsterr ({e}). Try again, or use a Guitar Pro file."}
        if r.get("error"):
            try:
                self._win.evaluate_js("window.__fwMsg&&window.__fwMsg(" + json.dumps(r["error"]) + ")")
            except Exception:
                pass
            return
        r["ss"] = meta
        self._pending = {"gp": r}
        self._go_app("#songs")

    def ss_convert(self, meta, part_id=None):
        """Switch to another Songsterr track of an already imported song."""
        import songsterr_import
        try:
            r = songsterr_import.convert(meta, part_id, self._getter)
        except Exception as e:
            _log("songsterr track failed: " + str(e))
            return {"error": f"Could not load that track ({e})."}
        r["ss"] = meta
        return r

    def _do_import(self):
        try:
            url = self._win.get_current_url() or ""
        except Exception:
            url = ""
        if "songsterr.com" in url:
            return self._do_import_songsterr()
        try:
            text = self._win.evaluate_js("document.body ? document.body.innerText : ''") or ""
            _log(f"text import from {url}: {len(text)} chars, start: {text[:2000]!r}")
            title = self._win.evaluate_js("document.title") or ""
        except Exception:
            text = title = ""
        if not text.strip():
            try:
                self._win.evaluate_js("window.__fwMsg&&window.__fwMsg('The page is still loading. Wait a moment and press Import again.')")
            except Exception:
                pass
            return
        self._pending = {"text": text, "title": _clean_title(title)}
        self._go_app("#songs")

    def open_page(self, url, title="Tab"):
        """Show a tab or search page inside the Fretwork window."""
        if self._win is None or not str(url).startswith(("http://", "https://")):
            return {"ok": False}
        if self._mode == "app":
            try:
                self._home = self._win.get_current_url() or self._home
            except Exception:
                pass
        self._mode = "web"
        if self._poller is None:
            self._poller = threading.Thread(target=self._poll, daemon=True)
            self._poller.start()
        self._win.load_url(url)
        return {"ok": True}

    def import_gp(self, path=None):
        """Choose a Guitar Pro file (.gp3 .gp4 .gp5) and convert it to Fretwork steps."""
        if not path:
            kind = getattr(getattr(webview, "FileDialog", None), "OPEN", None) or webview.OPEN_DIALOG
            start = os.path.join(os.path.expanduser("~"), "Downloads")
            try:
                got = self._win.create_file_dialog(
                    kind, directory=start if os.path.isdir(start) else "", allow_multiple=False,
                    file_types=("Guitar Pro files (*.gp;*.gp3;*.gp4;*.gp5)", "All files (*.*)"))
            except Exception as e:
                return {"error": f"Could not open the file dialog ({e})."}
            if not got:
                return {"cancelled": True}
            path = got[0]
        return self.gp_convert(path, None)

    def gp_convert(self, path, track=None):
        try:
            ext = os.path.splitext(str(path))[1].lower()
            if ext == ".gpx":
                return {"error": "Guitar Pro 6 files (.gpx) are not supported yet. Use a .gp (Guitar Pro 7 or 8), .gp5, .gp4 or .gp3 version, or import the song from Songsterr."}
            if ext == ".gp":
                import gp7_import
                r = gp7_import.convert(path, track)
            else:
                import gp_import
                r = gp_import.convert(path, track)
        except Exception as e:
            import traceback
            _log("guitar pro import failed: " + traceback.format_exc())
            ext = os.path.splitext(str(path))[1].lower()
            return {"error": f"Could not read that file ({e}). Details are in fretwork.log."}
        if r.get("error"):
            return r
        r["path"] = path
        if not r.get("title"):
            r["title"] = os.path.splitext(os.path.basename(path))[0]
        return r

    def take_pending(self):
        """Text imported from a tab page, handed to Fretwork once after it reloads."""
        p, self._pending = self._pending, None
        return p or {}

    def clipboard(self):
        if self._mode != "app":
            return ""
        try:
            return _read_clipboard()
        except Exception:
            return ""

    def search(self, query):
        q = urllib.parse.quote((query or "").strip())
        if not q:
            return {"results": [], "error": "Type a song or artist first."}
        urls = [
            f"https://www.songsterr.com/api/songs?size=25&pattern={q}",
            f"https://www.songsterr.com/a/ra/songs.json?pattern={q}",
        ]
        last_err = ""
        for url in urls:
            try:
                data = _get_json(url)
            except Exception as e:  # try the next address
                last_err = str(e)
                continue
            if isinstance(data, dict):
                data = data.get("songs") or data.get("records") or []
            out = []
            for s in data[:25]:
                sid = s.get("songId") or s.get("id")
                title = s.get("title")
                artist = s.get("artist") or ""
                if isinstance(artist, dict):
                    artist = artist.get("name", "")
                if not (sid and title):
                    continue
                slug = re.sub(r"[^a-z0-9]+", "-", f"{artist} {title}".lower()).strip("-")
                out.append({
                    "artist": artist,
                    "title": title,
                    "url": f"https://www.songsterr.com/a/wsa/{slug}-tab-s{sid}",
                })
            return {"results": out, "error": "" if out else "No tabs found. Try the artist name or another spelling."}
        return {"results": [], "error": "Search failed (" + last_err + "). Use the links below instead."}


def main():
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
    api = Api()
    window = webview.create_window(
        "Fretwork",
        url=resource("fretwork.html"),
        js_api=api,
        width=1280,
        height=860,
        min_size=(420, 600),
    )
    api._attach(window)
    # private_mode=False + storage_path keeps your songs and progress between runs
    try:
        webview.start(private_mode=False, storage_path=data_dir(), icon=resource("fretwork.ico"))
    except TypeError:  # older pywebview without the icon argument
        webview.start(private_mode=False, storage_path=data_dir())


if __name__ == "__main__":
    main()
