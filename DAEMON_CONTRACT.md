# Šta gamacua traži od HC daemona (ugovor)

Daemon se pravi odvojeno — ovo je tačan ugovor koji gamacua (i svaki MCP klijent) očekuje.
Ako se ovo drži, nema više lažnih `ok:true`.

## 1. Obavezni odgovori

| Komanda | Odgovor (minimum) |
|---|---|
| `ping` / `who` | `{ok:true, host, os, ver, caps:[]}` — bez tokena |
| `shot_meta` | `{ok:true, sha256, size, path, w, h}` — **svjež** snimak, bez keša po imenu fajla |
| `windows` | `{ok:true, windows:[{title,pid,hwnd}]}` |
| `uiatree [hwnd\|@title]` | `{ok:true, window, count, nodes:[{i,depth,type,name,automation_id,rect,enabled}]}` |
| `uiact <hwnd> <ime\|automation_id> click\|setvalue=…\|focus` | `{ok, changed, hwnd, matched:{name,type}}` |
| `type <tekst>` | `{ok, changed, chars, target_hwnd}` |
| `tap <x> <y>` | `{ok, changed, x, y, at_hwnd}` |
| `focus <title\|hwnd>` | `{ok, hwnd, title}` |
| `ocr_win` | `{ok, text, boxes:[{text,x,y,w,h}]}` |
| `open <app>` | `{ok, opened, pid}` ili `{ok:false, err}` |
| `wait_for_window <title>` | `{ok, waited_ms}` ili `{ok:false, err:"timeout"}` |

## 2. Tri pravila koja moraju važiti

```
1. NIKAD ok:true bez efekta
   poslije svake akcije: novi screenshot → uporedi sha256 sa onim prije
   ako se nije promijenio, vrati {"ok":false,"changed":false,"why":"no_visual_change"}
   (izuzetak: akcije koje ne mijenjaju ekran — tada eksplicitno "changed":null i "why":"non_visual")

2. Ciljaj hwnd, ne "fokusirani prozor"
   uiact bez hwnd-a je izvor greške "element nije nadjen".
   hwnd se dobija iz `windows` ili `uiatree`.

3. Timeout po komandi (20 s), čvor ostaje živ
   prekoračenje → {"ok":false,"err":"timeout","cmd":…}, ne zaglavljivanje cijelog daemona.
```

## 3. Sigurnost (već urađeno na Linuxu, prenijeti na Windows)

```
· token obavezan za sve osim ping/who/caps (fail-closed)
· audit linija po komandi: /var/log/gama/hc_audit.jsonl
  {ts, peer, node, cmd, tok_ok, ok, ms}
· denylist za file_*/shell: /root/.ssh, /root/.secrets, /etc/shadow, /etc/gama, .gama_api_keys, .gama_hc_token
```

## 4. Kako gamacua koristi daemon

```
observe   → shot_meta + ocr_win + windows
click     → uiact (hwnd, ime) ILI tap (x,y iz OCR/SOM)
type      → focus <hwnd> → type
verify    → novi shot_meta (sha) + uiatree (value/name)
receipt   → before_sha, after_sha, changed, effect{changed,verified,diff,cells,where},
             proof, schema gama-cua-receipt/v2 (effect je opcion i ulazi u hash kad postoji)
```

## 5. Šta gamacua NE treba

```
· ne treba mu shell (osim za dijagnostiku)
· ne treba mu SOM na serveru ako daemon vrati OCR boxes sa koordinatama
· ne treba mu daemon da odlučuje — samo da izvrši i dokaže
```
