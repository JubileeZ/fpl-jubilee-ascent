import os
import base64
import hashlib
import json
import shutil
import time
import logging
import subprocess
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from playwright.async_api import async_playwright

logger = logging.getLogger(__name__)

# Walk up from this file's directory clients/fpl_auth.py to project root
PROJECT_ROOT = Path(__file__).resolve().parents[1]
TOKEN_CACHE_PATH = PROJECT_ROOT / "data" / "session_token.json"


def _read_fpl_credentials() -> tuple[str, str]:
    email = (os.getenv("FPL_EMAIL") or "").strip()
    password = os.getenv("FPL_PASSWORD") or ""
    return email, password


def _is_missing_browser_error(exc: Exception) -> bool:
    msg = str(exc)
    return "Executable doesn't exist" in msg or "playwright install" in msg


def _playwright_browser_roots() -> list[Path]:
    candidates: list[Path] = []
    pw_path = (os.getenv("PLAYWRIGHT_BROWSERS_PATH") or "").strip()
    if pw_path and pw_path != "0":
        candidates.append(Path(pw_path))
    try:
        home = Path.home()
    except RuntimeError:
        home = None
    if home is not None:
        candidates.extend([
            home / ".cache" / "ms-playwright",
            home / "Library" / "Caches" / "ms-playwright",
        ])
    local_app_data = (os.getenv("LOCALAPPDATA") or "").strip()
    if local_app_data:
        candidates.append(Path(local_app_data) / "ms-playwright")

    roots: list[Path] = []
    seen: set[Path] = set()
    for root in candidates:
        if not root.is_dir():
            continue
        resolved = root.resolve()
        if resolved not in seen:
            seen.add(resolved)
            roots.append(root)
    return roots


def _extract_revision(path: Path) -> int:
    for part in path.parts:
        if part.startswith(("chromium_headless_shell-", "chromium-")):
            suffix = part.split("-", 1)[1]
            if suffix.isdigit():
                return int(suffix)
    return -1


def _discover_playwright_chromium_executables() -> list[str]:
    patterns = (
        "chromium_headless_shell-*/chrome-headless-shell-*/chrome-headless-shell",
        "chromium_headless_shell-*/chrome-headless-shell-*/chrome-headless-shell.exe",
        "chromium-*/chrome-*/chrome",
        "chromium-*/chrome-*/chrome.exe",
        "chromium-*/chrome-mac*/Chromium.app/Contents/MacOS/Chromium",
        "chromium-*/chrome-mac*/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing",
    )
    matches: list[Path] = []
    for root in _playwright_browser_roots():
        for pattern in patterns:
            matches.extend(p for p in root.glob(pattern) if p.is_file())
    matches.sort(key=lambda p: (_extract_revision(p), str(p)), reverse=True)
    return [str(p) for p in matches]


def _discover_fallback_chromium_executables() -> list[str]:
    raw_candidates: list[str] = []
    for env_key in ("CHROME_EXECUTABLE", "CHROME_PATH"):
        raw = (os.getenv(env_key) or "").strip()
        if raw:
            raw_candidates.append(raw)
    for binary in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome"):
        found = shutil.which(binary)
        if found:
            raw_candidates.append(found)
    raw_candidates.extend(_discover_playwright_chromium_executables())

    deduped: list[str] = []
    seen: set[Path] = set()
    for raw in raw_candidates:
        path = Path(raw)
        if not path.is_file():
            continue
        resolved = path.resolve()
        if resolved not in seen:
            seen.add(resolved)
            deduped.append(str(path))
    return deduped


async def _launch_chromium(playwright: Any, **launch_options: Any) -> Any:
    explicit = (os.getenv("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH") or "").strip()
    if explicit:
        explicit_path = Path(explicit)
        if not explicit_path.is_file():
            raise FileNotFoundError(f"PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH does not exist: {explicit_path}")
        logger.info("Launching Playwright Chromium via PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH: %s", explicit_path)
        return await playwright.chromium.launch(headless=True, executable_path=str(explicit_path), **launch_options)

    try:
        return await playwright.chromium.launch(headless=True, **launch_options)
    except Exception as primary_exc:
        if not _is_missing_browser_error(primary_exc):
            raise
        logger.warning("Default Playwright Chromium binary missing; searching fallback browser executables...")
        for candidate in _discover_fallback_chromium_executables():
            try:
                logger.info("Launching Playwright Chromium fallback executable: %s", candidate)
                return await playwright.chromium.launch(headless=True, executable_path=candidate, **launch_options)
            except Exception as exc:
                logger.warning("Fallback Chromium launch failed for %s: %s", candidate, exc)
        try:
            logger.info("Launching Playwright Chromium via system channel='chrome'...")
            return await playwright.chromium.launch(headless=True, channel="chrome", **launch_options)
        except Exception as exc:
            logger.warning("Fallback Chromium launch failed for channel='chrome': %s", exc)
        raise primary_exc


def is_jwt_expired(token: str) -> bool:
    """Check if the JWT token is expired or close to expiring (within a 5-minute window)."""
    try:
        parts = token.split(".")
        if len(parts) != 3:
            return True
        payload_b64 = parts[1]
        # Pad payload if necessary for base64 decoding
        payload_b64 += "=" * (4 - len(payload_b64) % 4)
        payload_json = base64.b64decode(payload_b64).decode("utf-8")
        payload = json.loads(payload_json)
        exp = payload.get("exp", 0)
        # Check if expired (with a 5-minute safety buffer)
        return time.time() > (exp - 300)
    except Exception as e:
        logger.warning(f"Error checking token expiration: {e}")
        return True


def _chromium_ca_options(ca_path: str) -> dict[str, Any]:
    ca = Path(ca_path).expanduser().resolve(strict=True)
    if not ca.is_file():
        raise ValueError("FPL_PLAYWRIGHT_CA_CERT must point to a PEM certificate file.")
    public_key = subprocess.run(
        ["openssl", "x509", "-in", str(ca), "-pubkey", "-noout"],
        capture_output=True, check=True, timeout=10,
    ).stdout
    spki = subprocess.run(
        ["openssl", "pkey", "-pubin", "-outform", "DER"],
        input=public_key, capture_output=True, check=True, timeout=10,
    ).stdout
    pin = base64.b64encode(hashlib.sha256(spki).digest()).decode("ascii")
    return {"args": [f"--ignore-certificate-errors-spki-list={pin}"], "timeout": 15000}


@asynccontextmanager
async def _login_browser_context(playwright: Any, **options: Any):
    ca_path = os.getenv("FPL_PLAYWRIGHT_CA_CERT", "").strip()
    browser_mode = os.getenv("FPL_PLAYWRIGHT_BROWSER", "").strip()
    if browser_mode not in {"", "chromium", "firefox"}:
        raise ValueError("FPL_PLAYWRIGHT_BROWSER must be chromium or firefox.")
    if browser_mode == "firefox" and not ca_path:
        raise ValueError("FPL_PLAYWRIGHT_BROWSER=firefox requires FPL_PLAYWRIGHT_CA_CERT.")
    if not ca_path or browser_mode == "chromium":
        launch_options = _chromium_ca_options(ca_path) if ca_path else {}
        browser = await _launch_chromium(playwright, **launch_options)
        try:
            yield await browser.new_context(**options)
        finally:
            await browser.close()
        return

    ca = Path(ca_path).expanduser().resolve(strict=True)
    certutil = shutil.which("certutil")
    if not certutil:
        raise RuntimeError("FPL_PLAYWRIGHT_CA_CERT requires NSS certutil.")

    with tempfile.TemporaryDirectory(prefix="fpl-firefox-") as profile:
        database = f"sql:{profile}"
        subprocess.run([certutil, "-N", "--empty-password", "-d", database], check=True)
        subprocess.run(
            [certutil, "-A", "-d", database, "-n", "FPL login CA", "-t", "C,,", "-i", str(ca)],
            check=True,
        )
        context = await playwright.firefox.launch_persistent_context(
            profile, headless=True, **options,
        )
        try:
            yield context
        finally:
            await context.close()


async def async_login() -> str:
    """Automate login via Playwright to retrieve the x-api-authorization JWT token."""
    email, password = _read_fpl_credentials()

    if not email or not password.strip():
        raise ValueError("FPL_EMAIL and FPL_PASSWORD must be set as environment variables or in .env.")

    logger.info("Initializing Playwright browser login (headless=True)...")
    async with async_playwright() as p:
        options = {"viewport": {"width": 1280, "height": 720}}
        if not os.getenv("FPL_PLAYWRIGHT_CA_CERT", "").strip() or os.getenv("FPL_PLAYWRIGHT_BROWSER", "").strip() == "chromium":
            options["user_agent"] = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        async with _login_browser_context(p, **options) as context:
            page = await context.new_page()

            found_auth = None
            async def handle_request(request):
                nonlocal found_auth
                url = urlsplit(request.url)
                if url.scheme == "https" and url.hostname == "fantasy.premierleague.com" and url.path.startswith("/api/"):
                    try:
                        headers = await request.all_headers()
                        auth = headers.get("x-api-authorization") or headers.get("X-Api-Authorization")
                        if auth:
                            logger.info("x-api-authorization header captured!")
                            found_auth = auth.replace("Bearer ", "").strip()
                    except Exception:
                        pass

            page.on("request", handle_request)

            async def purge_onetrust():
                try:
                    accept_btn = page.locator('#onetrust-accept-btn-handler, button:has-text("Accept All Cookies")').first
                    if await accept_btn.is_visible():
                        await accept_btn.click(force=True)
                        await page.wait_for_timeout(500)
                except Exception:
                    pass
                try:
                    await page.evaluate("""() => {
                        const ids = ['onetrust-consent-sdk', 'onetrust-banner-sdk', 'onetrust-policy-text'];
                        ids.forEach(id => { const el = document.getElementById(id); if (el) el.remove(); });
                        document.querySelectorAll('.onetrust-pc-dark-filter, .onetrust-banner-options').forEach(el => el.remove());
                    }""")
                except Exception:
                    pass

            logger.info("Navigating to fantasy.premierleague.com...")
            await page.goto("https://fantasy.premierleague.com/en/", wait_until="domcontentloaded")
            await page.wait_for_timeout(1000)
            await purge_onetrust()

            # Click 'Log in' button
            logger.info("Clicking Log in button...")
            login_btn = page.locator('button:has-text("Log in"), a:has-text("Log in")').first
            await login_btn.click(force=True)

            # Wait for redirect to account.premierleague.com
            logger.info("Waiting for account.premierleague.com authorization page...")
            await page.wait_for_url("**/account.premierleague.com/**", wait_until="domcontentloaded", timeout=15000)
            await page.wait_for_timeout(1000)
            await purge_onetrust()

            # Ensure 'Sign In' tab is active
            try:
                signin_tab = page.locator('button:has-text("Sign In"), div:has-text("Sign In")').first
                if await signin_tab.is_visible():
                    await signin_tab.click(force=True)
                    await page.wait_for_timeout(500)
            except Exception:
                pass

            # Fill credentials
            logger.info("Filling credentials...")
            await page.locator("#username").wait_for(state="visible", timeout=10000)
            login_url = urlsplit(page.url)
            if login_url.scheme != "https" or login_url.hostname != "account.premierleague.com":
                raise RuntimeError("FPL login redirected away from the Premier League account site.")
            await page.locator("#username").fill(email)
            await page.locator("#password").fill(password)
            await page.wait_for_timeout(500)

            # Submit form via Enter key on password input
            logger.info("Submitting login form via Enter key...")
            await page.locator("#password").press("Enter")

            await page.wait_for_timeout(2000)
            # Check for credential errors on page
            body_text = await page.locator("body").inner_text()
            if "Invalid username and/or password" in body_text:
                raise ValueError("FPL login failed: Invalid username and/or password in environment configuration.")

            # Wait for redirect back to fantasy domain
            logger.info("Waiting for redirect back to fantasy.premierleague.com...")
            try:
                await page.wait_for_url("**/fantasy.premierleague.com/**", wait_until="domcontentloaded", timeout=15000)
            except Exception:
                logger.info("Direct wait_for_url completed or timed out, navigating explicitly to /transfers...")

            # Trigger API call by navigating to /transfers
            logger.info("Navigating to /transfers to trigger authenticated API call...")
            await page.goto("https://fantasy.premierleague.com/transfers", wait_until="domcontentloaded")
            await page.wait_for_timeout(1000)
            await purge_onetrust()

            # Click accept or dismiss on any post-login overlays/modals if present
            try:
                accept_btn = page.locator('button:has-text("Accept"), button:has-text("I agree"), button:has-text("Continue")').first
                if await accept_btn.is_visible():
                    await accept_btn.click(force=True)
            except Exception:
                pass

            for _ in range(15):
                if found_auth:
                    break
                await page.wait_for_timeout(1000)

            if not found_auth:
                raise RuntimeError("Failed to capture 'x-api-authorization' bearer token during login flow.")

            logger.info("Successfully captured session token.")
            return found_auth


async def get_jwt_token(force_refresh: bool = False) -> str:
    """Get a valid FPL session token from FPL_TOKEN env var, local cache, or Playwright login."""
    # 1. Check direct FPL_TOKEN environment variable first
    if not force_refresh:
        raw_env_token = (os.getenv("FPL_TOKEN") or "").strip()
        if raw_env_token:
            env_token = raw_env_token[7:].strip() if raw_env_token.lower().startswith("bearer ") else raw_env_token
            if env_token and not is_jwt_expired(env_token):
                logger.info("Using FPL session token from FPL_TOKEN environment variable.")
                return env_token
            logger.warning("FPL_TOKEN environment variable is invalid or expired; falling back to cache/login.")

    # 2. Check cached token
    if not force_refresh and TOKEN_CACHE_PATH.exists():
        try:
            with open(TOKEN_CACHE_PATH, "r") as f:
                data = json.load(f)
                token = data.get("token")
                if token and not is_jwt_expired(token):
                    logger.info("Using cached FPL session token.")
                    return token
        except Exception as e:
            logger.warning(f"Failed to read cached token: {e}")

    # 3. Playwright Login via Email/Password
    email, password = _read_fpl_credentials()

    if not email or not password.strip():
        raise ValueError(
            "FPL authentication missing. Set FPL_TOKEN or FPL_EMAIL and FPL_PASSWORD as environment variables or in .env."
        )

    # Fetch new token via Playwright login
    token = await async_login()

    # Cache token
    try:
        TOKEN_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(TOKEN_CACHE_PATH, "w") as f:
            json.dump({"token": token, "cached_at": time.time()}, f)
        logger.info(f"Cached new FPL session token to {TOKEN_CACHE_PATH}")
    except Exception as e:
        logger.warning(f"Failed to cache token: {e}")

    return token
