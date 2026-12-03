from app import app


def test_home_page():
    client = app.test_client()
    response = client.get("/")
    assert response.status_code == 200


def test_hello_world():
    client = app.test_client()
    response = client.get("/")
    assert b"Hello World" in response.data


def test_invalid_route():
    client = app.test_client()
    response = client.get("/invalid")
    assert response.status_code == 404
