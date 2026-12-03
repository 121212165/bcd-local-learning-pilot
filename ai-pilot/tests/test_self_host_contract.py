"""自托管部署契约测试：轻量档（静态站 + 云 Supabase）与完整档（自托管 Supabase 栈）。

测试只做静态校验与 `docker compose config -q`，不依赖网络与 Docker daemon。
"""
import re
import shutil
import subprocess
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = ROOT / "docker-compose.yml"
ENV_EXAMPLE = ROOT / "deploy" / "self-host" / ".env.example"
SELF_HOST_README = ROOT / "deploy" / "self-host" / "README.md"
SELF_HOST_DOC = ROOT / "docs" / "self-hosting.md"

NEW_FILES = (COMPOSE, ENV_EXAMPLE, SELF_HOST_README, SELF_HOST_DOC, Path(__file__))
JWT_PREFIX = "eyJ" + "hbGciOi"
REQUIRED_ENV_KEYS = ("SUPABASE_URL", "SUPABASE_ANON_KEY", "SUPABASE_SERVICE_ROLE_KEY")


def read(path):
    return path.read_text(encoding="utf-8")


def parse_env(text):
    values = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip()
    return values


class ComposeContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.compose = yaml.safe_load(read(COMPOSE))
        cls.services = cls.compose.get("services", {})

    def test_default_web_service_serves_static_ui(self):
        web = self.services.get("web")
        self.assertIsNotNone(web, "缺少默认 web 服务")
        self.assertEqual(web.get("image"), "nginx:1.27-alpine")
        self.assertEqual(web.get("restart"), "unless-stopped")
        self.assertIn("${WORKBENCH_PORT:-8080}:80", web.get("ports", []))
        self.assertIn("./ai-pilot/ui:/usr/share/nginx/html:ro", web.get("volumes", []))

    def test_full_profile_contains_supabase_services(self):
        expected_images = {
            "supabase-db": "postgres:15-alpine",
            "supabase-auth": "supabase/gotrue:v2.170.0",
            "supabase-rest": "postgrest/postgrest:v12.2.3",
            "supabase-functions": "supabase/edge-runtime:v1.58.2",
        }
        for name, image in expected_images.items():
            with self.subTest(service=name):
                service = self.services.get(name)
                self.assertIsNotNone(service, f"缺少完整档服务 {name}")
                self.assertEqual(service.get("image"), image)
                self.assertIn("full", service.get("profiles", []))

    def test_functions_service_mounts_edge_assets(self):
        volumes = self.services["supabase-functions"].get("volumes", [])
        self.assertTrue(
            any("./supabase/functions" in str(volume) for volume in volumes),
            "未挂载 ./supabase/functions",
        )
        self.assertTrue(
            any("./supabase/migrations" in str(volume) for volume in volumes),
            "未挂载 ./supabase/migrations",
        )

    def test_no_hardcoded_secrets_in_compose(self):
        text = read(COMPOSE)
        self.assertNotIn(JWT_PREFIX, text)
        # 敏感值一律走 ${VAR:-default} / ${VAR:-}，不得直接写字面量
        for key in ("POSTGRES_PASSWORD", "JWT_SECRET", "ANON_KEY", "SERVICE_ROLE_KEY"):
            for line in text.splitlines():
                line = line.strip()
                if line.startswith(f"{key}:"):
                    with self.subTest(key=key):
                        self.assertRegex(line, r"\$\{" + key + r":-")


class ComposeValidationTests(unittest.TestCase):
    def test_docker_compose_config_is_valid(self):
        docker = shutil.which("docker")
        if not docker:
            self.skipTest("docker 不存在，跳过 compose 校验")
        result = subprocess.run(
            [docker, "compose", "config", "-q"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stderr)


class EnvExampleTests(unittest.TestCase):
    def test_required_keys_exist_and_are_empty(self):
        values = parse_env(read(ENV_EXAMPLE))
        for key in REQUIRED_ENV_KEYS:
            with self.subTest(key=key):
                self.assertIn(key, values)
                self.assertEqual(values[key], "")

    def test_optional_keys_have_documented_defaults(self):
        values = parse_env(read(ENV_EXAMPLE))
        self.assertEqual(values.get("WORKBENCH_PORT"), "8080")
        for key in ("POSTGRES_PASSWORD", "ANON_KEY", "JWT_SECRET"):
            with self.subTest(key=key):
                self.assertIn(key, values)

    def test_comment_warns_not_to_commit_real_values(self):
        text = read(ENV_EXAMPLE)
        self.assertIn("不可提交", text)


class DocsTests(unittest.TestCase):
    def test_docs_describe_both_tiers_and_commands(self):
        for path in (SELF_HOST_README, SELF_HOST_DOC):
            with self.subTest(doc=path.name):
                text = read(path)
                self.assertIn("轻量档", text)
                self.assertIn("完整档", text)
                self.assertIn("docker compose", text)

    def test_quick_start_uses_web_service_on_port_8080(self):
        text = read(SELF_HOST_README)
        self.assertIn("docker compose up -d web", text)
        self.assertIn("8080", text)
        self.assertIn(".env.example", text)

    def test_full_tier_requirements_and_safety_notes(self):
        text = read(SELF_HOST_DOC)
        self.assertIn("4C8G", text)
        self.assertIn("service_role", text)
        self.assertIn("仅服务端", text)
        self.assertRegex(text, r"supabase functions deploy|functions deploy")


class SecretScanTests(unittest.TestCase):
    def test_new_files_contain_no_real_jwt(self):
        for path in NEW_FILES:
            with self.subTest(path=path.name):
                self.assertNotIn(JWT_PREFIX, read(path))

    def test_docs_never_assign_real_service_role_value(self):
        for path in (SELF_HOST_README, SELF_HOST_DOC):
            text = read(path)
            with self.subTest(doc=path.name):
                self.assertIsNone(
                    re.search(r"service_role\s*=\s*\S+", text),
                    "文档不得写 service_role 真实值",
                )


if __name__ == "__main__":
    unittest.main()
