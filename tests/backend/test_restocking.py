"""
Tests for restocking API endpoints.
"""
import pytest


def make_item(**overrides):
    item = {
        "sku": "WDG-001",
        "name": "Industrial Widget Type A",
        "quantity": 10,
        "unit_cost": 12.5,
        "warehouse": "San Francisco",
        "category": "Actuators",
    }
    item.update(overrides)
    return item


class TestRestockingEndpoints:
    """Test suite for restocking-related endpoints."""

    def test_demand_includes_restocking_fields(self, client):
        """Test that demand forecasts carry cost/stock/category/warehouse data."""
        response = client.get("/api/demand")
        assert response.status_code == 200

        data = response.json()
        assert len(data) > 0
        for item in data:
            assert isinstance(item["unit_cost"], (int, float))
            assert item["unit_cost"] > 0
            assert isinstance(item["quantity_on_hand"], int)
            assert item["category"]
            assert item["warehouse"]

    def test_create_restock_order(self, client):
        """Test submitting a restocking order returns lead time details."""
        payload = {
            "budget": 1000,
            "items": [
                make_item(),
                make_item(sku="CTL-330", name="Logic Controller Board",
                          warehouse="London", category="Controllers", unit_cost=65.0, quantity=5),
            ],
        }
        response = client.post("/api/restocking/orders", json=payload)
        assert response.status_code == 200

        order = response.json()
        assert order["order_number"].startswith("RST-")
        assert order["status"] == "Submitted"
        assert abs(order["total_value"] - (10 * 12.5 + 5 * 65.0)) < 0.01
        # Order lead time is the longest item lead time (London Controllers = 18)
        assert order["lead_time_days"] == 18
        assert order["lead_time_days"] == max(i["lead_time_days"] for i in order["items"])
        assert "T" in order["expected_delivery"]

    def test_unknown_warehouse_uses_default_lead_time(self, client):
        """Test that unmapped warehouse/category falls back to the default."""
        payload = {"budget": 500, "items": [make_item(warehouse="Mars", category="Other")]}
        response = client.post("/api/restocking/orders", json=payload)
        assert response.status_code == 200
        assert response.json()["lead_time_days"] == 14

    def test_submitted_order_appears_in_list(self, client):
        """Test that a submitted order is returned by the list endpoint."""
        payload = {"budget": 500, "items": [make_item()]}
        created = client.post("/api/restocking/orders", json=payload).json()

        response = client.get("/api/restocking/orders")
        assert response.status_code == 200

        data = response.json()
        assert isinstance(data, list)
        assert any(o["id"] == created["id"] for o in data)

    def test_create_restock_order_empty_items(self, client):
        """Test that an order without items is rejected."""
        response = client.post("/api/restocking/orders", json={"budget": 100, "items": []})
        assert response.status_code == 400
        assert "detail" in response.json()

    def test_create_restock_order_over_budget(self, client):
        """Test that an order exceeding the budget is rejected."""
        payload = {"budget": 50, "items": [make_item()]}  # total 125
        response = client.post("/api/restocking/orders", json=payload)
        assert response.status_code == 400
        assert "budget" in response.json()["detail"].lower()

    def test_create_restock_order_invalid_quantity(self, client):
        """Test that non-positive quantities are rejected."""
        payload = {"budget": 500, "items": [make_item(quantity=0)]}
        response = client.post("/api/restocking/orders", json=payload)
        assert response.status_code == 400

    def test_create_restock_order_missing_fields(self, client):
        """Test that malformed bodies fail validation."""
        response = client.post("/api/restocking/orders", json={"items": []})
        assert response.status_code == 422
