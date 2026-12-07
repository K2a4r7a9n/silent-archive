import {
  App,
  applyDocumentTheme,
  applyHostStyleVariables,
} from '@modelcontextprotocol/ext-apps';

type CardItem = {
  package_file: string;
  title: string;
  status: string;
  scheduled_time?: string;
  video_id?: string | null;
  outro_mode?: string;
  cut_seconds?: number;
  thumb_kb?: number;
  thumb_b64?: string | null;
};

type DashboardState = {
  channel: string;
  channel_name: string;
  daemon?: {
    pid?: number | null;
    stale_count?: number;
    unprocessed_count?: number;
  };
  quota?: Record<string, { remaining?: number }>;
  gemini?: { estimated_usd?: number; daily_budget_usd?: number; images?: number; daily_image_cap?: number };
  git_unpushed?: number;
  counts?: { total?: number; ready?: number; uploaded?: number; broll_queued?: number };
  cards?: CardItem[];
  audit_note?: string;
};

const app = new App({ name: 'Silent Archive Studio', version: '1.0.0' }, {});
const root = document.getElementById('root')!;
let state: DashboardState = { channel: 'main', channel_name: 'The Silent Game Archive' };
let busyMsg = '';

function esc(s: string): string {
  return String(s || '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function render(): void {
  const caps = app.getHostCapabilities() as Record<string, unknown> | undefined;
  const canMessage = Boolean(caps && caps.message);
  const d = state.daemon || {};
  const g = state.gemini || {};
  const c = state.counts || {};
  const quotaParts = Object.entries(state.quota || {}).map(
    ([k, v]) => `${k.replace('token_', '').replace('.json', '')}:${v?.remaining ?? '?'}`
  );

  const cardsHtml = (state.cards || [])
    .map((card, idx) => {
      const imgHtml = card.thumb_b64
        ? `<img class="thumb" src="data:image/jpeg;base64,${card.thumb_b64}" alt="${esc(card.title)}" />`
        : `<div class="thumb"></div>`;
      const cutBadge =
        card.cut_seconds && card.cut_seconds > 0
          ? `<span class="badge warn">cut ${Math.round(card.cut_seconds)}s</span>`
          : '';
      const brollBadge =
        card.outro_mode === 'broll_append'
          ? `<span class="badge warn">broll_append</span>`
          : '';
      const sched = card.scheduled_time ? card.scheduled_time.slice(0, 16).replace('T', ' ') : 'unscheduled';
      const flagBtn = canMessage
        ? `<button data-flag="${idx}">Flag for Agent</button>`
        : '';
      return `
        <div class="card">
          ${imgHtml}
          <div class="card-body">
            <div class="card-title" title="${esc(card.title)}">${esc(card.title)}</div>
            <div class="badges">
              <span class="badge">${esc(card.status)}</span>
              <span class="badge">${esc(sched)}</span>
              ${card.thumb_kb ? `<span class="badge">${card.thumb_kb}KB</span>` : ''}
              ${cutBadge}
              ${brollBadge}
            </div>
            ${flagBtn ? `<div class="card-actions">${flagBtn}</div>` : ''}
          </div>
        </div>
      `;
    })
    .join('');

  root.innerHTML = `
    <div class="hdr">
      <div>
        <div class="title">Silent Archive Studio — ${esc(state.channel_name || state.channel)}</div>
        <div class="sub">${c.ready ?? 0} queued · ${c.uploaded ?? 0} uploaded · ${(state.cards || []).length} shown</div>
      </div>
      <div class="sub">${esc(busyMsg)}</div>
    </div>

    <div class="kpis">
      <div class="kpi">
        <div class="k">Daemon</div>
        <div class="v ${d.pid ? (d.stale_count ? 'warn' : 'ok') : 'bad'}">
          ${d.pid ? `PID ${d.pid}${d.stale_count ? ' (STALE)' : ' · Fresh'}` : 'STOPPED'}
        </div>
      </div>
      <div class="kpi">
        <div class="k">YouTube Quota</div>
        <div class="v">${esc(quotaParts.join(' · ') || '—')}</div>
      </div>
      <div class="kpi">
        <div class="k">Gemini Today</div>
        <div class="v">$${(g.estimated_usd ?? 0).toFixed(2)} / $${(g.daily_budget_usd ?? 1).toFixed(2)} (${g.images ?? 0}/${g.daily_image_cap ?? 5} img)</div>
      </div>
      <div class="kpi">
        <div class="k">Repo & Queue</div>
        <div class="v ${c.broll_queued ? 'warn' : ''}">${state.git_unpushed ?? 0} unpushed · ${c.broll_queued ?? 0} broll queued</div>
      </div>
    </div>

    <div class="tabs">
      <button data-ch="main" class="${state.channel === 'main' ? 'active' : ''}">Main Channel</button>
      <button data-ch="ambience" class="${state.channel === 'ambience' ? 'active' : ''}">Ambience Channel</button>
      <button data-ch="mobile" class="${state.channel === 'mobile' ? 'active' : ''}">Mobile Channel</button>
      <div class="spacer"></div>
      <button id="btn-audit">Run Quick Audit</button>
      <button id="btn-refresh">Refresh</button>
    </div>

    ${state.audit_note ? `<div class="banner">${esc(state.audit_note)}</div>` : ''}
    <div class="grid">${cardsHtml || '<div class="sub">No queued/recent packages in this channel.</div>'}</div>
  `;

  root.querySelectorAll<HTMLButtonElement>('button[data-ch]').forEach((btn) => {
    btn.onclick = () => loadChannel(btn.dataset.ch || 'main');
  });

  const auditBtn = document.getElementById('btn-audit');
  if (auditBtn) {
    auditBtn.onclick = async () => {
      busyMsg = 'Running quick audit...';
      render();
      try {
        const res = await app.callServerTool({ name: 'app_run_quick_audit', arguments: {} });
        const sc = (res?.structuredContent || {}) as { summary?: string };
        state.audit_note = sc.summary || res?.content?.[0]?.text || 'Audit complete.';
      } catch (err) {
        state.audit_note = `Audit error: ${String(err)}`;
      } finally {
        busyMsg = '';
        render();
      }
    };
  }

  const refBtn = document.getElementById('btn-refresh');
  if (refBtn) {
    refBtn.onclick = () => loadChannel(state.channel);
  }

  root.querySelectorAll<HTMLButtonElement>('button[data-flag]').forEach((btn) => {
    btn.onclick = async () => {
      const idx = Number(btn.dataset.flag);
      const card = (state.cards || [])[idx];
      if (!card) return;
      await app.sendMessage({
        role: 'user',
        content: [
          {
            type: 'text',
            text: `Inspect package \`upload_queue/${card.package_file}\` (${card.title}) — check its live/local thumbnail and episode tail cuts via inspect_episode_tail_and_cuts.`,
          },
        ],
      });
    };
  });
}

async function loadChannel(channel: string): Promise<void> {
  busyMsg = `Loading ${channel}...`;
  render();
  try {
    const res = await app.callServerTool({
      name: 'app_get_dashboard_state',
      arguments: { channel },
    });
    if (res?.structuredContent) {
      state = { ...(res.structuredContent as DashboardState), audit_note: state.audit_note };
    }
  } catch (err) {
    state.audit_note = `Load error: ${String(err)}`;
  } finally {
    busyMsg = '';
    render();
  }
}

app.ontoolinput = (inp) => {
  const args = (inp?.arguments || {}) as { channel?: string };
  if (args.channel) state.channel = args.channel;
  busyMsg = 'Loading dashboard...';
  render();
};

app.ontoolresult = (result) => {
  busyMsg = '';
  if (result?.structuredContent) {
    state = result.structuredContent as DashboardState;
  }
  render();
};

app.onhostcontextchanged = (ctx) => {
  if (ctx?.theme) applyDocumentTheme(ctx.theme);
  if (ctx?.styles?.variables) applyHostStyleVariables(ctx.styles.variables);
};

async function init(): Promise<void> {
  render();
  await app.connect();
  const ctx = app.getHostContext();
  if (ctx?.theme) applyDocumentTheme(ctx.theme);
  if (ctx?.styles?.variables) applyHostStyleVariables(ctx.styles.variables);
  if (!state.cards) {
    await loadChannel(state.channel || 'main');
  }
}

init();
