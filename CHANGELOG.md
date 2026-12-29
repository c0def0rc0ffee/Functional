<!--
  <summary>
  What changed in each release of the Functional skin, newest first. The
  section for the version in addon.xml is copied into that file's news
  element by build_zip.py (run it with the news flag after a version bump)
  and becomes the GitHub release notes at publish time, so this file is
  the one place a change is described.
  </summary>
-->
# Changelog

Newest first. Releases before 0.12.0 are described in their GitHub release notes.

## 1.0.2 (29/12/2026)

- Fixed: Picture Shape Square and Round on the Main Menu selector, and
  the badge, cut a picture that is not square to the shape properly.
- New: two more things a Home row can show, Duplicate Films and
  Duplicate Episodes: the titles the library holds more than once, one
  poster each with how many copies there are ahead of its name, and the total in the row's
  heading. Films match on their IMDb or TMDb id, or on the same title
  and year unless their ids of the same kind differ; a copy that could
  be either of two different films is left out. Episodes match on the
  same show, season, episode number and title, so wrongly numbered
  episodes are not counted. Pressing a poster lists the copies by picture
  size, codec, running time, file size, file name and folder, and plays the one you
  choose. An empty row says No duplicates. The library is read in the background,
  only while such a row is on, and again after a scan or a clean.
- New: a Round Buttons selector on the Themes page, for the round
  buttons on Home's corner bar: Theme's Choice, Plain, Comic Burst,
  Hearts, Planes, Flash, Glow or Your Own Picture, with a Picture Style
  of its own (Picture Fill, Picture Only or Big Picture). Under Comic
  Book, Theme's Choice gives the round buttons the Flash.
- New: Weather In Centre, with the Declutter rows on the Home Screen
  settings page, off by default. While Home is decluttered, the
  current temperature and conditions join the clock or the caption in
  the middle of the screen.
- New: Year Under Title, with the Declutter rows on the Home Screen
  settings page, off by default. While Home is decluttered and the
  caption sits in the middle of the screen, the year shows on a line
  of its own just below the title or its logo.
- New: Hide Empty Rows, on the Home Screen settings page, off by
  default. A Home row with nothing to show, such as Films in Progress
  with nothing part watched, is left out and the rows below move up,
  until it has something to show again.
- Changed: there is one hidden page now. It has a new way in, says who
  the skin is made for and shows the photo; the older one is retired.
- New: About, the last entry in the Skin Settings page list. A page to
  read, not to change: the skin and Kodi versions, the system, screen,
  memory, profile and language; each add-on Functional works with and
  whether it is installed, switched off or missing; the main choices
  made in Skin Settings (Theme, Season, Colours, Accent, Background,
  Home rows, Kids and Adult modes, Type from a Phone, Settings From a
  Browser); and health: whether the skin's helper answers, when the
  settings were last backed up and the free disk space; and the
  library's size. The page list's entries are a little shorter so all eleven fit.
- Changed: Comic Burst, Hearts and Planes on the Main Menu and Library
  Gallery selectors are now one whole shape, a burst, a heart or an
  aeroplane, drawn behind the focused tile or poster and larger than it,
  so it reaches over the items either side. The shape is see through:
  what it covers shows dimly and the focused tile or poster on top stays
  at full strength. On a single row of posters (the Home rows, Showcase,
  Fanart Strip, cast and bookmarks) it grows sideways only. A thin
  outline in the accent colour marks the focused item itself. The Sub Menu
  and Library List selectors keep their framed presets.
- New: Show Finish Times in a list's List Options. Switched on for that
  list, each item shows when it would start and finish if the list were
  played in order from now, kept up to date as the clock moves on, with
  the day named once it runs past midnight. An item with no known length
  says so, and the items after it show no times.
- New: Manage Lists on the Settings From a Browser page. From a phone you
  can rename lists, make a new empty one, switch Remove Watched and Show
  Finish Times, set the Port by Time length, choose the order lists are
  kept in, and move items up, down, to another list or off a list.
  Adding items and removing a whole list stay on the TV. A change made on
  the TV meanwhile is never overwritten: the page reads the lists again.
- New: a background drawn from your own lists. Slideshow: From Lists
  joins the Background mode, after By Genre. Wallpaper Lists ticks
  one or more of the skin's lists, the Watchlist included, and pools
  their pictures into one collection; Order shows them In Order (the
  lists as the Lists screen orders them) or Random, No Repeats, a
  shuffle that shows every picture once before shuffling again. An
  episode or season shows its show's fanart and a song its artist's.
  A film or episode saved from an add-on stream, which has no library
  id, is found in the library by its title and year, or by its show's
  name; anything with no fanart, no match or more than one match is
  skipped. Editing a ticked list carries
  on from the picture on screen. Each time of day slot keeps its own
  lists and order.
- New: four more library views, in the side menu under View. Showcase is
  one row of posters with the focused one large in the centre, the
  others smaller and dimmed either side, and its synopsis underneath.
  Fanart Strip fills the screen with the focused film's fanart over a
  row of small posters. Poster and Plot is a list of titles with the
  poster and full plot beside it. Landscape Wall is a grid of wide
  tiles. The info bar stays where it is set, top or bottom, in all of
  them. In the two row views, Up opens the side menu.
- New: Themes, a page of its own in Skin Settings. The first theme is
  Comic Book: comic lettering (Bangers and Comic Neue, both under the
  SIL Open Font Licence) and a Comic Burst behind whatever has focus.
  Font, Text Size (Smaller, Normal, Larger, Largest) and four selectors
  each override the theme on their own, set out in two columns, with
  everything for Your Own Picture on the right, greyed out until a
  selector uses it. Main Menu marks the
  focused Home menu tile with Plain, Comic Burst, Hearts, Planes, a
  lightning Flash that pops up behind it, a pulsing Glow round it or
  Your Own Picture, which fills the tile, sits in a badge above or below
  it, or shows as a Big Picture over the tiles either side (Picture
  Style), as a Rectangle, Square or Round (Picture Shape), with or
  without a border (Border); Comic Book uses the Flash there. Sub Menu
  covers every other button with Plain or a preset. Library
  Gallery and Library List cover posters and list
  rows, each with Plain, a preset or Your Own Picture, which frames a
  poster or shows half as large again behind it, over its neighbours
  (Picture Style) as a Rectangle, Square or Round (Picture Shape), with
  or without a ring (Border), and
  sits in a small Square or Round badge at the start
  of a list row. Off by default, and Off is the skin as
  it was. A change applies when you leave Skin Settings and reloads the
  skin up to three times, about twelve seconds apart.
- Changed: the seasonal Theme row on the Overall page is now called
  Season, so it is not confused with the new Themes page.
- Changed: Declutter's Keep Background Captions now keeps only the
  caption text. The Add To List button beside it and the previous and
  next buttons at the screen edges each have a Keep row of their own on
  the Home Screen page. A box that kept the captions has both new rows
  ticked once on update, so nothing it shows changes.
- Changed: a fresh install starts the Gallery on the Compact (2:3)
  poster shape. A box already set up keeps the shape it has.
- New: Settings From a Browser, on the Add-ons page of Skin Settings.
  Scan the code or type the address shown under it on a phone or
  computer on the same network to see every skin setting as it is on the
  TV, with its help in full and a search box, and change it there; the
  TV follows at once. Tile labels, the watchlist tag and the Radarr API
  key (write only, never shown) can be typed there too, and Back Up Now,
  Test Connection and Export Lists work from the page, Export Lists
  saving lists.json on the phone or computer. Export and import move
  every setting the page can change to a file and back, on this box or
  another; an import is checked first, says what would change, and
  skips any setting or value the page itself does not offer. It
  switches itself off after 30 minutes unused and is never on in a Kids
  or Adult profile. Off by default.
- New: Kids Mode and Adult Mode, on the Main Menu page of Skin Settings
  in the master profile, each a tick list of the profiles children use
  and the profiles kept for grown ups. In a Kids profile a child can only
  find and play films and shows: the hold menu offers Resume, Play from
  beginning and Play, the power menu the sleep timer, and the library
  keeps to the film and TV lists. Everything else waits behind the Parent
  button and the master code, which locks again on leaving Skin Settings
  or after ten minutes. Both modes need a master lock code.
- New: the Profile button, a round icon on the Home corner bar while
  Kodi has more than one profile, opens Kodi's profile picker. In Kids it
  is Grown Ups, asking the master code, and with several Kids profiles it
  also offers the others; in Adult it is Back to Master. Show Profile
  Button on the Main Menu page hides it.
- New: Set Up Kids and Adult Modes checks every chosen profile and says
  what is missing. Adult needs Kodi's login screen on, as without it Kodi
  starts in the last profile used without asking its code.
- New: Christmas Snow and Snow Speed on the Overall page; the snow now
  falls at half its old rate by default.
- Fixed: nothing of one profile's Home (tiles, background, rows,
  Favourites and Lists) shows in the next profile after a switch.
- Fixed: switching to Functional during a seasonal theme could fall back
  to the old skin.
- Fixed: with the corner bar and a background caption both on the top
  edge, the corner bar could not take focus.

## 1.0.1 (04/12/2026)

- New: a Start early button for the Coming up list. Coming up: Start
  early button, on the Add-ons page under the other Coming up rows, off
  until you switch it on, puts Start early at the right of the Coming up
  heading on Home. It starts the next slot due today now and queues the
  slots that follow straight on from it, so none of them starts again at
  its set time. Press Up from the top of the list to reach it. It needs
  Engage 1.11.13 or later.

## 1.0.0 (03/12/2026)

- New: Light and Dim colours. Colours, on the Overall page beside the
  accent, Default until you choose: Light gives pale panels with dark
  text across the library, dialogs and settings; Dim is a softer dark,
  slate grey in place of near black. Video, pictures and the Home
  wallpaper keep their dark glass and light text whichever is picked,
  and a seasonal theme in force takes its own colours until it ends.
  Changing it reloads the skin once, after anything playing has stopped.
- New: Wallpaper, a new choice on the Accent Colour row: the accent follows
  the background picture, sampled by the skin's helper each time the
  slideshow moves or the static image changes. It needs the Pillow image
  module from the Kodi repository, which the pick offers to install. The
  focused title's backdrop and a folder slideshow without the step buttons
  are drawn by the skin alone, so the accent keeps the last picture's colour
  while they show.
- New: the Guide, from Open the Guide on the Overall page: the skin
  explained on the screen, with getting started, Home, the library and the
  player, then every setting page by page in the words of the help panel,
  and a Good to know page.
- New: Export Log, under Diagnostics on the Overall page: a copy of Kodi's
  log written to a folder you choose with addresses, hosts, home paths,
  film and music file paths, names and keys taken out, headed by a count
  of what was removed, for sending with a fault report. Saved where you
  choose and sent nowhere else; a folder on a network share is asked
  about first. When Kodi has kept the log of its previous run, which is
  the one that matters after a crash, it asks which to copy. Read the
  copy before you send it: patterns catch a great deal, not everything.
- New: Type from a Phone, on the Add-ons page, Off by default: a code on
  the keyboard dialog opens a small page on this box, and text typed on
  the phone lands in the field on the TV, with a Send and finish that
  presses OK as well. It is plain HTTP, reachable by anyone on the box's
  own network who has the code, and the text is not encrypted, so it is
  not for passwords or a shared network; the box never serves it on a
  public address. The port is yours to set; the address shows under the
  code for typing by hand.
- Fixed: a sleep timer set to a number of episodes counted a song from
  the music library or a slideshow picture ending as an episode, so
  music between episodes could power the box down early.
- Fixed: installed while another skin was on screen, the skin wrote its
  two info bar clearance defaults into that skin's settings and kept none
  of its own. They are now set once Functional is the live skin.
- Fixed: switching to another skin left the lists service for JellyStat
  running. It now stops, and starts again when Functional is back.
- Fixed: a Radarr address that answered with a redirect was followed with
  the API key attached. A redirect is now refused and reported.

## 0.23.41 (03/12/2026)

- Fixed: the subtitle button on the video OSD went straight to the online
  subtitle search, so there was no way on the OSD to turn subtitles on or
  off. It now opens Kodi's subtitle settings, which hold the on and off
  switch, the stream picker, the delay and a Download button that leads
  on to the search.
- Changed: the Full Buffer button on the video OSD is now off until it is
  switched on in Video OSD settings. It used to be shown by default.
  Anyone who had it showing will need to switch it back on.

## 0.23.40 (03/12/2026)

- Fixed: on a fresh install the main menu could read "Download icons",
  "Most played albums" and bare numbers instead of Movies, TV Shows,
  Music and Pictures. The skin's service starts the moment the skin is
  installed, while the previous skin is still on screen, and named the
  tiles from that skin's strings. It now waits until Functional is the
  live skin before it publishes anything.

## 0.23.39 (18/11/2026)

- New: Decade and Several Genres, on the Library page, Off by default:
  the library's slide out gains a Decade row, from the 2020s back to
  Before 1950, and the genre picker ticks several genres, showing titles
  in any of them. Both stack with Search; Decade and Age replace each
  other. Random play keeps to the ticked genres.

## 0.23.38 (18/11/2026)

- Changed: while Home is decluttered, the round buttons and the greeting
  always go. Keep Corner Bar now keeps only what is playing, the queue
  and the sleep countdown, and a kept clock shows the time alone.
- New: Coming Up While Decluttered, under Keep Coming Up List: how many
  of the next slots stay while Home rests, All (the default), 1, 2, 3 or
  5, each with its day heading.
- New: Dim While Decluttered, under Declutter After: how dark the
  background goes while Home rests, As Usual (the default), none, 25%,
  50%, 75% or 90%.

## 0.23.37 (17/11/2026)

- New: Declutter When Idle, on the Home Screen page, Off by default:
  after a set time with no key pressed (30 seconds to 10 minutes, 1
  minute until you choose), Home fades to its background and rests like
  a screensaver. The clock, date and weather and the stats stay unless
  you untick them; the Coming up list, background captions, corner bar
  and logo stay only if you tick them. Any key or mouse movement brings
  it all back. Kodi's own screensaver needs a longer delay than this.
- New: Play This Show. Play Choices for Shows, on the Library page, Off
  by default: a show's hold menu in the library gains Play This Show,
  which plays the next unwatched episode, plays from the first episode,
  or adds the whole show to the queue. OK still opens the show.
- Fixed: the hold menu keeps every entry on screen whatever skin rows
  show above it, opens on the first row, and walks every row in order on
  Down and round the wrap.

## 0.23.36 (17/11/2026)

- New: lyrics on the music screen. Lyrics on the Music Screen, on the
  Add-ons page, Off by default: CU LRC Lyrics' lyrics show in the skin's
  own look, a centred column over a dimmed visualisation with the line
  being sung large and the lines around it dim. Switching it on offers to
  install CU LRC Lyrics and start it with Kodi; switching it off offers to
  leave, disable or uninstall it. Off, anyone already using CU LRC Lyrics
  sees a plain panel like the add-on's own.

## 0.23.35 (14/11/2026)

- New: the focused title as the Home backdrop. Focused Title as
  Backdrop, at the foot of the Home Screen page, Off by default: while a
  Home row or a row of the Continue Watching pop up has focus, that
  title's fanart fills the background and its logo shows, top left over
  the pop up and under the Home rows. A title with no fanart gets a plain
  background and its name. The background caption fades while it shows.

## 0.23.34 (13/11/2026)

- New: an actor page. Cast Opens Actor Page, at the foot of the Visible
  Fields list on the Library page, Off by default: selecting someone in
  the cast on the information screen opens a page over it with their
  photo and name and every film and show of theirs in your library,
  newest first. Back returns to the title you came from. Off, a cast
  portrait opens the library filtered to them as before.

## 0.23.33 (13/11/2026)

- New: a More like this row on the information screen. More Like This,
  at the foot of the Visible Fields list on the Library page, Off by
  default, picks Same Collection, Same Director or Same Genre: up to
  twelve titles from your library under a shortened plot, newest first.
  A show uses its genre, and a genre match keeps to five years either
  side of the film.
- Fixed: rows read through a filtered library path (Continue Watching
  while titles are hidden, Next Up, the Watchlist, the Home rows) could
  show a More entry or come out in title order; each now sorts and
  limits itself. A Home row of titles in progress still runs A to Z
  while any title is hidden from Continue Watching.

## 0.23.32 (13/11/2026)

- New: the studio or TV network as a logo at the top right of the
  information screen. Show Studio or Network Logo, at the foot of the
  Visible Fields list on the Library page, Off by default, uses Kodi's
  own Studio Icons pack. Switching it on without the pack offers to
  install it, or to switch it back on when disabled; switching it off
  offers to leave, disable or uninstall it. Nothing is installed or
  removed without a yes.

## 0.23.31 (13/11/2026)

- New: up to three rows of posters on Home. Home Row 1 to 3 on the Home
  Screen page, each Off by default, pick a source: recently added films
  or episodes, films or episodes in progress, unwatched films or shows,
  random films, or one of your lists. While any row is on the main menu
  sits at the top to make room and Menu Position is greyed out; with
  every row off Home is as it was. A row with nothing in it says so and
  the focus passes it by. Beside Engage's Coming Up list the rows run
  narrower, and under a top corner bar they start lower.
- Changed: Up and Down on Home now run top to bottom in one line through
  the menu, the rows, the caption buttons, the corner bar and the tabs.

## 0.23.30 (13/11/2026)

- New: a Watchlist tab beside Continue Watching and Recently Added. A new
  setting, Watchlist Tab on the Home Screen page, Off by default, picks
  its source. Tag shows the films and shows carrying a tag you type in
  Watchlist Tag (Watch later when left empty), newest added first. List
  shows one of your lists, chosen in Watchlist List, in the list's own
  order: films and episodes play from it, a whole show or season opens
  its page. Renaming or deleting that list carries the setting with it.

## 0.23.29 (13/11/2026)

- New: titles can be hidden from Continue Watching. A new switch, Allow
  Hiding from Continue Watching on the Home Screen page, off by default,
  adds Hide to the press and hold menu of the Continue Watching pop up. A
  hidden film or episode stays out of its row until it is played again;
  on a Next Up row it hides the show until any of its episodes is played.
  Switching it off shows them all again. Nothing is written to the
  library.
- Changed: Next Up is now a row of library items, so a press and hold on
  it opens the same menu as the rows above (Resume, Mark as watched, Mark
  as unwatched, and Hide when that is on), and a click plays as theirs
  do. Its shows now run A to Z.

## 0.23.28 (13/11/2026)

- New: the Coming up list counts down to the slot that plays next. While
  Engage's countdown switch is on (Engage 1.11.11 or later) and the next
  slot is within its window, its line shows the minutes left and a thin
  bar that empties as it nears.
- New: the skip pill can be set per show: the default, Intros and Recaps,
  With Credits, or No Pill. The info screen's per show button reads This
  Show while the pill is on and asks which choice to change. A show set to
  No Pill asks the server nothing. The Playback page's switch still turns
  the pill off for every show, and it stays off by default.

## 0.23.27 (11/11/2026)

- Fixed: TV episodes could get stuck sorted by rating. Kodi keeps one
  sort for every episode list, so choosing Rating in one show sorted
  them all that way, and the Sort menu had no way back. The Sort menu
  now has an Episode choice in episode lists, which puts every show
  back in season and episode order.

## 0.23.26 (10/11/2026)

- Fixed: saying yes to powering down after a Port by Time queue could
  be refused with "No queue of videos is playing", because the answer
  came before Kodi had started the queue's first item. A yes now waits
  up to 30 seconds for the queue to start, so the box powers down after
  it as asked and Queue shows on the seek bar and the OSD.

## 0.23.25 (10/11/2026)

- New Follow Focused Tile row under Skin Settings, Background, below
  the mode selector, off by default. Switched on, focusing the Movies,
  TV Shows or Music tile on Home turns the background to random fanart
  of that kind, and every other tile keeps the chosen mode. Moving
  between tiles brings back the picture each kind was showing, the
  edge buttons step through the followed pictures, and a kind with no
  fanart leaves the mode in charge. Left off, the background looks as
  before.

## 0.23.24 (09/11/2026)

- New Slow Zoom row under Skin Settings, Background, below Dim, off by
  default. Switched on, the background picture zooms slowly in and out,
  about a tenth over 30 seconds each way, while the dim, the captions
  and the seasonal decorations hold still. It follows Show On All
  Screens, is one setting for every time slot, and Reduce Motion stops
  it. Left off, the background looks as before.

## 0.23.23 (09/11/2026)

- New Skip Intro Pill row under Skin Settings, Playback, off by
  default. While an intro or recap your Jellyfin server has marked is
  playing, a Skip Intro or Skip Recap button shows bottom right with a
  bar that empties as it plays: OK skips to its end, Back hides it. Skip
  Credits Too adds the end credits, but not while the Next Episode Card
  is on. The markers come from the Intro Skipper or TheIntroDB plugin on
  the server. Switching the pill on offers to turn the Jellyfin add-on's
  own skip buttons off so the two do not overlap, and switching it off
  offers them back. Left off, playback looks as before.

## 0.23.22 (08/11/2026)

- New Text on Accent row under Skin Settings, Overall, beside Custom
  Accent Colour. Left on White, every screen looks as before. Set to Auto,
  the text on a focused row or button, a selected list row and the badge
  pills turns dark when the accent is light: Amber, Orange, or a custom
  colour that is light, so a yellow accent stays readable. Text on the
  skin's dark panels is not touched.

## 0.23.21 (08/11/2026)

- With the next episode card switched on, a show's info screen has a
  Next Card button: each show can use the default, Unwatched, In Order or
  no card at all. The choice stays with the show when the library is
  refreshed. With the card switched off nothing changes.

## 0.23.20 (08/11/2026)

- New Next Episode Card row under Skin Settings, Playback, off by
  default. Set to Unwatched or In Order, a card shows the next episode
  bottom right near the end of a library episode, as the credits start
  or at the time set on At the Latest. OK plays it at once and Back hides
  the card. Live TV, specials and a queue that already has a next item
  get no card. Left off, playback looks as before.

## 0.23.19 (07/11/2026)

- New Offer to Power Down After Port by Time switch under Skin Settings,
  Lists and Favourites, off by default. Switched on, Port by Time asks
  whether to power the box down when the queue finishes. It powers down
  only after the last item ends by itself, with ten seconds' warning in
  which any key keeps it on; stopping it yourself or playing something
  else calls it off. Left off, Port by Time asks nothing new.

## 0.23.18 (07/11/2026)

- New Show Start Badge switch under Skin Settings, Playback, off by
  default. Switched on, the first six seconds of a video show its picture
  mode (Dolby Vision, HDR10, HLG or SDR), its resolution and its age
  rating at the top right. Live TV never shows it. Left off, playback
  looks as before.

## 0.23.17 (07/11/2026)

- New Close Info Panel After setting under Skin Settings, Playback, Off
  by default. Set to 5, 10, 20 or 30 seconds, the info panel you open with
  Info during a video closes itself after that time.
- New Title Logo on Info Panel switch beside it, off by default. Switched
  on, the info panel shows a film's logo in place of its title when the
  film has one. Episodes and other videos keep their title. Left off,
  the info panel looks as before.

## 0.23.16 (07/11/2026)

- New Show Sleep Button switch under Skin Settings, Playback, off by
  default. Switched on, the video OSD gets a moon button left of Previous
  that opens the sleep timer choices, so a timer can be set or cancelled
  without leaving the film. Left off, the OSD and the power menu look as
  before.

## 0.23.15 (07/11/2026)

- New Show Chapter Marks switch under Skin Settings, Playback, off by
  default. Switched on, the video OSD gets a progress bar with a mark at
  the start of each chapter, and the seek bar shows the same marks. A
  file without chapters shows the bar alone. Left off, the OSD and the
  seek bar look as before.

## 0.23.14 (06/11/2026)

- New release badges on the movie gallery, three switches under Skin
  Settings, Library, Visible Fields, all off by default. 4K Badge marks
  4K and 8K films, HDR Badge shows HDR, DV for Dolby Vision or HLG, and
  Resolution Badge shows 1080, 720 or SD for films below 4K. The badges
  sit at the top left of the poster. Left off, the gallery looks as
  before.

## 0.23.13 (06/11/2026)

- New Preview Settings switch under Skin Settings, Overall, off by
  default. Switched on, the panel under the help text shows what the
  focused setting does: the Home Screen drawn live, or a picture of each
  value, following the value as you change it. A setting with nothing to
  show says so. Left off, Skin Settings looks as before.
- Fixed the dim settings at their no dim step. Video Dim, the Home
  background dim and the dim for other windows covered the screen in
  white at 0, in every earlier release. They now leave the picture at
  full brightness.

## 0.23.12 (05/11/2026)

- New Show Greeting switch under Skin Settings, Home Screen, at the foot
  of the Around the Screen list, off by default. Switched on, the clock
  on Home reads Good morning, Good afternoon or Good evening by the hour
  in front of the time, with your profile name when Kodi has more than
  one profile. It goes with the clock, so Show Date and Time off hides it
  too, and with the main menu at the top and five or more tiles there is
  no room beside the clock, so the time shows alone there. Left off, the
  clock reads exactly as before.
- A new install starts with the background on Slideshow: Recently
  Watched rather than Off, and Recently Watched shows random library
  fanart until something has been watched. An existing setup keeps its
  own choice, Off included.

## 0.23.11 (05/11/2026)

- New Rounded Corners switch under Skin Settings, Library, below Compact
  Posters, off by default. Switched on, the posters in the Movies and TV
  Shows gallery and the art on the video, music and add-on info screens,
  the version manager and the full screen info card are drawn with
  rounded corners, the focus frame, the watched badge and the watched count
  strip following the poster's shape. Left off, every poster is square as
  before. The rows below it on the Library settings page sit 40 px lower to
  make room.

## 0.23.10 (04/11/2026)

- New Reduce Motion switch under Skin Settings, Overall, off by default.
  Switched on, the slide and fade effects when windows, menus and pop-ups
  open, close, appear or go are skipped, so everything changes in one
  step, the moving art on the About and credits pages holds still, and the
  steam over the cup on the credits page is not drawn.
  The seasonal theme decorations keep their own switches. Left off, the
  skin moves exactly as before.

## 0.23.9 (04/11/2026)

- A list row whose library id had moved to another film, as happens when a
  file is replaced or the library rebuilt, could show one title and start
  another. Every stored id is now checked against the library after
  loading and again when a row is played, ported, moved or copied: a moved
  id is found again from the file, and one whose file has gone falls back
  to playing by path.

## 0.23.8 (22/10/2026)

- A list item's menu can now move or copy it to another list, or to a new
  one made there and then.

## 0.23.7 (22/10/2026)

- The Radarr settings page is called Radarr again, and the switch that lets
  JellyStat manage the lists has moved to the Add-ons page.
- The time on a Coming up Ends At line is no longer clipped.

## 0.23.6 (22/10/2026)

- New Add-ons page in the settings, holding the JellyStat and Engage
  settings that used to sit on the Home Screen page.
- A help panel under the settings pages says what the focused setting does
  and where on screen it shows.
- Coming up can end each run of back to back Engage slots with an Ends At
  line giving when the run finishes. Each Engage slot can turn its line off.
- Coming up can scroll: focus the list and press Down to go on through the
  week a day at a time; it goes back to the top when you move away.
- Needs Engage 1.11.8 for the Ends At line and the full week.

## 0.23.5 (22/10/2026)

- New setting, off by default: Coming up can show when Engage slots queued
  behind each other will really start. A slot set for 18:05 behind an 18:00
  one shows when the 18:00 one ends, counting from whatever is playing now.
  Only the list changes; Engage still prompts at the set time. Needs Engage
  1.11.7.

## 0.23.4 (21/10/2026)

- The Coming up list on Home now shows up to 22 Engage slots, up from 11,
  filling the room freed when a day groups its slots under one heading.
  The extra slots need Engage 1.11.6; an older Engage still gives the
  first 11.

## 0.23.3 (21/10/2026)

- Small polish and tidying behind the scenes.

## 0.23.2 (20/10/2026)

- The Coming up list on Home now groups a day that has more than one Engage
  slot: the day is shown once as a title, with each slot on its own line
  beneath it giving just the name and the time. A day with a single slot
  still shows as before, the name with when it is due underneath.

## 0.23.1 (14/10/2026)

- A Specials episode saved from the queue window with Save as List now keeps
  its season, so the Lists screen shows S00E01 under it rather than the show
  name alone.
- Import Lists no longer makes a second list whose name differs from one you
  already have only by case; such a list is skipped and a message says how
  many were. A lists file that already holds such a pair reads with the
  second one renamed, with a number in brackets, instead of dropped.
- Restoring a backup from JellyStat is refused when the backup names a list
  twice, ignoring case, and the list tied to Remove from Radarr is never
  copied onto more than one restored list.
- Setting Port by Time on the TV no longer makes JellyStat refuse its next
  change to the lists as made against an older version.
- The README and the install guide now describe the Lists page in Skin
  Settings and the JellyStat switch on it.

## 0.23.0 (13/10/2026)

- Your lists can now be managed from the JellyStat dashboard on a phone or
  laptop: make and delete lists, rename them, turn Remove Watched on or
  off, search the library to add films, whole shows or episodes, put the
  items in order or take them off, and back up or restore every list. The
  TV's Lists screen shows each change at once. It needs JellyStat 0.27.0 or
  later on the same box, and can be switched off in Skin Settings, Lists,
  which is the page that used to be called Radarr.

## 0.22.2 (13/10/2026)

- Sort Lists now keeps the lists in the order you pick. A new list, an
  item added or taken away, or a rename puts them straight back in that
  order, and the button shows which order is in force. The list you have
  selected stays selected when it moves. Oldest first is the order the
  lists were made in.

## 0.22.1 (13/10/2026)

- The Lists screen has a Sort Lists button at the end of its action row,
  shown when there are two lists or more. It puts the lists in order by
  name, newest or oldest first, or most or fewest items first, and keeps
  that order. Lists made before this count as made in the order they
  were already in.

## 0.22.0 (13/10/2026)

- A whole TV show or season can go on a list as one row. Press and hold
  on a show or season in the TV library and use Add To List. The row
  shows how many episodes it holds.
- Port to Queue plays every episode of it in order. Port Shuffled and
  Port by Time count the show or season as one item and pick one random
  episode from it, so a show added whole gives one episode and the same
  show added as two seasons gives two. A whole show leaves out Specials.
- On a list with Remove Watched on, an episode watched after the show or
  season was added is taken out of it, and the row goes once every
  episode has been watched.

## 0.21.3 (12/10/2026)

- The Coming up list on the left has separators: a faint line between
  slots on the same day, and a heavier one where the day changes.
- With the logo hidden and only the background caption in the top left,
  the Coming up list now starts just under the caption instead of well
  below it, which fits one more slot.

## 0.21.2 (12/10/2026)

- Coming up reads in white. The slots in the Coming up block and the
  list down the left now show their names and times in white like the
  rest of the stats column, with only the headings in the accent colour,
  and the list's names use the same size as its times.

## 0.21.1 (12/10/2026)

- No more lightning. The flash is gone from Halloween and from Devil's
  Night; the rain, fog and creatures stay as they were.
- On Christmas Eve the sleigh no longer jumps if it happens to be
  crossing the sky just before it comes in to land at midnight.

## 0.21.0 (12/10/2026)

- Christmas, a new seasonal theme. Cream on deep evergreen with a holly
  red accent and gold highlights, snow drifting down and frost in the
  corners. With no background picture of your own, a snowy village at
  night: a tree with twinkling lights and a star, a church, a robin on
  the fence, and a couple of things for those who look closely. With a
  picture, a soft night wash over it with the snow and frost on top.
  Santa's sleigh crosses the moon now and then.
- Christmas Eve, the night of 24 December: the village is always up and
  the sleigh comes round far more often. At midnight it lands on a
  rooftop and stays parked there all Christmas Day.
- Both come on by themselves from the first Saturday of December to the
  end of Boxing Day. The new setting Christmas every year switches that
  off without touching Halloween, and the Theme row picks either one by
  hand at any time.

## 0.20.0 (12/10/2026)

- Halloween has company: spiders scuttling across the screen, fast and
  slow, one now and then letting itself down a thread; a witch on her
  broomstick crossing the sky; and ghosts drifting past. The red tint
  over your background stays as it was, and Devil's Night is unchanged.
- The first time each year that Halloween comes on by itself, it starts
  with the red tint alone. After a while a spider shoots across, then
  another, then the witch, and it builds up from there, the fog rolling
  in and the lightning starting, until after about half an hour all of
  it is running. Every other time, after a restart or with the theme
  picked by hand, it starts with everything at once.

## 0.19.0 (12/10/2026)

- Seasonal themes, in a new Seasonal Themes section on the Overall
  settings page. Halloween turns the whole skin over to horror: bone
  text on near black, a blood red accent, window titles in a dripping
  horror lettering, fog drifting along the foot of every screen, dark
  corners, the odd flash of lightning and bats crossing the sky. With no
  background picture of your own, a haunted house stands on a hill under
  a blood moon with flickering jack o'lanterns; with one, the picture is
  washed red instead.
- Devil's Night, the night of 30 October, sets a cemetery in the rain
  behind every screen, with two headstones, Eric Draven and Shelly
  Webster. A crow flies in and lands on Eric's stone, taps it and caws,
  and every few minutes flies off and comes back.
- Both come on by themselves each year: Halloween on 29 and 31 October,
  Devil's Night on the 30th, until midnight going into 1 November. The
  setting Halloween every year can switch that off, and the Theme row
  picks either one by hand at any time of year. The colours change
  through Kodi's own skin colour setting, so the screen reloads once as
  a theme starts or ends; that waits until nothing is playing.

## 0.18.1 (12/10/2026)

- Coming up shows a slot's name alone. The block in the stats column no
  longer adds the episode after it, so a show reads as just its name,
  the same as the rows of the list on the left.

## 0.18.0 (12/10/2026)

- Coming up list, a Home Screen setting offered when the Engage add-on
  is installed, beside the Coming up block and independent of it. The
  next Engage slots run down the left of Home, each with its episode or
  film and when it is due; OK on a row opens Engage. The list starts
  under the logo and a top menu and grows down as far as the layout
  allows, up to eleven rows with the logo hidden and the menu out of its
  way; a wide menu row across the centre ends it above the row. It
  shows once an Engage release publishes the slots; until then nothing
  appears.
- A centred menu row of up to four tiles now sits on the screen centre
  beside the stats column instead of being pushed left with the wider
  rows.

## 0.17.0 (11/10/2026)

- Coming up, a Home Screen setting offered when the Engage add-on is
  installed. The stats column gains a block with the next Engage watch
  slot, its episode or film and when it is due; OK on it opens Engage.
  It shows once an Engage release publishes the slot; until then
  nothing appears.

## 0.16.0 (11/10/2026)

- Collections, a Library setting. The side menu's filter section gains a
  Collections row that opens Kodi's film collections, one entry each; a
  collection opens like any other list of films. A Show row there cycles
  All, Unfinished (some films watched, some not) and Not started, and
  Search at that level finds collections by name; the two stack. The
  context menu on a film in a collection gains Collection: <name>, which
  opens it. Kodi only lists a collection holding a single film when its
  own "Include sets containing a single movie" setting is on.

## 0.15.0 (11/10/2026)

- Add To List on the background, a Background setting. The caption
  gains a button after the title that puts the film on a list, or on a
  new one, the same picker the context menu uses.
- Previous and next buttons at the screen edges, a Background setting.
  Left and Right from the menu row reach them; Back steps through what
  has been shown, Next goes forward and then on to a fresh picture, and
  the timer carries on from there. They work on the picture folder
  slideshow as well as the library ones.

## 0.14.0 (08/10/2026)

- A new volume pop-up: a large ring in the middle of the screen with the
  volume percent at its centre, filling clockwise as the volume rises.
  Muted greys the ring and says so.
- Show when last watched, a Background setting. The caption under the
  title gains the date the film or show was last played, in the
  recently watched, random and genre modes.
- Unwatched films only, a Background setting for random mode. Only films
  never watched are picked, and TV shows are left out.
- Move and remove buttons on list items, a Lists and Favourites setting.
  The highlighted row on the Lists screen shows up, down and remove;
  Right and Left pick one and OK uses it. Remove asks first.
- Shuffle List in List Options puts a list in a new random order for
  good, after asking.
- Remove from Radarr: one list can be tied to a Radarr server on the new
  Radarr settings page, and its List Options then offer to remove that
  list's films from Radarr, deleting their files and blocking them from
  being added again. It asks first, starts in dry run, which only logs
  what would happen, and does nothing until an address, API key and
  list are set. The List Options drop down itself is new, holding
  Rename, Remove List and Remove Watched.

## 0.13.0 (02/10/2026)

- A fix release after a full review of the skin and its helper.
- Screens that could trap or lose focus no longer do: the Lists action row
  with an empty list selected, Favourites with nothing in a category, Home
  on a cold start, the genre picker's scrollbar and the subtitle search.
- Settings dialogs show their button row, the volume pop-up shows its
  level, the queue's highlighted row shows its title, progress dialogs
  have a bar and add-on information fits all of its buttons.
- The settings backup no longer rewrites itself every twenty seconds, and
  a settings reset can no longer replace the backup or grey out Restore.
- Lists are safer: an unreadable lists file is never overwritten, the
  previous copy is kept, and an import checks each item against this
  library.
- A sleep timer set on the clock now replaces an episode count, the music
  queue end time counts from the track playing, the Duration field switch
  works, and cancelling the search keyboard leaves the list alone.
- Picking a genre keeps an age or search filter, and a sort the list does
  not offer no longer reverses it.
- Home tiles keep clear of the stats column with up to eight tiles.

## 0.12.16 (27/09/2026)

- Remove Watched, a switch each list has on the Lists screen. Turned on,
  anything on that list that gets watched leaves it, with a notification
  saying which list it left. Finishing a film or episode counts, as does
  marking it watched by hand; a stream or file counts once it has played
  past nine tenths. Other lists holding the same item keep it.

## 0.12.15 (23/09/2026)

- Main menu tiles you own. The Main Menu settings page now has eight
  ordered slots; each can be one of the skin's screens or any favourite
  from Kodi's list (an add-on, a playlist, a library node, a file), with
  its own label. Untouched, the menu is exactly what it was.

## 0.12.14 (23/09/2026)

- Watched marks in the list view at last: a tick and a dimmed title on
  played rows. Shows and seasons that are part way through show their
  watched of total episode count, in the list and on the gallery poster;
  before, a show was marked only once every episode had been played.

## 0.12.13 (22/09/2026)

- Any colour as the accent: a Custom accent colour row on the Overall
  settings page opens Kodi's colour picker, and the highlight shade used
  for selected rows and figures now follows the accent, preset or custom,
  instead of staying blue.

## 0.12.12 (22/09/2026)

- A changelog. This file is the source of what changed, its current section
  travels inside the skin as the add-on's news, so the add-on info screen
  on the TV shows what a new version brought, and the same text becomes the
  release notes on GitHub.

## 0.12.11 (22/09/2026)

- Lists export and import on the Lists and Favourites settings page. Export
  copies the lists file to any folder Kodi can write to; import merges a
  lists file in by list name without removing anything, so it can be run
  twice safely.

## 0.12.10 (22/09/2026)

- Search in the library filter menu. A keyboard prompt narrows the list on
  screen to titles containing the text, stacking with the genre and age
  filters on movies and TV shows and working inside a show's episode list.
  A Clear row undoes it.

## 0.12.9 (22/09/2026)

- Four windows the skin had no file for: playback bookmarks and chapters,
  Kodi 21's Manage versions and Manage extras, the colour picker, and the
  controller configuration dialogs.

## 0.12.8 (22/09/2026)

- Sleep timer by episode: power down when the video playing now finishes,
  or after a chosen number of episodes, from the power menu.

## 0.12.7 (22/09/2026)

- A Recently Added tab beside Continue Watching opens the same pop-up on a
  page of the newest movies and episodes.
- Fixed the pop-up sitting too high with the tab at the top and Next Up
  hidden.

## 0.12.6 (22/09/2026)

- Next Up row in the Continue Watching pop-up: the next unwatched episode of
  every show you are part way through, with the same press and hold menu as
  the other rows.

## 0.12.5 (22/09/2026)

- Groundwork with no visible change: one helper for every command channel,
  named Home edges, and a static check suite the build runs before packaging.

## 0.12.4 (22/09/2026)

- Housekeeping from a code review: the Home menu no longer overlaps the
  corner bar or the Continue tab, the Watching block packs up when the
  blocks above it are hidden, the cast strip cannot show the previous
  title's actors, and every readout the service writes is localised.

## 0.12.3 (22/09/2026)

- The Lists screen's action buttons can sit along the top under the header
  instead of the bottom (Lists and Favourites settings).

## 0.12.2 (22/09/2026)

- Skin Settings split into seven pages so nothing scrolls.
- Review fixes: the build refuses to package without its exclusion list, an
  unreadable lists file is set aside rather than overwritten, and the
  Continue pop-up's actions no longer run on the service's main loop.

## 0.12.1 (22/09/2026)

- The Home Screen settings page split into sections with scrollbars.

## 0.12.0 (22/09/2026)

- A sleep timer in the power menu with a countdown on Home and on the OSD.
- The Home corner bar can sit in any corner or edge centre.
- A Stats page and a Watching block on Home built on JellyStat's figures,
  while that add-on is installed.
- Age filter in the library filter menu, stacking with the genre filter.
- Continue Watching pop-up behind an edge tab.

