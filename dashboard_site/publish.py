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
    parser.add_argument("action", choices=("stage", "inputs", "shard", "finish", "cleanup"))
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
    output = Path(os.environ["RUNNER_TEMP"]) / "fpl-site"
    output.mkdir(parents=True, exist_ok=True)
    query = urlencode({"run": os.environ["SITE_RUN"]})
    path = f"/api/automation/{args.action}?{query}"
    body = None if args.action == "inputs" else b"{}"
    if args.action == "stage":
        body = json.dumps({
            "snapshot": json.loads((output / "projections.json").read_bytes()),
            "solver": json.loads((output / "dream-inputs.json").read_bytes()),
            "parts": len(json.loads(os.environ["SHARDS"])),
        }, ensure_ascii=False, separators=(",", ":")).encode()
    elif args.action == "shard":
        body = (output / "results.json").read_bytes()
    headers = {
        "Content-Type": "application/json",
        "OAI-Sites-Authorization": f"Bearer {service_token}",
        "X-FPL-Publish-Key": write_key,
    }
    request = Request(origin + path, data=body, headers=headers)
    opener = build_opener(NoRedirect())
    try:
        with opener.open(request, timeout=40) as response:
            if args.action == "inputs":
                (output / "dream-inputs.json").write_bytes(response.read())
                return
            status = json.load(response)
        if args.action == "finish":
            with opener.open(Request(origin + "/projections.json", headers=headers), timeout=40) as response:
                published = response.headers.get("Last-Modified")
                meta = json.load(response)["meta"]
            generated = meta.get("projection_generated_at")
            if not published or not generated or generated != status.get("updated") or (
                str(meta.get("source_run")) != os.environ["GITHUB_RUN_NUMBER"]
            ):
                raise SystemExit("The Site did not serve the projection snapshot from this run.")
            print(f"Verified live snapshot. Projections generated {generated}. Published to Site {published}.")
    except HTTPError as error:
        raise SystemExit(f"Site rejected the update (HTTP {error.code}).") from None
    print(status)


if __name__ == "__main__":
    main()
