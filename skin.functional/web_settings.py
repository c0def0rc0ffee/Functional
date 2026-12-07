"""
<summary>
WEB-SETTINGS (roadmap item 50, sub item 2): Skin Settings from a browser,
read only for now. The page, the map it is drawn from, and the state of
every row, served by the phone keyboard's server (phone_keyboard.py) under
/settings while Settings From a Browser is on.
</summary>
<remarks>
SettingsSite holds one switch on's worth of the page: its token, made fresh
each time the switch goes on and kept only in memory (never in a skin
string, so never in settings.xml, a backup or an export), the map from
settings_map.json with the hidden rows taken out, and the time of the last
request, which service.py reads to switch the page off after IDLE_SECS.

The state of every row is read in two JSON-RPC calls, XBMC.GetInfoBooleans
and XBMC.GetInfoLabels, through the rpc callable service.py passes in, so a
poll is two calls however many rows there are, and the tests can drive it
with no Kodi. Kodi does not evaluate $EXP in those calls, which is why the
map carries enable_check, the condition written out in full.

Nothing here writes a setting. The page draws every value with textContent,
never as HTML, since a tile label is whatever someone typed on the TV.
</remarks>
"""
import json
import re
import secrets
import time

# <summary>Seconds with no request before the page switches itself off
# (Rob, 07/12/2026: 30 minutes).</summary>
IDLE_SECS = 30 * 60

# <summary>The kinds of row the page shows a value for.</summary>
VALUE_KINDS = ("toggle", "cycle", "text")

_HEX8 = re.compile(r"^[0-9A-Fa-f]{8}$")


def new_token():
    """
    <summary>A fresh token for the settings page address.</summary>
    <returns>Twenty two URL safe characters: longer than the keyboard's,
    since this page shows every setting on the box.</returns>
    """
    return secrets.token_urlsafe(16)


def public_map(data):
    """
    <summary>The map as the page may see it: hidden rows taken out.</summary>
    <param name="data">The parsed settings_map.json.</param>
    <returns>A new dict with the same pages and only the rows not hidden.</returns>
    """
    pages = []
    for page in data.get("pages", []):
        copy = dict(page)
        copy["rows"] = [r for r in page.get("rows", []) if r.get("kind") != "hidden"]
        pages.append(copy)
    return {"format": data.get("format"), "accents": data.get("accents", {}), "pages": pages}


def queries(data):
    """
    <summary>What to ask Kodi for one poll of every row.</summary>
    <param name="data">The public map.</param>
    <returns>(booleans, labels): the two lists of info strings, each once.</returns>
    """
    booleans, labels = [], ["Skin.String(accent_color)", "Skin.String(accent_custom)",
                            "Window(home).Property(accent_wallpaper)"]
    for page in data["pages"]:
        for row in page["rows"]:
            cond = row.get("enable_check") or row.get("enable")
            if cond:
                booleans.append(cond)
            if row["kind"] == "toggle":
                booleans.append(toggle_condition(row))
            elif row["kind"] in ("cycle", "text"):
                labels.append("Skin.String(%s)" % row["key"])
    return list(dict.fromkeys(booleans)), list(dict.fromkeys(labels))


def toggle_condition(row):
    """
    <summary>The condition that is true while a toggle's key is set.</summary>
    <param name="row">A toggle row from the map.</param>
    <returns>Skin.HasSetting for a bool, a not empty test for a string.</returns>
    """
    if row.get("store") == "string":
        return "!String.IsEmpty(Skin.String(%s))" % row["key"]
    return "Skin.HasSetting(%s)" % row["key"]


def accent(data, labels):
    """
    <summary>The colour the page wears: the user's accent, as near as it can be read.</summary>
    <param name="data">The public map, with its accents table.</param>
    <param name="labels">The GetInfoLabels answer.</param>
    <returns>#RRGGBB.</returns>
    <remarks>A custom or wallpaper accent is a Kodi colour, AARRGGBB; the
    seasonal themes that override the accent on the TV are not followed.</remarks>
    """
    table = data.get("accents", {})
    name = labels.get("Skin.String(accent_color)", "")
    for source in (("custom", "Skin.String(accent_custom)"),
                   ("wallpaper", "Window(home).Property(accent_wallpaper)")):
        if name == source[0] and _HEX8.match(labels.get(source[1], "")):
            return "#" + labels[source[1]][2:].upper()
    return table.get(name) or table.get("", "#1E88E5")


def build_state(data, booleans, labels):
    """
    <summary>Every row's current value and whether it is greyed, from Kodi's two answers.</summary>
    <param name="data">The public map.</param>
    <param name="booleans">The GetInfoBooleans answer, condition to bool.</param>
    <param name="labels">The GetInfoLabels answer, info string to text.</param>
    <returns>{"accent": "#RRGGBB", "rows": {id: {"enabled": bool, and "on" or "value"}}}.</returns>
    """
    rows = {}
    for page in data["pages"]:
        for row in page["rows"]:
            cond = row.get("enable_check") or row.get("enable")
            entry = {"enabled": bool(booleans.get(cond, False)) if cond else True}
            if row["kind"] == "toggle":
                is_set = bool(booleans.get(toggle_condition(row), False))
                entry["on"] = is_set == row.get("shown_on_when_set", True)
            elif row["kind"] in ("cycle", "text"):
                entry["value"] = labels.get("Skin.String(%s)" % row["key"], "")
            rows[row["id"]] = entry
    return {"accent": accent(data, labels), "rows": rows}


class SettingsSite:
    """
    <summary>One switch on's worth of the settings page.</summary>
    <remarks>Made by service.py when the switch goes on, handed to the
    PhoneServer, and dropped when the switch goes off. Every request the
    token opens calls touch, and service.py switches the page off once
    idle_for passes IDLE_SECS.</remarks>
    """

    def __init__(self, data, rpc, token=None, clock=time.monotonic):
        """
        <summary>Prepares the page for one map and token.</summary>
        <param name="data">The parsed settings_map.json.</param>
        <param name="rpc">Callable (method, params) returning the decoded
        JSON-RPC reply, or an empty dict on failure.</param>
        <param name="token">The token, or None for a fresh one.</param>
        <param name="clock">Monotonic clock, for the idle switch off.</param>
        """
        self.token = token or new_token()
        self.data = public_map(data)
        self._map_bytes = json.dumps(self.data, ensure_ascii=False).encode("utf-8")
        self._booleans, self._labels = queries(self.data)
        self._rpc = rpc
        self._clock = clock
        self.last_used = clock()

    def touch(self):
        """<summary>Notes a request, which holds off the idle switch off.</summary>"""
        self.last_used = self._clock()

    def idle_for(self):
        """
        <summary>Seconds since the switch went on or the last request.</summary>
        <returns>A float.</returns>
        """
        return self._clock() - self.last_used

    def map_bytes(self):
        """
        <summary>The public map as served.</summary>
        <returns>UTF-8 JSON.</returns>
        """
        return self._map_bytes

    def state(self):
        """
        <summary>Reads every row from Kodi.</summary>
        <returns>The state dict from build_state, or None when Kodi did not answer.</returns>
        """
        b = self._rpc("XBMC.GetInfoBooleans", {"booleans": self._booleans}).get("result")
        l = self._rpc("XBMC.GetInfoLabels", {"labels": self._labels}).get("result")
        if not isinstance(b, dict) or not isinstance(l, dict):
            return None
        return build_state(self.data, b, l)

    def page(self, nonce):
        """
        <summary>The page's HTML for one response.</summary>
        <param name="nonce">The script nonce the response's security policy names.</param>
        <returns>UTF-8 HTML bytes.</returns>
        """
        return (PAGE.replace("@@NONCE@@", nonce)
                .replace("@@TOKEN@@", json.dumps(self.token))).encode("utf-8")


PAGE = """<!doctype html>
<html lang="en-GB"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="referrer" content="no-referrer">
<title>Functional: Skin Settings</title>
<style nonce="@@NONCE@@">
:root{--accent:#1E88E5;--bg:#101418;--panel:#181c22;--line:#2c323a;--text:#ECEFF1;--dim:#B0B8C0}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font:16px/1.45 system-ui,sans-serif}
a{color:var(--text)}
:focus-visible{outline:3px solid var(--text);outline-offset:2px}
.skip{position:absolute;left:-999px;top:0;background:var(--panel);padding:8px 12px}
.skip:focus{left:8px;top:8px;z-index:2}
header{padding:16px 20px;border-bottom:4px solid var(--accent)}
h1{font-size:1.35em;margin:0}
#notice{margin:6px 0 0;color:var(--dim)}
#status{margin:6px 0 0;min-height:1.4em}
.wrap{display:flex;align-items:flex-start}
nav{position:sticky;top:0;flex:0 0 230px;padding:16px 12px;max-height:100vh;overflow:auto}
nav ul{list-style:none;margin:0;padding:0}
nav a{display:block;padding:10px 12px;border-radius:8px;text-decoration:none}
nav a:hover{background:var(--panel)}
main{flex:1;min-width:0;padding:16px 20px 60px}
label[for=find]{display:block;font-weight:600;margin-bottom:6px}
#find{width:100%;max-width:520px;font:inherit;padding:10px 12px;border-radius:8px;border:2px solid var(--dim);background:var(--panel);color:var(--text)}
#find::placeholder{color:var(--dim);opacity:1}
#found{margin:8px 0 0;color:var(--dim);min-height:1.4em}
h2{font-size:1.25em;margin:28px 0 4px;padding-bottom:6px;border-bottom:2px solid var(--line)}
h3{font-size:.95em;letter-spacing:.04em;color:var(--dim);margin:18px 0 6px}
.pagehelp{color:var(--dim);margin:4px 0 8px}
.row{background:var(--panel);border-radius:10px;padding:12px 14px;margin:8px 0;border-left:6px solid var(--accent)}
.row .top{display:flex;flex-wrap:wrap;gap:6px 16px;justify-content:space-between}
.name{font-weight:600}
.value{font-weight:600;color:var(--text)}
.help{color:var(--dim);margin:6px 0 0;white-space:pre-line}
.note{color:var(--dim);margin:6px 0 0;font-style:italic}
.row.greyed{border-left-color:var(--dim);border-left-style:dashed}
.greyednote{color:var(--dim);margin:6px 0 0;font-weight:600}
.row.greyed .name,.row.greyed .value{color:var(--dim)}
[hidden]{display:none!important}
@media (max-width:760px){.wrap{display:block}nav{position:static;max-height:none;padding:8px 12px}nav ul{display:flex;flex-wrap:wrap;gap:4px}main{padding:8px 12px 60px}}
</style></head><body>
<a class="skip" href="#settings">Skip to the settings</a>
<header>
<h1>Skin Settings</h1>
<p id="notice">Shown as they are on the TV right now. Changing them from here comes in a later update; for now use the remote.</p>
<p id="status" role="status" aria-live="polite">Loading.</p>
</header>
<div class="wrap">
<nav aria-label="Settings pages"><ul id="pages"></ul></nav>
<main id="settings" tabindex="-1">
<label for="find">Find a setting</label>
<input id="find" type="search" autocomplete="off" placeholder="clock, sleep, dim">
<p id="found" role="status" aria-live="polite"></p>
<div id="list"></div>
</main>
</div>
<script nonce="@@NONCE@@">
(function(){
 'use strict';
 var token=@@TOKEN@@, map=null, rows={}, timer=null, dead=false;
 var statusEl=document.getElementById('status');
 function q(path){return '/settings/'+path+'?t='+encodeURIComponent(token);}
 function el(tag,cls,text){var e=document.createElement(tag);if(cls){e.className=cls;}if(text!=null){e.textContent=text;}return e;}
 function say(text){if(statusEl.textContent!==text){statusEl.textContent=text;}}
 function stop(text){dead=true;if(timer){clearTimeout(timer);}say(text);}
 function get(path){
  return fetch(q(path),{cache:'no-store',credentials:'omit'}).then(function(r){
   if(r.status===403||r.status===404){throw 'gone';}
   if(!r.ok){throw 'busy';}
   return r.json();});
 }
 function cycleLabel(row,value){
  for(var i=0;i<row.values.length;i++){if(row.values[i].value===value){return row.values[i].label;}}
  return value===''&&row.empty_label?row.empty_label:value;
 }
 function build(){
  var nav=document.getElementById('pages'), list=document.getElementById('list');
  map.pages.forEach(function(page){
   var li=el('li'), a=el('a',null,page.label); li.dataset.page=page.key; a.href='#page-'+page.key; li.appendChild(a); nav.appendChild(li);
   var sec=el('section'); sec.id='page-'+page.key; sec.setAttribute('aria-labelledby','h-'+page.key);
   var h=el('h2',null,page.label); h.id='h-'+page.key; sec.appendChild(h);
   if(page.help){sec.appendChild(el('p','pagehelp',page.help));}
   var heading=null;
   page.rows.forEach(function(row){
    if(row.heading&&row.heading!==heading){heading=row.heading;sec.appendChild(el('h3',null,heading));}
    var box=el('div','row'), top=el('div','top');
    top.appendChild(el('span','name',row.label));
    var val=el('span','value'); top.appendChild(val); box.appendChild(top);
    var greyedNote=el('p','greyednote','Greyed out on the TV: it depends on another setting.'); greyedNote.hidden=true; box.appendChild(greyedNote);
    if(row.help){box.appendChild(el('p','help',row.help));}
    if(row.kind==='tv'){box.appendChild(el('p','note','Change this on the TV: '+row.reason+'.'));}
    else if(row.kind==='action'||row.kind==='secret'){box.appendChild(el('p','note','From the TV for now.'));}
    box.dataset.find=(row.label+' '+(row.help||'')+' '+(row.heading||'')+' '+page.label).toLowerCase();
    rows[row.id]={row:row,box:box,val:val,greyed:greyedNote};
    sec.appendChild(box);
   });
   list.appendChild(sec);
  });
 }
 function show(state){
  document.documentElement.style.setProperty('--accent',state.accent);
  Object.keys(rows).forEach(function(id){
   var r=rows[id], s=state.rows[id]||{}, text='';
   if(r.row.kind==='toggle'){text=s.on?'On':'Off';}
   else if(r.row.kind==='cycle'){text=cycleLabel(r.row,s.value||'')||'(none)';}
   else if(r.row.kind==='text'){text=s.value?s.value:'(empty)';}
   if(r.val.textContent!==text){r.val.textContent=text;}
   var greyed=s.enabled===false;
   r.box.classList.toggle('greyed',greyed);
   r.greyed.hidden=!greyed;
  });
 }
 function poll(){
  if(dead){return;}
  if(document.visibilityState==='hidden'){timer=setTimeout(poll,2000);return;}
  get('state').then(function(state){show(state);say('Up to date.');timer=setTimeout(poll,2000);},
   function(e){if(e==='gone'){stop('This page has closed, so the values below may be out of date. Turn Settings From a Browser on again on the TV and use the new code.');}
    else{say('Could not reach the TV. Trying again.');timer=setTimeout(poll,4000);}});
 }
 document.getElementById('find').addEventListener('input',function(){
  var words=this.value.toLowerCase().split(/\\s+/).filter(Boolean);
  Object.keys(rows).forEach(function(id){
   var b=rows[id].box;
   b.hidden=!words.every(function(w){return b.dataset.find.indexOf(w)>=0;});
  });
  var shown=0;
  document.querySelectorAll('#list section').forEach(function(sec){
   var n=sec.querySelectorAll('.row:not([hidden])').length; shown+=n;
   sec.hidden=words.length>0&&n===0;
   var li=document.querySelector('#pages li[data-page="'+sec.id.slice(5)+'"]'); if(li){li.hidden=sec.hidden;}
  });
  document.getElementById('found').textContent=!words.length?'':(shown===0?'No settings match.':(shown===1?'1 setting shown.':shown+' settings shown.'));
 });
 get('map').then(function(m){map=m;build();poll();},
  function(e){stop(e==='gone'?'This page has closed. Turn Settings From a Browser on again on the TV and use the new code.':'Could not reach the TV.');});
})();
</script>
</body></html>
"""
