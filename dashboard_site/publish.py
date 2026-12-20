"""Deliver a GitHub Actions output to the owner-private dashboard."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(
        self, req: Request, fp: object, code: int, msg: str, headers: object, newurl: str
    ) -> None:
        return None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download-inputs", action="store_true")
    args = parser.parse_args()
    origin = os.environ.get("SITE_ORIGIN", "").rstrip("/")
    service_token = os.environ.get("SITES_SERVICE_TOKEN")
    write_key = os.environ.get("SITE_WRITE_KEY")
    url = urlsplit(origin)
    if (
        url.scheme != "https" or not (url.hostname or "").endswith(".chatgpt.site")
        or url.username or url.password or url.port or url.path or url.query or url.fragment
        or not service_token or not write_key
    ):
        raise SystemExit("Configure the private Site origin and publishing secrets.")
    temporary = Path(os.environ["RUNNER_TEMP"])
    if args.download_inputs:
        query = urlencode({"key": os.environ["DREAM_JOB_KEY"], "attempt": os.environ["DREAM_ATTEMPT"]})
        path = f"/api/automation/dream-inputs?{query}"
        body = None
    elif os.environ["SITE_TASK"] == "dream-team":
        path = "/api/automation/dream-team"
        failed = os.environ["JOB_STATUS"] != "success"
        payload = {
            "key": os.environ["DREAM_JOB_KEY"],
            "attempt": os.environ["DREAM_ATTEMPT"],
            "error": "Dream Team could not be solved. Try again." if failed else None,
            "result": None if failed else json.loads((temporary / "dream-team.json").read_text(encoding="utf-8")),
        }
        body = json.dumps(payload).encode()
    else:
        path = "/api/automation/projections"
        output = temporary / "fpl-site"
        body = b'{"snapshot":' + (output / "projections.json").read_bytes() + b',"solver":' + (output / "dream-inputs.json").read_bytes() + b"}"
    request = Request(origin + path, data=body, headers={
        "Content-Type": "application/json",
        "OAI-Sites-Authorization": f"Bearer {service_token}",
        "X-FPL-Publish-Key": write_key,
    })
    try:
        with build_opener(NoRedirect()).open(request, timeout=40) as response:
            if args.download_inputs:
                (temporary / "dream-inputs.json").write_bytes(response.read())
                return
            status = json.load(response)
    except HTTPError as error:
        raise SystemExit(f"Site rejected the update (HTTP {error.code}).") from None
    print(status)


if __name__ == "__main__":
    main()
