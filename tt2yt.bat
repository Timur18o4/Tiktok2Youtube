chcp 65001 >nul
setlocal enabledelayedexpansion

REM === CONFIG ===
if not defined TIKTOK_USER (
    echo Bitte TIKTOK_USER setzen.
    exit /b 1
)
pushd "%~dp0"
set "URL=https://www.tiktok.com/@%TIKTOK_USER%"
set "DOWNLOAD_DIR=%~dp0downloads"
set "ARCHIVE_FILE=%DOWNLOAD_DIR%\archive.txt"
set "LOG_FILE=%~dp0tiktok2youtube.log"
set "INTERVAL_MINUTES=20"
set "COOKIES=%~dp0cookies.txt"

REM === SETUP ===
if not exist "%DOWNLOAD_DIR%" mkdir "%DOWNLOAD_DIR%"
if not exist "%ARCHIVE_FILE%" type nul > "%ARCHIVE_FILE%"

echo [%DATE% %TIME%] START >> "%LOG_FILE%"

REM === COOKIES OPTIONAL ===
if exist "%COOKIES%" (
    set COOKIE_PARAM=--cookies "%COOKIES%"
) else (
    set "COOKIE_PARAM="
)

REM === DOWNLOAD ===
yt-dlp.exe -o "%DOWNLOAD_DIR%\%%(id)s.%%(ext)s" --write-info-json --download-archive "%ARCHIVE_FILE%" --playlist-end 20 --force-overwrites %COOKIE_PARAM% "%URL%" >> "%LOG_FILE%" 2>&1


REM === VERARBEITUNG ===
for %%f in ("%DOWNLOAD_DIR%\*.mp4") do (

    set "FILE=%%f"
    set "ID=%%~nf"
    set "JSON=%DOWNLOAD_DIR%\!ID!.info.json"

    REM === ALTER CHECK ===
    powershell -NoProfile -Command "$age=(Get-Item '%%f').LastWriteTime; if((New-TimeSpan -Start $age -End (Get-Date)).TotalMinutes -le %INTERVAL_MINUTES%) { exit 0 } else { exit 1 }"

    if !errorlevel! EQU 0 (

        REM === DEFAULTS ===
        set "TITLE=TikTok Upload"
        set "DESC=Automatischer Upload von TikTok"
        set "TAGS=TikTok"
        set "REC_DATE="

        REM === JSON SAFE PARSE ===
        if exist "!JSON!" (

            for /f "delims=" %%A in ('powershell -NoProfile -Command "$j=Get-Content -Raw \"!JSON!\" | ConvertFrom-Json; $j.title"') do set "TITLE=%%A"

            for /f "delims=" %%A in ('powershell -NoProfile -Command "$j=Get-Content -Raw \"!JSON!\" | ConvertFrom-Json; $j.description"') do set "DESC=%%A"

            for /f "delims=" %%A in ('powershell -NoProfile -Command "$j=Get-Content -Raw \"!JSON!\" | ConvertFrom-Json; if($j.tags){$j.tags -join ','}"') do set "TAGS=%%A"

            for /f "delims=" %%A in ('powershell -NoProfile -Command "$j=Get-Content -Raw \"!JSON!\" | ConvertFrom-Json; $ud=$j.upload_date; if($ud){$ud.Substring(0,4)+'-'+$ud.Substring(4,2)+'-'+$ud.Substring(6,2)}"') do set "REC_DATE=%%A"

        ) else (
            echo [%DATE% %TIME%] WARN: JSON fehlt fuer !ID! >> "%LOG_FILE%"
        )

        set "TITLE=!TITLE! #shorts"

        echo [%DATE% %TIME%] Upload: %%~nxf >> "%LOG_FILE%"

        youtubeuploader.exe -filename "%%f" -title "!TITLE!" -description "!DESC!" -tags "!TAGS!" -recordingDate !REC_DATE! -privacy public >> "%LOG_FILE%" 2>&1

        if !errorlevel! EQU 0 (
            echo [%DATE% %TIME%] OK: %%~nxf >> "%LOG_FILE%"
            del "%%f"
            if exist "!JSON!" del "!JSON!"
        ) else (
            echo [%DATE% %TIME%] ERROR: %%~nxf >> "%LOG_FILE%"
        )

    ) else (
        del "%%f"
        echo [%DATE% %TIME%] ALT gelöscht: %%~nxf >> "%LOG_FILE%"
    )
)

echo [%DATE% %TIME%] ENDE >> "%LOG_FILE%"

endlocal
exit /b