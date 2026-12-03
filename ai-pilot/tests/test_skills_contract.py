"""技能包契约：三个 Markdown 技能必须只描述流程，取数与模型调用全部走 MCP 工具。"""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SKILLS_DIR = ROOT / 'trae-plugin' / 'skills'

VALID_TOOLS = ('list_courses', 'ask_model', 'make_cards', 'review_queue', 'open_workbench')
REQUIRED_FIELDS = ('name', 'description', 'triggers', 'tools')
SKILLS = ('course-to-cards', 'exam-cram', 'daily-review')
# 技能正文不得出现任何密钥或服务端凭据
FORBIDDEN = ('sk-', 'api_key', 'API Key', 'DEEPSEEK_API_KEY', 'lwb_', 'service_role')


def parse_frontmatter(text):
    """解析 --- 包裹的简单 frontmatter，返回 {key: value}。"""
    match = re.match(r'^---\r?\n(.*?)\r?\n---\r?\n', text, re.S)
    if not match:
        return None, text
    fields = {}
    for line in match.group(1).splitlines():
        line = line.strip()
        if not line or line.startswith('#') or ':' not in line:
            continue
        key, value = line.split(':', 1)
        fields[key.strip()] = value.strip()
    return fields, text[match.end():]


class SkillsContractTests(unittest.TestCase):
    def skill_path(self, name):
        return SKILLS_DIR / name / 'SKILL.md'

    def test_three_skills_exist(self):
        for name in SKILLS:
            with self.subTest(skill=name):
                self.assertTrue(self.skill_path(name).exists(), f'missing skill: {name}/SKILL.md')

    def test_frontmatter_declares_required_fields(self):
        for name in SKILLS:
            with self.subTest(skill=name):
                fields, _ = parse_frontmatter(self.skill_path(name).read_text(encoding='utf-8'))
                self.assertIsNotNone(fields, f'{name} 缺少 frontmatter')
                for key in REQUIRED_FIELDS:
                    self.assertIn(key, fields, f'{name} frontmatter 缺少 {key}')
                    self.assertTrue(fields[key], f'{name} frontmatter 的 {key} 不能为空')

    def test_skill_name_matches_directory(self):
        for name in SKILLS:
            with self.subTest(skill=name):
                fields, _ = parse_frontmatter(self.skill_path(name).read_text(encoding='utf-8'))
                self.assertEqual(fields['name'], name)

    def test_triggers_and_tools_are_json_arrays(self):
        for name in SKILLS:
            with self.subTest(skill=name):
                fields, _ = parse_frontmatter(self.skill_path(name).read_text(encoding='utf-8'))
                for key in ('triggers', 'tools'):
                    value = json.loads(fields[key])
                    self.assertIsInstance(value, list)
                    self.assertTrue(value, f'{name} 的 {key} 不能为空')

    def test_tools_are_limited_to_mcp_gateway_tools(self):
        for name in SKILLS:
            with self.subTest(skill=name):
                fields, _ = parse_frontmatter(self.skill_path(name).read_text(encoding='utf-8'))
                for tool in json.loads(fields['tools']):
                    self.assertIn(tool, VALID_TOOLS, f'{name} 使用了未知工具 {tool}')

    def test_body_documents_output_and_error_handling(self):
        for name in SKILLS:
            with self.subTest(skill=name):
                _, body = parse_frontmatter(self.skill_path(name).read_text(encoding='utf-8'))
                self.assertIn('输出格式', body, f'{name} 缺少「输出格式」')
                self.assertIn('错误处理', body, f'{name} 缺少「错误处理」')
                self.assertIn('MODEL_REQUIRED', body)
                self.assertIn('QUOTA_EXCEEDED', body)

    def test_body_references_at_least_two_tool_names(self):
        for name in SKILLS:
            with self.subTest(skill=name):
                text = self.skill_path(name).read_text(encoding='utf-8')
                used = [tool for tool in VALID_TOOLS if tool in text]
                self.assertGreaterEqual(len(used), 2, f'{name} 至少需要引用 2 个工具')

    def test_tools_called_in_body_are_declared_in_frontmatter(self):
        for name in SKILLS:
            with self.subTest(skill=name):
                text = self.skill_path(name).read_text(encoding='utf-8')
                fields, body = parse_frontmatter(text)
                declared = set(json.loads(fields['tools']))
                used = {tool for tool in VALID_TOOLS if tool in body}
                self.assertTrue(used.issubset(declared), f'{name} 正文调用了未声明的工具 {used - declared}')

    def test_no_secrets_in_any_skill(self):
        for name in SKILLS:
            with self.subTest(skill=name):
                text = self.skill_path(name).read_text(encoding='utf-8')
                for marker in FORBIDDEN:
                    self.assertNotIn(marker, text, f'{name} 含有敏感标记 {marker}')
                self.assertNotIn('api key', text.lower())
                self.assertNotIn('apikey', text.lower())


if __name__ == '__main__':
    unittest.main()
