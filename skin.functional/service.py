"""
<summary>
Functional skin, helper service.
</summary>
<remarks>
Single long-running service that does jobs the skin XML can't do on its own:
arithmetic on infolabels, async DB queries, time formatting, etc.

Architecture rule: keep this as ONE service that handles multiple concerns
rather than spawning a new add-on per feature. New helpers go in as methods on
FunctionalHelper.

Current handlers
----------------
update_library_stats()
    Counts movies, TV shows, episodes (and watched / unwatched splits) via
    JSON-RPC and writes them to skin strings:
        stat_movies_total
        stat_movies_watched
        stat_movies_unwatched
        stat_tvshows_total
        stat_tvshows_unwatched
        stat_episodes_total
    Re-runs after VideoLibrary.OnUpdate, OnScanFinished, OnRemove and
    OnCleanFinished (a burst of events is answered once, see
    apply_library_events) and on a thirty second timer.

update_focused_eta()
    Polls the currently focused video-library list item on the fast tick (four
    times a second) while a video window is active. Reads its duration, adds it to "now", and writes the
    formatted finish time as a window property on Home (id 10000):
        focused_finish_time   e.g. "22:47"
    Skin reads it via $INFO[Window(home).Property(focused_finish_time)].
    Property is cleared when nothing useful is focused.

update_focused_age()
    Same cadence and window gate as update_focused_eta(), for the focused
    item's age in whole years ("31 years old") while Skin.HasSetting(show_age)
    is on:
        focused_age_label
    Reuses _age_label / _year_of from the info screen ages. Only recomputed
    when the year sources change, and cleared outside the videos window.

update_layout_command()
    Watches Skin.String(layout_command); when the side-menu +/- buttons set it
    (e.g. "top_inc", "bottom_dec"), bumps the corresponding clearance Skin.String
    by ±10 px (clamped 0-LAYOUT_MAX_PX). Drag-to-adjust sliders aren't reliable
    for this because Kodi's skin-XML sliders don't expose state to Python on
    every build, explicit increment buttons go through Skin.String which IS
    universally readable.

update_home_bg()
    Slideshow of library fanart on the Home background. Skin.String(bg_mode)
    picks the source: "recent" (recently watched movies), "random" (anything
    in the library), "genre" (one genre only, see below), and "folder" while
    the step buttons are on (otherwise the skin's own multiimage draws the
    folder). Pulls up to 30 items via JSON-RPC, then rotates URL + caption
    on Home as window properties:
        home_bg_fanart        e.g. "image://https%3a%2f%2f...fanart.jpg"
        home_bg_label         e.g. "The Mysterious Dr. Fu Manchu (1929)"
        home_bg_watched       e.g. "Last watched 12/09/2026", empty when
                              the item has never been played
        home_bg_title, home_bg_year, home_bg_dbtype, home_bg_dbid,
        home_bg_file, home_bg_thumb, home_bg_duration, home_bg_logo
                              the library item behind the picture, empty
                              for a folder picture; the Add To List button
                              on the caption copies them into list_item_*
    Skin.String(bg_lastplayed) adds home_bg_watched to the caption, and
    Skin.String(bg_unwatched) narrows "random" to films never watched.
    BG-LISTS: "lists" draws the pictures from the skin's own lists ticked in
    Skin.String(bg_lists), in list order or shuffled with no repeats as
    Skin.String(bg_lists_order) says (see _fetch_list_pool).
    Cadence is read from Skin.String(bg_slideshow_interval), defaults to
    BG_INTERVAL seconds when unset. The list itself is re-fetched every
    BG_LIST_REFRESH seconds (or on VideoLibrary.OnUpdate). Every picture
    shown goes into a history so the edge buttons can step back and forth
    (bg_command bg_prev / bg_next, see _bg_step).
    BG-FOLLOW: with Skin.HasSetting(bg_follow_tile) on, a Movies, TV Shows
    or Music tile with focus on Home switches the source to that kind's
    fanart, and home_bg_follow is "1" while it does, so the static image and
    the folder slideshow stand down once that fanart is up. The edge buttons
    keep the follow going. Each source's list and place are kept while the
    switch is on, and the picture on screen stays while a list is fetched.
    HOME-HERO: Home draws the focused row item's own fanart and logo itself;
    for rows fed by a named list, which have no library art, update_hero
    and the list row publishers add Widget.R.N.Fanart and .Logo and
    Watchlist.N.Fanart and .Logo while Skin.HasSetting(home_hero) is on.

update_bg_command()
    Watches Skin.String(bg_command). "pick_genre" opens a select dialog of the
    library's real genres (VideoLibrary.GetGenres, scoped by
    Skin.String(bg_genre_type) = movies / tvshows / both) and stores the answer
    in Skin.String(bg_genre) for the genre slideshow mode. Lives here because
    skin XML has no way to enumerate genres. "pick_time" opens a numeric time
    dialog for the currently-edited schedule slot's start time. Both run on a
    daemon thread so the blocking dialog doesn't stall the polling loop.
    "bg_prev" and "bg_next" step the slideshow (BG-STEP) and run inline.

update_collections_command()
    LIB-COLLECTIONS. Watches Skin.String(collections_command): "cycle" moves
    the collections node on screen through Show: All, Unfinished (some films
    watched, some not) and Not started (none watched). Kodi's sets node
    ignores every play count rule, so the names of the collections in a
    state are worked out here from one VideoLibrary.GetMovies call and
    named in a "set is" rule on a playlist grouped by sets, which the node
    does honour. The search row at that level puts a "set contains" rule
    beside it (_search_apply). The state on screen is read back from the
    playlist's name into Skin.String(collections_state), and the text into
    search_active, the same way the age and search rows are kept honest.

update_bg_schedule()
    Time-of-day background schedule. When Skin.String(bg_schedule_slots) is
    2-4, every background option also exists per slot (bg_slot{n}_mode etc.,
    each slot starting at bg_slot{n}_start "HH:MM"). The scheduler copies the
    clock-active slot's settings into the live bg_* strings, so the whole
    render path (Home.xml, variables, this service's slideshow) is untouched.
    While skin settings is open, the Background controls instead edit the
    slot picked by Skin.String(bg_edit_slot): live keys act as the edit
    buffer and are mirrored back into the slot's storage each tick.

update_playing_cast()
    Resolves the cast of the currently playing video (JSON-RPC Player.GetItem)
    and publishes it as Home window properties for the full-screen info card:
        Cast.Count
        Cast.<n>.Name / .Role / .Thumb   for n = 1..CAST_MAX
    The playing item has no cast list at all, only the flat, thumb-less
    VideoPlayer.Cast string. See also update_info_cast(), the same idea for
    the video info dialog's item (InfoCast.* properties).

update_buffer_stats()
    While a video is playing, publishes what is actually sitting in the
    playback buffer as a Home window property the OSD renders next to the
    cache-level percentage:
        buffer_detail   e.g. "39 MB, ~52s ahead"
    MB is Player.CacheLevel x filecache.memorysize (the level is the fill %
    of that memory buffer); the runway is (cachepercentage - percentage) of
    the file duration via Player.GetProperties. Skin XML can't do arithmetic,
    hence Python. Runs on the slow (~1s) tick.

update_cache_command() -> "fullfile" / "normalbuffer" / _fullfile_worker()
    The OSD's BUFFER ALL button: per-movie unlimited buffering. Remembers
    the current memorysize in Skin.String(cache_mem_restore), switches Kodi
    to the uncapped disk cache (memorysize 0), restarts the stream at the
    same position, and restores the previous size when playback ends.
    Window(home).Property(buffer_fullfile) tells the OSD the mode is active.
    Clicking the button again sends "normalbuffer", which is the same switch
    in reverse: back to the remembered size (or Kodi's default if nothing was
    remembered) and another restart at the same position.

update_cache_command()
    Playback-buffer presets. Kodi 21 exposes the old advancedsettings <cache>
    block as real settings (filecache.buffermode / .memorysize / .readfactor)
    but hides them at the Advanced settings level; the skin's buffer buttons
    set Skin.String(cache_command) and this handler cycles the corresponding
    setting through sensible presets via JSON-RPC. Current values are
    mirrored into cache_mem_label / cache_rf_label / cache_mode_label skin
    strings for the button captions. Changes apply from the next playback
    start (the cache is built per stream), so no restart. NOTE: these are
    Kodi-wide settings, not skin settings; they persist across skins.

update_video_nav_state()
    Keeps the library side menu honest about what is actually on screen.
    Derives the genre filter from Container.FolderPath every tick and
    publishes it as Home property genre_active (the skin used to remember
    what had been CLICKED, which went stale the moment you navigated), and
    applies the user's per-content default sort
    (Skin.String(default_sort_movies) / (default_sort_tvshows), plus the
    matching _dir strings) whenever the container moves to a new node.

update_queue_eta()
    While a queue window is open, publishes when the WHOLE queue finishes as
    Home window properties:
        queue_finish_time   e.g. "23:42"
        queue_remaining     e.g. "3h 12m"
    Counts what is left of the item playing now plus the full length of
    everything after it.

update_settings_backup() / update_settings_command()
    Rolling backup of the skin's own settings.xml, refreshed whenever Kodi
    writes that file, plus the "backup" / "restore" commands behind the
    buttons in skin settings. Restore re-applies each setting through the
    Skin.SetString / SetBool builtins rather than swapping the file, because
    the running skin holds its settings in memory and would overwrite a
    swapped file on its next save.

update_lists()
    Named media lists (Skin.String(list_command) channel). Items come from
    the two static buttons at the top of the press-and-hold actions menu,
    the Lists screen (custom window 1151) and the queue windows' "Save as
    List". Stored in addon_data/skin.functional/lists.json; published as
    Lists.N.* / LI.N.* Home properties for the screen's static lists.
    "Porting" copies a list into the video and/or music queue, in order
    or shuffled, and starts it playing.
    One list can be tied to a Radarr server (the Radarr settings page);
    its Remove from Radarr button asks Radarr to remove the list's films,
    delete their files and block them from being added again, after a
    confirm, in dry run until that is switched off. Settings in
    addon_data/skin.functional/radarr.json, every outcome appended to
    radarr-log.txt beside it. See the RADARR-REMOVE block.

update_coming_up_lines()
    Publishes the Coming up list as ComingUp.L.Kind, .Label, .When and .Sep
    for 22 lines: a day with one slot keeps its two line row, a day with
    several gets a heading and one line per slot (see coming_up_lines).

update_theme()
    Seasonal themes. Picks Halloween from 29 to 31 October (Devil's Night
    on the 30th) and Christmas from the first Saturday of December to
    Boxing Day (Christmas Eve on the 24th), each unless switched off,
    otherwise the theme chosen in Skin Settings; publishes theme_name and theme_seasonal on Home, switches
    Kodi's skin colour setting to colors/halloween.xml and back, and steps
    the crow, the creatures and Santa's sleigh (theme_crow, theme_bats and
    the rest; see _theme_motion).

Future handlers
---------------
- update_focused_filesize(), tried twice and withdrawn: nothing inside Kodi
  can stat a plugin path, and the values for local files were unreliable.
- anything else that needs Python; add a method here and trigger it from
  onNotification or the polling loop in run().
</remarks>
"""

import colorsys
import datetime
import hashlib
import io
import ipaddress
import json
import math
from collections import deque
import os
import urllib.error
import urllib.parse
import urllib.request
import random
import re
import socket
import sys
import threading
import time
import traceback
import xml.etree.ElementTree as ET
import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

# The add-on API JellyStat's dashboard manages the lists through (LISTS-API).
# Kodi puts the add-on's own folder on sys.path, so it imports beside this file.
import lists_api
import phone_keyboard
# WEB-SETTINGS (item 50): the read only settings page, served by the same server.
import web_settings

HOME_WINDOW_ID = 10000

# ---- Localised strings ----------------------------------------------------
# Every string the user can see comes from the skin's strings.po, so the
# service can be translated along with the rest of the skin. Kodi's own
# strings stay with Kodi: xbmc.getLocalizedString() for those.
_ADDON = xbmcaddon.Addon()


def _wall_short(path):
    """
    <summary>A short tag for a picture in the log, never any part of its address.</summary>
    <param name="path">A URL or path.</param>
    <returns>The first eight hex digits of its SHA-1, enough to tell two
    pictures apart in the log without naming a host, a file, a title or a
    token (gold rule 1).</returns>
    """
    return hashlib.sha1((path or "").encode("utf-8", "replace")).hexdigest()[:8]


def _L(string_id):
    """
    <summary>One of this add-on's own localised strings.</summary>
    <param name="string_id">Numeric id as it appears in strings.po.</param>
    <returns>The translated text, or the English source when untranslated.</returns>
    <remarks>
    Two lookups, because this add-on is the running skin. Kodi loads the
    active skin's strings into its main table, which is what $LOCALIZE in
    the XML reads and what xbmc.getLocalizedString() sees; the per-add-on
    lookup comes back empty for them. The add-on lookup is tried first so
    this keeps working unchanged if the service is ever split out into a
    script add-on of its own, where only that call resolves.

    Returning the id rather than "" on a miss matters: several of these
    strings are format templates, and "" % (1,) raises TypeError, which
    turns a missing translation into a broken feature.

    A third lookup, since 03/12/2026: the skin's ids crossed into the
    thirty two thousands, which xbmc.getLocalizedString sends to the
    running script's own table, not the skin's, while the thirty three
    thousands upward are Kodi's own. The XML's
    $LOCALIZE reads the skin's table whatever the id, so the same text is
    asked for as an info label; a miss there gives the id back as text,
    which is the fallback anyway.
    </remarks>
    """
    text = _ADDON.getLocalizedString(string_id) or xbmc.getLocalizedString(string_id)
    if not text:
        text = xbmc.getInfoLabel("$LOCALIZE[{0}]".format(string_id))
    return text or str(string_id)

# ---- Debug logging --------------------------------------------------------
# When Skin.HasSetting(debug_logging) is on, _dlog() appends timestamped
# lines to a file so behaviour can be inspected on machines we can't reach
# (e.g. the lounge box). The folder is Skin.String(debug_log_path) or, if
# unset, Kodi's temp dir. Everything also goes to the normal kodi.log.
DEFAULT_LOG_DIR = "special://temp/"
LOG_FILE_NAME = "skin.functional-debug.log"


def _log_path():
    """
    <summary>
    Full local path of the debug log file.
    </summary>
    <returns>
    Skin.String(debug_log_path), or Kodi's temp folder when unset, joined
    with LOG_FILE_NAME and translated out of special:// form.
    </returns>
    """
    folder = xbmc.getInfoLabel("Skin.String(debug_log_path)") or DEFAULT_LOG_DIR
    if not folder.endswith(("/", "\\")):
        folder += "/"
    return xbmcvfs.translatePath(folder + LOG_FILE_NAME)


def _dlog(msg, level=xbmc.LOGINFO):
    """
    <summary>
    Always write to kodi.log; also append to the debug file when enabled.
    </summary>
    """
    xbmc.log("[functional/helper] {0}".format(msg), level)
    try:
        if not xbmc.getCondVisibility("Skin.HasSetting(debug_logging)"):
            return
        with open(_log_path(), "a", encoding="utf-8") as fh:
            fh.write("{0}  {1}\n".format(
                time.strftime("%Y-%m-%d %H:%M:%S"), msg))
    except Exception as exc:  # noqa: BLE001, logging must never raise
        xbmc.log("[functional/helper] debug-log write failed: {0}".format(exc),
                 xbmc.LOGWARNING)

# Last value this service sent for each skin string, see _set_skin_string.
_SKIN_STRING_SENT = {}

# Command channel -> (value, time taken) for the value most recently handed
# out and not yet seen cleared, see FunctionalHelper._take_command.
_COMMANDS_TAKEN = {}
COMMAND_REPEAT_SECS = 1.0


def _set_skin_string(key, value):
    """
    <summary>
    Write a string into the active skin's persistent string store, unless
    it already holds that value.
    </summary>
    <param name="key">Skin string name.</param>
    <param name="value">New value; anything is turned into text.</param>
    <remarks>
    The value is double-quoted because Kodi splits builtin arguments on
    commas: an unquoted value containing one (a genre like "Sci-Fi, Fantasy",
    a folder path with a comma in it) would be truncated at the first comma.
    Kodi strips the surrounding quotes. Embedded double quotes are dropped:
    Kodi's escape convention for them is murky and no genre/path/stat value
    legitimately contains one.

    Kodi rewrites the skin's settings.xml on every Skin.SetString, even one
    that changes nothing. The thirty second stats refresh and the settings
    snapshot both used to trigger that rewrite for ever on an idle box, so an
    unchanged value is now skipped. Skipping needs two things to agree: the
    store reads back the value, and the last value this service sent (if it
    ever sent one) is the same. The second test matters because the builtin
    is posted, not applied at once: straight after sending A the store can
    still read the older B, and a request to go back to B must not be
    mistaken for "already there".
    </remarks>
    """
    text = str(value).replace('"', '')
    current = xbmc.getInfoLabel("Skin.String({0})".format(key))
    if current == text and _SKIN_STRING_SENT.get(key, text) == text:
        return
    _SKIN_STRING_SENT[key] = text
    xbmc.executebuiltin('Skin.SetString({0},"{1}")'.format(key, text))


def _reset_skin_string(key):
    """
    <summary>
    Clear a skin string with Skin.Reset, and remember having done so.
    </summary>
    <param name="key">Skin string name.</param>
    <remarks>
    Every reset in this service goes through here, never straight to the
    builtin. The reset is posted, not applied at once, so for a moment the
    store still reads the old value. _set_skin_string skips a write when the
    store already reads the wanted value and nothing else has been sent
    since; recording the reset as "sent empty" is what stops a write of that
    same old value, made in that moment, from being skipped and then wiped
    out by the reset landing after it.
    </remarks>
    """
    _SKIN_STRING_SENT[key] = ""
    xbmc.executebuiltin("Skin.Reset({0})".format(key))


def accent_text_shade(value):
    """
    <summary>
    ACCENT-TEXT (roadmap item 48): whether text drawn on a custom accent
    should be dark or light, from the accent's brightness.
    </summary>
    <param name="value">The accent as Kodi's colour picker stores it, eight
    hex digits AARRGGBB, any case, surrounding spaces allowed.</param>
    <returns>"dark" for a light accent, "light" for a dark one, "" for a
    value that is not eight hex digits.</returns>
    <remarks>
    The YIQ brightness rule, 0.299 R + 0.587 G + 0.114 B, dark text from 128
    up. On the presets it puts amber (181) and orange (157) on dark text and
    leaves blue (115), green (122) and pink (122) white, which is the hand
    written list in Includes.xml's accent_light expression; WCAG's contrast
    ratio would have put green and pink on dark text too, which reads wrong
    on a television. Alpha is ignored.
    </remarks>
    """
    value = (value or "").strip().upper()
    if not re.fullmatch(r"[0-9A-F]{8}", value):
        return ""
    red, green, blue = (int(value[i:i + 2], 16) for i in (2, 4, 6))
    return "dark" if 299 * red + 587 * green + 114 * blue >= 128000 else "light"


WALL_HUE_BANDS = 24   # WALLPAPER-ACCENT: hue bands of fifteen degrees


def wallpaper_accent(pixels):
    """
    <summary>
    WALLPAPER-ACCENT (roadmap item 24): the accent colour a picture asks
    for, from its pixels.
    </summary>
    <param name="pixels">An iterable of (red, green, blue) tuples, 0 to 255,
    from a small copy of the picture (about 48 by 48).</param>
    <returns>Eight hex digits AARRGGBB with alpha FF, or "" when the picture
    has no pixels.</returns>
    <remarks>
    Every pixel with some colour in it (saturation over 0.2 and not near
    black) is put in one of WALL_HUE_BANDS bands by hue, and the band whose
    pixels carry the most saturation between them wins: a large golden
    glow beats a few vivid purple posters, and a vivid patch still beats
    any amount of grey, because grey pixels count for nothing. A picture
    with no such pixel (grey, black, white, or near black noise) answers
    with its mean colour, left at its own faint saturation so noise never
    turns into a vivid hue. The winner's mean is then eased into an accent
    that reads over a dimmed wallpaper as a heading or a figure: saturation
    at least 0.6 and value between 0.66 and 0.84 in HSV, so a dark picture
    does not give a murky accent and a pale one does not give white. Pure
    Python on a few thousand pixels, a couple of milliseconds per picture.
    </remarks>
    """
    bands = {}
    total = [0, 0, 0, 0]
    for red, green, blue in pixels:
        total[0] += 1
        total[1] += red
        total[2] += green
        total[3] += blue
        top, low = max(red, green, blue), min(red, green, blue)
        if top < 40:
            continue
        sat = (top - low) / top
        if sat <= 0.2:
            continue
        hue = colorsys.rgb_to_hsv(red / 255.0, green / 255.0, blue / 255.0)[0]
        entry = bands.setdefault(int(hue * WALL_HUE_BANDS) % WALL_HUE_BANDS, [0, 0.0, 0, 0, 0])
        entry[0] += 1
        entry[1] += sat
        entry[2] += red
        entry[3] += green
        entry[4] += blue
    if not total[0]:
        return ""
    if bands:
        best = max(bands.values(), key=lambda e: e[1])
        count = best[0]
        red, green, blue = best[2] / count, best[3] / count, best[4] / count
    else:
        red, green, blue = total[1] / total[0], total[2] / total[0], total[3] / total[0]
    hue, sat, val = colorsys.rgb_to_hsv(red / 255.0, green / 255.0, blue / 255.0)
    if bands:
        sat = max(sat, 0.6)
    # a hair inside the stated bounds, so rounding to whole channels stays within them
    val = min(max(val, 0.66), 0.84)
    red, green, blue = colorsys.hsv_to_rgb(hue, sat, val)
    return "FF{0:02X}{1:02X}{2:02X}".format(int(round(red * 255)), int(round(green * 255)), int(round(blue * 255)))


def accent_highlight(value):
    """
    <summary>The highlight shade that goes with an accent: a third of the way to white.</summary>
    <param name="value">Eight hex digits AARRGGBB.</param>
    <returns>Eight hex digits, the alpha kept; "" for a value that is not
    eight hex digits.</returns>
    <remarks>Used by update_accent for a custom accent and by the wallpaper
    accent, so the two agree.</remarks>
    """
    value = (value or "").strip().upper()
    if not re.fullmatch(r"[0-9A-F]{8}", value):
        return ""
    channels = [int(value[i:i + 2], 16) for i in (2, 4, 6)]
    return value[:2] + "".join("{0:02X}".format(c + (255 - c) // 3) for c in channels)


# LOG-EXPORT (roadmap item 27). What the sanitised copy of kodi.log takes
# out, each with the placeholder it leaves and the count it adds to.
LOG_PLACEHOLDERS = {
    "address": "<address>", "host": "<host>", "path": "<path>", "name": "<name>",
    "key": "<key>", "id": "<id>",
}
# a line longer than this is cut before anything is matched: no pattern
# below can then spend long on one line, and a line that long is a blob
# that helps nobody reading the log
LOG_LINE_MAX = 4000
LOG_CUT = "<cut>"
# IPv4 that stay: loopback, unspecified, the documentation ranges and the
# 123.123.123.x placeholder, none of which names a real machine
LOG_IP_KEEP = re.compile(r"^(?:127\.|0\.0\.0\.0$|192\.0\.2\.|198\.51\.100\.|203\.0\.113\.|123\.123\.123\.)")
# a full stop may follow (the end of a sentence), a fifth number may not
LOG_IPV4 = re.compile(r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?!\w|\.\w)")
# IPv6 candidates: hex and colons with at least two colons; each is then put
# to ipaddress, so a clock time such as 18:03:34 or a MAC never passes. A
# full stop or a colon may follow, as in "address: up"
LOG_IPV6 = re.compile(r"(?<![\w:.])[0-9A-Fa-f]{0,4}(?::[0-9A-Fa-f]{0,4}){2,8}(?!\w|\.\w)")
LOG_SCHEMES = r"smb|nfs|ftp|ftps|sftp|ssh|afp|dav|davs|webdav|webdavs"
LOG_MEDIA_EXT = (r"mkv|mp4|m4v|avi|mov|wmv|ts|m2ts|mts|mpg|mpeg|webm|flv|iso|img|vob|ifo|bdmv|divx|ogm|3gp|"
                 r"mp3|flac|m4a|aac|ogg|opus|wav|wma|ape|wv|cue|m3u8?|pls|srt|sub|idx|ass|ssa|vtt|nfo|strm|"
                 r"rar|zip|jpe?g|png|tbn|webp|gif|"
                 r"m2v|mka|mpls|rmvb|rm|asf|f4v|3g2|aiff?|dsf|dff|dts|ac3|sup|smi|lrc|bmp|heic|avif|pdf|epub|cb[zr]")
# a path that ends in a film, music or subtitle file: the folders and the
# file name are titles, so the whole of it goes, spaces included. It starts
# at a share or file scheme, a drive letter, a UNC prefix or a root slash
# that is not part of a longer word or of Kodi's own special:// and
# plugin:// paths. An apostrophe or a question mark may be part of a title,
# so only a double quote, an angle bracket or a bar ends it early.
LOG_MEDIA = re.compile(r"(?i)(?:\b(" + LOG_SCHEMES + r"|file|rar|zip|stack)://|(?<![\w:/\\>])(?:[A-Za-z]:[\\/]|\\\\|//?))"
                       r"(?!<)[^\r\n\"<>|]{1,400}?\.(?:" + LOG_MEDIA_EXT + r")(?![\w.])")
LOG_URL = re.compile(r"\b(https?://|wss?://|rtsps?://|rtmpe?://|mms://|upnp://|hdhomerun://)"
                     r"(?:[^/\s@\"']*@)?(?!<)(\[[^\]\s]*\]|[^/\s\"'?#:]+)(:\d+)?", re.I)
# the path of a web address that ends in a media file, once its host has
# gone: a media server names the film in it as a share does. It runs again
# after the encoded addresses, whose hosts go later, and it alone handles a
# slash that follows a placeholder, so a second pass finds nothing new.
LOG_URL_MEDIA = re.compile(r"(?i)(<host>(?::\d+)?)/(?![<\s])[^\r\n\"<>|]{1,400}?\.(?:" + LOG_MEDIA_EXT + r")(?![\w.])")
# a URL percent encoded once or more, inside an image:// name as Kodi writes
# artwork from a media server or inside a query value: the encoded host and
# what follows it go, the scheme stays
LOG_ENC_URL = re.compile(r"(?i)\b((?:https?|" + LOG_SCHEMES + r")%(?:25)*3a(?:%(?:25)*2f){2})(?!<)[^/\s\"'&]*")
# a path and an e-mail address percent encoded the same way: a path opens
# with an encoded slash, an encoded pair of backslashes or a drive letter
# and encoded colon, and is not the tail of an encoded URL handled above
LOG_ENC_PATH = re.compile(r"(?i)(?<!3a)(?<!2f)(?:%(?:25)*2f|%(?:25)*5c%(?:25)*5c|(?<![A-Za-z0-9])[A-Za-z]%(?:25)*3a%(?:25)*(?:5c|2f))"
                          r"(?!<)[^/\s\"'&<]+")
LOG_ENC_EMAIL = re.compile(r"(?i)(?<![\w.+-])[\w.+-]{1,64}%(?:25)*40[\w-]+(?:\.[\w-]+)*")
# UNC paths, in either slash, and the mount points that carry a share or a person's name
LOG_MOUNT = re.compile(r"(\\{2,}[^\\\s\"']+(?:\\[^\s\"'<>]*)?|(?<![\w:/])//(?!<)[^/\s\"'<>]+(?:/[^\s\"'<>]*)?|"
                       r"(?<![\w:/])/(?:mnt|media|run/media|Volumes|srv|storage|net)/(?!<)[^\s\"'<>]+)")
# quoted pairs in JSON and in MediaBrowser style headers whose values name a
# machine, a person, a device or a secret, whatever the key is called
LOG_PAIR = re.compile(r"(?i)([\"']?(?:servername|localaddress|remoteaddress|wanaddress|externaladdress|hostname|machinename|"
                      r"displayname|friendlyname|name|username|user|deviceid|devicename|device|client|ssid|serial\w*|"
                      r"accesstoken|token|identifier|client-?identifier)[\"']?\s{0,4}[=:]\s{0,4}\")(?!<)([^\"]*)(\")")
# the same kind of pair with no quotes round the value; server only with an
# equals sign, since "Server: starting" is an ordinary log line
LOG_HOSTPAIR = re.compile(r"(?i)\b((?:(?:host|hostname|friendlyname|machinename|devicename)[\"']?\s{0,4}[=:]|"
                          r"server(?:name)?[\"']?\s{0,4}=)\s{0,4})(?!<)(?![a-z]+://)[A-Za-z0-9][\w.-]+")
LOG_COOKIE = re.compile(r"(?i)\b(cookie|set-cookie)(\s{0,4}:\s{0,4})(?!\s*<)[^\r\n]+")
LOG_SHARE = re.compile(r"\b(" + LOG_SCHEMES + r")://(?!<)[^\s\"']+", re.I)
# the user segment of a home or profile folder, and the first folder under
# the places a phone or a root login keeps a person's files; not Kodi's
# own special://home
LOG_HOME = re.compile(r"(?i)(?:(?<![\w:/])|(?<=file://))(/home/|/data/data/|/data/user/\d+/|/root/|/sdcard/|/storage/emulated/\d+/)"
                      r"(?!<)([^/\\\s\"']+)")
# a Windows or macOS profile, whose name may hold spaces: everything up to
# the next slash goes, or up to the end of the line when no slash follows
LOG_PROFILE = re.compile(r"(?i)(?:(?<![\w:/])|(?<=file://)|(?<=file:///))((?:[A-Za-z]:)?[\\/](?:Users|Documents and Settings)[\\/])(?!<)[^/\\\r\n\"<>|:*?]+")
# the local part is bounded and may not start inside a longer run, so a long
# line of dots and dashes costs one pass, not one pass per character
LOG_EMAIL = re.compile(r"(?<![\w.+-])[\w.+-]{1,64}@[\w-]+(?:\.[\w-]+)*(?![\w-])")
LOG_MAC = re.compile(r"\b(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}\b|\b[0-9A-Fa-f]{4}\.[0-9A-Fa-f]{4}\.[0-9A-Fa-f]{4}\b")
# twelve hex digits with no separators are a MAC only when the line says so
LOG_MAC_BARE = re.compile(r"(?i)(\bmac(?:\s?address)?[\"']?\s{0,4}[=:]?\s{0,4})(?!<)[0-9a-f]{12}\b")
# three base64url parts, the first opening as a JSON object does: a web token
LOG_JWT = re.compile(r"\beyJ[\w-]{5,}\.[\w-]{5,}\.[\w-]{5,}")
LOG_KEY_WORDS = (r"(?:\b|(?<=[._]))(?:api_?key|access_?token|refresh_?token|auth_?token|token|[\w.]{0,60}password|"
                 r"[\w.]{0,60}passwd|passphrase|passcode|pass|pwd|pw|secret|key|identifier|client-?identifier|"
                 r"serial\w*|ssid|authorization|auth|x-emby-token|x-mediabrowser-token|x-plex-token|apikey|"
                 r"session_?id|session|sid|cookie)")
LOG_KEY_SCHEMES = r"(?:bearer|basic|digest|token|mediabrowser|ntlm|negotiate)"
LOG_KEY_SCHEME = r"(?:" + LOG_KEY_SCHEMES + r"\s{1,4})?"
# a key word, the separator, then the value. A quoted value goes whole up
# to its own closing quote, spaces and the other kind of quote included;
# after an equals sign or a colon an unquoted value runs to the next space
# or ampersand, whatever else is in it; after a bare space only a value of
# three characters or more counts, as it always did, and not at all after
# session, sid or cookie, which are ordinary words in a log line.
LOG_KEY = re.compile(
    r"(?i)(" + LOG_KEY_WORDS + r")(?:"
    r"([\"']?\s{0,4}[=:]\s{0,4})(?:([\"'])(?!<)(?:(?!\3)[^\r\n])+\3|"
    r"(" + LOG_KEY_SCHEME + r")(?![\"'<])(?!" + LOG_KEY_SCHEMES + r"\s{1,4}<)[^\s&]+)|"
    r"(?<!\bsession)(?<!\bsid)(?<!\bcookie)([\"']?\s{1,4}[\"']?" + LOG_KEY_SCHEME + r")(?!<)[^\s\"'&;,=:]{3,}(?![\w=]))")
LOG_USER = re.compile(r"(?i)(\b(?:user(?:name)?|login|account|owner)|\b[\w.]{1,60}username)([\"']?\s{0,4}[=:]\s{0,4})"
                      r"(?!<)(\"[^\"]+\"|'[^']+'|[A-Za-z0-9_.@-]{2,})")
LOG_HEX = re.compile(r"\b[0-9A-Fa-f]{32,}\b|\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")


def scrub_log(text, names=()):
    """
    <summary>
    LOG-EXPORT (roadmap item 27): a copy of a log with addresses, hosts,
    home paths, shares, names and keys taken out.
    </summary>
    <param name="text">The log as text.</param>
    <param name="names">Words to remove wherever they stand apart from
    other letters and digits, such as the machine's host name and the login
    name; empty ones and ones under three characters are ignored.</param>
    <returns>(text, counts): the scrubbed text and a dict keyed as
    LOG_PLACEHOLDERS of how many replacements each placeholder stands for.</returns>
    <remarks>
    Gold rule 1 in code, as far as patterns can carry it. Taken out: IPv4
    that is not loopback, unspecified, a documentation range or the
    123.123.123.x placeholder, at the end of a sentence too; IPv6 that
    is not ::1, bracketed in a URL included; the host of every URL, a
    host percent encoded inside an image:// name or a query value, and
    the whole of every share path, UNC path and mount under /mnt, /media,
    /srv and their kin; a path that ends in a film, music, subtitle,
    playlist or picture file, since its folders and name are titles; the
    same paths percent encoded; the value of
    any pair whose key names a server, device, person or secret (every
    quoted "Name" too, which costs some titles in Jellyfin's output and
    is the safe side); whole cookie lines; the user segment of a home
    folder on Linux, macOS, Windows and Android; e-mail addresses, MAC
    addresses and web tokens; the value after a key, token, password,
    session or authorisation word; the value after a user, login or
    account word; 32 or more hex digits and UUIDs, which are tokens and
    server ids; and the given names. Kodi's own special://, image://,
    plugin:// and database paths name no machine and stay, so the copy
    still shows what Kodi was doing.

    It is a best effort and not a guarantee. Known to stay: a name or a
    host written with no key in front of it, a title outside a file path
    (a scanner's "adding film" line, a folder with no file after it, a
    path with no leading slash), a secret under a key word not listed
    here, and an address in a form nobody writes by hand. That is why the
    copy is a file for its owner to read before sharing and never an
    upload. Over
    scrubbing is accepted: a four part version number reads as an address
    and goes, which costs nothing, while a missed host would cost a great
    deal.

    Lines over LOG_LINE_MAX are cut first and marked with LOG_CUT, so no
    line can hold the helper up. Order matters after that: URL hosts,
    media paths and shares first, so a user and password in front of a
    host go with it, then keys and users, then the rest. IPv6 is judged by
    ipaddress, not by a pattern, after a loose match. Each pattern
    steps over a placeholder already in place, so a second pass over the
    result is meant to change nothing, which the tests hold it to for
    every case they carry.
    </remarks>
    """
    counts = {key: 0 for key in LOG_PLACEHOLDERS}

    def swap(kind):
        """<summary>Counts one replacement and returns its placeholder.</summary>"""
        counts[kind] += 1
        return LOG_PLACEHOLDERS[kind]

    def cut(line):
        """<summary>A line no longer than LOG_LINE_MAX, marked when it was cut; a trailing carriage return is kept.</summary>"""
        end = "\r" if line.endswith("\r") else ""
        body = line[:-1] if end else line
        if len(body) <= LOG_LINE_MAX:
            return line
        if body.endswith(LOG_CUT) and len(body) <= LOG_LINE_MAX + len(LOG_CUT):
            return line   # cut on an earlier pass, and no longer than a cut line can be
        return body[:LOG_LINE_MAX] + LOG_CUT + end

    def ipv6(m):
        """<summary>The placeholder for a real IPv6 address, the match itself for anything else.</summary>"""
        found, tail = m.group(0), ""
        if found.endswith(":") and not found.endswith("::"):
            # the colon of "address: up" belongs to the sentence
            found, tail = found[:-1], ":"
        try:
            address = ipaddress.IPv6Address(found)
        except ValueError:
            return m.group(0)
        if address.is_loopback or address.is_unspecified:
            return m.group(0)
        return swap("address") + tail

    def key(m):
        """<summary>A key word and its separator kept, the value after them replaced, its quotes kept when it had them.</summary>"""
        if m.group(5) is not None:
            return m.group(1) + m.group(5) + swap("key")
        if m.group(3):
            return m.group(1) + m.group(2) + m.group(3) + swap("key") + m.group(3)
        return m.group(1) + m.group(2) + (m.group(4) or "") + swap("key")

    text = "\n".join(cut(line) for line in text.split("\n"))
    text = LOG_URL.sub(lambda m: m.group(1) + swap("host") + (m.group(3) or ""), text)
    text = LOG_URL_MEDIA.sub(lambda m: m.group(1) + "/" + swap("path"), text)
    text = LOG_MEDIA.sub(lambda m: (m.group(1) + "://" if m.group(1) else "") + swap("path"), text)
    text = LOG_SHARE.sub(lambda m: m.group(1) + "://" + swap("path"), text)
    text = LOG_ENC_URL.sub(lambda m: m.group(1) + swap("host"), text)
    text = LOG_URL_MEDIA.sub(lambda m: m.group(1) + "/" + swap("path"), text)
    text = LOG_ENC_PATH.sub(lambda m: swap("path"), text)
    text = LOG_ENC_EMAIL.sub(lambda m: swap("name"), text)
    text = LOG_MOUNT.sub(lambda m: swap("path"), text)
    text = LOG_COOKIE.sub(lambda m: m.group(1) + m.group(2) + swap("key"), text)
    text = LOG_PAIR.sub(lambda m: m.group(1) + swap("name") + m.group(3), text)
    text = LOG_JWT.sub(lambda m: swap("key"), text)
    text = LOG_KEY.sub(key, text)
    text = LOG_USER.sub(lambda m: m.group(1) + m.group(2) + swap("name"), text)
    text = LOG_HOSTPAIR.sub(lambda m: m.group(1) + swap("name"), text)
    text = LOG_EMAIL.sub(lambda m: swap("name"), text)
    text = LOG_MAC.sub(lambda m: swap("address"), text)
    text = LOG_MAC_BARE.sub(lambda m: m.group(1) + swap("address"), text)
    text = LOG_IPV4.sub(lambda m: m.group(0) if LOG_IP_KEEP.match(m.group(0)) else swap("address"), text)
    text = LOG_IPV6.sub(ipv6, text)
    text = LOG_PROFILE.sub(lambda m: m.group(1) + swap("path"), text)
    text = LOG_HOME.sub(lambda m: m.group(1) + swap("path"), text)
    text = LOG_HEX.sub(lambda m: swap("id"), text)
    for name in names:
        name = (name or "").strip()
        if len(name) < 3:
            continue
        text = re.sub(r"(?i)(?<![A-Za-z0-9])" + re.escape(name) + r"(?![A-Za-z0-9])", lambda m: swap("name"), text)
    # a placeholder can be longer than what it replaced: hold the limit on
    # the way out as well, so a second pass has nothing left to cut
    text = "\n".join(cut(line) for line in text.split("\n"))
    return text, counts


def greeting_part(hour):
    """
    <summary>
    GREETING (roadmap item 38): the part of day a greeting names for an hour.
    </summary>
    <param name="hour">The local hour, 0 to 23.</param>
    <returns>"morning" from 05:00, "afternoon" from 12:00, "evening" from
    18:00 and through the small hours, which is how the greeting beside the
    clock reads them. Done here rather than with System.Time ranges in the
    XML, which did not match on a box with a 12 hour clock.</returns>
    """
    if 5 <= hour < 12:
        return "morning"
    if 12 <= hour < 18:
        return "afternoon"
    return "evening"


# ---- PROFILE-CLEAN, 07/12/2026: nothing outlives its profile -------------
# <summary>The Home property holding the names of every Home property this
# helper has written, one per line.</summary>
# <remarks>Home window properties survive a profile switch (checked live:
# the last profile's tiles and background art stayed up in the next one,
# and its Radarr address for good). The list lives on Home itself, so the
# next profile's helper can wipe what this one left even if this one was
# stopped before it could wipe it.</remarks>
PUBLISHED_LIST_PROP = "functional_published"
# <summary>Home properties a profile switch must carry: the Profile
# button's lockout is set just before the switch and lifted by the next
# profile's helper.</summary>
PROFILE_CARRIED_PROPS = ("profile_switching",)
# <summary>Home property this helper sets once it has wiped what the profile
# before left; Startup.xml clears it, and Home's helper fed parts wait for it
# ($EXP[helper_ready]).</summary>
READY_PROP = "functional_ready"
# <summary>Home property naming the helper that owns Home's values now:
# each helper writes its _OWN_TOKEN there as it wipes at start.</summary>
# <remarks>Kodi blocks the old profile's helper while the next profile
# loads, so its stop wipe can come late. A helper whose token is no
# longer there wipes nothing: the newer helper has already wiped what was
# left, and what is on Home now is that helper's.</remarks>
OWNER_PROP = "functional_owner"
# <summary>This helper's own token for OWNER_PROP, unique per start.</summary>
_OWN_TOKEN = "{0:.6f}.{1}".format(time.time(), random.randint(0, 10 ** 9))
# <summary>Home properties the skin's XML sets itself (SetProperty in an
# onclick), so the recorder never sees them; both wipes clear them too.
# </summary>
# <remarks>The hand overs to the Lists page and Show Play, which carry a
# title, a file and artwork.</remarks>
XML_SET_PROPS = (
    "list_item_label", "list_item_file", "list_item_dbtype", "list_item_dbid",
    "list_item_thumb", "list_item_duration", "list_item_show",
    "list_item_season", "list_item_episode", "list_item_artist",
    "list_item_year", "list_item_kind", "show_play_title")
# <summary>Every Home property name this helper has written since it
# started.</summary>
_PUBLISHED = set()
# <summary>Guards _PUBLISHED and _PUBLISHED_STATE across the helper's
# threads.</summary>
_PUBLISHED_LOCK = threading.Lock()
# <summary>dirty: a name was added since PUBLISHED_LIST_PROP was last
# written; retired: this helper has seen the profile change, and writes
# nothing more to Home.</summary>
_PUBLISHED_STATE = {"dirty": False, "retired": False}


class _RecordingHome(object):
    """
    <summary>
    The Home window, noting the name of every property written to it.
    </summary>
    <remarks>
    Every Home write in this helper goes through _home_window(), so the
    names are known exactly and no hand kept list can drift. A new name is
    added to PUBLISHED_LIST_PROP at once. Anything else is passed straight
    to Kodi's window.
    </remarks>
    """

    def __init__(self):
        """<summary>Open Kodi's Home window.</summary>"""
        self._win = xbmcgui.Window(HOME_WINDOW_ID)

    def setProperty(self, key, value):  # noqa: N802 (Kodi API)
        """
        <summary>Set one property and note its name.</summary>
        <param name="key">Property name.</param>
        <param name="value">Text to store.</param>
        <remarks>A name not seen before is added to _PUBLISHED and the list
        marked for flush_published_list, which writes it once a tick rather
        than once a name. Once the helper has retired (the profile changed)
        nothing is written at all, so a worker thread finishing late cannot
        put this profile's data back on the next profile's Home.</remarks>
        """
        with _PUBLISHED_LOCK:
            if _PUBLISHED_STATE["retired"]:
                return
            if key not in _PUBLISHED and key != PUBLISHED_LIST_PROP:
                _PUBLISHED.add(key)
                _PUBLISHED_STATE["dirty"] = True
        self._win.setProperty(key, value)

    def getProperty(self, key):  # noqa: N802 (Kodi API)
        """
        <summary>Read one property.</summary>
        <param name="key">Property name.</param>
        <returns>Its text, "" when unset.</returns>
        <remarks>Reads are not noted; only writes are.</remarks>
        """
        return self._win.getProperty(key)

    def clearProperty(self, key):  # noqa: N802 (Kodi API)
        """
        <summary>Clear one property.</summary>
        <param name="key">Property name.</param>
        <remarks>The name stays noted: a later wipe clearing it again is harmless.</remarks>
        """
        self._win.clearProperty(key)

    def __getattr__(self, name):
        """<summary>Anything else goes to Kodi's window.</summary>
        <param name="name">Attribute name.</param> <returns>Kodi's attribute.</returns>"""
        return getattr(self._win, name)


def _home_window():
    """
    <summary>The Home window to read and write properties on.</summary>
    <returns>A _RecordingHome.</returns>
    """
    return _RecordingHome()


def published_names(text, keep=PROFILE_CARRIED_PROPS):
    """
    <summary>
    Read PUBLISHED_LIST_PROP's text into the names to wipe.
    </summary>
    <param name="text">The property's text: names, one per line.</param>
    <param name="keep">Names a profile switch must carry, never wiped.</param>
    <returns>The names, sorted, without blanks, the list itself or any kept name.</returns>
    """
    names = set(line.strip() for line in (text or "").splitlines())
    names.discard("")
    names.discard(PUBLISHED_LIST_PROP)
    return sorted(names - set(keep))


def wipe_published(win, text, spare=(), extra=()):
    """
    <summary>
    Clear every Home property a helper wrote (PROFILE-CLEAN).
    </summary>
    <param name="win">The Home window (Kodi's, or a stand in for tests).</param>
    <param name="text">PUBLISHED_LIST_PROP's text from that helper.</param>
    <param name="spare">Names this helper has itself written since, left alone.</param>
    <param name="extra">More names to clear besides the listed ones, such as this helper's own set and XML_SET_PROPS.</param>
    <returns>How many properties were cleared.</returns>
    <remarks>Clears the list property too, so a wipe is never repeated on
    stale names. Kept names (PROFILE_CARRIED_PROPS) are never cleared, from
    either source.</remarks>
    """
    listed = "\n".join([text or ""] + list(extra))
    names = [n for n in published_names(listed) if n not in set(spare)]
    for name in names:
        win.clearProperty(name)
    win.clearProperty(PUBLISHED_LIST_PROP)
    return len(names)


# <summary>What the last helper left listed on Home, read once as this
# file loads, before this helper has written anything.</summary>
# <remarks>Read at import on purpose: by the time the grace is over this
# helper may already have rewritten the list with its own names.</remarks>
_LEFT_BEHIND = xbmcgui.Window(HOME_WINDOW_ID).getProperty(PUBLISHED_LIST_PROP)


def flush_published_list():
    """
    <summary>
    Write this helper's list of Home names to PUBLISHED_LIST_PROP if a name
    was added since the last write.
    </summary>
    <remarks>Called once a tick from run() and after the start wipe: one
    write a tick at most, rather than one per new name in the burst of
    writes as the helper starts. Nothing once retired.</remarks>
    """
    with _PUBLISHED_LOCK:
        if not _PUBLISHED_STATE["dirty"] or _PUBLISHED_STATE["retired"]:
            return
        _PUBLISHED_STATE["dirty"] = False
        text = "\n".join(sorted(_PUBLISHED))
    xbmcgui.Window(HOME_WINDOW_ID).setProperty(PUBLISHED_LIST_PROP, text)


def clear_left_behind():
    """
    <summary>
    At start: wipe what the helper of the profile before left on Home.
    </summary>
    <remarks>
    Runs after the start up grace (see run()). First claims Home by
    writing _OWN_TOKEN to OWNER_PROP, so a late stop wipe by the old helper
    does nothing. Wipes the names in _LEFT_BEHIND, in the list on Home now,
    and XML_SET_PROPS, sparing those this helper has already written. READY_PROP is then set through the recorder (so the stop wipe
    takes it too), which lets Home show the helper fed parts again, and
    this helper's own list written afresh.
    </remarks>
    """
    win = xbmcgui.Window(HOME_WINDOW_ID)
    win.setProperty(OWNER_PROP, _OWN_TOKEN)
    with _PUBLISHED_LOCK:
        spare = set(_PUBLISHED)
    # the list as read at import, and as it is now: the old helper may have
    # listed more since, and this helper has not written its own list yet
    left = "\n".join([_LEFT_BEHIND, win.getProperty(PUBLISHED_LIST_PROP)])
    count = wipe_published(win, left, spare=spare, extra=XML_SET_PROPS)
    _home_window().setProperty(READY_PROP, "1")
    with _PUBLISHED_LOCK:
        _PUBLISHED_STATE["dirty"] = True
    flush_published_list()
    _dlog("profile clean: cleared {0} left from before".format(count))


def clear_own_published():
    """
    <summary>
    At stop: wipe everything this helper wrote on Home, so nothing of this
    profile shows in the next one.
    </summary>
    <remarks>Called once, either as the helper retires on a profile change
    or, if it never did, as the service stops; never after retiring, as by
    then the list on Home may be the next profile's. Marks the helper
    retired first, so no thread writes again. Wipes nothing when OWNER_PROP
    names another helper: Kodi can block this one until the next profile's
    helper has started and claimed Home. Wipes the listed names, its
    own set (a name a race kept off the list) and XML_SET_PROPS.</remarks>
    """
    win = xbmcgui.Window(HOME_WINDOW_ID)
    with _PUBLISHED_LOCK:
        _PUBLISHED_STATE["retired"] = True
        own = sorted(_PUBLISHED)
        _PUBLISHED.clear()
    owner = win.getProperty(OWNER_PROP)
    if owner and owner != _OWN_TOKEN:
        _dlog("profile clean: a newer helper owns Home, nothing wiped")
        return
    count = wipe_published(win, win.getProperty(PUBLISHED_LIST_PROP),
                           extra=own + list(XML_SET_PROPS))
    _dlog("profile clean: cleared {0} on the way out".format(count))


def profile_changed(own, now):
    """
    <summary>
    Say whether Kodi has moved on to another profile since this helper
    started (PROFILE-CLEAN).
    </summary>
    <param name="own">System.ProfileName when this helper started.</param>
    <param name="now">System.ProfileName now.</param>
    <returns>True only when both are known and differ: an empty name, as
    Kodi gives while it changes over, is not a change.</returns>
    """
    return bool(own) and bool(now) and own != now


def _about_size(text):
    """
    <summary>ABOUT-PAGE-51: one of Kodi's megabyte figures as GB or TB.</summary>
    <param name="text">An info label such as "53116MB" or "1178970 MB Free".</param>
    <returns>"51.9 GB", "1.12 TB" or "512 MB"; an empty string when the
    text holds no number, so the page falls back to Kodi's own figure.</returns>
    """
    match = re.search(r"\d+", text or "")
    if not match:
        return ""
    megabytes = int(match.group(0))
    if megabytes >= 1024 * 1024:
        return "%.2f TB" % (megabytes / (1024.0 * 1024.0))
    if megabytes >= 1024:
        return "%.1f GB" % (megabytes / 1024.0)
    return "%d MB" % megabytes


def _set_home_property(key, value):
    """
    <summary>
    Set a property on the Home window so $INFO[Window(home).Property()] sees it.
    </summary>
    """
    _home_window().setProperty(key, value)


def _basename_no_ext(path):
    """
    <summary>
    Filename without directory or extension, used for image captions.
    </summary>
    """
    if not path:
        return ""
    name = path.rstrip("/\\").rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    return name.rsplit(".", 1)[0] if "." in name else name


IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".bmp", ".gif", ".webp", ".tbn")


def _derive_folder(path):
    """
    <summary>
    If *path* is an image file (the settings screen's image browser returns
    one), return its containing folder; otherwise the path itself. Always ends
    with a separator unless empty.
    </summary>
    """
    if not path:
        return ""
    p = path
    if p.lower().endswith(IMAGE_EXTS):
        cut = max(p.rfind("/"), p.rfind("\\"))
        if cut >= 0:
            p = p[:cut + 1]
    if p and not p.endswith(("/", "\\")):
        p += "/"
    return p


def _jsonrpc(method, params=None):
    """
    <summary>
    Call Kodi's JSON-RPC API and decode the reply.
    </summary>
    <param name="method">RPC method name.</param>
    <param name="params">Parameter dict; empty when omitted.</param>
    <returns>The decoded reply, or an empty dict after logging a warning when the call or the decode fails.</returns>
    """
    payload = {"jsonrpc": "2.0", "method": method, "id": 1, "params": params or {}}
    try:
        return json.loads(xbmc.executeJSONRPC(json.dumps(payload)))
    except Exception as exc:  # noqa: BLE001
        xbmc.log("[functional/helper] jsonrpc failed: {0}".format(exc), xbmc.LOGWARNING)
        return {}


def _result_rows(resp, key):
    """
    <summary>
    The list stored under *key* in a JSON-RPC reply's result.
    </summary>
    <param name="resp">The decoded reply from _jsonrpc.</param>
    <param name="key">Name of the list inside result, such as "movies".</param>
    <returns>The rows; an empty list when the query ran and matched nothing.</returns>
    <exception cref="LookupError">
    The reply carries no result at all, which is what a failed call or an
    error reply looks like. Kodi leaves the key out of a successful but
    empty answer, so without this test "the database did not answer" and
    "nothing matched" were the same empty list, and callers replaced good
    rows on screen with nothing.
    </exception>
    """
    result = (resp or {}).get("result")
    if not isinstance(result, dict):
        raise LookupError("no result for {0}".format(key))
    return result.get(key) or []


def _count(method, extra_params=None):
    """
    <summary>
    Return the total row count for a VideoLibrary.GetXxx query, ignoring rows.
    </summary>
    <param name="method">The VideoLibrary.GetXxx method to call.</param>
    <param name="extra_params">Extra parameters such as a filter, merged over the one row limit.</param>
    <returns>
    The total, or None when the call failed or the reply carried no usable
    total. None and 0 are different answers: an empty library is 0, a
    database hiccup is None, and the caller must not show the second as the
    first.
    </returns>
    """
    params = {"limits": {"start": 0, "end": 1}}
    if extra_params:
        params.update(extra_params)
    resp = _jsonrpc(method, params)
    # `or {}` at each level: a JSON-RPC error reply carries "result": null,
    # and .get() on None would raise.
    result = (resp or {}).get("result")
    if not isinstance(result, dict):
        return None
    limits = result.get("limits") or {}
    try:
        return int(limits["total"])
    except (KeyError, TypeError, ValueError):
        return None


def _parse_duration_to_seconds(text):
    """
    <summary>
    Parse Kodi's ListItem.Duration string into total seconds.
    Common formats: 'H:MM:SS', 'MM:SS', plain minutes ('123').
    </summary>
    <remarks>
    Kodi formats durations >= 1 hour with three parts, so a 2-part value is
    always 'MM:SS' (sub-hour items), never 'H:MM'.
    </remarks>
    """
    if not text:
        return 0
    text = text.strip()
    try:
        if ":" in text:
            parts = [int(p) for p in text.split(":")]
            if len(parts) == 3:
                h, m, s = parts
                return h * 3600 + m * 60 + s
            if len(parts) == 2:
                m, s = parts
                return m * 60 + s
            return 0
        return int(text) * 60  # bare number = minutes
    except (ValueError, TypeError):
        return 0


def _num_text(value):
    """
    <summary>
    A season or episode number from a JSON-RPC row as the text a list item holds.
    </summary>
    <param name="value">The number Kodi returned, or None when the row has none.</param>
    <returns>'0' for season 0, '' when there is none.</returns>
    <remarks>
    _list_item_clean reads every field as text, so a row's number has to be made
    text before it. Reading it through "or" turned the number 0 into '' and a
    Specials episode lost its season (c26ab7c fixed the API side; this is the
    same rule for the service's own rows). The same helper lives in lists_api.py,
    which cannot import this module.
    </remarks>
    """
    return "" if value is None else str(value)


# ---------------------------------------------------------------------------


# COMING-UP-LINES: the Coming up list is drawn as 40 pixel lines, two per row
# of the old 80 pixel list, so the cut rules that hide whole rows still apply.
COMING_UP_SLOTS = 50  # Engage.Next.1.* to .50.*, what Engage publishes (COMING-UP-SCROLL)
COMING_UP_LINES = 22  # ComingUp.1.* to .22.*, the lines Home.xml draws
# COMING-UP-SCROLL, 22/10/2026: the controls the scroll watches (Home.xml). Each
# line L has a tall button 9340+L, a short one 9370+L and an invisible marker
# 9470+L that shows while the layout leaves that line room; 9395 and 9396 are
# the catches below the last line and above the first.
COMING_UP_TALL = 9340
COMING_UP_SHORT = 9370
COMING_UP_MARKER = 9470
COMING_UP_CATCH_DOWN = 9395
COMING_UP_CATCH_UP = 9396
COMING_UP_MENU = 9000


# COMING-UP-ESTIMATE, 22/10/2026: the day words Engage's when_label uses, so an
# estimated start reads exactly like a time Engage published.
COMING_UP_DAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday",
                       "Saturday", "Sunday")


def coming_up_when(start, now):
    """
    <summary>
    Say when a Coming up slot starts in Engage's words.
    </summary>
    <param name="start">The start as a datetime.datetime.</param>
    <param name="now">The current time; only its date matters.</param>
    <returns>"Yesterday HH:MM", "Tonight HH:MM", "Tomorrow HH:MM", "Weekday
    HH:MM" within the week, then "Weekday dd/mm/yyyy HH:MM".</returns>
    <remarks>
    A copy of when_label in Engage's scheduler.py, which is where the words are
    decided; keep the two the same, or an estimated time would group under a
    different day heading from a published one.
    </remarks>
    """
    time_text = "{:02d}:{:02d}".format(start.hour, start.minute)
    days_ahead = (start.date() - now.date()).days
    if days_ahead < 0:
        return "Yesterday " + time_text
    if days_ahead == 0:
        return "Tonight " + time_text
    if days_ahead == 1:
        return "Tomorrow " + time_text
    weekday = COMING_UP_DAY_NAMES[start.weekday()]
    if days_ahead < 7:
        return "{} {}".format(weekday, time_text)
    return "{} {:02d}/{:02d}/{:04d} {}".format(weekday, start.day, start.month,
                                              start.year, time_text)


def estimate_coming_up(slots, now, playing_ends=None):
    """
    <summary>
    Work out when each Coming up slot will really start, when the ones before it
    run on past its set time and it waits its turn in Engage's queue.
    </summary>
    <param name="slots">(label, when, due, runtime) tuples in Engage's order: when
    is Engage.Next.N.When, due its Engage.Next.N.Due ("2026-10-22T18:05") and
    runtime its Engage.Next.N.Runtime in whole seconds, either of the last two
    possibly empty.</param>
    <param name="now">The current time as a datetime.datetime.</param>
    <param name="playing_ends">When whatever is playing now will end, or None when
    nothing is playing or its end cannot be known.</param>
    <returns>(label, when) pairs, when replaced by the estimated start wherever
    that is later than the set time.</returns>
    <remarks>
    Asked for on 22/10/2026: slots set five minutes apart only to order them,
    18:00 then 18:05, queue behind each other, so the second really starts when
    the first ends. Each slot starts at its set time or when the one before it
    ends, whichever is later; the one before ends its start plus its runtime. The
    chain begins at playing_ends. A start is rounded up to the whole minute, since
    nothing starts before the one ahead of it has finished. Where a runtime is
    unknown, the slots after it are held to no earlier than that slot's start,
    which is certain, rather than a guessed end; so the list never runs out of
    order. A slot with no due time (an Engage older than 1.11.7) keeps its words
    and breaks the chain.
    </remarks>
    """
    cursor = playing_ends
    result = []
    for label, when, due, runtime in slots:
        try:
            due_at = datetime.datetime.strptime((due or "").strip(), "%Y-%m-%dT%H:%M")
        except ValueError:
            result.append((label, when))
            cursor = None
            continue
        start = due_at
        if cursor is not None and cursor > due_at:
            start = cursor
            if start.second or start.microsecond:
                start = start.replace(second=0, microsecond=0) + datetime.timedelta(minutes=1)
        result.append((label, when if start == due_at else coming_up_when(start, now)))
        try:
            seconds = int(runtime or 0)
        except ValueError:
            seconds = 0
        cursor = start + datetime.timedelta(seconds=seconds) if seconds > 0 else start
    return result


def coming_up_run_ends(slots, now, playing_ends=None):
    """
    <summary>
    Find where each run of back to back Coming up slots ends.
    </summary>
    <param name="slots">(label, when, due, runtime, ends_at) tuples in Engage's
    order: due is Engage.Next.N.Due, runtime its .Runtime in whole seconds and
    ends_at its .EndsAt ("1" when the slot has its Ends At switch on), any of
    them possibly empty.</param>
    <param name="now">The current time as a datetime.datetime; unused, kept so
    the call reads like estimate_coming_up's.</param>
    <param name="playing_ends">When whatever is playing now will end, or None.</param>
    <returns>{index: end} for each slot that ends a run and has its switch on,
    end being a datetime.datetime.</returns>
    <remarks>
    COMING-UP-ENDS, 22/10/2026. A run is slots each of which would start while
    the one before it is still playing, so queues behind it; whatever is playing
    now counts as the start of the first run. Start times follow the same rules as
    estimate_coming_up. A run whose last slot has an unknown running time has an
    unknown end and gets no line, and the next slot then starts a run of its own,
    since whether it would queue cannot be known. A slot with no due time breaks
    the chain the same way. Only the run's last slot's switch counts, as asked
    for on 22/10/2026.
    </remarks>
    """
    result = {}
    cursor = playing_ends
    cursor_known = playing_ends is not None
    last = None

    def close(run_last):
        """<summary>Record a finished run's end when known and wanted.</summary>"""
        if run_last is not None and run_last[1] is not None and run_last[2]:
            result[run_last[0]] = run_last[1]

    for index, (_label, _when, due, runtime, ends_at) in enumerate(slots):
        try:
            due_at = datetime.datetime.strptime((due or "").strip(), "%Y-%m-%dT%H:%M")
        except ValueError:
            close(last)
            last, cursor, cursor_known = None, None, False
            continue
        joins = cursor_known and cursor is not None and cursor > due_at
        if not joins:
            close(last)
        start = due_at
        if cursor is not None and cursor > due_at:
            start = cursor
            if start.second or start.microsecond:
                start = start.replace(second=0, microsecond=0) + datetime.timedelta(minutes=1)
        try:
            seconds = int(runtime or 0)
        except ValueError:
            seconds = 0
        end = start + datetime.timedelta(seconds=seconds) if seconds > 0 else None
        last = (index, end, (ends_at or "").strip() == "1")
        cursor, cursor_known = (end, True) if end is not None else (start, False)
    close(last)
    return result


def coming_up_window(lines, offset):
    """
    <summary>
    The COMING_UP_LINES lines of the Coming up list that show from a scroll offset.
    </summary>
    <param name="lines">Every line, as coming_up_lines(..., every=True) gives them.</param>
    <param name="offset">How many lines are scrolled past; made even and kept within
    the list, so a two line row is never split.</param>
    <returns>(window, offset): exactly COMING_UP_LINES line dicts, padded with empty
    ones, and the offset actually used.</returns>
    <remarks>
    COMING-UP-SCROLL, 22/10/2026. The first line shown keeps no day rule: it is the
    top of the list, whatever it was in the whole.
    </remarks>
    """
    last = max(0, len(lines) - 2)
    offset = max(0, min(int(offset) - int(offset) % 2, last - last % 2))
    window = [dict(line) for line in lines[offset:offset + COMING_UP_LINES]]
    if window:
        window[0]["sep"] = ""
    while len(window) < COMING_UP_LINES:
        window.append({"kind": "", "label": "", "when": "", "sep": ""})
    return window, offset


def coming_up_next_line(lines, offset):
    """
    <summary>
    Which line of the Coming up list shows the slot that plays next, for
    Engage's countdown.
    </summary>
    <param name="lines">Every line, as coming_up_lines(..., every=True) gives them.</param>
    <param name="offset">The scroll offset coming_up_window used.</param>
    <returns>The line number as a string, "1" to str(COMING_UP_LINES), or "" when
    the list is empty or scrolled past it.</returns>
    <remarks>
    COMING-UP-COUNTDOWN, 12/11/2026. The next slot is always the first entry, so
    it is the first item or slot line: line 1 for a day with one slot, line 2
    under its day heading for a day with several. Home.xml draws the bar and the
    minutes from Engage.Next.Countdown on that line only.
    </remarks>
    """
    for index, line in enumerate(lines):
        if line["kind"] in ("item", "slot"):
            number = index - offset + 1
            return str(number) if 1 <= number <= COMING_UP_LINES else ""
    return ""


def coming_up_ranks(window):
    """
    <summary>
    Which slot of the shown Coming up list each line belongs to, counting from the top.
    </summary>
    <param name="window">The shown lines, as coming_up_window gives them.</param>
    <returns>One string per line: "1" for the first slot's lines, "2" for the second's and
    so on, "" for a line before any slot that is not a heading.</returns>
    <remarks>
    DECLUTTER-COUNT, 18/11/2026. Home.xml fades every line whose rank is past the
    Coming Up While Decluttered count, so whole slots go together: an item and its
    item2 line share a rank, a heading takes the rank of the slot under it, and an
    Ends At line or a pad takes the rank of the slot before it.
    </remarks>
    """
    ranks = []
    seen = 0
    for line in window:
        kind = line["kind"]
        if kind in ("item", "slot"):
            seen += 1
            ranks.append(str(seen))
        elif kind == "heading":
            ranks.append(str(seen + 1))
        else:
            ranks.append(str(seen) if seen else "")
    return ranks


def coming_up_stops(lines, room):
    """
    <summary>
    The scroll offsets the Coming up list may stop at.
    </summary>
    <param name="lines">Every line, as coming_up_lines(..., every=True) gives them.</param>
    <param name="room">How many lines the layout shows.</param>
    <returns>Ascending line offsets, 0 first: the first line of every day, and, for
    a day too long to show whole, each row inside it as well.</returns>
    <remarks>
    COMING-UP-SCROLL, 22/10/2026. Scrolling a day at a time keeps its heading (or
    its one slot) on the top line, so a slot is never shown without its day; asked
    for after the first try, which went a row at a time and could leave "Late Film"
    at the top with no day above it. A day longer than the room still has to be
    walked through, so its rows are stops too. Every day starts on an even offset,
    so whole rows are kept.
    </remarks>
    """
    starts = [i for i, line in enumerate(lines) if line["kind"] in ("heading", "item")]
    stops = set(starts) | {0}
    ends = starts[1:] + [len(lines)]
    for start, end in zip(starts, ends):
        if end - start > room:
            stops.update(range(start, end, 2))
    return sorted(stops)


def coming_up_lines(slots, every=False):
    """
    <summary>
    Lay Engage's upcoming slots out as the lines of the Coming up list.
    </summary>
    <param name="slots">(label, when) pairs in Engage's order, where `when` is
    Engage.Next.N.When: "Tonight 19:00", "Tomorrow 20:00", "Wednesday 19:30"
    or "Wednesday 21/10/2026 19:30". COMING-UP-ENDS, 22/10/2026: an entry may
    instead be (label, time, "ends"), an Ends At line, which joins the day of
    the slot before it whatever its time and is drawn as an "ends" line.</param>
    <returns>COMING_UP_LINES dicts of kind, label, when and sep, one per line,
    empty strings where a line has nothing.</returns>
    <remarks>
    Asked for on 20/10/2026. A day with one slot keeps the original two line
    row: kind "item" with the label and the whole `when`, then an "item2"
    line the item draws over. A day with several slots gets a "heading" line
    holding the day, then one "slot" line each with the label and only the
    time. Everything before the last space of `when` is the day, the last
    word the time, as the old day separators read it. A group of
    odd length is followed by a "pad" line, so every day starts on an odd
    line: the first half of an old row. That keeps a two line item inside
    one row and a heading in the same row as its first slot, so a row the
    layout cuts takes whole items with it and never leaves a heading alone.
    sep is "day" on the first line of every day but the first. With every set
    (COMING-UP-SCROLL), the whole list comes back, uncut and unpadded, for
    coming_up_window to show a part of.
    </remarks>
    """
    groups = []
    for entry in slots:
        if len(entry) > 2 and entry[2] == "ends":
            if groups:
                groups[-1][1].append((entry[0], entry[1], entry[1], "ends"))
            continue
        label, when = entry[0], (entry[1] or "").strip()
        day, _, time = when.rpartition(" ")
        if not day:
            day, time = when, ""
        if groups and groups[-1][0] == day:
            groups[-1][1].append((label, when, time, "slot"))
        else:
            groups.append((day, [(label, when, time, "slot")]))
    lines = []
    for day, members in groups:
        sep = "day" if lines else ""
        if sum(1 for member in members if member[3] == "slot") == 1:
            label, when, _, _ = members[0]
            lines.append({"kind": "item", "label": label, "when": when, "sep": sep})
            lines.append({"kind": "item2", "label": "", "when": "", "sep": ""})
            members = members[1:]
        else:
            lines.append({"kind": "heading", "label": day, "when": "", "sep": sep})
        for label, _, time, kind in members:
            lines.append({"kind": kind, "label": label, "when": time, "sep": ""})
        if len(lines) % 2:
            lines.append({"kind": "pad", "label": "", "when": "", "sep": ""})
    if every:
        return lines
    lines = lines[:COMING_UP_LINES]
    while len(lines) < COMING_UP_LINES:
        lines.append({"kind": "", "label": "", "when": "", "sep": ""})
    return lines


# ---- NEXT-CARD, item 17 phase E1 (08/11/2026) ------------------------------
# <summary>
# The pure parts of the next episode card: when it goes up, and which
# episode it offers. Kept outside the helper so the tests can drive them
# without a player.
# </summary>

NEXT_CARD_WINDOW_SECS = 300.0   # a chapter this close to the end can be the credits
NEXT_CARD_WINDOW_SHARE = 0.10   # but never more than this share of the runtime
NEXT_CARD_FALLBACK_SECS = 60    # Skin.String(next_card_secs) when it is empty
NEXT_CARD_MIN_SHARE = 0.92      # never earlier: Kodi counts a video watched from 92% (ignorepercentatend 8)
NEXT_CARD_FALLBACK_CHOICES = (30, 60, 90, 120)


def parse_chapter_starts(text, total):
    """
    <summary>
    Turn Kodi's Player.Chapters label into chapter start times in seconds.
    </summary>
    <param name="text">Player.Chapters: start positions as percentages of
    the runtime, separated by commas, for example "0.00000,93.25053".</param>
    <param name="total">The runtime in seconds.</param>
    <returns>The distinct start times above zero, in order. Empty when there
    are no chapters, the runtime is unknown or the label cannot be read.</returns>
    <remarks>
    Seen live on a Jellyfin episode (08/11/2026): three chapters reported as
    four positions, one of them twice, so repeats are dropped. The first
    chapter starts at zero and can never be the credits, so it is dropped
    too. A part that is not a number spoils the whole label rather than
    leaving a shifted list behind.
    </remarks>
    """
    if not text or not total or total <= 0:
        return []
    starts = set()
    for part in text.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            pct = float(part)
        except ValueError:
            return []
        if 0.0 < pct < 100.0:
            starts.add(round(total * pct / 100.0, 3))
    return sorted(starts)


def next_card_at(total, chapter_starts, fallback_secs):
    """
    <summary>
    The playing time in seconds at which the next episode card goes up.
    </summary>
    <param name="total">The runtime in seconds.</param>
    <param name="chapter_starts">Chapter start times in seconds, from parse_chapter_starts.</param>
    <param name="fallback_secs">How long before the end the card goes up when no chapter decides it.</param>
    <returns>The time, or None when the runtime is unknown or too short to hold a card.</returns>
    <remarks>
    The earlier of two points: the first chapter that starts inside the
    closing window, which on a file with real chapters is usually the
    credits, and fallback_secs before the end. The window is
    NEXT_CARD_WINDOW_SECS, cut to NEXT_CARD_WINDOW_SHARE of the runtime so
    the last act of a short episode is not taken for its credits. Taking
    the earlier point means a chapter only ever brings the card forward,
    and a file whose only late chapter is a short sting after the credits
    still gets the card at the fallback time.

    Either way the card never goes up before NEXT_CARD_MIN_SHARE of the
    runtime, Kodi's default watched point: Play Now stops this episode, and
    stopped any earlier it would keep a resume point and stay unwatched, so
    Next Up would offer it again. On an 11 minute cartoon a 2 minute fallback
    is cut to about 53 seconds. A box with ignorepercentatend changed in
    advancedsettings.xml is not followed.
    </remarks>
    """
    if not total or total <= 0 or total <= fallback_secs * 2:
        return None
    window = min(NEXT_CARD_WINDOW_SECS, total * NEXT_CARD_WINDOW_SHARE)
    at = total - fallback_secs
    for start in chapter_starts:
        if total - start <= window:
            at = min(at, start)
            break
    return max(at, total * NEXT_CARD_MIN_SHARE)


def pick_next_episode(episodes, season, episode, rule):
    """
    <summary>
    Choose the episode the card offers after the one playing.
    </summary>
    <param name="episodes">Episode records of the show, each with season,
    episode and playcount, in any order.</param>
    <param name="season">Season of the episode playing.</param>
    <param name="episode">Number of the episode playing.</param>
    <param name="rule">"unwatched" for the first unwatched episode after
    this one, the Next Up rule; anything else for simply the next one.</param>
    <returns>The record, or None when there is nothing after this one.</returns>
    <remarks>
    Only regular episodes count, as on the Next Up row, so specials
    (season 0) are never offered and a special playing gets no card. "After"
    is by season, then episode number, so a double numbered pair or a gap
    in the numbering still finds the next one along.
    </remarks>
    """
    if season <= 0:
        return None
    best = None
    for ep in episodes:
        try:
            key = (int(ep.get("season") or 0), int(ep.get("episode") or 0))
        except (TypeError, ValueError):
            continue
        if key[0] <= 0 or key <= (season, episode):
            continue
        if rule == "unwatched" and int(ep.get("playcount") or 0) > 0:
            continue
        if best is None or key < best[0]:
            best = (key, ep)
    return best[1] if best else None



# ---- NEXT-CARD-SHOW, item 17 phase E2 (08/11/2026) -------------------------
# <summary>
# The per show choice for the next episode card: which keys a show is kept
# under, reading and changing shows.json without disturbing anything else
# in it, and how a choice bends the global rule.
# shows.json is laid out per show so phase F can keep its skip choice beside
# this one; SKIP-PILL-SHOW (phase F2, 11/11/2026) does, in the skip_pill field.
# </summary>

SHOW_CARD_CHOICES = ("unwatched", "inorder", "off")
SHOW_SKIP_CHOICES = ("intros", "credits", "off")
SHOW_KEY_SOURCES = ("tvdb", "tmdb", "imdb")


def show_keys(uniqueid, title, year):
    """
    <summary>
    Every key a show's choices may be kept under in shows.json, best first.
    </summary>
    <param name="uniqueid">The show's uniqueid map from the library.</param>
    <param name="title">The show's title.</param>
    <param name="year">The show's year, 0 when unknown.</param>
    <returns>A list such as ["tvdb:411959", "imdb:tt13016388",
    "title:3 body problem|2024"]; empty with no id and no title.</returns>
    <remarks>
    Not the library id: Jellyfin for Kodi drops and re-adds a Kodi row when
    an item is replaced and hands its number to the next one added (see
    LISTS-ID-CHECK), so a choice kept under it could land on another show.
    A choice is written under the first key and found under any of them,
    so a show that gains a TVDB id on a later scrape keeps the choice it
    was given under its TMDb id. An id of all noughts, which some old
    scrapes record, is no id: every such show would share it. Two shows
    with one title and year and no ids share the last key; that is the
    fallback's known limit.
    </remarks>
    """
    ids = uniqueid if isinstance(uniqueid, dict) else {}
    keys = []
    for source in SHOW_KEY_SOURCES:
        value = str(ids.get(source) or "").strip()
        if value and value.strip("0"):
            keys.append("%s:%s" % (source, value))
    title = (title or "").strip().lower()
    if title:
        try:
            year = int(year or 0)
        except (TypeError, ValueError):
            year = 0
        keys.append("title:%s|%d" % (title, year))
    return keys


def show_key(uniqueid, title, year):
    """
    <summary>The key a show's choice is written under: the first of show_keys.</summary>
    <param name="uniqueid">The show's uniqueid map from the library.</param>
    <param name="title">The show's title.</param>
    <param name="year">The show's year.</param>
    <returns>The key, or None with no id and no title.</returns>
    """
    keys = show_keys(uniqueid, title, year)
    return keys[0] if keys else None


def parse_show_doc(text):
    """
    <summary>
    Read the text of shows.json as a whole document, untouched.
    </summary>
    <param name="text">The file's text, a byte order mark allowed.</param>
    <returns>The parsed object, every key and record as it was written.</returns>
    <exception cref="ValueError">The text is not a JSON object with a shows object.</exception>
    <remarks>
    Nothing is dropped here. A save changes only the one show's choice and
    writes the rest back as it came, so a later phase's fields, a top level
    key this version does not know and a record it cannot read all survive.
    </remarks>
    """
    data = json.loads(text.lstrip("\ufeff"))
    if not isinstance(data, dict) or not isinstance(data.get("shows"), dict):
        raise ValueError("shows.json has no shows object")
    return data


def show_choice(doc, keys, field="next_card", allowed=SHOW_CARD_CHOICES):
    """
    <summary>A show's choice for one feature, found under any of its keys.</summary>
    <param name="doc">The shows.json document.</param>
    <param name="keys">The show's keys, best first, from show_keys.</param>
    <param name="field">The record's field: "next_card" (E2) or "skip_pill" (F2).</param>
    <param name="allowed">The values that field may hold; anything else reads as none.</param>
    <returns>One of allowed, or None when the show has none.</returns>
    """
    shows = (doc or {}).get("shows") or {}
    for key in keys:
        rec = shows.get(key)
        if isinstance(rec, dict) and rec.get(field) in allowed:
            return rec[field]
    return None


def set_show_choice(doc, keys, title, choice, field="next_card", allowed=SHOW_CARD_CHOICES):
    """
    <summary>
    Keep one show's choice for one feature in the document, or drop it for the default.
    </summary>
    <param name="doc">The shows.json document, changed in place.</param>
    <param name="keys">The show's keys, best first; the choice goes under the first.</param>
    <param name="title">The show's title, kept so the file can be read by eye.</param>
    <param name="choice">One of allowed, or None for the default.</param>
    <param name="field">The record's field: "next_card" (E2) or "skip_pill" (F2).</param>
    <param name="allowed">The values that field may hold.</param>
    <remarks>
    A choice found under one of the show's other keys moves to the first,
    so a show never holds two. A record of this show left with nothing but
    its title is dropped; every other record, readable or not, and every
    other field, the other feature's choice among them, are left exactly
    as they were.
    </remarks>
    """
    shows = doc.setdefault("shows", {})
    for key in keys:
        rec = shows.get(key)
        if isinstance(rec, dict) and field in rec:
            rec = dict(rec)
            rec.pop(field)
            if set(rec) - {"title"}:
                shows[key] = rec
            else:
                del shows[key]
    if choice not in allowed:
        return
    rec = shows.get(keys[0])
    rec = dict(rec) if isinstance(rec, dict) else {}
    rec[field] = choice
    rec["title"] = title
    shows[keys[0]] = rec


def show_card_rule(global_rule, choice):
    """
    <summary>
    The rule the card follows for one show.
    </summary>
    <param name="global_rule">Skin.String(next_card): "", "unwatched" or "inorder".</param>
    <param name="choice">The show's stored choice, or None.</param>
    <returns>"unwatched", "inorder", or "" for no card.</returns>
    <remarks>
    The switch on the Playback page wins: with it off there is no card for
    any show, whatever the show says, so turning it off still turns the
    whole feature off.
    </remarks>
    """
    if not global_rule:
        return ""
    if choice == "off":
        return ""
    if choice in ("unwatched", "inorder"):
        return choice
    return global_rule


def show_skip_rule(global_on, global_credits, card_rule, choice):
    """
    <summary>
    SKIP-PILL-SHOW, item 16 phase F2 (11/11/2026): what the skip pill offers for one show.
    </summary>
    <param name="global_on">Skin.HasSetting(skip_pill), the Playback page's switch.</param>
    <param name="global_credits">Skin.HasSetting(skip_pill_outro), Skip Credits Too.</param>
    <param name="card_rule">The next card's rule for this show, from show_card_rule; "" for no card.</param>
    <param name="choice">The show's stored skip choice: "intros", "credits", "off", or None.</param>
    <returns>(pill, credits): whether the pill shows at all, and whether it offers the credits.</returns>
    <remarks>
    The switch on the Playback page wins, as the card's does: with it off
    there is no pill for any show. With Credits on a show offers the credits
    even with Skip Credits Too off, the show's choice being the more
    specific one (agreed 11/11/2026). Credits are never offered while this
    show gets the next episode card, which already covers them; a show set
    to No Card therefore can have them with the card on elsewhere.
    </remarks>
    """
    if not global_on or choice == "off":
        return False, False
    if choice == "credits":
        credits = True
    elif choice == "intros":
        credits = False
    else:
        credits = bool(global_credits)
    return True, credits and not card_rule


# ---- HIDE-CONTINUE, item 39 phase I (13/11/2026) ---------------------------
# <summary>
# Titles hidden from the Continue Watching pop-up until they are played
# again. The Continue rows are live smart playlist containers, which cannot
# drop one row, so the helper writes its own copy of each playlist with a
# rule per hidden file and Home reads that copy while the switch is on.
# Next Up rows are the service's own slots, so a hidden show is skipped
# there by its shows.json style keys. Nothing here writes to the library.
# </summary>

HIDDEN_KINDS = {"movie": "movies", "episode": "episodes"}


def parse_hidden_doc(text):
    """
    <summary>Read the text of continue_hidden.json.</summary>
    <param name="text">The file's text, a byte order mark allowed.</param>
    <returns>The document with a files object and a shows object.</returns>
    <exception cref="ValueError">The text is not a JSON object, or either member is not an object.</exception>
    <remarks>
    A missing member is added empty, so a file written by hand with only
    one of them still reads. Records are kept as written: a save changes
    only what it was asked to.
    </remarks>
    """
    data = json.loads(text.lstrip("\ufeff"))
    if not isinstance(data, dict):
        raise ValueError("continue_hidden.json is not an object")
    for member in ("files", "shows"):
        data.setdefault(member, {})
        if not isinstance(data[member], dict):
            raise ValueError("continue_hidden.json %s is not an object" % member)
    return data


def file_rule(path, negate=False):
    """
    <summary>
    A JSON smart playlist rule matching exactly one file, or every file but it.
    </summary>
    <param name="path">The file as VideoLibrary.Get*Details gives it.</param>
    <param name="negate">True for the rule that refuses the file instead.</param>
    <returns>A rule object, or None for an empty path.</returns>
    <remarks>
    HIDE-URL (review of 13/11/2026). Kodi keeps a library file as a folder
    and a name. For an ordinary file the name is the last part of the path;
    for a plugin item such as Jellyfin for Kodi's the name is the whole URL.
    Which one a library holds cannot be told from the path alone, so the
    rule accepts either the whole path as the name, or the folder and the
    last part together. Never the last part alone: two episodes called
    S01E02.mkv in different folders would both match. The pairing needs
    nested rules, which a playlist file cannot hold and a videodb URL's
    JSON playlist can (checked on Kodi 21.3).
    </remarks>
    """
    path = (path or "").strip()
    if not path:
        return None
    op = "isnot" if negate else "is"
    whole = {"field": "filename", "operator": op, "value": [path]}
    cut_at = max(path.rfind("/"), path.rfind("\\")) + 1
    if path.startswith("plugin://") or not 0 < cut_at < len(path):
        return whole
    pair = [{"field": "path", "operator": op, "value": [path[:cut_at]]},
            {"field": "filename", "operator": op, "value": [path[cut_at:]]}]
    if negate:
        return {"and": [whole, {"or": pair}]}
    return {"or": [whole, {"and": pair}]}


VIDEODB_BASES = {"movies": "videodb://movies/titles/",
                 "episodes": "videodb://tvshows/titles/-1/-1/-1/",
                 "tvshows": "videodb://tvshows/titles/"}


def videodb_url(kind, rules, method, direction, limit=12):
    """
    <summary>A library path that lists one kind through a JSON smart playlist.</summary>
    <param name="kind">"movies", "episodes" or "tvshows".</param>
    <param name="rules">The playlist's rules object, such as {"and": [...]}.</param>
    <param name="method">Kodi's order field, such as "lastplayed" or "tvshow".</param>
    <param name="direction">"ascending" or "descending".</param>
    <param name="limit">Most rows to return.</param>
    <returns>The videodb:// path with the playlist in its xsp option.</returns>
    <remarks>
    LIBRARY-ROWS-SORT (13/11/2026, seen on Kodi 21.3): Kodi takes only the
    rules from a path's playlist; its order and limit are not applied, and
    a limit there only brought a More entry. So the order stays in the
    playlist for whoever reads it, the limit is left out, and every row
    that reads such a path sorts and caps itself on its content tag, with
    browse="never". The limit parameter is kept for the callers' sake.
    A container reloads when its path changes and only then, so the same
    rules give the same path and leave the row alone, and any change gives
    a new one. Nothing is written to disk.
    </remarks>
    """
    doc = {"type": kind, "rules": rules,
           "order": {"method": method, "direction": direction}}
    return VIDEODB_BASES[kind] + "?xsp=" + urllib.parse.quote(
        json.dumps(doc, separators=(",", ":"), sort_keys=True), safe="")


def hidden_files_of(doc, dbtype):
    """
    <summary>The hidden files of one kind, in the order they were hidden.</summary>
    <param name="doc">The continue_hidden.json document.</param>
    <param name="dbtype">"movie" or "episode".</param>
    <returns>A list of paths.</returns>
    """
    rows = []
    for path, rec in (doc.get("files") or {}).items():
        if isinstance(rec, dict) and rec.get("type") == dbtype:
            rows.append((rec.get("at") or 0, path))
    return [path for _at, path in sorted(rows)]


def hidden_url(dbtype, files):
    """
    <summary>
    The Continue Watching row of one kind, leaving out the given files.
    </summary>
    <param name="dbtype">"movie" or "episode".</param>
    <param name="files">The hidden files of that kind.</param>
    <returns>The videodb path, or "" when nothing is hidden.</returns>
    <remarks>
    The same rule, order and limit as the skin's continue_movies.xsp and
    continue_episodes.xsp, plus one refusal per hidden file. The limit
    applies after the rules, so hiding a title lets the thirteenth one up.
    Kept in step with those files by tests/test_hide_continue.py.
    </remarks>
    """
    refusals = [r for r in (file_rule(f, negate=True) for f in files) if r]
    if not refusals:
        return ""
    rules = {"and": [{"field": "inprogress", "operator": "true", "value": []}] + refusals}
    return videodb_url(HIDDEN_KINDS[dbtype], rules, "lastplayed", "descending")


def nextup_url(files):
    """
    <summary>The Next Up row: exactly the given episodes.</summary>
    <param name="files">Each episode's file, as VideoLibrary.GetEpisodes gives it.</param>
    <returns>The videodb path, or "" for no episodes.</returns>
    <remarks>
    NEXTUP-LIBRARY. A smart playlist cannot keep the helper's order, newest
    played show first, so it asks Kodi for shows A to Z, which at least
    never moves while nothing changes.
    </remarks>
    """
    wanted = [r for r in (file_rule(f) for f in files) if r]
    if not wanted:
        return ""
    return videodb_url("episodes", {"or": wanted}, "tvshow", "ascending")


def watchlist_url(kind, tag):
    """
    <summary>A Watchlist row: every film or show carrying one tag.</summary>
    <param name="kind">"movies" or "tvshows".</param>
    <param name="tag">The tag name as the viewer typed it.</param>
    <returns>The videodb path.</returns>
    <remarks>
    WATCHLIST, item 22. Newest added first, twelve rows like the other
    rows of the pop up.
    </remarks>
    """
    rules = {"and": [{"field": "tag", "operator": "is", "value": [tag]}]}
    return videodb_url(kind, rules, "dateadded", "descending")


# ---- DUP-ROW, 29/12/2026: duplicated films and episodes ------------------
# <summary>
# The pure half of the Duplicate Films and Duplicate Episodes Home rows:
# which library entries are the same title held more than once.
# </summary>
# <remarks>
# No Kodi calls here, so the rules can be tested on plain rows. The
# helper's _dups_* methods fetch the rows and publish the result.
# </remarks>
DUP_ID_KINDS = ("imdb", "tmdb")   # the scraper ids two copies are matched on
# <summary>The "user:password@" straight after an address's "://", which
# dup_where takes out before a path is shown.</summary>
# <remarks>Up to the last "@" before the next "/", so a password with
# an "@" in it goes whole. Not anchored: a film in parts is one
# "stack://" path holding an address per part, each with its own.</remarks>
_DUP_CREDENTIALS = re.compile(r"(://)[^/]*@")
# <summary>The same inside a percent encoded address, as Kodi writes the
# archive a file sits in ("zip://smb%3a%2f%2fuser%3apw%40host%2f...").</summary>
_DUP_CREDENTIALS_ENCODED = re.compile(r"(%3a%2f%2f)(?:(?!%2f).)*%40", re.IGNORECASE)


def dup_movie_ids(row):
    """
    <summary>The scraper ids one film row carries.</summary>
    <param name="row">A VideoLibrary.GetMovies row with uniqueid and imdbnumber.</param>
    <returns>A dict of the DUP_ID_KINDS the row has, each a non empty string.</returns>
    <remarks>imdbnumber counts as an IMDb id only when it starts with "tt";
    Kodi puts whichever id is the default there, so anything else is not
    trusted to be one kind or the other.</remarks>
    """
    unique = row.get("uniqueid")
    unique = unique if isinstance(unique, dict) else {}
    ids = {}
    for kind in DUP_ID_KINDS:
        value = str(unique.get(kind) or "").strip().lower()
        if value:
            ids[kind] = value
    number = str(row.get("imdbnumber") or "").strip().lower()
    if "imdb" not in ids and number.startswith("tt"):
        ids["imdb"] = number
    return ids


def dup_movie_groups(rows):
    """
    <summary>The films that are in the library more than once.</summary>
    <param name="rows">VideoLibrary.GetMovies rows: movieid, title, year, uniqueid, imdbnumber, file.</param>
    <returns>A list of groups, each a list of two or more rows that are the
    same film; most copies first, then by title, then by year.</returns>
    <remarks>
    Two rows are the same film when they share an IMDb or a TMDb id.
    Failing that, they are the same film when the title (case and spacing
    aside) and the year are the same, unless both carry the same kind of
    id and it differs: that is two films sharing a name, not two copies.
    A row with no title only ever matches by id. DUP-ROW-2: a copy whose
    name fits two films that are not each other (it has no id, or not
    the kind they differ on) is left out of name matching, as asked on
    29/12/2026, rather than joining the two into one group; copies with
    exactly the same ids as each other still match by name.
    </remarks>
    """
    rows = [r for r in rows if isinstance(r, dict)]
    parent = list(range(len(rows)))

    def find(i):
        """<summary>The group a row belongs to, shortening the chain as it goes.</summary>
        <param name="i">The row's index.</param>
        <returns>The index that stands for its group.</returns>"""
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    ids = [dup_movie_ids(r) for r in rows]
    by_id, by_name = {}, {}
    for i, row in enumerate(rows):
        for kind, value in ids[i].items():
            first = by_id.setdefault((kind, value), i)
            parent[find(i)] = find(first)
        title = " ".join(str(row.get("title") or "").split()).casefold()
        if title:
            by_name.setdefault((title, row.get("year") or 0), []).append(i)
    def clash(x, y):
        """<summary>True when two id sets carry the same kind of id with different values.</summary>
        <param name="x">One row's ids.</param>
        <param name="y">Another row's ids.</param>
        <returns>True for two different films.</returns>"""
        return any(k in x and k in y and x[k] != y[k] for k in DUP_ID_KINDS)

    for same in by_name.values():
        if len(same) < 2:
            continue
        sigs = {i: tuple(sorted(ids[i].items())) for i in same}
        distinct = [dict(sig) for sig in set(sigs.values())]
        unsure = set()
        for sig in set(sigs.values()):
            fits = [d for d in distinct if not clash(dict(sig), d)]
            if any(clash(x, y) for n, x in enumerate(fits) for y in fits[n + 1:]):
                unsure.add(sig)
        for n, a in enumerate(same):
            for b in same[n + 1:]:
                if find(a) == find(b) or clash(ids[a], ids[b]):
                    continue
                if sigs[a] != sigs[b] and (sigs[a] in unsure or sigs[b] in unsure):
                    continue
                parent[find(a)] = find(b)
    groups = {}
    for i, row in enumerate(rows):
        groups.setdefault(find(i), []).append(row)
    out = [g for g in groups.values() if len(g) > 1]
    out.sort(key=lambda g: (-len(g), str(g[0].get("title") or "").casefold(), g[0].get("year") or 0))
    return out


def dup_episode_groups(rows):
    """
    <summary>The episodes that are in the library more than once.</summary>
    <param name="rows">VideoLibrary.GetEpisodes rows: episodeid, tvshowid, season, episode, title, file. Any iterable.</param>
    <returns>A list of groups, each a list of two or more rows with the same
    show, season, episode number and title; most copies first, then by
    show id, season, episode and title.</returns>
    <remarks>Rows with no show or an episode number below 1 are left out:
    unnumbered episodes all read 0 or -1 and are not copies of each other.
    Specials (season 0) count like any other season. DUP-ROW-2: the
    title (case and spacing aside) has to match as well, because a
    library with wrongly numbered episodes holds dozens of different
    episodes under one number, and those are not copies.</remarks>
    """
    groups = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        try:
            key = (int(row.get("tvshowid") or 0), int(row.get("season") or 0), int(row.get("episode") or 0),
                   " ".join(str(row.get("title") or "").split()).casefold())
        except (TypeError, ValueError):
            continue
        if key[0] < 1 or key[1] < 0 or key[2] < 1:
            continue
        groups.setdefault(key, []).append(row)
    out = [(key, g) for key, g in groups.items() if len(g) > 1]
    out.sort(key=lambda kg: (-len(kg[1]), kg[0]))
    return [g for _key, g in out]


def dup_where(path):
    """
    <summary>A copy's path as it is shown in the Copies pop-up.</summary>
    <param name="path">The library's file path for the copy.</param>
    <returns>The path with any "user:password@" taken out of every network address in it; "" for nothing.</returns>
    """
    clean = _DUP_CREDENTIALS.sub(r"\1", str(path or "").strip())
    return _DUP_CREDENTIALS_ENCODED.sub(r"\1", clean)


def dup_facts(video, megabytes):
    """
    <summary>DUP-ROW-2: what tells two copies apart at a glance: picture size, codec, running time and file size.</summary>
    <param name="video">The copy's first video stream from the library's streamdetails (width, height, codec, duration in seconds), or None.</param>
    <param name="megabytes">The file's size in megabytes; 0 or None for unknown.</param>
    <returns>Text such as "1920×1080 · HEVC · 1h 58m · 4.2 GB", with whatever is unknown left out; "" for nothing known.</returns>
    <remarks>The running time is there because a library can hold two
    different films under one name; copies whose times are far apart
    are probably not copies.</remarks>
    """
    video = video if isinstance(video, dict) else {}
    bits = []
    try:
        width, height = int(video.get("width") or 0), int(video.get("height") or 0)
    except (TypeError, ValueError):
        width = height = 0
    if width > 0 and height > 0:
        bits.append("%d×%d" % (width, height))
    codec = str(video.get("codec") or "").strip()
    if codec:
        bits.append(codec.upper())
    try:
        minutes = int(float(video.get("duration") or 0) / 60.0 + 0.5)   # half a minute rounds up
    except (TypeError, ValueError):
        minutes = 0
    if minutes > 0:
        bits.append("%dh %02dm" % divmod(minutes, 60) if minutes >= 60 else "%dm" % minutes)
    size = _about_size(str(int(megabytes))) if megabytes and megabytes >= 1 else ""
    if size:
        bits.append(size)
    return " · ".join(bits)


def dup_line(path, facts=""):
    """
    <summary>One copy's line in the Copies pop-up: what it is, then the file's name, then where it is.</summary>
    <param name="path">The library's file path for the copy.</param>
    <param name="facts">DUP-ROW-2: text from dup_facts, shown first; "" for none.</param>
    <returns>"FACTS · NAME · FOLDER" with credentials taken out; the facts
    and the cleaned path when it has no folder or no name; "" for nothing.</returns>
    <remarks>A pop-up line is cut off at about 55 characters, so what
    tells copies apart leads and the folder, which is what is usually
    the same, trails. A film in parts ("stack://A , B") is shown by its
    first part. An add-on's address ("plugin://ID/...?filename=X&id=...")
    is shown as the decoded file name it carries, then "plugin://ID/",
    without its ids.</remarks>
    """
    clean = dup_where(path)
    if clean.startswith("stack://"):
        clean = clean[len("stack://"):].split(" , ")[0].strip()
    if clean.startswith("plugin://"):
        parts = urllib.parse.urlsplit(clean)
        name = (urllib.parse.parse_qs(parts.query).get("filename") or [""])[0].strip()
        if name:
            return " · ".join(b for b in (facts, name, "plugin://%s/" % parts.netloc) if b)
    cut = max(clean.rfind("/"), clean.rfind("\\")) + 1
    if not 0 < cut < len(clean):
        return " · ".join(b for b in (facts, clean) if b)
    return " · ".join(b for b in (facts, clean[cut:], clean[:cut]) if b)


# HOME-HERO, item 20: the library call that gives a list record its art.
HERO_DETAILS = {                  # dbtype: (method, id key, result key)
    "movie": ("VideoLibrary.GetMovieDetails", "movieid", "moviedetails"),
    "episode": ("VideoLibrary.GetEpisodeDetails", "episodeid", "episodedetails"),
    "tvshow": ("VideoLibrary.GetTVShowDetails", "tvshowid", "tvshowdetails"),
    "season": ("VideoLibrary.GetSeasonDetails", "seasonid", "seasondetails"),
}


def hero_art(art):
    """
    <summary>The fanart and logo the Home hero shows for one library entry.</summary>
    <param name="art">The entry's art map from the library, or None.</param>
    <returns>(fanart, logo), each "" when the entry has none.</returns>
    <remarks>
    HOME-HERO, item 20. Episodes and seasons carry their show's pictures
    as tvshow.fanart and tvshow.clearlogo, so those stand in when the
    entry has none of its own, the same order the skin's HeroFanart and
    HeroLogo variables use for library rows.
    </remarks>
    """
    art = art or {}
    fanart = art.get("fanart") or art.get("tvshow.fanart") or ""
    logo = art.get("clearlogo") or art.get("tvshow.clearlogo") or ""
    return fanart, logo


# SHOW-PLAY, item 32: where each choice starts in the show's queue.
SHOW_PLAY_CHOICES = ("next", "first", "queue")


def show_start_index(items, mode):
    """
    <summary>Where to start playing a show's queued episodes.</summary>
    <param name="items">The video queue after the show was added, in order, each with season, episode and playcount.</param>
    <param name="mode">"first" for the first episode, "next" for the next one to watch.</param>
    <returns>The queue position to play from, or None when there is nothing to play (no episodes, or every one watched for "next").</returns>
    <remarks>
    SHOW-PLAY, item 32. Specials (season 0) are skipped for both, as Next
    Up does. "next" is the episode after the last one watched, so a
    rewatched early episode does not send the viewer back; with nothing
    watched it is the first, and when the last watched is the final
    episode it is the first unwatched one left, if any.
    </remarks>
    """
    regular = [i for i, it in enumerate(items or []) if int(it.get("season") or 0) > 0]
    if not regular:
        return None
    if mode == "first":
        return regular[0]
    watched = [i for i in regular if int(items[i].get("playcount") or 0) > 0]
    if not watched:
        return regular[0]
    after = [i for i in regular if i > watched[-1]]
    if after:
        return after[0]
    unwatched = [i for i in regular if int(items[i].get("playcount") or 0) == 0]
    return unwatched[0] if unwatched else None


# DECADE-GENRES, item 33: the slide out's Decade values, newest first.
DECADES = ("2020", "2010", "2000", "1990", "1980", "1970", "1960", "1950", "pre1950")


def decade_rule(decade):
    """
    <summary>The smart playlist year rule for one Decade value.</summary>
    <param name="decade">A value from DECADES, or anything else for none.</param>
    <returns>A "year between" rule, or None.</returns>
    <remarks>
    DECADE-GENRES, item 33. A range rather than a "less than", so a
    decade read back off the path is never taken for the Age filter's
    "older than" rule: Before 1950 is the years 0 to 1949.
    </remarks>
    """
    if decade == "pre1950":
        return {"field": "year", "operator": "between", "value": ["0", "1949"]}
    if decade in DECADES:
        start = int(decade)
        return {"field": "year", "operator": "between", "value": [str(start), str(start + 9)]}
    return None


def decade_from_values(values):
    """
    <summary>The Decade value a "year between" rule stands for.</summary>
    <param name="values">The rule's two values.</param>
    <returns>A value from DECADES, or "" when the range is not one of them.</returns>
    """
    for decade in DECADES:
        if decade_rule(decade)["value"] == [str(v) for v in (values or [])]:
            return decade
    return ""


def hidden_show(doc, keys):
    """
    <summary>True when a show is hidden from Next Up under any of its keys.</summary>
    <param name="doc">The continue_hidden.json document.</param>
    <param name="keys">The show's keys from show_keys.</param>
    <returns>True or False.</returns>
    """
    shows = doc.get("shows") or {}
    return any(key in shows for key in keys or [])


def unhide_played(doc, path, show_keys_played):
    """
    <summary>
    Bring back whatever a play has made current again, in place.
    </summary>
    <param name="doc">The continue_hidden.json document, changed in place.</param>
    <param name="path">The file that started, or "" when not known.</param>
    <param name="show_keys_played">The keys of the show it belongs to, or an empty list.</param>
    <returns>True when anything was brought back.</returns>
    <remarks>
    "Until it is played again" (roadmap item 39): the file itself comes
    back to its Continue row, and any episode of a hidden show brings the
    show back to Next Up, since playing one is what moves the show along.
    </remarks>
    """
    changed = False
    files = doc.get("files") or {}
    if path and path in files:
        del files[path]
        changed = True
    shows = doc.get("shows") or {}
    for key in show_keys_played or []:
        if key in shows:
            del shows[key]
            changed = True
    return changed


def _next_card_dialog_class(helper):
    """
    <summary>
    NEXT-CARD, item 17 phase E1: the next episode card's dialog class.
    </summary>
    <param name="helper">The FunctionalHelper, for its action ids and button id.</param>
    <returns>A WindowXMLDialog subclass whose choice is "play", "back"
    or empty once doModal returns.</returns>
    <remarks>
    Built when it is first needed rather than at import, so the tests can
    import the service without a WindowXMLDialog. Only Back is handled here.
    A key the card does not use goes on to Kodi, which acts on it as usual:
    seen live 08/11/2026, volume reached the player with the card up, and
    a pause forwarded by hand as well toggled twice and did nothing. Stop
    ends the episode, and update_next_card then takes the card down. Left
    and right move nowhere on the card's one button and do not seek, as
    with Up Next. The methods close
    through super() because checks/skin_checks.py cannot see what a class
    nested in a function inherits.
    </remarks>
    """

    class NextCardDialog(xbmcgui.WindowXMLDialog):
        """<summary>The card: one button, OK plays the next episode.</summary>"""

        def __init__(self, *args, **kwargs):
            """<summary>Start with no choice made.</summary>"""
            super().__init__(*args, **kwargs)
            self.choice = ""

        def onClick(self, control_id):  # noqa: N802 (Kodi API)
            """
            <summary>OK on the button: play the next episode.</summary>
            <param name="control_id">The control clicked.</param>
            """
            if control_id == helper.NEXT_CARD_PLAY_ID:
                self.choice = "play"
                super().close()

        def onAction(self, action):  # noqa: N802 (Kodi API)
            """
            <summary>Back hides the card; every other key is left to Kodi.</summary>
            <param name="action">The Kodi action.</param>
            """
            if action.getId() in helper._ACTION_BACK:
                self.choice = "back"
                super().close()

    return NextCardDialog


# ---- SKIP-PILL, item 16 phase F (08/11/2026) ------------------------------
# <summary>
# The skip intro and recap pill: which marked part of the video playing it
# offers to skip, read from the Jellyfin server's media segments, how the
# switch on check words what the server still needs, and the dialog the
# pill is drawn in.
# </summary>

SKIP_TICKS_PER_SEC = 10000000   # Jellyfin counts time in 100 ns ticks
SKIP_MIN_SECS = 3.0             # a marked part shorter than this gets no pill
SKIP_END_MARGIN = 1.5           # the pill comes down this long before its part ends
SKIP_DEMO_SECS = 30.0           # length of the made up part a demo command shows
SKIP_SAMPLE = 20                # library items the switch on check asks about
SKIP_HTTP_TIMEOUT = 6           # seconds a request may take, from asking to the last byte
SKIP_MAX_BYTES = 1048576        # a larger answer is refused rather than read
SKIP_CHECK_SECS = 30            # the switch on check stops asking after this long
# Jellyfin's segment types the pill offers, and the kind each becomes.
# Preview, Commercial and Unknown are left alone.
SKIP_KINDS = {"Intro": "intro", "Recap": "recap", "Outro": "credits"}
SKIP_LABELS = {"intro": 31862, "recap": 31863, "credits": 31864}
# Server plugins that write intro markers into the media segments.
SKIP_PLUGIN_NAMES = ("Intro Skipper", "TheIntroDB")
JELLYFIN_DATA = "special://profile/addon_data/plugin.video.jellyfin/data.json"
# The Jellyfin add-on's own segment skipping (3.0.0 and later), on by
# default and drawn over the pill (found live 09/11/2026). Its switch, the
# mode setting per segment type (0 off, 1 automatic skip, 2 a skip button,
# read afresh on every check), and its prompt's window.
JELLYFIN_ADDON = "plugin.video.jellyfin"
JELLYFIN_SKIP_ON = "mediaSegmentsEnabled"
JELLYFIN_SKIP_MODES = {"Intro": "skipIntroductionMode", "Recap": "skipRecapMode", "Outro": "skipCreditsMode"}
JELLYFIN_SKIP_XML = "script-jellyfin-skip.xml"
JELLYFIN_MODE_OFF, JELLYFIN_MODE_AUTO, JELLYFIN_MODE_BUTTON = 0, 1, 2


def jellyfin_button_modes(enabled, modes):
    """
    <summary>
    SKIP-PILL: which of the Jellyfin add-on's skip settings put a button over the pill.
    </summary>
    <param name="enabled">Its segment skipping switch.</param>
    <param name="modes">Its mode setting name to value, for the types the pill covers.</param>
    <returns>The setting names set to a skip button, sorted; none while its
    skipping is off.</returns>
    """
    if not enabled:
        return []
    return sorted(key for key, value in modes.items()
                  if key in JELLYFIN_SKIP_MODES.values() and value == JELLYFIN_MODE_BUTTON)


def jellyfin_auto_types(enabled, modes):
    """
    <summary>
    SKIP-PILL: the segment types the Jellyfin add-on skips by itself.
    </summary>
    <param name="enabled">Its segment skipping switch.</param>
    <param name="modes">Its mode setting name to value.</param>
    <returns>The Jellyfin segment Types (Intro, Recap, Outro) set to automatic
    skip; the pill leaves those parts alone, since Jellyfin seeks past them
    as they start.</returns>
    """
    if not enabled:
        return set()
    return {kind for kind, key in JELLYFIN_SKIP_MODES.items() if modes.get(key) == JELLYFIN_MODE_AUTO}



def jellyfin_item_id(path):
    """
    <summary>
    SKIP-PILL: the Jellyfin item id in the path of the video playing.
    </summary>
    <param name="path">Player.FilenameAndPath.</param>
    <returns>The id as 32 lower case hex digits, or "" when the path is not
    a Jellyfin one.</returns>
    <remarks>
    Two shapes. In add-on mode, the one this library uses, Kodi plays
    plugin://plugin.video.jellyfin/.../?... with id=ITEM in its query (seen live
    08/11/2026). In native mode it plays the server's stream address, whose
    path holds /Videos/ITEM/. A dashed id is accepted and returned without
    its dashes.
    </remarks>
    """
    if not path:
        return ""
    try:
        parts = urllib.parse.urlparse(path)
    except ValueError:
        return ""
    value = ""
    if parts.scheme == "plugin" and parts.netloc == "plugin.video.jellyfin":
        value = (urllib.parse.parse_qs(parts.query).get("id") or [""])[0]
    elif parts.scheme in ("http", "https"):
        found = re.search(r"/videos/([0-9a-f-]{32,36})/", parts.path.lower())
        value = found.group(1) if found else ""
    value = value.strip().lower().replace("-", "")
    return value if re.fullmatch(r"[0-9a-f]{32}", value) else ""


def jellyfin_servers(text):
    """
    <summary>
    SKIP-PILL: the servers the Jellyfin add-on is signed in to, from its data.json.
    </summary>
    <param name="text">The text of plugin.video.jellyfin's data.json.</param>
    <returns>A list of (address, token, user id), in the add-on's order;
    entries without an http or https address or a token are left out.</returns>
    <remarks>
    The token is the Jellyfin add-on's own, read on this device when the
    pill needs it and never written, logged or kept beyond the call. The
    skin uses it only to read media segments, the plugin list and a sample
    of item ids.
    </remarks>
    """
    try:
        doc = json.loads(text)
    except (TypeError, ValueError):
        return []
    found = []
    for server in (doc.get("Servers") if isinstance(doc, dict) else None) or []:
        if not isinstance(server, dict):
            continue
        address = str(server.get("address") or "").strip().rstrip("/")
        token = str(server.get("AccessToken") or "").strip()
        if address.startswith(("http://", "https://")) and token:
            found.append((address, token, str(server.get("UserId") or "").strip()))
    return found


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """
    <summary>
    SKIP-PILL: a redirect handler that follows nothing.
    </summary>
    <remarks>
    urllib's own handler copies the Authorization header onto the
    redirected request, so a proxy or portal answering 302 would hand the
    Jellyfin add-on's token to whatever host it named, over plain http if
    it liked (found in review, 08/11/2026). Returning None leaves the 3xx
    as an HTTPError, which _jellyfin_get reports as its status.
    </remarks>
    """

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: N802 (urllib API)
        """<summary>Refuse every redirect.</summary>"""
        return None


_JELLYFIN_OPENER = urllib.request.build_opener(_NoRedirect())


def jellyfin_auth_header(token):
    """
    <summary>
    SKIP-PILL: the Authorization header for a request as the Jellyfin add-on's user.
    </summary>
    <param name="token">The add-on's access token.</param>
    <returns>The header value, the token alone.</returns>
    <remarks>
    No Client, Device or DeviceId: the token already belongs to the add-on's
    own device record, and naming another device could rename that record
    in the server's Devices list (raised in review, 08/11/2026).
    </remarks>
    """
    return 'MediaBrowser Token="{0}"'.format(token)


def _jellyfin_get(server, path):
    """
    <summary>
    SKIP-PILL: one GET to a Jellyfin server as the Jellyfin add-on's user.
    </summary>
    <param name="server">An (address, token, user id) from jellyfin_servers.</param>
    <param name="path">The path and query, starting with a slash.</param>
    <returns>(HTTP status, decoded JSON or None). The status is 0 when the
    server could not be reached, took longer than SKIP_HTTP_TIMEOUT from
    asking to the last byte, or sent more than SKIP_MAX_BYTES.</returns>
    <remarks>
    Goes only to the address the Jellyfin add-on keeps and follows no
    redirect (_NoRedirect), so the token reaches no other host. The socket
    timeout alone is per read, so a server that drips bytes is cut off by
    the deadline too. Never logs the address or the token, and never
    raises: the callers only ever turn a failure into no pill or a plainer
    message.
    </remarks>
    """
    address, token, _user = server
    request = urllib.request.Request(address + path, headers={
        "Accept": "application/json", "Authorization": jellyfin_auth_header(token)})
    deadline = time.monotonic() + SKIP_HTTP_TIMEOUT
    try:
        with _JELLYFIN_OPENER.open(request, timeout=SKIP_HTTP_TIMEOUT) as resp:
            body = b""
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                body += chunk
                if len(body) > SKIP_MAX_BYTES or time.monotonic() > deadline:
                    return 0, None
            return resp.status, (json.loads(body.decode("utf-8")) if body.strip() else None)
    except urllib.error.HTTPError as exc:
        return exc.code, None
    except Exception:  # noqa: BLE001, refused, timed out, bad certificate or bad JSON
        return 0, None


def skip_segments(items, credits):
    """
    <summary>
    SKIP-PILL: the parts the pill offers, from a media segments answer.
    </summary>
    <param name="items">The Items list of GET /MediaSegments/ITEM.</param>
    <param name="credits">True to offer the end credits (Outro) as well.</param>
    <returns>(start, end, kind) in seconds, kind "intro", "recap" or
    "credits", sorted by start.</returns>
    <remarks>
    A part shorter than SKIP_MIN_SECS, or with a missing, negative,
    reversed or infinite time (Python's json reads Infinity and NaN), is
    left out rather than guessed at.
    </remarks>
    """
    found = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        kind = SKIP_KINDS.get(item.get("Type"))
        if kind is None or (kind == "credits" and not credits):
            continue
        try:
            start = float(item.get("StartTicks")) / SKIP_TICKS_PER_SEC
            end = float(item.get("EndTicks")) / SKIP_TICKS_PER_SEC
        except (TypeError, ValueError):
            continue
        if not (math.isfinite(start) and math.isfinite(end)) or start < 0 or end - start < SKIP_MIN_SECS:
            continue
        found.append((start, end, kind))
    found.sort()
    return found


def skip_segment_at(segments, now, hidden=()):
    """
    <summary>
    SKIP-PILL: the part the pill should be up for at a play time.
    </summary>
    <param name="segments">From skip_segments.</param>
    <param name="now">The play time in seconds.</param>
    <param name="hidden">(start, end) of parts already skipped or hidden by
    Back during this start.</param>
    <returns>The (start, end, kind) playing now, or None.</returns>
    <remarks>
    The pill comes down SKIP_END_MARGIN before its part ends, so it never
    offers to skip a second or two.
    </remarks>
    """
    for part in segments:
        start, end, _kind = part
        if (start, end) in hidden:
            continue
        if start <= now < end - SKIP_END_MARGIN:
            return part
    return None


def skip_seek_target(part, total):
    """
    <summary>
    SKIP-PILL: where OK seeks to, the part's end kept inside the file.
    </summary>
    <param name="part">The (start, end, kind) being skipped.</param>
    <param name="total">The file's length in seconds, 0 or less when unknown.</param>
    <returns>The part's end, or half a second before the end of the file
    when the part runs to or past it (end credits often do), but never
    before the part's start.</returns>
    <remarks>
    A seek to or past the very end of the file is left to Kodi's own
    handling, which the review could not confirm (08/11/2026); stopping
    just short lets the file end by itself, so watched marks and a queue's
    next item follow as they would.
    </remarks>
    """
    start, end, _kind = part
    if total and total > 0 and end > total - 0.5:
        return max(start, total - 0.5)
    return end


def skip_left_percent(part, now):
    """
    <summary>
    SKIP-PILL: how full the pill's bar is, the share of its part still to play.
    </summary>
    <param name="part">A (start, end, kind).</param>
    <param name="now">The play time in seconds.</param>
    <returns>0 to 100.</returns>
    """
    start, end, _kind = part
    if end <= start:
        return 0
    return max(0, min(100, int(round((end - now) * 100.0 / (end - start)))))


def skip_setup_message(servers, checked, plugins, found):
    """
    <summary>
    SKIP-PILL: what the switch on check tells the viewer.
    </summary>
    <param name="servers">How many servers the Jellyfin add-on is signed in to.</param>
    <param name="checked">True when a server listed library items and
    answered for at least one item's media segments, so "no markers" is a
    real answer rather than a failed question.</param>
    <param name="plugins">The plugin names the servers listed, or None when
    the account may not list them (only an administrator may).</param>
    <param name="found">True when a sample of the library carried markers.</param>
    <returns>(string id, plugin name to put in it or "").</returns>
    <remarks>
    31870 is good news and goes in a toast; the rest go in an OK dialog:
    31866 no Jellyfin server, 31867 the markers could not be checked (the
    server was offline, refused the add-on's sign in, or is older than
    Jellyfin 10.10 and has no media segments), 31868 a marker plugin is
    installed but has not marked anything yet, 31869 none found in the
    sample and how to add a plugin if the server has none. Until review
    (08/11/2026) any answer at all, a 401 or a 404 among them, counted as
    reachable and led to "install a plugin". The skin never installs
    anything on the server: that needs an administrator and a server
    restart, and the plugin is the server owner's to add and remove.
    </remarks>
    """
    if not servers:
        return 31866, ""
    if found:
        return 31870, ""
    if not checked:
        return 31867, ""
    for name in plugins or ():
        for wanted in SKIP_PLUGIN_NAMES:
            if wanted.lower() in str(name or "").lower():
                return 31868, str(name)
    return 31869, ""


def _skip_pill_dialog_class(helper):
    """
    <summary>
    SKIP-PILL: the pill's dialog class.
    </summary>
    <param name="helper">The FunctionalHelper, for its ids.</param>
    <returns>A WindowXMLDialog subclass whose choice is "skip", "back" or
    empty once doModal returns.</returns>
    <remarks>
    Built when first needed, so the tests import the service without a
    WindowXMLDialog, as _next_card_dialog_class is. OK skips, Back hides;
    the OSD and info keys close it so _skip_run can pass them on; every
    other key is left to Kodi. The window
    property SkipPill.Percent is the bar's fill when the pill opens;
    update_skip_pill moves it after that.
    The methods go through super() because checks/skin_checks.py cannot see
    what a class nested in a function inherits.
    </remarks>
    """

    class SkipPillDialog(xbmcgui.WindowXMLDialog):
        """<summary>The pill: one button, OK skips the part playing.</summary>"""

        def __init__(self, *args, **kwargs):
            """<summary>Start with no choice made and a full bar.</summary>"""
            super().__init__(*args, **kwargs)
            self.choice = ""
            self.percent = 100

        def onInit(self):  # noqa: N802 (Kodi API)
            """<summary>Fill the bar to the share still to play, from SkipPill.Percent.</summary>"""
            try:
                percent = int(super().getProperty("SkipPill.Percent") or 100)
                super().getControl(helper.SKIP_PROGRESS_ID).setPercent(percent)
            except Exception:  # noqa: BLE001, a missing bar only means no bar
                pass

        def onClick(self, control_id):  # noqa: N802 (Kodi API)
            """
            <summary>OK on the pill: skip to the end of the part.</summary>
            <param name="control_id">The control clicked.</param>
            """
            if control_id == helper.SKIP_BUTTON_ID:
                self.choice = "skip"
                super().close()

        def onAction(self, action):  # noqa: N802 (Kodi API)
            """
            <summary>Back hides the pill; the OSD and info keys close it to pass on; every other key is left to Kodi.</summary>
            <param name="action">The Kodi action.</param>
            <remarks>
            A modal dialog keeps the OSD, menu, context and info keys from the
            player (seen live 09/11/2026: with the pill up the OSD never
            opened), so those close the pill and _skip_run passes them on.
            Pause, stop and volume reach the player by themselves, as with the
            next episode card; the arrows move nowhere on the one button.
            </remarks>
            """
            action_id = action.getId()
            if action_id in helper._ACTION_BACK:
                self.choice = "back"
                super().close()
            elif action_id in helper.SKIP_PASS_OSD:
                self.choice = "osd"
                super().close()
            elif action_id in helper.SKIP_PASS_INFO:
                self.choice = "info"
                super().close()

    return SkipPillDialog


# KIDS-MODE, roadmap item 45, 06/12/2026.
# <summary>Pairs of (skin string in the master's settings naming a profile,
# skin setting flag that profile carries in its own settings), Kids first.</summary>
# <remarks>profile_mode_flags reads the first of each pair from the master's
# file and returns the second; Kids comes first because it wins should one
# profile be named for both.</remarks>
PROFILE_MODE_KEYS = (("kids_mode_profile", "kids_mode_active"),
                     ("adult_mode_profile", "adult_mode_active"))


# <summary>Between the profile names stored in kids_mode_profile and
# adult_mode_profile (KIDS-MULTI, 07/12/2026).</summary>
# <remarks>Written with spaces round it so the Skin Settings row reads well;
# read by splitting on the bar alone. A profile whose name holds a bar
# cannot be chosen (see _profile_mode_pick). A value from before, one name
# and no bar, reads as a list of one.</remarks>
PROFILE_LIST_SEP = " | "


def profile_list(text):
    """
    <summary>
    Read a stored kids_mode_profile or adult_mode_profile value into names.
    </summary>
    <param name="text">The skin string's text.</param>
    <returns>The names in order, trimmed, without blanks or repeats.</returns>
    """
    names = []
    for part in (text or "").split("|"):
        name = part.strip()
        if name and name not in names:
            names.append(name)
    return names


def join_profiles(names):
    """
    <summary>
    Turn profile names into the stored value (KIDS-MULTI).
    </summary>
    <param name="names">Profile names, none holding a bar.</param>
    <returns>The names joined with PROFILE_LIST_SEP, "" for none.</returns>
    """
    return PROFILE_LIST_SEP.join(names)


def profile_mode_lists(text):
    """
    <summary>
    Read the chosen Kids and Adult profiles from the master profile's skin
    settings file.
    </summary>
    <param name="text">The master's settings.xml as text, or None when the file does not exist.</param>
    <returns>A dict of setting key (kids_mode_profile, adult_mode_profile)
    to a list of names, or None when the file exists but cannot be read
    whole.</returns>
    """
    lists = {key: [] for key, _flag in PROFILE_MODE_KEYS}
    if text is None:
        return lists
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return None
    for node in root.iter("setting"):
        if node.get("id") in lists:
            lists[node.get("id")] = profile_list(node.text)
    return lists


def setup_rows(entries, kids, adult, has_locks, login, checks):
    """
    <summary>
    Work out the guided setup's report rows and whether the box is ready
    (KIDS-SETUP, KIDS-MULTI).
    </summary>
    <param name="entries">profile_entries' list, or None when profiles.xml could not be read.</param>
    <param name="kids">The Kids profiles' names.</param>
    <param name="adult">The Adult profiles' names.</param>
    <param name="has_locks">System.HasLocks: a master lock code is set.</param>
    <param name="login">System.HasLoginScreen: Kodi's login screen is on.</param>
    <param name="checks">Called as checks(entry, is_kids), giving profile_checks' rows.</param>
    <returns>(rows, ready). Each row is (text, state): text is a string id;
    ("check", id) for one check under a profile; or (label id, name) for a
    chosen profile's own line. state is ok, missing, unknown or off.</returns>
    <remarks>
    Kids is the point of the setup, so no Kids profile is missing and not
    ready; no Adult profile is just off. Every chosen profile gets its own
    line and checks. Kids is ready only when every check could be made: a
    new profile with no files yet reads as unknown, not as ready. With any
    Adult profile, the login screen must be on (32086): with it off Kodi
    starts in the last profile used without asking its code (checked live,
    PROFILE-CLEAN).
    </remarks>
    """
    rows = [(32067, "ok" if has_locks else "missing")]
    ready = bool(has_locks)
    for label_id, none_id, names, is_kids in ((32088, 32068, kids, True),
                                               (32089, 32069, adult, False)):
        if not names:
            rows.append((none_id, "missing" if is_kids else "off"))
            ready = ready and not is_kids
            continue
        for name in names:
            entry = next((e for e in (entries or []) if e["name"] == name), None)
            rows.append(((label_id, name), "ok" if entry else "unknown"))
            for check_id, state in checks(entry, is_kids):
                rows.append((("check", check_id), state))
                ready = ready and state != "missing" and not (is_kids and state == "unknown")
        if not is_kids:
            rows.append((("check", 32086), "ok" if login else "missing"))
            ready = ready and bool(login)
    return rows, ready


def kids_siblings(kids, me):
    """
    <summary>
    The other Kids profiles the Kids Profile button may offer (KIDS-MULTI).
    </summary>
    <param name="kids">Every Kids profile chosen in the master.</param>
    <param name="me">This profile's name.</param>
    <returns>The chosen Kids profiles other than this one, in order.</returns>
    """
    return [name for name in kids if name and name != me]


def pickable_profiles(labels, me, taken):
    """
    <summary>
    The profiles a Kids or Adult tick list offers (KIDS-MULTI).
    </summary>
    <param name="labels">Every profile's name, from Profiles.GetProfiles.</param>
    <param name="me">This profile's name: the master, never offered.</param>
    <param name="taken">Names already in the other mode.</param>
    <returns>The names left, in Kodi's order, without blanks, those taken,
    and any the stored list would not keep exactly: one holding a bar (the
    separator), a double quote (Skin.SetString drops it) or a space at
    either end (the list is trimmed), since such a name would be stored as
    another and its profile would silently not get its mode.</returns>
    """
    return [n for n in labels if n and n != me and n not in taken
            and "|" not in n and '"' not in n and n == n.strip()]


def profile_mode_flags(text, profile, is_master):
    """
    <summary>
    Work out this profile's kids and adult flags from the master profile's
    skin settings file.
    </summary>
    <param name="text">The master's settings.xml as text, or None when the file does not exist.</param>
    <param name="profile">This profile's name, System.ProfileName.</param>
    <param name="is_master">True when this is the master profile itself.</param>
    <returns>
    A dict of flag name to True or False, one entry per PROFILE_MODE_KEYS
    pair, or None when the file exists but cannot be read whole.
    </returns>
    <remarks>
    A missing file means nothing has been chosen (a fresh master has none
    until its skin settings are first saved), so every flag is off. A file
    that does not parse is most likely being written by the master at that
    moment; None tells the caller to leave the flags as they are and look
    again later, so a half written file never lifts kids mode. The master
    profile never carries a flag, whatever is chosen. Should one profile be
    named for both modes, Kids wins: the safe side. Each mode holds a list
    of profiles (KIDS-MULTI); a profile is in a mode when it is on its list.
    </remarks>
    """
    flags = {flag: False for _key, flag in PROFILE_MODE_KEYS}
    if text is None or is_master or not profile:
        return flags
    lists = profile_mode_lists(text)
    if lists is None:
        return None
    for key, flag in PROFILE_MODE_KEYS:
        flags[flag] = profile in lists[key]
    if flags["kids_mode_active"]:
        flags["adult_mode_active"] = False
    return flags


def kids_path_allowed(path, allowed):
    """
    <summary>
    Say whether a videos window folder is inside the kids mode fence.
    </summary>
    <param name="path">Container.FolderPath of the videos window.</param>
    <param name="allowed">Path prefixes a child may browse (KIDS_ALLOWED_PATHS).</param>
    <returns>True when the path starts with one of the prefixes, case ignored.</returns>
    """
    lowered = (path or "").lower()
    return any(lowered.startswith(prefix.lower()) for prefix in allowed)


def parse_kids_play(cmd):
    """
    <summary>
    Read one kids mode context menu command, VERB:TYPE:ID.
    </summary>
    <param name="cmd">The kids_play_command value, already lower cased.</param>
    <returns>(verb, dbtype, dbid) for resume or play on a movie or an
    episode with a positive id, or None for anything else.</returns>
    """
    parts = (cmd or "").split(":")
    if len(parts) != 3:
        return None
    verb, dbtype, raw = parts
    if verb not in ("resume", "play") or dbtype not in ("movie", "episode"):
        return None
    try:
        dbid = int(raw)
    except ValueError:
        return None
    return (verb, dbtype, dbid) if dbid > 0 else None


def profile_entries(text):
    """
    <summary>
    Read Kodi's profiles.xml for what the guided setup needs.
    </summary>
    <param name="text">The file's text, or None when it could not be read.</param>
    <returns>A list of dicts (name, directory as a special:// path, lockmode,
    locksettings, lockaddonmanager, lockfiles), master first; None when the
    text is missing or does not parse.</returns>
    <remarks>The lock code is never read: only the lock ticks and the lock
    mode, where 0 means the profile has no code of its own.</remarks>
    """
    if not text:
        return None
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return None
    entries = []
    for node in root.findall("profile"):
        folder = (node.findtext("directory") or "").strip()
        if folder and not folder.startswith("special://") and not folder.startswith("/"):
            folder = "special://masterprofile/" + folder
        if folder and not folder.endswith("/"):
            folder += "/"
        entries.append({
            "name": (node.findtext("name") or "").strip(),
            "directory": folder,
            "lockmode": (node.findtext("lockmode") or "0").strip(),
            "locksettings": (node.findtext("locksettings") or "0").strip(),
            "lockaddonmanager": (node.findtext("lockaddonmanager") or "false").strip().lower(),
            "lockfiles": (node.findtext("lockfiles") or "false").strip().lower(),
        })
    return entries


def _setting_value(text, setting_id):
    """
    <summary>
    The value of one setting in a Kodi settings file (guisettings.xml or an
    add-on's settings.xml, version 2 form).
    </summary>
    <param name="text">The file's text, or None.</param>
    <param name="setting_id">The setting's id attribute.</param>
    <returns>The stripped value, "" when the setting is absent, or None when
    the text is missing or does not parse.</returns>
    """
    if not text:
        return None
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return None
    for node in root.iter("setting"):
        if node.get("id") == setting_id:
            return (node.text or node.get("value") or "").strip()
    return ""


def profile_checks(entry, is_kids, read_text, addon_enabled):
    """
    <summary>
    The guided setup's checks on one chosen profile.
    </summary>
    <param name="entry">The profile's dict from profile_entries, or None when
    it could not be found.</param>
    <param name="is_kids">True for a Kids profile, False for an Adult one;
    called once for each chosen profile.</param>
    <param name="read_text">Callable taking a special:// path, returning the
    file's text or None.</param>
    <param name="addon_enabled">Callable taking (profile folder, add-on id),
    returning True, False, or None when it could not tell.</param>
    <returns>A list of (string id, state), state "ok", "missing" or
    "unknown".</returns>
    <remarks>
    Every profile: Functional as its skin (32070), the Jellyfin add-on on
    (32071) and on Add-on paths (32072). Kids also: no Radarr key (32073)
    and Kodi's locks on Settings, Add-ons and File manager (32074). Adult
    also: a lock code of its own (32075).
    </remarks>
    """
    if not entry or not entry.get("directory"):
        ids = [32070, 32071, 32072] + ([32073, 32074] if is_kids else [32075])
        return [(i, "unknown") for i in ids]
    folder = entry["directory"]

    def state(value, good):
        """<summary>ok, missing or unknown for one reading.</summary>
        <param name="value">The reading, None when it could not be read.</param>
        <param name="good">Callable saying whether the reading is the wanted one.</param>
        <returns>The state word.</returns>"""
        if value is None:
            return "unknown"
        return "ok" if good(value) else "missing"

    skin = _setting_value(read_text(folder + "guisettings.xml"), "lookandfeel.skin")
    jellyfin_on = addon_enabled(folder, "plugin.video.jellyfin")
    direct = _setting_value(
        read_text(folder + "addon_data/plugin.video.jellyfin/settings.xml"), "useDirectPaths")
    rows = [
        (32070, state(skin, lambda v: v == "skin.functional")),
        (32071, state(jellyfin_on, bool)),
        # An empty value is the add-on's own default, Add-on paths.
        (32072, state(direct, lambda v: v in ("", "0"))),
    ]
    if is_kids:
        radarr = read_text(folder + "addon_data/skin.functional/radarr.json")
        has_key = False
        if radarr:
            try:
                has_key = bool(str(json.loads(radarr).get("key") or "").strip())
            except (ValueError, AttributeError):
                has_key = False
        rows.append((32073, "missing" if has_key else "ok"))
        locked = (entry["locksettings"] not in ("", "0")
                  and entry["lockaddonmanager"] == "true" and entry["lockfiles"] == "true")
        rows.append((32074, "ok" if locked else "missing"))
    else:
        rows.append((32075, "ok" if entry["lockmode"] not in ("", "0") else "missing"))
    return rows


def _read_text(special_path):
    """
    <summary>
    Read a small text file by its special:// path.
    </summary>
    <param name="special_path">The file's special:// path.</param>
    <returns>The text, or None when it is missing or unreadable.</returns>
    """
    try:
        with io.open(xbmcvfs.translatePath(special_path), "r", encoding="utf-8") as handle:
            return handle.read()
    except (OSError, ValueError):
        return None


def _addon_enabled(folder, addon_id):
    """
    <summary>
    Say whether an add-on is switched on in another profile, from that
    profile's own Addons database, opened read only.
    </summary>
    <param name="folder">The profile's folder, a special:// path.</param>
    <param name="addon_id">The add-on's id.</param>
    <returns>True or False, or None when the database could not be read or
    does not list the add-on.</returns>
    """
    import glob
    import sqlite3
    found = glob.glob(os.path.join(
        glob.escape(xbmcvfs.translatePath(folder + "Database/")), "Addons*.db"))
    if not found:
        return None
    # The newest schema, by its number: Addons9.db would sort after Addons33.db.
    found.sort(key=lambda path: int(re.sub(r"\D", "", os.path.basename(path)) or 0))
    try:
        connection = sqlite3.connect("file:{0}?mode=ro".format(urllib.parse.quote(found[-1])), uri=True, timeout=2)
        try:
            row = connection.execute(
                "SELECT enabled FROM installed WHERE addonID = ?", (addon_id,)).fetchone()
        finally:
            connection.close()
    except sqlite3.Error:
        return None
    return None if row is None else bool(row[0])


class FunctionalHelper(xbmc.Monitor):
    """
    <summary>
    The skin's background service: a Kodi Monitor that keeps the skin's
    window properties and skin strings fed.
    </summary>
    <remarks>
    Library events only flag a refresh. Every query runs off the
    notification thread, either on the polling loop in run() or on a daemon
    thread, so a slow or unreachable video database can never stall Kodi.
    </remarks>
    """
    LIB_EVENTS = (
        "VideoLibrary.OnUpdate",
        "VideoLibrary.OnScanFinished",
        "VideoLibrary.OnRemove",
        "VideoLibrary.OnCleanFinished",
    )

    POLL_SECS = 0.25  # tight loop so filter clicks land within a quarter-second
    STATS_REFRESH_SECS = 30  # re-run library stats every 30s as a safety net
    # (in case the initial SetString missed because the skin wasn't active yet)
    BG_INTERVAL = 20  # default seconds between background rotations (overridable via Skin.String(bg_slideshow_interval))
    BG_LIST_REFRESH = 600  # seconds before re-fetching the recent-watched list
    BG_EMPTY_RETRY = 15  # retry cadence when the last fetch returned nothing
    BG_COUNT = 30  # how many recent movies to cycle through
    BG_HISTORY = 50  # pictures the previous button can walk back through
    BG_FOLDER_MAX = 500  # most pictures taken from a folder per listing
    # Fields of a slideshow item published beside the picture as
    # home_bg_<name>, in this order. dbtype is "movie" or "tvshow" for a
    # library picture and empty for one from a folder.
    # BG-LOGO, 12/12/2026: "logo" is the item's clearlogo, which the caption
    # shows in place of its text when Caption Style is Logo.
    BG_ITEM_PROPS = ("title", "year", "dbtype", "dbid", "file", "thumb",
                     "duration", "logo")
    # BG-FOLLOW: the tile kinds whose focus turns the background to fanart
    # of their own kind (roadmap item 36), and Home's tile button ids by
    # slot. HomeMenu draws each slot three times, one per row width (220,
    # 188 and 162 wide), only one of them visible; 9006 is the weather
    # widget, so slot 6's wide button is 9007.
    BG_FOLLOW_KINDS = ("movies", "tvshows", "music")
    BG_FOLLOW_MUSIC_ASK = 200  # artists asked for, to find BG_COUNT with fanart
    BG_FOLLOW_TILE_IDS = {str(i): n for ids in ((9001, 9002, 9003, 9004, 9005, 9007, 9008, 9009),
                                                tuple(range(9011, 9019)), tuple(range(9021, 9029)))
                          for n, i in enumerate(ids, 1)}

    # Live-tunable info-bar clearance via +/− buttons in MyVideoNav's side menu
    # 140 is the most the library views have room for: the list groups are
    # 940 tall on a 1080 canvas, so a slide of 140 puts their foot exactly
    # on the bottom edge. The limit used to be 250, and anything above 140
    # pushed the last rows off the screen. Stored values above the limit are
    # brought back by normalize_clearance.
    LAYOUT_MAX_PX = 140
    LAYOUT_DEFAULT_PX = 140
    LAYOUT_STEP_PX = 10

    FAV_MAX = 150  # how many favourites the custom favourites screen can show

    # Continue Watching pop-up on Home (see update_continue_watching)
    CONTINUE_LISTS = ("9201", "9203", "9205")  # Home.xml container ids: movies, episodes, next up
    NEXTUP_LIST = "9205"           # the Next Up row (see update_next_up)
    NEXTUP_MAX = 12                # the row's limit, as Home.xml's content limit
    NEXTUP_REFRESH_SECS = 300      # safety net; library events and a stop force it sooner

    CAST_MAX = 8  # portraits the full-screen info card has room for

    # ---- Video-nav state (genre label + default sort) ---------------------
    # A videodb genre node, e.g. "videodb://movies/genres/12/". The trailing
    # slash is optional because Container.FolderPath has been seen both ways.
    GENRE_PATH_RE = re.compile(
        r"^videodb://(movies|tvshows)/genres/(\d+)/?$", re.IGNORECASE)
    # Sort ids as used by Container.SetSortMethod, matching the Sort buttons
    # in MyVideoNav's side menu. Kodi ignores ids that aren't registered for
    # the current node, so an unusable choice is a harmless no-op.
    # SORT-EPISODE, 11/11/2026: "episode" (23, SortByEpisodeNumber) is the
    # Episode button, shown only in episode lists, so a sort picked there can
    # be put back to Kodi's own episode order.
    SORT_METHOD_IDS = {"title": 29, "year": 16, "rating": 17,
                       "dateadded": 40, "lastplayed": 41, "episode": 23}
    # Direction each sort is most useful in when the user hasn't said.
    SORT_NATURAL_DIR = {"title": "asc", "year": "desc", "rating": "desc",
                        "dateadded": "desc", "lastplayed": "desc", "episode": "asc"}
    # Wait after a container path change before forcing the default sort.
    # Container.Content() is not settled the instant FolderPath changes, and
    # a sort applied against the previous content type is silently dropped.
    NAV_SORT_DELAY = 0.6

    QUEUE_MAX_ITEMS = 500  # cap on the queue we'll add up (guards silly playlists)

    # ---- Settings backup --------------------------------------------------
    SETTINGS_FILE = "special://profile/addon_data/skin.functional/settings.xml"
    BACKUP_DIR = "special://profile/addon_data/skin.functional/backups/"
    BACKUP_NAME = "settings-backup.xml"
    BACKUP_CHECK_SECS = 20  # how often the auto-snapshot looks at the mtime

    def __init__(self):
        """
        <summary>
        Set every piece of state up front and do nothing blocking.
        </summary>
        <remarks>
        Library queries used to run here. On a box whose video database is slow
        or unreachable, executeJSONRPC blocked and the service froze before it
        reached its loop. Everything is now lazy and picked up by the first tick.
        </remarks>
        """
        super().__init__()
        _dlog("helper initialising")
        # BG-DEFAULT: a fresh install is one whose clearance string is still
        # empty, read here before _bootstrap_layout_defaults fills it as it
        # has on every first run. Kodi writes the settings file itself at
        # skin load, so the file's existence says nothing. The read is only
        # worth anything if this skin is the live one now, so the live skin
        # is kept with it; the seeding waits for a tick on which this skin
        # is live, see _seed_bg_default.
        self._bg_seed_pending = True
        self._bg_seed_skin = xbmc.getSkinDir()
        self._bg_seed_fresh = not xbmc.getInfoLabel(
            "Skin.String(infobar_clearance_top)")
        # BG-DEFAULT: true while the Recently Watched list is empty and the
        # library at random is standing in for it, see _bg_fetch_worker.
        self._bg_recent_fallback = False
        # BG-DEFAULT: while the library itself is empty the stand-in has
        # nothing either; its query waits this long before trying again,
        # so an empty box is not asked three times every BG_EMPTY_RETRY.
        self._bg_fallback_quiet_until = 0.0
        # GREETING: the part of day last published, see update_greeting.
        self._greeting_last = None
        # Set ALL state up front and do NOTHING blocking here. Library
        # queries used to run in the constructor; on a box whose video DB
        # is slow/unreachable (shared MySQL with the server off, etc.)
        # executeJSONRPC blocks and the service freezes before it ever
        # reaches its loop, killing background, ETA and everything else.
        self._last_eta = None
        self._last_dur_dbg = None
        # COMING-UP-SCROLL: lines of the Coming up list scrolled past, and how many
        # lines the whole list has; see update_coming_up_lines.
        self.coming_up_offset = 0
        self.coming_up_total = 0
        self.coming_up_every = []
        # Age labels on the two info screens (see update_media_age), keyed by
        # Home property name so an unchanged label is never rewritten.
        self._age_last = {}
        # Year sources of the focused list item as last seen by
        # update_focused_age, so the label is only rebuilt on a real change.
        self._focused_age_key = None
        self._bg_items = []        # list of item dicts, see _fanart_items
        self._bg_idx = -1
        # BG-STEP: what has been shown, oldest first, and how far back the
        # previous button has walked (0 = the live picture). See _bg_step.
        self._bg_history = deque(maxlen=self.BG_HISTORY)
        self._bg_hist_pos = 0
        self._bg_last_change = 0.0
        self._bg_last_fetch = 0.0
        self._bg_source = ""
        self._bg_folder = ""
        self._bg_thread = None     # library fetches, off the main loop
        # BG-FOLLOW: source -> (items, fetched at, index) kept while the
        # follow switch is on, and kind -> when its fetch came back empty.
        self._bg_cache = {}
        self._bg_follow_empty = {}
        self._bg_follow_last = ""   # the kind followed on the last tick
        # BG-LISTS: (source, answered) of the last lists fetch, which sets
        # how soon an empty pool is asked for again, and the library lookups
        # kept between fetches until the next library event.
        self._bg_lists_state = ("", False)
        self._bg_lists_memo = {}
        self._stats_last_refresh = 0.0   # 0 => loop refreshes on first tick
        self._stats_thread = None
        # Library event debounce (see apply_library_events). Written on Kodi's
        # notification thread, read on the loop; plain floats, no lock needed.
        self._lib_event_first = 0.0  # first event of the burst, 0 = none pending
        self._lib_event_last = 0.0   # most recent event of the burst
        self._dialog_thread = None  # blocking pickers (genre/time), off the main loop
        # PHONE-KEYBOARD (item 25): see update_phone_keyboard
        self._phone_server = None        # the running PhoneServer, or None
        self._phone_url = ""             # the address last announced
        self._phone_retry_at = 0.0       # monotonic time a failed start may be tried again
        self._phone_said = ""            # the last start trouble logged, said once per kind
        # WEB-SETTINGS (item 50): see update_phone_keyboard
        self._web_site = None            # the SettingsSite while its switch is on, or None
        self._web_url = ""               # the settings address last announced
        self._web_code_turn = 0          # which of the two code files is next
        self._web_reset_sent = False     # idle switch off sent, until the switch reads off
        # WALLPAPER-ACCENT (item 24): see update_wallpaper_accent
        self._wall_pick = None           # Skin.String(accent_color) last seen
        self._wall_source = None         # the picture last sampled, or asked for
        self._wall_thread = None         # the sampling thread, one at a time
        self._wall_cache = {}            # picture -> accent, at most WALL_CACHE_MAX
        self._wall_failed = {}           # picture -> monotonic time of a failed read
        # BG-BLUR (12/12/2026): see update_bg_blur
        self._blur_thread = None         # the blurring thread, one at a time
        self._blur_done = set()          # blurred files made or found this run
        self._blur_failed = {}           # (picture, level) -> monotonic time of a failed blur
        self._blur_no_pil = False        # the missing Pillow module already logged
        # Scheduled-background state (see update_bg_schedule)
        self._sched_applied = 0      # slot currently copied into the live keys (0 = none)
        self._sched_edit_last = None  # bg_edit_slot value we last synced with
        self._sched_settings_open = False
        self._bg_pending = {}        # skin string -> (value, expiry), see _bg_get
        # Favourites (categorised, filterable) state
        self._fav_all = []          # [{name, thumb, action, cat}, ...]
        self._fav_current = []      # currently-filtered slice shown in the UI
        self._fav_mtime = -1.0      # favourites.xml mtime, to detect edits
        self._fav_loaded = False    # have we read favourites.xml at least once?
        # SLOT-LEAK, 06/12/2026: Kodi keeps Home window properties across a
        # profile switch, and each publisher below clears only the slots it
        # wrote itself. Starting the count at the maximum makes the first
        # publish clear every slot, so the master's lists or favourites never
        # show in another profile (seen in a second test profile).
        self._fav_slots_used = self.FAV_MAX  # Fav.N.* slots to clear past; starts at the maximum (SLOT-LEAK)
        self._fav_last_cat = None   # last category we populated properties for
        # Continue Watching pop-up on Home (see update_continue_watching).
        # The lock and key play the same role as the cast strip's: a resume
        # lookup that finished after a newer row was focused must not publish.
        self._continue_lock = threading.Lock()
        self._continue_key = 0          # generation of the latest lookup
        self._continue_focus_key = None  # (dbtype, dbid) of the row described
        self._continue_focused = False   # continue_focus property is "1"
        self._continue_action_thread = None  # press and hold action worker
        self._continue_focus_list = ""   # HIDE-CONTINUE: container id of that row
        # HIDE-CONTINUE: continue_hidden.json, read and written under the lock.
        self._hidden_lock = threading.Lock()
        self._hidden = None              # the document, None until first read
        self._hidden_stamp = None        # (size, mtime_ns) of what was read
        self._hidden_frozen = False      # a damaged file could not be set aside
        self._hidden_played = deque()    # Player.OnAVStart items, for the loop
        self._hidden_switch = None       # continue_hide as last seen by Next Up
        # WATCHLIST: what the tab shows, and when the list rows were last read.
        # False, not None, for the same reason as _widget_state below: the
        # first tick publishes, clearing what an earlier helper left.
        self._watch_state = False        # (source, tag or list name) published
        self._watch_items = [None] * 12  # list records behind Watchlist.N.*
        self._watch_last = 0.0
        # STUDIO-LOGO: the InfoStudio property as published; None so the
        # first tick clears one an earlier helper left (STUDIO-LOGO-FIX).
        self._studio_shown = None
        self._like_shown = None          # MORE-LIKE: InfoLikePath as published; None clears a stale one
        # HOME-WIDGETS: per Home row, the list source last published and its records.
        # False, not None: the first tick then publishes every row, which
        # clears counts and slots an earlier helper left on Home (a skin
        # update restarts this service while Home's properties survive).
        self._widget_state = {1: False, 2: False, 3: False}
        self._widget_items = {r: [None] * 12 for r in (1, 2, 3)}
        self._widget_last = 0.0
        # DUP-ROW: per kind, what the last scan found (None until one has
        # run), a number that goes up with each scan so a row republishes,
        # and when the next scan is wanted (None for not wanted).
        self._dups = {"movies": None, "episodes": None}
        self._dups_gen = {"movies": 0, "episodes": 0}
        self._dups_due = {"movies": 0.0, "episodes": 0.0}
        self._dups_event = 0.0           # last library change that could add or remove a copy
        self._dups_thread = None
        # HOME-HERO: the switch as last seen (None so the first tick forces
        # the list rows to publish) and art looked up per list record.
        self._hero_shown = None
        self._hero_art = {}              # (dbtype, dbid) -> (fanart, logo)
        # Next Up row in the Continue Watching pop-up (see update_next_up).
        self._nextup_lock = threading.Lock()
        self._nextup_last = 0.0          # when the last lookup started, 0 forces one
        self._nextup_thread = None
        self._nextup_items = []          # [{dbid, file}] as published (NEXTUP-LIBRARY)
        # Age filter (see update_age_command)
        self._accent_custom_seen = None  # last accent_custom value turned into a highlight
        self._tiles_seen = None          # last (toggles, addon, slots) the tiles were published from
        # KIDS-MODE: (master file stamp, profile, is master) last turned into flags
        self._profile_mode_seen = None
        # KIDS-MULTI: every Kids profile chosen in the master, as last read
        self._kids_profiles = []
        # PARENT-MODE: when Parent mode was first seen on, None while it is off
        self._parent_since = None
        # PARENT-MODE: Skin Settings has been open during this Parent mode
        self._parent_saw_settings = False
        # PARENT-MODE: this helper has seen Kids with master mode off
        self._parent_seen_locked = False
        # PROFILE-MODE: when this helper first saw the Profile button's lockout
        self._profile_switch_at = None
        # KIDS-FENCE: the last videos folder seen inside the fence, where a child is sent back to
        self._kids_last_path = ""
        self._tiles_shown = 0            # tiles Home is showing, from the last publish
        self._home_focus_checks = 0      # ticks update_home_focus still has to look
        self._startup_watch = self.STARTUP_WATCH_TICKS  # ticks update_startup_fallback still watches
        self._age_last_path = None       # Container.FolderPath last derived from
        # Cast strip on the full-screen info card (see update_playing_cast)
        # The lock makes "is this key still current?" + publish atomic, so a
        # worker that passed its staleness check can't interleave its slot
        # writes with the main loop blanking the strip.
        self._cast_lock = threading.Lock()
        self._cast_key = None       # identity of the item we last published cast for
        self._cast_thread = None
        self._cast_owed = False       # a lookup for _cast_key has not started yet
        self._info_cast_key = None  # same, for the video info dialog
        self._info_cast_thread = None
        self._info_cast_owed = False  # same, for the info dialog's item
        self._info_cast_names = []  # slot order, for cast_run clicks
        self._info_cast_dbtype = ""  # media type behind those slots, ditto
        # Playback-buffer labels: re-read once per skin-settings open
        self._cache_labels_fresh = False
        # OSD buffer readout (see update_buffer_stats)
        self._buffer_last = None      # last published buffer_detail string
        self._buffer_memsize = None   # filecache.memorysize, lazily re-read
        self._buffer_fullfile_last = None  # last published buffer_fullfile flag
        self._buffer_filesize = None  # (path, bytes) fetched off-loop, 0=unknown
        self._buffer_size_thread = None
        self._buffer_pct_last = None  # last published buffer_pct_label string
        # Per-movie "buffer entire file" switch (see _fullfile_worker)
        self._fullfile_thread = None
        self._fullfile_busy = False   # suppresses restore during the restart gap
        self._restore_tries = {}      # restore skin key -> failed attempts so far
        self._fullbuffer_ui_last = None  # last seen state of the OSD button setting
        # Video-nav state (see update_video_nav_state)
        self._nav_path = None        # last Container.FolderPath we acted on
        self._nav_genre = None       # last genre name published
        self._nav_sort_due = 0.0     # when to force the default sort (0 = idle)
        self._sort_want_ticks = 0    # ticks update_sort_direction has waited for a new method
        self._genre_names = {}       # (dbtype, genreid) -> genre label
        # DECADE-GENRES: (names, ticked) the picker slots hold; None when empty.
        self._genre_pick_state = None
        # DECADE-GENRES-FIX: (time, node asked for, its genres) of the last pick.
        self._genre_pending = None
        self._genre_fetched = set()  # dbtypes whose genre list we already pulled
        self._genre_thread = None
        self._genre_retry_at = 0.0   # no genre fetch before this time, set after a failure
        self._random_thread = None   # random pick worker (see update_random_command)
        # Queue end time (see update_queue_eta)
        self._queue_last = None      # last (finish, remaining) pair published
        # Settings backup (see update_settings_backup)
        self._backup_last_check = 0.0
        self._backup_mtime = -1.0    # settings.xml mtime at the last snapshot
        self._backup_age_published = False  # snapshot age shown since this start
        self._backup_thread = None
        # Lists (see update_lists): lists.json is read on first use
        self._lists_lock = threading.Lock()
        self._lists_io_lock = threading.Lock()   # one writer of lists.json at a time
        # The Lists screen's properties are written from the loop and from
        # the dialog thread; re-entrant because publishing the lists also
        # publishes the selected list's items.
        self._lists_pub_lock = threading.RLock()
        self._lists = None           # [{name, items:[record]}], None = not loaded
        self._lists_last = ""        # name of the list an item last went into
        self._lists_sel = 1          # 1-based list the Lists screen has selected
        # LISTS-SORT: the kept order, a LISTS_SORTS mode, "" = file order
        self._lists_sort_mode = ""
        # (row, monotonic deadline) while the Lists screen's cursor is being
        # moved after its list changed place, see _lists_follow
        self._lists_sel_hold = None
        self._lists_frozen = False   # saving refused, see _lists_set_aside
        # LISTS-ID-CHECK: every stored library id has been checked against
        # this box's library since the last load, see _lists_check_all
        self._lists_checked = False
        self._lists_sel_pub = None   # selection the right column currently shows
        # LISTS-TIMES: the minute (epoch // 60) the shown finish times were
        # counted from, None while none are shown; update_lists redraws
        # them when the clock moves on, see _list_item_times
        self._lists_times_minute = None
        # SLOT-LEAK: at the maximum, see _fav_slots_used
        self._lists_slots_used = self.LISTS_MAX   # Lists.N.* slots to clear past; starts at the maximum (SLOT-LEAK)
        # Remove Watched (see _lists_track_playback, _lists_drain_watched)
        self._lists_autoremove_any = False  # some list has the switch on
        self._lists_watched_q = deque()  # records seen watched, drained by the loop
        self._lists_playing = None   # what the tracker saw playing last tick
        self._lists_watch_ignore = {}  # (dbtype, dbid) -> expiry, service's own writes
        # Radarr (RADARR-REMOVE, see _radarr_remove_list): radarr.json is
        # read on first use
        self._radarr = None          # {url, key, dry_run}, None = not loaded
        # Sleep timer (see update_sleep_timer). Deliberately not persisted:
        # a timer has nothing to say once the box it was going to switch off
        # has been switched off.
        # time.monotonic() seconds, None = not armed. Monotonic because a box
        # with no clock battery steps its wall clock when the network time
        # arrives, and a deadline in wall clock time then fired at once or
        # ran late by the size of the step.
        self._sleep_deadline = None
        self._sleep_episodes = 0      # natural playback ends still to wait for, 0 = not in that mode
        # LISTS-TIME-SLEEP (07/11/2026): power down when the queue
        # runs out, the third mode, never with either of the other two.
        self._sleep_queue = False
        self._sleep_queue_check = None  # time.monotonic() the warning runs out, None = last item not ended
        self._sleep_queue_len = None    # Playlist.Length(video) of the queue, None = not seen yet
        self._sleep_queue_on_last = False  # the item playing at the last tick was the queue's last
        self._sleep_queue_stopped = False  # the viewer stopped the last item by hand
        self._sleep_queue_started = False  # Kodi announced a start while the warning ran
        # One lock for the timer's state, which three threads touch: the
        # loop, the dialog thread (the prompts, Port by Time) and Kodi's
        # notification thread (Player.OnStop). Reentrant, because arming
        # disarms first.
        self._sleep_lock = threading.RLock()
        self._sleep_fire_pending = False  # the last end arrived on the notification thread
        self._sleep_warned = False    # the one-minute toast has been shown
        self._sleep_published = ""    # countdown label currently on screen
        # START-BADGE, item 18 (see update_start_badge)
        self._badge_pending = False   # a video started, noted on the notification thread
        self._badge_until = None      # time.monotonic() the badge comes down, None = not up
        # SKIP-PILL, item 16 phase F (see update_skip_pill)
        self._skip_pending = False     # a video started, noted on the notification thread
        self._skip_lock = threading.Lock()
        self._skip_gen = 0             # bumped per start; older lookups and pills are dropped
        self._skip_items = None        # the item's media segments, None = none known
        self._skip_hidden = set()      # (start, end) of parts skipped or hidden this start
        self._skip_dialog = None       # the open pill, None = not up
        self._skip_shown = None        # the (start, end, kind) the open pill is for
        self._skip_opening = False     # a pill is being built on its thread
        self._skip_hold_until = 0.0    # monotonic time before which the pill is not reopened
        self._skip_show = None         # F2: (skip choice, card choice) of the show playing, None = defaults
        # NEXT-CARD, item 17 phase E1 (see update_next_card)
        self._card_pending = False    # a video started, noted on the notification thread
        self._card_lock = threading.Lock()
        self._card_gen = 0            # bumped per start; older lookups and cards are dropped
        self._card_next = None        # episode record the card offers, None = no card
        self._card_at = None          # play time in seconds the card goes up, None = not worked out
        self._card_done = False       # the card has gone up, or been turned away, for this start
        self._card_dialog = None      # the open card, None = not up
        # NEXT-CARD-SHOW, phase E2 (see _shows_load)
        self._shows = None            # the shows.json document, None = not read yet
        self._shows_stamp = None      # (size, mtime) of the file as read, None = no file
        self._shows_frozen = False    # a damaged file could not be set aside: never save
        self._shows_lock = threading.Lock()
        # SLOT-LEAK: at the maximum, see _fav_slots_used
        self._list_item_slots_used = self.LIST_ITEMS_MAX  # LI.N.* slots to clear past; starts at the maximum (SLOT-LEAK)
        # Seasonal themes (THEME-SEASON, see update_theme)
        self._theme_seen = None          # theme last logged
        self._theme_colours_ok = None    # colour set last confirmed in Kodi's setting
        self._theme_colours_at = 0.0     # monotonic time of that read
        self._theme_font_ok = None       # LOOK-FONT: font set last confirmed in Kodi's setting
        self._theme_font_at = 0.0        # monotonic time of that read
        self._theme_skin_ok = None       # LOOK-SELECTOR: texture theme last confirmed in Kodi's setting
        self._theme_skin_at = 0.0        # monotonic time of that read
        self._theme_reload_at = None     # LOOK-RELOAD: monotonic time of the last reload write
        self._theme_live_since = None    # monotonic time Functional went live, see note_live
        self._theme_motion_live = False  # bat and lightning timers are running
        self._crow_state = None          # None = no crow; else as in _crow_set
        self._crow_until = 0.0
        self._crow_leave_at = 0.0
        # Creatures (THEME-CREATURES, see _theme_motion): property name ->
        # (value, monotonic time it is done); next due time per kind.
        self._creatures = {}
        self._theme_next = {}
        self._intro_start = None         # monotonic start of the yearly build-up, None = not running
        self._intro_step = 0
        self._intro_level = 0
        self._season_seen = False        # this run has already met the season
        # Santa's sleigh (THEME-CHRISTMAS, see _theme_sleigh)
        self._sleigh = ("", 0.0)         # (state, monotonic time it ends)
        self._sleigh_next = 0.0          # next crossing due; 0 = not scheduled yet
        # both write Skin.Strings, which land in whichever skin is on screen:
        # under another skin they wait for the first live tick (_seed_bg_default)
        self._layout_seed_pending = xbmc.getSkinDir() != "skin.functional"
        if not self._layout_seed_pending:
            self._bootstrap_layout_defaults()
            self._migrate_bg_mode()
            self._migrate_declutter_split()
        # <summary>ABOUT-PAGE-51: when this helper started, as a short
        # date and a 24 hour clock like the backup row's, for the About page's Helper row. Shown,
        # never parsed.</summary>
        self._about_since = ("%s %s" % (time.strftime("%d/%m"), time.strftime("%H:%M"))).strip()
        _dlog("helper ready")

    def _migrate_bg_mode(self):
        """
        <summary>
        One-time migration to the unified bg_mode selector. Older setups
        had separate bg_slideshow_source + home_background which could clash;
        seed bg_mode from whichever was active so nothing changes for them.
        </summary>
        """
        if xbmc.getInfoLabel("Skin.String(bg_mode)"):
            return  # already on the new setting
        old_source = xbmc.getInfoLabel("Skin.String(bg_slideshow_source)")
        if old_source in ("recent", "random", "folder"):
            xbmc.executebuiltin("Skin.SetString(bg_mode,{0})".format(old_source))
            _dlog("migrated bg_mode <- slideshow source '{0}'".format(old_source))
        elif xbmc.getInfoLabel("Skin.String(home_background)"):
            xbmc.executebuiltin("Skin.SetString(bg_mode,image)")
            _dlog("migrated bg_mode <- static image")

    def _migrate_declutter_split(self):
        """
        <summary>
        DECLUTTER-SPLIT, 08/12/2026: one time carry over when Keep Background
        Captions stopped keeping the Add To List button and the previous and
        next buttons, which now have Keep rows of their own.
        </summary>
        <remarks>
        A box that kept the captions ticks both new rows, so nothing it shows
        changes until it chooses. The declutter_split marker is written
        whatever the captions setting, so a later tick of Keep Background
        Captions is never taken for an old setup.
        </remarks>
        """
        if xbmc.getInfoLabel("Skin.String(declutter_split)"):
            return
        if xbmc.getCondVisibility("Skin.HasSetting(declutter_keep_captions)"):
            xbmc.executebuiltin("Skin.SetBool(declutter_keep_addlist)")
            xbmc.executebuiltin("Skin.SetBool(declutter_keep_chevrons)")
            _dlog("declutter split: kept captions, so the button and chevrons are kept")
        _set_skin_string("declutter_split", "done")

    def _seed_bg_default(self):
        """
        <summary>
        BG-DEFAULT: on a fresh install, start the background on Recently
        Watched rather than Off, and the Gallery on the Compact poster shape
        (DEFAULT-COMPACT), once this skin is the live one.
        </summary>
        <remarks>
        The helper starts when the add-on is enabled, which on a zip install
        is while the previous skin is still on screen, and a Skin.SetString
        sent then lands in that skin's strings. So the seeding waits for a
        tick with skin.functional live, and runs once. Fresh means the
        clearance string was still empty before the bootstrap in __init__
        wrote it, as it has on every first run; when __init__ ran under
        another skin that read was of the wrong store, and this skin's
        store, which nothing has bootstrapped, is read here instead. An
        existing setup keeps whatever it had, Off included, because Off
        and never set are the same empty string. The legacy migration in
        _migrate_bg_mode ran first and wins if it set anything. When
        __init__ ran under another skin it held the clearance bootstrap,
        that migration and _migrate_declutter_split back, so none wrote
        into the other skin's strings, and all three run here instead, on
        this skin's store. A fresh install is seeded to Compact posters
        before bg_mode is looked at, so a mode the legacy migration set
        does not stop that seeding.
        </remarks>
        """
        if not self._bg_seed_pending:
            return
        if xbmc.getSkinDir() != "skin.functional":
            return
        self._bg_seed_pending = False
        fresh = self._bg_seed_fresh
        if self._bg_seed_skin != "skin.functional":
            fresh = not xbmc.getInfoLabel("Skin.String(infobar_clearance_top)")
        if getattr(self, "_layout_seed_pending", False):
            # __init__ ran under another skin and held these back; the read
            # of fresh above had to come first, since the bootstrap fills
            # the string it tests
            self._layout_seed_pending = False
            self._bootstrap_layout_defaults()
            self._migrate_bg_mode()
            self._migrate_declutter_split()
        if not fresh:
            return
        # DEFAULT-COMPACT, 08/12/2026: a fresh install starts the Gallery
        # on the Compact (2:3) poster shape; an existing box keeps its own.
        xbmc.executebuiltin("Skin.SetBool(compact_posters)")
        _dlog("fresh install: compact_posters seeded on")
        if xbmc.getInfoLabel("Skin.String(bg_mode)"):
            return
        _set_skin_string("bg_mode", "recent")
        _dlog("fresh install: bg_mode seeded to recent")

    def _bootstrap_layout_defaults(self):
        """
        <summary>
        Seed clearance Skin.Strings to a sane default if empty.
        Without this, $INFO[Skin.String(infobar_clearance_top)] in <top>/<bottom>
        substitutes to the empty string and Kodi rejects the panel layout.
        </summary>
        """
        for key in ("infobar_clearance_top", "infobar_clearance_bottom"):
            if not xbmc.getInfoLabel("Skin.String({0})".format(key)):
                xbmc.executebuiltin("Skin.SetString({0},{1})".format(
                    key, self.LAYOUT_DEFAULT_PX))

    # -- Kodi event hooks ---------------------------------------------------

    def onNotification(self, sender, method, data):  # noqa: N802 (Kodi API)
        """
        <summary>
        Kodi event hook: flag a refresh on library events, never query.
        </summary>
        <param name="sender">Event source, unused.</param>
        <param name="method">Event name, matched against LIB_EVENTS and DUP_EVENTS.</param>
        <param name="data">Event payload as JSON text: read for "added" on
        an update (DUP-ROW) and handed to the handlers below that want it.</param>
        <remarks>
        Runs on Kodi's notification thread, so it only resets the refresh
        timers and the genre cache and lets the loop do the work.
        DUP-ROW: a scan, a clean, a removal or a new item also notes the
        time, so update_widgets looks for duplicates again once it is quiet.
        </remarks>
        """
        if method in self.LIB_EVENTS:
            # Don't query here (this runs on Kodi's notification thread and
            # could block it), and don't even reset the timers here: a scan
            # announces one event per item, and acting on each one restarted
            # five stats queries, a background refetch and a next up lookup
            # per item. Note the time and let apply_library_events() act once
            # the burst has gone quiet.
            now = time.time()
            if not self._lib_event_first:
                self._lib_event_first = now
            self._lib_event_last = now
        if method in self.DUP_EVENTS or (method == "VideoLibrary.OnUpdate" and '"added"' in (data or "")):
            # DUP-ROW: only the time; update_widgets rescans once it is quiet.
            self._dups_event = time.time()
        if method == "VideoLibrary.OnUpdate" and self._lists_autoremove_any:
            self._lists_on_update(data)
        if method == "Player.OnStop":
            # Finishing an episode is exactly what moves a show along.
            self._nextup_last = 0.0
            self._sleep_on_stop(data)
        if method == "Player.OnAVStart":
            # START-BADGE: only a flag here; update_start_badge decides on the loop.
            self._badge_pending = True
            # NEXT-CARD: the same, update_next_card acts on the loop.
            self._card_pending = True
            # SKIP-PILL: the same, update_skip_pill acts on the loop.
            self._skip_pending = True
            # HIDE-CONTINUE: what started, for update_continue_watching to
            # bring back if it was hidden. Only the item, no lookup here.
            self._hidden_note_play(data)
        if method in ("Player.OnPlay", "Player.OnAVStart") and self._sleep_queue_check is not None:
            # LISTS-TIME-SLEEP: something started during the warning, so
            # somebody is there or the evening has moved on. Kodi's own
            # announcement, because Player.HasMedia can still read true for
            # a moment while the player that just ended closes down.
            self._sleep_queue_started = True

    # -- Handlers -----------------------------------------------------------

    LIB_EVENT_QUIET_SECS = 2.0   # act this long after the last library event
    LIB_EVENT_MAX_HOLD = 15.0    # but never hold a burst back longer than this

    def apply_library_events(self):
        """
        <summary>
        Turn a burst of library events into one refresh of everything that
        is derived from the library.
        </summary>
        <remarks>
        Fast tick, and a no-op unless onNotification has noted an event. The
        refresh happens once the events have been quiet for
        LIB_EVENT_QUIET_SECS, or LIB_EVENT_MAX_HOLD after the first one, so a
        long scan still moves the figures along instead of freezing them
        until it ends. Must run before the handlers whose timers it resets.
        </remarks>
        """
        first = self._lib_event_first
        if not first:
            return
        now = time.time()
        if ((now - self._lib_event_last) < self.LIB_EVENT_QUIET_SECS
                and (now - first) < self.LIB_EVENT_MAX_HOLD):
            return
        self._lib_event_first = 0.0
        self._stats_last_refresh = 0.0
        self._bg_last_fetch = 0.0
        # BG-FOLLOW: lists kept for the sources not on screen are stale too
        self._bg_cache.clear()
        # BG-LISTS: art or a watched date may have changed
        self._bg_lists_memo = {}
        self._nextup_last = 0.0
        # A scan can add or rename genres; let the next genre lookup re-pull
        # the list rather than label a node from a stale cache.
        self._genre_fetched = set()

    def maybe_refresh_stats(self):
        """
        <summary>
        Self-heal for the case where Skin.SetString didn't take on initial
        boot (e.g. service ran before skin finished activating). Called every
        loop tick, fast no-op when strings are populated and recent.
        </summary>
        <remarks>
        The actual library queries run on a daemon thread so that a slow or
        unreachable video DB can never stall the main loop (which is what
        kept background/ETA dead on the lounge box).
        </remarks>
        """
        # A refresh is already in flight, leave it be.
        if self._stats_thread is not None and self._stats_thread.is_alive():
            return

        now = time.time()
        need = (not xbmc.getInfoLabel("Skin.String(stat_movies_total)")
                or (now - self._stats_last_refresh) >= self.STATS_REFRESH_SECS)
        if not need:
            return

        self._stats_last_refresh = now
        self._stats_thread = threading.Thread(
            target=self._stats_worker, name="functional-stats", daemon=True)
        self._stats_thread.start()

    def _stats_worker(self):
        """
        <summary>
        Daemon thread body: refresh the library statistics, logging any failure instead of dying.
        </summary>
        """
        try:
            self.update_library_stats()
        except Exception:  # noqa: BLE001
            _dlog("stats worker failed:\n{0}".format(traceback.format_exc()),
                  xbmc.LOGERROR)

    def update_library_stats(self):
        """
        <summary>
        Count movies / TV shows / episodes and store into skin strings.
        </summary>
        """
        _dlog("stats: querying library…")
        unwatched_filter = {
            "filter": {"field": "playcount", "operator": "is", "value": "0"}
        }

        movies_total = _count("VideoLibrary.GetMovies")
        movies_unwatched = _count("VideoLibrary.GetMovies", unwatched_filter)
        movies_watched = max(0, (movies_total or 0) - (movies_unwatched or 0))

        tvshows_total = _count("VideoLibrary.GetTVShows")
        # tvshows have no per-show playcount filter semantics worth using:
        # numwatched=0 ("no episode watched") matches the side-menu filters.
        tvshows_unwatched = _count("VideoLibrary.GetTVShows", {
            "filter": {"field": "numwatched", "operator": "is", "value": "0"}
        })
        episodes_total = _count("VideoLibrary.GetEpisodes")

        if None in (movies_total, movies_unwatched, tvshows_total,
                    tvshows_unwatched, episodes_total):
            # A failed query must not put zeros on Home. Keep what is shown
            # and let the thirty second timer try again.
            _dlog("stats: a library query failed, keeping the last figures",
                  xbmc.LOGWARNING)
            return

        _set_skin_string("stat_movies_total", str(movies_total))
        _set_skin_string("stat_movies_watched", str(movies_watched))
        _set_skin_string("stat_movies_unwatched", str(movies_unwatched))
        _set_skin_string("stat_tvshows_total", str(tvshows_total))
        _set_skin_string("stat_tvshows_unwatched", str(tvshows_unwatched))
        _set_skin_string("stat_episodes_total", str(episodes_total))

        _dlog(
            "stats: movies={0} ({1} unwatched) tvshows={2} ({3} unwatched) "
            "episodes={4}".format(
                movies_total, movies_unwatched,
                tvshows_total, tvshows_unwatched, episodes_total,
            )
        )

    def update_focused_eta(self):
        """
        <summary>
        If a video-library window is active and the focused item has a duration,
        compute the wall-clock finish time and stash it as a Home window property.
        Otherwise clear the property.
        </summary>
        """
        # Only meaningful when in a video window with a list (library or files)
        in_video_window = xbmc.getCondVisibility(
            "Window.IsActive(videos)"
        )
        if not in_video_window:
            self._set_eta("")
            return

        # Duration(secs) is unambiguous; the bare label formats sub-hour items
        # as MM:SS, which is indistinguishable from H:MM after the fact.
        duration_str = xbmc.getInfoLabel("ListItem.Duration(secs)")
        try:
            seconds = int(duration_str)
        except (ValueError, TypeError):
            duration_str = xbmc.getInfoLabel("ListItem.Duration")
            seconds = _parse_duration_to_seconds(duration_str)
        if seconds <= 0:
            # Log the raw duration once per distinct value so we can see why
            # an item yields no end time (empty? unexpected format?).
            if duration_str != getattr(self, "_last_dur_dbg", None):
                self._last_dur_dbg = duration_str
                _dlog("eta: no end time, ListItem.Duration={0!r} parsed={1}s".format(
                    duration_str, seconds))
            self._set_eta("")
            return

        finish_str = time.strftime("%H:%M", time.localtime(time.time() + seconds))
        self._set_eta(finish_str)

    def _set_eta(self, value):
        """
        <summary>
        Publish the focused item's finish time as a Home property, skipping unchanged values.
        </summary>
        <param name="value">Clock string such as 23:42, or empty to clear.</param>
        """
        if value == self._last_eta:
            return
        self._last_eta = value
        _set_home_property("focused_finish_time", value)
        if value:
            _dlog("eta set: ends at {0}".format(value), xbmc.LOGDEBUG)

    # ---- Media age --------------------------------------------------------
    # "31 years old" alongside the release year on the two info screens.
    # Kodi's XML has no arithmetic, so the subtraction happens here and the
    # skin is handed a finished label it can drop straight into a row.

    # Kodi window name for DialogFullScreenInfo (window id 12006), the card
    # the info key raises during playback.
    FS_INFO_DIALOG = "fullscreeninfo"

    # A four-digit year standing on its own, so it also survives being dug
    # out of a formatted date. Premiered/FirstAired come back through the
    # user's regional date format ("02/03/2014" on en_GB, "3/2/2014" on
    # en_US), which is why only the year is taken from them and the age is
    # a plain year difference rather than exact-date arithmetic: month and
    # day cannot be told apart reliably across those formats.
    YEAR_RE = re.compile(r"(?<!\d)(\d{4})(?!\d)")
    YEAR_MIN = 1870  # pre-cinema, so anything below it is junk, not a film
    YEAR_MAX = 2200

    def update_media_age(self):
        """
        <summary>
        Publish info_age_label and playing_age_label on Home: how old the
        video info dialog's item and the playing item are, in whole years.
        </summary>
        <remarks>
        Both are empty unless the screen that uses them is actually open, so
        a stale age can never surface on a later item, and empty throughout
        when Skin.HasSetting(hide_media_age) is on. Gating here rather than
        in the XML keeps it one switch: the skin's rows use the plain
        "prefix only when non-empty" $INFO form and need no extra condition.
        </remarks>
        """
        if xbmc.getCondVisibility("Skin.HasSetting(hide_media_age)"):
            self._set_age("info_age_label", "")
            self._set_age("playing_age_label", "")
            return

        if xbmc.getCondVisibility("Window.IsActive({0})".format(self.INFO_DIALOG)):
            # Year first: it is already a bare number. The dates are the
            # fallback for episodes, whose year Kodi fills from first aired
            # but which plugin listings sometimes leave unset.
            self._set_age("info_age_label", self._age_label(
                xbmc.getInfoLabel("ListItem.Year"),
                xbmc.getInfoLabel("ListItem.Premiered"),
                xbmc.getInfoLabel("ListItem.FirstAired")))
        else:
            self._set_age("info_age_label", "")

        if xbmc.getCondVisibility("Window.IsActive({0})".format(self.FS_INFO_DIALOG)):
            self._set_age("playing_age_label", self._age_label(
                xbmc.getInfoLabel("VideoPlayer.Year"),
                xbmc.getInfoLabel("VideoPlayer.Premiered")))
        else:
            self._set_age("playing_age_label", "")

    def _set_age(self, key, value):
        """
        <summary>Publish an age label, skipping unchanged values.</summary>
        <param name="key">Home property name.</param>
        <param name="value">Finished label, or empty to clear.</param>
        <remarks>
        This runs every tick while a card is open, and redundant
        Window(home) writes are implicated in the crashes behind
        _set_bg_props, so nothing is written unless it actually changed.
        </remarks>
        """
        if self._age_last.get(key) == value:
            return
        self._age_last[key] = value
        _set_home_property(key, value)
        if value:
            _dlog("age: {0} = {1}".format(key, value), xbmc.LOGDEBUG)

    @classmethod
    def _age_label(cls, *sources):
        """
        <summary>
        "31 years old" for the first source that carries a usable year.
        </summary>
        <param name="sources">Infolabel values to try, best first.</param>
        <returns>The label, or empty when the age is unknown or under a year.</returns>
        <remarks>
        Under a year is deliberately empty rather than "0 years old": a row
        that says nothing about this year's releases stays clean, and that
        is the whole point of the feature.
        </remarks>
        """
        year = cls._year_of(*sources)
        if year is None:
            return ""
        years = time.localtime().tm_year - year
        if years < 1:
            return ""
        if years == 1:
            return _L(31382)
        return _L(31381).format(years)

    @classmethod
    def _year_of(cls, *sources):
        """
        <summary>First plausible four-digit year across the given strings.</summary>
        <param name="sources">Infolabel values to try, best first.</param>
        <returns>The year as an int, or None when none of them held one.</returns>
        """
        for text in sources:
            for match in cls.YEAR_RE.finditer(text or ""):
                year = int(match.group(1))
                if cls.YEAR_MIN <= year <= cls.YEAR_MAX:
                    return year
        return None

    def update_focused_age(self):
        """
        <summary>
        Publish focused_age_label on Home: how old the focused list item is,
        in whole years, for the info bar of the video windows.
        </summary>
        <remarks>
        The third age after the two in update_media_age, and the one that
        runs on every focus change rather than while a card is open, so it
        is kept cheap: nothing is computed unless the item's year sources
        differ from the last tick, and the label is built from the same
        _age_label and _year_of helpers so the three ages can never
        disagree. The latch key also carries the current year, so a title
        that stays focused across midnight on New Year's Eve re-ages.

        Gated on Skin.HasSetting(show_age), the toggle in the info bar's
        visible fields, and on Window.IsActive(videos) like the finish time.
        It deliberately ignores hide_media_age: that switch belongs to the
        info screens, and a list field that silently obeyed it too would
        look broken from the visible fields page. Cleared, not left stale,
        whenever either gate closes.

        The year sources are the same three as the info dialog, in the same
        order, for the same reason: Year is a bare number, and the dates are
        only a fallback because they arrive in the user's regional format
        and only their four digit year can be trusted (see YEAR_RE).
        </remarks>
        """
        if (not xbmc.getCondVisibility("Skin.HasSetting(show_age)")
                or not xbmc.getCondVisibility("Window.IsActive(videos)")):
            self._focused_age_key = None
            self._set_age("focused_age_label", "")
            return

        sources = (
            xbmc.getInfoLabel("ListItem.Year"),
            xbmc.getInfoLabel("ListItem.Premiered"),
            xbmc.getInfoLabel("ListItem.FirstAired"),
        )
        key = sources + (time.localtime().tm_year,)
        if key == self._focused_age_key:
            return
        self._focused_age_key = key
        self._set_age("focused_age_label", self._age_label(*sources))

    # ---- Queue end time ---------------------------------------------------
    # The queue header could already show the total running time, which is a
    # duration, not an answer: "5h 40m" still needs the clock and some mental
    # arithmetic. These publish the answer itself, the wall-clock time the
    # LAST item in the queue finishes, counting only what is left of the item
    # playing now.

    QUEUE_IDS = {"video": 1, "music": 0}  # JSON-RPC playlist ids

    def update_queue_eta(self):
        """
        <summary>
        Publish Home properties queue_finish_time ("23:42") and
        queue_remaining ("3h 12m") for the queue window's header.
        </summary>
        <remarks>
        Only runs while a playlist window is up, so the Playlist.GetItems
        query costs nothing the rest of the time. Cleared on the way out so a
        stale end time can never outlive the screen that shows it.
        </remarks>
        """
        if xbmc.getCondVisibility("Window.IsActive(videoplaylist)"):
            kind = "video"
        elif xbmc.getCondVisibility("Window.IsActive(musicplaylist)"):
            kind = "music"
        else:
            if self._queue_last is not None:
                self._queue_last = None
                _set_home_property("queue_finish_time", "")
                _set_home_property("queue_remaining", "")
            return

        remaining = self._queue_remaining_secs(kind)
        if remaining <= 0:
            published = ("", "")
        else:
            published = (
                time.strftime("%H:%M", time.localtime(time.time() + remaining)),
                self._fmt_secs(remaining))
        if published != self._queue_last:
            self._queue_last = published
            _set_home_property("queue_finish_time", published[0])
            _set_home_property("queue_remaining", published[1])

    def _queue_remaining_secs(self, kind):
        """
        <summary>
        Seconds of playback left in the whole queue, 0 if that's unknowable.
        </summary>
        <param name="kind">"video" or "music", picking the playlist and the length field (video items carry runtime, music items duration).</param>
        <remarks>
        What's left of the item playing now plus the full length of every
        item after it. With nothing playing the queue hasn't started, so the
        whole list counts. Items with no known length (a stream, an unscraped
        file) contribute nothing rather than blocking the total: an end time
        that is slightly early beats no end time at all.
        </remarks>
        """
        playlist_id = self.QUEUE_IDS[kind]
        field = "runtime" if kind == "video" else "duration"
        resp = _jsonrpc("Playlist.GetItems", {
            "playlistid": playlist_id,
            "properties": [field],
            "limits": {"start": 0, "end": self.QUEUE_MAX_ITEMS}})
        items = ((resp or {}).get("result") or {}).get("items") or []
        if not items:
            return 0

        # Where we are, and how much of the current item is left.
        position, current_left = -1, 0
        # Kodi reports the music player's type as "audio", not "music". The
        # old test compared against "music", never matched, and counted the
        # whole queue from the top however far through it playback was.
        player_type = "audio" if kind == "music" else kind
        players = (_jsonrpc("Player.GetActivePlayers").get("result") or [])
        pid = next((p.get("playerid") for p in players
                    if p.get("type") == player_type), None)
        if pid is not None:
            props = ((_jsonrpc("Player.GetProperties", {
                "playerid": pid,
                "properties": ["position", "time", "totaltime"]})
                .get("result")) or {})
            # position is 0-based here; -1 means the player isn't running the
            # playlist (a one-off play), in which case treat the queue as
            # not yet started.
            position = props.get("position", -1)
            if position is None:
                position = -1
            current_left = max(0, self._hms(props.get("totaltime"))
                               - self._hms(props.get("time")))

        total = current_left if position >= 0 else 0
        for item in items[position + 1:]:
            try:
                total += max(0, int(item.get(field) or 0))
            except (TypeError, ValueError):
                continue
        return total

    @staticmethod
    def _hms(block):
        """
        <summary>
        Seconds from a JSON-RPC {hours, minutes, seconds} time block.
        </summary>
        """
        block = block or {}
        return (int(block.get("hours") or 0) * 3600
                + int(block.get("minutes") or 0) * 60
                + int(block.get("seconds") or 0))

    def update_playing_cast(self):
        """
        <summary>
        Publish the playing item's cast as Home properties for the
        full-screen info card (the "i" screen during playback):
            Cast.Count
            Cast.<n>.Name / .Role / .Thumb   for n = 1..CAST_MAX
        </summary>
        <remarks>
        There is no cast list for the *playing* item: VideoPlayer.Cast is a
        flat comma-joined string with no portraits. So resolve it ourselves.
        (The info dialog nominally has one, control 50, but we don't use it
        there either, see update_info_cast.)

        The lookup only runs when the playing item changes, and on a daemon
        thread, so a slow video DB can't stall the main loop.
        </remarks>
        """
        if not xbmc.getCondVisibility("Player.HasVideo"):
            if self._cast_key is not None:
                with self._cast_lock:
                    self._cast_key = None
                    self._cast_owed = False
                    self._publish_cast([])
            return

        # Path alone isn't enough: a stacked/playlist item can keep the same
        # path across parts, and PVR channels reuse one path for every show.
        key = "{0}|{1}".format(xbmc.getInfoLabel("Player.FilenameAndPath"),
                               xbmc.getInfoLabel("VideoPlayer.Title"))
        if key != self._cast_key:
            with self._cast_lock:
                self._cast_key = key
                # Blank the strip immediately so the previous item's actors
                # don't linger on the info card while the new lookup runs.
                self._publish_cast([])
            self._cast_owed = True
        if not self._cast_owed:
            return
        # The key is advanced BEFORE this check, not after it. A worker still
        # blocked on the previous item then fails its own staleness check
        # and drops its late result instead of painting the old actors over
        # the new title; the lookup this item is owed starts on the first
        # tick after that worker has finished.
        if self._cast_thread is not None and self._cast_thread.is_alive():
            return
        self._cast_owed = False
        self._cast_thread = threading.Thread(
            target=self._cast_worker, args=(key,),
            name="functional-cast", daemon=True)
        self._cast_thread.start()

    def _cast_worker(self, key):
        """
        <summary>
        Daemon thread body: fetch the playing item's cast and publish it if the item is still current.
        </summary>
        <param name="key">Identity of the item this fetch was started for.</param>
        <remarks>
        On failure the key is cleared under the lock so the next tick retries
        rather than leaving the strip blank until the item changes. A key that
        no longer matches means the item moved on, so nothing is published.
        </remarks>
        """
        try:
            cast = self._fetch_playing_cast()
        except Exception:  # noqa: BLE001
            _dlog("cast worker failed:\n{0}".format(traceback.format_exc()),
                  xbmc.LOGERROR)
            # Un-latch so the next tick retries; leaving the key set would
            # turn one transient JSON-RPC hiccup into "no cast until the
            # item changes". Under the lock like every other key write.
            with self._cast_lock:
                if key == self._cast_key:
                    self._cast_key = None
            return
        # The item may have moved on while we were querying; don't stamp
        # stale actors over the new one's.
        with self._cast_lock:
            if key != self._cast_key:
                return
            self._publish_cast(cast)

    @staticmethod
    def _fetch_playing_cast():
        """
        <summary>
        [{name, role, thumbnail}, ...] for the active video player.
        </summary>
        """
        players = (_jsonrpc("Player.GetActivePlayers").get("result") or [])
        pid = None
        for p in players:
            if p.get("type") == "video":
                pid = p.get("playerid")
                break
        if pid is None:
            return []
        resp = _jsonrpc("Player.GetItem",
                        {"playerid": pid, "properties": ["cast"]})
        item = ((resp or {}).get("result") or {}).get("item") or {}
        return item.get("cast") or []

    def _publish_cast(self, cast, prefix="Cast", reset=False):
        """
        <summary>
        Write <prefix>.Count and <prefix>.<n>.Name/.Role/.Thumb on Home.
        Two namespaces share this: "Cast" for the playing item (full-screen
        info card) and "InfoCast" for the video info dialog's item.
        </summary>
        <remarks>
        reset=True clears Count instead of writing "0". The distinction
        matters to the skin: Count=="0" means "lookup finished, genuinely no
        cast" (show the no-cast label), empty means "no lookup yet / in
        flight" (show nothing). Gating the label on a Name property instead
        made it flash on every dialog open until the worker had published.

        Callers must hold self._cast_lock: the ~25 property writes here are
        not atomic, so unsynchronised worker/main-loop publishes interleave.
        </remarks>
        """
        win = _home_window()
        shown = cast[:self.CAST_MAX]
        if reset:
            win.clearProperty("%s.Count" % prefix)
        else:
            win.setProperty("%s.Count" % prefix, str(len(shown)))
        for i in range(self.CAST_MAX):
            n = i + 1
            if i < len(shown):
                member = shown[i] or {}
                win.setProperty("%s.%d.Name" % (prefix, n), member.get("name") or "")
                win.setProperty("%s.%d.Role" % (prefix, n), member.get("role") or "")
                win.setProperty("%s.%d.Thumb" % (prefix, n), member.get("thumbnail") or "")
            else:
                win.clearProperty("%s.%d.Name" % (prefix, n))
                win.clearProperty("%s.%d.Role" % (prefix, n))
                win.clearProperty("%s.%d.Thumb" % (prefix, n))
        _dlog("{0}: published {1} actor(s)".format(prefix, len(shown)))

    # Kodi window name for DialogVideoInfo (window id 12003).
    INFO_DIALOG = "movieinformation"

    def update_info_cast(self):
        """
        <summary>
        Publish the info dialog's item cast as InfoCast.* Home properties.
        </summary>
        <remarks>
        DialogVideoInfo does have a built-in cast list (control 50) and binding
        a skin list to it is the documented route, but it stayed stubbornly
        empty here across two attempts. Rather than keep guessing at why, this
        reuses the mechanism that demonstrably works for the playback card:
        resolve the cast ourselves and hand the skin plain properties, which
        the dialog renders as fixed slots. No container in that window also
        means no ambiguity about what a bare ListItem.* resolves against.
        </remarks>
        """
        if xbmc.getCondVisibility("Window.IsActive(%d)" % self.ACTOR_PAGE):
            # ACTOR-PAGE-FIX: the actor page sits over the info screen and a
            # bare ListItem then names the page's focused title, not the info
            # screen's; hold everything as it is until the page closes.
            return
        if not xbmc.getCondVisibility("Window.IsActive({0})".format(self.INFO_DIALOG)):
            if self._info_cast_key is not None:
                with self._cast_lock:
                    self._info_cast_key = None
                    self._info_cast_owed = False
                    self._info_cast_names = []
                    self._info_cast_dbtype = ""
                    self._publish_cast([], prefix="InfoCast", reset=True)
            return

        dbtype = xbmc.getInfoLabel("ListItem.DBType")
        dbid = xbmc.getInfoLabel("ListItem.DBID")
        key = "{0}|{1}|{2}".format(dbtype, dbid, xbmc.getInfoLabel("ListItem.Title"))
        if key != self._info_cast_key:
            with self._cast_lock:
                self._info_cast_key = key
                self._publish_cast([], prefix="InfoCast", reset=True)
            self._info_cast_owed = True
        if not self._info_cast_owed:
            return
        # Key first, busy check second, for the reason given in
        # update_playing_cast: a late worker must lose its staleness check.
        if self._info_cast_thread is not None and self._info_cast_thread.is_alive():
            return
        self._info_cast_owed = False
        cast_and_role = xbmc.getInfoLabel("ListItem.CastAndRole")
        self._info_cast_thread = threading.Thread(
            target=self._info_cast_worker, args=(key, dbtype, dbid, cast_and_role),
            name="functional-info-cast", daemon=True)
        self._info_cast_thread.start()

    def _info_cast_worker(self, key, dbtype, dbid, cast_and_role):
        """
        <summary>
        Daemon thread body: fetch the info dialog's cast and publish it as
        InfoCast properties if the dialog's item is still current.
        </summary>
        <param name="key">Identity of the item this fetch was started for.</param>
        <param name="dbtype">Media type behind the dialog, such as movie.</param>
        <param name="dbid">Library id, or nothing for a non-library item.</param>
        <param name="cast_and_role">ListItem.CastAndRole text, the fallback when the library returns no cast.</param>
        <remarks>
        Also records the slot order and media type so a click on a portrait can
        be resolved. Failure clears the key under the lock so the next tick retries.
        </remarks>
        """
        try:
            cast = self._fetch_library_cast(dbtype, dbid)
            # Non-library items (plugin:// listings, PVR recordings) have no
            # DBID to look up, but the dialog's info tag still carries names:
            # ListItem.CastAndRole is "Name as Role" lines. No portraits that
            # way (DefaultActor.png fills in), but names beat a false
            # "no cast information".
            if not cast:
                cast = self._parse_cast_and_role(cast_and_role)
        except Exception:  # noqa: BLE001
            _dlog("info-cast worker failed:\n{0}".format(traceback.format_exc()),
                  xbmc.LOGERROR)
            # Un-latch so the next tick retries (see _cast_worker).
            with self._cast_lock:
                if key == self._info_cast_key:
                    self._info_cast_key = None
            return
        with self._cast_lock:
            if key != self._info_cast_key:
                return
            _dlog("info-cast: {0} {1} -> {2} actor(s)".format(dbtype, dbid, len(cast)))
            self._info_cast_names = [(m or {}).get("name") or ""
                                     for m in cast[:self.CAST_MAX]]
            self._info_cast_dbtype = (dbtype or "").lower()
            self._publish_cast(cast, prefix="InfoCast")

    @staticmethod
    def _parse_cast_and_role(text):
        """
        <summary>
        ListItem.CastAndRole -> [{name, role}]. One actor per line,
        "Name as Role", where 'as' is Kodi's localised string 20347 ("als",
        "como", ... on non-English UIs), so split on that, not a literal.
        </summary>
        """
        separator = " {0} ".format(xbmc.getLocalizedString(20347) or "as")
        cast = []
        for line in (text or "").splitlines():
            line = line.strip()
            if not line:
                continue
            name, _, role = line.partition(separator)
            cast.append({"name": name.strip(), "role": role.strip()})
        return cast

    # dbtype -> (JSON-RPC method, id parameter name)
    CAST_LOOKUPS = {
        "movie": ("VideoLibrary.GetMovieDetails", "movieid"),
        "tvshow": ("VideoLibrary.GetTVShowDetails", "tvshowid"),
        "episode": ("VideoLibrary.GetEpisodeDetails", "episodeid"),
        # No musicvideo entry: cast isn't a Video.Fields.MusicVideo member
        # (music videos carry "artist"), so asking for it is Invalid params.
        # The CastAndRole fallback covers whatever their info tag holds.
    }

    @classmethod
    def _fetch_library_cast(cls, dbtype, dbid):
        """
        <summary>
        [{name, role, thumbnail}, ...] for a library item, or [].
        </summary>
        """
        lookup = cls.CAST_LOOKUPS.get((dbtype or "").lower())
        if not lookup:
            return []
        try:
            numeric_id = int(dbid)
        except (TypeError, ValueError):
            return []
        method, id_param = lookup
        resp = _jsonrpc(method, {id_param: numeric_id, "properties": ["cast"]})
        result = (resp or {}).get("result") or {}
        # The details key is the dbtype ("moviedetails", "episodedetails", ...).
        for value in result.values():
            if isinstance(value, dict) and "cast" in value:
                return value.get("cast") or []
        return []

    # ---- SHOW-PLAY, item 32 phase L (15/11/2026) ----------------------------
    # <summary>
    # Kodi's library window opens a show on OK itself and a skin cannot
    # change that, so the play choices live in the show's hold menu: one
    # row, Play This Show, which asks Next Unwatched Episode, From the First
    # Episode or Add to the Queue. With the switch off the row never shows
    # and nothing here runs.
    # </summary>

    VIDEO_PLAYLIST = 1

    def update_show_command(self):
        """<summary>Fast ticker: answer show_command, "pick:TVSHOWID", with the choice in the dialog slot.</summary>"""
        cmd = self._take_command("show_command")
        if not cmd.startswith("pick:"):
            return
        show_id = self._safe_int(cmd[5:], 0)
        if show_id <= 0:
            return
        title = _home_window().getProperty("show_play_title")
        self._spawn_dialog(lambda: self._show_play_pick(show_id, title))

    def _show_play_pick(self, show_id, title):
        """
        <summary>Ask which way to play a show, then do it. Runs in the dialog slot.</summary>
        <param name="show_id">The show's library id.</param>
        <param name="title">The show's name for the question's heading.</param>
        <remarks>
        SHOW-PLAY-FIX (review of 15/11/2026): the show's episodes are read
        from the library first, in season and episode order with specials
        left out as Next Up does, and the queue is touched only once there
        is something to play, so a show with none leaves the queue as it
        was. They go into the queue by episode id in one call, never by
        walking the show's folder, which could add an All Seasons copy.
        Next and first clear the queue first, as Kodi's own Play does;
        Add to the Queue appends and starts nothing. Next resumes a part
        watched episode.
        </remarks>
        """
        heading = title or _L(31957)
        dialog = xbmcgui.Dialog()
        choice = dialog.select(heading, [_L(31958), _L(31959), _L(31960)])
        if choice < 0:
            return
        mode = SHOW_PLAY_CHOICES[choice]
        resp = _jsonrpc("VideoLibrary.GetEpisodes", {
            "tvshowid": show_id, "properties": ["season", "episode", "playcount"],
            "sort": {"method": "episode", "order": "ascending"}})
        episodes = sorted(
            [e for e in ((resp or {}).get("result") or {}).get("episodes") or []
             if int(e.get("season") or 0) > 0 and e.get("episodeid")],
            key=lambda e: (int(e.get("season") or 0), int(e.get("episode") or 0)))
        if not episodes:
            dialog.notification(heading, _L(31975), xbmcgui.NOTIFICATION_INFO)
            _dlog("show play: show %d has no episodes to play" % show_id)
            return
        position = None
        if mode != "queue":
            position = show_start_index(episodes, mode)
            if position is None:
                dialog.notification(heading, _L(31962), xbmcgui.NOTIFICATION_INFO)
                _dlog("show play: show %d all watched" % show_id)
                return
        playlist = {"playlistid": self.VIDEO_PLAYLIST}
        if mode != "queue":
            _jsonrpc("Playlist.Clear", playlist)
        added = _jsonrpc("Playlist.Add", dict(playlist, item=[
            {"episodeid": e["episodeid"]} for e in episodes]))
        if (added or {}).get("result") != "OK":
            dialog.notification(heading, _L(31976), xbmcgui.NOTIFICATION_WARNING)
            _dlog("show play: queueing show %d failed: %r" % (show_id, added))
            return
        if mode == "queue":
            dialog.notification(heading, _L(31961), xbmcgui.NOTIFICATION_INFO)
            _dlog("show play: queued show %d, %d episodes" % (show_id, len(episodes)))
            return
        _jsonrpc("Player.Open", {"item": {"playlistid": self.VIDEO_PLAYLIST, "position": position},
                                 "options": {"resume": mode == "next"}})
        _dlog("show play: show %d %s from position %d of %d" % (show_id, mode, position, len(episodes)))

    def update_cast_command(self):
        """
        <summary>
        Handle a click on a cast portrait in the video info dialog.
        </summary>
        <remarks>
        The skin can't launch this itself: the target is a smart-playlist URL
        whose JSON is full of commas and double quotes, and Kodi splits
        builtin arguments on commas. So the skin just writes the slot number
        to Skin.String(cast_run) (same pattern as fav_run) and the escaping
        happens here. With Skin.HasSetting(actor_page) on (ACTOR-PAGE, item
        30) the click opens the actor page over the info screen instead, see
        _open_actor_page; with it off this is exactly as it was.
        </remarks>
        """
        run = self._take_command("cast_run")
        if not run:
            return
        try:
            idx = int(run) - 1
        except ValueError:
            return
        if not (0 <= idx < len(self._info_cast_names)):
            return
        name = self._info_cast_names[idx]
        if not name:
            return
        if xbmc.getCondVisibility("Skin.HasSetting(actor_page)"):
            self._open_actor_page(name, idx + 1)
            return

        # Match the list to where the click came from: an actor opened from a
        # TV show or episode gets their shows, anything else their movies.
        if self._info_cast_dbtype in ("tvshow", "season", "episode"):
            rule_type, base = "tvshows", "videodb://tvshows/titles/"
        else:
            rule_type, base = "movies", "videodb://movies/titles/"
        rule = {"type": rule_type,
                "rules": {"and": [{"field": "actor", "operator": "is",
                                   "value": [name]}]}}
        # Percent encoded, as the age and search filters do: a raw JSON
        # value containing an ampersand ("Ant & Dec") cut the URL's options
        # short and opened the unfiltered library, and a name with a double
        # quote in it broke the builtin's own quoting.
        url = base + "?xsp=" + urllib.parse.quote(
            json.dumps(rule, separators=(",", ":")))
        command = 'ActivateWindow(Videos,"{0}",return)'.format(url)
        _dlog("cast: opening {0} with {1} -> {2}".format(rule_type, name, command))
        xbmc.executebuiltin("Dialog.Close({0},true)".format(self.INFO_DIALOG))
        xbmc.executebuiltin(command)

    ACTOR_PAGE = 1156             # Custom_1156_Actor.xml, a dialog

    def _open_actor_page(self, name, slot):
        """
        <summary>
        ACTOR-PAGE, item 30 phase M (13/11/2026): open the actor page over the
        info screen for one cast member.
        </summary>
        <param name="name">The actor's name as the cast strip has it.</param>
        <param name="slot">The cast slot clicked, 1 based, for the photo.</param>
        <remarks>
        The page is a dialog over the info screen, so Back closes it and the
        viewer is on the title they came from, which the plain library list
        (the switch off) cannot do. Its two rows are library rows read through
        videodb paths, every film and every show the actor is credited in;
        each row sorts newest first on its own content tag. The photo is the
        one the cast strip already shows.
        </remarks>
        """
        win = _home_window()
        rule = {"and": [{"field": "actor", "operator": "is", "value": [name]}]}
        win.setProperty("ActorName", name)
        win.setProperty("ActorThumb", win.getProperty("InfoCast.%d.Thumb" % slot))
        win.setProperty("ActorFilmsPath", videodb_url("movies", rule, "year", "descending"))
        win.setProperty("ActorShowsPath", videodb_url("tvshows", rule, "year", "descending"))
        _dlog("cast: actor page for %s" % name)
        xbmc.executebuiltin("ActivateWindow(%d)" % self.ACTOR_PAGE)

    # ---- Playback buffer (Kodi filecache.* settings) ----------------------
    # Preset values below were read back from a live Kodi 21.3 via
    # Settings.GetSettings: they must be members of Kodi's own options lists
    # (memorysize in MB, readfactor x100 with 0 = adaptive) or SetSettingValue
    # rejects them.

    # 0 = Kodi's "cache entire file on disk storage": no size cap, so pausing
    # can buffer a whole 80 GB remux over a slow link. Needs the file's size
    # free on disk and hammers SSDs, hence last in the cycle, opt-in.
    CACHE_MEM_PRESETS = (20, 64, 128, 256, 512, 1024, 0)   # MB
    CACHE_RF_PRESETS = (0, 200, 400, 1000, 2000, 5000)  # x100, 0 = adaptive
    CACHE_MODE_PRESETS = (4, 2, 0, 1, 3)
    CACHE_DEFAULTS = {"filecache.buffermode": 4,
                      "filecache.memorysize": 20,
                      "filecache.readfactor": 400}
    # filecache.buffermode value to its strings.po id; resolved at use, not
    # here, because strings are only readable once the skin is loaded.
    CACHE_MODE_LABELS = {4: 31445, 2: 31446, 0: 31447, 1: 31448, 3: 31449}

    @staticmethod
    def _get_setting(setting_id):
        """
        <summary>
        Read one Kodi setting by id over JSON-RPC.
        </summary>
        <param name="setting_id">Kodi setting id, such as filecache.memorysize.</param>
        <returns>The setting's value, or None on any error.</returns>
        """
        resp = _jsonrpc("Settings.GetSettingValue", {"setting": setting_id})
        return ((resp or {}).get("result") or {}).get("value")

    @staticmethod
    def _set_setting(setting_id, value):
        """
        <summary>
        Write one Kodi setting by id over JSON-RPC.
        </summary>
        <param name="setting_id">Kodi setting id.</param>
        <param name="value">New value, in the type the setting expects.</param>
        <returns>
        True when Kodi accepted the value. A value outside the setting's own
        options list is refused, and callers that remember "the old value"
        somewhere must not forget it on a refusal.
        </returns>
        """
        resp = _jsonrpc("Settings.SetSettingValue",
                        {"setting": setting_id, "value": value})
        ok = (resp or {}).get("result") is True
        if not ok:
            _dlog("setting {0} = {1!r} was not accepted: {2}".format(
                setting_id, value, (resp or {}).get("error")),
                xbmc.LOGWARNING)
        return ok

    @staticmethod
    def _cache_mem_label(value):
        """
        <summary>
        Human readable label for a filecache.memorysize value.
        </summary>
        <param name="value">Megabytes; 0 means the entire file is cached on disk.</param>
        <returns>Text such as 20 MB (Kodi default) or 1 GB.</returns>
        """
        if value == 0:
            return _L(31451)
        if value >= 1024 and value % 1024 == 0:
            text = _L(31452).format(value // 1024)
        else:
            text = _L(31453).format(value)
        return _L(31454).format(text) if value == 20 else text

    @staticmethod
    def _cache_rf_label(value):
        """
        <summary>
        Human readable label for a filecache.readfactor value.
        </summary>
        <param name="value">Percent; 0 means adaptive.</param>
        <returns>Text such as 4x (Kodi default).</returns>
        """
        if value == 0:
            return _L(31455)
        text = _L(31456).format("{0:g}".format(value / 100.0))
        return _L(31454).format(text) if value == 400 else text

    def _refresh_cache_labels(self):
        """
        <summary>
        Mirror the live filecache values into the skin strings the settings
        buttons render. Values changed behind our back (Kodi's own GUI) show
        as their real value, formatted the same way.
        </summary>
        """
        mem = self._get_setting("filecache.memorysize")
        rf = self._get_setting("filecache.readfactor")
        mode = self._get_setting("filecache.buffermode")
        if mem is None or rf is None or mode is None:
            return  # JSON-RPC hiccup: keep the stored labels, retry next open
        _set_skin_string("cache_mem_label", self._cache_mem_label(mem))
        _set_skin_string("cache_rf_label", self._cache_rf_label(rf))
        _set_skin_string("cache_mode_label",
                         _L(self.CACHE_MODE_LABELS[mode]) if mode in self.CACHE_MODE_LABELS
                         else _L(31450).format(mode))

    @staticmethod
    def _fmt_secs(secs):
        """
        <summary>
        45 -> '45s', 130 -> '2m 10s', 3900 -> '1h 5m'.
        </summary>
        <param name="secs">Whole seconds, zero or more.</param>
        <returns>The duration in its two largest units, from strings.po so the unit letters can be translated.</returns>
        """
        if secs >= 3600:
            return _L(31571).format(secs // 3600, (secs % 3600) // 60)
        if secs >= 60:
            return _L(31572).format(secs // 60, secs % 60)
        return _L(31573).format(secs)

    @staticmethod
    def _fetch_buffer_ahead():
        """
        <summary>
        (seconds, fraction, cached_pct) for the playing video.
        </summary>
        <remarks>
        seconds/fraction describe what is buffered PAST the playhead;
        cached_pct is how far into the whole file the cache reaches (0-100),
        which is the only meaningful "how full is it" number once unlimited
        buffering is on: Player.CacheLevel is the fill % of the memory buffer,
        and with memorysize 0 there is no memory buffer to be a percentage of,
        so the OSD showed no number at all. Returns (None, 0.0, None) when
        there is no video player.

        cachepercentage is where the cache ends as a fraction of
        the file (same scale as percentage/Player.Progress but float, so this
        stays smooth where whole-percent infolabels would jump in ~40s steps
        on a feature film). The fraction x the file size is also the truest
        byte count available: Player.CacheLevel is only the fill % of the
        memory buffer, which wildly overstates bytes when the file is smaller
        than the buffer.
        </remarks>
        """
        players = (_jsonrpc("Player.GetActivePlayers").get("result") or [])
        pid = next((p.get("playerid") for p in players
                    if p.get("type") == "video"), None)
        if pid is None:
            return None, 0.0, None
        resp = _jsonrpc("Player.GetProperties", {
            "playerid": pid,
            "properties": ["percentage", "cachepercentage", "totaltime"]})
        r = (resp or {}).get("result") or {}
        total = r.get("totaltime") or {}
        total_secs = (total.get("hours", 0) * 3600
                      + total.get("minutes", 0) * 60
                      + total.get("seconds", 0))
        cached_pct = float(r.get("cachepercentage") or 0)
        frac = max(0.0, (cached_pct - float(r.get("percentage") or 0)) / 100.0)
        cached = int(round(cached_pct)) if cached_pct > 0 else None
        if not total_secs:
            return None, frac, cached
        return int(round(frac * total_secs)), frac, cached

    # Never stat these: Files.GetFileDetails on a plugin-resolved http URL
    # was observed to hang for minutes inside Kodi (Jellyfin direct-play).
    # The worker thread survives that (daemon, off-loop) but gains nothing:
    # http streams are exactly where the file dwarfs the buffer and the
    # level x memorysize estimate is already accurate.
    _NO_STAT_PREFIXES = ("http://", "https://", "plugin://", "pvr://",
                         "rtsp://", "rtmp://", "udp://", "ftp://")

    def _buffer_size_worker(self, path):
        """
        <summary>
        Stat the playing file's size (daemon thread: an unreachable share
        must never stall the main loop).
        </summary>
        """
        try:
            resp = _jsonrpc("Files.GetFileDetails",
                            {"file": path, "media": "files",
                             "properties": ["size"]})
            size = ((((resp or {}).get("result") or {})
                     .get("filedetails") or {}).get("size")) or 0
        except Exception:  # noqa: BLE001
            size = 0
        self._buffer_filesize = (path, int(size))
        _dlog("buffer: file size = {0} for {1!r}".format(size, path[:100]))

    def update_buffer_stats(self):
        """
        <summary>
        Publish Home property buffer_detail ("39 MB, ~52s ahead") for the
        OSD's buffer readout. Cheap: two in-process player queries per slow
        tick, and only while a video is up. memorysize is re-read once per
        playback (and after our own cache commands change it).
        </summary>
        """
        if not xbmc.getCondVisibility("Player.HasVideo"):
            if self._buffer_last is not None:
                self._buffer_last = None
                self._buffer_memsize = None
                self._buffer_filesize = None
                _set_home_property("buffer_detail", "")
            if self._buffer_pct_last is not None:
                self._buffer_pct_last = None
                _set_home_property("buffer_pct_label", "")
            if self._buffer_fullfile_last is not None:
                self._buffer_fullfile_last = None
                _set_home_property("buffer_fullfile", "")
            self._maybe_restore_cache()
            return

        if self._buffer_memsize is None:
            mem = self._get_setting("filecache.memorysize")
            if mem is None:
                # JSON-RPC hiccup. Retry next tick: reading the failure as 0
                # would flag "full-file buffering" on the OSD for the rest of
                # this playback and skip the MB estimate.
                return
            self._buffer_memsize = int(mem)

        # One read for the rest of this call: the full file worker sets the
        # attribute back to None from its own thread, and reading it twice
        # in one expression further down could multiply by None.
        memsize = self._buffer_memsize
        if memsize is None:
            return

        # Tells the OSD its "BUFFER ALL" button is already satisfied
        # (memorysize 0 = Kodi's uncapped disk cache).
        fullfile = "1" if memsize == 0 else ""
        if fullfile != self._buffer_fullfile_last:
            self._buffer_fullfile_last = fullfile
            _set_home_property("buffer_fullfile", fullfile)

        if xbmc.getCondVisibility("Skin.HasSetting(hide_osd_buffer)"):
            # Every readout this feeds is switched off (Show Buffer Level on
            # OSD), so the two player queries a second below would be work
            # for nothing. The BUFFER ALL flag above needs no query.
            if self._buffer_last:
                self._buffer_last = ""
                _set_home_property("buffer_detail", "")
            if self._buffer_pct_last:
                self._buffer_pct_last = ""
                _set_home_property("buffer_pct_label", "")
            return

        # File size, fetched once per playing path (worker thread). The path
        # check both triggers the first fetch and discards a stale size after
        # a track change.
        path = xbmc.getInfoLabel("Player.FilenameAndPath")
        size = 0
        if path and path.lower().startswith(self._NO_STAT_PREFIXES):
            path = ""  # streamed: no cheap stat, use the estimate below
        if path:
            if self._buffer_filesize and self._buffer_filesize[0] == path:
                size = self._buffer_filesize[1]
            elif (self._buffer_size_thread is None
                    or not self._buffer_size_thread.is_alive()):
                self._buffer_size_thread = threading.Thread(
                    target=self._buffer_size_worker, args=(path,),
                    name="functional-bufsize", daemon=True)
                self._buffer_size_thread.start()

        ahead, frac, cached_pct = self._fetch_buffer_ahead()

        # How much of the whole file is cached. Published pre-formatted (with
        # the % sign, or empty) so the OSD variable can render it through the
        # $INFO[x,prefix,suffix] form and show nothing at all when it's
        # unknown, rather than a bare "%".
        pct_label = "{0}%".format(cached_pct) if cached_pct else ""
        if pct_label != self._buffer_pct_last:
            self._buffer_pct_last = pct_label
            _set_home_property("buffer_pct_label", pct_label)

        parts = []
        mb = 0.0
        if size and frac > 0:
            # Real bytes: fraction of the file that's cached ahead.
            mb = frac * size / 1048576.0
        else:
            # Estimate from the memory buffer's fill level. Only sane when
            # the file is bigger than the buffer, but when the size is
            # unknown that is almost always the case (big remote streams).
            try:
                level = int(xbmc.getInfoLabel("Player.CacheLevel") or "0")
            except ValueError:
                level = 0
            if memsize and level > 0:
                mb = level * memsize / 100.0
        if mb >= 1000:
            parts.append(_L(31452).format("{0:.1f}".format(mb / 1024.0)))
        elif mb >= 10:
            parts.append(_L(31453).format("{0:.0f}".format(mb)))
        elif mb > 0:
            parts.append(_L(31453).format("{0:.1f}".format(mb)))
        if ahead:
            parts.append(_L(31457).format(self._fmt_secs(ahead)))

        detail = ", ".join(parts)
        if detail != self._buffer_last:
            self._buffer_last = detail
            _set_home_property("buffer_detail", detail)

    _CACHE_CYCLES = {
        "mem": ("filecache.memorysize", CACHE_MEM_PRESETS),
        "readfactor": ("filecache.readfactor", CACHE_RF_PRESETS),
        "mode": ("filecache.buffermode", CACHE_MODE_PRESETS),
    }

    def update_cache_command(self):
        """
        <summary>
        Watch Skin.String(cache_command): mem / readfactor / mode cycle
        that setting to its next preset, reset restores Kodi's defaults.
        Labels are re-read every time skin settings opens, since the values
        can also change in Kodi's own Services > Caching page.
        </summary>
        """
        settings_open = xbmc.getCondVisibility("Window.IsActive(skinsettings)")
        if settings_open and not self._cache_labels_fresh:
            self._cache_labels_fresh = True
            self._refresh_cache_labels()
        elif not settings_open:
            self._cache_labels_fresh = False

        # The OSD's full-buffer button is off until switched on (Video OSD
        # settings > Show Full Buffer Button; the setting was hide_osd_fullbuffer,
        # shown by default, until 03/12/2026). Switching it off also puts
        # buffering back to Kodi's defaults: otherwise a box left mid-film
        # with unlimited buffering on would be stranded there with no visible
        # control to turn it off again. The first tick only observes, so a
        # box that updates to the new default mid-film is left alone.
        ui_off = not xbmc.getCondVisibility("Skin.HasSetting(show_osd_fullbuffer)")
        if self._fullbuffer_ui_last is None:
            self._fullbuffer_ui_last = ui_off  # first tick: observe, don't act
        elif ui_off != self._fullbuffer_ui_last:
            self._fullbuffer_ui_last = ui_off
            if ui_off:
                self._reset_buffering_to_defaults(_L(31570))

        cmd = self._take_command("cache_command")
        if not cmd:
            return

        if cmd in ("fullfile", "normalbuffer"):
            # Per-movie unlimited buffering, on and off again (OSD "BUFFER
            # ALL" button). Runs off-loop: it stops and reopens the stream,
            # with waits.
            if self._fullfile_thread is None or not self._fullfile_thread.is_alive():
                self._fullfile_thread = threading.Thread(
                    target=self._fullfile_worker, args=(cmd,),
                    name="functional-fullfile", daemon=True)
                self._fullfile_thread.start()
            return

        if cmd == "reset":
            self._reset_buffering_to_defaults()
            return
        if cmd in self._CACHE_CYCLES:
            sid, presets = self._CACHE_CYCLES[cmd]
            current = self._get_setting(sid)
            try:
                nxt = presets[(presets.index(current) + 1) % len(presets)]
            except ValueError:
                # Off-list value (set in Kodi's GUI): restart the cycle.
                nxt = presets[0]
            if self._set_setting(sid, nxt):
                _dlog("cache: {0} {1} -> {2}".format(sid, current, nxt))
                # A choice made here during a BUFFER ALL session is the
                # user's newest word on this setting. Drop the remembered
                # value for it, or the end of playback would quietly put the
                # older one back over the top.
                for restore_sid, skin_key in self.FULLFILE_RESTORE_KEYS:
                    if restore_sid == sid:
                        _reset_skin_string(skin_key)
        else:
            return
        self._refresh_cache_labels()
        # The OSD readout derives MB from memorysize; make it re-read.
        self._buffer_memsize = None

    def _reset_buffering_to_defaults(self, message=None):
        """
        <summary>
        Put all three filecache settings back to Kodi's defaults.
        </summary>
        <param name="message">optional notification text, for resets the user did not ask for directly (hiding the OSD button).</param>
        <remarks>
        Also drops the full-buffer restore strings: leaving them behind would
        have _maybe_restore_cache quietly undo this reset the moment playback
        ended.
        </remarks>
        """
        for _sid, skin_key in self.FULLFILE_RESTORE_KEYS:
            _reset_skin_string(skin_key)
        for sid, value in self.CACHE_DEFAULTS.items():
            self._set_setting(sid, value)
        self._refresh_cache_labels()
        self._buffer_memsize = None
        _dlog("cache: reset to Kodi defaults")
        if message:
            xbmcgui.Dialog().notification(
                _L(31000), message, xbmcgui.NOTIFICATION_INFO, 4000)

    # ---- Per-movie "buffer entire file" (OSD BUFFER ALL button) -----------
    # Kodi builds the cache when a stream opens, so changing memorysize does
    # nothing for the file already playing. The switch therefore: remembers
    # the current buffer size in Skin.String(cache_mem_restore) (a skin
    # string so it survives a Kodi restart mid-movie), sets memorysize 0
    # (= uncapped disk cache), stops the stream and reopens it at the same
    # position. When playback ends, _maybe_restore_cache puts the normal
    # size (and buffer mode, and read factor) back. Side effect worth
    # knowing: if another video starts before the restore fires (~1s after
    # stop), it also runs uncapped until ITS playback ends, which is
    # harmless, just surprising in a log.
    #
    # Clicking the button a second time ("normalbuffer") runs the same switch
    # in reverse without waiting for playback to end: restore value back into
    # memorysize, skin string cleared, stream reopened at the same position.

    FULLFILE_REOPEN_WAIT = 30  # seconds to wait for the stream to come back
    FULLFILE_SEEK_BACK = 5     # rejoin slightly early: lands near a keyframe
    # Buffer mode 1 = "everything, including local files". memorysize alone
    # was not enough: on the default mode 4 (network shares + internet) Kodi
    # runs no cache at all for some sources, so "buffer the entire file"
    # buffered nothing and the readout stayed blank.
    FULLFILE_MODE = 1
    # Read factor floor while full-buffering. The adaptive setting (0) only
    # reads a little ahead of the playhead by design, which is the other
    # reason the whole file never arrived. 1000 = 10x playback rate.
    FULLFILE_MIN_READFACTOR = 1000

    # The three filecache settings the full-buffer switch takes over, each
    # paired with the skin string that remembers the user's own value. Skin
    # strings (not instance state) so a Kodi restart mid-film can still put
    # things back.
    FULLFILE_RESTORE_KEYS = (
        ("filecache.memorysize", "cache_mem_restore"),
        ("filecache.buffermode", "cache_mode_restore"),
        ("filecache.readfactor", "cache_rf_restore"),
    )
    # Attempts at putting a remembered value back before falling back to
    # Kodi's default for that setting, see _maybe_restore_cache.
    RESTORE_MAX_TRIES = 3

    def _maybe_restore_cache(self):
        """
        <summary>
        Called when no video is playing: if a full-file run left restore
        values behind, put the user's own buffer settings back.
        </summary>
        <remarks>
        Covers all three filecache settings the switch takes over. Each is
        independent: a missing string just means that one wasn't changed.
        </remarks>
        """
        if self._fullfile_busy:
            return  # mid-switch: the player is only momentarily stopped
        restored = {}
        for setting_id, skin_key in self.FULLFILE_RESTORE_KEYS:
            prior = xbmc.getInfoLabel("Skin.String({0})".format(skin_key))
            if not prior:
                continue
            value = self._safe_int(prior, None)
            if value is None:
                _reset_skin_string(skin_key)
                continue
            if not self._set_setting(setting_id, value):
                # Refused or failed: keep the remembered value so the next
                # idle tick tries again, rather than leaving the uncapped
                # cache on for good with nothing left to restore from. Only
                # a few times, though: a value Kodi will never accept (one
                # that fell off its options list) would otherwise be retried
                # and logged once a second for as long as nothing played.
                tries = self._restore_tries.get(skin_key, 0) + 1
                self._restore_tries[skin_key] = tries
                if tries >= self.RESTORE_MAX_TRIES:
                    _reset_skin_string(skin_key)
                    self._restore_tries.pop(skin_key, None)
                    default = self.CACHE_DEFAULTS.get(setting_id)
                    if default is not None:
                        self._set_setting(setting_id, default)
                        restored[setting_id] = default
                continue
            self._restore_tries.pop(skin_key, None)
            _reset_skin_string(skin_key)
            restored[setting_id] = value
        if not restored:
            return
        self._refresh_cache_labels()
        self._buffer_memsize = None
        _dlog("fullfile: playback over, restored {0}".format(restored))

    def _fullfile_worker(self, mode="fullfile"):
        """
        <summary>
        Thread body for both directions of the switch.
        </summary>
        <param name="mode">"fullfile" to turn unlimited buffering on, "normalbuffer" to go back to the remembered buffer size.</param>
        <remarks>
        Sets _fullfile_busy for the duration, which is what stops
        _maybe_restore_cache undoing the switch during the moment the player
        is stopped, and always clears it, even when the switch raises.
        </remarks>
        """
        try:
            self._fullfile_busy = True
            self._do_fullfile_switch(mode)
        except Exception:  # noqa: BLE001
            _dlog("fullfile switch failed:\n{0}".format(traceback.format_exc()),
                  xbmc.LOGERROR)
        finally:
            self._fullfile_busy = False

    def _do_fullfile_switch(self, mode="fullfile"):
        """
        <summary>
        Set filecache.memorysize for this playback and reopen the stream at
        the same position, in whichever direction `mode` asks for.
        </summary>
        <param name="mode">"fullfile" (memorysize 0 = uncapped disk cache) or "normalbuffer" (back to Skin.String(cache_mem_restore), falling back to Kodi's default size if that is gone).</param>
        <remarks>
        Both directions are the same dance because Kodi sizes the cache when
        the stream opens: changing the setting alone does nothing until the
        file is reopened.
        </remarks>
        """
        current = self._get_setting("filecache.memorysize")
        if current is None:
            # Without the current size there is nothing to restore to after
            # playback, and the uncapped disk cache would stay on for good.
            _dlog("fullfile: could not read filecache.memorysize, not switching",
                  xbmc.LOGWARNING)
            xbmcgui.Dialog().notification(
                _L(31000), _L(31328),
                xbmcgui.NOTIFICATION_WARNING, 4000)
            return
        if mode == "fullfile":
            if current == 0:
                xbmcgui.Dialog().notification(
                    _L(31000), _L(31331),
                    xbmcgui.NOTIFICATION_INFO, 4000)
                return
            target_size = 0
            message = _L(31329)
        else:
            if current != 0:
                xbmcgui.Dialog().notification(
                    _L(31000), _L(31332),
                    xbmcgui.NOTIFICATION_INFO, 4000)
                return
            # Nothing remembered means the uncapped size was set somewhere
            # other than this button (Kodi's own Caching page, or a restart
            # that lost the skin string): Kodi's default is the safe landing.
            target_size = self._safe_int(
                xbmc.getInfoLabel("Skin.String(cache_mem_restore)"),
                self.CACHE_DEFAULTS["filecache.memorysize"])
            if target_size == 0:
                # A remembered 0 would restart straight back into unlimited
                # buffering, i.e. the button would do nothing.
                target_size = self.CACHE_DEFAULTS["filecache.memorysize"]
            message = _L(31330)
        players = (_jsonrpc("Player.GetActivePlayers").get("result") or [])
        pid = next((p.get("playerid") for p in players
                    if p.get("type") == "video"), None)
        if pid is None:
            return
        item = ((_jsonrpc("Player.GetItem",
                          {"playerid": pid, "properties": ["file"]})
                 .get("result") or {}).get("item")) or {}
        props = (_jsonrpc("Player.GetProperties",
                          {"playerid": pid,
                           "properties": ["time", "playlistid", "position"]})
                 .get("result") or {})
        t = props.get("time") or {}
        secs = (t.get("hours", 0) * 3600 + t.get("minutes", 0) * 60
                + t.get("seconds", 0))
        secs = max(0, secs - self.FULLFILE_SEEK_BACK)
        # Where in the queue this is playing from, if it is. Reopening the
        # item on its own (the old behaviour) took it out of the queue, so
        # nothing followed it: episode two of a queued run was the last.
        playlist_id = props.get("playlistid")
        position = props.get("position")
        if not isinstance(position, int) or position < 0:
            playlist_id = None

        # Prefer the library id (survives path quirks); fall back to the file.
        if item.get("id") and item.get("type") in ("movie", "episode",
                                                   "musicvideo"):
            target = {"{0}id".format(item["type"]): item["id"]}
        else:
            if not item.get("file"):
                _dlog("fullfile: nothing identifiable to reopen", xbmc.LOGWARNING)
                return
            target = {"file": item["file"]}

        # Past here the switch is committed: the player exists and we know what
        # to reopen, so remembering the old values can't strand them.
        if mode == "fullfile":
            _set_skin_string("cache_mem_restore", current)
            # memorysize 0 on its own is not "buffer the whole file". The
            # buffer MODE decides whether this source is cached at all (on
            # Kodi's default, mode 4, plenty of sources get no cache, so the
            # button appeared to do nothing and the readout stayed blank), and
            # the READ FACTOR decides how far ahead Kodi bothers to read (the
            # adaptive setting reads barely past the playhead by design).
            # Take both over for the duration, remembering the user's values.
            mode_now = self._get_setting("filecache.buffermode")
            if mode_now is not None and mode_now != self.FULLFILE_MODE:
                _set_skin_string("cache_mode_restore", mode_now)
                self._set_setting("filecache.buffermode", self.FULLFILE_MODE)
            rf_now = self._get_setting("filecache.readfactor")
            if rf_now is not None and (rf_now == 0
                                       or rf_now < self.FULLFILE_MIN_READFACTOR):
                _set_skin_string("cache_rf_restore", rf_now)
                self._set_setting("filecache.readfactor",
                                  self.FULLFILE_MIN_READFACTOR)
        else:
            # Consumed: without this, _maybe_restore_cache would set the same
            # values again when playback ends, and any later read of the
            # strings would be stale. Mode and read factor go back here too,
            # otherwise "normal buffering" would keep caching local files at
            # 10x for the rest of the session.
            for setting_id, skin_key in self.FULLFILE_RESTORE_KEYS:
                if setting_id == "filecache.memorysize":
                    continue  # handled by target_size below
                prior = self._safe_int(
                    xbmc.getInfoLabel("Skin.String({0})".format(skin_key)), None)
                if prior is not None:
                    self._set_setting(setting_id, prior)
                _reset_skin_string(skin_key)
            _reset_skin_string("cache_mem_restore")
        self._set_setting("filecache.memorysize", target_size)
        self._refresh_cache_labels()
        # The OSD's MB estimate and its buffer_fullfile flag both derive from
        # memorysize; make update_buffer_stats() re-read it.
        self._buffer_memsize = None
        xbmcgui.Dialog().notification(
            _L(31000), message, xbmcgui.NOTIFICATION_INFO, 5000)
        _dlog("fullfile: reopening {0} at {1}s (memorysize {2} -> {3})".format(
            target, secs, current, target_size))
        _jsonrpc("Player.Stop", {"playerid": pid})
        # waitForAbort rather than xbmc.sleep for every wait below: this
        # thread used to carry on for half a minute after Kodi was told to
        # quit, and could issue Player.Open into a shutdown.
        if self.waitForAbort(1.5):
            return
        if playlist_id is not None:
            # Still the same item at that position? Then open it through the
            # queue so playback runs on into the next one. Anything else
            # (the queue was cleared, or changed under us) falls back to the
            # item on its own.
            queued = ((_jsonrpc("Playlist.GetItems", {
                "playlistid": playlist_id, "properties": ["file"],
                "limits": {"start": position, "end": position + 1}})
                .get("result") or {}).get("items") or [])
            same = bool(queued) and (
                (item.get("id") and queued[0].get("id") == item.get("id")
                 and queued[0].get("type") == item.get("type"))
                or (item.get("file") and queued[0].get("file") == item.get("file")))
            if same:
                target = {"playlistid": playlist_id, "position": position}
        _jsonrpc("Player.Open", {"item": target})
        for _ in range(self.FULLFILE_REOPEN_WAIT * 2):
            if xbmc.getCondVisibility("Player.HasVideo"):
                break
            if self.waitForAbort(0.5):
                return
        else:
            _dlog("fullfile: stream did not come back within {0}s".format(
                self.FULLFILE_REOPEN_WAIT), xbmc.LOGWARNING)
            return
        if self.waitForAbort(2.0):  # let the demuxer settle before seeking
            return
        if secs > 10:
            players = (_jsonrpc("Player.GetActivePlayers").get("result") or [])
            pid = next((p.get("playerid") for p in players
                        if p.get("type") == "video"), None)
            if pid is not None:
                _jsonrpc("Player.Seek", {"playerid": pid, "value": {"time": {
                    "hours": secs // 3600, "minutes": (secs % 3600) // 60,
                    "seconds": secs % 60, "milliseconds": 0}}})
        _dlog("fullfile: switch complete")

    def update_home_bg(self):
        """
        <summary>
        Rotate Home's background through the configured slideshow source on a
        user-configurable timer. Source is Skin.String(bg_mode): one of
        "recent" (recently watched movies), "random" (random library fanart),
        "genre" (random fanart from Skin.String(bg_genre), restricted to
        Skin.String(bg_genre_type)), "folder" (images from
        Skin.String(bg_slideshow_folder)). Empty/unset = off, except that a
        fresh install is seeded to "recent" (see _seed_bg_default). Cadence:
        Skin.String(bg_slideshow_interval) in seconds, falling back to
        BG_INTERVAL when empty/unset.
        </summary>
        <remarks>
        BG-STEP: folder mode is normally a native multiimage in the skin,
        which cannot be stepped, so while Skin.HasSetting(bg_step_buttons)
        is on the folder is listed here instead and rotated like the
        library modes. An empty listing publishes nothing, and the skin's
        multiimage shows whenever home_bg_fanart is empty, so a folder
        Python cannot read still gets its slideshow, just without buttons.
        </remarks>
        """
        # BG-DEFAULT: a fresh install gets its starting mode here, on the
        # first tick with this skin live, before the mode is read.
        self._seed_bg_default()
        # Unified selector: bg_mode is one of off(empty)/image/recent/
        # random/genre/folder. Only the slideshow modes drive this handler;
        # for image/off we clear the fanart property so the static image (or
        # nothing) shows with no conflict.
        mode = xbmc.getInfoLabel("Skin.String(bg_mode)")

        # BG-FOLLOW: a Movies, TV Shows or Music tile with focus on Home
        # turns the source to that kind's fanart, whatever the mode; away
        # from those tiles the mode below carries on as it was.
        follow = self._bg_follow_kind(mode)
        self._set_follow_prop(follow)

        source = None
        if follow:
            source = "follow:" + follow
        elif mode == "folder":
            # FOLDER mode is rendered natively by a <multiimage> in Home.xml,
            # far more reliable for local/sandboxed paths than fetching the
            # listing ourselves. We resolve the picked picture to its folder
            # and publish it as Skin.String(bg_slideshow_dir) for that
            # control, and only list it ourselves when the step buttons
            # need to know what is on screen.
            folder = _derive_folder(xbmc.getInfoLabel("Skin.String(bg_slideshow_folder)"))
            if folder != xbmc.getInfoLabel("Skin.String(bg_slideshow_dir)"):
                _set_skin_string("bg_slideshow_dir", folder)
                _dlog("folder slideshow dir -> {0!r}".format(folder))
            if folder and xbmc.getCondVisibility("Skin.HasSetting(bg_step_buttons)"):
                source = "folder:" + folder
            else:
                # Make sure the service-driven slideshow image isn't also
                # showing.
                self._bg_reset_source()
                self._set_bg_props("", "")
                return
        elif mode == "genre":
            # GENRE mode keys its source on the genre + media type as well
            # as the mode, so changing either forces a re-fetch through the
            # same source-changed path the other modes use.
            genre = xbmc.getInfoLabel("Skin.String(bg_genre)")
            if not genre:
                # Mode selected but no genre picked yet: show nothing rather
                # than silently falling back to the whole library.
                self._bg_reset_source()
                self._set_bg_props("", "")
                return
            source = "genre:{0}:{1}".format(
                xbmc.getInfoLabel("Skin.String(bg_genre_type)") or "movies", genre)
        elif mode == "random":
            # BG-UNWATCHED: the filter is part of the key, so switching it
            # refetches through the source changed path below.
            source = ("random:unwatched"
                      if xbmc.getInfoLabel("Skin.String(bg_unwatched)")
                      else "random")
        elif mode == "recent":
            source = "recent"
        elif mode == "lists":
            # BG-LISTS: the ticked lists and the order are both part of the
            # key, so changing either refetches through the source changed
            # path below. Nothing ticked shows nothing, never the library.
            seqs = self._bg_lists_seqs(xbmc.getInfoLabel("Skin.String(bg_lists)"))
            self._bg_lists_publish_label(seqs)
            if not seqs:
                self._bg_reset_source()
                self._set_bg_props("", "")
                return
            source = "lists:{0}:{1}".format(
                "random" if xbmc.getInfoLabel(
                    "Skin.String(bg_lists_order)") == "random" else "order",
                ",".join(str(seq) for seq in seqs))

        if source is None:
            # image or off, never any slideshow fanart here. Always clear it
            # so a previous slideshow's backdrop can't linger.
            self._bg_reset_source()
            # In image mode, surface the chosen file's name as the caption
            # (same as folder/library captions). Off = no caption.
            label = (_basename_no_ext(xbmc.getInfoLabel(
                "Skin.String(home_background)")) if mode == "image" else "")
            self._set_bg_props("", label)
            return

        now = time.time()

        # If the user switched source, force a re-fetch AND drop the current
        # backdrop immediately so the previous mode's image doesn't linger
        # while the new list is fetched (this was the "folder still shows
        # movies" bug). The history goes too: Back must never resurrect a
        # picture from the mode that was just left.
        if getattr(self, "_bg_source", "") != source:
            # BG-FOLLOW: moving between tiles swaps sources every few
            # seconds, so with the switch on a source's list and place come
            # straight back (the same picture as when it was left) instead
            # of a blank screen while it is fetched again.
            cached = self._bg_cache.get(source) if self._bg_follow_on() else None
            self._bg_reset_source()
            self._bg_source = source
            if cached and cached[0] and (now - cached[1]) <= self.BG_LIST_REFRESH:
                self._bg_items, self._bg_last_fetch, idx = cached
                # one back, so the advance below shows that picture again
                self._bg_idx = idx - 1 if 0 <= idx < len(self._bg_items) else -1
                self._bg_last_change = 0.0
            else:
                self._bg_items = []
                self._bg_last_fetch = 0.0
                self._bg_last_change = 0.0
                # with the switch on the picture on screen stays until the
                # new list is in (BG-FOLLOW-EDGE), so a tile never blanks Home
                if not self._bg_follow_on():
                    self._set_bg_props("", "")

        # Refresh the items list periodically or when invalidated. An empty
        # result (server unreachable at boot, library mid-scan) retries on a
        # short backoff, NOT every tick, which hammered the source. The
        # fetch itself runs on a daemon thread: executeJSONRPC against a
        # slow/unreachable video DB blocks, and blocking here stalls ETA,
        # every command channel and the rest of the loop (the same failure
        # the stats and cast lookups were moved off-loop for).
        # One read of the list for this call: the fetch worker swaps it from
        # its own thread, and indexing a list that had just been replaced by
        # a shorter one raised IndexError, which cost the rest of the tick.
        bg_items = self._bg_items
        refresh_after = self.BG_LIST_REFRESH if bg_items else self.BG_EMPTY_RETRY
        if not bg_items and source.startswith("lists:"):
            # BG-LISTS: a fetch of these lists that came back empty is not
            # asked again every BG_EMPTY_RETRY, since it can be hundreds of
            # lookups; an edit or the picker still refetches at once.
            tried, answered = getattr(self, "_bg_lists_state", ("", False))
            if tried == source:
                refresh_after = (self.BG_LIST_REFRESH if answered
                                 else self.BG_LISTS_ERROR_RETRY)
        if ((now - self._bg_last_fetch) > refresh_after
                and (self._bg_thread is None or not self._bg_thread.is_alive())):
            self._bg_last_fetch = now
            self._bg_thread = threading.Thread(
                target=self._bg_fetch_worker, args=(source,),
                name="functional-bg", daemon=True)
            self._bg_thread.start()

        if not bg_items:
            # Nothing to show (fetch still in flight, folder empty or
            # unreadable), clear so a previous mode's backdrop doesn't stay
            # on screen. BG-FOLLOW-EDGE: with the follow switch on, a fetch
            # still in flight keeps the picture on screen instead.
            if not (self._bg_follow_on() and self._bg_thread is not None
                    and self._bg_thread.is_alive()):
                self._set_bg_props("", "")
            return

        # Read the user's chosen interval each tick (so changes apply immediately)
        try:
            interval = int(xbmc.getInfoLabel("Skin.String(bg_slideshow_interval)"))
            if interval < 5:
                interval = self.BG_INTERVAL
        except (TypeError, ValueError):
            interval = self.BG_INTERVAL

        if (now - self._bg_last_change) >= interval:
            self._bg_advance(bg_items, now)

    def _bg_reset_source(self):
        """
        <summary>
        Forget the slideshow source, its position and the shown history,
        the state every "nothing to rotate" path and a source change share.
        </summary>
        <remarks>
        BG-FOLLOW: with the follow switch on, the source being left is kept
        first, list, fetch time and place, for update_home_bg to restore.
        </remarks>
        """
        if self._bg_source and self._bg_items and self._bg_follow_on():
            self._bg_cache[self._bg_source] = (self._bg_items, self._bg_last_fetch, self._bg_idx)
        self._bg_source = ""
        self._bg_idx = -1
        self._bg_history.clear()
        self._bg_hist_pos = 0

    def _bg_advance(self, bg_items, now):
        """
        <summary>
        Move the slideshow one picture forward: through the shown history
        while the previous button has walked back, else on to the next item
        of the list, which is then recorded in the history.
        </summary>
        <param name="bg_items">The current list, read once by the caller;
        must be non empty unless the history is being walked.</param>
        <param name="now">time.time() of this tick; restarts the interval.</param>
        <remarks>
        Called by the timer and by bg_next, so a manual step and a timed
        one are the same move and the clock restarts either way. BG-LISTS:
        at the end of a round of a shuffled lists source the next round is
        a fresh shuffle, see _bg_lists_reshuffle.
        </remarks>
        """
        self._bg_last_change = now
        if self._bg_hist_pos > 0:
            self._bg_hist_pos -= 1
            self._bg_show(self._bg_history[-1 - self._bg_hist_pos])
            return
        nxt = self._bg_idx + 1
        if nxt >= len(bg_items):
            nxt = 0
            if len(bg_items) > 1 and self._bg_source.startswith("lists:random:"):
                bg_items = self._bg_lists_reshuffle(bg_items, self._bg_idx)
        self._bg_idx = nxt
        item = bg_items[nxt]
        self._bg_history.append(item)
        self._bg_show(item)
        _dlog("bg rotate -> {0} | {1}".format(item["label"], item["fanart"][:120]),
              xbmc.LOGDEBUG)

    @staticmethod
    def _bg_follow_on():
        """
        <summary>Whether Follow Focused Tile is switched on (BG-FOLLOW).</summary>
        <returns>True when Skin.HasSetting(bg_follow_tile).</returns>
        """
        return xbmc.getCondVisibility("Skin.HasSetting(bg_follow_tile)")

    def _bg_follow_kind(self, mode):
        """
        <summary>
        The kind of the Home tile with focus, when the background should
        follow it (BG-FOLLOW, roadmap item 36).
        </summary>
        <param name="mode">Skin.String(bg_mode); Off, empty, never follows.</param>
        <returns>"movies", "tvshows" or "music", or empty to leave the mode
        in charge: the switch off, Home not active, focus not on a tile, a
        tile of another kind, or a kind whose last fetch found no fanart
        less than BG_LIST_REFRESH ago.</returns>
        <remarks>
        BG-FOLLOW-EDGE: the edge buttons (9310 and 9311) keep the kind that
        was followed when focus reached them, so they step the pictures on
        screen; from a tile that was not followed they follow nothing.
        </remarks>
        <remarks>
        The tile's kind is the Tile.N.Kind Home property update_tiles
        publishes, so a slot set to a favourite or to Lists never follows,
        and a slot left at its default reads as the default's kind.
        </remarks>
        """
        kind = ""
        if mode and self._bg_follow_on() and xbmc.getCondVisibility("Window.IsActive(home)"):
            focus = xbmc.getInfoLabel("System.CurrentControlId")
            slot = self.BG_FOLLOW_TILE_IDS.get(focus)
            if slot:
                kind = _home_window().getProperty("Tile.%d.Kind" % slot)
            elif focus in ("9310", "9311"):
                kind = getattr(self, "_bg_follow_last", "")
        if kind not in self.BG_FOLLOW_KINDS:
            kind = ""
        empty_at = self._bg_follow_empty.get(kind)
        if empty_at and time.time() - empty_at < self.BG_LIST_REFRESH:
            kind = ""
        self._bg_follow_last = kind
        return kind

    @staticmethod
    def _set_follow_prop(follow):
        """
        <summary>
        Publish Window(home).Property(home_bg_follow), "1" while the
        background follows a tile and empty otherwise, written on change
        only. The static image, the folder slideshow and the edge buttons
        stand down while it is set (BG-FOLLOW in Includes).
        </summary>
        <param name="follow">The kind being followed, or empty.</param>
        """
        win = _home_window()
        value = "1" if follow else ""
        if win.getProperty("home_bg_follow") != value:
            win.setProperty("home_bg_follow", value)

    def _bg_step(self, cmd):
        """
        <summary>
        BG-STEP: the edge buttons. "bg_prev" shows the picture before the
        one on screen, as far back as the history goes; "bg_next" walks
        forward through the history or, at the live end, advances the
        list exactly as the timer would.
        </summary>
        <param name="cmd">"bg_prev" or "bg_next".</param>
        <remarks>
        Ignored while no service driven slideshow is up (image or off, or
        folder mode with the buttons off), and at the oldest picture. The
        history holds what was shown, not list positions, so a list
        refresh that reshuffles the items cannot change what Back returns
        to. Runs on the loop thread: property writes only, nothing that
        blocks.
        </remarks>
        """
        if not self._bg_source:
            return
        now = time.time()
        if cmd == "bg_prev":
            if self._bg_hist_pos + 1 >= len(self._bg_history):
                _dlog("bg step: nothing earlier to show", xbmc.LOGDEBUG)
                return
            self._bg_hist_pos += 1
            self._bg_last_change = now
            self._bg_show(self._bg_history[-1 - self._bg_hist_pos])
            return
        bg_items = self._bg_items
        if self._bg_hist_pos == 0 and not bg_items:
            return
        self._bg_advance(bg_items, now)

    def _bg_show(self, item):
        """
        <summary>
        Put one slideshow item on Home: picture, caption, last watched
        text and the library fields behind the Add To List button.
        </summary>
        <param name="item">A dict from _fanart_items or _fetch_folder_images.</param>
        """
        self._set_bg_props(item["fanart"], item["label"], item.get("watched", ""), item)

    @staticmethod
    def _set_bg_props(fanart, label, watched="", item=None):
        """
        <summary>
        Write the Home background properties, skipping writes that
        wouldn't change anything: several callers run once per slow tick
        forever, and bursts of redundant Window(home) writes are implicated
        in the startup SIGABRT (see run()).
        </summary>
        <param name="fanart">Image URL, empty for none.</param>
        <param name="label">Caption, empty for none.</param>
        <param name="watched">"Last watched" text for the caption, empty
        when the item was never played or the mode has no library item.
        BgCaptionText in Includes.xml only shows it while
        Skin.String(bg_lastplayed) is set.</param>
        <param name="item">The slideshow item, whose BG_ITEM_PROPS fields
        are published as home_bg_&lt;name&gt;; None clears them all, which
        is what every "nothing to show" path passes. A dbid of 0 is
        written as empty so the XML's String.IsEmpty test reads it as no
        library item.</param>
        """
        win = _home_window()
        if win.getProperty("home_bg_fanart") != fanart:
            win.setProperty("home_bg_fanart", fanart)
            # BG-BLUR: the blurred copy belongs to the old picture; the new
            # one shows sharp until update_bg_blur has its copy ready.
            win.clearProperty("home_bg_blur")
        if win.getProperty("home_bg_label") != label:
            win.setProperty("home_bg_label", label)
        if win.getProperty("home_bg_watched") != watched:
            win.setProperty("home_bg_watched", watched)
        for key in FunctionalHelper.BG_ITEM_PROPS:
            value = (item or {}).get(key, "")
            value = "" if value in (0, None) else str(value)
            prop = "home_bg_{0}".format(key)
            if win.getProperty(prop) != value:
                win.setProperty(prop, value)

    def _bg_fetch_worker(self, source):
        """
        <summary>
        Resolve the slideshow item list for *source* (daemon thread).
        </summary>
        <remarks>
        Sources: "recent", "random", "random:unwatched", "genre:type:name",
        "follow:kind" (BG-FOLLOW, movies, tvshows or music), "lists:order:seqs"
        (BG-LISTS, see _bg_lists_items) and "folder:path" (BG-STEP, the path as _derive_folder left it,
        separator and all, so a path with a colon in it is safe because
        only the first seven characters are the tag).
        </remarks>
        """
        try:
            if source == "recent":
                items = self._fetch_recent_movies()
                # BG-DEFAULT: nothing watched yet leaves the list empty, so
                # the library at random stands in until there is. The next
                # refresh, BG_LIST_REFRESH on or the first library event,
                # asks for the recent list again. Logged on the change only.
                fallback = not items
                if fallback:
                    quiet_until = getattr(self, "_bg_fallback_quiet_until", 0.0)
                    if time.time() >= quiet_until:
                        items = self._fetch_random_library()
                        if not items:
                            self._bg_fallback_quiet_until = time.time() + self.BG_LIST_REFRESH
                if fallback != self._bg_recent_fallback:
                    self._bg_recent_fallback = fallback
                    _dlog("bg slideshow (recent): " + (
                        "nothing watched yet, showing the library at random"
                        if fallback else "watched items found, leaving the fallback"))
            elif source.startswith("genre:"):
                _, gtype, gname = source.split(":", 2)
                items = self._fetch_genre_library(gname, gtype)
            elif source.startswith("folder:"):
                items = self._fetch_folder_images(source[7:])
            elif source.startswith("lists:"):
                items = self._bg_lists_items(source)
            elif source.startswith("follow:"):
                items = self._fetch_follow_library(source[7:])
                # an empty kind (no music library, say) gives way to the
                # mode until the next refresh, see _bg_follow_kind
                if items:
                    self._bg_follow_empty.pop(source[7:], None)
                else:
                    self._bg_follow_empty[source[7:]] = time.time()
            else:  # random or random:unwatched
                items = self._fetch_random_library(
                    unwatched=source == "random:unwatched")
        except LookupError as exc:
            # The library did not answer. Keep whatever list is showing; an
            # empty one retries on the short backoff, a full one on the
            # normal refresh.
            _dlog("bg fetch: {0}, keeping the current list".format(exc),
                  xbmc.LOGWARNING)
            return
        except Exception:  # noqa: BLE001
            _dlog("bg fetch worker failed:\n{0}".format(traceback.format_exc()),
                  xbmc.LOGERROR)
            return  # empty-retry backoff will schedule another attempt
        # The user may have switched source while we were querying; don't
        # install a stale list over the new source's (same idea as the cast
        # workers' staleness guard).
        if source != self._bg_source:
            return
        had_items = bool(self._bg_items)
        unchanged = items == self._bg_items
        self._bg_items = items
        _dlog("bg slideshow ({0}): {1} items".format(source, len(items)))
        if unchanged:
            return  # same list: leave the picture and its timer alone
        idx = -1
        if had_items and source.startswith("lists:"):
            # BG-LISTS: an edited list carries on from the live picture
            # rather than starting the lists again from the top. One write,
            # so a tick never sees the index between two values.
            live = self._bg_live_fanart()
            idx = next((n for n, it in enumerate(items) if it["fanart"] == live), -1)
        self._bg_idx = idx
        if not had_items:
            # First list for this source: show something on the next slow
            # tick. A refresh of a list that was already rotating keeps its
            # rhythm instead; every library event (a stop that saved a
            # resume point, a watched toggle, each item of a scan) used to
            # snap Home to a new picture whatever the interval said.
            self._bg_last_change = 0.0

    # ----- Favourites (categorised, filterable) ----------------------------
    # Ordered list of filter categories shown on the custom Favourites screen.
    FAV_CATS = ("all", "movies", "tvshows", "music", "apps", "other")

    @staticmethod
    def _fav_category(action):
        """
        <summary>
        Classify a favourite by its action string into one of FAV_CATS
        (never 'all', 'all' is the no-filter pseudo-category).
        </summary>
        """
        a = (action or "").lower()
        if "videodb://movies" in a:
            return "movies"
        if "videodb://tvshows" in a or "/episode" in a or "episodeid" in a:
            return "tvshows"
        if "musicdb://" in a or "library://music" in a or "playercontrol(partymode(music" in a:
            return "music"
        # Program add-ons / scripts / launchers.
        if ("runaddon" in a or "runscript" in a
                or "plugin://plugin.program" in a
                or "activatewindow(programs" in a
                or "activatewindow(10001" in a):   # WINDOW_PROGRAMS
            return "apps"
        return "other"

    @staticmethod
    def _favourites_path():
        """
        <summary>
        Local path of the profile's favourites.xml.
        </summary>
        <returns>The special://profile path translated to a filesystem path.</returns>
        """
        return xbmcvfs.translatePath("special://profile/favourites.xml")

    def _read_favourites(self):
        """
        <summary>
        Parse favourites.xml into self._fav_all. Returns True on (re)load.
        </summary>
        """
        path = self._favourites_path()
        try:
            mtime = os.path.getmtime(path) if os.path.exists(path) else 0.0
        except OSError:
            mtime = 0.0
        if self._fav_loaded and mtime == self._fav_mtime:
            return False  # unchanged since last read
        self._fav_loaded = True
        self._fav_mtime = mtime
        items = []
        if mtime:
            try:
                with xbmcvfs.File(path) as fh:
                    data = fh.read()
                root = ET.fromstring(data)
                for node in root.findall("favourite"):
                    action = (node.text or "").strip()
                    if not action:
                        continue
                    name = node.get("name") or ""
                    thumb = node.get("thumb") or ""
                    items.append({
                        "name": name,
                        "thumb": thumb,
                        "action": action,
                        "cat": self._fav_category(action),
                    })
            except Exception:
                _dlog("favourites parse failed:\n" + traceback.format_exc())
                items = []
        self._fav_all = items
        _dlog("favourites loaded: %d items" % len(items))
        return True

    def _fav_counts(self):
        """
        <summary>
        Count the loaded favourites per category.
        </summary>
        <returns>Dict keyed by every FAV_CATS entry plus all, values are counts.</returns>
        """
        counts = {c: 0 for c in self.FAV_CATS}
        counts["all"] = len(self._fav_all)
        for it in self._fav_all:
            counts[it["cat"]] = counts.get(it["cat"], 0) + 1
        return counts

    def _populate_favourites(self, category):
        """
        <summary>
        Write Fav.* window properties for the given category.
        </summary>
        """
        win = _home_window()
        if category == "all" or category not in self.FAV_CATS:
            shown = list(self._fav_all)
        else:
            shown = [it for it in self._fav_all if it["cat"] == category]
        # The screen has exactly FAV_MAX slots; anything past that would be
        # invisible property writes (and Fav.Count would overstate what the
        # grid can show, breaking the 1-based fav_run indexing contract).
        shown = shown[:self.FAV_MAX]
        self._fav_current = shown
        win.setProperty("Fav.Count", str(len(shown)))
        win.setProperty("Fav.Category", category)
        counts = self._fav_counts()
        for c in self.FAV_CATS:
            win.setProperty("Fav.CatCount.%s" % c, str(counts.get(c, 0)))
        # Only touch slots in use (plus previously-used ones that need
        # clearing): with an empty favourites list the old loop fired 450
        # clear calls at the GUI in one burst on every publish.
        used_before = getattr(self, "_fav_slots_used", self.FAV_MAX)
        for i in range(max(len(shown), used_before)):
            n = i + 1
            if i < len(shown):
                it = shown[i]
                win.setProperty("Fav.%d.Label" % n, it["name"])
                win.setProperty("Fav.%d.Thumb" % n, it["thumb"])
                win.setProperty("Fav.%d.Cat" % n, it["cat"])
            else:
                win.clearProperty("Fav.%d.Label" % n)
                win.clearProperty("Fav.%d.Thumb" % n)
                win.clearProperty("Fav.%d.Cat" % n)
        self._fav_slots_used = len(shown)
        self._fav_last_cat = category

    def update_favourites(self):
        """
        <summary>
        Keep the custom Favourites screen fed. Handles:
          - loading/reloading favourites.xml when it changes on disk
          - reacting to the selected category (Skin.String(fav_category))
          - running a favourite when Skin.String(fav_run) is set to its index
        Cheap enough to call every tick.
        </summary>
        """
        # Run a chosen favourite (set by the UI as a 1-based index into the
        # currently-shown, filtered list) then clear the request.
        run = self._take_command("fav_run")
        if run:
            try:
                idx = int(run) - 1
            except ValueError:
                idx = -1
            if 0 <= idx < len(self._fav_current):
                action = self._fav_current[idx]["action"]
                _dlog("favourite run #%d: %s" % (idx + 1, action))
                xbmc.executebuiltin(action)
            return

        reloaded = self._read_favourites()

        # Resolve the desired category: explicit selection, else configured
        # default, else 'all'.
        explicit = xbmc.getInfoLabel("Skin.String(fav_category)").strip().lower()
        category = explicit or xbmc.getInfoLabel(
            "Skin.String(fav_default_category)").strip().lower()
        if category not in self.FAV_CATS:
            category = "all"
        if (not explicit and category != "all"
                and not any(it["cat"] == category for it in self._fav_all)):
            # The configured default filter has nothing in it. Opening on an
            # empty grid left the screen with no focusable control at all,
            # so the default quietly becomes All until that category has
            # something. A chip the viewer picks by hand is left alone.
            category = "all"

        if reloaded or category != self._fav_last_cat:
            self._populate_favourites(category)

    # ---- Continue Watching (pop-up on Home) -------------------------------
    # <summary>
    # The pop-up's lists are live library containers fed by the skin's
    # continue_movies.xsp and continue_episodes.xsp, so Kodi owns the rows,
    # plays them and keeps them current from its own library events. The
    # service supplies the two things a skin cannot: the resume time of the
    # focused row, for the press-and-hold menu's "Resume from" entry, and the
    # three menu actions behind Skin.String(continue_command).
    # </summary>

    def update_continue_watching(self):
        """
        <summary>
        Serve the Continue Watching pop-up: run a press-and-hold menu action
        when Skin.String(continue_command) is set, publish continue_focus
        while one of the pop-up's lists has focus so DialogContextMenu can
        swap in the skin's own rows, and keep continue_resume describing the
        focused row. Cheap enough to call every tick.
        </summary>
        <remarks>
        The menu rows cannot capture the item themselves: inside a dialog
        opened over Home, ListItem is empty (Home has no current item the
        way a media window has), so the row acted on is the one this tick
        last saw focused, remembered in _continue_focus_key and mirrored to
        the continue_label property for the menu's heading. A press and
        hold takes longer than a tick, so that key is current by the time
        the menu opens. Nothing here changes while the context menu itself
        is open: the focused control is then the menu's, and clearing
        continue_focus at that moment would hide the rows the user is
        looking at. The resume lookup runs on a daemon thread with a key
        latch so a slow video database never stalls the loop and a late
        reply never describes the wrong row. The menu action itself runs
        on its own daemon thread for the same reason: it writes to the
        video database and a sleeping database would otherwise hold the
        whole loop, the sleep countdown and every command channel with
        it, until the call timed out. A second press while one action is
        still running is dropped and logged rather than queued.
        </remarks>
        """
        if self._hidden_played:
            self._hidden_start_unhide()
        cmd = self._take_command("continue_command")
        if cmd:
            dbtype, dbid = self._continue_focus_key or ("", 0)
            if cmd == "hide":
                # HIDE-CONTINUE: the action needs to know which row it was:
                # a Next Up row hides the show, the others the file.
                cmd = "hide:" + self._continue_focus_list
            # Dropped here, on the loop, so the next tick re-reads the
            # resume time of whatever row is focused now.
            self._continue_focus_key = None
            if (self._continue_action_thread is not None
                    and self._continue_action_thread.is_alive()):
                _dlog("continue watching: %s dropped, an action is still "
                      "running" % cmd)
                return
            self._continue_action_thread = threading.Thread(
                target=self._continue_action_worker,
                args=(cmd, dbtype, dbid),
                name="functional-continue-action", daemon=True)
            self._continue_action_thread.start()
            return

        if xbmc.getCondVisibility("Window.IsActive(contextmenu)"):
            return
        win = _home_window()
        focused = (xbmc.getCondVisibility("Window.IsActive(home)")
                   and not xbmc.getCondVisibility("Skin.HasSetting(hide_continue)")
                   and xbmc.getInfoLabel("System.CurrentControlId") in self.CONTINUE_LISTS)
        if focused != self._continue_focused:
            self._continue_focused = focused
            if focused:
                win.setProperty("continue_focus", "1")
            else:
                win.clearProperty("continue_focus")
        if not focused:
            if self._continue_focus_key is not None:
                self._continue_focus_key = None
                win.clearProperty("continue_resume")
            return

        dbtype = xbmc.getInfoLabel("ListItem.DBTYPE").strip().lower()
        dbid = self._safe_int(xbmc.getInfoLabel("ListItem.DBID"), 0)
        key = (dbtype, dbid)
        if key == self._continue_focus_key:
            return
        self._continue_focus_key = key
        self._continue_focus_list = xbmc.getInfoLabel("System.CurrentControlId")
        win.clearProperty("continue_resume")
        win.setProperty("continue_label", xbmc.getInfoLabel("ListItem.Label"))
        if dbtype not in ("movie", "episode") or dbid <= 0:
            return
        with self._continue_lock:
            self._continue_key += 1
            gen = self._continue_key
        threading.Thread(
            target=self._continue_resume_worker, args=(gen, dbtype, dbid),
            name="functional-continue", daemon=True).start()

    def _continue_resume_worker(self, gen, dbtype, dbid):
        """
        <summary>
        Daemon thread body: look up one row's resume point and publish it as
        the continue_resume Home property (HH:MM:SS) if this lookup is still
        the latest.
        </summary>
        <param name="gen">Generation number taken when the lookup started.</param>
        <param name="dbtype">"movie" or "episode".</param>
        <param name="dbid">Library id of the row.</param>
        """
        kind = "Movie" if dbtype == "movie" else "Episode"
        resp = _jsonrpc("VideoLibrary.Get%sDetails" % kind,
                        {dbtype + "id": dbid, "properties": ["resume"]})
        details = (resp.get("result") or {}).get(dbtype + "details") or {}
        try:
            position = int(float((details.get("resume") or {}).get("position") or 0))
        except (TypeError, ValueError):
            position = 0
        label = ""
        if position > 0:
            label = "%02d:%02d:%02d" % (position // 3600, (position % 3600) // 60, position % 60)
        with self._continue_lock:
            if gen != self._continue_key:
                return
            _home_window().setProperty("continue_resume", label)

    def _continue_action_worker(self, cmd, dbtype, dbid):
        """
        <summary>
        Daemon thread body: run one press and hold menu action and log,
        never raise, when it fails.
        </summary>
        <param name="cmd">continue_command value: resume, watched or unwatched.</param>
        <param name="dbtype">"movie" or "episode" of the row the menu was opened on.</param>
        <param name="dbid">Library id of that row.</param>
        """
        try:
            self._continue_action(cmd, dbtype, dbid)
        except Exception:  # noqa: BLE001
            _dlog("continue watching: %s failed:\n%s"
                  % (cmd, traceback.format_exc()), xbmc.LOGERROR)

    def _continue_action(self, cmd, dbtype, dbid):
        """
        <summary>
        Run one entry of the pop-up's press-and-hold menu. Called on the
        action thread, never on the loop.
        </summary>
        <param name="cmd">continue_command value: resume, watched, unwatched, play, or hide:CONTROLID.</param>
        <param name="dbtype">"movie" or "episode" of the row the menu was opened on.</param>
        <param name="dbid">Library id of that row.</param>
        <remarks>
        "watched" bumps the play count and clears the resume point, which is
        what Kodi's own "Mark as watched" does; "unwatched" zeroes both.
        The row leaves the pop-up through Kodi's own VideoLibrary.OnUpdate
        handling, which its directory provider honours within a second for
        a row it holds (verified on 21.3) as long as the container is being
        processed, which is why Home.xml parks the closed panel off screen
        instead of hiding it. That announcement is only raised for a play
        count change, see the unwatched branch. The caller drops the
        remembered focus key before starting this thread, so the next
        tick re-reads the resume time of whatever row is focused now.
        </remarks>
        """
        if dbtype not in ("movie", "episode") or dbid <= 0:
            _dlog("continue watching: %s ignored, no item captured" % cmd)
            return
        kind = "Movie" if dbtype == "movie" else "Episode"
        idkey = dbtype + "id"
        _dlog("continue watching: %s %s %d" % (cmd, dbtype, dbid))
        if cmd.startswith("hide:"):
            self._continue_hide(dbtype, dbid, cmd[5:] == self.NEXTUP_LIST)
        elif cmd == "resume":
            _jsonrpc("Player.Open", {"item": {idkey: dbid}, "options": {"resume": True}})
        elif cmd == "play":
            _jsonrpc("Player.Open", {"item": {idkey: dbid}})
        elif cmd in ("watched", "unwatched"):
            resp = _jsonrpc("VideoLibrary.Get%sDetails" % kind,
                            {idkey: dbid, "properties": ["playcount"]})
            details = (resp.get("result") or {}).get(dbtype + "details") or {}
            count = self._safe_int(details.get("playcount"), 0)
            params = {idkey: dbid, "resume": {"position": 0, "total": 0}}
            if cmd == "watched":
                params["playcount"] = count + 1
                _jsonrpc("VideoLibrary.Set%sDetails" % kind, params)
            elif count > 0:
                params["playcount"] = 0
                _jsonrpc("VideoLibrary.Set%sDetails" % kind, params)
            else:
                # Kodi announces VideoLibrary.OnUpdate only when the play
                # count actually changes, and the pop-up's containers reload
                # only on an announcement for a row they hold. Clearing the
                # resume point of a never-finished title changes no play
                # count, so it would stay in the row. Bump the count to one
                # in the same write that clears the bookmark (the row goes),
                # then back to zero (announced too, but the row no longer
                # holds the item, so Kodi ignores it). Verified on 21.3.
                # That count of one is not a watch, so Remove Watched lists
                # are told to let its announcement pass.
                self._lists_watch_ignore[(dbtype, dbid)] = time.time() + 10
                params["playcount"] = 1
                _jsonrpc("VideoLibrary.Set%sDetails" % kind, params)
                _jsonrpc("VideoLibrary.Set%sDetails" % kind, {idkey: dbid, "playcount": 0})
        else:
            _dlog("continue command ignored: %r" % cmd)

    # ---- HIDE-CONTINUE, item 39 phase I (13/11/2026) -------------------------
    # <summary>
    # Hide from Continue Watching: the press and hold menu's fourth row while
    # Skin.HasSetting(continue_hide) is on. The store is continue_hidden.json
    # in the skin's data folder; the module helpers above say what is in it.
    # Home reads continue_movies_path and continue_episodes_path only while the
    # switch is on, so switching it off shows every row again at once and
    # leaves the store for the next time it is on.
    # </summary>

    HIDDEN_FILE = "special://profile/addon_data/skin.functional/continue_hidden.json"

    def _hidden_path(self):
        """<summary>Absolute path of continue_hidden.json, creating its folder.</summary>
        <returns>Filesystem path as a string.</returns>"""
        folder = xbmcvfs.translatePath("special://profile/addon_data/skin.functional/")
        if not xbmcvfs.exists(folder):
            xbmcvfs.mkdirs(folder)
        return xbmcvfs.translatePath(self.HIDDEN_FILE)

    def _hidden_load(self):
        """
        <summary>
        Bring self._hidden up to date with continue_hidden.json. Call with
        _hidden_lock held.
        </summary>
        <remarks>
        The same care as _shows_load: read again when the file's size or
        change time moves, a missing file is an empty store, and a file that
        cannot be read is renamed aside under a timestamped name, never
        removed or written over. If even the rename fails the store is
        frozen: it reads as empty and refuses to save.
        </remarks>
        """
        path = self._hidden_path()
        stamp = self._file_stamp(path)
        if self._hidden is not None and stamp == self._hidden_stamp:
            return
        self._hidden, self._hidden_stamp, self._hidden_frozen = (
            {"version": 1, "files": {}, "shows": {}}, stamp, False)
        if stamp is None:
            return
        try:
            with open(path, encoding="utf-8-sig") as handle:
                self._hidden = parse_hidden_doc(handle.read())
            return
        except Exception:  # noqa: BLE001, any failure to read means damaged
            _dlog("continue_hidden.json unreadable:\n" + traceback.format_exc(),
                  xbmc.LOGWARNING)
        aside = path + time.strftime(".bad-%Y%m%d-%H%M%S")
        n = 1
        while os.path.exists(aside if n == 1 else "%s-%d" % (aside, n)):
            n += 1
        aside = aside if n == 1 else "%s-%d" % (aside, n)
        try:
            os.rename(path, aside)
            self._hidden_stamp = None
            _dlog("continue_hidden.json set aside as %s" % os.path.basename(aside),
                  xbmc.LOGWARNING)
        except OSError:
            self._hidden_frozen = True
            _dlog("continue_hidden.json could not be set aside, so nothing will "
                  "be saved over it", xbmc.LOGERROR)

    def _hidden_save(self):
        """
        <summary>Write self._hidden to continue_hidden.json. Call with _hidden_lock held.</summary>
        <returns>True when the file was written.</returns>
        <remarks>Written beside itself and renamed into place, so a crash
        mid write leaves the old file whole.</remarks>
        """
        if self._hidden_frozen:
            return False
        path = self._hidden_path()
        part = path + ".part"
        try:
            with open(part, "w", encoding="utf-8") as handle:
                json.dump(self._hidden, handle, indent=1, sort_keys=True)
            os.replace(part, path)
        except OSError:
            _dlog("continue_hidden.json not written:\n" + traceback.format_exc(),
                  xbmc.LOGERROR)
            return False
        self._hidden_stamp = self._file_stamp(path)
        return True

    def _hidden_publish(self):
        """
        <summary>
        Point Home's two Continue rows at paths that leave out what is
        hidden. Call with _hidden_lock held.
        </summary>
        <remarks>
        HIDE-URL. A kind with nothing hidden clears its property, so Home
        goes back to the skin's own playlist. A kind whose hidden files did
        not change keeps the very same path, so its row is not reloaded and
        does not jump back to its first title.
        </remarks>
        """
        win = _home_window()
        for dbtype, kind in HIDDEN_KINDS.items():
            url = hidden_url(dbtype, hidden_files_of(self._hidden or {}, dbtype))
            prop = "continue_%s_path" % kind
            if not url:
                win.clearProperty(prop)
            elif win.getProperty(prop) != url:
                win.setProperty(prop, url)

    def hidden_startup(self):
        """
        <summary>Once at start up: point Home at the playlists for what is already hidden.</summary>
        """
        try:
            with self._hidden_lock:
                self._hidden_load()
                self._hidden_publish()
        except Exception:  # noqa: BLE001
            _dlog("hide continue: start up failed:\n" + traceback.format_exc(),
                  xbmc.LOGERROR)

    def _continue_hide(self, dbtype, dbid, from_nextup):
        """
        <summary>
        Hide one row: its file from the Continue rows, or for a Next Up row
        its show from Next Up. Runs on the action thread.
        </summary>
        <param name="dbtype">"movie" or "episode".</param>
        <param name="dbid">Library id of the row.</param>
        <param name="from_nextup">True when the menu was opened on the Next Up row.</param>
        <remarks>
        Kept by file and by show key, never by library id: Jellyfin for Kodi
        hands a dropped row's number to the next item added (LISTS-ID-CHECK).
        </remarks>
        """
        if from_nextup:
            resp = _jsonrpc("VideoLibrary.GetEpisodeDetails",
                            {"episodeid": dbid, "properties": ["tvshowid"]})
            details = (resp.get("result") or {}).get("episodedetails") or {}
            keys, title = self._show_keys_for(self._safe_int(details.get("tvshowid"), 0))
            if not keys:
                _dlog("hide continue: episode %d has no show to hide" % dbid)
                return
            with self._hidden_lock:
                self._hidden_load()
                self._hidden["shows"][keys[0]] = {"title": title, "at": int(time.time())}
                saved = self._hidden_save()
            _dlog("hide continue: show %s hidden from Next Up (%s)"
                  % (keys[0], "saved" if saved else "not saved"))
            self._nextup_last = 0.0
            return
        kind = "Movie" if dbtype == "movie" else "Episode"
        resp = _jsonrpc("VideoLibrary.Get%sDetails" % kind,
                        {dbtype + "id": dbid, "properties": ["file", "title"]})
        details = (resp.get("result") or {}).get(dbtype + "details") or {}
        path = details.get("file") or ""
        if not path:
            _dlog("hide continue: %s %d has no file to hide" % (dbtype, dbid))
            return
        with self._hidden_lock:
            self._hidden_load()
            self._hidden["files"][path] = {
                "type": dbtype, "title": details.get("title") or details.get("label") or "",
                "at": int(time.time())}
            saved = self._hidden_save()
            self._hidden_publish()
        _dlog("hide continue: %s %d hidden (%s)" % (dbtype, dbid, "saved" if saved else "not saved"))

    def _hidden_note_play(self, data):
        """
        <summary>
        Notification thread: queue the item a Player.OnAVStart names, so the
        loop can bring it back if it was hidden.
        </summary>
        <param name="data">The announcement's JSON text.</param>
        """
        try:
            item = (json.loads(data or "{}") or {}).get("item") or {}
        except ValueError:
            return
        dbtype = item.get("type")
        dbid = self._safe_int(item.get("id"), 0)
        if dbtype in ("movie", "episode") and dbid > 0:
            self._hidden_played.append((dbtype, dbid))

    def _hidden_start_unhide(self):
        """
        <summary>
        Loop: hand the plays queued by _hidden_note_play to a daemon thread,
        unless nothing is hidden at all, in which case they are dropped.
        </summary>
        """
        items = []
        while self._hidden_played:
            items.append(self._hidden_played.popleft())
        with self._hidden_lock:
            doc = self._hidden or {}
            if not doc.get("files") and not doc.get("shows") and self._hidden_stamp is None:
                return
        threading.Thread(target=self._hidden_unhide_worker, args=(items,),
                         name="functional-unhide", daemon=True).start()

    def _hidden_unhide_worker(self, items):
        """
        <summary>
        Daemon thread body: bring back each played item, and the show of each
        played episode, then rewrite the playlists if anything changed.
        </summary>
        <param name="items">(dbtype, dbid) pairs from Player.OnAVStart.</param>
        """
        try:
            for dbtype, dbid in items:
                kind = "Movie" if dbtype == "movie" else "Episode"
                props = ["file", "tvshowid"] if dbtype == "episode" else ["file"]
                resp = _jsonrpc("VideoLibrary.Get%sDetails" % kind,
                                {dbtype + "id": dbid, "properties": props})
                details = (resp.get("result") or {}).get(dbtype + "details") or {}
                keys = []
                if dbtype == "episode":
                    keys, _title = self._show_keys_for(
                        self._safe_int(details.get("tvshowid"), 0))
                with self._hidden_lock:
                    self._hidden_load()
                    if unhide_played(self._hidden, details.get("file") or "", keys):
                        self._hidden_save()
                        self._hidden_publish()
                        self._nextup_last = 0.0
                        _dlog("hide continue: %s %d played, shown again" % (dbtype, dbid))
        except Exception:  # noqa: BLE001
            _dlog("hide continue: unhide failed:\n" + traceback.format_exc(),
                  xbmc.LOGERROR)

    # ---- WATCHLIST, item 22 phase I (13/11/2026) -----------------------------
    # <summary>
    # The third tab of the Continue Watching pop up, off until
    # Skin.String(watchlist_source) is "tag" or "list". A tag gives two
    # library rows, films and shows carrying it, read through videodb paths
    # (see videodb_url); a list gives one row of that named list's video items in the
    # list's own order, as Watchlist.N.* properties, since a list can hold
    # files the library does not know. With the source off every property
    # is cleared.
    # </summary>

    WATCH_REFRESH_SECS = 10       # how often a list source is read again
    WATCH_MAX = 12                # slots the WatchlistItems include provides

    def update_watchlist(self):
        """
        <summary>
        Fast ticker: answer the Watchlist command channel, and keep the tab's
        rows matching the source, the tag and the chosen list.
        </summary>
        <remarks>
        Cheap when nothing changed: three skin strings compared with what
        was published. A tag source sets its two paths once per tag; the
        library keeps those rows current itself. A list source is read again
        every WATCH_REFRESH_SECS from the lists already in memory, so an item
        added on the Lists screen shows within seconds without a file read.
        </remarks>
        """
        cmd = self._take_command("watchlist_command")
        if cmd == "pick":
            # WATCHLIST-FIX: the skin's one dialog slot, so pickers never stack.
            self._spawn_dialog(self._watch_pick)
        elif cmd:
            threading.Thread(target=self._watch_command_worker, args=(cmd,),
                             name="functional-watchlist", daemon=True).start()
        source = xbmc.getInfoLabel("Skin.String(watchlist_source)").strip().lower()
        if source == "tag":
            state = ("tag", xbmc.getInfoLabel("Skin.String(watchlist_tag)").strip() or _L(31899))
        elif source == "list":
            state = ("list", xbmc.getInfoLabel("Skin.String(watchlist_list)").strip())
        else:
            state = None
        due = state is not None and state[0] == "list" and (
            time.time() - self._watch_last >= self.WATCH_REFRESH_SECS)
        if state == self._watch_state and not due:
            return
        self._watch_last = time.time()
        self._watch_publish(state)

    def _watch_publish(self, state):
        """
        <summary>Write what the Watchlist tab shows for one source.</summary>
        <param name="state">("tag", name), ("list", name) or None for off.</param>
        <remarks>
        Each kind of property is cleared when its source is not the one in
        use, so switching from a tag to a list leaves no tag rows behind.
        </remarks>
        """
        win = _home_window()
        changed = state != self._watch_state
        self._watch_state = state
        if state is None or state[0] != "tag":
            win.clearProperty("watchlist_movies_path")
            win.clearProperty("watchlist_tvshows_path")
        elif changed:
            for kind in ("movies", "tvshows"):
                win.setProperty("watchlist_%s_path" % kind, watchlist_url(kind, state[1]))
            _dlog("watchlist: tag %r" % state[1])
        items = []
        if state is not None and state[0] == "list" and state[1]:
            for lst in self._lists_load():
                if lst["name"].replace('"', "") == state[1]:
                    items = [it for it in lst["items"] if it["kind"] == "video"][:self.WATCH_MAX]
                    break
        self._watch_rows(items, state is not None and state[0] == "list")

    def _watch_rows(self, items, listed):
        """
        <summary>Publish the list source's row as Watchlist.N.* slots.</summary>
        <param name="items">The list records to show, in order.</param>
        <param name="listed">True while the source is a list, so a count of 0 means empty rather than off.</param>
        """
        win = _home_window()
        used_before = len(self._watch_items)
        self._watch_items = list(items)
        for i in range(max(len(items), used_before)):
            n = i + 1
            if i < len(items):
                it = items[i]
                win.setProperty("Watchlist.%d.Label" % n, it["label"])
                win.setProperty("Watchlist.%d.Sub" % n, self._list_item_sub(it))
                win.setProperty("Watchlist.%d.Thumb" % n, it["thumb"])
                # HOME-HERO: the art Home shows behind the menu for this slot.
                fanart, logo = self._record_hero(it)
                win.setProperty("Watchlist.%d.Fanart" % n, fanart)
                win.setProperty("Watchlist.%d.Logo" % n, logo)
            else:
                for key in ("Label", "Sub", "Thumb", "Fanart", "Logo"):
                    win.clearProperty("Watchlist.%d.%s" % (n, key))
        if listed:
            win.setProperty("Watchlist.Count", str(len(items)))
        else:
            win.clearProperty("Watchlist.Count")

    def _watch_pick(self):
        """
        <summary>Ask which named list feeds the Watchlist tab. Runs in the dialog slot.</summary>
        <remarks>
        WATCHLIST-FIX (review of 13/11/2026). The name is written with
        _set_skin_string, which quotes it so a comma survives Kodi's builtin
        argument split, and drops any double quote, which Kodi cannot carry;
        _watch_publish compares names the same way, so such a list still
        matches.
        </remarks>
        """
        names = [lst["name"] for lst in self._lists_load()]
        if not names:
            self._lists_notify(_L(31904), error=True)
            return
        current = xbmc.getInfoLabel("Skin.String(watchlist_list)")
        plain = [n.replace('"', "") for n in names]
        choice = xbmcgui.Dialog().select(
            _L(31903), names, preselect=plain.index(current) if current in plain else -1)
        if choice >= 0:
            _set_skin_string("watchlist_list", names[choice])
            self._watch_state = None

    def _list_renamed(self, old, new):
        """
        <summary>
        Carry the settings that name a list along when it is renamed, or
        clear them when it is deleted.
        </summary>
        <param name="old">The list's name before.</param>
        <param name="new">Its new name, or "" when the list was deleted.</param>
        <remarks>
        WATCHLIST-FIX. Called from Rename and Delete on the Lists screen and
        from the same two calls of the lists API, so the Watchlist does not
        go quietly empty when its list changes name or goes. Names compare
        with double quotes dropped, as _set_skin_string stores them.
        </remarks>
        """
        keys = ["watchlist_list"] + ["widget%d_list" % row for row in self.WIDGET_ROWS]
        for key in keys:
            if xbmc.getInfoLabel("Skin.String(%s)" % key) != old.replace('"', ""):
                continue
            if new:
                _set_skin_string(key, new)
            else:
                xbmc.executebuiltin("Skin.Reset(%s)" % key)
                if key.startswith("widget"):
                    # HOME-WIDGETS-FIX: a row whose list is gone is off, not
                    # an empty row holding the menu at the top.
                    xbmc.executebuiltin("Skin.Reset(%s)" % key[:-5])

    def _watch_command_worker(self, cmd):
        """
        <summary>
        Daemon thread body: "play:N" plays slot N of the list row, or opens
        a show or season. The pick has its own method, _watch_pick.
        </summary>
        <param name="cmd">The watchlist_command value.</param>
        <remarks>
        A film or episode plays through Player.Open with resume, so one
        part way through carries on; a file the library does not know plays
        by path. A whole show or season opens its library page rather than
        queueing every episode, which is what the Lists screen's Port is for.
        Any failure is logged, never raised.
        </remarks>
        """
        try:
            if not cmd.startswith("play:"):
                _dlog("watchlist command ignored: %r" % cmd)
                return
            slot = self._safe_int(cmd[5:], 0) - 1
            items = list(self._watch_items)
            if not 0 <= slot < len(items):
                _dlog("watchlist: slot %r is empty, ignored" % cmd)
                return
            it = items[slot]
            if it["dbtype"] in self.LIST_GROUP_TYPES:
                showid, season = self._list_group_where(it)
                if not showid:
                    self._lists_notify(_L(31905), error=True)
                    return
                path = "videodb://tvshows/titles/%d/" % showid
                if season is not None:
                    path += "%d/" % season
                xbmc.executebuiltin("ActivateWindow(Videos,%s,return)" % path)
                return
            _jsonrpc("Player.Open", {"item": self._list_item_spec(it), "options": {"resume": True}})
            _dlog("watchlist: played slot %d" % (slot + 1))
        except Exception:  # noqa: BLE001
            _dlog("watchlist: %s failed:\n%s" % (cmd, traceback.format_exc()), xbmc.LOGERROR)

    # ---- MORE-LIKE, item 31 phase K (13/11/2026) -----------------------------
    # <summary>
    # The More like this row on the info screen, off until
    # Skin.String(more_like) is collection, director or genre. The row is a
    # library container in DialogVideoInfo; this service only works out its
    # path from the item on screen, through videodb_url, so the titles are
    # real library items with Kodi's own click and menu.
    # </summary>

    # MORE-LIKE-FIX (review of 13/11/2026): Kodi applies only the rules of a
    # path's playlist and the row sorts itself newest first (its content tag),
    # so every choice says the order the viewer actually gets.
    MORE_LIKE_ORDER = {"collection": ("year", "descending"),
                       "director": ("year", "descending"),
                       "genre": ("year", "descending")}
    MORE_LIKE_YEARS = 5           # a genre match keeps to this many years either side

    def update_info_like(self):
        """
        <summary>
        Fast ticker: keep Window(home).Property(InfoLikePath) matching the
        item on the info screen while the row is switched on.
        </summary>
        <remarks>
        A film offers its collection, its first director or its first genre,
        as chosen; a show has no collection or director in Kodi's library, so
        it always uses its first genre. Anything else (a season, an episode)
        gets no row. The item itself is left out by title. The property is
        written only when the path changes and cleared when the screen closes,
        so with the choice Off this reads one string a tick.
        </remarks>
        """
        if xbmc.getCondVisibility("Window.IsActive(%d)" % self.ACTOR_PAGE):
            # ACTOR-PAGE-FIX: the actor page sits over the info screen and a
            # bare ListItem then names the page's focused title, not the info
            # screen's; hold everything as it is until the page closes.
            return
        choice = xbmc.getInfoLabel("Skin.String(more_like)").strip().lower()
        path = ""
        if (choice in self.MORE_LIKE_ORDER
                and xbmc.getCondVisibility("Window.IsActive(%s)" % self.INFO_DIALOG)):
            path = self._like_path(choice, xbmc.getInfoLabel("ListItem.DBType").lower())
        if path != self._like_shown:
            self._like_shown = path
            win = _home_window()
            if path:
                win.setProperty("InfoLikePath", path)
            else:
                win.clearProperty("InfoLikePath")

    def _like_path(self, choice, dbtype):
        """
        <summary>The library path for the More like this row, or "".</summary>
        <param name="choice">"collection", "director" or "genre".</param>
        <param name="dbtype">The info screen item's ListItem.DBType.</param>
        <returns>A videodb path, or "" when the item has nothing to match on.</returns>
        """
        if dbtype == "tvshow":
            kind, choice = "tvshows", "genre"
        elif dbtype == "movie":
            kind = "movies"
        else:
            return ""
        first = lambda label: xbmc.getInfoLabel(label).split(" / ")[0].strip()
        value = {"collection": lambda: xbmc.getInfoLabel("ListItem.Set").strip(),
                 "director": lambda: first("ListItem.Director"),
                 "genre": lambda: first("ListItem.Genre")}[choice]()
        if not value:
            return ""
        field = {"collection": "set", "director": "director", "genre": "genre"}[choice]
        rules = {"and": [{"field": field, "operator": "is", "value": [value]},
                         {"field": "title", "operator": "isnot",
                          "value": [xbmc.getInfoLabel("ListItem.Title")]}]}
        year = self._safe_int(xbmc.getInfoLabel("ListItem.Year"), 0)
        if choice == "genre" and year > 0:
            # MORE-LIKE-FIX: the genre alone matched thousands of titles on a
            # big library and gave every film of that genre the same twelve
            # newest ones; the years around the item's own keep it close.
            span = self.MORE_LIKE_YEARS
            rules["and"] += [{"field": "year", "operator": "greaterthan", "value": [str(year - span - 1)]},
                             {"field": "year", "operator": "lessthan", "value": [str(year + span + 1)]}]
        method, direction = self.MORE_LIKE_ORDER[choice]
        return videodb_url(kind, rules, method, direction)

    # ---- STUDIO-LOGO, item 34 phase K (13/11/2026) ---------------------------
    # <summary>
    # The studio or network logo on the info screen, off until
    # Skin.HasSetting(show_studio_logo). The pictures come from Kodi's own
    # Studio Icons pack; this service publishes which studio to draw and,
    # when the switch is turned on or off, offers to install the pack or to
    # leave, disable or uninstall it. Nothing is ever installed or removed
    # without the viewer saying yes in Kodi's own dialogs.
    # </summary>

    STUDIO_PACK = "resource.images.studios.white"

    def update_info_studio(self):
        """
        <summary>
        Fast ticker: answer studio_command, and publish the first studio of
        the item on the info screen as Window(home).Property(InfoStudio).
        </summary>
        <remarks>
        Kodi joins several studios with " / ", and the pack has one picture
        per studio, so only the first is drawn. The property is written only
        when it changes and cleared when the switch is off or the screen
        closes, so the cost while nothing changes is two condition reads.
        </remarks>
        """
        cmd = self._take_command("studio_command")
        if cmd in ("on", "off"):
            # STUDIO-LOGO-FIX: the press says which way it went, so a double
            # press is answered for the state it asked for, not a later one.
            if self._dialog_thread is not None and self._dialog_thread.is_alive():
                _dlog("studio logo: switched %s while another dialog was open; "
                      "no offer this time" % cmd)
            else:
                self._spawn_dialog(lambda: self._studio_offer(cmd == "on"))
        if xbmc.getCondVisibility("Window.IsActive(%d)" % self.ACTOR_PAGE):
            # ACTOR-PAGE-FIX: the actor page sits over the info screen and a
            # bare ListItem then names the page's focused title, not the info
            # screen's; hold everything as it is until the page closes.
            return
        name = ""
        if (xbmc.getCondVisibility("Skin.HasSetting(show_studio_logo)")
                and xbmc.getCondVisibility("Window.IsActive(%s)" % self.INFO_DIALOG)):
            name = xbmc.getInfoLabel("ListItem.Studio").split(" / ")[0].strip()
        if name != self._studio_shown:
            self._studio_shown = name
            if name:
                _home_window().setProperty("InfoStudio", name)
            else:
                _home_window().clearProperty("InfoStudio")

    def _studio_offer(self, on):
        """
        <summary>
        Runs in the dialog slot after the switch is pressed: switched on
        without the pack, offer to install or enable it; switched off with
        the pack, offer to leave, disable or uninstall it.
        </summary>
        <param name="on">True when the press switched the logo on.</param>
        <remarks>
        The install goes through Kodi's InstallAddon, which asks again in
        Kodi's own words and fetches from the Kodi repository. Kodi has no
        builtin or JSON-RPC call that uninstalls an add-on, so Uninstall
        opens Kodi's own page of installed image packs and says to choose
        Studio Icons and Uninstall there. Disable uses Addons.SetAddonEnabled.
        </remarks>
        """
        pack = self.STUDIO_PACK
        installed = xbmc.getCondVisibility("System.HasAddon(%s)" % pack)
        enabled = installed and xbmc.getCondVisibility("System.AddonIsEnabled(%s)" % pack)
        dialog = xbmcgui.Dialog()
        if on and not installed:
            if dialog.yesno(_L(31923), _L(31924)):
                xbmc.executebuiltin("InstallAddon(%s)" % pack)
            else:
                dialog.notification(_L(31923), _L(31925), xbmcgui.NOTIFICATION_INFO)
        elif on and not enabled:
            if dialog.yesno(_L(31923), _L(31926)):
                _jsonrpc("Addons.SetAddonEnabled", {"addonid": pack, "enabled": True})
        elif not on and installed:
            choice = dialog.select(_L(31927), [_L(31928), _L(31929), _L(31930)])
            if choice == 1:
                _jsonrpc("Addons.SetAddonEnabled", {"addonid": pack, "enabled": False})
            elif choice == 2:
                xbmc.executebuiltin("ActivateWindow(addonbrowser,addons://user/kodi.resource.images/,return)")
                dialog.notification(_L(31923), _L(31931), xbmcgui.NOTIFICATION_INFO, 8000)
        _dlog("studio logo: switch %s, pack %s" % ("on" if on else "off",
              "enabled" if enabled else "installed" if installed else "missing"))

    # ---- ABOUT-PAGE-51, item 51 (13/12/2026) -------------------------------
    # <summary>
    # The About page in Skin Settings shows whether this helper is alive.
    # The page's button clears About.Helper and sets about_command; the
    # answer below is the proof, so a helper that has died leaves the row
    # reading Not answering. Nothing here runs until the page is opened.
    # </summary>

    def update_about_command(self):
        """
        <summary>Fast ticker: answer about_command, "refresh", with proof of life for the About page.</summary>
        <remarks>
        Sets About.Since, when this helper started, and the two sizes
        before About.Helper, so the row never shows Running with no time
        beside it. One string
        read on every other tick.
        </remarks>
        """
        if self._take_command("about_command") != "refresh":
            return
        _set_home_property("About.Since", getattr(self, "_about_since", ""))
        _set_home_property("About.Memory", _about_size(xbmc.getInfoLabel("System.FreeMemory")))
        _set_home_property("About.Disk", _about_size(xbmc.getInfoLabel("System.FreeSpace")))
        _set_home_property("About.Helper", "ok")

    # ---- MUSIC-LYRICS, item 42 phase N (15/11/2026) -------------------------
    # <summary>
    # Lyrics on the music screen come from CU LRC Lyrics, which draws its
    # own window there; the skin ships that window
    # (xml/script-cu-lrclyrics-main.xml), which Kodi uses in place of the
    # add-on's: Functional's look with the switch on, a plain panel close
    # to the add-on's own with it off. This section answers the switch: on, it offers to
    # install and set up CU LRC Lyrics; off, to leave, disable or
    # uninstall it. With the switch untouched nothing here runs.
    # </summary>

    LYRICS_ADDON = "script.cu.lrclyrics"

    def update_lyrics_command(self):
        """<summary>Fast ticker: answer lyrics_command, "on" or "off", with the offer in the dialog slot.</summary>"""
        cmd = self._take_command("lyrics_command")
        if cmd not in ("on", "off"):
            return
        if self._dialog_thread is not None and self._dialog_thread.is_alive():
            _dlog("lyrics: switched %s while another dialog was open; "
                  "no offer this time" % cmd)
        else:
            self._spawn_dialog(lambda: self._lyrics_offer(cmd == "on"))

    def _lyrics_offer(self, on):
        """
        <summary>
        Runs in the dialog slot after the switch is pressed: switched on,
        offer to install, enable and set up CU LRC Lyrics as needed;
        switched off with it installed, offer to leave, disable or
        uninstall it.
        </summary>
        <param name="on">True when the press switched the lyrics on.</param>
        <remarks>
        The install goes through Kodi's InstallAddon, which asks again in
        Kodi's own words; this waits up to a minute for it to land before
        the set up question, and stops quietly if the switch went off in
        the meantime or tells the viewer when it never landed (a declined
        Kodi prompt looks the same). Set up turns on CU LRC Lyrics' own service
        setting, so it starts with Kodi and shows lyrics whenever the
        music screen is up, and starts it once now. Kodi has no call that
        uninstalls an add-on, so Uninstall opens Kodi's page of lyrics
        add-ons, as the studio logo does for its pack.
        </remarks>
        """
        addon_id = self.LYRICS_ADDON
        dialog = xbmcgui.Dialog()
        installed = xbmc.getCondVisibility("System.HasAddon(%s)" % addon_id)
        enabled = installed and xbmc.getCondVisibility("System.AddonIsEnabled(%s)" % addon_id)
        if on:
            if not installed:
                if not dialog.yesno(_L(31947), _L(31948)):
                    dialog.notification(_L(31947), _L(31949), xbmcgui.NOTIFICATION_INFO)
                    return
                xbmc.executebuiltin("InstallAddon(%s)" % addon_id)
                monitor = xbmc.Monitor()
                for _ in range(60):
                    if xbmc.getCondVisibility("System.HasAddon(%s)" % addon_id):
                        break
                    if monitor.waitForAbort(1):
                        return
                else:
                    _dlog("lyrics: CU LRC Lyrics not installed after a minute")
                    dialog.notification(_L(31947), _L(31949), xbmcgui.NOTIFICATION_INFO)
                    return
                if not xbmc.getCondVisibility("Skin.HasSetting(music_lyrics)"):
                    # MUSIC-LYRICS-FIX: switched off again while the install ran.
                    _dlog("lyrics: switched off during the install, no set up")
                    return
                enabled = xbmc.getCondVisibility("System.AddonIsEnabled(%s)" % addon_id)
            if not enabled:
                if not dialog.yesno(_L(31947), _L(31950)):
                    return
                _jsonrpc("Addons.SetAddonEnabled", {"addonid": addon_id, "enabled": True})
            try:
                other = xbmcaddon.Addon(addon_id)
                ready = other.getSettingBool("service")
            except RuntimeError:
                _dlog("lyrics: CU LRC Lyrics settings could not be read")
                return
            if not ready and dialog.yesno(_L(31947), _L(31951)):
                other.setSettingBool("service", True)
                xbmc.executebuiltin("RunScript(%s)" % addon_id)
        elif installed:
            choice = dialog.select(_L(31952), [_L(31928), _L(31929), _L(31930)])
            if choice == 1:
                _jsonrpc("Addons.SetAddonEnabled", {"addonid": addon_id, "enabled": False})
            elif choice == 2:
                xbmc.executebuiltin("ActivateWindow(addonbrowser,addons://user/xbmc.python.lyrics/,return)")
                dialog.notification(_L(31947), _L(31954), xbmcgui.NOTIFICATION_INFO, 8000)
        _dlog("lyrics: switch %s, CU LRC Lyrics %s" % (
            "on" if on else "off", "enabled" if enabled else "installed" if installed else "missing"))

    # ---- HOME-WIDGETS, item 46 phase T (13/11/2026) --------------------------
    # <summary>
    # Up to three poster rows on Home, each switched on by choosing a source
    # for Skin.String(widgetN), N being 1 to 3. Library sources are smart
    # playlists Home reads directly (WidgetRowPath in Includes_Home.xml);
    # this service only offers the choice and, for a named list, publishes
    # the list's video items as Widget.N.M.* slots, as the Watchlist does.
    # With every row off nothing here does anything but read three strings.
    # </summary>

    WIDGET_ROWS = (1, 2, 3)
    WIDGET_MAX = 12               # slots the WidgetItems include provides per row
    WIDGET_SOURCES = (            # stored value, label string id
        ("recent_movies", 31910), ("recent_episodes", 31911),
        ("inprogress_movies", 31912), ("inprogress_episodes", 31913),
        ("unwatched_movies", 31914), ("unwatched_tvshows", 31915),
        ("random_movies", 31916))

    def update_widgets(self):
        """
        <summary>
        Fast ticker: answer widget_command, and keep each list row's slots
        matching its chosen list.
        </summary>
        <remarks>
        A row whose source is a library playlist needs nothing from here.
        A list row is read from the lists in memory when its source or list
        changes and again every WATCH_REFRESH_SECS, like the Watchlist.
        DUP-ROW: a duplicates row is a list row with no list name and
        Skin.String(widgetN_dups) set; it is published from the last scan
        and _dups_tick starts a scan when one is wanted.
        </remarks>
        """
        cmd = self._take_command("widget_command")
        if cmd.startswith("pick:"):
            # HOME-WIDGETS-FIX: pickers share the skin's one dialog slot.
            self._spawn_dialog(lambda: self._widget_command_worker(cmd))
        elif cmd:
            threading.Thread(target=self._widget_command_worker, args=(cmd,),
                             name="functional-widgets", daemon=True).start()
        due = time.time() - self._widget_last >= self.WATCH_REFRESH_SECS
        wanted = set()                   # DUP-ROW: the kinds some row shows
        for row in self.WIDGET_ROWS:
            source = xbmc.getInfoLabel("Skin.String(widget%d)" % row).strip().lower()
            state = None
            kind = ""
            if source == "list":
                state = xbmc.getInfoLabel("Skin.String(widget%d_list)" % row).strip()
                kind = self._dups_kind(row, state)
            if kind:
                # DUP-ROW: a duplicates row; it changes when a scan finishes.
                wanted.add(kind)
                state = ("dups", kind, self._dups_gen[kind])
            if state == self._widget_state[row] and not (state and due):
                continue
            self._widget_state[row] = state
            items = []
            total = None
            if kind:
                found = self._dups[kind]
                if found:
                    items, total = found["records"], found["total"]
            elif state:
                for lst in self._lists_load():
                    if lst["name"].replace('"', "") == state:
                        items = [it for it in lst["items"] if it["kind"] == "video"][:self.WIDGET_MAX]
                        break
            self._widget_slots(row, items, state is not None, total)
        if due:
            self._widget_last = time.time()
        self._dups_tick(wanted)

    def _widget_slots(self, row, items, listed, total=None):
        """
        <summary>Publish one list row as Widget.ROW.N.* slots and Widget.ROW.Count.</summary>
        <param name="row">Row number, 1 to 3.</param>
        <param name="items">The list records to show, in order.</param>
        <param name="listed">True while the row's source is a list.</param>
        <param name="total">DUP-ROW: how many duplicated titles a scan found,
        shown in the row's heading as Widget.ROW.Total; None clears it.</param>
        <remarks>DUP-ROW: a record that carries its own "sub" shows that
        under its poster in place of the list line.</remarks>
        """
        win = _home_window()
        used_before = len(self._widget_items[row])
        self._widget_items[row] = list(items)
        for i in range(max(len(items), used_before)):
            key = "Widget.%d.%d." % (row, i + 1)
            if i < len(items):
                it = items[i]
                win.setProperty(key + "Label", it["label"])
                win.setProperty(key + "Sub", it.get("sub") or self._list_item_sub(it))
                win.setProperty(key + "Thumb", it["thumb"])
                # HOME-HERO: the art Home shows behind the menu for this slot.
                fanart, logo = self._record_hero(it)
                win.setProperty(key + "Fanart", fanart)
                win.setProperty(key + "Logo", logo)
            else:
                for name in ("Label", "Sub", "Thumb", "Fanart", "Logo"):
                    win.clearProperty(key + name)
        if listed:
            win.setProperty("Widget.%d.Count" % row, str(len(items)))
        else:
            win.clearProperty("Widget.%d.Count" % row)
        if total:
            win.setProperty("Widget.%d.Total" % row, str(total))
        else:
            win.clearProperty("Widget.%d.Total" % row)

    # ---- DUP-ROW, 29/12/2026: the Duplicate Films and Episodes rows ----------
    # <summary>
    # Two more things a Home row can show: the films, or the episodes, that
    # are in the library more than once. One poster per duplicated title
    # with how many copies there are; pressing it lists the copies by path
    # and plays the one chosen.
    # </summary>
    # <remarks>
    # Stored as a list row with no list name: Skin.String(widgetN) is
    # "list", widgetN_list is empty and widgetN_dups is "movies" or
    # "episodes", so Home draws it with the list row it already has. The
    # whole library is read on a thread of its own, in pages, only while a
    # row asks for that kind: at start, and DUP_SETTLE_SECS after a scan,
    # a clean, a removal or a new item. With no such row nothing here does
    # anything but read the row strings.
    # </remarks>

    DUP_KINDS = (                 # stored value, label string id
        ("movies", 32270), ("episodes", 32271))
    DUP_EVENTS = ("VideoLibrary.OnScanFinished", "VideoLibrary.OnCleanFinished",
                  "VideoLibrary.OnRemove")
    DUP_SETTLE_SECS = 5           # quiet time after a library change before a rescan
    DUP_RETRY_SECS = 60           # wait after a scan the library did not answer
    DUP_PAGE = 5000               # library rows asked for per call
    DUP_MOVIE_PROPS = ["title", "year", "imdbnumber", "uniqueid", "file"]
    DUP_EPISODE_PROPS = ["tvshowid", "season", "episode", "title", "file"]

    def _dups_kind(self, row, name):
        """
        <summary>Which duplicates a list row shows, if any.</summary>
        <param name="row">Row number, 1 to 3.</param>
        <param name="name">The row's list name, Skin.String(widgetN_list).</param>
        <returns>"movies", "episodes", or "" for an ordinary list row.</returns>
        <remarks>A list name wins: a row given a list by some other route
        (Settings From a Browser) has its stale widgetN_dups reset here.</remarks>
        """
        kind = xbmc.getInfoLabel("Skin.String(widget%d_dups)" % row).strip().lower()
        if not kind:
            return ""
        if name:
            xbmc.executebuiltin("Skin.Reset(widget%d_dups)" % row)
            return ""
        return kind if kind in self._dups else ""

    def _dups_tick(self, wanted):
        """
        <summary>Fast ticker: start a duplicates scan when a row wants one.</summary>
        <param name="wanted">The kinds some Home row shows this pass.</param>
        <remarks>One scan thread at a time. A library change marks both
        kinds as due once DUP_SETTLE_SECS have passed with no further
        change, so a scan's burst of events costs one rescan, and nothing
        starts while Kodi's own library scan is still running.</remarks>
        """
        now = time.time()
        if self._dups_event and now - self._dups_event >= self.DUP_SETTLE_SECS:
            self._dups_event = 0.0
            for kind in self._dups_due:
                self._dups_due[kind] = now
        if not wanted or (self._dups_thread is not None and self._dups_thread.is_alive()):
            return
        kinds = [k for k, _sid in self.DUP_KINDS
                 if k in wanted and self._dups_due[k] is not None and now >= self._dups_due[k]]
        if not kinds or xbmc.getCondVisibility("Library.IsScanningVideo"):
            # Not while Kodi is scanning: a slow scan leaves gaps longer
            # than the settle time, and each would cost a whole read. The
            # kinds stay due, so one read follows the scan.
            return
        for kind in kinds:
            self._dups_due[kind] = None
        self._dups_thread = threading.Thread(target=self._dups_scan, args=(kinds,),
                                             name="functional-dups", daemon=True)
        self._dups_thread.start()

    def _dups_scan(self, kinds):
        """
        <summary>Daemon thread body: find the duplicates of each kind and keep them for the rows.</summary>
        <param name="kinds">The kinds to scan, "movies" and or "episodes".</param>
        <remarks>A kind the library did not answer for keeps what it had
        and is tried again after DUP_RETRY_SECS. Any failure is logged,
        never raised.</remarks>
        """
        for kind in kinds:
            try:
                started = time.time()
                groups = self._dups_groups(kind)
                if self.abortRequested():
                    return
                if groups is None:
                    self._dups_due[kind] = time.time() + self.DUP_RETRY_SECS
                    _dlog("dups: the library did not answer for %s, trying again later" % kind)
                    continue
                records = [r for r in (self._dup_record(kind, g) for g in groups[:self.WIDGET_MAX]) if r]
                self._dups[kind] = {"records": records, "total": len(groups)}
                self._dups_gen[kind] += 1
                _dlog("dups: %d duplicated %s, %.1fs" % (len(groups), kind, time.time() - started))
            except Exception:  # noqa: BLE001
                self._dups_due[kind] = time.time() + self.DUP_RETRY_SECS
                _dlog("dups: scan of %s failed:\n%s" % (kind, traceback.format_exc()), xbmc.LOGERROR)

    def _dups_rows(self, method, key, props):
        """
        <summary>Every row of one library listing, read a page at a time.</summary>
        <param name="method">VideoLibrary.GetMovies or VideoLibrary.GetEpisodes.</param>
        <param name="key">The result key the rows sit under.</param>
        <param name="props">The properties asked for.</param>
        <returns>A generator of rows.</returns>
        <exception cref="RuntimeError">The library gave no result for a page, or Kodi is closing.</exception>
        """
        start = 0
        while True:
            if self.abortRequested():
                raise RuntimeError("closing")
            resp = _jsonrpc(method, {"properties": props,
                                     "limits": {"start": start, "end": start + self.DUP_PAGE}})
            result = (resp or {}).get("result")
            if not isinstance(result, dict):
                raise RuntimeError("no result")
            page = result.get(key) or []
            for row in page:
                yield row
            start += self.DUP_PAGE
            limits = result.get("limits")
            total = limits.get("total", 0) if isinstance(limits, dict) else 0
            if not page or start >= total:
                return

    def _dups_groups(self, kind):
        """
        <summary>Ask the library for one kind and group its duplicates.</summary>
        <param name="kind">"movies" or "episodes".</param>
        <returns>The groups from dup_movie_groups or dup_episode_groups; None when the library did not answer.</returns>
        """
        try:
            if kind == "movies":
                return dup_movie_groups(list(self._dups_rows(
                    "VideoLibrary.GetMovies", "movies", self.DUP_MOVIE_PROPS)))
            return dup_episode_groups(self._dups_rows(
                "VideoLibrary.GetEpisodes", "episodes", self.DUP_EPISODE_PROPS))
        except RuntimeError:
            return None

    def _dup_record(self, kind, group):
        """
        <summary>The Home row record for one duplicated title.</summary>
        <param name="kind">"movies" or "episodes".</param>
        <param name="group">Its copies, two or more library rows.</param>
        <returns>A record _widget_slots can publish, with the copies kept
        for the pop-up; None when the first copy has no library id.</returns>
        <remarks>One library call, for the first copy's poster and, for an
        episode, its show's name. Home rows draw one short line under a
        poster, about ten characters before it is cut, so the label
        leads with the count at its shortest: "2× TITLE" for a film,
        "2× S01E02 SHOW" for an episode. "sub" spells it out ("2 copies")
        for a layout with a second line, and "title" is the name alone,
        for the pop-up's heading.</remarks>
        """
        id_key = "movieid" if kind == "movies" else "episodeid"
        copies = [{"dbid": int(r.get(id_key) or 0), "file": str(r.get("file") or "")}
                  for r in group if r.get(id_key)]
        if len(copies) < 2:
            return None
        first = group[0]
        sub = _L(32272) % len(copies)
        if kind == "movies":
            resp = _jsonrpc("VideoLibrary.GetMovieDetails",
                            {"movieid": copies[0]["dbid"], "properties": ["art"]})
            art = (((resp or {}).get("result") or {}).get("moviedetails") or {}).get("art") or {}
            title = str(first.get("title") or "")
            label = "%d× %s" % (len(copies), title)
            thumb = art.get("poster") or art.get("thumb") or ""
            dbtype = "movie"
        else:
            resp = _jsonrpc("VideoLibrary.GetEpisodeDetails",
                            {"episodeid": copies[0]["dbid"], "properties": ["showtitle", "art"]})
            details = ((resp or {}).get("result") or {}).get("episodedetails") or {}
            art = details.get("art") or {}
            tag = "S%02dE%02d" % (int(first.get("season") or 0), int(first.get("episode") or 0))
            title = ("%s %s" % (details.get("showtitle") or "", tag)).strip()
            label = "%d× %s %s" % (len(copies), tag, details.get("showtitle") or "")
            sub = "%s · %s" % (tag, sub)
            thumb = art.get("season.poster") or art.get("tvshow.poster") or art.get("thumb") or ""
            dbtype = "episode"
        return {"kind": "video", "dbtype": dbtype, "dbid": copies[0]["dbid"],
                "label": label, "title": title, "sub": sub, "thumb": thumb, "copies": copies}

    def _dup_copy_facts(self, dbtype, copy):
        """
        <summary>DUP-ROW-2: one copy's picture size, codec and file size, for its pop-up line.</summary>
        <param name="dbtype">"movie" or "episode".</param>
        <param name="copy">One entry of a record's "copies": dbid and file.</param>
        <returns>Text from dup_facts; "" when nothing is known.</returns>
        <remarks>One library call and one look at the file per copy, made
        when the pop-up opens, off the loop. Add-on and stacked paths are
        not looked at, and a file that cannot be read just has no size.</remarks>
        """
        method, id_key, result_key = HERO_DETAILS[dbtype]
        resp = _jsonrpc(method, {id_key: copy["dbid"], "properties": ["streamdetails"]})
        details = ((resp or {}).get("result") or {}).get(result_key) or {}
        streams = (details.get("streamdetails") or {}).get("video") or []
        megabytes = 0
        path = copy["file"]
        if path and not path.startswith(("plugin://", "stack://")):
            try:
                megabytes = xbmcvfs.Stat(path).st_size() / 1048576.0
            except Exception:  # noqa: BLE001
                megabytes = 0
        return dup_facts(streams[0] if streams else None, megabytes)

    def _dups_pick(self, it):
        """
        <summary>The Copies pop-up: list one duplicated title's copies by path and play the one chosen.</summary>
        <param name="it">A record from _dup_record.</param>
        <remarks>Run through _spawn_dialog, off the loop. Paths are shown
        picture size, codec, running time and file size first, then its
        name, with any user name and password taken out (dup_line). Back plays nothing.</remarks>
        """
        copies = list(it["copies"])
        lines = [dup_line(c["file"], self._dup_copy_facts(it["dbtype"], c)) or _L(31463) for c in copies]
        choice = xbmcgui.Dialog().select(_L(32273) % it["title"], lines)
        if not 0 <= choice < len(copies):
            return
        key = self.LIST_DBID_KEYS.get(it["dbtype"])
        _jsonrpc("Player.Open", {"item": {key: copies[choice]["dbid"]}, "options": {"resume": True}})

    # ---- HOME-HERO, item 20 phase H (14/11/2026) ----------------------------
    # <summary>
    # Title under the cursor on Home: the focused row item's fanart behind
    # the menu and its logo. Home reads library rows' art straight from the
    # list item (HeroFanart and HeroLogo in Includes.xml); only rows fed by
    # a named list need this service, because their static slots carry no
    # art. With the switch off nothing here does anything but read it.
    # </summary>

    HERO_CACHE_MAX = 200          # list records whose art is kept

    def update_hero(self):
        """
        <summary>Fast ticker: when Skin.HasSetting(home_hero) flips, make the list rows publish again.</summary>
        <remarks>
        Setting the list rows' last read times to 0 makes update_watchlist and
        update_widgets read their lists on their next pass, which writes the
        art in or, with the switch off, clears it. Rows fed by the library
        are untouched. The kept art goes when the switch goes off.
        </remarks>
        """
        on = xbmc.getCondVisibility("Skin.HasSetting(home_hero)")
        if on == self._hero_shown:
            return
        self._hero_shown = on
        self._watch_last = 0.0
        self._widget_last = 0.0
        if not on:
            self._hero_art.clear()

    def _record_hero(self, it):
        """
        <summary>The fanart and logo for one list record, looked up once and kept.</summary>
        <param name="it">A clean list record.</param>
        <returns>(fanart, logo); ("", "") with the switch off or for a record the library cannot place.</returns>
        <remarks>
        One library call per record the first time, on the ticker, at most
        twelve per row. A call that gets no answer is not kept, so it is
        tried again on the next read; an error answer (the library has no
        such entry) is kept as empty. Kept art is not refreshed after a
        rescan until the switch goes off or the store, emptied when it
        passes HERO_CACHE_MAX, starts again.
        </remarks>
        """
        if not self._hero_shown:
            return "", ""
        call = HERO_DETAILS.get(it.get("dbtype"))
        if call is None or not it.get("dbid"):
            return "", ""
        key = (it["dbtype"], it["dbid"])
        if key in self._hero_art:
            return self._hero_art[key]
        method, id_key, result_key = call
        resp = _jsonrpc(method, {id_key: it["dbid"], "properties": ["art"]})
        result = (resp or {}).get("result")
        if not isinstance(result, dict):
            if (resp or {}).get("error"):
                # HOME-HERO-FIX: the library answered and has no such entry,
                # so it is kept as empty rather than asked about every read.
                result = {}
            else:
                return "", ""
        art = hero_art((result.get(result_key) or {}).get("art"))
        if len(self._hero_art) >= self.HERO_CACHE_MAX:
            self._hero_art.clear()
        self._hero_art[key] = art
        return art

    def _play_list_record(self, it):
        """
        <summary>Play one list record from a Home row, or open a show or season.</summary>
        <param name="it">A list record from _lists_load.</param>
        <remarks>The Watchlist's play, see _watch_command_worker.</remarks>
        """
        if it["dbtype"] in self.LIST_GROUP_TYPES:
            showid, season = self._list_group_where(it)
            if not showid:
                self._lists_notify(_L(31905), error=True)
                return
            path = "videodb://tvshows/titles/%d/" % showid
            if season is not None:
                path += "%d/" % season
            xbmc.executebuiltin("ActivateWindow(Videos,%s,return)" % path)
            return
        _jsonrpc("Player.Open", {"item": self._list_item_spec(it), "options": {"resume": True}})

    def _widget_command_worker(self, cmd):
        """
        <summary>
        Daemon thread body: "pick:ROW" asks what a Home row shows; "play:ROW:N"
        plays slot N of a list row.
        </summary>
        <param name="cmd">The widget_command value.</param>
        <remarks>
        The pick offers Off, the fixed library sources, each named list and
        then Duplicate Films and Duplicate Episodes (DUP-ROW). Off resets the row's strings, which is what takes the row off
        Home and, with every row off, puts the main menu back where it was.
        Any failure is logged, never raised.
        </remarks>
        """
        try:
            parts = cmd.split(":")
            row = self._safe_int(parts[1] if len(parts) > 1 else "", 0)
            if row not in self.WIDGET_ROWS:
                _dlog("widget command ignored: %r" % cmd)
                return
            if parts[0] == "pick":
                names = [lst["name"] for lst in self._lists_load()]
                values = [""] + [v for v, _sid in self.WIDGET_SOURCES] + ["list"] * len(names)
                labels = ([_L(31893)] + [_L(sid) for _v, sid in self.WIDGET_SOURCES]
                          + [_L(31917) % name for name in names])
                # DUP-ROW: the two duplicates rows come last, after the
                # lists, so every earlier line keeps its place.
                dups_at = len(values)
                values += ["list"] * len(self.DUP_KINDS)
                labels += [_L(sid) for _k, sid in self.DUP_KINDS]
                current = xbmc.getInfoLabel("Skin.String(widget%d)" % row)
                current_list = xbmc.getInfoLabel("Skin.String(widget%d_list)" % row)
                current_dups = "" if current_list else xbmc.getInfoLabel("Skin.String(widget%d_dups)" % row)
                pre = 0
                for i, value in enumerate(values):
                    if value != current:
                        continue
                    if i >= dups_at:
                        if self.DUP_KINDS[i - dups_at][0] == current_dups:
                            pre = i
                    elif value != "list" or (not current_dups and names[i - len(self.WIDGET_SOURCES) - 1].replace('"', "") == current_list):
                        pre = i
                choice = xbmcgui.Dialog().select(_L(31920) % row, labels, preselect=pre)
                if choice < 0:
                    return
                value = values[choice]
                if not value:
                    xbmc.executebuiltin("Skin.Reset(widget%d)" % row)
                    xbmc.executebuiltin("Skin.Reset(widget%d_list)" % row)
                    xbmc.executebuiltin("Skin.Reset(widget%d_dups)" % row)
                    return
                if choice >= dups_at:
                    xbmc.executebuiltin("Skin.Reset(widget%d_list)" % row)
                    xbmc.executebuiltin("Skin.SetString(widget%d_dups,%s)" % (row, self.DUP_KINDS[choice - dups_at][0]))
                elif value == "list":
                    name = names[choice - len(self.WIDGET_SOURCES) - 1]
                    _set_skin_string("widget%d_list" % row, name)
                    xbmc.executebuiltin("Skin.Reset(widget%d_dups)" % row)
                else:
                    xbmc.executebuiltin("Skin.Reset(widget%d_list)" % row)
                    xbmc.executebuiltin("Skin.Reset(widget%d_dups)" % row)
                xbmc.executebuiltin("Skin.SetString(widget%d,%s)" % (row, value))
                return
            if parts[0] == "play" and len(parts) == 3:
                slot = self._safe_int(parts[2], 0) - 1
                items = list(self._widget_items[row])
                if not 0 <= slot < len(items):
                    _dlog("widgets: row %d slot %r is empty, ignored" % (row, parts[2]))
                    return
                if items[slot].get("copies"):
                    # DUP-ROW: a duplicated title asks which copy to play.
                    record = items[slot]
                    self._spawn_dialog(lambda: self._dups_pick(record))
                    return
                self._play_list_record(items[slot])
                return
            _dlog("widget command ignored: %r" % cmd)
        except Exception:  # noqa: BLE001
            _dlog("widgets: %s failed:\n%s" % (cmd, traceback.format_exc()), xbmc.LOGERROR)

    # ---- Dedication photo, shown on the hidden About page (window 1152) ------

    DEDICATION_FILE = "special://profile/addon_data/skin.functional/colophon/dedication.jpg"

    def write_dedication(self):
        """
        <summary>
        Write the Colophon screen's dedication photo out of the skin's code
        into the skin's data folder, and tell the screen where it is.
        </summary>
        <returns>True when the photo is in place.</returns>
        <remarks>
        The photo ships as base64 text in colophon_art.py rather than as an
        image file (COLOPHON, 21/10/2026). Run once at start up. The file is
        rewritten only when its SHA-256 differs from the one the module
        carries, so a normal start reads it and writes nothing. It is written
        beside itself and renamed into place, so the screen never shows half
        a picture. Window(home).Property(colophon_photo) holds its path once
        it is there; the screen shows the photo only while that is set. Any
        failure is logged and leaves the screen with the words alone.
        </remarks>
        """
        import base64
        import hashlib
        home = _home_window()
        try:
            import colophon_art
            path = xbmcvfs.translatePath(self.DEDICATION_FILE)
            current = None
            if os.path.isfile(path):
                with open(path, "rb") as handle:
                    current = hashlib.sha256(handle.read()).hexdigest()
            if current != colophon_art.DEDICATION_SHA256:
                data = base64.b64decode(colophon_art.DEDICATION_JPEG)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path + ".part", "wb") as handle:
                    handle.write(data)
                os.replace(path + ".part", path)
                _dlog("colophon: dedication photo written")
            home.setProperty("colophon_photo", self.DEDICATION_FILE)
            return True
        except Exception as err:  # noqa: BLE001
            _dlog("colophon: could not write the dedication photo: %s" % err,
                  xbmc.LOGWARNING)
            home.clearProperty("colophon_photo")
            return False

    # ---- Coming up (Engage's next slots, the list on the left of Home) ----

    def update_coming_up_lines(self):
        """
        <summary>
        Publish the Coming up list as lines: one two line row for a day with
        one slot, a day heading and a line per slot for a day with several.
        </summary>
        <remarks>
        Slow tick. Reads Engage.Next.1 to 50 (Label and When) from Home, stops
        at the first empty label, lays them out with coming_up_lines and
        publishes Window(home).Property(ComingUp.L.Kind), .Label, .When and
        .Sep for L 1 to 22, which Home.xml's ComingUpLine include draws.
        Written only on a change, and an empty value is cleared rather than
        set. This replaced update_coming_up_days and its ComingUp.N.Sep
        (COMING-UP-SEP, 12/10/2026) on 20/10/2026; the heavier rule where
        the day changes is the "day" sep here. COMING-UP-MORE, 21/10/2026:
        reads 22 slots, up from 11, because days that share a heading take
        fewer than two lines a slot and the 22 lines had room to spare;
        coming_up_lines still cuts whatever does not fit.
        COMING-UP-ESTIMATE, 22/10/2026: with Skin.HasSetting(coming_up_estimate)
        on, the times are first replaced by estimate_coming_up's, using each
        slot's Engage.Next.N.Due and .Runtime and the end of whatever is
        playing; with it off, or with an Engage that publishes neither, the
        list is exactly as Engage sent it. COMING-UP-ENDS, 22/10/2026: with
        Skin.HasSetting(coming_up_ends) on, whichever the estimate is, an
        "Ends At" line follows each run's last slot where coming_up_run_ends
        finds one, its time as HH:MM. COMING-UP-SCROLL, 22/10/2026: reads up to
        50 slots, and shows the 22 lines from coming_up_offset on
        (coming_up_window); ComingUp.Scrolled is "1" while that is not the top.
        The offset only moves while Skin.HasSetting(coming_up_scroll) is on.
        COMING-UP-COUNTDOWN, 12/11/2026: ComingUp.NextLine is the line holding
        the slot that plays next (coming_up_next_line), where Home.xml draws
        Engage's countdown.
        </remarks>
        """
        home = _home_window()
        slots = []
        for n in range(1, COMING_UP_SLOTS + 1):
            label = home.getProperty("Engage.Next.{0}.Label".format(n)).strip()
            if not label:
                break
            slots.append((label, home.getProperty("Engage.Next.{0}.When".format(n)),
                          home.getProperty("Engage.Next.{0}.Due".format(n)),
                          home.getProperty("Engage.Next.{0}.Runtime".format(n)),
                          home.getProperty("Engage.Next.{0}.EndsAt".format(n))))
        estimate = xbmc.getCondVisibility("Skin.HasSetting(coming_up_estimate)")
        ends = {}
        if estimate or xbmc.getCondVisibility("Skin.HasSetting(coming_up_ends)"):
            now = datetime.datetime.now()
            playing_ends = self.coming_up_playing_ends(now)
            if xbmc.getCondVisibility("Skin.HasSetting(coming_up_ends)"):
                ends = coming_up_run_ends(slots, now, playing_ends)
        if estimate:
            shown = estimate_coming_up([row[:4] for row in slots], now, playing_ends)
        else:
            shown = [(row[0], row[1]) for row in slots]
        entries = []
        for index, entry in enumerate(shown):
            entries.append(entry)
            if index in ends:
                entries.append(("Ends At", "{:02d}:{:02d}".format(ends[index].hour,
                                                                  ends[index].minute), "ends"))
        if not xbmc.getCondVisibility("Skin.HasSetting(coming_up_scroll)"):
            self.coming_up_offset = 0
        every = coming_up_lines(entries, every=True)
        self.coming_up_every = every
        self.coming_up_total = len(every)
        window, self.coming_up_offset = coming_up_window(every, self.coming_up_offset)
        next_line = coming_up_next_line(every, self.coming_up_offset)
        if home.getProperty("ComingUp.NextLine") != next_line:
            if next_line:
                home.setProperty("ComingUp.NextLine", next_line)
            else:
                home.clearProperty("ComingUp.NextLine")
        scrolled = "1" if self.coming_up_offset else ""
        if home.getProperty("ComingUp.Scrolled") != scrolled:
            if scrolled:
                home.setProperty("ComingUp.Scrolled", scrolled)
            else:
                home.clearProperty("ComingUp.Scrolled")
        # DECLUTTER-COUNT, 18/11/2026: ComingUp.L.Rank, the slot each line belongs to.
        for line, rank in zip(window, coming_up_ranks(window)):
            line["rank"] = rank
        for number, line in enumerate(window, 1):
            for field in ("kind", "label", "when", "sep", "rank"):
                key = "ComingUp.{0}.{1}".format(number, field.capitalize())
                value = line[field]
                if home.getProperty(key) != value:
                    if value:
                        home.setProperty(key, value)
                    else:
                        home.clearProperty(key)

    def coming_up_playing_ends(self, now):
        """
        <summary>
        When whatever is playing now will end, for the Coming up estimate.
        </summary>
        <param name="now">The current time as a datetime.datetime.</param>
        <returns>A datetime.datetime, or None when nothing is playing or the end
        cannot be known (a live stream or anything else with no total time).</returns>
        <remarks>
        COMING-UP-ESTIMATE. Anything playing counts, not only what Engage started,
        because Engage queues a slot behind any playback. A paused item keeps
        moving its end later, one tick at a time.
        </remarks>
        """
        try:
            player = xbmc.Player()
            if not player.isPlaying():
                return None
            total = player.getTotalTime()
            if total <= 0:
                return None
            left = max(0.0, total - player.getTime())
        except Exception:  # noqa: BLE001 - playback can stop between the calls
            return None
        return now + datetime.timedelta(seconds=left)

    def coming_up_scroll_tick(self):
        """
        <summary>
        Scroll the Coming up list when focus reaches a catch below or above it, and
        put it back to the top once focus leaves it.
        </summary>
        <remarks>
        COMING-UP-SCROLL, 22/10/2026. Fast tick. Home.xml sends Down from the list's
        last line to the catch 9395 and Up from its first line, while scrolled, to
        9396; both are invisible one pixel buttons. On 9395 the list moves down to
        the next day and focus goes to the last line it now shows that has
        something to choose, or on to the menu row when nothing is left below. On
        9396 it moves up to the day before and focus goes to the first such line,
        or on to the menu row at the top. A move goes to the next or previous stop from
        coming_up_stops, which is a whole day unless the day is too long to fit. Focus anywhere but the list and its catches puts the
        list back to the top. How many lines the layout leaves room for is read
        from the markers 9471 to 9492, so every cut rule in Home.xml still holds.
        With the setting off the catches are hidden and this does nothing.
        </remarks>
        """
        if not xbmc.getCondVisibility("Skin.HasSetting(coming_up_scroll)"):
            return
        on_home = xbmc.getCondVisibility("Window.IsActive(home)")
        try:
            focus = int(xbmc.getInfoLabel("System.CurrentControlId") or 0) if on_home else 0
        except ValueError:
            focus = 0
        lines = range(1, COMING_UP_LINES + 1)
        ours = {COMING_UP_CATCH_DOWN, COMING_UP_CATCH_UP}
        ours.update(COMING_UP_TALL + n for n in lines)
        ours.update(COMING_UP_SHORT + n for n in lines)
        if focus not in ours:
            if self.coming_up_offset:
                self.coming_up_offset = 0
                self.update_coming_up_lines()
            return
        if focus not in (COMING_UP_CATCH_DOWN, COMING_UP_CATCH_UP):
            return
        room = sum(1 for n in lines
                   if xbmc.getCondVisibility("Control.IsVisible({0})".format(COMING_UP_MARKER + n)))
        stops = coming_up_stops(self.coming_up_every, room) if room else [0]
        if focus == COMING_UP_CATCH_DOWN:
            later = [stop for stop in stops if stop > self.coming_up_offset]
            if room and later and self.coming_up_offset + room < self.coming_up_total:
                self.coming_up_offset = later[0]
                self.update_coming_up_lines()
                self.coming_up_focus_line(range(room, 0, -1))
            else:
                xbmc.executebuiltin("SetFocus({0})".format(COMING_UP_MENU))
        else:
            earlier = [stop for stop in stops if stop < self.coming_up_offset]
            if self.coming_up_offset:
                self.coming_up_offset = earlier[-1] if earlier else 0
                self.update_coming_up_lines()
                self.coming_up_focus_line(range(1, room + 1))
            else:
                xbmc.executebuiltin("SetFocus({0})".format(COMING_UP_MENU))

    def coming_up_focus_line(self, order):
        """
        <summary>
        Put focus on the first line, in the order given, that has something to choose.
        </summary>
        <param name="order">Line numbers to try, first choice first.</param>
        <remarks>
        COMING-UP-SCROLL. An item line takes its tall button and a slot line its
        short one; headings, Ends At lines and padding have none. Falls back to the
        menu row when no line has one.
        </remarks>
        """
        home = _home_window()
        for number in order:
            kind = home.getProperty("ComingUp.{0}.Kind".format(number))
            if kind == "item":
                xbmc.executebuiltin("SetFocus({0})".format(COMING_UP_TALL + number))
                return
            if kind == "slot":
                xbmc.executebuiltin("SetFocus({0})".format(COMING_UP_SHORT + number))
                return
        xbmc.executebuiltin("SetFocus({0})".format(COMING_UP_MENU))

    # ---- Next Up (the next unwatched episode per show in progress) --------

    def update_next_up(self):
        """
        <summary>
        Keep the Next Up row of the Continue Watching pop-up current: the
        next unwatched episode of each show the viewer is part way through,
        as a playlist the row reads (_nextup_publish).
        </summary>
        <remarks>
        Fast ticker, cheap when nothing is due. A lookup runs on a daemon
        thread every NEXTUP_REFRESH_SECS, and sooner after a library event or a stopped
        playback because onNotification zeroes the timer: finishing an
        episode is exactly what moves a show along. Hidden by hide_continue
        or hide_nextup, in which case the slots are cleared once and nothing
        is queried until the row is shown again. Kodi has no library node for
        "next unwatched per show", so the helper finds the episodes and writes
        a playlist of exactly those; a click and the press and hold menu then
        work as on the other two rows. NextUp.Count follows the convention _publish_cast documents:
        cleared means not looked up, "0" means looked up and empty.
        </remarks>
        """
        hidden = (xbmc.getCondVisibility("Skin.HasSetting(hide_continue)")
                  or xbmc.getCondVisibility("Skin.HasSetting(hide_nextup)"))
        if hidden:
            if self._nextup_items or _home_window().getProperty("NextUp.Count"):
                self._nextup_publish([], looked_up=False)
            self._nextup_last = 0.0
            return
        switch = xbmc.getCondVisibility("Skin.HasSetting(continue_hide)")
        if switch != self._hidden_switch:
            # HIDE-CONTINUE: a show hidden from Next Up comes back the moment
            # the switch goes off, and goes again when it comes back on.
            self._hidden_switch = switch
            self._nextup_last = 0.0
        if time.time() - self._nextup_last < self.NEXTUP_REFRESH_SECS:
            return
        if self._nextup_thread is not None and self._nextup_thread.is_alive():
            return
        self._nextup_last = time.time()
        self._nextup_thread = threading.Thread(
            target=self._nextup_worker, name="functional-nextup", daemon=True)
        self._nextup_thread.start()

    def _nextup_worker(self):
        """
        <summary>
        Daemon thread body: find the next unwatched episode of each show in
        progress and publish the slots.
        </summary>
        <remarks>
        One query for the shows (Kodi's own "inprogress" filter: some
        episodes watched, some not, newest played first) and one per show for
        its first unwatched episode, so at most NEXTUP_MAX * 2 + 1 calls. A
        show whose first unwatched episode carries a resume point is skipped:
        that episode already sits in the Continue episodes row, and "next up"
        for it would be the very same episode. Specials never count as next.
        A failed lookup is logged and retried half a minute later rather than
        on the next tick, so a sleeping database is not hammered.
        </remarks>
        """
        try:
            resp = _jsonrpc("VideoLibrary.GetTVShows", {
                "filter": {"field": "inprogress", "operator": "true", "value": ""},
                "sort": {"method": "lastplayed", "order": "descending"},
                "limits": {"start": 0, "end": self.NEXTUP_MAX * 2},
                "properties": ["title", "art", "uniqueid", "year"]})
            shows = _result_rows(resp, "tvshows")
            hidden = {}
            if xbmc.getCondVisibility("Skin.HasSetting(continue_hide)"):
                with self._hidden_lock:
                    self._hidden_load()
                    hidden = self._hidden
            items = []
            for show in shows:
                if len(items) >= self.NEXTUP_MAX:
                    break
                if hidden and hidden_show(hidden, show_keys(
                        show.get("uniqueid"), show.get("title"), show.get("year"))):
                    continue
                episode = self._nextup_episode(show.get("tvshowid"))
                if episode is None:
                    continue
                items.append({
                    "dbid": self._safe_int(episode.get("episodeid"), 0),
                    "file": episode.get("file") or "",
                })
            self._nextup_publish(items)
            _dlog("next up: {0} row(s) from {1} show(s) in progress".format(
                len(items), len(shows)))
        except LookupError as exc:
            # The library did not answer: leave the row as it is and look
            # again in half a minute. Before _result_rows a failed query read
            # as "no shows in progress" and emptied the row for five minutes.
            _dlog("next up: {0}, keeping the current row".format(exc),
                  xbmc.LOGWARNING)
            self._nextup_last = time.time() - self.NEXTUP_REFRESH_SECS + 30
        except Exception:  # noqa: BLE001
            _dlog("next up lookup failed:\n" + traceback.format_exc(), xbmc.LOGERROR)
            self._nextup_last = time.time() - self.NEXTUP_REFRESH_SECS + 30

    def _nextup_episode(self, tvshowid):
        """
        <summary>
        The first unwatched regular episode of one show, or None.
        </summary>
        <param name="tvshowid">Library id of the show.</param>
        <returns>The episode record, or None when the show has no unwatched
        regular episode or its first one is already part way through.</returns>
        <exception cref="LookupError">The library did not answer, see _result_rows.</exception>
        """
        if not tvshowid:
            return None
        resp = _jsonrpc("VideoLibrary.GetEpisodes", {
            "tvshowid": tvshowid,
            "filter": {"and": [
                {"field": "playcount", "operator": "is", "value": "0"},
                {"field": "season", "operator": "greaterthan", "value": "0"}]},
            "sort": {"method": "episode", "order": "ascending"},
            "limits": {"start": 0, "end": 1},
            "properties": ["title", "season", "episode", "showtitle", "resume", "file"]})
        episodes = _result_rows(resp, "episodes")
        if not episodes:
            return None
        try:
            position = float((episodes[0].get("resume") or {}).get("position") or 0)
        except (TypeError, ValueError):
            position = 0.0
        return None if position > 0 else episodes[0]

    def _nextup_publish(self, items, looked_up=True):
        """
        <summary>
        Point Home's Next Up row at exactly these episodes, and set NextUp.Count.
        </summary>
        <param name="items">Records from _nextup_worker, {dbid, file}, in the order found.</param>
        <param name="looked_up">False clears NextUp.Count (row hidden, nothing known) instead of writing "0".</param>
        <remarks>
        NEXTUP-LIBRARY (13/11/2026): the row used to be twelve static slots,
        which Kodi gives no press and hold menu. A library path naming the
        episodes by file makes them library items like the Continue rows.
        The same episodes give the same path, so the row only reloads when
        they change. An episode with no file cannot be named and is left out.
        </remarks>
        """
        win = _home_window()
        items = [it for it in items if it.get("file")]
        url = nextup_url([it["file"] for it in items])
        with self._nextup_lock:
            self._nextup_items = list(items)
            if not url:
                win.clearProperty("nextup_path")
            elif win.getProperty("nextup_path") != url:
                win.setProperty("nextup_path", url)
            if looked_up:
                win.setProperty("NextUp.Count", str(len(items)))
            else:
                win.clearProperty("NextUp.Count")

    # ---- Lists (named media lists, ported into the queue) -----------------
    # <summary>
    # A list is a named, ordered set of playable items (movies, episodes,
    # songs, plugin streams) kept by the skin in lists.json. Items arrive
    # from the press-and-hold actions menu (DialogContextMenu's two static
    # buttons), from the Lists screen (custom window 1151) or from the queue
    # windows ("Save as List"). "Porting" copies a list into Kodi's video
    # and/or music queue, in order or shuffled, and starts it playing.
    # </summary>
    # <remarks>
    # Everything runs through Skin.String(list_command), the same channel
    # style as bg_command. Item identity captured by the skin at click time
    # sits in Home window properties (list_item_*), because the underlying
    # container can move on before the service's next tick. The Lists
    # screen binds static lists to Lists.N.* / LI.N.* Home properties and
    # the service follows the focused list to fill the right column.
    # </remarks>
    LISTS_FILE = "special://profile/addon_data/skin.functional/lists.json"
    # Appended to the lists file's path for the copy of it as it stood before
    # the most recent save, see _lists_save and _lists_load.
    LISTS_PREVIOUS_SUFFIX = ".previous"
    LISTS_MAX = 60           # rows on the Lists screen's left column
    LIST_ITEMS_MAX = 200     # rows on its right column (and per-list cap)
    # Minutes offered by "Port by Time" for a list that has never been
    # filled before. Per-list once chosen, stored as "fill" in lists.json.
    LIST_FILL_DEFAULT = 180
    LISTS_WINDOW_ID = 1151
    LIST_PLAYLIST_IDS = {"music": 0, "video": 1}
    # ListItem.DBTYPE -> the JSON-RPC Playlist.Item key that plays it by id
    LIST_DBID_KEYS = {"movie": "movieid", "episode": "episodeid",
                      "musicvideo": "musicvideoid", "song": "songid"}
    LIST_MUSIC_TYPES = ("song",)
    # LISTS-GROUPS: a whole show or season kept as one row. It is stored by
    # library id alone (a videodb:// path names nothing on another box) and
    # stands for its episodes, which are fetched afresh whenever the list is
    # ported, so episodes added to the library later are included.
    LIST_GROUP_TYPES = ("tvshow", "season")
    LIST_ITEM_PROPS = ("label", "file", "dbtype", "dbid", "thumb", "duration",
                       "show", "season", "episode", "artist", "year", "kind",
                       "count")

    def _lists_path(self):
        """<summary>Absolute path of lists.json, creating its folder.</summary>
        <returns>Filesystem path as a string.</returns>"""
        folder = xbmcvfs.translatePath(
            "special://profile/addon_data/skin.functional/")
        if not xbmcvfs.exists(folder):
            xbmcvfs.mkdirs(folder)
        return xbmcvfs.translatePath(self.LISTS_FILE)

    def _lists_load(self, force=False):
        """<summary>Read lists.json into self._lists once (or again on
        request) and mirror its remembered last list into
        Skin.String(lists_last).</summary>
        <param name="force">Re-read even if already loaded.</param>
        <returns>The in-memory list of list dicts (never None).</returns>
        <remarks>A missing file is an empty set of lists, never an error:
        the feature must degrade to "no lists yet". An unreadable or empty
        file is set aside first so that the next save cannot write over it,
        see _lists_set_aside, and the session then starts from the previous
        copy kept beside it (LISTS_PREVIOUS_SUFFIX) when that one reads, or
        from an empty set when it does not.
        </remarks>"""
        with self._lists_lock:
            if self._lists is not None and not force:
                return self._lists
            lists, last, sort = [], "", ""
            broken = False
            path = self._lists_path()
            # Plain open(), not xbmcvfs.File: the profile folder is always a
            # local path, and xbmcvfs.File().read() answers a failed open
            # with an empty string instead of raising. That empty string then
            # parsed as "no lists", nothing was set aside, and the next save
            # wrote the emptiness over the real file. A file that exists but
            # is empty (a power cut mid write on some filesystems) is treated
            # the same way: unreadable, never "no lists".
            if os.path.exists(path):
                try:
                    with open(path, "r", encoding="utf-8") as fh:
                        lists, last, sort = self._lists_parse(fh.read())
                except Exception:  # noqa: BLE001
                    _dlog("lists.json unreadable:\n" + traceback.format_exc(),
                          xbmc.LOGWARNING)
                    lists, last, sort = [], "", ""
                    broken = True
            previous = path + self.LISTS_PREVIOUS_SUFFIX
            if broken or (not os.path.exists(path) and os.path.exists(previous)):
                # The copy _lists_save keeps of the file as it was before the
                # last write. Losing one edit beats losing every list. The
                # second case is a save interrupted between its two renames:
                # the main file is gone for a moment and only this one exists.
                try:
                    with open(previous, "r", encoding="utf-8") as fh:
                        lists, last, sort = self._lists_parse(fh.read())
                    _dlog("lists: using the previous copy, %d lists" % len(lists),
                          xbmc.LOGWARNING)
                except Exception:  # noqa: BLE001
                    lists, last, sort = [], "", ""
            self._lists = lists
            self._lists_sort_mode = sort
            self._lists_order_locked()
            # LISTS-ID-CHECK: a fresh set of records, none checked yet.
            self._lists_checked = False
            if broken:
                self._lists_set_aside(path)
            else:
                self._lists_frozen = False
            if last and not any(l["name"] == last for l in lists):
                last = ""
            self._lists_last = last
        self._set_or_reset("lists_last", last)
        self._lists_publish()
        _dlog("lists loaded: %d lists" % len(lists))
        return lists

    def _lists_parse(self, text):
        """
        <summary>
        Parse the text of a lists.json into clean list records.
        </summary>
        <param name="text">The file's contents.</param>
        <returns>(lists, last, sort): the list dicts, the remembered last
        list name and the kept order (a LISTS_SORTS mode, "" for none).</returns>
        <exception cref="ValueError">On anything that is not the expected JSON shape; callers decide what an unreadable file means.</exception>
        <remarks>
        Shared by the loader and the importer, so a file exported from
        another box is read exactly as this box's own. "fill" is the Port by
        Time length in minutes, remembered per list; 0 means never set, so
        the dialog opens on LIST_FILL_DEFAULT, and it is clamped because
        _parse_hhmm tops out at 23:59. "autoremove" is the per list Remove
        Watched switch; a file written before it existed reads as off.
        "times" is the per list Show Finish Times switch (LISTS-TIMES),
        read as off when missing in the same way.
        "radarr" marks the one list whose films Remove from Radarr acts on,
        see _radarr_pick_list; it also reads as off when missing, and only
        the first list carrying it keeps it. "seq" is the list's creation
        number on this box, what Sort Lists orders by for newest and oldest
        (LISTS-SORT). A file written before it existed has none; its lists
        are numbered in file order, which was creation order, because
        nothing could reorder lists until Sort Lists arrived. "sort" is the
        order Sort Lists keeps the lists in; an unknown or missing one reads
        as none, which leaves them in file order. A name already used by an
        earlier list, ignoring case, is renamed with a number in brackets
        and logged: the TV's name prompt and the API both refuse such a
        name, but an import used to create one, and dropping the list on
        the way in would lose its items.
        </remarks>
        """
        if not (text or "").strip():
            raise ValueError("lists.json is empty")
        data = json.loads(text)
        if not isinstance(data, dict):
            raise ValueError("lists.json is not an object")
        if not isinstance(data.get("lists"), list):
            # Every file this skin writes has the key, even with no lists in
            # it. Its absence means some other JSON file, or a damaged one;
            # reading that as "no lists" is how an import of the wrong file
            # used to report success.
            raise ValueError("lists.json has no lists array")
        lists = []
        for entry in data.get("lists", []) or []:
            if not isinstance(entry, dict):
                continue
            name = str(entry.get("name", "")).strip()
            if not name:
                continue
            items = [self._list_item_clean(it) for it in entry.get("items", []) or []]
            try:
                fill = int(entry.get("fill") or 0)
            except (TypeError, ValueError):
                fill = 0
            radarr = bool(entry.get("radarr")) and not any(
                l["radarr"] for l in lists)
            try:
                seq = max(int(entry.get("seq") or 0), 0)
            except (TypeError, ValueError):
                seq = 0
            wanted, number = name, 2
            while any(l["name"].lower() == name.lower() for l in lists):
                name = "%s (%d)" % (wanted, number)
                number += 1
            if name != wanted:
                _dlog("lists: %r is already a list's name ignoring case, read as %r"
                      % (wanted, name), xbmc.LOGWARNING)
            lists.append({"name": name,
                          "items": [it for it in items if it],
                          "fill": min(max(fill, 0), 23 * 60 + 59),
                          "autoremove": bool(entry.get("autoremove")),
                          # LISTS-TIMES: the per list Show Finish Times switch.
                          "times": bool(entry.get("times")),
                          "radarr": radarr,
                          "seq": seq})
        # Unnumbered lists (an older file) follow the numbered ones in file
        # order, and a repeated number is renumbered, so every list has its
        # own and the newest and oldest sorts are never left to chance.
        seen = set()
        top = max([l["seq"] for l in lists] or [0])
        for lst in lists:
            if not lst["seq"] or lst["seq"] in seen:
                top += 1
                lst["seq"] = top
            seen.add(lst["seq"])
        sort = str(data.get("sort", "") or "")
        if sort not in self.LISTS_SORT_MODES:
            sort = ""
        return lists, str(data.get("last", "") or ""), sort

    def _lists_export(self, folder=""):
        """
        <summary>
        Copy lists.json to a folder of the user's choosing, so another box
        can import it.
        </summary>
        <param name="folder">Destination folder; empty asks with Kodi's folder browser.</param>
        <remarks>Dialog thread. The file is saved first so the copy carries
        the in-memory state, then copied with xbmcvfs so any share Kodi can
        write to is a valid destination.</remarks>
        """
        if not folder:
            folder = xbmcgui.Dialog().browse(3, _L(31483), "files")
        if not folder:
            return
        if not folder.endswith(("/", "\\")):
            folder += "/"
        self._lists_save()
        if self._lists_frozen:
            # The save was refused because the file on disk is unreadable
            # and could not be moved aside. Copying that file out and
            # announcing an export would hand over the damaged one.
            self._lists_notify(_L(31487), True)
            return
        dest = folder + "lists.json"
        if xbmcvfs.copy(self._lists_path(), dest):
            _dlog("lists exported to %s" % dest)
            self._lists_notify(_L(31485) % folder)
        else:
            _dlog("lists export to %s failed" % dest, xbmc.LOGERROR)
            self._lists_notify(_L(31487), True)

    def _lists_import(self, path=""):
        """
        <summary>
        Merge another box's lists.json into this one: lists are matched by
        name, new lists are added, and items already in a list are skipped.
        </summary>
        <param name="path">The file to read; empty asks with Kodi's file browser.</param>
        <remarks>Dialog thread. Nothing here is ever removed, so importing
        twice is harmless, and the caps LISTS_MAX and LIST_ITEMS_MAX hold.
        Each incoming item's library id is checked against this box first,
        see _list_item_localise: the file may come from a box with its own
        video database, where id 12 is a different film. An incoming list
        whose name is here already under another case ("films" against
        "Films") is skipped, counted in a second toast and logged, since
        the name prompt and the API both refuse a name taken ignoring case
        and this used to be the one way to make such a pair.</remarks>
        """
        if not path:
            path = xbmcgui.Dialog().browse(1, _L(31484), "files", ".json")
        if not path:
            return
        try:
            with xbmcvfs.File(path) as fh:
                # The kept order belongs to this box, not to the file.
                incoming, _last, _sort = self._lists_parse(fh.read())
        except Exception:  # noqa: BLE001
            _dlog("lists import of %s failed:\n%s" % (path, traceback.format_exc()),
                  xbmc.LOGWARNING)
            self._lists_notify(_L(31488), True)
            return
        # Library ids belong to the box that wrote the file. Check each one
        # against this box's library before anything is merged, off the lock
        # because it is one query per item.
        dropped = 0
        for entry in incoming:
            checked = []
            for item in entry["items"]:
                item = self._list_item_localise(item)
                if item is None:
                    dropped += 1
                else:
                    checked.append(item)
            entry["items"] = checked
        new_lists = new_items = clashed = 0
        with self._lists_lock:
            lists = self._lists if self._lists is not None else []
            for entry in incoming:
                target = next((l for l in lists if l["name"] == entry["name"]), None)
                if target is None and any(l["name"].lower() == entry["name"].lower()
                                          for l in lists):
                    clashed += 1
                    _dlog("lists import: %r skipped, a list of that name is here "
                          "under another case" % entry["name"], xbmc.LOGWARNING)
                    continue
                if target is None:
                    if len(lists) >= self.LISTS_MAX:
                        continue
                    # "radarr" is never carried over: which list sends
                    # films to be deleted is chosen on this box, not by a file.
                    # Its number on the other box means nothing here: an
                    # imported list is new to this box, so it sorts newest.
                    target = {"name": entry["name"], "items": [], "fill": entry["fill"],
                              "autoremove": entry["autoremove"],
                              "times": entry["times"], "radarr": False,
                              "seq": self._lists_next_seq(lists)}
                    lists.append(target)
                    new_lists += 1
                for item in entry["items"]:
                    if len(target["items"]) >= self.LIST_ITEMS_MAX:
                        break
                    if any(self._list_item_same(item, it) for it in target["items"]):
                        continue
                    target["items"].append(item)
                    new_items += 1
            self._lists = lists
        self._lists_save()
        _dlog("lists imported from %s: %d new list(s), %d new item(s), "
              "%d item(s) this library does not have, %d list(s) skipped" % (
                  path, new_lists, new_items, dropped, clashed))
        self._lists_notify(_L(31486) % (new_lists, new_items))
        if clashed:
            self._lists_notify(_L(31665) % clashed, True)

    # dbtype -> (JSON-RPC details method, its id parameter, the key the
    # record comes back under), for _list_item_localise.
    LIST_DETAIL_CALLS = {
        "movie": ("VideoLibrary.GetMovieDetails", "movieid", "moviedetails"),
        "episode": ("VideoLibrary.GetEpisodeDetails", "episodeid", "episodedetails"),
        "musicvideo": ("VideoLibrary.GetMusicVideoDetails", "musicvideoid",
                       "musicvideodetails"),
        "song": ("AudioLibrary.GetSongDetails", "songid", "songdetails"),
    }

    def _list_group_localise(self, item):
        """<summary>Find an imported show or season row in this box's
        library by title, since its ids belong to the box that wrote it
        (LISTS-GROUPS).</summary>
        <param name="item">A clean tvshow or season record. Modified in place.</param>
        <returns>The record carrying this box's id, or None when this box
        has no show of that title, or not that season of it.</returns>
        <remarks>A group row has no path to fall back on, so the show title
        stored with it is the match: the id it came with is kept when it
        names a show of the same title here, otherwise the first show of
        that exact title is used.</remarks>"""
        title = item["show"] or (item["label"] if item["dbtype"] == "tvshow" else "")
        if not title:
            return None
        if item["dbtype"] == "tvshow":
            resp = _jsonrpc("VideoLibrary.GetTVShowDetails", {
                "tvshowid": item["dbid"], "properties": ["title"]})
            det = ((resp or {}).get("result") or {}).get("tvshowdetails") or {}
            if det.get("title") == title:
                return item
        else:
            resp = _jsonrpc("VideoLibrary.GetSeasonDetails", {
                "seasonid": item["dbid"], "properties": ["showtitle", "season"]})
            det = ((resp or {}).get("result") or {}).get("seasondetails") or {}
            if (det.get("showtitle") == title
                    and str(det.get("season")) == item["season"]):
                return item
        resp = _jsonrpc("VideoLibrary.GetTVShows", {
            "properties": ["title"],
            "filter": {"field": "title", "operator": "is", "value": title}})
        shows = ((resp or {}).get("result") or {}).get("tvshows") or []
        showid = next((int(sh["tvshowid"]) for sh in shows
                       if sh.get("title") == title), 0)
        if not showid:
            return None
        if item["dbtype"] == "tvshow":
            item["dbid"] = showid
            return item
        resp = _jsonrpc("VideoLibrary.GetSeasons", {
            "tvshowid": showid, "properties": ["season"]})
        seasons = ((resp or {}).get("result") or {}).get("seasons") or []
        match = next((int(se["seasonid"]) for se in seasons
                      if str(se.get("season")) == item["season"]), 0)
        if not match:
            return None
        item["dbid"] = match
        return item

    def _list_item_localise(self, item):
        """
        <summary>
        Make an imported item safe to use on this box: keep its library id
        only when this box's library has the same file under that id.
        </summary>
        <param name="item">A clean record from _lists_parse. Modified in place.</param>
        <returns>
        The record, with its id cleared when it does not belong here, or
        None when it has neither a usable id nor a path and so cannot be
        played or identified at all.
        </returns>
        <remarks>
        A record is played, compared for duplicates and matched by Remove
        Watched through its id whenever it has one. Carried over unchecked
        from another box, id 12 queued whatever film is 12 here under the
        original title and poster, was skipped as "already present" when a
        different film happened to share the number, and could take the
        wrong row off a list. A record whose id does not check out falls
        back to its path, which every captured item carries. One query per
        item with an id, which is why import runs on the dialog thread.
        </remarks>
        """
        if item["dbtype"] in self.LIST_GROUP_TYPES:
            return self._list_group_localise(item)
        call = self.LIST_DETAIL_CALLS.get(item["dbtype"])
        if not item["dbid"] or call is None:
            return item if item["file"] else None
        method, id_key, result_key = call
        resp = _jsonrpc(method, {id_key: item["dbid"], "properties": ["file"]})
        details = ((resp or {}).get("result") or {}).get(result_key) or {}
        here = details.get("file") or ""
        if item["file"]:
            if here == item["file"]:
                return item
        elif here and (details.get("label") or "") == item["label"]:
            # No path was stored, so the title is the only thing to go on.
            return item
        item["dbid"] = 0
        return item if item["file"] else None

    # ---- Lists: library ids checked against the library (LISTS-ID-CHECK) ----
    #
    # <summary>
    # A stored record is played, matched for doubles and by Remove Watched
    # through its library id, and the library hands ids out again: an
    # add-on that drops and re-adds a film (a replaced file, a rebuilt
    # library) leaves the number on another film. The row then kept showing
    # the old title and poster while Kodi started whatever had the number
    # now, and a move or copy of it to a list holding that other film read
    # as "already there". Added 04/11/2026.
    # </summary>
    # <remarks>
    # Every record is checked once per load, on its own thread, and again
    # at the moment it is played, ported, moved or copied, since the
    # library can change while Kodi is up. The import path's check
    # (_list_item_localise) stays as it is: it drops a record that cannot
    # be placed, which is right for a file from another box, whereas a row
    # on this box's own lists is never dropped, only put right or left to
    # play by its path.
    # </remarks>

    # dbtype -> (listing method, its rows key, their id key), for
    # _list_item_find.
    LIST_FIND_CALLS = {
        "movie": ("VideoLibrary.GetMovies", "movies", "movieid"),
        "episode": ("VideoLibrary.GetEpisodes", "episodes", "episodeid"),
        "musicvideo": ("VideoLibrary.GetMusicVideos", "musicvideos",
                       "musicvideoid"),
        "song": ("AudioLibrary.GetSongs", "songs", "songid"),
    }

    def _list_item_find(self, dbtype, file):
        """<summary>The library id this box has for a file
        (LISTS-ID-CHECK).</summary>
        <param name="dbtype">movie, episode, musicvideo or song.</param>
        <param name="file">The stored path, as Kodi lists it.</param>
        <returns>The id, or 0 when the library has no entry for exactly
        that path.</returns>
        <remarks>Kodi keeps a file as its folder, with the trailing
        separator, and its name, and filters on each, so the stored path
        is split at its last slash and both halves are asked for together.
        The reply's own path has to equal the stored one before its id is
        taken, so a near miss never wins. A path with no slash, or a
        stack:// item, which Kodi files under its first part, is not looked
        up and reads as not found.</remarks>"""
        call = self.LIST_FIND_CALLS.get(dbtype)
        cut = (file or "").rfind("/")
        if call is None or cut < 0 or file.startswith("stack://"):
            return 0
        method, rows_key, id_key = call
        resp = _jsonrpc(method, {
            "properties": ["file"],
            "filter": {"and": [
                {"field": "path", "operator": "is", "value": file[:cut + 1]},
                {"field": "filename", "operator": "is", "value": file[cut + 1:]}]}})
        rows = ((resp or {}).get("result") or {}).get(rows_key) or []
        return next((self._safe_int(r.get(id_key), 0) for r in rows
                     if r.get("file") == file), 0)

    def _list_item_verify(self, item):
        """<summary>Check that a record's library id still names the file
        it was captured with, and put it right when it does not
        (LISTS-ID-CHECK).</summary>
        <param name="item">A clean record, the very dict on its list.
        Modified in place.</param>
        <returns>True when the record changed.</returns>
        <remarks>The file the library has under the id is compared with the
        stored path; on a mismatch the id is looked up afresh from the
        path, and when the path is gone from the library too the id is
        cleared, so the row plays by its path as a record with no id
        always has. A record with a path and no id is looked up so that it
        gains one, which lets Remove Watched match it. A record with an id
        and no path can only be checked by title, so it is left alone:
        there is nothing to put it right from. A show or season row goes
        through _list_group_localise, which checks by title. One or two
        queries per record, so callers run this off every lock.</remarks>"""
        before = item["dbid"]
        if item["dbtype"] in self.LIST_GROUP_TYPES:
            self._list_group_localise(item)
            return item["dbid"] != before
        call = self.LIST_DETAIL_CALLS.get(item["dbtype"])
        if call is None or not item["file"]:
            return False
        if before:
            method, id_key, result_key = call
            resp = _jsonrpc(method, {id_key: before, "properties": ["file"]})
            details = ((resp or {}).get("result") or {}).get(result_key) or {}
            if (details.get("file") or "") == item["file"]:
                return False
        found = self._list_item_find(item["dbtype"], item["file"])
        if found == before:
            return False
        item["dbid"] = found
        _dlog("lists: %s had library id %d, now %s" % (
            item["label"], before, found or "none, plays by path"))
        return True

    def _lists_verify(self, items):
        """<summary>Run _list_item_verify over records that sit on the
        lists and save when any changed (LISTS-ID-CHECK).</summary>
        <param name="items">Stored records, the very dicts on the lists.</param>
        <returns>How many records changed.</returns>
        <remarks>The records are shared with the lists, so a fix lands on
        the row itself and the save writes it. A record whose check fails
        (the library not answering) is logged and left as it was. Must not
        be called with _lists_lock held.</remarks>"""
        changed = 0
        for it in items:
            try:
                if self._list_item_verify(it):
                    changed += 1
            except Exception:  # noqa: BLE001
                _dlog("lists: id check of %r failed:\n%s" % (
                    it.get("label"), traceback.format_exc()), xbmc.LOGWARNING)
        if changed:
            self._lists_save()
        return changed

    def _lists_check_all(self):
        """<summary>Check every stored record's library id, see
        _list_item_verify, save what changed and say how many
        (LISTS-ID-CHECK).</summary>
        <remarks>Run on its own thread once per load, from update_lists.
        One query per record, so a large set of lists takes a moment;
        nothing waits for it, and a play or port meanwhile checks its own
        records.</remarks>"""
        with self._lists_lock:
            items = [it for lst in self._lists or [] for it in lst["items"]]
        changed = self._lists_verify(items)
        _dlog("lists: id check done, %d of %d record(s) put right" % (
            changed, len(items)))
        if changed:
            self._lists_notify(_L(31696) % changed)

    def _lists_set_aside(self, path):
        """
        <summary>
        Move an unreadable lists.json out of the way under a timestamped
        name, or freeze saving when even that fails.
        </summary>
        <param name="path">Filesystem path of the unreadable file.</param>
        <remarks>
        An unreadable file used to become an empty set of lists, and the
        next Add To List click then wrote that emptiness over the file:
        one transient read failure plus one click and every list was
        gone. Nothing is deleted here. The file is renamed to
        lists.json.broken-STAMP beside where the fresh one will go, so
        the lists can be recovered by hand, and a toast says so. If the
        rename itself fails the file stays put and _lists_save refuses
        to write until a later load succeeds, the only other way to be
        sure nothing is overwritten. Called with _lists_lock held.
        </remarks>
        """
        aside = "%s.broken-%s" % (path, time.strftime("%Y%m%d-%H%M%S"))
        try:
            os.replace(path, aside)
        except OSError:
            self._lists_frozen = True
            _dlog("lists.json could not be set aside, saving is frozen:\n"
                  + traceback.format_exc(), xbmc.LOGERROR)
            xbmcgui.Dialog().notification(
                _L(31024), _L(31442), xbmcgui.NOTIFICATION_ERROR, 6000)
            return
        self._lists_frozen = False
        _dlog("lists.json set aside as %s" % os.path.basename(aside),
              xbmc.LOGWARNING)
        xbmcgui.Dialog().notification(
            _L(31024), _L(31443), xbmcgui.NOTIFICATION_WARNING, 6000)

    def _lists_save(self):
        """<summary>Write self._lists and the last-used name to lists.json,
        then republish the screen properties.</summary>
        <remarks>Writes go to a temp file first, are flushed to disk and
        are renamed over the real one, so a crash mid-write cannot leave a
        truncated file. A background drawn from the lists (BG-LISTS) is
        told to fetch again. The file being replaced is kept beside it under
        LISTS_PREVIOUS_SUFFIX. Refused while _lists_frozen is set: the file
        on disk could not be read and could not be moved aside, so writing
        would destroy it; each call tries the move again first. The kept
        order (LISTS-SORT) is applied first, even when the save is refused,
        so the screen always shows it. Must not be called with _lists_lock
        held.</remarks>"""
        path = self._lists_path()
        # One writer at a time, from building the text to the rename. The
        # loop (a watched removal) and the dialog thread (any edit) can both
        # be here; with the text built under one lock and written outside
        # it, the older text could land last, and two writers sharing one
        # temp name could have the second rename fail and toast a save
        # error for a save that had worked.
        with self._lists_io_lock:
            with self._lists_lock:
                if self._lists_frozen:
                    # Try again to move the unreadable file aside (or notice
                    # that it has gone). Only then is it safe to write; this
                    # is the "later" the freeze was waiting for, which used
                    # never to come short of restarting Kodi.
                    if os.path.exists(path):
                        self._lists_set_aside(path)
                    else:
                        self._lists_frozen = False
                frozen = self._lists_frozen
                # LISTS-SORT: every change lands here, so this is where the
                # kept order is put back, and the moved selection noted.
                moved = self._lists_order_locked()
                payload = json.dumps({"version": 1, "last": self._lists_last,
                                      "sort": self._lists_sort_mode,
                                      "lists": self._lists or []},
                                     ensure_ascii=False, indent=1)
            if frozen:
                _dlog("lists.json save refused: the file on disk is unreadable "
                      "and could not be set aside", xbmc.LOGERROR)
                return
            tmp = path + ".tmp"
            try:
                with open(tmp, "w", encoding="utf-8") as fh:
                    fh.write(payload)
                    fh.flush()
                    os.fsync(fh.fileno())
                if os.path.exists(path):
                    # Keep the file as it stood before this write. A rename,
                    # so it costs nothing and cannot be half done; _lists_load
                    # falls back to it when the main file will not read.
                    os.replace(path, path + self.LISTS_PREVIOUS_SUFFIX)
                os.replace(tmp, path)
            except OSError:
                _dlog("lists.json write failed:\n" + traceback.format_exc(),
                      xbmc.LOGERROR)
                xbmcgui.Dialog().notification(
                    _L(31024), _L(31333),
                    xbmcgui.NOTIFICATION_ERROR, 4000)
        self._set_or_reset("lists_last", self._lists_last)
        self._lists_publish()
        if moved:
            self._lists_follow(*moved)
        # BG-LISTS: a background drawn from the lists picks up the edit on
        # its next tick instead of BG_LIST_REFRESH later.
        if self._bg_source.startswith("lists:"):
            self._bg_last_fetch = 0.0

    @classmethod
    def _list_item_clean(cls, raw):
        """<summary>Normalise one stored or captured item record.</summary>
        <param name="raw">Dict with any of LIST_ITEM_PROPS.</param>
        <returns>A clean dict, or None when there is nothing playable in it.</returns>"""
        if not isinstance(raw, dict):
            return None
        it = {k: str(raw.get(k, "") or "").strip() for k in cls.LIST_ITEM_PROPS}
        try:
            it["dbid"] = int(it["dbid"] or 0)
        except ValueError:
            it["dbid"] = 0
        if it["dbtype"] in cls.LIST_GROUP_TYPES:
            # LISTS-GROUPS: no id, nothing to stand for ("All seasons" is -1).
            if it["dbid"] <= 0:
                return None
            it["file"] = ""
            it["kind"] = "video"
        elif it["dbtype"] not in cls.LIST_DBID_KEYS:
            it["dbid"] = 0
        try:
            it["duration"] = int(it["duration"] or 0)
        except ValueError:
            it["duration"] = _parse_duration_to_seconds(it["duration"])
        try:
            it["count"] = int(it["count"] or 0)
        except ValueError:
            it["count"] = 0
        if it["dbtype"] in cls.LIST_GROUP_TYPES:
            # Episodes Remove Watched has taken out of this show or season,
            # as "season x episode" keys, which mean the same on any box.
            skip = raw.get("skip") or []
            it["skip"] = sorted({str(k) for k in skip if isinstance(k, str)
                                 and re.match(r"^\d+x\d+$", k)}) \
                if isinstance(skip, list) else []
        if it["dbtype"] in cls.LIST_MUSIC_TYPES:
            it["kind"] = "music"
        elif it["kind"] != "music":
            it["kind"] = "video"
        if not it["file"] and not it["dbid"]:
            return None
        if not it["label"]:
            it["label"] = _basename_no_ext(it["file"]) or _L(31458)
        return it

    @staticmethod
    def _list_item_same(a, b):
        """<summary>True when two records name the same media.</summary>
        <remarks>Library id wins when both carry one; otherwise the path.
        A library item captured from a plugin listing and the same item
        captured from the library compare by id, so they do not double up.</remarks>"""
        if a["dbid"] and b["dbid"]:
            return a["dbtype"] == b["dbtype"] and a["dbid"] == b["dbid"]
        return bool(a["file"]) and a["file"] == b["file"]

    @classmethod
    def _list_item_sub(cls, it):
        """<summary>The dim second line shown under an item on the Lists
        screen, e.g. "Movie (1927) · 2h 33m" or "Show S01E04 · 42m".</summary>"""
        bits = []
        if it["dbtype"] in cls.LIST_GROUP_TYPES:
            # LISTS-GROUPS: "Whole show · 62 episodes · 46h 10m".
            bits.append(_L(31647) if it["dbtype"] == "tvshow" else _L(31648))
            if it["count"]:
                bits.append((_L(31649) if it["count"] == 1
                             else _L(31650)) % it["count"])
        elif it["dbtype"] == "episode" or (it["show"] and it["episode"]):
            tag = ""
            if it["season"] and it["episode"]:
                try:
                    tag = "S%02dE%02d" % (int(it["season"]), int(it["episode"]))
                except ValueError:
                    tag = ""
            bits.append((it["show"] + " " + tag).strip() or _L(31459))
        elif it["kind"] == "music":
            bits.append(it["artist"] or _L(31460))
        elif it["dbtype"] == "musicvideo":
            bits.append(it["artist"] or _L(31461))
        else:
            bits.append(_L(31462) + (" (%s)" % it["year"] if it["year"] else "")
                        if it["dbtype"] == "movie" else _L(31463))
        if it["duration"]:
            bits.append(cls._fmt_secs(it["duration"]))
        return " · ".join(bits)

    @staticmethod
    def _list_item_times(items, start):
        """
        <summary>
        LISTS-TIMES: when each item would start and finish if the list were
        played in order from start, e.g. "15:00 to 17:33".
        </summary>
        <param name="items">The list's item records, in list order.</param>
        <param name="start">Epoch seconds the first item starts at, normally now.</param>
        <returns>One string per item: its times, "Length unknown" for the
        first item with no length, and "" for every item after that one.</returns>
        <remarks>
        Each item counts at its full stored length; a resume point is not
        taken off, so an item part watched shows a later finish than it
        will really have. A whole show or season counts as one block of
        all its episodes. Once an item's length is unknown (a stream, a
        plugin item, a song with no duration) every later time would be a
        guess, so they are left blank rather than shown wrong. A time on a
        later day than start carries the short day name (Kodi's own
        strings 41 to 47, Mon to Sun) so 02:10 tomorrow is not read as
        02:10 today.
        </remarks>
        """
        today = time.localtime(start)[:3]

        def clock(when):
            """<summary>"17:33", or "Sat 02:10" when not on start's day.</summary>"""
            t = time.localtime(when)
            text = time.strftime("%H:%M", t)
            if t[:3] != today:
                text = _L(41 + t.tm_wday) + " " + text
            return text

        out, at, known = [], start, True
        for it in items:
            secs = it.get("duration") or 0
            if not known:
                out.append("")
            elif secs <= 0:
                known = False
                out.append(_L(32180))
            else:
                out.append(_L(32179) % (clock(at), clock(at + secs)))
                at += secs
        return out

    def _lists_publish(self):
        """<summary>Push the list of lists into Lists.N.* Home properties
        for the left column, and refresh the selected list's items.</summary>
        <remarks>Holds _lists_pub_lock throughout: the loop and the dialog
        thread both publish, and interleaved they could leave the right
        column showing rows from two different states, with item:N then
        acting on a row other than the one on screen.</remarks>"""
        with self._lists_pub_lock:
            self._lists_publish_locked()

    def _lists_publish_locked(self):
        """<summary>Body of _lists_publish; the caller holds
        _lists_pub_lock.</summary>"""
        win = _home_window()
        with self._lists_lock:
            lists = list(self._lists or [])
        shown = lists[:self.LISTS_MAX]
        win.setProperty("Lists.Count", str(len(shown)))
        # LISTS-SORT: the kept order, shown on the Sort Lists button.
        sid = self.LISTS_SORT_MODES.get(self._lists_sort_mode, (0, 0))[1]
        win.setProperty("Lists.SortLabel", _L(sid) if sid else "")
        used_before = self._lists_slots_used
        for i in range(max(len(shown), used_before)):
            n = i + 1
            if i < len(shown):
                lst = shown[i]
                total = sum(it["duration"] for it in lst["items"])
                sub = (_L(31334) if len(lst["items"]) == 1
                       else _L(31335)) % len(lst["items"])
                if total:
                    sub += " · " + self._fmt_secs(total)
                if lst.get("autoremove"):
                    sub += " · " + _L(31505)
                if lst.get("radarr"):
                    sub += " · " + _L(31581)
                win.setProperty("Lists.%d.Name" % n, lst["name"])
                win.setProperty("Lists.%d.Sub" % n, sub)
            else:
                win.clearProperty("Lists.%d.Name" % n)
                win.clearProperty("Lists.%d.Sub" % n)
        self._lists_slots_used = len(shown)
        # Every change to the lists ends up here, so this is where the
        # playback tracker learns whether it has anything to watch for.
        self._lists_autoremove_any = any(l.get("autoremove") for l in lists)
        # The Radarr settings page shows the tied list by name, and a rename
        # or a removal lands here like every other change.
        self._radarr_publish(lists)
        # The selection may now point past the end (a delete) or at a
        # different list (an insert), so redo the right column regardless.
        self._lists_sel_pub = None
        self._list_items_publish(self._lists_sel)

    def _list_items_publish(self, idx):
        """<summary>Fill the right column (LI.N.*) with list number idx's
        items and the Lists.Sel.* heading.</summary>
        <param name="idx">1-based index into the lists, 0 or out of range clears.</param>"""
        with self._lists_pub_lock:
            self._list_items_publish_locked(idx)

    def _list_items_publish_locked(self, idx):
        """<summary>Body of _list_items_publish; the caller holds
        _lists_pub_lock.</summary>
        <param name="idx">1-based index into the lists, 0 or out of range clears.</param>
        <remarks>Records the index it was ASKED for as published, even when
        that index names no list. Recording 0 instead made an empty Lists
        screen look permanently out of date to update_lists, which then
        rewrote seven properties on every tick for as long as it was open.</remarks>"""
        win = _home_window()
        with self._lists_lock:
            lists = list(self._lists or [])
        lst = lists[idx - 1] if 0 < idx <= len(lists) else None
        items = list(lst["items"])[:self.LIST_ITEMS_MAX] if lst else []
        win.setProperty("Lists.Sel.Idx", str(idx if lst else 0))
        win.setProperty("Lists.Sel.Name", lst["name"] if lst else "")
        win.setProperty("Lists.Sel.Count", str(len(items)))
        # Pre-formatted so the heading does not have to say "1 items".
        win.setProperty("Lists.Sel.CountLabel",
                        (_L(31334) if len(items) == 1
                         else _L(31335)) % len(items) if lst else "")
        total = sum(it["duration"] for it in items)
        win.setProperty("Lists.Sel.Duration",
                        self._fmt_secs(total) if total else "")
        # Shown on the Port by Time button, so the remembered length for
        # this list is visible before opening the dialog.
        win.setProperty("Lists.Sel.Fill",
                        self._fmt_hhmm(int((lst or {}).get("fill") or
                                           self.LIST_FILL_DEFAULT))
                        if lst else "")
        # On / Off for the Remove Watched button's label.
        win.setProperty("Lists.Sel.AutoRemove",
                        (_L(31503) if lst.get("autoremove") else _L(31504))
                        if lst else "")
        # "1" on the list tied to Radarr: its List Options drop down
        # gains Remove from Radarr.
        win.setProperty("Lists.Sel.Radarr",
                        "1" if lst and lst.get("radarr") else "")
        # LISTS-TIMES: On / Off for the Show Finish Times row, and the times
        # themselves on the end of each item's second line while it is on.
        win.setProperty("Lists.Sel.Times",
                        (_L(31503) if lst.get("times") else _L(31504))
                        if lst else "")
        now = time.time()
        times = (self._list_item_times(items, now)
                 if lst and lst.get("times") else [])
        self._lists_times_minute = (int(now // 60) if times else None)
        used_before = self._list_item_slots_used
        for i in range(max(len(items), used_before)):
            n = i + 1
            if i < len(items):
                it = items[i]
                sub = self._list_item_sub(it)
                if times and times[i]:
                    sub = (sub + " · " if sub else "") + times[i]
                win.setProperty("LI.%d.Label" % n, it["label"])
                win.setProperty("LI.%d.Sub" % n, sub)
                win.setProperty("LI.%d.Thumb" % n, it["thumb"])
                win.setProperty("LI.%d.Kind" % n, it["kind"])
            else:
                for key in ("Label", "Sub", "Thumb", "Kind"):
                    win.clearProperty("LI.%d.%s" % (n, key))
        self._list_item_slots_used = len(items)
        self._lists_sel_pub = idx

    def update_lists(self):
        """<summary>Fast-tick handler for the Lists feature: runs queued
        list_command values on the dialog thread and keeps the Lists
        screen's right column following the focused list.</summary>
        <remarks>Commands: add_last, add_pick (item in list_item_* Home
        properties); new, rename, delete, port, port_shuffle, port_time
        (act on the selected list); autoremove (flip the selected list's
        Remove Watched switch); times (flip its Show Finish Times switch,
        LISTS-TIMES); radarr_remove (send the selected list's
        films to Radarr to be removed) and the Radarr settings page's
        radarr_url, radarr_key, radarr_list, radarr_dryrun, radarr_test and
        radarr_log; item:N (action menu for row N of the
        selected list); item_up:N, item_down:N and item_del:N (the row's
        quick buttons, LISTS-QUICK in Custom_1151_Lists.xml; remove asks
        first); shuffle (put the selected list in a random order, after a
        confirm); sort (pick the order the lists are kept in,
        LISTS-SORT); save_queue (the open queue window becomes a new
        list). Each tick also runs the Remove Watched tracker, whatever
        window is up, because watching happens away from this screen.
        A command arriving while another dialog is up is dropped, as with
        bg_command, rather than queued behind a picker nobody can see.</remarks>"""
        cmd = self._take_command("list_command")
        if cmd:
            _dlog("list command: %s" % cmd)
            self._spawn_dialog(lambda: self._lists_worker(cmd))
            return
        # Load once at startup, not on first use: the Lists screen's
        # default control is the list of lists, which has nothing to focus
        # until the properties exist, and the home menu opens it cold.
        if self._lists is None:
            self._lists_load()
        # LISTS-ID-CHECK: once per load, after the splash so the library is
        # open to queries, check every stored id on its own thread.
        if not self._lists_checked and not xbmc.getCondVisibility(
                "Window.IsActive(startup)"):
            self._lists_checked = True
            threading.Thread(target=self._dialog_worker,
                             args=(self._lists_check_all,),
                             name="functional-lists-check", daemon=True).start()
        self._lists_track_playback()
        self._lists_drain_watched()
        if not xbmc.getCondVisibility(
                "Window.IsActive(%d)" % self.LISTS_WINDOW_ID):
            return
        try:
            sel = int(xbmc.getInfoLabel(
                "Container(50).ListItem.Property(idx)") or 0)
        except ValueError:
            sel = 0
        hold = self._lists_sel_hold
        if hold and (sel == hold[0] or time.monotonic() > hold[1]):
            self._lists_sel_hold = hold = None
        # While the cursor is on its way to a list's new row, the row it
        # is leaving holds another list now; following it would fill the
        # right column with that one for a tick.
        if sel and not hold:
            self._lists_sel = sel
        # LISTS-TIMES: the finish times count from now, so they are redrawn
        # as the minute turns while the screen is open.
        if (self._lists_times_minute is not None
                and int(time.time() // 60) != self._lists_times_minute):
            self._lists_sel_pub = None
        if self._lists_sel != self._lists_sel_pub:
            self._list_items_publish(self._lists_sel)

    def update_lists_api(self):
        """
        <summary>
        Slow tick handler for LISTS-API: keep the lists' add-on API running
        while Skin Settings, Lists, "Let JellyStat manage the lists" is on.
        </summary>
        <remarks>
        The switch is stored inverted, as lists_api_off, so that it reads as
        on before anyone has touched it: the spec's default, and safe because
        the server only listens on the box itself and JellyStat's password is
        the real gate. lists_api.sync costs nothing when nothing has changed.
        The server's threads call back into this helper's list methods under
        its own locks; see lists_api.py. Nothing is started while the
        startup splash is still up: announcing the server writes a Home
        window property, which is the write the crash dumps on record
        implicate during the Startup to Home transition, so this waits for
        the splash to go as a belt beside the three second grace in run().
        </remarks>
        """
        if xbmc.getCondVisibility("Window.IsActive(startup)"):
            return
        lists_api.sync(self, not xbmc.getCondVisibility("Skin.HasSetting(lists_api_off)"))

    def _lists_worker(self, cmd):
        """<summary>Dispatch one list_command on the dialog thread.</summary>
        <param name="cmd">The command string, see update_lists.</param>"""
        self._lists_load()
        if cmd in ("add_last", "add_pick"):
            self._lists_add(pick=(cmd == "add_pick"))
        elif cmd == "new":
            self._lists_new()
        elif cmd == "rename":
            self._lists_rename()
        elif cmd == "delete":
            self._lists_delete()
        elif cmd in ("port", "port_shuffle"):
            self._lists_port(shuffle=(cmd == "port_shuffle"))
        elif cmd == "port_time":
            self._lists_port_time()
        elif cmd == "autoremove":
            self._lists_toggle_autoremove()
        elif cmd == "times":
            self._lists_toggle_times()
        elif cmd == "radarr_remove":
            self._radarr_remove_list()
        elif cmd == "radarr_url":
            self._radarr_ask_url()
        elif cmd == "radarr_key":
            self._radarr_ask_key()
        elif cmd == "radarr_list":
            self._radarr_pick_list()
        elif cmd == "radarr_dryrun":
            self._radarr_toggle_dry_run()
        elif cmd == "radarr_test":
            self._radarr_test()
        elif cmd == "radarr_log":
            self._radarr_view_log()
        elif cmd.startswith("item:"):
            self._lists_item_menu(cmd[5:])
        elif cmd.startswith(("item_up:", "item_down:", "item_del:")):
            self._lists_item_quick(*cmd.split(":", 1))
        elif cmd == "shuffle":
            self._lists_shuffle()
        elif cmd == "sort":
            self._lists_sort()
        elif cmd == "save_queue":
            self._lists_save_queue()
        elif cmd == "export":
            self._lists_export()
        elif cmd.startswith("export:"):
            self._lists_export(cmd[7:])
        elif cmd == "import":
            self._lists_import()
        elif cmd.startswith("import:"):
            self._lists_import(cmd[7:])
        else:
            _dlog("list command ignored: %r" % cmd)

    def _lists_selected(self):
        """<summary>The list the Lists screen currently has selected.</summary>
        <returns>(index, list dict) with index 1-based, or (0, None).</returns>"""
        with self._lists_lock:
            lists = self._lists or []
            idx = self._lists_sel
            if 0 < idx <= len(lists):
                return idx, lists[idx - 1]
        return 0, None

    @staticmethod
    def _lists_notify(text, error=False):
        """
        <summary>
        Show a short toast from the Lists feature.
        </summary>
        <param name="text">Message.</param>
        <param name="error">True for the error icon, otherwise the info icon.</param>
        """
        xbmcgui.Dialog().notification(
            _L(31024), text,
            xbmcgui.NOTIFICATION_ERROR if error else xbmcgui.NOTIFICATION_INFO,
            3500)

    def _lists_ask_name(self, heading, default=""):
        """<summary>Keyboard prompt for a list name that is not empty and not
        already taken.</summary>
        <returns>The trimmed name, or "" when cancelled or rejected.</returns>"""
        name = xbmcgui.Dialog().input(heading, default,
                                      type=xbmcgui.INPUT_ALPHANUM).strip()
        if not name:
            return ""
        with self._lists_lock:
            taken = any(l["name"].lower() == name.lower()
                        and l["name"] != default for l in self._lists or [])
        if taken:
            self._lists_notify(_L(31336) % name, True)
            return ""
        return name

    def _lists_capture_item(self):
        """<summary>Read and clear the list_item_* Home properties the
        context button wrote.</summary>
        <returns>A clean item record or None.</returns>"""
        win = _home_window()
        raw = {}
        for key in self.LIST_ITEM_PROPS:
            prop = "list_item_" + key
            raw[key] = win.getProperty(prop)
            win.clearProperty(prop)
        return self._list_item_clean(raw)

    @staticmethod
    def _lists_next_seq(lists):
        """<summary>The creation number for a list about to be added
        (LISTS-SORT).</summary>
        <param name="lists">The lists it is joining.</param>
        <returns>One more than the highest number in use, 1 for the first.</returns>
        <remarks>The highest rather than the count, so a list removed
        earlier never lets a new one share a number with an old one. BG-LISTS:
        numbers still named by a wallpaper lists setting count as in use, so
        deleting the newest list and making another never quietly ticks the
        new one for the background.</remarks>"""
        return max([l.get("seq") or 0 for l in lists]
                   + FunctionalHelper._bg_lists_referenced() + [0]) + 1

    def _lists_create(self, name, items=None):
        """<summary>Append a new list and save.</summary>
        <param name="name">The new list's name, already checked as unused.</param>
        <param name="items">Records to start it with; none when omitted.</param>
        <returns>Non zero when the list was made, 0 when there is no room.
        Not its place: a kept sort (LISTS-SORT) moves it on save.</returns>
        <remarks>LISTS_MAX is the number of rows the Lists screen has. A
        list beyond it would be saved and become the quick add target with
        no row to show it on, so it could never be ported, renamed or
        removed. Callers must check for 0.</remarks>"""
        with self._lists_lock:
            if len(self._lists) >= self.LISTS_MAX:
                idx = 0
            else:
                self._lists.append({"name": name, "items": list(items or []),
                                    "fill": 0, "autoremove": False,
                                    "times": False, "radarr": False,
                                    "seq": self._lists_next_seq(self._lists)})
                idx = len(self._lists)
                self._lists_last = name
        if not idx:
            self._lists_notify(_L(31574) % self.LISTS_MAX, True)
            return 0
        self._lists_save()
        return idx

    def _lists_add(self, pick):
        """<summary>Add the captured item to the last-used list, or to a
        list the user picks (with "New list" as the final choice).</summary>
        <param name="pick">True to always show the picker.</param>"""
        item = self._lists_capture_item()
        if item is not None and item["dbtype"] in self.LIST_GROUP_TYPES:
            item = self._list_group_fill(item)
        if item is None:
            self._lists_notify(_L(31337), True)
            return
        with self._lists_lock:
            lists = list(self._lists)
            last = self._lists_last
        target = None
        if not pick and last:
            target = next((l for l in lists if l["name"] == last), None)
        if target is None:
            names = [l["name"] for l in lists] + [_L(31464)]
            # 31049 is "Add To List". This used to pass 31050, which is the
            # on-screen keyboard's Shift key, so the picker was titled Shift.
            choice = xbmcgui.Dialog().select(_L(31049), names)
            if choice < 0:
                return
            if choice == len(lists):
                name = self._lists_ask_name(_L(31338))
                if not name:
                    return
                if not self._lists_create(name):
                    return
                # By name, not as the last list: a kept sort (LISTS-SORT)
                # has already put the new one in its place.
                with self._lists_lock:
                    target = next(l for l in self._lists if l["name"] == name)
            else:
                target = lists[choice]
        with self._lists_lock:
            if any(self._list_item_same(item, it) for it in target["items"]):
                dup = True
            else:
                dup = False
                if len(target["items"]) >= self.LIST_ITEMS_MAX:
                    self._lists_notify(_L(31339) % (
                        target["name"], self.LIST_ITEMS_MAX), True)
                    return
                target["items"].append(item)
            self._lists_last = target["name"]
        self._lists_save()
        if dup:
            self._lists_notify(_L(31340) % (item["label"], target["name"]))
        else:
            self._lists_notify(_L(31341) % target["name"])

    def _lists_new(self):
        """
        <summary>
        Prompt for a name and create a new list.
        </summary>
        """
        name = self._lists_ask_name(_L(31338))
        if name:
            self._lists_create(name)

    def _lists_rename(self):
        """
        <summary>
        Prompt for a new name for the selected list and save it.
        </summary>
        <remarks>
        A cancelled prompt or an unchanged name is a no-op. The last used list
        name follows the rename so porting keeps targeting the same list.
        </remarks>
        """
        idx, lst = self._lists_selected()
        if not lst:
            return
        old = lst["name"]
        name = self._lists_ask_name(_L(31342), old)
        if not name or name == old:
            return
        with self._lists_lock:
            lst["name"] = name
            if self._lists_last == old:
                self._lists_last = name
        self._lists_save()
        self._list_renamed(old, name)

    def _lists_delete(self):
        """<summary>Remove the selected list after a yes/no confirm.</summary>"""
        idx, lst = self._lists_selected()
        if not lst:
            return
        count = len(lst["items"])
        question = (_L(31575) % lst["name"] if count == 1
                    else _L(31344) % (lst["name"], count))
        if not xbmcgui.Dialog().yesno(_L(31343), question):
            return
        with self._lists_lock:
            self._lists.pop(idx - 1)
            if self._lists_last == lst["name"]:
                self._lists_last = ""
            self._lists_sel = min(idx, len(self._lists))
        self._lists_save()
        self._list_renamed(lst["name"], "")

    @classmethod
    def _list_item_spec(cls, it):
        """<summary>The JSON-RPC Playlist.Item / Player.Open item for a
        record: by library id when it has one, else by path.</summary>"""
        key = cls.LIST_DBID_KEYS.get(it["dbtype"])
        if it["dbid"] and key:
            return {key: it["dbid"]}
        return {"file": it["file"]}

    # ---- Lists: whole shows and seasons (LISTS-GROUPS) ----------------------
    #
    # <summary>
    # A show or season added from the library is one row on its list and
    # plays as if every one of its episodes were listed in its place, in
    # season and episode order.
    # </summary>
    # <remarks>
    # The row is expanded at the moment it is used, never when it is added,
    # so the list stays short and a show that gains episodes plays them
    # too. Port and Play now queue every episode in order. The random ports
    # (Port Shuffled, Port by Time) treat the row as ONE item, as asked on
    # 13/10/2026: it is drawn like any other row and puts in one random
    # episode, so a show added whole gives one episode and the same show
    # added as two seasons gives two. A whole show leaves out season 0
    # (Specials), as Kodi's own listing does; a Specials season added on
    # its own plays in full.
    #
    # On a Remove Watched list an episode watched after the row was added
    # leaves the row exactly as a single item would leave the list: its
    # "season x episode" key goes into the row's "skip" and it is never
    # queued again. The row itself goes once nothing is left in it.
    # Episodes watched before the row was added are not touched.
    # </remarks>
    LIST_EPISODE_PROPS = ["title", "file", "runtime", "season", "episode",
                          "showtitle", "thumbnail", "art", "playcount"]

    @staticmethod
    def _list_group_where(it):
        """<summary>Which show, and which season of it, a group row names.</summary>
        <param name="it">A stored tvshow or season record.</param>
        <returns>(tvshowid, season number or None for the whole show), or
        (0, None) when the library no longer has it.</returns>"""
        if it["dbtype"] == "tvshow":
            return it["dbid"], None
        resp = _jsonrpc("VideoLibrary.GetSeasonDetails", {
            "seasonid": it["dbid"], "properties": ["tvshowid", "season"]})
        det = ((resp or {}).get("result") or {}).get("seasondetails") or {}
        showid = det.get("tvshowid") or 0
        if not showid or det.get("season") is None:
            return 0, None
        return int(showid), int(det["season"])

    def _list_group_episodes(self, it):
        """<summary>The episodes a show or season row stands for, in order.</summary>
        <param name="it">A stored tvshow or season record.</param>
        <returns>Episode rows from VideoLibrary.GetEpisodes, sorted by season
        then episode, less any Remove Watched has taken out of the row;
        empty when the show or season has gone.</returns>"""
        showid, season = self._list_group_where(it)
        if not showid:
            return []
        params = {"tvshowid": showid, "properties": self.LIST_EPISODE_PROPS}
        if season is not None:
            params["season"] = season
        resp = _jsonrpc("VideoLibrary.GetEpisodes", params)
        rows = ((resp or {}).get("result") or {}).get("episodes") or []
        if season is None:
            rows = [r for r in rows if self._safe_int(r.get("season"), 0) > 0]
        skip = set(it.get("skip") or [])
        if skip:
            rows = [r for r in rows if self._list_episode_key(r) not in skip]
        rows.sort(key=lambda r: (self._safe_int(r.get("season"), 0),
                                 self._safe_int(r.get("episode"), 0)))
        return rows

    def _list_episode_key(self, row):
        """<summary>The "season x episode" key a group row's skip uses.</summary>
        <param name="row">An episode row from the library.</param>"""
        return "%dx%d" % (self._safe_int(row.get("season"), 0),
                          self._safe_int(row.get("episode"), 0))

    def _list_group_fill(self, item):
        """<summary>Complete a just captured show or season row from the
        library: a label that says which show, the poster, and the episode
        count and running time shown under it.</summary>
        <param name="item">A clean tvshow or season record.</param>
        <returns>The record, or None when it has no episodes to play.</returns>
        <remarks>The count and time are a snapshot for the Lists screen
        only; what gets played is worked out again at port time.</remarks>"""
        if item["dbtype"] == "tvshow":
            resp = _jsonrpc("VideoLibrary.GetTVShowDetails", {
                "tvshowid": item["dbid"], "properties": ["title", "art", "year"]})
            det = ((resp or {}).get("result") or {}).get("tvshowdetails") or {}
            title = det.get("title") or item["show"] or item["label"]
            item["show"] = title
            item["label"] = title
            item["year"] = str(det.get("year") or item["year"] or "")
        else:
            resp = _jsonrpc("VideoLibrary.GetSeasonDetails", {
                "seasonid": item["dbid"],
                "properties": ["showtitle", "season", "art"]})
            det = ((resp or {}).get("result") or {}).get("seasondetails") or {}
            item["show"] = det.get("showtitle") or item["show"]
            if det.get("season") is not None:
                item["season"] = str(det["season"])
            name = det.get("label") or item["label"]
            item["label"] = (item["show"] + ", " + name) if item["show"] else name
        art = det.get("art") or {}
        item["thumb"] = (art.get("poster") or art.get("tvshow.poster")
                         or art.get("thumb") or item["thumb"])
        rows = self._list_group_episodes(item)
        if not rows:
            return None
        self._list_group_tally(item, rows)
        return item

    def _list_group_tally(self, item, rows):
        """<summary>Set the episode count and running time shown under a
        group row from the episodes it still stands for.</summary>
        <param name="item">The tvshow or season record. Modified in place.</param>
        <param name="rows">Its episodes, as _list_group_episodes returns them.</param>"""
        item["count"] = len(rows)
        item["duration"] = sum(self._safe_int(r.get("runtime"), 0) for r in rows)

    def _lists_expand(self, items, one_each=False):
        """<summary>Swap each show or season row for its episodes.</summary>
        <param name="items">Rows in list order, not modified.</param>
        <param name="one_each">Put in one random episode per show or season
        row instead of all of them: the random ports treat a row as one
        item.</param>
        <returns>Playable records in the same order, with an episode that is
        also listed elsewhere on the list kept only the first time, as
        adding it twice by hand would have been refused.</returns>"""
        out = []
        for it in items:
            if it["dbtype"] not in self.LIST_GROUP_TYPES:
                expanded = [it]
            else:
                expanded = []
                rows = self._list_group_episodes(it)
                if one_each and rows:
                    # Prefer an episode not already drawn from another row.
                    fresh = [r for r in rows if not any(
                        x["dbtype"] == "episode"
                        and x["dbid"] == self._safe_int(r.get("episodeid"), 0)
                        for x in out)]
                    rows = [random.choice(fresh or rows)]
                for r in rows:
                    art = r.get("art") or {}
                    ep = self._list_item_clean({
                        "label": r.get("title") or r.get("label") or "",
                        "file": r.get("file") or "",
                        "dbtype": "episode",
                        "dbid": r.get("episodeid") or 0,
                        "thumb": r.get("thumbnail") or art.get("thumb") or "",
                        "duration": r.get("runtime") or 0,
                        "show": r.get("showtitle") or it["show"],
                        "season": _num_text(r.get("season")),
                        "episode": _num_text(r.get("episode")),
                        "kind": "video",
                    })
                    if ep:
                        expanded.append(ep)
            for ep in expanded:
                if not any(self._list_item_same(ep, x) for x in out):
                    out.append(ep)
        return out

    def _lists_port(self, shuffle):
        """<summary>Copy the whole selected list into Kodi's queue(s) and
        start it playing.</summary>
        <param name="shuffle">Randomise the order before queueing, with
        each show or season row putting in one random episode rather than
        all of them (LISTS-GROUPS).</param>"""
        idx, lst = self._lists_selected()
        if not lst:
            return
        with self._lists_lock:
            items = list(lst["items"])
        if not items:
            self._lists_notify(_L(31345) % lst["name"], True)
            return
        # LISTS-ID-CHECK: the queue is filled by library id.
        self._lists_verify(items)
        items = self._lists_expand(items, one_each=shuffle)
        if not items:
            self._lists_notify(_L(31651) % lst["name"], True)
            return
        if shuffle:
            random.shuffle(items)
        self._lists_queue(lst, items, _L(31355) if shuffle else _L(31356))

    def _lists_port_time(self):
        """<summary>Queue a random pick from the selected list, enough of it
        to fill a length of time the user chooses.</summary>
        <remarks>The length is remembered per list (the "fill" key in
        lists.json) so the same list offers the same answer next time. It
        is asked as HH:MM through the same numeric dialog the background
        schedule uses, which gives half hours for free and is one keypad
        on a remote.

        "At least" is meant literally: the item that takes the running
        total past the target is included rather than dropped, so an
        evening set to three hours runs slightly over rather than short.
        A list whose whole content is shorter than the target is queued
        in full, and the notification reports what was actually
        achieved.

        LISTS-TIME-SLEEP: with Skin.HasSetting(lists_time_sleep) on, a
        queue that went in with videos in it (a music list is not asked
        about: the timer follows the video playlist) is followed by a yes
        or no question, and yes
        arms the sleep timer for the end of the queue (_sleep_arm_queue).
        No calls off a queue timer armed for an earlier Port by Time and
        leaves the other two modes alone; the switch off asks nothing and
        changes nothing.</remarks>"""
        idx, lst = self._lists_selected()
        if not lst:
            return
        with self._lists_lock:
            items = list(lst["items"])
            current = int(lst.get("fill") or self.LIST_FILL_DEFAULT)
        if not items:
            self._lists_notify(_L(31345) % lst["name"], True)
            return
        # LISTS-ID-CHECK: the queue is filled by library id.
        self._lists_verify(items)
        answer = xbmcgui.Dialog().numeric(2, _L(31379),
                                          self._fmt_hhmm(current))
        minutes = self._parse_hhmm(answer)
        if not minutes:
            return  # cancelled, or 00:00 which would queue nothing
        with self._lists_lock:
            lst["fill"] = minutes
        self._lists_save()
        # Each show or season row counts once, as the one random episode
        # it gives, and that is what the time is filled from.
        items = self._lists_expand(items, one_each=True)
        if not items:
            self._lists_notify(_L(31651) % lst["name"], True)
            return
        picked, total = self._lists_pick_for_duration(items, minutes * 60)
        _dlog("list fill: %s target %s picked %d of %d, total %s" % (
            lst["name"], self._fmt_hhmm(minutes), len(picked), len(items),
            self._fmt_secs(total)))
        queued = self._lists_queue(lst, picked, _L(31380),
                                   extra=[self._fmt_secs(total)] if total else None)
        # LISTS-TIME-SLEEP (07/11/2026): off by default. With the
        # switch on, a filled evening offers to power the box down after it.
        if (queued and xbmc.getCondVisibility("Skin.HasSetting(lists_time_sleep)")
                and self._safe_int(xbmc.getInfoLabel("Playlist.Length(video)"), 0) > 0):
            if xbmcgui.Dialog().yesno(_L(31424), _L(31834)):
                self._sleep_arm_queue()
            elif self._sleep_queue:
                # No is an answer about this queue: a power down armed for
                # an earlier one must not carry over to it.
                self._sleep_disarm(announce=True)

    @staticmethod
    def _lists_pick_for_duration(items, target_secs):
        """<summary>A random selection from *items* lasting at least
        *target_secs*, or all of them if the list is shorter.</summary>
        <param name="items">The list's items, not modified.</param>
        <param name="target_secs">Length to reach, in seconds.</param>
        <returns>(picked items, their total duration in seconds).</returns>
        <remarks>Items Kodi has no duration for count as zero. They are
        still queued when drawn, but they cannot advance the total, so a
        list made entirely of them ends up queued in full rather than
        spinning. The walk is over a finite shuffled copy either way.</remarks>"""
        pool = list(items)
        random.shuffle(pool)
        picked, total = [], 0
        for it in pool:
            if total >= target_secs:
                break
            picked.append(it)
            total += it["duration"]
        return picked, total

    def _lists_queue(self, lst, items, verb, extra=None):
        """<summary>Put *items* into Kodi's queue(s) and start playing.</summary>
        <param name="lst">The list they came from, for the notification.</param>
        <param name="items">Already ordered and filtered; queued as given.</param>
        <param name="verb">Localised word for what happened, e.g. Ported.</param>
        <param name="extra">Extra phrases to append to the notification.</param>
        <remarks>Skin.String(list_port_clear) = clear / keep decides whether
        the existing queue goes first; unset means ask, with a Cancel. Video
        items go to the video queue and songs to the music queue; the video
        queue starts if it got anything, else the music one. With "keep"
        and something already playing, the items are only appended.</remarks>
        <returns>True when the items went into the queue, False when there
        were none or the clear or keep question was cancelled.</returns>"""
        if not items:
            return False
        mode = xbmc.getInfoLabel("Skin.String(list_port_clear)")
        if mode not in ("clear", "keep"):
            answer = xbmcgui.Dialog().yesnocustom(
                _L(31346) % lst["name"],
                _L(31347),
                customlabel=_L(31348), nolabel=_L(31349), yeslabel=_L(31350))
            if answer in (-1, 2):
                return False
            mode = "clear" if answer == 1 else "keep"
        groups = {"video": [it for it in items if it["kind"] == "video"],
                  "music": [it for it in items if it["kind"] == "music"]}
        was_playing = xbmc.getCondVisibility("Player.HasMedia")
        if mode == "clear":
            if was_playing:
                xbmc.executebuiltin("PlayerControl(Stop)")
                time.sleep(0.5)
                was_playing = False
            for kind, group in groups.items():
                if group:
                    _jsonrpc("Playlist.Clear",
                             {"playlistid": self.LIST_PLAYLIST_IDS[kind]})
        start = {}
        for kind, group in groups.items():
            if not group:
                continue
            pid = self.LIST_PLAYLIST_IDS[kind]
            resp = _jsonrpc("Playlist.GetProperties",
                            {"playlistid": pid, "properties": ["size"]})
            start[kind] = int(((resp.get("result") or {}).get("size")) or 0)
            specs = [self._list_item_spec(it) for it in group]
            for chunk in range(0, len(specs), 50):
                _jsonrpc("Playlist.Add",
                         {"playlistid": pid, "item": specs[chunk:chunk + 50]})
        if not was_playing:
            kind = "video" if groups["video"] else "music"
            _jsonrpc("Player.Open", {"item": {
                "playlistid": self.LIST_PLAYLIST_IDS[kind],
                "position": start.get(kind, 0)}})
        counts = []
        if groups["video"]:
            counts.append((_L(31351) if len(groups["video"]) == 1
                           else _L(31352)) % len(groups["video"]))
        if groups["music"]:
            counts.append((_L(31353) if len(groups["music"]) == 1
                           else _L(31354)) % len(groups["music"]))
        counts.extend(extra or [])
        self._lists_notify(_L(31357) % (verb, lst["name"], ", ".join(counts)))
        _dlog("list queued: %s mode=%s %s" % (lst["name"], mode, counts))
        return True

    def _lists_item_menu(self, row):
        """<summary>Action menu for one row of the selected list: play it
        now, move it up or down, remove it, or move or copy it to another
        list (LISTS-MOVE-COPY, 22/10/2026).</summary>
        <param name="row">1-based row number as a string.</param>"""
        try:
            pos = int(row) - 1
        except ValueError:
            return
        idx, lst = self._lists_selected()
        if not lst or not (0 <= pos < len(lst["items"])):
            return
        it = lst["items"][pos]
        choice = xbmcgui.Dialog().contextmenu(
            [_L(31358), _L(31359), _L(31360), _L(31361), _L(31691), _L(31692)])
        _dlog("list item menu: row %d of %s -> choice %d" % (
            pos + 1, lst["name"], choice))
        if choice in (0, 4, 5):
            # LISTS-ID-CHECK: play, move and copy go by the library id, so
            # make sure it still names this row's file first.
            self._lists_verify([it])
        if choice == 0:
            if it["dbtype"] in self.LIST_GROUP_TYPES:
                # LISTS-GROUPS: a show or season is many items, so it goes
                # through the queue like a port, clear or keep as set.
                eps = self._lists_expand([it])
                if not eps:
                    self._lists_notify(_L(31651) % it["label"], True)
                    return
                self._lists_queue(lst, eps, _L(31356))
                return
            _jsonrpc("Player.Open", {"item": self._list_item_spec(it)})
            return
        if choice < 0:
            return
        if choice in (4, 5):
            self._lists_item_to_list(lst, pos, it, move=(choice == 4))
            return
        self._lists_item_apply(lst, pos, it, {1: "up", 2: "down", 3: "del"}[choice])

    def _lists_item_to_list(self, lst, pos, it, move):
        """<summary>Move or copy one row of the selected list into another
        list the user picks, "New list" being the last choice.</summary>
        <param name="lst">The list the row belongs to.</param>
        <param name="pos">0-based row index the caller saw.</param>
        <param name="it">The item the caller saw at pos.</param>
        <param name="move">True to take it out of lst once it is in the
        other list; False to leave it where it is as well.</param>
        <remarks>LISTS-MOVE-COPY, 22/10/2026. The other list gets its own copy
        of the record, so a later change to one never shows in the other.
        The add rules are the ones Add To List keeps: an item the other list
        already holds is not added twice, and a full list takes nothing.
        Already there counts as done for a move, so the row still leaves
        this list: the end is the same, the item in the other list only.
        The removal goes through _lists_item_apply, which checks the row
        still holds the item, saves, and leaves the cursor where the next
        item slid in. Nothing is changed when the pick is backed out of.
        </remarks>"""
        with self._lists_lock:
            others = [l for l in self._lists if l is not lst]
        names = [l["name"] for l in others] + [_L(31464)]
        choice = xbmcgui.Dialog().select(_L(31693 if move else 31694), names)
        if choice < 0:
            return
        if choice == len(others):
            name = self._lists_ask_name(_L(31338))
            if not name or not self._lists_create(name):
                return
            with self._lists_lock:
                target = next(l for l in self._lists if l["name"] == name)
        else:
            target = others[choice]
        with self._lists_lock:
            if pos >= len(lst["items"]) or lst["items"][pos] is not it:
                return
            dup = any(self._list_item_same(it, x) for x in target["items"])
            if not dup:
                if len(target["items"]) >= self.LIST_ITEMS_MAX:
                    full = True
                else:
                    full = False
                    target["items"].append(json.loads(json.dumps(it)))
            else:
                full = False
        if full:
            self._lists_notify(_L(31339) % (target["name"], self.LIST_ITEMS_MAX), True)
            return
        _dlog("list item %s: %s from %s to %s%s" % (
            "move" if move else "copy", it.get("label", ""), lst["name"],
            target["name"], " (already there)" if dup else ""))
        if move:
            self._lists_item_apply(lst, pos, it, "del")
            self._lists_notify(_L(31695) % (it.get("label", ""), target["name"]))
            return
        self._lists_save()
        if dup:
            self._lists_notify(_L(31340) % (it.get("label", ""), target["name"]))
        else:
            self._lists_notify(_L(31341) % target["name"])

    def _lists_item_quick(self, cmd, row):
        """<summary>One of a row's quick buttons (LISTS-QUICK): move it up,
        move it down, or remove it once the user has said yes.</summary>
        <param name="cmd">item_up, item_down or item_del.</param>
        <param name="row">1-based row number as a string.</param>"""
        try:
            pos = int(row) - 1
        except ValueError:
            return
        idx, lst = self._lists_selected()
        if not lst or not (0 <= pos < len(lst["items"])):
            return
        it = lst["items"][pos]
        action = cmd[5:]
        if action == "del" and not xbmcgui.Dialog().yesno(
                lst["name"], _L(31623) % it.get("label", "")):
            return
        _dlog("list quick %s: row %d of %s" % (action, pos + 1, lst["name"]))
        self._lists_item_apply(lst, pos, it, action)

    def _lists_item_apply(self, lst, pos, it, action):
        """<summary>Move a row up or down, or remove it, save, and put the
        cursor where the user will want it next.</summary>
        <param name="lst">The list the row belongs to.</param>
        <param name="pos">0-based row index the caller saw.</param>
        <param name="it">The item the caller saw at pos; nothing happens
        when the row no longer holds it.</param>
        <param name="action">up, down or del.</param>
        <remarks>The cursor follows a moved row, and after a removal stays
        where the next item slid in. Shared by the action menu and the
        quick buttons.</remarks>"""
        with self._lists_lock:
            items = lst["items"]
            # Remove Watched can take a row out while a menu or confirm is
            # open, which would leave pos pointing at a neighbour.
            if pos >= len(items) or items[pos] is not it:
                return
            if action == "up" and pos > 0:
                items[pos - 1], items[pos] = items[pos], items[pos - 1]
            elif action == "down" and pos < len(items) - 1:
                items[pos + 1], items[pos] = items[pos], items[pos + 1]
            elif action == "del":
                items.pop(pos)
            else:
                return
        self._lists_save()
        # Keep the cursor on the row the item moved to; a removal leaves it
        # where the next item slid into.
        target = {"up": pos, "down": pos + 2, "del": pos + 1}[action]
        remaining = len(lst["items"])
        if not remaining:
            # The last item has gone. List 51 is empty and cannot take
            # focus (Kodi logs "has been asked to focus, but it can't" and
            # leaves the screen with nothing lit), so go back to the lists.
            xbmc.executebuiltin("SetFocus(50)")
            return
        target = max(1, min(target, remaining))
        xbmc.executebuiltin("SetFocus(51,%d,absolute)" % (target - 1))

    def _lists_save_queue(self):
        """<summary>Turn the queue behind the open queue window into a new
        list.</summary>
        <remarks>Kodi's Playlist.GetItems rows carry id/type for library
        items and file/label for everything else, which is all a record
        needs; runtime is seconds (video) or seconds (music duration).</remarks>"""
        if xbmc.getCondVisibility("Window.IsActive(musicplaylist)"):
            kind = "music"
        else:
            kind = "video"
        pid = self.LIST_PLAYLIST_IDS[kind]
        resp = _jsonrpc("Playlist.GetItems", {
            "playlistid": pid,
            "properties": ["file", "title", "thumbnail", "runtime", "duration",
                           "showtitle", "season", "episode", "artist", "year"]})
        rows = ((resp.get("result") or {}).get("items")) or []
        items = []
        for row in rows:
            artist = row.get("artist") or ""
            if isinstance(artist, list):
                artist = ", ".join(artist)
            it = self._list_item_clean({
                "label": row.get("title") or row.get("label") or "",
                "file": row.get("file") or "",
                "dbtype": row.get("type") or "",
                "dbid": row.get("id") or 0,
                "thumb": row.get("thumbnail") or "",
                "duration": row.get("runtime") or row.get("duration") or 0,
                "show": row.get("showtitle") or "",
                "season": _num_text(row.get("season")),
                "episode": _num_text(row.get("episode")),
                "artist": artist,
                "year": row.get("year") or "",
                "kind": kind,
            })
            if it and not any(self._list_item_same(it, x) for x in items):
                items.append(it)
        if not items:
            self._lists_notify(_L(31362), True)
            return
        name = self._lists_ask_name(_L(31363))
        if not name:
            return
        stored = items[:self.LIST_ITEMS_MAX]
        if not self._lists_create(name, stored):
            return
        # Count what went in, not what the queue held: a 250 item queue is
        # cut to LIST_ITEMS_MAX and used to be announced as 250 saved.
        self._lists_notify((_L(31364) if len(stored) == 1 else _L(31365)) % (
            len(stored), name))

    # ---- Lists: Remove Watched ---------------------------------------------
    #
    # <summary>
    # A per list switch ("autoremove" in lists.json): once an item on such a
    # list has been watched it leaves the list, with a toast naming it.
    # </summary>
    # <remarks>
    # Two detectors feed one queue, because no single signal covers every
    # kind of item a list can hold. Library items (movie, episode, music
    # video) come from VideoLibrary.OnUpdate carrying a play count above
    # zero, which Kodi announces when a play finishes and also when the
    # item is marked watched by hand; both count. Plugin streams and loose
    # files have no play count, so the loop also follows what is playing
    # and counts anything that got to LIST_WATCHED_PCT before it stopped or
    # the queue moved on, matched by path. An item seen by both is simply
    # found gone the second time. Nothing runs on the notification thread
    # beyond parsing the payload; the loop does the removing and saving.
    # </remarks>
    LIST_WATCHED_PCT = 90
    LIST_WATCH_TYPES = ("movie", "episode", "musicvideo")

    def _lists_shuffle(self):
        """<summary>Put the selected list's items in a random order for
        good, after a yes/no, since the order it had cannot be got back.</summary>
        <remarks>Unlike Port Shuffled, which jumbles only the copy sent to
        the queue, this rewrites lists.json. The cursor goes back to the
        first row.</remarks>"""
        idx, lst = self._lists_selected()
        if not lst or len(lst["items"]) < 2:
            return
        if not xbmcgui.Dialog().yesno(_L(31621), _L(31622) % lst["name"]):
            return
        with self._lists_lock:
            random.shuffle(lst["items"])
        self._lists_save()
        _dlog("list %s: shuffled %d items" % (lst["name"], len(lst["items"])))
        self._lists_notify(_L(31624) % lst["name"])
        xbmc.executebuiltin("SetFocus(51,0,absolute)")

    # LISTS-SORT: mode -> (picker string, button string, key, largest
    # first). Ties fall back to the name, so the order never wobbles.
    LISTS_SORT_MODES = {"name": (31653, 31653, "name", False),
                        "newest": (31654, 31659, "seq", True),
                        "oldest": (31655, 31660, "seq", False),
                        "most": (31656, 31661, "size", True),
                        "fewest": (31657, 31662, "size", False)}
    LISTS_SORT_ORDER = ("name", "newest", "oldest", "most", "fewest")
    # Seconds the Lists screen waits for its cursor to reach a moved list.
    LISTS_FOLLOW_SECS = 2.0

    def _lists_order_locked(self):
        """<summary>Put self._lists in the kept order and keep the same
        list selected (LISTS-SORT). The caller holds _lists_lock.</summary>
        <returns>(old row, new row) when the selected list changed place,
        otherwise None.</returns>
        <remarks>Name first, then a stable sort on the key, so lists that
        tie keep name order whichever way the key runs. With no kept order
        the lists stay as they are.</remarks>"""
        mode = self.LISTS_SORT_MODES.get(self._lists_sort_mode)
        lists = self._lists
        if not mode or not lists:
            return None
        old = self._lists_sel
        picked = lists[old - 1] if 0 < old <= len(lists) else None
        lists.sort(key=lambda l: l["name"].casefold())
        if mode[2] == "seq":
            lists.sort(key=lambda l: l.get("seq") or 0, reverse=mode[3])
        elif mode[2] == "size":
            lists.sort(key=lambda l: len(l["items"]), reverse=mode[3])
        if picked is None:
            return None
        new = next(i for i, l in enumerate(lists) if l is picked) + 1
        if new == old:
            return None
        self._lists_sel = new
        return old, new

    def _lists_follow(self, old, new):
        """<summary>Move the Lists screen's cursor after the selected list,
        which a kept sort has just moved from row old to row new
        (LISTS-SORT).</summary>
        <param name="old">Its row before the change, 1-based.</param>
        <param name="new">Its row now, 1-based.</param>
        <remarks>Control.Move rather than SetFocus: it moves the list of
        lists' cursor without taking focus, so someone working in the items
        column or on the buttons stays where they are. update_lists holds
        the selection at new until the cursor gets there, or for
        LISTS_FOLLOW_SECS at most.</remarks>"""
        if not xbmc.getCondVisibility(
                "Window.IsActive(%d)" % self.LISTS_WINDOW_ID):
            return
        self._lists_sel_hold = (new, time.monotonic() + self.LISTS_FOLLOW_SECS)
        xbmc.executebuiltin("Control.Move(50,%d)" % (new - old))

    def _lists_sort(self):
        """<summary>Pick the order the lists are kept in: by name, newest
        or oldest first, or most or fewest items first (LISTS-SORT).</summary>
        <remarks>Kept in lists.json and applied on every save, so a new
        list, an item added or taken away, or a rename puts the lists back
        in that order straight away. The selected list stays selected
        wherever it moves to. Oldest first is the order lists are made in,
        so it is also the way back to how lists stood before a sort.
        Newest and oldest go by the creation number, see _lists_parse.</remarks>"""
        with self._lists_lock:
            if len(self._lists or []) < 2:
                return
            current = self._lists_sort_mode
        rows = self.LISTS_SORT_ORDER
        choice = xbmcgui.Dialog().select(
            _L(31652), [_L(self.LISTS_SORT_MODES[m][0]) for m in rows],
            preselect=rows.index(current) if current in rows else -1)
        if choice < 0:
            return
        mode = rows[choice]
        with self._lists_lock:
            self._lists_sort_mode = mode
        self._lists_save()
        sid = self.LISTS_SORT_MODES[mode][0]
        _dlog("lists kept sorted: %s" % mode)
        self._lists_notify(_L(31658) % _L(sid))

    def _lists_toggle_autoremove(self):
        """<summary>Flip Remove Watched on the selected list and say which
        way it went.</summary>"""
        idx, lst = self._lists_selected()
        if not lst:
            return
        with self._lists_lock:
            lst["autoremove"] = not lst.get("autoremove")
            on = lst["autoremove"]
        self._lists_save()
        _dlog("list %s: remove watched %s" % (lst["name"], "on" if on else "off"))
        self._lists_notify((_L(31506) if on else _L(31507)) % lst["name"])

    def _lists_toggle_times(self):
        """<summary>LISTS-TIMES: flip Show Finish Times on the selected
        list, saved with the list like Remove Watched.</summary>
        <remarks>No toast: the row's On / Off and the times on the items
        change in place, which says it plainly. _lists_save republishes the
        right column, which is what draws or clears the times.</remarks>"""
        idx, lst = self._lists_selected()
        if not lst:
            return
        with self._lists_lock:
            lst["times"] = not lst.get("times")
            on = lst["times"]
        self._lists_save()
        _dlog("list %s: finish times %s" % (lst["name"], "on" if on else "off"))

    def _lists_on_update(self, data):
        """
        <summary>
        VideoLibrary.OnUpdate handler: queue a library item whose play count
        went above zero.
        </summary>
        <param name="data">The event's JSON payload, {"item": {"id", "type"}, "playcount"}.</param>
        <remarks>
        Notification thread, so it only parses and appends; deque appends
        are safe against the loop's pops. An update with no play count in
        it (a resume point, an artwork change) is not a watch, and nor is a
        count going back to zero. The service's own write that clears a
        resume point through a count of one is skipped via
        _lists_watch_ignore, see _continue_action.
        </remarks>
        """
        try:
            payload = json.loads(data or "{}") or {}
        except (TypeError, ValueError):
            return
        item = payload.get("item") or payload
        dbtype = str(item.get("type") or "")
        dbid = self._safe_int(item.get("id"), 0)
        if (dbtype not in self.LIST_WATCH_TYPES or dbid <= 0
                or self._safe_int(payload.get("playcount"), 0) <= 0):
            return
        if self._lists_watch_ignore.get((dbtype, dbid), 0) > time.time():
            return
        self._lists_watched_q.append({"dbtype": dbtype, "dbid": dbid, "file": ""})

    def _lists_track_playback(self):
        """
        <summary>
        Follow what is playing and queue it as watched once it stops, or the
        queue moves on, past LIST_WATCHED_PCT.
        </summary>
        <remarks>
        Only runs while some list has Remove Watched on. The percentage is
        the last one seen before the change, so a quarter second tick loses
        nothing that matters at the end of a film. Anything with no length
        (a live stream) never gets past zero and is never counted.
        </remarks>
        """
        if not self._lists_autoremove_any:
            self._lists_playing = None
            return
        now = None
        if xbmc.getCondVisibility("Player.HasMedia"):
            path = xbmc.getInfoLabel("Player.Filenameandpath")
            if path:
                now = {"file": path,
                       "pct": self._safe_int(xbmc.getInfoLabel("Player.Progress"), 0)}
        last = self._lists_playing
        if last and (now is None or now["file"] != last["file"]):
            if last["pct"] >= self.LIST_WATCHED_PCT:
                _dlog("lists: %s ended at %d%%" % (last["file"], last["pct"]))
                self._lists_watched_q.append({"dbtype": "", "dbid": 0,
                                              "file": last["file"]})
        self._lists_playing = now

    def _lists_drain_watched(self):
        """
        <summary>
        Take everything the detectors queued out of every Remove Watched
        list, save once, and toast each item that went.
        </summary>
        <remarks>
        A library record matches by type and id, a played path matches an
        item stored with that path. Lists without the switch are left
        alone even when they hold the same item.
        </remarks>
        """
        if not self._lists_watched_q:
            return
        seen = []
        while self._lists_watched_q:
            seen.append(self._lists_watched_q.popleft())
        now = time.time()
        # Expire through a snapshot and delete key by key. Rebuilding the
        # dict here raced the continue action thread, which adds to it: an
        # entry added mid rebuild was lost, and iterating while it grew
        # raised and cost the records already popped above.
        for key, expiry in list(self._lists_watch_ignore.items()):
            if expiry <= now:
                self._lists_watch_ignore.pop(key, None)
        updates = self._list_groups_watched(seen)
        removed = []  # (label, list name)
        with self._lists_lock:
            for lst in self._lists or []:
                if not lst.get("autoremove"):
                    continue
                keep = []
                for it in lst["items"]:
                    upd = next((u for u in updates if u[0] is it), None)
                    if upd:
                        # LISTS-GROUPS: the watched episodes leave the row.
                        _row, keys, titles, rows = upd
                        it["skip"] = sorted(set(it.get("skip") or []) | keys)
                        self._list_group_tally(it, rows)
                        removed.extend((titles[k], lst["name"]) for k in sorted(keys))
                        if not rows:
                            removed.append((it["label"], lst["name"]))
                            continue
                        keep.append(it)
                    elif any(self._list_item_watched(it, rec) for rec in seen):
                        removed.append((it["label"], lst["name"]))
                    else:
                        keep.append(it)
                lst["items"] = keep
        if not removed:
            return
        self._lists_save()
        for label, name in removed:
            _dlog("lists: removed watched %s from %s" % (label, name))
            xbmcgui.Dialog().notification(label, _L(31508) % name,
                                          xbmcgui.NOTIFICATION_INFO, 5000)

    def _list_groups_watched(self, seen):
        """<summary>Work out which episodes just watched belong to show and
        season rows on Remove Watched lists (LISTS-GROUPS).</summary>
        <param name="seen">Records drained from _lists_watched_q.</param>
        <returns>One (row, new skip keys, {key: episode title}, episodes
        left after them) per row that loses an episode; the row is the
        stored dict itself, matched by identity under the lock.</returns>
        <remarks>Runs before the lists lock is taken, since it queries the
        library: one lookup per watched episode, and one episode listing
        per row those episodes belong to. An episode the row had already
        dropped, or a special against a whole show row, changes nothing.</remarks>"""
        eps = [rec["dbid"] for rec in seen
               if rec["dbtype"] == "episode" and rec["dbid"]]
        if not eps:
            return []
        with self._lists_lock:
            rows = [it for lst in self._lists or [] if lst.get("autoremove")
                    for it in lst["items"]
                    if it["dbtype"] in self.LIST_GROUP_TYPES]
        if not rows:
            return []
        watched = []  # (tvshowid, season, key, title)
        for epid in eps:
            resp = _jsonrpc("VideoLibrary.GetEpisodeDetails", {
                "episodeid": epid,
                "properties": ["tvshowid", "season", "episode", "title"]})
            det = ((resp or {}).get("result") or {}).get("episodedetails") or {}
            if det.get("tvshowid"):
                watched.append((int(det["tvshowid"]),
                                self._safe_int(det.get("season"), 0),
                                self._list_episode_key(det),
                                det.get("title") or det.get("label") or ""))
        updates = []
        for it in rows:
            showid, season = self._list_group_where(it)
            mine = [w for w in watched if w[0] == showid
                    and (w[1] == season if season is not None else w[1] > 0)
                    and w[2] not in (it.get("skip") or [])]
            if not mine:
                continue
            keys = {w[2] for w in mine}
            titles = {w[2]: w[3] or it["label"] for w in mine}
            left = [r for r in self._list_group_episodes(it)
                    if self._list_episode_key(r) not in keys]
            updates.append((it, keys, titles, left))
        return updates

    @staticmethod
    def _list_item_watched(it, rec):
        """<summary>True when a watched record names this list item.</summary>
        <param name="it">A stored list item.</param>
        <param name="rec">A queued record: dbtype and dbid, or file.</param>"""
        if rec["dbid"]:
            return it["dbtype"] == rec["dbtype"] and it["dbid"] == rec["dbid"]
        return bool(it["file"]) and it["file"] == rec["file"]

    # ---- Radarr: remove a list's films from Radarr (RADARR-REMOVE) ---------
    #
    # <summary>
    # One list can be tied to a Radarr server. Its Remove from Radarr
    # button asks Radarr to remove every film on it, delete the files and
    # add an import exclusion so Radarr never fetches the film again, then
    # takes the films Radarr confirmed gone off the list.
    # </summary>
    # <remarks>
    # Nothing here runs on its own: the only trigger is the button, and the
    # button always asks first. The intent is spelt out at every level (the
    # command is radarr_remove, the functions say remove, each log line
    # carries "intent: remove") because other Radarr requests may be added
    # later and a removal must never be mistaken for one of them.
    #
    # Dry run is on until it is switched off on the settings page, and an
    # unreadable radarr.json reads as dry run too: the whole flow runs,
    # the log says what would have been removed, and no DELETE is sent.
    #
    # A film is only ever matched by id. Kodi's library gives the TMDB and
    # IMDb ids, Radarr's own film list is searched for exactly those, and a
    # list item whose library id no longer names the file it was captured
    # with is skipped: after a library rebuild id 12 can be another film.
    # Anything that cannot be matched that way stays on the list and the
    # log says why. Title matching is deliberately absent.
    #
    # The address and API key live in radarr.json in this skin's add-on
    # data folder, never in a skin string: skin strings are copied into the
    # settings backup and shown by the skin, and the key is full control of
    # the Radarr server. The key is never logged and never published.
    # </remarks>
    RADARR_FILE = "special://profile/addon_data/skin.functional/radarr.json"
    # Append only, one line per film per run, see _radarr_log.
    RADARR_LOG_FILE = "special://profile/addon_data/skin.functional/radarr-log.txt"
    RADARR_TIMEOUT = 20          # seconds per request
    RADARR_LOG_VIEW_LINES = 300  # newest lines shown by View Log
    RADARR_CONFIRM_TITLES = 8    # titles named in the confirm before "and N more"

    def _radarr_config(self, force=False):
        """
        <summary>
        The Radarr settings, read from radarr.json once.
        </summary>
        <param name="force">Re-read even if already loaded.</param>
        <returns>A dict with url (no trailing slash), key and dry_run.</returns>
        <remarks>
        A missing or unreadable file is "not set up, dry run on", the safe
        reading. dry_run is only False when the file says exactly false.
        </remarks>
        """
        if self._radarr is not None and not force:
            return self._radarr
        cfg = {"url": "", "key": "", "dry_run": True}
        path = xbmcvfs.translatePath(self.RADARR_FILE)
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as fh:
                    data = json.load(fh)
                if isinstance(data, dict):
                    cfg["url"] = str(data.get("url") or "").strip().rstrip("/")
                    cfg["key"] = str(data.get("key") or "").strip()
                    cfg["dry_run"] = data.get("dry_run") is not False
            except Exception:  # noqa: BLE001
                _dlog("radarr.json unreadable:\n" + traceback.format_exc(),
                      xbmc.LOGWARNING)
        self._radarr = cfg
        return cfg

    def _radarr_save(self):
        """
        <summary>
        Write the Radarr settings back to radarr.json and republish them.
        </summary>
        <returns>True when the file was written.</returns>
        <remarks>
        Created readable by its owner only where the platform honours
        that, because it holds the API key. Temp file then rename, as
        lists.json is written.
        </remarks>
        """
        cfg = self._radarr_config()
        self._lists_path()  # creates the add-on data folder when missing
        path = xbmcvfs.translatePath(self.RADARR_FILE)
        tmp = path + ".tmp"
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump({"version": 1, "url": cfg["url"], "key": cfg["key"],
                           "dry_run": bool(cfg["dry_run"])}, fh, indent=1)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, path)
        except OSError:
            _dlog("radarr.json write failed:\n" + traceback.format_exc(),
                  xbmc.LOGERROR)
            self._lists_notify(_L(31616), True)
            return False
        self._radarr_publish()
        return True

    def _radarr_publish(self, lists=None):
        """
        <summary>
        Publish the Radarr settings page's readouts as Home properties.
        </summary>
        <param name="lists">The lists to find the tied one in; read under the lock when omitted.</param>
        <remarks>
        Radarr.Url, Radarr.Key (the words Set or Not set, never the key),
        Radarr.List (the tied list's name, or None) and Radarr.DryRun
        (On or Off).
        </remarks>
        """
        cfg = self._radarr_config()
        if lists is None:
            with self._lists_lock:
                lists = list(self._lists or [])
        tied = next((l["name"] for l in lists if l.get("radarr")), "")
        win = _home_window()
        win.setProperty("Radarr.Url", cfg["url"] or _L(31586))
        win.setProperty("Radarr.Key", _L(31585) if cfg["key"] else _L(31586))
        win.setProperty("Radarr.List", tied or _L(31588))
        win.setProperty("Radarr.DryRun",
                        _L(31503) if cfg["dry_run"] else _L(31504))

    def _radarr_log(self, cfg, list_name, title, result, ids=""):
        """
        <summary>
        Append one line to the Radarr log, the record of every removal
        asked for, made, skipped or failed.
        </summary>
        <param name="cfg">The settings in force, for the DRY RUN or LIVE tag.</param>
        <param name="list_name">The list the request came from.</param>
        <param name="title">The film, or "" for a line about the whole run.</param>
        <param name="result">What happened, in plain words.</param>
        <param name="ids">The ids the match was made on, when there are any.</param>
        <remarks>
        Plain text, one line per film per run, never trimmed or rewritten.
        The date is day first because this file is for reading. A line
        that cannot be written is still in the debug log.
        </remarks>
        """
        fields = [time.strftime("%d/%m/%Y %H:%M:%S"),
                  xbmc.getInfoLabel("System.FriendlyName") or "Kodi",
                  "DRY RUN" if cfg["dry_run"] else "LIVE",
                  "intent: remove",
                  "list: " + list_name]
        if title:
            fields.append(title)
        if ids:
            fields.append(ids)
        fields.append("result: " + result)
        line = " | ".join(fields)
        _dlog("radarr: " + line)
        self._lists_path()  # creates the add-on data folder when missing
        try:
            with open(xbmcvfs.translatePath(self.RADARR_LOG_FILE), "a",
                      encoding="utf-8") as fh:
                fh.write(line + "\n")
        except OSError:
            _dlog("radarr log write failed:\n" + traceback.format_exc(),
                  xbmc.LOGERROR)

    def _radarr_request(self, cfg, method, path, query=None, timeout=None):
        """
        <summary>
        One call to Radarr's v3 API.
        </summary>
        <param name="cfg">The settings: url and key.</param>
        <param name="method">GET or DELETE.</param>
        <param name="path">Path under /api/v3/, such as "movie" or "movie/12".</param>
        <param name="query">Query parameters as a dict, or None.</param>
        <param name="timeout">Seconds to wait, or None for RADARR_TIMEOUT.</param>
        <returns>The decoded JSON reply, or None for an empty body.</returns>
        <exception cref="RuntimeError">
        Anything other than a clean answer: no connection, a timeout, an
        HTTP error (a redirect included, which is refused so the key
        header is never sent on to another host), a reply that is not JSON
        (a proxy's login page). The message is safe to show and to log;
        the key travels in a header and is in neither the address nor the
        message.
        </exception>
        <remarks>
        This is transport only and knows nothing about intent. Callers
        such as _radarr_remove_movie say what the request is for.
        </remarks>
        """
        if not cfg["url"].lower().startswith(("http://", "https://")):
            raise RuntimeError("the address is not http or https")
        url = cfg["url"] + "/api/v3/" + path
        if query:
            url += "?" + urllib.parse.urlencode(query)
        req = urllib.request.Request(
            url, method=method,
            headers={"X-Api-Key": cfg["key"], "Accept": "application/json"})
        try:
            # no redirects: urllib would carry the key header to the new host
            with _JELLYFIN_OPENER.open(req, timeout=timeout or self.RADARR_TIMEOUT) as resp:
                body = resp.read()
        except urllib.error.HTTPError as exc:
            hint = ""
            if exc.code == 401:
                hint = ", API key refused"
            elif exc.code in (301, 302, 303, 307, 308):
                hint = ", the address redirects: enter the address it leads to"
            raise RuntimeError("HTTP %d%s" % (exc.code, hint))
        except ValueError:
            # http.client names a header value it refuses, and the key is a
            # header: a key with a control or non latin-1 character must
            # not come back in the message (UnicodeEncodeError included)
            raise RuntimeError("the address or key has characters Radarr cannot take")
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(
                str(getattr(exc, "reason", "") or exc) or exc.__class__.__name__)
        if not body.strip():
            return None
        try:
            return json.loads(body.decode("utf-8"))
        except ValueError:
            raise RuntimeError("the reply was not JSON, is the address right?")

    def _radarr_movies(self, cfg):
        """
        <summary>
        Every film Radarr manages, indexed by the ids a match is made on.
        </summary>
        <param name="cfg">The settings: url and key.</param>
        <returns>(by_tmdb, by_imdb): Radarr film records keyed by TMDB id (int) and by IMDb id (str).</returns>
        <exception cref="RuntimeError">The request failed or did not return a list of films.</exception>
        <remarks>One request for the whole run rather than one per film.</remarks>
        """
        rows = self._radarr_request(cfg, "GET", "movie")
        if not isinstance(rows, list):
            raise RuntimeError("the reply was not a list of films")
        by_tmdb, by_imdb = {}, {}
        for row in rows:
            if not isinstance(row, dict) or self._safe_int(row.get("id"), 0) <= 0:
                continue
            tmdb = self._safe_int(row.get("tmdbId"), 0)
            if tmdb > 0:
                by_tmdb[tmdb] = row
            imdb = str(row.get("imdbId") or "")
            if imdb.startswith("tt"):
                by_imdb[imdb] = row
        return by_tmdb, by_imdb

    def _radarr_remove_movie(self, cfg, movie):
        """
        <summary>
        Ask Radarr to remove one film, delete its files and exclude it
        from being added again, then check that it has gone.
        </summary>
        <param name="cfg">The settings: url and key.</param>
        <param name="movie">The film's record from _radarr_movies.</param>
        <returns>True when Radarr no longer lists the film afterwards.</returns>
        <exception cref="RuntimeError">The removal or the check after it failed.</exception>
        <remarks>
        Irreversible: the files are deleted from disk by Radarr. Never
        called in dry run, see _radarr_remove_list, and refuses on its own
        account as a second guard.
        </remarks>
        """
        if cfg["dry_run"]:
            raise RuntimeError("dry run is on, no removal is sent")
        rid = self._safe_int(movie.get("id"), 0)
        self._radarr_request(cfg, "DELETE", "movie/%d" % rid,
                             {"deleteFiles": "true",
                              "addImportExclusion": "true"})
        left = self._radarr_request(cfg, "GET", "movie",
                                    {"tmdbId": movie.get("tmdbId")})
        return not any(isinstance(row, dict)
                       and self._safe_int(row.get("id"), 0) == rid
                       for row in left or [])

    def _radarr_identify(self, it):
        """
        <summary>
        Work out which film a list item is, from Kodi's library, in a form
        Radarr can be searched for.
        </summary>
        <param name="it">A stored list item.</param>
        <returns>
        (film, reason): film is a dict with title (with its year), tmdb
        (int, 0 when unknown) and imdb ("" when unknown); when the item
        cannot be identified safely film is None and reason says why.
        </returns>
        <remarks>
        The item's library id is only trusted when the library still has
        the same file under it (or, for an item stored with no path, the
        same title), the test _list_item_localise applies to an import.
        imdbnumber is used only when it is an IMDb id; with a TMDB scraper
        it holds a bare number that could be either.
        </remarks>
        """
        if it["dbtype"] != "movie" or not it["dbid"]:
            return None, "skipped, not a film from the library"
        resp = _jsonrpc("VideoLibrary.GetMovieDetails", {
            "movieid": it["dbid"],
            "properties": ["title", "year", "file", "uniqueid", "imdbnumber"]})
        details = ((resp or {}).get("result") or {}).get("moviedetails") or {}
        if not details:
            return None, "skipped, the library no longer has this film"
        if it["file"]:
            if (details.get("file") or "") != it["file"]:
                return None, ("skipped, the library id now names a "
                              "different file")
        elif (details.get("label") or details.get("title") or "") != it["label"]:
            return None, "skipped, the library id now names a different film"
        unique = details.get("uniqueid") or {}
        tmdb = self._safe_int(unique.get("tmdb"), 0)
        imdb = str(unique.get("imdb") or "")
        if not imdb.startswith("tt"):
            imdb = str(details.get("imdbnumber") or "")
        if not imdb.startswith("tt"):
            imdb = ""
        if tmdb <= 0 and not imdb:
            return None, "skipped, the library has no TMDB or IMDb id for it"
        title = details.get("title") or it["label"]
        if details.get("year"):
            title += " (%s)" % details["year"]
        return {"title": title, "tmdb": max(tmdb, 0), "imdb": imdb}, ""

    def _radarr_remove_list(self):
        """
        <summary>
        The Remove from Radarr button: after a confirm, send every film on
        the selected list to Radarr to be removed, log each outcome and
        take the removed films off the list.
        </summary>
        <remarks>
        Dialog thread. Only acts on the list tied to Radarr, and only on
        items that were on it when the button was pressed. In dry run the
        same lookups are made and logged but nothing is removed anywhere.
        A film leaves the list only once Radarr has been seen to no longer
        hold it; skipped and failed films stay where they are. Kodi's own
        library is not touched: the entry goes at the next library clean.
        </remarks>
        """
        idx, lst = self._lists_selected()
        if not lst or not lst.get("radarr"):
            return
        cfg = dict(self._radarr_config())
        name = lst["name"]
        dry = cfg["dry_run"]
        heading = _L(31609) if dry else _L(31582)
        if not cfg["url"] or not cfg["key"]:
            self._lists_notify(_L(31598), True)
            return
        with self._lists_lock:
            items = list(lst["items"])
        films, skips = [], []   # (list item, identity), (label, reason)
        for it in items:
            film, reason = self._radarr_identify(it)
            if film is None:
                skips.append((it["label"], reason))
            else:
                films.append((it, film))
        skipped = len(skips)
        if not films:
            for label, reason in skips:
                self._radarr_log(cfg, name, label, reason)
            xbmcgui.Dialog().ok(heading, _L(31608) % name)
            return
        titles = [film["title"] for _it, film in films]
        shown = titles[:self.RADARR_CONFIRM_TITLES]
        if len(titles) > len(shown):
            shown.append(_L(31605) % (len(titles) - len(shown)))
        if dry:
            question = _L(31604) % "[CR]".join(shown)
        elif len(films) == 1:
            question = _L(31603) % "[CR]".join(shown)
        else:
            question = _L(31602) % (len(films), "[CR]".join(shown))
        if not xbmcgui.Dialog().yesno(heading, question):
            self._radarr_log(cfg, name, "", "cancelled at the confirm, "
                             "%d film(s) left alone" % len(films))
            return
        for label, reason in skips:
            self._radarr_log(cfg, name, label, reason)
        try:
            by_tmdb, by_imdb = self._radarr_movies(cfg)
        except RuntimeError as exc:
            self._radarr_log(cfg, name, "",
                             "failed, Radarr's film list could not be read: %s" % exc)
            self._lists_notify(_L(31597) % exc, True)
            return
        removed, failed, gone = 0, 0, []
        progress = xbmcgui.DialogProgress()
        progress.create(heading, "")
        try:
            for n, (it, film) in enumerate(films):
                if progress.iscanceled():
                    self._radarr_log(cfg, name, "", "stopped by hand, "
                                     "%d film(s) not reached" % (len(films) - n))
                    skipped += len(films) - n
                    break
                progress.update(int(100 * n / len(films)), film["title"])
                movie = by_tmdb.get(film["tmdb"]) if film["tmdb"] else None
                if movie is None and film["imdb"]:
                    movie = by_imdb.get(film["imdb"])
                ids = "tmdb %s, imdb %s" % (film["tmdb"] or "none",
                                            film["imdb"] or "none")
                if movie is None:
                    skipped += 1
                    self._radarr_log(cfg, name, film["title"],
                                     "skipped, Radarr does not have this film", ids)
                    continue
                ids += ", radarr id %s, %.1f GB on disk" % (
                    movie.get("id"),
                    self._safe_int(movie.get("sizeOnDisk"), 0) / 1073741824.0)
                if dry:
                    removed += 1
                    self._radarr_log(cfg, name, film["title"],
                                     "would be removed, files deleted and "
                                     "blocked from being added again", ids)
                    continue
                try:
                    confirmed = self._radarr_remove_movie(cfg, movie)
                except RuntimeError as exc:
                    failed += 1
                    self._radarr_log(cfg, name, film["title"],
                                     "failed: %s" % exc, ids)
                    continue
                if confirmed:
                    removed += 1
                    gone.append(it)
                    self._radarr_log(cfg, name, film["title"],
                                     "removed, files deleted and blocked "
                                     "from being added again", ids)
                else:
                    failed += 1
                    self._radarr_log(cfg, name, film["title"],
                                     "failed, Radarr accepted the removal "
                                     "but still lists the film", ids)
        finally:
            progress.close()
        if gone:
            with self._lists_lock:
                lst["items"] = [it for it in lst["items"]
                                if not any(it is done for done in gone)]
            self._lists_save()
        if dry:
            xbmcgui.Dialog().ok(heading, _L(31607) % (removed, skipped))
        else:
            xbmcgui.Dialog().ok(heading, _L(31606) % (removed, skipped, failed))

    def _radarr_ask_url(self):
        """<summary>Settings page: keyboard prompt for Radarr's address.</summary>
        <remarks>An empty answer leaves the address as it was; anything
        that is not http or https is refused with a toast.</remarks>"""
        cfg = self._radarr_config()
        url = xbmcgui.Dialog().input(_L(31593), cfg["url"],
                                     type=xbmcgui.INPUT_ALPHANUM).strip().rstrip("/")
        if not url or url == cfg["url"]:
            return
        if not url.lower().startswith(("http://", "https://")):
            self._lists_notify(_L(31595), True)
            return
        cfg["url"] = url
        self._radarr_save()

    def _radarr_ask_key(self):
        """<summary>Settings page: hidden keyboard prompt for Radarr's API
        key.</summary>
        <remarks>The stored key is never offered back as the default, so
        it cannot be read off the screen; an empty answer keeps it.</remarks>"""
        cfg = self._radarr_config()
        key = xbmcgui.Dialog().input(_L(31594), "", type=xbmcgui.INPUT_ALPHANUM,
                                     option=xbmcgui.ALPHANUM_HIDE_INPUT).strip()
        if not key:
            return
        cfg["key"] = key
        self._radarr_save()

    def _radarr_pick_list(self):
        """
        <summary>
        Settings page: choose which one list Remove from Radarr acts on,
        or none.
        </summary>
        <remarks>
        Exactly one list carries the flag. Its Remove Watched switch is
        left as it is: with that on, a film watched before the button is
        pressed has already left the list and is not removed.
        </remarks>
        """
        with self._lists_lock:
            names = [l["name"] for l in self._lists or []]
            current = next((i for i, l in enumerate(self._lists or [])
                            if l.get("radarr")), -1)
        choice = xbmcgui.Dialog().select(_L(31615), [_L(31588)] + names,
                                         preselect=current + 1)
        if choice < 0 or choice - 1 == current:
            return
        tied = ""
        with self._lists_lock:
            for i, l in enumerate(self._lists or []):
                # By name as well as position: the lists can change while
                # the picker is open.
                l["radarr"] = (i == choice - 1 and l["name"] == names[i])
                if l["radarr"]:
                    tied = l["name"]
        self._lists_save()
        _dlog("radarr: list tied: %s" % (tied or "none"))
        self._lists_notify(_L(31611) % tied if tied else _L(31612))

    def _radarr_toggle_dry_run(self):
        """<summary>Settings page: flip dry run, asking first before
        turning it off since removals are then real.</summary>"""
        cfg = self._radarr_config()
        if cfg["dry_run"] and not xbmcgui.Dialog().yesno(_L(31580), _L(31601)):
            return
        cfg["dry_run"] = not cfg["dry_run"]
        if self._radarr_save():
            self._lists_notify(_L(31613) if cfg["dry_run"] else _L(31614))

    def _radarr_test(self):
        """<summary>Settings page: ask Radarr for its status and say whether
        the address and key work. Reads only.</summary>"""
        ok, text = self._radarr_check()
        self._lists_notify(text, not ok)

    def _radarr_check(self, timeout=None):
        """
        <summary>Asks Radarr for its status: the work behind Test Connection.</summary>
        <param name="timeout">Seconds to wait, or None for RADARR_TIMEOUT.
        The browser page (WEB-SETTINGS) passes a shorter one.</param>
        <returns>(ok, text): whether the address and key work, and the
        words the TV shows for it, which never carry the key.</returns>
        """
        cfg = dict(self._radarr_config())
        if not cfg["url"] or not cfg["key"]:
            return False, _L(31598)
        try:
            # timeout only when given, so the TV's call is exactly as before
            extra = {"timeout": timeout} if timeout else {}
            status = self._radarr_request(cfg, "GET", "system/status", **extra)
            if not isinstance(status, dict) or not status.get("version"):
                raise RuntimeError("the reply was not Radarr's status")
        except RuntimeError as exc:
            return False, _L(31597) % exc
        return True, _L(31596) % status["version"]

    def _radarr_view_log(self):
        """<summary>Settings page: show the newest lines of the Radarr log,
        newest first.</summary>"""
        lines = []
        try:
            with open(xbmcvfs.translatePath(self.RADARR_LOG_FILE), "r",
                      encoding="utf-8") as fh:
                lines = [line.rstrip("\n") for line in fh if line.strip()]
        except OSError:
            lines = []
        if not lines:
            self._lists_notify(_L(31599))
            return
        lines = lines[-self.RADARR_LOG_VIEW_LINES:]
        lines.reverse()
        xbmcgui.Dialog().textviewer(_L(31600), "[CR][CR]".join(lines))

    # ---- Video nav: genre label + per-content default sort ----------------
    #
    # Both of these exist because the skin used to remember what the user
    # CLICKED rather than read what the container actually IS. Skin.String
    # (genre_active) was written by the genre picker and cleared on window
    # load, so any route that didn't go through those two points left the
    # label lying: navigate Movies -> pick a genre -> Back -> TV -> Movies
    # and the side menu still claimed a genre (or claimed "All" while the
    # list was still narrowed), because plain directory navigation is not
    # something the skin is ever told about.
    #
    # The fix is to stop storing an intention and start reporting the truth:
    # every tick, derive the genre from Container.FolderPath and publish it
    # as Window(home).Property(genre_active), which $VAR[GenreFilterLabel]
    # renders. Nothing can go stale because nothing is remembered.

    def update_video_nav_state(self):
        """
        <summary>
        Publish the real genre filter and apply the default sort.
        </summary>
        <remarks>
        Runs on the fast tick while a video window is up. Two jobs:

        * ``genre_active`` (Home window property) is recomputed from
          ``Container.FolderPath`` every tick, so the side menu's Genre label
          always matches the node actually on screen.
        * When the container moves to a new path, the user's default sort for
          that content type (Skin.String(default_sort_movies) /
          (default_sort_tvshows)) is applied a beat later, so landing on
          Movies or TV Shows always gives the same order however you got
          there.
        </remarks>
        """
        if not xbmc.getCondVisibility("Window.IsActive(videos)"):
            if self._nav_path is not None:
                self._nav_path = None
                self._nav_genre = None
                self._nav_sort_due = 0.0
                _set_home_property("genre_active", "")
            if self._genre_pick_state is not None:
                self._genre_pick_publish("")  # DECADE-GENRES: clear the slots
            return

        path = (xbmc.getInfoLabel("Container.FolderPath") or "").strip()
        genre = self._genre_for_path(path)
        if genre != self._nav_genre:
            self._nav_genre = genre
            _set_home_property("genre_active", genre)
        self._genre_pick_publish(path)
        # DECADE-GENRES-FIX: the first time a picker list shows, Kodi has not
        # always laid its rows out when the Genre button moves focus there, so
        # focus lands nowhere; put it on whichever list is showing once
        # nothing has it (the ticking one, or the plain one for the content).
        if (xbmc.getCondVisibility("Skin.HasSetting(genre_menu_open)")
                and not xbmc.getInfoLabel("System.CurrentControlId").strip()):
            for list_id in (9505, 9501, 9500):
                if xbmc.getCondVisibility("Control.IsVisible(%d)" % list_id):
                    xbmc.executebuiltin("SetFocus(%d)" % list_id)
                    break

        if path != self._nav_path:
            self._nav_path = path
            # Deferred: Container.Content() lags FolderPath by a frame or two
            # and a sort aimed at the wrong content type is silently dropped.
            self._nav_sort_due = time.time() + self.NAV_SORT_DELAY
        elif self._nav_sort_due and time.time() >= self._nav_sort_due:
            self._nav_sort_due = 0.0
            if not self._apply_default_sort():
                # No default to force here, so report the sort Kodi itself
                # remembered for this node instead of the last button pressed.
                self._sync_sort_active()

    GENRE_PICK_MAX = 120   # DECADE-GENRES: slots the GenrePickItems include provides

    def _genre_pick_publish(self, path):
        """
        <summary>Fill or clear the ticking genre picker's GenrePick.N.* slots.</summary>
        <param name="path">Container.FolderPath.</param>
        <remarks>
        DECADE-GENRES, item 33. Only while Skin.HasSetting(filter_extras) is
        on and a video window is up: the genres of the kind on screen, A to
        Z, each with Ticked "1" when it is in the node's genre rule. Filled
        before the picker opens, so the list already has rows when the Genre
        button moves focus into it (an empty list cannot take focus).
        Written only when that changes and cleared once when the window
        closes or the switch goes off, so a steady screen costs one condition
        read a tick. The names come from the genre map the Genre label
        already keeps, fetched off the loop.
        </remarks>
        """
        state = None
        if xbmc.getCondVisibility("Skin.HasSetting(filter_extras)") and path:
            dbtype = "tvshow" if (path or "").lower().startswith("videodb://tvshows") else "movie"
            self._start_genre_fetch(dbtype)
            names = sorted({n for (t, _gid), n in list(self._genre_names.items()) if t == dbtype},
                           key=lambda n: n.lower())[:self.GENRE_PICK_MAX]
            state = (tuple(names), tuple(sorted(self._genres_for_path(path))))
        if state == self._genre_pick_state:
            return
        used_before = len(self._genre_pick_state[0]) if self._genre_pick_state else 0
        self._genre_pick_state = state
        names, ticked = state if state else ((), ())
        win = _home_window()
        for i in range(max(len(names), used_before)):
            key = "GenrePick.%d." % (i + 1)
            if i < len(names):
                win.setProperty(key + "Label", names[i])
                win.setProperty(key + "Ticked", "1" if names[i] in ticked else "")
            else:
                win.clearProperty(key + "Label")
                win.clearProperty(key + "Ticked")

    def _genre_for_path(self, path):
        """
        <summary>
        Genre name for a videodb genre node, "" for anything else.
        </summary>
        <remarks>
        The id -> name map comes from VideoLibrary.GetGenres (fetched once per
        media type on a daemon thread, because a sleeping MySQL box must not
        stall the loop). Until it lands, Container.FolderName is used: Kodi
        labels a genre node with the genre, so it is right in practice, and
        the next tick replaces it with the authoritative value anyway.
        </remarks>
        """
        match = self.GENRE_PATH_RE.match(path or "")
        if not match:
            # An age filtered node carries its genre inside the playlist;
            # DECADE-GENRES: several, comma joined, for the label.
            return ", ".join(v for v in self._rule_from_path(path, "genre")[1] if v)
        dbtype = "movie" if match.group(1).lower() == "movies" else "tvshow"
        genre_id = int(match.group(2))
        # Ask for the list first, whether or not a name is already cached:
        # _start_genre_fetch is a no-op once the type has been pulled, and a
        # library event clears that mark so a renamed genre is picked up.
        # Returning early on a cached name meant the list was never pulled
        # again for an id it already knew.
        self._start_genre_fetch(dbtype)
        name = self._genre_names.get((dbtype, genre_id))
        if name:
            return name
        return (xbmc.getInfoLabel("Container.FolderName") or "").strip()

    def _start_genre_fetch(self, dbtype):
        """
        <summary>
        Pull the genre list for *dbtype* once, off the main loop.
        </summary>
        """
        if dbtype in self._genre_fetched:
            return
        if self._genre_thread is not None and self._genre_thread.is_alive():
            return
        if time.time() < self._genre_retry_at:
            return  # the last fetch failed; do not ask a sleeping database every tick
        self._genre_fetched.add(dbtype)
        self._genre_thread = threading.Thread(
            target=self._genre_fetch_worker, args=(dbtype,),
            name="functional-genres", daemon=True)
        self._genre_thread.start()

    def _genre_fetch_worker(self, dbtype):
        """
        <summary>
        Thread body: cache (dbtype, genreid) -> label for genre labelling.
        </summary>
        """
        try:
            # _result_rows raises when the call itself failed. _jsonrpc
            # swallows its own errors, so without that the except below
            # could never run and one failed fetch stuck the label on the
            # folder name until the next library event.
            rows = _result_rows(
                _jsonrpc("VideoLibrary.GetGenres", {"type": dbtype}), "genres")
            fresh = {}
            for row in rows:
                gid = row.get("genreid")
                label = (row.get("label") or "").strip()
                if gid is not None and label:
                    fresh[(dbtype, int(gid))] = label
            # DECADE-GENRES-FIX: replace this kind's names, so a genre gone
            # from the library leaves the ticking picker too.
            for key in [k for k in self._genre_names if k[0] == dbtype]:
                del self._genre_names[key]
            self._genre_names.update(fresh)
            _dlog("genres: cached {0} {1} genres".format(len(rows), dbtype))
        except Exception:  # noqa: BLE001
            # Allow a later retry rather than being stuck on FolderName.
            self._genre_fetched.discard(dbtype)
            self._genre_retry_at = time.time() + 30
            _dlog("genre fetch failed:\n{0}".format(traceback.format_exc()),
                  xbmc.LOGERROR)

    def _apply_default_sort(self):
        """
        <summary>
        Force the user's default sort for the content now in the container.
        </summary>
        <remarks>
        No-op unless the container holds movies or TV shows and the matching
        Skin.String names a sort we know. Direction goes through the existing
        sort_want channel (see update_sort_direction) rather than being read
        and toggled here, for the same stale-state reason.
        </remarks>
        <returns>True when a default sort was applied, False when there was none to apply.</returns>
        """
        if xbmc.getCondVisibility("Container.Content(movies)"):
            key = "movies"
        elif xbmc.getCondVisibility("Container.Content(tvshows)"):
            key = "tvshows"
        else:
            return False
        want = xbmc.getInfoLabel(
            "Skin.String(default_sort_{0})".format(key)).strip().lower()
        if want not in self.SORT_METHOD_IDS:
            return False  # unset or "kodi" = leave Kodi's own remembered sort alone
        direction = xbmc.getInfoLabel(
            "Skin.String(default_sort_{0}_dir)".format(key)).strip().lower()
        if direction not in ("asc", "desc"):
            direction = self.SORT_NATURAL_DIR[want]
        xbmc.executebuiltin("Container.SetSortMethod({0})".format(
            self.SORT_METHOD_IDS[want]))
        # Keep the fast-scroll badge's idea of the sort in step, it is the
        # other thing that used to drift once navigation got involved.
        _set_skin_string("sort_active", want)
        _set_skin_string("sort_want", direction)
        _dlog("nav: default sort for {0} = {1} {2}".format(key, want, direction))
        return True

    # ---- Settings backup and restore --------------------------------------
    #
    # Kodi keeps skin settings in one file, settings.xml in the skin's
    # addon_data folder, and nothing in Kodi backs it up: a profile wipe, a
    # bad restore or a fat-fingered "reset skin settings" takes the lot.
    #
    # The snapshot is a straight copy of that file, refreshed whenever Kodi
    # writes it, so the backup keeps itself current with no user action.
    # WORTH KNOWING: Kodi decides when settings.xml is flushed to disk (it is
    # written on skin unload, and on its own schedule), so a snapshot can be
    # a little behind the live values. "Back Up Now" copies whatever is on
    # disk at that moment, it cannot force Kodi to flush first.
    #
    # Restore does NOT copy the file back. Kodi holds skin settings in memory
    # and writes them out later, so an overwritten file would simply be
    # clobbered by the running skin. Instead the backup is parsed and each
    # setting re-applied through the Skin.SetString / Skin.SetBool builtins,
    # which is what the running skin actually reads.

    # Never restored: transient UI state (menus that happen to be open) and
    # the full-buffer restore strings, which describe a playback that ended
    # long ago and would have the service "restore" stale cache settings.
    BACKUP_SKIP_KEYS = frozenset((
        # PHONE-KEYBOARD: the page token, made afresh when the switch goes on,
        # never carried into a snapshot or put back by a restore
        "phone_token",
        # WEB-SETTINGS: a restore never opens the settings page on the network
        "web_settings",
        "settings_reload", "settings_category",
        "settings_backup_when",  # describes the snapshot, not the settings
        "filter_menu_open", "genre_menu_open", "sort_menu_open",
        "view_menu_open", "left_menu_open", "layout_adjust",
        "genre_active", "sort_active", "sort_want",
        "cache_mem_restore", "cache_mode_restore", "cache_rf_restore",
        # Readouts the service publishes, not choices the user made. Writing
        # a backup's library counts back would put last month's numbers on
        # the Home screen until the next stats refresh caught up.
        "cache_mem_label", "cache_rf_label", "cache_mode_label",
    ))
    # Same reasoning, by prefix: stat_movies_total, stat_episodes_total, ...
    BACKUP_SKIP_PREFIXES = ("stat_",)
    # Command channels, by suffix. Every channel the skin sets and this
    # service consumes ends in _command or _run (bg_command, cast_run,
    # sleep_command and so on). They were once listed by name above and
    # the list drifted: it named cast_command, which nothing reads, and
    # missed every channel added after it. Kodi flushes settings.xml on
    # its own schedule, so a snapshot can hold a channel set a moment
    # before the flush, and a restore that wrote it back would run that
    # command on the next tick. Matching the suffix also covers channels
    # that do not exist yet.
    BACKUP_SKIP_SUFFIXES = ("_command", "_run")

    def update_settings_backup(self):
        """
        <summary>
        Keep the rolling snapshot of settings.xml current.
        </summary>
        <remarks>
        Slow tick. Stats the file at most every BACKUP_CHECK_SECS and looks
        at it only when the mtime has moved; the copy itself happens only
        when the content differs from the snapshot (see _backup_worker), so
        a quiet box does one stat every twenty seconds and nothing else.
        </remarks>
        """
        now = time.time()
        if (now - self._backup_last_check) < self.BACKUP_CHECK_SECS:
            return
        self._backup_last_check = now
        try:
            mtime = os.path.getmtime(xbmcvfs.translatePath(self.SETTINGS_FILE))
        except OSError:
            return  # no settings file yet: nothing to back up
        if not self._backup_age_published:
            # Once per service start: tell the settings page a snapshot
            # exists. The Restore button is enabled by this string alone,
            # and it used to be written only after a successful copy, so
            # after a settings reset (which blanks it with everything else)
            # Restore stayed greyed out exactly when it was needed.
            self._backup_age_published = True
            self._publish_backup_age()
        if mtime == self._backup_mtime:
            return
        self._backup_mtime = mtime
        self._start_backup(announce=False)

    def update_settings_command(self):
        """
        <summary>
        Watch Skin.String(settings_command): "backup", "restore" or
        "exportlog" (LOG-EXPORT, item 27).
        </summary>
        <remarks>
        Both run on a daemon thread: restore puts a confirmation dialog up
        and a blocking dialog must never sit on the polling loop.
        </remarks>
        """
        cmd = self._take_command("settings_command", lower=True)
        if not cmd:
            return
        if cmd == "backup":
            self._backup_mtime = -1.0  # force the next auto-check to re-copy too
            self._start_backup(announce=True)
        elif cmd == "restore":
            self._spawn_dialog(self._restore_worker)
        elif cmd == "exportlog":
            self._spawn_dialog(self._export_log_worker)

    def _start_backup(self, announce):
        """
        <summary>
        Copy settings.xml to the backup folder, off the main loop.
        </summary>
        <param name="announce">show a notification when done (the manual button).</param>
        <remarks>
        One copy at a time: a request made while a copy is still running is
        dropped, and the next change of settings.xml asks again.
        </remarks>
        """
        if self._backup_thread is not None and self._backup_thread.is_alive():
            return
        self._backup_thread = threading.Thread(
            target=self._backup_worker, args=(announce,),
            name="functional-backup", daemon=True)
        self._backup_thread.start()

    def _backup_path(self):
        """
        <summary>
        Full local path of the snapshot file.
        </summary>
        """
        return os.path.join(xbmcvfs.translatePath(self.BACKUP_DIR),
                            self.BACKUP_NAME)

    def _backup_worker(self, announce):
        """
        <summary>
        Thread body: copy the settings file and publish its age.
        </summary>
        """
        try:
            source = xbmcvfs.translatePath(self.SETTINGS_FILE)
            with open(source, "rb") as fh:
                data = fh.read()
            if not data.strip():
                _dlog("backup: settings.xml is empty, not overwriting the "
                      "snapshot", xbmc.LOGWARNING)
                return
            target = self._backup_path()
            wiped = self._looks_like_a_wipe(data)
            if not announce and wiped:
                # One rolling snapshot is only a backup if the event it
                # protects against can't overwrite it. A settings reset
                # rewrites settings.xml, and the automatic snapshot would
                # cheerfully copy the wreckage over the good copy seconds
                # later. "Back Up Now" is never blocked, so a deliberate
                # cull is still one button away.
                _dlog("backup: settings.xml lost most of its choices, "
                      "keeping the previous snapshot", xbmc.LOGWARNING)
                # The reset blanked the string that enables Restore too.
                self._publish_backup_age()
                return
            if not announce and self._same_settings(data, target):
                # Nothing but the snapshot's own timestamp has changed.
                # Every snapshot used to end by writing that timestamp into
                # a skin string, which made Kodi rewrite settings.xml, which
                # moved its mtime, which triggered the next snapshot: two
                # files rewritten every twenty seconds for ever on an idle
                # box.
                return
            folder = xbmcvfs.translatePath(self.BACKUP_DIR)
            if not os.path.isdir(folder):
                os.makedirs(folder, exist_ok=True)
            if announce and wiped and os.path.isfile(target):
                # Back Up Now over a snapshot that holds far more than the
                # live settings do. The button is allowed to do that, but
                # the fuller snapshot is the only copy of those choices, so
                # it is kept under another name rather than destroyed.
                os.replace(target, target + self.BACKUP_KEPT_SUFFIX)
                _dlog("backup: the fuller snapshot was kept as {0}".format(
                    os.path.basename(target + self.BACKUP_KEPT_SUFFIX)),
                    xbmc.LOGWARNING)
            # Write beside the target and rename: a snapshot interrupted
            # half-written is worse than no snapshot at all.
            temp = target + ".part"
            with open(temp, "wb") as fh:
                fh.write(data)
            os.replace(temp, target)
            self._publish_backup_age()
            _dlog("backup: snapshot written, {0} bytes".format(len(data)))
            if announce:
                xbmcgui.Dialog().notification(
                    _L(31000), _L(31366),
                    xbmcgui.NOTIFICATION_INFO, 3000)
        except Exception:  # noqa: BLE001
            _dlog("backup failed:\n{0}".format(traceback.format_exc()),
                  xbmc.LOGERROR)
            if announce:
                xbmcgui.Dialog().notification(
                    _L(31000), _L(31367),
                    xbmcgui.NOTIFICATION_WARNING, 4000)

    # Below this many stored choices there is nothing worth protecting, and
    # the ratio test would fire on a brand-new profile legitimately growing.
    WIPE_GUARD_MIN = 4
    # Appended to the snapshot's name for the copy kept when Back Up Now
    # replaces a snapshot that held far more, see _backup_worker.
    BACKUP_KEPT_SUFFIX = ".before-reset"
    # Seeded by the service itself at start, so present again straight after
    # a reset and no evidence of anything the user chose.
    WIPE_IGNORE_KEYS = frozenset(("infobar_clearance_top", "infobar_clearance_bottom"))
    _BACKUP_WHEN_RE = re.compile(
        rb'<setting id="settings_backup_when"[^>]*?(?:/>|>[^<]*</setting>)')

    @classmethod
    def _count_choices(cls, data):
        """
        <summary>
        How many settings in a settings.xml hold something the user chose.
        </summary>
        <param name="data">The file's raw bytes.</param>
        <returns>The count, or None when the bytes do not parse as XML.</returns>
        <remarks>
        A choice is a string with text in it or a bool that is true, on a
        key that a restore would put back (the same skip lists as
        _read_backup, plus WIPE_IGNORE_KEYS). Counting entries, as this used
        to, cannot see a reset at all: Kodi blanks every value in place and
        keeps every entry, so a wiped file has exactly as many entries as a
        full one. Readouts the service republishes within seconds of a reset
        (the library figures, the cache labels) are left out for the same
        reason; they would make a wiped file look lived in.
        </remarks>
        """
        try:
            root = ET.fromstring(data)
        except ET.ParseError:
            return None
        count = 0
        for node in root.findall("setting"):
            key = (node.get("id") or "").strip()
            if (not key or key in cls.BACKUP_SKIP_KEYS
                    or key in cls.WIPE_IGNORE_KEYS
                    or key.startswith(cls.BACKUP_SKIP_PREFIXES)
                    or key.endswith(cls.BACKUP_SKIP_SUFFIXES)):
                continue
            value = (node.text or "").strip()
            if (node.get("type") or "").strip() == "bool":
                count += value.lower() == "true"
            else:
                count += bool(value)
        return count

    def _looks_like_a_wipe(self, data):
        """
        <summary>
        True if *data* has lost most of the choices the snapshot holds.
        </summary>
        <param name="data">the raw bytes just read from settings.xml.</param>
        <returns>True when the snapshot should not be replaced automatically.</returns>
        <remarks>
        The signature of a reset is "held 40 choices, now holds 2", not "held
        40, now holds 38". A settings file that does not parse is treated as
        a wipe as well: Kodi may be part way through writing it, and the
        next change of mtime gives another chance.
        </remarks>
        """
        try:
            with open(self._backup_path(), "rb") as fh:
                stored = self._count_choices(fh.read())
        except OSError:
            return False  # no snapshot yet: anything is an improvement
        if stored is None or stored < self.WIPE_GUARD_MIN:
            return False
        live = self._count_choices(data)
        return live is None or live * 2 < stored

    @classmethod
    def _same_settings(cls, data, snapshot_path):
        """
        <summary>
        True when settings.xml matches the snapshot apart from the entry
        that records when the snapshot was taken.
        </summary>
        <param name="data">The raw bytes just read from settings.xml.</param>
        <param name="snapshot_path">Filesystem path of the snapshot.</param>
        <returns>False when they differ or there is no snapshot to compare with.</returns>
        """
        try:
            with open(snapshot_path, "rb") as fh:
                stored = fh.read()
        except OSError:
            return False
        return (cls._BACKUP_WHEN_RE.sub(b"", data)
                == cls._BACKUP_WHEN_RE.sub(b"", stored))

    def _publish_backup_age(self):
        """
        <summary>
        Mirror the snapshot's timestamp into a skin string for the UI.
        </summary>
        """
        try:
            stamp = os.path.getmtime(self._backup_path())
        except OSError:
            _set_skin_string("settings_backup_when", "")
            return
        _set_skin_string("settings_backup_when",
                         time.strftime("%d/%m/%Y %H:%M", time.localtime(stamp)))

    @classmethod
    def _read_backup(cls, path):
        """
        <summary>
        Parse a snapshot into [(key, type, value), ...], skipping the
        transient keys in BACKUP_SKIP_KEYS, BACKUP_SKIP_PREFIXES and
        BACKUP_SKIP_SUFFIXES.
        </summary>
        """
        tree = ET.parse(path)
        out = []
        for node in tree.getroot().findall("setting"):
            key = (node.get("id") or "").strip()
            if (not key or key in cls.BACKUP_SKIP_KEYS
                    or key.startswith(cls.BACKUP_SKIP_PREFIXES)
                    or key.endswith(cls.BACKUP_SKIP_SUFFIXES)):
                continue
            out.append((key, (node.get("type") or "string").strip(),
                        node.text or ""))
        return out

    # LOG-EXPORT (roadmap item 27)
    LOG_SOURCE = "special://logpath/kodi.log"
    LOG_SOURCE_OLD = "special://logpath/kodi.old.log"
    LOG_EXPORT_NAME = "kodi-sanitised-{0}.log"
    # host or login names that are ordinary words in a Kodi log
    LOG_COMMON_NAMES = frozenset(("kodi", "root", "user", "admin", "media", "home", "tv", "box", "pi", "server",
                                  "local", "localhost", "linux", "android", "osmc", "libreelec", "coreelec",
                                  "htpc", "player", "lounge", "living", "room"))
    LOG_EXPORT_MAX = 64 * 1024 * 1024

    def _export_log_worker(self, folder=""):
        """
        <summary>
        Dialog slot: write a sanitised copy of kodi.log to a folder the
        viewer picks, and say what was taken out.
        </summary>
        <param name="folder">Destination; empty asks with Kodi's writable folder browser.</param>
        <remarks>
        A file where the viewer chose, never an upload (gold rule 1): a
        destination with a scheme other than special:// is a share or a
        server, so it is asked about first. The log is
        read through xbmcvfs from special://logpath, scrubbed by scrub_log
        with the machine's host name and login name added to the words to
        remove (unless either is an ordinary word such as kodi), and written
        through xbmcvfs, a False from the write counted as a failure, so any share Kodi can write to
        is a valid destination. The copy opens with a header saying when it
        was made and how many of each kind of thing were removed, so the
        reader knows the file was treated. The counts go to a toast under
        its own heading and to the skin log too; the folder is named in the toast only, never in
        the log. Any failure is a toast and a log line, never raised.

        When the viewer is asked for the folder and Kodi kept the log of
        its previous run, they are asked which of the two to copy. A toast
        says the work has started, since a large log takes a while on a
        small box. A log longer than LOG_EXPORT_MAX gives its newest part,
        see _export_read.
        </remarks>
        """
        asked = not folder
        if asked:
            folder = xbmcgui.Dialog().browse(3, _L(32030), "files")
        if not folder:
            return
        if not folder.endswith(("/", "\\")):
            folder += "/"
        if re.match(r"(?i)(?!special://)[a-z][a-z0-9+.-]*://", folder):
            # a network share or a server: the copy would leave this box
            if not xbmcgui.Dialog().yesno(_L(32029), _L(32034)):
                return
        source = self.LOG_SOURCE
        if asked and xbmcvfs.exists(self.LOG_SOURCE_OLD):
            # after a crash the log worth sending is the one before this start
            pick = xbmcgui.Dialog().select(_L(32029), ["kodi.log", "kodi.old.log"])
            if pick < 0:
                return
            if pick == 1:
                source = self.LOG_SOURCE_OLD
        # a large log takes a while on a small box: say so before the wait
        self._export_started()
        try:
            with xbmcvfs.File(source) as fh:
                raw = self._export_read(fh)
        except Exception:  # noqa: BLE001
            _dlog("log export: the log could not be read:\n{0}".format(traceback.format_exc()), xbmc.LOGWARNING)
            self._export_notify(_L(32032), error=True)
            return
        # the host name and the login, whole; a box called kodi or run as
        # kodi keeps the word, or the copy would be useless (LOG_COMMON_NAMES)
        names = []
        try:
            names.append(socket.gethostname())
        except OSError:
            pass
        for key in ("USER", "USERNAME", "LOGNAME"):
            names.append(os.environ.get(key, ""))
        names = [n for n in names if n and n.lower() not in self.LOG_COMMON_NAMES]
        text, counts = scrub_log(raw.decode("utf-8", "replace"), names)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        head = (_L(32033).format(time.strftime("%d/%m/%Y %H:%M"), counts["address"], counts["host"],
                                 counts["path"], counts["name"], counts["key"], counts["id"]) + "\n\n")
        dest = folder + self.LOG_EXPORT_NAME.format(stamp)
        try:
            with xbmcvfs.File(dest, "w") as fh:
                written = fh.write((head + text).encode("utf-8"))
            if written is False:
                raise OSError("short write")
        except Exception:  # noqa: BLE001
            # the class only: a failure message could name the destination
            _dlog("log export: the copy could not be written ({0})".format(sys.exc_info()[0].__name__), xbmc.LOGWARNING)
            self._export_notify(_L(32032), error=True)
            return
        removed = sum(counts.values())
        _dlog("log export: {0} lines written, {1} things removed ({2})".format(
            text.count("\n"), removed, ", ".join("{0} {1}".format(v, k) for k, v in counts.items() if v)))
        self._export_notify(_L(32031).format(removed))

    @staticmethod
    def _export_started():
        """
        <summary>A toast saying the export is under way, in Kodi's own "Please wait" words.</summary>
        <remarks>Apart from _export_notify, which carries the one outcome
        of an export: this is not an outcome. Kodi's string 20186, so no
        skin string is spent on it.</remarks>
        """
        xbmcgui.Dialog().notification(_L(32029), xbmc.getLocalizedString(20186), xbmcgui.NOTIFICATION_INFO, 2000)

    @classmethod
    def _export_read(cls, fh):
        """
        <summary>The bytes of an open log to scrub: all of it, or its newest LOG_EXPORT_MAX bytes.</summary>
        <param name="fh">The log, open for reading through xbmcvfs.</param>
        <returns>The bytes read. When the log is longer than LOG_EXPORT_MAX
        the read starts that far from the end, at the next whole line, and
        the bytes open with a line saying the older part was left out.</returns>
        <remarks>The newest lines are the ones a fault report needs, so
        they are the ones kept. A file object that cannot report a size or
        seek is read from its start, as before.</remarks>
        """
        try:
            size = int(fh.size())
        except (AttributeError, TypeError, ValueError):
            size = 0
        if size <= cls.LOG_EXPORT_MAX:
            return bytes(fh.readBytes(cls.LOG_EXPORT_MAX))
        fh.seek(size - cls.LOG_EXPORT_MAX, 0)
        raw = bytes(fh.readBytes(cls.LOG_EXPORT_MAX))
        start = raw.find(b"\n") + 1
        return LOG_CUT.encode("ascii") + b" " + str(size - cls.LOG_EXPORT_MAX + start).encode("ascii") + b" bytes\n" + raw[start:]

    @staticmethod
    def _export_notify(text, error=False):
        """
        <summary>A short toast from Export Log, under its own heading.</summary>
        <param name="text">Message.</param>
        <param name="error">True for the error icon, otherwise the info icon.</param>
        """
        xbmcgui.Dialog().notification(
            _L(32029), text,
            xbmcgui.NOTIFICATION_ERROR if error else xbmcgui.NOTIFICATION_INFO,
            3500)

    def _restore_worker(self):
        """
        <summary>
        Confirm, then re-apply every setting in the snapshot.
        </summary>
        <remarks>
        Applied through the builtins rather than by copying the file back:
        the running skin holds its settings in memory and would overwrite a
        swapped file on its next save.
        </remarks>
        """
        path = self._backup_path()
        if not os.path.isfile(path):
            xbmcgui.Dialog().ok(_L(31000),
                                _L(31368))
            return
        try:
            entries = self._read_backup(path)
        except Exception:  # noqa: BLE001
            _dlog("restore: unreadable backup:\n{0}".format(
                traceback.format_exc()), xbmc.LOGERROR)
            xbmcgui.Dialog().ok(_L(31000),
                                _L(31369))
            return
        if not entries:
            xbmcgui.Dialog().ok(_L(31000),
                                _L(31370))
            return
        when = xbmc.getInfoLabel("Skin.String(settings_backup_when)")
        if not xbmcgui.Dialog().yesno(
                _L(31371),
                _L(31372).format(
                    len(entries), when or _L(31373))):
            return
        for key, kind, value in entries:
            value = value.strip()
            if kind == "bool":
                if value.lower() == "true":
                    xbmc.executebuiltin("Skin.SetBool({0})".format(key))
                else:
                    _reset_skin_string(key)
            elif value:
                _set_skin_string(key, value)
            else:
                _reset_skin_string(key)
        _dlog("restore: re-applied {0} settings from {1}".format(
            len(entries), path))
        xbmcgui.Dialog().notification(
            _L(31000), _L(31374).format(len(entries)),
            xbmcgui.NOTIFICATION_INFO, 3000)
        # The reload is what makes load-time includes (OSD position, colours)
        # pick the restored values up.
        xbmc.sleep(500)
        xbmc.executebuiltin("ReloadSkin()")

    def update_sort_direction(self):
        """
        <summary>
        Apply a deferred sort-direction request from the library side menu.
        </summary>
        <remarks>
        The menu buttons can't reliably force a direction inline: reading
        Container.SortDirection in the same click as SetSortMethod sees stale
        state, so a conditional toggle sometimes lands the wrong way (e.g.
        switching from Date Added back to Title left it Z->A). Instead the
        button sets Skin.String(sort_want)=asc|desc and we honour it here, a
        tick later, once the container's new sort has settled, so the
        direction read is accurate.
        </remarks>
        """
        want = xbmc.getInfoLabel("Skin.String(sort_want)").strip().lower()
        if not want:
            self._sort_want_ticks = 0
            return
        # Only meddle while the video library window is up, so we never nudge
        # some other window's container.
        if not xbmc.getCondVisibility("Window.IsVisible(videos)"):
            _reset_skin_string("sort_want")
            return
        # Did the node take the sort the button asked for? Not every node
        # offers every method (a season list has one), and Kodi ignores a
        # SetSortMethod it does not offer. The direction used to be applied
        # regardless, so choosing Year in a season left the order as it was
        # and silently reversed it. Give the container a few ticks to settle
        # before deciding, then put sort_active back to the truth and leave
        # the direction alone.
        active = xbmc.getInfoLabel("Skin.String(sort_active)").strip().lower()
        expected = self.SORT_METHOD_IDS.get(active)
        if expected is not None and not xbmc.getCondVisibility(
                "Container.SortMethod({0})".format(expected)):
            self._sort_want_ticks += 1
            if self._sort_want_ticks < self.SORT_SETTLE_TICKS:
                return
            self._sort_want_ticks = 0
            _dlog("sort: this node did not take {0!r}, direction left alone".format(active))
            self._sync_sort_active()
            _reset_skin_string("sort_want")
            return
        self._sort_want_ticks = 0
        if want == "desc" and xbmc.getCondVisibility("Container.SortDirection(ascending)"):
            xbmc.executebuiltin("Container.SetSortDirection")
        elif want == "asc" and xbmc.getCondVisibility("Container.SortDirection(descending)"):
            xbmc.executebuiltin("Container.SetSortDirection")
        _reset_skin_string("sort_want")

    SORT_SETTLE_TICKS = 3  # fast ticks to wait for a new sort method to show

    def _sync_sort_active(self):
        """
        <summary>
        Make Skin.String(sort_active) name the sort the container on screen
        is really using.
        </summary>
        <remarks>
        sort_active is one string for every node, written by the Sort
        buttons, while Kodi remembers a sort per node. Sort Movies by Year,
        open TV Shows (still by title) and the fast scroll badge showed
        years over an A to Z list. Called after every path change and after
        a rejected sort. When the container uses a method the side menu has
        no button for, the string is left as it is.
        </remarks>
        """
        for name, method_id in self.SORT_METHOD_IDS.items():
            if xbmc.getCondVisibility("Container.SortMethod({0})".format(method_id)):
                if xbmc.getInfoLabel("Skin.String(sort_active)").strip().lower() != name:
                    _set_skin_string("sort_active", name)
                return

    # ---- Layout command handler ----------------------------------------

    @staticmethod
    def _safe_int(text, default):
        """
        <summary>
        Parse an integer leniently.
        </summary>
        <param name="text">Anything; it is stringified and stripped first.</param>
        <param name="default">Returned when text is not an integer.</param>
        <returns>The integer, or default.</returns>
        """
        try:
            return int(str(text).strip())
        except (TypeError, ValueError):
            return default

    _LAYOUT_COMMAND_KEY = {
        "top_inc":    ("infobar_clearance_top",    +1),
        "top_dec":    ("infobar_clearance_top",    -1),
        "bottom_inc": ("infobar_clearance_bottom", +1),
        "bottom_dec": ("infobar_clearance_bottom", -1),
    }

    def normalize_clearance(self):
        """
        <summary>
        Keep the clearance strings on the 10px grid, 0..LAYOUT_MAX_PX.
        The "tap to type" button (Skin.SetNumeric) accepts any integer, but
        ClearanceAnimations only has a slide per multiple of LAYOUT_STEP_PX:
        an off-grid value matches no animation and the panel snaps to 0, and
        the +/- buttons would then step 145 -> 155 -> ... forever. Runs on the
        slow tick; only writes when something actually needs changing.
        </summary>
        """
        for key in ("infobar_clearance_top", "infobar_clearance_bottom"):
            raw = xbmc.getInfoLabel("Skin.String({0})".format(key))
            if not raw:
                continue  # _bootstrap_layout_defaults seeds empties
            value = self._safe_int(raw, None)
            if value is None:
                fixed = self.LAYOUT_DEFAULT_PX
            else:
                step = self.LAYOUT_STEP_PX
                fixed = int(round(value / float(step))) * step
                fixed = max(0, min(self.LAYOUT_MAX_PX, fixed))
            if str(fixed) != raw.strip():
                xbmc.executebuiltin("Skin.SetString({0},{1})".format(key, fixed))
                _dlog("layout: {0} {1!r} -> {2}".format(key, raw, fixed))

    def update_layout_command(self):
        """
        <summary>
        Apply ± LAYOUT_STEP_PX to whichever clearance string the +/- buttons
        flagged via Skin.String(layout_command). Clamped to 0..LAYOUT_MAX_PX.
        </summary>
        """
        cmd = self._take_command("layout_command")
        if not cmd:
            return

        if cmd not in self._LAYOUT_COMMAND_KEY:
            return
        key, sign = self._LAYOUT_COMMAND_KEY[cmd]

        current = self._safe_int(
            xbmc.getInfoLabel("Skin.String({0})".format(key)),
            self.LAYOUT_DEFAULT_PX,
        )
        new_val = current + sign * self.LAYOUT_STEP_PX
        new_val = max(0, min(self.LAYOUT_MAX_PX, new_val))

        if new_val != current:
            xbmc.executebuiltin("Skin.SetString({0},{1})".format(key, new_val))
            # Panel position picks up the change live via the
            # ClearanceAnimations include applied to the wrapping group:
            # one conditional slide animation per discrete value activates
            # as soon as String.IsEqual matches. No window reload needed.

    # ---- Sleep timer ----------------------------------------------------

    # Seeded into the hours-and-minutes prompt until the user has set one.
    SLEEP_DEFAULT_HHMM = "01:00"
    SLEEP_EPISODES_DEFAULT = 2
    # How long before power off the one warning toast appears.
    SLEEP_WARN_SECS = 60
    # LISTS-TIME-SLEEP: the warning after the queue's last item ends by
    # itself; the box powers down at its end only if it ran undisturbed.
    SLEEP_QUEUE_GRACE_SECS = 10
    # LISTS-TIME-SLEEP-WAIT: how long a yes waits for the queue's first item
    # to start before it gives up, and how often it looks.
    SLEEP_QUEUE_START_SECS = 30
    SLEEP_QUEUE_START_STEP = 0.5

    START_BADGE_SECS = 6.0   # how long the start of film badge stays up

    def update_start_badge(self):
        """
        <summary>
        START-BADGE, item 18 (07/11/2026): raise the start of film badge for
        START_BADGE_SECS after a video starts, then take it down.
        </summary>
        <remarks>
        Window(home).Property(start_badge) is the whole contract with the XML
        (the custom dialog Custom_1155_StartBadge.xml, which Kodi opens and
        closes by its window level visible conditions): "1" while the badge
        is up, empty otherwise. What the badge says (display mode,
        resolution, age rating) is read by the XML from VideoPlayer.*
        itself, so this method owns only the timing. That is the pattern the
        next timed overlays reuse: a property the service raises and clears,
        and a dialog of its own to show it. A group inside VideoFullScreen.xml
        was tried first and never drew, although Kodi reported it visible.

        Player.OnAVStart arrives on the notification thread, which only sets
        _badge_pending; the work happens here, on the loop. The badge is raised
        only with Show Start Badge on, and only for video that is not live
        TV, where every change of channel is a new start. A start that is
        turned away takes down a badge already up, since what it would now
        describe is the new start. It also comes down early when playback
        stops, when the video gives way to something else or when the switch
        is turned off, and run() clears the property after its start grace,
        so a "1" left by a service that stopped mid badge never outlives it.
        Fast tick: one flag and one clock read unless the badge is up.
        </remarks>
        """
        if self._badge_pending:
            self._badge_pending = False
            if xbmc.getCondVisibility("Skin.HasSetting(show_start_badge) + Player.HasVideo + !VideoPlayer.Content(livetv)"):
                self._badge_until = time.monotonic() + self.START_BADGE_SECS
                _set_home_property("start_badge", "1")
                return
            if self._badge_until is not None:
                self._badge_until = None
                _set_home_property("start_badge", "")
                return
        if self._badge_until is None:
            return
        if (time.monotonic() >= self._badge_until
                or not xbmc.getCondVisibility("Skin.HasSetting(show_start_badge) + Player.HasVideo")):
            self._badge_until = None
            _set_home_property("start_badge", "")

    # NEXT-CARD, item 17 phase E1: the dialog the service opens, its one
    # button, and the Kodi action ids that hide it.
    NEXT_CARD_XML = "script-functional-nextcard.xml"
    NEXT_CARD_PLAY_ID = 9351
    NEXT_CARD_LOOKUP_MAX = 200   # episodes read per show from the season playing on
    _ACTION_BACK = (10, 92)      # ACTION_PREVIOUS_MENU, ACTION_NAV_BACK

    def update_next_card(self):
        """
        <summary>
        NEXT-CARD, item 17 phase E1 (08/11/2026): put the next episode card
        up near the end of an episode and take it down when it is done with.
        </summary>
        <remarks>
        Skin.String(next_card) is the switch and the rule: empty is off,
        "unwatched" offers the first unwatched regular episode after the one
        playing (the Next Up rule) and "inorder" simply the next one.
        Player.OnAVStart arrives on the notification thread, which only sets
        _card_pending; here, on the loop, a start of a library episode
        (VideoPlayer.TvShowDBID, which Jellyfin paths carry; their
        VideoPlayer.DBTYPE is empty) starts a lookup on a daemon thread, and
        each start bumps _card_gen so a lookup or a card from an earlier
        start is dropped. Live TV, specials and anything not in the library
        get no card.

        When the card goes up is worked out once per start, from the runtime
        and Player.Chapters (see next_card_at), and only once both are known.
        It goes up only over the fullscreen video with nothing else open, so
        a viewer in the OSD or a menu is never interrupted; it waits for them
        instead. A queue that already holds a next item (Kodi's video
        playlist) gets no card, since Kodi is about to play that anyway and
        OK here would throw the queue away.

        Unlike the start badge, the card has to take OK, and a dialog Kodi
        opens by its visible condition never has the focus. So the service
        opens it itself, a WindowXMLDialog run modal on a thread of its own
        (_card_run), as Kodi's own Up Next add-on does. It comes down when
        playback stops, when the switch goes off or when another start
        arrives. Nothing is written to a property or a skin string, so a
        stopped service leaves nothing behind. Fast tick: one flag read
        with the switch off or no episode to offer; while an offer waits,
        a label, a condition and two player reads each tick.
        </remarks>
        """
        if self._card_pending:
            self._card_pending = False
            self._card_reset()
            rule = xbmc.getInfoLabel("Skin.String(next_card)")
            if not rule or not xbmc.getCondVisibility("Player.HasVideo + !VideoPlayer.Content(livetv)"):
                return
            show = self._safe_int(xbmc.getInfoLabel("VideoPlayer.TvShowDBID"), 0)
            season = self._safe_int(xbmc.getInfoLabel("VideoPlayer.Season"), 0)
            episode = self._safe_int(xbmc.getInfoLabel("VideoPlayer.Episode"), 0)
            if show <= 0 or season <= 0 or episode <= 0:
                return
            with self._card_lock:
                gen = self._card_gen
            threading.Thread(target=self._card_lookup, args=(gen, show, season, episode, rule),
                             name="functional-nextcard-lookup", daemon=True).start()
            return
        with self._card_lock:
            dialog, offer, done = self._card_dialog, self._card_next, self._card_done
        if dialog is not None:
            if not xbmc.getInfoLabel("Skin.String(next_card)") or not xbmc.getCondVisibility("Player.HasVideo"):
                self._card_reset()
            return
        if offer is None or done:
            return
        if not xbmc.getInfoLabel("Skin.String(next_card)") or not xbmc.getCondVisibility("Player.HasVideo"):
            self._card_done = True
            return
        try:
            player = xbmc.Player()
            total = player.getTotalTime()
            now = player.getTime()
        except Exception:  # noqa: BLE001 - playback can stop between the calls
            return
        if self._card_at is None:
            if total <= 0:
                return
            fallback = self._safe_int(xbmc.getInfoLabel("Skin.String(next_card_secs)"), NEXT_CARD_FALLBACK_SECS)
            if fallback not in NEXT_CARD_FALLBACK_CHOICES:
                fallback = NEXT_CARD_FALLBACK_SECS
            self._card_at = next_card_at(
                total, parse_chapter_starts(xbmc.getInfoLabel("Player.Chapters"), total), fallback)
            if self._card_at is None:
                self._card_done = True
                return
            _dlog("next card: due at {0:.0f} s of {1:.0f} s".format(self._card_at, total))
        if now < self._card_at:
            return
        if now > total - 2:
            self._card_done = True
            return
        if not xbmc.getCondVisibility("Window.IsActive(fullscreenvideo) + !System.HasActiveModalDialog"
                                      " + !Window.IsActive(videoosd) + !Window.IsActive(seekbar)"
                                      " + !Window.IsActive(fullscreeninfo)"):
            return
        if (self._safe_int(xbmc.getInfoLabel("Playlist.Length(video)"), 0)
                > self._safe_int(xbmc.getInfoLabel("Playlist.Position(video)"), 0)):
            _dlog("next card: the queue holds a next item, no card")
            self._card_done = True
            return
        self._card_done = True
        with self._card_lock:
            gen = self._card_gen
        threading.Thread(target=self._card_run, args=(gen, offer),
                         name="functional-nextcard", daemon=True).start()

    def _card_reset(self):
        """
        <summary>
        Forget the card for the start that is over, and take it down if it is up.
        </summary>
        <remarks>
        Bumps _card_gen, so a lookup still running for the old start cannot
        set an offer, and a card closed here does not play anything.
        </remarks>
        """
        with self._card_lock:
            self._card_gen += 1
            dialog = self._card_dialog
            self._card_next = None
        self._card_at = None
        self._card_done = False
        if dialog is not None:
            try:
                dialog.close()
            except Exception:  # noqa: BLE001
                pass

    def _card_lookup(self, gen, show, season, episode, rule):
        """
        <summary>
        Daemon thread body: find the episode the card will offer for this start.
        </summary>
        <param name="gen">_card_gen of the start this lookup is for.</param>
        <param name="show">Library id of the show playing.</param>
        <param name="season">Season of the episode playing.</param>
        <param name="episode">Number of the episode playing.</param>
        <param name="rule">"unwatched" or "inorder", see update_next_card.</param>
        <remarks>
        The show's own choice (NEXT-CARD-SHOW, phase E2) is read first and
        can turn the rule, or the card, off for this show; that costs one
        more query, for the show's scraper id.
        One query for the episodes after the playing one (a later season, or
        this season with a higher number), unwatched only under that rule,
        then pick_next_episode chooses. Filtering past the playing episode
        rather than reading the whole season keeps a long running season
        (a daily show, an anime with hundreds of episodes) inside
        NEXT_CARD_LOOKUP_MAX. A failure only means no card.
        </remarks>
        """
        try:
            # NEXT-CARD-SHOW: the show's own choice, if it has one.
            keys, _title = self._show_keys_for(show)
            rule = show_card_rule(rule, self._show_choice(keys))
            if not rule:
                _dlog("next card: no card for this show, by its own choice")
                return
            resp = _jsonrpc("VideoLibrary.GetEpisodes", {
                "tvshowid": show,
                "filter": self._card_filter(season, episode, rule),
                "sort": {"method": "episode", "order": "ascending"},
                "limits": {"start": 0, "end": self.NEXT_CARD_LOOKUP_MAX},
                "properties": ["title", "season", "episode", "showtitle", "playcount", "art", "resume"]})
            offer = pick_next_episode(_result_rows(resp, "episodes"), season, episode, rule)
        except Exception:  # noqa: BLE001
            _dlog("next card: lookup failed:\n" + traceback.format_exc(), xbmc.LOGWARNING)
            return
        with self._card_lock:
            if gen != self._card_gen:
                return
            self._card_next = offer
        _dlog("next card: S{0}E{1} {2}".format(season, episode, "offers S{0}E{1}".format(
            offer.get("season"), offer.get("episode")) if offer else "has nothing after it"))

    @staticmethod
    def _card_filter(season, episode, rule):
        """
        <summary>
        The library filter for the episodes after the one playing.
        </summary>
        <param name="season">Season of the episode playing.</param>
        <param name="episode">Number of the episode playing.</param>
        <param name="rule">"unwatched" adds a play count of 0.</param>
        <returns>A VideoLibrary.GetEpisodes filter.</returns>
        """
        after = {"or": [
            {"field": "season", "operator": "greaterthan", "value": str(season)},
            {"and": [
                {"field": "season", "operator": "is", "value": str(season)},
                {"field": "episode", "operator": "greaterthan", "value": str(episode)}]}]}
        if rule != "unwatched":
            return after
        return {"and": [after, {"field": "playcount", "operator": "is", "value": "0"}]}

    def _card_run(self, gen, offer):
        """
        <summary>
        Thread body: show the card, modal, and play the offered episode if OK was pressed.
        </summary>
        <param name="gen">_card_gen of the start the card is for.</param>
        <param name="offer">The episode record from _card_lookup.</param>
        <remarks>
        The card reads what it shows from its own window properties
        (NextCard.*). An episode with a resume point carries on from it, as
        the Continue row's resume does. If a new start arrived while the card
        was being built, it is dropped before it opens.
        </remarks>
        """
        try:
            dialog = _next_card_dialog_class(self)(
                self.NEXT_CARD_XML, xbmcvfs.translatePath("special://skin/"), "Default", "1080i")
            art = offer.get("art") or {}
            dialog.setProperty("NextCard.Title", offer.get("title") or "")
            dialog.setProperty("NextCard.Marker", "S{0}E{1}".format(
                self._safe_int(offer.get("season"), 0), self._safe_int(offer.get("episode"), 0)))
            dialog.setProperty("NextCard.Show", offer.get("showtitle") or "")
            dialog.setProperty("NextCard.Thumb", art.get("thumb") or art.get("tvshow.fanart") or "")
            with self._card_lock:
                if gen != self._card_gen:
                    return
                self._card_dialog = dialog
            _dlog("next card: up")
            dialog.doModal()
            choice = dialog.choice
            with self._card_lock:
                self._card_dialog = None
                current = gen == self._card_gen
            _dlog("next card: down ({0})".format(choice or "closed"))
            if choice != "play" or not current:
                return
            dbid = self._safe_int(offer.get("episodeid"), 0)
            try:
                position = float((offer.get("resume") or {}).get("position") or 0)
            except (TypeError, ValueError):
                position = 0.0
            params = {"item": {"episodeid": dbid}}
            if position > 0:
                params["options"] = {"resume": True}
            _jsonrpc("Player.Open", params)
        except Exception:  # noqa: BLE001
            with self._card_lock:
                self._card_dialog = None
            _dlog("next card failed:\n" + traceback.format_exc(), xbmc.LOGERROR)

    # ---- SKIP-PILL, item 16 phase F (08/11/2026) ----------------------------

    SKIP_PILL_XML = "script-functional-skippill.xml"
    SKIP_BUTTON_ID = 9361
    SKIP_PROGRESS_ID = 9362
    # Kodi action ids, read from xbmcgui inside Kodi 09/11/2026: the keys a
    # modal pill would otherwise keep from the player. ACTION_SHOW_OSD,
    # ACTION_CONTEXT_MENU, ACTION_MENU and ACTION_TRIGGER_OSD open the OSD;
    # ACTION_SHOW_INFO the info panel.
    SKIP_PASS_OSD = (24, 117, 163, 243)
    SKIP_PASS_INFO = (11,)
    SKIP_PASS_HOLD = 1.0   # seconds the pill stays down while a passed key takes effect
    SKIP_PASS_WAIT = 0.4   # seconds a passed key waits for the pill's 200 ms fade out

    def update_skip_pill(self):
        """
        <summary>
        SKIP-PILL, item 16 phase F (08/11/2026): put the skip pill up while a
        marked intro or recap plays, and take it down when the part is over.
        </summary>
        <remarks>
        Skin.HasSetting(skip_pill) is the switch; skip_pill_outro adds the
        end credits, but only while the next episode card is off, since the
        card already covers the credits and waits for any open dialog.
        Player.OnAVStart only sets _skip_pending; here, on the loop, a start
        of a Jellyfin item (jellyfin_item_id) with the switch on asks the
        server for its media segments on a daemon thread, and each start
        bumps _skip_gen so an answer or a pill from an earlier start is
        dropped. Live TV and anything not from Jellyfin get no pill.

        The pill opens only over the fullscreen video with nothing else open,
        as the card does, and is closed, not hidden, when the OSD, the seek
        bar or the info panel comes up, so it can come back after. If the
        Jellyfin add-on's own skip prompt is up for the same part, the pill
        gives way for the rest of that part. It is a
        WindowXMLDialog the service runs modal on a thread of its own
        (_skip_run), because it has to take OK. Its bar shows the share of
        the part still to play and is moved here each tick. Nothing is
        written to a property or a skin string. Fast tick: one flag read
        with the switch off or nothing marked; while a part is known, a
        condition and a player read.
        </remarks>
        """
        if self._skip_pending:
            self._skip_pending = False
            self._skip_reset()
            if not xbmc.getCondVisibility("Skin.HasSetting(skip_pill) + Player.HasVideo + !VideoPlayer.Content(livetv)"):
                return
            item = jellyfin_item_id(xbmc.getInfoLabel("Player.FilenameAndPath"))
            if not item:
                return
            show = self._safe_int(xbmc.getInfoLabel("VideoPlayer.TvShowDBID"), 0)
            with self._skip_lock:
                gen = self._skip_gen
            threading.Thread(target=self._skip_lookup, args=(gen, item, show),
                             name="functional-skip-lookup", daemon=True).start()
            return
        with self._skip_lock:
            items, dialog, shown, opening = (self._skip_items, self._skip_dialog,
                                             self._skip_shown, self._skip_opening)
            hidden = set(self._skip_hidden)
        if opening:
            return
        if not items:
            # A new start can clear the parts between the pill being kept
            # and its doModal running, when close() does nothing yet; the
            # next tick closes it here instead of leaving it up (review,
            # 08/11/2026).
            if dialog is not None:
                self._skip_close()
            return
        if not xbmc.getCondVisibility("Skin.HasSetting(skip_pill) + Player.HasVideo"):
            self._skip_reset()
            return
        try:
            now = xbmc.Player().getTime()
        except Exception:  # noqa: BLE001, playback can stop between the calls
            return
        # SKIP-PILL-SHOW: the show's own choices, kept by the lookup, bend
        # the Playback page's credits rule; both settings are still read
        # live, so a change on the Playback page reaches a video playing.
        show = self._skip_show or (None, None)
        card = show_card_rule(xbmc.getInfoLabel("Skin.String(next_card)"), show[1])
        _pill, credits = show_skip_rule(
            True, xbmc.getCondVisibility("Skin.HasSetting(skip_pill_outro)"), card, show[0])
        part = skip_segment_at(skip_segments(items, credits), now, hidden)
        if part is not None and xbmc.getCondVisibility("Window.IsVisible({0})".format(JELLYFIN_SKIP_XML)):
            # The Jellyfin add-on's own prompt is up for this part: the pill
            # gives way for the rest of it rather than sit under it.
            with self._skip_lock:
                self._skip_hidden.add(part[:2])
            _dlog("skip pill: gave way to the Jellyfin add-on's prompt ({0})".format(part[2]))
            if dialog is not None:
                self._skip_close()
            return
        if dialog is not None:
            if part != shown or xbmc.getCondVisibility(
                    "Window.IsActive(videoosd) | Window.IsActive(seekbar) | Window.IsActive(fullscreeninfo)"):
                self._skip_close()
                return
            try:
                dialog.getControl(self.SKIP_PROGRESS_ID).setPercent(skip_left_percent(part, now))
            except Exception:  # noqa: BLE001, the pill may be closing
                pass
            return
        if part is None:
            return
        if not xbmc.getCondVisibility("Window.IsActive(fullscreenvideo) + !System.HasActiveModalDialog"
                                      " + !Window.IsActive(videoosd) + !Window.IsActive(seekbar)"
                                      " + !Window.IsActive(fullscreeninfo)"):
            return
        if time.monotonic() < self._skip_hold_until:
            return
        with self._skip_lock:
            gen = self._skip_gen
            self._skip_opening = True
        threading.Thread(target=self._skip_run, args=(gen, part, now),
                         name="functional-skip-pill", daemon=True).start()

    def _skip_reset(self):
        """
        <summary>
        Forget the parts of the start that is over, and close the pill if it is up.
        </summary>
        <remarks>
        Bumps _skip_gen, so an answer still on its way for the old start is
        dropped and a pill closed here skips nothing.
        </remarks>
        """
        with self._skip_lock:
            self._skip_gen += 1
            self._skip_items = None
            self._skip_show = None
            self._skip_hidden = set()
            dialog = self._skip_dialog
        if dialog is not None:
            try:
                dialog.close()
            except Exception:  # noqa: BLE001
                pass

    def _skip_close(self):
        """
        <summary>
        Close the pill without hiding its part, so it can come back.
        </summary>
        """
        with self._skip_lock:
            dialog = self._skip_dialog
        if dialog is not None:
            try:
                dialog.close()
            except Exception:  # noqa: BLE001
                pass

    @staticmethod
    def _skip_servers():
        """
        <summary>
        The Jellyfin servers the Jellyfin add-on on this device is signed in to.
        </summary>
        <returns>As jellyfin_servers; empty when the add-on has no data file.</returns>
        """
        try:
            with open(xbmcvfs.translatePath(JELLYFIN_DATA), encoding="utf-8") as handle:
                return jellyfin_servers(handle.read())
        except (OSError, ValueError):
            return []

    def _skip_lookup(self, gen, item, show=0):
        """
        <summary>
        Daemon thread body: read the media segments of the item that started.
        </summary>
        <param name="gen">_skip_gen of the start this is for.</param>
        <param name="item">The Jellyfin item id.</param>
        <param name="show">Library id of the show playing (VideoPlayer.TvShowDBID), 0 for none.</param>
        <remarks>
        SKIP-PILL-SHOW (phase F2): the show's own skip and card choices are
        read first, one library query for its keys. A show set to No Pill
        sends the server nothing; the choices are kept beside the parts for
        update_skip_pill's credits rule. A film, a video not in the library or
        a failed read follows the Playback page, as the card does. The
        choices are read once per start, so one changed during play applies
        from the next start, while the Playback page's switches still apply
        at once.
        An item id belongs to one server and the path does not say which, so
        each server the add-on knows is asked in its order until one answers
        200. Parts of a type the Jellyfin add-on skips automatically are left
        out, so the pill never flashes up as Jellyfin seeks past them. The log
        names how many parts were found and their types, never the server or
        the item.
        </remarks>
        """
        choices = None
        if show > 0:
            try:
                keys, _title = self._show_keys_for(show)
                choices = (self._show_choice(keys, "skip_pill", SHOW_SKIP_CHOICES), self._show_choice(keys))
            except Exception:  # noqa: BLE001
                _dlog("skip pill: the show's own choice could not be read:\n" + traceback.format_exc(),
                      xbmc.LOGWARNING)
            if choices and choices[0] == "off":
                _dlog("skip pill: no pill for this show, by its own choice")
                return
        items = None
        try:
            for server in self._skip_servers():
                status, body = _jellyfin_get(server, "/MediaSegments/" + item)
                if status == 200 and isinstance(body, dict):
                    items = [i for i in (body.get("Items") or []) if isinstance(i, dict)]
                    break
        except Exception:  # noqa: BLE001
            _dlog("skip pill: lookup failed:\n" + traceback.format_exc(), xbmc.LOGWARNING)
            return
        if items is None:
            _dlog("skip pill: no server answered for this item")
            return
        jellyfin = self._jellyfin_skip_settings()
        auto = jellyfin_auto_types(*jellyfin) if jellyfin else set()
        if auto:
            kept = [i for i in items if i.get("Type") not in auto]
            _dlog("skip pill: {0} part(s) left to the Jellyfin add-on's automatic skip".format(len(items) - len(kept)))
            items = kept
        with self._skip_lock:
            if gen != self._skip_gen:
                return
            self._skip_items = items
            self._skip_show = choices
        _dlog("skip pill: {0} marked part(s){1}".format(len(items), ": " + ", ".join(
            sorted({str(i.get("Type")) for i in items})) if items else ""))

    def _skip_run(self, gen, part, now):
        """
        <summary>
        Thread body: show the pill, modal, and skip the part if OK was pressed.
        </summary>
        <param name="gen">_skip_gen of the start the pill is for.</param>
        <param name="part">The (start, end, kind) playing.</param>
        <param name="now">The play time when the pill was asked for.</param>
        <remarks>
        The OSD and info keys close the pill without hiding its part and are
        passed on here. Skipping seeks to the part's end, kept just inside the file
        (skip_seek_target), and only while the same video plays. A part
        skipped or hidden by Back is not offered again in this start, even
        if the viewer seeks back into it. A pill closed by update_skip_pill (its part ended, or the OSD
        came up) does neither, so it can come back.
        </remarks>
        """
        try:
            playing = xbmc.getInfoLabel("Player.FilenameAndPath")
            dialog = _skip_pill_dialog_class(self)(
                self.SKIP_PILL_XML, xbmcvfs.translatePath("special://skin/"), "Default", "1080i")
            dialog.setProperty("SkipPill.Label", _L(SKIP_LABELS.get(part[2], 31862)))
            dialog.setProperty("SkipPill.Percent", str(skip_left_percent(part, now)))
            with self._skip_lock:
                self._skip_opening = False
                if gen != self._skip_gen:
                    return
                self._skip_dialog = dialog
                self._skip_shown = part
            _dlog("skip pill: up ({0})".format(part[2]))
            dialog.doModal()
            choice = dialog.choice
            with self._skip_lock:
                self._skip_dialog = None
                self._skip_shown = None
                current = gen == self._skip_gen
                if current and choice in ("skip", "back"):
                    self._skip_hidden.add(part[:2])
            _dlog("skip pill: down ({0})".format(choice or "closed"))
            if choice in ("osd", "info") and current:
                # Closed, not hidden: pass the key on, and keep the pill down
                # long enough for the OSD or the info panel to come up; the
                # pill returns when it goes, if the part is still playing.
                # The key waits SKIP_PASS_WAIT for the pill's 200 ms fade out:
                # Kodi drops an action sent while a closing dialog animates
                # ("ignoring action 24, because topmost modal dialog closing
                # animation is running", kodi.log 09/11/2026), and a closing
                # dialog no longer counts as open, so there is nothing to poll.
                self._skip_hold_until = time.monotonic() + self.SKIP_PASS_WAIT + self.SKIP_PASS_HOLD
                if self.waitForAbort(self.SKIP_PASS_WAIT):
                    return
                self._skip_hold_until = time.monotonic() + self.SKIP_PASS_HOLD
                xbmc.executebuiltin("Action(OSD)" if choice == "osd" else "Action(Info)")
                return
            if choice != "skip" or not current:
                return
            # The loop bumps _skip_gen a tick after a new start, so the path
            # is compared too: OK in that tick must not seek the new video.
            if xbmc.getInfoLabel("Player.FilenameAndPath") != playing:
                _dlog("skip pill: the video changed under the pill, no seek")
                return
            player = xbmc.Player()
            total = player.getTotalTime()
            player.seekTime(skip_seek_target(part, total))
        except Exception:  # noqa: BLE001
            with self._skip_lock:
                self._skip_dialog = None
                self._skip_shown = None
                self._skip_opening = False
            _dlog("skip pill failed:\n" + traceback.format_exc(), xbmc.LOGERROR)

    def update_skip_command(self):
        """
        <summary>
        SKIP-PILL: take a command from the skip_command channel.
        </summary>
        <remarks>
        "check" comes from the Playback row as the pill is switched on and
        runs _skip_check off the loop; "release" comes as it is switched off
        and runs _skip_release. "demo" and "demo_credits" come from
        build_preview_art.py: with the switch (and for credits the sub
        switch) on and a video playing, they make up one part from now for
        SKIP_DEMO_SECS, so the preview pictures show the real pill over the
        test clip. A demo part is forgotten at the next start, and OK on it
        only seeks the clip forward.
        </remarks>
        """
        cmd = self._take_command("skip_command", lower=True)
        if not cmd:
            return
        if cmd == "check":
            self._skip_pending = True
            self._spawn_dialog(self._skip_check)
        elif cmd == "release":
            self._spawn_dialog(self._skip_release)
        elif cmd in ("demo", "demo_credits"):
            self._skip_demo(cmd == "demo_credits")
        else:
            _dlog("skip pill: unknown command %r ignored" % cmd)

    def _skip_demo(self, credits):
        """
        <summary>
        Make up one marked part from now, for the preview pictures.
        </summary>
        <param name="credits">True for end credits, False for an intro.</param>
        """
        if not xbmc.getCondVisibility("Skin.HasSetting(skip_pill) + Player.HasVideo"):
            return
        try:
            now = xbmc.Player().getTime()
        except Exception:  # noqa: BLE001
            return
        part = {"Type": "Outro" if credits else "Intro",
                "StartTicks": int(max(0.0, now - 1.0) * SKIP_TICKS_PER_SEC),
                "EndTicks": int((now + SKIP_DEMO_SECS) * SKIP_TICKS_PER_SEC)}
        with self._skip_lock:
            self._skip_items = [part]
            self._skip_hidden = set()
        _dlog("skip pill: demo {0}".format(part["Type"]))

    def _skip_check(self):
        """
        <summary>
        The switch on check: say what the Jellyfin server still needs for the pill, if anything.
        </summary>
        <remarks>
        Runs through _spawn_dialog, so its requests and its dialog never
        stall the loop; it holds the one dialog slot, so it stops asking
        after SKIP_CHECK_SECS and answers with what it has. Asks each server
        for its plugin list (only an administrator may read it) and for the
        media segments of a random sample of SKIP_SAMPLE films and episodes,
        stopping at the first that has any. skip_setup_message picks the
        words. The log records counts and yes or no only. A video already
        playing is looked up at once (_skip_pending), so the pill does not
        wait for the next one to start.
        </remarks>
        """
        self._skip_offer()
        servers = self._skip_servers()
        deadline = time.monotonic() + SKIP_CHECK_SECS
        checked, plugins, found = False, None, False
        for server in servers:
            if found or time.monotonic() > deadline:
                break
            status, body = _jellyfin_get(server, "/Plugins")
            if status == 200 and isinstance(body, list):
                plugins = (plugins or []) + [str(p.get("Name") or "") for p in body if isinstance(p, dict)]
            if status:
                asked, found = self._skip_sample(server, deadline)
                checked = checked or asked
        string_id, name = skip_setup_message(len(servers), checked, plugins, found)
        _dlog("skip pill: switch on check, {0} server(s), checked {1}, plugin list {2}, markers {3}".format(
            len(servers), checked, "read" if plugins is not None else "not readable", found))
        if string_id == 31870:
            xbmcgui.Dialog().notification(_L(31865), _L(31870), xbmcgui.NOTIFICATION_INFO, 4000)
            return
        message = _L(string_id)
        if name:
            message = message % name
        xbmcgui.Dialog().ok(_L(31865), message)

    @staticmethod
    def _jellyfin_skip_settings():
        """
        <summary>
        The Jellyfin add-on's segment skipping switch and its mode per type the pill covers.
        </summary>
        <returns>(enabled, {setting name: mode}), or None when the add-on is not
        installed or its settings cannot be read.</returns>
        """
        if not xbmc.getCondVisibility("System.HasAddon({0})".format(JELLYFIN_ADDON)):
            return None
        try:
            addon = xbmcaddon.Addon(JELLYFIN_ADDON)
            return (addon.getSettingBool(JELLYFIN_SKIP_ON),
                    {key: addon.getSettingInt(key) for key in JELLYFIN_SKIP_MODES.values()})
        except Exception:  # noqa: BLE001, an older add-on without these settings
            return None

    def _skip_offer(self):
        """
        <summary>
        As the pill is switched on, offer to turn the Jellyfin add-on's own skip buttons off.
        </summary>
        <remarks>
        Rob's choice, 09/11/2026: the two prompts would sit one over the
        other and Jellyfin's takes the keys. Asked only when one of its modes
        for an intro, a recap or the credits is a skip button; only those
        modes are set to off, so automatic skipping the viewer chose there is
        left alone. The names changed are kept in
        Skin.String(skip_jellyfin_modes) so switching the pill off can offer
        them back (_skip_release). Nothing is changed without a yes.
        </remarks>
        """
        settings = self._jellyfin_skip_settings()
        keys = jellyfin_button_modes(*settings) if settings else []
        if not keys:
            return
        if not xbmcgui.Dialog().yesno(_L(31865), _L(31871), nolabel=_L(31873), yeslabel=_L(31872)):
            _dlog("skip pill: Jellyfin's skip buttons left on, by choice")
            return
        try:
            addon = xbmcaddon.Addon(JELLYFIN_ADDON)
            for key in keys:
                addon.setSettingInt(key, JELLYFIN_MODE_OFF)
        except Exception:  # noqa: BLE001, the add-on went away under us
            _dlog("skip pill: could not change Jellyfin's skip buttons:\n" + traceback.format_exc(), xbmc.LOGWARNING)
            return
        _set_skin_string("skip_jellyfin_modes", ",".join(keys))
        _dlog("skip pill: Jellyfin's skip buttons turned off: {0}".format(", ".join(keys)))

    def _skip_release(self):
        """
        <summary>
        As the pill is switched off, offer to turn back on the Jellyfin skip buttons it turned off.
        </summary>
        <remarks>
        Only the settings _skip_offer changed, and only those still off: one
        the viewer has set to something else since is theirs and left alone.
        The record is cleared whatever the answer, so the offer is made once.
        </remarks>
        """
        recorded = xbmc.getInfoLabel("Skin.String(skip_jellyfin_modes)")
        keys = [k for k in recorded.split(",") if k in JELLYFIN_SKIP_MODES.values()]
        if recorded:
            _reset_skin_string("skip_jellyfin_modes")
        settings = self._jellyfin_skip_settings()
        if not keys or not settings:
            return
        keys = [k for k in keys if settings[1].get(k) == JELLYFIN_MODE_OFF]
        if not keys:
            return
        if not xbmcgui.Dialog().yesno(_L(31865), _L(31874), nolabel=_L(31873), yeslabel=_L(31875)):
            _dlog("skip pill: Jellyfin's skip buttons left off, by choice")
            return
        try:
            addon = xbmcaddon.Addon(JELLYFIN_ADDON)
            for key in keys:
                addon.setSettingInt(key, JELLYFIN_MODE_BUTTON)
        except Exception:  # noqa: BLE001
            _dlog("skip pill: could not change Jellyfin's skip buttons:\n" + traceback.format_exc(), xbmc.LOGWARNING)
            return
        _dlog("skip pill: Jellyfin's skip buttons turned back on: {0}".format(", ".join(keys)))

    @staticmethod
    def _skip_sample(server, deadline):
        """
        <summary>
        Whether any of a random sample of the server's films and episodes is marked.
        </summary>
        <param name="server">An (address, token, user id).</param>
        <param name="deadline">time.monotonic() after which no more is asked.</param>
        <returns>(asked, found): asked is True once the server listed items and
        answered 200 for at least one item's media segments; found is True at
        the first item with any.</returns>
        """
        query = {"Recursive": "true", "IncludeItemTypes": "Episode,Movie",
                 "SortBy": "Random", "Limit": str(SKIP_SAMPLE)}
        if server[2]:
            query["userId"] = server[2]
        status, body = _jellyfin_get(server, "/Items?" + urllib.parse.urlencode(query))
        if status != 200 or not isinstance(body, dict):
            return False, False
        asked = False
        for row in (body.get("Items") or [])[:SKIP_SAMPLE]:
            if time.monotonic() > deadline:
                break
            item = str((row or {}).get("Id") or "") if isinstance(row, dict) else ""
            if not re.fullmatch(r"[0-9a-fA-F-]{32,36}", item):
                continue
            status, segments = _jellyfin_get(server, "/MediaSegments/" + item.replace("-", ""))
            if status == 200 and isinstance(segments, dict):
                asked = True
                if segments.get("Items"):
                    return True, True
        return asked, False

    # ---- NEXT-CARD-SHOW, item 17 phase E2 (08/11/2026) ---------------------

    SHOWS_FILE = "special://profile/addon_data/skin.functional/shows.json"

    def update_next_card_command(self):
        """
        <summary>
        NEXT-CARD-SHOW: take a "show:N" from the info screen's Next Card
        button and open the per show picker for that show.
        </summary>
        <remarks>
        Skin.String(next_card_command) is the channel. The picker is a
        blocking select dialog, so it runs through _spawn_dialog. Since
        SKIP-PILL-SHOW (phase F2) the button is This Show while the skip
        pill is on, and _show_pick chooses which picker it opens.
        </remarks>
        """
        cmd = self._take_command("next_card_command")
        if not cmd:
            return
        if not cmd.startswith("show:"):
            _dlog("next card: unknown command %r ignored" % cmd)
            return
        dbid = self._safe_int(cmd[5:], 0)
        if dbid <= 0:
            _dlog("next card: %r names no show" % cmd)
            return
        self._spawn_dialog(lambda: self._show_pick(dbid))

    def _show_pick(self, dbid):
        """
        <summary>
        SKIP-PILL-SHOW, item 16 phase F2 (11/11/2026): open the per show
        picker for each feature switched on.
        </summary>
        <param name="dbid">Library id of the show, from the info screen.</param>
        <remarks>
        With only the card on this is E2's picker, as before; with only the
        pill on, the pill's. With both, a short list names each feature and
        the show's current choice, and the line picked opens that picker.
        </remarks>
        """
        card_on = bool(xbmc.getInfoLabel("Skin.String(next_card)"))
        pill_on = xbmc.getCondVisibility("Skin.HasSetting(skip_pill)")
        if not pill_on:
            self._show_card_pick(dbid)
            return
        if not card_on:
            self._show_skip_pick(dbid)
            return
        keys, title = self._show_keys_for(dbid)
        if not keys:
            _dlog("this show: show %d has no title or id to keep a choice under" % dbid)
            return
        card = self._show_choice(keys)
        skip = self._show_choice(keys, "skip_pill", SHOW_SKIP_CHOICES)
        card_names = {"unwatched": _L(31846), "inorder": _L(31847), "off": _L(31850)}
        skip_names = {"intros": _L(31882), "credits": _L(31883), "off": _L(31884)}
        lines = [_L(31886) % card_names.get(card, _L(31849) % self._card_default_name()),
                 _L(31887) % skip_names.get(skip, _L(31849) % self._skip_default_name())]
        picked = xbmcgui.Dialog().select(title, lines)
        if picked == 0:
            self._show_card_pick(dbid)
        elif picked == 1:
            self._show_skip_pick(dbid)

    @staticmethod
    def _card_default_name():
        """<summary>The Playback page's next card rule, named.</summary>
        <returns>Unwatched or In Order.</returns>"""
        return _L(31847) if xbmc.getInfoLabel("Skin.String(next_card)") == "inorder" else _L(31846)

    @staticmethod
    def _skip_default_name():
        """<summary>The Playback page's skip pill choice, named.</summary>
        <returns>With Credits while Skip Credits Too is on, Intros and Recaps otherwise.</returns>"""
        return _L(31883) if xbmc.getCondVisibility("Skin.HasSetting(skip_pill_outro)") else _L(31882)

    def _show_skip_pick(self, dbid):
        """
        <summary>
        SKIP-PILL-SHOW: ask what the skip pill offers on a show, and keep the answer.
        </summary>
        <param name="dbid">Library id of the show, from the info screen.</param>
        <remarks>
        Four choices, as the card's picker: the default (the Playback page's
        choice, named in the line), Intros and Recaps, With Credits, or No
        Pill. The current one is preselected. The default removes the show's
        choice so a later change on the Playback page reaches the show. With
        Credits still gives way to the next episode card where the show gets
        one. A save that fails says so in a toast.
        </remarks>
        """
        keys, title = self._show_keys_for(dbid)
        if not keys:
            _dlog("skip pill: show %d has no title or id to keep a choice under" % dbid)
            return
        current = self._show_choice(keys, "skip_pill", SHOW_SKIP_CHOICES)
        options = [_L(31849) % self._skip_default_name(), _L(31882), _L(31883), _L(31884)]
        values = [None, "intros", "credits", "off"]
        choice = xbmcgui.Dialog().select(_L(31885) % title, options,
                                         preselect=values.index(current) if current in values else 0)
        if choice < 0:
            return
        if self._show_choice_set(keys, title, values[choice], "skip_pill", SHOW_SKIP_CHOICES):
            _dlog("skip pill: %s set to %s" % (keys[0], values[choice] or "the default"))
        else:
            xbmcgui.Dialog().notification(title, _L(31853), xbmcgui.NOTIFICATION_WARNING)

    def _show_card_pick(self, dbid):
        """
        <summary>
        Ask which next episode card a show gets, and keep the answer.
        </summary>
        <param name="dbid">Library id of the show, from the info screen.</param>
        <remarks>
        Four choices: the default (the Playback page's choice, named in the
        line), Unwatched, In Order, or no card. The current one is
        preselected. The default removes the show's choice rather than
        storing it, so a later change on the Playback page reaches the show.
        A save that fails says so in a toast, so a choice is never thought
        kept when it is not.
        </remarks>
        """
        keys, title = self._show_keys_for(dbid)
        if not keys:
            _dlog("next card: show %d has no title or id to keep a choice under" % dbid)
            return
        current = self._show_choice(keys)
        options = [_L(31849) % self._card_default_name(), _L(31846), _L(31847), _L(31850)]
        values = [None, "unwatched", "inorder", "off"]
        choice = xbmcgui.Dialog().select(_L(31851) % title, options,
                                         preselect=values.index(current) if current in values else 0)
        if choice < 0:
            return
        if self._show_choice_set(keys, title, values[choice]):
            _dlog("next card: %s set to %s" % (keys[0], values[choice] or "the default"))
        else:
            xbmcgui.Dialog().notification(title, _L(31853), xbmcgui.NOTIFICATION_WARNING)

    def _show_keys_for(self, tvshowid):
        """
        <summary>
        The shows.json keys and the title of a show in the library.
        </summary>
        <param name="tvshowid">Library id of the show.</param>
        <returns>(keys, title); keys is empty when the library has no such show.</returns>
        """
        resp = _jsonrpc("VideoLibrary.GetTVShowDetails", {
            "tvshowid": tvshowid, "properties": ["title", "year", "uniqueid"]})
        details = (resp.get("result") or {}).get("tvshowdetails") or {}
        title = details.get("title") or details.get("label") or ""
        return show_keys(details.get("uniqueid"), title, details.get("year")), title

    def _shows_path(self):
        """<summary>Absolute path of shows.json, creating its folder.</summary>
        <returns>Filesystem path as a string.</returns>"""
        folder = xbmcvfs.translatePath("special://profile/addon_data/skin.functional/")
        if not xbmcvfs.exists(folder):
            xbmcvfs.mkdirs(folder)
        return xbmcvfs.translatePath(self.SHOWS_FILE)

    @staticmethod
    def _file_stamp(path):
        """<summary>A file's size and change time, to notice an edit.</summary>
        <param name="path">The file.</param>
        <returns>(size, mtime_ns), or None when there is no file.</returns>"""
        try:
            st = os.stat(path)
        except OSError:
            return None
        return (st.st_size, st.st_mtime_ns)

    def _shows_load(self):
        """
        <summary>
        Bring self._shows up to date with shows.json. Call with _shows_lock held.
        </summary>
        <remarks>
        Read again whenever the file's size or change time differs from what
        was read, so a hand edit made while Kodi runs is seen before the next
        save rather than written over. A missing file is an empty store.

        A file that cannot be read is renamed aside as
        shows.json.bad-YYYYMMDD-HHMMSS (a number added if that is taken), so
        no earlier set aside copy is ever replaced, and the store starts
        empty. If even the rename fails, the store is frozen: it reads as
        empty and refuses to save, so the damaged file is never written over.
        </remarks>
        """
        path = self._shows_path()
        stamp = self._file_stamp(path)
        if self._shows is not None and stamp == self._shows_stamp:
            return
        self._shows, self._shows_stamp, self._shows_frozen = {"version": 1, "shows": {}}, stamp, False
        if stamp is None:
            return
        try:
            with open(path, encoding="utf-8-sig") as handle:
                self._shows = parse_show_doc(handle.read())
            return
        except Exception:  # noqa: BLE001 - any failure to read means damaged
            _dlog("shows.json unreadable:\n" + traceback.format_exc(), xbmc.LOGWARNING)
        aside = path + time.strftime(".bad-%Y%m%d-%H%M%S")
        n = 1
        while os.path.exists(aside if n == 1 else "%s-%d" % (aside, n)):
            n += 1
        aside = aside if n == 1 else "%s-%d" % (aside, n)
        try:
            os.rename(path, aside)
            self._shows_stamp = None
            _dlog("shows.json set aside as %s" % os.path.basename(aside), xbmc.LOGWARNING)
        except OSError:
            self._shows_frozen = True
            _dlog("shows.json could not be set aside, so nothing will be saved over it",
                  xbmc.LOGERROR)

    def _show_choice(self, keys, field="next_card", allowed=SHOW_CARD_CHOICES):
        """
        <summary>A show's choice for one feature from shows.json.</summary>
        <param name="keys">The show's keys, from show_keys; empty gives None.</param>
        <param name="field">"next_card" (the default, E2) or "skip_pill" (F2).</param>
        <param name="allowed">The values that field may hold.</param>
        <returns>One of allowed, or None.</returns>
        """
        if not keys:
            return None
        with self._shows_lock:
            self._shows_load()
            return show_choice(self._shows, keys, field, allowed)

    def _show_choice_set(self, keys, title, choice, field="next_card", allowed=SHOW_CARD_CHOICES):
        """
        <summary>
        Keep one show's choice, or drop it for the default, and write shows.json.
        </summary>
        <param name="keys">The show's keys, best first.</param>
        <param name="title">The show's title.</param>
        <param name="choice">One of allowed, or None for the default.</param>
        <param name="field">"next_card" (the default, E2) or "skip_pill" (F2).</param>
        <param name="allowed">The values that field may hold.</param>
        <returns>True when the file was written.</returns>
        <remarks>
        Read again first if the file changed, then only this show's choice
        is changed (set_show_choice) and the whole document written back.
        Written beside itself, flushed to disk and renamed into place, so a
        crash or a power cut leaves the old file. A failed write forgets the
        change in memory too, so what the card does always matches the file.
        </remarks>
        """
        with self._shows_lock:
            self._shows_load()
            if self._shows_frozen:
                return False
            set_show_choice(self._shows, keys, title, choice, field, allowed)
            path = self._shows_path()
            try:
                with open(path + ".part", "w", encoding="utf-8") as handle:
                    json.dump(self._shows, handle, indent=1, sort_keys=True)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(path + ".part", path)
                self._shows_stamp = self._file_stamp(path)
                return True
            except OSError:
                _dlog("shows.json could not be written:\n" + traceback.format_exc(), xbmc.LOGERROR)
                self._shows = None
                return False

    def update_sleep_timer(self):
        """
        <summary>
        Run the sleep timer: take commands from the power menu, republish the
        countdown, and power the box down when it reaches zero.
        </summary>
        <remarks>
        Skin.String(sleep_command) is the channel, cleared the moment it is
        read so a command cannot fire twice: "set" (hours and minutes
        prompt), "cancel", "episode" (power down when whatever is playing
        finishes), "episodes" (prompt for how many, counting the current
        one) or "episodes:N" with the count baked in. The prompts are
        blocking Python dialogs and go through _spawn_dialog, or they would
        stall every other handler for as long as they are open.

        Three modes, only ever one at a time: a clock deadline, a count of
        natural playback ends, or the end of a queue from Port by Time
        (LISTS-TIME-SLEEP, see _sleep_queue_tick). The count is driven by
        Player.OnStop with "end" true (Kodi's own flag for "reached the
        end", a manual stop leaves the count alone), decremented on the
        notification thread and acted on here, on the loop, through
        _sleep_fire_pending. In episode mode the countdown label is "1 ep"
        or "N eps", and the one minute warning comes from
        Player.TimeRemaining of the last episode. In queue mode it is
        "Queue", and the warning is the ten seconds after the last item
        ends.

        The deadline lives in memory, not in a skin string, on purpose. A
        sleep timer means "power this box down in a while", so it has nothing
        to say once the box is off or Kodi has been restarted, and persisting
        it would resurrect a timer the user has long forgotten. The countdown
        goes out as a Home window property rather than a skin string for the
        same reason plus one more: properties are in-memory, so a value that
        changes every second never touches Kodi's settings store. A ReloadSkin
        drops the property and the next tick puts it straight back.

        Window(home).Property(sleep_remaining) being non-empty is what every
        visibility condition in the XML reads as "a timer is armed", so the
        property and the deadline are cleared together and never separately.

        _sleep_deadline is written by the dialog thread and read here. A bare
        float assignment is atomic under the GIL, and a tick that reads the
        old value simply publishes one countdown that is a quarter-second
        stale. What does need _sleep_lock is a read then write across
        threads that can end in a power down: the stop handler's count and
        queue checks against a Cancel or a new arm landing in between.
        </remarks>
        """
        cmd = self._take_command("sleep_command")
        if cmd:
            if cmd == "set":
                self._spawn_dialog(self._sleep_pick)
            elif cmd == "cancel":
                self._sleep_disarm(announce=True)
            elif cmd == "episode":
                self._sleep_arm_episodes(1)
            elif cmd == "episodes":
                self._spawn_dialog(self._sleep_pick_episodes)
            elif cmd.startswith("episodes:"):
                self._sleep_arm_episodes(self._safe_int(cmd[9:], 0))

        if self._sleep_fire_pending:
            self._sleep_fire_pending = False
            self._sleep_fire()
            return

        if self._sleep_queue:
            self._sleep_queue_tick()
            return

        if self._sleep_episodes > 0:
            count = self._sleep_episodes
            label = (_L(31475) if count == 1 else _L(31476)).format(count)
            if label != self._sleep_published:
                self._sleep_published = label
                _set_home_property("sleep_remaining", label)
            if count == 1 and not self._sleep_warned and xbmc.getCondVisibility("Player.HasMedia"):
                left = _parse_duration_to_seconds(xbmc.getInfoLabel("Player.TimeRemaining"))
                if 0 < left <= self.SLEEP_WARN_SECS:
                    self._sleep_warned = True
                    self._sleep_notify(_L(31429))
            return

        if self._sleep_deadline is None:
            return

        remaining = int(round(self._sleep_deadline - time.monotonic()))
        if remaining <= 0:
            self._sleep_fire()
            return
        if remaining <= self.SLEEP_WARN_SECS and not self._sleep_warned:
            self._sleep_warned = True
            self._sleep_notify(_L(31429))
        label = self._fmt_countdown(remaining)
        # Four ticks a second, one new label a second: only write on change.
        if label != self._sleep_published:
            self._sleep_published = label
            _set_home_property("sleep_remaining", label)

    @staticmethod
    def _fmt_countdown(secs):
        """
        <summary>
        Seconds remaining as "1:29:58", or "29:58" once under the hour.
        </summary>
        <remarks>
        Hours are unpadded and minutes are padded, so the field neither
        jitters in width within an hour nor reads as a clock time. Seconds
        are always shown: a sleep timer that ticks is a sleep timer the
        viewer can see is alive.
        </remarks>
        """
        secs = max(0, int(secs))
        hours, rest = divmod(secs, 3600)
        minutes, seconds = divmod(rest, 60)
        if hours:
            return "{0}:{1:02d}:{2:02d}".format(hours, minutes, seconds)
        return "{0}:{1:02d}".format(minutes, seconds)

    def _sleep_pick(self):
        """
        <summary>
        Ask for hours and minutes, seeded with the last value used, and arm
        the timer.
        </summary>
        <remarks>
        Kodi's numeric time dialog silently ignores a default it cannot parse
        and seeds itself from the clock instead, so the stored value is
        validated and re-padded before it goes in: "1:30" would otherwise turn
        a remembered hour and a half into whatever the time happened to be.
        The value is stored back on every accepted prompt, which is what makes
        the dialog come up on the last duration next time.

        00:00 is treated as "cancel" rather than "power down now", because
        clearing the field is the obvious way to try to call a timer off and
        an immediate shutdown would be a nasty answer to it.
        </remarks>
        """
        current = self._get_skin("sleep_default")
        if self._parse_hhmm(current) is None:
            current = self.SLEEP_DEFAULT_HHMM
        else:
            current = self._fmt_hhmm(self._parse_hhmm(current))
        result = xbmcgui.Dialog().numeric(2, _L(31426), current)
        minutes = self._parse_hhmm(result)
        if minutes is None:
            return  # cancelled or garbage: leave any running timer alone
        if minutes <= 0:
            self._sleep_disarm(announce=True)
            return
        _set_skin_string("sleep_default", self._fmt_hhmm(minutes))
        # Two modes, never both. An episode count left armed took priority
        # in update_sleep_timer, so a clock timer set over it was confirmed
        # with a toast and then ignored: the label flipped back to the
        # episode count and the box never powered down on the clock.
        with self._sleep_lock:
            self._sleep_disarm()
            self._sleep_warned = minutes * 60 <= self.SLEEP_WARN_SECS
            self._sleep_published = self._fmt_countdown(minutes * 60)
            _set_home_property("sleep_remaining", self._sleep_published)
            self._sleep_deadline = time.monotonic() + minutes * 60
        _dlog("sleep timer: armed for {0}".format(self._fmt_hhmm(minutes)))
        self._sleep_notify(_L(31427).format(self._fmt_hhmm(minutes)))

    # Player.OnStop item types that never count towards "after N episodes".
    # "unknown" is a video played from a file and does count.
    SLEEP_NOT_EPISODES = frozenset(("song", "picture"))

    def _sleep_on_stop(self, data):
        """
        <summary>
        Player.OnStop handler for episode and queue mode: count a natural
        end, or note that the queue's last item has ended or been stopped.
        </summary>
        <param name="data">The event's JSON payload; "end" is Kodi's flag for playback having reached the end.</param>
        <remarks>
        Runs on Kodi's notification thread, so it only moves a counter and
        sets flags; the loop republishes the label and does the powering
        down. A stop the viewer made is not an end: the count waits for the
        next episode to finish instead. In queue mode only the last item
        counts (_sleep_queue_on_last, kept by the loop): its natural end
        starts the warning, a stop by hand calls the timer off, and an end
        between items is ignored, however long the next one takes to start.
        A song or a picture ending is ignored in both modes (SLEEP_NOT_EPISODES):
        music played between episodes must not power the box down.

        Everything is read and written under _sleep_lock, so a Cancel or a
        new arm on another thread cannot land between the check and the
        decrement and leave a power down pending that nobody asked for.
        </remarks>
        """
        try:
            payload = json.loads(data or "{}") or {}
            ended = bool(payload.get("end"))
            item = payload.get("item")
            kind = item.get("type") if isinstance(item, dict) else ""
        except (TypeError, ValueError, AttributeError):
            ended, kind = False, ""
        if kind in self.SLEEP_NOT_EPISODES:
            # a song or a slideshow picture ending is not an episode ending
            return
        with self._sleep_lock:
            if self._sleep_queue:
                if not self._sleep_queue_on_last:
                    return
                if ended:
                    self._sleep_queue_started = False
                    self._sleep_queue_check = time.monotonic() + self.SLEEP_QUEUE_GRACE_SECS
                    _dlog("sleep timer: the queue's last item ended, warning for {0}s".format(
                        self.SLEEP_QUEUE_GRACE_SECS))
                else:
                    self._sleep_queue_stopped = True
                return
            if self._sleep_episodes <= 0 or not ended:
                return
            self._sleep_episodes -= 1
            _dlog("sleep timer: playback ended, {0} to go".format(self._sleep_episodes))
            if self._sleep_episodes <= 0:
                self._sleep_fire_pending = True

    def _sleep_arm_episodes(self, count):
        """
        <summary>
        Arm the timer to power down after the given number of playbacks
        have finished, counting the one playing now.
        </summary>
        <param name="count">Episodes to wait for; anything below one cancels instead.</param>
        """
        if count <= 0:
            self._sleep_disarm(announce=True)
            return
        with self._sleep_lock:
            self._sleep_disarm()
            self._sleep_episodes = count
            self._sleep_published = (_L(31475) if count == 1 else _L(31476)).format(count)
            _set_home_property("sleep_remaining", self._sleep_published)
        _dlog("sleep timer: armed for {0} episode(s)".format(count))
        self._sleep_notify(_L(31473) if count == 1 else _L(31474).format(count))

    def _sleep_arm_queue(self):
        """
        <summary>
        LISTS-TIME-SLEEP (07/11/2026): arm the timer to power down
        when the queue runs out.
        </summary>
        <remarks>
        Armed from Port by Time when the viewer says yes to the question
        Skin.HasSetting(lists_time_sleep) turns on. The queue is known by
        the video playlist's length, read here, and the timer is armed only
        while an item of it plays: a queue that finished while the question
        was open, or one of music, is refused with a toast rather than left
        to latch on to whatever plays next. See _sleep_queue_tick for when
        it fires and what calls it off.

        LISTS-TIME-SLEEP-WAIT (10/11/2026): the question comes up the
        moment the queue is handed to Kodi, and a quick yes landed before
        the first item had started (reported with a 9 item queue), so the
        timer refused a queue that was on its way. A yes now
        waits up to SLEEP_QUEUE_START_SECS for an item of the video
        playlist to be playing, looking every SLEEP_QUEUE_START_STEP, and
        refuses only after that, logging what it saw. This runs on the
        dialog thread, so the wait holds up nothing else.
        </remarks>
        """
        waited = 0.0
        while True:
            playing = xbmc.getCondVisibility("Player.HasMedia")
            pos = self._safe_int(xbmc.getInfoLabel("Playlist.Position(video)"), 0)
            length = self._safe_int(xbmc.getInfoLabel("Playlist.Length(video)"), 0)
            if playing and pos > 0 and length > 0:
                break
            if waited >= self.SLEEP_QUEUE_START_SECS or self.waitForAbort(self.SLEEP_QUEUE_START_STEP):
                _dlog("sleep timer: no video queue is playing after {0:.0f}s (playing {1}, "
                      "position {2}, length {3}), not arming".format(waited, playing, pos, length))
                self._sleep_notify(_L(31838))
                return
            waited += self.SLEEP_QUEUE_START_STEP
        if waited:
            _dlog("sleep timer: the queue started after {0:.1f}s".format(waited))
        with self._sleep_lock:
            self._sleep_disarm()
            self._sleep_queue = True
            self._sleep_queue_len = length
            self._sleep_published = _L(31836)
            _set_home_property("sleep_remaining", self._sleep_published)
        _dlog("sleep timer: armed for the end of the queue")
        self._sleep_notify(_L(31835))

    def _sleep_queue_tick(self):
        """
        <summary>
        LISTS-TIME-SLEEP (07/11/2026): queue mode's part of the loop. Power
        down only after the queue's last item has ended by itself, nobody
        has touched the box for the ten seconds after, and nothing is
        playing.
        </summary>
        <remarks>
        While something plays, the tick reads Playlist.Position(video) and
        Playlist.Length(video). Kodi counts the position from 1 and blanks
        it once the player is empty (seen live, 07/11/2026), so a position
        of 0 while something plays, or a length other than the queue's,
        means something other than the queue is playing: a film picked
        from the library replaces the playlist with itself. That calls the
        timer off, since the evening is no longer the one the question was
        about. Otherwise the tick notes whether the item playing is the
        last one, which is all the stop handler needs: an end between items
        is never acted on, so a slow next item cannot power the box down.

        After the last item's natural end a toast gives ten seconds' warning
        (SLEEP_QUEUE_GRACE_SECS) and stays up for all of them. Every tick of
        it looks for a key (System.IdleTime(1), which a keypress holds false
        for a second, so four ticks see it) and for a start Kodi announced
        (_sleep_queue_started, from onNotification); either calls the timer
        off with a toast, since somebody is there. Player.HasMedia is not
        read during the warning, because the player that just ended can
        still show for a moment while it closes; at the end, anything still
        playing calls it off too. Under repeat there is no warning: the
        queue never ends. A stop by hand on the last item calls it off as
        well. Kodi clears the finished playlist about three seconds after
        the end; nothing here needs it by then.

        A ReloadSkin drops Home properties, and with them the "Queue"
        readout and the power menu's Cancel row, so the label is put back
        whenever the property has lost it, under the lock so a disarm on
        the dialog thread cannot be undone by it.
        </remarks>
        """
        fire = False
        with self._sleep_lock:
            if not self._sleep_queue:
                return  # disarmed on another thread since the loop looked
            if _home_window().getProperty("sleep_remaining") != self._sleep_published:
                _set_home_property("sleep_remaining", self._sleep_published)
            if self._sleep_queue_stopped:
                _dlog("sleep timer: the queue's last item was stopped by hand")
                self._sleep_disarm(announce=True)
                return
            if self._sleep_queue_check is not None:
                # The warning. Player.HasMedia is not read until its end:
                # the player that just ended can still show for a moment.
                if self._sleep_queue_started:
                    _dlog("sleep timer: something started during the warning, not powering down")
                    self._sleep_disarm(announce=True)
                    return
                if not self._sleep_warned:
                    if xbmc.getCondVisibility("Playlist.IsRepeat | Playlist.IsRepeatOne"):
                        # Repeat never ends; the next item is on its way.
                        self._sleep_queue_check = None
                        return
                    self._sleep_warned = True
                    self._sleep_notify(_L(31837), self.SLEEP_QUEUE_GRACE_SECS * 1000)
                if not xbmc.getCondVisibility("System.IdleTime(1)"):
                    _dlog("sleep timer: a key was pressed during the warning, not powering down")
                    self._sleep_disarm(announce=True)
                    return
                if time.monotonic() < self._sleep_queue_check:
                    return
                self._sleep_queue_check = None
                if xbmc.getCondVisibility("Player.HasMedia"):
                    _dlog("sleep timer: something is playing after the warning, not powering down")
                    self._sleep_disarm(announce=True)
                    return
                fire = True
            elif xbmc.getCondVisibility("Player.HasMedia"):
                pos = self._safe_int(xbmc.getInfoLabel("Playlist.Position(video)"), 0)
                length = self._safe_int(xbmc.getInfoLabel("Playlist.Length(video)"), 0)
                if pos <= 0 or length != self._sleep_queue_len:
                    _dlog("sleep timer: something other than the queue is playing")
                    self._sleep_disarm(announce=True)
                    return
                self._sleep_queue_on_last = pos == length
        if fire:
            self._sleep_fire()

    def _sleep_pick_episodes(self):
        """
        <summary>
        Ask how many episodes to sit through, seeded with the last answer,
        and arm the timer.
        </summary>
        <remarks>
        Dialog thread. The answer is remembered in Skin.String(
        sleep_episodes_default) so the prompt opens on it next time. Zero
        cancels, for the same reason 00:00 cancels the clock prompt.
        </remarks>
        """
        current = self._safe_int(self._get_skin("sleep_episodes_default"), 0)
        if current <= 0:
            current = self.SLEEP_EPISODES_DEFAULT
        result = xbmcgui.Dialog().numeric(0, _L(31472), str(current))
        if result is None or result == "":
            return  # cancelled: leave any running timer alone
        count = self._safe_int(result, 0)
        if count > 0:
            _set_skin_string("sleep_episodes_default", str(count))
        self._sleep_arm_episodes(count)

    def _sleep_disarm(self, announce=False):
        """
        <summary>
        Stop any running timer, in whichever of the three modes, and clear
        the countdown.
        </summary>
        <param name="announce">True to toast, but only if a timer was actually
        running, so "cancel" on an idle skin stays silent.</param>
        """
        with self._sleep_lock:
            was_armed = (self._sleep_deadline is not None or self._sleep_episodes > 0
                         or self._sleep_queue)
            self._sleep_deadline = None
            self._sleep_episodes = 0
            self._sleep_queue = False
            self._sleep_queue_check = None
            self._sleep_queue_len = None
            self._sleep_queue_on_last = False
            self._sleep_queue_stopped = False
            self._sleep_queue_started = False
            self._sleep_fire_pending = False
            self._sleep_warned = False
            self._sleep_published = ""
            _set_home_property("sleep_remaining", "")
        if was_armed:
            _dlog("sleep timer: cancelled")
            if announce:
                self._sleep_notify(_L(31428))

    def _sleep_fire(self):
        """
        <summary>
        The timer has run out, the last episode has ended, or the queue's
        last item has ended with nobody at the box: stop playback, then
        power the box down.
        </summary>
        <remarks>
        Disarmed first, so a Powerdown that the platform refuses (no
        permission, an inhibitor holding it off) leaves a stopped player and
        an idle skin rather than a handler that tries again every quarter
        second. Playback is stopped before the shutdown builtin so the
        resume point is written while Kodi is still up.
        </remarks>
        """
        self._sleep_disarm()
        _dlog("sleep timer: elapsed, stopping playback and powering down")
        try:
            player = xbmc.Player()
            if player.isPlaying():
                player.stop()
        except Exception:  # noqa: BLE001
            _dlog("sleep timer: stopping playback failed:\n{0}".format(
                traceback.format_exc()), xbmc.LOGERROR)
        xbmc.executebuiltin("Powerdown")

    @staticmethod
    def _sleep_notify(text, ms=3500):
        """
        <summary>
        Short toast from the sleep timer, under the timer's own heading.
        </summary>
        <param name="text">The message.</param>
        <param name="ms">How long it stays up; the queue's ten second
        warning stays for all ten.</param>
        """
        xbmcgui.Dialog().notification(_L(31424), text,
                                      xbmcgui.NOTIFICATION_INFO, ms)

    # ---- Background command handler -------------------------------------

    # bg_genre_type → the media types VideoLibrary.GetGenres understands
    _GENRE_QUERY_TYPES = {
        "movies": ("movie",),
        "tvshows": ("tvshow",),
        "both": ("movie", "tvshow"),
    }

    def update_bg_command(self):
        """
        <summary>
        Watch Skin.String(bg_command). Commands set by the Background
        section of skin settings that need Python: "pick_genre" (skins can't
        enumerate library genres), "pick_lists" (BG-LISTS, the wallpaper
        lists, see _pick_bg_lists) and "pick_time" (numeric time dialog for a
        schedule slot's start time), plus "bg_prev" and "bg_next" from the
        edge buttons on Home (BG-STEP, see _bg_step).
        </summary>
        """
        cmd = self._take_command("bg_command")
        if not cmd:
            return
        if cmd in ("bg_prev", "bg_next"):
            # BG-STEP: property writes only, so no dialog thread.
            self._bg_step(cmd)
            return

        worker = {"pick_genre": self._pick_genre,
                  "pick_lists": self._pick_bg_lists,
                  "pick_time": self._pick_time}.get(cmd)
        if worker is None:
            return
        self._spawn_dialog(worker)

    # ---- Random pick command --------------------------------------------

    # Container.Content values that mean "the TV side of the library".
    _RANDOM_TV_CONTENT = ("tvshows", "seasons", "episodes")

    def update_random_command(self):
        """
        <summary>
        Watch Skin.String(random_command): play one random title from the
        library node the video window is showing.
        </summary>
        <remarks>
        Values are "play_movies", "play_tvshows" (set by the side menu with
        mutually exclusive onclick conditions, so the content type is fixed
        at click time) or plain "play", which reads Container.Content on
        this tick instead. The genre comes from Container.FolderPath through
        the same _genre_for_path the Genre label uses, so the pick matches
        what the screen says; with no genre node the whole library type is
        the pool. The string is cleared before anything else so it cannot
        re-fire on the next tick, and the query runs on a daemon thread
        because a sleeping database must not stall the loop.
        </remarks>
        """
        cmd = self._take_command("random_command", lower=True)
        if not cmd:
            return
        if cmd not in ("play", "play_movies", "play_tvshows"):
            return
        path = (xbmc.getInfoLabel("Container.FolderPath") or "").strip()
        if cmd == "play_tvshows":
            kind = "tvshows"
        elif cmd == "play_movies":
            kind = "movies"
        else:
            kind = self._random_kind(path)
        genre = self._genres_for_path(path)
        if self._random_thread is not None and self._random_thread.is_alive():
            return  # a pick is already on its way
        self._random_thread = threading.Thread(
            target=self._random_pick_worker, args=(kind, genre),
            name="functional-random", daemon=True)
        self._random_thread.start()

    def _random_kind(self, path):
        """
        <summary>
        "tvshows" or "movies" for the node the container is showing.
        </summary>
        <param name="path">Container.FolderPath, used when Container.Content is unset.</param>
        <returns>"tvshows" for a show, season or episode node, otherwise "movies".</returns>
        """
        for content in self._RANDOM_TV_CONTENT:
            if xbmc.getCondVisibility("Container.Content({0})".format(content)):
                return "tvshows"
        if path.lower().startswith("videodb://tvshows"):
            return "tvshows"
        return "movies"

    def _random_pick_worker(self, kind, genre):
        """
        <summary>
        Thread body: fetch one random title, start it, say what was picked.
        </summary>
        <param name="kind">"movies" or "tvshows".</param>
        <param name="genre">Genre name or list of names to restrict to, empty for the whole library type.</param>
        <remarks>
        The TV side picks a random episode rather than a random show, since
        a show is not something Kodi can play. Nothing found (an empty genre,
        a library with no episodes) is a toast, never an exception.
        </remarks>
        """
        try:
            pick = self._fetch_random_pick(kind, genre)
            if pick is None:
                _dlog("random pick: nothing for {0} genre {1!r}".format(kind, genre))
                xbmcgui.Dialog().notification(
                    _L(31000), _L(31396), xbmcgui.NOTIFICATION_INFO, 3500)
                return
            id_key, db_id, label = pick
            _dlog("random pick: {0} {1} -> {2!r}".format(id_key, db_id, label))
            _jsonrpc("Player.Open", {"item": {id_key: db_id}})
            xbmcgui.Dialog().notification(
                _L(31000), _L(31397).format(label),
                xbmcgui.NOTIFICATION_INFO, 3500)
        except Exception:  # noqa: BLE001
            _dlog("random pick failed:\n{0}".format(traceback.format_exc()),
                  xbmc.LOGERROR)

    @staticmethod
    def _fetch_random_pick(kind, genre):
        """
        <summary>
        One random movie or episode, optionally restricted to a genre.
        </summary>
        <param name="kind">"movies" or "tvshows".</param>
        <param name="genre">Genre name for a "genre is" filter, empty for none; DECADE-GENRES: or a list of names, which Kodi reads as any of them.</param>
        <returns>(id key, database id, display label) or None when nothing matched.</returns>
        <remarks>
        Kept separate from _fetch_genre_library / _fetch_random_library on
        purpose: those return fanart tuples for the background slideshow
        and carry no database ids, and changing their shape would ripple
        through the slideshow. This asks for exactly one row. An episode's
        genre filter matches the parent show's genres, which is what a
        genre node in the TV library means.
        </remarks>
        """
        if kind == "tvshows":
            method, rows_key, id_key = "VideoLibrary.GetEpisodes", "episodes", "episodeid"
            props = ["title", "showtitle", "season", "episode"]
        else:
            method, rows_key, id_key = "VideoLibrary.GetMovies", "movies", "movieid"
            props = ["title", "year"]
        params = {
            "limits": {"start": 0, "end": 1},
            "sort": {"order": "ascending", "method": "random"},
            "properties": props,
        }
        if genre:
            params["filter"] = {"field": "genre", "operator": "is", "value": genre}
        resp = _jsonrpc(method, params)
        rows = ((resp or {}).get("result") or {}).get(rows_key) or []
        if not rows:
            return None
        row = rows[0]
        db_id = row.get(id_key)
        if db_id is None:
            return None
        title = (row.get("title") or "").strip()
        if kind == "tvshows":
            label = "{0} S{1:02d}E{2:02d} {3}".format(
                (row.get("showtitle") or "").strip(),
                int(row.get("season") or 0), int(row.get("episode") or 0), title).strip()
        else:
            year = row.get("year") or 0
            label = "{0} ({1})".format(title, year) if year else title
        return id_key, int(db_id), label

    # ---- Age filter (library filter menu, "Older than") ------------------
    # <summary>
    # Kodi gives a skin no way to filter a library node by a computed value
    # and has no relative year rule, so "older than 20 years" is a smart
    # playlist built here with the cutoff year worked out at click time and
    # opened as a videodb node URL (videodb://movies/titles/?xsp=...), the
    # same form the Continue Watching containers use. The genre of the node
    # on screen rides along as a second rule so the two filters stack.
    # </summary>

    AGE_NODES = {
        "movies": "videodb://movies/titles/",
        "tvshows": "videodb://tvshows/titles/",
    }

    def update_age_command(self):
        """
        <summary>
        Watch Skin.String(age_command) and open the node matching
        Skin.String(age_filter); between clicks, keep age_filter equal to
        the threshold the container on screen is actually filtered by.
        Cheap enough to call every tick.
        </summary>
        <remarks>
        Values are "apply_movies" and "apply_tvshows", set by the side menu
        with mutually exclusive onclick conditions after it has cycled
        age_filter. The string is cleared before anything else so it cannot
        re-fire. With no threshold the plain titles node, or the genre's own
        node, is loaded, so "Any" really does undo the filter. The path is only
        re-read when it changes, and age_filter is only written when it
        differs, so a normal tick costs one infolabel read.
        </remarks>
        """
        cmd = self._take_command("age_command", lower=True)
        if cmd:
            if cmd not in ("apply_movies", "apply_tvshows"):
                return
            kind = cmd[6:]
            years = self._safe_int(xbmc.getInfoLabel("Skin.String(age_filter)"), 0)
            path = (xbmc.getInfoLabel("Container.FolderPath") or "").strip()
            genre = self._genres_for_path(path)
            text = self._age_rule_from_path(path, "title")
            target = self._age_node(kind, years, genre, text, self._decade_filter())
            _dlog("age filter: {0} older than {1}y genre {2!r} search {3!r} -> {4}".format(
                kind, years, genre, text, target[:80]))
            # Container.Update rather than ActivateWindow: the video window is
            # already open, so this swaps its directory in place, which keeps
            # the filter section open with the button focused and, unlike
            # ActivateWindow, reloads the plain titles node even when the
            # container is showing that node's own xsp filtered form (Kodi
            # treated those as the same place and did nothing, so "Any"
            # never undid the filter).
            xbmc.executebuiltin("Container.Update({0})".format(target))
            self._age_last_path = None  # re-derive on the new node
            return

        if not xbmc.getCondVisibility("Window.IsActive(videos)"):
            return
        path = (xbmc.getInfoLabel("Container.FolderPath") or "").strip()
        if path == self._age_last_path:
            return
        self._age_last_path = path
        # Below a show (its seasons and episodes) Kodi keeps the parent
        # node's query string, so a season opened from a searched or age
        # filtered TV titles node still carries that tvshows playlist. Kodi
        # ignores it there; reading it back made the side menu claim a
        # search over a list that was not filtered. Only an episodes
        # playlist counts at that depth.
        kinds = ("episodes",) if self.SHOW_CHILD_RE.match(path) else None
        operator, values = self._rule_from_path(path, "year", kinds)
        cutoff = self._safe_int(values[0], 0) if operator == "lessthan" and values else 0
        want = str(time.localtime().tm_year - cutoff) if cutoff else ""
        if xbmc.getInfoLabel("Skin.String(age_filter)").strip() != want:
            _set_skin_string("age_filter", want)
        # DECADE-GENRES: a "year between" rule is the Decade row's.
        decade = decade_from_values(values) if operator == "between" else ""
        if xbmc.getInfoLabel("Skin.String(decade_filter)").strip() != decade:
            _set_skin_string("decade_filter", decade)
        # Same idea for the search text: the menu row shows what the node on
        # screen is actually filtered by, not what was last typed. At the
        # collections level the text is the "set contains" rule and the Show
        # state is the playlist's name (LIB-COLLECTIONS).
        text = self._age_rule_from_path(path, "title", kinds)
        state = ""
        if path.startswith(self.SETS_NODE):
            text, state = self._sets_filter_from_path(path)
        if xbmc.getInfoLabel("Skin.String(search_active)").strip() != text:
            _set_skin_string("search_active", text)
        if xbmc.getInfoLabel("Skin.String(collections_state)").strip() != state:
            _set_skin_string("collections_state", state)

    # ---- Collections (LIB-COLLECTIONS) ------------------------------------
    SETS_NODE = "videodb://movies/sets/"
    # Show states in cycle order; "" is All.
    COLLECTION_STATES = ("", "unfinished", "notstarted")

    @staticmethod
    def _xsp_from_path(path):
        """
        <summary>
        The playlist dict a videodb URL carries in its xsp parameter.
        </summary>
        <param name="path">Container.FolderPath.</param>
        <returns>The decoded playlist, or an empty dict when there is none or it does not parse.</returns>
        """
        if "xsp=" not in (path or ""):
            return {}
        try:
            raw = urllib.parse.parse_qs(urllib.parse.urlparse(path).query).get("xsp", [""])[0]
            playlist = json.loads(raw)
        except (ValueError, TypeError, AttributeError):
            return {}
        return playlist if isinstance(playlist, dict) else {}

    @classmethod
    def _sets_filter_from_path(cls, path):
        """
        <summary>
        What the collections node on screen is filtered by.
        </summary>
        <param name="path">Container.FolderPath.</param>
        <returns>(text, state): the "set contains" text and the Show state,
        each "" when absent. The state is the playlist's name, which
        _sets_node writes for exactly this purpose; the "set is" names
        rule is not read back, the names would be stale by then.</returns>
        """
        if not (path or "").startswith(cls.SETS_NODE):
            return "", ""
        playlist = cls._xsp_from_path(path)
        state = playlist.get("name", "")
        if state not in cls.COLLECTION_STATES:
            state = ""
        text = ""
        for rule in (playlist.get("rules") or {}).get("and") or []:
            if (isinstance(rule, dict) and rule.get("field") == "set"
                    and rule.get("operator") == "contains"):
                values = rule.get("value") or []
                text = str(values[0]) if values else ""
        return text, state

    @classmethod
    def _at_collections(cls, path):
        """
        <summary>
        True on the collections node itself, filtered or not, and not
        inside a collection, whose content is plain movies.
        </summary>
        """
        return path.startswith(cls.SETS_NODE) and xbmc.getCondVisibility("Container.Content(sets)")

    def _collection_names(self, state):
        """
        <summary>
        Names of the collections in a Show state.
        </summary>
        <param name="state">"unfinished" (some films watched, some not) or
        "notstarted" (none watched); anything else gives no names.</param>
        <returns>Sorted names; empty when no collection is in that state.</returns>
        <exception cref="LookupError">The library did not answer, see _result_rows.</exception>
        <remarks>
        One VideoLibrary.GetMovies over the whole library with two
        properties, which is cheap even for thousands of films and avoids
        a call per collection. Films in no collection are skipped.
        </remarks>
        """
        rows = _result_rows(_jsonrpc("VideoLibrary.GetMovies", {
            "properties": ["set", "playcount"]}), "movies")
        counts = {}
        for row in rows:
            name = row.get("set") or ""
            if not name:
                continue
            total, watched = counts.get(name, (0, 0))
            counts[name] = (total + 1, watched + (1 if (row.get("playcount") or 0) > 0 else 0))
        if state == "unfinished":
            return sorted(n for n, (t, w) in counts.items() if 0 < w < t)
        if state == "notstarted":
            return sorted(n for n, (t, w) in counts.items() if w == 0)
        return []

    def _sets_node(self, text, state):
        """
        <summary>
        The collections node filtered by a name search and a Show state.
        </summary>
        <param name="text">Text the collection name must contain, "" for none.</param>
        <param name="state">A COLLECTION_STATES value, "" for All.</param>
        <returns>The plain sets node with neither, else the node with a
        playlist grouped by sets: Kodi only applies a playlist to the sets
        node when its group is sets (as an object with a type, the JSON
        form its loader reads), and even then ignores play count rules,
        hence the state as a list of names. A state with no collection in
        it names one that cannot exist, so the screen shows an empty list
        rather than everything.</returns>
        <exception cref="LookupError">The library did not answer, see _result_rows.</exception>
        """
        rules = []
        if text:
            rules.append({"field": "set", "operator": "contains", "value": [text]})
        if state:
            rules.append({"field": "set", "operator": "is",
                          "value": self._collection_names(state) or ["\u0001"]})
        if not rules:
            return self.SETS_NODE
        xsp = {"name": state or "search", "type": "movies",
               "group": {"type": "sets", "mixed": False}, "rules": {"and": rules}}
        return self.SETS_NODE + "?xsp=" + urllib.parse.quote(
            json.dumps(xsp, separators=(",", ":")))

    def update_collections_command(self):
        """
        <summary>
        Watch Skin.String(collections_command): "cycle" steps the Show
        state of the collections node on screen (see the module notes).
        </summary>
        <remarks>
        Runs through _spawn_dialog although it opens no dialog: the names
        come from the library, which must never be queried on the loop.
        </remarks>
        """
        cmd = self._take_command("collections_command", lower=True)
        if cmd == "cycle":
            self._spawn_dialog(self._collections_cycle)

    def _collections_cycle(self):
        """
        <summary>
        Worker: reload the collections node with the next Show state,
        keeping any name search in force. Ignored off that node.
        </summary>
        """
        path = (xbmc.getInfoLabel("Container.FolderPath") or "").strip()
        if not self._at_collections(path):
            return
        text, state = self._sets_filter_from_path(path)
        state = self.COLLECTION_STATES[
            (self.COLLECTION_STATES.index(state) + 1) % len(self.COLLECTION_STATES)]
        try:
            target = self._sets_node(text, state)
        except LookupError as exc:
            _dlog("collections: {0}".format(exc), xbmc.LOGWARNING)
            return
        _dlog("collections: show {0!r} search {1!r} -> {2}".format(state or "all", text, target[:100]))
        xbmc.executebuiltin("Container.Update({0})".format(target))
        self._age_last_path = None

    # ---- Home tiles (the main menu, eight configurable slots) --------------
    TILE_SLOTS = 8
    TILE_DEFAULTS = ("movies", "tvshows", "music", "pictures", "weather", "lists", "stats", "none")
    TILE_NAMES = {"movies": 31009, "tvshows": 31093, "music": 31011, "pictures": 31094, "weather": 31095, "lists": 31024, "stats": 31406, "favourites": 31007, "addons": 31005, "settings": 31218}
    TILE_LEGACY_HIDE = {"movies": "hide_movies", "tvshows": "hide_tvshows", "music": "hide_music",
                        "pictures": "hide_pictures", "lists": "hide_lists", "stats": "hide_stats_menu"}

    def update_tiles(self):
        """
        <summary>
        Resolve the eight main menu slots and publish Tile.N.Kind, Label
        and KindLabel Home properties for Home.xml and the settings page.
        </summary>
        <remarks>
        Fast ticker: some thirty cheap infolabel reads, and a write only
        when any of them changed. A slot's kind is Skin.String(tileN); empty
        means the slot's built in default (the menu as it was before tiles),
        which still honours the old show and hide toggles so nobody's setup
        changes on upgrade. An explicit kind ignores those toggles. Kind is
        published empty when the slot is hidden: Off, Stats without
        JellyStat installed and enabled in this profile, a favourite slot with no favourite chosen yet, or, in
        kids mode (kids_mode_active with master mode off), any kind not in
        KIDS_SHOWN_TILES; that test is part of the signature, so turning
        Parent mode on or off republishes the tiles. The
        label is the user's own text if set, else the favourite's name, else
        the kind's name.

        LIVE-SKIN: nothing is published unless this skin is the live one.
        The service starts the moment the skin is installed, before the
        viewer has switched to it, and _L then answers with whatever the
        skin still on screen keeps at the same ids (Estuary's "Download
        icons" for Movies, a bare 31094 for Pictures); the signature cache
        would have kept those names after the switch. The run loop holds
        every publisher back the same way, this is the tiles' own guard.
        </remarks>
        """
        if xbmc.getSkinDir() != "skin.functional":
            return
        toggles = tuple(xbmc.getCondVisibility("Skin.HasSetting({0})".format(k))
                        for k in ("hide_movies", "hide_tvshows", "hide_music", "hide_pictures",
                                  "show_weather", "hide_lists", "hide_stats_menu"))
        # ADDON-ENABLED: enabled in this profile, not only installed, see
        # jellystat_block_shown in Includes.xml
        has_stats = xbmc.getCondVisibility(
            "System.HasAddon(script.jellystat) + System.AddonIsEnabled(script.jellystat)")
        # KIDS-MODE: the same test as the kids_hide expression in Includes.xml
        kids = xbmc.getCondVisibility("Skin.HasSetting(kids_mode_active) + !System.IsMaster")
        raw = []
        for n in range(1, self.TILE_SLOTS + 1):
            raw.append((xbmc.getInfoLabel("Skin.String(tile{0})".format(n)).strip().lower(),
                        xbmc.getInfoLabel("Skin.String(tile{0}_label)".format(n)).strip(),
                        xbmc.getInfoLabel("Skin.String(tile{0}_fav)".format(n)).strip()))
        signature = (toggles, has_stats, kids, tuple(raw))
        if signature == self._tiles_seen:
            return
        self._tiles_seen = signature
        hide_movies, hide_tv, hide_music, hide_pics, show_weather, hide_lists, hide_stats = toggles
        legacy_hidden = {"movies": hide_movies, "tvshows": hide_tv, "music": hide_music,
                         "pictures": hide_pics, "weather": not show_weather, "lists": hide_lists,
                         "stats": hide_stats or not has_stats, "none": True}
        win = _home_window()
        shown = 0
        for n, (kind, label, fav) in enumerate(raw, 1):
            default = self.TILE_DEFAULTS[n - 1]
            using_default = kind not in self.TILE_NAMES and kind not in ("fav", "none")
            effective = default if using_default else kind
            if using_default:
                hidden = legacy_hidden.get(default, True)
            else:
                hidden = (kind == "none" or (kind == "stats" and not has_stats)
                          or (kind == "fav" and not fav))
            if kids and effective not in self.KIDS_SHOWN_TILES:
                hidden = True
            if effective == "fav":
                kind_label = "{0}: {1}".format(_L(31495), fav or _L(31501))
                name = fav or _L(31501)
            elif effective == "none":
                kind_label = _L(31494)
                name = ""
            else:
                name = _L(self.TILE_NAMES[effective])
                if using_default and hidden:
                    # The slot's default is switched off for this box (the
                    # Weather default without the old show weather toggle,
                    # the Stats default without its add-on). The settings
                    # row used to read "Weather (default)" beside a Home
                    # screen with no Weather tile; say what Home shows.
                    kind_label = _L(31494) + " " + _L(31500)
                else:
                    kind_label = name + (" " + _L(31500) if using_default else "")
            win.setProperty("Tile.%d.Kind" % n, "" if hidden else effective)
            win.setProperty("Tile.%d.Label" % n, label or name)
            win.setProperty("Tile.%d.KindLabel" % n, kind_label)
            shown += 0 if hidden else 1
        win.setProperty("Tile.Count", str(shown))
        self._tiles_shown = shown
        # Home's tiles are gated on the properties just written, so on a
        # cold start the menu did not exist when Kodi placed its default
        # focus; see update_home_focus.
        self._home_focus_checks = self.HOME_FOCUS_TICKS
        _dlog("tiles: " + ", ".join(
            "{0}={1}".format(n, win.getProperty("Tile.%d.Kind" % n) or "off")
            for n in range(1, self.TILE_SLOTS + 1)))

    # ---- Kids and Adult modes (KIDS-MODE, roadmap item 45) ----------------
    # <summary>The master profile's skin settings file, which every profile's
    # helper reads to learn which profile is Kids and which Adult.</summary>
    MASTER_SETTINGS_FILE = "special://masterprofile/addon_data/skin.functional/settings.xml"
    # <summary>The only Home tile kinds a child gets while kids mode is on:
    # films and shows.</summary>
    # <remarks>KIDS-FENCE, 07/12/2026: click and play only, so every other
    # kind (music, pictures, weather, lists, stats, favourites, add-ons,
    # settings and a favourite slot) is hidden until Parent mode.</remarks>
    KIDS_SHOWN_TILES = ("movies", "tvshows")

    @staticmethod
    def _is_master_profile():
        """
        <summary>
        Say whether the profile Kodi has loaded is the master profile.
        </summary>
        <returns>True when special://profile is special://masterprofile.</returns>
        <remarks>
        System.IsMaster cannot answer this: it is also true inside another
        profile while master mode is on (Parent mode), and the choice of Kids
        and Adult profiles must only ever be made, and stored, in the
        master's own skin settings.
        </remarks>
        """
        here = os.path.normcase(os.path.realpath(xbmcvfs.translatePath("special://profile")))
        master = os.path.normcase(os.path.realpath(xbmcvfs.translatePath("special://masterprofile")))
        return here.rstrip("/\\") == master.rstrip("/\\")

    def update_profile_modes(self):
        """
        <summary>
        Keep this profile's kids_mode_active and adult_mode_active skin
        settings in line with the profiles chosen in the master profile.
        </summary>
        <remarks>
        Slow ticker. Reads the master's settings.xml only when its size or
        time, the profile name or the master test change, then sets or
        clears each flag as profile_mode_flags says. Clearing matters as much
        as setting: kids mode turned off in Master must lift the hiding in
        the old Kids profile the next time it loads. The flags persist in
        this profile's own skin settings, so the XML is right from the first
        frame of every later start, before this service is up. A file that
        cannot be read whole leaves the flags alone and is tried again on
        the next tick. Also publishes Window(home).Property(profile_is_master)
        for the settings rows that only the master may use, and keeps the
        list of Kids profiles for the Profile button (KIDS-MULTI).
        </remarks>
        """
        is_master = self._is_master_profile()
        _home_window().setProperty(
            "profile_is_master", "1" if is_master else "")
        path = xbmcvfs.translatePath(self.MASTER_SETTINGS_FILE)
        profile = xbmc.getInfoLabel("System.ProfileName")
        try:
            info = os.stat(path)
            stamp = (info.st_mtime_ns, info.st_size)
        except OSError:
            stamp = None
        key = (stamp, profile, is_master)
        if key == self._profile_mode_seen:
            return
        text = None
        if stamp is not None:
            try:
                with io.open(path, "r", encoding="utf-8") as handle:
                    text = handle.read()
            except (OSError, UnicodeDecodeError):
                return
        flags = profile_mode_flags(text, profile, is_master)
        lists = profile_mode_lists(text) if flags is not None else None
        if lists is not None:
            # KIDS-MULTI: the Profile button in Kids offers the others
            self._kids_profiles = lists["kids_mode_profile"]
        if flags is None:
            _dlog("profile modes: master settings unreadable, flags left as they are",
                  xbmc.LOGWARNING)
            return
        self._profile_mode_seen = key
        for flag, wanted in flags.items():
            have = xbmc.getCondVisibility("Skin.HasSetting({0})".format(flag))
            if wanted and not have:
                xbmc.executebuiltin("Skin.SetBool({0})".format(flag))
            elif have and not wanted:
                xbmc.executebuiltin("Skin.Reset({0})".format(flag))
        _dlog("profile modes: {0}".format(", ".join(
            "{0}={1}".format(f, "on" if on else "off") for f, on in flags.items())))

    def update_profile_mode_command(self):
        """
        <summary>
        Watch Skin.String(profile_mode_command): "kids" or "adult" opens the
        picker for which profile that mode belongs to, "setup" the guided
        setup, and "switch" is a press of the Profile button.
        </summary>
        """
        cmd = self._take_command("profile_mode_command", lower=True)
        if cmd in ("kids", "adult"):
            self._spawn_dialog(lambda: self._profile_mode_pick(cmd))
        elif cmd == "setup":
            self._spawn_dialog(self._profile_setup)
        elif cmd == "switch":
            self._profile_switch()

    def _profile_mode_pick(self, kind):
        """
        <summary>
        Worker: let the master profile tick the profiles that are Kids, or
        Adult; none ticked turns that mode off.
        </summary>
        <param name="kind">"kids" or "adult".</param>
        <remarks>
        Refused outside the master profile, and refused while Kodi has no
        master lock code, since without one Kodi locks nothing and neither
        mode has a wall behind it. The list is every profile but the master,
        those already in the other mode and any whose name holds a bar (the
        stored list's separator); the current ones come ticked (KIDS-MULTI).
        A cancel changes nothing; confirming with none ticked turns the mode
        off.
        </remarks>
        """
        dialog = xbmcgui.Dialog()
        key = "kids_mode_profile" if kind == "kids" else "adult_mode_profile"
        other = "adult_mode_profile" if kind == "kids" else "kids_mode_profile"
        heading = _L(32056 if kind == "kids" else 32058)
        if not self._is_master_profile():
            return
        if not xbmc.getCondVisibility("System.HasLocks"):
            dialog.ok(heading, _L(32060))
            return
        me = xbmc.getInfoLabel("System.ProfileName")
        taken = profile_list(xbmc.getInfoLabel("Skin.String({0})".format(other)))
        rows = _result_rows(_jsonrpc("Profiles.GetProfiles"), "profiles")
        names = pickable_profiles([r.get("label") for r in rows], me, taken)
        if not names:
            dialog.ok(heading, _L(32061))
            return
        current = profile_list(xbmc.getInfoLabel("Skin.String({0})".format(key)))
        pre = [i for i, name in enumerate(names) if name in current]
        picked = dialog.multiselect(heading, names, preselect=pre)
        if picked is None:
            return
        chosen = [names[i] for i in sorted(picked)]
        if not chosen:
            _reset_skin_string(key)
            _dlog("profile modes: {0} mode off".format(kind))
        else:
            _set_skin_string(key, join_profiles(chosen))
            # the profiles' names stay out of the log, which can be exported
            _dlog("profile modes: {0} mode given to {1} profile(s)".format(kind, len(chosen)))

    # ---- Kids mode fence, Parent mode and the Profile button (KIDS-FENCE,
    # PARENT-MODE, PROFILE-MODE, roadmap item 45, 07/12/2026) ---------------
    # <summary>Windows a child never gets in kids mode, by Kodi window name.
    # </summary>
    # <remarks>update_kids_fence alone sends these back to Home, once the
    # window has finished opening. A window must not leave itself from its
    # own onload: ReplaceWindow there, while the music window was still
    # starting, crashed Kodi 21.3 (seen live 07/12/2026), so the windows
    # carry no KIDS-FENCE onload. The fenced dialogs below do.</remarks>
    KIDS_FENCED_WINDOWS = (
        "settings", "systemsettings", "servicesettings", "pvrsettings",
        "playersettings", "mediasettings", "interfacesettings",
        "appearancesettings", "skinsettings", "profiles",
        "systeminfo", "screencalibration", "eventlog", "filemanager",
        "addonbrowser", "programs", "pictures", "music", "weather",
        "favouritesbrowser", "videoplaylist", "musicplaylist", "slideshow",
        "1150", "1151", "1152", "1153", "1154", "1157",
        # Live TV, radio and games: a remote's own keys can open these
        "tvguide", "tvchannels", "tvrecordings", "tvtimers", "tvtimerrules",
        "tvsearch", "radioguide", "radiochannels", "radiorecordings",
        "radiotimers", "radiotimerrules", "radiosearch", "games")
    # <summary>Dialogs a child never gets in kids mode.</summary>
    KIDS_FENCED_DIALOGS = (
        "addoninformation", "addonsettings", "mediasource",
        "smartplaylisteditor", "smartplaylistrule", "managevideoversions",
        "gamecontrollers", "osdvideosettings", "osdaudiosettings",
        "osdsubtitlesettings", "osdcmssettings", "videobookmarks", "subtitlesearch",
        "filebrowser", "profilesettings", "locksettings")
    # <summary>Library folders a child may browse in the videos window.
    # </summary>
    # <remarks>Click and play: only the film and TV lists themselves, with
    # what hangs off them (a show's seasons and episodes, collections,
    # genres, and the skin's filter and search URLs, which are these same
    # titles nodes with an xsp query), and the skin's own widget playlists.
    # The library roots are outside on purpose: ".." from the TV titles
    # climbs to videodb://tvshows/ (Genres, Actors, Studios and the rest)
    # and then to the Videos root (Files, Playlists, Video add-ons and with
    # it the Jellyfin add-on's own menus).</remarks>
    KIDS_ALLOWED_PATHS = (
        "videodb://movies/titles/", "videodb://movies/sets/",
        "videodb://movies/genres/", "videodb://tvshows/titles/",
        "videodb://tvshows/genres/", "special://skin/playlists/",
        # Kodi's own titles nodes, which the Home tiles' MovieTitles and
        # TvShowTitles may show as the folder path
        "library://video/movies/titles.xml", "library://video/tvshows/titles.xml")
    # <summary>Where a child is sent from a folder outside the allow list
    # when no allowed folder has been seen yet.</summary>
    KIDS_LIBRARY_TOP = "videodb://movies/titles/"
    # <summary>Seconds the Profile button stays disabled after a press.
    # </summary>
    PROFILE_SWITCH_LOCK_SECS = 10
    # <summary>Seconds Parent mode lasts before it locks again by itself.
    # </summary>
    PARENT_MODE_SECS = 600

    def update_kids_fence(self):
        """
        <summary>
        Keep a child inside the fence: close a fenced window or dialog that
        is open, and send the videos window back from a folder outside the
        film and TV lists to the last list the child was in.
        </summary>
        <remarks>
        Fast tick, and only while $EXP[kids_hide] holds. This is the only
        fence for the windows (see KIDS_FENCED_WINDOWS), and the second line
        for the dialogs, whose XML closes them as they open; it also catches
        one already open when Parent mode ended, and the folders, which no
        onload can see. It keeps running while the Profile button's lockout
        is on: Kodi's code prompt is not fenced, and standing down then left
        ten unfenced seconds after a cancelled prompt.
        </remarks>
        """
        if not xbmc.getCondVisibility("Skin.HasSetting(kids_mode_active) + !System.IsMaster"):
            return
        for name in self.KIDS_FENCED_DIALOGS:
            if xbmc.getCondVisibility("Window.IsActive({0})".format(name)):
                _dlog("kids fence: closed a dialog")
                xbmc.executebuiltin("Dialog.Close({0},true)".format(name))
                return
        for name in self.KIDS_FENCED_WINDOWS:
            if xbmc.getCondVisibility("Window.IsActive({0})".format(name)):
                _dlog("kids fence: left a fenced window")
                xbmc.executebuiltin("ReplaceWindow(home)")
                return
        if xbmc.getCondVisibility("Window.IsActive(videos)"):
            path = (xbmc.getInfoLabel("Container.FolderPath") or "").strip()
            if not path:
                return
            if kids_path_allowed(path, self.KIDS_ALLOWED_PATHS):
                self._kids_last_path = path
                return
            _dlog("kids fence: library folder outside the fence, back to the last list")
            xbmc.executebuiltin("Container.Update({0},replace)".format(
                self._kids_last_path or self.KIDS_LIBRARY_TOP))

    def update_kids_play(self):
        """
        <summary>
        Watch Skin.String(kids_play_command), written by the kids mode
        context menu rows as resume:TYPE:ID or play:TYPE:ID, and play that
        film or episode.
        </summary>
        <remarks>
        The play itself is the Continue Watching menu's action
        (_continue_action), on its own daemon thread for the same reason.
        </remarks>
        """
        cmd = self._take_command("kids_play_command", lower=True)
        if not cmd:
            return
        parsed = parse_kids_play(cmd)
        if parsed is None:
            _dlog("kids play: ignored a malformed command")
            return
        verb, dbtype, dbid = parsed
        threading.Thread(target=self._continue_action_worker,
                         args=(verb, dbtype, dbid),
                         name="functional-kids-play", daemon=True).start()

    def update_parent_mode(self):
        """
        <summary>
        End Parent mode in the Kids profile on leaving Skin Settings, or
        after PARENT_MODE_SECS, whichever comes first.
        </summary>
        <remarks>
        Slow tick. Parent mode is Kodi's master mode switched on in the Kids
        profile (the Parent button runs Mastermode, which asks the master
        code). Mastermode run again while it is on switches it off with no
        code (checked live 06/12/2026). Leaving Skin Settings counts only
        once Skin Settings has been seen open in this Parent mode, so a
        parent who goes straight to Kodi's own settings keeps the ten
        minutes. On locking, every dialog closes and Home comes back, so no
        fenced window is left open behind the child. Master mode found on
        before this helper has once seen Kids locked did not come from the
        Parent button (it came in with a switch from Master), so it is locked
        at once.
        </remarks>
        """
        kids = xbmc.getCondVisibility("Skin.HasSetting(kids_mode_active)")
        unlocked = kids and xbmc.getCondVisibility("System.IsMaster")
        if not unlocked:
            if kids:
                self._parent_seen_locked = True
            self._parent_since = None
            self._parent_saw_settings = False
            return
        if not self._parent_seen_locked:
            # Master mode came in with the profile (unlocked in Master,
            # then a switch to Kids) rather than from the Parent button,
            # which this helper would have seen happen: lock at once.
            _dlog("parent mode: found on at the start of Kids, locked")
            self._parent_seen_locked = True
            xbmc.executebuiltin("Mastermode")
            return
        now = time.time()
        if self._parent_since is None:
            self._parent_since = now
            _dlog("parent mode: on")
        in_settings = xbmc.getCondVisibility("Window.IsActive(skinsettings)")
        if in_settings:
            self._parent_saw_settings = True
        expired = now - self._parent_since >= self.PARENT_MODE_SECS
        left = self._parent_saw_settings and not in_settings
        if not (expired or left):
            return
        _dlog("parent mode: locked again ({0})".format("ten minutes" if expired else "left Skin Settings"))
        self._parent_since = None
        self._parent_saw_settings = False
        xbmc.executebuiltin("Mastermode")
        xbmc.executebuiltin("Dialog.Close(all,true)")
        xbmc.executebuiltin("ReplaceWindow(home)")

    def update_profile_switch_lock(self):
        """
        <summary>
        Lift the Profile button's lockout (Window(home).Property
        (profile_switching)) PROFILE_SWITCH_LOCK_SECS after it was set.
        </summary>
        <remarks>
        Fast tick. Home properties outlive a profile switch, so the helper
        of the profile just loaded finds the property its predecessor set
        and times it from its own first sight of it.
        </remarks>
        """
        if not _home_window().getProperty("profile_switching"):
            self._profile_switch_at = None
            return
        now = time.time()
        if self._profile_switch_at is None:
            self._profile_switch_at = now
        elif now - self._profile_switch_at >= self.PROFILE_SWITCH_LOCK_SECS:
            self._profile_switch_at = None
            _home_window().clearProperty("profile_switching")

    def _profile_switch(self):
        """
        <summary>
        The Profile button: in the master profile log off to Kodi's profile
        picker; in the Kids or Adult profile load the master, which asks the
        master code (Grown Ups, Back to Master).
        </summary>
        <remarks>
        Refused while the lockout from an earlier press is still on. The
        master's name comes from Profiles.GetProfiles, where Kodi lists the
        master first; it is quoted, so a name with a comma still works, and
        kept out of the log. In a Kids profile with other Kids profiles on
        the box, the press opens _kids_switch_pick instead (KIDS-MULTI).
        </remarks>
        """
        win = _home_window()
        if win.getProperty("profile_switching"):
            return
        me = xbmc.getInfoLabel("System.ProfileName")
        others = kids_siblings(self._kids_profiles, me)
        if (xbmc.getCondVisibility("Skin.HasSetting(kids_mode_active)")
                and not self._is_master_profile() and others):
            # KIDS-MULTI: the other Kids profiles, or Grown Ups; asked off
            # the main loop, and the lockout only once a choice is made
            self._spawn_dialog(lambda: self._kids_switch_pick(others))
            return
        win.setProperty("profile_switching", "1")
        self._profile_switch_at = time.time()
        moded = xbmc.getCondVisibility(
            "Skin.HasSetting(kids_mode_active) | Skin.HasSetting(adult_mode_active)")
        if not moded or self._is_master_profile():
            _dlog("profile button: log off to the picker")
            xbmc.executebuiltin("System.LogOff")
            return
        rows = _result_rows(_jsonrpc("Profiles.GetProfiles"), "profiles")
        master = rows[0].get("label") if rows else ""
        if not master:
            _dlog("profile button: no master profile name, log off instead")
            xbmc.executebuiltin("System.LogOff")
            return
        _dlog("profile button: back to the master profile")
        xbmc.executebuiltin('LoadProfile("{0}",prompt)'.format(master.replace('"', "")))

    def _kids_switch_pick(self, others):
        """
        <summary>
        Worker: the Kids Profile button with other Kids profiles on the box:
        one of them, or Grown Ups, with the master code (KIDS-MULTI).
        </summary>
        <param name="others">The other Kids profiles' names.</param>
        <remarks>
        Nothing else is offered: not the master by name, not Adult, not
        Kodi's own profile list. LoadProfile with prompt asks a code only for
        a profile that has one: a sister Kids profile with no lock code of
        its own is one press, and one with a code still asks it. The setup
        does not check this. Cancel changes nothing and leaves no lockout.
        </remarks>
        """
        options = list(others) + [_L(32090)]
        picked = xbmcgui.Dialog().select(_L(32091), options)
        if picked < 0:
            return
        win = _home_window()
        if win.getProperty("profile_switching"):
            return
        win.setProperty("profile_switching", "1")
        self._profile_switch_at = time.time()
        if picked < len(others):
            _dlog("profile button: to another Kids profile")
            xbmc.executebuiltin('LoadProfile("{0}",prompt)'.format(others[picked].replace('"', "")))
            return
        rows = _result_rows(_jsonrpc("Profiles.GetProfiles"), "profiles")
        master = rows[0].get("label") if rows else ""
        if not master:
            _dlog("profile button: no master profile name, log off instead")
            xbmc.executebuiltin("System.LogOff")
            return
        _dlog("profile button: back to the master profile")
        xbmc.executebuiltin('LoadProfile("{0}",prompt)'.format(master.replace('"', "")))

    # ---- Guided setup (KIDS-SETUP, roadmap item 45, 07/12/2026) -----------
    # <summary>The master profile's list of profiles, read for names, folders
    # and lock ticks; the lock code in it is never read.</summary>
    PROFILES_FILE = "special://masterprofile/profiles.xml"

    def _profile_setup(self):
        """
        <summary>
        Worker: check this box is ready for Kids and Adult modes, show what is
        ready, missing or could not be checked for every chosen Kids and Adult
        profile, then offer a switch into a Kids profile to finish: a yes or
        no with one Kids profile, a pick of which (32087) with several. With
        any Adult profile chosen, Kodi's login screen being off is a missing
        row (32086) and the box is not ready.
        </summary>
        <remarks>
        Master profile only. The skin cannot create profiles, Jellyfin users
        or locks, so it reports and says what to do. Each chosen profile's
        own files are read from here: guisettings.xml for the skin, the
        Addons database for the Jellyfin add-on being on, the add-on's
        settings for Add-on paths, the skin's radarr.json for a key, and
        profiles.xml for the lock ticks; System.HasLoginScreen for Adult,
        since with the login screen off Kodi starts in the last profile used
        without asking its code. Nothing is written and no profile
        name reaches the log. The switch at the end is review point 2: the
        first start in Kids applies the flags.
        </remarks>
        """
        if not self._is_master_profile():
            return
        dialog = xbmcgui.Dialog()
        heading = _L(32066)
        entries = profile_entries(_read_text(self.PROFILES_FILE))
        kids = profile_list(xbmc.getInfoLabel("Skin.String(kids_mode_profile)"))
        # Kids wins for a name on both lists, as in profile_mode_flags, so
        # the report does not ask Adult's checks of a Kids profile
        adult = [n for n in profile_list(xbmc.getInfoLabel("Skin.String(adult_mode_profile)"))
                 if n not in kids]
        rows, ready = setup_rows(
            entries, kids, adult,
            xbmc.getCondVisibility("System.HasLocks"),
            xbmc.getCondVisibility("System.HasLoginScreen"),
            lambda entry, is_kids: profile_checks(entry, is_kids, _read_text, _addon_enabled))
        words = {"ok": _L(32076), "missing": _L(32077), "unknown": _L(32078), "off": _L(32062)}
        lines = ["{0}: {1}".format(
            _L(text) if isinstance(text, int) else
            ("    " + _L(text[1]) if text[0] == "check" else "{0} ({1})".format(_L(text[0]), text[1])),
            words[state]) for text, state in rows]
        lines += ["", _L(32079), "", _L(32080), "", _L(32081), "", _L(32082), "", _L(32083)]
        if not ready:
            lines += ["", _L(32085)]
        dialog.textviewer(heading, "\n".join(lines))
        _dlog("kids setup: report shown, ready={0}".format(ready))
        if not (ready and kids):
            return
        if len(kids) == 1:
            target = kids[0] if dialog.yesno(heading, _L(32084)) else ""
        else:
            # KIDS-MULTI: several Kids profiles, so ask which to finish in
            picked = dialog.select(_L(32087), kids)
            target = kids[picked] if picked >= 0 else ""
        if target:
            xbmc.executebuiltin('LoadProfile("{0}",prompt)'.format(target.replace('"', "")))

    HOME_FOCUS_TICKS = 12      # fast ticks update_home_focus keeps looking, about three seconds
    HOME_MENU_ID = 9000        # Home.xml: the tile row
    HOME_CORNER_BAR_ID = 9190  # Home.xml: the group holding the corner bar

    def update_home_focus(self):
        """
        <summary>
        Give Home a focused control when it has none after the tiles were
        published.
        </summary>
        <remarks>
        Fast tick, and idle except for a few ticks after update_tiles has
        written. Every tile is visible only once its Tile.N.Kind property
        exists, and those are first written three seconds after the service
        starts, by which time Home has already tried to focus an empty menu
        and given up; Kodi does not try again when the menu fills. Home then
        sat with nothing lit and swallowed the first key press. With every
        tile set to Off there is no menu to focus at all, so the corner bar
        is focused instead, which is the only way left to reach Settings.
        Does nothing while another window or a dialog is in front, or once
        anything on Home has focus.
        </remarks>
        """
        if self._home_focus_checks <= 0:
            return
        self._home_focus_checks -= 1
        if (not xbmc.getCondVisibility("Window.IsActive(home)")
                or xbmc.getCondVisibility("System.HasActiveModalDialog")):
            return
        if xbmc.getInfoLabel("System.CurrentControlID").strip():
            self._home_focus_checks = 0
            return
        target = self.HOME_MENU_ID if self._tiles_shown else self.HOME_CORNER_BAR_ID
        xbmc.executebuiltin("SetFocus({0})".format(target))

    STARTUP_WATCH_TICKS = 240  # fast ticks update_startup_fallback keeps watching, about a minute

    def update_startup_fallback(self):
        """
        <summary>
        Leave the startup splash if its own one shot alarm did not manage to.
        </summary>
        <remarks>
        Fast tick, for the first minute after the service starts and only
        until the splash has been seen to go. Startup.xml hands over to the
        configured startup window from an alarm that fires once, a second
        after it loads. Kodi refuses ReplaceWindow while a modal dialog is
        up (an add-on's first run prompt, say), and nothing tried again, so
        the splash could be left on screen with no controls once the dialog
        closed. This is that second try: the same ReplaceWindow, as soon as
        the splash is in front with no dialog over it.
        </remarks>
        """
        if self._startup_watch <= 0:
            return
        self._startup_watch -= 1
        if not xbmc.getCondVisibility("Window.IsActive(startup)"):
            if self._startup_watch < self.STARTUP_WATCH_TICKS - 8:
                # Gone, and has been for a couple of seconds: the hand over
                # worked, nothing more to watch for.
                self._startup_watch = 0
            return
        if xbmc.getCondVisibility("System.HasActiveModalDialog"):
            return
        target = xbmc.getInfoLabel("System.StartupWindow").strip()
        if target:
            _dlog("startup: the splash was still up, handing over to {0}".format(target))
            xbmc.executebuiltin("ReplaceWindow({0})".format(target))
            # Give it time to act before trying again.
            self._startup_watch = min(self._startup_watch, self.STARTUP_WATCH_TICKS) - 8

    def update_tile_command(self):
        """
        <summary>
        Watch Skin.String(tile_command): run:N opens the favourite behind
        tile N, pick:N asks which favourite that tile should hold.
        </summary>
        <remarks>Cheap enough to call every tick. The pick is a blocking
        select dialog, so it goes through _spawn_dialog.</remarks>
        """
        cmd = self._take_command("tile_command", lower=True)
        if not cmd or ":" not in cmd:
            return
        verb, _sep, number = cmd.partition(":")
        n = self._safe_int(number, 0)
        if not 1 <= n <= self.TILE_SLOTS:
            return
        if verb == "run":
            self._tile_run(n)
        elif verb == "pick":
            self._spawn_dialog(lambda: self._tile_pick(n))

    def _tile_run(self, n):
        """
        <summary>
        Execute the favourite named in Skin.String(tileN_fav).
        </summary>
        <param name="n">1-based slot number.</param>
        <remarks>Favourites are matched by name against the parsed
        favourites.xml, which is reloaded when it changed on disk, so a
        favourite renamed in Kodi simply stops matching until the tile is
        picked again.</remarks>
        """
        name = xbmc.getInfoLabel("Skin.String(tile{0}_fav)".format(n)).strip()
        self._read_favourites()
        for item in self._fav_all:
            # Compared the way _set_skin_string stored it: double quotes
            # dropped, edges trimmed. A favourite named with either could be
            # picked for a tile and then never ran.
            if name and item["name"].replace('"', '').strip() == name:
                _dlog("tile %d runs favourite %r: %s" % (n, name, item["action"]))
                xbmc.executebuiltin(item["action"])
                return
        _dlog("tile %d: favourite %r not found" % (n, name), xbmc.LOGWARNING)
        # "Not chosen yet" only when that is true; a name that no longer
        # matches anything means the favourite was renamed or removed.
        xbmcgui.Dialog().notification(
            _L(31000), _L(31576) if name else _L(31501),
            xbmcgui.NOTIFICATION_INFO, 3500)

    def _tile_pick(self, n):
        """
        <summary>
        Dialog thread: choose a favourite for tile N from Kodi's list and
        make the tile a favourite tile.
        </summary>
        <param name="n">1-based slot number.</param>
        """
        self._read_favourites()
        names = [item["name"] for item in self._fav_all if item["name"]]
        if not names:
            xbmcgui.Dialog().notification(_L(31000), _L(31499), xbmcgui.NOTIFICATION_INFO, 3500)
            return
        current = xbmc.getInfoLabel("Skin.String(tile{0}_fav)".format(n)).strip()
        preselect = names.index(current) if current in names else -1
        choice = xbmcgui.Dialog().select(_L(31498).format(n), names, preselect=preselect)
        if choice < 0:
            return
        _set_skin_string("tile{0}_fav".format(n), names[choice])
        _set_skin_string("tile{0}".format(n), "fav")
        _dlog("tile %d set to favourite %r" % (n, names[choice]))

    def update_accent(self):
        """
        <summary>
        Keep Skin.String(accent_custom_hi) as a lighter shade of the custom
        accent the colour picker stored in Skin.String(accent_custom), and
        Skin.String(accent_custom_text) as the shade text on it should take
        (ACCENT-TEXT, roadmap item 48: "dark" or "light", see
        accent_text_shade).
        </summary>
        <remarks>
        Fast ticker, one infolabel read a tick, a write only when the picked
        value changes. The shade is the accent blended a third of the way to
        white, channel by channel, alpha kept, which is roughly the step
        between the preset accents and their preset highlights in
        Includes.xml. A value that is not eight hex digits leaves the
        highlight alone rather than publishing rubbish.
        </remarks>
        """
        value = xbmc.getInfoLabel("Skin.String(accent_custom)").strip().upper()
        if value == self._accent_custom_seen:
            return
        self._accent_custom_seen = value
        if not re.fullmatch(r"[0-9A-F]{8}", value):
            _set_skin_string("accent_custom_hi", "")
            _set_skin_string("accent_custom_text", "")
            return
        lighter = accent_highlight(value)
        _set_skin_string("accent_custom_hi", lighter)
        # ACCENT-TEXT: the XML's accent_light expression reads this for a
        # custom accent; the presets are judged in the XML itself.
        shade = accent_text_shade(value)
        _set_skin_string("accent_custom_text", shade)
        _dlog("accent: custom {0} -> highlight {1}, text {2}".format(value, lighter, shade))

    # PHONE-KEYBOARD (roadmap item 25). Type into Kodi's keyboard from a
    # phone: a page the helper serves on the LAN address, reached through
    # a QR code on the keyboard dialog, with the text sent on by Kodi's
    # own Input.SendText.
    PHONE_RETRY_SECS = 30.0
    PHONE_CODE_DIR = "special://profile/addon_data/skin.functional/"
    PHONE_PROPS = ("phone_keyboard_qr", "phone_keyboard_address")

    def update_phone_keyboard(self):
        """
        <summary>
        Slow ticker: run the phone page while Skin.HasSetting(phone_keyboard)
        is on, on the port in Skin.String(phone_port), and publish its code.
        </summary>
        <remarks>
        The token lives in Skin.String(phone_token), made when the switch
        goes on and dropped when it goes off, so the code is the same across
        restarts and changes only when the switch is used or the address or
        port change; BACKUP_SKIP_KEYS keeps it out of the settings snapshot.
        A public address is never served: the page is for the box's own
        network, and the LAN address is judged by ipaddress before any bind.
        A start that fails (port in use, no network yet, a public address)
        is logged once per kind and tried again after PHONE_RETRY_SECS; nothing is
        published until the bind succeeds, so the dialog never shows a code
        that leads nowhere. A port outside 1024 to 65535 is not used and its
        string is cleared, so the settings row shows the port in use. While
        the server runs its two properties are put back every tick, since a
        skin reload drops them. The code is written once per address as a PNG
        under PHONE_CODE_DIR, named by phone_keyboard.code_name, and its
        path and the bare address go out as Home properties, which
        DialogKeyboard.xml shows. Off, the server stops, the properties
        clear and the token is dropped; the files stay (nothing is deleted).

        WEB-SETTINGS (item 50): the same server carries the settings page
        while _web_wanted says so, on the same port and address, so it runs
        while either switch is on. With only the settings page on, the
        keyboard token is empty and its page refuses every request. A change
        of either page's state restarts the server, and _web_announce
        publishes the settings address and code for the Add-ons page.
        </remarks>
        """
        on = xbmc.getCondVisibility("Skin.HasSetting(phone_keyboard)")
        web = self._web_wanted()
        if not on and xbmc.getInfoLabel("Skin.String(phone_token)").strip():
            # off means no token, whether or not a server ever came up
            _set_skin_string("phone_token", "")
        if not on and not web:
            if self._phone_server is not None or self._phone_url or self._web_url:
                self._phone_stop()
            self._phone_retry_at = 0.0
            self._phone_said = ""
            return
        stored = xbmc.getInfoLabel("Skin.String(phone_port)").strip()
        port = self._safe_int(stored, 0)
        if not 1024 <= port <= 65535:
            port = phone_keyboard.DEFAULT_PORT
            if stored:
                # the row shows the string: one the server will not use goes
                _set_skin_string("phone_port", "")
                _dlog("phone keyboard: port {0!r} is out of range, back to {1}".format(stored, port))
        token = xbmc.getInfoLabel("Skin.String(phone_token)").strip() if on else ""
        if on and not token:
            token = phone_keyboard.new_token()
            _set_skin_string("phone_token", token)
        address = phone_keyboard.lan_address()
        if address and not self._phone_address_ok(address):
            if self._phone_server is not None:
                self._phone_stop()
            self._phone_retry_at = time.monotonic() + self.PHONE_RETRY_SECS
            self._phone_trouble("the box's address is public, not serving", xbmc.LOGWARNING)
            return
        server = self._phone_server
        if server is not None and (server.port != port or server.token != token or server.address != address
                                   or getattr(server, "settings", None) is not self._web_site):
            self._phone_stop()
            server = None
        if server is None:
            if time.monotonic() < self._phone_retry_at:
                return
            if not address:
                self._phone_retry_at = time.monotonic() + self.PHONE_RETRY_SECS
                self._phone_trouble("no network address yet, trying again shortly")
                return
            try:
                # settings only when that page is on, so the keyboard alone starts as it always did
                extra = {"settings": self._web_site} if self._web_site is not None else {}
                server = phone_keyboard.PhoneServer(address, port, token, self._phone_field_open, self._phone_deliver,
                                                    **extra)
            except OSError as exc:
                self._phone_retry_at = time.monotonic() + self.PHONE_RETRY_SECS
                self._phone_trouble("could not listen on port {0} ({1}), trying again shortly".format(
                    port, type(exc).__name__), xbmc.LOGWARNING)
                return
            self._phone_server = server
            self._phone_said = ""
            _dlog("phone keyboard: listening on port {0}".format(port))
        if not on:
            if self._phone_url:
                self._phone_url = ""
                for key in self.PHONE_PROPS:
                    self._theme_prop(key, "")
        elif server.url != self._phone_url:
            self._phone_announce(server)
        else:
            # a skin reload drops Home properties; _theme_prop writes only on a change
            self._theme_prop("phone_keyboard_qr", getattr(self, "_phone_code", ""))
            self._theme_prop("phone_keyboard_address", "{0}:{1}".format(server.address, server.port))
        if getattr(server, "settings_url", "") != self._web_url:
            self._web_announce(server)
        elif self._web_url:
            self._theme_prop("web_settings_qr", getattr(self, "_web_code", ""))
            self._theme_prop("web_settings_address", self._web_url)

    def _phone_trouble(self, text, level=xbmc.LOGINFO):
        """
        <summary>Log a start trouble once per kind, not every retry.</summary>
        <param name="text">The message, after the feature's prefix.</param>
        <param name="level">Kodi log level.</param>
        """
        if text != self._phone_said:
            self._phone_said = text
            _dlog("phone keyboard: " + text, level)

    def _phone_announce(self, server):
        """
        <summary>Write the code for a running server and publish its path and address.</summary>
        <param name="server">The PhoneServer.</param>
        <remarks>The PNG is written only when its file is not there yet.
        A failure to write it is logged and the address is still published
        without a code, so the dialog shows the address to type by hand.</remarks>
        """
        folder = xbmcvfs.translatePath(self.PHONE_CODE_DIR)
        if not xbmcvfs.exists(folder):
            xbmcvfs.mkdirs(folder)
        path = xbmcvfs.translatePath(self.PHONE_CODE_DIR + phone_keyboard.code_name(server.url))
        code = ""
        try:
            if not xbmcvfs.exists(path):
                with xbmcvfs.File(path, "w") as fh:
                    if fh.write(phone_keyboard.png_bytes(phone_keyboard.qr_matrix(server.url))) is False:
                        raise OSError("short write")
            code = path
        except Exception:  # noqa: BLE001
            _dlog("phone keyboard: the code could not be written ({0})".format(sys.exc_info()[0].__name__), xbmc.LOGWARNING)
        self._theme_prop("phone_keyboard_qr", code)
        self._theme_prop("phone_keyboard_address", "{0}:{1}".format(server.address, server.port))
        self._phone_code = code
        self._phone_url = server.url

    WEB_PROPS = ("web_settings_qr", "web_settings_address")
    # Class defaults for the settings page state, so a helper made without
    # running __init__ (as the tests do) still reads them; __init__ sets the same.
    _web_site = None
    _web_url = ""
    _web_code = ""
    _web_code_turn = 0
    _web_reset_sent = False
    # <summary>The skin strings that mark this profile as a Kids or an Adult
    # one; the settings page is never served while either is set.</summary>
    WEB_PROFILE_GUARD = "Skin.HasSetting(kids_mode_active) | Skin.HasSetting(adult_mode_active)"

    def _web_wanted(self):
        """
        <summary>WEB-SETTINGS: whether the settings page should be served now,
        making or dropping its SettingsSite to match.</summary>
        <returns>True while Settings From a Browser is on, this is not a Kids
        or Adult profile, and the page has not sat idle past
        web_settings.IDLE_SECS. In a Kids or Adult profile the switch itself
        is reset, as on idle.</returns>
        <remarks>The token is made when the switch goes on and kept only in
        memory, so a restart of Kodi gives a new one. Idle, the switch is
        reset, as if turned off on the TV, and the page stops. The map is
        read from settings_map.json beside this file; a map that cannot be
        read is logged and the page is not served.</remarks>
        """
        switch = xbmc.getCondVisibility("Skin.HasSetting(web_settings)")
        if not switch:
            self._web_reset_sent = False
        on = switch and not self._web_reset_sent
        if on and xbmc.getCondVisibility(self.WEB_PROFILE_GUARD):
            # a Kids or Adult profile turns the switch off, not only the page,
            # so the page never comes back by itself when the flag clears
            xbmc.executebuiltin("Skin.Reset(web_settings)")
            self._web_reset_sent = True
            _dlog("settings page: switched off in a Kids or Adult profile")
            on = False
        site = self._web_site
        if on and site is not None and site.idle_for() > web_settings.IDLE_SECS:
            # posted, not applied at once: _web_reset_sent keeps the page off
            # until the switch reads off, so it is not made again meanwhile
            xbmc.executebuiltin("Skin.Reset(web_settings)")
            self._web_reset_sent = True
            _dlog("settings page: idle for {0} minutes, switched off".format(web_settings.IDLE_SECS // 60))
            on = False
        if not on:
            self._web_site = None
            return False
        if site is None:
            path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "settings_map.json")
            try:
                with open(path, encoding="utf-8") as fh:
                    data = json.load(fh)
            except (OSError, ValueError) as exc:
                self._phone_trouble("the settings map could not be read ({0})".format(type(exc).__name__),
                                    xbmc.LOGWARNING)
                return False
            self._web_site = web_settings.SettingsSite(data, _jsonrpc, hooks=self._web_hooks())
            _dlog("settings page: switched on")
        return True

    # WEB-SETTINGS (item 50, sub item 4): seconds Test Connection from the
    # page waits for Radarr, short of the page server's 20 s connection cap.
    WEB_RADARR_TIMEOUT = 8

    def _web_hooks(self):
        """
        <summary>WEB-SETTINGS: what the settings page may ask of the helper beyond skin strings.</summary>
        <returns>The hooks dict web_settings.SettingsSite takes.</returns>
        <remarks>secret_set runs on the main loop through apply_web_settings;
        the rest run on the page server's thread, one at a time. None of
        them logs the key, the text or an address.</remarks>
        """
        return {
            "secret_set": self._web_secret_set,
            "secret_state": lambda: {"radarr_key": bool(self._radarr_config().get("key"))},
            "radarr_test": lambda: self._radarr_check(self.WEB_RADARR_TIMEOUT),
            "export_lists": self._web_export_lists,
            # WEB-LISTS: Manage Lists, through the same checks and locks as
            # the JellyStat dashboard's writes (lists_api.py).
            "lists_view": lambda: lists_api.phone_view(self),
            "lists_change": lambda change: lists_api.phone_change(self, change),
            "blocked": lambda: bool(xbmc.getCondVisibility(self.WEB_PROFILE_GUARD)),
        }

    def _web_secret_set(self, name, value):
        """
        <summary>WEB-SETTINGS: stores a new Radarr API key sent from the settings page.</summary>
        <param name="name">The secret row's name; only "radarr_key" is known.</param>
        <param name="value">The key, already held to letters and digits.</param>
        <returns>True once radarr.json is written.</returns>
        <remarks>Runs on the main loop. The TV's own key prompt runs on the
        dialog thread and writes the same dict and file, so the two could in
        principle meet; the window is a file write wide, the last writer
        wins, and a failed write puts the key in memory back as the file
        has it.</remarks>
        """
        if name != "radarr_key":
            return False
        cfg = self._radarr_config()
        old = cfg["key"]
        cfg["key"] = value
        if self._radarr_save():
            return True
        # not on disk: keep memory as the file is, so nothing uses an unsaved key
        cfg["key"] = old
        return False

    def _web_export_lists(self):
        """
        <summary>WEB-SETTINGS: lists.json as Export Lists would copy it, for the page to download.</summary>
        <returns>The file's bytes, or None when it could not be read.</returns>
        <remarks>Read from disk without saving first, unlike _lists_export:
        a save runs builtins and moves the kept previous copy aside, neither
        of which belongs on the page server's thread or should repeat each
        time the button is pressed. Every edit is saved as it is made, so
        the file is the lists as they are. Refused while the file on disk
        is frozen (unreadable).</remarks>
        """
        if self._lists_frozen:
            return None
        try:
            # under the save's own lock: a save moves the file aside before
            # renaming the new one in, and a read between would find nothing
            with self._lists_io_lock:
                with open(self._lists_path(), "rb") as fh:
                    return fh.read()
        except OSError:
            return None

    def apply_web_settings(self):
        """
        <summary>
        Fast ticker, WEB-SETTINGS (item 50, sub item 3): applies the changes
        the settings page has queued, so a change lands within a tick.
        </summary>
        <remarks>
        The builtins run here, on the service's own thread, never on the
        server's. In a Kids or Adult profile every waiting change is refused
        (WEB_PROFILE_GUARD), ahead of _web_wanted switching the page off.
        web_settings.SettingsSite.run_pending checks each row's enable
        condition on the box and logs nothing.
        </remarks>
        """
        site = self._web_site
        if site is None:
            return
        blocked = bool(xbmc.getCondVisibility(self.WEB_PROFILE_GUARD))
        site.run_pending(xbmc.getCondVisibility, xbmc.executebuiltin, blocked)

    def _web_announce(self, server):
        """
        <summary>WEB-SETTINGS: write the settings page's code and publish it
        and the address for the Add-ons page to show, or clear them when the
        page is off.</summary>
        <param name="server">The running PhoneServer.</param>
        <remarks>The token changes every time the switch goes on, so the code
        is written to one of two files in turn, settings-qr-a.png and
        settings-qr-b.png, each overwritten in its turn: a new path each time
        keeps Kodi's texture cache from showing the old code, and the folder
        never holds more than two (nothing is deleted).</remarks>
        """
        url = getattr(server, "settings_url", "")
        self._web_url = url
        if not url:
            self._web_code = ""
            for key in self.WEB_PROPS:
                self._theme_prop(key, "")
            return
        folder = xbmcvfs.translatePath(self.PHONE_CODE_DIR)
        if not xbmcvfs.exists(folder):
            xbmcvfs.mkdirs(folder)
        self._web_code_turn = 1 - self._web_code_turn
        path = xbmcvfs.translatePath(self.PHONE_CODE_DIR + "settings-qr-%s.png" % "ab"[self._web_code_turn])
        code = ""
        try:
            with xbmcvfs.File(path, "w") as fh:
                if fh.write(phone_keyboard.png_bytes(phone_keyboard.qr_matrix(url))) is False:
                    raise OSError("short write")
            code = path
        except Exception:  # noqa: BLE001
            _dlog("settings page: the code could not be written ({0})".format(sys.exc_info()[0].__name__),
                  xbmc.LOGWARNING)
        self._web_code = code
        self._theme_prop("web_settings_qr", code)
        self._theme_prop("web_settings_address", url)

    def _phone_stop(self):
        """<summary>Stop the page server and clear what the dialog shows.</summary>"""
        server, self._phone_server = self._phone_server, None
        if server is not None:
            try:
                server.stop()
            except Exception:  # noqa: BLE001
                _dlog("phone keyboard: stop failed:\n{0}".format(traceback.format_exc()), xbmc.LOGWARNING)
            _dlog("phone keyboard: stopped")
        self._phone_url = ""
        self._web_url = ""
        for key in self.PHONE_PROPS + self.WEB_PROPS:
            self._theme_prop(key, "")

    @staticmethod
    def _phone_address_ok(address):
        """
        <summary>Whether an address is one the page may be served on: private, link local or carrier grade NAT, never public.</summary>
        <param name="address">Dotted IPv4.</param>
        <returns>True for a network of the box's own.</returns>
        """
        try:
            ip = ipaddress.ip_address(address)
        except ValueError:
            return False
        return not ip.is_global and not ip.is_loopback and not ip.is_unspecified

    @staticmethod
    def _phone_field_open():
        """
        <summary>Whether Kodi's keyboard dialog is up, so typed text has somewhere to go.</summary>
        <returns>True while the keyboard dialog is active.</returns>
        """
        return bool(xbmc.getCondVisibility("Window.IsActive(virtualkeyboard)"))

    @staticmethod
    def _phone_deliver(text, done):
        """
        <summary>Type text into the open keyboard through Kodi's own call.</summary>
        <param name="text">What was typed on the phone.</param>
        <param name="done">True to press the keyboard's OK as well.</param>
        <remarks>Input.SendText replaces the field's contents with the text
        and, with done, closes the dialog as OK would. Called on the
        server's thread; Kodi's JSON-RPC is safe from any thread.</remarks>
        """
        _jsonrpc("Input.SendText", {"text": text, "done": bool(done)})

    # WALLPAPER-ACCENT (roadmap item 24). The accent that follows the
    # background: Skin.String(accent_color) is "wallpaper", the service
    # samples the picture on show and publishes the colour as Home
    # properties that AccentColor, AccentHiColor and accent_light read.
    WALL_ADDON = "script.module.pil"
    WALL_CACHE_MAX = 64
    WALL_SIZE = (48, 48)
    WALL_PROPS = ("accent_wallpaper", "accent_wallpaper_hi", "accent_wallpaper_text")
    WALL_RETRY_SECS = 120.0          # a picture that could not be read is tried again after this
    WALL_PIXELS_MAX = 16 * 1000 * 1000   # a picture that is not a JPEG and has more pixels than this is not decoded

    def update_wallpaper_accent(self):
        """
        <summary>
        Slow ticker: while the accent is set to follow the wallpaper, keep
        the Home properties accent_wallpaper, accent_wallpaper_hi and
        accent_wallpaper_text in step with the picture on show.
        </summary>
        <remarks>
        The picture is Window(home).Property(home_bg_fanart), which the
        slideshow modes publish, else the static image in
        Skin.String(home_background). The folder slideshow without the step
        buttons and the focused title's fanart are drawn by the XML alone,
        so the service cannot see them and the accent stays on the last
        picture it could. Decoding needs the Pillow module add-on
        (WALL_ADDON), declared optional in addon.xml: the first tick after
        the pick with it missing offers to install it in the dialog slot,
        and until it lands the properties stay empty, so AccentColor falls
        through to its default. Sampling runs on its own thread, one
        picture at a time, with the colours kept per picture so a
        slideshow that comes round again costs nothing; a picture that
        could not be read is tried again after WALL_RETRY_SECS and keeps
        the last colour meanwhile. The properties are written again on
        every tick they differ, which puts them back after a skin reload.
        Any other pick clears the properties once. The offer is made on a
        pick taken during this run, not on every start, so a declined
        install is not asked about again until Wallpaper is picked afresh.
        </remarks>
        """
        pick = xbmc.getInfoLabel("Skin.String(accent_color)").strip()
        # a pick made before this start is not fresh: no second offer on every launch
        fresh_pick = self._wall_pick is not None and pick != self._wall_pick
        was_wallpaper = self._wall_pick == "wallpaper"
        self._wall_pick = pick
        if pick != "wallpaper":
            if was_wallpaper:
                self._wall_source = None
                for key in self.WALL_PROPS:
                    self._theme_prop(key, "")
            return
        if self._wall_thread is not None and self._wall_thread.is_alive():
            return
        try:
            from PIL import Image  # noqa: F401  (the optional dependency)
        except ImportError:
            if fresh_pick:
                _dlog("wallpaper accent: {0} is not installed, offering it".format(self.WALL_ADDON))
                self._spawn_dialog(self._wall_offer)
            return
        source = _home_window().getProperty("home_bg_fanart").strip()
        if not source and xbmc.getInfoLabel("Skin.String(bg_mode)") == "image":
            source = xbmc.getInfoLabel("Skin.String(home_background)").strip()
        colour = self._wall_cache.get(source) if source else ""
        if source != self._wall_source:
            self._wall_source = source
            if not source:
                for key in self.WALL_PROPS:
                    self._theme_prop(key, "")
                return
        if not source:
            return
        if colour:
            # every tick: a skin reload drops Home properties; _theme_prop writes only on a change
            self._wall_publish(colour)
            return
        # no colour yet: a first sample, or one that failed and is due again.
        # The same picture staying on show must not shut the retry out.
        if time.monotonic() - self._wall_failed.get(source, -self.WALL_RETRY_SECS) < self.WALL_RETRY_SECS:
            return
        self._wall_thread = threading.Thread(
            target=self._wall_worker, args=(source,), name="functional-wallpaper", daemon=True)
        self._wall_thread.start()

    def _wall_offer(self):
        """
        <summary>Runs in the dialog slot: offer to install the Pillow module add-on.</summary>
        <remarks>
        Kodi's InstallAddon asks again in its own words and installs in the
        background; this waits up to a minute for it to land, then adds the
        module's lib folder to sys.path, since Kodi built this service's
        path at start without it. The next tick then samples. A declined
        offer, or one that never lands, leaves the pick where it is with the
        default accent and says so once.
        </remarks>
        """
        dialog = xbmcgui.Dialog()
        if not dialog.yesno(_L(32002), _L(32003)):
            dialog.notification(_L(32002), _L(32004), xbmcgui.NOTIFICATION_INFO)
            return
        xbmc.executebuiltin("InstallAddon({0})".format(self.WALL_ADDON))
        monitor = xbmc.Monitor()
        for _ in range(60):
            if xbmc.getCondVisibility("System.HasAddon({0})".format(self.WALL_ADDON)):
                break
            if monitor.waitForAbort(1):
                return
        else:
            _dlog("wallpaper accent: {0} not installed after a minute".format(self.WALL_ADDON))
            dialog.notification(_L(32002), _L(32004), xbmcgui.NOTIFICATION_INFO)
            return
        # Kodi built this service's import path at start, before the module
        # existed, so its lib folder is added by hand for the rest of the run.
        try:
            lib = os.path.join(xbmcaddon.Addon(self.WALL_ADDON).getAddonInfo("path"), "lib")
            if lib not in sys.path:
                sys.path.append(lib)
            _dlog("wallpaper accent: {0} installed, its lib folder added to the path".format(self.WALL_ADDON))
        except RuntimeError:
            _dlog("wallpaper accent: {0} installed but its path could not be read".format(self.WALL_ADDON), xbmc.LOGWARNING)

    def _wall_publish(self, colour):
        """
        <summary>Write the three wallpaper accent properties for one colour.</summary>
        <param name="colour">Eight hex digits, or "" to clear them.</param>
        """
        self._theme_prop("accent_wallpaper", colour)
        self._theme_prop("accent_wallpaper_hi", accent_highlight(colour))
        self._theme_prop("accent_wallpaper_text", accent_text_shade(colour))

    def _wall_worker(self, source):
        """
        <summary>Thread body: read, decode and sample one picture, then publish.</summary>
        <param name="source">The picture as the skin names it: an image://
        wrapped URL from the slideshow or a plain path from the static image.</param>
        <remarks>
        A picture that cannot be read or decoded is logged and noted in
        _wall_failed so it is not tried again for WALL_RETRY_SECS; the
        properties are left as they were, which keeps the last good colour
        on screen. The colour is published only while the pick is still
        Wallpaper and the picture is still the one on show, so a sample
        that finishes after either moved on changes nothing. A failure of
        any kind is logged, never raised.
        </remarks>
        """
        try:
            colour = ""
            data = self._wall_read(source)
            if data:
                from PIL import Image
                with Image.open(io.BytesIO(data)) as img:
                    if img.format != "JPEG" and img.size[0] * img.size[1] > self.WALL_PIXELS_MAX:
                        # only a JPEG decodes small (draft); anything else this
                        # large would be held in memory whole
                        raise ValueError("picture too large to sample")
                    img.draft("RGB", (self.WALL_SIZE[0] * 4, self.WALL_SIZE[1] * 4))
                    small = img.convert("RGB")
                    small.thumbnail(self.WALL_SIZE)
                    raw = small.tobytes()
                    colour = wallpaper_accent(zip(raw[0::3], raw[1::3], raw[2::3]))
            if not colour:
                self._wall_failed[source] = time.monotonic()
                _dlog("wallpaper accent: nothing usable from picture {0}".format(_wall_short(source)), xbmc.LOGWARNING)
                return
            if len(self._wall_cache) >= self.WALL_CACHE_MAX:
                self._wall_cache.clear()
            self._wall_cache[source] = colour
            self._wall_failed.pop(source, None)
            _dlog("wallpaper accent: {0} from picture {1}".format(colour, _wall_short(source)))
            if self._wall_pick == "wallpaper" and self._wall_source == source:
                self._wall_publish(colour)
        except Exception:  # noqa: BLE001
            # noted as a failure too, or the ticker would try it every second
            self._wall_failed[source] = time.monotonic()
            _dlog("wallpaper accent failed:\n{0}".format(traceback.format_exc()), xbmc.LOGWARNING)

    def _wall_read(self, source):
        """
        <summary>The bytes of a picture the skin shows, from Kodi's own cache when it has one.</summary>
        <param name="source">An image:// wrapped URL or a plain path.</param>
        <returns>The file's bytes, or b"" when nothing could be read.</returns>
        <remarks>
        An image:// name is unwrapped to the URL inside it. Kodi keeps a
        cached copy of every picture it has drawn under special://thumbnails,
        found through Textures.GetTextures by URL, and that copy is read
        first: it is local, small and already decoded once. Failing that the
        URL or path itself is read through xbmcvfs, which covers http,
        smb, nfs and local files alike, capped at WALL_READ_MAX bytes.
        </remarks>
        """
        url = source
        if url.startswith("image://"):
            url = urllib.parse.unquote(url[len("image://"):].rstrip("/"))
        reply = _jsonrpc("Textures.GetTextures", {
            "properties": ["cachedurl"],
            "filter": {"field": "url", "operator": "is", "value": url}})
        textures = ((reply or {}).get("result") or {}).get("textures") or []
        candidates = []
        for tex in textures:
            cached = (tex or {}).get("cachedurl") or ""
            if cached:
                if not cached.startswith("special://"):
                    cached = "special://thumbnails/" + cached
                candidates.append(xbmcvfs.translatePath(cached))
        candidates.append(url)
        for path in candidates:
            try:
                with xbmcvfs.File(path) as fh:
                    data = fh.readBytes(self.WALL_READ_MAX)
                if data:
                    return bytes(data)
            except Exception:  # noqa: BLE001
                _dlog("wallpaper accent: could not read picture {0}".format(_wall_short(path)))
        return b""

    WALL_READ_MAX = 12 * 1024 * 1024

    # BG-BLUR (12/12/2026): Blur on the Background page. Kodi 21 cannot blur
    # a picture in the skin, so update_bg_blur makes a blurred copy with
    # Pillow (script.module.pil, the optional dependency Wallpaper accent
    # already uses) and publishes its path as home_bg_blur, which
    # SkinBackground draws over the sharp picture. Each level is a Gaussian
    # radius at BLUR_SIZE; Kodi scales the copy up to the screen, which
    # softens it further, so the radii are small.
    BLUR_LEVELS = {"light": 4, "medium": 8, "heavy": 14, "max": 24}
    BLUR_SIZE = (640, 360)
    BLUR_DIR = "special://profile/addon_data/skin.functional/blur/"
    BLUR_RETRY_SECS = 300.0

    @classmethod
    def _blur_path(cls, source, level):
        """
        <summary>BG-BLUR: where the blurred copy of one picture at one level lives.</summary>
        <param name="source">The picture as the skin names it.</param>
        <param name="level">A key of BLUR_LEVELS.</param>
        <returns>A special:// path under BLUR_DIR, named by a hash of the
        picture and the level, so a picture and level always map to the same
        file and two pictures never share one.</returns>
        """
        digest = hashlib.sha1(source.encode("utf-8")).hexdigest()[:20]
        return "{0}{1}_{2}.jpg".format(cls.BLUR_DIR, digest, level)

    def update_bg_blur(self):
        """
        <summary>
        BG-BLUR: keep home_bg_blur on Home pointing at a blurred copy of the
        background picture on show, at the strength Skin.String(bg_blur) picks.
        </summary>
        <remarks>
        Slow tick. Blur Off, no picture, or no copy yet: the property is
        cleared and the picture shows sharp. A copy made or found once this
        run is remembered, so the file is looked for at most once per
        picture and level; otherwise one worker thread at a time makes it,
        and a failed one is not tried again for BLUR_RETRY_SECS. Without
        Pillow nothing is blurred and that is logged once; the row's help
        says so. The picture is the slideshow's home_bg_fanart, or in Image
        mode the chosen picture, the same source Wallpaper accent samples.
        Whether the copy shows all the time or only while decluttered is the
        XML's choice (Blur Only While Decluttered). Copies are never removed:
        BLUR_SIZE JPEGs of blurred pictures are small, and removing them is
        left for Rob to decide (12/12/2026).
        </remarks>
        """
        level = xbmc.getInfoLabel("Skin.String(bg_blur)").strip()
        source = _home_window().getProperty("home_bg_fanart").strip()
        if not source and xbmc.getInfoLabel("Skin.String(bg_mode)") == "image":
            source = xbmc.getInfoLabel("Skin.String(home_background)").strip()
        if level not in self.BLUR_LEVELS or not source:
            self._theme_prop("home_bg_blur", "")
            return
        path = self._blur_path(source, level)
        done = getattr(self, "_blur_done", None)
        if done is None:
            done = self._blur_done = set()
        if path in done:
            # every tick: a skin reload drops Home properties; _theme_prop writes only on a change
            self._theme_prop("home_bg_blur", path)
            return
        self._theme_prop("home_bg_blur", "")
        thread = getattr(self, "_blur_thread", None)
        if thread is not None and thread.is_alive():
            return
        if xbmcvfs.exists(path):
            done.add(path)
            self._theme_prop("home_bg_blur", path)
            return
        failed = getattr(self, "_blur_failed", None)
        if failed is None:
            failed = self._blur_failed = {}
        if time.monotonic() - failed.get((source, level), -self.BLUR_RETRY_SECS) < self.BLUR_RETRY_SECS:
            return
        try:
            from PIL import Image  # noqa: F401  (the optional dependency)
        except ImportError:
            if not getattr(self, "_blur_no_pil", False):
                self._blur_no_pil = True
                _dlog("background blur: {0} is not installed, the background stays sharp".format(self.WALL_ADDON))
            return
        self._blur_thread = threading.Thread(
            target=self._blur_worker, args=(source, level, path), name="functional-blur", daemon=True)
        self._blur_thread.start()

    def _blur_worker(self, source, level, path):
        """
        <summary>BG-BLUR thread body: read, shrink, blur and save one picture.</summary>
        <param name="source">The picture as the skin names it.</param>
        <param name="level">A key of BLUR_LEVELS.</param>
        <param name="path">Where the copy goes, from _blur_path.</param>
        <remarks>
        Reads through _wall_read, so Kodi's own cached copy is used when it
        has one. Shrinks to cover BLUR_SIZE before blurring, which keeps the
        work small on a slow box; a JPEG decodes small through draft, and
        anything else larger than WALL_PIXELS_MAX is refused rather than held
        in memory whole. Written to a part file and renamed, so the skin
        never draws a half written copy. Success adds the path to
        _blur_done and the next tick publishes it; a failure of any kind is
        logged and timed in _blur_failed, never raised.
        </remarks>
        """
        try:
            data = self._wall_read(source)
            if not data:
                raise ValueError("picture could not be read")
            from PIL import Image, ImageFilter
            width, height = self.BLUR_SIZE
            with Image.open(io.BytesIO(data)) as img:
                if img.format != "JPEG" and img.size[0] * img.size[1] > self.WALL_PIXELS_MAX:
                    raise ValueError("picture too large to blur")
                img.draft("RGB", (width * 2, height * 2))
                pic = img.convert("RGB")
            scale = max(float(width) / pic.size[0], float(height) / pic.size[1])
            pic = pic.resize((max(1, int(round(pic.size[0] * scale))),
                              max(1, int(round(pic.size[1] * scale)))))
            pic = pic.filter(ImageFilter.GaussianBlur(self.BLUR_LEVELS[level]))
            real = xbmcvfs.translatePath(path)
            folder = os.path.dirname(real)
            if not os.path.isdir(folder):
                os.makedirs(folder)
            part = real + ".part"
            pic.save(part, "JPEG", quality=80)
            os.replace(part, real)
            self._blur_done.add(path)
            _dlog("background blur: made a {0} copy of {1}".format(level, _wall_short(source)))
        except Exception as exc:  # noqa: BLE001
            self._blur_failed[(source, level)] = time.monotonic()
            _dlog("background blur: could not blur {0}: {1}".format(_wall_short(source), exc), xbmc.LOGWARNING)

    # THEME-SEASON. Seasonal themes: see update_theme.
    THEME_NAMES = ("halloween", "devilsnight", "christmas", "christmaseve")
    HALLOWEEN_THEMES = ("halloween", "devilsnight")
    CHRISTMAS_THEMES = ("christmas", "christmaseve")
    # colors/<name>.xml for each theme, by Kodi's name for the set
    THEME_COLOURS = {"halloween": "halloween", "devilsnight": "halloween",
                     "christmas": "christmas", "christmaseve": "christmas"}
    THEME_COLOURS_DEFAULT = "SKINDEFAULT"
    # COLOUR-THEMES (roadmap item 23): the Colours row's values, each a
    # colors/<name>.xml of its own, in force when no seasonal theme is.
    COLOUR_THEMES = ("light", "dim")
    SLEIGH_SECS = 16.5                 # XmasSleigh's crossing is 16 s
    SLEIGH_LAND_SECS = 20.5            # and the landing 20 s
    THEME_LOOK_EVERY = 30.0            # seconds between reads of Kodi's colour setting
    # SKIN-SWITCH: seconds Functional must have been live, after a switch
    # from another skin, before the colour set may be changed (see note_live).
    THEME_LIVE_SETTLE = 15.0
    # LOOK-FONT (THEMES, 08/12/2026): the Themes page. A theme is
    # Skin.String(look), empty for Off; each theme gives a default for the
    # font, the text size and the selector, and each of those has its own
    # row that overrides it, empty meaning Theme's Choice. LOOKS holds the
    # defaults; LOOK_FONTS and LOOK_SIZES the values the rows may hold, by
    # the family and size names build_fonts.py uses for its font sets.
    # LOOK-SELECTOR: "selector" is the theme's Selector; LOOK_SKINTHEMES are
    # the presets that also ship as texture themes (media/NAME.xbt, made by
    # build_selector_art.py) for the buttons. Plain and a user's own picture
    # leave the buttons on Kodi's SKINDEFAULT.
    LOOKS = {"": {"font": "noto", "size": "normal", "selector": "plain"},
             "comic": {"font": "comic", "size": "normal", "selector": "burst"}}
    LOOK_SKINTHEMES = ("burst", "hearts", "planes")
    LOOK_SKINTHEME_DEFAULT = "SKINDEFAULT"
    # LOOK-RELOAD (08/12/2026): every write of the colours, the font set or
    # the texture theme reloads the skin, and Kodi 21.3 has crashed on an
    # action arriving mid reload. Writes are kept THEME_RELOAD_GAP seconds
    # apart, all three sharing the gap. Setting the texture theme also makes
    # Kodi set the colour and font settings to the theme's name (seen on
    # the test Kodi 08/12/2026), so those names count as ours for both and
    # are put right on the following rounds.
    THEME_RELOAD_GAP = 12.0
    # LOOK-NOTICE (12/12/2026): seconds the first reload after leaving Skin
    # Settings is held back, so the "applying your new look" notice can be
    # read before the screen reloads under it.
    LOOK_NOTICE_HOLD = 5.0
    LOOK_FONTS = {"noto": "Noto", "comic": "Comic"}
    LOOK_SIZES = {"smaller": "Smaller", "normal": "Normal", "larger": "Larger", "largest": "Largest"}
    LOOK_FONTSET_DEFAULT = "Default"
    CROW_LAND_SECS = 6.5               # ThemeCrow's landing slide is 6 s
    CROW_LEAVE_SECS = 5.5              # and its take off 5 s

    @classmethod
    def _season_theme(cls, now, halloween=True, christmas=True):
        """
        <summary>
        The theme the calendar asks for at the given local time, or "".
        </summary>
        <param name="now">A time.struct_time in local time.</param>
        <param name="halloween">Let the Halloween season count.</param>
        <param name="christmas">Let the Christmas season count.</param>
        <returns>"devilsnight" on 30 October, "halloween" on 29 and 31
        October; "christmaseve" on 24 December, "christmas" from the first
        Saturday of December to the end of 26 December; otherwise "".</returns>
        <remarks>
        Local time on purpose: a season starts and ends at the box's own
        midnight. One exception: Christmas Eve runs on until ten past
        midnight, so Santa's sleigh, which sets off at 23:59:40, finishes
        landing on the roof before the theme turns to Christmas Day. The
        two flags are the two "every year" switches in Skin Settings.
        </remarks>
        """
        if halloween and now.tm_mon == 10 and now.tm_mday >= 29:
            return "devilsnight" if now.tm_mday == 30 else "halloween"
        if christmas and now.tm_mon == 12:
            first_saturday = 1 + (5 - datetime.date(now.tm_year, 12, 1).weekday()) % 7
            if now.tm_mday == 24 or (now.tm_mday == 25 and now.tm_hour == 0 and now.tm_min < 10):
                return "christmaseve"
            if first_saturday <= now.tm_mday <= 26:
                return "christmas"
        return ""

    @classmethod
    def _look_fontset(cls, look, font, size):
        """
        <summary>
        LOOK-FONT: the Kodi font set for a theme and the Font and Text Size
        rows, each row winning over the theme unless it is Theme's Choice.
        </summary>
        <param name="look">Skin.String(look): "" (Off) or a key of LOOKS.</param>
        <param name="font">Skin.String(look_font): "" or a key of LOOK_FONTS.</param>
        <param name="size">Skin.String(look_size): "" or a key of LOOK_SIZES.</param>
        <returns>"Default" for Noto Sans at Normal, otherwise Family_Size as
        build_fonts.py names its sets.</returns>
        <remarks>Anything unknown counts as empty, so a stale or hand typed
        value falls back to the theme, and an unknown theme to Off.</remarks>
        """
        defaults = cls.LOOKS.get(look, cls.LOOKS[""])
        family = cls.LOOK_FONTS[font if font in cls.LOOK_FONTS else defaults["font"]]
        step = cls.LOOK_SIZES[size if size in cls.LOOK_SIZES else defaults["size"]]
        if family == "Noto" and step == "Normal":
            return cls.LOOK_FONTSET_DEFAULT
        return "%s_%s" % (family, step)

    @classmethod
    def _look_fontsets(cls):
        """
        <summary>Every font set the Themes page can ask for.</summary>
        <returns>A set of font set ids, Default included.</returns>
        """
        return {cls._look_fontset("", f, s) for f in cls.LOOK_FONTS for s in cls.LOOK_SIZES}

    def _theme_reload_free(self, now):
        """
        <summary>LOOK-RELOAD: whether a reload write may happen now.</summary>
        <param name="now">time.monotonic().</param>
        <returns>True when no colour, font set or texture theme write has
        happened in the last THEME_RELOAD_GAP seconds.</returns>
        <remarks>Read with getattr so a helper built without __init__, as
        the tests do, starts free.</remarks>
        """
        last = getattr(self, "_theme_reload_at", None)
        return last is None or now - last >= self.THEME_RELOAD_GAP

    @classmethod
    def _look_skintheme(cls, look, selector):
        """
        <summary>
        LOOK-SELECTOR: Kodi's texture theme for a theme and the Selector row,
        the row winning unless it is Theme's Choice.
        </summary>
        <param name="look">Skin.String(look): "" (Off) or a key of LOOKS.</param>
        <param name="selector">Skin.String(look_sel_sub), the Sub Menu
        Selector (LOOK-SPLIT): "", plain or a preset.</param>
        <returns>A preset's name when the selector in force is one of
        LOOK_SKINTHEMES, otherwise SKINDEFAULT.</returns>
        <remarks>Only the buttons follow this: the Home menu, posters and
        lists have their own selector rows, worked out in the XML. Anything
        unknown counts as Theme's Choice.</remarks>
        """
        if selector not in cls.LOOK_SKINTHEMES + ("plain", "own"):
            selector = cls.LOOKS.get(look, cls.LOOKS[""])["selector"]
        return selector if selector in cls.LOOK_SKINTHEMES else cls.LOOK_SKINTHEME_DEFAULT

    def _look_update(self, colours, picks=()):
        """
        <summary>
        LOOK-FONT: publish the theme in force as look_name on Home and bring
        Kodi's font set in step with the theme and the Font and Text Size
        rows, the buttons' texture theme in step with the Sub Menu Selector
        row (LOOK-SELECTOR, LOOK-SPLIT), and Kodi's colour set in step with the season.
        </summary>
        <param name="colours">The colour set update_theme worked out.</param>
        <param name="picks">LOOK-NOTICE: the seasonal and colour picks from
        update_theme, so _look_notice can tell a change the user made from
        one the calendar made.</param>
        <remarks>Called from update_theme on the slow tick, after the
        colours, so a theme that changes both costs two skin reloads (seen
        on the test Kodi 08/12/2026), never a loop. LOOK-RELOAD: the
        texture theme is tried first, because Kodi copies its name into the
        colour and font settings, then the colours, then the font set; the
        shared THEME_RELOAD_GAP lets one of them write per gap, so Kodi never
        gets two reloads at once.</remarks>
        """
        look = xbmc.getInfoLabel("Skin.String(look)").strip()
        if look not in self.LOOKS:
            look = ""
        self._theme_prop("look_name", look)
        sel_sub = xbmc.getInfoLabel("Skin.String(look_sel_sub)").strip()
        font = xbmc.getInfoLabel("Skin.String(look_font)").strip()
        size = xbmc.getInfoLabel("Skin.String(look_size)").strip()
        skintheme = self._look_skintheme(look, sel_sub)
        fontset = self._look_fontset(look, font, size)
        # LOOK-NOTICE: before the writers, so it can hold the first reload back.
        self._look_notice((skintheme, colours, fontset),
                          tuple(picks) + (look, sel_sub, font, size))
        self._theme_skintheme(skintheme)
        self._theme_colours(colours)
        self._theme_font(fontset)

    def _look_notice(self, want, picks):
        """
        <summary>
        LOOK-NOTICE: tell the user, with a Kodi notification, that a new look
        is on its way when they leave Skin Settings, and again once it is in place.
        </summary>
        <param name="want">(texture theme, colour set, font set) the writers are asked for.</param>
        <param name="picks">Everything the user can pick that feeds want.</param>
        <remarks>
        Asked for 12/12/2026: Skin Settings says changes apply immediately,
        but a theme, font, text size, Sub Menu selector or colour change
        waits until Skin Settings closes and then reloads the skin up to
        three times, THEME_RELOAD_GAP apart. A notice is due only when want
        and picks both changed, so a season starting by itself stays quiet,
        and none on the first round after a start. Nothing is said while
        Skin Settings is open. On leaving, if any writer still has to
        write, the first notice goes up and the first reload is held back
        LOOK_NOTICE_HOLD seconds through the shared LOOK-RELOAD clock, so
        the notice is read before the screen reloads under it; with media
        playing it says the look applies when playback stops, because the
        writers wait for that. The second notice waits until all three
        writers have confirmed Kodi's settings and THEME_RELOAD_GAP has
        passed since the last reload write, so it never lands mid reload,
        which is when Kodi 21.3 has crashed. A change put back before
        leaving says nothing. State is read with getattr, so a helper the
        tests build without __init__ starts quiet.
        </remarks>
        """
        now = time.monotonic()
        seen = getattr(self, "_look_seen", None)
        self._look_seen = (want, picks)
        if seen is None:
            return
        if want != seen[0] and picks != seen[1]:
            self._look_pending = True
        if not getattr(self, "_look_pending", False):
            return
        if xbmc.getCondVisibility("Window.IsActive(skinsettings)"):
            return
        settled = (getattr(self, "_theme_skin_ok", None), getattr(self, "_theme_colours_ok", None),
                   getattr(self, "_theme_font_ok", None)) == tuple(want)
        last = getattr(self, "_theme_reload_at", None)
        if not getattr(self, "_look_told", False):
            if settled:
                self._look_pending = False
                return
            self._look_told = True
            playing = xbmc.getCondVisibility("Player.HasMedia")
            _dlog("theme: new look on its way, notice shown")
            xbmcgui.Dialog().notification(
                _L(31000), _L(32183 if playing else 32182), xbmcgui.NOTIFICATION_INFO, 8000)
            hold = now - self.THEME_RELOAD_GAP + self.LOOK_NOTICE_HOLD
            if last is None or last < hold:
                self._theme_reload_at = hold
            return
        if settled and (last is None or now - last >= self.THEME_RELOAD_GAP):
            self._look_pending = False
            self._look_told = False
            _dlog("theme: new look in place, notice shown")
            xbmcgui.Dialog().notification(
                _L(31000), _L(32184), xbmcgui.NOTIFICATION_INFO, 5000)

    def _theme_font(self, fontset):
        """
        <summary>
        LOOK-FONT: bring Kodi's font set setting (lookandfeel.font) to the
        given set when it is safe to reload the skin.
        </summary>
        <param name="fontset">A set id from _look_fontset.</param>
        <returns>True when the setting was written this time (a reload is
        on its way), otherwise False.</returns>
        <remarks>
        The same rules as _theme_colours, with its own clock: a change
        reloads the skin, so it waits while anything plays, a modal dialog
        is up, Skin Settings or the start up window is open, or Functional
        has not been live for THEME_LIVE_SETTLE seconds; the setting is read
        at most every THEME_LOOK_EVERY seconds once it matches; no write
        within THEME_RELOAD_GAP of any other reload write (LOOK-RELOAD); and
        going back to Default only happens from one of our own sets or a
        texture theme name Kodi copied in, so a set somebody picked by hand
        in Kodi's settings is left be (a set named after one of our texture
        themes cannot be told apart and is put right). Its state is
        read with getattr so a helper the tests build without __init__
        starts with nothing confirmed.
        </remarks>
        """
        now = time.monotonic()
        since = getattr(self, "_theme_live_since", 0.0)
        if since is None or now - since < self.THEME_LIVE_SETTLE:
            return False
        if (fontset == getattr(self, "_theme_font_ok", None)
                and now - getattr(self, "_theme_font_at", 0.0) < self.THEME_LOOK_EVERY):
            return False
        reply = _jsonrpc("Settings.GetSettingValue", {"setting": "lookandfeel.font"})
        current = ((reply or {}).get("result") or {}).get("value")
        if current is None:
            self._theme_font_at = now
            return False
        ours = self._look_fontsets() | set(self.LOOK_SKINTHEMES) | {self.LOOK_SKINTHEME_DEFAULT}
        if current == fontset or (fontset == self.LOOK_FONTSET_DEFAULT and current not in ours):
            self._theme_font_ok = fontset
            self._theme_font_at = now
            return False
        if xbmc.getCondVisibility(
                "Player.HasMedia | System.HasModalDialog | Window.IsActive(skinsettings) | Window.IsActive(startup)"):
            return False
        if not self._theme_reload_free(now):
            return False
        self._theme_reload_at = now
        _dlog("theme: font set {0} -> {1}, Kodi reloads the skin".format(current, fontset))
        reply = _jsonrpc("Settings.SetSettingValue", {"setting": "lookandfeel.font", "value": fontset})
        if (reply or {}).get("result") is not True:
            _dlog("theme: setting the font set failed: {0}".format(reply), xbmc.LOGWARNING)
        self._theme_font_ok = None
        self._theme_font_at = now
        return True

    def _theme_skintheme(self, skintheme):
        """
        <summary>
        LOOK-SELECTOR: bring Kodi's texture theme setting
        (lookandfeel.skintheme) to the given theme when it is safe to reload
        the skin, so the buttons' selector.png is the preset's.
        </summary>
        <param name="skintheme">A name from _look_skintheme.</param>
        <returns>True when the setting was written this time, otherwise False.</returns>
        <remarks>
        The same rules as _theme_font, with its own clock: nothing until
        Functional has been live THEME_LIVE_SETTLE seconds; read at most
        every THEME_LOOK_EVERY seconds once it matches; no write while
        anything plays, a modal dialog is up, or Skin Settings or the start
        up window is open; no write within THEME_RELOAD_GAP of any other
        reload write (LOOK-RELOAD); and back to SKINDEFAULT only from one of
        our own presets, so a texture theme somebody picked by hand is left
        be, unless it is one of ours by name. A write clears the colour and
        font confirmations, because Kodi copies the theme's name into both.
        </remarks>
        """
        now = time.monotonic()
        since = getattr(self, "_theme_live_since", 0.0)
        if since is None or now - since < self.THEME_LIVE_SETTLE:
            return False
        if (skintheme == getattr(self, "_theme_skin_ok", None)
                and now - getattr(self, "_theme_skin_at", 0.0) < self.THEME_LOOK_EVERY):
            return False
        reply = _jsonrpc("Settings.GetSettingValue", {"setting": "lookandfeel.skintheme"})
        current = ((reply or {}).get("result") or {}).get("value")
        if current is None:
            self._theme_skin_at = now
            return False
        if current == skintheme or (skintheme == self.LOOK_SKINTHEME_DEFAULT
                                    and current not in self.LOOK_SKINTHEMES):
            self._theme_skin_ok = skintheme
            self._theme_skin_at = now
            return False
        if xbmc.getCondVisibility(
                "Player.HasMedia | System.HasModalDialog | Window.IsActive(skinsettings) | Window.IsActive(startup)"):
            return False
        if not self._theme_reload_free(now):
            return False
        self._theme_reload_at = now
        _dlog("theme: texture theme {0} -> {1}, Kodi reloads the skin".format(current, skintheme))
        reply = _jsonrpc("Settings.SetSettingValue", {"setting": "lookandfeel.skintheme", "value": skintheme})
        if (reply or {}).get("result") is not True:
            _dlog("theme: setting the texture theme failed: {0}".format(reply), xbmc.LOGWARNING)
        self._theme_skin_ok = None
        self._theme_skin_at = now
        # Kodi copies the theme's name into the colour and font settings, so
        # their confirmations no longer hold: read them on the next free round.
        self._theme_colours_ok = None
        self._theme_font_ok = None
        return True

    @staticmethod
    def _theme_prop(key, value):
        """
        <summary>
        Write a Home property only when it differs from what is there.
        </summary>
        <param name="key">Property name.</param>
        <param name="value">New value; "" clears it.</param>
        <remarks>
        Compared against the window rather than a cached copy, so a property
        lost to a skin reload (the colour switch causes one) is put back on
        the next tick instead of waiting for the theme to change.
        </remarks>
        """
        home = _home_window()
        if home.getProperty(key) == value:
            return
        if value:
            home.setProperty(key, value)
        else:
            home.clearProperty(key)

    def update_greeting(self):
        """
        <summary>
        GREETING: publish the part of day as the Home property greeting_part,
        on the change only.
        </summary>
        <remarks>
        Slow tick. The XML gates everything else on the Show Greeting
        switch, so the property is published whether or not the switch is
        on; it is one short string once a day part changes.
        </remarks>
        """
        part = greeting_part(time.localtime().tm_hour)
        if part != getattr(self, "_greeting_last", None):
            self._greeting_last = part
            _set_home_property("greeting_part", part)

    def update_theme(self):
        """
        <summary>
        Work out the theme in force, publish it for the XML, keep Kodi's
        colour set in step with it, and drive the theme's moving parts.
        </summary>
        <remarks>
        Slow tick. The pick in Skin Settings is Skin.String(theme): empty,
        halloween, devilsnight, christmas or christmaseve. In season the
        calendar wins over the pick: from 29 to 31 October (Halloween, and
        Devil's Night on the 30th) unless Skin.HasSetting(theme_seasonal_off)
        is on, and from the first Saturday of December to the end of Boxing
        Day (Christmas, and Christmas Eve on the 24th) unless
        Skin.HasSetting(theme_christmas_off) is on. The result goes out as
        Home properties:
            theme_name      halloween, devilsnight, christmas, christmaseve or empty
            theme_seasonal  halloween or christmas while the calendar is the reason
            theme_level     0 to 3, the yearly build-up, see _theme_intro_check
            theme_crow, theme_spider1/2, theme_witch, theme_ghosts,
            theme_bats      see _theme_motion
            theme_sleigh    see _theme_sleigh
        The colours are Kodi's own lookandfeel.skincolors setting, see
        _theme_colours. With no theme in force they follow the Colours row
        instead, Skin.String(colour_theme): light or dim for its colour
        file, anything else for the skin default (COLOUR-THEMES, item 23).
        A colour set is not a theme: theme_name stays empty for it, so no
        seasonal scenery, accent or font follows. Everything else is the
        XML reading theme_name. The Themes page (LOOK-FONT) is separate from
        the seasons: see _look_update, called after the colours.
        </remarks>
        """
        manual = xbmc.getInfoLabel("Skin.String(theme)").strip()
        if manual not in self.THEME_NAMES:
            manual = ""
        colour_pick = xbmc.getInfoLabel("Skin.String(colour_theme)").strip()
        if colour_pick not in self.COLOUR_THEMES:
            colour_pick = ""
        seasonal = self._season_theme(
            time.localtime(),
            halloween=not xbmc.getCondVisibility("Skin.HasSetting(theme_seasonal_off)"),
            christmas=not xbmc.getCondVisibility("Skin.HasSetting(theme_christmas_off)"))
        want = seasonal or manual
        # The yearly build-up is Halloween's alone (THEME-CHRISTMAS).
        self._theme_intro_check(seasonal if seasonal in self.HALLOWEEN_THEMES else "", manual)
        if want != self._theme_seen:
            _dlog("theme: {0} (season {1}, pick {2})".format(
                want or "none", seasonal or "none", manual or "none"))
            self._theme_seen = want
        self._theme_prop("theme_name", want)
        season = ""
        if seasonal:
            season = "halloween" if seasonal in self.HALLOWEEN_THEMES else "christmas"
        self._theme_prop("theme_seasonal", season)
        if want:
            colours = self.THEME_COLOURS.get(want, self.THEME_COLOURS_DEFAULT)
        else:
            colours = colour_pick or self.THEME_COLOURS_DEFAULT
        # LOOK-NOTICE: the user's picks, so a change the calendar makes by
        # itself (a season starting) reloads quietly, without a notice.
        picks = (manual, colour_pick,
                 xbmc.getCondVisibility("Skin.HasSetting(theme_seasonal_off)"),
                 xbmc.getCondVisibility("Skin.HasSetting(theme_christmas_off)"))
        self._look_update(colours, picks)
        self._theme_motion(want)

    def _theme_intro_check(self, seasonal, manual):
        """
        <summary>
        Start the yearly build-up when the season switches Halloween on by
        itself for the first time this year.
        </summary>
        <param name="seasonal">The theme the calendar asks for, or "".</param>
        <param name="manual">The theme picked in Skin Settings, or "".</param>
        <remarks>
        Asked for on 12/10/2026: the first time each year, Halloween starts
        with the red tint alone and builds up over half an hour (INTRO);
        every other start, a restart of Kodi or a theme picked by hand,
        has everything at once. The year is kept in
        Skin.String(theme_intro_year) and written the moment the season is
        first met, so a restart part way through comes back at full
        strength rather than starting over. When that first meeting is on
        Devil's Night, or Halloween is already picked by hand, the year is
        spent without a build-up.
        </remarks>
        """
        if not seasonal:
            self._season_seen = False
            return
        if self._season_seen:
            return
        self._season_seen = True
        year = str(time.localtime().tm_year)
        if xbmc.getInfoLabel("Skin.String(theme_intro_year)").strip() == year:
            return
        _set_skin_string("theme_intro_year", year)
        if seasonal == "halloween" and manual != "halloween":
            self._intro_start = time.monotonic()
            self._intro_step = 0
            self._intro_level = 0
            _dlog("theme: first Halloween of {0}, starting the build-up".format(year))
        else:
            _dlog("theme: first season of {0} met as {1}, no build-up this year".format(year, seasonal))

    def _theme_colours(self, colours):
        """
        <summary>
        Bring Kodi's skin colour setting to the given colour set when it is
        safe to reload the skin.
        </summary>
        <param name="colours">A value of THEME_COLOURS or COLOUR_THEMES, or THEME_COLOURS_DEFAULT.</param>
        <returns>True when the setting was written this time, otherwise False.</returns>
        <remarks>
        LOOK-RELOAD: no write within THEME_RELOAD_GAP of any other reload
        write, and the texture theme names Kodi copies in count as ours.
        Changing lookandfeel.skincolors makes Kodi reload the skin, which
        flashes the screen and drops focus to the window's default, so the
        change waits while anything is playing, a modal dialog is up or
        Skin Settings is open; it lands the first quiet second after. The
        setting is read at most every THEME_LOOK_EVERY seconds once it
        matches. Going back to the default only happens from our own set:
        a colour set somebody picked by hand in Kodi's settings is left be,
        unless it carries one of our texture theme names, which Kodi copies
        in by itself (LOOK-RELOAD) and which is put right.
        A failed read or write is logged and tried again on the next round.

        SKIN-SWITCH: nothing is written until Functional has been the live
        skin for THEME_LIVE_SETTLE seconds after a switch from another skin
        (note_live keeps the clock). getSkinDir already answers
        skin.functional the moment lookandfeel.skin flips, before Kodi has
        loaded the skin or put up its "keep this skin?" question, so the
        modal guard below cannot see that question yet. A reload in that
        gap cancelled the question and Kodi fell back to the old skin,
        seen on 06/12/2026 with Christmas due on a fresh profile. Once the
        question is up the modal guard holds the write until it is
        answered. A helper that never had note_live called counts as
        settled, which is how the tests build it.
        </remarks>
        """
        now = time.monotonic()
        since = getattr(self, "_theme_live_since", 0.0)
        if since is None or now - since < self.THEME_LIVE_SETTLE:
            return False
        if colours == self._theme_colours_ok and now - self._theme_colours_at < self.THEME_LOOK_EVERY:
            return False
        reply = _jsonrpc("Settings.GetSettingValue", {"setting": "lookandfeel.skincolors"})
        current = ((reply or {}).get("result") or {}).get("value")
        if current is None:
            self._theme_colours_at = now
            return False
        ours = (set(self.THEME_COLOURS.values()) | set(self.COLOUR_THEMES)
                | set(self.LOOK_SKINTHEMES) | {self.LOOK_SKINTHEME_DEFAULT})
        if current == colours or (colours == self.THEME_COLOURS_DEFAULT and current not in ours):
            self._theme_colours_ok = colours
            self._theme_colours_at = now
            return False
        if xbmc.getCondVisibility(
                "Player.HasMedia | System.HasModalDialog | Window.IsActive(skinsettings) | Window.IsActive(startup)"):
            return False
        if not self._theme_reload_free(now):
            return False
        self._theme_reload_at = now
        _dlog("theme: skin colours {0} -> {1}, Kodi reloads the skin".format(current, colours))
        reply = _jsonrpc("Settings.SetSettingValue", {"setting": "lookandfeel.skincolors", "value": colours})
        if (reply or {}).get("result") is not True:
            _dlog("theme: setting the skin colours failed: {0}".format(reply), xbmc.LOGWARNING)
        self._theme_colours_ok = None
        self._theme_colours_at = now
        return True

    def note_live(self, is_live, first):
        """
        <summary>
        Keep the clock _theme_colours waits on: when Functional last became
        the live skin, or None while another skin is on screen.
        </summary>
        <param name="is_live">True when getSkinDir answers skin.functional.</param>
        <param name="first">True on the run loop's first look, when Kodi has
        just started rather than switched skins.</param>
        <remarks>
        SKIN-SWITCH. The run loop calls this on every change it logs as
        "live skin is ...". Live on the first look means Kodi started with
        Functional already in place: no switch is in flight, so the clock
        is set long settled and the startup window guard in
        _theme_colours holds the boot as before. Live after another skin
        means a switch is in flight and Kodi may not have drawn this skin
        or asked "keep this skin?" yet, so the clock starts now.
        </remarks>
        """
        if not is_live:
            self._theme_live_since = None
        elif first:
            self._theme_live_since = 0.0
        else:
            self._theme_live_since = time.monotonic()
            _dlog("theme: skin switch seen, colour changes wait {0:.0f} s".format(
                self.THEME_LIVE_SETTLE))

    # THEME-CREATURES. How long each creature is out, in seconds: the
    # animation time in Includes.xml plus a little, so the property is
    # never cleared while it is still on screen.
    SPIDER_SECS = {
        "a_fast": 3.5, "a_slow": 14.5, "b_fast": 3.5, "b_slow": 14.5,
        "c_fast": 3.1, "c_slow": 12.5, "d_fast": 3.1, "d_slow": 12.5,
        "drop_fast": 3.7, "drop_slow": 12.5,
    }
    WITCH_SECS = 11.5
    GHOST_SECS = 19.0                  # set b's second ghost starts 2.5 s late
    BATS_SECS = 9.0
    CREATURE_KEYS = ("theme_spider1", "theme_spider2", "theme_witch", "theme_ghosts", "theme_bats")
    # The yearly build-up: (seconds from the start, what, which). It runs
    # once a year, the first time the season switches Halloween on by
    # itself; see _theme_intro. "level" moves Window(home).Property
    # (theme_level): 0 the red tint and nothing else, 1 the fog and dark
    # corners roll in, 3 everything at random. Nine minutes of nothing
    # first, then it gathers pace over about half an hour. Level 2 used to
    # start the lightning; no theme has had any since it was asked to go
    # on 12/10/2026, so the build-up steps from 1 to 3.
    INTRO = (
        (0, "level", 0),
        (540, "spider", "a_fast"),
        (600, "spider", "b_fast"),
        (780, "witch", "rtl"),
        (960, "spider", "c_slow"),
        (1000, "spider", "d_fast"),
        (1140, "level", 1),
        (1230, "ghosts", "a"),
        (1350, "spider", "drop_slow"),
        (1360, "spider", "a_fast"),
        (1470, "bats", "1"),
        (1590, "witch", "ltr"),
        (1680, "spider", "b_slow"),
        (1690, "spider", "c_fast"),
        (1700, "spider", "d_fast"),
        (1800, "ghosts", "b"),
        (1920, "level", 3),
    )

    def _theme_motion(self, theme):
        """
        <summary>
        Step the crow, the creatures and the sleigh for the theme in force.
        </summary>
        <param name="theme">The theme update_theme settled on.</param>
        <remarks>
        Called once a second. The crow only exists on Devil's Night: it
        lands on Eric's stone, sits, now and then taps the stone or caws,
        and every four to seven minutes flies off and comes back a little
        later. Spiders, the witch, ghosts and bats are Halloween only:
        scripted by INTRO during the yearly build-up, at random after it
        (_theme_creatures_random). No theme has lightning: it was taken
        out of all of them when asked on 12/10/2026. Outside a Halloween theme every property
        is cleared and the timers start over, so the crow lands afresh
        when Devil's Night begins. Monotonic time throughout, so a clock
        step does not freeze or rush a state.
        </remarks>
        """
        now = time.monotonic()
        if theme not in self.THEME_NAMES:
            if self._crow_state is not None or self._theme_motion_live:
                self._crow_state = None
                self._theme_motion_live = False
                self._intro_start = None
                self._creatures = {}
                self._sleigh = ("", 0.0)
                for key in ("theme_crow", "theme_level", "theme_sleigh") + self.CREATURE_KEYS:
                    self._theme_prop(key, "")
            return
        if not self._theme_motion_live:
            self._theme_motion_live = True
            self._theme_next = {
                "spider": now + random.uniform(10, 30),
                "witch": now + random.uniform(60, 120),
                "ghosts": now + random.uniform(40, 90),
                "bats": now + random.uniform(20, 60),
            }

        level = 3
        if theme != "halloween":
            self._intro_start = None   # Devil's Night ends a build-up still running
        if self._intro_start is not None:
            level = self._theme_intro(now)
        elif theme == "halloween":
            self._theme_creatures_random(now)
        self._theme_prop("theme_level", str(level))

        if theme == "devilsnight":
            self._theme_crow(now)
        elif self._crow_state is not None:
            self._crow_state = None
            self._theme_prop("theme_crow", "")

        for key in self.CREATURE_KEYS:
            value, until = self._creatures.get(key, ("", 0.0))
            self._theme_prop(key, value if theme == "halloween" and now < until else "")

        self._theme_sleigh(theme, now)

    def _theme_sleigh(self, theme, now):
        """
        <summary>
        Step Santa's sleigh for the Christmas themes and publish it.
        </summary>
        <param name="theme">The theme in force.</param>
        <param name="now">time.monotonic() of this tick.</param>
        <remarks>
        THEME-CHRISTMAS. Window(home).Property(theme_sleigh) is rtl or ltr
        while it crosses the sky, landing while it comes down on the long
        roof, parked once it is there. It crosses every six to twelve
        minutes at Christmas and every one to two and a half minutes on
        Christmas Eve. At 23:59:40 on 24 December it sets off to land, so
        it touches down at midnight, and on Christmas Day it stays parked
        on the roof all day (Santa is down the chimney); on Boxing Day it
        crosses again. The landing goes by the wall clock, so it only
        happens on the real night, never for a Christmas Eve picked by hand.
        </remarks>
        """
        if theme not in self.CHRISTMAS_THEMES:
            self._sleigh_next = 0.0
            if self._sleigh[0]:
                self._sleigh = ("", 0.0)
                self._theme_prop("theme_sleigh", "")
            return
        state, until = self._sleigh
        lt = time.localtime()
        christmas_day = lt.tm_mon == 12 and lt.tm_mday == 25
        touchdown = (lt.tm_mon == 12 and lt.tm_mday == 24 and lt.tm_hour == 23
                     and lt.tm_min == 59 and lt.tm_sec >= 40)
        # No crossing may start in the last twenty seconds before touchdown:
        # one started at 23:59:38 was cut short by the landing and the
        # sleigh jumped. A crossing takes SLEIGH_SECS, so one started by
        # 23:59:20 is gone before 23:59:40.
        quiet = (lt.tm_mon == 12 and lt.tm_mday == 24 and lt.tm_hour == 23
                 and lt.tm_min == 59 and lt.tm_sec >= 20)
        if touchdown and state not in ("landing", "parked"):
            self._sleigh = ("landing", now + self.SLEIGH_LAND_SECS)
            _dlog("theme: Santa is landing")
        elif state == "landing" and now < until:
            pass  # still coming down; it lands just after midnight
        elif christmas_day:
            self._sleigh = ("parked", now + 3600)
        elif state in ("landing", "parked"):
            self._sleigh = ("", 0.0)
        elif not state or now >= until:
            if not state and self._sleigh_next == 0.0:
                self._sleigh_next = now + random.uniform(20, 60)
            if now >= until + 1.0 and now >= self._sleigh_next and not quiet:
                self._sleigh = (random.choice(("rtl", "ltr")), now + self.SLEIGH_SECS)
                gap = (60, 150) if theme == "christmaseve" else (360, 720)
                self._sleigh_next = now + self.SLEIGH_SECS + random.uniform(*gap)
        state, until = self._sleigh
        shown = state if state in ("landing", "parked") or now < until else ""
        self._theme_prop("theme_sleigh", shown)

    def _theme_intro(self, now):
        """
        <summary>
        Play the yearly build-up up to now and say what level it has reached.
        </summary>
        <param name="now">time.monotonic() of this tick.</param>
        <returns>The theme level, 0 to 3.</returns>
        <remarks>
        Steps fire in order as their time comes, each once; a spider goes
        to whichever slot is free, and is dropped if both are busy, which
        the timings in INTRO are spaced to avoid. When the last step has
        fired the build-up is over and the random scheduler takes over
        from the next tick, with its first creatures due straight away.
        </remarks>
        """
        elapsed = now - self._intro_start
        while self._intro_step < len(self.INTRO) and self.INTRO[self._intro_step][0] <= elapsed:
            _secs, what, which = self.INTRO[self._intro_step]
            self._intro_step += 1
            if what == "level":
                self._intro_level = which
                _dlog("theme: build-up level {0} at {1:.0f} s".format(which, elapsed))
            else:
                self._creature_start(what, which, now)
        if self._intro_step >= len(self.INTRO):
            self._intro_start = None
            for kind in self._theme_next:
                self._theme_next[kind] = now + random.uniform(5, 30)
            _dlog("theme: build-up over, everything at random from here")
        return self._intro_level

    def _theme_creatures_random(self, now):
        """
        <summary>
        Send the next creature out when it is due, at full strength.
        </summary>
        <param name="now">time.monotonic() of this tick.</param>
        <remarks>
        A spider every 40 seconds to two minutes, on a random path, fast
        a little over half the time; the witch every four to seven
        minutes; ghosts every two and a half to five and a half; bats
        every one to three. A creature that is due while its slot is
        still busy simply waits for the next tick.
        </remarks>
        """
        due = self._theme_next
        if now >= due["spider"]:
            path = random.choice(("a", "b", "c", "d", "drop"))
            speed = "fast" if random.random() < 0.55 else "slow"
            if self._creature_start("spider", "{0}_{1}".format(path, speed), now):
                due["spider"] = now + random.uniform(40, 120)
        if now >= due["witch"] and self._creature_start("witch", random.choice(("rtl", "ltr")), now):
            due["witch"] = now + random.uniform(240, 420)
        if now >= due["ghosts"] and self._creature_start("ghosts", random.choice(("a", "b")), now):
            due["ghosts"] = now + random.uniform(150, 330)
        if now >= due["bats"] and self._creature_start("bats", "1", now):
            due["bats"] = now + random.uniform(60, 180)

    def _creature_start(self, kind, value, now):
        """
        <summary>
        Put a creature out for as long as its animation runs.
        </summary>
        <param name="kind">spider, witch, ghosts or bats.</param>
        <param name="value">The property value its controls show on.</param>
        <param name="now">time.monotonic() of this tick.</param>
        <returns>True when it went out; False when its slot is busy.</returns>
        <remarks>
        A slot counts as busy for one second after its creature is done,
        so the property is cleared for at least a tick and the same
        creature twice in a row starts its animation from the beginning:
        Kodi only replays a Visible animation on a change of visibility.
        </remarks>
        """
        if kind == "spider":
            keys = ("theme_spider1", "theme_spider2")
            secs = self.SPIDER_SECS[value]
        else:
            keys = ("theme_" + kind,)
            secs = {"witch": self.WITCH_SECS, "ghosts": self.GHOST_SECS, "bats": self.BATS_SECS}[kind]
        for key in keys:
            _value, until = self._creatures.get(key, ("", 0.0))
            if now >= until + 1.0:
                self._creatures[key] = (value, now + secs)
                return True
        return False

    def _theme_crow(self, now):
        """
        <summary>
        Step the Devil's Night crow and publish its state.
        </summary>
        <param name="now">time.monotonic() of this tick.</param>
        """
        if self._crow_state is None:
            self._crow_set("landing", now, self.CROW_LAND_SECS)
            self._crow_leave_at = now + random.uniform(240, 420)
        elif now >= self._crow_until:
            state = self._crow_state
            if state == "landing" or state in ("tap", "caw"):
                self._crow_set("perched", now, random.uniform(6, 15))
            elif state == "perched":
                if now >= self._crow_leave_at:
                    self._crow_set("leaving", now, self.CROW_LEAVE_SECS)
                else:
                    roll = random.random()
                    if roll < 0.45:
                        self._crow_set("tap", now, 1.6)
                    elif roll < 0.8:
                        self._crow_set("caw", now, 1.4)
                    else:
                        self._crow_set("perched", now, random.uniform(5, 12))
            elif state == "leaving":
                self._crow_set("away", now, random.uniform(20, 45))
            else:
                self._crow_set("landing", now, self.CROW_LAND_SECS)
                self._crow_leave_at = now + random.uniform(240, 420)
        # Every tick, not only on a change: a skin reload can drop it.
        self._theme_prop("theme_crow", self._crow_state)

    def _crow_set(self, state, now, secs):
        """
        <summary>
        Move the crow to a state for a number of seconds and publish it.
        </summary>
        <param name="state">landing, perched, tap, caw, leaving or away.</param>
        <param name="now">time.monotonic() of this tick.</param>
        <param name="secs">How long the state lasts.</param>
        """
        self._crow_state = state
        self._crow_until = now + secs
        self._theme_prop("theme_crow", state)

    GENRE_ALL = "__all__"  # genre_command value for the picker's "All" row
    GENRE_TOGGLE = "__toggle__"  # DECADE-GENRES: "__toggle__:N" ticks or unticks picker slot N
    GENRE_PENDING_SECS = 3.0     # DECADE-GENRES-FIX: how long a node asked for counts as in force

    def update_genre_command(self):
        """
        <summary>
        Watch Skin.String(genre_command) and open the node for the genre the
        picker row asked for, keeping the age and search filters in force.
        </summary>
        <remarks>
        Fast tick. The value is the genre's name, or GENRE_ALL for the row
        that removes the genre. The picker used to load the genre's own
        library node directly, which threw away an age threshold or a search
        the list was already narrowed by; the other two filters stacked on a
        genre, but only in that order. Going through _age_node makes all
        three stack whichever is chosen last. With no age and no search the
        result is still the genre's own node, so nothing changes for a plain
        genre pick.
        </remarks>
        """
        value = self._take_command("genre_command")
        if not value:
            return
        path = (xbmc.getInfoLabel("Container.FolderPath") or "").strip()
        if not path.lower().startswith("videodb://"):
            _dlog("genre: not a library node, ignored: {0}".format(path[:80]))
            return
        kind = "tvshows" if path.lower().startswith("videodb://tvshows") else "movies"
        if value == self.GENRE_TOGGLE or value.startswith(self.GENRE_TOGGLE + ":"):
            # DECADE-GENRES: the ticked row adds its genre to the list in
            # force, or takes it out; the picker stays open. The row sends
            # its slot number, so two rows ticked inside a second are two
            # different commands for _take_command's repeat guard.
            slot = self._safe_int(value[len(self.GENRE_TOGGLE) + 1:], 0)
            name = _home_window().getProperty("GenrePick.%d.Label" % slot) if slot > 0 else ""
            if not name:
                return
            # DECADE-GENRES-FIX: Container.Update lands a moment later, so a
            # second tick before it builds on the list the first asked for,
            # not on the node still on screen.
            pending = self._genre_pending
            if pending and time.time() - pending[0] < self.GENRE_PENDING_SECS and path != pending[1]:
                genre = list(pending[2])
            else:
                genre = self._genres_for_path(path)
            genre = [g for g in genre if g != name] if name in genre else genre + [name]
        else:
            genre = "" if value == self.GENRE_ALL else value
        years = self._safe_int(xbmc.getInfoLabel("Skin.String(age_filter)"), 0)
        text = self._age_rule_from_path(path, "title")
        target = self._age_node(kind, years, genre, text, self._decade_filter())
        self._genre_pending = (time.time(), target, list(genre) if isinstance(genre, list) else ([genre] if genre else []))
        _dlog("genre: {0} {1!r} older than {2}y search {3!r} -> {4}".format(
            kind, genre, years, text, target[:100]))
        xbmc.executebuiltin("Container.Update({0})".format(target))
        self._age_last_path = None

    def update_search_command(self):
        """
        <summary>
        Watch Skin.String(search_command): "prompt" asks for text and
        reloads the node on screen filtered to titles containing it,
        "clear" reloads it without that rule. Cheap enough to call every tick.
        </summary>
        <remarks>
        The prompt is a blocking keyboard dialog, so it runs through
        _spawn_dialog. Movies and TV show nodes go through _age_node, so the
        search stacks on the genre and age the screen already shows; an
        episode list keeps its own path and gains an episodes playlist with
        the title rule appended as a further query parameter, which is the
        form Kodi honours on a path that already carries tvshowid. Kodi's
        own Filter action was tried first and rejected: on library nodes it
        opens the advanced media filter dialog rather than a keyboard.
        </remarks>
        """
        cmd = self._take_command("search_command", lower=True)
        if cmd == "prompt":
            self._spawn_dialog(self._search_prompt)
        elif cmd == "clear":
            # Off the loop as well: at the collections level a clear can
            # need the library (the names of the state still in force).
            self._spawn_dialog(lambda: self._search_apply(""))

    def _search_prompt(self):
        """
        <summary>
        Dialog thread: ask for the search text, seeded with the text in
        force, and apply it. An empty answer clears the search.
        </summary>
        <remarks>
        xbmc.Keyboard rather than Dialog().input, because input() returns
        the same empty string for Back as for an emptied field. Backing out
        of the keyboard used to clear a search that was in force, and on a
        set, actor or year node with no search it sent the viewer to the
        plain titles node. Only a confirmed answer is applied now.
        </remarks>
        """
        current = xbmc.getInfoLabel("Skin.String(search_active)").strip()
        keyboard = xbmc.Keyboard(current, _L(31479))
        keyboard.doModal()
        if not keyboard.isConfirmed():
            return
        text = (keyboard.getText() or "").strip()
        if not text and not current:
            return  # nothing in force and nothing asked for: leave the node alone
        self._search_apply(text)

    def _search_apply(self, text):
        """
        <summary>
        Reload the node on screen with a title rule for text, or without
        one when text is empty.
        </summary>
        <param name="text">Text the title must contain, "" to clear.</param>
        <remarks>
        Container.Update rather than ActivateWindow for the reason given in
        update_age_command: it swaps the directory in place and reloads the
        plain node even when the screen shows that node's filtered form.
        </remarks>
        """
        path = (xbmc.getInfoLabel("Container.FolderPath") or "").strip()
        if not path.startswith("videodb://"):
            _dlog("search: not a library node, ignored: {0}".format(path[:80]))
            return
        if self._at_collections(path):
            # LIB-COLLECTIONS: a "set contains" rule, keeping the Show state.
            _, state = self._sets_filter_from_path(path)
            target = self._sets_node(text, state)
        elif xbmc.getCondVisibility("Container.Content(episodes)"):
            parts = urllib.parse.urlsplit(path)
            query = [(k, v) for k, v in urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
                     if k != "xsp"]
            if text:
                xsp = {"name": "search", "type": "episodes", "rules": {"and": [
                    {"field": "title", "operator": "contains", "value": [text]}]}}
                query.append(("xsp", json.dumps(xsp, separators=(",", ":"))))
            target = urllib.parse.urlunsplit(
                (parts.scheme, parts.netloc, parts.path, urllib.parse.urlencode(query), ""))
        else:
            kind = "tvshows" if xbmc.getCondVisibility("Container.Content(tvshows)") else "movies"
            years = self._safe_int(xbmc.getInfoLabel("Skin.String(age_filter)"), 0)
            target = self._age_node(kind, years, self._genres_for_path(path), text,
                                    self._decade_filter())
        _dlog("search: {0!r} -> {1}".format(text, target[:100]))
        xbmc.executebuiltin("Container.Update({0})".format(target))
        self._age_last_path = None

    def _age_node(self, kind, years, genre, text="", decade=""):
        """
        <summary>
        Build the node to open for an age threshold, an optional genre and
        an optional search text.
        </summary>
        <param name="kind">"movies" or "tvshows".</param>
        <param name="years">Threshold in years, 0 for none.</param>
        <param name="genre">Genre name to keep, "" for none, or a list of names (DECADE-GENRES: titles in any of them).</param>
        <param name="text">Text the title must contain, "" for none.</param>
        <param name="decade">A DECADES value, "" for none (DECADE-GENRES).</param>
        <returns>A videodb smart playlist URL; with no rule at all, the plain titles node, or the genre's own node when only the genre is known so the normal Genre controls take over again.</returns>
        <remarks>
        "Older than N years" is a year strictly below the current year
        minus N, so on 2026 a threshold of 20 shows titles up to 2005. The
        three rules stack, which is what lets a search stay inside the genre
        and age the screen already shows.
        </remarks>
        """
        genres = [genre] if isinstance(genre, str) else list(genre or [])
        genres = [g for g in genres if g]
        if years <= 0 and len(genres) == 1 and not text and not decade_rule(decade):
            dbtype = "movie" if kind == "movies" else "tvshow"
            for (gtype, gid), name in self._genre_names.items():
                if gtype == dbtype and name == genres[0]:
                    return "videodb://{0}/genres/{1}/".format(kind, gid)
        rules = []
        if years > 0:
            cutoff = time.localtime().tm_year - years
            rules.append({"field": "year", "operator": "lessthan", "value": [str(cutoff)]})
        if decade_rule(decade):
            rules.append(decade_rule(decade))
        if genres:
            # DECADE-GENRES: one rule with several values is "any of these".
            rules.append({"field": "genre", "operator": "is", "value": genres})
        if text:
            rules.append({"field": "title", "operator": "contains", "value": [text]})
        if not rules:
            return self.AGE_NODES[kind]
        xsp = {"name": "age", "type": kind, "rules": {"and": rules}}
        return self.AGE_NODES[kind] + "?xsp=" + urllib.parse.quote(
            json.dumps(xsp, separators=(",", ":")))

    # A node below one show: its seasons, or a season's episodes.
    SHOW_CHILD_RE = re.compile(r"^videodb://tvshows/titles/-?\d+/", re.IGNORECASE)

    @staticmethod
    def _rule_from_path(path, field, kinds=None):
        """
        <summary>The operator and every value of one rule in the xsp playlist a videodb URL carries.</summary>
        <param name="path">Container.FolderPath.</param>
        <param name="field">Rule field, such as "year" or "genre".</param>
        <param name="kinds">Playlist types that count; None accepts any.</param>
        <returns>(operator, values); ("", []) when the path carries no such rule.</returns>
        <remarks>DECADE-GENRES, item 33: a decade is a range and several genres are several values, which the first value alone cannot tell apart.</remarks>
        """
        if "xsp=" not in (path or ""):
            return "", []
        try:
            raw = urllib.parse.parse_qs(urllib.parse.urlparse(path).query).get("xsp", [""])[0]
            playlist = json.loads(raw)
            if kinds is not None and playlist.get("type") not in kinds:
                return "", []
            rules = (playlist.get("rules") or {}).get("and") or []
        except (ValueError, TypeError, AttributeError):
            return "", []
        for rule in rules:
            if isinstance(rule, dict) and rule.get("field") == field:
                values = rule.get("value") or []
                if not isinstance(values, list):
                    values = [values]
                return str(rule.get("operator") or ""), [str(v) for v in values]
        return "", []

    @staticmethod
    def _decade_filter():
        """<summary>The Decade row's value, a DECADES entry or "" (DECADE-GENRES).</summary>"""
        # DECADE-GENRES-FIX: with the switch off no decade is kept, so one
        # left from before cannot narrow a node with no row to undo it.
        if not xbmc.getCondVisibility("Skin.HasSetting(filter_extras)"):
            return ""
        value = xbmc.getInfoLabel("Skin.String(decade_filter)").strip()
        return value if value in DECADES else ""

    def _genres_for_path(self, path):
        """
        <summary>Every genre the node on screen is narrowed to.</summary>
        <param name="path">Container.FolderPath.</param>
        <returns>A list of genre names; empty for none.</returns>
        <remarks>DECADE-GENRES, item 33: a genre node gives its one genre, a filtered node every value of its genre rule.</remarks>
        """
        if self.GENRE_PATH_RE.match(path or ""):
            name = self._genre_for_path(path)
            return [name] if name else []
        return [v for v in self._rule_from_path(path, "genre")[1] if v]

    @staticmethod
    def _age_rule_from_path(path, field, kinds=None):
        """
        <summary>
        First value of one rule inside the xsp playlist a videodb URL carries.
        </summary>
        <param name="path">Container.FolderPath.</param>
        <param name="field">Rule field to look for, such as "year" or "genre".</param>
        <param name="kinds">Playlist types that count, such as ("episodes",); None accepts any.</param>
        <returns>The rule's first value, or "" when the path carries no such rule or its playlist is of another type.</returns>
        """
        if "xsp=" not in (path or ""):
            return ""
        try:
            query = urllib.parse.urlparse(path).query
            raw = urllib.parse.parse_qs(query).get("xsp", [""])[0]
            playlist = json.loads(raw)
            if kinds is not None and playlist.get("type") not in kinds:
                return ""
            rules = (playlist.get("rules") or {}).get("and") or []
        except (ValueError, TypeError, AttributeError):
            return ""
        for rule in rules:
            if isinstance(rule, dict) and rule.get("field") == field:
                values = rule.get("value") or []
                return str(values[0]) if values else ""
        return ""

    def _spawn_dialog(self, worker):
        """
        <summary>
        Run a blocking dialog off the polling loop.
        </summary>
        <remarks>
        These dialogs block until dismissed, so they must never run on the
        main loop, otherwise the slideshow, stats and ETA handlers all stall
        for as long as the picker is open. One slot for all of them, so two
        dialogs can't be stacked on top of each other either.
        </remarks>
        """
        if self._dialog_thread is not None and self._dialog_thread.is_alive():
            return
        self._dialog_thread = threading.Thread(
            target=self._dialog_worker, args=(worker,),
            name="functional-dialog", daemon=True)
        self._dialog_thread.start()

    @staticmethod
    def _dialog_worker(worker):
        """
        <summary>
        Daemon thread body for a blocking picker: run it and log any failure instead of dying.
        </summary>
        <param name="worker">Callable that opens the dialog.</param>
        """
        try:
            worker()
        except Exception:  # noqa: BLE001
            _dlog("picker dialog failed:\n{0}".format(traceback.format_exc()),
                  xbmc.LOGERROR)

    def _pick_genre(self):
        """
        <summary>
        Ask the library for its genres and let the user choose one.
        </summary>
        """
        gtype = xbmc.getInfoLabel("Skin.String(bg_genre_type)") or "movies"
        genres = []
        for kodi_type in self._GENRE_QUERY_TYPES.get(gtype, ("movie",)):
            resp = _jsonrpc("VideoLibrary.GetGenres", {"type": kodi_type})
            for row in (resp.get("result", {}) or {}).get("genres", []) if resp else []:
                label = (row.get("label", "") or "").strip()
                # "both" queries two types, which overlap heavily (Drama,
                # Comedy, …), so de-dupe so the list isn't full of pairs.
                if label and label not in genres:
                    genres.append(label)
        genres.sort(key=lambda s: s.lower())

        if not genres:
            _dlog("genre picker: no genres for type {0!r}".format(gtype))
            xbmcgui.Dialog().notification(
                _L(31000), _L(31375),
                xbmcgui.NOTIFICATION_INFO, 4000)
            return

        idx = xbmcgui.Dialog().select(_L(31376), genres)
        if idx < 0:
            return  # cancelled, keep whatever was set before
        _set_skin_string("bg_genre", genres[idx])
        # Drop the cached list so the new genre shows on the next tick rather
        # than after the normal BG_LIST_REFRESH window.
        self._bg_last_fetch = 0.0
        _dlog("genre picker: bg_genre -> {0!r}".format(genres[idx]))

    # ---- Time-scheduled backgrounds --------------------------------------
    # Every background option exists once as a "live" skin string (what the
    # skin XML renders right now) and once per schedule slot as
    # bg_slot{n}_{key}. The scheduler copies slot -> live when the clock
    # enters a slot; the settings editor works the other way round (live ->
    # slot) so the existing Background controls edit whichever slot is
    # selected without any per-slot duplication in the XML.

    # per-slot key -> live skin-string name
    BG_SCHED_LIVE = {
        "mode": "bg_mode",
        "image": "home_background",
        "folder": "bg_slideshow_folder",
        "genre": "bg_genre",
        "genre_type": "bg_genre_type",
        "dim": "bg_dim",
        "interval": "bg_slideshow_interval",
        "label_position": "bg_label_position",
        "unwatched": "bg_unwatched",
        "lastplayed": "bg_lastplayed",
        # BG-LISTS: each slot keeps its own wallpaper lists and order
        "lists": "bg_lists",
        "lists_order": "bg_lists_order",
    }
    BG_SCHED_MAX_SLOTS = 4
    # Start times seeded when a slot first comes into existence.
    BG_SCHED_DEFAULT_STARTS = ("06:00", "18:00", "22:00", "00:00")

    @staticmethod
    def _take_command(key, lower=False):
        """
        <summary>
        Read and clear one command channel: a skin string the XML sets and
        this service consumes exactly once.
        </summary>
        <param name="key">Skin string name, such as bg_command or fav_run.</param>
        <param name="lower">Lower case the value before returning it.</param>
        <returns>The stripped value, or "" when the channel was empty.</returns>
        <remarks>
        The clear is requested before the value is handed back, and the same
        value is not handed back again until the clear has been seen to
        land, so a command cannot fire twice however long the handler takes
        or Kodi takes to apply the reset. Every channel ends in _command or _run, which
        BACKUP_SKIP_SUFFIXES relies on to keep them out of a restore. This
        used to be written out at every site; one helper means one place to
        log or validate when the next channel arrives.
        </remarks>
        """
        value = xbmc.getInfoLabel("Skin.String({0})".format(key)).strip()
        if not value:
            _COMMANDS_TAKEN.pop(key, None)
            return ""
        # The Skin.Reset below is posted to Kodi's main thread, not applied
        # here. If that thread is busy for longer than one tick the string
        # still reads the same next time round, and without this test the
        # one click was taken twice: a layout step of 10 became 20, a cache
        # preset was skipped, a favourite ran twice. A value identical to
        # the one just taken is therefore ignored until the string has been
        # seen empty, or COMMAND_REPEAT_SECS have passed, after which it is
        # treated as a fresh click (and reset again).
        taken = _COMMANDS_TAKEN.get(key)
        now = time.time()
        if taken and taken[0] == value and (now - taken[1]) < COMMAND_REPEAT_SECS:
            return ""
        _COMMANDS_TAKEN[key] = (value, now)
        _reset_skin_string(key)
        return value.lower() if lower else value

    @staticmethod
    def _get_skin(key):
        """
        <summary>
        Read a skin string.
        </summary>
        <param name="key">Skin.String name.</param>
        <returns>Its value, empty when unset.</returns>
        """
        return xbmc.getInfoLabel("Skin.String({0})".format(key))

    @staticmethod
    def _set_or_reset(key, value):
        """
        <summary>
        Write *value* into a skin string, using Skin.Reset for empties so
        String.IsEmpty() conditions keep working. No-op when unchanged, so
        the mirror loop doesn't dirty Kodi's settings store every tick.
        </summary>
        """
        if value == xbmc.getInfoLabel("Skin.String({0})".format(key)):
            return
        if value:
            _set_skin_string(key, value)
        else:
            _reset_skin_string(key)

    @staticmethod
    def _parse_hhmm(text):
        """
        <summary>
        'HH:MM' -> minutes since midnight, or None if unparsable.
        </summary>
        """
        m = re.match(r"^\s*(\d{1,2}):(\d{1,2})\s*$", text or "")
        if not m:
            return None
        hours, minutes = int(m.group(1)), int(m.group(2))
        if hours > 23 or minutes > 59:
            return None
        return hours * 60 + minutes

    @staticmethod
    def _fmt_hhmm(minutes):
        """
        <summary>
        180 -> '03:00'. The inverse of _parse_hhmm, for seeding its dialog.
        </summary>
        <remarks>
        Both fields are zero padded. Kodi's numeric time dialog silently
        ignores a default it cannot parse and seeds itself from the clock
        instead, so "3:00" turned a three hour default into whatever the
        time happened to be.
        </remarks>
        """
        return "{0:02d}:{1:02d}".format(minutes // 60, minutes % 60)

    BG_PENDING_SECS = 2.0  # how long a value this service wrote outranks what the store reads

    def _bg_get(self, key):
        """
        <summary>
        Read a background skin string, seeing this service's own recent
        writes even before Kodi has applied them.
        </summary>
        <param name="key">Skin string name, a live key or a slot key.</param>
        <returns>The value last written through _bg_put if that write may not have landed yet, otherwise what the store holds.</returns>
        <remarks>
        Skin.SetString and Skin.Reset are posted to Kodi's main thread and
        applied later, while a read is answered at once. The schedule code
        copies slot to live and live to slot within one call, and reading
        back the value it had only just asked for returned the old one:
        enabling the schedule for the first time inside skin settings
        emptied the live background settings, and an edit made in the last
        second before closing settings was overwritten by the older value.
        A pending value is dropped as soon as the store agrees with it, or
        after BG_PENDING_SECS, so a change made by the user through the
        settings page wins from then on.
        </remarks>
        """
        actual = xbmc.getInfoLabel("Skin.String({0})".format(key))
        pending = self._bg_pending.get(key)
        if pending is None:
            return actual
        value, expires = pending
        if actual == value or time.time() >= expires:
            self._bg_pending.pop(key, None)
            return actual
        return value

    def _bg_put(self, key, value):
        """
        <summary>
        Write a background skin string, or clear it when the value is empty,
        unless it already holds that value.
        </summary>
        <param name="key">Skin string name, a live key or a slot key.</param>
        <param name="value">Text to store; empty clears the string so String.IsEmpty conditions keep working.</param>
        <remarks>
        "Already holds" is judged through _bg_get, so a write still in
        flight counts. The value is remembered as pending for the same
        reason, see _bg_get.
        </remarks>
        """
        if value == self._bg_get(key):
            return
        if value:
            _set_skin_string(key, value)
        else:
            _reset_skin_string(key)
        self._bg_pending[key] = (value, time.time() + self.BG_PENDING_SECS)

    def _bg_slot_store(self, slot):
        """
        <summary>
        Copy the live background settings into slot *slot*'s storage.
        </summary>
        """
        for key, live in self.BG_SCHED_LIVE.items():
            self._bg_put("bg_slot{0}_{1}".format(slot, key), self._bg_get(live))

    def _bg_slot_load(self, slot):
        """
        <summary>
        Copy slot *slot*'s stored settings into the live background keys.
        </summary>
        """
        for key, live in self.BG_SCHED_LIVE.items():
            self._bg_put(live, self._bg_get("bg_slot{0}_{1}".format(slot, key)))

    def _bg_sched_slot_count(self):
        """
        <summary>
        Configured slot count (2..BG_SCHED_MAX_SLOTS), 0 = schedule off.
        </summary>
        """
        count = self._safe_int(self._get_skin("bg_schedule_slots"), 0)
        if count < 2:
            return 0
        return min(count, self.BG_SCHED_MAX_SLOTS)

    def _bg_sched_seed(self, count):
        """
        <summary>
        First time a slot exists, give it a default start time and a copy
        of the current live settings, so enabling the schedule (or raising
        the slot count) changes nothing visibly until the user edits.
        </summary>
        """
        for n in range(1, count + 1):
            if self._bg_get("bg_slot{0}_seeded".format(n)):
                continue
            self._bg_put("bg_slot{0}_seeded".format(n), "1")
            if not self._bg_get("bg_slot{0}_start".format(n)):
                self._bg_put("bg_slot{0}_start".format(n),
                             self.BG_SCHED_DEFAULT_STARTS[n - 1])
            self._bg_slot_store(n)
            _dlog("bg schedule: seeded slot {0} from live settings".format(n))

    def _bg_active_slot(self, count):
        """
        <summary>
        The slot the clock says should be showing: latest start <= now,
        wrapping to the overall latest start when now is before all of them
        (i.e. that slot has been running since yesterday). Slots with no
        valid start time are ignored.
        </summary>
        """
        now = time.localtime()
        now_min = now.tm_hour * 60 + now.tm_min
        best = best_start = None       # latest start <= now
        latest = latest_start = None   # latest start overall (for wrap)
        for n in range(1, count + 1):
            start = self._parse_hhmm(self._bg_get("bg_slot{0}_start".format(n)))
            if start is None:
                continue
            if latest_start is None or start > latest_start:
                latest, latest_start = n, start
            if start <= now_min and (best_start is None or start > best_start):
                best, best_start = n, start
        return best if best is not None else latest

    def update_bg_schedule(self):
        """
        <summary>
        Time-of-day background schedule. Off (bg_schedule_slots empty/<2):
        nothing here runs and the live keys behave exactly as before. On:
        while skin settings is open the Background controls edit the slot in
        Skin.String(bg_edit_slot) (live keys double as an edit/preview
        buffer, mirrored into the slot's storage every tick); once settings
        closes, the slot whose start time the clock is inside is copied into
        the live keys, and again at every slot boundary.
        </summary>
        """
        count = self._bg_sched_slot_count()
        if not count:
            # Schedule off: forget state so re-enabling starts clean. Live
            # keys keep whatever they last held.
            self._sched_applied = 0
            self._sched_edit_last = None
            self._sched_settings_open = False
            return

        self._bg_sched_seed(count)

        if xbmc.getCondVisibility("Window.IsActive(skinsettings)"):
            if not self._sched_settings_open:
                # Settings just opened: edit the slot that's on screen so the
                # controls reflect what the user is looking at.
                self._sched_settings_open = True
                slot = self._sched_applied or self._bg_active_slot(count) or 1
                self._set_or_reset("bg_edit_slot", str(slot))
                self._sched_edit_last = slot
                if self._sched_applied:
                    self._bg_slot_store(slot)  # sync storage before mirroring
                else:
                    # Never applied yet (settings already open on the first
                    # tick after a service restart): the live keys still hold
                    # whichever slot was live before, so storing them here
                    # would overwrite this slot with another slot's settings.
                    # Pull the slot's stored values up for editing instead.
                    self._bg_slot_load(slot)
                return
            edit = self._safe_int(self._get_skin("bg_edit_slot"), 0)
            if not 1 <= edit <= count:
                edit = 1
                self._set_or_reset("bg_edit_slot", "1")
            if edit != self._sched_edit_last:
                # User switched slots: save the outgoing slot first (live
                # still holds its values, and the last mirror may be up to a
                # tick stale), then pull the new slot's settings up for
                # editing (which also previews it on Home behind the dialog).
                if self._sched_edit_last:
                    self._bg_slot_store(self._sched_edit_last)
                self._sched_edit_last = edit
                self._bg_slot_load(edit)
                _dlog("bg schedule: editing slot {0}".format(edit))
            else:
                # Mirror ongoing edits into the slot's storage.
                self._bg_slot_store(edit)
            return

        if self._sched_settings_open:
            # Settings closed. Capture any last-second edits the mirror
            # hasn't caught yet, then force a re-apply of whichever slot the
            # clock says (the live keys may hold a previewed slot).
            self._sched_settings_open = False
            if self._sched_edit_last:
                self._bg_slot_store(self._sched_edit_last)
            self._sched_applied = 0

        active = self._bg_active_slot(count)
        if not active or active == self._sched_applied:
            return
        self._bg_slot_load(active)
        self._sched_applied = active
        _dlog("bg schedule: slot {0} now active".format(active))

    def _pick_time(self):
        """
        <summary>
        Numeric time dialog for the currently-edited slot's start time.
        </summary>
        """
        slot = self._safe_int(self._get_skin("bg_edit_slot"), 1)
        slot = min(max(slot, 1), self.BG_SCHED_MAX_SLOTS)
        key = "bg_slot{0}_start".format(slot)
        current = self._get_skin(key) or "00:00"
        result = xbmcgui.Dialog().numeric(2, _L(31377).format(slot),
                                          current)
        minutes = self._parse_hhmm(result)
        if minutes is None:
            return  # cancelled or garbage: keep the previous start
        _set_skin_string(key, "{0:02d}:{1:02d}".format(minutes // 60,
                                                       minutes % 60))
        _dlog("bg schedule: slot {0} start -> {1:02d}:{2:02d}".format(
            slot, minutes // 60, minutes % 60))

    # What the library is asked for per slideshow row. Movies carry the
    # fields the Add To List button needs (BG-ADD); a show only needs what
    # the caption shows, there is no button for one.
    BG_MOVIE_PROPS = ["art", "title", "year", "lastplayed", "file", "runtime"]
    BG_SHOW_PROPS = ["art", "title", "year", "lastplayed", "file"]

    def _fetch_recent_movies(self):
        """
        <summary>
        Up to BG_COUNT recently watched movies as slideshow item dicts.
        </summary>
        <returns>The items, newest played first; empty when nothing has been watched.</returns>
        <exception cref="LookupError">The library did not answer, see _result_rows.</exception>
        """
        params = {
            "limits": {"start": 0, "end": self.BG_COUNT},
            "sort": {"order": "descending", "method": "lastplayed"},
            "filter": {"field": "playcount", "operator": "greaterthan", "value": "0"},
            "properties": self.BG_MOVIE_PROPS,
        }
        return self._fanart_items(_result_rows(
            _jsonrpc("VideoLibrary.GetMovies", params), "movies"), "movie")

    def _fetch_folder_images(self, folder):
        """
        <summary>
        BG-STEP: the pictures in a folder as slideshow item dicts, shuffled
        and capped at BG_FOLDER_MAX, for the service driven folder mode.
        </summary>
        <param name="folder">The folder as _derive_folder returns it, ending
        in its separator, so the file name is appended straight on.</param>
        <returns>Items with the file name as the caption and no library
        fields; empty when the folder holds no picture.</returns>
        <exception cref="LookupError">The folder could not be listed, which
        the worker treats like a library that did not answer: the empty
        list stays and is retried on the short backoff.</exception>
        <remarks>
        Not recursive, matching the multiimage it stands in for. The
        listing goes through xbmcvfs so special:// and network paths work
        the same as the picker that chose them.
        </remarks>
        """
        try:
            _dirs, files = xbmcvfs.listdir(folder)
        except Exception as exc:  # noqa: BLE001
            raise LookupError("could not list {0!r}: {1}".format(folder, exc))
        items = []
        for name in files:
            if not name.lower().endswith(IMAGE_EXTS):
                continue
            items.append({
                "fanart": folder + name,
                "label": _basename_no_ext(name),
                "watched": "",
                "title": "", "year": "", "dbtype": "", "dbid": 0,
                "file": "", "thumb": "", "duration": 0,
            })
        random.shuffle(items)
        return items[:self.BG_FOLDER_MAX]

    @staticmethod
    def _watched_text(lastplayed):
        """
        <summary>
        Turn a library lastplayed stamp into the caption's "Last watched"
        text, en-GB date order.
        </summary>
        <param name="lastplayed">Kodi's "YYYY-MM-DD HH:MM:SS", or empty.</param>
        <returns>"Last watched 12/09/2026", or "" when never played or the
        stamp does not parse.</returns>
        """
        m = re.match(r"(\d{4})-(\d{2})-(\d{2})", lastplayed or "")
        if not m or m.group(1) == "0000":
            return ""
        return _L(31620) % "{0}/{1}/{2}".format(m.group(3), m.group(2), m.group(1))

    @staticmethod
    def _fanart_items(rows, kind):
        """
        <summary>
        Slideshow item dicts from JSON-RPC rows carrying art, title, year,
        lastplayed and (movies) file and runtime. Rows with no fanart are
        skipped, they would render as a blank background.
        </summary>
        <param name="rows">The movies or tvshows list from the reply.</param>
        <param name="kind">"movie" or "tvshow": picks the id field and
        becomes the item's dbtype, the value the Add To List button stores
        as list_item_dbtype. A show's year is left out of the caption.</param>
        <returns>Dicts with fanart, label, watched and the BG_ITEM_PROPS
        fields; duration is the runtime in seconds, thumb the poster, logo
        the clearlogo or empty (BG-LOGO).</returns>
        """
        items = []
        for row in rows:
            art = row.get("art", {}) or {}
            fanart = art.get("fanart", "")
            if not fanart:
                continue
            title = row.get("title", "") or ""
            year = (row.get("year", 0) or 0) if kind == "movie" else 0
            items.append({
                "fanart": fanart,
                "label": "{0} ({1})".format(title, year) if year else title,
                "watched": FunctionalHelper._watched_text(row.get("lastplayed")),
                "title": title,
                "year": year or "",
                "dbtype": kind,
                "dbid": row.get("movieid" if kind == "movie" else "tvshowid", 0) or 0,
                "file": row.get("file", "") or "",
                "thumb": art.get("poster") or art.get("thumb") or "",
                "duration": row.get("runtime", 0) or 0,
                # BG-LOGO: the film's or show's clearlogo, empty without one
                "logo": art.get("clearlogo") or "",
            })
        return items

    def _fetch_genre_library(self, genre, gtype):
        """
        <summary>
        Up to BG_COUNT random fanart entries restricted to a single genre.
        </summary>
        <param name="genre">Genre name exactly as the library holds it.</param>
        <param name="gtype">movies, tvshows or both; anything else falls back to movies.</param>
        <returns>Slideshow item dicts, shuffled.</returns>
        <exception cref="LookupError">The library did not answer, see _result_rows.</exception>
        """
        if gtype not in ("movies", "tvshows", "both"):
            gtype = "movies"
        params = {
            "limits": {"start": 0, "end": self.BG_COUNT},
            "sort": {"order": "ascending", "method": "random"},
            "filter": {"field": "genre", "operator": "is", "value": genre},
        }
        items = []
        if gtype in ("movies", "both"):
            items += self._fanart_items(_result_rows(_jsonrpc(
                "VideoLibrary.GetMovies",
                dict(params, properties=self.BG_MOVIE_PROPS)), "movies"), "movie")
        if gtype in ("tvshows", "both"):
            items += self._fanart_items(_result_rows(_jsonrpc(
                "VideoLibrary.GetTVShows",
                dict(params, properties=self.BG_SHOW_PROPS)), "tvshows"), "tvshow")
        # Interleave movies and shows in "both" mode.
        random.shuffle(items)
        return items[:self.BG_COUNT]

    def _fetch_follow_library(self, kind):
        """
        <summary>
        Up to BG_COUNT random fanart entries of one kind, for the tile the
        background follows (BG-FOLLOW).
        </summary>
        <param name="kind">movies, tvshows or music; music is artist fanart
        from the music library.</param>
        <returns>Slideshow item dicts. An artist's dbtype is "artist", so the
        caption's Add To List button, which wants a film, stays hidden.</returns>
        <exception cref="LookupError">The library did not answer, see _result_rows.</exception>
        """
        params = {
            "limits": {"start": 0, "end": self.BG_COUNT},
            "sort": {"order": "ascending", "method": "random"},
        }
        if kind == "movies":
            return self._fanart_items(_result_rows(_jsonrpc(
                "VideoLibrary.GetMovies",
                dict(params, properties=self.BG_MOVIE_PROPS)), "movies"), "movie")
        if kind == "tvshows":
            return self._fanart_items(_result_rows(_jsonrpc(
                "VideoLibrary.GetTVShows",
                dict(params, properties=self.BG_SHOW_PROPS)), "tvshows"), "tvshow")
        # few artists carry fanart, so ask for more and keep the first
        # BG_COUNT that do; an empty answer then means there really is none
        items = []
        params["limits"]["end"] = self.BG_FOLLOW_MUSIC_ASK
        for row in _result_rows(_jsonrpc(
                "AudioLibrary.GetArtists",
                dict(params, properties=["fanart", "thumbnail"])), "artists"):
            if not row.get("fanart"):
                continue
            name = row.get("artist", "") or ""
            items.append({"fanart": row["fanart"], "label": name, "watched": "",
                          "title": name, "year": "", "dbtype": "artist",
                          "dbid": row.get("artistid", 0) or 0, "file": "",
                          "thumb": row.get("thumbnail", "") or "", "duration": 0})
        return items[:self.BG_COUNT]

    # ---- BG-LISTS: backgrounds from the skin's own lists (10/12/2026) -------
    # <summary>
    # Background mode "lists": the pictures come from the lists ticked in
    # Skin.String(bg_lists) (their seq numbers, comma separated), pooled in
    # the Lists screen's order, shown in that order or shuffled with no
    # repeats as Skin.String(bg_lists_order) says ("" or "random").
    # </summary>

    # List rows resolved per fetch, at most, shared evenly between the
    # ticked lists. An episode or song costs two lookups (itself, then its
    # show or artist), which the cache in _bg_lists_memo saves on later
    # fetches until the next library event.
    BG_LISTS_MAX_ROWS = 600
    BG_LISTS_ERROR_RETRY = 120   # seconds before an unanswered fetch is tried again
    BG_MUSICVIDEO_PROPS = ["art", "title", "year", "lastplayed", "file", "runtime"]

    @staticmethod
    def _bg_lists_seqs(text):
        """
        <summary>
        The ticked lists' seq numbers from a Skin.String(bg_lists) value.
        </summary>
        <param name="text">Comma separated seq numbers, as the picker writes them.</param>
        <returns>Ints in the order given, duplicates dropped; blanks and
        anything that is not a whole number are ignored.</returns>
        """
        seqs = []
        for part in (text or "").split(","):
            part = part.strip()
            if not part.isdigit():
                continue
            seq = int(part)
            if seq not in seqs:
                seqs.append(seq)
        return seqs

    @staticmethod
    def _bg_lists_label(lists, seqs):
        """
        <summary>
        The names of the ticked lists that still exist, for the settings row.
        </summary>
        <param name="lists">The list dicts, in the Lists screen's order.</param>
        <param name="seqs">The ticked seq numbers.</param>
        <returns>The names in the lists' own order joined with ", ", or ""
        when none of the ticked lists exists any more.</returns>
        """
        wanted = set(seqs)
        return ", ".join(lst.get("name", "") for lst in lists
                         if lst.get("seq") in wanted and lst.get("name"))

    @classmethod
    def _bg_lists_referenced(cls):
        """
        <summary>
        Every list seq number named by the live wallpaper lists setting or a
        schedule slot's copy of it.
        </summary>
        <returns>The seq numbers, duplicates and all.</returns>
        <remarks>Slot copies are read under both slot numberings, from 0 and
        from 1, since an empty extra read costs nothing.</remarks>
        """
        keys = ["bg_lists"] + ["bg_slot{0}_lists".format(n)
                               for n in range(cls.BG_SCHED_MAX_SLOTS + 1)]
        return [seq for key in keys for seq in cls._bg_lists_seqs(
            xbmc.getInfoLabel("Skin.String({0})".format(key)))]

    def _bg_live_fanart(self):
        """
        <summary>
        The live picture: the newest one shown, even while the previous
        button has walked back through the history.
        </summary>
        <returns>Its fanart URL, or Home's current picture when nothing has been shown yet.</returns>
        """
        history = getattr(self, "_bg_history", None)
        if history:
            return history[-1].get("fanart", "")
        return _home_window().getProperty("home_bg_fanart")

    def _bg_lists_publish_label(self, seqs):
        """
        <summary>
        Publish the ticked lists' names as Window(Home).Property(bg_lists_label),
        which the Wallpaper Lists row shows.
        </summary>
        <param name="seqs">The ticked seq numbers; none clears the label
        without reading the lists.</param>
        <remarks>Written only when it changes, since the slow tick calls this
        every time round while the mode is on.</remarks>
        """
        label = ""
        if seqs:
            lists = self._lists_load()
            with self._lists_lock:
                label = self._bg_lists_label(lists, seqs)
        win = _home_window()
        if win.getProperty("bg_lists_label") != label:
            win.setProperty("bg_lists_label", label)

    def _bg_lists_items(self, source):
        """
        <summary>
        The slideshow list for a "lists:order:seqs" or "lists:random:seqs"
        source (fetch worker thread).
        </summary>
        <param name="source">The source key update_home_bg built.</param>
        <returns>In Order, the pool in list order. Random, a shuffle of the
        pool; while a round is under way, that round's order kept for the
        pictures still in the pool (with their captions brought up to date)
        and any new picture placed at random among the ones not yet shown,
        so neither a watched date changing nor a list edit repeats a
        picture within the round.</returns>
        <exception cref="LookupError">No list item could be looked up, see _fetch_list_pool.</exception>
        <remarks>A first shuffle puts a picture already on screen (one another
        source left there) last, so it does not show again straight away.
        _bg_lists_state records the fetch for update_home_bg's back off.</remarks>
        """
        _, order, seq_text = source.split(":", 2)
        self._bg_lists_state = (source, False)
        pool = self._fetch_list_pool(self._bg_lists_seqs(seq_text))
        self._bg_lists_state = (source, True)
        if order != "random":
            return list(pool)
        current = self._bg_items if self._bg_source == source else []
        live = self._bg_live_fanart()
        if not current:
            items = list(pool)
            random.shuffle(items)
            for n, it in enumerate(items):
                if it["fanart"] == live and len(items) > 1:
                    items.append(items.pop(n))
                    break
            return items
        fresh = {it["fanart"]: it for it in pool}
        items = [fresh[it["fanart"]] for it in current if it["fanart"] in fresh]
        known = {it["fanart"] for it in items}
        pos = next((n for n, it in enumerate(items) if it["fanart"] == live), -1)
        for it in pool:
            if it["fanart"] not in known:
                items.insert(random.randint(pos + 1, len(items)), it)
        return items

    def _bg_lists_reshuffle(self, bg_items, last_idx):
        """
        <summary>
        Start a new round of a shuffled lists source: the same pictures in a
        fresh order.
        </summary>
        <param name="bg_items">The round just finished, shuffled in place.</param>
        <param name="last_idx">Index of the picture on screen, the last of that round.</param>
        <returns>The same list, now the new round. Its first picture is never
        the one on screen.</returns>
        <remarks>In place, not a copy: every holder of the list (the caller,
        self._bg_items, a BG-FOLLOW cache entry) then sees the same round,
        and a refresh, see _bg_lists_items, keeps to it.</remarks>
        """
        last = bg_items[last_idx]["fanart"] if 0 <= last_idx < len(bg_items) else ""
        random.shuffle(bg_items)
        if bg_items[0]["fanart"] == last:
            bg_items[0], bg_items[-1] = bg_items[-1], bg_items[0]
        return bg_items

    @staticmethod
    def _bg_list_entry(row, kind, dbid):
        """
        <summary>
        One slideshow item from a library details row, or None with no fanart.
        </summary>
        <param name="row">The *details dict of the reply, or None.</param>
        <param name="kind">movie, tvshow or musicvideo, the item's dbtype.</param>
        <param name="dbid">The library id, set here because a details row
        names its id under a field that differs by kind.</param>
        <returns>A dict shaped as _fanart_items makes them, or None.</returns>
        """
        if not row:
            return None
        items = FunctionalHelper._fanart_items(
            [row], "tvshow" if kind == "tvshow" else "movie")
        if not items:
            return None
        items[0]["dbtype"] = kind
        items[0]["dbid"] = dbid
        return items[0]

    def _fetch_list_pool(self, seqs):
        """
        <summary>
        The pictures of the ticked lists, in order, one per picture.
        </summary>
        <param name="seqs">The ticked lists' seq numbers; ones that name no
        list are ignored.</param>
        <returns>Slideshow item dicts. Lists are taken in the Lists screen's
        order and items in each list's own order. A film, show or music video
        gives its own fanart; an episode or season its show's, as a tvshow
        item; a song its first artist's, as an artist item. Items with no
        library id, of another kind, gone from the library or with no fanart
        are left out, and a picture already in the pool is not added twice.
        A film or episode with no library id (one saved from an add-on
        stream) is matched by title and year, or by its show's name, and is
        left out when nothing or more than one item matches.</returns>
        <exception cref="LookupError">Items were asked about and not one
        answered, which is what an unreachable library looks like; the fetch
        worker then keeps the list on screen.</exception>
        <remarks>Each answered lookup is kept until the next library event
        (two episodes of one show ask for the show once, and a refetch after
        a list edit asks only for what is new), and each ticked list gives
        at most its share of BG_LISTS_MAX_ROWS rows, so a very long set of
        lists cannot keep the worker busy.</remarks>
        """
        wanted = set(seqs)
        lists = self._lists_load()
        with self._lists_lock:
            chosen = [list(lst.get("items") or []) for lst in lists
                      if lst.get("seq") in wanted]
        # every ticked list gets its share, so a long first list cannot
        # leave the later ones out of the pool
        share = max(1, self.BG_LISTS_MAX_ROWS // max(1, len(chosen)))
        if any(len(rows) > share for rows in chosen):
            _dlog("bg lists: using the first {0} rows of each list".format(share))
        refs = [it for rows in chosen for it in rows[:share]]
        memo = getattr(self, "_bg_lists_memo", None)
        if memo is None:
            memo = self._bg_lists_memo = {}
        asked = [0, 0]   # lookups made, lookups answered

        def detail(method, params, field):
            """<summary>One details lookup, kept in _bg_lists_memo once answered.</summary>
            <param name="method">The JSON-RPC method.</param>
            <param name="params">Its params.</param>
            <param name="field">The details dict's name in the result.</param>
            <returns>The details dict, or None.</returns>
            <remarks>An unanswered lookup is not kept, so it is asked again
            on the next fetch. A kept one counts as answered, or one deleted
            item among cached ones would read as an unreachable library.</remarks>"""
            key = (method, json.dumps(params, sort_keys=True))
            asked[0] += 1
            if key in memo:
                # answered on an earlier fetch, so the library was there
                asked[1] += 1
                return memo[key]
            result = (_jsonrpc(method, params) or {}).get("result")
            if not isinstance(result, dict):
                return None
            asked[1] += 1
            memo[key] = result.get(field) or None
            return memo[key]

        def show(tvshowid):
            """<summary>A show's picture.</summary>
            <param name="tvshowid">The show's library id.</param>
            <returns>A tvshow item or None.</returns>"""
            return self._bg_list_entry(detail(
                "VideoLibrary.GetTVShowDetails",
                {"tvshowid": tvshowid, "properties": self.BG_SHOW_PROPS},
                "tvshowdetails"), "tvshow", tvshowid)

        def parent_id(row, field):
            """<summary>A parent's id from a details row.</summary>
            <param name="row">The details dict or None.</param>
            <param name="field">tvshowid, or artistid (a list, first used).</param>
            <returns>The id, 0 when there is none.</returns>"""
            value = (row or {}).get(field) or 0
            if isinstance(value, list):
                value = value[0] if value else 0
            try:
                return int(value)
            except (TypeError, ValueError):
                return 0

        pool, seen = [], set()
        def matched(rows, kind, year=""):
            """<summary>The one library row a title lookup names, if only one.</summary>
            <param name="rows">The movies or tvshows a title filter found, or None.</param>
            <param name="kind">movie or tvshow, which id field to read.</param>
            <param name="year">The list row's year; when given, rows of another year are dropped.</param>
            <returns>The library id, or 0 when nothing or more than one matches.</returns>
            <remarks>Two films of one title and year, or two shows of one
            name, are left out rather than guessed between.</remarks>"""
            rows = [r for r in (rows or [])
                    if not year or str(r.get("year") or "") == year]
            if len(rows) != 1:
                return 0
            try:
                return int(rows[0].get(kind + "id") or 0)
            except (TypeError, ValueError):
                return 0

        def by_title(it, dbtype):
            """<summary>A list row with no library id, matched by title.</summary>
            <param name="it">The stored list row.</param>
            <param name="dbtype">Its dbtype.</param>
            <returns>(dbtype, dbid) of the library item it stands for, or ("", 0).</returns>
            <remarks>A row saved from an add-on stream (plugin://) has no
            library id. A film is matched by its label and year, an episode
            by its show's name, and becomes that show.</remarks>"""
            if dbtype == "movie":
                title = str(it.get("label") or "").strip()
                if title:
                    rows = detail("VideoLibrary.GetMovies", {
                        "filter": {"field": "title", "operator": "is", "value": title},
                        "properties": ["year"]}, "movies")
                    found = matched(rows, "movie", str(it.get("year") or "").strip())
                    if found:
                        return "movie", found
            elif dbtype == "episode":
                show = str(it.get("show") or "").strip()
                if show:
                    rows = detail("VideoLibrary.GetTVShows", {
                        "filter": {"field": "title", "operator": "is", "value": show},
                        "properties": ["year"]}, "tvshows")
                    found = matched(rows, "tvshow")
                    if found:
                        return "tvshow", found
            return "", 0

        for it in refs:
            dbtype = str(it.get("dbtype") or "")
            try:
                dbid = int(it.get("dbid") or 0)
            except (TypeError, ValueError):
                dbid = 0
            if dbid <= 0:
                dbtype, dbid = by_title(it, dbtype)
                if dbid <= 0:
                    continue
            item = None
            if dbtype == "movie":
                item = self._bg_list_entry(detail(
                    "VideoLibrary.GetMovieDetails",
                    {"movieid": dbid, "properties": self.BG_MOVIE_PROPS},
                    "moviedetails"), "movie", dbid)
            elif dbtype == "tvshow":
                item = show(dbid)
            elif dbtype in ("episode", "season"):
                method, id_key, field = (
                    ("VideoLibrary.GetEpisodeDetails", "episodeid", "episodedetails")
                    if dbtype == "episode" else
                    ("VideoLibrary.GetSeasonDetails", "seasonid", "seasondetails"))
                sid = parent_id(detail(method, {id_key: dbid, "properties": ["tvshowid"]},
                                       field), "tvshowid")
                item = show(sid) if sid > 0 else None
            elif dbtype == "musicvideo":
                item = self._bg_list_entry(detail(
                    "VideoLibrary.GetMusicVideoDetails",
                    {"musicvideoid": dbid, "properties": self.BG_MUSICVIDEO_PROPS},
                    "musicvideodetails"), "musicvideo", dbid)
            elif dbtype == "song":
                aid = parent_id(detail(
                    "AudioLibrary.GetSongDetails",
                    {"songid": dbid, "properties": ["artistid"]},
                    "songdetails"), "artistid")
                row = detail("AudioLibrary.GetArtistDetails",
                             {"artistid": aid, "properties": ["fanart", "thumbnail"]},
                             "artistdetails") if aid > 0 else None
                if row and row.get("fanart"):
                    name = row.get("artist", "") or ""
                    item = {"fanart": row["fanart"], "label": name, "watched": "",
                            "title": name, "year": "", "dbtype": "artist",
                            "dbid": aid, "file": "",
                            "thumb": row.get("thumbnail", "") or "", "duration": 0}
            if item and item["fanart"] not in seen:
                seen.add(item["fanart"])
                pool.append(item)
        if asked[0] and not asked[1]:
            raise LookupError("no list item answered")
        return pool

    def _pick_bg_lists(self):
        """
        <summary>
        Let the user tick the lists the background draws from (bg_command
        "pick_lists", dialog thread).
        </summary>
        <remarks>
        A multi select of every list in the Lists screen's order, with the
        ticked ones preselected. Cancel keeps what was ticked; OK with
        nothing ticked clears Skin.String(bg_lists). Kodi's multi select
        reports what is ticked, not the order it was ticked in, so the seqs
        are kept in the Lists screen's order, which is also the order In
        Order shows them.
        </remarks>
        """
        lists = self._lists_load()
        with self._lists_lock:
            rows = [(lst.get("name", "") or "", lst.get("seq")) for lst in lists]
        if not rows:
            xbmcgui.Dialog().notification(
                _L(31000), _L(32175), xbmcgui.NOTIFICATION_INFO, 4000)
            return
        ticked = self._bg_lists_seqs(xbmc.getInfoLabel("Skin.String(bg_lists)"))
        preselect = [n for n, row in enumerate(rows) if row[1] in ticked]
        picked = xbmcgui.Dialog().multiselect(
            _L(32174), [row[0] for row in rows], preselect=preselect)
        if picked is None:
            return  # cancelled, keep whatever was ticked
        seqs = [rows[n][1] for n in sorted(picked) if 0 <= n < len(rows)]
        self._set_or_reset("bg_lists", ",".join(str(seq) for seq in seqs))
        self._bg_lists_publish_label(seqs)
        # the new pool shows on the next tick, not BG_LIST_REFRESH later
        self._bg_last_fetch = 0.0
        _dlog("lists picker: bg_lists -> {0!r}".format(seqs))

    def _fetch_random_library(self, unwatched=False):
        """
        <summary>
        Up to BG_COUNT random fanart entries from the movie + TV-show library.
        </summary>
        <param name="unwatched">Films never watched only, and no TV shows
        (BG-UNWATCHED, Skin.String(bg_unwatched)). Asked for as "only films
        I have not seen", so a show is left out rather than judged by its
        episodes.</param>
        <returns>Slideshow item dicts, shuffled so films and shows interleave.</returns>
        <exception cref="LookupError">The library did not answer, see _result_rows.</exception>
        """
        movie_params = {
            "limits": {"start": 0, "end": self.BG_COUNT},
            "sort": {"order": "ascending", "method": "random"},
            "properties": self.BG_MOVIE_PROPS,
        }
        if unwatched:
            movie_params["filter"] = {
                "field": "playcount", "operator": "is", "value": "0"}
        items = self._fanart_items(_result_rows(
            _jsonrpc("VideoLibrary.GetMovies", movie_params), "movies"), "movie")
        if unwatched:
            random.shuffle(items)
            return items[:self.BG_COUNT]
        show_params = {
            "limits": {"start": 0, "end": self.BG_COUNT},
            "sort": {"order": "ascending", "method": "random"},
            "properties": self.BG_SHOW_PROPS,
        }
        items += self._fanart_items(_result_rows(
            _jsonrpc("VideoLibrary.GetTVShows", show_params), "tvshows"), "tvshow")
        # Shuffle so movies and shows interleave.
        random.shuffle(items)
        return items[:self.BG_COUNT]

# ---------------------------------------------------------------------------


def run():
    """
    <summary>
    Service entry point: build the helper, let the GUI settle, then poll until Kodi shuts down.
    </summary>
    <remarks>
    A construction failure is logged as fatal and the service returns. The
    three second grace before the first property write follows two crash
    dumps that coincided with writes during the Startup to Home transition.
    After the grace, clear_left_behind wipes what the profile before left on
    Home and raises READY_PROP (PROFILE-CLEAN). Each loop first checks the
    profile: once System.ProfileName has changed, the helper stops the lists
    API and the phone page, wipes what it published, runs no more handlers
    and only waits to be stopped; until
    then it raises READY_PROP again if a skin reload cleared it. Fast tickers
    run every loop and slow ones every SLOW_EVERY loops, each handler under
    its own guard, see _run_handlers. On the way out a helper that never
    retired stops the lists API and the phone page and wipes; one that
    retired does nothing more.
    </remarks>
    """
    version = xbmc.getInfoLabel("System.AddonVersion(skin.functional)")
    _dlog("==================================================")
    _dlog("service start, skin.functional {0}, Python {1}".format(
        version, ".".join(str(n) for n in __import__("sys").version_info[:3])))
    if xbmc.getCondVisibility("Skin.HasSetting(debug_logging)"):
        _dlog("debug log file: {0}".format(_log_path()))
    try:
        helper = FunctionalHelper()
    except Exception:  # noqa: BLE001
        # If construction throws, nothing works, make that loud.
        _dlog("FATAL: helper construction failed:\n{0}".format(
            traceback.format_exc()), xbmc.LOGERROR)
        return
    # Startup grace: both crash dumps on record (0.7.64 and 0.8.2, SIGABRT
    # in a Python thread ~1s after service start) coincided with this
    # service's first burst of Window(home) property writes while Kodi was
    # still tearing through the Startup->Home transition. Let the GUI settle
    # before touching it.
    if helper.waitForAbort(3):
        return
    # PROFILE-CLEAN: first, wipe what the profile before left on Home. An
    # error here must not stop the service.
    try:
        clear_left_behind()
    except Exception:  # noqa: BLE001
        _dlog("profile clean: start wipe failed:\n" + traceback.format_exc(), xbmc.LOGWARNING)
    # Once, after the grace: a file write and one Home property.
    helper.write_dedication()
    # HIDE-CONTINUE: Home's Continue rows leave out what was hidden before.
    helper.hidden_startup()
    # START-BADGE: a badge left up by a service that stopped mid count would
    # never be taken down by this one, which never raised it. Written only
    # when there is something to clear, and after the grace like the rest.
    if _home_window().getProperty("start_badge"):
        _set_home_property("start_badge", "")

    # Polling loop for things Kodi doesn't notify on (focused item changes etc.).
    # waitForAbort returns True if Kodi is shutting down.
    # Fast-tickers (focused ETA, command channels) run every loop.
    # Slow-tickers (home background slideshow) only every Nth loop.
    SLOW_EVERY = int(1.0 / FunctionalHelper.POLL_SECS) or 1  # ~once per second
    # The handlers, as bound methods. Naming them here rather than calling
    # them inline does two things. A name that no longer exists fails right
    # here at start, loudly, instead of raising on every tick inside a guard
    # that swallowed it. And each handler gets its own guard below.
    fast = (
        # First, so the timers it resets are seen by this same tick.
        helper.apply_library_events,
        # Order matters: update_video_nav_state can ask for a sort
        # direction, and update_sort_direction must not try to honour it in
        # the same tick, that is the stale-state race its whole deferral
        # exists to avoid. Running it first means the request lands a tick
        # later, once the new sort method has settled.
        helper.update_sort_direction,
        helper.update_video_nav_state,
        helper.update_focused_eta,
        helper.update_media_age,
        helper.update_focused_age,
        helper.update_settings_command,
        helper.update_layout_command,
        helper.update_bg_command,
        helper.update_random_command,
        helper.update_profile_mode_command,
        helper.update_profile_switch_lock,
        # WEB-SETTINGS: a change from the settings page lands within a tick.
        helper.apply_web_settings,
        helper.update_kids_play,
        helper.update_kids_fence,
        helper.update_age_command,
        helper.update_genre_command,
        helper.update_search_command,
        helper.update_collections_command,
        helper.update_accent,
        helper.update_startup_fallback,
        helper.update_tiles,
        helper.update_home_focus,
        helper.update_tile_command,
        helper.update_favourites,
        helper.update_continue_watching,
        # HOME-HERO: one condition read unless the switch has just flipped.
        helper.update_hero,
        # WATCHLIST: three skin strings compared unless a list is due a read.
        helper.update_watchlist,
        # HOME-WIDGETS: three skin strings compared unless a list row is due a read.
        helper.update_widgets,
        helper.update_lists,
        helper.update_playing_cast,
        helper.update_info_cast,
        # STUDIO-LOGO: two condition reads unless the info screen is up.
        helper.update_info_studio,
        # MORE-LIKE: one string read while the row is Off.
        helper.update_info_like,
        # SHOW-PLAY: one string read unless the hold menu row was pressed.
        helper.update_show_command,
        # MUSIC-LYRICS: one string read unless the switch was just pressed.
        helper.update_lyrics_command,
        # ABOUT-PAGE-51: one string read unless the About page was opened.
        helper.update_about_command,
        helper.update_cast_command,
        helper.update_cache_command,
        # Fast ticker: the countdown has to move once a second, and the
        # power menu's command must be picked up while the menu is still in
        # front of the user.
        helper.update_sleep_timer,
        # START-BADGE: the badge goes up the tick after a video starts and
        # comes down to the quarter second.
        helper.update_start_badge,
        # NEXT-CARD: the card must go up on time and come down when
        # playback stops; one flag read unless an offer is waiting.
        helper.update_next_card,
        # NEXT-CARD-SHOW: the info screen's Next Card button, answered
        # while the screen is still up.
        helper.update_next_card_command,
        # SKIP-PILL: the pill must go up as its part starts and its bar
        # move; one flag read with the switch off or nothing marked.
        helper.update_skip_pill,
        # SKIP-PILL: the Playback row's switch on check, and the preview
        # pictures' demo.
        helper.update_skip_command,
        # Fast as well: it only compares a timestamp unless a refresh is
        # due, and a toggled hide_nextup should refill the row at once.
        helper.update_next_up,
        # COMING-UP-SCROLL: a catch has to be answered while the key is fresh.
        helper.coming_up_scroll_tick,
    )
    slow = (
        helper.update_queue_eta,
        helper.update_profile_modes,
        helper.update_parent_mode,
        helper.update_settings_backup,
        helper.update_buffer_stats,
        helper.update_bg_schedule,
        helper.update_home_bg,
        # Once a second is plenty: the date, a reload of the skin colours
        # held back until nothing is playing, and the crow's next move.
        helper.update_theme,
        # WALLPAPER-ACCENT: once a second, a sample only when the picture changes.
        helper.update_wallpaper_accent,
        # BG-BLUR: once a second, a blurred copy only when the picture changes.
        helper.update_bg_blur,
        # PHONE-KEYBOARD: once a second, the page server follows its switch.
        helper.update_phone_keyboard,
        # Once a second: the greeting's part of day, published on the change.
        helper.update_greeting,
        helper.maybe_refresh_stats,
        # Once a second: Engage rewrites its rows on its own schedule.
        helper.update_coming_up_lines,
        helper.normalize_clearance,
        # Once a second: follows the "Let JellyStat manage the lists" switch.
        helper.update_lists_api,
    )
    failures = {}
    tick = 0
    # LIVE-SKIN: a skin's service runs from the moment the skin is
    # installed, which on a fresh install is while the previous skin is
    # still on screen. Every string the publishers resolve then comes from
    # that skin's table, and several publishers cache what they wrote, so
    # the main menu read "Download icons", "Most played albums" and bare
    # ids until the service was restarted. Nothing runs until this skin is
    # live, and the pause is logged once each way.
    live = None
    # PROFILE-CLEAN: Kodi stops this service only after the next profile is
    # up (seen live: about two seconds into it), so the helper notices the
    # change itself, wipes at once and publishes nothing more.
    own_profile = xbmc.getInfoLabel("System.ProfileName")
    retired = False
    while not helper.abortRequested():
        if retired:
            if helper.waitForAbort(FunctionalHelper.POLL_SECS):
                break
            continue
        now_profile = xbmc.getInfoLabel("System.ProfileName")
        if not own_profile:
            # Kodi gave no name as this helper started; take the first one seen
            own_profile = now_profile
        if profile_changed(own_profile, now_profile):
            # the lists API and the phone page go now, while the discovery
            # property is still this profile's to clear, then the wipe
            lists_api.stop()
            helper._phone_stop()
            clear_own_published()
            retired = True
            _dlog("profile clean: profile changed, publishing stopped")
            continue
        flush_published_list()
        if not _home_window().getProperty(READY_PROP):
            # a skin reload that ran Startup.xml again clears the flag
            _home_window().setProperty(READY_PROP, "1")
        is_live = xbmc.getSkinDir() == "skin.functional"
        if is_live != live:
            # SKIN-SWITCH: the colour set waits for a switch to settle
            helper.note_live(is_live, live is None)
            live = is_live
            _dlog("live skin is {0}: publishers {1}".format(
                xbmc.getSkinDir(), "running" if is_live else "paused"))
            if not is_live:
                # the handlers that would stop these no longer run: another
                # skin on screen must not leave the lists API and the phone
                # page listening. Both come back from their own tickers
                # when this skin is live again.
                lists_api.stop()
                helper._phone_stop()
        if not is_live:
            if helper.waitForAbort(FunctionalHelper.POLL_SECS * 4):
                break
            continue
        _run_handlers(fast, failures)
        if tick == 0:
            _run_handlers(slow, failures)
        tick = (tick + 1) % SLOW_EVERY
        if helper.waitForAbort(FunctionalHelper.POLL_SECS):
            break
    # The discovery property goes first inside stop(), so JellyStat stops
    # sending before the socket closes.
    # PROFILE-CLEAN: a helper that retired has already stopped these and
    # wiped; doing it again now could clear the next profile's own values,
    # as Kodi stops this service only after the next profile is up.
    if not retired:
        lists_api.stop()
        helper._phone_stop()
        clear_own_published()
    _dlog("service shutting down")


# A handler that keeps failing is logged on its first failure and then once
# in this many, about once a minute for a fast handler.
HANDLER_LOG_EVERY = 240


def _run_handlers(handlers, failures):
    """
    <summary>
    Call each handler in turn, each under its own guard.
    </summary>
    <param name="handlers">Bound methods taking no arguments, in call order.</param>
    <param name="failures">Dict of handler name to consecutive failure count, kept by the caller across ticks.</param>
    <remarks>
    One bad handler must never kill the service, and must not take the
    others down with it either. The whole tick used to sit under a single
    guard, so a handler that raised every time skipped everything after it
    on every tick: the sleep timer, second from last, would never have
    fired, and the slow block (backup, schedule, background, stats) never
    ran. It also wrote a full traceback four times a second. Failures are
    now counted per handler and logged on the first and then every
    HANDLER_LOG_EVERY, and the count is cleared by a clean run.
    </remarks>
    """
    for handler in handlers:
        name = handler.__name__
        try:
            handler()
        except Exception:  # noqa: BLE001
            count = failures.get(name, 0) + 1
            failures[name] = count
            if count == 1 or count % HANDLER_LOG_EVERY == 0:
                _dlog("{0} failed, {1} time(s) running (continuing):\n{2}".format(
                    name, count, traceback.format_exc()), xbmc.LOGERROR)
        else:
            if name in failures:
                del failures[name]


if __name__ == "__main__":
    run()
