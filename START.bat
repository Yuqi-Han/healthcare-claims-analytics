@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "PYTHON=python"
where py >nul 2>&1
if not errorlevel 1 set "PYTHON=py -3"
%PYTHON% -m unittest -v || goto error
%PYTHON% claims.py || goto error
%PYTHON% excel_check.py || goto error
start "" "output\index.html"
echo Ready. Open output\PowerBI\Claims.pbip in Power BI Desktop and select Refresh.
pause
exit /b 0
:error
echo Check the errors above and use Python 3.12 with SQLite.
pause
exit /b 1
