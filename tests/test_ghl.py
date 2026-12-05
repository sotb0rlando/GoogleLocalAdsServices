from lsa_sync.ghl import GhlClient


class Resp:
    def __init__(self, status, data):
        self.status_code, self._data = status, data
        self.content = b"x"
        self.text = str(data)

    def json(self):
        return self._data


class FakeSession:
    def __init__(self, responses):
        self.headers = {}
        self.responses = list(responses)
        self.requests = []

    def request(self, method, url, timeout=None, **kw):
        self.requests.append((method, url, kw.get("json")))
        return self.responses.pop(0)


def test_headers_and_upsert():
    s = FakeSession([Resp(200, {"new": True, "contact": {"id": "abc"}})])
    g = GhlClient("tok", "loc1", session=s)
    assert s.headers["Authorization"] == "Bearer tok" and s.headers["Version"] == "2021-07-28"
    assert g.upsert_contact(phone="+15555550100", name="Pat Q Doe", source="Google LSA",
                            tags=["lsa-lead"]) == ("abc", True)
    method, url, body = s.requests[0]
    assert url.endswith("/contacts/upsert")
    assert body["firstName"] == "Pat" and body["lastName"] == "Q Doe" and body["locationId"] == "loc1"


def test_custom_value_create_update_and_skip_unchanged():
    s = FakeSession([
        Resp(200, {"customValues": [{"id": "cv1", "name": "GBP Rating", "value": "4.8"}]}),
        Resp(200, {"customValue": {"id": "cv2", "name": "LSA Spend 30d", "value": "10.00"}}),
        Resp(200, {}),
    ])
    g = GhlClient("tok", "loc1", session=s)
    g.set_custom_value("GBP Rating", "4.8")          # unchanged: only the initial GET
    g.set_custom_value("LSA Spend 30d", "10.00")     # create
    g.set_custom_value("GBP Rating", "4.9")          # update
    assert [r[0] for r in s.requests] == ["GET", "POST", "PUT"]
    assert s.requests[2][1].endswith("/customValues/cv1")


def test_retries_on_429(monkeypatch):
    monkeypatch.setattr("lsa_sync.ghl.time.sleep", lambda s: None)
    s = FakeSession([Resp(429, {}), Resp(200, {"customValues": []})])
    assert GhlClient("t", "l", session=s).check_access() == 0
