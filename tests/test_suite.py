import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"
PREFLIGHT = SKILLS / "shopee-my-listing-workflow/runtime/preflight.py"
INSTALLER = ROOT / "scripts/install_suite.py"


def run(script, *args, code=0, cwd=ROOT):
    output = subprocess.run(
        [sys.executable, "-X", "utf8", str(script), *map(str, args)],
        cwd=cwd, capture_output=True, encoding="utf-8", timeout=45,
    )
    if output.returncode != code:
        raise AssertionError((output.returncode, output.stdout, output.stderr))
    return output.stdout


class SuiteTests(unittest.TestCase):
    def test_install_and_preserve_modified_copy(self):
        with tempfile.TemporaryDirectory(prefix="技能 测试 ") as temp:
            target = Path(temp) / "skills"
            args = ["--destination", target, "--config", Path(temp) / "missing.json"]
            run(INSTALLER, *args)
            self.assertFalse(target.exists())
            run(INSTALLER, *args, "--apply")
            receipt = json.loads((target / ".shopee-my-suite.json").read_text(encoding="utf-8"))
            self.assertEqual(len(receipt["files"]), 8)
            self.assertIn("SKILL.md", receipt["files"]["shopee-light-export-listing"])
            self.assertIn("references/account-and-fulfillment.md", receipt["files"]["shopee-light-export-listing"])
            for skill, files in receipt["files"].items():
                for relative, digest in files.items():
                    self.assertEqual(hashlib.sha256((target / skill / relative).read_bytes()).hexdigest(), digest)
            installed_preflight = target / PREFLIGHT.relative_to(SKILLS)
            run(installed_preflight, "--config", args[-1], "--stage", "install")
            edited = target / "miaoshou-listing-edit/SKILL.md"
            edited.write_text("local edit", encoding="utf-8")
            run(INSTALLER, *args, "--apply", code=2)
            self.assertEqual(edited.read_text(encoding="utf-8"), "local edit")
            run(INSTALLER, *args, "--apply", "--adopt")
            receipt = json.loads((target / ".shopee-my-suite.json").read_text(encoding="utf-8"))
            backup = Path(receipt["backup"]) / edited.relative_to(target)
            self.assertEqual(backup.read_text(encoding="utf-8"), "local edit")

    def test_required_stage_and_config_reload(self):
        with tempfile.TemporaryDirectory(prefix="工作区 ") as temp:
            project = Path(temp)
            config = project / "配置.json"
            args = ["--config", config, "--stage", "prepare", "--json"]
            missing = json.loads(run(PREFLIGHT, *args, cwd=project, code=1))
            self.assertEqual(missing["checks"]["workspace"]["status"], "待配置")
            self.assertFalse(config.exists())
            config.write_text(json.dumps({"schema": 1, "workspace": {"archive_dir": "归档 目录"}}), encoding="utf-8")
            ready = json.loads(run(PREFLIGHT, *args, cwd=project))
            self.assertTrue(ready["ready"])
            self.assertFalse((project / "归档 目录").exists())
            store = json.loads(run(PREFLIGHT, "--config", config, "--stage", "store", "--json", cwd=project, code=1))
            self.assertEqual(store["checks"]["seller"]["status"], "待验证")
            self.assertFalse(store["ready"])
            config.write_text('{"schema": 1, "workspace": {"root": 3}}', encoding="utf-8")
            run(PREFLIGHT, *args, cwd=project, code=2)

    def test_selection_reports_distinct_causes_and_web_fallback(self):
        with tempfile.TemporaryDirectory() as temp:
            config = Path(temp) / "config.json"
            business = {"selection_document_url": "https://example.invalid/sheets/demo?sheet=source"}
            args = ["--config", config, "--stage", "selection", "--json",
                    "--ledger-api", "unavailable", "--browser-state", "blank"]

            def save():
                config.write_text(json.dumps({"schema": 1, "business": business}), encoding="utf-8")

            save()
            result = json.loads(run(PREFLIGHT, *args, code=1))
            checks = result["checks"]
            self.assertEqual(checks["selection"]["status"], "待配置")
            self.assertEqual(checks["ledger"]["status"], "缺失")
            self.assertIn("空白标签", checks["browser"]["detail"])

            business["selection_sheet_id"] = "wrong"
            save()
            result = json.loads(run(PREFLIGHT, *args, code=1))
            self.assertIn("不一致", result["checks"]["selection"]["detail"])

            business["selection_sheet_id"] = "source"
            save()
            result = json.loads(run(PREFLIGHT, *args, "--selection-route", "web", code=1))
            self.assertEqual(result["checks"]["selection_web"]["status"], "待验证")
            fallback = [*args[:-1], "verified", "--selection-route", "web"]
            result = json.loads(run(PREFLIGHT, *fallback))
            self.assertTrue(result["ready"])
            self.assertFalse(result["checks"]["ledger"]["required"])
            sync = json.loads(run(PREFLIGHT, *fallback, "--stage", "sync", code=1))
            self.assertTrue(sync["checks"]["ledger"]["required"])

    def test_ledger_checks_configured_cli_outside_path(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            config = root / "config.json"
            executable = root / "lark-cli-local"
            config.write_text(json.dumps({"schema": 1, "workspace": {
                "root": str(root), "lark_cli": executable.name,
            }}), encoding="utf-8")
            args = ["--config", config, "--stage", "selection", "--json"]
            missing = json.loads(run(PREFLIGHT, *args, code=1))
            self.assertEqual(missing["checks"]["ledger"]["status"], "待配置")
            executable.touch()
            found = json.loads(run(PREFLIGHT, *args, code=1))
            self.assertEqual(found["checks"]["ledger"]["status"], "待验证")
            self.assertIn("本机配置", found["checks"]["ledger"]["detail"])

    def test_profit_and_sls_billing(self):
        calc = SKILLS / "shopee-my-pricing-fill/scripts/calculate_sls_fee.py"
        fee = json.loads(run(calc, "--weights-kg", "0.2", "0.201"))
        self.assertEqual(fee["pricing_basis"], "per_sku_actual_weight")
        self.assertEqual(
            [(sku["weight_g"], sku["billed_steps"], sku["seller_sls_hidden_fee_myr"])
             for sku in fee["sku_calculations"]],
            [("200", 20, "3.00"), ("201", 21, "3.15")],
        )
        calc = SKILLS / "shopee-my-listing-review/scripts/calculate_profit.py"
        with tempfile.TemporaryDirectory() as temp:
            scenario = Path(temp) / "案例.json"
            scenario.write_text(json.dumps({
                "revenue_myr": "10.00", "myr_per_cny": "0.6",
                "costs": [{"name": "货源", "amount": "10", "currency": "CNY"}],
                "fees": [{"name": "平台", "base_myr": "10", "rate": "0.05"}],
            }), encoding="utf-8")
            result = json.loads(run(calc, scenario))
        self.assertEqual(result["profit_myr"], "3.50")

    def test_jpeg_archive_and_size_limit(self):
        scripts = SKILLS / "product-image-localization/scripts"
        with tempfile.TemporaryDirectory(prefix="图片 测试 ") as temp:
            folder = Path(temp)
            source = folder / "原图.png"
            output = folder / "归档图片"
            Image.new("RGBA", (16, 8), (255, 0, 0, 128)).save(source)
            run(scripts / "prepare_images.py", "--jpg-dir", output, source)
            result, = list(output.glob("*.jpg"))
            with Image.open(result) as picture:
                self.assertEqual(picture.format, "JPEG")
                self.assertEqual(picture.size, (16, 8))
            run(scripts / "check_image_sizes.py", result)
            result.write_bytes(bytes(2_000_000))
            run(scripts / "check_image_sizes.py", result, code=1)


if __name__ == "__main__":
    unittest.main()
