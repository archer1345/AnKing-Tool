@echo off
REM install.bat — One-shot Windows installer for anking_matcher
REM Run this in a Command Prompt or PowerShell window from the project folder

echo ============================================
echo   AnKing Lecture Matcher - Windows Setup
echo ============================================
echo.

echo [1/2] Checking Python...
python --version
if errorlevel 1 (
    echo.
    echo ERROR: Python not found. Install Python 3.10+ from python.org first.
    echo Make sure to check "Add Python to PATH" during install.
    pause
    exit /b 1
)

echo.
echo [2/2] Installing dependencies...
pip install anthropic PyPDF2 genanki numpy
if errorlevel 1 (
    echo ERROR: pip install failed.
    pause
    exit /b 1
)

echo.
echo ============================================
echo   Setup complete!
echo ============================================
echo.
echo Next steps:
echo   1. Set your API key:
echo      set ANTHROPIC_API_KEY=sk-ant-api03-...
echo.
echo   2. Build the AnKing index ^(one-time^):
echo      python -m anking_matcher index "C:\path\to\All_of_Anking.txt"
echo.
echo   3. Match a lecture:
echo      python -m anking_matcher match "C:\path\to\lecture.pdf"
echo.
pause
