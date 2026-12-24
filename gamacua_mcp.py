#!/usr/bin/env python3
"""gamacua MCP — verified desktop actions over the HC fleet, with receipts.

Alat izlaže: observe, click_text, click_id, type, click_label, tap, verify,
receipts_tail, receipts_verify. Svaka akcija koja mijenja stanje piše potpisan
zapis (hash lanac) u ~/.gamacua/receipts.jsonl.

Sigurnost:
  · token se čita iz GAMA_HC_TOKEN ili ~/.gama_hc_token (nikad iz koda)
  · podrazumijevano READ-ONLY: akcije su dozvoljene samo uz GAMACUA_ALLOW_ACTIONS=1
  · svaki zapis sadrži: ts, node, tool, args_sha, before_sha, after_sha, changed, proof, prev_hash, hash

CLI:
  gamacua                  MCP stdio server
  gamacua --version        verzija
  gamacua --selftest       provjera protokola (initialize + tools/list), bez mreže i bez tokena
  gamacua --selftest-live [node]   živi test protiv HC daemona (traži token)
  gamacua --contract       ispiši mcp_contract.json sadržaj
  gamacua --write-contract [path]  regeneriši ugovor (default mcp_contract.json)
"""
import asyncio
import hashlib
import json
import os
import pathlib
import queue
import subprocess
import sys
import threading
import time
import urllib.request

__version__ = "1.0.0"
SUPPORTED_PROTOCOL = "2025-06-18"  # stabilan ugovor; i mcp 1.x i 2.x ga prihvataju

FLEET = os.environ.get("GAMACUA_FLEET", "http://127.0.0.1:7200/fleet")
RECEIPTS = pathlib.Path(os.environ.get("GAMACUA_RECEIPTS", str(pathlib.Path.home() / ".gamacua" / "receipts.jsonl")))
ALLOW = os.environ.get("GAMACUA_ALLOW_ACTIONS") == "1"


def _tok():
    t = os.environ.get("GAMA_HC_TOKEN")
    if t:
        return t.strip()
    for p in ("/root/.gama_hc_token", str(pathlib.Path.home() / ".gama_hc_token")):
        try:
            return pathlib.Path(p).read_text().strip()
        except Exception:
            pass
    return ""


TOK = _tok()


def hc(node, cmd, timeout=180):
    body = json.dumps({"cmd": cmd, "tok": TOK, "to": node}).encode()
    req = urllib.request.Request(FLEET, data=body, headers={"Content-Type": "application/json"}, method="POST")
    try:
        r = json.loads(urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8", "replace"))
    except Exception as e:
        return {"ok": False, "err": str(e)[:160]}
    if isinstance(r, dict) and "results" in r and isinstance(r["results"], dict):
        r = r["results"].get(node, r)
    return r


def sha(*parts):
    h = hashlib.sha256()
    for p in parts:
        h.update(str(p).encode("utf-8", "replace"))
        h.update(b"\x00")
    return h.hexdigest()[:32]


def _changed(before, after):
    """True/False samo kad su oba stanja poznata; inače None — receipt ne smije izmišljati promjenu."""
    if not before or not after:
        return None
    return before != after


def _verdict(ok, changed):
    if not ok:
        return "fail"
    return "ok" if changed is True else ("no_state" if changed is None else "ok")


def receipt(node, tool, args, before, after, changed, proof, verdict="ok"):
    RECEIPTS.parent.mkdir(parents=True, exist_ok=True)
    prev = ""
    if RECEIPTS.exists():
        try:
            last = RECEIPTS.read_text(encoding="utf-8").strip().splitlines()[-1]
            prev = json.loads(last).get("hash", "")
        except Exception:
            prev = ""
    rec = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "node": node, "tool": tool, "args_sha": sha(tool, json.dumps(args, sort_keys=True)),
        "before_sha": before, "after_sha": after, "changed": changed,
        "proof": proof, "verdict": verdict, "prev_hash": prev,
    }
    rec["hash"] = sha(rec["ts"], rec["node"], rec["tool"], rec["args_sha"], rec["before_sha"],
                      rec["after_sha"], rec["changed"], rec["proof"], rec["verdict"], prev)
    with RECEIPTS.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def _rec_hash(rec, prev):
    """Isti hash ugovor kao receipt(): sha256 nad 10 polja, bez ijednog izuzetka."""
    return sha(rec.get("ts"), rec.get("node"), rec.get("tool"), rec.get("args_sha"),
               rec.get("before_sha"), rec.get("after_sha"), rec.get("changed"),
               rec.get("proof"), rec.get("verdict"), prev)


def observe(node):
    """Vrati stanje ekrana: sha slike, dimenzije, OCR tekst (kratko) i naslove prozora."""
    meta = hc(node, "shot_meta")
    if not (isinstance(meta, dict) and meta.get("ok")):
        # OBSERVE_FP_V1: čvor bez shot_meta (npr. podrum) → fingerprint iz OCR teksta
        o = hc(node, "ocr_win")
        boxes = (o.get("boxes") or []) if isinstance(o, dict) else []
        txt = " ".join((b.get("text") or "") for b in boxes)
        import hashlib as _hl
        meta = {"ok": True, "via": "ocr_fingerprint",
                "sha256": _hl.sha256((txt + "|" + str(len(boxes))).encode()).hexdigest(),
                "size": None, "ocr_text": txt[:400]}
    t = hc(node, "ocr_fast")
    w = hc(node, "windows_json")
    text = ""
    if isinstance(t, dict):
        text = (t.get("text") or t.get("ocr") or t.get("out") or "")[:800]
    sz = hc(node, "size")
    scale = sz.get("scale") if isinstance(sz, dict) else None
    return {
        "ok": True, "node": node, "scale": scale,
        "physical": (sz.get("physical") if isinstance(sz, dict) else None),
        # STATE_HASH_V2: čvorovi ne vraćaju isto polje — contabo/server daju `sha256`, linux3 `sha`.
        # Ranije se čitalo samo `sha`, pa je fallback bio sha(size, ts): pošto se `ts` mijenja svaki poziv,
        # receipt je tvrdio `changed: true` i kad se ništa nije promijenilo. Ako hasha nema, vraćamo None.
        "shot_sha": meta.get("sha256") or meta.get("sha") or meta.get("md5"),
        "size": meta.get("size"), "ms": meta.get("ms"),
        "ocr": text,
        "windows": (w.get("windows") or w.get("out") or [])[:6] if isinstance(w, dict) else [],
    }


def _require_actions():
    if not ALLOW:
        return {"ok": False, "err": "actions disabled: set GAMACUA_ALLOW_ACTIONS=1"}
    return None


def click_text(node, text):
    blocked = _require_actions()
    if blocked:
        return blocked
    before = observe(node)
    r = hc(node, _bind(node, f"click_text {json.dumps(text)}", before.get("shot_sha")))
    time.sleep(0.8)
    after = observe(node)
    changed = _changed(before.get("shot_sha"), after.get("shot_sha"))
    rec = receipt(node, "click_text", {"text": text}, before.get("shot_sha"), after.get("shot_sha"), changed,
                  {"daemon": r.get("ok"), "detail": str(r)[:200]}, _verdict(bool(r.get("ok")), changed))
    return {"ok": bool(r.get("ok")), "changed": changed, "receipt": rec, "daemon": r}


def click_id(node, element_id, shot_sha):
    blocked = _require_actions()
    if blocked:
        return blocked
    r = hc(node, f"click_id {element_id} {shot_sha}")
    time.sleep(0.8)
    after = observe(node)
    changed = _changed(shot_sha, after.get("shot_sha"))
    rec = receipt(node, "click_id", {"id": element_id}, shot_sha, after.get("shot_sha"), changed,
                  {"daemon": r.get("ok")}, _verdict(bool(r.get("ok")), changed))
    return {"ok": bool(r.get("ok")), "changed": changed, "receipt": rec, "daemon": r}


def type_into(node, text):
    blocked = _require_actions()
    if blocked:
        return blocked
    before = observe(node)
    r = hc(node, _bind(node, f"type_into {json.dumps(text)}", before.get("shot_sha")))
    time.sleep(0.5)
    after = observe(node)
    changed = _changed(before.get("shot_sha"), after.get("shot_sha"))
    rec = receipt(node, "type_into", {"len": len(text)}, before.get("shot_sha"), after.get("shot_sha"), changed,
                  {"daemon": r.get("ok")}, _verdict(bool(r.get("ok")), changed))
    return {"ok": bool(r.get("ok")), "changed": changed, "receipt": rec, "daemon": r}


_NODE_INFO = {}


def _node_info(node):
    """Cached per-node capabilities from `caps` (invalidated when hc() is swapped, e.g. in tests)."""
    ent = _NODE_INFO.get(node)
    if ent and ent[0] is hc:
        return ent[1]
    info = {"caps": [], "coord_space": "", "expect_sha": False}
    try:
        r = hc(node, "caps")
        if isinstance(r, dict) and r.get("ok"):
            caps = r.get("caps") or (r.get("data") or {}).get("caps") or []
            info["caps"] = list(caps) if isinstance(caps, (list, tuple)) else []
            info["coord_space"] = str(r.get("coord_space") or "")
            info["expect_sha"] = bool(r.get("expect_sha"))
    except Exception:
        pass
    _NODE_INFO[node] = (hc, info)
    return info


def _bind(node, cmd, before_sha):
    """OBSERVATION_BOUND_V1: prefix @<shot_sha> when the daemon advertises expect_sha."""
    if before_sha and _node_info(node).get("expect_sha"):
        return "@" + str(before_sha) + " " + cmd
    return cmd


def scale_of(node):
    # COORD_OWNER_V1: hc2d (coord_space=screenshot) skalira sam u cmd_click -> klijent ne skalira.
    if _node_info(node).get("coord_space") == "screenshot":
        return 1.0, 1.0
    sz = hc(node, "size")
    try:
        sc = sz.get("scale") or [1.0, 1.0]
        return float(sc[0]), float(sc[1])
    except Exception:
        return 1.0, 1.0


def tap(node, x, y):
    """Klik na koordinate IZ SNIMKA (skalira u fizičke piksele)."""
    blocked = _require_actions()
    if blocked:
        return blocked
    sx, sy = scale_of(node)
    before = observe(node)
    r = hc(node, _bind(node, f"tap {int(round(x * sx))} {int(round(y * sy))}", before.get("shot_sha")))
    after = observe(node)
    changed = _changed(before.get("shot_sha"), after.get("shot_sha"))
    rec = receipt(node, "tap", {"x": x, "y": y, "scale": [sx, sy]},
                  before.get("shot_sha"), after.get("shot_sha"), changed,
                  {"daemon": r.get("ok"), "daemon_changed": r.get("changed")},
                  "ok" if (bool(r.get("ok")) and changed is True) else ("no_state" if changed is None else "fail"))
    return {"ok": bool(r.get("ok")) and changed, "changed": changed, "receipt": rec,
            "scaled": [int(round(x * sx)), int(round(y * sy))], "daemon": r}


def click_text_ocr(node, text):
    """Nađi tekst preko OCR-a na snimku, klikni centar (uz DPI skaliranje), vrati receipt."""
    blocked = _require_actions()
    if blocked:
        return blocked
    d = hc(node, "ocr_win")
    boxes = (d.get("boxes") or []) if isinstance(d, dict) else []
    needle = text.strip().lower()
    hit = None
    for b in boxes:
        t = (b.get("text") or "").lower()
        if needle and needle in t:
            hit = b
            break
    if not hit:
        return {"ok": False, "err": "tekst nije nadjen (ocr_win)", "target": text,
                "boxes": len(boxes), "sample": [b.get("text") for b in boxes[:6]]}
    x = float(hit.get("x", 0)) + float(hit.get("w", 0)) / 2.0
    y = float(hit.get("y", 0)) + float(hit.get("h", 0)) / 2.0
    r = tap(node, x, y)
    r["matched"] = hit.get("text")
    return r


def verify(node, expect_text=None, wait_s=5):
    r = hc(node, f"wait_text {json.dumps(expect_text)}" if expect_text else "wait_idle")
    return {"ok": bool(r.get("ok")), "detail": str(r)[:300]}


def receipts_tail(n=5):
    if not RECEIPTS.exists():
        return []
    lines = RECEIPTS.read_text(encoding="utf-8").strip().splitlines()
    return [json.loads(l) for l in lines[-n:]]


def receipts_verify():
    """Offline provjera hash lanca: svaki prev_hash == hash prethodnog, i hash == recompute."""
    out = {"ok": True, "count": 0, "broken_at": None, "head": "", "file": str(RECEIPTS)}
    if not RECEIPTS.exists():
        return out
    prev = ""
    lines = RECEIPTS.read_text(encoding="utf-8").strip().splitlines()
    for i, line in enumerate(lines, 1):
        try:
            rec = json.loads(line)
        except Exception:
            out.update(ok=False, broken_at=i, err="invalid json line")
            return out
        expect = _rec_hash(rec, prev)
        if rec.get("prev_hash", "") != prev or rec.get("hash", "") != expect:
            out.update(ok=False, broken_at=i, head=prev,
                       err="chain break: prev_hash/hash mismatch")
            return out
        prev = rec.get("hash", "")
        out["count"] = i
    out["head"] = prev
    return out


# --- MCP tool wrappers (docstring = description u tools/list) ------------------

def tool_cua_observe(node: str = "local") -> dict:
    """Read screen state: screenshot sha, size, OCR text, window titles."""
    return observe(node)


def tool_cua_click_text(node: str, text: str) -> dict:
    """Click a visible label and return a signed receipt proving whether the screen changed."""
    return click_text(node, text)


def tool_cua_click_id(node: str, element_id: int, shot_sha: str) -> dict:
    """Click a set-of-marks element id from a specific screenshot sha (refuses if stale)."""
    return click_id(node, element_id, shot_sha)


def tool_cua_type(node: str, text: str) -> dict:
    """Type into the focused field and receipt it."""
    return type_into(node, text)


def tool_cua_click_label(node: str, text: str) -> dict:
    """Click a visible label found with Windows OCR (DPI-scaled) and write a receipt.

    This changes the screen and appends to the receipt log: it is not a read. Use cua_observe
    first when you only need to see the screen.
    """
    return click_text_ocr(node, text)


def tool_cua_tap(node: str, x: int, y: int) -> dict:
    """Click at screenshot coordinates; DPI scaling is applied automatically."""
    return tap(node, x, y)


def tool_cua_verify(node: str, expect_text: str = "", wait_s: int = 5) -> dict:
    """Wait for text/idle and report whether the expected state appeared."""
    return verify(node, expect_text or None, wait_s)


def tool_cua_receipts_tail(n: int = 5) -> list:
    """Last receipts (hash-chained) for audit."""
    return receipts_tail(n)


def tool_cua_receipts_verify() -> dict:
    """Verify the local receipt hash chain offline (no daemon, no token)."""
    return receipts_verify()



def tool_cua_task(node: str, steps: list, max_steps: int = 50,
                  allow_apps: list = None, deny_apps: list = None,
                  allow_verbs: list = None, deny_verbs: list = None,
                  app: str = "", review: bool = False, approved: list = None) -> dict:
    """Run a list of steps as one auditable task: one receipt per executed step.

    Steps are explicit (this tool does not invent a plan):
      {"verb": "type", "text": "4471"}
      {"verb": "key", "combo": "Return"}
      {"verb": "tap", "x": 640, "y": 400}
      {"verb": "click_text", "text": "Upiši", "risk": "high"}
      {"verb": "wait", "seconds": 1}

    Stop rules, returned in `stopped`: `unverified_effect` (typing left no visible trace,
    or a high-risk click was not confirmed by the screen), `max_steps`, `act_refused`.
    Every executed step gets a receipt; the chain is verified before returning.

    Permissions are fail-closed: `deny_verbs` defaults to shell/run, and `allow_apps` (if given)
    limits the task to those processes. A denied step stops the task before any input.

    With `review=true` the task stops before the first step that would change the screen and
    returns `stopped.proposal` plus the step index. Call it again with `approved=[<index>]`
    (or the full list) to execute that step. Nothing is sent without that approval.
    """
    blocked = _require_actions()   # READ_ONLY_DEFAULT_V1: cua_task salje akcije -> mora opt-in
    if blocked:
        return blocked
    import gamacua_guard as _guard
    import gamacua_task as _task

    def _hc(cmd: str) -> dict:
        return hc(node, cmd)

    # GUARD_ALWAYS_V1: Policy se uvijek pravi; bez lista je default (shell/run zabranjeni, loop guard)
    pol = _guard.Policy(allow_apps=allow_apps, deny_apps=deny_apps,
                        allow_verbs=allow_verbs, deny_verbs=deny_verbs)
    out = _task.run_task(steps, _hc, max_steps=int(max_steps), policy=pol,
                         context={"app": app} if app else {},
                         review=bool(review), approved=list(approved or []))
    return out



def tool_cua_workflow(node: str, path: str, action: str = "replay") -> dict:
    """Save-independent workflow helper: show a saved workflow or replay it and compare effects.

    A workflow file carries the steps and the expected effect of each step, with a hash over both.
    `action="show"` returns the steps and expectations; `action="replay"` reruns them and returns
    `ok=false` with a `diverged` list when any step's effect differs. Nothing is sent on "show".
    """
    import gamacua_workflow as _wf

    if (action or "").lower() == "show":
        doc = _wf.load(path)
        return {"ok": True, "name": doc.get("name"), "sha256": doc.get("sha256"),
                "steps": doc.get("steps"), "effects": doc.get("effects")}
    blocked = _require_actions()   # READ_ONLY_DEFAULT_V1: replay salje akcije
    if blocked:
        return blocked
    out = _wf.replay(path, lambda cmd: hc(node, cmd))
    return out


def tool_cua_evidence(requirements: list, observations: list, unresolved: int = 0) -> dict:
    """Offline evidence gate: a task is complete only when every requirement cites a recorded observation.

    `requirements`: [{"id": "r1", "description": "...", "cites": ["obs1"]}]
    `observations`: [{"id": "obs1", "sha": "<hex>", "kind": "screenshot|ocr|uia|command"}]
    `unresolved`: number of actions whose outcome is uncertain (timeouts, interrupted in-flight calls).
    Returns {ok, complete, missing, invalid_citations, unresolved, observations, requirements, ledger_sha256}.
    Pure function: no daemon, no token, no network.
    """
    import gamacua_evidence as _ev
    return _ev.gate(requirements, observations, unresolved=int(unresolved))


# Every tool declares all four hints: OpenAI's directory rejects a tool that leaves any of
# them out, and a host should be able to warn before a click lands on the desktop.
TOOL_ANNOTATIONS = {
    "cua_observe":         {"readOnlyHint": True,  "destructiveHint": False, "idempotentHint": True,  "openWorldHint": True},
    "cua_click_text":      {"readOnlyHint": False, "destructiveHint": True,  "idempotentHint": False, "openWorldHint": True},
    "cua_click_id":        {"readOnlyHint": False, "destructiveHint": True,  "idempotentHint": False, "openWorldHint": True},
    "cua_type":            {"readOnlyHint": False, "destructiveHint": True,  "idempotentHint": False, "openWorldHint": True},
    "cua_click_label":     {"readOnlyHint": False, "destructiveHint": True,  "idempotentHint": False, "openWorldHint": True},
    "cua_tap":             {"readOnlyHint": False, "destructiveHint": True,  "idempotentHint": False, "openWorldHint": True},
    "cua_verify":          {"readOnlyHint": True,  "destructiveHint": False, "idempotentHint": False, "openWorldHint": True},
    "cua_task":            {"readOnlyHint": False, "destructiveHint": True,  "idempotentHint": False, "openWorldHint": True},
    "cua_workflow":        {"readOnlyHint": False, "destructiveHint": True,  "idempotentHint": False, "openWorldHint": True},
    "cua_receipts_tail":   {"readOnlyHint": True,  "destructiveHint": False, "idempotentHint": True,  "openWorldHint": False},
    "cua_receipts_verify": {"readOnlyHint": True,  "destructiveHint": False, "idempotentHint": True,  "openWorldHint": False},
    "cua_evidence":        {"readOnlyHint": True,  "destructiveHint": False, "idempotentHint": True,  "openWorldHint": False},
}


def tool_annotations(name: str):
    hints = TOOL_ANNOTATIONS.get(name)
    if not hints:
        return None
    try:
        from mcp.types import ToolAnnotations
        return ToolAnnotations(**hints)
    except Exception:
        return None


TOOL_SPECS = [
    {"name": "cua_observe", "handler": tool_cua_observe},
    {"name": "cua_click_text", "handler": tool_cua_click_text},
    {"name": "cua_click_id", "handler": tool_cua_click_id},
    {"name": "cua_type", "handler": tool_cua_type},
    {"name": "cua_click_label", "handler": tool_cua_click_label},
    {"name": "cua_tap", "handler": tool_cua_tap},
    {"name": "cua_verify", "handler": tool_cua_verify},
    {"name": "cua_task", "handler": tool_cua_task},
    {"name": "cua_workflow", "handler": tool_cua_workflow},
    {"name": "cua_receipts_tail", "handler": tool_cua_receipts_tail},
    {"name": "cua_receipts_verify", "handler": tool_cua_receipts_verify},
    {"name": "cua_evidence", "handler": tool_cua_evidence},
]


def _server_class():
    """mcp 1.x = FastMCP, mcp 2.x = MCPServer (isti add_tool/list_tools/run ugovor)."""
    try:
        from mcp.server.fastmcp import FastMCP
        return FastMCP, 1
    except Exception:
        from mcp.server.mcpserver import MCPServer
        return MCPServer, 2


def build_server():
    """Napravi MCP instancu; ista funkcija hrani i server i ugovor (bez drifta)."""
    try:
        cls, gen = _server_class()
    except Exception as e:  # pragma: no cover - dependency missing
        raise RuntimeError(f"mcp not available: {e}")
    if gen == 1:
        app = cls("gamacua")
        try:  # serverInfo.version = naša verzija, ne verzija mcp paketa
            app._mcp_server.version = __version__
        except Exception:
            pass
    else:
        app = cls("gamacua", version=__version__)
    for spec in TOOL_SPECS:
        annotations = tool_annotations(spec["name"])
        try:
            app.add_tool(spec["handler"], name=spec["name"], annotations=annotations)
        except TypeError:                      # older SDK: register, then leave hints out
            app.add_tool(spec["handler"], name=spec["name"])
    return app


def _tool_fields(t):
    """mcp 1.x: Tool.inputSchema; mcp 2.x: Tool.input_schema (wire format je isti)."""
    schema = getattr(t, "inputSchema", None)
    if schema is None:
        schema = getattr(t, "input_schema", None)
    return t.name, (t.description or ""), schema


def _strip_titles(obj):
    """Deterministic schema across mcp SDK/Pydantic versions: drop auto-generated title keys."""
    if isinstance(obj, dict):
        return {k: _strip_titles(v) for k, v in obj.items() if k != "title"}
    if isinstance(obj, list):
        return [_strip_titles(x) for x in obj]
    return obj


def build_contract():
    """Toolovi + šeme + verzija, deterministički (iz istog koda koji server izlaže)."""
    app = build_server()
    tools = asyncio.run(app.list_tools())
    items = []
    for t in tools:
        name, desc, schema = _tool_fields(t)
        item = {"name": name, "description": desc, "inputSchema": _strip_titles(schema)}
        hints = TOOL_ANNOTATIONS.get(name)
        if hints:
            item["annotations"] = dict(hints)
        items.append(item)
    canon = json.dumps(items, sort_keys=True, separators=(",", ":")).encode()
    return {
        "$schema": "https://static.modelcontextprotocol.io/schemas/2025-12-11/server.schema.json",
        "contract": f"gamacua/{__version__}",
        "name": "io.github.gamai-io/gamacua",
        "version": __version__,
        "protocolVersion": SUPPORTED_PROTOCOL,
        "transport": "stdio",
        "tools_sha256": hashlib.sha256(canon).hexdigest(),
        "tools": items,
    }


def validate_schema(schema):
    """Minimalna, mrežno nezavisna JSON Schema provjera (bez jsonschema zavisnosti)."""
    errs = []
    if not isinstance(schema, dict):
        return ["schema is not an object"]
    if schema.get("type") != "object":
        errs.append("type must be 'object'")
    props = schema.get("properties")
    if not isinstance(props, dict):
        errs.append("properties must be an object")
        props = {}
    for key, sub in props.items():
        if not isinstance(key, str) or not key:
            errs.append("property name must be a non-empty string")
        if not isinstance(sub, dict) or not isinstance(sub.get("type"), str):
            errs.append(f"property {key!r} has no type")
    req = schema.get("required", [])
    if not isinstance(req, list) or any(not isinstance(x, str) for x in req):
        errs.append("required must be a list of strings")
    else:
        for name in req:
            if name not in props:
                errs.append(f"required property {name!r} not in properties")
    return errs


# --- protocol client (used by --selftest and tests) ---------------------------

class MCPClient:
    """Minimalni stdio JSON-RPC klijent; radi na Linuxu i Windowsu (thread pump)."""

    def __init__(self, cmd=None, env=None, cwd=None):
        cmd = cmd or [sys.executable, "-c", "import gamacua_mcp as m; m.serve()"]
        base = dict(os.environ)
        base["PYTHONPATH"] = os.path.dirname(os.path.abspath(__file__)) + os.pathsep + base.get("PYTHONPATH", "")
        base.pop("GAMA_HC_TOKEN", None)  # selftest nikad ne koristi token
        base["GAMACUA_ALLOW_ACTIONS"] = "0"
        base["GAMACUA_FLEET"] = "http://127.0.0.1:9/fleet"  # nepostojeći port: dokaz da mreža nije potrebna
        if env:
            base.update(env)
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, env=base, cwd=cwd)
        self.q = queue.Queue()
        self._id = 0
        threading.Thread(target=self._pump, args=(self.proc.stdout,), daemon=True).start()

    def _pump(self, stream):
        try:
            for line in iter(stream.readline, b""):
                self.q.put(line)
        except Exception:
            pass

    def send_raw(self, text):
        self.proc.stdin.write(text.encode("utf-8"))
        self.proc.stdin.flush()

    def send(self, method, params=None, notify=False):
        msg = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        if not notify:
            self._id += 1
            msg["id"] = self._id
        self.send_raw(json.dumps(msg) + "\n")
        return None if notify else self._id

    def recv(self, want_id, timeout=20.0):
        deadline = time.time() + timeout
        while True:
            left = deadline - time.time()
            if left <= 0:
                raise TimeoutError(f"no response for id={want_id} in {timeout}s")
            try:
                line = self.q.get(timeout=left)
            except queue.Empty:
                raise TimeoutError(f"no response for id={want_id} in {timeout}s")
            line = line.strip()
            if not line.startswith(b"{"):
                continue
            try:
                msg = json.loads(line.decode("utf-8", "replace"))
            except Exception:
                continue
            if msg.get("id") == want_id:
                return msg

    def initialize(self):
        i = self.send("initialize", {"protocolVersion": SUPPORTED_PROTOCOL, "capabilities": {},
                                     "clientInfo": {"name": "gamacua-selftest", "version": __version__}})
        r = self.recv(i)
        self.send("notifications/initialized", notify=True)
        return r

    def list_tools(self):
        return self.recv(self.send("tools/list", {}))

    def call_tool(self, name, arguments=None):
        return self.recv(self.send("tools/call", {"name": name, "arguments": arguments or {}}))

    def close(self):
        try:
            self.proc.stdin.close()
        except Exception:
            pass
        try:
            self.proc.wait(timeout=5)
        except Exception:
            self.proc.kill()
            try:
                self.proc.wait(timeout=3)
            except Exception:
                pass


def serve():
    build_server().run(transport="stdio")


def protocol_selftest(timeout=40.0):
    """Bez mreže, bez HC daemona, bez tokena: initialize + tools/list + šeme."""
    res = {"ok": False, "tools": 0, "contract": "", "version": __version__}
    client = None
    try:
        contract = build_contract()
        res["contract"] = f"{contract['contract']}#{contract['tools_sha256'][:16]}"
        client = MCPClient()
        init = client.initialize()
        if "error" in init:
            res["err"] = f"initialize failed: {init['error']}"
            return res
        info = init.get("result", {}).get("serverInfo", {})
        if info.get("name") != "gamacua":
            res["err"] = f"unexpected serverInfo: {info}"
            return res
        res["protocolVersion"] = init.get("result", {}).get("protocolVersion")
        listed = client.list_tools()
        if "error" in listed:
            res["err"] = f"tools/list failed: {listed['error']}"
            return res
        tools = listed.get("result", {}).get("tools", [])
        res["tools"] = len(tools)
        by_name = {t.get("name"): t for t in tools}
        expect = {t["name"]: t for t in contract["tools"]}
        if set(by_name) != set(expect):
            res["err"] = f"tool set mismatch: {sorted(set(by_name) ^ set(expect))}"
            return res
        for name, t in by_name.items():
            errs = validate_schema(t.get("inputSchema"))
            if errs:
                res["err"] = f"{name}: " + "; ".join(errs)
                return res
            if _strip_titles(t.get("inputSchema")) != expect[name]["inputSchema"]:
                res["err"] = f"{name}: schema differs from mcp_contract.json"
                return res
        res["ok"] = True
        return res
    except Exception as e:
        res["err"] = f"{type(e).__name__}: {str(e)[:200]}"
        return res
    finally:
        if client is not None:
            client.close()


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--version" in argv or "-V" in argv:
        print(f"gamacua {__version__}")
        return 0
    if "--selftest" in argv:
        r = protocol_selftest()
        print(json.dumps(r, ensure_ascii=False))
        return 0 if r.get("ok") else 1
    if "--selftest-live" in argv:
        i = argv.index("--selftest-live")
        node = argv[i + 1] if len(argv) > i + 1 else "local"
        out = {"token": bool(TOK), "actions_allowed": ALLOW, "node": node}
        out["observe"] = observe(node)
        out["receipts_file"] = str(RECEIPTS)
        print(json.dumps(out, ensure_ascii=False, indent=1)[:4000])
        return 0
    if "--contract" in argv:
        print(json.dumps(build_contract(), ensure_ascii=False, indent=2))
        return 0
    if "--write-contract" in argv:
        i = argv.index("--write-contract")
        path = argv[i + 1] if len(argv) > i + 1 else "mcp_contract.json"
        text = json.dumps(build_contract(), ensure_ascii=False, indent=2) + "\n"
        pathlib.Path(path).write_text(text, encoding="utf-8")
        print(path)
        return 0
    serve()
    return 0


if __name__ == "__main__":
    sys.exit(main())
