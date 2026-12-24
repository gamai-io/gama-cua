# hc2 quickstart

Five minutes on a Linux box with an X server (or Xvfb), and the same protocol on Windows.

## 1. Run the daemon

```bash
git clone https://github.com/gamai-io/gama-cua
cd gama-cua
printf 'my-token' > ~/.gama_hc_token && chmod 600 ~/.gama_hc_token
DISPLAY=:1 python3 hc2d.py --port 7100
# hc2d v2 on 0.0.0.0:7100 backend=x11 token=True
```

The token is **required** since gama-cua 1.0.0: without a token (or `GAMA_HC_TOKEN` / `HC2_TOKEN_FILE`)
the daemon refuses to start (exit 2). For local tests only, `--insecure-no-auth` is explicit.

## 2. Talk to it

One JSON object per line, one response per line:

```bash
printf '{"cmd":"hello","args":{},"tok":"my-token"}\n' | nc 127.0.0.1 7100
printf '{"cmd":"observe","args":{},"tok":"my-token"}\n' | nc 127.0.0.1 7100
```

`observe` returns `{"sha": "...", "dpi": {...}, "windows": [...]}`. The hash is the receipt's
anchor: the same screen produces the same hash, a changed screen does not.

## 3. Prove it works

```bash
python3 hc2_selfcheck.py          # 9 read-only checks, ~2 s, temp daemon on a free port
python3 hc2_selfcheck.py --json   # one line for CI
```

The self-check starts its own daemon, never sends `type`/`tap`/`key`, and exits non-zero if any
check fails. Measured on this host: 9/9 in 2,928 ms (headless Xvfb). Report your own timing — the number is only meaningful on the machine you ran it on.

## 4. Windows

The same commands, same JSON, UIA backend:

```
hc2d.exe --port 7100
```

`caps` lists what the host supports (75+ entries on a full Windows node: `uia`, `ocr_win`,
`findapp`, `windows`, `screenshot`, `file_*`, `job_*`). A capability that is absent is absent
from the list — the daemon does not pretend.

## 5. What it is not

- Not a remote-desktop protocol: no video stream, only actions and hashes.
- Not a sandbox: it drives the desktop you give it.
- The audit log records actions, not intent; pair it with `gama-mandate` if you need approvals.

`HC2_SPEC.md` has the command surface and the receipt rules.
