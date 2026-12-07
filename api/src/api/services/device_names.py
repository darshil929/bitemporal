"""The name of the device a session was signed in from, read from its browser's User-Agent."""

# Each browser names the browsers it is built on, Edge and Opera naming Chrome and Chrome naming
# Safari, so each is matched before the ones it names.
BROWSERS = (
    ("Edg/", "Edge"),
    ("OPR/", "Opera"),
    ("Firefox/", "Firefox"),
    ("FxiOS/", "Firefox"),
    ("CriOS/", "Chrome"),
    ("Chrome/", "Chrome"),
    ("Safari/", "Safari"),
)
# An iPhone or an iPad names "Mac OS X", and Android and ChromeOS name Linux, so each is matched
# first. An iPad asking for the desktop site sends a Mac's User-Agent and reads as macOS.
SYSTEMS = (
    ("iPhone", "iOS"),
    ("iPad", "iPadOS"),
    ("Android", "Android"),
    ("CrOS", "ChromeOS"),
    ("Windows", "Windows"),
    ("Macintosh", "macOS"),
    ("Linux", "Linux"),
)
UNKNOWN_BROWSER = "Unknown browser"


def _first_named(user_agent: str, names: tuple[tuple[str, str], ...]) -> str | None:
    return next((name for marker, name in names if marker in user_agent), None)


def device_name(user_agent: str | None) -> str:
    """The browser and the system it runs on, such as "Safari on macOS"."""
    agent = user_agent or ""
    browser = _first_named(agent, BROWSERS) or UNKNOWN_BROWSER
    system = _first_named(agent, SYSTEMS)
    return f"{browser} on {system}" if system else browser
