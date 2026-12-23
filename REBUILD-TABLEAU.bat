@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "PY=python"
where py >nul 2>&1
if not errorlevel 1 set "PY=py -3"
if not exist "output\PowerBI\Claims.SemanticModel\model.bim" %PY% claims.py || goto error
%PY% Tableau\build_tableau.py || goto error
%PY% Tableau\verify.py || goto error
pause
exit /b 0
:error
echo Check Python and project files above.
pause
exit /b 1
