const vscode = require('vscode');
const fs = require('fs');
const path = require('path');

const META = {
  complete: ['✓', 'Completado', 'sdd.status.success'],
  confirmed: ['✓', 'Confirmado', 'sdd.status.success'],
  approved: ['✓', 'Aprobado', 'sdd.status.success'],
  pass: ['✓', 'PASS', 'sdd.status.success'],
  valid: ['!', 'Validado; falta confirmar', 'sdd.status.warning'],
  pending: ['!', 'Pendiente', 'sdd.status.warning'],
  review: ['!', 'Revisión pendiente', 'sdd.status.warning'],
  stale: ['↻', 'Stale', 'sdd.status.warning'],
  invalid: ['✗', 'Inválido', 'sdd.status.error'],
  blocked: ['!', 'Bloqueado', 'sdd.status.error'],
  critical: ['!', 'Crítico', 'sdd.status.error'],
  in_progress: ['◐', 'En progreso', 'sdd.status.info'],
  not_started: ['○', 'No iniciado', 'sdd.status.muted'],
  na: ['–', 'N/A', 'sdd.status.muted'],
  superseded: ['–', 'Superseded', 'sdd.status.muted'],
  rejected: ['–', 'Rechazado', 'sdd.status.muted'],
  unknown: ['?', 'Desconocido', 'sdd.status.muted']
};

class SddDecorationProvider {
  constructor() {
    this._emitter = new vscode.EventEmitter();
    this.onDidChangeFileDecorations = this._emitter.event;
    this.states = new Map();
  }

  refresh() {
    this.states.clear();
    const folders = vscode.workspace.workspaceFolders || [];
    for (const wf of folders) {
      const statusPath = path.join(wf.uri.fsPath, '.sdd', 'status.json');
      if (!fs.existsSync(statusPath)) continue;
      try {
        const data = JSON.parse(fs.readFileSync(statusPath, 'utf8'));
        this.states.set(wf.uri.fsPath, data);
      } catch (_) {}
    }
    this._emitter.fire(undefined);
  }

  provideFileDecoration(uri) {
    const wf = vscode.workspace.getWorkspaceFolder(uri);
    if (!wf) return undefined;
    const data = this.states.get(wf.uri.fsPath);
    if (!data || !data.paths) return undefined;
    const rel = path.relative(wf.uri.fsPath, uri.fsPath).split(path.sep).join('/');
    const item = data.paths[rel];
    if (!item) return undefined;
    const [badge, tooltip, colorId] = META[item.status] || META.unknown;
    return new vscode.FileDecoration(badge, `SDD: ${tooltip}`, new vscode.ThemeColor(colorId));
  }
}

function statusSymbol(status) {
  const m = META[status] || META.unknown;
  return m[0];
}

function activate(context) {
  const provider = new SddDecorationProvider();
  provider.refresh();
  context.subscriptions.push(vscode.window.registerFileDecorationProvider(provider));

  const statusBar = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Left, 90);
  statusBar.command = 'sdd.openStatusFile';
  context.subscriptions.push(statusBar);

  function updateStatusBar() {
    provider.refresh();
    const folders = vscode.workspace.workspaceFolders || [];
    if (!folders.length) { statusBar.hide(); return; }
    const data = provider.states.get(folders[0].uri.fsPath);
    if (!data || !data.project) { statusBar.hide(); return; }
    const p = data.project;
    statusBar.text = `SDD: ${p.profile || '?'} | Steering ${statusSymbol(p.steering_status)}`;
    statusBar.tooltip = 'SDD-CLI 3 project status. Click to open .sdd/status.json';
    statusBar.show();
  }

  updateStatusBar();
  context.subscriptions.push(vscode.commands.registerCommand('sdd.refreshStatus', updateStatusBar));
  context.subscriptions.push(vscode.commands.registerCommand('sdd.openStatusFile', async () => {
    const folders = vscode.workspace.workspaceFolders || [];
    if (!folders.length) return;
    const uri = vscode.Uri.file(path.join(folders[0].uri.fsPath, '.sdd', 'status.json'));
    try { await vscode.window.showTextDocument(await vscode.workspace.openTextDocument(uri)); } catch (_) {}
  }));

  const watchers = [];
  for (const wf of vscode.workspace.workspaceFolders || []) {
    const pattern = new vscode.RelativePattern(wf, '.sdd/status.json');
    const watcher = vscode.workspace.createFileSystemWatcher(pattern);
    watcher.onDidChange(updateStatusBar);
    watcher.onDidCreate(updateStatusBar);
    watcher.onDidDelete(updateStatusBar);
    watchers.push(watcher);
  }
  context.subscriptions.push(...watchers);
}

function deactivate() {}
module.exports = { activate, deactivate };
