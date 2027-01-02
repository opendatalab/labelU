"""Manage ephemeral free-tier PR preview Web Services on Render via REST API v1.

Zero third-party dependencies (Python 3 stdlib only).

Usage:
  RENDER_API_KEY=... python3 scripts/render_preview.py deploy \
    --pr 301 --image ghcr.io/opendatalab/labelu-preview:pr-301-abcdef1 \
    --region singapore --wait-seconds 360

  RENDER_API_KEY=... python3 scripts/render_preview.py destroy --pr 301
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

API_BASE = "https://api.render.com/v1"
TERMINAL_DEPLOY_STATES = {
    "live",
    "deactivated",
    "build_failed",
    "update_failed",
    "canceled",
    "pre_deploy_failed",
}


class RenderAPIError(RuntimeError):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(f"Render API HTTP {status}: {message}")
        self.status = status


class RenderClient:
    def __init__(self, api_key: str, base_url: str = API_BASE) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")

    def request(self, method: str, path: str, payload: dict[str, Any] | None = None) -> tuple[int, Any]:
        url = f"{self.base_url}{path}"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Accept": "application/json",
            "User-Agent": "labelu-pr-preview/1.0",
        }
        data = None
        if payload is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(payload).encode("utf-8")

        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = resp.read().decode("utf-8", errors="replace").strip()
                return resp.status, json.loads(raw) if raw else None
        except urllib.error.HTTPError as err:
            raw = err.read().decode("utf-8", errors="replace")
            raise RenderAPIError(err.code, raw) from err

    def resolve_owner_id(self, explicit_owner_id: str | None = None) -> str:
        if explicit_owner_id:
            return explicit_owner_id.strip()
        _, items = self.request("GET", "/owners?limit=20")
        if not isinstance(items, list) or not items:
            raise RuntimeError("No Render owners/workspaces returned for this RENDER_API_KEY.")
        # Prefer first entry; each element is {"cursor": ..., "owner": {"id": ..., "type": ...}}
        first = items[0]
        owner = first.get("owner", first) if isinstance(first, dict) else {}
        owner_id = owner.get("id")
        if not owner_id:
            raise RuntimeError(f"Unexpected /owners response shape: {items!r}")
        return str(owner_id)

    def find_service_by_name(self, name: str) -> dict[str, Any] | None:
        query = urllib.parse.urlencode({"name": name, "limit": 20})
        _, items = self.request("GET", f"/services?{query}")
        if not isinstance(items, list):
            return None
        for entry in items:
            svc = entry.get("service", entry) if isinstance(entry, dict) else None
            if isinstance(svc, dict) and svc.get("name") == name:
                return svc
        return None

    def create_image_web_service(
        self,
        *,
        name: str,
        owner_id: str,
        image_path: str,
        region: str,
        pr_number: int,
        frontend_source: str,
        registry_credential_id: str | None = None,
    ) -> tuple[dict[str, Any], str | None]:
        image_obj: dict[str, Any] = {
            "ownerId": owner_id,
            "imagePath": image_path,
        }
        if registry_credential_id:
            image_obj["registryCredentialId"] = registry_credential_id

        payload: dict[str, Any] = {
            "type": "web_service",
            "name": name,
            "ownerId": owner_id,
            "autoDeployTrigger": "off",
            "image": image_obj,
            "envVars": [
                {"key": "ALLOW_PRIVATE_S3_ENDPOINT", "value": "false"},
                {"key": "PASSWORD_SECRET_KEY", "generateValue": True},
                {"key": "LABELU_PREVIEW_PR", "value": str(pr_number)},
                {"key": "LABELU_PREVIEW_FRONTEND", "value": frontend_source},
            ],
            "serviceDetails": {
                "runtime": "image",
                "plan": "free",
                "region": region,
                "healthCheckPath": "/docs",
            },
        }
        _, resp = self.request("POST", "/services", payload)
        if not isinstance(resp, dict):
            raise RuntimeError(f"Unexpected POST /services response: {resp!r}")
        service = resp.get("service", resp)
        deploy_id = resp.get("deployId")
        return service, deploy_id

    def trigger_image_deploy(self, service_id: str, image_url: str) -> dict[str, Any]:
        _, resp = self.request("POST", f"/services/{service_id}/deploys", {"imageUrl": image_url})
        if not isinstance(resp, dict):
            raise RuntimeError(f"Unexpected POST /services/{service_id}/deploys response: {resp!r}")
        return resp

    def get_deploy(self, service_id: str, deploy_id: str) -> dict[str, Any]:
        _, resp = self.request("GET", f"/services/{service_id}/deploys/{deploy_id}")
        if not isinstance(resp, dict):
            raise RuntimeError(f"Unexpected GET deploy response: {resp!r}")
        return resp

    def delete_service(self, service_id: str) -> None:
        self.request("DELETE", f"/services/{service_id}")

    def list_services_by_prefix(self, prefix: str) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        cursor: str | None = None
        for _ in range(10):
            params: dict[str, Any] = {"limit": 100}
            if cursor:
                params["cursor"] = cursor
            query = urllib.parse.urlencode(params)
            _, items = self.request("GET", f"/services?{query}")
            if not isinstance(items, list) or not items:
                break
            for entry in items:
                svc = entry.get("service", entry) if isinstance(entry, dict) else None
                if isinstance(svc, dict) and str(svc.get("name", "")).startswith(f"{prefix}-"):
                    results.append(svc)
            cursor = items[-1].get("cursor") if isinstance(items[-1], dict) else None
            if len(items) < 100 or not cursor:
                break
        return results


def check_ghcr_public(image_ref: str) -> tuple[bool, str]:
    """Verify anonymous pull access for ghcr.io images so Render Free can pull without creds."""
    if not image_ref.startswith("ghcr.io/"):
        return True, "non-ghcr image"
    repo_with_tag = image_ref[len("ghcr.io/") :]
    repo = repo_with_tag.split("@")[0].split(":")[0]
    token_url = f"https://ghcr.io/token?service=ghcr.io&scope=repository:{repo}:pull"
    try:
        with urllib.request.urlopen(urllib.request.Request(token_url, headers={"User-Agent": "labelu-preview"}), timeout=15) as r:
            tok = json.loads(r.read().decode("utf-8")).get("token", "")
        if not tok:
            return False, "empty anonymous GHCR token"
        tags_url = f"https://ghcr.io/v2/{repo}/tags/list"
        req = urllib.request.Request(tags_url, headers={"Authorization": f"Bearer {tok}", "User-Agent": "labelu-preview"})
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status == 200, f"HTTP {r.status}"
    except urllib.error.HTTPError as err:
        return False, f"HTTP {err.code}"
    except Exception as exc:
        return False, str(exc)


def wait_for_deploy(client: RenderClient, service_id: str, deploy_id: str, timeout_seconds: int) -> str:
    deadline = time.monotonic() + timeout_seconds
    last_status = "unknown"
    while time.monotonic() < deadline:
        deploy = client.get_deploy(service_id, deploy_id)
        status = str(deploy.get("status", "unknown"))
        if status != last_status:
            print(f"Deploy {deploy_id} status: {status}", flush=True)
            last_status = status
        if status == "live":
            return status
        if status in TERMINAL_DEPLOY_STATES:
            raise RuntimeError(f"Render deploy {deploy_id} ended with status '{status}'")
        time.sleep(8)
    raise TimeoutError(f"Timed out after {timeout_seconds}s waiting for deploy {deploy_id} (last status: {last_status})")


def write_github_outputs(outputs: dict[str, str]) -> None:
    gh_out = os.environ.get("GITHUB_OUTPUT")
    if not gh_out:
        return
    with open(gh_out, "a", encoding="utf-8") as fh:
        for key, value in outputs.items():
            fh.write(f"{key}={value}\n")


def service_name_for_pr(pr_number: int, prefix: str = "labelu-pr") -> str:
    return f"{prefix}-{pr_number}"


def cmd_deploy(args: argparse.Namespace) -> int:
    api_key = os.environ.get("RENDER_API_KEY", "").strip()
    if not api_key:
        print("ERROR: RENDER_API_KEY environment variable is required.", file=sys.stderr)
        return 1

    registry_cred_id = os.environ.get("RENDER_REGISTRY_CREDENTIAL_ID", "").strip() or None
    if not registry_cred_id:
        is_pub, detail = check_ghcr_public(args.image)
        if not is_pub:
            pkg_name = args.image[len("ghcr.io/") :].split(":")[0].split("/")[-1]
            owner = args.image[len("ghcr.io/") :].split("/")[0]
            print(
                f"WARNING: Anonymous pull check for {args.image} returned {detail}. "
                f"If Render fails to pull the image, make the GHCR package public at "
                f"https://github.com/orgs/{owner}/packages/container/{pkg_name}/settings "
                f"or set RENDER_REGISTRY_CREDENTIAL_ID.",
                file=sys.stderr,
                flush=True,
            )

    client = RenderClient(api_key)
    owner_id = client.resolve_owner_id(os.environ.get("RENDER_OWNER_ID"))
    svc_name = service_name_for_pr(args.pr, args.prefix)
    print(f"Using Render ownerId={owner_id}, service={svc_name}, image={args.image}", flush=True)

    existing = client.find_service_by_name(svc_name)
    if existing:
        service_id = existing["id"]
        preview_url = (existing.get("serviceDetails") or {}).get("url", "")
        dashboard_url = existing.get("dashboardUrl", "")
        print(f"Found existing Render service {service_id} ({preview_url}); triggering image deploy...", flush=True)
        deploy = client.trigger_image_deploy(service_id, args.image)
        deploy_id = deploy["id"]
    else:
        print(f"Creating new Render free web service {svc_name}...", flush=True)
        service, deploy_id = client.create_image_web_service(
            name=svc_name,
            owner_id=owner_id,
            image_path=args.image,
            region=args.region,
            pr_number=args.pr,
            frontend_source=args.frontend_source,
            registry_credential_id=registry_cred_id,
        )
        service_id = service["id"]
        preview_url = (service.get("serviceDetails") or {}).get("url", "")
        dashboard_url = service.get("dashboardUrl", "")
        print(f"Created Render service {service_id} ({preview_url}), deployId={deploy_id}", flush=True)

    if deploy_id and args.wait_seconds > 0:
        wait_for_deploy(client, service_id, deploy_id, args.wait_seconds)

    if preview_url:
        # Best-effort health check against /docs
        try:
            with urllib.request.urlopen(urllib.request.Request(f"{preview_url.rstrip('/')}/docs", headers={"User-Agent": "labelu-preview"}), timeout=30) as resp:
                print(f"Health check {preview_url}/docs -> HTTP {resp.status}", flush=True)
        except Exception as exc:
            print(f"Health check note for {preview_url}/docs: {exc}", flush=True)

    write_github_outputs(
        {
            "service_id": service_id,
            "service_name": svc_name,
            "preview_url": preview_url,
            "dashboard_url": dashboard_url,
            "deploy_id": deploy_id or "",
        }
    )
    print(f"PREVIEW_URL={preview_url}", flush=True)
    return 0


def cmd_destroy(args: argparse.Namespace) -> int:
    api_key = os.environ.get("RENDER_API_KEY", "").strip()
    if not api_key:
        print("ERROR: RENDER_API_KEY environment variable is required.", file=sys.stderr)
        return 1

    client = RenderClient(api_key)
    svc_name = service_name_for_pr(args.pr, args.prefix)
    existing = client.find_service_by_name(svc_name)
    if not existing:
        print(f"No Render service named '{svc_name}' found; nothing to destroy.", flush=True)
        write_github_outputs({"destroyed": "false", "service_name": svc_name})
        return 0

    service_id = existing["id"]
    print(f"Deleting Render service {service_id} ({svc_name})...", flush=True)
    client.delete_service(service_id)
    print(f"Deleted Render service {service_id}.", flush=True)
    write_github_outputs({"destroyed": "true", "service_id": service_id, "service_name": svc_name})
    return 0


def cmd_reap(args: argparse.Namespace) -> int:
    """Delete any Render preview services whose corresponding GitHub PR is closed."""
    api_key = os.environ.get("RENDER_API_KEY", "").strip()
    if not api_key:
        print("ERROR: RENDER_API_KEY environment variable is required.", file=sys.stderr)
        return 1

    gh_token = os.environ.get("GH_TOKEN", "").strip() or os.environ.get("GITHUB_TOKEN", "").strip()
    gh_headers = {"Accept": "application/vnd.github+json", "User-Agent": "labelu-pr-preview/1.0"}
    if gh_token:
        gh_headers["Authorization"] = f"Bearer {gh_token}"

    client = RenderClient(api_key)
    services = client.list_services_by_prefix(args.prefix)
    print(f"Found {len(services)} Render preview service(s) with prefix '{args.prefix}-'", flush=True)

    reaped = 0
    for svc in services:
        name = str(svc.get("name", ""))
        suffix = name[len(args.prefix) + 1 :]
        if not suffix.isdigit():
            continue
        pr_num = int(suffix)
        pr_url = f"https://api.github.com/repos/{args.repo}/pulls/{pr_num}"
        try:
            with urllib.request.urlopen(urllib.request.Request(pr_url, headers=gh_headers), timeout=20) as resp:
                pr_data = json.loads(resp.read().decode("utf-8"))
            state = pr_data.get("state")
        except urllib.error.HTTPError as err:
            if err.code == 404:
                state = "closed"
            else:
                print(f"Skipping {name}: GitHub API HTTP {err.code}", flush=True)
                continue

        if state != "open":
            print(f"Reaping {name} (service_id={svc['id']}, PR #{pr_num} state={state})...", flush=True)
            client.delete_service(svc["id"])
            reaped += 1
        else:
            print(f"Keeping {name} (PR #{pr_num} is still open).", flush=True)

    print(f"Reaped {reaped} closed PR preview service(s).", flush=True)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Manage LabelU PR preview services on Render")
    sub = parser.add_subparsers(dest="command", required=True)

    p_dep = sub.add_parser("deploy", help="Create or update a PR preview web service on Render")
    p_dep.add_argument("--pr", type=int, required=True, help="Pull request number")
    p_dep.add_argument("--image", required=True, help="Full container image reference (e.g. ghcr.io/...:tag)")
    p_dep.add_argument("--region", default=os.environ.get("RENDER_REGION", "singapore"), help="Render region")
    p_dep.add_argument("--prefix", default="labelu-pr", help="Render service name prefix")
    p_dep.add_argument("--frontend-source", default="release", help="Frontend bundle version/source label")
    p_dep.add_argument("--wait-seconds", type=int, default=360, help="Max seconds to wait for deploy to go live")
    p_dep.set_defaults(func=cmd_deploy)

    p_del = sub.add_parser("destroy", help="Delete a PR preview web service on Render")
    p_del.add_argument("--pr", type=int, required=True, help="Pull request number")
    p_del.add_argument("--prefix", default="labelu-pr", help="Render service name prefix")
    p_del.set_defaults(func=cmd_destroy)

    p_reap = sub.add_parser("reap", help="Delete preview services whose GitHub PRs are closed")
    p_reap.add_argument("--repo", default="opendatalab/labelU", help="GitHub repository (owner/repo)")
    p_reap.add_argument("--prefix", default="labelu-pr", help="Render service name prefix")
    p_reap.set_defaults(func=cmd_reap)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
