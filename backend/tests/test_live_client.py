"""Live-client tests against fake client only (no network, no key)."""
from __future__ import annotations
from backend.ember.client import LiveEmberClient, normalize_tags_value, TagResult
from backend.ember.runner import parse_2a_numbered, parse_2b_json, parse_2c_json

def _fake_post_factory(responses):
    """responses: list of (status, body). Returns (post_fn, calls)."""
    calls = []
    idx = {"i": 0}
    def post(url, headers, payload):
        calls.append((url, headers, payload))
        i = idx["i"]
        idx["i"] += 1
        if i < len(responses):
            return responses[i]
        return responses[-1]
    return post, calls

def _ok_body(content: str):
    return 200, {"choices": [{"message": {"content": content}}]}

class TestNormalize:
    def test_list_value_normalization(self):
        assert normalize_tags_value("vegan, italian") == ["vegan", "italian"]
        assert normalize_tags_value(["Vegan", "Italian"]) == ["vegan", "italian"]
        assert normalize_tags_value(["a, b", "C"]) == ["a", "b", "c"]
        assert normalize_tags_value([["x", "y"], "z"]) == ["x", "y", "z"]
        assert normalize_tags_value("side dish") == ["side dish"]
        assert normalize_tags_value(None) == []
        assert normalize_tags_value("") == []

class TestBatchedCalls:
    def test_tag_batch_parses_json(self):
        post, _calls = _fake_post_factory([_ok_body('[{"item_id":"a1","tags":["pasta","vegan"],"summary":"Tasty pasta.","attributes":{"topic":"pasta"}}]')])
        client = LiveEmberClient(api_key="fake-key", http_post=post, sleep=lambda s: None)
        res = client.tag_batch([{"item_id": "a1", "title": "Pasta", "content": "pasta...", "kind": "note"}])
        assert len(res) == 1
        assert res[0].item_id == "a1"
        assert res[0].tags == ["pasta", "vegan"]
        assert res[0].summary == "Tasty pasta."

    def test_tag_batch_normalizes_string_tags(self):
        post, _ = _fake_post_factory([_ok_body('[{"item_id":"a1","tags":"pasta, vegan","summary":"Tasty.","attributes":{}}]')])
        client = LiveEmberClient(api_key="k", http_post=post, sleep=lambda s: None)
        res = client.tag_batch([{"item_id": "a1", "title": "t", "content": "c", "kind": "note"}])
        assert res[0].tags == ["pasta", "vegan"]

    def test_batch_prompt_mentions_items(self):
        captured = {}
        def post(url, headers, payload):
            captured["prompt"] = payload["messages"][0]["content"]
            return _ok_body('[]')
        client = LiveEmberClient(api_key="k", http_post=post, sleep=lambda s: None)
        client.tag_batch([{"item_id": "x", "title": "Hello", "content": "world", "kind": "note"}])
        assert "Hello" in captured["prompt"]

class TestRetry:
    def test_throttling_retry_429_then_success(self):
        sleeps = []
        post, calls = _fake_post_factory([
            (429, {"error": "throttled"}),
            (429, {"error": "throttled"}),
            _ok_body('[{"item_id":"a","tags":["x"],"summary":"s","attributes":{}}]'),
        ])
        client = LiveEmberClient(api_key="k", http_post=post, sleep=lambda s: sleeps.append(s))
        res = client.tag_batch([{"item_id": "a", "title": "t", "content": "c", "kind": "note"}])
        assert len(calls) == 3
        assert sleeps == [1, 2]
        assert res[0].item_id == "a"

    def test_5xx_backoff_1_2_4(self):
        sleeps = []
        post, calls = _fake_post_factory([
            (500, {"error": "boom"}),
            (502, {"error": "boom"}),
            (503, {"error": "boom"}),
            _ok_body('[{"item_id":"a","tags":["x"],"summary":"s","attributes":{}}]'),
        ])
        client = LiveEmberClient(api_key="k", http_post=post, sleep=lambda s: sleeps.append(s))
        res = client.tag_batch([{"item_id": "a", "title": "t", "content": "c", "kind": "note"}])
        assert len(calls) == 4
        assert sleeps == [1, 2, 4]

    def test_gives_up_after_retries(self):
        post, _ = _fake_post_factory([(500, {"error": "always"})])
        client = LiveEmberClient(api_key="k", http_post=post, sleep=lambda s: None)
        try:
            client.tag_batch([{"item_id": "a", "title": "t", "content": "c", "kind": "note"}])
            assert False, "should have raised"
        except RuntimeError as e:
            assert "500" in str(e)

class TestTimeout:
    def test_default_post_read_timeout_is_not_a_fake_500(self, monkeypatch):
        import urllib.request
        def boom(req, timeout=None):
            raise TimeoutError("The read operation timed out")
        monkeypatch.setattr(urllib.request, "urlopen", boom)
        client = LiveEmberClient(api_key="k", sleep=lambda s: None)
        status, body = client._default_post("https://example.invalid/v1/chat/completions", {}, {"model": "m"})
        assert status == 0
        assert body.get("timeout") is True
        assert "timed out" in body.get("error", "")

    def test_call_llm_reports_timeout_not_500(self):
        post, calls = _fake_post_factory([(0, {"error": "Ember request timed out after 300s", "timeout": True})])
        client = LiveEmberClient(api_key="k", http_post=post, sleep=lambda s: None)
        try:
            client.call_llm("hi")
            assert False, "should have raised"
        except RuntimeError as e:
            assert "timed out" in str(e)
            assert "500" not in str(e)
        assert len(calls) == 4  # initial + 3 retries, then a clear timeout error

    def test_default_read_timeout_is_long(self):
        client = LiveEmberClient(api_key="k", http_post=lambda *a: _ok_body("[]"), sleep=lambda s: None)
        assert client.read_timeout >= 300

class TestParsers:
    def test_parse_2a_numbered(self):
        text = """1. **Cuisine** — dishes by food tradition.
Description: Captures food tradition.
Example Tags: italian, french, japanese, mexican, indian
2. **Diet** — diet patterns.
Description: Captures eating patterns.
Example Tags: vegan, vegetarian, gluten free
"""
        cats = parse_2a_numbered(text)
        assert len(cats) == 2
        assert cats[0]["name"] == "Cuisine"
        assert "italian" in cats[0]["example_tags"]
        assert cats[1]["name"] == "Diet"

    def test_parse_2b_json(self):
        text = '{"category": "Cuisine", "tree": [{"name": "European", "children": [{"name": "Western", "path": "Cuisine/European/Western", "tags": ["french"]}]}]}'
        out = parse_2b_json(text, "Cuisine")
        assert out["category"] == "Cuisine"
        assert out["tree"][0]["name"] == "European"

    def test_parse_2c_strict_enum_and_low(self):
        text = '{"category": "Cuisine", "assignments": [{"item_id": "i1", "assigned_path": "Bad/Path", "confidence": "high"}, {"item_id": "i2", "assigned_path": "Cuisine/European/Western", "confidence": "low"}]}'
        out = parse_2c_json(text, ["Cuisine/European/Western"])
        # bad path -> Uncategorized
        assert out[0]["assigned_path"] == "Uncategorized"
        # low confidence -> Uncategorized
        assert out[1]["assigned_path"] == "Uncategorized" and out[1]["confidence"] == "low"

    def test_run_stored_prompt_substitution(self):
        seen = {}
        def post(url, headers, payload):
            seen["prompt"] = payload["messages"][0]["content"]
            return _ok_body('[{"item_id":"x","tags":[],"summary":"","attributes":{}}]')
        client = LiveEmberClient(api_key="k", http_post=post, sleep=lambda s: None)
        out = client.run_stored_prompt("Cat {{CATEGORY}} tags {{UNIQUE_TAGS_JSON}}", {"{{CATEGORY}}": "Cuisine", "{{UNIQUE_TAGS_JSON}}": '[{"tag":"a","count":1}]'})
        assert "Cuisine" in seen["prompt"]
        assert '"a"' in seen["prompt"]
