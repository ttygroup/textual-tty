"""Scrollback: rows scrolled off the board are kept, and the view moves back through them."""

from __future__ import annotations

from bittty import MemoryConnection
from bittty.terminals.scrollback import MemoryScrollback
from conftest import TerminalApp
from textual import events
from textual.app import App, ComposeResult
from textual.scrollbar import ScrollTo

from textual_tty import Monitor, Terminal

# 30 lines on a 10-row board: 31 rows with the cursor's, so 21 scroll off.
LINES = "".join(f"line {i}\r\n" for i in range(30))
HISTORY = 21


async def _scrolled(app, pilot) -> tuple[Terminal, MemoryConnection]:
    term = app.query_one(Terminal)
    term.focus()
    await pilot.pause()
    capture = MemoryConnection()
    term.board.host.attach(capture)  # what the child would be sent
    term.feed(LINES)
    await pilot.pause(0.1)  # a tick draws it
    return term, capture


def _wheel(term: Terminal, event_type) -> None:
    term.post_message(event_type(term, 5, 3, 0, 0, 0, False, False, False))


async def test_history_is_the_virtual_height_and_the_view_starts_at_the_bottom():
    app = TerminalApp(["sleep", "60"])
    async with app.run_test(size=(40, 10)) as pilot:
        term, _ = await _scrolled(app, pilot)
        assert term.board.height == 10
        assert term.virtual_size.height == HISTORY + 10
        assert term.scroll_y == HISTORY
        assert term.render_line(0).text.startswith("line 21")


async def test_the_scrollbar_thumb_shows_the_view_at_the_bottom():
    app = TerminalApp(["sleep", "60"])
    async with app.run_test(size=(40, 10)) as pilot:
        term, _ = await _scrolled(app, pilot)
        assert term.vertical_scrollbar.position == HISTORY


async def test_growing_the_pane_leaves_the_view_on_the_live_screen():
    # Textual clamps the scroll position while the pane is taller than the board it hasn't resized yet.
    app = TerminalApp(["sleep", "60"])
    async with app.run_test(size=(40, 10)) as pilot:
        term, _ = await _scrolled(app, pilot)
        await pilot.resize_terminal(40, 14)
        await pilot.pause(0.2)
        assert term.board.height == 14
        assert term._chrome.view_offset() == 0
        assert term.scroll_y == term.max_scroll_y
        assert term.vertical_scrollbar.position == term.scroll_y


async def test_the_scrollbar_column_is_kept_so_history_never_resizes_the_board():
    app = TerminalApp(["sleep", "60"])
    async with app.run_test(size=(40, 10)) as pilot:
        term = app.query_one(Terminal)
        await pilot.pause()
        width = term.board.width
        assert width == 39  # the bar's column is reserved before there is any history
        await _scrolled(app, pilot)
        assert term.board.width == width


async def test_the_wheel_scrolls_back_through_history():
    app = TerminalApp(["sleep", "60"])
    async with app.run_test(size=(40, 10)) as pilot:
        term, capture = await _scrolled(app, pilot)
        _wheel(term, events.MouseScrollUp)
        await pilot.pause(0.1)
        assert term.render_line(0).text.startswith("line 18")
        assert term.scroll_y == HISTORY - 3
        _wheel(term, events.MouseScrollDown)
        await pilot.pause(0.1)
        assert term.render_line(0).text.startswith("line 21")
        assert capture.text == ""  # the child heard nothing of it


async def test_the_wheel_is_the_childs_while_it_tracks_the_mouse():
    app = TerminalApp(["sleep", "60"])
    async with app.run_test(size=(40, 10)) as pilot:
        term, capture = await _scrolled(app, pilot)
        term.feed("\x1b[?1000h\x1b[?1006h")
        await pilot.pause(0.1)
        _wheel(term, events.MouseScrollUp)
        await pilot.pause(0.1)
        assert "\x1b[<64;6;4M" in capture.text
        assert term.scroll_y == term.virtual_size.height - 10  # still at the bottom


async def test_shift_page_up_pages_back_and_typing_returns_to_the_bottom():
    app = TerminalApp(["sleep", "60"])
    async with app.run_test(size=(40, 10)) as pilot:
        term, capture = await _scrolled(app, pilot)
        await pilot.press("shift+pageup")
        await pilot.pause(0.1)
        assert term.render_line(0).text.startswith("line 12")  # a page less a row of overlap
        await pilot.press("a")
        await pilot.pause(0.1)
        assert term.render_line(0).text.startswith("line 21")
        assert capture.text == "a"  # the paging key never reached the child


async def test_dragging_the_scrollbar_moves_the_view():
    app = TerminalApp(["sleep", "60"])
    async with app.run_test(size=(40, 10)) as pilot:
        term, _ = await _scrolled(app, pilot)
        term.post_message(ScrollTo(y=5, animate=False))  # what the bar sends as it's dragged
        await pilot.pause(0.2)
        assert term.render_line(0).text.startswith("line 5")


async def test_output_while_scrolled_back_holds_the_view_still():
    app = TerminalApp(["sleep", "60"])
    async with app.run_test(size=(40, 10)) as pilot:
        term, _ = await _scrolled(app, pilot)
        _wheel(term, events.MouseScrollUp)
        await pilot.pause(0.1)
        term.feed("more\r\nand more\r\n")
        await pilot.pause(0.1)
        assert term.render_line(0).text.startswith("line 18")
        assert term.scroll_y == HISTORY - 3


async def test_selecting_while_scrolled_back_copies_what_is_shown():
    app = TerminalApp(["sleep", "60"])
    async with app.run_test(size=(40, 10)) as pilot:
        term, _ = await _scrolled(app, pilot)
        _wheel(term, events.MouseScrollUp)
        await pilot.pause(0.1)
        await pilot.mouse_down(Terminal, offset=(0, 0))
        await pilot.hover(Terminal, offset=(7, 0))
        await pilot.mouse_up(Terminal, offset=(7, 0))
        await pilot.pause()
        assert app.screen.get_selected_text() == "line 18"


async def test_erasing_the_saved_lines_empties_the_history():
    app = TerminalApp(["sleep", "60"])
    async with app.run_test(size=(40, 10)) as pilot:
        term, _ = await _scrolled(app, pilot)
        term.feed("\x1b[3J")  # ED 3
        await pilot.pause(0.1)
        assert term.virtual_size.height == 10
        assert term.scroll_y == 0


class MonitorApp(App):
    def __init__(self, scrollback: MemoryScrollback | None) -> None:
        super().__init__()
        self.scrollback = scrollback

    def compose(self) -> ComposeResult:
        yield Monitor(size=(20, 10), scrollback=self.scrollback)


async def test_a_monitor_keeps_no_history_unless_given_a_scrollback():
    app = MonitorApp(None)
    async with app.run_test(size=(80, 24)) as pilot:
        monitor = app.query_one(Monitor)
        monitor.feed(LINES)
        await pilot.pause(0.1)
        assert monitor.virtual_size.height == 10
        assert (monitor.size.width, monitor.size.height) == (20, 10)


async def test_a_monitor_given_a_scrollback_scrolls_back_through_it():
    app = MonitorApp(MemoryScrollback())
    async with app.run_test(size=(80, 24)) as pilot:
        monitor = app.query_one(Monitor)
        monitor.feed(LINES)
        await pilot.pause(0.1)
        monitor.post_message(events.MouseScrollUp(monitor, 5, 3, 0, 0, 0, False, False, False))
        await pilot.pause(0.1)
        assert monitor.render_line(0).text.startswith("line 18")


async def test_a_link_scrolled_back_into_view_is_still_a_link():
    app = TerminalApp(["sleep", "60"])
    async with app.run_test(size=(40, 10)) as pilot:
        term = app.query_one(Terminal)
        await pilot.pause()
        term.feed("\x1b]8;;https://example.com/\x1b\\link\x1b]8;;\x1b\\\r\n" + LINES)
        await pilot.pause(0.1)
        assert term.link_at(0, 0) is None  # "line 21" is on top
        term.scroll_view(-(HISTORY + 1))  # back to the top of history
        await pilot.pause(0.1)
        assert term.render_line(0).text.startswith("link")
        assert term.link_at(0, 0) == ("https://example.com/", None)
