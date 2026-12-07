# CC-172 adapter dropped the OpenShell SDK path

The first standalone comparison `strat-bfc7a43ef4029daf` failed both arms
before sandbox creation. The adapter intentionally built an environment
allowlist but omitted the packaged OpenShell SDK path, causing
`ModuleNotFoundError: No module named 'openshell'`.

Set `PYTHONPATH` explicitly to `/app:/opt/openshell/python` in the adapter
environment. It does not forward a caller-controlled module path. Verified
the SDK import and sandbox entry point inside the built image with networking
disabled, and confirmed all three testbox comparison modes use image digest
`sha256:6529d4fcfa3b9d8c38cda092d65e87cdc54e35fd0ddc791afc87fbe613acb866`.
51 tests and 7 subtests passed. The failed Job was not retried.
