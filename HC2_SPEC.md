> **Normative unified spec:** `PROTOCOL.md` (gama-cua/1). This file is the original HC/2 wire
> reference kept for history; where it differs (e.g. token is now required, `v`/args), `PROTOCOL.md` wins.

# HC/2 — jedan protokol, jedan daemon, svi čvorovi

## 1. Zašto
Danas imamo **4 različite implementacije** HC-a i 103 / 78 / 47 / 42 komande zavisno od čvora:

| gdje | šta radi | problem |
|---|---|---|
| Linux (`gama_hc_daemon.py`, :7100) | X11, OCR, SOM, file/job/svc | 103 komande, ali `click_text` je pucao, nema DPI |
| Windows python (`gama_hc_daemon_7120.py` na kući) | UIA + OCR + XTEST ekvivalent | 78 komandi, v8 tek sad ima changed/DPI |
| Windows python (`gama_hc_daemon_win.py` na podrumu) | stariji build | 42 komande, nema shot_meta, nema changed |
| Windows PS1 (`gama_hc_daemon.ps1`) | SendInput + OCR | druga semantika, druga imena |
| `hc-zig.exe` (:17133) | novi binarni daemon | nije u floti, nema dokumentaciju |

Rezultat: isti klijent ne radi svuda, „ok:true" ne znači isto, a greške se otkriju tek na terenu.

## 2. Cilj
**Jedan daemon, jedan protokol, ista semantika na Linuxu i Windowsu.** Razlika je samo u *backend-u* (X11 vs UIA/Win32), ne u ponašanju.

## 3. Protokol (JSON lines preko TCP)
```json
{"v":2,"cmd":"observe","args":{"node":"local"},"id":"r1","tok":"…"}
{"v":2,"id":"r1","ok":true,"data":{…},"meta":{"ms":42,"changed":true,"why":null,"backend":"x11"}}
```
Pravila:
```
1. `v` je obavezan; daemon odbija v1 komande koje nemaju semantiku (fail-closed)
2. token ide u polje `tok` ILI header X-Token; bez tokena samo {hello, ping, caps}
3. svaki odgovor ima id, ok, data, meta{ms, changed, why, backend}
4. meta.changed je OBAVEZAN za akcije (null za ne-vizualne)
5. nema ok:true ako je changed=false i akcija je vizualna → ok:false, why:"no_visual_change"
6. timeout po komandi (default 20 s, heavy 120 s) → {ok:false, err:"timeout"}, daemon ostaje živ
7. audit: svaka komanda → /var/log/gama/hc2_audit.jsonl (Linux) ili %LOCALAPPDATA%\gama\audit.jsonl (Win)
```

## 4. Kanonska površina (superset, 12 grupa)
```
hello/caps            verzija, backend, OS, DPI, monitori, cap lista
observe               screenshot_sha, size, dpi, ocr_boxes, uia_tree(ako ima), windows[]
find                  tekst → element (uia name/aid ili OCR box) sa rect
act.click             {target:{hwnd|aid|name|box|point}} → changed
act.type              {text, hwnd?} → changed + read-back (verify_text)
act.key               {combo} → changed
act.window            focus|move|resize|close|minimize (po hwnd)
verify                {expect:{text|sha|uia}} → ok/why
evidence              receipt lanac (ts, cmd_sha, before_sha, after_sha, changed, prev)
fs                    read/list/stat/sha/put (denylist)
proc                  list/kill/top
svc                   status/restart (samo ako je eksplicitno dozvoljeno)
job                   run/status/log/cancel (dugi procesi)
```
Svaka grupa ima **istu semantiku na oba OS-a**; backend vraća `meta.backend` = `x11|uia|win32|ocr`.

## 5. Garantovanja (ono što klijent smije pretpostaviti)
```
G1  ok:true ⇒ akcija je izvršena I efekat je potvrđen (ili je eksplicitno non_visual)
G2  changed:false ⇒ ekran nije promijenjen (sha256 snimka prije/poslije)
G3  timeout ⇒ daemon je živ i spreman za sljedeću komandu
G4  DPI: koordinate su UVIJEK u prostoru snimka; daemon skalira u fizičke
G5  hwnd: svaka akcija može ciljati tačan prozor (bez "fokusirani prozor")
G6  audit: svaka komanda je zapisana prije izvršenja i poslije (ok/ms)
G7  evidence: receipt lanac je offline provjerljiv (sha256 + prev_hash)
```

## 6. Migracija (bez prekida rada)
```
F1  napiši hc2d.py (jedan fajl, Linux+Windows backend) — radi na 7100 u "shadow" režimu
F2  conformance.py: pusti sve testove protiv novog i starog daemona, uporedi
F3  prebaci čvorove jedan po jedan (contabo → oracle → kuca → podrum)
F4  stari daemoni ostaju kao fallback 30 dana, pa se gase
F5  gamacua i gama CLI prelaze na /v2 pozive; v1 ostaje kao adapter
```

## 7. Šta je već popravljeno na terenu (ulazi u spec)
```
· changed dokaz (sha prije/poslije) — kuća v8, contabo (Linux) još ne
· DPI skaliranje (snimak 1536×864 vs fizički 1920×1080, scale 1.25)
· timeout po komandi (thread join) — spriječava "busy" koji zaglavi čvor
· OCR u procesu (RapidOCR učitan jednom) — 16 s → ~0,3 s
· audit + denylist + fail-closed (Linux, F0)
```
