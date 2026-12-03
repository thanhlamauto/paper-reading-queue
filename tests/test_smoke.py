def test_home_redirects_guest_to_search(client):
    response = client.get("/")
    assert response.status_code == 302
    assert response["Location"].endswith("/search/")
