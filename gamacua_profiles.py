"""gamacua_profiles.py — per-model compatibility profiles (GAMA-CUA/1).

Inspired by NVIDIA NOCA v0.0.2 model-compatibility settings: different planners/grounders use
different coordinate spaces, action formats and quirks. A profile is plain data (no I/O, no deps),
so receipts and the router can record which profile produced a point/action.

Coordinate spaces
  * ``image_px``        — pixels in the screenshot the model saw (size = image_size)
  * ``normalized_1000`` — integers 0..1000 relative to screenshot width/height (Qwen3.5/3.6,
                          Sico-GUI convention; execute: x = value / 1000 * width)
  * ``uia_px``          — physical desktop pixels from an accessibility tree (never scaled by a model)

The executor (hc2d) owns screenshot→physical DPI scaling; grounding models always return points in
the screenshot space they observed (coord_space + image_size travel with every point).
"""
from __future__ import annotations

from typing import Any, Dict, Tuple

PROTOCOL_VERSION = "gama-cua/1"

#: Grounding/cascade models that produced our measured ScreenSpot-Pro evidence.
GROUNDING_PROFILES: Dict[str, Dict[str, Any]] = {
    "gama-cascade": {
        "kind": "cascade", "coord_space": "image_px", "output_format": "point_json",
        "resolution": "screenshot", "zoom": "per-branch (27b/32b crops, som, kv8b fallback)",
        "license": "Apache-2.0 (code); composition includes KV-Ground-8B CC-BY-NC-SA (non-commercial)",
        "non_commercial_component": True,
        "evidence": "ScreenSpot-Pro 1,355/1,581 = 85.71 % (text 92.94 %, icon 74.01 %) — thresholds tuned on ScreenSpot-Pro, not held-out",
    },
    "lumi-vl-27b-cua": {
        "kind": "grounder", "coord_space": "image_px", "output_format": "point_json",
        "resolution": "screenshot", "zoom": "none / 50% crop variants",
        "license": "Apache-2.0", "evidence": "full set 1,581: 71.73 % no-zoom / 78.05 % zoom-50 (cua README v1)",
    },
    "lumi-vl-27b-cua-v2": {
        "kind": "grounder", "coord_space": "image_px", "output_format": "point_json",
        "resolution": "screenshot", "zoom": "50% crop",
        "license": "Apache-2.0", "evidence": "card-reported 72.49 % / 78.30 % (v2); +0.44 pp vs v1 is not statistically significant",
    },
    "lumi-vl-8b-cua-hard-v1": {
        "kind": "grounder", "coord_space": "image_px", "output_format": "point_json",
        "resolution": "screenshot", "zoom": "50% crop",
        "license": "Apache-2.0", "evidence": "71.16 % full set with zoom (1125/1581); base tap 67.30 %",
    },
    "indeed-ui-32b": {"kind": "grounder", "coord_space": "image_px", "output_format": "point_json",
                      "license": "Apache-2.0", "evidence": "ScreenSpot-Pro 82.61 % (1306/1581, component)"},
    "indeed-ui-8b": {"kind": "grounder", "coord_space": "image_px", "output_format": "point_json",
                     "license": "Apache-2.0", "evidence": "80.33 % (1270/1581, component)"},
    "kv-ground-8b": {"kind": "grounder", "coord_space": "image_px", "output_format": "point_json",
                     "license": "CC-BY-NC-SA-4.0 (non-commercial)", "non_commercial_component": True,
                     "evidence": "80.20 % (1268/1581, component)"},
    "gui-owl-1-5-32b": {"kind": "grounder", "coord_space": "image_px", "output_format": "point_json",
                        "license": "Apache-2.0", "evidence": "81.09 % (1282/1581, component)"},
    "qwen3.5-27b-stock": {"kind": "grounder", "coord_space": "image_px", "output_format": "point_json",
                          "license": "Apache-2.0", "evidence": "77.48 % (1225/1581, component)"},
}

#: Planner / computer-use agent models (trajectory + action formats; no grounding claim here).
AGENT_PROFILES: Dict[str, Dict[str, Any]] = {
    "qwen3.5-27b": {"kind": "agent", "coord_space": "image_px", "parser": "qwen_tool_call",
                    "action_format": "json_tool_call", "license": "Apache-2.0"},
    "qwen3.5-9b": {"kind": "agent", "coord_space": "normalized_1000", "parser": "qwen_tool_call",
                   "action_format": "xml_tool_call", "license": "Apache-2.0",
                   "note": "Qwen3.5/3.6 screenshot tools use 0..1000 grid on some releases; verify per prompt template"},
    "qwen3.5-35b-a3b": {"kind": "agent", "coord_space": "normalized_1000", "parser": "qwen_tool_call",
                        "action_format": "json_tool_call", "license": "Apache-2.0"},
    "qwen4-35b-a3b": {"kind": "agent", "coord_space": "image_px", "parser": "json_or_xml",
                      "action_format": "json_tool_call", "license": "Apache-2.0"},
    "qwen3.8-27b": {"kind": "agent", "coord_space": "image_px", "parser": "qwen_tool_call",
                    "action_format": "json_tool_call", "license": "Apache-2.0",
                    "evidence": "OSWorld-Verified 84.3 % (model card)"},
    "ui-mate-27b": {"kind": "agent", "coord_space": "image_px", "parser": "ui_mate_parser",
                    "action_format": "computer_use_tool_call", "license": "Apache-2.0",
                    "evidence": "OSWorld-Verified 77.0 % (paper)"},
    "mage-vl-cowork-4b": {"kind": "agent", "coord_space": "image_px", "parser": "mage_cowork",
                          "action_format": "hybrid_gui_code", "license": "Apache-2.0",
                          "evidence": "OSWorld-Verified 66.0 % (card)"},
    "sico-gui-4b": {"kind": "agent", "coord_space": "normalized_1000", "parser": "xml_tool_call",
                    "action_format": "xml_json_action", "license": "MIT",
                    "note": "Android; 0..1000 coordinates; model-family 0.8B/2B/4B/9B"},
    "holo3-35b-a3b": {"kind": "agent", "coord_space": "image_px", "parser": "holo",
                      "action_format": "json_tool_call", "license": "Apache-2.0"},
    "holo4-27b": {"kind": "agent", "coord_space": "image_px", "parser": "holo",
                  "action_format": "json_tool_call", "license": "CC-BY-NC-4.0 (non-commercial)"},
    "agent-venus-35ba3b": {"kind": "agent", "coord_space": "image_px", "parser": "tool_call",
                           "action_format": "json_tool_call", "license": "Apache-2.0"},
}

PROFILES: Dict[str, Dict[str, Any]] = {**GROUNDING_PROFILES, **AGENT_PROFILES}


def profile_for(model_id: str) -> Dict[str, Any]:
    """Return a copy of the profile; unknown ids get an explicit generic profile (never silent)."""
    if model_id in PROFILES:
        return dict(PROFILES[model_id], model_id=model_id, known=True)
    return {"model_id": model_id, "kind": "unknown", "known": False,
            "coord_space": "image_px", "output_format": "point_json",
            "license": "unknown", "note": "unregistered model: defaulting to image_px; register a profile"}


def to_image_px(model_id: str, x: float, y: float, width: int, height: int) -> Tuple[float, float]:
    """Convert a model's point to screenshot pixels using its profile's coord_space."""
    if width <= 0 or height <= 0:
        raise ValueError("image size must be positive")
    prof = profile_for(model_id)
    cs = prof.get("coord_space")
    if cs == "normalized_1000":
        return (float(x) / 1000.0 * width, float(y) / 1000.0 * height)
    if cs in ("image_px", "uia_px"):
        return (float(x), float(y))
    raise ValueError("unknown coord_space %r for %s" % (cs, model_id))


def to_normalized_1000(x: float, y: float, width: int, height: int) -> Tuple[int, int]:
    """Screenshot pixels -> 0..1000 grid (for comparing with normalized-1000 models)."""
    if width <= 0 or height <= 0:
        raise ValueError("image size must be positive")
    return int(round(float(x) / float(width) * 1000.0)), int(round(float(y) / float(height) * 1000.0))


def in_bounds(x: float, y: float, width: int, height: int, tol: float = 1.0) -> bool:
    """Point is inside the screenshot (with tolerance) after to_image_px."""
    return -tol <= x <= width + tol and -tol <= y <= height + tol
