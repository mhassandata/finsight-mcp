from finsight.status import status

def test_status():
    assert status()["stage"] == "foundation"
    assert status()["database_connected"] is False
