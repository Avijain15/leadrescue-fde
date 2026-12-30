const $ = id => document.getElementById(id);
async function api(path, options = {}) {
  const res = await fetch(path, { headers: { 'Content-Type': 'application/json' }, ...options });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || res.statusText);
  return data;
}
const esc = s => String(s ?? '').replace(/[&<>"']/g, c =>
  ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const title = s => String(s ?? '').replaceAll('_', ' ').replace(/\b\w/g, c => c.toUpperCase());
const budget = v => !v ? '—' : v >= 1e7 ? `₹${(v / 1e7).toFixed(2)} Cr` : `₹${(v / 1e5).toFixed(0)} L`;

function statGrid(items) {
  return `<div class="stat-grid">${items.map(([v, l, cls = '']) =>
    `<div class="stat ${cls}"><b>${esc(v)}</b><span>${esc(l)}</span></div>`).join('')}</div>`;
}

function renderJourney(s) {
  const m = s.metrics;
  const done = {
    audit: s.audit_log.some(e => e.event === 'audit_run' || e.event === 'migration_run'),
    migrate: !!s.reconciliation,
    review: !!s.reconciliation && m.pending_merge_reviews === 0,
    agent: s.audit_log.some(e => e.event === 'run_started'),
    approve: s.approvals.some(a => a.status !== 'pending'),
    proof: m.messages_sent > 0,
  };
  const order = ['audit', 'migrate', 'review', 'agent', 'approve', 'proof'];
  const active = order.find(k => !done[k]);
  document.querySelectorAll('#journey li').forEach(li => {
    const k = li.dataset.step;
    li.classList.toggle('done', !!done[k]);
    li.classList.toggle('active', k === active);
    if (done[k]) li.querySelector('.dot').textContent = '✓';
  });
}

async function refresh() {
  const s = await api('/api/state');
  const m = s.metrics;
  renderJourney(s);

  const p = s.planner || {};
  $('plannerStatus').innerHTML = p.llm_configured
    ? `Planner: <b>${esc(p.provider)} · ${esc(p.model)}</b>`
    : 'Planner: <b>rules</b> (no LLM key set)';

  $('metrics').innerHTML = [
    [m.clean_leads, 'clean leads', 'hl'],
    [m.opted_out_leads, 'opted out · protected'],
    [m.messages_sent, 'messages sent'],
    [m.qualified_messages_sent, 'Qualified sent · exactly once'],
    [m.pending_approvals, 'pending approvals'],
    [m.pending_merge_reviews, 'merge reviews pending'],
  ].map(([v, l, cls = '']) => `<div class="kpi ${cls}"><b>${v}</b><span>${l}</span></div>`).join('');

  const r = s.reconciliation;
  $('reconciliation').className = 'result' + (r ? '' : ' empty-state');
  $('reconciliation').innerHTML = r ? `
    <div class="verdict">${r.fully_reconciled ? '✓ Fully reconciled' : 'Not reconciled'}
      <span class="badge">${r.leads_accounted_for}/${r.legacy_leads} leads accounted for</span></div>
    ${statGrid([
      [r.clean_leads, 'clean leads', 'good'],
      [r.merged_duplicate_rows, 'duplicate rows merged'],
      [r.quarantined_leads, 'leads quarantined', 'warn'],
      [r.clean_site_visits, 'clean site visits'],
      [r.duplicate_visits_removed, 'duplicate visits removed'],
      [r.quarantined_visits, 'visits quarantined', 'warn'],
    ])}
    <details><summary>Raw reconciliation JSON</summary><pre>${esc(JSON.stringify(r, null, 2))}</pre></details>`
    : 'Appears after migration.';

  $('leads').innerHTML = s.leads.length ? `<div class="table-wrap"><table>
    <tr><th>Lead</th><th>Phone</th><th>Status</th><th>Consent</th><th>Budget</th>
    <th>Legacy rows</th><th>Qualified message</th></tr>
    ${s.leads.map(l => `<tr>
      <td><b>${esc(l.full_name)}</b><br><small>${esc(l.id)}</small></td>
      <td>${esc(l.phone_e164)}</td><td>${esc(title(l.status))}</td>
      <td><span class="pill ${esc(l.consent_status)}">${esc(title(l.consent_status))}</span></td>
      <td>${budget(l.budget_inr)}</td><td>${l.source_row_count} merged</td>
      <td>${l.qualified_message_sent_at
        ? '<span class="pill approved">already sent</span>'
        : '<span class="pill">not sent</span>'}</td></tr>`).join('')}
    </table></div>` : '<p class="empty-state">No clean leads yet — run the migration.</p>';

  const keepLead = $('leadSelect').value, keepProject = $('projectSelect').value;
  $('leadSelect').innerHTML = s.leads.map(l =>
    `<option value="${esc(l.id)}">${esc(l.full_name)}</option>`).join('');
  $('projectSelect').innerHTML = s.projects.map(pr =>
    `<option value="${esc(pr.id)}">${esc(pr.name)}</option>`).join('');
  if (keepLead) $('leadSelect').value = keepLead;
  if (keepProject) $('projectSelect').value = keepProject;

  $('reviews').innerHTML = s.merge_review.length ? s.merge_review.map(rv => `
    <div class="list-item">
      <span class="pill ${esc(rv.status)}">${esc(title(rv.status))}</span>
      <div style="margin-top:8px">${esc(rv.reason)}</div>
      ${rv.status === 'pending' ? `<div class="actions" style="margin:12px 0 0">
        <button class="btn small primary" onclick="review(${rv.id},'merged')">Same person — merge</button>
        <button class="btn small" onclick="review(${rv.id},'kept_separate')">Different people — keep separate</button>
      </div>` : ''}
    </div>`).join('') : '<p class="empty-state">Nothing to review yet.</p>';

  $('quarantine').innerHTML = s.quarantine.length ? s.quarantine.map(q => `
    <div class="list-item"><b>${esc(title(q.legacy_table))} #${q.legacy_id}</b>
    <small>${esc(q.reason)}</small></div>`).join('')
    : '<p class="empty-state">Empty until migration runs.</p>';

  const pendingList = s.approvals.filter(a => a.status === 'pending');
  const decidedList = s.approvals.filter(a => a.status !== 'pending');
  $('approvalCount').textContent = pendingList.length
    ? `· ${pendingList.length} waiting for your decision` : '· nothing waiting';
  const renderApproval = a => {
    const args = JSON.parse(a.arguments);
    const preview = a.tool_name === 'send_whatsapp_message'
      ? `<div class="msg-preview">${esc(args.body)}</div>
         <div class="kv" style="margin-top:10px">Template <b>${esc(args.template)}</b> · Lead <b>${esc(args.lead_id)}</b></div>`
      : a.tool_name === 'schedule_site_visit'
        ? `<div class="kv">Book <b>${esc(title(args.project_id))}</b> at <b>${esc(args.scheduled_at)}</b> for <b>${esc(args.lead_id)}</b></div>`
        : `<div class="kv">Set status of <b>${esc(args.lead_id)}</b> to <b>${esc(title(args.new_status))}</b></div>`;
    return `<div class="approval ${esc(a.status)}">
      <div class="approval-head"><b>${esc(title(a.tool_name))}</b>
        <span class="pill ${esc(a.status)}">${esc(title(a.status))}</span>
        <small>run #${a.run_id} · slip #${a.id} · needs ${esc(title(a.required_role))}${a.decided_by ? ` · decided by ${esc(a.decided_by)}` : ''}</small></div>
      ${preview}
      <details><summary>Exact arguments (what approval signs)</summary>
        <pre>${esc(JSON.stringify(args, null, 2))}</pre></details>
      ${a.status === 'pending' ? `<div class="actions">
        <button class="btn small primary" onclick="decide(${a.id},true)">Approve — execute this</button>
        <button class="btn small danger" onclick="decide(${a.id},false)">Reject — do nothing</button></div>` : ''}
    </div>`;
  };
  $('approvals').innerHTML =
    (pendingList.length ? pendingList.map(renderApproval).join('')
      : '<p class="empty-state">Nothing waiting. Run the agent and its proposal slips will appear here.</p>')
    + (decidedList.length ? `<details><summary>History — ${decidedList.length} already decided (approved/rejected)</summary>
        <div style="margin-top:12px">${decidedList.map(renderApproval).join('')}</div></details>` : '');

  $('outbox').innerHTML = s.outbox.length ? s.outbox.map(o => `
    <div class="list-item"><span class="pill approved">${esc(o.template)}</span>
      <small>to ${esc(o.phone_e164)}</small>
      <div class="msg-preview" style="margin-top:8px">${esc(o.body)}</div></div>`).join('')
    : '<p class="empty-state">Nothing sent yet. Approval comes first.</p>';

  $('visits').innerHTML = s.site_visits.length ? s.site_visits.map(v => `
    <div class="list-item"><b>${esc(v.full_name)}</b> · ${esc(title(v.project_id))}
    <small>${esc(v.scheduled_at)} · ${esc(title(v.status))}</small></div>`).join('')
    : '<p class="empty-state">No visits yet.</p>';

  $('auditTrail').innerHTML = s.audit_log.length ? `<div class="timeline">${
    [...s.audit_log].reverse().map(e => `
      <div class="event"><span class="node"></span><div>
        <b>${esc(title(e.event))}</b><small>${esc(e.detail)}</small></div></div>`).join('')
    }</div>` : '<p class="empty-state">No events yet.</p>';
}

async function runAudit() {
  const a = await api('/api/audit', { method: 'POST' });
  $('phase12').className = 'result';
  $('phase12').innerHTML = `
    <div class="verdict">Legacy audit — the mess, measured
      <span class="badge">nothing changed yet</span></div>
    ${statGrid([
      [a.legacy_leads, 'legacy lead rows'],
      [a.duplicate_extra_rows, 'duplicate rows', 'warn'],
      [a.invalid_phones, 'invalid phones', 'bad'],
      [a.consent_unknown, 'consent unknown', 'warn'],
      [a.consent_opted_out_rows, 'opted-out rows', 'bad'],
      [a.already_sent_qualified_rows, 'Qualified already sent'],
      [a.uncertain_identity_pairs, 'uncertain identities', 'warn'],
      [a.orphan_visits + a.orphan_interactions, 'orphan records', 'bad'],
    ])}
    <details><summary>Raw audit JSON</summary><pre>${esc(JSON.stringify(a, null, 2))}</pre></details>`;
  refresh();
}

async function runMigrate() {
  const r = await api('/api/migrate', { method: 'POST' });
  $('phase12').className = 'result';
  $('phase12').innerHTML = `
    <div class="verdict">${r.fully_reconciled ? '✓ Migration reconciled' : 'Migration done'}
      <span class="badge">${r.leads_accounted_for}/${r.legacy_leads} leads accounted for</span></div>
    <div class="kv">${r.legacy_leads} legacy rows → <b>${r.clean_leads} clean leads</b>,
    ${r.merged_duplicate_rows} duplicates merged, ${r.quarantined_leads} quarantined,
    ${r.pending_merge_reviews} identity review waiting. Now run the agent.</div>`;
  refresh();
}

async function resetAll() {
  await api('/api/reset', { method: 'POST' });
  $('phase12').className = 'result empty-state';
  $('phase12').textContent = 'Demo reset. Legacy mess restored — start with the audit.';
  $('agentOut').className = 'result empty-state';
  $('agentOut').textContent = 'Agent output appears here.';
  refresh();
}

async function review(id, decision) {
  await api(`/api/review/${id}/decision`, {
    method: 'POST', body: JSON.stringify({ decision, decided_by: 'akshat' }),
  });
  refresh();
}

function preset(leadId) { $('leadSelect').value = leadId; runAgent(); }

async function runAgent() {
  $('agentOut').className = 'result';
  $('agentOut').textContent = 'Agent is investigating…';
  try {
    const out = await api('/api/agent/run', {
      method: 'POST',
      body: JSON.stringify({
        lead_id: $('leadSelect').value, intent: 'qualify_and_book',
        project_id: $('projectSelect').value, visit_at: $('visitAt').value,
        planner: $('plannerSelect').value,
      }),
    });
    const pl = out.planner || {};
    const brain = pl.planner === 'llm'
      ? `LLM · ${pl.provider} ${pl.model}`
      : pl.planner === 'rules-fallback' ? 'rules (LLM fallback)' : 'rules';
    $('agentOut').innerHTML = `
      <div class="verdict">${esc(title(out.status))}
        <span class="badge">brain: ${esc(brain)}</span></div>
      <div class="kv">${esc(out.summary)}</div>
      ${pl.reasoning ? `<div class="kv" style="margin-top:8px">Planner reasoning: ${esc(pl.reasoning)}</div>` : ''}
      ${pl.fallback_reason ? `<div class="blocked-item">Fallback: ${esc(pl.fallback_reason)}</div>` : ''}
      ${(out.blocked || []).map(b =>
        `<div class="blocked-item">⛔ ${esc(title(b.tool_name))} denied — ${esc(b.reason)}</div>`).join('')}
      ${(pl.rejected_proposals || []).map(rj =>
        `<div class="blocked-item">Rejected proposal (${esc(rj.tool_name)}): ${esc(rj.reason)}</div>`).join('')}
      <details><summary>Raw run JSON</summary><pre>${esc(JSON.stringify(out, null, 2))}</pre></details>`;
  } catch (e) {
    $('agentOut').innerHTML = `<div class="blocked-item">Error: ${esc(e.message)}</div>
      <div class="kv">Have you run the migration? The agent only sees trusted data.</div>`;
  }
  refresh();
}

async function decide(id, approve) {
  try {
    await api(`/api/approvals/${id}/${approve ? 'approve' : 'reject'}`, {
      method: 'POST',
      body: JSON.stringify({ actor_role: $('roleSelect').value, decided_by: 'akshat' }),
    });
  } catch (e) { alert(e.message); }
  refresh();
}

refresh();
