"""Run from repo root before installing the patch; no changes are made."""
import hashlib
from pathlib import Path
EXPECTED = {'src/finsight/identity.py': 'dc5f620bd4224e29410dd4f5d20fb1ac653912f385d9a49678928e020900abcf', 'src/finsight/rbac.py': 'ff9384b23579d17939233d82088091fa9205934e4dd9907cf2459ba7c33ebacb', 'tests/test_identity.py': '7a4903153e85bd843e13233b9a6a9b9153502ac93125f8614c71b60a710d1525', 'tests/test_rbac.py': '790eebaf409fdbc87190c40698b1656087be4c340f1036ca10be36bbc6ffdc3d', 'src/finsight/audit.py': '7df8918fa42a1b8e8acabf6e4df504a1325c81dca84cf1cf5b57ad50598d33b0', 'src/finsight/security_session.py': 'f3c2015656c68a2377be2474c336c266be3519bd518c6da188288f491a51b999', 'src/finsight/audit_integration.py': '6063f5db39b0ad003e8e4d1d41dd012296eb4d74bd0b061cc87bc46fe66384ba', 'src/finsight/server.py': '593032bda1f0a495ad9b7f9b0d34cc7ea91daac8372f80e63424fa895fd5089f'}
NEW = ['src/finsight/admin_audit.py', 'src/finsight/admin_audit_check.py', 'tests/test_admin_audit.py', 'sql/007_create_admin_audit.sql', 'scripts/verify_admin_audit.sql', 'docs/phase10-admin-audit.md']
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
