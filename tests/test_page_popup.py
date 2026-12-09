"""The ctrl+/ page search popup: the real app on a fake Notion."""

from notion_tui.app import PreviewScroll
from notion_tui.modals import PageSearchScreen

from test_pins import A, B, C, notion, run_app, settle  # noqa: F401  (notion is a fixture)


def listed(app):
    return [page.id for page, _ in app.screen.matches]


async def type_text(pilot, text):
    for char in text:
        await pilot.press(char)


def test_popup_lists_matches_as_typed_and_enter_opens_the_first(tmp_path, notion):
    async def check(app, pilot):
        await pilot.press("ctrl+slash")
        assert isinstance(app.screen, PageSearchScreen)
        assert listed(app) == ["a", "b", "c"]  # recent pages before any text
        notion.batches = [[]]
        await type_text(pilot, "old")
        assert listed(app) == ["c"]
        await settle(app, pilot)
        await pilot.press("enter")
        await settle(app, pilot)
        assert not isinstance(app.screen, PageSearchScreen)
        assert app.current.id == "c"
        assert isinstance(app.focused, PreviewScroll)

    run_app(tmp_path, check)


def test_popup_moves_with_arrows_and_j_k_and_typing_goes_back_to_the_box(tmp_path, notion):
    async def check(app, pilot):
        await pilot.press("ctrl+slash")
        await pilot.press("down")  # into the list, on the second row
        assert app.screen.query_one("_MatchList").index == 1
        await pilot.press("j", "k", "j")
        assert app.screen.query_one("_MatchList").index == 2
        await pilot.press("up", "up", "up")  # past the top row: back to the box
        assert app.focused.id == "find"
        await pilot.press("down", "x")  # a letter in the list is typed in the box
        assert app.focused.id == "find" and app.focused.value == "x"
        await pilot.press("backspace", "down", "down", "enter")
        await settle(app, pilot)
        assert app.current.id == "c"

    run_app(tmp_path, check)


def test_popup_opens_on_the_hebrew_layout_and_its_list_takes_hebrew_j_k(tmp_path, notion):
    async def check(app, pilot):
        await pilot.press("ctrl+full_stop")  # ctrl+/ on the Hebrew layout
        assert isinstance(app.screen, PageSearchScreen)
        await pilot.press("down", "ח")  # ח = j
        assert app.screen.query_one("_MatchList").index == 2
        await pilot.press("escape")
        assert not isinstance(app.screen, PageSearchScreen)

    run_app(tmp_path, check)
