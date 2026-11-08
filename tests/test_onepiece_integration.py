from test_auth import factory


def test_onepiece_is_registered_as_a_protected_hub_application(tmp_path,monkeypatch):
    app=factory(tmp_path,monkeypatch)
    try:
        c=app.test_client()
        home=c.get('/')
        assert b'href="/one-piece/"' in home.data, 'One Piece application is not in the hub'
        response=c.get('/one-piece/')
        assert response.status_code==200
        assert b'id="login-form"' in response.data
        assert b'data-next="/one-piece/"' in response.data
        assert c.get('/api/onepiece').status_code==401
    finally:
        app.extensions['jobs'].close()
