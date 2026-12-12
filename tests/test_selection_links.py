"""Text selection over video memory, and OSC 8 hyperlink click-through."""

from __future__ import annotations

import os

os.environ.setdefault("BROWSER", "true")  # ctrl+click "opens" harmlessly in tests

from conftest import TerminalApp

from textual_tty import Terminal

LINK = "\x1b]8;;https://example.com\x07click me\x1b]8;;\x07"


async def test_drag_selects_text_from_video_memory():
    app = TerminalApp(["sleep", "60"])
    async with app.run_test(size=(40, 10)) as pilot:
        term = app.query_one(Terminal)
        await pilot.pause()
        term.board.parser.feed("hello world")
        await pilot.mouse_down(Terminal, offset=(0, 0))
        await pilot.hover(Terminal, offset=(11, 0))
        await pilot.mouse_up(Terminal, offset=(11, 0))
        await pilot.pause()
        assert app.screen.get_selected_text() == "hello world"


async def test_selection_is_disabled_while_child_tracks_mouse():
    app = TerminalApp(["sleep", "60"])
    async with app.run_test(size=(40, 10)) as pilot:
        term = app.query_one(Terminal)
        await pilot.pause()
        assert term.allow_select is True
        term.board.parser.feed("\x1b[?1000h\x1b[?1006h")
        await pilot.pause(0.1)
        assert term.allow_select is False


async def _shown(app, pilot, text: str) -> Terminal:
    term = app.query_one(Terminal)
    await pilot.pause()
    term.feed(text)
    await pilot.pause(0.1)
    return term


async def _drag(pilot, start, end, meta=False) -> None:
    await pilot.mouse_down(Terminal, offset=start, meta=meta)
    await pilot.hover(Terminal, offset=end)
    await pilot.mouse_up(Terminal, offset=end)
    await pilot.pause()


async def test_a_line_wrapped_across_rows_is_copied_whole():
    app = TerminalApp(["sleep", "60"])
    async with app.run_test(size=(40, 10)) as pilot:
        await _shown(app, pilot, "w" * 45)
        await _drag(pilot, (0, 0), (6, 1))
        assert app.screen.get_selected_text() == "w" * 45


async def test_a_double_click_selects_a_word_a_path_whole():
    app = TerminalApp(["sleep", "60"])
    async with app.run_test(size=(40, 10)) as pilot:
        await _shown(app, pilot, "ls /usr/bin/env now")
        await pilot.click(Terminal, offset=(6, 0), times=2)
        assert app.screen.get_selected_text() == "/usr/bin/env"


async def test_a_triple_click_selects_a_line():
    app = TerminalApp(["sleep", "60"])
    async with app.run_test(size=(40, 10)) as pilot:
        await _shown(app, pilot, "first line\r\nsecond")
        await pilot.click(Terminal, offset=(2, 0), times=3)
        assert app.screen.get_selected_text() == "first line"


async def test_alt_drag_selects_a_block():
    app = TerminalApp(["sleep", "60"])
    async with app.run_test(size=(40, 10)) as pilot:
        await _shown(app, pilot, "abcd\r\nefgh\r\nijkl")
        await _drag(pilot, (1, 0), (3, 2), meta=True)
        assert app.screen.get_selected_text() == "bc\nfg\njk"


async def test_a_double_click_selects_nothing_while_the_child_tracks_the_mouse():
    app = TerminalApp(["sleep", "60"])
    async with app.run_test(size=(40, 10)) as pilot:
        await _shown(app, pilot, "\x1b[?1000hhello world")
        await pilot.click(Terminal, offset=(2, 0), times=2)
        assert app.screen.get_selected_text() is None


class LinkApp(TerminalApp):
    def __init__(self, command) -> None:
        super().__init__(command)
        self.clicked: list[tuple[str, str | None]] = []

    def on_terminal_link_clicked(self, message: Terminal.LinkClicked) -> None:
        self.clicked.append((message.uri, message.link_id))


async def test_link_click_posts_message():
    app = LinkApp(["sleep", "60"])
    async with app.run_test(size=(40, 10)) as pilot:
        term = app.query_one(Terminal)
        await pilot.pause()
        term.feed(LINK)
        await pilot.pause(0.1)  # a tick draws it

        await pilot.click(Terminal, offset=(2, 0))
        await pilot.pause()
        assert app.clicked == [("https://example.com", None)]

        app.clicked.clear()
        await pilot.click(Terminal, offset=(30, 5))  # not a link cell
        await pilot.pause()
        assert app.clicked == []


async def test_link_hover_shows_pointer():
    app = TerminalApp(["sleep", "60"])
    async with app.run_test(size=(40, 10)) as pilot:
        term = app.query_one(Terminal)
        await pilot.pause()
        term.feed(LINK)
        await pilot.pause(0.1)  # a tick draws it
        await pilot.hover(Terminal, offset=(2, 0))
        assert term.styles.pointer == "pointer"
        await pilot.hover(Terminal, offset=(30, 5))
        assert term.styles.pointer == "default"
