---
title: "SESSION_SECRET reported as too short when the quoted value contains #"
---
envguard 0.4.2 rejects a valid secret in our staging `.env`:

```console
$ envguard check .env --schema envguard.toml
error: line 2: SESSION_SECRET: must be at least 16 characters, got 4
```

The line is:

```sh
SESSION_SECRET="k3y#with-a-hash-inside"
```

The value is 22 characters long. Removing the `#` makes the error go away, so
it looks like everything after the `#` is being treated as a comment, even
though it's inside the quotes.

Most dotenv loaders keep a `#` inside a quoted value. Our deploy tooling reads
this file the same way, so envguard is the odd one out.

**Expected:** a `#` inside single or double quotes is part of the value.
**Environment:** envguard 0.4.2, Python 3.12.
