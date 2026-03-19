# CursorHighlight

macOS-style **Shake to Find Cursor** for Windows 10/11.

Shake your mouse back and forth to make the cursor temporarily enlarge, helping you quickly locate it on screen.

![Windows 10](https://img.shields.io/badge/Windows-10%2F11-blue)
![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-yellow)
![License](https://img.shields.io/badge/License-MIT-green)

## Features

- Detects **back-and-forth shaking** (not just fast movement)
- Smooth grow-in and fade-out animation
- Hides the system cursor during animation for a seamless look
- System tray icon with right-click exit
- Global hotkey **Ctrl+Alt+Q** to quit
- Auto-exits after 30 minutes of inactivity (configurable)
- Single-file, no external assets needed

## Quick Start

### Option 1: Run the exe (no Python needed)

Download `CursorHighlight.exe` and double-click to run.

### Option 2: Run from source

```bash
pip install pywin32
pythonw cursor_highlight.pyw
```

### Build exe from source

```bash
pip install pyinstaller
pyinstaller --noconsole --onefile --name CursorHighlight cursor_highlight.pyw
```

## How It Works

1. **Shake Detection** - Accumulates mouse displacement in 50ms windows, counts direction reversals. 5+ reversals in 1 second = shaking.
2. **Vector Cursor** - Draws an anti-aliased arrow cursor using GDI+ polygon rendering (SVG-based coordinates).
3. **System Cursor Hide/Restore** - Replaces system cursors with a blank cursor during animation, restores via `SPI_SETCURSORS` when done.

## Configuration

Edit the Config section in `cursor_highlight.pyw`:

| Parameter | Default | Description |
|-----------|---------|-------------|
| `CURSOR_MAX_SIZE` | 100 | Enlarged cursor size (px) |
| `GROW_SPEED` | 0.15 | Grow animation speed (smaller = slower) |
| `FADE_IN_SPEED` | 0.25 | Fade in speed |
| `FADE_OUT_SPEED` | 0.1 | Fade out speed (larger = faster) |
| `HOLD_TIME` | 1.0 | How long the big cursor stays (seconds) |
| `AUTO_EXIT_MINUTES` | 30 | Auto-exit after idle minutes, 0 = disable |

## Add to Startup

Press `Win+R`, type `shell:startup`, then put a shortcut to `CursorHighlight.exe` in that folder.

## License

MIT
