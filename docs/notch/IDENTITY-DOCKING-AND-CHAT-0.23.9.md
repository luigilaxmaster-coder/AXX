# Identity docking and direct agent work — 0.23.9

## Character continuity

The existing `stage` element and 3D renderer animate into the receiver. No shape is assigned to the renderer for this transition. Saved appearance remains authoritative; the shape, palette, material, camera and studio values are captured in the existing immutable snapshot. The corrected drag release passes the destination into capture instead of modifying a frozen object.

The same sensitivity/hysteresis evaluation governs preview and release. Attraction applies bounded CSS scale/translation to the real stage. Completion retracts the existing tendrils before native geometry changes and renderer suspension. A 650 ms motion fallback and 2.4-second transition watchdog prevent dependency on a suspended animation frame. Epoch/revision checks reject stale acknowledgements; duplicate layout requests are not treated as successful native acknowledgements.

Alt + Shift + N remains the alternate access. Pulling the actual character control downward detaches it, instead of treating every button press as an expansion. Pointer IDs distinguish independent gestures. The release point is resolved through the existing native monitor query and movement adapter. Reduced-motion preferences omit the flight. These rules do not claim universal physical drag acceptance across untested displays.

The notch's portrait/identity reflection uses the existing renderer's identity capture, including all 24 forms and nine palettes. Identity-following is optional. Explicit theme/accent choices remain respected; no snapshot or transient animation overwrites the saved appearance.

## Connection and subscription state

| Signal | Meaning |
| --- | --- |
| Session connected | An official client reports its account/session connection. |
| CLI available | Antigravity ACP answered session discovery; this alone does not certify current inference or billing. |
| Plan | The official account/status-line report supplied a plan. |
| Numeric allowance | The provider reported an actual utilization window; percentages are never converted to remaining conversation hours. |
| Previous report | The last received client snapshot is stale and retains its timestamp. |

Claude's official `auth status` can report a plan without quota percentages. Antigravity's optional status-line JSON can report plan and quota buckets. Opening the UI only reads metadata. The explicit setup button adds the Axx status-line command through atomic configuration replacement, preserving all other fields. An existing custom status line produces a conflict rather than being replaced. An interactive CLI must subsequently emit its status; Axx does not fabricate a report to make the screen look connected.

Claude conversational and project transports also capture actual `rate_limit_event` data, including reported per-window utilization. The latest numeric report feeds the subscription card without requiring an interactive session. Warnings with no utilization do not erase a previous numeric report or become a made-up percentage. No model turn is started just to obtain usage. Optional CLI fields remain optional; availability depends on the installed official client.

Antigravity status lines support `remaining_fraction` and `remaining_amount`, absolute or relative reset times, disabled buckets and the optional plan tier. Amount-only buckets display a count without a percentage meter. After five minutes or a passed reset boundary the last report is marked stale; Axx never assumes a reset refilled a bucket. Model groups remain separate. The bridge does not read credential files or call private quota endpoints. [Google's current ACP quota clarification](https://discuss.ai.google.dev/t/tos-clarification-read-only-agy-p-usage-credits-from-acp-clients-or-native-quota-surface/203283) confirms there is no public consumer-quota method over ACP. Axx therefore does not wrap `agy -p /usage` to manufacture an unsupported background polling route.

[0.23.10](../releases/0.23.10.md) fixes Windows command quoting in the actual official interactive client and recognizes its `gemini-5h` and `3p-5h` identifiers. The explicit Sync action migrates an exact previous Axx command while retaining other custom bars. Recent official Claude Code versions are recommended: the installed client was updated through its existing WinGet package during validation, preserving authentication, sessions and custom settings. Numeric fields remain optional and are never synthesized when an older client or account emits only a warning.

Codex sign-in uses the existing app-server login flow. Claude sign-in explicitly chooses the subscription account flow. Antigravity sign-in uses the ACP-advertised personal Google OAuth method. Credential handling stays in the official client; Axx accepts no pasted account tokens. Missing CLIs are reported rather than automatically installed.

Sources: [Claude CLI authentication](https://code.claude.com/docs/en/cli-reference), [Antigravity ACP and authentication](https://antigravity.google/docs/ide/extensions/acp/), [Antigravity status-line fields](https://antigravity.google/docs/cli/statusline/).

## Two explicit interaction modes

**Converse** sends text into the selected existing conversation. It does not add a project-tool grant. **Work in project** is selected separately and resets when the destination changes. It can request file edits or commands, with permission decisions displayed in the notch. The selected project/session is verified again before dispatch; a request ID binds reconciliation to the same admitted turn.

- Codex uses a scoped official app-server worker for the selected conversation, with native project tools enabled only in that worker. It retains Axx's durable run, memory/account fences and approval lifecycle. Individual command/file requests can be reviewed. Axx releases its own idle writer when handing a conversation over; it refuses to stop an unrelated live turn or another application's writer. Its requested read-only sandbox policy is not described as proof of every platform/runtime boundary; broader permission-resource grants remain disallowed here.
- Claude project turns use `claude-agent-sdk==0.2.189` with the installed official CLI, exact session resume and explicit working directory. The tool set is limited to Read, Glob, Grep, Edit, Write and Bash. All-tool ask rules route permission checks to the existing run/approval lifecycle. Hooks, automatic tool allowlists, external MCP configuration and inherited paid/API credential routes are disabled for that transport. The SDK's bundled CLI is not packaged or used.
- Antigravity resumes the selected ACP session and projects permission requests into the same Axx approval lifecycle. Approval selects only the provider's offered allow-once option. Existing official-client permission rules remain effective; Axx does not write a global skip-permissions setting.

Requests larger than the review limit are denied rather than approved from truncated text. Cancellation, expired deadlines, forgotten memory contexts and completed runs cannot grant a new tool. Approvals are single-use. User-approved native tools execute in the official client's context and may have Windows-user privileges; Axx's registered action executor retains its independent validation and approvals. Native-client project tools are a distinct, explicitly selected authority and are not presented as registry commands.

Sources: [Official Claude Python SDK](https://code.claude.com/docs/en/agent-sdk/python), [SDK permission evaluation](https://code.claude.com/docs/en/agent-sdk/permissions), [Antigravity ACP permission flow](https://antigravity.google/docs/ide/extensions/acp/). Codex turn fields are checked against the installed official app-server's generated JSON schema.

## Navigation, drafts and evidence

Back lives outside the scrollable chat body. Connection setup and destination pickers retain their close/back controls. The composer and permission surface remain reachable in small panels. Intro-to-send is configurable; the alternate shortcut is Ctrl + Intro.

Unsent drafts, last provider, destination IDs, request IDs and the writing preference are bounded in this WebView profile's local storage. They are local draft text, not credentials protected by the backend's DPAPI store. Opening a chat, restarting or changing providers never automatically submits a draft. A pending message reload queries its saved request ID rather than submitting again. If its admission is uncertain, sending stays disabled until reconciliation or explicit cancellation. Cancellation can durably prevent that same ID from being admitted later; existing clients retain the original cancellation behavior unless they request this option. Storage failure blocks a new send before dispatch rather than silently losing its recovery ID.

Source/browser, native host, installed normal-profile, live-provider and publication acceptance are different evidence. Private receipts must name the tested source, executable and operation scope. The English gallery is presentation-only and never substitutes for these receipts.
