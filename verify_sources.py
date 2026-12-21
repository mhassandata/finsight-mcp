"""Verify replacement sources/tests and unchanged routing dependencies."""
from pathlib import Path
import hashlib

EXPECTED = {'src/finsight/context_router.py': 'b5012115dafb13c71ffdc0d5a8610877e2c8b1c52e96414ddde50355c071390d',
 'src/finsight/conversation_context.py': '1efe4b4fba91d176e0d68687dd425fbdd1d2649f7a3dbf9aa1d5f9fad732a46e',
 'src/finsight/evaluation_runner.py': '8baf7835c28fe4a0f1d6a96fe13b060735c559589dfe7ee6bad8c0dc79a15bef',
 'src/finsight/hybrid.py': '3b130b78cf203b6416e51876135f3c5bd2c582097273ad430927682e99f8bc6a',
 'src/finsight/route_executor.py': '8b3e24919d7eb25acae455ee13a019806d0db846b4815b140e648680e6fb4a54',
 'src/finsight/router.py': 'aee26ebad785ccdc8b37c9f6d4e9fb1383d975d8cbfa6c8263fd86e8bd227302',
 'tests/test_context_router.py': '786967f26b67f1bfe9be81b8c2301e42cc789d32efdbba731974d94c9e97c6b0'}


def normalized_hash(path):
    return hashlib.sha256(path.read_text(encoding="utf-8-sig").rstrip("\n").encode()).hexdigest()


def main():
    good = True
    for filename, expected in EXPECTED.items():
        path = Path(filename)
        match = path.is_file() and normalized_hash(path) == expected
        print(f"{'MATCH' if match else 'MISMATCH'}: {filename}")
        good &= match
    for filename in ("src/finsight/ambiguity_resolution.py", "tests/test_ambiguity_resolution.py"):
        if Path(filename).exists():
            print(f"ALREADY EXISTS: {filename}")
            good = False
    if not good:
        print("Stop: do not overwrite local edits. Share the mismatched files.")
        return 1
    print("Source verification successful. Safe to copy the six patch files.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
