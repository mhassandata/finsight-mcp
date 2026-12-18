"""Verify five replacement sources and the unchanged router dependency."""
from pathlib import Path
import hashlib

EXPECTED = {'src/finsight/agent.py': '68717096355af0d752f177ce8e1f4bec7072f8d68673671e2058ae79d27e6693',
 'src/finsight/conversation_context.py': '0a5308d10e547e00b49df4c9e7cbfc55acfc41cec596b9fd0fb5a6dcedb44323',
 'src/finsight/evaluation_runner.py': '7877a936d45ba97d6c33e278597e600ce979352e61eb8942395ab24ba9ccfe7c',
 'src/finsight/hybrid.py': '729738e08581da76f7ea4ca4eec060912f996a2fb44392fa02aefae496fb6be7',
 'src/finsight/route_executor.py': 'c57c1e51ec9799c35de6dabbcd1973e4e1ab559f2316bc2d5f020cc52942baa2',
 'src/finsight/router.py': 'aee26ebad785ccdc8b37c9f6d4e9fb1383d975d8cbfa6c8263fd86e8bd227302'}


def normalized_hash(path):
    return hashlib.sha256(path.read_text(encoding="utf-8-sig").rstrip("\n").encode()).hexdigest()


def main():
    good = True
    for filename, expected in EXPECTED.items():
        path = Path(filename)
        match = path.is_file() and normalized_hash(path) == expected
        print(f"{'MATCH' if match else 'MISMATCH'}: {filename}")
        good &= match
    for filename in ("src/finsight/context_router.py", "tests/test_context_router.py"):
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
