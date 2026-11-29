import json
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / 'ui'


class BridgeContractTests(unittest.TestCase):
    def test_bridge_exports_pure_payload_and_roundtrip_contract(self):
        bridge = UI / 'assets' / 'bridge.js'
        self.assertTrue(bridge.exists(), 'bridge.js must define the bridge contract')
        script = r"""
const fs = require('fs'), vm = require('vm');
const context = { window: {} };
vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), context);
const api = context.window.WB_BRIDGE;
const question = { stem: '题干', options: ['甲', '乙'], answer: 1, explain: '解析', chapter: '第 1 章' };
const explain = api.buildExplainPayload({ question, subjectName: '药理学' });
const generate = api.buildGeneratePayload([{ question, subjectName: '药理学' }]);
const decoded = api.decodeBridge(api.encodeBridge(explain));
if (JSON.stringify(decoded) !== JSON.stringify(explain)) throw new Error('roundtrip mismatch');
if (!explain.task || !explain.preset || !explain.questions[0].stem) throw new Error('explain fields missing');
if (!generate.questions || generate.questions.length !== 1) throw new Error('generate payload missing question');
const risky = api.buildExplainPayload({ question: { stem: '稳态约 94%～97%', options: ['甲', '乙'], answer: 0, explain: '比例 50%' }, subjectName: '药理学' });
const encodedRisky = api.encodeBridge(risky);
const urlDecoded = decodeURIComponent(encodedRisky);
const fromUrl = api.decodeBridge(urlDecoded);
if (!fromUrl || fromUrl.questions[0].stem !== '稳态约 94%～97%') throw new Error('decoded search param mismatch');
const fromEncoded = api.decodeBridge(encodedRisky);
if (!fromEncoded || fromEncoded.questions[0].explain !== '比例 50%') throw new Error('encoded param mismatch');
console.log(JSON.stringify({ explain, generate }));
"""
        completed = subprocess.run(['node', '-e', script, str(bridge)], capture_output=True, text=True)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        result = json.loads(completed.stdout)
        self.assertEqual(result['explain']['questions'][0]['stem'], '题干')

    def test_wrongbook_and_workbench_expose_capped_bridge_actions(self):
        wrongbook = (UI / 'assets' / 'wrongbook.js').read_text(encoding='utf-8')
        workbench = (UI / 'assets' / 'workbench.js').read_text(encoding='utf-8')
        page = (UI / 'wrongbook.html').read_text(encoding='utf-8')
        self.assertIn('buildExplainPayload', wrongbook)
        self.assertIn('buildGeneratePayload', wrongbook)
        self.assertIn("batchAiBtn.addEventListener('click'", wrongbook)
        self.assertIn('打包前 5 道', page)
        self.assertIn('错题交给 AI', workbench)
        self.assertIn('bridge.js', page)

    def test_assistant_preserves_explicit_confirmation_and_wrongbook_provenance(self):
        assistant = (UI / 'assets' / 'assistant.js').read_text(encoding='utf-8')
        versions = (UI / 'assets' / 'versions.js').read_text(encoding='utf-8')
        self.assertIn('decodeBridge', assistant)
        self.assertIn('confirmByok', assistant)
        self.assertIn('WB_MODEL.chat', assistant)
        self.assertIn("if (api.busy || !api.pending)", assistant)
        self.assertIn('wrongbook', assistant)
        server = (ROOT / 'scripts' / 'learning_server.py').read_text(encoding='utf-8')
        self.assertIn("b.get('source') == 'wrongbook'", server)
        self.assertIn('错题本', versions)
        page = (UI / 'versions-demo.html').read_text(encoding='utf-8')
        self.assertIn('wrongbook.html', page)


if __name__ == '__main__':
    unittest.main()
