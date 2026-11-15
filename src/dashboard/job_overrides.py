"""Per-job overrides: the agent image and the Model Relay project.

Both are optional job API arguments; a job that names neither is built
exactly as before.

- ``image``: a local ``pipeline-agent:<tag>`` image, in place of
  ``pipeline-agent:latest``. Only that repository is allowed, and jobs never
  pull (``imagePullPolicy: Never``), so a job can run only an image already
  imported into the cluster.
- ``relay_project`` with ``relay_workload_key``: send this job's Vertex
  traffic to a different Model Relay project than the dashboard's own
  (``PIPELINE_MODEL_RELAY_PROJECT``). The key is an exchange-only workload key
  of that project. The job's ``scripts/lib/job_setup.sh`` writes it, with an
  ``external_account`` credential whose audience names the project, under the
  job's home and points ``GOOGLE_APPLICATION_CREDENTIALS`` at it; the
  Deployment-mounted credential Secret is then unused. It needs the dashboard
  to route jobs through the relay (``PIPELINE_MODEL_RELAY_URL``) and is
  supported for script jobs only, since only their wrapper runs that setup.
  The key goes to the pod's environment, never to the job's annotations.
"""

import re

DEFAULT_IMAGE = "pipeline-agent:latest"

_IMAGE = re.compile(r"^pipeline-agent:[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_PROJECT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_KEY = re.compile(r"^[!-~]{16,512}$")  # printable ASCII, no spaces


def job_image(args: dict) -> str:
    """Return the job's image: the validated ``image`` argument or the default."""
    image = (args or {}).get("image")
    if image in (None, ""):
        return DEFAULT_IMAGE
    if not isinstance(image, str) or not _IMAGE.match(image):
        raise ValueError("image must be a local pipeline-agent:<tag> image")
    return image


def relay_override(args: dict) -> dict | None:
    """Return ``{"project", "workload_key"}`` for a per-job relay project, or None."""
    args = args or {}
    project, key = args.get("relay_project"), args.get("relay_workload_key")
    if project in (None, "") and key in (None, ""):
        return None
    if not isinstance(project, str) or not _PROJECT.match(project):
        raise ValueError("relay_project must be a relay project id")
    if not isinstance(key, str) or not _KEY.match(key):
        raise ValueError("relay_workload_key must be set with relay_project")
    return {"project": project, "workload_key": key}


def validate_job_overrides(args: dict, *, execution: str, script_job: bool, relay_routed: bool) -> None:
    """Check the overrides a job API request names; raise ValueError if not allowed."""
    if execution != "kubernetes" and ((args or {}).get("image") or relay_override(args)):
        raise ValueError("image and relay_project apply to Kubernetes jobs only")
    job_image(args)
    if relay_override(args):
        if not script_job:
            raise ValueError("relay_project is supported for script jobs only")
        if not relay_routed:
            raise ValueError("relay_project needs the dashboard to route jobs through Model Relay")
