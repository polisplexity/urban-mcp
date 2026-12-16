import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { comparable, select, verifyPreparation, verifyTable } from '../tools/check_inventory_client.mjs';

const evidence = new URL('../cases/helsinki-service-inventory/evidence/', import.meta.url);
const tables = ['library', 'health'].map(key =>
  readFileSync(new URL('districts-' + key + '-20261216.csv', evidence)));
const [libraries, health] = tables;
const artifact = bytes => ({
  name: 'district_inventory.csv', sha256: createHash('sha256').update(bytes).digest('hex'),
  content: bytes.toString('utf8'),
});

test('a hash and a prefix cannot stand in for the complete MCP payload', () => {
  for (const bytes of tables) {
    const full = artifact(bytes);
    const verified = verifyTable(full, bytes, bytes, bytes);
    assert.equal(verified.bytes, bytes.length);
    assert.equal(verified.sha256, full.sha256);
    const prefix = { ...full, content: full.content.slice(0, 800) };
    assert.throws(() => verifyTable(prefix, bytes, bytes, bytes), /Incomplete/);
  }
});

test('detect a service swap even when both tables have the same byte count', () => {
  assert.equal(libraries.length, health.length);
  const item = artifact(health);
  assert.throws(() => verifyTable(item, libraries, health, health), /native CSV/);
  assert.throws(() => verifyTable(item, health, libraries, health), /published CSV/);
  assert.throws(() => verifyTable(item, health, health, libraries), /mounted CSV/);
});

test('require one exact label in complete search results', () => {
  const exact = { id: 813, names: { en: 'public libraries' } };
  const other = { id: 42, names: { en: 'other public libraries' } };
  const catalog = { truncated: false, total_matches: 2, results: [other, exact] };
  const choose = data => select(data, 'public libraries');
  assert.equal(choose(catalog), 813);
  assert.throws(() => choose({ ...catalog, truncated: true }), /Incomplete/);
  assert.throws(() => choose({ ...catalog, total_matches: 3 }));
  for (const results of [[other, other], [exact, exact]]) {
    assert.throws(() => choose({ ...catalog, results }), /one exact/);
  }
});

test('reject stale preparation code or source readers, even when both outputs agree', () => {
  const hash = path => createHash('sha256').update(readFileSync(new URL(path, evidence))).digest('hex');
  const quality = {
    snapshot: JSON.parse(readFileSync(new URL('../snapshot.lock.json', evidence))).snapshot,
    preparation_code_sha256: hash('../../../urban_mcp_case/analysis.py'),
    preparation_inputs: {
      harvest_sha256: hash('harvest.json'), recipe_sha256: hash('../recipe.json'),
      sources_sha256: hash('../../../urban_mcp_case/sources.py'),
    },
  };
  verifyPreparation(quality);
  assert.throws(() => verifyPreparation({ ...quality, preparation_code_sha256: 'different' }));
  for (const key of Object.keys(quality.preparation_inputs)) {
    const changed = { ...quality.preparation_inputs, [key]: 'different' };
    assert.throws(() => verifyPreparation({ ...quality, preparation_inputs: changed }), /differs/);
  }
});

test('normalize only the run directory and the two generated GeoPackage digests', () => {
  const original = { output_directory: 'one', quality: { prepared_assets: [
    { file: 'units_metric.gpkg', sha256: 'first', bytes: 100 },
    { file: 'services.json', sha256: 'stable', bytes: 90 },
  ] } };
  const copy = structuredClone(original);
  copy.output_directory = 'two';
  copy.quality.prepared_assets[0].sha256 = 'second';
  assert.deepEqual(comparable(copy), comparable(original));
  assert.equal(copy.quality.prepared_assets[0].sha256, 'second');
  copy.quality.prepared_assets[1].sha256 = 'changed';
  assert.notDeepEqual(comparable(copy), comparable(original));
});
