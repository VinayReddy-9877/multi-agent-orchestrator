const $ = id => document.getElementById(id);
let selected = null;
let controller = null;
let trace = [];

function text(el, value) {
  el.textContent = value ?? '';
}

function element(tag, value, className) {
  const el = document.createElement(tag);
  text(el, value);
  if (className) el.className = className;
  return el;
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      'X-API-Key': $('key').value,
      ...options.headers,
    },
  });
  if (!response.ok) throw Error(await response.text());
  return response;
}

async function getRun(id, signal) {
  return (await api('/runs/' + id, { signal })).json();
}

async function history() {
  const rows = await (await api('/runs')).json();
  $('history').replaceChildren();
  for (const run of rows) {
    const button = element('button', run.status + ' · ' + run.goal, 'history');
    button.onclick = () => select(run.id).catch(showError);
    $('history').append(button);
  }
}

function showError(error) {
  text($('error'), error.message);
}

function renderGraph(run) {
  $('graph').replaceChildren();
  if (!run.graph) return;

  const row = element('div', '', 'nodes');
  const stages = ['researcher', 'analyst', 'writer', 'critic'];
  for (const [i, agent] of stages.entries()) {
    if (i) row.append(element('span', '→'));
    const stage = element('div', '', 'stage');
    for (const task of run.graph.tasks.filter(t => t.agent === agent)) {
      const started = trace.some(e => e.kind === 'task_started' && e.task === task.id);
      const complete = Object.hasOwn(run.outputs, task.id);
      const node = element('div', task.id, 'node ' + (complete ? 'done' : started ? 'running' : ''));
      node.append(element('small', agent));
      stage.append(node);
    }
    row.append(stage);
  }
  $('graph').append(row);
}

function renderReport(report) {
  const target = $('report');
  target.replaceChildren();
  if (!report) {
    text(target, 'No verified report available.');
    return;
  }

  target.append(element('p', report.limitation));
  const table = element('table');
  const head = element('tr');
  for (const label of ['Company', 'FY', 'Metric', 'Value', 'Evidence']) {
    head.append(element('th', label));
  }
  table.append(head);

  for (const claim of report.claims) {
    const row = element('tr');
    const value = claim.value.toLocaleString(undefined, { maximumFractionDigits: 4 });
    for (const cell of [claim.company, claim.year, claim.metric, value + ' ' + claim.unit]) {
      row.append(element('td', cell));
    }
    const evidence = element('td');
    for (const fact of claim.evidence) {
      const link = element('a', fact.year + ' 10-K ');
      const url = new URL(fact.source);
      if (url.protocol === 'https:' && url.hostname === 'www.sec.gov') {
        link.href = url.href;
        link.target = '_blank';
        link.rel = 'noopener noreferrer';
      }
      evidence.append(link);
    }
    row.append(evidence);
    table.append(row);
  }
  target.append(table);
}

function render(run) {
  text($('status'), run.status.replaceAll('_', ' '));
  text($('runid'), run.id);
  text($('nodes'), Object.keys(run.outputs).length);
  text($('retry'), trace.filter(e => e.kind === 'retry').length);
  text($('tokens'), run.usage.tokens);
  text($('error'), run.error || '');
  $('approval').style.display = run.status === 'awaiting_approval' ? 'block' : 'none';
  $('resume').style.display = ['interrupted', 'queued', 'running'].includes(run.status)
    ? 'inline-block' : 'none';
  renderGraph(run);
  renderReport(run.report);

  const lines = trace.map(e => [
    e.kind, e.task, e.agent,
    e.elapsed_ms == null ? '' : e.elapsed_ms + ' ms',
    e.reason ? JSON.stringify(e.reason) : '', e.error,
  ].filter(Boolean).join(' | '));
  text($('events'), lines.join('\n'));
}

async function select(id) {
  if (controller) controller.abort();
  controller = new AbortController();
  const signal = controller.signal;
  selected = id;
  trace = [];

  try {
    render(await getRun(id, signal));
    const response = await api('/runs/' + id + '/events', { signal });
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    while (true) {
      const { value, done } = await reader.read();
      if (done || signal.aborted) break;
      buffer += decoder.decode(value, { stream: true });
      const chunks = buffer.split('\n\n');
      buffer = chunks.pop();
      for (const chunk of chunks) {
        const line = chunk.split('\n').find(s => s.startsWith('data: '));
        if (line) trace.push(JSON.parse(line.slice(6)));
      }
      if (selected === id && !signal.aborted) render(await getRun(id, signal));
    }
    if (selected === id && !signal.aborted) {
      render(await getRun(id, signal));
      await history();
    }
  } catch (error) {
    if (error.name !== 'AbortError') throw error;
  }
}

async function start() {
  $('start').disabled = true;
  try {
    const response = await api('/runs', {
      method: 'POST',
      body: JSON.stringify({
        goal: $('goal').value,
        planner: $('planner').value,
        fault: $('fault').value,
        approval_required: $('approvalFlag').checked,
      }),
    });
    const run = await response.json();
    await select(run.id);
  } catch (error) {
    showError(error);
  } finally {
    $('start').disabled = false;
  }
}

async function action(path) {
  try {
    await api('/runs/' + selected + '/' + path, { method: 'POST' });
    await select(selected);
  } catch (error) {
    showError(error);
  }
}

$('start').onclick = start;
$('approve').onclick = () => action('approval?approve=true');
$('reject').onclick = () => action('approval?approve=false');
$('resume').onclick = () => action('resume');
$('refresh').onclick = () => history().catch(showError);
history().catch(showError);
