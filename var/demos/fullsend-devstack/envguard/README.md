# envguard

Check `.env` files against a schema before they reach production.

A missing `DATABASE_URL` or a `PORT=eighty` usually surfaces as a crash after
deploy. envguard catches it in CI or in a pre-commit hook instead, without
loading the values into your environment.

```console
$ envguard check .env --schema envguard.toml
error: line 2: PORT: expected an integer, got 'eighty'
error: DATABASE_URL: required but not set
warning: line 7: EXTRA_FLAG: not in schema
```

## Install

```console
pip install .
```

envguard needs Python 3.11 or newer and has no runtime dependencies.

## Schema

The schema is a TOML file with one table per variable:

```toml
allow_unknown = false        # warn about variables the schema doesn't list

[vars.DATABASE_URL]
type = "url"
required = true

[vars.LOG_LEVEL]
type = "enum"
values = ["debug", "info", "warning", "error"]
default = "info"

[vars.SESSION_SECRET]
type = "str"
min_length = 16
secret = true                # never print the value in findings
```

| Key | Meaning |
| --- | --- |
| `type` | `str` (default), `int`, `bool`, `url` or `enum` |
| `required` | must be set and non-empty, unless it has a `default` |
| `default` | documents the value the application falls back to |
| `values` | the allowed values of an `enum` |
| `pattern` | a regular expression the whole value must match |
| `min_length` | minimum length in characters |
| `secret` | redact the value in findings |

## `.env` syntax

envguard follows the usual dotenv conventions:

```sh
# full-line comment
PORT=8080
export LOG_LEVEL=info        # inline comment
GREETING="hello world"
NAME='single quoted'
```

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | no errors (warnings allowed unless `--strict`) |
| 1 | errors found, or warnings with `--strict` |
| 2 | the `.env` file or the schema could not be read |

Use `--format json` for machine-readable findings.

## Development

```console
pip install -e '.[test]'
pytest
```

## License

MIT
