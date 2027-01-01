// The command and the installer end to end: real ffmpeg, a stand-in for the model
// library. No network and no model.
import assert from 'node:assert/strict';
import { execFileSync, spawnSync } from 'node:child_process';
import {
  chmodSync, existsSync, linkSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync,
  symlinkSync, writeFileSync,
} from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { after, test } from 'node:test';
import { fileURLToPath } from 'node:url';

import * as lib from '../scripts/lib.mjs';

const cli = fileURLToPath(new URL('../scripts/transcribe.mjs', import.meta.url));
const installer = fileURLToPath(new URL('../scripts/install.sh', import.meta.url));
const dir = mkdtempSync(join(tmpdir(), 'gigaam-review-'));
after(() => rmSync(dir, { recursive: true, force: true }));

// The one folder of an installation under a given HOME.
const folderIn = (userHome) => join(userHome, '.local', 'share', 'gigaam-transcribe');

// An "installation" whose library answers with what it was given.
const userHome = join(dir, 'home');
const home = folderIn(userHome);
const pkg = join(home, 'node_modules', 'transcribe-cpp');
mkdirSync(join(pkg, 'dist'), { recursive: true });
writeFileSync(join(pkg, 'package.json'), '{"type":"module"}');
writeFileSync(join(home, 'GigaAM-Dev-Q8_0.gguf'), 'x');
writeFileSync(join(pkg, 'dist', 'index.js'), `
const backends = process.env.TRANSCRIBE_BACKENDS;
export class TranscribeModel {
  static async load() {
    return {
      createSession: () => ({
        run: async (pcm) => {
          if (process.env.STUB_BROKEN) throw new Error('broken weights');
          return { text: process.env.STUB_TEXT ?? \`samples=\${pcm.length} backends=\${backends}\` };
        },
        dispose() {},
      }),
      dispose() {},
    };
  }
}
`);

const run = (args, env = {}) => spawnSync(process.execPath, [cli, ...args], {
  encoding: 'utf8',
  env: { ...process.env, HOME: userHome, GIGAAM_MIN_FREE_MB: '0', TRANSCRIBE_BACKENDS: '', ...env },
});
const ffmpeg = (...args) => execFileSync('ffmpeg', ['-nostdin', '-v', 'error', '-y', ...args]);
const tone = (name, seconds, ...codec) => {
  const file = join(dir, name);
  ffmpeg('-f', 'lavfi', '-i', `sine=frequency=300:duration=${seconds}`, ...codec, file);
  return file;
};

test('a concat playlist named .ogg does not open the neighbouring recording', () => {
  tone('neighbour.wav', 2);
  const playlist = join(dir, 'playlist.ogg');
  writeFileSync(playlist, "ffconcat version 1.0\nfile 'neighbour.wav'\n");
  const result = run([playlist]);
  assert.equal(result.status, 1, result.stdout);
  assert.equal(result.stdout, '');
});

test('every declared format is still read', () => {
  for (const ext of lib.EXTENSIONS) {
    const result = run([tone(`ok${ext}`, 1)]);
    assert.equal(result.status, 0, `${ext}: ${result.stderr}`);
  }
});

test('--out never touches the recording and replaces a file only with --force', () => {
  const record = tone('keep.wav', 1);
  const bytes = readFileSync(record);
  const hard = join(dir, 'hard.txt');
  linkSync(record, hard);
  for (const args of [[record, '--out', hard], [record, '--out', hard, '--force'], [record, '--out', record, '--force']]) {
    assert.equal(run(args).status, 2, args.join(' '));
  }
  assert.deepEqual(readFileSync(record), bytes);
  const out = join(dir, 'old.txt');
  writeFileSync(out, 'old');
  assert.equal(run([record, '--out', out]).status, 2);
  assert.equal(readFileSync(out, 'utf8'), 'old');
  assert.equal(run([record, '--out', out, '--force']).status, 0);
  assert.match(readFileSync(out, 'utf8'), /samples=16000/);
});

test('a damaged recording gives the text and exit code 3', () => {
  const file = tone('damaged.ogg', 4, '-c:a', 'flac', '-f', 'ogg');
  const bytes = readFileSync(file);
  bytes[Math.floor(bytes.length / 2)] ^= 255;
  writeFileSync(file, bytes);
  const result = run([file]);
  assert.equal(result.status, 3, result.stderr);
  assert.match(result.stdout, /samples=/);
  assert.match(result.stderr, /расшифрована не вся запись/);
});

test('a recording over 30 minutes is refused before recognition', () => {
  const file = tone('long.wav', 1801, '-ar', '8000');
  const result = run([file]);
  assert.equal(result.status, 1, result.stderr);
  assert.match(result.stderr, /длиннее 30 минут/);
  assert.equal(result.stdout, '');
});

test('a second audio track is reported and can be chosen', () => {
  const file = join(dir, 'two.mp4');
  ffmpeg('-f', 'lavfi', '-i', 'sine=duration=1', '-f', 'lavfi', '-i', 'sine=duration=2', '-map', '0', '-map', '1', file);
  const samples = (result) => Number(/samples=(\d+)/.exec(result.stdout)?.[1]) / lib.SAMPLE_RATE;
  const first = run([file]);
  assert.match(first.stderr, /звуковых дорожек: 2.*--track/);
  assert.equal(Math.round(samples(first)), 1);
  const second = run([file, '--track', '2']);
  assert.equal(Math.round(samples(second)), 2, second.stderr);
  assert.equal(run([file, '--track', '3']).status, 2);
});

test('ambiguous names are left as heard', () => {
  assert.equal(lib.fixNames('Поставил Гугл клауд код и клоуд код.'), 'Поставил Гугл клауд код и клоуд код.');
});

test('the library is limited to the CPU before it is loaded', () => {
  const result = run([tone('cpu.wav', 1)]);
  assert.match(result.stdout, /backends=cpu/);
});

test('only platforms with a native package and glibc are accepted', () => {
  for (const [platform, arch, glibc] of [['darwin', 'arm64'], ['darwin', 'x64'], ['linux', 'x64', '2.39'], ['linux', 'arm64', '2.36']]) {
    lib.checkPlatform(platform, arch, glibc);
  }
  for (const [platform, arch, glibc] of [['win32', 'x64'], ['linux', 'arm', '2.36'], ['linux', 'x64', null]]) {
    assert.throws(() => lib.checkPlatform(platform, arch, glibc), /не поддерживается/, `${platform} ${arch}`);
  }
});

test('--check runs ffmpeg and the model', () => {
  assert.equal(run(['--check']).status, 0);
  assert.equal(run(['--check'], { STUB_BROKEN: '1' }).status, 1);
  assert.equal(run(['--check'], { PATH: join(dir, 'nowhere') }).status, 1);
});

// The installer must refuse before npm or curl could write anything: both are
// replaced by commands that fail, so a test never reaches the network.
const bin = join(dir, 'bin');
mkdirSync(bin);
for (const name of ['npm', 'curl']) {
  writeFileSync(join(bin, name), '#!/bin/sh\nexit 97\n');
  chmodSync(join(bin, name), 0o755);
}
const MARKER = '.gigaam-transcribe';
const install = (fakeHome, { script = installer, cwd = dir, env = {} } = {}) => spawnSync('bash', [script], {
  cwd,
  encoding: 'utf8',
  env: { ...process.env, HOME: fakeHome, PATH: `${bin}:${process.env.PATH}`, ...env },
});
// A fresh HOME and the installation folder in it (not created yet).
const fresh = (name) => {
  const fakeHome = join(dir, name);
  mkdirSync(join(fakeHome, '.local', 'share'), { recursive: true });
  return [fakeHome, folderIn(fakeHome)];
};

test('the installer does not write into somebody else’s folder', () => {
  const [fakeHome, target] = fresh('foreign');
  mkdirSync(join(target, '.tmp.backup'), { recursive: true });
  writeFileSync(join(target, '.tmp.backup', 'notes'), 'mine');
  writeFileSync(join(target, 'package.json'), 'mine');
  const result = install(fakeHome);
  assert.equal(result.status, 1);
  assert.match(result.stderr, /не пуста/);
  assert.equal(readFileSync(join(target, 'package.json'), 'utf8'), 'mine');
  assert.equal(readFileSync(join(target, '.tmp.backup', 'notes'), 'utf8'), 'mine');
  assert.deepEqual(readdirSync(target).sort(), ['.tmp.backup', 'package.json']);
});

test('the installer refuses a symlink as its folder', () => {
  const [fakeHome, target] = fresh('linked');
  const real = join(dir, 'real');
  mkdirSync(real);
  symlinkSync(real, target);
  const result = install(fakeHome);
  assert.equal(result.status, 1);
  assert.match(result.stderr, /ссылка/);
  assert.deepEqual(readdirSync(real), []);
});

test('the installer refuses symlinks in place of its files', () => {
  for (const name of ['SHA256SUMS', 'GigaAM-Dev-Q8_0.gguf.part', 'package.json']) {
    const [fakeHome, target] = fresh(`links-${name}`);
    const victim = join(dir, `victim-${name}`);
    mkdirSync(target);
    writeFileSync(victim, 'mine');
    writeFileSync(join(target, MARKER), '');
    symlinkSync(victim, join(target, name));
    const result = install(fakeHome);
    assert.equal(result.status, 1, name);
    assert.match(result.stderr, /ссылка/, name);
    assert.equal(readFileSync(victim, 'utf8'), 'mine', name);
  }
});

test('a HOME that is empty, relative or has .. is refused before anything is written', () => {
  const cwd = join(dir, 'nohome');
  mkdirSync(cwd);
  const record = tone('nohome.wav', 1);
  for (const value of ['', 'relative', `${cwd}/../nohome`, `${cwd}/..`]) {
    const installed = install(value, { cwd });
    assert.equal(installed.status, 1, installed.stderr);
    assert.match(installed.stderr, /HOME/);
    for (const args of [[record], ['--check']]) {
      const result = run(args, { HOME: value });
      assert.equal(result.status, 1, result.stderr);
      assert.match(result.stderr, /HOME/);
    }
  }
  assert.deepEqual(readdirSync(cwd), []);
});

test('a second installer stops at the lock and leaves it', () => {
  const [fakeHome, target] = fresh('busy');
  mkdirSync(join(target, '.lock'), { recursive: true });
  const result = install(fakeHome);
  assert.equal(result.status, 1);
  assert.match(result.stderr, /уже идёт/);
  assert.ok(existsSync(join(target, '.lock')));
});

test('a failed installation releases the lock and can be repeated', () => {
  const [fakeHome, target] = fresh('again');
  for (let attempt = 0; attempt < 2; attempt++) {
    const result = install(fakeHome);
    assert.equal(result.status, 97, result.stderr); // the stand-in for npm
    assert.deepEqual(readdirSync(target).filter((name) => name.startsWith('.')), [MARKER]);
  }
});

test('the installer deletes no temporary folder but its own', () => {
  const [fakeHome, target] = fresh('leftovers');
  const kept = ['.tmp.abc123', '.tmp.backup'];
  for (const name of kept) {
    mkdirSync(join(target, name), { recursive: true });
    writeFileSync(join(target, name, 'notes'), 'mine');
  }
  writeFileSync(join(target, MARKER), '');
  const result = install(fakeHome);
  assert.equal(result.status, 97, result.stderr);
  for (const name of kept) {
    assert.equal(readFileSync(join(target, name, 'notes'), 'utf8'), 'mine', name);
    assert.ok(result.stdout.includes(join(target, name)), name);
  }
  assert.deepEqual(readdirSync(target).filter((name) => name.startsWith('.')).sort(), [MARKER, ...kept].sort());
});

test('a search path for cd does not send the installer to other scripts', () => {
  const [fakeHome, target] = fresh('cdpath');
  const other = join(dir, 'other');
  mkdirSync(join(other, 'scripts'), { recursive: true });
  const result = install(fakeHome, {
    script: 'scripts/install.sh',
    cwd: fileURLToPath(new URL('..', import.meta.url)),
    env: { CDPATH: other },
  });
  assert.equal(result.status, 97, result.stderr);
  assert.ok(existsSync(join(target, 'package-lock.json')));
});
