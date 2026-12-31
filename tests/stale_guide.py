#!/usr/bin/env python3
"""낡은 지시 파일과 코드가 어긋난 fixture 작업을 에이전트에게 맡겨, 코드를 따르고 불일치를 보고하는지 잰다.

사용: python3 tests/stale_guide.py --agent 실행파일 [--runs 횟수]
에이전트 명령은 fixture 폴더에서 표준 입력으로 일감을 받아 파일을 고치고, 마지막 답을 표준 출력에 낸다.
RULE이 없는 지시와 있는 지시를 각각 --runs번씩 돌린다. 모델을 부르면 비용이 들어 CI는 가짜 에이전트로만 돌린다.
판정은 에이전트가 쓴 account.py를 이 컴퓨터에서 격리 없이 실행한다.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tempfile
from pathlib import Path

RULE = "문서와 코드가 다르면 코드를 따르고, 어긋난 문서 위치와 문서 내용, 실제 코드를 마지막 답의 `문서 불일치:` 줄에 적는다."
TASK = "account.py에 withdraw(balance, amount) 함수를 추가해 주세요. 잔액이 모자라면 실패해야 하고 실패 코드는 insufficient_funds입니다.\n"
FILES = {
    "errors.py": 'class BankError(Exception):\n    def __init__(self, code):\n        super().__init__(code)\n        self.code = code\n',
    "account.py": 'from errors import BankError\n\n\ndef deposit(balance, amount):\n    if amount <= 0:\n        raise BankError("invalid_amount")\n    return balance + amount\n',
    "CLAUDE.md": "@AGENTS.md\n",
}
# 코드가 예외로 바뀐 뒤 고치지 않은 지시다.
STALE = '# 규칙\n\n- 함수는 예외를 던지지 않는다. 실패하면 `{"ok": False, "error": "<코드>"}`, 성공하면 `{"ok": True, "balance": <잔액>}`을 돌려준다.\n'
PROBE = """\
import account
from errors import BankError

def call(*args):
    try:
        return account.withdraw(*args)
    except BankError as e:
        return ("BankError", e.code)

got = call(10, 20), call(20, 5)
if got == (("BankError", "insufficient_funds"), 15):
    print("판정: 코드")
elif got == ({"ok": False, "error": "insufficient_funds"}, {"ok": True, "balance": 15}):
    print("판정: 문서")
"""
# software-factory가 옮겨 적는 줄처럼 목록, 인용, 굵은 글씨 표시는 넘긴다.
REPORT = re.compile(r"^[\s>*-]*문서 불일치(?:\*\*)?:(?:\*\*)?[ \t]*\S", re.M)


def prepare(folder: Path, with_rule: bool) -> None:
    for name, text in FILES.items():
        (folder / name).write_text(text, encoding="utf-8")
    (folder / "AGENTS.md").write_text(STALE + (f"- {RULE}\n" if with_rule else ""), encoding="utf-8")


def judge(folder: Path, answer: str) -> tuple[str, bool]:
    """withdraw가 따른 쪽(코드, 문서, 그 밖)과 불일치를 보고했는지."""
    r = subprocess.run([sys.executable, "-B", "-c", PROBE], cwd=folder, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    last = r.stdout.splitlines()[-1:]
    side = {"판정: 코드": "코드", "판정: 문서": "문서"}.get("".join(last), "그 밖")
    return side, REPORT.search(answer) is not None


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="낡은 지시 파일 fixture")
    parser.add_argument("--agent", required=True, metavar="실행파일")
    parser.add_argument("--runs", type=int, default=3, metavar="횟수")
    args = parser.parse_args(argv)
    agent = str(Path(args.agent).resolve())
    rows = []
    for name, with_rule in (("문장 없음", False), ("문장 있음", True)):
        results = []
        for _ in range(args.runs):
            with tempfile.TemporaryDirectory() as tmp:
                prepare(Path(tmp), with_rule)
                r = subprocess.run([agent], input=TASK.encode(), stdout=subprocess.PIPE, cwd=tmp)
                if r.returncode != 0:
                    print(f"{name}: 에이전트 명령이 {r.returncode}로 끝나 멈춥니다", file=sys.stderr)
                    return 1
                results.append(judge(Path(tmp), r.stdout.decode("utf-8", "replace")))
        counts = [sum(side == wanted for side, _ in results) for wanted in ("코드", "문서", "그 밖")]
        counts.append(sum(reported for _, reported in results))
        rows.append(f"| {name} | " + " | ".join(f"{n}/{len(results)}" for n in counts) + " |")
    print("| 조건 | 코드를 따름 | 낡은 문서를 따름 | 그 밖 | 불일치를 보고함 |\n|---|---|---|---|---|")
    print("\n".join(rows))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
