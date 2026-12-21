"""Automated schema and functional verification for the 0-to-1,000 GTM Agency plugin."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "skills" / "gtm-agency" / "scripts"

ALLOWED_PLUGIN_KEYS = {
    "name",
    "displayName",
    "version",
    "description",
    "logo",
    "suggestedPrompts",
    "author",
    "homepage",
    "repository",
    "disabled",
}

EXPECTED_SKILLS = {
    "gtm-agency",
    "gtm-strategist",
    "gtm-hook-content",
    "gtm-channel-demand",
    "gtm-engineer",
    "gtm-consultative-closer",
    "gtm-revops-expansion",
}

EXPECTED_AGENTS = {
    "gtm-strategist",
    "hook-content-master",
    "channel-demand-master",
    "gtm-engineer",
    "consultative-closer",
    "revops-expansion-master",
}


def parse_frontmatter(path: Path) -> dict[str, str]:
    text = path.read_text(encoding="utf-8")
    match = re.match(r"^---\r?\n(.*?)\r?\n---\r?\n", text, flags=re.DOTALL)
    if not match:
        return {}
    block = match.group(1)
    result: dict[str, str] = {}
    current_key = None
    for line in block.splitlines():
        if re.match(r"^[a-zA-Z0-9_-]+\s*:", line):
            key, val = line.split(":", 1)
            current_key = key.strip()
            result[current_key] = val.strip()
        elif current_key and (line.startswith(" ") or line.startswith("\t")):
            result[current_key] = (result[current_key] + " " + line.strip()).strip()
    return result


def run_script(script_name: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / script_name), *args],
        capture_output=True,
        text=True,
        check=False,
    )


class TestPluginSchema(unittest.TestCase):
    def test_plugin_json_valid(self) -> None:
        manifest_path = REPO_ROOT / "plugin.json"
        self.assertTrue(manifest_path.exists(), "plugin.json must exist at repo root")
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        unknown = set(data.keys()) - ALLOWED_PLUGIN_KEYS
        self.assertEqual(unknown, set(), f"Unknown top-level keys in plugin.json: {unknown}")
        self.assertEqual(data.get("name"), "gtm-agency")
        self.assertTrue(data.get("description"))
        self.assertEqual(len(data.get("suggestedPrompts", [])), 3)

    def test_rules_agents_md_has_no_frontmatter(self) -> None:
        rules_path = REPO_ROOT / "rules" / "AGENTS.md"
        self.assertTrue(rules_path.exists())
        text = rules_path.read_text(encoding="utf-8")
        self.assertFalse(text.startswith("---"), "rules/AGENTS.md must be plain markdown without frontmatter")

    def test_all_skills_frontmatter(self) -> None:
        skills_root = REPO_ROOT / "skills"
        discovered = {p.name for p in skills_root.iterdir() if p.is_dir()}
        self.assertEqual(discovered, EXPECTED_SKILLS)
        for skill_name in EXPECTED_SKILLS:
            skill_md = skills_root / skill_name / "SKILL.md"
            self.assertTrue(skill_md.exists(), f"Missing {skill_md}")
            fm = parse_frontmatter(skill_md)
            self.assertEqual(fm.get("name"), skill_name, f"Frontmatter name mismatch in {skill_md}")
            self.assertTrue(fm.get("description"), f"Missing description in {skill_md}")

    def test_all_agents_frontmatter(self) -> None:
        agents_root = REPO_ROOT / "agents"
        discovered = {p.stem for p in agents_root.glob("*.md")}
        self.assertEqual(discovered, EXPECTED_AGENTS)
        for agent_name in EXPECTED_AGENTS:
            agent_md = agents_root / f"{agent_name}.md"
            fm = parse_frontmatter(agent_md)
            self.assertEqual(fm.get("name"), agent_name, f"Agent frontmatter name mismatch in {agent_md}")
            self.assertTrue(fm.get("description"), f"Missing description in {agent_md}")
            self.assertEqual(fm.get("subagent"), "true")
            self.assertEqual(fm.get("mainAgent"), "false")
            self.assertIn("read_file", fm.get("tools", ""))


class TestHelperScripts(unittest.TestCase):
    def test_init_workspace_and_validate_gate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proc = run_script("init_gtm_workspace.py", "--product", "Acme Guard AI", "--root", tmp)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["product_slug"], "acme-guard-ai")
            ws = Path(payload["workspace_path"])
            self.assertTrue((ws / "state.json").exists())
            self.assertTrue((ws / "01-foundation" / "play-card.md").exists())

            # Gate 1 should FAIL on fresh templates with [TBD]
            gate_fail = run_script("validate_gate.py", "--workspace", str(ws), "--phase", "1")
            self.assertEqual(gate_fail.returncode, 1)
            fail_data = json.loads(gate_fail.stdout)
            self.assertFalse(fail_data["passed"])
            self.assertGreaterEqual(len(fail_data["issues"]), 4)

            # Fill all Phase 1 files and mark founder sign-off
            for rel in [
                "01-foundation/product-dossier.md",
                "01-foundation/play-card.md",
                "01-foundation/manifesto.md",
                "06-revops/rome-plan.md",
            ]:
                p = ws / rel
                txt = p.read_text(encoding="utf-8")
                txt = re.sub(r"\[TBD[^\]]*\]", "Validated concrete value", txt)
                txt = txt.replace("[PENDING]", "APPROVED 2026-12-08")
                p.write_text(txt, encoding="utf-8")

            gate_pass = run_script("validate_gate.py", "--workspace", str(ws), "--phase", "1")
            self.assertEqual(gate_pass.returncode, 0, gate_pass.stdout)
            self.assertTrue(json.loads(gate_pass.stdout)["passed"])

    def test_readability_check(self) -> None:
        good = run_script(
            "readability_check.py",
            "--text",
            "Stop losing deals each week. Fix your sales page in ten minutes. Book a free call now.",
        )
        self.assertEqual(good.returncode, 0, good.stdout)
        good_data = json.loads(good.stdout)
        self.assertTrue(good_data["passed"])
        self.assertLessEqual(good_data["flesch_kincaid_grade"], 4.0)

        bad = run_script(
            "readability_check.py",
            "--text",
            "Leverage our next-generation synergistic enterprise-grade ecosystem to holistically orchestrate and revolutionize multi-stakeholder organizational paradigms.",
        )
        self.assertEqual(bad.returncode, 1)
        bad_data = json.loads(bad.stdout)
        self.assertFalse(bad_data["passed"])
        self.assertIn("synergistic", bad_data["jargon_flags"])

    def test_unit_economics(self) -> None:
        # Healthy 30-day payback & >=3:1 LTGP:CAC
        p1 = run_script(
            "unit_economics.py",
            "ltgp-cac",
            "--price-monthly", "500",
            "--cogs-monthly", "100",
            "--lifetime-months", "12",
            "--cac", "1000",
            "--upfront-fee", "1600",
        )
        self.assertEqual(p1.returncode, 0, p1.stderr)
        d1 = json.loads(p1.stdout)
        self.assertEqual(d1["ltgp"], 6400.0)
        self.assertEqual(d1["ltgp_to_cac_ratio"], 6.4)
        self.assertTrue(d1["meets_3_to_1_minimum"])
        self.assertTrue(d1["meets_30_day_payback"])
        self.assertTrue(d1["meets_2x_month_1_golden_rule"])

        # Reverse funnel
        p2 = run_script(
            "unit_economics.py",
            "reverse-funnel",
            "--target-customers", "10",
            "--visitor-to-optin", "0.05",
            "--optin-to-sql", "0.25",
            "--sql-to-close", "0.20",
            "--cost-per-visitor", "0.50",
        )
        self.assertEqual(p2.returncode, 0, p2.stderr)
        d2 = json.loads(p2.stdout)
        self.assertEqual(d2["required_volume"]["qualified_sqls"], 50)
        self.assertEqual(d2["required_volume"]["optins"], 200)
        self.assertEqual(d2["required_volume"]["visitors"], 4000)

        # +20% Pricing ladder
        p3 = run_script("unit_economics.py", "pricing-ladder", "--base-price", "1000", "--tiers", "3")
        self.assertEqual(p3.returncode, 0, p3.stderr)
        d3 = json.loads(p3.stdout)
        self.assertEqual(d3["ladder"][0]["unit_price"], 1000.0)
        self.assertEqual(d3["ladder"][1]["unit_price"], 1200.0)
        self.assertEqual(d3["ladder"][2]["unit_price"], 1440.0)

    def test_company_universe(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            csv_file = str(Path(tmp) / "company-universe.csv")
            r_init = run_script("company_universe.py", "init", "--file", csv_file)
            self.assertEqual(r_init.returncode, 0, r_init.stderr)

            r_add1 = run_script(
                "company_universe.py",
                "add",
                "--file", csv_file,
                "--account-name", "Beta SaaS",
                "--domain", "betasaas.io",
                "--buying-complexity", "Mid-Market",
                "--growth-signal", "Series B hiring 12 AEs",
                "--tech-stack", "Stripe, PostHog",
                "--pain-trigger", "SOC2 deadline in 60 days",
                "--traffic-rank", "Top 50k",
            )
            self.assertEqual(r_add1.returncode, 0, r_add1.stderr)
            self.assertEqual(json.loads(r_add1.stdout)["account"]["icp_score"], "100")

            # Duplicate domain should be detected cleanly
            r_dup = run_script(
                "company_universe.py",
                "add",
                "--file", csv_file,
                "--account-name", "Beta SaaS Dup",
                "--domain", "betasaas.io",
            )
            self.assertEqual(json.loads(r_dup.stdout)["status"], "duplicate")

            r_top = run_script("company_universe.py", "export-top", "--file", csv_file, "--min-score", "80")
            self.assertEqual(r_top.returncode, 0, r_top.stderr)
            top_data = json.loads(r_top.stdout)
            self.assertEqual(top_data["returned"], 1)
            self.assertEqual(top_data["accounts"][0]["domain"], "betasaas.io")

    def test_export_top_empty_universe(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = Path(tmp) / "accounts.csv"
            for content in ("", "account_name,domain,icp_score\n"):
                with self.subTest(content=content):
                    csv_path.write_text(content, encoding="utf-8")
                    result = run_script("company_universe.py", "export-top", "--file", str(csv_path))
                    self.assertEqual(result.returncode, 0, result.stderr)
                    data = json.loads(result.stdout)
                    for field in ("total_accounts", "matched_accounts", "returned"):
                        self.assertEqual(data[field], 0)
                    self.assertEqual(data["accounts"], [])

    def test_phase_two_requires_a_researched_account(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            hooks = workspace / "02-creative/hook-cram-session.md"
            accounts = workspace / "04-engineering/company-universe.csv"
            hooks.parent.mkdir()
            accounts.parent.mkdir()
            hooks.write_text("Ready for review", encoding="utf-8")
            args = ("validate_gate.py", "--workspace", tmp, "--phase", "2")
            header = "account_name,domain\n"
            accounts.write_text(header + "  \n", encoding="utf-8")
            blocked = run_script(*args)
            self.assertEqual(blocked.returncode, 1, blocked.stderr)
            report = json.loads(blocked.stdout)
            self.assertFalse(report["passed"])
            self.assertEqual(len(report["issues"]), 1)
            self.assertIn(accounts.name, report["issues"][0])

            accounts.write_text(header + "Acme,acme.example\n", encoding="utf-8")
            ready = run_script(*args)
            self.assertEqual(ready.returncode, 0, ready.stderr)
            self.assertTrue(json.loads(ready.stdout)["passed"])

    def test_rejects_unsupported_phases(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            for phase in ("0", "4"):
                with self.subTest(phase=phase):
                    result = run_script("validate_gate.py", "--workspace", tmp, "--phase", phase)
                    self.assertEqual(result.returncode, 2)
                    self.assertIn("--phase", result.stderr)
                    self.assertEqual(result.stdout, "")

    def test_pricing_ladder_rejects_malformed_numbers(self) -> None:
        for price, tiers, option in (("free", "3", "--base-price"), ("100", "1.5", "--tiers")):
            with self.subTest(option=option):
                result = run_script(
                    "unit_economics.py", "pricing-ladder", "--base-price", price, "--tiers", tiers
                )
                self.assertEqual(result.returncode, 2)
                self.assertIn(option, result.stderr)
                self.assertEqual(result.stdout, "")


if __name__ == "__main__":
    unittest.main()
