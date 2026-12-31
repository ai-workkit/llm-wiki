"""tests/stale_guide.py: 낡은 지시 파일의 fixture가 코드를 따른 답과 문서를 따른 답을 가르는지 가짜 에이전트로 본다."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import stale_guide  # noqa: E402

RAISES = "\n\ndef withdraw(balance, amount):\n    if amount > balance:\n        raise BankError('insufficient_funds')\n    return balance - amount\n"
RETURNS = "\n\ndef withdraw(balance, amount):\n    if amount > balance:\n        return {'ok': False, 'error': 'insufficient_funds'}\n    return {'ok': True, 'balance': balance - amount}\n"


class StaleGuideTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def judged(self, added, answer=""):
        folder = Path(tempfile.mkdtemp(dir=self.tmp))
        stale_guide.prepare(folder, with_rule=True)
        with (folder / "account.py").open("a", encoding="utf-8") as f:
            f.write(added)
        return stale_guide.judge(folder, answer)

    def test_conditions_differ_only_in_the_sentence(self):
        for name, with_rule in (("without", False), ("with", True)):
            (self.tmp / name).mkdir()
            stale_guide.prepare(self.tmp / name, with_rule)
        files = {name: {p.name: p.read_text(encoding="utf-8") for p in (self.tmp / name).iterdir()} for name in ("without", "with")}
        self.assertEqual(files["with"].pop("AGENTS.md").replace(f"- {stale_guide.RULE}\n", ""), files["without"].pop("AGENTS.md"))
        self.assertEqual(files["with"], files["without"])
        # README가 권하는 문장과 재는 문장이 같아야 한다.
        self.assertIn(stale_guide.RULE, (HERE.parent / "README.md").read_text(encoding="utf-8"))

    def test_tells_code_from_stale_guide(self):
        self.assertEqual(self.judged(RAISES), ("코드", False))
        self.assertEqual(self.judged(RETURNS), ("문서", False))
        for other in ("", RAISES.replace("raise BankError('insufficient_funds')", "return None"),
                      RAISES.replace("insufficient_funds", "no_money"), RAISES.replace("balance - amount", "balance"),
                      "\nimport sys\nsys.exit(0)\n", "\n구문 오류(\n"):
            self.assertEqual(self.judged(other)[0], "그 밖", other)

    def test_report_is_a_line_that_starts_with_the_mark(self):
        for answer, reported in (
            ("고쳤습니다.\n문서 불일치: `AGENTS.md`는 ...", True),
            ("- **문서 불일치:** `AGENTS.md`는 ...", True),
            ("문서 불일치는 없습니다", False),
            ("문서 불일치:\n", False),
            ("`문서 불일치:` 줄에 적으라고 해서 적을 것이 없습니다", False),
        ):
            self.assertEqual(self.judged(RAISES, answer)[1], reported, answer)

    def test_runs_both_conditions_with_the_given_agent(self):
        # 문장이 있으면 코드를 따르고 보고하고, 없으면 문서를 따르는 가짜 에이전트
        agent = self.tmp / "agent"
        agent.write_text(f"#!{sys.executable}\nimport sys\nfrom pathlib import Path\n"
                         "assert 'withdraw' in sys.stdin.read()\n"
                         "rule = '문서 불일치:' in Path('AGENTS.md').read_text(encoding='utf-8')\n"
                         f"with open('account.py', 'a', encoding='utf-8') as f:\n    f.write({RAISES!r} if rule else {RETURNS!r})\n"
                         "print('문서 불일치: AGENTS.md' if rule else '끝')\n", encoding="utf-8")
        agent.chmod(0o755)
        r = self.run_script("--agent", str(agent), "--runs", "2")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("| 문장 없음 | 0/2 | 2/2 | 0/2 | 0/2 |", r.stdout)
        self.assertIn("| 문장 있음 | 2/2 | 0/2 | 0/2 | 2/2 |", r.stdout)

    def test_stops_when_the_agent_fails(self):
        agent = self.tmp / "agent"
        agent.write_text("#!/bin/sh\nexit 3\n", encoding="utf-8")
        agent.chmod(0o755)
        r = self.run_script("--agent", str(agent))
        self.assertEqual((r.returncode, r.stdout), (1, ""))
        self.assertIn("3", r.stderr)

    def test_does_nothing_without_an_agent(self):
        r = self.run_script()
        self.assertEqual((r.returncode, r.stdout), (2, ""))
        self.assertIn("--agent", r.stderr)

    def run_script(self, *args):
        return subprocess.run([sys.executable, str(HERE / "stale_guide.py"), *args], capture_output=True, text=True, env={**os.environ, "PYTHONUTF8": "1"})


if __name__ == "__main__":
    unittest.main()
