# Security model

The eval route deliberately creates a new user without a password. It grants no access to existing users. Place external rate and storage limits on this route before public exposure. Set TLS, preserve the host header and strip untrusted forwarded headers. Do not record bearer headers, cookies, invitations or request bodies in proxy logs. Protect backups since snapshots include addresses and user state contains active approval data.

store.py uses salted scrypt passwords, token digests, session expiry and login throttling. api/index.py checks origin and resolves the caller. Login rotates the session. Logout revokes it. Only give a trusted MCP client the token. A client with a token can simulate user consent by requesting and submitting IDs. The server guarantees sequence, ownership and snapshot validity. It cannot establish human intent outside the client.

Commerce checks eligibility on the server even for direct MCP callers. Descriptions are untrusted and omitted from tool projections. Session safety tightens before planning and may remove conflicting items. Review profile changes carefully since explicitly resetting the session clears conversational restrictions. Unknown ingredients and cross-contact remain outside the dataset.

An invitation is a temporary capability. Revoke exposed links. Guest constraints depend on truthful profile inputs. Contributions are not a durable identity system. Never send medical details to an external model without consent. When enabled the planner receives user text and context. Set a provider budget separately.

Use test_auth.py, test_safety.py, test_mcp.py and test_extended.py on a disposable instance. Request ID reuse can return 409 even after an interrupted request. Refresh state before retrying. No independent penetration test or dependency vulnerability certification is claimed.
