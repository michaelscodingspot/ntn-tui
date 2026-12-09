"""Database View and Edit modes end to end: the real app, driven by keys, on a fake Notion."""

import asyncio
import contextlib
import copy
import dataclasses

import pytest
from textual.widgets import Input, Markdown, TextArea

from notion_tui import claude, editor, ntn
from notion_tui.app import NotionTUI, PageList, PreviewScroll
from notion_tui.cache import Cache
from notion_tui.grid import RowGrid
from notion_tui.links import Link
from notion_tui.modals import CellPickScreen, CellTextScreen, EditChoiceScreen, LinkPickScreen, OrderScreen, PromptEditScreen, RepoPickScreen
from notion_tui.ntn import NtnError, Page, View
from notion_tui.options import Options

DB = Page("ds", "Books", "2026-11-01T00:00:00.000Z", "", "workspace", "", "data_source")
SCHEMA = [
    {"id": "title", "name": "Name", "type": "title", "options": []},
    {"id": "s", "name": "Status", "type": "select", "options": ["To read", "Done"]},
    {"id": "t", "name": "Tags", "type": "multi_select", "options": ["Tech", "Fiction"]},
    {"id": "r", "name": "Rating", "type": "number", "options": []},
    {"id": "o", "name": "Owned", "type": "checkbox", "options": []},
    {"id": "f", "name": "Score", "type": "formula", "options": []},
]
VIEWS = [View("v1", "Shelf", "list", None, None, None), View("v2", "Genres", "board", None, None, None)]


def row(id, name):
    return {"object": "page", "id": id, "url": "", "parent": {"type": "data_source_id", "data_source_id": "ds"}, "properties": {
        "Name": {"type": "title", "title": [{"plain_text": name}]},
        "Status": {"type": "select", "select": None},
        "Tags": {"type": "multi_select", "multi_select": []},
        "Rating": {"type": "number", "number": None},
        "Owned": {"type": "checkbox", "checkbox": False},
        "Score": {"type": "formula", "formula": {"type": "number", "number": 1}},
    }}


class FakeNotion:
    def __init__(self, monkeypatch):
        self.rows = [row("a", "Alpha"), row("b", "Beta")]
        self.schema = SCHEMA
        self.trashed = {}
        self.calls = []
        self.queries = 0
        self.sorts_asked = []  # the sorts of every row query
        self.cursor = None  # set: the first batch of rows says there are more
        self.gate = None  # set: row queries wait for this event
        self.write_gate = None  # set: row updates wait for this event
        self.fail = False
        self.fail_queries = False  # set: row queries are refused
        self.schema = SCHEMA
        self.create_gate = None  # set: row creation waits for this event
        self.bodies = {"b": "## Steps\n- call HR"}  # row → its page body; rows not here have none
        self.body_reads = []  # rows whose page was fetched
        for name in ("search", "get_schema", "list_view_ids", "query_rows", "update_row", "create_row", "highest_number",
                     "trash", "restore", "has_body", "get_markdown"):
            monkeypatch.setattr(ntn, name, getattr(self, name))

    async def search(self, query="", cursor=None, page_size=50):
        return [DB], None

    async def has_body(self, page_id, look_at=25):
        return bool(self.bodies.get(page_id))

    async def get_markdown(self, page_id):
        self.body_reads.append(page_id)
        return f"---\nStatus: Done\n---\n{self.bodies.get(page_id, '')}"

    async def get_schema(self, data_source_id):
        return copy.deepcopy(self.schema)

    async def list_view_ids(self, data_source_id):
        raise NtnError("views come from the cache here")

    async def query_rows(self, data_source_id, filter=None, sorts=None, start_cursor=None, page_size=100):
        self.queries += 1
        self.sorts_asked.append(sorts)
        if self.fail_queries:
            raise NtnError("bad filter")
        if self.gate:
            await self.gate.wait()
        return copy.deepcopy(self.rows), None if start_cursor else self.cursor

    def _check(self):
        if self.fail:
            raise NtnError("Notion said no")

    async def update_row(self, row_id, properties):
        self.calls.append((row_id, properties))
        if self.write_gate:
            await self.write_gate.wait()
        self._check()
        target = next(r for r in self.rows if r["id"] == row_id)
        for name, value in properties.items():
            (kind, new), = value.items()
            if kind in ("title", "rich_text"):
                new = [{"plain_text": part["text"]["content"]} for part in new]
            target["properties"][name][kind] = new
        return copy.deepcopy(target)

    async def create_row(self, data_source_id, title, properties=None):
        if self.create_gate:
            await self.create_gate.wait()
        self._check()
        new = row(f"new{len(self.rows)}", title)
        for name, value in (properties or {}).items():
            new["properties"][name] = {"type": "number", **value}
        self.rows.append(new)
        return copy.deepcopy(new)

    async def highest_number(self, data_source_id, name):
        self._check()
        values = [r["properties"][name]["number"] for r in self.rows if name in r["properties"]]
        return max((v for v in values if v is not None), default=None)

    async def trash(self, page_id):
        self._check()
        index = next(i for i, r in enumerate(self.rows) if r["id"] == page_id)
        self.trashed[page_id] = (index, self.rows.pop(index))

    async def restore(self, page_id):
        self._check()
        index, restored = self.trashed.pop(page_id)
        self.rows.insert(index, restored)


@pytest.fixture
def notion(monkeypatch):
    return FakeNotion(monkeypatch)


def drive(tmp_path, script, edit=True, schema=SCHEMA, views=VIEWS):
    async def run():
        cache = Cache(tmp_path / "c.db")
        cache.put_schema("ds", schema)
        cache.put_views("ds", views)
        cache.upsert_pages([DB])
        cache.put_db_edit_mode("ds", edit)
        app = NotionTUI(cache, Options())
        async with app.run_test(size=(120, 40)) as pilot:
            await settle(app, pilot)
            await script(app, pilot, app.query_one(RowGrid))

    asyncio.run(run())


async def settle(app, pilot):
    await pilot.pause(0.2)
    await app.workers.wait_for_complete()
    await pilot.pause()


async def go(app, pilot, *keys):
    await pilot.press(*keys)
    await settle(app, pilot)


def cell(grid, row_id, name):
    return str(grid.get_cell(row_id, name))


def test_tab_moves_between_cells_and_stays_in_the_grid(tmp_path, notion):
    async def script(app, pilot, grid):
        await go(app, pilot, "l", "tab", "tab")
        assert grid.has_focus and grid.current_row_id == "a" and grid.cursor_column == 2
        await go(app, pilot, "G", "shift+tab")
        assert grid.current_row_id == "b" and grid.cursor_column == 1
        await go(app, pilot, "h", "shift+tab")
        assert grid.current_row_id == "a" and grid.cursor_column == len(grid.names) - 1
        await go(app, pilot, "tab")
        assert grid.has_focus and grid.current_row_id == "b" and grid.cursor_column == 0

    drive(tmp_path, script)


def test_last_mode_opens_without_taking_focus_from_the_list(tmp_path, notion):
    async def script(app, pilot, grid):
        assert grid.display and not app.query_one(PreviewScroll).display
        assert app.query_one(PageList).has_focus
        assert grid.row_count == 2 and grid.names == ["Name", "Status", "Tags", "Rating", "Owned", "Score"]
        assert str(app.query_one("#dbmode").render()) == "EDIT"

    drive(tmp_path, script)


@pytest.mark.parametrize("key", ["right", "l", "v", "e"])
def test_keys_from_the_list_go_into_a_showing_grid(tmp_path, notion, key):
    async def script(app, pilot, grid):
        assert app.query_one(PageList).has_focus
        await go(app, pilot, key)
        assert grid.has_focus and grid.display and app.cache.db_edit_mode("ds")
        await go(app, pilot, "down")
        assert grid.current_row_id == "b"
        await go(app, pilot, "right", "l")
        assert grid.cursor_column == 2
        await go(app, pilot, "k", "left", "h")
        assert grid.current_row_id == "a" and grid.cursor_column == 0

    drive(tmp_path, script)


@pytest.mark.parametrize("edit", [False, True])
def test_w_switches_between_list_and_preview(tmp_path, notion, edit):
    async def script(app, pilot, grid):
        target = grid if edit else app.query_one(PreviewScroll)
        assert app.query_one(PageList).has_focus
        await go(app, pilot, "w")
        assert target.has_focus
        await go(app, pilot, "w")
        assert app.query_one(PageList).has_focus
        await go(app, pilot, "/")
        assert app.query_one("#search", Input).has_focus
        await go(app, pilot, "w")  # typed into the search box, not a pane switch
        assert app.query_one("#search", Input).value == "w"

    drive(tmp_path, script, edit=edit)


def test_l_still_opens_links_without_a_grid(tmp_path, notion):
    async def script(app, pilot, grid):
        app.links = [Link("https://example.com", "Example")]
        app.refresh_bindings()
        await go(app, pilot, "l")
        assert isinstance(app.screen, LinkPickScreen)

    drive(tmp_path, script, edit=False)


def test_v_switches_modes_and_remembers(tmp_path, notion):
    async def script(app, pilot, grid):
        assert not grid.display
        await go(app, pilot, "v")
        assert grid.display and grid.has_focus and app.cache.db_edit_mode("ds")
        await go(app, pilot, "v")
        assert not grid.display and not app.cache.db_edit_mode("ds")
        assert app.query_one(PreviewScroll).has_focus

    drive(tmp_path, script, edit=False)


def test_e_goes_into_edit_mode_and_the_grid(tmp_path, notion):
    async def script(app, pilot, grid):
        assert not grid.display and app.query_one(PageList).has_focus
        await go(app, pilot, "e")
        assert grid.display and grid.has_focus and app.cache.db_edit_mode("ds")
        await go(app, pilot, "escape", "e")  # esc left Edit mode; e goes back in
        assert grid.display and grid.has_focus and app.cache.db_edit_mode("ds")

    drive(tmp_path, script, edit=False)


def test_esc_leaves_edit_mode(tmp_path, notion):
    async def script(app, pilot, grid):
        await go(app, pilot, "right")
        assert grid.has_focus and app.screen.has_class("full")
        await go(app, pilot, "escape")
        assert not grid.display and app.query_one(PreviewScroll).has_focus

    drive(tmp_path, script)


def test_v_keeps_the_focus_on_the_right_side(tmp_path, notion):
    async def script(app, pilot, grid):
        await go(app, pilot, "v")
        assert grid.display and grid.has_focus
        for _ in range(2):
            await go(app, pilot, "v")
            assert not grid.display and app.query_one(PreviewScroll).has_focus
            await go(app, pilot, "v")
            assert grid.display and grid.has_focus

    drive(tmp_path, script)


def test_esc_goes_back_to_the_list_in_split_layout(tmp_path, notion):
    async def script(app, pilot, grid):
        await go(app, pilot, "v")
        await go(app, pilot, "escape")
        assert not grid.display and app.query_one(PageList).has_focus

    drive(tmp_path, script)


def test_a_view_notion_refuses_heals_from_fresh_views(tmp_path, notion, monkeypatch):
    bad = {"property": "s"}
    good = View("v1", "Shelf", "list", None, None, None)
    asked = []

    async def query_rows(data_source_id, filter=None, sorts=None, start_cursor=None, page_size=100):
        asked.append(filter)
        if filter == bad:
            raise NtnError("body failed validation")
        return copy.deepcopy(notion.rows), None

    async def list_view_ids(data_source_id):
        return ["v1"]

    async def get_view(view_id):
        return good

    monkeypatch.setattr(ntn, "query_rows", query_rows)
    monkeypatch.setattr(ntn, "list_view_ids", list_view_ids)
    monkeypatch.setattr(ntn, "get_view", get_view)

    async def run():
        cache = Cache(tmp_path / "c.db")
        cache.put_schema("ds", SCHEMA)
        cache.put_views("ds", [View("v1", "Shelf", "list", bad, None, None)])
        cache.upsert_pages([DB])
        app = NotionTUI(cache, Options())
        async with app.run_test(size=(120, 40)) as pilot:
            await settle(app, pilot)
            await settle(app, pilot)
            assert asked[0] == bad and asked[-1] is None
            assert app.db_rows and len(app.db_rows.rows) == 2

    asyncio.run(run())


def test_board_view_stays_in_view_mode(tmp_path, notion):
    async def script(app, pilot, grid):
        await go(app, pilot, "right", "right_square_bracket")
        assert not grid.display and app.query_one(PreviewScroll).has_focus
        await go(app, pilot, "v")
        assert not grid.display and app.cache.db_edit_mode("ds")
        await go(app, pilot, "e")
        assert not grid.display and app.query_one(PreviewScroll).has_focus
        await go(app, pilot, "left_square_bracket")
        assert grid.display and grid.has_focus

    drive(tmp_path, script)


def test_edit_a_text_cell(tmp_path, notion):
    async def script(app, pilot, grid):
        await go(app, pilot, "right", "j")
        assert grid.current_row_id == "b"
        await go(app, pilot, "ctrl+e")
        assert isinstance(app.screen, CellTextScreen)
        assert app.screen.query_one(Input).value == "Beta"
        await go(app, pilot, "2", "enter")
        assert cell(grid, "b", "Name") == "Beta2"
        assert notion.calls == [("b", {"Name": {"title": [{"text": {"content": "Beta2"}}]}})]
        assert "Beta2" in app.cache.content("ds")[0]  # View mode's table has it too

    drive(tmp_path, script)


@pytest.mark.parametrize("key", ["y", "ctrl+c"])
def test_copy_a_cell(tmp_path, notion, key):
    async def script(app, pilot, grid):
        copied = []
        app.copy_to_clipboard = copied.append
        await go(app, pilot, "right", "j", key)
        assert copied == ["Beta"]
        assert app.is_running  # ctrl+c copies here, it doesn't ask to quit
        await go(app, pilot, "l", key)  # Status is empty: nothing copied
        assert copied == ["Beta"]

    drive(tmp_path, script)


def test_copy_gives_the_full_text_not_the_cut_cell(tmp_path, notion):
    long = "שלום עולם " * 30 + "the end"
    notion.rows[0] = row("a", long)  # longer than the grid is wide, right-to-left words

    async def script(app, pilot, grid):
        copied = []
        app.copy_to_clipboard = copied.append
        await go(app, pilot, "right", "y")
        assert "…" in cell(grid, "a", "Name")  # the cell is cut short
        assert copied == [long.strip()]

    drive(tmp_path, script)


def test_copy_waits_for_a_save(tmp_path, notion):
    async def script(app, pilot, grid):
        copied = []
        app.copy_to_clipboard = copied.append
        notion.write_gate = asyncio.Event()
        await go(app, pilot, "right", "ctrl+e", "2")
        await pilot.press("enter")
        await pilot.pause()
        await pilot.press("y")  # the row shows … : the old value isn't copied
        await pilot.pause()
        assert copied == []
        notion.write_gate.set()
        await settle(app, pilot)
        await go(app, pilot, "y")
        assert copied == ["Alpha2"]

    drive(tmp_path, script)


def test_unchanged_text_is_not_saved(tmp_path, notion):
    async def script(app, pilot, grid):
        await go(app, pilot, "right", "ctrl+e", "enter")
        assert notion.calls == []

    drive(tmp_path, script)


def test_bad_number_keeps_the_editor_open(tmp_path, notion):
    async def script(app, pilot, grid):
        await go(app, pilot, "right", "l", "l", "l", "ctrl+e", "x", "enter")
        assert isinstance(app.screen, CellTextScreen) and notion.calls == []
        await go(app, pilot, "backspace", "4", "enter")
        assert cell(grid, "a", "Rating") == "4"
        assert notion.calls == [("a", {"Rating": {"number": 4}})]

    drive(tmp_path, script)


def test_pick_a_select_option(tmp_path, notion):
    async def script(app, pilot, grid):
        await go(app, pilot, "right", "l", "space")
        assert isinstance(app.screen, CellPickScreen)
        await go(app, pilot, "j", "enter")
        assert cell(grid, "a", "Status") == "Done"
        assert notion.calls == [("a", {"Status": {"select": {"name": "Done"}}})]

    drive(tmp_path, script)


def test_add_a_new_select_option(tmp_path, notion):
    async def script(app, pilot, grid):
        await go(app, pilot, "right", "l", "ctrl+e", "a", "N", "e", "w", "enter")
        assert cell(grid, "a", "Status") == "New"
        assert "New" in app.cache.schema("ds")[1]["options"]

    drive(tmp_path, script)


def test_tick_multi_select_options(tmp_path, notion):
    async def script(app, pilot, grid):
        await go(app, pilot, "right", "l", "l", "ctrl+e", "space", "j", "space", "enter")
        assert cell(grid, "a", "Tags") == "Tech, Fiction"
        assert notion.calls == [("a", {"Tags": {"multi_select": [{"name": "Tech"}, {"name": "Fiction"}]}})]

    drive(tmp_path, script)


def test_checkbox_flips_at_once(tmp_path, notion):
    async def script(app, pilot, grid):
        await go(app, pilot, "right", "l", "l", "l", "l", "space")
        assert cell(grid, "a", "Owned") == "✓"
        assert notion.calls == [("a", {"Owned": {"checkbox": True}})]

    drive(tmp_path, script)


def test_read_only_cell_opens_nothing(tmp_path, notion):
    async def script(app, pilot, grid):
        await go(app, pilot, "right", "l", "l", "l", "l", "l", "ctrl+e")
        assert not isinstance(app.screen, (CellTextScreen, CellPickScreen)) and notion.calls == []

    drive(tmp_path, script)


def test_failed_save_puts_the_old_value_back(tmp_path, notion):
    async def script(app, pilot, grid):
        notion.fail = True
        await go(app, pilot, "right", "ctrl+e", "2", "enter")
        assert cell(grid, "a", "Name") == "Alpha"

    drive(tmp_path, script)


def test_new_row(tmp_path, notion):
    async def script(app, pilot, grid):
        await go(app, pilot, "right", "n")
        assert isinstance(app.screen, CellTextScreen)
        await go(app, pilot, "G", "a", "m", "m", "a", "enter")
        assert grid.row_count == 3 and notion.rows[-1]["properties"]["Name"]["title"][0]["plain_text"] == "Gamma"
        assert grid.current_row_id == notion.rows[-1]["id"]

    drive(tmp_path, script)


def test_insert_row_below_and_above(tmp_path, notion):
    async def script(app, pilot, grid):
        await go(app, pilot, "right", "i")  # below Alpha, the first row
        assert isinstance(app.screen, CellTextScreen) and grid.get_row_index("new-row") == 1
        await go(app, pilot, "Z", "enter")
        assert list(grid.texts) == ["a", "new2", "b"] and grid.current_row_id == "new2"
        await go(app, pilot, "G", "I", "Y", "enter")  # above Beta, the last row
        assert list(grid.texts) == ["a", "new2", "new3", "b"] and grid.current_row_id == "new3"
        assert "_ord" not in notion.rows[-1]["properties"]  # no _ord column: nothing more is set

    drive(tmp_path, script)


def test_insert_row_cancelled(tmp_path, notion):
    async def script(app, pilot, grid):
        await go(app, pilot, "right", "I", "escape")
        assert list(grid.texts) == ["a", "b"] and len(notion.rows) == 2

    drive(tmp_path, script)


ORD_SCHEMA = [*SCHEMA, {"id": "ord", "name": "_ord", "type": "number", "options": []}]


def with_ord(notion, *values):
    notion.schema = ORD_SCHEMA
    for r, value in zip(notion.rows, values):
        r["properties"]["_ord"] = {"type": "number", "number": value}


def test_insert_row_sets_ord_between_neighbours(tmp_path, notion):
    with_ord(notion, 1, 2)

    def ord_of(row_id):
        return next(r for r in notion.rows if r["id"] == row_id)["properties"]["_ord"]["number"]

    async def script(app, pilot, grid):
        await go(app, pilot, "right", "i", "Z", "enter")  # between Alpha (1) and Beta (2)
        assert ord_of("new2") == 1.5
        await go(app, pilot, "g", "I", "Y", "enter")  # above the first row
        assert ord_of("new3") == 0
        await go(app, pilot, "G", "i", "X", "enter")  # below the last row
        assert ord_of("new4") == 3
        assert list(grid.texts) == ["new3", "a", "new2", "b", "new4"]

    drive(tmp_path, script, schema=ORD_SCHEMA)


def test_new_row_goes_past_the_highest_ord(tmp_path, notion):
    with_ord(notion, 1, 2)

    async def script(app, pilot, grid):
        await go(app, pilot, "right", "n", "Z", "enter")
        assert notion.rows[-1]["properties"]["_ord"]["number"] == 10
        assert list(grid.texts) == ["a", "b", "new2"]

    drive(tmp_path, script, schema=ORD_SCHEMA)


def test_new_row_when_notion_wont_say_the_highest_ord(tmp_path, notion):
    with_ord(notion, 1, 2)

    async def script(app, pilot, grid):
        notion.fail = True
        await go(app, pilot, "right", "n", "Z", "enter")
        assert list(grid.texts) == ["a", "b"] and len(notion.rows) == 2

    drive(tmp_path, script, schema=ORD_SCHEMA)


def test_new_row_when_no_row_has_an_ord(tmp_path, notion):
    with_ord(notion, None, None)

    async def script(app, pilot, grid):
        await go(app, pilot, "right", "n", "Z", "enter")
        assert notion.rows[-1]["properties"]["_ord"]["number"] == 8

    drive(tmp_path, script, schema=ORD_SCHEMA)


def test_insert_below_a_row_without_ord_goes_past_the_highest(tmp_path, notion):
    with_ord(notion, None, 5)
    notion.cursor = "more"  # the highest comes from Notion, not the loaded rows: no need for m

    async def script(app, pilot, grid):
        await go(app, pilot, "right", "i", "Z", "enter")  # below Alpha, which has no _ord
        assert notion.rows[-1]["properties"]["_ord"]["number"] == 13
        assert list(grid.texts) == ["a", "new2", "b"]
        await go(app, pilot, "k", "I", "Y", "enter")  # above it: no _ord is set
        assert "_ord" not in notion.rows[-1]["properties"]

    drive(tmp_path, script, schema=ORD_SCHEMA)


def test_insert_below_the_last_loaded_row_asks_for_more_rows(tmp_path, notion):
    with_ord(notion, 1, 2)
    notion.cursor = "more"  # the next row's _ord isn't known

    async def script(app, pilot, grid):
        await go(app, pilot, "right", "G", "i")
        assert not isinstance(app.screen, CellTextScreen) and list(grid.texts) == ["a", "b"]
        await go(app, pilot, "I", "Y", "enter")  # above it, both neighbours are loaded
        assert list(grid.texts) == ["a", "new2", "b"]

    drive(tmp_path, script, schema=ORD_SCHEMA)


def test_inserted_row_goes_last_when_its_neighbour_was_deleted(tmp_path, notion):
    async def script(app, pilot, grid):
        notion.create_gate = asyncio.Event()
        await pilot.press("right", "i", "Z", "enter")  # below Alpha; Notion holds the create
        await pilot.pause(0.1)
        await pilot.press("k", "x")  # Alpha goes before the new row is back
        await pilot.pause(0.1)
        notion.create_gate.set()
        await settle(app, pilot)
        assert list(grid.texts) == ["b", "new2"]

    drive(tmp_path, script)


def test_r_requeries_the_rows_in_sort_order(tmp_path, notion):
    async def script(app, pilot, grid):
        await go(app, pilot, "e", "n", *"Gamma", "enter")
        assert list(grid.texts) == ["a", "b", "new2"]  # a new row shows last until Notion sorts it
        notion.rows.insert(0, notion.rows.pop())  # its sort value puts it first
        queries = notion.queries
        await go(app, pilot, "r")
        assert notion.queries > queries
        assert list(grid.texts) == ["new2", "a", "b"]

    drive(tmp_path, script)


def test_r_keeps_the_old_preview_until_the_fresh_rows_come(tmp_path, notion):
    async def script(app, pilot, grid):
        assert preview(app).startswith("- **Alpha**")
        notion.gate = asyncio.Event()
        notion.rows.reverse()
        await pilot.press("r")
        await pilot.pause(0.1)
        assert preview(app).startswith("- **Alpha**") and "loading…" in info(app)
        notion.gate.set()
        await settle(app, pilot)
        assert preview(app).startswith("- **Beta**")

    drive(tmp_path, script, edit=False)


def test_new_row_cancelled(tmp_path, notion):
    async def script(app, pilot, grid):
        await go(app, pilot, "right", "n", "escape")
        assert grid.row_count == 2 and len(notion.rows) == 2
        assert grid.has_focus

    drive(tmp_path, script)


def test_failed_new_row_goes_away(tmp_path, notion):
    async def script(app, pilot, grid):
        notion.fail = True
        await go(app, pilot, "right", "n", "Z", "enter")
        assert grid.row_count == 2

    drive(tmp_path, script)


def test_delete_and_undo(tmp_path, notion):
    async def script(app, pilot, grid):
        await go(app, pilot, "right", "x")
        assert grid.row_count == 1 and [r["id"] for r in notion.rows] == ["b"]
        await go(app, pilot, "u")
        assert grid.row_count == 2 and [r["id"] for r in notion.rows] == ["a", "b"]
        assert grid.current_row_id == "a"
        await go(app, pilot, "u")  # nothing left to bring back
        assert grid.row_count == 2

    drive(tmp_path, script)


def test_failed_delete_puts_the_row_back(tmp_path, notion):
    async def script(app, pilot, grid):
        notion.fail = True
        await go(app, pilot, "right", "x")
        assert grid.row_count == 2 and grid.current_row_id == "a"
        await go(app, pilot, "u")
        assert grid.row_count == 2  # nothing to undo: it never left

    drive(tmp_path, script)


def test_delete_every_row_then_add(tmp_path, notion):
    async def script(app, pilot, grid):
        await go(app, pilot, "right", "x", "x")
        assert grid.row_count == 0
        await go(app, pilot, "n", "Z", "enter")
        assert grid.row_count == 1

    drive(tmp_path, script)


def drive_ordered(tmp_path, notion, script, values, direction="ascending"):
    """Rows a, b, c, … with these `_ord` values, as Notion lists them sorted by `_ord` (None: sorted by nothing)."""
    notion.schema = ORD_SCHEMA
    notion.rows = [row("abcdefgh"[i], f"Row {i}") for i in range(len(values))]
    for r, value in zip(notion.rows, values):
        r["properties"]["_ord"] = {"type": "number", "number": value}
    sorts = [{"property": "ord", "direction": direction}] if direction else None
    drive(tmp_path, script, schema=ORD_SCHEMA, views=[View("v1", "Shelf", "list", None, sorts, None)])


def order_of(app):
    return [(r["id"], r["properties"]["_ord"]["number"]) for r in app.db_rows.rows]


@pytest.mark.parametrize("down, up", [("ctrl+j", "ctrl+k"), ("alt+down", "alt+up")])
def test_move_keys_move_a_row_and_the_cursor_stays_on_it(tmp_path, notion, down, up):
    async def script(app, pilot, grid):
        await go(app, pilot, "right", down)
        assert list(grid.texts) == ["b", "a", "c"] and grid.current_row_id == "a"
        assert order_of(app) == [("b", 1), ("a", 2), ("c", 3)]
        assert sorted(notion.calls) == [("a", {"_ord": {"number": 2}}), ("b", {"_ord": {"number": 1}})]
        await go(app, pilot, down, up)
        assert list(grid.texts) == ["b", "a", "c"] and grid.current_row_id == "a"
        assert app.cache.content("ds")[0].index("Row 1") < app.cache.content("ds")[0].index("Row 0")

    drive_ordered(tmp_path, notion, script, [1, 2, 3])


def test_alt_j_is_half_a_page_and_moves_no_row(tmp_path, notion):
    async def script(app, pilot, grid):
        await go(app, pilot, "right", "alt+j")
        assert list(grid.texts) == ["a", "b", "c"] and notion.calls == []
        assert grid.cursor_row == 2  # the last row: three rows are less than half a page
        await go(app, pilot, "alt+k")
        assert grid.cursor_row == 0

    drive_ordered(tmp_path, notion, script, [1, 2, 3])


def test_hebrew_layout_keys_act_as_the_english_keys_on_the_same_spot(tmp_path, notion):
    async def script(app, pilot, grid):
        await go(app, pilot, "right", "ח")  # j
        assert grid.cursor_row == 1
        await go(app, pilot, "ל")  # k
        assert grid.cursor_row == 0

    drive_ordered(tmp_path, notion, script, [1, 2, 3])


def test_moving_up_from_the_top_row_does_nothing(tmp_path, notion):
    async def script(app, pilot, grid):
        await go(app, pilot, "right", "alt+up")
        assert list(grid.texts) == ["a", "b"] and notion.calls == []

    drive_ordered(tmp_path, notion, script, [1, 2])


def test_moving_a_row_spreads_the_pair_between_the_rows_around_it(tmp_path, notion):
    async def script(app, pilot, grid):
        await go(app, pilot, "right", "j", "alt+down")
        assert list(grid.texts) == ["a", "c", "b", "d"] and grid.current_row_id == "b"
        assert order_of(app) == [("a", 5), ("c", 10), ("b", 15), ("d", 20)]
        assert sorted(notion.calls) == [("b", {"_ord": {"number": 15}}), ("c", {"_ord": {"number": 10}})]
        assert cell(grid, "b", "_ord") == "15" and cell(grid, "c", "_ord") == "10"

    drive_ordered(tmp_path, notion, script, [5, 13, 14, 20])


def test_moving_past_an_empty_order_numbers_both_rows(tmp_path, notion):
    async def script(app, pilot, grid):
        await go(app, pilot, "right", "alt+down")
        assert order_of(app) == [("b", 1), ("a", 2)] and grid.current_row_id == "a"

    drive_ordered(tmp_path, notion, script, [1, None])


def test_moving_in_a_descending_order(tmp_path, notion):
    async def script(app, pilot, grid):
        await go(app, pilot, "right", "alt+down")
        assert order_of(app) == [("b", 5), ("a", 4)] and grid.current_row_id == "a"

    drive_ordered(tmp_path, notion, script, [5, 5], direction="descending")


def test_rows_not_sorted_by_order_stay_put(tmp_path, notion):
    async def script(app, pilot, grid):
        await go(app, pilot, "right", "alt+down")
        assert list(grid.texts) == ["a", "b"] and notion.calls == []

    drive_ordered(tmp_path, notion, script, [1, 2], direction=None)


def test_a_cell_save_landing_after_a_move_keeps_the_new_order(tmp_path, notion):
    async def script(app, pilot, grid):
        notion.write_gate = asyncio.Event()
        await pilot.press("right", "ctrl+e", "2", "enter", "alt+down")  # the title save is still on its way
        await pilot.pause()
        notion.write_gate.set()
        await settle(app, pilot)
        assert order_of(app) == [("b", 1), ("a", 2)] and cell(grid, "a", "_ord") == "2"

    drive_ordered(tmp_path, notion, script, [1, 2])


def test_failed_move_brings_back_notions_order_and_drops_the_moves_after_it(tmp_path, notion):
    async def script(app, pilot, grid):
        notion.fail = True
        notion.write_gate = asyncio.Event()
        await pilot.press("right", "alt+down", "alt+down")
        await pilot.pause()
        notion.write_gate.set()
        await settle(app, pilot)
        await settle(app, pilot)
        assert list(grid.texts) == ["a", "b", "c"] and str(grid.rows["a"].label) == " "
        assert len(notion.calls) == 2  # only the first move was sent

    drive_ordered(tmp_path, notion, script, [1, 2, 3])


def test_filter_from_the_grid_returns_to_the_grid(tmp_path, notion):
    async def script(app, pilot, grid):
        await go(app, pilot, "v", "f")  # split view, where closing the line would otherwise focus the list
        await go(app, pilot, "escape")
        assert grid.has_focus

    drive(tmp_path, script, edit=False)


def preview(app):
    return app.query_one("#preview", Markdown).source


def info(app):
    return str(app.query_one("#dbinfo").render())


def test_t_switches_the_layout_without_asking_notion_or_saving(tmp_path, notion):
    async def script(app, pilot, grid):
        assert preview(app).startswith("- **Alpha**")  # a list view opens as a list
        assert "layout" not in info(app)
        queries = notion.queries
        await go(app, pilot, "t")
        assert preview(app).startswith("| Name |")
        assert "layout: table (custom)" in info(app)
        assert notion.queries == queries
        assert app.cache.db_state("ds") == (None, "", None)
        assert app.cache.content("ds")[0].startswith("- **Alpha**")
        await go(app, pilot, "F")  # a reload draws the picked layout, and doesn't cache it either
        assert preview(app).startswith("| Name |")
        assert app.cache.content("ds")[0].startswith("- **Alpha**")
        await go(app, pilot, "t")
        assert preview(app).startswith("- **Alpha**")
        assert "layout" not in info(app)

    drive(tmp_path, script, edit=False)


def test_a_picked_layout_stays_with_its_view_until_the_app_quits(tmp_path, notion):
    async def script(app, pilot, grid):
        await go(app, pilot, "t")
        await go(app, pilot, "right_square_bracket")
        await go(app, pilot, "left_square_bracket")
        assert preview(app).startswith("| Name |")
        await go(app, pilot, "r")
        assert preview(app).startswith("| Name |")

    drive(tmp_path, script, edit=False)


def test_t_does_nothing_in_edit_mode(tmp_path, notion):
    async def script(app, pilot, grid):
        assert grid.display
        before = preview(app)
        await go(app, pilot, "v", "t")
        assert grid.has_focus and preview(app) == before
        assert not app._layouts

    drive(tmp_path, script)


def test_t_does_nothing_on_a_board_view(tmp_path, notion):
    async def script(app, pilot, grid):
        await go(app, pilot, "right_square_bracket")
        before = preview(app)
        await go(app, pilot, "t")
        assert preview(app) == before and not app._layouts

    drive(tmp_path, script, edit=False)


def test_more_rows_stay_in_the_picked_layout(tmp_path, notion):
    notion.cursor = "next"

    async def script(app, pilot, grid):
        await go(app, pilot, "t")
        await go(app, pilot, "m")
        assert preview(app).startswith("| Name |")
        assert preview(app).count("Alpha") == 2

    drive(tmp_path, script, edit=False)


def test_t_during_a_reload_leaves_the_old_rows_alone_and_the_reload_draws_it(tmp_path, notion):
    async def script(app, pilot, grid):
        notion.gate = asyncio.Event()
        await pilot.press("F")
        await pilot.pause(0.1)
        await pilot.press("t")
        await pilot.pause(0.1)
        assert preview(app).startswith("- **Alpha**")
        assert "layout: table (custom)" in info(app) and "loading…" in info(app)
        notion.gate.set()
        await settle(app, pilot)
        assert preview(app).startswith("| Name |")

    drive(tmp_path, script, edit=False)


def test_ctrl_o_asks_the_repo_and_starts_claude_on_the_cell_text(tmp_path, notion, monkeypatch):
    started = []

    async def fake_start(repo, text, prompt, say):
        started.append((repo, text, prompt))
        return "opened"

    monkeypatch.setattr(claude, "start_session", fake_start)

    async def script(app, pilot, grid):
        await go(app, pilot, "right", "j", "ctrl+o")
        assert isinstance(app.screen, RepoPickScreen)
        await go(app, pilot, "j", "enter")  # notion-tui
        assert isinstance(app.screen, PromptEditScreen) and started == []
        await go(app, pilot, *" now", "ctrl+s")
        assert started == [(claude.Repo("notion-tui", "/c/notion-tui"), "Beta", "task: Beta now")]

    drive(tmp_path, script)


def test_a_long_title_fills_the_grid_width(tmp_path, notion):
    async def script(app, pilot, grid):
        await go(app, pilot, "right", "ctrl+e")
        app.screen.query_one(Input).value = "word " * 40
        await go(app, pilot, "enter")
        shown = cell(grid, "a", "Name")
        room = grid.scrollable_content_region.width
        assert shown.endswith("…") and len(shown) > 40
        assert room - 4 <= grid.virtual_size.width <= room  # wide enough to fill it, never past it
        await pilot.resize_terminal(160, 40)
        await settle(app, pilot)
        wider = cell(grid, "a", "Name")
        assert len(wider) > len(shown)  # a wider grid shows more of it
        await pilot.resize_terminal(100, 40)
        await settle(app, pilot)
        assert len(cell(grid, "a", "Name")) < len(shown)  # and a narrower one less, never past its edge
        assert grid.virtual_size.width <= grid.scrollable_content_region.width

    drive(tmp_path, script)


def test_ctrl_o_other_repo_is_typed(tmp_path, notion, monkeypatch):
    started = []

    async def fake_start(repo, text, prompt, say):
        started.append(repo)
        return "opened"

    monkeypatch.setattr(claude, "start_session", fake_start)

    async def script(app, pilot, grid):
        await go(app, pilot, "right", "ctrl+o")
        await go(app, pilot, *["j"] * len(claude.REPOS), "enter")
        await go(app, pilot, *"blog", "enter", "ctrl+s")
        assert started == [claude.Repo("blog", "/c/blog")]

    drive(tmp_path, script)


def test_ctrl_o_cancelled_starts_nothing(tmp_path, notion, monkeypatch):
    started = []
    monkeypatch.setattr(claude, "start_session", lambda *a: started.append(a))

    async def script(app, pilot, grid):
        await go(app, pilot, "right", "ctrl+o", "escape")
        assert not isinstance(app.screen, RepoPickScreen) and started == []

    drive(tmp_path, script)


def test_ctrl_o_prompt_cancelled_starts_nothing(tmp_path, notion, monkeypatch):
    started = []
    monkeypatch.setattr(claude, "start_session", lambda *a: started.append(a))

    async def script(app, pilot, grid):
        await go(app, pilot, "right", "ctrl+o", "enter", "escape")
        assert not isinstance(app.screen, PromptEditScreen) and started == []

    drive(tmp_path, script)


def test_more_rows_than_fit_still_fill_the_width_without_scrolling_sideways(tmp_path, notion):
    notion.rows = [row(f"r{i}", f"{i} " + "word " * 30) for i in range(60)] + [row("he", "שלום " * 30)]

    async def script(app, pilot, grid):
        await go(app, pilot, "right")
        room = grid.scrollable_content_region.width
        assert grid.virtual_size.height > grid.size.height  # taller than the pane
        assert room - 4 <= grid.virtual_size.width <= room
        hebrew = cell(grid, "he", "Name")
        assert hebrew.startswith("…") and "שלום" in hebrew  # cut at its logical end, shown on the left

    drive(tmp_path, script)


def test_rows_changed_elsewhere_refresh_within_a_minute(tmp_path, notion):
    async def script(app, pilot, grid):
        queries = notion.queries
        app._watch_current()
        await settle(app, pilot)
        assert notion.queries == queries + 1  # unchanged rows: one look, no reload
        notion.rows[0]["properties"]["Name"]["title"] = [{"plain_text": "Alef"}]
        app._watch_current()
        await settle(app, pilot)
        assert cell(grid, "a", "Name") == "Alef"

    drive(tmp_path, script)


def test_rows_that_failed_to_load_are_not_requeried_each_minute(tmp_path, notion):
    async def script(app, pilot, grid):
        notion.fail_queries = True
        await go(app, pilot, "r")
        queries = notion.queries
        app._watch_current()
        await settle(app, pilot)
        assert notion.queries == queries

    drive(tmp_path, script)


# ---------- multi-line text cells ----------

NOTES_SCHEMA = SCHEMA + [{"id": "n", "name": "Notes", "type": "rich_text", "options": []}]
NOTES = "Goals:\n- ship grid editing\n- multi-line cells"


def with_notes(notion, text=NOTES):
    notion.schema = NOTES_SCHEMA
    for r in notion.rows:
        r["properties"]["Notes"] = {"type": "rich_text", "rich_text": []}
    notion.rows[0]["properties"]["Notes"]["rich_text"] = [{"plain_text": text}]


async def to_notes(app, pilot, grid):
    await go(app, pilot, "right")
    grid.move_cursor(row=0, column=grid.names.index("Notes"))
    await settle(app, pilot)


def test_z_expands_only_the_cursor_row_and_is_remembered(tmp_path, notion):
    with_notes(notion)
    notion.rows[1]["properties"]["Notes"]["rich_text"] = [{"plain_text": "one\ntwo"}]

    async def script(app, pilot, grid):
        await go(app, pilot, "right")
        assert grid.rows["a"].height == grid.rows["b"].height == 1
        notes = cell(grid, "a", "Notes")
        assert notes.startswith("Goals: ") and notes.endswith("⏬") and "ship" not in notes  # first line + mark
        await go(app, pilot, "z")
        assert grid.rows["a"].height == 3 and grid.rows["b"].height == 1
        assert cell(grid, "a", "Notes").split("\n") == ["Goals:", "- ship grid editing", "- multi-line cells"]
        assert cell(grid, "b", "Notes").rstrip(" ⏬") == "one"
        assert app.cache.db_expand_row("ds")
        await go(app, pilot, "j")  # the expanded row follows the cursor
        assert grid.rows["a"].height == 1 and grid.rows["b"].height == 2
        assert cell(grid, "b", "Notes").split("\n") == ["one", "two"]
        await go(app, pilot, "z")
        assert grid.rows["b"].height == 1 and not app.cache.db_expand_row("ds")

    drive(tmp_path, script, schema=NOTES_SCHEMA)


def test_deleting_the_expanded_row_expands_the_next(tmp_path, notion):
    with_notes(notion)  # row b sets every column's width: no full redraw, the cursor watcher expands b
    notion.rows[1]["properties"]["Name"]["title"] = [{"plain_text": "Bravo"}]
    notion.rows[1]["properties"]["Notes"]["rich_text"] = [{"plain_text": "one\na much longer second line here"}]

    async def script(app, pilot, grid):
        await go(app, pilot, "right", "z")
        assert grid.rows["a"].height == 3
        await go(app, pilot, "x")
        assert not grid.has_row("a") and grid.current_row_id == "b" and grid.rows["b"].height == 2

    drive(tmp_path, script, schema=NOTES_SCHEMA)


def test_expanded_row_comes_back(tmp_path, notion):
    with_notes(notion)
    Cache(tmp_path / "c.db").put_db_expand_row("ds", True)

    async def script(app, pilot, grid):
        assert grid.expand and grid.rows["a"].height == 3 and grid.rows["b"].height == 1

    drive(tmp_path, script, schema=NOTES_SCHEMA)


def test_text_cell_edits_across_lines(tmp_path, notion):
    with_notes(notion)

    async def script(app, pilot, grid):
        await to_notes(app, pilot, grid)
        await go(app, pilot, "z", "ctrl+e")  # the expanded row grows with the saved text
        box = app.screen.query_one(TextArea)
        assert box.text == NOTES and box.size.height == 3
        await go(app, pilot, "shift+enter", "x", "ctrl+j", "y")
        assert box.size.height == 5  # grows down with the text
        await go(app, pilot, "enter")
        assert not isinstance(app.screen, CellTextScreen)
        saved = NOTES + "\nx\ny"
        assert notion.calls == [("a", {"Notes": {"rich_text": [{"text": {"content": saved}}]}})]
        assert cell(grid, "a", "Notes") == saved and grid.rows["a"].height == 5

    drive(tmp_path, script, schema=NOTES_SCHEMA)


def test_esc_cancels_the_multi_line_editor(tmp_path, notion):
    with_notes(notion)

    async def script(app, pilot, grid):
        await to_notes(app, pilot, grid)
        await go(app, pilot, "ctrl+e", "shift+enter", "x", "escape")
        assert not isinstance(app.screen, CellTextScreen)
        assert notion.calls == [] and cell(grid, "a", "Notes").startswith("Goals:")

    drive(tmp_path, script, schema=NOTES_SCHEMA)


def test_a_title_cell_stays_one_line(tmp_path, notion):
    async def script(app, pilot, grid):
        await go(app, pilot, "right", "ctrl+e")
        assert isinstance(app.screen, CellTextScreen) and not app.screen.query(TextArea)
        await go(app, pilot, "shift+enter")
        assert app.screen.query_one(Input).value == "Alpha"

    drive(tmp_path, script)


@pytest.fixture
def fake_editor(monkeypatch):
    seen = []

    def edit(text, result):
        seen.append(text)
        return result(text)

    def install(result):
        monkeypatch.setattr(editor, "edit_text", lambda text: edit(text, result))
        monkeypatch.setattr(NotionTUI, "_suspend_on_screen", lambda self: contextlib.nullcontext())
        return seen

    return install


def test_shift_e_edits_the_cell_in_the_editor(tmp_path, notion, fake_editor):
    with_notes(notion)
    seen = fake_editor(lambda text: (0, text.replace("Goals:", "Aims:")))

    async def script(app, pilot, grid):
        await to_notes(app, pilot, grid)
        await go(app, pilot, "E")
        assert seen == [NOTES + "\n"]
        saved = NOTES.replace("Goals:", "Aims:")
        assert notion.calls == [("a", {"Notes": {"rich_text": [{"text": {"content": saved}}]}})]

    drive(tmp_path, script, schema=NOTES_SCHEMA)


def test_shift_e_saves_nothing_when_unchanged_or_on_a_bad_number(tmp_path, notion, fake_editor):
    fake_editor(lambda text: (0, "many\n") if text.strip() == "" else (0, text))

    async def script(app, pilot, grid):
        await go(app, pilot, "right", "E")  # the title, unchanged
        grid.move_cursor(column=grid.names.index("Rating"))
        await go(app, pilot, "E")  # "many" isn't a number
        grid.move_cursor(column=grid.names.index("Status"))
        await go(app, pilot, "E")  # not a text cell
        assert notion.calls == []

    drive(tmp_path, script)


# ---------- rows with a page body: ≡ mark, details pane (d), opening the row (D) ----------

def gutter(grid, row_id):
    return str(grid.rows[row_id].label)


def test_rows_with_a_body_show_a_mark_and_it_is_cached(tmp_path, notion):
    async def script(app, pilot, grid):
        assert gutter(grid, "a") == " " and gutter(grid, "b") == "≡"
        assert app.cache.row_bodies({"a": "", "b": ""}) == {"a": False, "b": True}

    drive(tmp_path, script)


def test_a_save_mark_gives_way_to_the_body_mark(tmp_path, notion):
    async def script(app, pilot, grid):
        grid.mark_saved("b")
        assert gutter(grid, "b") == "✓"
        await pilot.pause(1.7)
        assert gutter(grid, "b") == "≡"

    drive(tmp_path, script)


def test_d_shows_the_cursor_rows_body_and_follows_the_cursor(tmp_path, notion):
    async def script(app, pilot, grid):
        details = app.query_one("#details")
        body = app.query_one("#details-body", Markdown)
        grid.focus()  # cursor on Alpha
        assert not details.display
        await go(app, pilot, "d")
        await settle(app, pilot)
        assert details.display and app.cache.db_details("ds")
        assert body.source.startswith("**Alpha**") and "No details yet" in body.source
        assert "**Status:** Done" in body.source  # the fields, as D shows them
        assert notion.body_reads == ["a"]
        await go(app, pilot, "j")
        await settle(app, pilot)
        assert "**Status:** Done\n\n---\n\n## Steps" in body.source and "call HR" in body.source
        assert notion.body_reads == ["a", "b"]
        await go(app, pilot, "k", "j")  # back on Alpha and Beta: from the cache
        await settle(app, pilot)
        assert notion.body_reads == ["a", "b"]
        await go(app, pilot, "d")
        assert not details.display and not app.cache.db_details("ds")

    drive(tmp_path, script)


def test_details_pane_shows_the_whole_title(tmp_path, notion):
    long = "Do health insurance – join the *group* policy before the deadline,\nthen send the form " + "x" * 120
    notion.rows[0] = row("a", long)

    async def script(app, pilot, grid):
        grid.focus()
        await go(app, pilot, "d")
        await settle(app, pilot)
        source = app.query_one("#details-body", Markdown).source
        assert source.startswith("**Do health insurance") and "x" * 120 in source
        assert "\\*group\\*" in source and "then send the form" in source

    drive(tmp_path, script)


def test_D_opens_the_row_and_backspace_comes_back(tmp_path, notion):
    async def script(app, pilot, grid):
        grid.focus()
        await go(app, pilot, "j", "D")
        await settle(app, pilot)
        assert app.current.id == "b" and not grid.display
        assert "call HR" in app.query_one("#preview", Markdown).source
        await go(app, pilot, "backspace")
        await settle(app, pilot)
        assert app.current.id == "ds" and grid.display

    drive(tmp_path, script)


def test_enter_opens_notion_the_row_page_when_it_has_content(tmp_path, notion, opened, monkeypatch):
    monkeypatch.setitem(globals(), "DB", dataclasses.replace(DB, url="https://notion.so/ds"))
    notion.rows[1]["url"] = "https://notion.so/b"

    async def script(app, pilot, grid):
        await go(app, pilot, "enter")  # in the page list: the highlighted page
        assert opened == ["https://notion.so/ds"] and app.query_one(PageList).has_focus
        await go(app, pilot, "right")
        assert grid.has_focus and app.screen.has_class("full")
        await go(app, pilot, "enter")  # Alpha has no content: the database
        assert opened[-1] == "https://notion.so/ds"
        await go(app, pilot, "j", "enter")  # Beta has (≡): its page
        assert opened[-1] == "https://notion.so/b" and not isinstance(app.screen, CellTextScreen)

    drive(tmp_path, script)


def test_e_asks_cell_or_row_body_and_ctrl_e_alt_e_go_straight(tmp_path, notion, monkeypatch):
    bodies = []
    monkeypatch.setattr(NotionTUI, "_edit_in_editor", lambda self, page: bodies.append(page.id))

    async def script(app, pilot, grid):
        await go(app, pilot, "right", "e")
        assert isinstance(app.screen, EditChoiceScreen)
        await go(app, pilot, "c")
        assert isinstance(app.screen, CellTextScreen) and app.screen.query_one(Input).value == "Alpha"
        await go(app, pilot, "escape", "e", "j", "enter")  # the second choice: row body
        assert bodies == ["a"] and not isinstance(app.screen, EditChoiceScreen)
        await go(app, pilot, "e", "escape")
        assert bodies == ["a"] and grid.has_focus
        await go(app, pilot, "j", "alt+e")
        assert bodies == ["a", "b"]
        await go(app, pilot, "ctrl+e")
        assert isinstance(app.screen, CellTextScreen) and app.screen.query_one(Input).value == "Beta"

    drive(tmp_path, script)


def test_details_pane_shows_a_cell_saved_in_the_grid(tmp_path, notion):
    async def script(app, pilot, grid):
        grid.focus()
        await go(app, pilot, "j", "d")
        await settle(app, pilot)
        body = app.query_one("#details-body", Markdown)
        assert body.source.startswith("**Beta**") and notion.body_reads == ["b"]
        await go(app, pilot, "ctrl+e", "2", "enter")
        await settle(app, pilot)
        assert body.source.startswith("**Beta2**") and notion.body_reads == ["b", "b"]  # fetched again

    drive(tmp_path, script)


def test_a_body_written_here_marks_the_row_at_once(tmp_path, notion):
    async def script(app, pilot, grid):
        await go(app, pilot, "right")
        assert gutter(grid, "a") == " "
        notion.bodies["a"] = "notes"  # as if alt+e had saved a body
        app._reload_after_edit(ntn.row_page(notion.rows[0]))
        await settle(app, pilot)
        assert gutter(grid, "a") == "≡"

    drive(tmp_path, script)


def test_comma_n_renumbers_every_row_8_16_24(tmp_path, notion):
    async def script(app, pilot, grid):
        await go(app, pilot, "right", "comma")
        await go(app, pilot, "n")
        await settle(app, pilot)
        assert sorted(notion.calls) == [("a", {"_ord": {"number": 8}}), ("b", {"_ord": {"number": 16}}), ("c", {"_ord": {"number": 24}})]
        assert order_of(app) == [("a", 8), ("b", 16), ("c", 24)]

    drive_ordered(tmp_path, notion, script, [1, 1.5, None])


def test_renumbering_rows_not_sorted_by_order_writes_nothing(tmp_path, notion):
    async def script(app, pilot, grid):
        await go(app, pilot, "right", "comma")
        await go(app, pilot, "n")
        assert notion.calls == []

    drive_ordered(tmp_path, notion, script, [1, 2], direction=None)


def test_comma_sorts_the_rows_for_now_by_another_property_and_moves_are_refused(tmp_path, notion):
    async def script(app, pilot, grid):
        await go(app, pilot, "right", "comma")
        assert isinstance(app.screen, OrderScreen)
        await go(app, pilot, "down", "enter")  # Name, the first property after `_ord`
        assert notion.sorts_asked[-1] == [{"property": "title", "direction": "ascending"}]
        assert app.cache.db_state("ds")[2] is None  # not saved
        await go(app, pilot, "comma")
        await go(app, pilot, "enter")  # the same property again: flipped
        assert notion.sorts_asked[-1] == [{"property": "title", "direction": "descending"}]
        await go(app, pilot, "alt+down", "comma")
        await go(app, pilot, "n")
        assert notion.calls == []  # not sorted by `_ord`: no move, no renumbering
        await go(app, pilot, "comma")
        await go(app, pilot, "r")  # back to the view's sort
        assert notion.sorts_asked[-1] == [{"property": "ord", "direction": "ascending"}]

    drive_ordered(tmp_path, notion, script, [1, 2, 3])
