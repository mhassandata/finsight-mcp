# FinSight MCP
Financial intelligence server for digital lending. Foundation only; no database connection or financial tools implemented yet.

## Windows PowerShell setup (Python 3.12+, Git)
```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m finsight.server
```
The server uses stdio and waits for an MCP host. To inspect it (Node.js required):
```powershell
npx -y @modelcontextprotocol/inspector .\.venv\Scripts\python.exe -m finsight.server
```
Call `get_server_status`. SDK v2 is selected; resolve and lock exact versions after installation. Never commit secrets or employer data.

## Next milestones
1. PostgreSQL schema and synthetic loan data.
2. Read-only role, parameterized queries, lending summary.
3. Portfolio and risk metrics, validation and demo.

Local stdio prototype only; remote authentication is not implemented.
