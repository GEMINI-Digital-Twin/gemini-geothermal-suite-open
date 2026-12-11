@echo off
setlocal DisableDelayedExpansion
set "IMAGE=ghcr.io/gemini-digital-twin/gemini-geothermal-suite-open"
set "BUILD_ONLY="

if not "%~2"=="" goto :usage
if not "%~1"=="" (
    if /I not "%~1"=="-BuildOnly" goto :usage
    set "BUILD_ONLY=1"
)

pushd "%~dp0.." || exit /b 1

setlocal EnableDelayedExpansion
set "IN_POETRY="
set "VERSION="
for /f "usebackq tokens=1-3" %%A in ("pyproject.toml") do (
    set "KEY=%%A"
    if "!KEY:~0,1!"=="[" set "IN_POETRY="
    if "%%A"=="[tool.poetry]" set "IN_POETRY=1"
    if defined IN_POETRY if "%%A"=="version" if "%%B"=="=" if not defined VERSION set "VERSION=%%~C"
)
endlocal & set "VERSION=%VERSION%"

if not defined VERSION goto :invalid_version
echo(%VERSION%| findstr /r /x "[0-9][0-9]*\.[0-9][0-9]*\.[0-9][0-9]*" >nul
if errorlevel 1 goto :invalid_version

echo Building documentation.
call "%~dp0..\ci\windows\run_documentation.bat"
if errorlevel 1 goto :documentation_failed
if not exist "src\gemini_documentation\build\html\index.html" goto :documentation_failed

echo Building %IMAGE%:%VERSION% and %IMAGE%:latest from the same image.
docker build --file "%~dp0dockerfile" --build-arg "GEMINI_VERSION=%VERSION%" ^
    --tag "%IMAGE%:%VERSION%" --tag "%IMAGE%:latest" .
if errorlevel 1 goto :build_failed
if defined BUILD_ONLY goto :success

docker push "%IMAGE%:%VERSION%"
if errorlevel 1 goto :version_push_failed

docker push "%IMAGE%:latest"
if errorlevel 1 goto :latest_push_failed
echo Published %IMAGE%:%VERSION% and %IMAGE%:latest.

:success
popd
exit /b 0

:invalid_version
>&2 echo Expected a MAJOR.MINOR.PATCH version in [tool.poetry] in pyproject.toml.
goto :failure

:documentation_failed
>&2 echo Documentation build failed or HTML output is missing; no Docker image was built or pushed.
goto :failure

:build_failed
>&2 echo Docker build failed; no images were pushed.
goto :failure

:version_push_failed
>&2 echo Versioned image push failed; latest was not pushed.
goto :failure

:latest_push_failed
>&2 echo Latest image push failed; %IMAGE%:%VERSION% was already pushed.

:failure
popd
exit /b 1

:usage
>&2 echo Usage: %~nx0 [-BuildOnly]
exit /b 1
