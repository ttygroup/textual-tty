"""Monitor: a display-only view of a Board — no process, board drives the size."""

from __future__ import annotations

from textual.app import App, ComposeResult

from textual_tty import Monitor


class MonitorApp(App):
    def compose(self) -> ComposeResult:
        yield Monitor(size=(20, 6))


async def test_monitor_spawns_no_process():
    app = MonitorApp()
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        monitor = app.query_one(Monitor)
        assert monitor.board.process is None
        assert monitor.board.host.connection is None


async def test_feed_renders_without_manual_refresh():
    app = MonitorApp()
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        monitor = app.query_one(Monitor)
        monitor.feed("\x1b[1;1Hplayback")
        await pilot.pause(0.1)  # a tick repaints
        assert "playback" in monitor.render_line(0).text


async def test_widget_sizes_itself_to_the_board():
    app = MonitorApp()
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        monitor = app.query_one(Monitor)
        assert (monitor.size.width, monitor.size.height) == (20, 6)

        monitor.board.resize(33, 9)
        await pilot.pause(0.1)  # the tick notices and re-layouts
        assert (monitor.size.width, monitor.size.height) == (33, 9)


async def test_cursor_renders_without_focus():
    app = MonitorApp()
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        monitor = app.query_one(Monitor)
        monitor.feed("ab")
        await pilot.pause(0.1)  # a tick draws it
        cursor_rgb = monitor.board.palette.cursor
        strip = monitor.render_line(0)
        assert strip._segments[1].style.bgcolor.triplet == cursor_rgb


async def test_sync_output_holds_frames():
    app = MonitorApp()
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        monitor = app.query_one(Monitor)
        seen = monitor._chrome._seen_gen
        monitor.feed("\x1b[?2026hheld")
        await pilot.pause(0.1)
        assert monitor._chrome._seen_gen == seen
        monitor.feed("\x1b[?2026l")
        await pilot.pause(0.1)
        assert monitor._chrome._seen_gen > seen


async def test_selection_extracts_board_text():
    app = MonitorApp()
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        monitor = app.query_one(Monitor)
        monitor.feed("hello cast")
        await pilot.mouse_down(Monitor, offset=(0, 0))
        await pilot.hover(Monitor, offset=(10, 0))
        await pilot.mouse_up(Monitor, offset=(10, 0))
        await pilot.pause()
        assert app.screen.get_selected_text() == "hello cast"


def _colours(strip) -> set:
    """Every colour a strip is drawn in, foreground and background."""
    return {
        colour.triplet
        for segment in strip._segments
        for colour in (segment.style.color, segment.style.bgcolor)
        if colour is not None
    }


async def test_sixel_image_is_drawn_into_the_cells():
    app = MonitorApp()
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        monitor = app.query_one(Monitor)
        monitor.feed("\x1bPq#1;2;100;0;0#1" + "~" * 40 + "-" + "~" * 40 + "\x1b\\")  # 40x12 red pixels
        await pilot.pause(0.1)
        assert (255, 0, 0) in _colours(monitor.render_line(0))


async def test_reverse_screen_swaps_the_background():
    app = MonitorApp()
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        monitor = app.query_one(Monitor)
        palette = monitor.board.palette
        monitor.feed("hi")
        await pilot.pause(0.1)
        assert monitor.render_line(1)._segments[0].style.bgcolor.triplet == palette.background
        monitor.feed("\x1b[?5h")  # DECSCNM
        await pilot.pause(0.1)
        assert monitor.render_line(1)._segments[0].style.bgcolor.triplet == palette.foreground


async def test_tek_tube_covers_the_text():
    app = MonitorApp()
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        monitor = app.query_one(Monitor)
        monitor.feed("hello")
        await pilot.pause(0.1)
        monitor.feed("\x1b[?38h\x1d\x20\x60\x20\x40\x3f\x7f\x3f\x5f\x1f")  # Tek mode, then a vector corner to corner
        await pilot.pause(0.1)
        rows = [monitor.render_line(y).text for y in range(6)]
        assert "hello" not in rows[0]
        assert all(row.strip() for row in rows)  # the line crosses every row
        monitor.feed("\x1b\x03")  # ESC ETX: back to the text screen
        await pilot.pause(0.1)
        assert "hello" in monitor.render_line(0).text


class NarrowApp(App):
    CSS = "Monitor { width: 10; }"

    def compose(self) -> ComposeResult:
        yield Monitor(size=(20, 6))


async def test_a_selection_wider_than_the_drawn_grid_is_cut_at_its_edge():
    # Mid-resize the widget is narrower than the board the selection was made on.
    app = NarrowApp()
    async with app.run_test(size=(80, 24)) as pilot:
        monitor = app.query_one(Monitor)
        monitor.feed("hello")
        await pilot.pause(0.1)
        monitor._chrome.select((0, 2), (0, 20))
        assert monitor.render_line(0).cell_length == 10
