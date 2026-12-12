"""Exercise the private Compose endpoint with a tracked synthetic clip."""
import argparse
import hashlib
import json
from pathlib import Path

import httpx
from websockets.exceptions import InvalidStatus
from websockets.sync.client import connect

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("mode", choices=("seed", "verify"))
parser.add_argument("state", type=Path, help="disposable JSON receipt for this test")
parser.add_argument("--port", type=int, default=8080)
args = parser.parse_args()
origin = f"http://127.0.0.1:{args.port}"
clip = Path(__file__).resolve().parents[1] / "test_data/sutryn_sim_A_8s.mp4"
video = clip.read_bytes()

with httpx.Client(base_url=origin, trust_env=False, timeout=30) as client:
    assert client.get("/health", headers={"Host": "unexpected.invalid"}).status_code == 421
    assert client.get("/health", headers={"Origin": "https://unrelated.invalid"}).status_code == 403
    assert client.get("/health", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert client.get("/health", headers={"Origin": origin}).status_code == 200
    health = client.get("/health").raise_for_status().json()
    assert health["status"] == "ok" and health["service"] == "sutryn-backend"
    assert health["integrations"]["gemini"] == "not_configured", "Use a disposable stack with empty keys"
    if args.mode == "seed":
        with args.state.open("x") as state:
            case = client.post("/api/cases", json={"title": "SUT-19 synthetic smoke test"}).raise_for_status().json()
            api = f"/api/cases/{case['id']}/assets"
            upload = client.post(api, files={"file": (clip.name, video, "video/mp4")}).raise_for_status().json()
            assert upload["asset"]["status"] == "ready"
            json.dump({"case": case["id"], "asset": upload["asset"]["id"], "url": upload["stream_url"]}, state)
    receipt = json.loads(args.state.read_text())
    cid = receipt["case"]
    assert client.get(f"/api/cases/{cid}").raise_for_status().json()["id"] == cid
    asset = client.get(f"/api/cases/{cid}/assets/{receipt['asset']}").raise_for_status().json()
    assert asset["stream_url"] == receipt["url"]
    page = client.get("/").raise_for_status().content
    assert b'type="module"' in page
    for route in ("/cases", "/cases/new", f"/cases/{cid}"):
        assert client.get(route).raise_for_status().content == page
    for route in ("/api/missing", "/anatomy/missing.glb", "/media/missing"):
        assert client.get(route).status_code == 404
    assets = client.get("/anatomy/manifest.json").raise_for_status().json()["assets"]
    assert assets
    for model in assets:
        mesh = client.get(model["glb_url"]).raise_for_status().content
        assert mesh.startswith(b"glTF") and hashlib.sha256(mesh).hexdigest() == model["sha256"]
    url = receipt["url"]
    assert client.head(url).raise_for_status().headers["accept-ranges"] == "bytes"
    assert client.get(url).raise_for_status().content == video
    partial = client.get(url, headers={"Range": "bytes=0-15"})
    assert partial.status_code == 206 and partial.content == video[:16]
    assert partial.headers["content-range"] == f"bytes 0-15/{len(video)}"
    voice = f"ws://127.0.0.1:{args.port}/ws/cases/{cid}/voice"
    try:
        with connect(voice, origin="https://unrelated.invalid", open_timeout=10):
            raise AssertionError("Unexpected cross-origin voice connection")
    except InvalidStatus as denied:
        assert denied.response.status_code == 403
    with connect(voice, origin=origin, open_timeout=10) as ws:
        ws.send(json.dumps({"type": "start"}))
        assert json.loads(ws.recv(timeout=10))["adapter_status"] == "offline_unconfigured"
print(f"{args.mode} passed: case, upload, SPA, {len(assets)} GLBs, media bytes, range and voice WebSocket")
