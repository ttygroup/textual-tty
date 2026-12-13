<a id="textual_tty"></a>

# textual\_tty

textual-tty: terminal emulator widgets for Textual, powered by bittty.

`Terminal` is the emulator widget; `TerminalWindow` puts one in a draggable,
resizable `Window`. The board underneath is bittty — reach it as
`terminal.board` for anything the widget doesn't surface.

<a id="textual_tty.__main__"></a>

# textual\_tty.\_\_main\_\_

Allow the package to be run with python -m textual_tty.

<a id="textual_tty.window"></a>

# textual\_tty.window

A bare-bones draggable, resizable window for Textual apps.

Replaces the dead textual-window dependency with the few things a terminal
window actually needs: a draggable title bar, a close button, a resize grip,
and focus-brings-to-front. The children post bubbling messages and the window
handles them, so nothing here walks the DOM looking for its ancestors.

<a id="textual_tty.window.Grabbed"></a>

## Grabbed Objects

```python
class Grabbed(Message)
```

The user pressed on a window chrome widget, starting a drag.

<a id="textual_tty.window.Dragged"></a>

## Dragged Objects

```python
class Dragged(Message)
```

The user has dragged a window chrome widget `total` cells since grabbing it.

The total is measured from the grab point in screen coordinates, so applying
`start_geometry + total` is idempotent — a dropped or repeated event can
never make the window drift.

<a id="textual_tty.window._Draggable"></a>

## \_Draggable Objects

```python
class _Draggable(Static)
```

A static that captures the mouse and reports drags as messages.

<a id="textual_tty.window._Draggable.ALLOW_SELECT"></a>

#### ALLOW\_SELECT

a press starts a drag, not a text selection across whatever the pointer passes

<a id="textual_tty.window.TitleBar"></a>

## TitleBar Objects

```python
class TitleBar(_Draggable)
```

Draggable title bar; dragging moves the window.

<a id="textual_tty.window.TitleBar.Grabbed"></a>

## Grabbed Objects

```python
class Grabbed(Grabbed)
```

The title bar was pressed.

<a id="textual_tty.window.TitleBar.Dragged"></a>

## Dragged Objects

```python
class Dragged(Dragged)
```

The title bar was dragged.

<a id="textual_tty.window.ResizeGrip"></a>

## ResizeGrip Objects

```python
class ResizeGrip(_Draggable)
```

Bottom-right grip; dragging resizes the window.

<a id="textual_tty.window.ResizeGrip.Grabbed"></a>

## Grabbed Objects

```python
class Grabbed(Grabbed)
```

The grip was pressed.

<a id="textual_tty.window.ResizeGrip.Dragged"></a>

## Dragged Objects

```python
class Dragged(Dragged)
```

The grip was dragged.

<a id="textual_tty.window.CloseButton"></a>

## CloseButton Objects

```python
class CloseButton(Static)
```

Window close button.

<a id="textual_tty.window.CloseButton.Pressed"></a>

## Pressed Objects

```python
class Pressed(Message)
```

The close button was clicked.

<a id="textual_tty.window.Window"></a>

## Window Objects

```python
class Window(Widget)
```

A simple draggable, resizable window container.

Structure:
    Window
    ├── `header` (Container)      TitleBar + CloseButton
    ├── [`content`](#textual_tty.window.Window.content) (Container)     user content
    └── `footer` (Container)      ResizeGrip

Mount content by passing children to the constructor, or later through
`window.content.mount(...)`.

<a id="textual_tty.window.Window.content"></a>

#### content

```python
@property
def content() -> Container
```

The content area of the window.

<a id="textual_tty.window.Window.bring_to_front"></a>

#### bring\_to\_front

```python
def bring_to_front() -> None
```

Move this window above its siblings.

<a id="textual_tty.monitor"></a>

# textual\_tty.monitor

Monitor: a Textual widget that renders a bittty Board's video memory.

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

<a id="textual_tty.monitor.MonitorChrome"></a>

## MonitorChrome Objects

```python
class MonitorChrome(Chrome)
```

The board-facing jack for a display-only view: render hooks only.

<a id="textual_tty.monitor.Monitor"></a>

## Monitor Objects

```python
class Monitor(ScrollView)
```

A read-only view of a bittty Board: the compositor's drawing of it, rendered as strips.

<a id="textual_tty.monitor.Monitor.LinkClicked"></a>

## LinkClicked Objects

```python
class LinkClicked(Message)
```

An OSC 8 hyperlink was clicked.

<a id="textual_tty.monitor.Monitor.port"></a>

#### port

```python
@property
def port()
```

The board's display port: the screen is read from it, and input goes up it.

<a id="textual_tty.monitor.Monitor.grid_size"></a>

#### grid\_size

```python
@property
def grid_size() -> Size
```

The cells the board's grid is drawn in: the content, less any scrollbar.

<a id="textual_tty.monitor.Monitor.feed"></a>

#### feed

```python
def feed(data: str) -> None
```

Feed terminal output into the emulator; painting happens on the tick.

A repaint per chunk backpressures a flooding source, so this only
parses and marks the frame dirty.

<a id="textual_tty.monitor.Monitor.set_sync_output"></a>

#### set\_sync\_output

```python
def set_sync_output(enabled: bool) -> None
```

Mode 2026: hold repaints while the source composes a frame.

<a id="textual_tty.monitor.Monitor.watch_scroll_y"></a>

#### watch\_scroll\_y

```python
def watch_scroll_y(old_value: float, new_value: float) -> None
```

The scrollbar was moved: the view follows it.

Not when Textual clamps the position to a smaller range, as when the pane grows before
the board does: the view stays, and the next tick puts the scrollbar back on it.

<a id="textual_tty.monitor.Monitor.scroll_view"></a>

#### scroll\_view

```python
def scroll_view(rows: int) -> None
```

Move the view `rows` down through history (negative: back), no further than either end.

<a id="textual_tty.monitor.Monitor.page_view"></a>

#### page\_view

```python
def page_view(pages: int) -> None
```

Page the view through history (negative: back), a row of overlap kept.

<a id="textual_tty.monitor.Monitor.scroll_to_bottom"></a>

#### scroll\_to\_bottom

```python
def scroll_to_bottom() -> None
```

Show the live screen.

<a id="textual_tty.monitor.Monitor.get_selection"></a>

#### get\_selection

```python
def get_selection(selection: TextualSelection) -> tuple[str, str] | None
```

The text selected, as xterm copies it.

<a id="textual_tty.monitor.Monitor.selection_updated"></a>

#### selection\_updated

```python
def selection_updated(selection: TextualSelection | None) -> None
```

Textual's drag (or select-all) made or cleared a selection: make bittty's match.

<a id="textual_tty.monitor.Monitor.set_pointer"></a>

#### set\_pointer

```python
def set_pointer(shape: str) -> None
```

OSC 22 — adopt the source's requested mouse-pointer shape.

<a id="textual_tty.monitor.Monitor.link_at"></a>

#### link\_at

```python
def link_at(x: int, y: int) -> tuple[str, str | None] | None
```

The OSC 8 hyperlink drawn in a cell, history's included: (uri, link_id), or None.

<a id="textual_tty.widget"></a>

# textual\_tty.widget

Terminal: a Monitor plus the terminal-ness — process, keyboard, ports.

The widget composes a Board (never subclasses it) and plugs a chrome adapter
into the board's display port. Rendering is inherited from Monitor; this class
adds the child process lifecycle, input forwarding (keys, mouse, paste, focus),
capability reporting, and the discrete side-effects surfaced as Textual
messages (bell, title, notifications, window control, process exit).

<a id="textual_tty.widget.RESIZE_SETTLE"></a>

#### RESIZE\_SETTLE

seconds the pane's size must hold still, after the first change, before the board follows

<a id="textual_tty.widget.TerminalChrome"></a>

## TerminalChrome Objects

```python
class TerminalChrome(MonitorChrome)
```

The full board-facing jack: render hooks plus session side-effects.

<a id="textual_tty.widget.Terminal"></a>

## Terminal Objects

```python
class Terminal(Monitor)
```

A terminal emulator widget: a bittty Board rendered as Textual content.

<a id="textual_tty.widget.Terminal.Bell"></a>

## Bell Objects

```python
class Bell(Message)
```

The child rang the bell.

<a id="textual_tty.widget.Terminal.TitleChanged"></a>

## TitleChanged Objects

```python
class TitleChanged(Message)
```

The child set the window or icon title.

<a id="textual_tty.widget.Terminal.ProcessExited"></a>

## ProcessExited Objects

```python
class ProcessExited(Message)
```

The child process exited, with its exit code; None when the line dropped instead.

<a id="textual_tty.widget.Terminal.CwdChanged"></a>

## CwdChanged Objects

```python
class CwdChanged(Message)
```

The child reported its working directory (OSC 7), as a plain path.

<a id="textual_tty.widget.Terminal.WindowRequest"></a>

## WindowRequest Objects

```python
class WindowRequest(Message)
```

The child asked for a window action: "raise" / "lower" / "refresh".

<a id="textual_tty.widget.Terminal.WindowStateChanged"></a>

## WindowStateChanged Objects

```python
class WindowStateChanged(Message)
```

The child changed window state via XTWINOPS.

<a id="textual_tty.widget.Terminal.BoardResized"></a>

## BoardResized Objects

```python
class BoardResized(Message)
```

The child resized the board itself (CSI 8 t); the chrome should follow.

<a id="textual_tty.widget.Terminal.LinkClicked"></a>

## LinkClicked Objects

```python
class LinkClicked(Monitor.LinkClicked)
```

An OSC 8 hyperlink was clicked (Terminal-flavoured handler name).

<a id="textual_tty.widget.Terminal.child_exited"></a>

#### child\_exited

```python
def child_exited(returncode: int | None) -> None
```

The board hung up on the child: say so, and paint what it left.

<a id="textual_tty.widget.Terminal.on_resize"></a>

#### on\_resize

```python
def on_resize(event: events.Resize) -> None
```

Fit the board to the grid: at once, then not again until resizing has held still for RESIZE_SETTLE.

Each size the board takes is a SIGWINCH, and a shell redraws its prompt for a size that a drag
may already have left; dozens of them garble it. Meanwhile the old board is drawn cut or padded.

<a id="textual_tty.widget.Terminal.allow_select"></a>

#### allow\_select

```python
@property
def allow_select() -> bool
```

Selection only while the child isn't tracking the mouse — they never fight.

<a id="textual_tty.debug_log"></a>

# textual\_tty.debug\_log

DebugLog: a RichLog fed by stdlib logging.

Attach it anywhere in an app to watch textual_tty and bittty log records live.

<a id="textual_tty.debug_log.DebugLog"></a>

## DebugLog Objects

```python
class DebugLog(RichLog)
```

Displays textual_tty and bittty log output.

<a id="textual_tty.styles"></a>

# textual\_tty.styles

Convert bittty cell styles to Rich styles for Textual rendering.

Cells come straight off the board's video memory as (Style, char) pairs;
mapping the Style object directly to Rich skips the old round-trip of
rendering ANSI text and having Rich parse it back. Colours resolve through
the board's palette device, so OSC 4/10/11 redefinitions render truthfully;
callers cache per Style and invalidate on `palette.generation`.

<a id="textual_tty.styles.to_rich_style"></a>

#### to\_rich\_style

```python
def to_rich_style(style: Style, palette) -> RichStyle
```

Map a bittty style onto Rich; unset (None) attributes inherit.

<a id="textual_tty.demo"></a>

# textual\_tty.demo

The textual-tty demo: launch commands in draggable terminal windows.

<a id="textual_tty.demo.DemoApp"></a>

## DemoApp Objects

```python
class DemoApp(App)
```

A desktop of terminal windows.

<a id="textual_tty.demo.DemoApp.action_new_terminal"></a>

#### action\_new\_terminal

```python
def action_new_terminal() -> None
```

Open a shell — in the focused terminal's directory when it told us one (OSC 7).

<a id="textual_tty.terminal_window"></a>

# textual\_tty.terminal\_window

TerminalWindow: a Terminal in a Window.

The wiring between the two: the window title follows the child's OSC title,
the bell flashes the window, the window closes when the process exits, and
resizing the window reflows the child (the Terminal fills the content area,
so the board hears about it through the widget's own resize).

XTWINOPS runs both ways: the child can raise/lower/move/maximize/resize its
own window, and window moves are written back into the board's registers so
position queries (CSI 13 t) report the truth. Iconify is ignored — there is
no taskbar to minimise to.

<a id="textual_tty.terminal_window.TerminalWindow"></a>

## TerminalWindow Objects

```python
class TerminalWindow(Window)
```

A draggable, resizable window running a terminal.

