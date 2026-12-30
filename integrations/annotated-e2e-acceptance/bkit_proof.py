#!/usr/bin/env python3
"""bkit proof driver for the annotated-e2e-acceptance skill (default on macOS).

Drives the bkit CLI (`bkit` on PATH, or $BKIT_BIN) and writes the same proof timeline JSON
that `compose_proof.py` consumes:

    {"video": "/abs/case1.mp4", "label": "KASUS 1 DARI 2 · ...",
     "timeline": [{"t": 0.0, "url": "host/path"},
                  {"t": 0.5, "kind": "step", "text": "..."},
                  {"t": 2.0, "kind": "ok", "text": "..."},
                  {"t": 3.0, "kind": "end", "text": ""}]}

bkit records the picture, the red pointer (native red circle) and red boxes (`mark`).
`compose_proof.py` adds the title cards, address strip, caption band, reading time and cuts.
Captions are never drawn on the page.

Example case script (run with `python3 case1.py`):

    import sys; sys.path.insert(0, '<skill>/scripts')
    from bkit_proof import Proof

    with Proof('/abs/case1.mp4', label='KASUS 1 DARI 2 · STAF') as p:
        p.open('https://example.test/cart')          # off-camera, 1440x900
        p.start()                                    # video-start + pointer on
        p.cap('Kita buka keranjang.')
        p.click('role=button[name="Cart"]')
        p.box('role=button[name="Cart"]')
        p.pass_cap('Totalnya sama: 2 barang.', lambda: p.eval_json("document.querySelector('#total').textContent") == '2')
        p.wait(1200)
        p.box()                                      # clear the box

Requires a Dormer engine that supports video/mark/pointer (the local Dormer fork). If
bkit or that engine is not available, fall back to the Playwright proof driver.
"""
from __future__ import annotations

import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse

NO_MARK = '.__bkit_no_such_element__'


class ProofError(RuntimeError):
    """Raised when a bkit command fails or a green caption's check returns false."""


class Proof:
    def __init__(self, video, label='', viewport=(1440, 900), binary=None, engine=None,
                 session=None, timeline_path=None):
        self.video = pathlib.Path(video).expanduser().resolve()
        if self.video.exists():
            raise ProofError(f'{self.video} already exists; video-start refuses to overwrite')
        self.video.parent.mkdir(parents=True, exist_ok=True)
        self.timeline_path = (pathlib.Path(timeline_path).expanduser().resolve()
                              if timeline_path else self.video.with_suffix('.json'))
        self.label = label
        self.viewport = tuple(viewport)
        self.binary = binary or os.environ.get('BKIT_BIN') or shutil.which('bkit')
        if not self.binary:
            raise ProofError('bkit not found on PATH; install bkit or use the Playwright fallback')
        self.engine = engine or os.environ.get('BKIT_ENGINE_DIR') or os.environ.get('BKIT_ENGINE')
        self.state = pathlib.Path(tempfile.mkdtemp(prefix='bkit-proof-state-', dir='/tmp'))
        self.cwd = pathlib.Path(tempfile.mkdtemp(prefix='bkit-proof-cwd-', dir='/tmp'))
        self.session = session or f'proof{os.getpid()}{int(time.time() * 1000) % 100000}'
        self.env = dict(os.environ, BKIT_STATE=str(self.state), BKIT_SESSION=self.session)
        if self.engine:
            self.env['PATH'] = str(self.engine) + os.pathsep + self.env.get('PATH', '')
        self.events = []
        self.t0 = None
        self.started = False
        self.closed = False
        self._last_url = ''

    # -- lifecycle ---------------------------------------------------------
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        try:
            self.stop()
        except Exception:
            if exc_type is None:
                raise
        return False

    def _now(self):
        return round(time.monotonic() - self.t0, 3) if self.t0 is not None else 0.0

    def run(self, args, timeout=90, allow_fail=False):
        try:
            p = subprocess.run([str(self.binary)] + [str(a) for a in args], cwd=self.cwd, env=self.env,
                               capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            raise ProofError(f'bkit {args} timed out after {timeout}s') from None
        if p.returncode != 0 and not allow_fail:
            raise ProofError(f'bkit {args} failed rc={p.returncode}: {(p.stdout + p.stderr)[-500:]}')
        return p

    def open(self, url, width=None, height=None):
        """Open a fresh session and tab off-camera, at the recording viewport."""
        w, h = self.viewport if width is None else (width, height)
        self.run(['open', url, '--width', str(w), '--height', str(h)])
        return self

    def start(self):
        """Start recording: bkit video-start + pointer on; t0 is the recording clock."""
        if self.started:
            raise ProofError('recording already started')
        if self.video.exists():
            raise ProofError(f'{self.video} already exists; video-start refuses to overwrite')
        self.run(['video-start', str(self.video)])
        self.t0 = time.monotonic()
        self.started = True
        self.run(['pointer', 'on'])
        self.note_url(force=True)
        return self

    def stop(self):
        """Stop recording, write the proof timeline JSON, kill the session, clean temp state."""
        if self.closed:
            return self.timeline_path
        try:
            if self.started:
                self.run(['video-stop'], allow_fail=True)
                self.events.append({'t': self._now(), 'kind': 'end', 'text': ''})
                self.events.sort(key=lambda e: e['t'])
                self.timeline_path.write_text(json.dumps(
                    {'video': str(self.video), 'label': self.label, 'timeline': self.events},
                    ensure_ascii=False, indent=2), encoding='utf-8')
                self.started = False
        finally:
            try:
                self.run(['kill'], timeout=20, allow_fail=True)
            finally:
                shutil.rmtree(self.state, ignore_errors=True)
                shutil.rmtree(self.cwd, ignore_errors=True)
                self.closed = True
        return self.timeline_path

    # -- captions ----------------------------------------------------------
    def _push(self, kind, text):
        if not self.started:
            raise ProofError('not recording: call start() first')
        self.events.append({'t': self._now(), 'kind': kind, 'text': text})

    def cap(self, text, kind='step', dwell=0.45):
        """Blue step (`step`), red problem (`bad`) or `skip` (cut out until next caption)."""
        if kind == 'ok':
            raise ProofError('a green caption needs a check: use pass_cap(text, check)')
        if kind not in ('step', 'bad', 'skip'):
            raise ValueError(f'unknown caption kind: {kind}')
        self._push(kind, text)
        time.sleep(dwell)

    def pass_cap(self, text, check, dwell=1.2):
        """Green result only when check() returns True; otherwise red caption and raise."""
        try:
            ok = check() is True
        except Exception as exc:  # a failed check is a red caption, never green
            ok = False
            sys.stderr.write(f'check error: {exc}\n')
        self._push('ok' if ok else 'bad', text)
        time.sleep(dwell if ok else 1.5)
        if not ok:
            raise ProofError(f'NOT PROVEN: {text}')
        return True

    # -- url / status ------------------------------------------------------
    def status(self):
        p = self.run(['--json', 'status'])
        return json.loads(p.stdout)

    def _safe_url(self, raw):
        try:
            q = urllib.parse.urlparse(raw)
            return q.netloc + q.path
        except Exception:
            return ''

    def note_url(self, force=False):
        """Record the current host+path (query strings stripped) in the timeline."""
        try:
            url = self.status().get('url', '')
        except Exception:
            return
        safe = self._safe_url(url)
        if not safe:
            return
        if force or safe != self._last_url:
            self._last_url = safe
            self.events.append({'t': self._now(), 'url': safe})

    # -- annotations -------------------------------------------------------
    def box(self, target=None):
        """Draw a red box around one target (CSS, role=..., or ref), or clear it with no target."""
        if target is None:
            self.run(['mark', NO_MARK])
        else:
            if isinstance(target, (list, tuple)):
                if len(target) != 1:
                    raise ProofError('bkit mark draws one box at a time; call box(target) per element')
                target = target[0]
            self.run(['mark', str(target)])

    def pointer(self, visible=True):
        self.run(['pointer', 'on' if visible else 'off'])

    # -- actions -----------------------------------------------------------
    def click(self, target, note=True):
        self.run(['click', str(target)])
        if note:
            self.note_url()

    def dblclick(self, target, note=True):
        self.run(['dblclick', str(target)])
        if note:
            self.note_url()

    def hover(self, target):
        self.run(['hover', str(target)])

    def right_click(self, target):
        self.run(['right-click', str(target)])

    def fill(self, target, text):
        self.run(['fill', str(target), text])

    def type(self, target, text):
        self.run(['type', str(target), text])

    def press(self, key, note=True):
        self.run(['press', str(key)])
        if note:
            self.note_url()

    def select(self, target, value):
        self.run(['select', str(target), str(value)])

    def check(self, target):
        self.run(['check', str(target)])

    def uncheck(self, target):
        self.run(['uncheck', str(target)])

    def upload(self, target, *files):
        self.run(['upload', str(target), *[str(f) for f in files]])

    def goto(self, url):
        self.run(['goto', url])
        self.note_url()

    def reload(self):
        self.run(['reload'])
        self.note_url()

    def resize(self, width, height):
        self.run(['resize', str(width), str(height)])

    # -- inspection / assertions ------------------------------------------
    def eval(self, expression):
        """Raw stdout of `bkit eval` (JSON-encoded value)."""
        return self.run(['eval', expression]).stdout

    def eval_json(self, expression):
        """Evaluate a JS expression and return the parsed JSON value."""
        p = self.run(['eval', f'JSON.stringify({expression})'])
        value = json.loads(p.stdout)
        if isinstance(value, str):
            value = json.loads(value)
        return value

    def snapshot(self):
        return self.run(['snapshot']).stdout

    def find(self, text):
        return self.run(['find', text]).stdout

    def wait_text(self, text, timeout=15000):
        self.run(['wait', 'text', text, '--timeout', str(timeout)])

    def wait_url(self, contains, timeout=15000):
        deadline = time.monotonic() + timeout / 1000.0
        while time.monotonic() < deadline:
            url = self.status().get('url', '')
            if contains in url:
                self.note_url()
                return url
            time.sleep(0.2)
        raise ProofError(f'url did not contain {contains!r} within {timeout} ms')

    def wait(self, ms):
        """Hold the current picture for the reader (no command is sent)."""
        time.sleep(ms / 1000.0)
