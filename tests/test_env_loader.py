import os
from pathlib import Path
from clients.env_loader import load_env

def test_load_env_basic(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("TEST_KEY_BASIC=basic_value\n")
    
    # Ensure it's not already in environ
    if "TEST_KEY_BASIC" in os.environ:
        del os.environ["TEST_KEY_BASIC"]
        
    load_env(env_path=env_file)
    assert os.environ.get("TEST_KEY_BASIC") == "basic_value"
    del os.environ["TEST_KEY_BASIC"]

def test_load_env_quotes(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "TEST_KEY_DOUBLE=\"double_quoted\"\n"
        "TEST_KEY_SINGLE='single_quoted'\n"
    )
    
    for key in ["TEST_KEY_DOUBLE", "TEST_KEY_SINGLE"]:
        if key in os.environ:
            del os.environ[key]
            
    load_env(env_path=env_file)
    assert os.environ.get("TEST_KEY_DOUBLE") == "double_quoted"
    assert os.environ.get("TEST_KEY_SINGLE") == "single_quoted"
    
    del os.environ["TEST_KEY_DOUBLE"]
    del os.environ["TEST_KEY_SINGLE"]

def test_load_env_comments_and_empty_lines(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n"
        "# This is a comment\n"
        "TEST_KEY_VALID=valid_value\n"
        "  # Indented comment\n"
        "TEST_KEY_VALID2 = value2\n"
    )
    
    for key in ["TEST_KEY_VALID", "TEST_KEY_VALID2"]:
        if key in os.environ:
            del os.environ[key]
            
    load_env(env_path=env_file)
    assert os.environ.get("TEST_KEY_VALID") == "valid_value"
    assert os.environ.get("TEST_KEY_VALID2") == "value2"
    
    del os.environ["TEST_KEY_VALID"]
    del os.environ["TEST_KEY_VALID2"]

def test_load_env_do_not_overwrite(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("TEST_KEY_OVERWRITE=new_value\n")
    
    os.environ["TEST_KEY_OVERWRITE"] = "existing_value"
    
    load_env(env_path=env_file)
    assert os.environ.get("TEST_KEY_OVERWRITE") == "existing_value"
    del os.environ["TEST_KEY_OVERWRITE"]

def test_load_env_missing_file_does_not_raise():
    # Should complete without error
    load_env(env_path=Path("/nonexistent/path/.env"))


def test_load_env_missing_file_preserves_exported_credentials(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("FPL_EMAIL", "remote@example.com")
    monkeypatch.setenv("FPL_PASSWORD", "remote-secret")
    load_env(env_path=tmp_path / ".env")
    assert os.environ.get("FPL_EMAIL") == "remote@example.com"
    assert os.environ.get("FPL_PASSWORD") == "remote-secret"


def test_load_env_fills_empty_env_var_but_preserves_nonempty(monkeypatch, tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "TEST_EMPTY_ENV=from_dotenv\n"
        "TEST_NONEMPTY_ENV=from_dotenv\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("TEST_EMPTY_ENV", "")
    monkeypatch.setenv("TEST_NONEMPTY_ENV", "from_process")

    load_env(env_path=env_file)

    assert os.environ.get("TEST_EMPTY_ENV") == "from_dotenv"
    assert os.environ.get("TEST_NONEMPTY_ENV") == "from_process"


def test_load_env_export_prefix_and_single_char_quote(monkeypatch, tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        'export TEST_EXPORTED="exported_val"\n'
        'TEST_LONE_DQUOTE="\n'
        "TEST_LONE_SQUOTE='\n",
        encoding="utf-8",
    )
    for key in ("TEST_EXPORTED", "TEST_LONE_DQUOTE", "TEST_LONE_SQUOTE"):
        monkeypatch.delenv(key, raising=False)

    load_env(env_path=env_file)

    assert os.environ.get("TEST_EXPORTED") == "exported_val"
    assert os.environ.get("TEST_LONE_DQUOTE") == '"'
    assert os.environ.get("TEST_LONE_SQUOTE") == "'"
