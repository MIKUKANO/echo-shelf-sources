"""Offline checks for the public manifest contract."""

import copy
import re
import unittest
from pathlib import Path

from build_index import ROOT, build_payload, validate_manifest
from test_source import _account_fields


class ManifestTest(unittest.TestCase):
    def validate(self, **rules):
        return validate_manifest({
            "id": "demo", "name": "示例", "version": "1.0.0", "lang": "zh",
            "type": "api_json", "description": "示例", "baseUrl": "https://example.org",
            "rules": rules,
        }, "demo", Path("manifest.json"))

    def test_catalog(self):
        self.assertEqual([source["id"] for source in build_payload()["sources"]], ["lrts"])

    def test_subscription_link(self):
        repo = build_payload()["repoUrl"].removeprefix("https://github.com/")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        links = re.findall(r"^```text\n(.*?)\n```$", readme, re.MULTILINE | re.DOTALL)
        self.assertEqual(links, [f"https://raw.githubusercontent.com/{repo}/main/index.min.json"])

    def test_profile_mapping(self):
        fields = {"userId": "id|data.id", "nickname": "name|data.name"}
        for data in [{"id": 42, "name": "demo"}, {"data": {"id": 42, "name": "demo"}}]:
            self.assertEqual(_account_fields(data, fields), {"userId": 42, "nickname": "demo"})
        for uid in [None, -1, "0", False, []]:
            with self.subTest(uid=uid), self.assertRaises(RuntimeError):
                _account_fields({"id": uid}, fields)

    def test_account_contract(self):
        source = next(s for s in build_payload()["sources"] if s["id"] == "lrts")
        bad_status = copy.deepcopy(source)
        del bad_status["rules"]["successValues"]
        with self.assertRaises(ValueError):
            validate_manifest(bad_status, "lrts", Path("manifest.json"))
        self.assertEqual(source["rules"]["progressSync"]["match"], {"entityType": 4, "isDelete": 0})
        for section, changes in [
            ("nativeLogin", {"path": "//other.example/login"}),
            ("nativeLogin", {"captchaAppId": "invalid"}),
            ("nativeLogin", {"privacyUrl": "https://other.example/privacy"}),
            ("nativeLogin", {"password": "invalid"}),
            ("nativeLogin", {"fields": {}}),
            ("progressSync", {"path": "https://other.example/send"}),
            ("progressSync", {"match": {"bookId": 9}}),
            ("progressSync", {"match": {"entityType": True}}),
            ("progressSync", {"fields": {}}),
            ("recent", {"requiresAuth": False}),
        ]:
            data = copy.deepcopy(source)
            data["auth" if section == "nativeLogin" else "rules"][section].update(changes)
            with self.subTest(section=section, changes=changes), self.assertRaises(ValueError):
                validate_manifest(data, "lrts", Path("manifest.json"))

    def test_sms_contract(self):
        source = build_payload()["sources"][0]
        phone = source["auth"]["nativeLogin"]["phoneCode"]
        for changes in [
            {"baseUrl": "http://example.org"}, {"baseUrl": "https://name@example.org"},
            {"path": "/foo/../login"}, {"requestPath": "//host/send"},
            {"path": "/foo//login"}, {"captchaAppId": "bad"},
            {"fields": dict(phone["fields"], code=phone["fields"]["phone"])},
            {"requestExtraFields": {phone["requestFields"]["phone"]: "override"}},
            {"extraFields": {phone["fields"]["code"]: "override"}},
        ]:
            data = copy.deepcopy(source)
            data["auth"]["nativeLogin"]["phoneCode"].update(changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                validate_manifest(data, "lrts", Path("manifest.json"))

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
