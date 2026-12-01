"""Smoke tests for the processed GIS API and decision-support pages."""
import pytest

from app import app


@pytest.fixture
def client():
    app.config.update(TESTING=True)
    with app.test_client() as test_client:
        yield test_client


@pytest.mark.parametrize(
    ("path", "expected_count"),
    [
        ("/api/gis/boundary", 1),
        ("/api/gis/administrative-areas", 7),
        ("/api/gis/flood-risk", 7),
        ("/api/gis/settlements", 126),
        ("/api/gis/settlements-susceptibility", 126),
        ("/api/gis/susceptibility-zones", 16333),
        ("/api/gis/roads", 12136),
        ("/api/gis/waterways", 333),
        ("/api/gis/water-bodies", 61),
    ],
)
def test_gis_feature_collections(client, path, expected_count):
    response = client.get(path)
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["type"] == "FeatureCollection"
    assert len(payload["features"]) == expected_count


@pytest.mark.parametrize(
    "path",
    ["/", "/flood-map.html", "/evacuation-centres.html", "/evacuation-planning.html"],
)
def test_primary_pages_load(client, path):
    response = client.get(path)
    assert response.status_code == 200
    assert b"<html" in response.data.lower()


def test_api_metadata_and_facility_status(client):
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.get_json()["api_schema"] == "gis-susceptibility-v2"

    status = client.get("/api/gis/status").get_json()
    assert status["layers"]["susceptibility-zones"]["available"] is True
    assert status["layers"]["settlements-susceptibility"]["features"] == 126

    facilities = client.get("/api/evacuation-centres")
    assert facilities.status_code == 200
    assert facilities.get_json()["count"] == 0

    destinations = client.get("/api/gis/destinations")
    assert destinations.status_code == 200
    assert destinations.get_json()["count"] == 7


def test_evacuation_preview_reports_modelled_route_exposure(client):
    response = client.post(
        "/api/gis/evacuation-plan",
        json={
            "origin": {"lat": -15.7, "lng": 35.6},
            "destination": {"lat": -15.8, "lng": 35.7},
        },
    )
    assert response.status_code == 200
    result = response.get_json()
    assert result["route_type"] == "straight_line_preview"
    assert result["straight_line_distance_km"] > 0
    assert result["straight_line_susceptibility_share_pct"] is not None
    assert result["potentially_hazardous_segments"]["type"] == "FeatureCollection"
    assert "not a road route" in result["warning"]


def test_evacuation_preview_rejects_missing_coordinates(client):
    response = client.post("/api/gis/evacuation-plan", json={})
    assert response.status_code == 400
