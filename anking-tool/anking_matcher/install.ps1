# install.ps1 — One-shot Windows installer for anking_matcher
# Run in PowerShell from the project folder:
#   .\install.ps1

Write-Host "============================================" -ForegroundColor Cyan
Write-Host "  AnKing Lecture Matcher - Windows Setup" -ForegroundColor Cyan
Write-Host "============================================`n" -ForegroundColor Cyan

# 1. Check Python
Write-Host "[1/2] Checking Python..." -ForegroundColor Yellow
$pythonOk = $false
try {
    $pyVersion = python --version 2>&1
    Write-Host "  Found: $pyVersion" -ForegroundColor Green
    $pythonOk = $true
} catch {
    Write-Host "  ERROR: Python not found. Install Python 3.10+ from python.org" -ForegroundColor Red
    Write-Host "  Make sure to check 'Add Python to PATH' during install." -ForegroundColor Red
    exit 1
}

# 2. Install deps
Write-Host "`n[2/2] Installing dependencies..." -ForegroundColor Yellow
pip install anthropic PyPDF2 genanki numpy
if ($LASTEXITCODE -ne 0) {
    Write-Host "  ERROR: pip install failed." -ForegroundColor Red
    exit 1
}

Write-Host "`n============================================" -ForegroundColor Green
Write-Host "  Setup complete!" -ForegroundColor Green
Write-Host "============================================`n" -ForegroundColor Green

Write-Host "Next steps:" -ForegroundColor Cyan
Write-Host '  1. Set your API key:'
Write-Host '     $env:ANTHROPIC_API_KEY = "sk-ant-api03-..."' -ForegroundColor White
Write-Host ''
Write-Host '  2. Build the AnKing index (one-time, ~1 min):'
Write-Host '     python -m anking_matcher index "C:\path\to\All_of_Anking.txt"' -ForegroundColor White
Write-Host ''
Write-Host '  3. Match a lecture:'
Write-Host '     python -m anking_matcher match "C:\path\to\lecture.pdf"' -ForegroundColor White
Write-Host ''
Write-Host '  4. Match with transcript fusion (better):'
Write-Host '     python -m anking_matcher match "lecture.pdf" --transcript "transcript.txt"' -ForegroundColor White
