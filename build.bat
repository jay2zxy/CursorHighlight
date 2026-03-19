@echo off
pyinstaller --onefile --noconsole --name CursorHighlight cursor_highlight.pyw
echo.
echo Done! exe: dist\CursorHighlight.exe
pause
