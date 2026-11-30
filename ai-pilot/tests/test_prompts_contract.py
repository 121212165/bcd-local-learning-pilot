import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROMPTS = ROOT / "ui" / "assets" / "prompts.js"


class PromptsContractTests(unittest.TestCase):
    def test_prompt_presets_have_stable_ids_and_compose_contract(self):
        source = PROMPTS.read_text(encoding="utf-8")
        self.assertEqual(2, source.count(".map(([id, name, desc, systemPrompt])"))
        for token in (
            "active-recall", "spaced-repetition", "feynman", "cornell", "error-analysis",
            "memory-palace", "acronym", "story-chain", "dual-coding", "elaborative-interrogation", "interleaving",
            "knowledge-card", "comparison-table", "timeline", "qa-flashcards", "minimal-outline",
            "function composePrompt(promptId, templateId, instruction)", "prompt_id", "template_id",
            "只返回 JSON 对象",
        ):
            with self.subTest(token=token):
                self.assertIn(token, source)
        self.assertIn("window.WB_PROMPTS", source)
        self.assertRegex(source, r"const methods = \[([\s\S]*?)\]\.map")
        self.assertRegex(source, r"const styles = \[([\s\S]*?)\]\.map")


if __name__ == "__main__":
    unittest.main()
