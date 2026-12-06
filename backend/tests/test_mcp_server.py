import io
import json
from urllib.error import HTTPError
from unittest.mock import patch

import pytest

import mcp_server


def test_api_base_url_only_allows_loopback():
    with patch.dict("os.environ", {"MIROFISH_API_URL": "http://localhost:5001"}):
        assert mcp_server._api_base_url() == "http://localhost:5001"

    with patch.dict("os.environ", {"MIROFISH_API_URL": "http://example.com:5001"}):
        with pytest.raises(ValueError, match="localhost"):
            mcp_server._api_base_url()


def test_limit_is_bounded():
    assert mcp_server._limit(1) == 1
    assert mcp_server._limit(100) == 100
    with pytest.raises(ValueError, match="between 1 and 100"):
        mcp_server._limit(0)
    with pytest.raises(ValueError, match="between 1 and 100"):
        mcp_server._limit(101)


def test_get_returns_backend_data():
    payload = json.dumps({"success": True, "data": [{"project_id": "proj_1"}]}).encode()
    with patch.object(mcp_server, "API_BASE_URL", "http://127.0.0.1:5001"):
        with patch.object(mcp_server, "urlopen", return_value=io.BytesIO(payload)) as open_url:
            result = mcp_server._get("/api/graph/project/list", {"limit": 10})

    assert result == [{"project_id": "proj_1"}]
    assert open_url.call_args.args[0] == "http://127.0.0.1:5001/api/graph/project/list?limit=10"


def test_get_surfaces_backend_http_error():
    error_body = io.BytesIO(b'{"success": false, "error": "Project not found"}')
    error = HTTPError(
        "http://127.0.0.1:5001/api/graph/project/missing",
        404,
        "Not Found",
        None,
        error_body,
    )
    with patch.object(mcp_server, "urlopen", side_effect=error):
        with pytest.raises(RuntimeError, match="Project not found"):
            mcp_server._get("/api/graph/project/missing")
