# notion-tui

Terminal UI for Notion, built on the [`ntn`](https://developers.notion.com) CLI.
Layout: page list on the left, Markdown preview on the right. The preview's top line
shows the page's path, e.g. `Notes / Quick Notes`.
Databases are listed too (marked `▦`); their preview shows the rows as a table or list, through the
database's saved views, with a filter line and a sort picker (see [Databases](#databases)).
Database rows can be edited in the app (see [Edit mode](#edit-mode)). Editing a page body works on pages only; trash works on pages and databases.

![Page list with Markdown preview](docs/screenshots/main.png)

| Database preview | Search |
|---|---|
| ![Database shown as a table](docs/screenshots/database.png) | ![Search results](docs/screenshots/search.png) |

## Run

```
uv run notion-tui
```

Needs `ntn` on `PATH` and logged in (or `NOTION_API_TOKEN` set for `ntn pages`).

## Platforms

| Platform | Status                                                         |
|----------|----------------------------------------------------------------|
| Linux    | Supported and tested (GNOME on Wayland)                        |
| macOS    | Should work, untested. `o` opens the page but can't focus it   |
| Windows  | Not supported                                                  |

Focusing the browser window on `o` needs GNOME with the "Window Calls" extension
(see [How it works](#how-it-works)). Elsewhere the page opens in the background.

## Shortcut Keys

| Key            | Action                                   |
|----------------|------------------------------------------|
| `j` / `k`      | move in list (scroll in preview)         |
| `alt+j` / `alt+k` | half a page down / up, as in nvim and aerc |
| `g` / `G`      | top / bottom (bottom loads more)         |
| `ctrl+pgdn` / `ctrl+pgup` | next / previous page, from any pane |
| `enter`        | list: open page in Notion; grid: below   |
| `→`            | list: open page full screen (click too)  |
| `esc`          | back to list / clear search              |
| `tab`          | search → list → preview; grid: next cell |
| `w`            | switch list ↔ preview (skips search)     |
| `/`            | search titles and page text              |
| `ctrl+/`       | go-to-page popup (also `ctrl+.` Hebrew)  |
| `e`            | edit page in `$VISUAL` / `$EDITOR`; on a database, the Edit mode grid |
| `n`            | new page: title and place, then `$EDITOR` |
| `x`            | delete page or database: moves to trash (asks first) |
| `p`            | pin / unpin page: pinned pages stay on top, marked 📌 |
| `O`            | open page in Notion web app, focus tab   |
| `l`            | links and images in page: pick one       |
| `backspace`    | back to the page a link came from        |
| `r` / `ctrl+r` | refresh                                  |
| `[` / `]`      | database: previous / next view           |
| `f`            | database: filter line (enter / esc)      |
| `s`            | database: sort picker                    |
| `F`            | database: clear filter and sort          |
| `m`            | database: load 100 more rows             |
| `v`            | database: switch View / Edit mode        |
| `t`            | database, View mode: list / table layout |
| `,`            | options                                  |
| `ctrl+alt+w`   | narrow width: middle 70% of the window   |
| `alt+s`        | copy mode, in the `nui` window (below)   |
| `?`            | help panel                               |
| `q`            | quit                                     |

On the Hebrew keyboard layout every key outside a text box acts as the English key on the
same spot (`ח` = `j`, `ע` = `g`, `alt+ח` = `alt+j`), as in aerc and nvim.

## New page

`n` asks for a title and a place in the tree, creates the page there, then opens it in
`$EDITOR` for the body. The place list offers:

- **Inside** the highlighted page (or database: the page becomes a row),
- **Next to** it, in its parent,
- **Top level of the workspace** (always there; this is how to create at the root).

Typing in the location search swaps the list for matching pages and databases; `esc`
clears the search and brings the list back, a second `esc` cancels.

## Databases

Links in the preview are coloured and clickable. Following a link (`l`, or a click) shows a
Notion page or database right here, selected in the list (added at the top when not listed);
any other link opens in the browser, which is brought to the front. The `l` list also shows
the page's images: choosing one downloads it to `~/.cache/notion-tui/files` and opens it with
`x` (or `xdg-open`); a file not opened for 7 days is deleted when the app starts. Notion's image links expire after an hour; an expired one makes the app
fetch the page again for a fresh link.

The database keys act on the database highlighted in the list; focus stays there.

- Above the table: the view tabs (current one highlighted), then a line with the filter,
  the sort and the row count (`100+` = more rows to load with `m`).
- A view shows its rows with the view's filter (and quick filters), sorts and visible
  columns. Board, calendar, gallery, timeline and map views are shown as a table, with
  the type next to the name. Form, chart and dashboard views are skipped.
- List views show as a bullet list: the title, then the row's values. `t` switches a list or
  table view between the two layouts, in View mode only. The switch lasts until the app
  quits and is not saved; the line above the rows shows `layout: … (custom)` meanwhile.
- Views, filter and sort changes stay in this app; only [Edit mode](#edit-mode) writes to Notion.
- The current view, filter line, sort and mode are remembered per database.

### Edit mode

`v` switches a database between View (the Markdown table or list) and Edit (a grid with a cell
cursor); the top right of the preview shows which. Edit mode works on list and table views.
Other views stay in View mode, and a database last used in Edit mode comes back to it.
Highlighting such a database in the list shows the grid while `j` / `k` stay on the list:
`→`, `l`, `v` or `e` goes into the grid (`→` full screen).

| Key                 | In the grid                                         |
|---------------------|-----------------------------------------------------|
| `j` `k` `h` `l`, arrows | move between cells                              |
| `tab` / `shift+tab` | next / previous cell, on to the next / previous row |
| `g` / `G`           | first / last row                                    |
| `enter`             | open in Notion: the row's page when it has content (`≡`), else the database |
| `e`                 | small popup: edit the cell (`c`) or the row's body (`b`) |
| `ctrl+e`            | edit the cell (`space` too); text cells take several lines (below) |
| `alt+e`             | edit the row's body in `$EDITOR`                    |
| `E`                 | edit the text cell in `$EDITOR`                     |
| `z`                 | expand the cursor's row: its cells wrapped, following the cursor (kept per database) |
| `n`                 | new row at the bottom: type its title               |
| `i` / `I`           | new row right below / above the cursor's row (`_ord` below) |
| `x`                 | delete the row, to Notion's trash, without asking   |
| `u`                 | bring back the last deleted row (several in a row work) |
| `alt+↓` / `alt+↑`, `ctrl+j` / `ctrl+k` | move the row down / up (databases with an `_ord` column, below) |
| `alt+j` / `alt+k`   | half a page down / up                               |
| `d`                 | details pane under the grid: the cursor row's page body (kept per database) |
| `D`                 | open the row as a page in the preview; `backspace` comes back |
| `ctrl+o`            | Claude Code session on the cell in herdr (below)    |
| `y` / `ctrl+c`      | copy the cell's full value to the clipboard         |
| `v`                 | back to View mode, focus stays on the right side    |
| `esc`               | back to View mode and to the page list              |

Text cells keep Notion's line breaks. On one line a cell with several lines shows its first line
and ends with `⏬`; a long line is cut with `…`. With `z` the cursor's row grows to show its
cells wrapped to their columns' width, up to 10 lines (`⏬` on the last when there are more);
the other rows stay one line. `ctrl+e` on a
text (rich text) cell opens an editor in place that grows down with the text: `enter` saves,
`shift+enter` starts a new line (`ctrl+j` too, for terminals that don't report shift+enter),
`esc` cancels. Titles stay one line, as in Notion.

Rows whose page has content (more than empty lines) show `≡` in the grid's left gutter. The
check is one Notion call per row, in the background, kept in the `row_bodies` cache table until
the row is edited again. `d` opens a pane under the grid showing the cursor row's whole title
(wrapped, so long titles cut with `…` or `⏬` in the grid read in full), then its fields and
page body as `D` shows them, following the cursor. Each row's page is fetched once and cached
like page previews (until the row is edited), so `D` then opens the row at once.

`ctrl+o` asks which repo (aut, notion-tui, jira-board, Obics, or a folder you type), then opens
the prompt `task: <cell text>` (the cell's full text) in an editor box to change it (`ctrl+s`
sends, `esc` cancels), and starts Claude Code in herdr with it:

- **Obics**: a free `/c/Obics/mrXXX` clone is claimed (`jira-board --claim-clone`), pulled, and
  opened in a new herdr space.
- **Other repos**: `herdr worktree create` makes a new worktree, named from the task's first
  words, grouped under the space showing the repo's main checkout. With no such space, one is
  created first.

Claude asks whether to trust a new worktree folder; herdr's kitty window comes forward to answer
it, and the task is sent once Claude is ready.

Each change is saved to Notion at once: `…` in the row's gutter while saving, `✓` when done.
If Notion refuses, the old value comes back with a message. A row changed so it no longer
fits the filter or sort stays where it is until `r`; new rows go at the bottom (`n`) or next to
the cursor's row (`i` / `I`) until then.

A database with a number column named `_ord` keeps a hand-made order: `i` gives the new row an
`_ord` halfway between the cursor's row and the next one, `I` halfway to the previous one; at the
last / first row, or when the neighbour's `_ord` isn't on that side (the view isn't sorted by `_ord`),
it is one more / one less. `n`, and `i` below a row with no `_ord`, give the new row the highest
`_ord` in the database (asked from Notion, so rows not loaded yet count) plus 8, leaving room for
rows inserted between later; 8 when no row has an `_ord`. `I` above a row with no `_ord` leaves
it empty. `i` on the last loaded row while more rows wait asks for `m` first: the next row's
`_ord` isn't known.

A database with a select or status column named `_state` that has a `new` option starts every
new row (`n`, `i`, `I`) at `new`.

`alt+↓` / `alt+↑` (or `ctrl+j` / `ctrl+k`) reorder rows in a database with a number column named `_ord`, when the rows are
sorted by `_ord` first (ascending or descending). The row and its neighbour get `_ord` values spread
evenly between the rows around them, whole numbers when they fit (5, 13, 14, 20 → 5, 10, 15, 20), so
later inserts find room. At the first or last row shown, or next to an empty `_ord`, the two swap
values instead; when those are equal or empty, they get new values that keep them in the new order
(an equal pair: the lower one between its neighbours' values; an empty one: the last value + 1).
The cursor stays on the moved row. A failed save brings back Notion's order, and moves made after it
aren't sent. The new values look only at the rows shown: with more rows to load (`m`) or a filter
on, a row given a new value next to an equal or empty one may land elsewhere after `r`, and with a
filter on, a spread pair may pass rows the filter hides. `alt+↑` / `alt+↓` do the same in the app's
own `nui` window, where the `nui` launcher unmaps kitty's pane moves.

| Property                               | Editor                                     |
|----------------------------------------|--------------------------------------------|
| Title, text, URL, email, phone         | one-line input over the cell               |
| Number                                 | input, refuses anything but a number       |
| Date                                   | input: `2026-11-20`, `2026-11-20 → 2026-11-25` (`->` works) |
| Select, status                         | pick list; `a` adds a new option (select only) |
| Multi-select                           | pick list, `space` ticks, `enter` done, `a` adds an option |
| People                                 | pick list of the people seen in the rows   |
| Checkbox                               | `ctrl+e` or `space` flips it               |
| Formula, created, last edited, ID      | read-only                                  |

Saving a text cell replaces its formatting (bold, links) and line breaks with the plain text
typed; a cell left unchanged isn't saved.

### Filter line (`f`)

Space-separated terms, all of which must match. `-` in front negates a term.

| Term              | Meaning                                                    |
|-------------------|------------------------------------------------------------|
| `word`            | title contains word                                        |
| `prop:a,b`        | select / status / multi-select / person / checkbox is a or b |
| `prop~text`       | text contains (title, text, URL, email, phone)             |
| `prop=v`          | equals (text, number, date)                                |
| `prop<v` `prop>=v`| number or date compare (`<` `>` `<=` `>=`)                 |
| `-prop:a`         | not a                                                      |
| `prop:empty`      | property has no value (`-prop:empty`: has a value)         |

- Property names ignore case and may be cut to any unambiguous part: `pri:1`, or
  `created>=2026` for "Date Created" (start, then start of a word, then anywhere in it).
- Dates are `YYYY`, `YYYY-MM` or `YYYY-MM-DD`; `due=2024-03` is the whole month,
  `due<=2024` is up to the end of 2024. Back-to-back dates join (`due:2024-01,2024-02`);
  separate ones (`due:2024,2026`) must be the only term on a view with no filter, since
  Notion nests and/or only two levels deep.
- `empty` works on every property type except formula, rollup and unique ID; on a
  checkbox it means unchecked. To match the word itself, quote it: `notes:"empty"`.
- Names or values with spaces go in double quotes: `"due date">=2024 area:"side project"`.
- People are matched by name, from the people seen in the database's rows this session.
- The filter is added to the view's own filter (AND). A mistake shows a message under the
  line and nothing is sent.

### Sort picker (`s`)

Starts from the view's sorts. `a` add a level, `x` remove, `space` flip ↑/↓,
`J` / `K` move a level down / up, `c` clear, `enter` apply, `esc` cancel. The chosen
sort replaces the view's sort until `F`.

## Options

Saved in `~/.config/notion-tui/options.json` (changed with `,`).

| Option                   | Values                                   |
|--------------------------|------------------------------------------|
| Show database entries    | `yes`, `never`, `show-non-empty` (default)|

Database entries are pages that are rows of a database. `show-non-empty` lists only
entries whose page has content (a block that isn't an empty line); the status line counts
the hidden ones. A search still lists the entries it finds, by title or by a field's value.

**Narrow width** (`ctrl+alt+w`, or the checkbox under `,`) keeps the app in the middle 70% of
the window, but only while the window spans the screen: tiled to half the screen it uses the
full width. It works only in the kitty window the `nui` launcher opens. kitty sets the margins
through `narrow-window-watcher.py` in my-automations, which saves the setting in
`~/.local/state/notion-tui/narrow`, not in `options.json`.

**Copy mode** (`alt+s`) shows the screen as text in a read-only nvim on top of the app, to
select and copy by keyboard: `s` selects, `y` copies, `enter` copies and closes, `q` / `esc`
closes. Like narrow width, it works only in the `nui` kitty window: kitty runs
`Configurations/kitty-config/copy-mode` from my-automations, shared with the mail window.

## How it works

- Every Notion call goes through `ntn`: `ntn api v1/search` for lists and search (pages and
  databases), `ntn api v1/data_sources/<id>/query` for database rows,
  `ntn api v1/views?data_source_id=<id>` and `v1/views/<id>` for a database's views,
  `ntn api v1/data_sources/<id>` for its properties,
  `ntn api v1/pages` to create a titled page under its chosen parent (page, database, or the
  workspace top level),
  `ntn pages get/edit/trash` for page actions,
  `ntn api v1/databases/<id>` to trash a database (the whole database with its rows, found
  through the listed data source's parent).
- Calls run in the background; the screen never waits on Notion.
- Editing (`e`): the page body is read with `ntn pages get --json` and saved with
  `ntn pages edit` (Markdown on stdin), both while the TUI is on screen. Only the editor runs
  while the TUI is suspended, and the TUI's last frame stays up until the editor draws, so the
  shell doesn't flash. Unchanged or emptied text is not saved; text Notion refuses is kept in
  `~/.cache/notion-tui/unsaved/<page id>.md`. A page too long for Notion to return whole
  falls back to `ntn pages edit`'s own editor flow.
- Right-to-left text (Hebrew, Arabic): kitty draws the letters of each RTL word in order but
  leaves the words left to right. So after wrapping, each line of the preview, page list and
  breadcrumb has its words put in visual order (Unicode bidi algorithm), letters untouched.
  The preview right-aligns paragraphs whose first letter is RTL, as Notion does.
  Single line breaks are kept, since Notion writes one block per line.
- SQLite cache at `~/.cache/notion-tui/cache.db` (`pages`, `page_content`, `pinned`, and for databases `views`,
  `data_source_schema`, `db_state`) makes startup
  instant and previews appear before Notion answers. A cached preview is reused while the
  page's `last_edited` is unchanged. The row below the cursor is prefetched.
- A database's views and properties are cached in the `views` and `data_source_schema`
  tables and shown at once; they are fetched again the first time the database is opened in
  a session and on `r`, and the rows are reloaded if they changed. `db_state` keeps each
  database's current view, filter line and sort. Rows are always fetched fresh, 100 at a
  time; `m` asks Notion for the next 100 with the query's cursor.
- Staleness watch: once a minute the focused item is checked against Notion. A page's
  `ntn api v1/pages/<id>` edit time is compared, and its content is read again when the time
  moved or is under two minutes old (Notion's edit time has minute steps); the preview is
  redrawn, scroll kept, only when the content differs. A database's first 100 rows are queried
  again and the rows reload when any row's order, edit time or values differ. The check skips
  a minute while a dialog is open or an edit, save or fetch of the page is running.
- The rows query is the view's filter AND the filter line, and the sort picker's sort, else
  the view's. Properties are referred to by ID, so renamed properties keep working.
- Search: Notion's search API matches titles only, so text inside pages is searched in the
  `page_content` cache. A background indexer lists every page at startup and every 10 minutes
  (a round still running is left to finish), forgets pages the listing no longer returns (not
  pinned ones), and fetches one at a time the content of pages not cached since their last edit
  (or cached within that edit's minute: Notion rounds edit times to the minute, so a second edit
  in the same minute would otherwise go unnoticed),
  waiting and trying again when Notion answers "429 rate limited"; pages come before database rows,
  and a page whose fetch fails waits for its next edit. The status line shows
  `indexing n/total` meanwhile. Each key shows the cached title matches; once typing pauses, pages
  that match only inside follow them, each with a dimmed line of text around the match, and then
  Notion's title matches (later batches too) stay above the content matches.
- Pinned pages (`p`) are kept in the `pinned` table, in pin order, and drawn first in the
  recent list (a search shows the pinned pages it finds first). Startup begins on the topmost
  row, and stays there when Notion's fresh list comes in. A trashed or vanished page loses its pin.
- Whether an entry has content is checked once per edit with
  `ntn api v1/blocks/<id>/children` (2 at a time, to stay under Notion's rate limit) and kept
  in `pages.has_body`. A new `last_edited` clears it, so the next list load checks again.
- The path comes from each page's parent. Parents are cached in the `nodes` table; missing ones
  are fetched once with `ntn api v1/pages|databases|data_sources|blocks/<id>`.
- `o` raises the browser window through the GNOME Shell "Window Calls" extension
  (D-Bus `org.gnome.Shell.Extensions.Windows`), since GNOME on Wayland blocks focus
  requests from background apps. Without the extension the page opens unfocused.
