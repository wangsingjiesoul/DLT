"""Public page routes and assets, shared by the HTTP server and release builder."""

from pathlib import Path
from urllib.parse import unquote

# Each public route serves only the named files from the module's web directory.
ROUTES = {"home": "/", "dlt": "/dlt/", "gold": "/gold/", "fluxword": "/flux-word/", "fluxexam": "/flux-exam/"}
ASSETS = {
    "home": ("app.js", "style.css", "favicon.svg"),
    "dlt": ("styles.css", "app.js", "journal.js", "admin.js"),
    "gold": ("styles.css", "gold.js", "gold-history.js"),
    "fluxexam": (
        "landing/portal.css", "account/portal.js",
        "landing/river.png",
        "admin/operations.js", "mock/recovery.js", "mock/mock.js", "dashboard/report.js", "dashboard/study.css",
        "app.js", "training.js", "essay-storage.js", "essay-drafts.js", "choice-training.js", "history.js", "round-storage.js", "round-recovery.js", "study-plan.js",
        "style.css", "training.css", "study-plan.css", "icons.svg",
    ),
}
REDIRECTS = {route.rstrip("/"): route for route in ROUTES.values() if route != "/"}
REDIRECTS.update({"/gold.html": ROUTES["gold"], "/dlt/gold.html": ROUTES["gold"]})


def _public_paths() -> dict[str, str]:
    paths = {"/home/index.html": "modules/home/web/index.html"}
    for module, route in ROUTES.items():
        directory = f"modules/{module}/web/"
        paths[route] = paths[route + "index.html"] = directory + "index.html"
        prefix = "/home/" if module == "home" else route
        for asset in ASSETS.get(module, ()):
            paths[prefix + asset] = directory + asset
    for asset in ("favicon.ico", "favicon.svg", "base.css"):
        for prefix in ("/", "/gold/", "/dlt/"):
            paths[prefix + asset] = "server/web/" + asset
    # Old bookmarks and the admin UI still request scripts at the root.
    for asset in ASSETS["dlt"]:
        paths["/" + asset] = paths["/dlt/" + asset]
    for asset in ("gold.js", "gold-history.js"):
        paths["/" + asset] = paths["/gold/" + asset]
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
        relative = "modules/fluxword/web/" + path.removeprefix("/flux-word/")
    if not relative:
        return None
    candidate = (web_root / relative).resolve()
    public_dir = web_root / relative.split("/web/")[0] / "web"
    if (candidate.is_relative_to(public_dir.resolve()) and candidate.is_relative_to(web_root.resolve())
            and candidate.is_file()):
        return candidate
    return None
