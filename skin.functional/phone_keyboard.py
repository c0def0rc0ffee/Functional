"""
<summary>
PHONE-KEYBOARD (roadmap item 25): type into Kodi's keyboard from a phone.
A QR code on the keyboard dialog opens a small page the skin's helper
serves on the box; text typed there lands in the focused field.
</summary>
<remarks>
Three parts, each usable without Kodi so the tests can prove them:

- qr_matrix(text) encodes text as a QR code (byte mode, versions 1 to 10,
  error correction level M) and returns the module grid; png_bytes draws a
  grid as a PNG. No image library is needed, so the code is on the dialog
  for every install.
- PhoneServer serves one page over plain HTTP on the LAN address the box
  uses to reach the network, on a port the Add-ons page declares (8766
  until changed). The page is reached only with the token the QR code
  carries, made fresh each time the switch is turned on and kept in a skin
  string so the code does not change on every start. Text posted to it is
  handed to a callback, which service.py answers with Kodi's own
  Input.SendText, and only while Kodi's keyboard dialog is open; otherwise
  the page is told to open a text field first. Nothing is written to any
  log: not the text, not the token.
- service.py:update_phone_keyboard starts and stops the server with the
  switch, writes the code as a PNG under the skin's add-on data folder, and
  publishes its path and the address as Home properties for
  DialogKeyboard.xml to show.

The page binds to the one address the box uses to reach the network,
never to every interface, and service.py refuses to serve at all when that
address is public rather than private, link local or carrier grade NAT.
It is plain HTTP: the token and the typed text cross the network in clear,
so the help says not to use it for passwords or on a shared network. The
token keeps a casual visitor out; it is not a defence against someone on
the same network who can read the screen, which is the same person who
could pick up the remote. Every connection has a socket timeout, the body
is read only up to its cap, at most PHONE_THREADS requests are served at
once, text is taken as JSON only (so a page from elsewhere needs a
preflight the server never answers) and no more often than POST_GAP
seconds apart, and no request, error or address is ever logged.

WEB-SETTINGS (roadmap item 50): the same server also serves the settings
page under SETTINGS_PATHS, from a web_settings.SettingsSite with its own
token, while that switch is on; with it off those paths are 404. Either
page can be on without the other, and an empty token never matches, so
with only the settings page on the keyboard page cannot be opened.
Changes from the settings page are posted to SETTINGS_SET as JSON, with
the token in the body, and wait for the service's main loop to apply them
(sub item 3). Actions are posted to SETTINGS_ACTION, and the lists file
is fetched from /settings/lists (sub item 4). The settings are exported
from /settings/export and an export file is checked or applied at
SETTINGS_IMPORT (sub item 5). Manage Lists (WEB-LISTS) reads the lists
from /settings/listview and posts each change to SETTINGS_LISTOP.
</remarks>
"""
import hashlib
import json
import os
import secrets
import socket
import struct
import threading
import time
import unicodedata
import urllib.parse
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DEFAULT_PORT = 8766
TEXT_MAX = 4000
BODY_MAX = TEXT_MAX * 6 + 200     # JSON with escaped text
PHONE_THREADS = 8                  # requests served at once; the rest get 503
POST_GAP = 0.25                    # seconds between accepted texts
# <summary>WEB-SETTINGS: the paths of the settings page, served only while
# its switch is on (web_settings.py).</summary>
SETTINGS_PATHS = ("/settings", "/settings/map", "/settings/state", "/settings/lists", "/settings/export",
                  "/settings/listview")

# <summary>WEB-SETTINGS: the path a change from the settings page is posted to.</summary>
SETTINGS_SET = "/settings/set"

# <summary>WEB-SETTINGS: the path an action from the settings page is posted to (sub item 4).</summary>
SETTINGS_ACTION = "/settings/action"

# <summary>WEB-SETTINGS: the path an import file is posted to, and the
# largest body it may be (sub item 5); an export of every row is about 6 KB.</summary>
SETTINGS_IMPORT = "/settings/import"

# <summary>WEB-LISTS: the path a change from Manage Lists is posted to; its
# view is a GET of /settings/listview.</summary>
SETTINGS_LISTOP = "/settings/listop"
IMPORT_BODY_MAX = 128 * 1024
IMPORT_SKIPPED_SHOWN = 50

# <summary>WEB-SETTINGS: seconds a change waits for the main loop to apply
# it, then seconds the box has to read back the new value.</summary>
SET_APPLY_WAIT = 2.0
SET_READ_WAIT = 1.0
SET_READ_STEP = 0.1
CONNECTION_MAX = 20.0              # seconds one connection may last in all, however it trickles
# version: (data codewords, ec codewords per block, blocks as (count, data per block) groups)
# for error correction level M, versions 1 to 10
_VERSIONS = {
    1: (16, 10, ((1, 16),)),
    2: (28, 16, ((1, 28),)),
    3: (44, 26, ((1, 44),)),
    4: (64, 18, ((2, 32),)),
    5: (86, 24, ((2, 43),)),
    6: (108, 16, ((4, 27),)),
    7: (124, 18, ((4, 31),)),
    8: (154, 22, ((2, 38), (2, 39))),
    9: (182, 22, ((3, 36), (2, 37))),
    10: (216, 26, ((4, 43), (1, 44))),
}
_ALIGN = {1: (), 2: (6, 18), 3: (6, 22), 4: (6, 26), 5: (6, 30), 6: (6, 34),
          7: (6, 22, 38), 8: (6, 24, 42), 9: (6, 26, 46), 10: (6, 28, 50)}
_REMAINDER = {1: 0, 2: 7, 3: 7, 4: 7, 5: 7, 6: 7, 7: 0, 8: 0, 9: 0, 10: 0}
_EC_M_FORMAT_BITS = 0   # L 1, M 0, Q 3, H 2

_EXP = [0] * 512
_LOG = [0] * 256


def _tables():
    """<summary>Fills the GF(256) exponent and log tables for the polynomial 0x11D.</summary>"""
    value = 1
    for i in range(255):
        _EXP[i] = value
        _LOG[value] = i
        value <<= 1
        if value & 0x100:
            value ^= 0x11D
    for i in range(255, 512):
        _EXP[i] = _EXP[i - 255]


_tables()


def _gf_mul(a, b):
    """
    <summary>Multiplies two field elements.</summary>
    <param name="a">0 to 255.</param>
    <param name="b">0 to 255.</param>
    <returns>The product in GF(256).</returns>
    """
    if a == 0 or b == 0:
        return 0
    return _EXP[_LOG[a] + _LOG[b]]


def _rs_generator(count):
    """
    <summary>The Reed-Solomon generator polynomial for a number of error correction codewords.</summary>
    <param name="count">Codewords per block.</param>
    <returns>Coefficients, highest power first, leading 1 included.</returns>
    """
    poly = [1]
    for i in range(count):
        root = _EXP[i]
        new = [0] * (len(poly) + 1)
        for j, coef in enumerate(poly):
            new[j] ^= coef
            new[j + 1] ^= _gf_mul(coef, root)
        poly = new
    return poly


def _rs_remainder(data, generator):
    """
    <summary>The error correction codewords of one block.</summary>
    <param name="data">The block's data codewords.</param>
    <param name="generator">From _rs_generator.</param>
    <returns>len(generator) minus one codewords.</returns>
    """
    rem = [0] * (len(generator) - 1)
    for byte in data:
        factor = byte ^ rem[0]
        rem = rem[1:] + [0]
        for i, coef in enumerate(generator[1:]):
            rem[i] ^= _gf_mul(coef, factor)
    return rem


def _codewords(text):
    """
    <summary>The interleaved data and error correction codewords for a text, and the version used.</summary>
    <param name="text">The text, encoded as UTF-8 in byte mode.</param>
    <returns>(version, codewords as a list of ints).</returns>
    <exception cref="ValueError">The text does not fit version 10 at level M (213 bytes).</exception>
    """
    data = text.encode("utf-8")
    for version in range(1, 11):
        capacity, ec_per_block, groups = _VERSIONS[version]
        count_bits = 16 if version >= 10 else 8
        needed = 4 + count_bits + 8 * len(data)
        if needed <= capacity * 8:
            break
    else:
        raise ValueError("text too long for a version 10 code")
    bits = []

    def put(value, width):
        """<summary>Appends a value as a run of bits, most significant first.</summary>"""
        for i in range(width - 1, -1, -1):
            bits.append((value >> i) & 1)

    put(4, 4)
    put(len(data), count_bits)
    for byte in data:
        put(byte, 8)
    put(0, min(4, capacity * 8 - len(bits)))
    while len(bits) % 8:
        bits.append(0)
    stream = [int("".join(str(b) for b in bits[i:i + 8]), 2) for i in range(0, len(bits), 8)]
    pad = (0xEC, 0x11)
    while len(stream) < capacity:
        stream.append(pad[(len(stream) - len(bits) // 8) % 2])
    blocks = []
    at = 0
    for count, size in groups:
        for _ in range(count):
            blocks.append(stream[at:at + size])
            at += size
    generator = _rs_generator(ec_per_block)
    ecs = [_rs_remainder(block, generator) for block in blocks]
    out = []
    longest = max(len(b) for b in blocks)
    for i in range(longest):
        for block in blocks:
            if i < len(block):
                out.append(block[i])
    for i in range(ec_per_block):
        for ec in ecs:
            out.append(ec[i])
    return version, out


def _function_mask(version):
    """
    <summary>The size and the function pattern modules of a version, finders, timing, alignment, dark module and reserved areas drawn.</summary>
    <param name="version">1 to 10.</param>
    <returns>(size, modules, reserved): modules as rows of 0 or 1, reserved as rows of booleans true where no data goes.</returns>
    """
    size = 17 + 4 * version
    modules = [[0] * size for _ in range(size)]
    reserved = [[False] * size for _ in range(size)]

    def finder(cx, cy):
        """<summary>Draws one finder pattern with its separator around (cx, cy).</summary>"""
        for dy in range(-4, 5):
            for dx in range(-4, 5):
                x, y = cx + dx, cy + dy
                if 0 <= x < size and 0 <= y < size:
                    dist = max(abs(dx), abs(dy))
                    modules[y][x] = 1 if dist != 2 and dist != 4 else 0
                    reserved[y][x] = True

    finder(3, 3)
    finder(size - 4, 3)
    finder(3, size - 4)
    for i in range(8, size - 8):
        modules[6][i] = modules[i][6] = 1 - (i % 2)
        reserved[6][i] = reserved[i][6] = True
    centres = _ALIGN[version]
    for cy in centres:
        for cx in centres:
            if (cx == 6 and cy == 6) or (cx == 6 and cy == size - 7) or (cx == size - 7 and cy == 6):
                continue
            for dy in range(-2, 3):
                for dx in range(-2, 3):
                    modules[cy + dy][cx + dx] = 1 if max(abs(dx), abs(dy)) != 1 else 0
                    reserved[cy + dy][cx + dx] = True
    # format information areas, filled in later
    for i in range(9):
        reserved[8][i] = reserved[i][8] = True
    for i in range(8):
        reserved[8][size - 1 - i] = reserved[size - 1 - i][8] = True
    modules[size - 8][8] = 1
    if version >= 7:
        for i in range(18):
            a, b = size - 11 + i % 3, i // 3
            reserved[b][a] = reserved[a][b] = True
    return size, modules, reserved


def _place(modules, reserved, codewords):
    """
    <summary>Writes the codewords into the free modules in the zigzag the standard lays down.</summary>
    <param name="modules">The grid, changed in place.</param>
    <param name="reserved">Which modules hold function patterns.</param>
    <param name="codewords">The interleaved codewords.</param>
    """
    size = len(modules)
    bits = []
    for byte in codewords:
        for i in range(7, -1, -1):
            bits.append((byte >> i) & 1)
    at = 0
    right = size - 1
    while right >= 1:
        if right == 6:
            right = 5
        for vert in range(size):
            for j in range(2):
                x = right - j
                upward = ((right + 1) & 2) == 0
                y = size - 1 - vert if upward else vert
                if not reserved[y][x] and at < len(bits):
                    modules[y][x] = bits[at]
                    at += 1
        right -= 2


def _mask_bit(mask, y, x):
    """
    <summary>Whether a mask pattern flips the module at (row y, column x).</summary>
    <param name="mask">0 to 7.</param>
    <param name="y">Row.</param>
    <param name="x">Column.</param>
    <returns>True to flip.</returns>
    """
    if mask == 0:
        return (x + y) % 2 == 0
    if mask == 1:
        return y % 2 == 0
    if mask == 2:
        return x % 3 == 0
    if mask == 3:
        return (x + y) % 3 == 0
    if mask == 4:
        return (x // 3 + y // 2) % 2 == 0
    if mask == 5:
        return x * y % 2 + x * y % 3 == 0
    if mask == 6:
        return (x * y % 2 + x * y % 3) % 2 == 0
    return ((x + y) % 2 + x * y % 3) % 2 == 0


def _penalty(modules):
    """
    <summary>The standard's four penalty rules, added up, for choosing the mask.</summary>
    <param name="modules">A finished grid.</param>
    <returns>The score; lower is better.</returns>
    """
    size = len(modules)
    score = 0
    for lines in (modules, [list(col) for col in zip(*modules)]):
        for line in lines:
            run = 1
            for i in range(1, size):
                if line[i] == line[i - 1]:
                    run += 1
                    if run == 5:
                        score += 3
                    elif run > 5:
                        score += 1
                else:
                    run = 1
            text = "".join(str(m) for m in line)
            score += 40 * (text.count("10111010000") + text.count("00001011101"))
    for y in range(size - 1):
        for x in range(size - 1):
            if modules[y][x] == modules[y][x + 1] == modules[y + 1][x] == modules[y + 1][x + 1]:
                score += 3
    dark = sum(sum(row) for row in modules)
    percent = dark * 100.0 / (size * size)
    lower = int(percent // 5) * 5
    score += 10 * min(abs(lower - 50), abs(lower + 5 - 50)) // 5
    return score


def _format_bits(mask):
    """
    <summary>The 15 format bits for level M and a mask, BCH coded and masked.</summary>
    <param name="mask">0 to 7.</param>
    <returns>The bits as an int.</returns>
    """
    data = (_EC_M_FORMAT_BITS << 3) | mask
    rem = data
    for _ in range(10):
        rem = (rem << 1) ^ ((rem >> 9) * 0x537)
    return ((data << 10) | rem) ^ 0x5412


def _draw_format(modules, mask):
    """
    <summary>Writes both copies of the format information for a mask.</summary>
    <param name="modules">The grid, changed in place.</param>
    <param name="mask">0 to 7.</param>
    """
    size = len(modules)
    bits = _format_bits(mask)

    def bit(i):
        """<summary>Bit i of the format word.</summary>"""
        return (bits >> i) & 1

    for i in range(6):
        modules[i][8] = bit(i)
    modules[7][8] = bit(6)
    modules[8][8] = bit(7)
    modules[8][7] = bit(8)
    for i in range(9, 15):
        modules[8][14 - i] = bit(i)
    for i in range(8):
        modules[8][size - 1 - i] = bit(i)
    for i in range(8, 15):
        modules[size - 15 + i][8] = bit(i)
    modules[size - 8][8] = 1


def _draw_version(modules, version):
    """
    <summary>Writes both copies of the version information for versions 7 and up.</summary>
    <param name="modules">The grid, changed in place.</param>
    <param name="version">7 to 10.</param>
    """
    if version < 7:
        return
    size = len(modules)
    rem = version
    for _ in range(12):
        rem = (rem << 1) ^ ((rem >> 11) * 0x1F25)
    bits = (version << 12) | rem
    for i in range(18):
        value = (bits >> i) & 1
        a, b = size - 11 + i % 3, i // 3
        modules[b][a] = value
        modules[a][b] = value


def qr_matrix(text):
    """
    <summary>Encodes a text as a QR code.</summary>
    <param name="text">Up to 213 bytes of UTF-8; a URL in practice.</param>
    <returns>Rows of 0 (light) and 1 (dark), the smallest version 1 to 10 that holds the text at level M, best mask chosen.</returns>
    <exception cref="ValueError">The text is too long.</exception>
    """
    version, codewords = _codewords(text)
    size, base, reserved = _function_mask(version)
    _place(base, reserved, codewords)
    best = None
    for mask in range(8):
        grid = [row[:] for row in base]
        for y in range(size):
            for x in range(size):
                if not reserved[y][x] and _mask_bit(mask, y, x):
                    grid[y][x] ^= 1
        _draw_format(grid, mask)
        _draw_version(grid, version)
        score = _penalty(grid)
        if best is None or score < best[0]:
            best = (score, grid)
    return best[1]


def png_bytes(matrix, scale=8, border=4):
    """
    <summary>Draws a module grid as an 8 bit greyscale PNG, dark modules black on white.</summary>
    <param name="matrix">From qr_matrix.</param>
    <param name="scale">Pixels per module.</param>
    <param name="border">Light modules of quiet zone on every side.</param>
    <returns>The PNG file as bytes.</returns>
    """
    size = len(matrix)
    width = (size + 2 * border) * scale
    rows = []
    blank = bytes([0]) + bytes([255]) * width
    for _ in range(border * scale):
        rows.append(blank)
    for row in matrix:
        line = bytearray([0])
        line += bytes([255]) * (border * scale)
        for module in row:
            line += bytes([0 if module else 255]) * scale
        line += bytes([255]) * (border * scale)
        for _ in range(scale):
            rows.append(bytes(line))
    for _ in range(border * scale):
        rows.append(blank)

    def chunk(kind, payload):
        """<summary>One PNG chunk with its length and CRC.</summary>"""
        body = kind + payload
        return struct.pack(">I", len(payload)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", width, width, 8, 0, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b""))


def lan_address():
    """
    <summary>The address this box uses to reach the network, without sending anything.</summary>
    <returns>Dotted IPv4, or "" when there is no route.</returns>
    <remarks>A UDP socket connected to a documentation address picks the
    outgoing interface; nothing is sent. Loopback means no network.</remarks>
    """
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.connect(("192.0.2.1", 9))
            address = sock.getsockname()[0]
        finally:
            sock.close()
    except OSError:
        return ""
    return "" if address.startswith("127.") or address == "0.0.0.0" else address


def new_token():
    """
    <summary>A fresh token for the page address.</summary>
    <returns>Twelve URL safe characters.</returns>
    """
    return secrets.token_urlsafe(9)


def code_name(url):
    """
    <summary>The file name the code for an address is kept under.</summary>
    <param name="url">The page address with its token.</param>
    <returns>phone-qr-<eight hex digits>.png, so a new address gets a new file and Kodi's texture cache never shows an old one.</returns>
    """
    return "phone-qr-%s.png" % hashlib.sha1(url.encode("utf-8")).hexdigest()[:8]


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Type into Kodi</title>
<style>
body{font-family:sans-serif;margin:0;padding:16px;background:#101418;color:#e8e8e8}
h1{font-size:1.2em;margin:0 0 12px}
textarea{width:100%%;box-sizing:border-box;height:7em;font-size:1.1em;padding:10px;border-radius:8px;border:1px solid #3a3a3a;background:#181c22;color:#e8e8e8}
button{font-size:1.1em;padding:12px 18px;margin:12px 8px 0 0;border:0;border-radius:8px;background:#1e88e5;color:#fff}
button.quiet{background:#3a3a3a}
#note{margin-top:14px;color:#b0b0b0;min-height:1.4em}
small{color:#b0b0b0}
</style></head><body>
<h1>Type into Kodi</h1>
<form id="form">
<textarea id="text" autofocus autocomplete="off" placeholder="Type here, then send"></textarea><br>
<button type="button" id="send">Send</button>
<button type="button" id="senddone" class="quiet">Send and finish</button>
</form>
<p id="note">Open a text field on the TV first, then send.</p>
<p><small>Send puts what is here into the field on the TV, replacing what was there. Send and finish presses OK as well.</small></p>
<script>
(function(){
 var token=%(token_js)s;
 var note=document.getElementById('note'),text=document.getElementById('text');
 function send(done){
  fetch('/type',{method:'POST',headers:{'Content-Type':'application/json'},
   body:JSON.stringify({t:token,text:text.value,done:done})})
  .then(function(r){return r.json().then(function(j){return [r.status,j];},function(){return [r.status,null];});})
  .then(function(p){
   var s=p[0],j=p[1];
   if(s===200){note.textContent=done?'Sent and finished.':'Sent.';if(done){text.value='';}text.focus();}
   else if(s===409){note.textContent='Open a text field on the TV first.';}
   else if(s===403){note.textContent='This page has expired. Scan the code again.';}
   else if(s===429){note.textContent='One moment, then send again.';}
   else{note.textContent=j&&j.error?j.error:'Something went wrong.';}
  }).catch(function(){note.textContent='Could not reach the TV.';});
 }
 document.getElementById('send').addEventListener('click',function(){send(0);});
 document.getElementById('senddone').addEventListener('click',function(){send(1);});
 document.getElementById('form').addEventListener('submit',function(e){e.preventDefault();send(0);});
})();
</script>
</body></html>
"""


class _Handler(BaseHTTPRequestHandler):
    """
    <summary>Serves the page and takes the typed text.</summary>
    <remarks>GET / with the right token gives the page; POST /type with the
    token, the text and a done flag hands the text to the server's
    callback. Anything else is 404, a wrong or missing token 403, text
    while no field is open 409, text over TEXT_MAX 413. Nothing is logged.</remarks>
    """

    server_version = "FunctionalPhoneKeyboard/1"
    sys_version = ""
    timeout = 10   # the socket timeout, so a stalled client cannot hold a thread

    def handle(self):
        """<summary>Serves one connection while a slot is free, else answers 503 and closes.</summary>"""
        if not self.server.slots.acquire(blocking=False):
            try:
                # written by hand: send_response wants a parsed request line
                self.wfile.write(b"HTTP/1.1 503 Service Unavailable\r\nContent-Type: application/json\r\n"
                                 b"Content-Length: 16\r\nConnection: close\r\n\r\n{\"error\":\"busy\"}")
                self.wfile.flush()
            except OSError:
                pass
            return
        # the socket timeout is per read: a client sending a byte now and
        # then would hold its slot for ever, and eight of them every slot
        limit = threading.Timer(CONNECTION_MAX, self._expire)
        limit.daemon = True
        try:
            limit.start()
            BaseHTTPRequestHandler.handle(self)
        finally:
            limit.cancel()
            self.server.slots.release()

    def _expire(self):
        """<summary>Closes a connection that has outstayed CONNECTION_MAX, which ends its handler and frees its slot.</summary>"""
        try:
            self.connection.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    def _token_ok(self, token, expected=None):
        """
        <summary>Whether a presented token is the one expected, compared in constant time as bytes.</summary>
        <param name="token">What the client sent, any text.</param>
        <param name="expected">The token to match; the keyboard's when None.</param>
        <returns>True on a match; a token that is not ASCII can never match,
        and nothing matches an empty expected token, so a page whose switch
        is off cannot be opened with an empty one.</returns>
        """
        if expected is None:
            expected = self.server.token
        if not expected:
            return False
        try:
            return secrets.compare_digest(token.encode("ascii"), expected.encode("ascii"))
        except (UnicodeEncodeError, AttributeError):
            return False

    def log_message(self, fmt, *args):  # noqa: D401 (Kodi style)
        """<summary>Silence: the text and the token never reach any log.</summary>"""

    def _reply(self, code, body, content_type="application/json; charset=utf-8", extra=()):
        """
        <summary>Sends one response.</summary>
        <param name="code">HTTP status.</param>
        <param name="body">Bytes.</param>
        <param name="content_type">The header value.</param>
        <param name="extra">Further (name, value) headers.</param>
        """
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        for name, value in extra:
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, code, payload):
        """
        <summary>Sends a JSON reply.</summary>
        <param name="code">HTTP status.</param>
        <param name="payload">A dict to encode.</param>
        """
        self._reply(code, json.dumps(payload).encode("utf-8"))

    def do_HEAD(self):  # noqa: N802 (http.server API)
        """<summary>As GET without a body.</summary>"""
        self.do_GET()

    def do_GET(self):  # noqa: N802 (http.server API)
        """<summary>The page, for the right token; 404 for any other path.</summary>"""
        parts = urllib.parse.urlsplit(self.path)
        if parts.path in SETTINGS_PATHS:
            self._settings_get(parts)
            return
        if parts.path not in ("/", ""):
            self._json(404, {"error": "not found"})
            return
        token = urllib.parse.parse_qs(parts.query).get("t", [""])[0]
        if not self._token_ok(token):
            self._json(403, {"error": "expired"})
            return
        body = (PAGE % {"token_js": json.dumps(self.server.token)}).encode("utf-8")
        self._reply(200, body, "text/html; charset=utf-8")

    def _settings_get(self, parts):
        """
        <summary>WEB-SETTINGS: the settings page, its map or its state.</summary>
        <param name="parts">The split request path.</param>
        <remarks>404 while Settings From a Browser is off and 403 for a
        wrong token, so a scan of the network can tell whether the page is
        on, though nothing more; 503 when Kodi did not answer. Only opening
        the page or its map counts as use for the idle switch off, not the
        two second state poll, so a tab left open still lets the page close
        IDLE_SECS after it was opened. The page goes out with a security policy that
        lets only its own inline script and style run, by nonce, and lets
        it fetch from this server alone.</remarks>
        """
        site = getattr(self.server, "settings", None)
        if site is None:
            self._json(404, {"error": "not found"})
            return
        token = urllib.parse.parse_qs(parts.query).get("t", [""])[0]
        if not self._token_ok(token, site.token):
            self._json(403, {"error": "expired"})
            return
        if parts.path != "/settings/state":
            site.touch()
        if parts.path == "/settings/map":
            self._reply(200, site.map_bytes())
            return
        if parts.path == "/settings/export":
            if self.command == "HEAD":
                self._json(405, {"error": "get only"})
                return
            reason, body = site.export()
            if reason:
                self._json({"blocked": 409, "busy": 503}[reason], {"error": reason})
            else:
                self._reply(200, body, "application/json; charset=utf-8",
                            (("Content-Disposition", 'attachment; filename="functional-settings.json"'),))
            return
        if parts.path == "/settings/lists":
            if self.command == "HEAD":
                # a prefetcher or scanner must not run the export for nothing
                self._json(405, {"error": "get only"})
                return
            reason, body = site.call("export_lists")
            if reason:
                self._json({"unknown": 404, "blocked": 409, "busy": 429}[reason], {"error": reason})
            elif body is None:
                self._json(503, {"error": "failed"})
            else:
                self._reply(200, body, "application/json; charset=utf-8",
                            (("Content-Disposition", 'attachment; filename="lists.json"'),))
            return
        if parts.path == "/settings/listview":
            # WEB-LISTS: the lists for Manage Lists. Not a poll: the page reads
            # it when it opens, after each change and on Read Again.
            reason, view = site.lists()
            if reason:
                self._json({"unknown": 404, "blocked": 409, "busy": 429}[reason], {"error": reason})
            else:
                self._json(200, view)
            return
        if parts.path == "/settings/state":
            state = site.state()
            if state is None:
                self._json(503, {"error": "busy"})
            else:
                self._json(200, state)
            return
        nonce = secrets.token_urlsafe(12)
        policy = ("default-src 'none'; script-src 'nonce-%s'; style-src 'nonce-%s'; "
                  "connect-src 'self'; img-src 'self'; base-uri 'none'; form-action 'none'; "
                  "frame-ancestors 'none'" % (nonce, nonce))
        self._reply(200, site.page(nonce), "text/html; charset=utf-8",
                    (("Content-Security-Policy", policy), ("X-Frame-Options", "DENY")))

    def do_POST(self):  # noqa: N802 (http.server API)
        """<summary>Takes the text, or a settings change, as JSON only, and hands it on.</summary>"""
        path = urllib.parse.urlsplit(self.path).path
        if path == SETTINGS_SET:
            self._settings_set()
            return
        if path == SETTINGS_ACTION:
            self._settings_action()
            return
        if path == SETTINGS_IMPORT:
            self._settings_import()
            return
        if path == SETTINGS_LISTOP:
            self._settings_listop()
            return
        if path != "/type":
            self._json(404, {"error": "not found"})
            return
        data = self._read_json()
        if data is None:
            return
        token = data.get("t", "")
        text = data.get("text", "")
        done = str(data.get("done", "0")) in ("1", "true", "True")
        if not isinstance(token, str) or not isinstance(text, str):
            self._json(400, {"error": "bad request"})
            return
        if not self._token_ok(token):
            self._json(403, {"error": "expired"})
            return
        if len(text) > TEXT_MAX:
            self._json(413, {"error": "too long"})
            return
        if not self.server.field_open():
            self._json(409, {"error": "no field open"})
            return
        if not self.server.take_turn():
            self._json(429, {"error": "too fast"})
            return
        self.server.deliver(text, done)
        self._json(200, {"ok": True})

    def _read_json(self, limit=None):
        """
        <summary>Reads a POST body that must be a JSON object.</summary>
        <param name="limit">The largest body taken, BODY_MAX when None.</param>
        <returns>The decoded dict, or None once an error reply has been sent:
        415 for any other content type, 400 for a bad length or body, 413
        over the limit.</returns>
        """
        limit = limit or BODY_MAX
        kind = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if kind != "application/json":
            # JSON only: a form post from a page elsewhere would need no
            # preflight, a JSON one needs one this server never answers
            self._json(415, {"error": "json only"})
            return None
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if length < 0:
            self._json(400, {"error": "bad request"})
            return None
        if length > limit:
            self._json(413, {"error": "too long"})
            return None
        try:
            raw = self.rfile.read(min(length, limit)) if length else b""
            data = json.loads(raw.decode("utf-8") or "{}")
        except (ValueError, UnicodeDecodeError, OSError, RecursionError):
            # RecursionError: a body of a few thousand [ fits under BODY_MAX
            self._json(400, {"error": "bad request"})
            return None
        if not isinstance(data, dict):
            self._json(400, {"error": "bad request"})
            return None
        return data

    def _settings_site_and_body(self, limit=None):
        """
        <summary>WEB-SETTINGS: the site and the JSON body of a POST, once the token is checked.</summary>
        <param name="limit">The largest body taken, BODY_MAX when None.</param>
        <returns>(site, body), or (None, None) once an error reply has been
        sent: 404 with the page off, the _read_json errors, 403 for a wrong
        token. Counts as use for the idle switch off.</returns>
        """
        site = getattr(self.server, "settings", None)
        if site is None:
            self._json(404, {"error": "not found"})
            return None, None
        data = self._read_json(limit)
        if data is None:
            return None, None
        token = data.get("t", "")
        if not isinstance(token, str) or not self._token_ok(token, site.token):
            self._json(403, {"error": "expired"})
            return None, None
        site.touch()
        return site, data

    def _settings_action(self):
        """
        <summary>WEB-SETTINGS: Back Up Now or Test Connection from the settings page.</summary>
        <remarks>JSON {"t": token, "name": "backup" or "radarr_test"}. Back Up
        Now is queued for the main loop like a change and answers done once
        the TV's own button has been pressed; the TV says when the copy is
        made. Test Connection answers with whether Radarr answered and the
        TV's own words for it. 404 for any other name, 409 in a Kids or
        Adult profile, 429 while another is running or the queue is full,
        503 when the main loop did not get to it. Export Lists is a GET of
        /settings/lists, so the browser can save the file.</remarks>
        """
        site, data = self._settings_site_and_body()
        if site is None:
            return
        name = data.get("name")
        if name == "radarr_test":
            reason, result = site.call(name)
            if reason:
                self._json({"unknown": 404, "blocked": 409, "busy": 429}[reason], {"error": reason})
                return
            ok, text = result
            self._json(200, {"done": True, "ok": bool(ok), "text": str(text)})
            return
        job, reason = site.submit_action(name if isinstance(name, str) else "")
        if job is None:
            self._json({"unknown": 404, "busy": 429}[reason], {"error": reason})
            return
        if not job.done.wait(SET_APPLY_WAIT) and site.drop(job):
            self._json(503, {"error": "busy"})
            return
        if job.result != "applied":
            self._json(409 if job.result == "blocked" else 503,
                       {"error": "blocked" if job.result == "blocked" else "busy"})
            return
        self._json(200, {"done": True, "ok": True})

    def _settings_listop(self):
        """
        <summary>WEB-LISTS: one change from Manage Lists.</summary>
        <remarks>JSON {"t": token, "op": ..., "version": ..., and the op's own
        fields}, up to BODY_MAX; lists_api.phone_change checks every field and
        makes the change under the lists' own locks. 200 with {"saved": true,
        "view"} when done, or {"saved": false, "error", "message", "view"} when
        refused, the view being the lists as they stand so the page redraws
        from it either way. 404 {"error": "unknown"} with no hook, 409 in a Kids
        or Adult profile, 429 while another list call is running. Nothing about
        the change is logged here.</remarks>
        """
        site, data = self._settings_site_and_body()
        if site is None:
            return
        change = dict(data)
        change.pop("t", None)
        reason, result = site.lists(change)
        if reason:
            self._json({"unknown": 404, "blocked": 409, "busy": 429}[reason], {"error": reason})
            return
        refusal, view = result
        if refusal is None:
            self._json(200, {"saved": True, "view": view})
        else:
            self._json(200, {"saved": False, "error": refusal.code,
                             "message": refusal.message, "view": view})

    def _settings_import(self):
        """
        <summary>WEB-SETTINGS: checks an export file, and applies it when asked (sub item 5).</summary>
        <remarks>JSON {"t": token, "doc": the file, "apply": false or true},
        up to IMPORT_BODY_MAX. Without apply nothing is written: the answer
        says how many settings would change, how many already match, and
        which keys would be skipped and why (at most IMPORT_SKIPPED_SHOWN
        named, each cut to 60 characters, drawn as text on the page). With
        apply the changes go to the main loop as one job and the answer
        says how many the box then reads back as asked. 422 for a file that
        is not an export, 409 in a Kids or Adult profile, 429 with the queue
        full, 503 when Kodi or the main loop did not answer. Nothing is
        logged.</remarks>
        """
        site, data = self._settings_site_and_body(IMPORT_BODY_MAX)
        if site is None:
            return
        reason, plan = site.plan_import(data.get("doc"))
        if reason:
            self._json({"format": 422, "blocked": 409, "busy": 503}[reason], {"error": reason})
            return
        # control and format characters (new lines, bidi marks) dropped, so a
        # hostile file cannot draw a misleading line in the skipped list
        shown = [{"key": "".join(c for c in str(k) if unicodedata.category(c)[0] != "C")[:60], "why": why}
                 for k, why in plan["skipped"][:IMPORT_SKIPPED_SHOWN]]
        summary = {"changes": len(plan["changes"]), "unchanged": plan["unchanged"],
                   "skipped": len(plan["skipped"]), "skipped_shown": shown}
        if data.get("apply") is not True or not plan["changes"]:
            self._json(200, dict(summary, applied=False))
            return
        job, reason = site.submit_import(plan["changes"])
        if job is None:
            self._json(429, {"error": reason})
            return
        if not job.done.wait(SET_APPLY_WAIT) and site.drop(job):
            self._json(503, {"error": "busy"})
            return
        if job.result == "blocked":
            self._json(409, {"error": "blocked"})
            return
        # a job that failed part way may still have written some: read back
        # and say how many landed rather than "busy"
        complete = job.result == "applied"
        deadline = time.monotonic() + SET_READ_WAIT
        while True:
            state = site.state()
            confirmed = sum(1 for row, value in plan["changes"] if site.matches(state, row["id"], value))
            if confirmed == len(plan["changes"]) or time.monotonic() >= deadline:
                break
            time.sleep(SET_READ_STEP)
        self._json(200, dict(summary, applied=True, complete=complete, confirmed=confirmed, state=state))

    def _settings_set(self):
        """
        <summary>WEB-SETTINGS: one change from the settings page, applied and read back.</summary>
        <remarks>JSON {"t": token, "id": "7104", "value": true}; for a text
        row the value is text, for the Radarr key the new key, which is
        never sent back (the state says only whether one is set). 404 while the
        page is off, 403 for a wrong token, 404 for a row the page may not
        change, 422 for a value the row does not take, 409 for a greyed row,
        a value not offered now or a Kids or Adult profile, 429 with
        QUEUE_MAX changes already waiting, 503 when the main loop did not
        get to it in SET_APPLY_WAIT. Applied, it answers 200 with saved true
        only once a read of the box shows the new value, else saved false,
        and the fresh state either way. Turning the page itself off answers
        at once, since the server is about to stop. Counts as use for the
        idle switch off. Nothing is logged.</remarks>
        """
        site, data = self._settings_site_and_body()
        if site is None:
            return
        row_id = data.get("id")
        job, reason = site.submit(row_id, data.get("value"))
        if job is None:
            code = {"unknown": 404, "value": 422, "busy": 429}[reason]
            self._json(code, {"error": reason})
            return
        if not job.done.wait(SET_APPLY_WAIT) and site.drop(job):
            self._json(503, {"error": "busy"})
            return
        if job.result != "applied":
            code = {"greyed": 409, "blocked": 409, "failed": 503}.get(job.result, 422)
            self._json(code, {"error": "busy" if job.result == "failed" else job.result})
            return
        if job.row.get("off_only"):
            self._json(200, {"saved": True, "closing": True})
            return
        deadline = time.monotonic() + SET_READ_WAIT
        state = site.state()
        while not site.matches(state, row_id, job.value) and time.monotonic() < deadline:
            time.sleep(SET_READ_STEP)
            state = site.state()
        if state is None:
            self._json(200, {"saved": False})
            return
        self._json(200, {"saved": site.matches(state, row_id, job.value), "state": state})


class _Server(ThreadingHTTPServer):
    """
    <summary>ThreadingHTTPServer that never prints an error, with the request slots and the post gap.</summary>
    <remarks>BaseServer.handle_error writes a traceback with the client's
    address to stderr, which Kodi copies into its log; here it is silent,
    since no request is worth an address in the log.</remarks>
    """

    # Windows lets a second listener bind a port already in use when this is
    # set, so "port in use" would never be reported there; elsewhere it only
    # lets a restart rebind without waiting
    allow_reuse_address = os.name != "nt"

    def __init__(self, *args, **kwargs):
        """<summary>Sets up the slot gate and the post clock.</summary>"""
        super().__init__(*args, **kwargs)
        self.slots = threading.BoundedSemaphore(PHONE_THREADS)
        self._last_post = 0.0
        self._post_lock = threading.Lock()

    def handle_error(self, request, client_address):
        """<summary>Silent on purpose.</summary>"""

    def take_turn(self):
        """
        <summary>Whether a text may be delivered now, POST_GAP seconds after the last.</summary>
        <returns>True and notes the time, or False when too soon.</returns>
        """
        with self._post_lock:
            now = time.monotonic()
            if now - self._last_post < POST_GAP:
                return False
            self._last_post = now
            return True


class PhoneServer:
    """
    <summary>The page server: bind, serve on a daemon thread, stop.</summary>
    <remarks>One instance per switch on. The address it serves is
    http://<lan address>:<port>/?t=<token>; the bind is to that address
    alone. field_open and deliver are the service's callbacks: whether
    Kodi's keyboard dialog is up, and sending the text into it.</remarks>
    """

    def __init__(self, address, port, token, field_open, deliver, settings=None):
        """
        <summary>Binds the server; raises OSError when the port is taken or the address is gone.</summary>
        <param name="address">The LAN address to bind.</param>
        <param name="port">The TCP port.</param>
        <param name="token">The keyboard page token; empty while Type from a
        Phone is off and only the settings page is served.</param>
        <param name="settings">WEB-SETTINGS: the web_settings.SettingsSite to
        serve under /settings, or None while that switch is off.</param>
        <param name="field_open">Callable returning True while a text field is open on the TV.</param>
        <param name="deliver">Callable (text, done) that types the text.</param>
        """
        self._server = _Server((address, port), _Handler)
        self._server.daemon_threads = True
        self._server.token = token
        self._server.field_open = field_open
        self._server.deliver = deliver
        self._server.settings = settings
        self.settings = settings
        self.address = address
        self.port = self._server.server_address[1]
        self.token = token
        self._thread = threading.Thread(target=self._server.serve_forever, name="functional-phone", daemon=True)
        self._thread.start()

    @property
    def url(self):
        """<summary>The address the code carries.</summary>"""
        return "http://%s:%d/?t=%s" % (self.address, self.port, self.token)

    @property
    def settings_url(self):
        """<summary>WEB-SETTINGS: the settings page address, or "" while that page is off.</summary>"""
        if self.settings is None:
            return ""
        return "http://%s:%d/settings?t=%s" % (self.address, self.port, self.settings.token)

    def stop(self):
        """<summary>Stops serving and closes the socket; safe to call twice.</summary>"""
        server, self._server = self._server, None
        if server is not None:
            server.shutdown()
            server.server_close()
