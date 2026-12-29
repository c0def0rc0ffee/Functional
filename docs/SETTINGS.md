# Functional: skin settings

All settings live in **Settings > Skin Settings**. The pages are listed down the left; each page is described below. Back to the [README](../README.md), or see [FEATURES.md](FEATURES.md) for what each part of the skin does.

![Skin Settings open on the Overall page, with the page list down the left and a live preview of Home in the corner](../screenshots/skin-settings.jpg)

Toggle settings show an accent **dot** when on. Most changes apply immediately; a few service-backed ones take effect on the next launch.

## Overall

- **Accent colour**: Blue, Red, Green, Orange, Amber, Purple, Teal, Pink, Wallpaper (follows the background picture, needs the Pillow module, offered on the pick), or any colour from a picker, with the highlight shade following it
- **Text on Accent**: White, or Auto for dark text on a light accent such as Amber
- **Colours**: Default, Light (pale panels with dark text) or Dim (a softer dark); video, pictures and the Home wallpaper keep dark glass and light text, a seasonal theme in force takes its own colours, and a change reloads the skin once
- **Notification position**: 6 placements
- **Seasonal Themes** (the Season row): Halloween and Devil's Night from 29 to 31 October, Christmas and Christmas Eve from the first Saturday of December to Boxing Day, each on by itself unless switched off, or picked by hand
- **Christmas Snow**: the falling snow in the Christmas theme, on unless switched off
- **Snow Speed**: how fast the Christmas snow falls, Very slow, Slow, Normal or Fast; Normal is the default, a gentle drift, and Fast is the rate the snow had before the setting
- **Reduce Motion**: turns off the slide and fade effects across the skin; seasonal decorations keep their own switches
- **Preview Settings**: shows what the focused setting does, off by default
- **Diagnostics**: debug logging and its log folder, and Export Log, a sanitised copy of Kodi's log written to a folder you choose, addresses, hosts, home paths, film and music file paths, names and keys removed; it asks which log when Kodi has kept the one from its previous run, and the copy is for reading before you send it
- **Skin Settings Backup**: Back Up Now and Restore from Backup, with the age of the snapshot shown
- **Guide**: Open the Guide, the skin explained on the screen, section by section

## Themes

A theme is a look for the whole skin. Each of its parts has a row of its own, which wins over the theme until it is set back to Theme's Choice. Off with every row on Theme's Choice is the skin as it has always looked.

The page has two columns. The left one sets the look, with Badge Shape at its foot; the right one only matters once a selector is set to Your Own Picture. Rows for Your Own Picture stay greyed out until they apply, with a short note saying what each is waiting for.

**Theme**

- **Theme**: Off or Comic Book (comic lettering and a Comic Burst behind whatever has focus)
- **Font**: Theme's Choice, Noto Sans or Comic (Bangers for headings, Comic Neue for the rest; Latin letters only, so a title in another script shows as boxes)
- **Text Size**: Theme's Choice, Smaller, Normal, Larger or Largest; long labels are cut short sooner at the larger sizes

**Selectors**, the picture behind whatever has focus, one row per part of the skin:

- **Main Menu**: what marks the focused Home menu tile: Theme's Choice (Flash under Comic Book, Plain otherwise), Plain (the accent outline), Comic Burst, Hearts, Planes (one large see through burst, heart or aeroplane behind the tile, reaching over the tiles either side, which show dimly through it), Flash (a lightning flash in the accent colour behind the tile, bigger than it, popping up as it takes focus), Glow (an accent glow round the tile that brightens and fades once a second) or Your Own Picture; with Reduce Motion neither the Flash nor the Glow moves
- **Sub Menu**: the picture behind every other focused button (settings rows, side menus, dialog buttons): Theme's Choice (Comic Burst under Comic Book, Plain otherwise), Plain, Comic Burst, Hearts or Planes; a button has only one focus picture, so your own picture cannot show here
- **Round Buttons**: what marks the focused round button on Home's corner bar (Stats, Lists, Favourites, Add-ons, Settings, Switch Profile, Power): Theme's Choice (Flash under Comic Book, Plain otherwise), Plain (the accent disc), Comic Burst, Hearts, Planes (a see through shape behind the button), Flash, Glow (a soft accent ring that brightens and fades once a second) or Your Own Picture, cut round in an accent ring
- **Library Gallery**: the picture behind a focused poster, in the library and on the Home poster rows: Theme's Choice, Plain, Comic Burst, Hearts, Planes (one large see through burst, heart or aeroplane behind the poster, reaching over the posters either side; sideways only on a single row of posters) or Your Own Picture, which frames the poster or shows larger behind it (see Gallery Picture)
- **Library List**: the picture behind a focused list row: the same choices; Your Own Picture sits in a small badge at the start of the row, which keeps the accent colour behind it

**Your Own Picture**

- **Choose Picture**: the one picture every Your Own Picture shows, picked from the TV's own files

**Home Menu Picture**, with Main Menu set to Your Own Picture:

- **Picture Style**: how it marks the tile: Picture Fill (the picture fills the tile), Badge Above, Badge Below (a small badge by the tile, or on its lower edge where the screen has no room) or Big Picture (the picture half as large again as the tile, over the tiles either side, with the name on top)
- **Picture Shape**: the shape of your picture with Picture Fill and Big Picture: Rectangle, Square or Round, the last two cut like the badges and centred on the tile
- **Border**: On or Off, the accent outline, frame or ring round Picture Fill and Big Picture; Off leaves only your picture marking the tile

**Gallery Picture**, with Library Gallery set to Your Own Picture:

- **Picture Style**: Border (your picture as a frame round the focused poster) or Big Picture (your picture half as large again as the poster, behind it and over the posters around it, popping up as the poster takes focus; a poster at the edge of the gallery cuts it off there); the Home poster rows and other small thumbnails always use Border
- **Picture Shape**: with Big Picture, Rectangle (half as large again as the poster), Square or Round (as tall as the Rectangle, centred on the poster, cut to shape and ringed in the accent colour)
- **Border**: with Square or Round, On or Off, the accent ring round the shape; Off leaves only your picture

**Round Buttons**, with Round Buttons set to Your Own Picture:

- **Round Buttons Picture Style**: Picture Fill (your picture in place of the disc, with the icon on top), Picture Only (the picture with no icon) or Big Picture (the picture half as large again behind the icon, over the buttons either side)

**Badge**

- **Badge Shape**: Square or Round, for the badge at the start of a list row (Library List) and for Badge Above and Badge Below on the Home menu

Theme, Font, Text Size and Sub Menu apply when you leave Skin Settings. The skin reloads up to three times, about twelve seconds apart, so give it half a minute.

## Background

- The unified background mode, and the image or folder picker
- For From Lists: Wallpaper Lists (which of your lists) and Order (In Order, or Random, No Repeats)
- Dim
- Following the focused tile and a slow zoom, both off by default
- Slideshow interval and caption position
- The time of day schedule
- Whether the background (or live video) shows on every screen

## Main Menu

- Show or hide each menu item, including Weather, Lists and Stats
- The main menu position
- The corner bar position, its Favourites, Add-ons, Power and Profile buttons, and the Lists and Stats icons
- Invisible round buttons
- Kids Mode and Adult Mode, in the master profile only: which profiles on this box children use, and which are kept for grown ups, each a tick list (tick none to turn a mode off). In the Kids profile a child can only find and play films and shows; the hold menu offers Resume and Play only, the power menu the sleep timer only, and everything else waits behind the Parent button (the settings icon), which asks the master code and locks again on leaving Skin Settings or after ten minutes. The Profile button becomes Grown Ups in Kids and Back to Master in Adult, both asking the master code; with more than one Kids profile, the button in Kids also offers the other Kids profiles, each asking its own lock code only if it has one, and nothing else. Both modes need a master lock code (off by default)
- Set Up Kids and Adult Modes, in the master profile only: checks each chosen profile (skin, Jellyfin add-on on and on Add-on paths, no Radarr key in Kids, Kodi's locks, and for Adult Kodi's login screen on, as without it Kodi starts in the last profile used without asking its code), says what is missing, and offers a switch into Kids to finish, asking which when there are several

## Home Screen

- The stats panels and Continue Watching
- A Hide entry in the Continue Watching hold menu, which keeps a title or a Next Up show out until it is played again (off by default)
- A Watchlist tab beside Continue Watching and Recently Added, showing a tag or one of your lists (off by default)
- Up to three rows of posters under the main menu, each with its own source; while any is on the menu sits at the top (off by default)
- **Hide Empty Rows** (off by default): a Home row with nothing to show is left out and the rows below move up, until it has something to show again; with every row empty the menu goes back to its own position. Off, an empty row stays and says Nothing here yet
- Focused Title as Backdrop: while a Home row or a pop up row has focus, the title under the cursor fills the background with its fanart and shows its logo (off by default)
- Declutter When Idle: with no key pressed for a while, Home fades to its background and keeps only the pieces you tick; any key or mouse movement brings it all back, and that first press still does its usual job (off by default)
  - **Declutter After**: 30 seconds, 1, 2, 5 or 10 minutes, 1 minute until you choose. Kodi's own screensaver needs a longer delay than this, or it starts first
  - **Dim While Decluttered**: how dark the background goes while Home is decluttered: As Usual (the Background page's Dim, the default), none, 25%, 50%, 75% or 90%
  - **Keep** rows: Clock, Date and Weather and Stats (both kept by default); Coming Up List, Background Captions, the Add To List Button beside a caption, the Previous and Next Buttons at the screen edges, Corner Bar, and Logo and Version (all off by default)
  - **Coming Up While Decluttered**: with Keep Coming Up List on, how many of the next slots stay, each with its day heading: All (the default), 1, 2, 3 or 5
  - **Weather In Centre** (off by default): with Centre While Decluttered on, the current temperature and conditions show in the middle of the screen, under the date when the clock is there, otherwise as the last line under the caption; needs a weather add-on set up in Kodi
  - **Year Under Title** (off by default): with Centre While Decluttered showing the caption, the year sits on a line of its own just below the title or its logo, and the title leaves its year out
  - The menu, the Home rows, the focused title's logo, the Continue Watching tabs, the greeting and the round Favourites, Add-ons, Settings and Power buttons always go; Keep Corner Bar keeps only what is playing, the queue and the sleep countdown
- Logo, date and time, weather widget, greeting beside the clock (off by default), footer and loading splash
- The sleep timer and its countdown

## Library

- Gallery thumbnail size, small-grid column count and poster shape (Compact on a fresh install, Tall kept on a box that already had it)
- Rounded corners for posters and thumbnails (off by default)
- Context menu position (centre or left edge)
- Default sort order and direction for Movies and TV Shows
- Info bar position and toggles for every metadata field
- 4K, HDR and resolution badges on the gallery posters (off by default)
- Title age on the info screens
- The studio or network logo on the film and show information screen, from Kodi's Studio Icons pack (off by default). Switching it on offers to install the pack; switching it off offers to leave, disable or uninstall it
- A More like this row on the info screens: the same collection, director or genre (off by default)
- Cast Opens Actor Page, at the foot of Visible Fields: selecting someone in the cast opens a page with their photo, name and every film and show of theirs in the library, newest first; Back returns to the title, and playing from it closes the page and the information screen. Off, a cast click opens the library filtered to them as before (off by default)
- Play Choices for Shows: a show's hold menu in the library gains Play This Show, which plays the next unwatched episode, plays from the first episode, or adds the whole show to the queue; OK still opens the show (off by default)
- Decade and Several Genres: the slide out gains a Decade row (2020s back to Before 1950) and the genre picker ticks several genres, showing titles in any of them; both stack with Search, and Decade and Age replace each other (off by default)

## Lists and Favourites

- Where the Lists screen keeps its action buttons
- What porting a list does to the current queue
- An offer to power down when a Port by Time queue finishes (off by default)
- The default Favourites filter

## Playback

- **OSD position**
- **OSD thumbnail**
- **Video dim level**
- **Chapter marks**: a progress bar with chapter marks on the OSD and seek bar (off by default)
- **Sleep timer button** on the OSD (off by default)
- **Info panel**: an info panel that closes itself, and a film's logo on it (both off by default)
- **Start of film badge**: the picture mode, resolution and age rating (off by default)
- **Next episode card**: shown near the end of an episode, with Play Now (off by default; each show can choose its own from its info screen)
- **Skip Intro pill**: shown over intros and recaps your Jellyfin server has marked, with Skip Credits as a sub option (off by default). The markers come from the Intro Skipper or TheIntroDB plugin on the server. Each show can choose its own from its info screen
- **Playback Buffer**: buffer level on the OSD, the Full Buffer button, and a reset to Kodi defaults

## Radarr

Ties one list to a Radarr server, so that list gets a **Remove from Radarr** button on the Lists screen. It asks first, then Radarr removes every film on that list, deletes the files and blocks the films from being added again.

- **Address** and **API key**: where your Radarr server is. They are kept in the skin's add-on data folder, not in skin settings, and the key only ever shows as Set or Not set
- **List to remove from**: the one list that gets the button, or None
- **Dry run**: while on, nothing is removed and the log records what would have happened. Turning it off asks first
- **Test Connection** and **View Log**

## Add-ons

Settings for other add-ons on the same box. The JellyStat and Engage sections show only when their add-on is installed; Lyrics always shows.

- **JellyStat**: JellyStat's figures under the stats, and **Let JellyStat manage the lists** (on by default)
- **Engage and Coming up**: the next Engage slot under the stats, the next few Engage slots down the left, and the Coming up list's switches for when queued slots really start, an Ends At line after each run, scrolling through the week with Down, and a **Start early** button beside the heading that starts the next slot due today now with the slots that follow it queued behind (off by default, needs Engage 1.11.13 or later; press Up from the top of the list to reach it). The countdown to the slot that plays next has no switch here: it shows whenever Engage's own **Count down to the next slot in Coming up** setting is on
- **Lyrics**: **Lyrics on the Music Screen** shows CU LRC Lyrics' lyrics in the skin's own look, the line being sung large; off, they keep a plain panel like the add-on's own. Switching on offers to install CU LRC Lyrics and start it with Kodi; off offers to leave, disable or uninstall it (off by default)
- **Type from a Phone**: a code on the keyboard dialog opens a page on this box where text typed on the phone lands in the field on the TV; plain HTTP, reachable by anyone on the box's own network who has the code and not encrypted, so not for passwords; with its port, 8766 until changed
- **Settings From a Browser**: a page on this box, opened on a phone or computer on the same network from the address or code shown under the switch, listing every skin setting as it is on the TV right now, grouped by page with its help in full and a search box. Any switch, choice or text box can be changed there and the TV follows at once; text takes letters, digits, spaces, apostrophes, hyphens and . : / _ @ ? = & % + only. The Radarr API key can be set there but is never shown. Back Up Now, Test Connection and Export Lists work from the page, Export Lists saving lists.json on the phone or computer. Export and import at the foot of the page save every setting the page can change as a file and load it on this box or another: an import says first what would change and skips any setting or value the page itself does not offer (a setting greyed out on the TV is still set, as the TV's own Restore sets it), and the Radarr key, Kids and Adult, and the settings changed only on the TV are never in the file. Plain HTTP on the box's own network, so anyone there with the address can see and change the settings. Shares the port above, switches itself off after 30 minutes unused, is never on in a Kids or Adult profile, and is not switched on again by restoring a backup (off by default)

## About

The last entry in the page list. Nothing on it can be focused or changed, and it adds no setting; it is there to read, and to read out when something needs fixing.

- **Skin and box**: the skin's version, Kodi's version, the system, the device name, the screen, free memory, how long Kodi has been running, the profile and the language
- **Add-ons**: the Functional repository, Engage, JellyStat, JellyRate, Jellyfin for Kodi, Studio Icons, CU LRC Lyrics and Pillow, each with its version, **Switched off** or **Not installed**; all of them are optional
- **How it is set up**: Theme, Season, Colours, Accent, Background, how many Home rows are on, Kids Mode and Adult Mode as this profile sees them, Type from a Phone and Settings From a Browser
- **Health**: **Helper** says Running, with when it started, only if the skin's helper answers as the page opens, and Not answering if it does not; then the last settings backup and the free disk space
- **Library**: the number of films, TV shows and episodes

It is not on the Settings From a Browser page, which lists only what can be changed.
