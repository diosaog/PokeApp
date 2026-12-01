"""The owner requested preparation without exposing the roulette in the app."""

import unittest

from fastapi.testclient import TestClient

from app.api.config import APIConfig
from app.api.dependencies import ApiContainer
from app.api.main import create_app


class HiddenRouletteTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app(container=ApiContainer(), config=APIConfig())

    def test_prepared_feature_has_no_public_api_contract(self):
        paths = self.app.openapi()["paths"]
        self.assertFalse(any("roulette" in p or "ruleta" in p for p in paths))

    def test_a_known_prototype_url_cannot_open_or_consume_a_spin(self):
        with TestClient(self.app) as client:
            for path in ("/v1/me/weekly-roulette", "/v1/me/weekly-roulette/spin"):
                for method in ("GET", "POST"):
                    with self.subTest(path=path, method=method):
                        response = client.request(method, path, json={})
                        self.assertEqual(response.status_code, 404)


if __name__ == "__main__":
    unittest.main()
