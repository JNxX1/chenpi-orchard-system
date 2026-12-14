"""轻量跟踪：稳定 ID、唯一数确认与 /live 会话接口。"""
import base64

from app.services.tracker import IouTracker

from tests.conftest import make_image


def box(x, y, size=40):
    return {"x1": float(x), "y1": float(y), "x2": float(x + size), "y2": float(y + size)}


def test_tracker_keeps_id_and_counts_unique():
    tracker = IouTracker(confirm_hits=3)
    result = None
    detections = None
    for x in (100, 104, 108):
        detections = [box(x, 100)]
        result = tracker.update(detections)
    assert detections[0]["display_id"] == 1
    assert result["unique"] == 1

    for x in (112, 116, 120):
        detections = [box(x, 100), box(400, 400)]
        result = tracker.update(detections)
    assert result["unique"] == 2
    assert {d["display_id"] for d in detections} == {1, 2}


def test_live_session_returns_track_ids_and_unique(client):
    payload = base64.b64encode(make_image(n_fruits=3).getvalue()).decode()
    body = {"image": "data:image/jpeg;base64," + payload, "session": "unit-test-session"}
    data = None
    for _ in range(3):
        response = client.post("/live/detect", json=body)
        assert response.status_code == 200
        data = response.get_json()
    assert data["tracking"] is True
    assert data["unique"] >= 1
    assert data["boxes"] and all("display_id" in b for b in data["boxes"])

    no_session = client.post("/live/detect",
                             json={"image": "data:image/jpeg;base64," + payload}).get_json()
    assert no_session["tracking"] is False
    assert no_session["unique"] is None
    assert all("track_id" not in b for b in no_session["boxes"])
