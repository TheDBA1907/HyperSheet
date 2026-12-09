"""Simple password gate for visitors coming from outside the home network.

Requests that arrive through the Cloudflare tunnel (they carry the
Cf-Connecting-IP header) or from a non-private address must log in once
with the shared password. Home network (LAN) requests stay open as before.

The password lives in backend/.access_password (not in git). Change it by
editing that file and restarting the service; old logins stop working.
"""
import asyncio
import hashlib
import hmac
import html
import ipaddress
import secrets
from pathlib import Path

from fastapi import Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

ROOT = Path(__file__).resolve().parents[1]
PASSWORD_FILE = ROOT / ".access_password"
SECRET_FILE = ROOT / ".access_secret"
COOKIE = "hs_access"
MAX_AGE = 30 * 24 * 3600
OPEN_PATHS = {"/login", "/health"}


def _read_or_create(path: Path, make) -> str:
    if not path.exists():
        path.write_text(make() + "\n")
        path.chmod(0o600)
    return path.read_text().strip()


def _new_password() -> str:
    alphabet = "abcdefghjkmnpqrstuvwxyz23456789"
    return "-".join("".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(3))


def _token() -> str:
    password = _read_or_create(PASSWORD_FILE, _new_password)
    secret = _read_or_create(SECRET_FILE, lambda: secrets.token_hex(32))
    return hmac.new(secret.encode(), password.encode(), hashlib.sha256).hexdigest()


def _is_outside(request: Request) -> bool:
    if "cf-connecting-ip" in request.headers:
        return True
    host = request.client.host if request.client else ""
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return True
    return not (ip.is_private or ip.is_loopback)


def _logged_in(request: Request) -> bool:
    return hmac.compare_digest(request.cookies.get(COOKIE, ""), _token())


LOGIN_PAGE = """<!DOCTYPE html>
<html lang="tr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>HyperSheet - Giriş</title>
<style>
body{{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;
font-family:system-ui,sans-serif;background:#f4f6f8;color:#1f2933}}
form{{background:#fff;padding:32px;border-radius:12px;box-shadow:0 4px 20px rgba(0,0,0,.08);width:300px}}
h1{{margin:0 0 20px;font-size:22px}}
input{{width:100%;box-sizing:border-box;padding:10px;font-size:16px;border:1px solid #ccd;border-radius:6px}}
button{{margin-top:14px;width:100%;padding:10px;font-size:16px;border:0;border-radius:6px;background:#2563eb;color:#fff;cursor:pointer}}
.err{{color:#c0392b;margin:0 0 12px}}
</style></head><body>
<form method="post" action="/login">
<h1>HyperSheet</h1>
{error}
<input type="password" name="password" placeholder="Şifre" autofocus required>
<input type="hidden" name="next" value="{next}">
<button type="submit">Giriş</button>
</form></body></html>"""


def _safe_next(value: str) -> str:
    return value if value.startswith("/") and not value.startswith("//") else "/"


def login_page(next_url: str = "/", error: bool = False) -> HTMLResponse:
    msg = '<p class="err">Şifre yanlış.</p>' if error else ""
    return HTMLResponse(
        LOGIN_PAGE.format(error=msg, next=html.escape(_safe_next(next_url), quote=True)),
        status_code=401 if error else 200,
    )


async def gate(request: Request, call_next):
    path = request.url.path
    if path in OPEN_PATHS or not _is_outside(request) or _logged_in(request):
        return await call_next(request)
    if request.method == "GET" and request.headers.get("accept", "").startswith("text/html"):
        target = path + (f"?{request.url.query}" if request.url.query else "")
        return RedirectResponse(f"/login?next={target}", status_code=303)
    return Response("Giriş gerekli", status_code=401)


async def login_get(request: Request, next: str = "/"):
    return login_page(next)


async def login_post(request: Request):
    form = await request.form()
    given = str(form.get("password", "")).strip()
    next_url = _safe_next(str(form.get("next", "/")))
    password = _read_or_create(PASSWORD_FILE, _new_password)
    if not hmac.compare_digest(given.encode(), password.encode()):
        await asyncio.sleep(1.5)  # slow down guessing
        return login_page(next_url, error=True)
    resp = RedirectResponse(next_url, status_code=303)
    secure = request.headers.get("x-forwarded-proto") == "https" or "cf-connecting-ip" in request.headers
    resp.set_cookie(COOKIE, _token(), max_age=MAX_AGE, httponly=True, samesite="lax", secure=secure)
    return resp
