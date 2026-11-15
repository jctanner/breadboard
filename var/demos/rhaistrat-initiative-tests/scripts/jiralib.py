"""jiralib: a small Jira emulator client for this directory's runner scripts.

Where it sits: imported by the scripts in this directory that run on the
Markov runner (`script_exec`), such as preflight_emulator.py. The runner
image has python3 and PyYAML but no third-party HTTP client, so this uses
urllib only, in the style of var/benchmarks/strat-workflow/scripts/benchlib.py.

Settings come from the environment, set by the workflow's step params:
  JIRA_BASE   emulator base URL (in-cluster: https://jira-emulator.ai-pipeline.svc.cluster.local)
  JIRA_USER   emulator user (default admin)
  JIRA_TOKEN  emulator password or token (default admin)

Safety: require_emulator() refuses any JIRA_BASE whose host isn't a known
local emulator name, so a misconfigured run can't write to a real Jira.
"""
import base64
import json
import os
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

# The only hosts these scripts may talk to: the in-cluster service and the
# host-proxy name. Anything else (issues.redhat.com, *.atlassian.net) is refused.
EMULATOR_HOSTS = {"jira-emulator.ai-pipeline.svc.cluster.local", "jira-emulator", "jira.local"}

# The emulator's certificate is signed by the cluster's internal CA, which the
# runner image doesn't carry; the jira_api step type uses tls_insecure for the
# same reason. This is acceptable only because require_emulator() pins the host.
_INSECURE = ssl.create_default_context()
_INSECURE.check_hostname = False
_INSECURE.verify_mode = ssl.CERT_NONE


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Report redirects instead of following them, so probes can see them."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = urllib.request.build_opener(
    urllib.request.HTTPSHandler(context=_INSECURE), _NoRedirect())


def base_url() -> str:
    return os.environ.get("JIRA_BASE", "https://jira-emulator.ai-pipeline.svc.cluster.local").rstrip("/")


def require_emulator() -> str:
    """Return JIRA_BASE, or exit 2 if its host isn't a local emulator."""
    base = base_url()
    host = urllib.parse.urlsplit(base).hostname or ""
    if host not in EMULATOR_HOSTS:
        raise SystemExit(f"refusing JIRA_BASE {base!r}: {host!r} is not a local Jira emulator")
    return base


def _auth() -> str:
    pair = f"{os.environ.get('JIRA_USER', 'admin')}:{os.environ.get('JIRA_TOKEN', 'admin')}"
    return "Basic " + base64.b64encode(pair.encode()).decode()


class Response:
    """One HTTP response: status, headers, raw body, and JSON when it parses."""

    def __init__(self, status, headers, body):
        self.status, self.headers, self.body = status, headers, body
        try:
            self.json = json.loads(body) if body else None
        except ValueError:
            self.json = None

    def text(self, limit=300) -> str:
        return self.body[:limit].decode("utf-8", "replace")


def request(method, path_or_url, body=None, headers=None, raw_body=None, timeout=60) -> Response:
    """Call the emulator. path_or_url is a path under JIRA_BASE or an absolute URL."""
    url = path_or_url if path_or_url.startswith("http") else base_url() + path_or_url
    hdrs = {"Authorization": _auth(), "Accept": "application/json"}
    hdrs.update(headers or {})
    data = raw_body
    if body is not None:
        data = json.dumps(body).encode()
        hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=hdrs)
    try:
        with _OPENER.open(req, timeout=timeout) as resp:
            return Response(resp.status, dict(resp.headers), resp.read())
    except urllib.error.HTTPError as err:
        return Response(err.code, dict(err.headers or {}), err.read() or b"")


def upload_attachment(key, filename, content: bytes) -> Response:
    """POST one file as multipart/form-data, as strat-creator's add_attachment does."""
    boundary = uuid.uuid4().hex
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{filename}\"\r\n"
            f"Content-Type: text/markdown\r\n\r\n").encode() + content + f"\r\n--{boundary}--\r\n".encode()
    return request("POST", f"/rest/api/3/issue/{key}/attachments", raw_body=body, headers={
        "Content-Type": f"multipart/form-data; boundary={boundary}", "X-Atlassian-Token": "no-check"})


def wait_ready(timeout=90) -> float:
    """Poll serverInfo until the API answers 200; return seconds waited."""
    start = time.monotonic()
    while time.monotonic() - start < timeout:
        try:
            if request("GET", "/rest/api/2/serverInfo", timeout=5).status == 200:
                return time.monotonic() - start
        except OSError:
            pass
        time.sleep(1)
    raise TimeoutError(f"emulator not ready after {timeout}s")


def adf(*paragraphs) -> dict:
    """A minimal Atlassian Document Format document, one paragraph per string."""
    return {"type": "doc", "version": 1, "content": [
        {"type": "paragraph", "content": [{"type": "text", "text": p}]} for p in paragraphs]}
