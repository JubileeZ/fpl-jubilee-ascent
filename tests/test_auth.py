import base64
import hashlib
import json
from subprocess import CompletedProcess
from pathlib import Path
import pytest
from unittest.mock import AsyncMock, patch


@pytest.mark.asyncio
async def test_login_ca_is_imported_into_a_temporary_firefox_profile(tmp_path, monkeypatch):
    from clients.fpl_auth import _login_browser_context

    certificate = tmp_path / "proxy.pem"
    certificate.touch()
    monkeypatch.setenv("FPL_PLAYWRIGHT_CA_CERT", str(certificate))
    playwright = AsyncMock()

    with patch("clients.fpl_auth.shutil.which", return_value="/usr/bin/certutil"), \
         patch("clients.fpl_auth.subprocess.run") as run:
        async with _login_browser_context(playwright) as context:
            profile = Path(playwright.firefox.launch_persistent_context.call_args.args[0])
            assert profile.is_dir()
            database = f"sql:{profile}"
            assert run.call_args_list[0].args[0] == [
                "/usr/bin/certutil", "-N", "--empty-password", "-d", database,
            ]
            assert run.call_args_list[1].args[0] == [
                "/usr/bin/certutil", "-A", "-d", database,
                "-n", "FPL login CA", "-t", "C,,", "-i", str(certificate),
            ]
            playwright.firefox.launch_persistent_context.assert_awaited_once_with(
                str(profile), headless=True,
            )
        context.close.assert_awaited_once()
        assert not profile.exists()
        playwright.chromium.launch.assert_not_called()


@pytest.mark.asyncio
async def test_cloud_chromium_pins_only_configured_ca(tmp_path, monkeypatch):
    from clients.fpl_auth import _login_browser_context

    certificate = tmp_path / "proxy.pem"
    certificate.touch()
    executable = tmp_path / "chromium"
    executable.touch()
    monkeypatch.setenv("FPL_PLAYWRIGHT_BROWSER", "chromium")
    monkeypatch.setenv("FPL_PLAYWRIGHT_CA_CERT", str(certificate))
    monkeypatch.setenv("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH", str(executable))
    playwright = AsyncMock()
    spki = b"proxy-public-key-der"
    pin = base64.b64encode(hashlib.sha256(spki).digest()).decode("ascii")

    with patch("clients.fpl_auth.subprocess.run", side_effect=[
        CompletedProcess([], 0, stdout=b"proxy-public-key-pem"),
        CompletedProcess([], 0, stdout=spki),
    ]) as run:
        async with _login_browser_context(playwright) as context:
            assert context is playwright.chromium.launch.return_value.new_context.return_value
        assert run.call_args_list[0].args[0] == [
            "openssl", "x509", "-in", str(certificate), "-pubkey", "-noout",
        ]
        playwright.chromium.launch.assert_awaited_once_with(
            headless=True, executable_path=str(executable),
            args=[f"--ignore-certificate-errors-spki-list={pin}"], timeout=15000,
        )
        playwright.chromium.launch.return_value.close.assert_awaited_once()
        playwright.firefox.launch_persistent_context.assert_not_called()


def mock_is_jwt_expired(token):
    return token == "expired_token"

@pytest.fixture(autouse=True)
def mock_dependencies(tmp_path):
    cache_path = tmp_path / "session_token.json"
    with patch("clients.fpl_auth.is_jwt_expired", side_effect=mock_is_jwt_expired), \
         patch("clients.fpl_auth.TOKEN_CACHE_PATH", cache_path):
        yield cache_path

@pytest.mark.asyncio
async def test_get_jwt_token_valid_cache(mock_dependencies):
    cache_path = mock_dependencies
    with patch.dict("os.environ", {}, clear=True):
        cache_path.write_text(json.dumps({"token": "valid_cached_token", "cached_at": 100}))
        from clients.fpl_auth import get_jwt_token
        token = await get_jwt_token()
        assert token == "valid_cached_token"

@pytest.mark.asyncio
async def test_get_jwt_token_no_auth_raises_value_error(mock_dependencies):
    with patch.dict("os.environ", {}, clear=True):
        from clients.fpl_auth import get_jwt_token
        with pytest.raises(ValueError, match="FPL authentication missing"):
            await get_jwt_token()

@pytest.mark.asyncio
async def test_get_jwt_token_fallback_to_playwright(mock_dependencies):
    mock_login = AsyncMock(return_value="playwright_token")
    with patch.dict("os.environ", {"FPL_EMAIL": "test@test.com", "FPL_PASSWORD": "pass"}, clear=True), \
         patch("clients.fpl_auth.async_login", mock_login):
        from clients.fpl_auth import get_jwt_token
        token = await get_jwt_token()
        assert token == "playwright_token"
        mock_login.assert_called_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("raw_token", ["valid_env_token", "Bearer valid_env_token", "bearer valid_env_token"])
async def test_get_jwt_token_from_fpl_token_env(mock_dependencies, raw_token: str) -> None:
    mock_login = AsyncMock(return_value="playwright_token")
    with patch.dict("os.environ", {"FPL_TOKEN": raw_token}, clear=True), \
         patch("clients.fpl_auth.async_login", mock_login):
        from clients.fpl_auth import get_jwt_token
        token = await get_jwt_token()
        assert token == "valid_env_token"
        mock_login.assert_not_called()


@pytest.mark.asyncio
async def test_get_jwt_token_expired_fpl_token_falls_back_to_cache_and_force_refresh(mock_dependencies) -> None:
    cache_path = mock_dependencies
    cache_path.write_text(json.dumps({"token": "valid_cached_token", "cached_at": 100}))
    mock_login = AsyncMock(return_value="fresh_playwright_token")

    with patch.dict(
        "os.environ",
        {"FPL_TOKEN": "expired_token", "FPL_EMAIL": "test@test.com", "FPL_PASSWORD": "pass"},
        clear=True,
    ), patch("clients.fpl_auth.async_login", mock_login):
        from clients.fpl_auth import get_jwt_token
        assert await get_jwt_token() == "valid_cached_token"
        mock_login.assert_not_called()

        assert await get_jwt_token(force_refresh=True) == "fresh_playwright_token"
        mock_login.assert_called_once()


@pytest.mark.asyncio
async def test_get_jwt_token_whitespace_credentials_raise(mock_dependencies) -> None:
    with patch.dict("os.environ", {"FPL_EMAIL": "   ", "FPL_PASSWORD": "   "}, clear=True):
        from clients.fpl_auth import get_jwt_token
        with pytest.raises(ValueError, match="FPL authentication missing"):
            await get_jwt_token()


@pytest.mark.asyncio
async def test_launch_chromium_uses_explicit_executable_path(tmp_path) -> None:
    from clients.fpl_auth import _launch_chromium

    browser_bin = tmp_path / "chrome"
    browser_bin.write_text("", encoding="utf-8")

    class FakeChromium:
        def __init__(self) -> None:
            self.calls: list[dict[str, object]] = []

        async def launch(self, **kwargs: object) -> str:
            self.calls.append(kwargs)
            return "explicit-browser"

    class FakePlaywright:
        def __init__(self) -> None:
            self.chromium = FakeChromium()

    pw = FakePlaywright()
    with patch.dict("os.environ", {"PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH": str(browser_bin)}, clear=True):
        result = await _launch_chromium(pw)
    assert result == "explicit-browser"
    assert pw.chromium.calls == [{"headless": True, "executable_path": str(browser_bin)}]


@pytest.mark.asyncio
async def test_launch_chromium_missing_explicit_executable_path_raises(tmp_path) -> None:
    from clients.fpl_auth import _launch_chromium

    missing_bin = tmp_path / "missing-chrome"
    with patch.dict("os.environ", {"PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH": str(missing_bin)}, clear=True):
        with pytest.raises(FileNotFoundError, match="PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH"):
            await _launch_chromium(object())


@pytest.mark.asyncio
async def test_launch_chromium_falls_back_through_env_which_playwright_and_channel(tmp_path) -> None:
    from clients.fpl_auth import _launch_chromium

    env_chrome = tmp_path / "env-chrome"
    which_chrome = tmp_path / "which-chrome"
    old_shell = tmp_path / "pw" / "chromium_headless_shell-1228" / "chrome-headless-shell-linux64" / "chrome-headless-shell"
    new_shell = tmp_path / "pw" / "chromium_headless_shell-1255" / "chrome-headless-shell-linux64" / "chrome-headless-shell"
    for p in (env_chrome, which_chrome, old_shell, new_shell):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("", encoding="utf-8")

    class FakeChromium:
        def __init__(self, succeed_on: str | None = None) -> None:
            self.calls: list[dict[str, object]] = []
            self.succeed_on = succeed_on

        async def launch(self, **kwargs: object) -> str:
            self.calls.append(kwargs)
            if "executable_path" not in kwargs and "channel" not in kwargs:
                raise RuntimeError("BrowserType.launch: Executable doesn't exist at /missing/chrome\nPlease run playwright install")
            target = kwargs.get("executable_path") or kwargs.get("channel")
            if target == self.succeed_on:
                return f"browser:{target}"
            raise RuntimeError(f"failed:{target}")

    class FakePlaywright:
        def __init__(self, succeed_on: str | None = None) -> None:
            self.chromium = FakeChromium(succeed_on=succeed_on)

    # 1) Succeeds via CHROME_EXECUTABLE
    pw_env = FakePlaywright(succeed_on=str(env_chrome))
    with patch.dict(
        "os.environ",
        {"CHROME_EXECUTABLE": str(env_chrome), "PLAYWRIGHT_BROWSERS_PATH": str(tmp_path / "pw")},
        clear=True,
    ), patch("clients.fpl_auth.shutil.which", return_value=None):
        assert await _launch_chromium(pw_env) == f"browser:{env_chrome}"
    assert pw_env.chromium.calls == [
        {"headless": True},
        {"headless": True, "executable_path": str(env_chrome)},
    ]

    # 2) Fails CHROME_EXECUTABLE, falls through which -> newest Playwright revision (1255 before 1228)
    pw_new = FakePlaywright(succeed_on=str(new_shell))
    with patch.dict(
        "os.environ",
        {"CHROME_EXECUTABLE": str(env_chrome), "PLAYWRIGHT_BROWSERS_PATH": str(tmp_path / "pw")},
        clear=True,
    ), patch(
        "clients.fpl_auth.shutil.which",
        side_effect=lambda name: str(which_chrome) if name == "google-chrome" else None,
    ):
        assert await _launch_chromium(pw_new) == f"browser:{new_shell}"
    assert pw_new.chromium.calls == [
        {"headless": True},
        {"headless": True, "executable_path": str(env_chrome)},
        {"headless": True, "executable_path": str(which_chrome)},
        {"headless": True, "executable_path": str(new_shell)},
    ]

    # 3) All executable_path fallbacks fail, succeeds on channel="chrome"
    pw_chan = FakePlaywright(succeed_on="chrome")
    with patch.dict("os.environ", {"PLAYWRIGHT_BROWSERS_PATH": str(tmp_path / "pw")}, clear=True), \
         patch("clients.fpl_auth.shutil.which", return_value=None):
        assert await _launch_chromium(pw_chan) == "browser:chrome"
    assert pw_chan.chromium.calls[-1] == {"headless": True, "channel": "chrome"}

    # 4) Everything fails -> re-raises primary missing-browser error
    pw_fail = FakePlaywright(succeed_on=None)
    with patch.dict("os.environ", {"PLAYWRIGHT_BROWSERS_PATH": str(tmp_path / "pw")}, clear=True), \
         patch("clients.fpl_auth.shutil.which", return_value=None):
        with pytest.raises(RuntimeError, match="Executable doesn't exist"):
            await _launch_chromium(pw_fail)


@pytest.mark.asyncio
async def test_launch_chromium_reraises_non_missing_browser_error(tmp_path) -> None:
    from clients.fpl_auth import _launch_chromium

    env_chrome = tmp_path / "env-chrome"
    env_chrome.write_text("", encoding="utf-8")

    class FakeChromium:
        def __init__(self) -> None:
            self.calls: list[dict[str, object]] = []

        async def launch(self, **kwargs: object) -> str:
            self.calls.append(kwargs)
            raise RuntimeError("Unexpected sandbox failure")

    class FakePlaywright:
        def __init__(self) -> None:
            self.chromium = FakeChromium()

    pw = FakePlaywright()
    with patch.dict("os.environ", {"CHROME_EXECUTABLE": str(env_chrome)}, clear=True):
        with pytest.raises(RuntimeError, match="Unexpected sandbox failure"):
            await _launch_chromium(pw)
    assert pw.chromium.calls == [{"headless": True}]


@pytest.mark.asyncio
async def test_launch_chromium_fallback_tolerates_missing_home_directory(tmp_path: Path) -> None:
    from clients.fpl_auth import _launch_chromium

    env_chrome = tmp_path / "env-chrome"
    which_chrome = tmp_path / "which-chrome"
    pw_shell = tmp_path / "pw" / "chromium_headless_shell-1255" / "chrome-headless-shell-linux64" / "chrome-headless-shell"
    local_shell = (
        tmp_path / "local" / "ms-playwright" / "chromium_headless_shell-1200"
        / "chrome-headless-shell-win64" / "chrome-headless-shell.exe"
    )
    for p in (env_chrome, which_chrome, pw_shell, local_shell):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("", encoding="utf-8")

    class FakeChromium:
        def __init__(self, succeed_on: str | None) -> None:
            self.calls: list[dict[str, object]] = []
            self.succeed_on = succeed_on

        async def launch(self, **kwargs: object) -> str:
            self.calls.append(kwargs)
            if "executable_path" not in kwargs and "channel" not in kwargs:
                raise RuntimeError("BrowserType.launch: Executable doesn't exist\nPlease run playwright install")
            target = kwargs.get("executable_path") or kwargs.get("channel")
            if target == self.succeed_on:
                return f"browser:{target}"
            raise RuntimeError(f"failed:{target}")

    class FakePlaywright:
        def __init__(self, succeed_on: str | None) -> None:
            self.chromium = FakeChromium(succeed_on=succeed_on)

    env = {
        "CHROME_EXECUTABLE": str(env_chrome),
        "PLAYWRIGHT_BROWSERS_PATH": str(tmp_path / "pw"),
        "LOCALAPPDATA": str(tmp_path / "local"),
    }
    with patch("clients.fpl_auth.Path.home", side_effect=RuntimeError("Could not determine home directory.")), \
         patch(
             "clients.fpl_auth.shutil.which",
             side_effect=lambda name: str(which_chrome) if name == "google-chrome" else None,
         ), \
         patch.dict("os.environ", env, clear=True):
        pw_env = FakePlaywright(succeed_on=str(env_chrome))
        assert await _launch_chromium(pw_env) == f"browser:{env_chrome}"
        assert pw_env.chromium.calls == [{"headless": True}, {"headless": True, "executable_path": str(env_chrome)}]

        pw_local_case = FakePlaywright(succeed_on=str(local_shell))
        assert await _launch_chromium(pw_local_case) == f"browser:{local_shell}"
        assert pw_local_case.chromium.calls == [
            {"headless": True},
            {"headless": True, "executable_path": str(env_chrome)},
            {"headless": True, "executable_path": str(which_chrome)},
            {"headless": True, "executable_path": str(pw_shell)},
            {"headless": True, "executable_path": str(local_shell)},
        ]

        pw_chan = FakePlaywright(succeed_on="chrome")
        assert await _launch_chromium(pw_chan) == "browser:chrome"
        assert pw_chan.chromium.calls[-1] == {"headless": True, "channel": "chrome"}
