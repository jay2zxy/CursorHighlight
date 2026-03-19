@echo off
pyinstaller --onefile --noconsole --name CursorHighlight cursor_highlight.pyw
rd /s /q build 2>nul
del /q CursorHighlight.spec 2>nul
echo.
echo Done! exe: dist\CursorHighlight.exe
pause
