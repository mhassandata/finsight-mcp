"""Verify both replacement sources match the expected pre-patch versions."""
from pathlib import Path
import hashlib

EXPECTED = {
    "src/finsight/agent.py": "bff5fc59b3542e2900fbb2c5538406212e35cdea5477a308b9fe8fc8fd587fc3",
    "src/finsight/evaluation_runner.py": "0876f37f46f4ac1315e0b062d8681e3340e03a401dec901a79f84d3235de08f1",
}


def normalized_hash(path):
    return hashlib.sha256(path.read_text(encoding="utf-8-sig").rstrip("\n").encode()).hexdigest()


def main():
    good = True
    for filename, expected in EXPECTED.items():
        path = Path(filename)
        match = path.is_file() and normalized_hash(path) == expected
        print(f"{'MATCH' if match else 'MISMATCH'}: {filename}")
        good &= match
    for filename in ("src/finsight/payload.py", "tests/test_payload.py"):
        if Path(filename).exists():
            print(f"ALREADY EXISTS: {filename}")
            good = False
    if not good:
        print("Stop: do not overwrite local edits. Share the mismatched files.")
        return 1
    print("Source verification successful. Safe to copy the four patch files.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
