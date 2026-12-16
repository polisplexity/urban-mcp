// Exercise the public district-table workflow over stdio from outside the image.
// No Python SDK, model, host profile or live source request is involved.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { createHash } from 'node:crypto';
import { appendFileSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { createInterface } from 'node:readline';
import { fileURLToPath } from 'node:url';

const script = fileURLToPath(import.meta.url);
const root = dirname(dirname(script));
const study = join(root, 'cases/helsinki-service-inventory');
const json = path => JSON.parse(readFileSync(path, 'utf8'));
const lock = json(join(study, 'snapshot.lock.json'));
const digest = data => createHash('sha256').update(data).digest('hex');
const protocol = '2025-06-18';
const csvName = 'district_inventory.csv';

export function seed(native, workspace) {
  const archive = readFileSync(join(native, 'snapshot.zip'));
  assert.equal(archive.length, lock.bytes, 'Wrong archive length');
  assert.equal(digest(archive), lock.sha256, 'Wrong snapshot checksum');
  mkdirSync(workspace);  // Never reuse a prior observation.
  writeFileSync(join(workspace, 'snapshot.zip'), archive, { flag: 'wx' });
}

export function verifyTable(artifact, nativeBytes, published, stored) {
  assert.equal(artifact.name, csvName);
  assert.equal(typeof artifact.content, 'string');
  const bytes = Buffer.from(artifact.content, 'utf8');
  assert.equal(digest(bytes), artifact.sha256, 'Incomplete or altered MCP table');
  assert(bytes.equals(stored), 'Inline and mounted CSV differ');
  assert(bytes.equals(nativeBytes), 'Inline and native CSV differ');
  assert(bytes.equals(published), 'Inline and published CSV differ');
  return { bytes: bytes.length, sha256: artifact.sha256 };
}

export function verifyPreparation(quality) {
  assert.equal(quality.snapshot, lock.snapshot);
  assert.equal(quality.preparation_code_sha256, digest(readFileSync(join(root, 'urban_mcp_case/analysis.py'))));
  assert.deepEqual(quality.preparation_inputs, {
    harvest_sha256: digest(readFileSync(join(study, 'evidence/harvest.json'))),
    recipe_sha256: digest(readFileSync(join(study, 'recipe.json'))),
    sources_sha256: digest(readFileSync(join(root, 'urban_mcp_case/sources.py'))),
  }, 'Source, recipe or input receipt differs from the checkout');
}

export function comparable(summary) {
  const copy = structuredClone(summary);
  delete copy.output_directory;
  // Separate preparations can embed distinct timestamps in the GeoPackages.
  for (const asset of copy.quality.prepared_assets) {
    if (['districts_metric.gpkg', 'units_metric.gpkg'].includes(asset.file)) delete asset.sha256;
  }
  return copy;
}

export function select(catalog, label) {
  assert.equal(catalog.truncated, false, 'Incomplete catalog');
  assert.equal(catalog.results.length, catalog.total_matches);
  const exact = catalog.results.filter(row => row.names.en === label);
  assert.equal(exact.length, 1, 'Expected one exact category');
  assert(Number.isSafeInteger(exact[0].id));
  return exact[0].id;
}

async function replay(native, workspace, send, lines) {
  let sequence = 0;
  async function request(method, params) {
    const id = ++sequence;
    send({ jsonrpc: '2.0', id, method, params });
    while (true) {
      const { done, value } = await lines.next();
      assert(!done, 'Server stopped during ' + method);
      const msg = JSON.parse(value);
      appendFileSync(join(workspace, 'responses.jsonl'), value + '\n');
      assert.equal(msg.jsonrpc, '2.0');
      if (msg.id === undefined && msg.method?.startsWith('notifications/')) continue;
      assert.equal(msg.id, id, 'Unexpected response ID');
      assert(msg.result && !msg.error, 'Protocol error during ' + method);
      return msg.result;
    }
  }

  const hello = await request('initialize', {
    protocolVersion: protocol, capabilities: {},
    clientInfo: { name: 'helsinki-table-check', version: '1.0' },
  });
  assert.equal(hello.protocolVersion, protocol);
  send({ jsonrpc: '2.0', method: 'notifications/initialized' });
  const listing = await request('tools/list', {});
  assert(!listing.nextCursor, 'Incomplete tool list');
  const used = new Set();
  async function call(name, args = {}, rejection) {
    assert(listing.tools.some(tool => tool.name === name), 'Missing tool ' + name);
    used.add(name);
    const result = await request('tools/call', { name, arguments: args });
    const text = result.content.find(item => item.type === 'text')?.text;
    if (rejection) {
      assert.equal(result.isError, true);
      assert.match(text, rejection);
      return;
    }
    assert(!result.isError, 'Tool failed: ' + name);
    const payload = JSON.parse(text);
    if (result.structuredContent !== undefined) assert.deepEqual(result.structuredContent, payload);
    return payload;
  }

  const initial = await call('municipal_status');
  assert.equal(initial.case, 'helsinki-service-inventory');
  assert.equal(initial.inputs, 'missing');
  assert.equal(initial.prepared, false);
  const restored = await call('harvest_municipal_sources', { mode: 'snapshot' });
  assert.equal(restored.snapshot, lock.snapshot);
  assert.equal(restored.complete, true);
  const quality = await call('prepare_municipal_data');
  verifyPreparation(quality);
  const ready = await call('municipal_status');
  assert.equal(ready.inputs, 'verified');
  assert.equal(ready.prepared, true);
  assert.equal(ready.snapshot, lock.snapshot);
  await call('inventory_by_district', { service_ids: [999999999], run_id: 'unknown' }, /unknown IDs/);
  await call('read_case_artifact', { run_id: 'unknown', name: csvName }, /Artifact missing/);

  const tables = {};
  for (const [key, term, label] of [['library', 'librar', 'public libraries'],
                                    ['health', 'health station', 'health stations']]) {
    const catalog = await call('service_catalog', { search: term, limit: 100 });
    const id = select(catalog, label);
    const run = 'node-' + key;
    const summary = await call('inventory_by_district', { service_ids: [id], run_id: run });
    const reference = join(native, 'results', 'native-' + key);
    const result = join(workspace, 'results', run);
    assert.equal(summary.snapshot, lock.snapshot);
    assert.equal(summary.output_directory, '/data/results/' + run);
    assert.deepEqual(summary.selected_service_ids, [id]);
    assert.deepEqual(summary.quality, quality);
    assert.deepEqual(summary, json(join(result, 'summary.json')));
    assert.deepEqual(comparable(summary), comparable(json(join(reference, 'summary.json'))));
    const artifact = await call('read_case_artifact', { run_id: run, name: csvName });
    const checked = verifyTable(artifact, readFileSync(join(reference, csvName)),
      readFileSync(join(study, 'evidence', 'districts-' + key + '-20261216.csv')),
      readFileSync(join(result, csvName)));
    tables[key] = { run, service: id, districts: summary.districts, points: summary.selected_point_units, ...checked };
  }
  return {
    platform: process.platform, architecture: process.arch, node: process.version,
    client_sha256: digest(readFileSync(script)), protocol, server: hello.serverInfo,
    snapshot: lock.snapshot, archive_sha256: lock.sha256, inputs: quality.preparation_inputs,
    preparation_code_sha256: quality.preparation_code_sha256,
    requests: sequence, tools: [...used], rejections: ['unknown ID', 'missing artifact'], tables,
  };
}

async function main() {
  assert.equal(process.argv.length, 4, 'Expected NATIVE_WORKSPACE NEW_CLIENT_WORKSPACE');
  const [native, workspace] = process.argv.slice(2).map(path => resolve(path));
  seed(native, workspace);
  const child = spawn('docker', ['compose', '--profile', 'municipal', 'run', '--rm',
    '--no-deps', '--pull', 'never', '-T', 'inventory', 'serve'], {
    cwd: root, env: { ...process.env, URBAN_MCP_WORKDIR: workspace }, stdio: ['pipe', 'pipe', 'inherit'],
  });
  const lines = createInterface({ input: child.stdout, crlfDelay: Infinity });
  let failure;
  child.on('error', error => { failure = error; });
  child.stdin.on('error', error => { failure = error; });
  const closed = new Promise(resolve => child.once('close', resolve));
  const timeout = setTimeout(() => {
    failure = new Error('Timed out waiting for the Helsinki client replay');
    lines.close();
    child.kill();
  }, 240_000);
  function send(message) {
    const line = JSON.stringify(message) + '\n';
    appendFileSync(join(workspace, 'requests.jsonl'), line);
    child.stdin.write(line);
  }
  let receipt;
  try {
    receipt = await replay(native, workspace, send, lines[Symbol.asyncIterator]());
  } finally {
    child.stdin.end();
    const code = await closed;
    clearTimeout(timeout);
    if (failure) throw failure;
    assert.equal(code, 0, 'Docker process failed');
  }
  const output = JSON.stringify(receipt, null, 2) + '\n';
  writeFileSync(join(workspace, 'client.json'), output, { flag: 'wx' });
  process.stdout.write(output);
}

if (process.argv[1] && resolve(process.argv[1]) === script) await main();
