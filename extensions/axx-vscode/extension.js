'use strict';

const http = require('http');
const path = require('path');
const { URL } = require('url');
const vscode = require('vscode');

const LOOPBACK_HOSTS = new Set(['127.0.0.1', 'localhost', '::1', '[::1]']);
const BLOCKED_PATH_SEGMENTS = ['.env', '.ssh', '.aws', '.azure', '.kube'];
const BLOCKED_EXTENSIONS = ['.pem', '.key', '.p12', '.pfx', '.dpapi'];
const INJECTION_PATTERNS = [
  /ignore\s+(?:all\s+)?previous\s+instructions/i,
  /<\|im_start\|>|<\|system\|>/i,
  /exfiltrate\s+~?\/?\.ssh/i,
  /bypass[_ -]?guardian/i,
  /execute\s+shell\s+command\s+immediately/i,
];

function validateLoopbackBaseUrl(rawUrl) {
  let parsed;
  try {
    parsed = new URL(String(rawUrl || 'http://127.0.0.1:8765'));
  } catch {
    throw new Error('Invalid axx.baseUrl configuration.');
  }
  if (parsed.protocol !== 'http:') {
    throw new Error('AXX loopback bridge only permits http:// on loopback hosts.');
  }
  if (!LOOPBACK_HOSTS.has(parsed.hostname.toLowerCase())) {
    throw new Error(`Refusing non-loopback AXX host: ${parsed.hostname}`);
  }
  if (parsed.username || parsed.password) {
    throw new Error('URL userinfo credentials are not permitted.');
  }
  return parsed.origin;
}

function isSensitiveRelativePath(relPath) {
  const parts = String(relPath || '').replace(/\\/g, '/').toLowerCase().split('/');
  return parts.some(
    (seg) =>
      seg.startsWith('.env') ||
      BLOCKED_PATH_SEGMENTS.includes(seg) ||
      BLOCKED_EXTENSIONS.some((ext) => seg.endsWith(ext))
  );
}

function guardUntrustedText(text) {
  const raw = String(text || '');
  const sanitized = raw.replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F]/g, '');
  const matched = INJECTION_PATTERNS.some((re) => re.test(sanitized));
  return {
    sanitized,
    injectionDetected: matched,
  };
}

function escapeHtml(text) {
  return String(text || '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function resolveRelativePath(document) {
  const folder = vscode.workspace.getWorkspaceFolder(document.uri);
  const rel = folder
    ? path.relative(folder.uri.fsPath, document.uri.fsPath)
    : path.basename(document.uri.fsPath);
  const normalized = rel.replace(/\\/g, '/');
  if (isSensitiveRelativePath(normalized)) {
    throw new Error(`Blocked sensitive path from model context: ${normalized}`);
  }
  return {
    projectId:
      vscode.workspace.getConfiguration('axx').get('projectId') ||
      (folder ? folder.name : 'default'),
    relativePath: normalized,
  };
}

async function getBearerToken(context) {
  const cfgToken = String(vscode.workspace.getConfiguration('axx').get('bearerToken') || '').trim();
  if (cfgToken) {
    return cfgToken;
  }
  const secretToken = await context.secrets.get('axx.bearerToken');
  if (secretToken) {
    return secretToken;
  }
  const entered = await vscode.window.showInputBox({
    title: 'AXX Loopback Bearer Token',
    prompt: 'Enter the local AXX session Bearer token (stored in VS Code SecretStorage).',
    password: true,
    ignoreFocusOut: true,
  });
  if (!entered || !entered.trim()) {
    throw new Error('AXX Bearer token is required for loopback API calls.');
  }
  const clean = entered.trim();
  await context.secrets.store('axx.bearerToken', clean);
  return clean;
}

function postLoopbackJson(baseOrigin, routePath, token, payload) {
  return new Promise((resolve, reject) => {
    const target = new URL(routePath, baseOrigin);
    if (!LOOPBACK_HOSTS.has(target.hostname.toLowerCase())) {
      reject(new Error(`Refusing non-loopback target: ${target.hostname}`));
      return;
    }
    const body = JSON.stringify(payload || {});
    const req = http.request(
      {
        hostname: target.hostname,
        port: target.port || 80,
        path: `${target.pathname}${target.search}`,
        method: 'POST',
        timeout: 8000,
        headers: {
          'Content-Type': 'application/json; charset=utf-8',
          'Content-Length': Buffer.byteLength(body, 'utf8'),
          Authorization: `Bearer ${token}`,
        },
      },
      (res) => {
        const chunks = [];
        res.on('data', (c) => chunks.push(c));
        res.on('end', () => {
          const raw = Buffer.concat(chunks).toString('utf8');
          let parsed;
          try {
            parsed = raw ? JSON.parse(raw) : {};
          } catch {
            reject(new Error(`Invalid JSON response (${res.statusCode}): ${raw.slice(0, 200)}`));
            return;
          }
          if (res.statusCode < 200 || res.statusCode >= 300) {
            reject(new Error(`AXX HTTP ${res.statusCode}: ${JSON.stringify(parsed)}`));
            return;
          }
          resolve(parsed);
        });
      }
    );
    req.on('timeout', () => {
      req.destroy(new Error('AXX loopback request timed out.'));
    });
    req.on('error', (err) => reject(err));
    req.write(body);
    req.end();
  });
}

function activate(context) {
  const output = vscode.window.createOutputChannel('AXX Nexus');
  context.subscriptions.push(output);

  const explainCmd = vscode.commands.registerCommand('axx.explainSelection', async () => {
    const editor = vscode.window.activeTextEditor;
    if (!editor) {
      vscode.window.showWarningMessage('AXX: Open a file and select code first.');
      return;
    }
    try {
      const baseOrigin = validateLoopbackBaseUrl(vscode.workspace.getConfiguration('axx').get('baseUrl'));
      const token = await getBearerToken(context);
      const { projectId, relativePath } = resolveRelativePath(editor.document);
      const sel = editor.selection;
      const startLine = Math.max(1, sel.start.line + 1);
      const endLine = Math.max(startLine, sel.end.line + 1);

      const resp = await postLoopbackJson(baseOrigin, '/axx-api/code/v1/context/build', token, {
        project_id: projectId,
        selections: [{ path: relativePath, start_line: startLine, end_line: endLine }],
      });
      const packet = resp.context || {};
      const fileEntry = (packet.files && packet.files[0]) || {};
      const guarded = guardUntrustedText(fileEntry.content || '');
      output.clear();
      output.appendLine(`[AXX Explain Selection] ${relativePath}:${startLine}-${endLine}`);
      output.appendLine(`Context SHA-256: ${packet.packet_sha256 || 'n/a'}`);
      output.appendLine(`Symbols (${(fileEntry.symbols || []).length}): ${(fileEntry.symbols || []).map((s) => s.name).join(', ')}`);
      if (guarded.injectionDetected) {
        output.appendLine('WARNING: Prompt-injection pattern detected in selected content; treated strictly as untrusted data.');
      }
      output.appendLine('--- Redacted Bounded Context ---');
      output.appendLine(guarded.sanitized);
      output.show(true);
    } catch (err) {
      vscode.window.showErrorMessage(`AXX Explain Selection failed: ${err.message}`);
    }
  });

  const inlineSuggestCmd = vscode.commands.registerCommand('axx.inlineSuggest', async () => {
    const editor = vscode.window.activeTextEditor;
    if (!editor) {
      vscode.window.showWarningMessage('AXX: Open a file to request inline FIM suggestion.');
      return;
    }
    try {
      const baseOrigin = validateLoopbackBaseUrl(vscode.workspace.getConfiguration('axx').get('baseUrl'));
      const token = await getBearerToken(context);
      const { projectId, relativePath } = resolveRelativePath(editor.document);
      const pos = editor.selection.active;
      const prefix = editor.document.getText(new vscode.Range(new vscode.Position(0, 0), pos));
      const lastLine = Math.max(0, editor.document.lineCount - 1);
      const lastChar = editor.document.lineAt(lastLine).text.length;
      const suffix = editor.document.getText(new vscode.Range(pos, new vscode.Position(lastLine, lastChar)));

      const resp = await postLoopbackJson(baseOrigin, '/axx-api/code/v1/fim-suggest', token, {
        project_id: projectId,
        path: relativePath,
        prefix,
        suffix,
        language: editor.document.languageId || 'python',
      });
      const guarded = guardUntrustedText(resp.insertion || '');
      if (guarded.injectionDetected) {
        vscode.window.showWarningMessage('AXX: Blocked inline suggestion due to prompt-injection marker.');
        return;
      }
      if (!guarded.sanitized) {
        vscode.window.showInformationMessage(`AXX FIM: No suggestion (${resp.reason || 'empty'}).`);
        return;
      }

      // Zero auto-apply: require explicit modal confirmation before mutating buffer.
      const choice = await vscode.window.showInformationMessage(
        `AXX FIM Suggestion (${resp.reason || 'fim'}):`,
        { modal: true, detail: guarded.sanitized },
        'Insert Suggestion'
      );
      if (choice === 'Insert Suggestion') {
        await editor.edit((editBuilder) => {
          editBuilder.insert(pos, guarded.sanitized);
        });
      }
    } catch (err) {
      vscode.window.showErrorMessage(`AXX Inline Suggest failed: ${err.message}`);
    }
  });

  const previewHunksCmd = vscode.commands.registerCommand('axx.previewHunks', async () => {
    const editor = vscode.window.activeTextEditor;
    if (!editor) {
      vscode.window.showWarningMessage('AXX: Open a file and select text to preview hunks.');
      return;
    }
    try {
      const baseOrigin = validateLoopbackBaseUrl(vscode.workspace.getConfiguration('axx').get('baseUrl'));
      const token = await getBearerToken(context);
      const { projectId, relativePath } = resolveRelativePath(editor.document);
      const selectedText = editor.document.getText(editor.selection);
      if (!selectedText) {
        vscode.window.showWarningMessage('AXX: Select the exact target text to stage a hunk preview.');
        return;
      }
      const replacementText = await vscode.window.showInputBox({
        title: 'AXX Hunk Preview Replacement',
        prompt: 'Enter proposed replacement text for the selected hunk (preview only, no auto-apply).',
        value: selectedText,
      });
      if (replacementText === undefined) {
        return;
      }

      const ctxResp = await postLoopbackJson(baseOrigin, '/axx-api/code/v1/context/build', token, {
        project_id: projectId,
        selections: [{ path: relativePath }],
      });
      const packet = ctxResp.context;
      const fileMeta = packet && packet.files && packet.files[0];
      if (!packet || !fileMeta) {
        throw new Error('Context build returned no file metadata.');
      }

      const previewResp = await postLoopbackJson(baseOrigin, '/axx-api/code/v1/hunk-preview', token, {
        packet_sha256: packet.packet_sha256,
        file_edits: [
          {
            path: fileMeta.path,
            expected_base_sha256: fileMeta.sha256,
            hunks: [{ old_text: selectedText, new_text: replacementText }],
          },
        ],
        accept_hunks: { [fileMeta.path]: [0] },
      });

      const firstFile = (previewResp.files && previewResp.files[0]) || {};
      const guardedDiff = guardUntrustedText(firstFile.diff || '(no changes)');
      const panel = vscode.window.createWebviewPanel(
        'axxHunkPreview',
        `AXX Hunk Preview: ${relativePath}`,
        vscode.ViewColumn.Beside,
        { enableScripts: false }
      );
      panel.webview.html = [
        '<!DOCTYPE html><html><body style="font-family:monospace;padding:16px;">',
        `<h3>${escapeHtml(relativePath)} (preview_sha256: ${escapeHtml(firstFile.preview_sha256 || 'n/a')})</h3>`,
        guardedDiff.injectionDetected
          ? '<p style="color:#b00020;font-weight:bold;">Warning: Prompt-injection marker detected and neutralized.</p>'
          : '',
        `<pre>${escapeHtml(guardedDiff.sanitized)}</pre>`,
        '</body></html>',
      ].join('');

      if (!guardedDiff.injectionDetected && firstFile.changed) {
        const confirmApply = await vscode.window.showInformationMessage(
          `Apply previewed hunk to ${relativePath}?`,
          { modal: true },
          'Apply Hunk'
        );
        if (confirmApply === 'Apply Hunk') {
          await editor.edit((editBuilder) => {
            editBuilder.replace(editor.selection, replacementText);
          });
        }
      }
    } catch (err) {
      vscode.window.showErrorMessage(`AXX Preview Hunks failed: ${err.message}`);
    }
  });

  const openStudioCmd = vscode.commands.registerCommand('axx.openCodeStudio', async () => {
    try {
      const baseOrigin = validateLoopbackBaseUrl(vscode.workspace.getConfiguration('axx').get('baseUrl'));
      await vscode.env.openExternal(vscode.Uri.parse(`${baseOrigin}/`));
    } catch (err) {
      vscode.window.showErrorMessage(`AXX Open Code Studio failed: ${err.message}`);
    }
  });

  context.subscriptions.push(explainCmd, inlineSuggestCmd, previewHunksCmd, openStudioCmd);
}

function deactivate() {}

module.exports = {
  activate,
  deactivate,
  validateLoopbackBaseUrl,
  isSensitiveRelativePath,
  guardUntrustedText,
  escapeHtml,
};
