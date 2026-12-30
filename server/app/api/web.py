"""Serves the screens, so that one program and one address are enough.

The build of the client lies in `app/web` in the package, or in `client/dist` beside the server.
"""

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from starlette.exceptions import HTTPException

PLACES = (
    Path(__file__).parent.parent / "web",
    Path(__file__).parent.parent.parent.parent / "client" / "dist",
)
FOR_ALWAYS = "public, max-age=31536000, immutable"
"""The names of these files change with their content."""


def find_web() -> Path | None:
    return next((place for place in PLACES if (place / "index.html").is_file()), None)


def serve_web(app: FastAPI, folder: Path) -> None:
    """Add this last. It answers every address that nobody else knows."""
    root = folder.resolve()

    @app.get("/{path:path}", include_in_schema=False)
    async def page(path: str) -> FileResponse:
        # Look at the words first. Windows would call another computer only to look at an address
        # such as //name/folder, and could show it who the user is.
        if path.startswith(("api/", "/")) or any(sign in path for sign in ("\\", ":", "..")):
            raise HTTPException(404)
        file = (root / path).resolve()
        if not file.is_relative_to(root):
            raise HTTPException(404)
        is_page = not file.is_file()
        if is_page:
            if "." in file.name:  # A file that is not there. A screen has no dot in its address.
                raise HTTPException(404)
            file = root / "index.html"
        is_fixed = file.parent.name == "assets"
        return FileResponse(
            file,
            headers={
                "Cache-Control": FOR_ALWAYS if is_fixed else "no-cache",
                "X-Content-Type-Options": "nosniff",
                "X-Frame-Options": "DENY",
                "Referrer-Policy": "no-referrer",
            },
        )
