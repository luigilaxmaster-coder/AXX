# AXX Nexus Code Bridge (VS Code Extension)

Lightweight loopback extension (`engines.vscode: ^1.85.0`) connecting Visual Studio Code to AXX Code Studio endpoints.

## Commands
- `axx.explainSelection` (`AXX: Explain Selection`): Builds bounded, secret-redacted context via `POST /axx-api/code/v1/context/build`.
- `axx.inlineSuggest` (`AXX: Inline FIM Suggest`): Requests an inline completion from `POST /axx-api/code/v1/fim-suggest` and requires explicit modal confirmation before inserting.
- `axx.previewHunks` (`AXX: Preview Hunks`): Stages a read-only diff via `POST /axx-api/code/v1/hunk-preview`, renders HTML-escaped diff preview, and requires explicit confirmation before modifying the editor buffer.
- `axx.openCodeStudio` (`AXX: Open Code Studio`): Opens the local loopback Code Studio UI.

## Security Guarantees
- **Loopback-only transport**: Rejects non-loopback hosts (`127.0.0.1`, `localhost`, `::1` only).
- **Bearer authentication**: Reads `axx.bearerToken` or prompts securely into VS Code `SecretStorage`; no hardcoded credentials.
- **Prompt-injection guards**: Scans untrusted context/suggestions for injection markers and blocks auto-insertion/auto-apply.
- **Sensitive file exclusion**: Blocks `.env*`, `.ssh`, `.aws`, `.azure`, `.kube`, `.pem`, `.key`, `.p12`, `.pfx`, and `.dpapi` paths.
