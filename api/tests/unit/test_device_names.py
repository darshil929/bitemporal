"""The device a session was signed in from, named from its browser's User-Agent."""

import pytest

from api.services.device_names import device_name

MAC = "Macintosh; Intel Mac OS X 10_15_7"
WINDOWS = "Windows NT 10.0; Win64; x64"
IPHONE = "iPhone; CPU iPhone OS 18_6 like Mac OS X"
IPAD = "iPad; CPU OS 18_6 like Mac OS X"
WEBKIT = "AppleWebKit/605.1.15 (KHTML, like Gecko)"
BLINK = "AppleWebKit/537.36 (KHTML, like Gecko)"
CHROME = "Chrome/142.0.0.0 Safari/537.36"
MOBILE = "Mobile/15E148 Safari/604.1"


@pytest.mark.parametrize(
    ("user_agent", "name"),
    [
        (f"Mozilla/5.0 ({MAC}) {WEBKIT} Version/27.2 Safari/605.1.15", "Safari on macOS"),
        (f"Mozilla/5.0 ({WINDOWS}) {BLINK} {CHROME}", "Chrome on Windows"),
        (f"Mozilla/5.0 ({WINDOWS}) {BLINK} {CHROME} Edg/142.0.0.0", "Edge on Windows"),
        (f"Mozilla/5.0 ({MAC}) {BLINK} {CHROME} OPR/124.0.0.0", "Opera on macOS"),
        (
            "Mozilla/5.0 (X11; Ubuntu; Linux x86_64; rv:145.0) Gecko/20100101 Firefox/145.0",
            "Firefox on Linux",
        ),
        (f"Mozilla/5.0 ({IPHONE}) {WEBKIT} Version/18.6 {MOBILE}", "Safari on iOS"),
        (f"Mozilla/5.0 ({IPHONE}) {WEBKIT} CriOS/142.0.0.0 {MOBILE}", "Chrome on iOS"),
        (f"Mozilla/5.0 ({IPAD}) {WEBKIT} FxiOS/145.0 {MOBILE}", "Firefox on iPadOS"),
        (
            f"Mozilla/5.0 (Linux; Android 10; K) {BLINK} Chrome/142.0.0.0 Mobile Safari/537.36",
            "Chrome on Android",
        ),
        (f"Mozilla/5.0 (X11; CrOS x86_64 14541.0.0) {BLINK} {CHROME}", "Chrome on ChromeOS"),
        ("curl/8.7.1", "Unknown browser"),
        ("", "Unknown browser"),
        (None, "Unknown browser"),
    ],
)
def test_a_device_is_named_by_its_browser_and_system(user_agent: str | None, name: str) -> None:
    assert device_name(user_agent) == name
