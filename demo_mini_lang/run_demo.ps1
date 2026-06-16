$ErrorActionPreference = "SilentlyContinue"
$script_dir = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = "python"
$tokenizer = Join-Path $script_dir "..\tokenizer.py"

function Run-Step($title, $cmd) {
    Write-Host ""
    Write-Host "============================================================" -ForegroundColor Cyan
    Write-Host "  $title" -ForegroundColor Cyan
    Write-Host "============================================================" -ForegroundColor Cyan
    Write-Host ""
    Invoke-Expression $cmd
    Write-Host ""
}

Write-Host ""
Write-Host "  MiniLang Tokenizer Demo" -ForegroundColor Yellow
Write-Host "  =======================" -ForegroundColor Yellow
Write-Host ""

Run-Step "1. Tokenize with JSON rules (table output)" "$python $tokenizer -r `"$script_dir\rules.json`" -s `"$script_dir\source.mini`""

Run-Step "2. Tokenize with YAML rules (table output)" "$python $tokenizer -r `"$script_dir\rules.yaml`" -s `"$script_dir\source.mini`""

Run-Step "3. Show skipped tokens (whitespace & comments)" "$python $tokenizer -r `"$script_dir\rules.json`" -s `"$script_dir\source.mini`" --show-skipped 2>&1 | Select-Object -First 40"

Run-Step "4. ANSI colored terminal output" "$python $tokenizer -r `"$script_dir\rules.json`" -s `"$script_dir\source.mini`" --output ansi"

Run-Step "5. HTML syntax highlighting output" "$python $tokenizer -r `"$script_dir\rules.json`" -s `"$script_dir\source.mini`" --output html -o `"$script_dir\highlight.html`""

Run-Step "6. JSON output" "$python $tokenizer -r `"$script_dir\rules.json`" -s `"$script_dir\source.mini`" --output json 2>&1 | Select-Object -First 25"

Run-Step "7. Debug mode - keyword vs identifier conflict" "$python $tokenizer -r `"$script_dir\rules.json`" -s `"$script_dir\source.mini`" --debug 2>&1 | Select-Object -First 50"

Run-Step "8. Error reporting - illegal characters & unclosed tokens" "$python $tokenizer -r `"$script_dir\rules.json`" -s `"$script_dir\errors.mini`" 2>&1"

Write-Host ""
Write-Host "============================================================" -ForegroundColor Green
Write-Host "  Demo complete!" -ForegroundColor Green
Write-Host "  HTML output: $script_dir\highlight.html" -ForegroundColor Green
Write-Host "============================================================" -ForegroundColor Green
Write-Host ""
