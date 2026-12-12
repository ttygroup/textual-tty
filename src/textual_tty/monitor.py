"""Monitor: a Textual widget that renders a bittty Board's video memory.

A monitor is chrome that only displays: board in, cells out. It has no child
process and no keyboard — players, recorders and preview panes compose one
directly (`Monitor(size=(80, 24))`, then `feed()`). What it draws comes from
bittty's compositor: images, soft fonts, the palette (blinking text and the
cursor in its partners, where it has them), reverse screen and the Tek tube.
`Terminal` subclasses it and adds the terminal-ness: process lifecycle, input
forwarding, caps, window messages.

Given a scrollback store, it keeps what scrolls off the board and shows it above
the screen: the history is the widget's virtual height, so Textual's scrollbar
shows where the view is, and dragging it moves the view. The wheel scrolls it too.

Selection is bittty's, over history and the screen alike: a drag through Textual's
own machinery (so copying and dragging past an edge work as anywhere in Textual), a
double click for a word, a triple click for a line, Alt+drag for a block. The text
comes out as xterm copies it, wrapped lines joined.

Sizing runs board -> widget here: the widget's content size is the board's
grid, so `width: auto` fits the view to the cast. (Terminal reverses this and
drives the board from the widget's layout size.)
"""

from __future__ import annotations

import time
import webbrowser

from bittty import Board, TerminalCaps
from bittty.terminals import Compositor
from bittty.terminals import Terminal as Chrome
from bittty.terminals.scrollback import Scrollback
from bittty.terminals.selection import CELL, LINE, WORD
from rich.segment import Segment
from rich.style import Style as RichStyle
from textual import events
from textual.color import Color as TextualColor
from textual.css.constants import VALID_POINTER
from textual.geometry import Offset, Region, Size
from textual.message import Message
from textual.scroll_view import ScrollView
from textual.selection import Selection as TextualSelection
from textual.strip import Strip

from .styles import rich_color, to_rich_style

# X11 cursor-font names (what OSC 22 usually carries) -> Textual pointer shapes.
# Names already valid for Textual pass straight through.
# The rows a wheel notch moves the view through history.
WHEEL_ROWS = 3

_POINTER_SHAPES = {
    "xterm": "text",
    "ibeam": "text",
    "hand": "pointer",
    "hand1": "pointer",
    "hand2": "pointer",
    "cross": "crosshair",
    "watch": "wait",
    "left_ptr": "default",
}


class MonitorChrome(Chrome):
    """The board-facing jack for a display-only view: render hooks only."""

    def __init__(self, widget: Monitor) -> None:
        super().__init__(widget.board, widget.scrollback)
        self.widget = widget

    def on_screen_changed(self) -> None:
        self.widget._dirty = True

    def on_sync_output(self, enabled: bool) -> None:
        self.widget.set_sync_output(enabled)

    def on_tek(self, active: bool, crosshair: bool) -> None:
        if self.widget.compositor.show_tek(active, self.port.width, self.port.height):
            self.widget._dirty = True

    def on_reverse_screen(self, enabled: bool) -> None:
        self.widget.compositor.set_reverse_screen(enabled)
        self.widget._dirty = True

    def on_view_scroll(self, rows: int) -> None:
        self.widget.scroll_view(rows)

    def on_scrollback_cleared(self) -> None:
        super().on_scrollback_cleared()
        self.widget._dirty = True


class Monitor(ScrollView, inherit_bindings=False):
    """A read-only view of a bittty Board: the compositor's drawing of it, rendered as strips."""

    can_focus = False
    CHROME: type[MonitorChrome] = MonitorChrome

    DEFAULT_CSS = """
    Monitor {
        background: #000000;
        color: #e8e8e8;
        width: auto;
        height: auto;
        overflow: hidden hidden;
    }
    """

    class LinkClicked(Message):
        """An OSC 8 hyperlink was clicked."""

        def __init__(self, uri: str, link_id: str | None) -> None:
            self.uri = uri
            self.link_id = link_id
            super().__init__()

    def __init__(
        self,
        board: Board | None = None,
        size: tuple[int, int] = (80, 24),
        scrollback: Scrollback | None = None,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
    ) -> None:
        super().__init__(name=name, id=id, classes=classes)
        self.board = board if board is not None else Board(width=size[0], height=size[1])
        self.scrollback = scrollback  # where rows scrolled off the board are kept; None keeps none
        self._chrome = self.CHROME(self)
        self._chrome.attach()
        # Textual composites truecolor and brings it down for the real terminal itself.
        self._chrome.set_caps(TerminalCaps(color_depth="truecolor"))
        self.compositor = Compositor(self._chrome)
        self._rows: list[list] = []  # each row's cells as the compositor last drew them
        self._cursor: tuple[int, int] | None = None  # the cursor drawn here, when the compositor leaves it to us
        self._dirty = False
        self._following = False  # the scrollbar is being moved to the view, not the view to the scrollbar
        self._style_cache: dict = {}  # bittty Style -> Rich Style, valid for one palette generation
        self._palette_gen = -1
        self._sync = False  # mode 2026: hold repaints until the feed releases the frame
        self._cursor_phase = True  # blink: False hides the cursor for half a period
        self._board_size = (self.port.width, self.port.height)  # re-layout when the board resizes
        self._base_pointer = "default"  # the OSC 22 shape; link hover overrides it transiently
        self._block = False  # the drag under way selects a block (Alt held as it began)

    @property
    def port(self):
        """The board's display port: the screen is read from it, and input goes up it."""
        return self.board.display

    @property
    def grid_size(self) -> Size:
        """The cells the board's grid is drawn in: the content, less any scrollbar."""
        return self.scrollable_content_region.size

    # --- lifecycle --- #

    def on_mount(self) -> None:
        self.set_interval(1 / 60, self._tick)
        self.set_interval(0.5, self._blink)

    # --- feeding: bytes -> video memory -> strips on the tick --- #

    def feed(self, data: str) -> None:
        """Feed terminal output into the emulator; painting happens on the tick.

        A repaint per chunk backpressures a flooding source, so this only
        parses and marks the frame dirty.
        """
        self.board.parser.feed(data)
        self._dirty = True

    def set_sync_output(self, enabled: bool) -> None:
        """Mode 2026: hold repaints while the source composes a frame."""
        self._sync = enabled
        if not enabled:
            self._dirty = True  # flush everything held back during the sync

    def _check_palette(self) -> None:
        """A palette op ran: drop cached conversions and re-tint the widget defaults."""
        palette = self.port.palette
        if palette.generation == self._palette_gen:
            return
        self._palette_gen = palette.generation
        self._style_cache.clear()
        self._dirty = True  # the compositor draws every row in the new colours
        self.styles.color = TextualColor(*palette.foreground)
        self.styles.background = TextualColor(*palette.background)

    def _to_rich(self, style) -> RichStyle:
        cached = self._style_cache.get(style)
        if cached is None:
            cached = self._style_cache[style] = to_rich_style(style, self.port.palette)
        return cached

    def _board_size_changed(self, size: tuple[int, int]) -> None:
        """The board's grid changed shape: re-run auto sizing."""
        self.refresh(layout=True)

    def _tick(self) -> None:
        self._check_palette()
        board_size = (self.port.width, self.port.height)
        if board_size != self._board_size:
            self._board_size = board_size
            self.compositor.resize(*board_size)
            self._board_size_changed(board_size)
        if self.compositor.tick(time.monotonic()):
            self._dirty = True
        self._show_view()  # every tick: a layout can move Textual's scroll position without any output
        if not self._dirty or self._sync:
            return
        self._dirty = False

        columns, height = board_size
        frame = self.compositor.frame(columns, height)
        rows = self._rows
        del rows[height:]
        rows += [[] for _ in range(height - len(rows))]
        if frame.scrolled > 0:
            rows[:] = rows[frame.scrolled :] + [[] for _ in range(frame.scrolled)]
        elif frame.scrolled < 0:
            rows[:] = [[] for _ in range(-frame.scrolled)] + rows[: frame.scrolled]
        for y, cells in frame.rows.items():
            rows[y] = cells
        changed = set(frame.rows)

        # The cursor drawn here isn't in video memory: repaint the rows it leaves and enters.
        if frame.cursor != self._cursor:
            changed |= {cursor[1] for cursor in (self._cursor, frame.cursor) if cursor is not None}
            self._cursor = frame.cursor

        if frame.scrolled or len(changed) >= self.size.height:
            self.refresh()
        elif changed:
            width = self.size.width
            self.refresh(*(Region(0, y, width, 1) for y in changed))

    # --- the view: history above the screen --- #

    def _history_rows(self) -> int:
        return len(self.scrollback.width(self.port.width)) if self.scrollback is not None else 0

    def _show_view(self) -> None:
        """The scrollbar follows the view: history is the virtual height above the screen."""
        history = self._history_rows()
        virtual = Size(self.port.width, self.port.height + history)
        if self.virtual_size != virtual:
            self.virtual_size = virtual
        top = history - self._chrome.view_offset()
        if round(self.scroll_y) != top:
            self._following = True
            try:  # through the watchers (set_scroll skips them), so the scrollbar's thumb moves too
                self.scroll_target_y = self.scroll_y = top
            finally:
                self._following = False
        # Textual moves the thumb only while the bar is shown, and history arrives before layout shows it.
        if self.show_vertical_scrollbar and self.vertical_scrollbar.position != self.scroll_y:
            self.vertical_scrollbar.position = self.scroll_y

    def watch_scroll_y(self, old_value: float, new_value: float) -> None:
        """The scrollbar was moved: the view follows it.

        Not when Textual clamps the position to a smaller range, as when the pane grows before
        the board does: the view stays, and the next tick puts the scrollbar back on it.
        """
        super().watch_scroll_y(old_value, new_value)
        if self._following or self.scrollback is None or old_value > self.max_scroll_y:
            return
        rows = round(new_value) - (self._history_rows() - self._chrome.view_offset())
        if rows:
            self._chrome.scroll_view(rows)
            self._dirty = True

    def scroll_view(self, rows: int) -> None:
        """Move the view `rows` down through history (negative: back), no further than either end."""
        if self.scrollback is not None:
            self._chrome.scroll_view(rows)
            self._dirty = True

    def page_view(self, pages: int) -> None:
        """Page the view through history (negative: back), a row of overlap kept."""
        self.scroll_view(pages * max(1, self.port.height - 1))

    def scroll_to_bottom(self) -> None:
        """Show the live screen."""
        if self._chrome.view_offset():
            self._chrome.scroll_to_bottom()
            self._dirty = True

    def on_mouse_scroll_down(self, event: events.MouseScrollDown) -> None:
        self._wheel(event, WHEEL_ROWS)

    def on_mouse_scroll_up(self, event: events.MouseScrollUp) -> None:
        self._wheel(event, -WHEEL_ROWS)

    def _wheel(self, event: events.MouseEvent, rows: int) -> None:
        """The wheel scrolls history, where there is a scrollback; else it is left to whatever holds the widget."""
        if self.scrollback is not None:
            self.scroll_view(rows)
            event.stop()
            event.prevent_default()

    # --- sizing: board -> widget --- #

    def get_content_width(self, container, viewport) -> int:
        return self.port.width

    def get_content_height(self, container, viewport, width: int) -> int:
        return self.port.height

    # --- cursor --- #

    def _cursor_shown(self) -> bool:
        """Whether the cursor is drawn here at all (blink phase aside): the compositor leaves it to us."""
        return self._cursor is not None

    def _cursor_style(self, base: RichStyle) -> RichStyle:
        """The cursor cell's style: shape-aware (DECSCUSR), coloured by OSC 12.

        A cell grid can't draw a bar, so bar falls back to the block look.
        """
        if self.port.cursor_shape == "underline":
            return base + RichStyle(underline=True)
        palette = self.port.palette
        return base + RichStyle(color=rich_color(palette.background), bgcolor=rich_color(palette.cursor))

    def _blink(self) -> None:
        """Toggle the blink phase while a blinking cursor is shown."""
        if self._cursor_shown() and self.port.cursor_blinking:
            self._cursor_phase = not self._cursor_phase
            self._refresh_cursor_row()
        elif not self._cursor_phase:
            self._cursor_phase = True
            self._refresh_cursor_row()

    def _refresh_cursor_row(self) -> None:
        if self._cursor is not None:
            self.refresh(Region(0, self._cursor[1], self.size.width, 1))

    # --- rendering --- #

    def render_line(self, y: int) -> Strip:
        width = self.grid_size.width
        if y >= len(self._rows):
            return Strip.blank(width)

        cursor = self._cursor
        cursor_x = -1
        if cursor is not None and self._cursor_shown() and self._cursor_phase and y == cursor[1]:
            cursor_x = cursor[0]

        segments = []
        run: list[str] = []
        run_style = None
        for x, (style, char) in enumerate(self._rows[y][:width]):
            if x == cursor_x:
                if run:
                    segments.append(Segment("".join(run), self._to_rich(run_style)))
                    run = []
                segments.append(Segment(char, self._cursor_style(self._to_rich(style))))
                run_style = None
                continue
            if style is not run_style and style != run_style:
                if run:
                    segments.append(Segment("".join(run), self._to_rich(run_style)))
                    run = []
                run_style = style
            run.append(char)
        if run:
            segments.append(Segment("".join(run), self._to_rich(run_style)))
        row = y + round(self.scroll_y)  # its row in the virtual height: history, then the screen
        strip = Strip(segments).adjust_cell_length(width).apply_offsets(0, row)  # where selections find it

        selection = self._chrome.selection
        span = selection.span(row) if selection is not None else None
        if span is not None and span[0] < width:
            start, end = span[0], min(span[1], width)  # mid-resize, the board can be wider than the grid
            style = self.screen.get_component_rich_style("screen--selection")
            before, selected, after = strip.divide([start, end, width])
            strip = Strip.join([before, selected.apply_style(style), after])
        return strip

    # --- selection: bittty's, its rows numbered as the virtual height is: history, then the screen --- #

    def get_selection(self, selection: TextualSelection) -> tuple[str, str] | None:
        """The text selected, as xterm copies it."""
        if self._chrome.selection is None:
            return None
        return self._chrome.selected_text(), ""

    def selection_updated(self, selection: TextualSelection | None) -> None:
        """Textual's drag (or select-all) made or cleared a selection: make bittty's match."""
        if selection is None:
            self._chrome.clear_selection()
        else:
            start = (selection.start.y, selection.start.x) if selection.start is not None else (0, 0)
            end = (selection.end.y, selection.end.x) if selection.end is not None else (len(self._chrome.document()), 0)
            self._chrome.select(start, end, CELL, self._block)
        self.refresh()

    def _select_clicked(self, event: events.Click) -> None:
        """A double click selects a word, a triple click a line, and Textual is told so it copies them."""
        self._chrome.select(
            (event.offset.y + round(self.scroll_y), event.offset.x), unit=WORD if event.chain == 2 else LINE
        )
        (top, left), (bottom, right) = self._chrome.selection.start, self._chrome.selection.end
        self.screen.selections = {self: TextualSelection(Offset(left, top), Offset(right, bottom))}

    # --- hyperlinks + pointer --- #

    def set_pointer(self, shape: str) -> None:
        """OSC 22 — adopt the source's requested mouse-pointer shape."""
        mapped = _POINTER_SHAPES.get(shape, shape)
        self._base_pointer = mapped if mapped in VALID_POINTER else "default"
        self.styles.pointer = self._base_pointer

    def link_at(self, x: int, y: int) -> tuple[str, str | None] | None:
        """The OSC 8 hyperlink drawn in a cell, history's included: (uri, link_id), or None."""
        row = self._rows[y] if 0 <= y < len(self._rows) else ()
        if not 0 <= x < len(row):
            return None
        style = row[x][0]
        return None if style.hyperlink is None else (style.hyperlink, style.hyperlink_id)

    def on_mouse_move(self, event: events.MouseMove) -> None:
        # Hovering an OSC 8 link shows a hand; leaving restores the base shape.
        pointer = "pointer" if self.link_at(event.offset.x, event.offset.y) else self._base_pointer
        if self.styles.pointer != pointer:
            self.styles.pointer = pointer

    def on_mouse_down(self, event: events.MouseDown) -> None:
        self._block = event.meta

    def on_click(self, event: events.Click) -> None:
        event.prevent_default()  # Textual's own would select the whole history on a double click
        if event.chain > 1:
            if self.allow_select:
                self._select_clicked(event)
            return
        link = self.link_at(event.offset.x, event.offset.y)
        if link is None:
            return
        uri, link_id = link
        self.post_message(self.LinkClicked(uri, link_id))
        if event.ctrl:
            webbrowser.open(uri)
