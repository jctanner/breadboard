import json

from envguard.cli import EXIT_FINDINGS, EXIT_OK, EXIT_USAGE, main

SCHEMA = """
[vars.DATABASE_URL]
type = "url"
required = true

[vars.PORT]
type = "int"
"""


def write(tmp_path, env, schema=SCHEMA):
    (tmp_path / ".env").write_text(env)
    (tmp_path / "envguard.toml").write_text(schema)
    return ["check", str(tmp_path / ".env"), "--schema", str(tmp_path / "envguard.toml")]


def test_valid_file(tmp_path, capsys):
    args = write(tmp_path, "DATABASE_URL=https://db.example\nPORT=5432\n")
    assert main(args) == EXIT_OK
    assert "2 variables, all valid" in capsys.readouterr().out


def test_errors_exit_one(tmp_path, capsys):
    args = write(tmp_path, "PORT=abc\n")
    assert main(args) == EXIT_FINDINGS
    out = capsys.readouterr().out
    assert "DATABASE_URL: required but not set" in out
    assert "PORT: expected an integer" in out


def test_warnings_pass_unless_strict(tmp_path):
    args = write(tmp_path, "DATABASE_URL=https://db.example\nEXTRA=1\n")
    assert main(args) == EXIT_OK
    assert main(args + ["--strict"]) == EXIT_FINDINGS


def test_json_output(tmp_path, capsys):
    args = write(tmp_path, "PORT=abc\n")
    main(args + ["--format", "json"])
    data = json.loads(capsys.readouterr().out)
    assert {d["key"] for d in data} == {"DATABASE_URL", "PORT"}


def test_parse_error_exits_two(tmp_path, capsys):
    args = write(tmp_path, "this is not an assignment\n")
    assert main(args) == EXIT_USAGE
    assert "line 1" in capsys.readouterr().err


def test_missing_schema_exits_two(tmp_path):
    (tmp_path / ".env").write_text("A=1\n")
    assert main(["check", str(tmp_path / ".env"), "--schema", str(tmp_path / "nope.toml")]) == EXIT_USAGE
