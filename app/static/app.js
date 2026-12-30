const $ = id => document.getElementById(id);
async function api(path, options={}) {
  const res = await fetch(path, {headers:{'Content-Type':'application/json'}, ...options});
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || res.statusText);
  return data;
}
const esc = s => String(s ?? '').replace(/[&<>"']/g, c =>
  ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

async function refresh() {
  const s = await api('/api/state');
  const m = s.metrics;
  $('metrics').innerHTML = [
    [m.clean_leads,'clean leads'], [m.opted_out_leads,'opted out (protected)'],
    [m.messages_sent,'messages sent'], [m.qualified_messages_sent,'Qualified sent'],
    [m.pending_approvals,'pending approvals'],
    [m.pending_merge_reviews,'merge reviews pending'],
  ].map(([v,l]) => `<div class="metric"><b>${v}</b><span>${l}</span></div>`).join('');
  $('reconciliation').textContent = s.reconciliation
    ? JSON.stringify(s.reconciliation, null, 2)
    : 'Reconciliation appears after migration.';
  $('leads').innerHTML = s.leads.length ? `<table><tr><th>Lead</th><th>Phone</th>
    <th>Status</th><th>Consent</th><th>Budget ₹</th><th>Legacy rows merged</th>
    <th>Qualified msg</th></tr>${s.leads.map(l => `<tr>
      <td><b>${esc(l.full_name)}</b><br><small>${esc(l.id)}</small></td>
      <td>${esc(l.phone_e164)}</td><td>${esc(l.status)}</td>
      <td><span class="pill ${esc(l.consent_status)}">${esc(l.consent_status)}</span></td>
      <td>${l.budget_inr ? l.budget_inr.toLocaleString('en-IN') : '—'}</td>
      <td>${l.source_row_count}</td>
      <td>${l.qualified_message_sent_at ? 'already sent' : 'not sent'}</td></tr>`).join('')}
    </table>` : '<span class="empty">No clean leads yet — run the migration.</span>';
  $('leadSelect').innerHTML = s.leads.map(l =>
    `<option value="${esc(l.id)}">${esc(l.full_name)} (${esc(l.id)})</option>`).join('');
  $('projectSelect').innerHTML = s.projects.map(p =>
    `<option value="${esc(p.id)}">${esc(p.name)}</option>`).join('');
  $('reviews').innerHTML = s.merge_review.length ? s.merge_review.map(r => `
    <p><span class="pill ${esc(r.status)}">${esc(r.status)}</span> ${esc(r.reason)}</p>
    ${r.status === 'pending' ? `<button onclick="review(${r.id},'merged')">Same person — merge</button>
    <button class="secondary" onclick="review(${r.id},'kept_separate')">Different people — keep separate</button>` : ''}`
  ).join('') : '<span class="empty">Nothing to review yet.</span>';
  $('quarantine').innerHTML = s.quarantine.length ? `<table><tr><th>Record</th><th>Reason</th></tr>
    ${s.quarantine.map(q => `<tr><td>${esc(q.legacy_table)} #${q.legacy_id}</td>
    <td>${esc(q.reason)}</td></tr>`).join('')}</table>`
    : '<span class="empty">Empty until migration runs.</span>';
  $('approvals').innerHTML = s.approvals.length ? s.approvals.map(a => {
    const args = JSON.parse(a.arguments);
    return `<div style="border:1px solid var(--line);border-radius:10px;padding:12px;margin-bottom:10px">
      <b>#${a.id} ${esc(a.tool_name)}</b>
      <span class="pill ${esc(a.status)}">${esc(a.status)}</span>
      <small>needs role: ${esc(a.required_role)}</small>
      <pre>${esc(JSON.stringify(args, null, 2))}</pre>
      ${a.status === 'pending' ? `<button onclick="decide(${a.id},true)">Approve exact action</button>
      <button class="danger" onclick="decide(${a.id},false)">Reject</button>` : ''}
    </div>`; }).join('') : '<span class="empty">No approvals yet.</span>';
  $('outbox').innerHTML = s.outbox.length ? s.outbox.map(o =>
    `<p><b>${esc(o.template)}</b> → ${esc(o.phone_e164)}<br>${esc(o.body)}</p>`).join('')
    : '<span class="empty">Nothing sent yet. Approval comes first.</span>';
  $('visits').innerHTML = s.site_visits.length ? `<table><tr><th>Lead</th><th>Project</th>
    <th>When</th><th>Status</th></tr>${s.site_visits.map(v => `<tr>
    <td>${esc(v.full_name)}</td><td>${esc(v.project_id)}</td>
    <td>${esc(v.scheduled_at)}</td><td>${esc(v.status)}</td></tr>`).join('')}</table>`
    : '<span class="empty">No visits yet.</span>';
  $('auditTrail').textContent = s.audit_log.length
    ? s.audit_log.map(e => `#${e.id} ${e.event} ${e.detail}`).join('\n')
    : 'No events yet.';
}
async function runAudit() {
  $('phase12').textContent = JSON.stringify(await api('/api/audit',{method:'POST'}), null, 2);
  refresh();
}
async function runMigrate() {
  $('phase12').textContent = 'Migration + reconciliation:\n' +
    JSON.stringify(await api('/api/migrate',{method:'POST'}), null, 2);
  refresh();
}
async function resetAll() {
  await api('/api/reset',{method:'POST'});
  $('phase12').textContent = 'Demo reset. Legacy mess restored.';
  $('agentOut').textContent = 'Agent output appears here.';
  refresh();
}
async function review(id, decision) {
  await api(`/api/review/${id}/decision`, {method:'POST',
    body: JSON.stringify({decision, decided_by:'akshat'})});
  refresh();
}
function preset(leadId) { $('leadSelect').value = leadId; runAgent(); }
async function runAgent() {
  try {
    const out = await api('/api/agent/run', {method:'POST', body: JSON.stringify({
      lead_id: $('leadSelect').value, intent:'qualify_and_book',
      project_id: $('projectSelect').value, visit_at: $('visitAt').value,
      planner: $('plannerSelect').value })});
    $('agentOut').textContent = JSON.stringify(out, null, 2);
  } catch (e) { $('agentOut').textContent = 'Error: ' + e.message +
    '\n(Have you run the migration? The agent only sees trusted data.)'; }
  refresh();
}
async function decide(id, approve) {
  try {
    await api(`/api/approvals/${id}/${approve ? 'approve' : 'reject'}`,
      {method:'POST', body: JSON.stringify({
        actor_role: $('roleSelect').value, decided_by:'akshat'})});
  } catch (e) { alert(e.message); }
  refresh();
}
refresh();
