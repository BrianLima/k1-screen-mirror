import fcntl
import hashlib
import io
import json
import mmap
import os
import re
import select
import signal
import struct
import threading
import time
import urllib.request
import zlib
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, HTTPServer
from socketserver import ThreadingMixIn

from PIL import Image

LISTEN = ("127.0.0.1", 8081)
MIN_INTERVAL = 0.2
STREAM_INTERVAL = 0.5
KEEPALIVE = 5.0
MAX_STREAMS = 3
TOUCH_TIMEOUT = 2.0
FRESH = 10.0
WAKE_INTERVAL = 3.0
VIEWER_TIMEOUT = 10.0
MOONRAKER = "http://127.0.0.1:7125"
LED_INTERVAL = 5.0
BACKLIGHT = "/sys/class/backlight/backlight_pwm0/bl_power"
BACKLIGHT_ON, BACKLIGHT_OFF = "0", "4"
WAKE_POINT = (0.104, 0.5)
FLUIDD = "/usr/data/fluidd"
PANEL_TAG = '<script defer src="./webcam2/panel.js"></script>'
FBIOGET_VSCREENINFO = 0x4600
EVIOCGRAB = 0x80044590
EVENT = struct.Struct("llHHi")

EV_SYN, EV_KEY, EV_ABS = 0, 1, 3
SYN_REPORT, SYN_MT_REPORT = 0, 2
BTN_TOUCH = 0x14A
ABS_MT_TOUCH_MAJOR, ABS_MT_WIDTH_MAJOR = 0x30, 0x32
ABS_MT_POSITION_X, ABS_MT_POSITION_Y = 0x35, 0x36
ABS_MT_TRACKING_ID = 0x39

PAGE = b"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Printer screen</title>
<style>
html,body{margin:0;height:100%;background:#000;overflow:hidden}
body{display:flex;flex-direction:column;color:#ddd;font:14px Roboto,sans-serif}
#bar{flex:none;box-sizing:border-box;height:40px;padding:0 8px;display:flex;
align-items:center;gap:8px;background:#28282b}
#state{flex:1;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
.on #state{color:#ffb74d}
#view{position:relative;flex:1;min-height:0;display:flex;
align-items:center;justify-content:center}
img{display:block;width:min(100vw,calc((100vh - 40px)*5/3));aspect-ratio:5/3;
user-select:none;-webkit-user-select:none}
.on img{cursor:pointer;touch-action:none}
#hint{position:absolute;inset:0;display:none;align-items:center;
justify-content:center;color:#999;font-size:16px;pointer-events:none}
button{font:inherit;color:#eee;background:#424246;border:0;border-radius:4px;
padding:6px 12px;cursor:pointer}
button.main{background:#1976d2}
dialog{box-sizing:border-box;width:min(380px,calc(100vw - 16px));
max-height:calc(100vh - 16px);overflow:auto;padding:16px;border:0;
border-radius:6px;color:#eee;background:#2d2d30}
dialog::backdrop{background:rgba(0,0,0,.6)}
dialog h1{margin:0 0 8px;font-size:16px;font-weight:500}
dialog p{margin:0 0 12px;line-height:1.4}
dialog label{display:flex;gap:8px;margin:0 0 12px;cursor:pointer}
dialog small{display:block;color:#aaa}
.actions{display:flex;justify-content:flex-end;gap:8px}
</style>
</head>
<body>
<div id="bar">
<span id="state"></span>
<button id="toggle" type="button"></button>
<button id="gear" type="button">Settings</button>
</div>
<div id="view">
<img id="screen" alt="Printer screen" draggable="false">
<div id="hint"></div>
</div>
<dialog id="confirm">
<h1>Control the printer screen?</h1>
<p>Clicks will act as real touches on the printer, including Print, Stop and
heater buttons.</p>
<div class="actions">
<button id="cancel" type="button" autofocus>Cancel</button>
<button id="accept" type="button" class="main">Enable control</button>
</div>
</dialog>
<dialog id="settings">
<h1>Printer screen settings</h1>
<label><input id="skip" type="checkbox"><span>Enable control without asking
<small>Skips the confirmation box.</small></span></label>
<label><input id="start" type="checkbox"><span>Start with control enabled
<small>Applies the next time this view is opened.</small></span></label>
<p><small>Saved in this browser, for this printer only.</small></p>
<div class="actions">
<button id="close" type="button" class="main">Close</button>
</div>
</dialog>
<script>
const $ = name => document.getElementById(name);
const SKIP = 'printerScreenSkipConfirm', START = 'printerScreenStartEnabled';
let control = false;

function setControl(on) {
  if (!on) release();
  control = on;
  document.body.classList.toggle('on', on);
  $('state').textContent = on ? 'Control enabled' : 'View only';
  $('toggle').textContent = on ? 'Switch to view only' : 'Enable control';
}
$('toggle').addEventListener('click', () => {
  if (control) setControl(false);
  else if (localStorage.getItem(SKIP) === '1') setControl(true);
  else $('confirm').showModal();
});
$('cancel').addEventListener('click', () => $('confirm').close());
$('accept').addEventListener('click', () => {
  $('confirm').close();
  setControl(true);
});
$('gear').addEventListener('click', () => {
  $('skip').checked = localStorage.getItem(SKIP) === '1';
  $('start').checked = localStorage.getItem(START) === '1';
  $('settings').showModal();
});
$('close').addEventListener('click', () => $('settings').close());
for (const [name, key] of [['skip', SKIP], ['start', START]])
  $(name).addEventListener('change', e =>
    localStorage.setItem(key, e.target.checked ? '1' : '0'));
const img = document.getElementById('screen');
const hint = document.getElementById('hint');
const id = Math.random().toString(36).slice(2);
let fastUntil = 0, timer = 0, loading = false, url = '';
let pressed = null, last = null, heartbeat = 0, queue = [], sending = false;

function showHint(text) {
  hint.textContent = text;
  hint.style.display = text ? 'flex' : 'none';
}
function schedule(ms) {
  clearTimeout(timer);
  timer = setTimeout(refresh, ms);
}
async function refresh() {
  if (loading || document.hidden) return;
  loading = true;
  try {
    const r = await fetch('?action=snapshot', {cache: 'no-store'});
    if (!r.ok) throw new Error(r.status);
    const next = URL.createObjectURL(await r.blob());
    img.src = next;
    if (url) URL.revokeObjectURL(url);
    url = next;
    showHint(r.headers.get('X-Screen-Blank') === '1' ?
      'Waking the screen...' : '');
  } catch (e) {
    showHint('Printer screen unavailable, retrying');
  }
  loading = false;
  schedule(Date.now() < fastUntil ? 100 : 700);
}
function point(e) {
  const r = img.getBoundingClientRect();
  const clamp = n => Math.min(1, Math.max(0, n));
  return {u: clamp((e.clientX - r.left) / r.width),
          v: clamp((e.clientY - r.top) / r.height)};
}
function send(type, p) {
  const tail = queue[queue.length - 1];
  if (type === 'move' && tail && tail.type === 'move') Object.assign(tail, p);
  else queue.push({id, type, ...p});
  fastUntil = Date.now() + 5000;
  pump();
}
async function pump() {
  if (sending) return;
  sending = true;
  while (queue.length) {
    const event = queue.shift();
    try {
      await fetch('touch', {method: 'POST', body: JSON.stringify(event),
        headers: {'Content-Type': 'application/json', 'X-Screen-Touch': '1'}});
    } catch (e) {}
  }
  sending = false;
  schedule(50);
}
function release() {
  if (pressed === null) return;
  clearInterval(heartbeat);
  pressed = null;
  send('up', last);
}
img.addEventListener('pointerdown', e => {
  if (!control || e.button !== 0 || pressed !== null) return;
  e.preventDefault();
  img.setPointerCapture(e.pointerId);
  pressed = e.pointerId;
  last = point(e);
  send('down', last);
  heartbeat = setInterval(() => send('move', last), 500);
});
img.addEventListener('pointermove', e => {
  if (e.pointerId !== pressed) return;
  last = point(e);
  send('move', last);
});
img.addEventListener('pointerup', e => {
  if (e.pointerId !== pressed) return;
  last = point(e);
  release();
});
img.addEventListener('pointercancel', release);
img.addEventListener('contextmenu', e => control && e.preventDefault());
window.addEventListener('blur', release);
document.addEventListener('visibilitychange', () => {
  if (document.hidden) release(); else schedule(0);
});
setControl(localStorage.getItem(START) === '1');
refresh();
</script>
</body>
</html>
"""


PANEL_JS = b"""(() => {
const KEY = 'printerScreenCollapsed';
const OPEN = 'M7.41,15.41L12,10.83L16.59,15.41L18,14L12,8L6,14L7.41,15.41Z';
const CLOSED = 'M7.41,8.58L12,13.17L16.59,8.58L18,10L12,16L6,10L7.41,8.58Z';
const MONITOR = 'M21,16H3V4H21M21,2H3C1.89,2 1,2.89 1,4V16A2,2 0 0,0 3,18H10V20H8V22H16V20H14V18H21A2,2 0 0,0 23,16V4C23,2.89 22.1,2 21,2Z';
const WINDOW = 'M14,3V5H17.59L7.76,14.83L9.17,16.24L19,6.41V10H21V3M19,19H5V5H12V3H5C3.89,3 3,3.9 3,5V19A2,2 0 0,0 5,21H19A2,2 0 0,0 21,19V12H19V19Z';
const icon = d => '<svg viewBox="0 0 24 24" width="24" height="24" ' +
  'style="fill:currentColor;display:block"><path d="' + d + '"></path></svg>';
let card = null;

function build(column) {
  const model = column.querySelector('.collapsable-card');
  const title = model && model.querySelector('.collapsable-card-title');
  if (!title) return null;
  const root = model.cloneNode(false);
  root.id = 'printer-screen-card';
  root.removeAttribute('style');
  const head = title.cloneNode(false);
  head.innerHTML = '<div style="display:flex;align-items:center;width:100%">' +
    '<span style="margin-right:8px">' + icon(MONITOR) + '</span>' +
    '<span class="font-weight-light" style="flex:1">Printer screen</span>' +
    '<a href="./webcam2/" target="_blank" rel="noopener" title="Open in a new tab" ' +
    'style="color:inherit;padding:6px">' + icon(WINDOW) + '</a>' +
    '<button type="button" title="Collapse or expand" ' +
    'style="color:inherit;padding:6px"></button></div>';
  const body = document.createElement('div');
  body.style.containerType = 'inline-size';
  const button = head.querySelector('button');
  const draw = () => {
    const collapsed = localStorage.getItem(KEY) === '1';
    button.innerHTML = icon(collapsed ? CLOSED : OPEN);
    body.innerHTML = collapsed ? '' : '<iframe src="./webcam2/" ' +
      'title="Printer screen" style="display:block;width:100%;border:0;' +
      'height:calc(60cqw + 40px);background:#000"></iframe>';
  };
  button.addEventListener('click', () => {
    localStorage.setItem(KEY, localStorage.getItem(KEY) === '1' ? '0' : '1');
    draw();
  });
  draw();
  root.append(head, body);
  return root;
}
function place() {
  if (card && card.isConnected) return;
  const lists = [...document.querySelectorAll('main .app-draggable')].filter(
    e => e.parentElement.className.includes('col') &&
      e.querySelector('.collapsable-card'));
  if (!/^#\\/?(\\?|$)/.test(location.hash || '#/') || !lists.length) return;
  const list = lists[Math.min(1, lists.length - 1)];
  card = build(list);
  if (card) list.parentElement.insertBefore(card, list);
}
setInterval(place, 1000);
})();
"""


class Screen:
    def __init__(self, device="/dev/fb0"):
        self.fd = os.open(device, os.O_RDONLY)
        self.width, self.height, _, virtual_height, _, _, bpp = self._info()
        if bpp != 32:
            raise RuntimeError("unsupported framebuffer depth: %d" % bpp)
        self.frame_size = self.width * self.height * 4
        self.map = mmap.mmap(self.fd, self.width * virtual_height * 4,
                             mmap.MAP_SHARED, mmap.PROT_READ)
        self.lock = threading.Lock()
        self.checked = 0.0
        self.crc = None
        self.result = None

    def _info(self):
        raw = fcntl.ioctl(self.fd, FBIOGET_VSCREENINFO, b"\0" * 160)
        return struct.unpack("7I", raw[:28])

    def frame(self):
        with self.lock:
            now = time.monotonic()
            if self.result and now - self.checked < MIN_INTERVAL:
                return self.result
            start = self._info()[5] * self.width * 4
            data = self.map[start:start + self.frame_size]
            crc = zlib.crc32(data)
            if crc != self.crc:
                image = Image.frombuffer("RGB", (self.width, self.height),
                                         data, "raw", "BGRX", 0, 1)
                blank = image.getbbox() is None
                out = io.BytesIO()
                image.transpose(Image.ROTATE_90).save(out, "JPEG", quality=75)
                self.result = (out.getvalue(), blank)
                self.crc = crc
            self.checked = time.monotonic()
            return self.result


class LedWaker:
    """Tell led_idle.cfg, if it is installed, about taps on the screen."""

    def __init__(self):
        self.tapped = threading.Event()
        threading.Thread(target=self._run, daemon=True).start()

    def _call(self, path, data=None):
        with urllib.request.urlopen(MOONRAKER + path, data, 10) as response:
            return json.loads(response.read().decode())["result"]

    def _notify(self):
        if ("gcode_macro LED_IDLE_TOUCH"
                not in self._call("/printer/objects/list")["objects"]):
            return
        status = self._call("/printer/objects/query?print_stats")["status"]
        if status["print_stats"]["state"] not in ("printing", "paused"):
            self._call("/printer/gcode/script?script=LED_IDLE_TOUCH", b"")

    def _run(self):
        while True:
            self.tapped.wait()
            self.tapped.clear()
            try:
                self._notify()
            except (OSError, HTTPException, KeyError, ValueError):
                pass
            time.sleep(LED_INTERVAL)


class Touch:
    def __init__(self, width, height, device="/dev/input/event0"):
        self.fd = os.open(device, os.O_RDWR | os.O_NONBLOCK)
        self.width, self.height = width, height
        self.lock = threading.RLock()
        self.owner = None
        self.updated = 0.0
        self.dark = False
        self.touched = False
        self.woken = 0.0
        self._backlight(BACKLIGHT_ON)
        threading.Thread(target=self._watchdog, daemon=True).start()
        threading.Thread(target=self._panel_reader, daemon=True).start()

    def _backlight(self, value):
        with open(BACKLIGHT, "w") as f:
            f.write(value)

    def _grab(self, on):
        fcntl.ioctl(self.fd, EVIOCGRAB, 1 if on else 0)

    def _drain(self):
        try:
            while os.read(self.fd, EVENT.size * 64):
                pass
        except BlockingIOError:
            pass

    def _write(self, events):
        now = time.time()
        sec, usec = int(now), int(now % 1 * 1000000)
        os.write(self.fd, b"".join(
            EVENT.pack(sec, usec, *event) for event in events))

    def _contact(self, u, v):
        x = min(self.width - 1, int((1 - v) * self.width))
        y = min(self.height - 1, int(u * self.height))
        self._write([
            (EV_KEY, BTN_TOUCH, 1),
            (EV_ABS, ABS_MT_POSITION_X, x),
            (EV_ABS, ABS_MT_POSITION_Y, y),
            (EV_ABS, ABS_MT_TOUCH_MAJOR, 30),
            (EV_ABS, ABS_MT_WIDTH_MAJOR, 30),
            (EV_ABS, ABS_MT_TRACKING_ID, 0),
            (EV_SYN, SYN_MT_REPORT, 0),
            (EV_SYN, SYN_REPORT, 0)])

    def _press(self, owner, u, v):
        if self.dark:
            self._grab(False)
        self.owner = owner
        self.pressed = time.monotonic()
        self._contact(u, v)

    def _release(self):
        self.owner = None
        self._write([(EV_KEY, BTN_TOUCH, 0),
                     (EV_SYN, SYN_MT_REPORT, 0),
                     (EV_SYN, SYN_REPORT, 0)])
        self._drain()
        self.touched = False
        if self.dark:
            self._grab(True)

    def handle(self, owner, kind, u, v):
        with self.lock:
            if kind == "down":
                if self.owner is not None:
                    return False
                self._press(owner, u, v)
                led.tapped.set()
            elif owner != self.owner:
                return False
            elif kind == "move":
                self._contact(u, v)
            else:
                time.sleep(max(0, self.pressed + 0.08 - time.monotonic()))
                self._release()
            self.updated = time.monotonic()
            return True

    def wake_app(self):
        """Wake the sleeping UI while keeping the physical panel dark."""
        with self.lock:
            now = time.monotonic()
            if self.owner is not None or now - self.woken < WAKE_INTERVAL:
                return
            self.woken = now
            if not self.dark:
                self._backlight(BACKLIGHT_OFF)
                self.dark = True
                self._grab(True)
            self._press("wake", *WAKE_POINT)
            time.sleep(0.08)
            self._release()

    def light_up(self):
        with self.lock:
            if self.dark:
                self.dark = False
                self._grab(False)
                self._backlight(BACKLIGHT_ON)

    def _panel_reader(self):
        """Use the first physical tap on a dark panel only to light it up."""
        while True:
            select.select([self.fd], [], [])
            with self.lock:
                try:
                    data = os.read(self.fd, EVENT.size * 64)
                except BlockingIOError:
                    continue
                if self.owner is None and any(
                        event[2:] == (EV_KEY, BTN_TOUCH, 1)
                        for event in EVENT.iter_unpack(data)):
                    led.tapped.set()
                if not self.dark or self.owner is not None:
                    self.touched = False
                    continue
                for event in EVENT.iter_unpack(data):
                    if event[2:4] == (EV_KEY, BTN_TOUCH):
                        if event[4]:
                            self.touched = True
                        elif self.touched:
                            self.touched = False
                            self.light_up()

    def _watchdog(self):
        while True:
            time.sleep(0.5)
            with self.lock:
                if (self.owner is not None
                        and time.monotonic() - self.updated > TOUCH_TIMEOUT):
                    self._release()


class Mirror:
    def __init__(self):
        self.viewed = 0.0
        self.good = None
        self.good_at = 0.0
        threading.Thread(target=self._hand_back, daemon=True).start()

    def frame(self):
        now = self.viewed = time.monotonic()
        jpeg, blank = screen.frame()
        if not blank:
            self.good, self.good_at = jpeg, now
            return jpeg, False
        touch.wake_app()
        if self.good and now - self.good_at < FRESH:
            return self.good, False
        return jpeg, True

    def _hand_back(self):
        """Once nobody is watching and the UI sleeps again, restore stock."""
        while True:
            time.sleep(2)
            if (touch.dark and time.monotonic() - self.viewed > VIEWER_TIMEOUT
                    and screen.frame()[1]):
                touch.light_up()


def write_file(path, text):
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        f.write(text)
    os.chmod(path + ".tmp", 0o644)
    os.replace(path + ".tmp", path)


def patch_fluidd():
    index, worker = FLUIDD + "/index.html", FLUIDD + "/sw.js"
    if time.time() - max(os.path.getmtime(index),
                         os.path.getmtime(worker)) < 5:
        return
    with open(index, encoding="utf-8") as f:
        html = f.read()
    if PANEL_TAG in html or "</body>" not in html:
        return
    html = html.replace("</body>", PANEL_TAG + "\n  </body>", 1)
    with open(worker, encoding="utf-8") as f:
        script = f.read()
    revision = hashlib.md5(html.encode()).hexdigest()
    script = re.sub(r'(\{"revision":")[^"]*(","url":"index\.html"\})',
                    r'\g<1>%s\g<2>' % revision, script)
    write_file(index, html)
    write_file(worker, script)


def keep_fluidd_patched():
    while True:
        try:
            patch_fluidd()
        except OSError:
            pass
        time.sleep(10)


def stop(*args):
    with open(BACKLIGHT, "w") as f:
        f.write(BACKLIGHT_ON)
    os._exit(0)

class Handler(BaseHTTPRequestHandler):
    timeout = 20

    def do_GET(self):
        if "action=stream" in self.path:
            self.stream()
        elif "action=snapshot" in self.path:
            jpeg, blank = mirror.frame()
            self.reply(200, "image/jpeg", jpeg,
                       {"X-Screen-Blank": "1" if blank else "0"})
        elif self.path == "/panel.js":
            self.reply(200, "text/javascript; charset=utf-8", PANEL_JS)
        else:
            self.reply(200, "text/html; charset=utf-8", PAGE)

    def do_POST(self):
        if (self.path != "/touch"
                or self.headers.get("X-Screen-Touch") != "1"
                or self.headers.get_content_type() != "application/json"):
            self.reply(403, "text/plain", b"forbidden")
            return
        try:
            length = int(self.headers["Content-Length"])
            if not 0 < length <= 500:
                raise ValueError("bad length")
            event = json.loads(self.rfile.read(length).decode())
            owner, kind = str(event["id"]), event["type"]
            u, v = float(event["u"]), float(event["v"])
            if kind not in ("down", "move", "up") or not (
                    0 <= u <= 1 and 0 <= v <= 1):
                raise ValueError("bad event")
        except (KeyError, TypeError, ValueError):
            self.reply(400, "text/plain", b"bad request")
            return
        done = touch.handle(owner, kind, u, v)
        self.reply(200 if done else 409, "text/plain",
                   b"ok" if done else b"busy")

    def reply(self, status, content_type, body, headers=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def stream(self):
        if not streams.acquire(blocking=False):
            self.send_error(503, "Too many viewers")
            return
        try:
            self.send_response(200)
            self.send_header("Content-Type",
                             "multipart/x-mixed-replace; boundary=frame")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()
            last, sent = None, 0.0
            while True:
                jpeg = mirror.frame()[0]
                now = time.monotonic()
                if jpeg is not last or now - sent > KEEPALIVE:
                    self.wfile.write(
                        b"--frame\r\nContent-Type: image/jpeg\r\n"
                        b"Content-Length: %d\r\n\r\n" % len(jpeg)
                        + jpeg + b"\r\n")
                    last, sent = jpeg, now
                time.sleep(STREAM_INTERVAL)
        except OSError:
            pass
        finally:
            streams.release()

    def log_message(self, *args):
        pass


class Server(ThreadingMixIn, HTTPServer):
    daemon_threads = True


if __name__ == "__main__":
    os.nice(19)
    screen = Screen()
    led = LedWaker()
    touch = Touch(screen.width, screen.height)
    mirror = Mirror()
    signal.signal(signal.SIGTERM, stop)
    threading.Thread(target=keep_fluidd_patched, daemon=True).start()
    streams = threading.BoundedSemaphore(MAX_STREAMS)
    Server(LISTEN, Handler).serve_forever()
