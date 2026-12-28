import { readdirSync, readFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { expect, it } from 'vitest';

import texts from '../i18n/admin.en.js';
import { ACTIONS, ACTORS, ENTITIES } from './events.js';

const SERVICES = resolve(import.meta.dirname, '../../../backend/app/services');
const sources = Object.fromEntries(
  readdirSync(SERVICES)
    .filter((file) => file.endsWith('.py'))
    .map((file) => [file, readFileSync(join(SERVICES, file), 'utf8')]),
);
const all = Object.values(sources).join('\n');
const found = (pattern, source = all) => [...source.matchAll(pattern)].map(([, code]) => code);

// provisioning.py writes f"{entity_type}.created" for what it creates.
const created = found(/_audit_created\(session, tenant_id, "(\w+)"/g, sources['provisioning.py']);

it('knows every event the backend writes, and no other', () => {
  const written = new Set(found(/"([a-z_]+\.[a-z_]+)"/g));
  for (const entity of created) written.add(`${entity}.created`);
  expect([...ACTIONS].sort()).toEqual([...written].sort());
});

it('knows everything an event is about', () => {
  const written = new Set([
    ...found(/entity_type="(\w+)"/g),
    ...found(/entity=\("(\w+)"/g),
    ...found(/_ENTITY = "(\w+)"/g),
    ...found(/\("(visit_register)", None\)/g),
    ...created,
  ]);
  expect([...ENTITIES].sort()).toEqual([...written].sort());
});

it('has a text for all of them, for every actor and every detail', () => {
  const details = found(/^ {4}"(\w+)": "(?:id|code|setting_value|count|date)",$/gm, sources['audit.py']);
  expect(details.length).toBeGreaterThanOrEqual(29);
  for (const [prefix, codes] of [
    ['event', ACTIONS],
    ['entity', ENTITIES],
    ['actor', ACTORS],
    ['detail', details],
  ]) {
    for (const code of codes) expect(texts).toHaveProperty([`admin.${prefix}.${code}`]);
  }
});
