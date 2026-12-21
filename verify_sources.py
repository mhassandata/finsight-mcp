"""From repo root, run before copying RBAC patch."""
from pathlib import Path
import hashlib
EXPECTED = {'src/finsight/security_session.py': 'd95c8a110b071288d18c86c3b8dc79410d5f4d4a70d5507cb7e4bd83fc92ff70', 'src/finsight/agent.py': 'aaba9fa629f921ef5a227893bcd48492ebc9d30938cc6b67ac6d8aab3420e25e', 'src/finsight/evaluation_runner.py': 'ff8d502bd25431a128d3f8a0534e02fdf72275350ad1ee16e2759115759360b3', 'src/finsight/server.py': 'e9dae1f4a85d9660156ed471ad4b5c04e035de39c26371e13f687de79494acef', 'tests/test_security_session.py': 'b03d7bdae8abd3b506ace36035d5fc6c29912c3e90bc50657f5a5fa00b0ebce9', 'src/finsight/identity.py': 'dc5f620bd4224e29410dd4f5d20fb1ac653912f385d9a49678928e020900abcf'}
NEW = ['src/finsight/rbac.py', 'src/finsight/rbac_check.py', 'tests/test_rbac.py']
def main():
    ok=True
    for name, expected in EXPECTED.items():
        p=Path(name)
        match=p.is_file() and hashlib.sha256(p.read_text(encoding="utf-8-sig").rstrip("\n").encode()).hexdigest()==expected
        print(f"{'MATCH' if match else 'MISMATCH'}: {name}")
        ok &= match
    for name in NEW:
        if Path(name).exists():
            print("ALREADY EXISTS:", name)
            ok=False
    print("Source verification successful." if ok else "STOP: do not overwrite local edits.")
    return 0 if ok else 1
if __name__=="__main__":
    raise SystemExit(main())
