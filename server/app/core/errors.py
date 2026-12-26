"""The base for errors that Lumi raises on purpose."""


class LumiError(Exception):
    """An error whose message we wrote ourselves, so it is safe to show and log."""
