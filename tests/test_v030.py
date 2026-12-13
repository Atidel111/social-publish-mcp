"""Tests for 0.3.0: validate op, CSV batches, history rotation,
Facebook dry-run screenshot, version sync, wider CDP key map."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from social_publish_mcp import __version__, drivers
from social_publish_mcp.bridge import Bridge
from social_publish_mcp.drivers import facebook as fb
from social_publish_mcp.models import PostJob, PostResult
from social_publish_mcp.page import Page
from social_publish_mcp.runner import Runner, job_from_dict, validate_report
from social_publish_mcp.server import Service, load_jobs_file

from .conftest import FakeExtension
from .fakes import FakePage, FakeTransport
from .test_runner import FakeDrivers, later

ROOT = Path(__file__).resolve().parents[1]
CID = "UC0123456789abcdefABCD_-"


@pytest.fixture
def fake(monkeypatch) -> FakeDrivers:
    f = FakeDrivers(delay=0.05)
    monkeypatch.setattr(drivers, "get", f.get)
    return f


# ------------------------------------------------------------------ version sync
def test_extension_and_package_versions_match():
    manifest = json.loads((ROOT / "extension" / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["version"] == __version__


# ------------------------------------------------------------------ validate_report / validate op
def test_validate_report_plans(tmp_path: Path, video: Path):
    yt_job = job_from_dict({"platform": "youtube", "video": str(video), "title": "", "caption": "First line\nrest",
                            "tags": "a, b"})
    tt_job = job_from_dict({"platform": "tiktok", "video": str(video), "caption": "c",
                            "schedule_at": later(hours=2).replace(minute=3, second=30).isoformat()})
    report = validate_report([yt_job, tt_job])
    assert report[0]["plan"]["title"] == "First line"
    assert report[0]["plan"]["tags"] == ["a", "b"]
    assert any("needs a title" in p for p in report[0]["problems"])
    # TikTok's picker has 5-minute steps: the plan reports the rounded time, not the raw one
    assert "rounded" in report[1]["plan"].get("note", "")
    assert report[1]["plan"]["schedule_at"] != tt_job.schedule_at.isoformat()


async def test_service_validate_needs_no_extension(bridge: Bridge, video: Path, tmp_path: Path):
    svc = Service(bridge)  # hub, no extension connected: validate must still work
    report = await svc.call("validate", {"jobs": [
        {"platform": "youtube", "video": str(video), "title": "", "caption": "First line\nrest"},
        {"platform": "tiktok", "video": str(tmp_path / "missing.mp4"), "caption": "x"},
        {"platform": "youtube", "video": str(video), "title": "T", "caption": "c"},
        {"platform": "youtube", "video": str(video), "title": "T", "caption": "c"},
    ]})
    assert report["ok"] is False
    assert report["jobs"][0]["plan"]["title"] == "First line"
    assert any("needs a title" in p for p in report["jobs"][0]["problems"])
    assert any("not found" in p for p in report["jobs"][1]["problems"])
    assert any("twice" in p for p in report["problems"])  # batch-level duplicate check
    ok = await svc.call("validate", {"jobs": [{"platform": "tiktok", "video": str(video), "caption": "c"}]})
    assert ok["ok"] is True and ok["problems"] == []


async def test_service_validate_works_through_peer(bridge: Bridge, video: Path):
    Service(bridge)
    peer = Service(Bridge(port=bridge.port, home=bridge.home))
    assert await peer.start() == "peer"
    report = await peer.call("validate", {"jobs": [{"platform": "tiktok", "video": str(video), "caption": "c"}]})
    assert report["ok"] is True


# ------------------------------------------------------------------ CSV batches
def test_csv_batch_file(tmp_path: Path):
    (tmp_path / "clip.mp4").write_bytes(b"\x00" * 16)
    (tmp_path / "cap.txt").write_text("caption from file #x\n", encoding="utf-8")
    csv_path = tmp_path / "week.csv"
    csv_path.write_text(
        "platform,video,caption,title,tags,schedule_at,options\n"
        'youtube,clip.mp4,"Hello, world\nsecond line",My Title,tech|arabic,2030-01-01T17:00:00+02:00,'
        '"{""visibility"": ""unlisted""}"\n'
        "tiktok,clip.mp4,plain caption,,,,\n"
        'facebook,clip.mp4,,,,,"{""asset_id"": ""123""}"\n',
        encoding="utf-8")
    jobs, settings = load_jobs_file(csv_path)
    assert settings == {}
    assert [j["platform"] for j in jobs] == ["youtube", "tiktok", "facebook"]
    assert jobs[0]["caption"] == "Hello, world\nsecond line"
    assert jobs[0]["tags"] == ["tech", "arabic"]
    assert jobs[0]["options"] == {"visibility": "unlisted"}
    assert jobs[0]["schedule_at"] == "2030-01-01T17:00:00+02:00"
    assert Path(jobs[0]["video"]).is_absolute() and jobs[0]["video"].endswith("clip.mp4")
    assert jobs[1]["caption"] == "plain caption"
    assert jobs[2]["options"] == {"asset_id": "123"}

    with_caption_file = tmp_path / "cf.csv"
    with_caption_file.write_text("platform,video,caption_file\ntiktok,clip.mp4,cap.txt\n", encoding="utf-8")
    jobs, _ = load_jobs_file(with_caption_file)
    assert jobs[0]["caption"] == "caption from file #x"


def test_csv_errors(tmp_path: Path):
    (tmp_path / "clip.mp4").write_bytes(b"\x00" * 16)
    bad_col = tmp_path / "bad1.csv"
    bad_col.write_text("platform,video,captoin\ntiktok,clip.mp4,x\n", encoding="utf-8")
    with pytest.raises(ValueError, match="unknown column"):
        load_jobs_file(bad_col)
    bad_opts = tmp_path / "bad2.csv"
    bad_opts.write_text("platform,video,options\ntiktok,clip.mp4,not json\n", encoding="utf-8")
    with pytest.raises(ValueError, match="JSON"):
        load_jobs_file(bad_opts)
    too_long = tmp_path / "bad3.csv"
    too_long.write_text("platform,video\ntiktok,clip.mp4,extra\n", encoding="utf-8")
    with pytest.raises(ValueError, match="more values than columns"):
        load_jobs_file(too_long)


def test_json_batch_still_works(tmp_path: Path):
    (tmp_path / "clip.mp4").write_bytes(b"\x00" * 16)
    p = tmp_path / "jobs.json"
    p.write_text(json.dumps({"max_parallel": 2, "jobs": [
        {"platform": "tiktok", "video": "clip.mp4", "caption": "c"}]}), encoding="utf-8")
    jobs, settings = load_jobs_file(p)
    assert settings["max_parallel"] == 2 and jobs[0]["video"].endswith("clip.mp4")


# ------------------------------------------------------------------ history rotation
def test_history_rotation(monkeypatch, tmp_path: Path, video: Path):
    import social_publish_mcp.runner as runner_mod
    monkeypatch.setattr(runner_mod, "HISTORY_MAX_BYTES", 6000)
    monkeypatch.setattr(runner_mod, "HISTORY_KEEP", 5)
    r = Runner(Bridge(port=1, home=tmp_path))
    j = PostJob(platform="tiktok", video=video, caption="c")
    for i in range(20):
        r._record(f"job{i}", j, PostResult("tiktok", True, "published", message="x" * 200),
                  dry_run=False, seconds=1.0)
    lines = r.history_file.read_text(encoding="utf-8").splitlines()
    assert 5 <= len(lines) < 20
    rows = [json.loads(x) for x in lines]  # every line still valid JSON
    assert [row["job_id"] for row in rows] == [f"job{i}" for i in range(20 - len(lines), 20)]
    assert r.history(100)[-1]["job_id"] == "job19"
    assert r.history(-1) == []
    assert r.history_file.stat().st_size <= 6000


# ------------------------------------------------------------------ Facebook dry-run screenshot
async def test_facebook_dry_run_records_screenshot(monkeypatch):
    async def nop(_s):
        return None
    monkeypatch.setattr(fb, "_sleep", nop)
    page = FakePage([
        ("fb:postto", "Post to My Page"),
        ("fb:upload", "done"),
        ("fb:readback", "cap"),
        ("fb:radiochecked", True),
    ])
    j = PostJob(platform="facebook", video="clip.mp4", caption="cap",
                options={"asset_id": "123", "page_name": "My Page"})
    res = await fb.publish(page, j, dry_run=True)
    assert res.ok and res.status == "dry_run"
    assert res.screenshot.startswith("facebook_dry_run")  # parity with the YouTube/TikTok dry runs


# ------------------------------------------------------------------ CDP key map
async def test_type_keys_punctuation():
    t = FakeTransport()
    page = Page(t)
    await page.type_keys("10:30.5")
    downs = [p for m, p in t.sent if m == "Input.dispatchKeyEvent" and p.get("type") == "keyDown"]
    assert [p["code"] for p in downs] == ["Digit1", "Digit0", "Semicolon", "Digit3", "Digit0", "Period", "Digit5"]
    assert [p["text"] for p in downs] == list("10:30.5")
    assert all(p["windowsVirtualKeyCode"] for p in downs)


# ------------------------------------------------------------------ status version hint
async def test_status_reports_extension_version_mismatch(bridge: Bridge, ext: FakeExtension, monkeypatch):
    svc = Service(bridge)
    st = await svc.call("status", {})
    assert "version_mismatch" in st  # the fake extension says it is "test", the server is __version__
    assert __version__ in st["version_mismatch"]


def test_validate_cli_uses_no_bridge(tmp_path, video, monkeypatch, capsys):
    from social_publish_mcp import server

    def should_not_start(*args, **kwargs):
        pytest.fail("offline validation should not start a bridge")

    monkeypatch.setattr(server, "Service", should_not_start)
    batch = tmp_path / "batch.json"
    batch.write_text(json.dumps([{"platform": "tiktok", "video": video.name, "caption": "أهلا"}]), encoding="utf-8")
    with pytest.raises(SystemExit) as result:
        server.main(["validate", str(batch)])
    assert result.value.code == 0
    assert json.loads(capsys.readouterr().out)["ok"]


async def test_validate_reports_bad_row_and_equivalent_time(video):
    from datetime import timedelta, timezone

    from social_publish_mcp.server import validate as validate_jobs

    when = later(hours=1)
    item = {"platform": "tiktok", "video": str(video), "caption": "hello", "schedule_at": when.isoformat()}
    other = {**item, "schedule_at": when.astimezone(timezone(timedelta(hours=2))).isoformat()}
    report = await validate_jobs([item, {**item, "tags": 123}, other])
    assert not report["ok"]
    assert [r["index"] for r in report["jobs"]] == [0, 1, 2]
    assert "tags" in report["jobs"][1]["problems"][0]
    assert "twice" in report["problems"][0]
