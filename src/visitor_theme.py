"""
visitor_theme.py: a separate light/dark choice for every visitor.

The problem: Streamlit's theme lives in the SERVER's settings, so changing it there changes it for
everyone who has the page open. That's fine on your own computer, but not on a public website.

The fix: at the start of each run Streamlit sends every browser a "new session" message that includes
the theme. We let Streamlit build that message as usual, then fill in the colours that THIS visitor
chose, just before it's sent. Nobody else's message is touched.

This uses a private part of Streamlit (there's no official way yet), which is why requirements.txt pins
the exact version. If a future version changes that part, install() returns False and the app still
works: our own colours switch, and only Streamlit's own widgets stay dark.
"""
from __future__ import annotations

from streamlit.proto.NewSession_pb2 import CustomThemeConfig
from streamlit.runtime import app_session
from streamlit.runtime.scriptrunner import get_script_run_ctx

_MAX_REMEMBERED = 5000       # forget the oldest visitors after this many, so memory can't grow forever
_choices: dict[str, dict] = {}   # Streamlit session id → {"mode": "light", "colors": {...}}


def choose(mode: str, colors: dict[str, str]):
    """Remember this visitor's theme. Call st.rerun() afterwards: the theme is sent when a run starts."""
    ctx = get_script_run_ctx()
    if ctx is None:          # not running inside Streamlit (e.g. a plain Python test)
        return
    _choices.pop(ctx.session_id, None)
    _choices[ctx.session_id] = {"mode": mode, "colors": colors}
    while len(_choices) > _MAX_REMEMBERED:
        _choices.pop(next(iter(_choices)))


def paint(theme_msg, session_id: str):
    """Write one visitor's colours into the theme part of a "new session" message."""
    choice = _choices.get(session_id)
    if not choice:
        return               # no choice made: keep the default from .streamlit/config.toml
    theme_msg.base = (CustomThemeConfig.BaseTheme.LIGHT if choice["mode"] == "light"
                      else CustomThemeConfig.BaseTheme.DARK)
    for field, color in choice["colors"].items():
        setattr(theme_msg, field, color)


def install() -> bool:
    """Hook paint() into Streamlit. Safe to call on every run: it only installs once."""
    original = getattr(app_session.AppSession, "_create_new_session_message", None)
    if original is None:
        return False
    if getattr(original, "_mri_theme", False):
        return True

    def with_visitor_theme(self, *args, **kwargs):
        msg = original(self, *args, **kwargs)
        try:
            paint(msg.new_session.custom_theme, self.id)
        except Exception:    # colours must never stop the page from loading
            pass
        return msg

    with_visitor_theme._mri_theme = True
    app_session.AppSession._create_new_session_message = with_visitor_theme
    return True
