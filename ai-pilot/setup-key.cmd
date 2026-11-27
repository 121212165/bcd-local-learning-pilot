@echo off
chcp 65001 >nul
title Set DeepSeek API Key
echo.
echo  This will write LWB_AI_* variables to your Windows user environment.
echo  The key is typed here, not stored in this file.
echo.

powershell -NoProfile -ExecutionPolicy Bypass -Command "$s = Read-Host -AsSecureString 'Paste DeepSeek API Key'; $k = [Runtime.InteropServices.Marshal]::PtrToStringBSTR([Runtime.InteropServices.Marshal]::SecureStringToBSTR($s)); if (-not $k) { Write-Host 'No key entered. Nothing changed.'; exit 1 }; [Environment]::SetEnvironmentVariable('LWB_AI_PROVIDER','openai_compatible','User'); [Environment]::SetEnvironmentVariable('LWB_AI_MODEL','deepseek-flash','User'); [Environment]::SetEnvironmentVariable('LWB_AI_BASE_URL','https://api.deepseek.com','User'); [Environment]::SetEnvironmentVariable('LWB_AI_API_KEY',$k,'User'); Write-Host ('Done. key length = ' + $k.Length + '. Close this window and reopen your terminal.')"

if errorlevel 1 (
  echo.
  echo  Failed. Nothing was written.
) else (
  echo.
  echo  OK. Reopen any terminal, then run:  echo %%LWB_AI_MODEL%%
  echo  It should print: deepseek-flash
)
echo.
pause
