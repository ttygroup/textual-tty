"""Terminal: a Monitor plus the terminal-ness — process, keyboard, ports.

The widget composes a Board (never subclasses it) and plugs a chrome adapter
into the board's display port. Rendering is inherited from Monitor; this class
adds the child process lifecycle, input forwarding (keys, mouse, paste, focus),
capability reporting, and the discrete side-effects surfaced as Textual
messages (bell, title, notifications, window control, process exit).
"""

from __future__ import annotations

from urllib.parse import unquote, urlparse

from bittty import Board, KeyEvent, KeyModifiers, MouseButton, MouseEvent, TerminalCaps
from bittty.present import Notification
from bittty.terminals.scrollback import MemoryScrollback, Scrollback
from textual import events
from textual.message import Message
from textual.timer import Timer

from .monitor import Monitor, MonitorChrome

# Textual's modifier names -> bittty's. Textual's meta is the Alt key.
_MODIFIERS = {
    "shift": KeyModifiers.SHIFT,
    "alt": KeyModifiers.ALT,
    "meta": KeyModifiers.ALT,
    "ctrl": KeyModifiers.CTRL,
    "super": KeyModifiers.SUPER,
    "hyper": KeyModifiers.HYPER,
}

# Textual key names that differ from bittty's.
_NAMED_KEYS = {"space": " "}

_MOUSE_BUTTONS = {1: MouseButton.LEFT, 2: MouseButton.MIDDLE, 3: MouseButton.RIGHT}

# The keys that page the view through history, and which way.
_PAGE_VIEW = {"shift+pageup": -1, "shift+pagedown": 1}
RESIZE_SETTLE = 0.1  # seconds the pane's size must hold still, after the first change, before the board follows


def _cwd_path(cwd: str) -> str:
    """OSC 7 carries a file:// URL; give apps a plain path."""
    if cwd.startswith("file://"):
        return unquote(urlparse(cwd).path)
    return cwd


class TerminalChrome(MonitorChrome):
    """The full board-facing jack: render hooks plus session side-effects."""

    def on_bell(self) -> None:
        self.widget.post_message(Terminal.Bell())

    def on_title(self, title: str, icon_title: str) -> None:
        self.widget.icon_title = icon_title
        self.widget.post_message(Terminal.TitleChanged(title, icon_title))

    def on_child_exited(self, returncode: int | None) -> None:
        self.widget.child_exited(returncode)

    def on_mouse_capture(self, mode: str) -> None:
        self.widget.mouse_mode = mode

    def on_notify(self, notification: Notification) -> None:
        if notification.body:
            self.widget.app.notify(notification.body, title=notification.title)
        else:
            self.widget.app.notify(notification.title)

    def on_clipboard(self, selection: str, text: str) -> None:
        if selection == "c":  # the clipboard proper; primary/cut-buffers stay board-side
            self.widget.app.copy_to_clipboard(text)

    def on_cwd(self, cwd: str) -> None:
        self.widget.cwd = _cwd_path(cwd)
        self.widget.post_message(Terminal.CwdChanged(self.widget.cwd))

    def on_pointer(self, shape: str) -> None:
        self.widget.set_pointer(shape)

    def on_window_request(self, kind: str) -> None:
        self.widget.post_message(Terminal.WindowRequest(kind))

    def on_window_state(self, event) -> None:
        self.widget.post_message(
            Terminal.WindowStateChanged(event.iconified, event.maximized, event.fullscreen, event.position)
        )


class Terminal(Monitor):
    """A terminal emulator widget: a bittty Board rendered as Textual content."""

    can_focus = True
    CHROME = TerminalChrome

    DEFAULT_CSS = """
    Terminal {
        background: #000000;
        color: #e8e8e8;
        width: 100%;
        height: 100%;
        overflow: hidden auto;
        /* the bar's column is kept when there's no history, so the board never changes width for it */
        scrollbar-gutter: stable;
        scrollbar-size-vertical: 1;
    }
    """

    class Bell(Message):
        """The child rang the bell."""

    class TitleChanged(Message):
        """The child set the window or icon title."""

        def __init__(self, title: str, icon_title: str) -> None:
            self.title = title
            self.icon_title = icon_title
            super().__init__()

    class ProcessExited(Message):
        """The child process exited, with its exit code; None when the line dropped instead."""

        def __init__(self, exit_code: int | None) -> None:
            self.exit_code = exit_code
            super().__init__()

    class CwdChanged(Message):
        """The child reported its working directory (OSC 7), as a plain path."""

        def __init__(self, cwd: str) -> None:
            self.cwd = cwd
            super().__init__()

    class WindowRequest(Message):
        """The child asked for a window action: "raise" / "lower" / "refresh"."""

        def __init__(self, kind: str) -> None:
            self.kind = kind
            super().__init__()

    class WindowStateChanged(Message):
        """The child changed window state via XTWINOPS."""

        def __init__(self, iconified: bool, maximized: bool, fullscreen: bool, position: tuple[int, int]) -> None:
            self.iconified = iconified
            self.maximized = maximized
            self.fullscreen = fullscreen
            self.position = position
            super().__init__()

    class BoardResized(Message):
        """The child resized the board itself (CSI 8 t); the chrome should follow."""

        def __init__(self, width: int, height: int) -> None:
            self.width = width
            self.height = height
            super().__init__()

    class LinkClicked(Monitor.LinkClicked):
        """An OSC 8 hyperlink was clicked (Terminal-flavoured handler name)."""

    def __init__(
        self,
        command: str | list[str] = "/bin/bash",
        scrollback: Scrollback | None = None,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
    ) -> None:
        super().__init__(
            board=Board(command=command, width=80, height=24),
            scrollback=scrollback if scrollback is not None else MemoryScrollback(),
            name=name,
            id=id,
            classes=classes,
        )
        self.mouse_mode = "off"  # the mouse events the board wants: off, basic, button or any
        self._asked = (self.port.width, self.port.height)  # the board size last asked for: any other is the child's
        self._settling: Timer | None = None  # running while a resize waits to hold still
        self.cwd = ""  # the child's OSC 7 working directory, as a plain path
        self.icon_title = ""  # OSC 1; stored but not rendered anywhere yet

    # --- lifecycle --- #

    async def on_mount(self) -> None:
        # Textual composites truecolor and downconverts for the real terminal itself;
        # the widget's own colours are the closest physical fact to an OSC 10/11 answer.
        background, foreground = self.background_colors[1], self.styles.color
        colours = (("background", background.rgb), ("foreground", foreground.rgb))
        self._chrome.set_caps(TerminalCaps(color_depth="truecolor", colours=colours))
        await self.board.start_process()
        super().on_mount()

    def on_unmount(self) -> None:
        self.board.stop_process()

    def child_exited(self, returncode: int | None) -> None:
        """The board hung up on the child: say so, and paint what it left."""
        self._sync = False  # a dead child can't hold the frame hostage
        self._dirty = True
        self.post_message(self.ProcessExited(returncode))

    def _board_size_changed(self, size: tuple[int, int]) -> None:
        # A size we didn't ask for is the child's CSI 8 t: tell the chrome so the window can follow the board.
        if size != self._asked:
            self.post_message(self.BoardResized(*size))

    def _cursor_shown(self) -> bool:
        return super()._cursor_shown() and self.has_focus

    # --- sizing: widget -> board --- #

    def on_resize(self, event: events.Resize) -> None:
        """Fit the board to the grid: at once, then not again until resizing has held still for RESIZE_SETTLE.

        Each size the board takes is a SIGWINCH, and a shell redraws its prompt for a size that a drag
        may already have left; dozens of them garble it. Meanwhile the old board is drawn cut or padded.
        """
        if self._settling is not None:
            self._settling.reset()
            return
        self._fit_board()
        self._settling = self.set_timer(RESIZE_SETTLE, self._settled)

    def _settled(self) -> None:
        self._settling = None
        self._fit_board()

    def _fit_board(self) -> None:
        width, height = self.grid_size
        if width and height and (width, height) != self._asked:
            self._asked = (width, height)
            self.port.resize(width, height)

    # --- selection arbitration --- #

    @property
    def allow_select(self) -> bool:
        """Selection only while the child isn't tracking the mouse — they never fight."""
        return self.mouse_mode == "off"

    # --- input: Textual events -> the board's display port --- #

    def on_key(self, event: events.Key) -> None:
        event.stop()
        event.prevent_default()
        if event.key in _PAGE_VIEW:
            self.page_view(_PAGE_VIEW[event.key])
            return
        self.scroll_to_bottom()
        self.port.input_key(_key_event(event))

    def on_paste(self, event: events.Paste) -> None:
        self.scroll_to_bottom()
        self.port.input_paste(event.text)
        event.stop()

    def _input_mouse(self, event: events.MouseEvent, event_type: str, button: MouseButton | None = None) -> None:
        modifiers = KeyModifiers.NONE
        if event.shift:
            modifiers |= KeyModifiers.SHIFT
        if event.meta:
            modifiers |= KeyModifiers.ALT
        if event.ctrl:
            modifiers |= KeyModifiers.CTRL
        self.port.input_mouse(MouseEvent(event.offset.x + 1, event.offset.y + 1, event_type, button, modifiers))

    def on_mouse_down(self, event: events.MouseDown) -> None:
        self._input_mouse(event, "press", _MOUSE_BUTTONS.get(event.button, MouseButton.LEFT))

    def on_mouse_up(self, event: events.MouseUp) -> None:
        self._input_mouse(event, "release", _MOUSE_BUTTONS.get(event.button, MouseButton.LEFT))

    def on_mouse_move(self, event: events.MouseMove) -> None:
        self._input_mouse(event, "move")  # Monitor's own handler then shows the hand over a link

    def on_mouse_scroll_down(self, event: events.MouseScrollDown) -> None:
        self._child_wheel(event, MouseButton.WHEEL_DOWN)

    def on_mouse_scroll_up(self, event: events.MouseScrollUp) -> None:
        self._child_wheel(event, MouseButton.WHEEL_UP)

    def _child_wheel(self, event: events.MouseEvent, button: MouseButton) -> None:
        """The board takes the wheel while it wants the mouse (tracking, or alternate scroll).

        Otherwise the event goes on to Monitor's handler, and the wheel scrolls history.
        """
        if self.mouse_mode != "off":
            self._input_mouse(event, "press", button)
            event.stop()
            event.prevent_default()

    def on_focus(self) -> None:
        self.port.set_focus(True)
        self._refresh_cursor_row()

    def on_blur(self) -> None:
        self.port.set_focus(False)
        self._refresh_cursor_row()


def _key_event(event: events.Key) -> KeyEvent:
    """A Textual key as bittty's KeyEvent: the key, the modifiers held, and the text it made."""
    *names, base = event.key.split("+")
    modifiers = KeyModifiers.NONE
    for name in names:
        modifiers |= _MODIFIERS.get(name, KeyModifiers.NONE)
    text = event.character if event.is_printable else None
    if text is not None and len(text) == 1:
        key = text.lower()  # the unshifted key, for the letters at least: Textual gives no layout
        shifted = text if text != key else None
        if shifted is not None:
            modifiers |= KeyModifiers.SHIFT
        return KeyEvent(key, modifiers, text=text, shifted_key=shifted)
    return KeyEvent(_NAMED_KEYS.get(base, base), modifiers, text=text)
