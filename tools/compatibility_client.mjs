// Independent Node stdio peer. The runner generates a disposable JSON launcher entry.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { appendFileSync, readFileSync, writeFileSync } from 'node:fs';
import { createInterface } from 'node:readline';
import { once } from 'node:events';

const entry = JSON.parse(readFileSync(0, 'utf8')).mcpServers.urban_mcp;
const protocol = '2025-06-18';
const profile = process.argv[2];
assert(['starter', 'gdal'].includes(profile));

async function bounded(task, seconds) {
  let timer;
  try {
    return await Promise.race([task, new Promise((_, reject) => {
      timer = setTimeout(() => reject(new Error('Client deadline exceeded')), seconds * 1000);
    })]);
  } finally {
    clearTimeout(timer);
  }
}

async function connect(round, exercise) {
  const trace = `node-${profile}-${round}.jsonl`;
  writeFileSync(trace, '', { flag: 'wx' });
  const server = spawn(entry.command, entry.args, {
    env: { ...process.env, ...entry.env }, stdio: ['pipe', 'pipe', 'inherit'], windowsHide: true
  });
  const closed = once(server, 'close');
  const lines = createInterface({ input: server.stdout, crlfDelay: Infinity })[Symbol.asyncIterator]();
  let sequence = 0;

  function send(packet) {
    const line = JSON.stringify({ jsonrpc: '2.0', ...packet }) + '\n';
    appendFileSync(trace, line);
    server.stdin.write(line);
  }

  async function request(method, params = {}) {
    const id = `node-${++sequence}`;
    send({ id, method, params });
    const { value, done } = await bounded(lines.next(), method === 'initialize' ? 60 : 120);
    assert(!done, 'Unexpected server exit');
    appendFileSync(trace, value + '\n');
    const response = JSON.parse(value);
    assert.equal(response.jsonrpc, '2.0');
    assert.equal(response.id, id);
    if (method === 'resources/subscribe') {
      assert.equal(response.error.code, -32601);
      assert(!('result' in response));
      return;
    }
    assert(!response.error && response.result);
    return response.result;
  }

  try {
    const hello = await request('initialize', {
      protocolVersion: protocol, capabilities: {}, clientInfo: { name: 'urban-node-check', version: '1' }
    });
    assert.equal(hello.protocolVersion, protocol);
    assert.deepEqual(hello.capabilities, { tools: {}, resources: {}, prompts: {} });
    send({ method: 'notifications/initialized' });
    const result = await exercise(request);
    server.stdin.end();
    assert.deepEqual(await bounded(closed, 30), [0, null]);
    assert((await lines.next()).done, 'Unexpected trailing result');
    return result;
  } finally {
    if (server.exitCode === null) server.kill();
  }
}

async function discovery(request) {
  const names = {};
  for (const [method, key, field] of [
    ['tools/list', 'tools', 'name'], ['resources/list', 'resources', 'uri'],
    ['resources/templates/list', 'resourceTemplates', 'uriTemplate'], ['prompts/list', 'prompts', 'name']
  ]) {
    const items = new Set(), cursors = new Set();
    let cursor;
    do {
      const response = await request(method, cursor ? { cursor } : {});
      for (const item of response[key]) {
        assert(item[field] && !items.has(item[field]));
        items.add(item[field]);
      }
      cursor = response.nextCursor;
      assert(!cursors.has(cursor), 'Repeated discovery cursor');
      cursors.add(cursor);
    } while (cursor);
    names[key] = items;
  }
  await request('resources/subscribe', { uri: 'example://unsupported' });
  assert.deepEqual(await request('ping'), {});
  const seen = new Set();
  let offset = 0;
  do {
    const result = await request('tools/call', { name: 'urban_catalog', arguments: { query: '', offset } });
    assert(!result.isError);
    const page = result.structuredContent;
    assert.deepEqual(JSON.parse(result.content[0].text), page);
    assert.equal(page.tool_count, names.tools.size);
    for (const row of page.operations) {
      assert(!seen.has(row.name));
      seen.add(row.name);
    }
    assert(page.next_offset === null || (page.next_offset === seen.size && seen.size > offset));
    offset = page.next_offset;
  } while (offset !== null);
  assert.deepEqual(seen, names.tools);
  return names;
}

async function call(request, name, args = {}) {
  const result = await request('tools/call', { name, arguments: args });
  assert(!result.isError);
  assert.deepEqual(JSON.parse(result.content[0].text), result.structuredContent);
  return result.structuredContent;
}

if (profile === 'starter') {
  const id = await connect(1, async request => {
    const names = await discovery(request);
    assert.equal(names.prompts.size + names.resources.size + names.resourceTemplates.size, 0);
    const bad = await request('tools/call', { name: 'starter_load_summary', arguments: { profile: {} } });
    assert(bad.isError && bad._meta['org.polisplexity/error'].code === 'invalid_input');
    const load = await call(request, 'starter_load_summary', { profile: {
      start_utc: '2026-01-01T00:00:00Z', unit: 'W', interval_minutes: 60, series: { a: [1000, 2000], b: [2000, 0] }
    } });
    assert.equal(load.coincident_peak_kw, 3);
    assert.equal(load.energy_kwh, 5);
    const created = await call(request, 'create_project', { name: 'Río' });
    const project_id = created.project.project_id;
    assert.equal((await call(request, 'select_project', { project_id })).selected_project_id, project_id);
    return project_id;
  });
  await connect(2, async request => {
    const state = await call(request, 'list_projects');
    assert.equal(state.selected_project_id, null);
    assert.deepEqual(state.projects.map(x => x.project_id), [id]);
    assert.equal((await call(request, 'select_project', { project_id: id })).selected_project_id, id);
    const sample = await call(request, 'starter_load_summary');
    assert.equal(sample.energy_kwh, 6.5);
    assert.equal(sample.coincident_peak_kw, 8);
  });
} else {
  await connect(1, async request => {
    const names = await discovery(request);
    for (const [prefix, count] of [['', 1], ['vegetation_', 2]]) {
      const scheme = prefix ? 'vegetation-metadata' : 'metadata';
      const tool = prefix + 'vector_info', prompt = prefix + 'justify_crs_selection';
      assert(names.tools.has(tool) && names.prompts.has(prompt));
      assert(names.resourceTemplates.has(scheme + '://{file}/vector'));
      const vector = await call(request, tool, { uri: '/data/sample.geojson' });
      assert.equal(vector.feature_count, count);
      const uri = scheme + '://%2Fdata%2Fsample.geojson/vector';
      const resource = await request('resources/read', { uri });
      assert.equal(resource.contents[0].uri, uri);
      assert.deepEqual(JSON.parse(resource.contents[0].text), vector);
      const answer = await request('prompts/get', { name: prompt, arguments: { dst_crs: 'EPSG:32631' } });
      assert(answer.messages.some(m => m.content.text.includes('EPSG:32631')));
    }
  });
}
