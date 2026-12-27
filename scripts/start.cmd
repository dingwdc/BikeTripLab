@echo off
setlocal
chcp 65001 >nul
pushd "%~dp0"
if not exist "python\python.exe" (
  echo 请先完整解压 BikeTripLab 便携包。Please unzip the whole folder first.
  if /i not "%~1"=="--check" pause
  exit /b 1
)
"python\python.exe" -B -X utf8 "launch.py" %*
set "result=%ERRORLEVEL%"
popd
if not "%result%"=="0" (
  echo 启动未成功，请查看上方提示。检查解压目录是否完整且可写。
  if /i not "%~1"=="--check" pause
)
exit /b %result%
