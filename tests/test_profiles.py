"""Model profiles: coordinate spaces and licenses are data, never assumptions."""
import pytest

import gamacua_profiles as P


def test_protocol_version_present():
    assert P.PROTOCOL_VERSION == "gama-cua/1"


def test_cascade_profile_is_non_commercial_flagged():
    prof = P.profile_for("gama-cascade")
    assert prof["coord_space"] == "image_px"
    assert prof["non_commercial_component"] is True
    assert "85.71" in prof["evidence"]


def test_lumi_8b_profile_returns_image_px():
    assert P.to_image_px("lumi-vl-8b-cua-hard-v1", 100, 200, 1920, 1080) == (100.0, 200.0)


def test_normalized_1000_scales_to_image_px():
    # Sico-GUI / Qwen3.5-grid convention: 500,500 is the center of the screenshot
    x, y = P.to_image_px("qwen3.5-9b", 500, 500, 1920, 1080)
    assert (x, y) == (960.0, 540.0)
    assert P.to_image_px("sico-gui-4b", 1000, 1000, 800, 600) == (800.0, 600.0)


def test_roundtrip_normalized_1000():
    nx, ny = P.to_normalized_1000(960, 540, 1920, 1080)
    assert (nx, ny) == (500, 500)


def test_unknown_model_is_explicit_not_silent():
    prof = P.profile_for("no-such-model")
    assert prof["known"] is False
    assert prof["license"] == "unknown"
    assert P.to_image_px("no-such-model", 10, 20, 100, 100) == (10.0, 20.0)


def test_zero_image_size_is_rejected():
    with pytest.raises(ValueError):
        P.to_image_px("gama-cascade", 1, 1, 0, 100)
    with pytest.raises(ValueError):
        P.to_normalized_1000(1, 1, 100, 0)


def test_bounds_check():
    assert P.in_bounds(50, 50, 100, 100) is True
    assert P.in_bounds(-2, 50, 100, 100) is False
    assert P.in_bounds(100.5, 100.5, 100, 100) is True  # tolerance 1px
