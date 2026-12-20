"""Exercise the demo CLI without a network, credentials or real workbooks."""
import subprocess
import sys
from unittest.mock import Mock

import pytest
import httpx

from smartbi.scripts import gen_fusion_demo_data as demo


@pytest.fixture
def cli(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "argv", ["demo", "--months", "1", "--domains",
                                      next(iter(demo.DOMAINS)), "--factory", "TEST"])
    monkeypatch.setenv("SMARTBI_DEMO_TOKEN", "synthetic-token")
    monkeypatch.setattr(subprocess, "run", Mock(side_effect=AssertionError("unexpected curl")))
    monkeypatch.setattr(demo.tempfile, "mkdtemp", Mock(return_value=str(tmp_path)))
    monkeypatch.setattr(demo.time, "sleep", lambda _: None)
    send = Mock()

    def capture(request, **kwargs):
        request.read()
        return send(request, **kwargs)

    monkeypatch.setattr(httpx.Client, "send", staticmethod(capture))
    return send


@pytest.mark.parametrize("value", [None, "  ", "bad\nheader"])
def test_invalid_token_stops_before_generation(cli, monkeypatch, capsys, value):
    if value is None:
        monkeypatch.delenv("SMARTBI_DEMO_TOKEN")
    else:
        monkeypatch.setenv("SMARTBI_DEMO_TOKEN", value)
    with pytest.raises(SystemExit) as exc:
        demo.main()
    assert exc.value.code == 2
    assert "SMARTBI_DEMO_TOKEN" in capsys.readouterr().err
    demo.tempfile.mkdtemp.assert_not_called()
    cli.assert_not_called()


def test_authenticated_upload_and_every_poll(cli, capsys):
    cli.side_effect = [Mock(status_code=code, **{"json.return_value": payload})
                       for code, payload in [(202, {"uploadId": 42}),
                                             (200, {"status": "PENDING"}),
                                             (200, {"status": "COMPLETED"})]]
    demo.main()
    post, first, second = cli.call_args_list
    assert post.args[0].method == "POST"
    assert post.args[0].url.raw_path.decode().endswith("/excel/auto-parse-async")
    assert b'name="factory_id"\r\n\r\nTEST' in post.args[0].content
    assert b'name="file"' in post.args[0].content
    for call in (first, second):
        assert call.args[0].method == "GET"
        assert call.args[0].url.raw_path.decode().endswith("/excel/auto-parse-status/42?factory_id=TEST")
    for call in (post, first, second):
        request = call.args[0]
        assert request.headers["Authorization"] == "Bearer synthetic-token"
        assert call.kwargs["follow_redirects"] is False
        assert "synthetic-token" not in str(request.url)
        assert b"synthetic-token" not in (request.content or b"")
    out, err = capsys.readouterr()
    assert "1/1 uploads COMPLETED" in out
    assert "synthetic-token" not in out + err


@pytest.mark.parametrize("code", [302, 401, 403])
def test_http_failure_aborts_without_echo(cli, capsys, code):
    cli.return_value = Mock(status_code=code, text="synthetic-token")
    with pytest.raises(SystemExit) as exc:
        demo.main()
    assert str(code) in str(exc.value)
    assert "synthetic-token" not in str(exc.value) + "".join(capsys.readouterr())
    cli.assert_called_once()


def test_poll_auth_error_stops_immediately(cli):
    cli.side_effect = [Mock(status_code=202, **{"json.return_value": {"uploadId": 42}}),
                       Mock(status_code=401)]
    with pytest.raises(SystemExit, match="HTTP 401"):
        demo.main()
    assert cli.call_count == 2


def test_refuse_remote_plaintext(cli):
    sys.argv.extend(["--base", "http://demo.invalid"])
    with pytest.raises(SystemExit) as exc:
        demo.main()
    assert exc.value.code == 2
    cli.assert_not_called()
