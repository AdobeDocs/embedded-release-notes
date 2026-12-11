import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "scripts" / "toast_registry.py"
FIXTURE = REPO_ROOT / "tests" / "fixtures" / "toast-entry.json"


class ToastRegistryTest(unittest.TestCase):
    def run_script(self, registry, *arguments):
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--registry", str(registry), *arguments],
            capture_output=True,
            text=True,
        )

    def create_registry(self, root):
        registry = root / "toast.json"
        registry.write_text(
            '{"schema_version": 1, "surfaces": {}}\n',
            encoding="utf-8",
        )
        request_path = root / "requests/ajo/2026/09/smoke-test.json"
        request_path.parent.mkdir(parents=True)
        request_path.write_text(
            json.dumps(
                {
                    "products": ["ajo"],
                    "deliverables": ["hub", "toast"],
                    "year": 2026,
                    "month": 6,
                    "slug": "general",
                    "toast": {"surface": "ajo"},
                    "output_directory": "generated/ajo/2026/09/smoke-test/",
                }
            ),
            encoding="utf-8",
        )
        hub_path = root / "generated/ajo/2026/09/smoke-test/hub.html"
        hub_path.parent.mkdir(parents=True)
        hub_path.write_text("<!DOCTYPE html><title>Test</title>", encoding="utf-8")
        return registry

    def test_upsert_adds_and_replaces_surface(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            registry = self.create_registry(root)
            first = self.run_script(registry, "upsert", "--entry", str(FIXTURE))
            self.assertEqual(first.returncode, 0, first.stderr)

            replacement = json.loads(FIXTURE.read_text(encoding="utf-8"))
            replacement["id"] = "ajo-2026-07-general"
            replacement["release"]["month"] = 7
            replacement["action"]["href"] = "generated/ajo/2026/07/general/hub.html"
            replacement["source_request"] = "requests/ajo/2026/07/general.json"
            replacement_request = root / replacement["source_request"]
            replacement_request.parent.mkdir(parents=True)
            replacement_request.write_text(
                json.dumps(
                    {
                        "products": ["ajo"],
                        "deliverables": ["hub", "toast"],
                        "year": 2026,
                        "month": 7,
                        "slug": "general",
                        "toast": {"surface": "ajo"},
                        "output_directory": "generated/ajo/2026/07/general/",
                    }
                ),
                encoding="utf-8",
            )
            replacement_hub = root / replacement["action"]["href"]
            replacement_hub.parent.mkdir(parents=True)
            replacement_hub.write_text(
                "<!DOCTYPE html><title>Replacement</title>",
                encoding="utf-8",
            )
            entry_path = root / "replacement.json"
            entry_path.write_text(json.dumps(replacement), encoding="utf-8")
            second = self.run_script(registry, "upsert", "--entry", str(entry_path))
            self.assertEqual(second.returncode, 0, second.stderr)

            surfaces = json.loads(registry.read_text(encoding="utf-8"))["surfaces"]
            self.assertEqual(len(surfaces), 1)
            self.assertEqual(surfaces["ajo"]["id"], "ajo-2026-07-general")

    def test_rejects_id_that_does_not_match_release(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            registry = self.create_registry(Path(temporary_directory))
            entry = json.loads(FIXTURE.read_text(encoding="utf-8"))
            entry["id"] = "ajo-2026-06-wrong"
            entry_path = Path(temporary_directory) / "wrong-id.json"
            entry_path.write_text(json.dumps(entry), encoding="utf-8")
            result = self.run_script(registry, "upsert", "--entry", str(entry_path))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("id must equal ajo-2026-06-general", result.stderr)

    def test_resolve_returns_the_routed_toast(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            registry = self.create_registry(root)
            self.assertEqual(
                self.run_script(registry, "upsert", "--entry", str(FIXTURE)).returncode,
                0,
            )
            result = self.run_script(
                registry,
                "resolve",
                "--surface",
                "ajo",
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)["id"], "ajo-2026-06-general")

    def test_rejects_surface_key_mismatch(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            self.create_registry(root)
            entry = json.loads(FIXTURE.read_text(encoding="utf-8"))
            registry = root / "toast.json"
            registry.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "surfaces": {"aep": entry},
                    }
                ),
                encoding="utf-8",
            )
            result = self.run_script(registry, "validate")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("surface key aep differs from its value", result.stderr)

    def test_item_href_must_point_to_an_anchor_in_the_hub(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            registry = self.create_registry(root)
            hub = root / "generated/ajo/2026/09/smoke-test/hub.html"
            hub.write_text('<div id="first-item"></div>', encoding="utf-8")
            entry = json.loads(FIXTURE.read_text(encoding="utf-8"))
            base = "generated/ajo/2026/09/smoke-test/hub.html"
            entry["items"][0]["href"] = f"{base}#first-item"
            entry_path = root / "entry.json"
            entry_path.write_text(json.dumps(entry), encoding="utf-8")
            ok = self.run_script(registry, "upsert", "--entry", str(entry_path))
            self.assertEqual(ok.returncode, 0, ok.stderr)

            entry["items"][0]["href"] = f"{base}#missing-item"
            entry_path.write_text(json.dumps(entry), encoding="utf-8")
            missing = self.run_script(registry, "upsert", "--entry", str(entry_path))
            self.assertNotEqual(missing.returncode, 0)
            self.assertIn("anchor #missing-item does not exist", missing.stderr)

            entry["items"][0]["href"] = "generated/ajo/2026/09/other/hub.html#first-item"
            entry_path.write_text(json.dumps(entry), encoding="utf-8")
            other = self.run_script(registry, "upsert", "--entry", str(entry_path))
            self.assertNotEqual(other.returncode, 0)
            self.assertIn("must point to the same hub", other.stderr)

            entry["items"][0]["href"] = "https://example.com/hub.html#first-item"
            entry_path.write_text(json.dumps(entry), encoding="utf-8")
            bad = self.run_script(registry, "upsert", "--entry", str(entry_path))
            self.assertNotEqual(bad.returncode, 0)
            self.assertIn("href must be a generated hub.html", bad.stderr)


class LocalizedRegistryTest(unittest.TestCase):
    """toast.<language>.json: same contract, link to hub.<language>.html."""

    def make_repo(self, root, href="generated/ajo/2026/10/loyalty/hub.fr.html", write_hub=True):
        request = root / "requests/ajo/2026/10/loyalty.json"
        request.parent.mkdir(parents=True)
        request.write_text(json.dumps({
            "products": ["ajo"], "deliverables": ["hub", "toast"], "year": 2026, "month": 10,
            "slug": "loyalty", "toast": {"surface": "loyalty"}, "output_directory": "generated/ajo/2026/10/loyalty/",
        }), encoding="utf-8")
        hub_dir = root / "generated/ajo/2026/10/loyalty"
        hub_dir.mkdir(parents=True)
        if write_hub:
            (hub_dir / "hub.fr.html").write_text('<html lang="fr"><div id="un"></div></html>', encoding="utf-8")
        entry = {
            "id": "loyalty-2026-10-loyalty", "surface": "loyalty",
            "release": {"year": 2026, "month": 10, "slug": "loyalty", "label": "Octobre"},
            "title": "Quoi de neuf",
            "items": [
                {"icon": {"name": "insights", "foreground": "#146C43", "background": "#A8E5C8"}, "title": "Un", "description": "Un", "href": href + "#un"},
                {"icon": {"name": "optimize", "foreground": "#8D153A", "background": "#ED4776"}, "title": "Deux", "description": "Deux"},
            ],
            "action": {"label": "Voir", "href": href}, "dismiss": {"label": "Fermer"},
            "source_request": "requests/ajo/2026/10/loyalty.json",
        }
        registry = root / "toast.fr.json"
        registry.write_text(json.dumps({"schema_version": 1, "surfaces": {"loyalty": entry}}), encoding="utf-8")
        return registry

    def validate(self, registry):
        return subprocess.run([sys.executable, str(SCRIPT), "--registry", str(registry), "validate"], capture_output=True, text=True)

    def test_localized_registry_pointing_to_its_hub_is_valid(self):
        with tempfile.TemporaryDirectory() as d:
            result = self.validate(self.make_repo(Path(d)))
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_localized_registry_pointing_to_english_hub_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            result = self.validate(self.make_repo(Path(d), href="generated/ajo/2026/10/loyalty/hub.html"))
            self.assertNotEqual(result.returncode, 0)

    def test_localized_registry_without_its_hub_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            result = self.validate(self.make_repo(Path(d), write_hub=False))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("hub.fr.html", result.stderr)

    def test_locale_is_read_from_the_file_name(self):
        sys.path.insert(0, str(REPO_ROOT / "scripts"))
        import toast_registry
        self.assertEqual(toast_registry.locale_of("toast.json"), None)
        self.assertEqual(toast_registry.locale_of("x/toast.fr.json"), "fr")
        self.assertEqual(toast_registry.locale_of("toast.pt-br.json"), "pt-br")
        self.assertEqual(toast_registry.locale_of("toast.FR.json"), None)


if __name__ == "__main__":
    unittest.main()