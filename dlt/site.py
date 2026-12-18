"""Public page routes and assets, shared by the HTTP server and release builder."""

from pathlib import Path
from urllib.parse import unquote

# A page owns its route, HTML and static dependencies. FluxWord assets are
# versioned by the upstream build and checked against source-manifest.json.
PAGES = {
    "home": ("/", "home/index.html", ("home/app.js", "home/style.css", "home/favicon.svg")),
    "dlt": ("/dlt/", "index.html", ("styles.css", "app.js", "journal.js", "admin.js", "favicon.svg", "favicon.ico")),
    "gold": ("/gold/", "gold.html", ("styles.css", "gold.js", "gold-history.js", "favicon.svg", "favicon.ico")),
    "fluxword": ("/flux-word/", "flux-word/index.html", ()),
    "fluxexam": ("/flux-exam/", "flux-exam/index.html", (
        "app.js", "training.js", "study-plan.js", "style.css", "training.css", "study-plan.css", "icons.svg",
    )),
}
ROUTES = {key: page[0] for key, page in PAGES.items()}
REDIRECTS = {route.rstrip("/"): route for route in ROUTES.values() if route != "/"}
REDIRECTS.update({"/gold.html": ROUTES["gold"], "/dlt/gold.html": ROUTES["gold"]})


def _public_paths() -> dict[str, str]:
    paths = {"/home/index.html": "home/index.html"}
    for route, page, assets in PAGES.values():
        paths[route] = paths[route + "index.html"] = page
        for asset in assets:
            relative = (Path(page).parent / asset).as_posix()
            if route == "/":
                relative = asset
            paths[route + asset] = relative
            # Existing bookmarks and the administration page use root assets.
            if "/" not in relative:
                paths["/" + asset] = relative
    return paths


PUBLIC_PATHS = _public_paths()


def security_headers(*, fluxword: bool = False) -> list[tuple[str, str]]:
    """返回每个响应都要携带的浏览器安全头。"""
    policy = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'none'"
    if fluxword:
        policy = "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com; img-src 'self' data: blob:; media-src 'self' blob:; connect-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'self'; form-action 'self'"
    return [
        ("Content-Security-Policy", policy),
        ("X-Content-Type-Options", "nosniff"),
        ("X-Frame-Options", "DENY"),
        ("Referrer-Policy", "no-referrer"),
        ("Permissions-Policy", "camera=(), microphone=(), geolocation=()"),
        ("Cache-Control", "no-store"),
    ]


def resolve_static_path(web_root: Path, request_path: str) -> Path | None:
    path = unquote(request_path).split("?", 1)[0]
    if "\\" in path or "\x00" in path or any(part in {".", ".."} for part in path.split("/")):
        return None
    relative = PUBLIC_PATHS.get(path)
    if path.startswith(("/flux-word/assets/", "/flux-word/icons/")):
        relative = path.lstrip("/")
    if not relative:
        return None
    candidate = (web_root / relative).resolve()
    if candidate.is_relative_to(web_root.resolve()) and candidate.is_file():
        return candidate
    return None
