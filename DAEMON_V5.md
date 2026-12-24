# HC Windows daemon v5 — šta je popravljeno (2.12.2026, kuća/RNT)

## Nalaz: "input ne radi" je bio DPI, ne sesija
```
snimak (System.Drawing CopyFromScreen) vraća 1536x864
SendInput koristi fizičke piksele: 1920x1080
→ klik na (1305,578) iz snimka promašuje; klik na (1631,722) pogađa
dokaz: dijalog "Aplikacija se ne može otvoriti" zatvoren tek sa skaliranim koordinatama
```

## Šta je ugrađeno (v5)
```
HC_CHANGED_V1   svaka akcija: sha256 snimka prije/poslije → "changed"
                ako nema promjene: ok=false, why="no_visual_change"  (nema više lažnog ok)
PHYS_SIZE_V1    SetProcessDPIAware() + GetSystemMetrics → physical 1920x1080
DPI_INFO_V1     komanda `size` vraća {"size":"1536x864","physical":"1920x1080","scale":[1.25,1.25]}
TIMEOUT_V1      akcija se izvršava u threadu sa join(25 s) → {"ok":false,"err":"timeout"} umjesto "busy"
```

## Dokaz sa kuće (RNT)
```
size            → scale [1.25,1.25], physical 1920x1080
key win         → ok=true  changed=true   (Start meni se otvorio)
key esc         → ok=true  changed=true
tap 768 432     → ok=true  changed=true   (skalirano u 960x540)
type gamacua-v1 → ok=false changed=false why=no_visual_change   ← ispravno, ništa se nije upisalo
tap 5 5         → ok=false changed=false why=no_visual_change
```

## Fajlovi
```
na kući:  %USERPROFILE%\gama_hc_daemon_7120.py (v5) · backup .bak_20261202
kod nas:  _xfer/gama_hc_daemon_win_7120_v5.py   (repo-relative build dir)
```

## Još nije urađeno
```
· timeout za cijeli handler koji ne poštuje thread (npr. shell) — sada pokriva akcije
· uiact sa hwnd (sada radi preko "fokusirani prozor" u nekim slučajevima)
· OCR koordinate unutar daemona (click_text) takođe treba skalirati prije klika
```

## v8 — OCR u procesu (2.12.2026)
```
problem: OCR je išao kroz subprocess ('python' stub) → "timed out"; i 16 s hladnog starta
fix:    OCR_INPROC_V1 — RapidOCR se učita jednom u daemonu, warmup thread na startu
        fleet most: ocr/ocr_win/uiatree/uiact/screenshot → timeout 90 s (bilo 8 s)
dokaz:  ocr_win → {"ok":true,"via":"rapidocr-inproc","boxes":27}
        gamacua.click_label("Datoteka") → ok=true changed=true scaled=[729,251] receipt napisan
```

## Stanje verzija
```
node:   %USERPROFILE%\gama_hc_daemon_7120.py = v8 (49.331 B) · backup .bak_20261202
kod nas: _xfer/gama_hc_daemon_win_7120_v8.py
fleet:  gama_fleet_most.py (SLOW_CMD_V2: OCR/UIA 90 s)
```
