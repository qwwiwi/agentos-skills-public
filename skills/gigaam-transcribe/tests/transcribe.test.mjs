// Arguments, names and error paths. No network, no model, no native library.
import assert from 'node:assert/strict';
import { execFileSync, spawnSync } from 'node:child_process';
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

import {
  checkNodeVersion, fixNames, parseArgs, parseMeminfo, parseVmStat,
} from '../scripts/lib.mjs';

const cli = fileURLToPath(new URL('../scripts/transcribe.mjs', import.meta.url));

test('arguments', () => {
  const options = parseArgs(['a.OGA', '--out', 't.txt', '--threads', '4', '--no-names']);
  assert.deepEqual(
    [options.input, options.out, options.threads, options.names],
    ['a.OGA', 't.txt', 4, false],
  );
  assert.equal(parseArgs(['a.mp4']).threads, 2);
  assert.equal(parseArgs(['--check']).check, true);
  for (const bad of [[], ['a.txt'], ['a'], ['a.ogg', 'b.ogg'], ['a.ogg', '--out'], ['a.ogg', '--threads', '0'], ['a.ogg', '--x']]) {
    assert.throws(() => parseArgs(bad), (error) => error.exitCode === 2, bad.join(' '));
  }
});

test('only whole names are replaced', () => {
  assert.equal(fixNames('Клод код и гитхаб, телеграм.'), 'Claude Code и GitHub, Telegram.');
  assert.equal(fixNames('пять телеграмм, кодекс, телеграмма'), 'пять телеграмм, кодекс, телеграмма');
});

test('old Node is refused', () => {
  assert.throws(() => checkNodeVersion('20.11.1'), /Node\.js 22/);
  checkNodeVersion('22.0.0');
});

test('available memory is read from meminfo and vm_stat', () => {
  assert.equal(parseMeminfo('MemTotal: 4 kB\nMemAvailable:    2048000 kB\n'), 2000);
  const vm = 'Mach Virtual Memory Statistics: (page size of 16384 bytes)\n'
    + 'Pages free:      100.\nPages active:    999.\nPages inactive:  200.\nPages speculative:  20.\n';
  assert.equal(parseVmStat(vm), 5);
  assert.equal(parseVmStat('nothing'), null);
});

test('the command explains what is wrong before loading anything', () => {
  const dir = mkdtempSync(join(tmpdir(), 'gigaam-test-'));
  try {
    const run = (...args) => spawnSync(process.execPath, [cli, ...args], {
      encoding: 'utf8', env: { ...process.env, GIGAAM_HOME: join(dir, 'empty') },
    });
    const missing = run(join(dir, 'no.ogg'));
    assert.equal(missing.status, 1);
    assert.match(missing.stderr, /Файл не найден/);
    const record = join(dir, 'a.ogg');
    writeFileSync(record, 'x');
    const uninstalled = run(record);
    assert.equal(uninstalled.status, 1);
    assert.match(uninstalled.stderr, /install\.sh/);
    assert.match(run(record, '--out', record).stderr, /затёрта/);
    assert.match(run(record, '--out', join(dir, 'no', 'a.txt')).stderr, /Нет папки/);
    assert.match(run(record, '--out', dir).stderr, /это папка/);
    assert.equal(uninstalled.stdout, '');
    execFileSync(process.execPath, [cli, '--help']);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});
