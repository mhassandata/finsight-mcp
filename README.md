## Architecture & Technical Workflow

FinSight MCP follows a modular architecture that separates AI interaction, MCP tool execution, database connectivity, and database access control.

![FinSight MCP End-to-End Technical Architecture](\docs\images\finsight-architecture.png)

### Development Workflow

1. **Version Control:** Git and GitHub for source code management and collaboration.
2. **MCP Server:** Python-based server using the Model Context Protocol SDK.
3. **Database Setup:** PostgreSQL schema, relational tables, and synthetic data generation.
4. **Access Control:** Dedicated `finsight_reader` database role with read-only permissions.
5. **Database Integration:** Psycopg and environment-based credential management.
6. **Testing:** Successful tool execution and response validation through MCP Inspector.

### End-to-End AI Workflow

User → AI Assistant → MCP Client → FinSight MCP Server → PostgreSQL → Structured Results → AI-Generated Response

The MCP server executes predefined SQL queries and returns structured results. The AI assistant interprets these results and generates natural-language responses.

### Security by Design

- **Least Privilege:** SELECT-only permissions on authorized tables.
- **Privilege Isolation:** Application access is separated from database administrator access.
- **Credential Management:** Database credentials are managed through local environment variables.
- **Maintainability:** Credentials can be rotated or revoked without modifying application source code.
- **Data Protection:** Synthetic data is used throughout development and testing.

### Implementation Status

- [x] GitHub repository and project foundation
- [x] PostgreSQL integration
- [x] Dedicated read-only database role
- [x] MCP tool implementation
- [x] MCP Inspector testing
- [ ] AI assistant and LLM integration
- [ ] Natural-language response generation
- [ ] Enterprise authentication and authorization

The MCP-to-PostgreSQL workflow has been successfully tested. The complete AI-powered conversational workflow represents the planned architecture.