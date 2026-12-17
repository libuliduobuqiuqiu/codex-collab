import {
  App,
  applyDocumentTheme,
  applyHostStyleVariables,
} from '@modelcontextprotocol/ext-apps';

type Executor = 'agy' | 'codex' | 'skip';
type ActiveTab = 'monitor' | 'config' | 'quota';
type FeedFilter = 'all' | 'thought' | 'file' | 'action' | 'message';

interface StageConfig {
  executor: Executor;
  pause_after: boolean;
}

interface Config {
  mode: string;
  stages: Record<string, StageConfig>;
  codex: {
    model: string;
    reasoning_effort: string;
    sandbox: string;
    use_worktree: boolean;
    timeout_sec: number;
    idle_timeout_sec: number;
    on_timeout: 'warn' | 'terminate';
    max_retries: number;
    fallback_to_agy: boolean;
    codex_bin: string;
  };
  handoff: {
    spec_path: string;
    report_path: string;
    auto_git_snapshot: boolean;
  };
  ui: {
    show_turn_banner: boolean;
  };
}

interface QuotaWindow {
  label: string;
  used_percent: number;
  remaining_percent: number;
  window_minutes: number;
  resets_at_text?: string | null;
  countdown_text?: string | null;
}

interface QuotaBucket {
  limit_id: string;
  plan_type?: string | null;
  primary?: QuotaWindow | null;
  secondary?: QuotaWindow | null;
}

interface QuotaInfo {
  ok: boolean;
  source?: string;
  error?: string;
  fetched_at_text?: string;
  primary_bucket?: QuotaBucket | null;
  token_stats?: {
    total_threads: number;
    total_tokens: number;
    tokens_24h: number;
    tokens_7d: number;
  };
}

interface FileChangeItem {
  action: string;
  path: string;
  abs_path: string;
}

interface JobEvent {
  seq: number;
  ts: number;
  time_text: string;
  kind: 'thought' | 'action' | 'file' | 'plan' | 'message' | 'status' | 'error';
  tag: string;
  phase?: string;
  title: string;
  detail?: string;
  extra?: {
    timeout_warning?: boolean;
    exit_code?: number | null;
    ok?: boolean;
    command?: string;
    files?: FileChangeItem[];
  };
}

interface JobMeta {
  job_id: string;
  stage: string;
  mode: string;
  cwd: string;
  model: string;
  reasoning_effort: string;
  status: string;
  current_activity: string;
  current_activity_label?: string;
  current_detail: string;
  elapsed_sec: number;
  conversation_id: string;
  idle_sec: number;
  timeout_warning?: { reason: string; message: string } | null;
  last_seq: number;
  summary_only?: boolean;
  summary?: string;
  counts?: Record<string, number>;
}

interface ActiveJob {
  meta: JobMeta;
  events: JobEvent[];
}

interface RunItem {
  cwd?: string;
  conversation_id?: string;
  job_id?: string;
  timestamp: number;
  stage: string;
  mode: string;
  ok: boolean;
  duration_sec: number;
  model: string;
  reasoning_effort: string;
  usage?: Record<string, number>;
  summary?: string;
}

type Scope = 'session' | 'project' | 'all';
interface Session {
  conversation_id: string;
  project_name: string;
  cwd: string;
  task_title: string;
}

interface ArchiveJob {
  job_id: string;
  stage: string;
  status: string;
  duration_sec: number;
  summary: string;
}

interface FullState {
  conversation_id: string;
  workspace_cwd: string;
  sessions: Record<string, Session>;
  scope: Scope;
  config: Config;
  presets: Array<{ id: string; name: string; short: string; description: string }>;
  stages_meta: Array<{ id: string; label: string; desc: string }>;
  board: {
    task_title: string;
    cwd: string;
    spec_path: string;
    report_path: string;
    active_stage: string | null;
    stages: Record<
      string,
      { id: string; label: string; executor: Executor; status: string; summary: string }
    >;
  };
  runs: RunItem[];
  archive_jobs: ArchiveJob[];
  archive_total?: number;
  latest_running_job_id: string;
  active_job?: ActiveJob | null;
  models_info: {
    defaults: { model: string; reasoning_effort: string };
    models: Array<{ slug: string; display_name: string; efforts: string[] }>;
  };
  quota: QuotaInfo;
  codex_bin: string | null;
}

const ICONS = {
  spark: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3l1.9 5.8a2 2 0 0 0 1.3 1.3L21 12l-5.8 1.9a2 2 0 0 0-1.3 1.3L12 21l-1.9-5.8a2 2 0 0 0-1.3-1.3L3 12l5.8-1.9a2 2 0 0 0 1.3-1.3L12 3z"/></svg>`,
  terminal: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="4 17 10 11 4 5"/><line x1="12" y1="19" x2="20" y2="19"/></svg>`,
  filePen: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 20h9"/><path d="M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4Z"/></svg>`,
  message: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>`,
  alert: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="12"/><line x1="12" y1="16" x2="12.01" y2="16"/></svg>`,
  chevRight: `<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="9 18 15 12 9 6"/></svg>`,
  arrowLeft: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="19" y1="12" x2="5" y2="12"/><polyline points="12 19 5 12 12 5"/></svg>`,
  copy: `<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>`,
  check: `<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>`,
  extFile: `<svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/></svg>`,
  close: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>`,
  logo: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><polyline points="16 18 22 12 16 6"/><polyline points="8 6 2 12 8 18"/></svg>`,
};

const app = new App({ name: 'codex-collab', version: '0.4.1' }, {});

let state: FullState | null = null;
let activeTab: ActiveTab = 'monitor';
let feedFilter: FeedFilter = 'all';
let viewingJobId = '';
let lastKnownRunningJobId = '';
let explicitToolConvId = '';
let selectedEventSeq: number | null = null;
let lastVisibleEvents: JobEvent[] = [];
let highestRenderedSeq = 0;
let lastRenderedJobId = '';
let refreshingQuota = false;
let saving = false;
let toastTimer: number | null = null;
let pollTimer: number | null = null;
let pollingFeed = false;
let boundConversationId: string | undefined;
let boundCwd = '';
let scope: Scope = 'session';
let generation = 0;

function defaultScope(): Scope {
  const caps = app.getHostCapabilities();
  return caps?.message || caps?.updateModelContext ? 'session' : 'all';
}

function scopeArgs() {
  return { scope, conversation_id: boundConversationId, workspace_cwd: boundCwd };
}

function scopePills() {
  return `<div class="seg scope-pills">${Object.entries({session:'本会话', project:'本项目', all:'全部'})
    .map(([key, label]) => `<button data-scope="${key}" aria-pressed="${key === scope}" class="${key === scope ? 'on-agy' : ''}">${label}</button>`).join('')}</div>`;
}

function scopeStrip() {
  const sessions = Object.values(state?.sessions || {});
  const options = sessions.map((item) => {
    const label = [item.project_name, item.task_title, item.conversation_id.slice(0, 8)].filter(Boolean).join(' · ');
    return `<option value="${esc(item.conversation_id)}" ${scope === 'session' && item.conversation_id === boundConversationId ? 'selected' : ''}>${esc(label)}</option>`;
  });
  if (scope !== 'session') {
    const project = boundCwd.split('/').pop() || '当前项目';
    options.unshift(`<option selected disabled value="">${scope === 'all' ? '全部项目' : esc(project)} · 选择会话</option>`);
  } else if (!sessions.some(s => s.conversation_id === boundConversationId)) {
    options.unshift(`<option selected value="">${esc(boundCwd.split('/').pop() || boundConversationId || '选择会话')}</option>`);
  }
  return `<div class="scope-strip">${scopePills()}<select id="session-picker" aria-label="切换会话" title="${esc(boundCwd)}">${options.join('')}</select></div>`;
}

function applyFullState(sc: FullState) {
  ++generation;
  closeDetailDrawer();
  viewingJobId = '';
  feedFilter = 'all';
  lastKnownRunningJobId = sc.latest_running_job_id || '';
  state = sc;
  render();
}

async function switchScope(next: Scope, session?: Session) {
  const token = ++generation;
  closeDetailDrawer();
  const args = {scope: next, conversation_id: session?.conversation_id ?? boundConversationId,
    workspace_cwd: session?.cwd ?? boundCwd};
  try {
    const res = await app.callServerTool({ name: 'app_get_state', arguments: args });
    const sc = res.structuredContent as unknown as FullState;
    if (token !== generation) return;
    if (!sc?.config) throw new Error('无法读取会话');
    scope = next;
    boundConversationId = args.conversation_id ?? sc.conversation_id ?? '';
    boundCwd = args.workspace_cwd || sc.workspace_cwd || '';
    applyFullState(sc);
  } catch (err) {
    if (token !== generation) return;
    if (state) { render(); showToast(String(err)); }
    else document.getElementById('main-layer')!.textContent = `连接失败 · ${String(err)}`;
  }
}

function showToast(msg: string) {
  const el = document.getElementById('toast');
  if (!el) return;
  el.textContent = msg;
  el.classList.add('show');
  if (toastTimer) window.clearTimeout(toastTimer);
  toastTimer = window.setTimeout(() => el.classList.remove('show'), 2100);
}

function esc(v: unknown): string {
  return String(v ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function fmtTokens(n: number | undefined): string {
  const v = Number(n || 0);
  if (v >= 1_000_000) return `${(v / 1_000_000).toFixed(2)}M`;
  if (v >= 1_000) return `${(v / 1_000).toFixed(1)}K`;
  return String(v);
}

function fmtTime(ts: number): string {
  try {
    return new Date(ts * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  } catch {
    return '';
  }
}

function barColor(remainingPct: number): string {
  if (remainingPct <= 15) return 'var(--err)';
  if (remainingPct <= 40) return 'var(--warn)';
  return 'var(--ok)';
}

function stripShellWrapper(raw: string, cwd: string): string {
  let s = raw.trim().replace(/^运行命令:\s*/, '').replace(/^命令完成\s*\([^)]*\):\s*/, '');
  s = s.replace(/^`(.*)`$/s, '$1').trim();
  const m = s.match(/^(?:\/(?:usr\/)?bin\/)?(?:zsh|bash|sh)\s+-(?:l?c)\s+(['"])([\s\S]*)\1\s*$/);
  if (m) s = m[2].trim();
  if (cwd) {
    const pref = cwd.replace(/\/+$/, '') + '/';
    s = s.split(pref).join('').replace(`cd ${cwd.replace(/\/+$/, '')} && `, '');
  }
  const lines = s.split('\n').map((l) => l.trim()).filter(Boolean);
  if (lines.length > 1) return `${lines[0]} … (${lines.length} 行)`;
  return lines[0] || s;
}

/** Normalize both v0.3 events and legacy v0.2 events on disk so existing runs look clean immediately. */
function normalizeEvents(events: JobEvent[], cwd: string): JobEvent[] {
  const out: JobEvent[] = [];
  const seenFileSeq = new Set<string>();
  for (const ev of events) {
    if (ev.kind === 'status' && !ev.extra?.timeout_warning) continue;
    if (ev.kind === 'action' && ev.phase === 'started' && (ev.title || '').startsWith('运行命令:')) {
      continue; // legacy duplicate start row
    }
    if (ev.kind === 'thought' && ev.title === '正在深度思考并规划下一步操作…') {
      continue; // legacy placeholder
    }
    const copy: JobEvent = { ...ev, extra: ev.extra ? { ...ev.extra } : undefined };
    copy.tag = (copy.tag || '').replace(/^\[|\]$/g, '').replace(' · ', ' ');

    if (copy.kind === 'action') {
      const hasFail =
        copy.extra?.ok === false ||
        (copy.extra?.exit_code !== undefined && copy.extra.exit_code !== null && copy.extra.exit_code !== 0) ||
        copy.title.includes('❌') ||
        /exit=[1-9]/.test(copy.title);
      const cleanedCmd = stripShellWrapper(copy.title.replace(/^[✅❌]\s*(exit=\d+\s*)?/, ''), cwd);
      copy.title = cleanedCmd;
      copy.extra = { ...(copy.extra || {}), ok: !hasFail, command: cleanedCmd };
    } else if (copy.kind === 'file') {
      if (!copy.extra?.files || !copy.extra.files.length) {
        const items: FileChangeItem[] = [];
        const parts = copy.title.replace(/`/g, '').split(/[、,]\s*/);
        for (const p of parts) {
          const m = p.match(/^(update|add|create|delete|remove|修改|新增|删除)[:\s]+(.+)$/i);
          const actRaw = m ? m[1].toLowerCase() : '修改';
          const act = actRaw === 'add' || actRaw === 'create' || actRaw === '新增'
            ? '新增'
            : actRaw === 'delete' || actRaw === 'remove' || actRaw === '删除'
            ? '删除'
            : '修改';
          const rawPath = (m ? m[2] : p).trim();
          if (!rawPath) continue;
          const abs = rawPath.startsWith('/') ? rawPath : `${cwd.replace(/\/+$/, '')}/${rawPath}`;
          const rel = cwd && rawPath.startsWith(cwd.replace(/\/+$/, '') + '/')
            ? rawPath.slice(cwd.replace(/\/+$/, '').length + 1)
            : rawPath;
          items.push({ action: act, path: rel, abs_path: abs });
        }
        copy.extra = { ...(copy.extra || {}), files: items };
        if (items.length) copy.title = items.map((x) => `${x.action} ${x.path}`).join('、');
      } else {
        copy.title = copy.title.replace(/`/g, '');
      }
      // Deduplicate consecutive identical file rows from legacy v0.2
      const dedupeKey = `${copy.time_text}|${copy.title}`;
      if (seenFileSeq.has(dedupeKey)) continue;
      seenFileSeq.add(dedupeKey);
    } else if (copy.kind === 'message') {
      copy.tag = 'Codex 总结';
    }
    out.push(copy);
  }
  return out;
}

const codeBlockStore: string[] = [];

function highlightCode(code: string, lang: string): string {
  const l = lang.toLowerCase();
  const escaped = esc(code);
  if (l === 'diff' || l === 'patch') {
    return escaped
      .split('\n')
      .map((line) => {
        if (line.startsWith('+') && !line.startsWith('+++')) return `<span class="tok-add">${line}</span>`;
        if (line.startsWith('-') && !line.startsWith('---')) return `<span class="tok-del">${line}</span>`;
        if (line.startsWith('@@')) return `<span class="tok-hunk">${line}</span>`;
        return line;
      })
      .join('\n');
  }
  if (l === 'output' || l === 'terminal' || l === 'log') {
    return escaped
      .split('\n')
      .map((line) => {
        if (/^\s*(\+|diff )/.test(line)) return `<span class="tok-add">${line}</span>`;
        if (/(PASSED|passed|✓|\bOK\b)/.test(line)) {
          return line.replace(/(PASSED|\d+ passed|✓)/g, '<span class="tok-pass">$1</span>');
        }
        if (/(FAILED|ERROR|Error|Traceback|Exception|✗)/.test(line)) {
          return line.replace(/(FAILED|ERROR|Traceback|Exception|✗)/g, '<span class="tok-fail">$1</span>');
        }
        return line;
      })
      .join('\n');
  }
  // Tokenize comments, strings, keywords, numbers safely in a single pass
  const re =
    /(\/\/[^\n]*|#[^\n]*)|(&quot;(?:\\.|[^&]|&(?!quot;))*?&quot;|&#39;(?:\\.|[^&]|&(?!#39;))*?&#39;|'(?:\\.|[^'\\])*')|\b(async|await|const|let|var|function|return|import|export|from|def|class|if|elif|else|for|while|try|except|finally|with|as|True|False|None|true|false|null|interface|type|public|private|cd|echo|pytest|pnpm|npm|git|python3?)\b|\b(\d+(?:\.\d+)?)\b/g;
  return escaped.replace(re, (m, cmt, str, kw, num) => {
    if (cmt) return `<span class="tok-cmt">${cmt}</span>`;
    if (str) return `<span class="tok-str">${str}</span>`;
    if (kw) return `<span class="tok-kw">${kw}</span>`;
    if (num) return `<span class="tok-num">${num}</span>`;
    return m;
  });
}

function renderCodeCard(code: string, lang: string, wrap = false): string {
  const idx = codeBlockStore.length;
  codeBlockStore.push(code);
  const label = lang || 'code';
  return `
    <div class="code-card">
      <div class="code-hd">
        <span>${esc(label)}</span>
        <button class="code-copy" data-copy-code="${idx}">${ICONS.copy}<span>复制</span></button>
      </div>
      <pre class="code-pre ${wrap ? 'wrap' : ''}">${highlightCode(code, label)}</pre>
    </div>
  `;
}

function formatInline(line: string): string {
  // Protect inline code spans first so bold/italic won't mangle code
  const inlineCodes: string[] = [];
  let s = line.replace(/`([^`]+)`/g, (_, c) => {
    const i = inlineCodes.length;
    inlineCodes.push(`<code>${c}</code>`);
    return `\u0000IC${i}\u0000`;
  });
  s = s
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
    .replace(/(^|[\s(])\*([^*\n]+)\*(?=[\s).,!?]|$)/g, '$1<em>$2</em>');
  return s.replace(/\u0000IC(\d+)\u0000/g, (_, i) => inlineCodes[Number(i)] || '');
}

function renderRichMarkdown(text: string): string {
  const src = text.replace(/\r\n/g, '\n');
  const lines = src.split('\n');
  const out: string[] = [];
  let i = 0;

  while (i < lines.length) {
    const raw = lines[i];
    const trimmed = raw.trim();

    if (!trimmed) {
      i++;
      continue;
    }

    // Fenced code block ```lang
    const fence = trimmed.match(/^```([\w.+-]*)/);
    if (fence) {
      const lang = fence[1] || '';
      i++;
      const buf: string[] = [];
      while (i < lines.length && !lines[i].trim().startsWith('```')) {
        buf.push(lines[i]);
        i++;
      }
      if (i < lines.length) i++;
      out.push(renderCodeCard(buf.join('\n'), lang));
      continue;
    }

    // Heading #..####
    const h = trimmed.match(/^(#{1,4})\s+(.+)$/);
    if (h) {
      const lvl = h[1].length;
      out.push(`<h${lvl}>${formatInline(esc(h[2]))}</h${lvl}>`);
      i++;
      continue;
    }

    // Horizontal rule
    if (/^(-{3,}|\*{3,}|_{3,})$/.test(trimmed)) {
      out.push('<hr/>');
      i++;
      continue;
    }

    // Blockquote
    if (trimmed.startsWith('>')) {
      const qLines: string[] = [];
      while (i < lines.length && lines[i].trim().startsWith('>')) {
        qLines.push(lines[i].trim().replace(/^>\s?/, ''));
        i++;
      }
      out.push(`<blockquote><p>${qLines.map((l) => formatInline(esc(l))).join('<br/>')}</p></blockquote>`);
      continue;
    }

    // GFM Table
    if (trimmed.includes('|') && i + 1 < lines.length && /^\s*\|?[\s:-]+\|[\s|:-]*$/.test(lines[i + 1])) {
      const parseRow = (row: string) =>
        row
          .trim()
          .replace(/^\||\|$/g, '')
          .split('|')
          .map((c) => formatInline(esc(c.trim())));
      const headers = parseRow(raw);
      i += 2;
      const bodyRows: string[][] = [];
      while (i < lines.length && lines[i].includes('|') && lines[i].trim()) {
        bodyRows.push(parseRow(lines[i]));
        i++;
      }
      const ths = headers.map((c) => `<th>${c}</th>`).join('');
      const trs = bodyRows.map((r) => `<tr>${r.map((c) => `<td>${c}</td>`).join('')}</tr>`).join('');
      out.push(`<table><thead><tr>${ths}</tr></thead><tbody>${trs}</tbody></table>`);
      continue;
    }

    // Unordered / Task list
    if (/^[-*•]\s+/.test(trimmed)) {
      const items: string[] = [];
      while (i < lines.length && /^[-*•]\s+/.test(lines[i].trim())) {
        const body = lines[i].trim().replace(/^[-*•]\s+/, '');
        const task = body.match(/^\[(x|X| )\]\s+(.+)$/);
        if (task) {
          const done = task[1].toLowerCase() === 'x';
          items.push(
            `<li class="task-item"><span class="task-box ${done ? '' : 'todo'}">${done ? '☑' : '☐'}</span><span>${formatInline(esc(task[2]))}</span></li>`,
          );
        } else {
          items.push(`<li>${formatInline(esc(body))}</li>`);
        }
        i++;
      }
      out.push(`<ul>${items.join('')}</ul>`);
      continue;
    }

    // Ordered list
    if (/^\d+\.\s+/.test(trimmed)) {
      const items: string[] = [];
      while (i < lines.length && /^\d+\.\s+/.test(lines[i].trim())) {
        const body = lines[i].trim().replace(/^\d+\.\s+/, '');
        items.push(`<li>${formatInline(esc(body))}</li>`);
        i++;
      }
      out.push(`<ol>${items.join('')}</ol>`);
      continue;
    }

    // Paragraph (consume until blank line or structural line)
    const para: string[] = [];
    while (
      i < lines.length &&
      lines[i].trim() &&
      !/^(```|#{1,4}\s|>|[-*•]\s|\d+\.\s|(-{3,}|\*{3,})$)/.test(lines[i].trim())
    ) {
      para.push(formatInline(esc(lines[i])));
      i++;
    }
    if (para.length) out.push(`<p>${para.join('<br/>')}</p>`);
  }

  return out.join('');
}

async function openFileInHost(absPath: string) {
  if (!absPath) return;
  const uri = absPath.startsWith('file://') ? absPath : `file://${absPath}`;
  try {
    await (app as any).request(
      {
        method: 'com.google.antigravity/toggle-aux-pane',
        params: { tabType: 'fileView', uri },
      },
      { parse: (v: unknown) => v },
    );
  } catch {
    await copyText(absPath, '已复制文件路径');
  }
}

async function copyText(text: string, toastMsg = '已复制到剪贴板', triggerBtn?: HTMLButtonElement | null) {
  try {
    await navigator.clipboard.writeText(text);
  } catch {
    const ta = document.createElement('textarea');
    ta.value = text;
    document.body.appendChild(ta);
    ta.select();
    document.execCommand('copy');
    ta.remove();
  }
  showToast(toastMsg);
  if (triggerBtn) {
    const origHtml = triggerBtn.innerHTML;
    triggerBtn.classList.add('copied');
    triggerBtn.innerHTML = `${ICONS.check}<span>已复制</span>`;
    window.setTimeout(() => {
      if (triggerBtn.isConnected) {
        triggerBtn.classList.remove('copied');
        triggerBtn.innerHTML = origHtml;
      }
    }, 1400);
  }
}

async function syncModelContextIfSupported(cfg: Config, silent = true) {
  const caps = app.getHostCapabilities();
  if (!caps?.updateModelContext) return;
  try {
    const preset = state?.presets.find((p) => p.id === cfg.mode);
    const chain = (state?.stages_meta || [])
      .filter((s) => cfg.stages[s.id]?.executor !== 'skip')
      .map((s) => `${s.label}:${cfg.stages[s.id].executor === 'codex' ? 'Codex' : 'AGY'}`)
      .join(' -> ');
    await app.updateModelContext({
      content: [
        {
          type: 'text',
          text: `[Codex 协作台当前策略] mode=${cfg.mode} | 路由: ${chain} | 模型: ${cfg.codex.model || '默认'}`,
          _meta: { 'com.google.antigravity/ui': { label: `协作模式: ${preset?.name || cfg.mode}` } },
        } as any,
      ],
    });
    if (!silent) showToast('已附带策略到下条消息');
  } catch {
    // ignore
  }
}

async function savePatch(patch: Record<string, unknown>, applyPresetStages = false) {
  if (saving) return;
  saving = true;
  const token = generation;
  try {
    const res = await app.callServerTool({
      name: 'app_save_config',
      arguments: { ...scopeArgs(), patch, apply_preset_stages: applyPresetStages },
    });
    const sc = (res as any)?.structuredContent;
    if (token === generation && sc?.config) {
      applyFullState(sc);
      showToast('已保存');
      await syncModelContextIfSupported(state.config, true);
    }
  } catch (err) {
    showToast(`保存失败: ${String(err)}`);
  } finally {
    saving = false;
  }
}

async function refreshQuota() {
  if (refreshingQuota) return;
  refreshingQuota = true;
  render();
  try {
    const res = await app.callServerTool({ name: 'app_refresh_quota', arguments: {} });
    const q = (res as any)?.structuredContent?.quota;
    if (q && state) {
      state.quota = q;
      showToast(q.ok ? '额度已刷新' : '刷新失败');
    }
  } catch (err) {
    showToast(`刷新失败: ${String(err)}`);
  } finally {
    refreshingQuota = false;
    render();
  }
}

async function resetBoard() {
  const token = generation;
  try {
    const res = await app.callServerTool({ name: 'app_reset_board', arguments: scopeArgs() });
    const sc = (res as any)?.structuredContent;
    if (token === generation && sc?.config) {
      applyFullState(sc);
      showToast('流程已重置');
    }
  } catch (err) {
    showToast(`重置失败: ${String(err)}`);
  }
}

async function cancelActiveJob() {
  const token = generation;
  const jid = state?.active_job?.meta?.job_id || '';
  if (!jid) return;
  try {
    const res = await app.callServerTool({ name: 'app_cancel_job', arguments: { ...scopeArgs(), job_id: jid } });
    const sc = (res as any)?.structuredContent;
    if (token === generation && sc?.config) {
      applyFullState(sc);
      showToast(sc.cancel?.error || '已中止任务');
    }
  } catch (err) {
    showToast(`中止失败: ${String(err)}`);
  }
}

async function snoozeTimeout() {
  const job = state?.active_job;
  if (!job) return;
  try {
    const res = await app.callServerTool({ name: 'app_snooze_timeout',
      arguments: { ...scopeArgs(), job_id: job.meta.job_id, extra_sec: 600 } });
    const sc = res.structuredContent as any;
    if (!sc?.ok) throw new Error(sc?.error || '无法延长等待');
    if (state?.active_job?.meta.job_id === job.meta.job_id && state.active_job.meta.status === 'running') {
      state.active_job.meta = sc.meta;
      render();
      showToast('已延长等待 10 分钟');
    }
  } catch (err) { showToast(String(err)); }
}

function updateArchive(view: FullState, feed: Partial<FullState>) {
  if (feed.sessions) view.sessions = feed.sessions;
  if (feed.board) view.board = feed.board;
  if (feed.runs) view.runs = feed.runs;
  if (feed.archive_jobs) {
    view.archive_jobs = feed.archive_jobs;
    view.archive_total = feed.archive_total;
  }
  lastKnownRunningJobId = feed.latest_running_job_id || '';
  view.latest_running_job_id = lastKnownRunningJobId;
}

async function openHistoricalJob(jobId: string) {
  const token = ++generation;
  viewingJobId = jobId;
  closeDetailDrawer();
  activeTab = 'monitor';
  feedFilter = 'all';
  try {
    const res = await app.callServerTool({
      name: 'app_get_job_feed',
      arguments: { ...scopeArgs(), job_id: jobId, since_seq: 0, limit: 150 },
    });
    const sc = (res as any)?.structuredContent;
    if (token !== generation) return;
    if (state && sc?.progress?.found && sc.progress.meta) {
      updateArchive(state, sc);
      state.active_job = { meta: sc.progress.meta, events: sc.progress.events || [] };
    } else throw new Error('该任务日志已不可用');
  } catch (err) {
    if (token !== generation) return;
    viewingJobId = '';
    showToast(String(err));
  }
  render();
}

async function silentPollFeed() {
  if (pollingFeed || !state) return;
  pollingFeed = true;
  const token = generation;
  try {
    const cur = state.active_job;
    const targetId = viewingJobId;
    let since = cur?.meta?.last_seq || 0;
    const res = await app.callServerTool({
      name: 'app_get_job_feed',
      arguments: { ...scopeArgs(), job_id: targetId, cursor_job_id: cur?.meta?.job_id || "", since_seq: since, limit: 150 },
    });
    let sc = res.structuredContent as any;
    if (!sc || !state || token !== generation) return;

    const running = sc.latest_running_job_id;
    const newJob = !!running && running !== lastKnownRunningJobId;
    if (newJob) {
      if (since || sc.progress?.meta?.job_id !== running) {
        const live = await app.callServerTool({
          name: 'app_get_job_feed',
          arguments: { ...scopeArgs(), job_id: running, since_seq: 0, limit: 150 },
        });
        sc = live.structuredContent;
        if (!sc || !state || token !== generation || !sc.progress?.found) return;
      }
      since = 0;
      viewingJobId = '';
      feedFilter = 'all';
      closeDetailDrawer();
    }

    const signature = (view: FullState) => {
      const meta = view.active_job?.meta;
      return JSON.stringify([view.sessions, view.runs, view.board, view.latest_running_job_id, view.archive_total,
        view.archive_jobs?.map(j => [j.job_id, j.status]), meta?.job_id, meta?.status,
        meta?.last_seq, meta?.summary_only, meta?.current_detail, meta?.current_activity, meta?.timeout_warning,
        activeTab === 'monitor' && Math.floor(meta?.elapsed_sec || 0)]);
    };
    const prevSig = signature(state);
    updateArchive(state, sc);
    const prog = sc.progress;
    if (prog && prog.found && prog.meta) {
      const sameJob = state.active_job?.meta?.job_id === prog.meta.job_id;
      const merged =
        sameJob && since > 0
          ? [...(state.active_job?.events || []), ...(prog.events || [])].slice(-250)
          : prog.events || [];
      state.active_job = { meta: prog.meta, events: merged };
    } else state.active_job = null;

    if ((newJob || prevSig !== signature(state)) && activeTab !== 'config' && selectedEventSeq === null) {
      const vp = document.getElementById('viewport');
      const nearBottom = vp ? vp.scrollHeight - vp.scrollTop - vp.clientHeight < 64 : true;
      const top = vp ? vp.scrollTop : 0;
      render();
      const vp2 = document.getElementById('viewport');
      if (vp2) vp2.scrollTop = newJob || nearBottom ? vp2.scrollHeight : top;
    }
  } catch {
    // quiet
  } finally {
    pollingFeed = false;
    schedulePoll();
  }
}

function schedulePoll() {
  if (pollTimer) {
    window.clearTimeout(pollTimer);
    pollTimer = null;
  }
  if (!state) return;
  const isRunning = state.active_job?.meta?.status === 'running';
  const stageRunningCodex = Object.values(state.board?.stages || {}).some(
    (st) => st.status === 'running' && st.executor === 'codex',
  );
  if (isRunning || lastKnownRunningJobId) {
    pollTimer = window.setTimeout(() => void silentPollFeed(), 2000);
  } else if (stageRunningCodex || activeTab !== 'config') {
    pollTimer = window.setTimeout(() => void silentPollFeed(), stageRunningCodex ? 3000 : 8000);
  }
}

function eventIcon(ev: JobEvent): string {
  if (ev.kind === 'thought') return ICONS.spark;
  if (ev.kind === 'file') return ICONS.filePen;
  if (ev.kind === 'message') return ICONS.message;
  if (ev.kind === 'error' || (ev.kind === 'action' && ev.extra?.ok === false)) return ICONS.alert;
  return ICONS.terminal;
}

function renderPipelineBar(): string {
  if (!state) return '';
  const { stages_meta, board } = state;
  const items = stages_meta
    .map((s, idx) => {
      const st = board?.stages?.[s.id] || { label: s.label, executor: 'agy', status: 'pending', summary: '' };
      const cls =
        st.status === 'running'
          ? 'is-running'
          : st.status === 'waiting_approval'
          ? 'is-wait'
          : st.status === 'done'
          ? 'is-done'
          : st.status === 'failed'
          ? 'is-failed'
          : st.status === 'skipped'
          ? 'is-skipped'
          : '';
      const dotColor =
        st.status === 'done'
          ? 'var(--ok)'
          : st.status === 'running'
          ? 'var(--accent)'
          : st.status === 'waiting_approval'
          ? 'var(--warn)'
          : st.status === 'failed'
          ? 'var(--err)'
          : 'var(--tx-3)';
      const sep = idx > 0 ? `<span class="p-sep">›</span>` : '';
      return `${sep}<span class="p-step ${cls}" title="${esc(st.summary || s.label)}"><span class="dot" style="background:${dotColor}"></span>${esc(s.label.slice(0, 2))}</span>`;
    })
    .join('');

  return `
    <div class="pipeline-bar">
      <div class="pipeline-steps">${items}</div>
      ${scope === 'session' ? '<button id="btn-reset-board" class="btn ghost" style="font-size:11px">重置</button>' : ''}
    </div>
  `;
}

function renderDetailSheetInner(allVisible: JobEvent[], ev: JobEvent): string {
  codeBlockStore.length = 0;
  const idx = allVisible.findIndex((x) => x.seq === ev.seq);
  const prev = idx > 0 ? allVisible[idx - 1] : null;
  const next = idx >= 0 && idx < allVisible.length - 1 ? allVisible[idx + 1] : null;

  const kindClass = ev.kind === 'action' && ev.extra?.ok === false ? 'error' : ev.kind;
  const fullText = ev.detail && ev.detail.trim() ? ev.detail.trim() : ev.title;

  let bodyHtml = '';
  if (ev.kind === 'thought' || ev.kind === 'message' || ev.kind === 'plan') {
    bodyHtml = `<div class="md-prose">${renderRichMarkdown(fullText)}</div>`;
  } else if (ev.kind === 'file') {
    const files = ev.extra?.files || [];
    bodyHtml = files.length
      ? files
          .map(
            (f) => `
          <div class="detail-file-row">
            <div style="min-width:0">
              <span class="badge file" style="margin-bottom:4px">${esc(f.action)}</span>
              <div class="detail-file-path">${esc(f.path)}</div>
            </div>
            <button class="btn primary" data-open-file="${esc(f.abs_path)}">${ICONS.extFile}<span>打开文件</span></button>
          </div>
        `,
          )
          .join('')
      : `<div class="md-prose">${renderRichMarkdown(fullText)}</div>`;
  } else if (ev.kind === 'action') {
    const ok = ev.extra?.ok !== false;
    const rc = ev.extra?.exit_code;
    const cmdLine = ev.extra?.command || ev.title;
    const outputOnly = fullText.startsWith('$ ')
      ? fullText.split(/\n\n/, 2)[1] || ''
      : fullText === cmdLine
      ? ''
      : fullText;
    bodyHtml = `
      <div style="display:flex;align-items:center;gap:8px">
        <span class="badge ${ok ? 'action' : 'error'}">${ok ? '执行成功' : `退出码 ${rc ?? '异常'}`}</span>
        <span class="muted">命令与终端输出</span>
      </div>
      ${renderCodeCard(cmdLine, 'bash', true)}
      ${
        outputOnly
          ? renderCodeCard(outputOnly, 'output', true)
          : `<div class="muted">命令执行完成，无额外输出。</div>`
      }
    `;
  } else {
    bodyHtml = renderCodeCard(fullText, 'output', true);
  }

  return `
    <div class="detail-hd">
      <div class="detail-hd-left">
        <span class="badge ${esc(kindClass)}">${esc(ev.tag || 'Codex')}</span>
        <span class="muted">${esc(ev.time_text || '')}</span>
      </div>
      <div class="detail-hd-right">
        <button id="btn-detail-copy" class="btn">${ICONS.copy}<span>复制</span></button>
        <button id="btn-detail-back" class="btn ghost" title="关闭 (Esc)">${ICONS.close}</button>
      </div>
    </div>
    <div class="detail-body">${bodyHtml}</div>
    <div class="detail-ft">
      <button id="btn-step-prev" class="btn ghost" ${prev ? '' : 'disabled'}>‹ 上一步</button>
      <span class="muted">第 ${idx + 1} / ${allVisible.length} 步 · 点击左侧空白退出</span>
      <button id="btn-step-next" class="btn ghost" ${next ? '' : 'disabled'}>下一步 ›</button>
    </div>
  `;
}

function openDetailDrawer(seq: number) {
  const ev = lastVisibleEvents.find((x) => x.seq === seq);
  if (!ev) return;
  selectedEventSeq = seq;
  const layer = document.getElementById('drawer-layer');
  const sheet = document.getElementById('detail-sheet');
  if (!layer || !sheet) return;

  sheet.innerHTML = renderDetailSheetInner(lastVisibleEvents, ev);
  bindDrawerEvents(lastVisibleEvents, ev);

  if (!layer.classList.contains('open')) {
    layer.setAttribute('aria-hidden', 'false');
    // Force layout frame before toggling .open so transform transitions smoothly at 60fps
    void layer.offsetWidth;
    layer.classList.add('open');
  }
}

function closeDetailDrawer() {
  selectedEventSeq = null;
  const layer = document.getElementById('drawer-layer');
  if (!layer) return;
  layer.classList.remove('open');
  layer.setAttribute('aria-hidden', 'true');
}

function bindDrawerEvents(visibleEvents: JobEvent[], ev: JobEvent) {
  const sheet = document.getElementById('detail-sheet');
  if (!sheet) return;

  sheet.querySelector('#btn-detail-back')?.addEventListener('click', () => closeDetailDrawer());

  const copyBtn = sheet.querySelector<HTMLButtonElement>('#btn-detail-copy');
  copyBtn?.addEventListener('click', () => {
    const text = ev.detail && ev.detail.trim() ? ev.detail : ev.title;
    void copyText(text, '已复制到剪贴板', copyBtn);
  });

  sheet.querySelectorAll<HTMLButtonElement>('[data-copy-code]').forEach((btn) => {
    btn.addEventListener('click', (e) => {
      e.stopPropagation();
      const idx = Number(btn.dataset.copyCode);
      if (codeBlockStore[idx] !== undefined) void copyText(codeBlockStore[idx], '已复制代码', btn);
    });
  });

  sheet.querySelectorAll<HTMLElement>('[data-open-file]').forEach((el) => {
    el.addEventListener('click', (e) => {
      e.stopPropagation();
      const absPath = el.dataset.openFile || '';
      if (absPath) void openFileInHost(absPath);
    });
  });

  const idx = visibleEvents.findIndex((x) => x.seq === ev.seq);
  sheet.querySelector('#btn-step-prev')?.addEventListener('click', () => {
    if (idx > 0) openDetailDrawer(visibleEvents[idx - 1].seq);
  });
  sheet.querySelector('#btn-step-next')?.addEventListener('click', () => {
    if (idx >= 0 && idx < visibleEvents.length - 1) openDetailDrawer(visibleEvents[idx + 1].seq);
  });
}

function renderArchiveStrip(view: FullState): string {
  const jobs = view.archive_jobs;
  if (!jobs?.length) return '';
  const label = { session: '本会话', project: '本项目', all: '全部' }[scope];
  const total = view.archive_total ?? jobs.length;
  const selected = viewingJobId || view.active_job?.meta.job_id || jobs[0].job_id;
  const labels: Record<string, string> = {
    running: '运行中', completed: '成功', cancelled: '已中止', timed_out: '超时', failed: '失败',
  };
  const options = jobs.map((run, index) => {
    const stage = view.stages_meta.find(s => s.id === run.stage)?.label || run.stage || 'Codex';
    const duration = run.status === 'running' ? '' : `${run.duration_sec}s · `;
    const title = `#${total - index} · ${stage} · ${duration}${labels[run.status] || run.status}`;
    return `<option value="${esc(run.job_id)}" ${selected === run.job_id ? 'selected' : ''}>${esc(title)}</option>`;
  });
  return `<div class="archive-strip">
    <span>${label}执行 · 共 ${total} 次</span>
    <select id="job-archive-picker" aria-label="切换执行记录">${options.join('')}</select>
  </div>`;
}

function renderMonitorTab(): { html: string; visibleEvents: JobEvent[]; selectedEv: JobEvent | null } {
  if (!state) return { html: '', visibleEvents: [], selectedEv: null };
  const job = state.active_job;
  const meta = job?.meta;

  if (!meta) {
    return {
      html: `
        ${renderPipelineBar()}
        ${renderArchiveStrip(state)}
        <div class="empty-state">
          <strong>${scope === 'session' ? '本会话暂未运行 Codex 任务' : scope === 'project' ? '本项目暂未运行 Codex 任务' : '等待 Codex 开始工作'}</strong>
          <span>当 AGY 调度 Codex 编码或审查时，这里会以时间轴实时呈现它的思考、改写与执行过程。</span>
        </div>
      `,
      visibleEvents: [],
      selectedEv: null,
    };
  }

  const normalized = normalizeEvents(job?.events || [], meta.cwd || state.board?.cwd || '');
  const counts = {
    all: normalized.length,
    thought: normalized.filter((e) => e.kind === 'thought').length,
    file: normalized.filter((e) => e.kind === 'file').length,
    action: normalized.filter((e) => e.kind === 'action').length,
    message: normalized.filter((e) => e.kind === 'message').length,
  };
  const visible = feedFilter === 'all' ? normalized : normalized.filter((e) => e.kind === feedFilter);
  const selectedEv = selectedEventSeq !== null ? visible.find((e) => e.seq === selectedEventSeq) || normalized.find((e) => e.seq === selectedEventSeq) || null : null;

  const isRunning = meta.status === 'running';
  const statusLeft = isRunning
    ? `<span class="live-ring"></span><span class="status-label shimmer-text">${esc(meta.current_activity_label || '正在处理中…')}</span>`
    : meta.status === 'completed'
    ? `<span class="dot" style="background:var(--ok)"></span><span class="status-label">已完成</span>`
    : meta.status === 'timed_out'
    ? `<span class="dot" style="background:var(--warn)"></span><span class="status-label">执行超时</span>`
    : meta.status === 'cancelled'
    ? `<span class="dot" style="background:var(--warn)"></span><span class="status-label">已中止</span>`
    : `<span class="dot" style="background:var(--err)"></span><span class="status-label">执行失败</span>`;

  const catBtn = (key: FeedFilter, label: string, cnt: number) => `
    <button class="cat-tab ${feedFilter === key ? 'active' : ''}" data-filter="${key}">
      ${key !== 'all' ? '<span class="dot cat-dot"></span>' : ''}
      <span>${esc(label)}</span>
      <span class="cat-cnt">${cnt}</span>
    </button>
  `;

  const isSameJob = lastRenderedJobId === meta.job_id;
  const prevHigh = isSameJob ? highestRenderedSeq : 0;
  const maxSeqNow = normalized.length ? normalized[normalized.length - 1].seq : 0;
  lastRenderedJobId = meta.job_id;
  highestRenderedSeq = maxSeqNow;

  const nodesHtml = visible.length
    ? visible
        .map((ev) => {
          const isErr = ev.kind === 'action' && ev.extra?.ok === false;
          const isNew = isSameJob && prevHigh > 0 && ev.seq > prevHigh;
          const fileChips =
            ev.kind === 'file' && ev.extra?.files?.length
              ? `<div class="file-chips">${ev.extra.files
                  .map(
                    (f) =>
                      `<button class="file-chip" data-open-file="${esc(f.abs_path)}" title="点击在编辑器中打开 ${esc(f.path)}"><span>${esc(f.action)} ${esc(f.path)}</span>${ICONS.extFile}</button>`,
                  )
                  .join('')}</div>`
              : `<div class="tl-text">${esc(ev.title)}</div>`;
          return `
            <div class="tl-node kind-${esc(ev.kind)} ${isErr ? 'is-err' : ''} ${isNew ? 'is-new' : ''}" data-open-seq="${ev.seq}">
              <div class="tl-icon">${eventIcon(ev)}</div>
              <div class="tl-content">
                <div class="tl-top">
                  <span class="tl-kind">${esc(ev.tag)}</span>
                  <span class="tl-time">${esc(ev.time_text || '')}</span>
                  <span class="tl-more">详情 ${ICONS.chevRight}</span>
                </div>
                ${fileChips}
              </div>
            </div>
          `;
        })
        .join('')
    : meta.summary_only
    ? `<div class="empty-state"><strong>详细日志已清理</strong><span>${esc(meta.summary || '暂无摘要')}</span></div>`
    : `<div class="empty-state"><span>${isRunning ? '正在等待下一条进展…' : '该分类下暂无记录'}</span></div>`;

  const html = `
    ${renderPipelineBar()}
    ${renderArchiveStrip(state)}
    <div class="status-strip">
      ${scope !== 'session' ? `<div class="muted">${esc(meta.cwd)} · ${esc(meta.conversation_id || '旧任务')}</div>` : ''}
      <div class="status-main">
        <div class="status-left">${statusLeft}</div>
        <div class="status-right">
          <span>${esc(meta.model)}</span>
          <span>·</span>
          <span>${esc(meta.elapsed_sec)}s</span>
          ${isRunning && meta.idle_sec >= 30 ? `<span>静默 ${Math.floor(meta.idle_sec)}s</span>` : ''}
          ${isRunning && !meta.timeout_warning ? `<button id="btn-cancel-job" class="btn danger" style="padding:2px 8px;font-size:11px">停止</button>` : ''}
          ${viewingJobId ? `<button id="btn-follow-latest" class="btn ghost" style="font-size:11px">${lastKnownRunningJobId ? '● 切回运行中' : '回最新'}</button>` : ''}
        </div>
      </div>
      ${isRunning && meta.current_detail ? `<div class="status-ticker">${esc(stripShellWrapper(meta.current_detail, meta.cwd || ''))}</div>` : ''}
    </div>
    ${isRunning && meta.timeout_warning ? `<div class="timeout-alert" role="alert">
      <strong>${esc(meta.timeout_warning.message)} · 任务仍在运行</strong>
      <button class="btn" id="btn-snooze">继续等待 (+10m)</button>
      <button class="btn danger" id="btn-cancel-job">停止任务</button>
    </div>` : ''}
    <div class="cat-bar">
      ${catBtn('all', '全部', counts.all)}
      ${catBtn('thought', '思考', counts.thought)}
      ${catBtn('file', '改写', counts.file)}
      ${catBtn('action', '执行', counts.action)}
      ${catBtn('message', '总结', counts.message)}
    </div>
    <div class="timeline-wrap">${nodesHtml}</div>
  `;

  return { html, visibleEvents: visible, selectedEv };
}

function renderConfigTab(): string {
  if (!state) return '';
  const { config, presets, stages_meta, models_info } = state;
  const currentPreset = presets.find((p) => p.id === config.mode);
  const selectedModelSlug = config.codex.model || models_info?.defaults?.model || '';
  const selectedModelMeta = models_info?.models?.find((m) => m.slug === selectedModelSlug);
  const availableEfforts = selectedModelMeta?.efforts || ['low', 'medium', 'high', 'xhigh'];
  const hasCtx = Boolean(app.getHostCapabilities()?.updateModelContext);

  const minutes = (id: string, label: string, seconds: number, presets: number[], max: number) => `
    <div class="field timeout-field">
      <label for="inp-${id}-min">${label}（分钟）</label>
      <input id="inp-${id}-min" type="number" min="0" max="${max}" value="${Math.round(seconds / 60)}"/>
      <div class="seg">${presets.map(n => `<button data-minutes="${id}" data-value="${n}" class="${seconds === n*60 ? 'on-agy' : ''}">${n ? n+'m' : '不限'}</button>`).join('')}</div>
    </div>`;
  const presetsHtml = presets
    .map(
      (p) => `
      <button class="preset-opt ${config.mode === p.id ? 'active' : ''}" data-preset="${esc(p.id)}">
        <strong>${esc(p.name)}</strong>
        <span>${esc(p.short)}</span>
      </button>
    `,
    )
    .join('');

  const routesHtml = stages_meta
    .map((s) => {
      const sc = config.stages[s.id] || { executor: 'agy', pause_after: false };
      return `
        <div class="kv-row">
          <div style="min-width:0">
            <div class="kv-name">${esc(s.label)}</div>
            <div class="kv-desc">${esc(s.desc)}</div>
          </div>
          <div class="seg" data-stage="${esc(s.id)}">
            <button data-ex="agy" class="${sc.executor === 'agy' ? 'on-agy' : ''}">AGY</button>
            <button data-ex="codex" class="${sc.executor === 'codex' ? 'on-codex' : ''}">Codex</button>
            <button data-ex="skip" class="${sc.executor === 'skip' ? 'on-skip' : ''}">跳过</button>
          </div>
          <label class="chk" title="本阶段完成后先暂停等你确认">
            <input type="checkbox" data-pause="${esc(s.id)}" ${sc.pause_after ? 'checked' : ''} ${sc.executor === 'skip' ? 'disabled' : ''} />
            <span>确认</span>
          </label>
        </div>
      `;
    })
    .join('');

  const modelOptions = [
    `<option value="" ${config.codex.model === '' ? 'selected' : ''}>默认 (${esc(models_info?.defaults?.model || '未配置')})</option>`,
    ...(models_info?.models || []).map(
      (m) => `<option value="${esc(m.slug)}" ${config.codex.model === m.slug ? 'selected' : ''}>${esc(m.display_name)}</option>`,
    ),
  ].join('');

  const effortOptions = [
    `<option value="" ${config.codex.reasoning_effort === '' ? 'selected' : ''}>默认 (${esc(models_info?.defaults?.reasoning_effort || 'medium')})</option>`,
    ...availableEfforts.map(
      (ef) => `<option value="${esc(ef)}" ${config.codex.reasoning_effort === ef ? 'selected' : ''}>${esc(ef)}</option>`,
    ),
  ].join('');

  return `
    <div class="flat-section">
      <div class="sec-hd">
        <div class="sec-title">协作模式</div>
        ${hasCtx ? `<button id="btn-attach-ctx" class="btn primary">附带策略</button>` : ''}
      </div>
      <div class="preset-grid">${presetsHtml}</div>
      <div class="muted">${esc(currentPreset?.description || '')}</div>
    </div>

    <div class="flat-section">
      <div class="sec-hd">
        <div class="sec-title">阶段路由</div>
        <span class="muted">即时保存</span>
      </div>
      <div class="kv-list">${routesHtml}</div>
    </div>

    <div class="flat-section">
      <div class="sec-hd"><div class="sec-title">超时与防误杀策略</div></div>
      ${minutes('idle', '无活动超时', config.codex.idle_timeout_sec ?? 600, [5,10,15,30,0], 120)}
      ${minutes('total', '单任务总上限', config.codex.timeout_sec ?? 1800, [30,60,120,0], 240)}
      <div class="field"><label for="sel-on-timeout">超时动作</label>
        <select id="sel-on-timeout">
          <option value="warn">仅告警提示（防误杀推荐）</option>
          <option value="terminate" ${config.codex.on_timeout === 'terminate' ? 'selected' : ''}>超时自动中止</option>
        </select>
      </div>
      <div class="muted">每行输出都会重置无活动计时，总时长持续累计。设为 0 表示不限。更改从下个任务生效。</div>
    </div>

    <div class="flat-section">
      <div class="sec-hd"><div class="sec-title">执行与交接参数</div></div>
      <div class="form-grid">
        <div class="field">
          <label>Codex 模型</label>
          <select id="sel-model">${modelOptions}</select>
        </div>
        <div class="field">
          <label>推理强度</label>
          <select id="sel-effort">${effortOptions}</select>
        </div>
        <div class="field">
          <label>沙箱模式</label>
          <select id="sel-sandbox">
            <option value="workspace-write" ${config.codex.sandbox === 'workspace-write' ? 'selected' : ''}>workspace-write</option>
            <option value="read-only" ${config.codex.sandbox === 'read-only' ? 'selected' : ''}>read-only</option>
            <option value="danger-full-access" ${config.codex.sandbox === 'danger-full-access' ? 'selected' : ''}>danger-full-access</option>
          </select>
        </div>
        <div class="field">
          <label>最大重试次数</label>
          <input id="inp-retries" type="number" min="0" max="5" value="${esc(config.codex.max_retries)}" />
        </div>
        <div class="field">
          <label>方案路径</label>
          <input id="inp-spec" type="text" value="${esc(config.handoff.spec_path)}" />
        </div>
        <div class="field">
          <label>报告路径</label>
          <input id="inp-report" type="text" value="${esc(config.handoff.report_path)}" />
        </div>
      </div>
      <div style="display:flex;flex-direction:column;gap:8px;padding-top:4px">
        <label class="chk"><input id="chk-worktree" type="checkbox" ${config.codex.use_worktree ? 'checked' : ''} /><span>启用 Git Worktree 隔离</span></label>
        <label class="chk"><input id="chk-fallback" type="checkbox" ${config.codex.fallback_to_agy ? 'checked' : ''} /><span>Codex 多次失败自动由 AGY 接管</span></label>
        <label class="chk"><input id="chk-banner" type="checkbox" ${config.ui.show_turn_banner ? 'checked' : ''} /><span>每轮在聊天区显示当前模式条</span></label>
      </div>
    </div>
  `;
}

function renderQuotaTab(): string {
  if (!state) return '';
  const { quota, runs } = state;
  const pb = quota?.primary_bucket;
  const ts = quota?.token_stats;

  const meter = (w?: QuotaWindow | null) => {
    if (!w) return '';
    const c = barColor(w.remaining_percent);
    return `
      <div class="meter-block">
        <div class="meter-hd">
          <span>${esc(w.label)}</span>
          <strong style="color:${c}">${esc(w.remaining_percent)}%</strong>
        </div>
        <div class="bar-track">
          <div class="bar-fill" style="width:${Math.max(2, Math.min(100, w.remaining_percent))}%;background:${c}"></div>
        </div>
        <div class="meter-ft">
          <span>已用 ${esc(w.used_percent)}%</span>
          <span>${w.countdown_text ? `${esc(w.countdown_text)}后重置` : '—'}</span>
        </div>
      </div>
    `;
  };

  const runsHtml = runs.length
    ? runs
        .slice(0, 14)
        .map((r) => {
          const totalTok = r.usage?.total_tokens || (r.usage?.input_tokens || 0) + (r.usage?.output_tokens || 0);
          return `
            <button class="run-item" data-open-job="${esc(r.job_id || '')}">
              <div class="run-top">
                <span class="dot" style="background:${r.ok ? 'var(--ok)' : 'var(--err)'}"></span>
                <strong style="color:var(--tx-1)">${esc(r.stage)}</strong>
                <span>${esc(r.model)}</span>
                <span>${esc(r.duration_sec)}s</span>
                ${totalTok ? `<span>${fmtTokens(totalTok)} tok</span>` : ''}
                <span style="margin-left:auto">${fmtTime(r.timestamp)}</span>
              </div>
              ${scope !== 'session' ? `<div class="run-sum">${esc(r.cwd)} · ${esc(r.conversation_id || '旧任务')}</div>` : ''}
              ${r.summary ? `<div class="run-sum">${esc(r.summary)}</div>` : ''}
            </button>
          `;
        })
        .join('')
    : `<div class="muted">暂无历史调度记录。</div>`;

  return `
    <div class="flat-section">
      <div class="sec-hd">
        <div class="sec-title">
          <span>GPT / Codex 额度</span>
          ${pb?.plan_type ? `<span class="badge message">${esc(String(pb.plan_type).toUpperCase())}</span>` : ''}
        </div>
        <button id="btn-refresh-quota" class="btn ghost" ${refreshingQuota ? 'disabled' : ''}>
          ${refreshingQuota ? '刷新中…' : '刷新'}
        </button>
      </div>
      ${
        quota?.ok && pb
          ? `<div class="meter-grid">${meter(pb.primary)}${meter(pb.secondary)}</div>`
          : `<div class="muted">${esc(quota?.error || '未能获取额度，请确认 Codex CLI 已登录。')}</div>`
      }
      <div class="metrics-row">
        <div class="metric"><span>近 24h</span><strong>${fmtTokens(ts?.tokens_24h)}</strong></div>
        <div class="metric"><span>近 7 天</span><strong>${fmtTokens(ts?.tokens_7d)}</strong></div>
        <div class="metric"><span>累计 (${esc(ts?.total_threads || 0)} 会话)</span><strong>${fmtTokens(ts?.total_tokens)}</strong></div>
      </div>
    </div>

    <div class="flat-section">
      <div class="sec-hd">
        <div class="sec-title">历史记录 · ${runs.length}</div>
        ${scopePills()}
      </div>
      <div>${runsHtml}</div>
    </div>
  `;
}

function render() {
  const mainLayer = document.getElementById('main-layer');
  if (!mainLayer || !state) return;

  const { config, presets, quota, active_job } = state;
  const preset = presets.find((p) => p.id === config.mode);
  const isRunning = active_job?.meta?.status === 'running';
  const p5 = quota?.primary_bucket?.primary?.remaining_percent;
  const p7 = quota?.primary_bucket?.secondary?.remaining_percent;
  const qColor = p5 !== undefined ? barColor(p5) : 'var(--tx-3)';

  let bodyHtml = '';
  if (activeTab === 'monitor') {
    const m = renderMonitorTab();
    bodyHtml = m.html;
    lastVisibleEvents = m.visibleEvents;
  } else if (activeTab === 'config') {
    bodyHtml = renderConfigTab();
  } else {
    bodyHtml = renderQuotaTab();
  }

  mainLayer.innerHTML = `
    <div class="topbar">
      <div class="topbar-row">
        <div class="brand">
          <div class="brand-icon">${ICONS.logo}</div>
          <span class="brand-name">Codex 协作台</span>
          <span class="mode-tag">${esc(preset?.name || config.mode)}</span>
        </div>
        <button id="btn-quota-jump" class="quota-chip" title="查看额度与历史">
          <span class="dot" style="background:${qColor}"></span>
          <span>${p5 !== undefined ? `5h ${p5}% · 7d ${p7 ?? '—'}%` : '未连接'}</span>
        </button>
      </div>
      ${scopeStrip()}
      <div class="nav-tabs">
        <button class="nav-tab ${activeTab === 'monitor' ? 'active' : ''}" data-tab="monitor">
          ${isRunning ? '<span class="live-ring"></span>' : ''}
          <span>实时监控</span>
        </button>
        <button class="nav-tab ${activeTab === 'config' ? 'active' : ''}" data-tab="config">
          <span>协作配置</span>
        </button>
        <button class="nav-tab ${activeTab === 'quota' ? 'active' : ''}" data-tab="quota">
          <span>额度与历史</span>
        </button>
      </div>
    </div>
    <div id="viewport" class="viewport">${bodyHtml}</div>
  `;

  bindMainEvents();
  schedulePoll();
}

function bindMainEvents() {
  document.querySelectorAll<HTMLButtonElement>('[data-scope]').forEach(btn => {
    btn.onclick = () => void switchScope(btn.dataset.scope as Scope);
  });
  document.getElementById('session-picker')?.addEventListener('change', e => {
    const item = state?.sessions?.[(e.target as HTMLSelectElement).value];
    if (item) void switchScope('session', item);
  });
  document.getElementById('btn-snooze')?.addEventListener('click', snoozeTimeout);
  document.querySelectorAll<HTMLButtonElement>('[data-minutes]').forEach(btn => {
    btn.onclick = () => void savePatch({codex: {
      [btn.dataset.minutes === 'idle' ? 'idle_timeout_sec' : 'timeout_sec']: Number(btn.dataset.value) * 60,
    }});
  });
  document.querySelectorAll<HTMLButtonElement>('[data-tab]').forEach((btn) => {
    btn.addEventListener('click', () => {
      closeDetailDrawer();
      activeTab = (btn.dataset.tab as ActiveTab) || 'monitor';
      render();
    });
  });

  document.getElementById('btn-quota-jump')?.addEventListener('click', () => {
    closeDetailDrawer();
    activeTab = 'quota';
    render();
  });

  document.getElementById('btn-reset-board')?.addEventListener('click', () => void resetBoard());
  document.getElementById('btn-cancel-job')?.addEventListener('click', () => void cancelActiveJob());
  document.getElementById('job-archive-picker')?.addEventListener('change', e => {
    const id = (e.target as HTMLSelectElement).value;
    void openHistoricalJob(id === state?.archive_jobs[0]?.job_id ? '' : id);
  });
  document.getElementById('btn-follow-latest')?.addEventListener('click', () => {
    void openHistoricalJob('');
  });

  document.querySelectorAll<HTMLButtonElement>('[data-filter]').forEach((btn) => {
    btn.addEventListener('click', () => {
      feedFilter = (btn.dataset.filter as FeedFilter) || 'all';
      render();
    });
  });

  document.querySelectorAll<HTMLElement>('#main-layer [data-open-file]').forEach((el) => {
    el.addEventListener('click', (e) => {
      e.stopPropagation();
      const absPath = el.dataset.openFile || '';
      if (absPath) void openFileInHost(absPath);
    });
  });

  document.querySelectorAll<HTMLElement>('[data-open-seq]').forEach((el) => {
    el.addEventListener('click', () => {
      openDetailDrawer(Number(el.dataset.openSeq));
    });
  });

  document.querySelectorAll<HTMLButtonElement>('[data-open-job]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const jid = btn.dataset.openJob;
      if (jid) void openHistoricalJob(jid);
      else showToast('该历史记录无详细事件流');
    });
  });

  document.getElementById('btn-refresh-quota')?.addEventListener('click', () => void refreshQuota());
  document.getElementById('btn-attach-ctx')?.addEventListener('click', () => {
    if (state) void syncModelContextIfSupported(state.config, false);
  });

  document.querySelectorAll<HTMLButtonElement>('[data-preset]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const pid = btn.dataset.preset!;
      void savePatch({ mode: pid }, pid !== 'custom');
    });
  });

  document.querySelectorAll<HTMLDivElement>('.seg[data-stage]').forEach((seg) => {
    const sid = seg.dataset.stage!;
    seg.querySelectorAll<HTMLButtonElement>('button[data-ex]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const ex = btn.dataset.ex as Executor;
        const pause = state?.config.stages[sid]?.pause_after ?? false;
        void savePatch({ stages: { [sid]: { executor: ex, pause_after: ex === 'skip' ? false : pause } } }, false);
      });
    });
  });

  document.querySelectorAll<HTMLInputElement>('input[data-pause]').forEach((inp) => {
    inp.addEventListener('change', () => {
      const sid = inp.dataset.pause!;
      const ex = state?.config.stages[sid]?.executor ?? 'agy';
      void savePatch({ stages: { [sid]: { executor: ex, pause_after: inp.checked } } }, false);
    });
  });

  const bindSel = (id: string, fn: (val: string) => Record<string, unknown>) => {
    const el = document.getElementById(id) as HTMLSelectElement | HTMLInputElement | null;
    el?.addEventListener('change', () => void savePatch(fn(el.value)));
  };
  bindSel('inp-idle-min', v => ({ codex: { idle_timeout_sec: Math.round(Number(v) * 60) } }));
  bindSel('inp-total-min', v => ({ codex: { timeout_sec: Math.round(Number(v) * 60) } }));
  bindSel('sel-on-timeout', v => ({ codex: { on_timeout: v } }));
  bindSel('sel-model', (v) => ({ codex: { model: v } }));
  bindSel('sel-effort', (v) => ({ codex: { reasoning_effort: v } }));
  bindSel('sel-sandbox', (v) => ({ codex: { sandbox: v } }));
  bindSel('inp-retries', (v) => ({ codex: { max_retries: Number(v || 0) } }));
  bindSel('inp-spec', (v) => ({ handoff: { spec_path: v.trim() || '.collab/spec.md' } }));
  bindSel('inp-report', (v) => ({ handoff: { report_path: v.trim() || '.collab/exec_report.md' } }));

  const bindChk = (id: string, fn: (checked: boolean) => Record<string, unknown>) => {
    const el = document.getElementById(id) as HTMLInputElement | null;
    el?.addEventListener('change', () => void savePatch(fn(el.checked)));
  };
  bindChk('chk-worktree', (c) => ({ codex: { use_worktree: c } }));
  bindChk('chk-fallback', (c) => ({ codex: { fallback_to_agy: c } }));
  bindChk('chk-banner', (c) => ({ ui: { show_turn_banner: c } }));
}

document.getElementById('drawer-backdrop')?.addEventListener('click', () => closeDetailDrawer());

window.addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && selectedEventSeq !== null) {
    e.preventDefault();
    closeDetailDrawer();
  }
});

app.ontoolinput = (input) => {
  const args = input.arguments;
  explicitToolConvId = typeof args?.conversation_id === 'string' ? args.conversation_id : '';
  if (!explicitToolConvId) return;
  ++generation;
  if (!state) {
    boundConversationId = explicitToolConvId;
    boundCwd = typeof args?.workspace_cwd === 'string' ? args.workspace_cwd : '';
  }
};

app.ontoolresult = (result) => {
  const sc = result.structuredContent as unknown as FullState;
  if (!sc?.config) return;
  if (explicitToolConvId && sc.conversation_id !== explicitToolConvId) return;
  if (state && !explicitToolConvId) return;
  const next = explicitToolConvId ? sc.scope || 'session' : defaultScope();
  explicitToolConvId = '';
  boundConversationId = sc.conversation_id || '';
  boundCwd = sc.workspace_cwd || '';
  if (next !== (sc.scope || 'session')) {
    void switchScope(next);
    return;
  }
  scope = next;
  applyFullState(sc);
};

app.onhostcontextchanged = (ctx) => {
  if (ctx.theme) applyDocumentTheme(ctx.theme);
  if (ctx.styles?.variables) applyHostStyleVariables(ctx.styles.variables);
};

async function boot() {
  try {
    await app.connect();
    const ctx = app.getHostContext();
    if (ctx?.theme) applyDocumentTheme(ctx.theme);
    if (ctx?.styles?.variables) applyHostStyleVariables(ctx.styles.variables);
    window.setTimeout(() => {
      if (!state) void switchScope(explicitToolConvId ? 'session' : defaultScope());
    }, 450);
  } catch (err) {
    const mainLayer = document.getElementById('main-layer');
    if (mainLayer) mainLayer.innerHTML = `<div class="empty-state"><strong>初始化失败</strong><span>${esc(String(err))}</span></div>`;
  }
}

void boot();
