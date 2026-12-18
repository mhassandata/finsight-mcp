"""Verify the five replacement sources match the expected pre-patch versions."""
from pathlib import Path
import hashlib

EXPECTED = {'src/finsight/agent.py': '44837de0c6febccc27221034e1ecd82e74d3a792a0ca1e51f9def7318de8b1b1',
 'src/finsight/evaluation_runner.py': 'c8c0dada24fa5cdd36cfa21a7589ce6d0a37bf9dd10329ebf2e2996c6aa0e023',
 'src/finsight/hybrid.py': 'a811abb5fbe2be00d7c2f6aa6ee35d19dd0f81b4d0723155eaa726f933dc4d53',
 'src/finsight/route_executor.py': '9466a52869281169d8bc2ed63c3d784fbf21687ece3e72fbdc3579c2e475d6b7',
 'src/finsight/router.py': 'd70d98fa49af2f6790bcff7beb6ed6309ad05bdf90750003f611283d26e21b02'}


def normalized_hash(path):
    return hashlib.sha256(path.read_text(encoding="utf-8-sig").rstrip("\n").encode()).hexdigest()


def main():
    good = True
    for filename, expected in EXPECTED.items():
        path = Path(filename)
        match = path.is_file() and normalized_hash(path) == expected
        print(f"{'MATCH' if match else 'MISMATCH'}: {filename}")
        good &= match
    for filename in ("src/finsight/conversation_context.py", "tests/test_conversation_context.py"):
        if Path(filename).exists():
            print(f"ALREADY EXISTS: {filename}")
            good = False
    if not good:
        print("Stop: do not overwrite local edits. Share the mismatched files.")
        return 1
    print("Source verification successful. Safe to copy the seven patch files.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
