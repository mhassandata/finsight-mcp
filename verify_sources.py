"""Run from repo root before installing the patch; no changes are made."""
import hashlib
from pathlib import Path
EXPECTED = {'src/finsight/security_session.py': '3ea8e327033a5ee38e0ff9c7f8c6c41c5bb3a774f641ebee44cbf3016f222b59', 'src/finsight/server.py': '9e370e4f0175ff38b7f414ddcffc68113e1a2045bc5755947cbbc4389e42137f', 'tests/test_rbac.py': 'dffe705e16ef477aea9cd63cdd7a3215b1d4726e45a77baa542ced67cbefa57f', 'tests/test_security_session.py': '3b977e854458a98dbf50be11048f2c12a73325782281625f20e292fdc9c0a0a5', 'src/finsight/audit.py': '7df8918fa42a1b8e8acabf6e4df504a1325c81dca84cf1cf5b57ad50598d33b0', 'src/finsight/data_entitlement.py': 'fdd50e9c94bc2da79df31cb583e9d4bdb6bb735101d7aaf1ef3f8009f81cd998', 'src/finsight/database.py': 'a1a1d2ed50c5adb266327ad770687df56f3c978abb5d8d8927412f32bea7c6a2', 'src/finsight/rbac.py': 'ff9384b23579d17939233d82088091fa9205934e4dd9907cf2459ba7c33ebacb', 'src/finsight/identity.py': 'dc5f620bd4224e29410dd4f5d20fb1ac653912f385d9a49678928e020900abcf'}
NEW = ['src/finsight/audit_integration.py', 'src/finsight/audit_integration_check.py', 'tests/test_audit_integration.py', 'scripts/verify_mcp_audit.sql', 'docs/phase10-mcp-audit.md']
def main():
    ok = True
    for name, digest in EXPECTED.items():
        p=Path(name)
        match=p.is_file() and hashlib.sha256(p.read_text(encoding="utf-8-sig").rstrip("\n").encode()).hexdigest()==digest
        print(("MATCH: " if match else "MISMATCH: ")+name)
        ok &= match
    for name in NEW:
        if Path(name).exists():
            print("ALREADY EXISTS: "+name)
            ok=False
    print("Source verification successful." if ok else "STOP: do not overwrite local changes.")
    return 0 if ok else 1
if __name__=="__main__":
    raise SystemExit(main())
