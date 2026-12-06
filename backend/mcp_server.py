"""Read-only MCP tools for a locally running MiroFish backend."""

import ipaddress
import json
import os
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import urlopen

from mcp.server.fastmcp import FastMCP


def _api_base_url() -> str:
    value = os.environ.get("MIROFISH_API_URL", "http://127.0.0.1:5001").rstrip("/")
    parsed = urlsplit(value)
    if parsed.scheme != "http" or parsed.username or parsed.password:
        raise ValueError("MIROFISH_API_URL must be an HTTP loopback URL")
    if parsed.path not in ("", "/") or parsed.query or parsed.fragment:
        raise ValueError("MIROFISH_API_URL must not include a path, query, or fragment")

    hostname = parsed.hostname or ""
    try:
        is_loopback = ipaddress.ip_address(hostname).is_loopback
    except ValueError:
        is_loopback = hostname.lower() == "localhost"
    if not is_loopback:
        raise ValueError("MIROFISH_API_URL must point to localhost")
    return value


API_BASE_URL = _api_base_url()
mcp = FastMCP("MiroFish")


def _get(path: str, query: dict[str, str | int] | None = None) -> Any:
    url = f"{API_BASE_URL}{path}"
    if query:
        url = f"{url}?{urlencode(query)}"
    try:
        with urlopen(url, timeout=15) as response:
            result = json.load(response)
    except HTTPError as error:
        try:
            details = json.load(error)
        except (json.JSONDecodeError, UnicodeDecodeError):
            details = {}
        message = details.get("error", f"Backend returned HTTP {error.code}")
        raise RuntimeError(str(message)) from None
    except URLError as error:
        raise RuntimeError(
            "MiroFish backend is unavailable at "
            f"{API_BASE_URL}. Start it with `npm run dev`."
        ) from error

    if not isinstance(result, dict) or not result.get("success"):
        if isinstance(result, dict):
            message = result.get("error", "MiroFish backend returned an invalid response")
        else:
            message = "MiroFish backend returned an invalid response"
        raise RuntimeError(str(message))
    return result.get("data", result)


def _limit(value: int) -> int:
    if not 1 <= value <= 100:
        raise ValueError("limit must be between 1 and 100")
    return value


@mcp.tool()
def get_backend_health() -> dict[str, Any]:
    """Check whether the local MiroFish backend is running."""
    try:
        with urlopen(f"{API_BASE_URL}/health", timeout=5) as response:
            result = json.load(response)
    except (HTTPError, URLError) as error:
        raise RuntimeError(f"MiroFish backend health check failed: {error}") from error
    return result


@mcp.tool()
def list_projects(limit: int = 50) -> list[dict[str, Any]]:
    """List local MiroFish projects, with a limit from 1 to 100."""
    return _get("/api/graph/project/list", {"limit": _limit(limit)})


@mcp.tool()
def get_project(project_id: str) -> dict[str, Any]:
    """Get the details of one local MiroFish project."""
    if not project_id.strip():
        raise ValueError("project_id must not be empty")
    return _get(f"/api/graph/project/{quote(project_id, safe='')}")


@mcp.tool()
def list_simulations(project_id: str | None = None) -> list[dict[str, Any]]:
    """List local MiroFish simulations, optionally filtered by project ID."""
    query = {"project_id": project_id} if project_id else None
    return _get("/api/simulation/list", query)


@mcp.tool()
def get_simulation(simulation_id: str) -> dict[str, Any]:
    """Get the details and current status of one MiroFish simulation."""
    if not simulation_id.strip():
        raise ValueError("simulation_id must not be empty")
    return _get(f"/api/simulation/{quote(simulation_id, safe='')}")


@mcp.tool()
def list_reports(
    simulation_id: str | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """List local MiroFish reports, optionally filtered by simulation ID."""
    query: dict[str, str | int] = {"limit": _limit(limit)}
    if simulation_id:
        query["simulation_id"] = simulation_id
    return _get("/api/report/list", query)


@mcp.tool()
def get_report(report_id: str) -> dict[str, Any]:
    """Get the contents and metadata of one MiroFish report."""
    if not report_id.strip():
        raise ValueError("report_id must not be empty")
    return _get(f"/api/report/{quote(report_id, safe='')}")


if __name__ == "__main__":
    mcp.run(transport="stdio")
