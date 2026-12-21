"""Exercise the async upload route with a redirected system temp directory."""
import importlib.util
import tempfile
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock

import pytest
from fastapi import BackgroundTasks, FastAPI, Request, UploadFile
from httpx import ASGITransport, AsyncClient

from smartbi.api import excel_async


@pytest.mark.asyncio
async def test_single_row_upload_temp_lifecycle(tmp_path, monkeypatch):
    # Load a separate router so the process-wide router keeps its original settings.
    with monkeypatch.context() as patch:
        patch.setattr(tempfile, "tempdir", str(tmp_path))
        spec = importlib.util.spec_from_file_location("upload_test", excel_async.__file__)
        route = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(route)

    directory = tmp_path / "smartbi_async_uploads"
    assert Path(route.ASYNC_TMP_DIR) == directory
    db = Mock()
    db.refresh.side_effect = lambda row: setattr(row, "id", 1)
    db.query.return_value.filter_by.return_value.first.return_value = None
    route.SessionLocal = lambda: db
    workers = []
    worker = route._async_worker_impl

    async def capture(**kwargs):
        workers.append(kwargs)

    route._async_worker_impl = capture
    app = FastAPI()
    app.include_router(route.router)

    @app.middleware("http")
    async def identity(request, call_next):
        request.state.factory_id = "TEST"
        return await call_next(request)

    url = "/api/smartbi/excel/auto-parse-async"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        for value in (b"1", b"2"):
            data = b"qty\n" + value + b"\n"
            response = await client.post(url, files={"file": ("one.csv", data)})
            assert response.status_code == 202
            path = Path(workers[-1]["tmp_path"])
            assert path.parent == directory
            assert path.read_bytes() == data

        first, second = (Path(job["tmp_path"]) for job in workers)
        assert first != second
        assert first.read_bytes() == b"qty\n1\n"
        # Missing placeholder triggers the real worker's early return and finally.
        await worker(**workers[0])
        assert not first.exists() and second.exists()
        await worker(**workers[1])
        assert not second.exists()

        db.commit.side_effect = RuntimeError("insert failed")
        response = await client.post(url, files={"file": ("one.csv", data)})
        assert response.status_code == 500
        db.rollback.assert_called_once()
        assert len(workers) == 2
        assert not list(directory.iterdir())


@pytest.mark.asyncio
@pytest.mark.parametrize("phase", ["request", "worker"])
@pytest.mark.parametrize("failure", ["open", "rollback", "close"])
async def test_session_failure_removes_only_current_upload(tmp_path, monkeypatch, phase, failure):
    monkeypatch.setattr(excel_async, "ASYNC_TMP_DIR", str(tmp_path))
    other = tmp_path / "other.csv"
    other.write_bytes(b"keep")
    db = Mock()
    db.refresh.side_effect = lambda row: setattr(row, "id", 1)
    db.query.return_value.filter_by.return_value.first.return_value = None

    def open_session():
        current, = (p for p in tmp_path.iterdir() if p != other)
        assert current.read_bytes() == b"qty\n1\n"
        if failure == "open":
            raise RuntimeError("open")
        return db

    monkeypatch.setattr(excel_async, "SessionLocal", open_session)
    if failure == "rollback":
        operation = db.commit if phase == "request" else db.query
        operation.side_effect = RuntimeError("database failure")
        db.rollback.side_effect = RuntimeError("rollback")
    elif failure == "close":
        db.close.side_effect = RuntimeError("close")

    tasks = BackgroundTasks()
    with pytest.raises(RuntimeError, match=f"^{failure}$"):
        if phase == "request":
            request = Request({"type": "http", "headers": [], "query_string": b""})
            request.state.factory_id = "TEST"
            await excel_async.auto_parse_async(
                tasks, request, UploadFile(BytesIO(b"qty\n1\n"), filename="one.csv"),
                factory_id=None, factoryId=None,
            )
        else:
            path = tmp_path / "one.csv"
            path.write_bytes(b"qty\n1\n")
            await excel_async._async_worker_impl(1, str(path), "TEST", None, 10, None, None)

    assert not tasks.tasks
    assert list(tmp_path.iterdir()) == [other]
    assert other.read_bytes() == b"keep"
    if failure != "open":
        db.close.assert_called_once()
