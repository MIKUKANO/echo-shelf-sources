"""Offline checks for the public manifest contract."""

import unittest
from pathlib import Path

from build_index import build_payload, validate_manifest


class ManifestTest(unittest.TestCase):
    def validate(self, **rules):
        return validate_manifest({
            "id": "demo", "name": "示例", "version": "1.0.0", "lang": "zh",
            "type": "api_json", "description": "示例", "baseUrl": "https://example.org",
            "rules": rules,
        }, "demo", Path("manifest.json"))

    def test_catalog(self):
        self.assertTrue(build_payload()["sources"])

    def test_valid(self):
        self.validate(
            search={"path": "/search?q={query}", "itemsPath": "list"},
            categories=[{"id": "1", "title": "历史", "query": "历史"}],
            rankings=[{"id": "2", "title": "新书", "periods": {"w": "本周"},
                       "action": {"path": "/charts?p={period}", "itemsPath": "list"}}],
        )

    def test_invalid_feeds(self):
        category = {"id": "demo", "title": "历史", "action": {"path": "/books", "itemsPath": "list"}}
        for rules in [
            {"categories": [category, category]},
            {"categories": [{"id": "a", "title": "历史", "query": "历史"}]},
            {"categories": [dict(category, query="历史")]},
            {"rankings": [dict(category, periods={"w": "本周"})]},
            {"rankings": [dict(category, action={"path": "/rank?p={period}", "itemsPath": "list"})]},
            {"rankings": [dict(category, action={"path": "/rank?p={period}", "itemsPath": "list"},
                               periods={"w": "本周"}, defaultPeriod="m")]},
            {"rankings": [dict(category, action={"path": "/list", "method": "PUT"})]},
            {"latest": {"path": "//other.example/list", "itemsPath": "list"}},
            {"latest": {"path": "/list?test={bad}", "itemsPath": "list"}},
            {"latest": {"path": "/list", "pageSize": False, "itemsPath": "list"}},
        ]:
            with self.subTest(rules=rules), self.assertRaises(ValueError):
                self.validate(**rules)


if __name__ == "__main__":
    unittest.main()
