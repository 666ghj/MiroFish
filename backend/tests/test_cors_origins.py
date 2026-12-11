from app import create_app

DEFAULT_CORS_ORIGIN = "http://localhost:3000"


def _preflight(client, origin):
    return client.options(
        "/api/graph/tasks",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "GET",
        },
    )


def _allowed_origin(response):
    return response.headers.get("Access-Control-Allow-Origin")


def test_default_allows_only_the_local_frontend(monkeypatch):
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    app = create_app()
    client = app.test_client()

    allowed = _preflight(client, DEFAULT_CORS_ORIGIN)
    assert _allowed_origin(allowed) == DEFAULT_CORS_ORIGIN

    for origin in ("https://evil.example", "http://localhost:5001"):
        response = _preflight(client, origin)
        assert _allowed_origin(response) is None


def test_get_response_from_an_allowed_origin_has_the_header(monkeypatch):
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    client = create_app().test_client()

    response = client.get("/api/graph/tasks", headers={"Origin": DEFAULT_CORS_ORIGIN})

    assert _allowed_origin(response) == DEFAULT_CORS_ORIGIN


def test_env_value_adds_origins_and_trims_spaces(monkeypatch):
    monkeypatch.setenv(
        "CORS_ORIGINS", " http://app.example , https://admin.example "
    )
    client = create_app().test_client()

    assert _allowed_origin(_preflight(client, "http://app.example")) == "http://app.example"
    assert (
        _allowed_origin(_preflight(client, "https://admin.example"))
        == "https://admin.example"
    )
    assert _allowed_origin(_preflight(client, "https://evil.example")) is None


def test_empty_env_value_falls_back_to_the_default(monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", " , ")
    client = create_app().test_client()

    assert _allowed_origin(_preflight(client, DEFAULT_CORS_ORIGIN)) == DEFAULT_CORS_ORIGIN
    assert _allowed_origin(_preflight(client, "https://evil.example")) is None


def test_wildcard_requires_an_explicit_value(monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", "*")
    client = create_app().test_client()

    # flask-cors echoes the caller's origin for "*"; any origin is allowed.
    assert (
        _allowed_origin(_preflight(client, "https://evil.example"))
        == "https://evil.example"
    )


def test_parse_cors_origins_keeps_lists_and_defaults():
    from app import parse_cors_origins

    assert parse_cors_origins("") == [DEFAULT_CORS_ORIGIN]
    assert parse_cors_origins(None) == [DEFAULT_CORS_ORIGIN]
    assert parse_cors_origins("http://a.example,http://b.example") == [
        "http://a.example",
        "http://b.example",
    ]
    assert parse_cors_origins([" http://a.example ", ""]) == ["http://a.example"]
    assert parse_cors_origins("http://a.example,*") == "*"
