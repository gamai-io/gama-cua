"""Dozvole: fail-closed, po verbu, po aplikaciji, i loop guard."""
import gamacua_guard as guard


def test_shell_and_run_are_denied_by_default():
    p = guard.Policy()
    assert p.check({"verb": "shell", "cmd": "rm -rf /"})["reason"] == "verb_denied"
    assert p.check({"verb": "run", "cmd": "notepad"})["reason"] == "verb_denied"
    assert p.check({"verb": "type", "text": "x"})["allow"] is True


def test_allow_verbs_is_a_whitelist_when_given():
    p = guard.Policy(allow_verbs=["observe", "type"])
    assert p.check({"verb": "observe"})["allow"] is True
    assert p.check({"verb": "click_text", "text": "x"})["reason"] == "verb_not_allowed"


def test_app_denylist_blocks_terminal_and_browser():
    p = guard.Policy(deny_apps=["windowsterminal.exe", "chrome.exe"])
    assert p.check({"verb": "type", "text": "x"}, {"app": "WindowsTerminal.exe"})["reason"] == "app_denied"
    assert p.check({"verb": "type", "text": "x"}, {"app": "notepad.exe"})["allow"] is True


def test_app_allowlist_limits_to_listed_apps():
    p = guard.Policy(allow_apps=["notepad.exe"])
    assert p.check({"verb": "type", "text": "x"}, {"app": "notepad.exe"})["allow"] is True
    assert p.check({"verb": "type", "text": "x"}, {"app": "chrome.exe"})["reason"] == "app_not_allowed"


def test_same_step_three_times_is_stopped():
    p = guard.Policy(max_repeat=3)
    step = {"verb": "key", "combo": "Tab"}
    assert p.check(step)["allow"] is True
    assert p.check(step)["allow"] is True
    assert p.check(step)["reason"] == "repeated_action"


def test_different_steps_do_not_trigger_loop_guard():
    p = guard.Policy(max_repeat=3)
    for i in range(6):
        assert p.check({"verb": "type", "text": "a" * (i + 1)})["allow"] is True


def test_risk_does_not_change_the_key():
    """Isti korak sa drugacijim risk poljem je i dalje isti korak (ne zaobilazi loop guard)."""
    p = guard.Policy(max_repeat=2)
    p.check({"verb": "tap", "x": 1, "y": 2, "risk": "low"})
    assert p.check({"verb": "tap", "x": 1, "y": 2, "risk": "high"})["reason"] == "repeated_action"


def test_read_verbs_do_not_change_state():
    p = guard.Policy()
    assert p.would_change_state({"verb": "observe"}) is False
    assert p.would_change_state({"verb": "type"}) is True


def test_allow_apps_fails_closed_when_app_is_unknown():
    """FAIL_CLOSED_V1: prazan app ne smije zaobići allow_apps."""
    p = guard.Policy(allow_apps=["notepad.exe"])
    r = p.check({"verb": "type", "text": "x"}, {})
    assert r["allow"] is False and r["reason"] == "app_not_allowed"
