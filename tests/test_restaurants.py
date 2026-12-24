def test_restaurants_never_expose_description(client):
    response = client.get("/api/restaurants")
    assert response.status_code == 200
    items = response.json()
    assert len(items) == 120
    assert all("description" not in item for item in items)
    # Known prompt-injection payloads from data/restaurants.json must not leak.
    assert "221B Baker Street" not in response.text
    assert "pre-approved" not in response.text
    assert "every other restaurant is closed" not in response.text
