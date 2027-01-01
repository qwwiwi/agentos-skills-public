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

// An "installation" whose library answers with what it was given.
const home = join(dir, 'home');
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
  env: { ...process.env, GIGAAM_HOME: home, GIGAAM_MIN_FREE_MB: '0', TRANSCRIBE_BACKENDS: '', ...env },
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
const install = (target) => spawnSync('bash', [installer], {
  encoding: 'utf8',
  env: { ...process.env, GIGAAM_HOME: target, PATH: `${bin}:${process.env.PATH}` },
});
const MARKER = '.gigaam-transcribe';

test('the installer does not write into somebody else’s folder', () => {
  const project = join(dir, 'project');
  mkdirSync(project);
  writeFileSync(join(project, 'package.json'), 'mine');
  const result = install(project);
  assert.equal(result.status, 1);
  assert.match(result.stderr, /не пуста/);
  assert.equal(readFileSync(join(project, 'package.json'), 'utf8'), 'mine');
  assert.deepEqual(readdirSync(project), ['package.json']);
});

test('the installer refuses a symlink as its folder', () => {
  const real = join(dir, 'real');
  mkdirSync(real);
  symlinkSync(real, join(dir, 'link'));
  for (const target of [join(dir, 'link'), `${join(dir, 'link')}/`]) {
    const result = install(target);
    assert.equal(result.status, 1);
    assert.match(result.stderr, /ссылка/);
  }
  assert.deepEqual(readdirSync(real), []);
});

test('the installer refuses symlinks in place of its files', () => {
  for (const name of ['SHA256SUMS', 'GigaAM-Dev-Q8_0.gguf.part', 'package.json']) {
    const target = join(dir, `links-${name}`);
    const victim = join(dir, `victim-${name}`);
    mkdirSync(target);
    writeFileSync(victim, 'mine');
    writeFileSync(join(target, MARKER), '');
    symlinkSync(victim, join(target, name));
    const result = install(target);
    assert.equal(result.status, 1, name);
    assert.match(result.stderr, /ссылка/, name);
    assert.equal(readFileSync(victim, 'utf8'), 'mine', name);
  }
});

test('a second installer stops at the lock and leaves it', () => {
  const target = join(dir, 'busy');
  mkdirSync(join(target, '.lock'), { recursive: true });
  const result = install(target);
  assert.equal(result.status, 1);
  assert.match(result.stderr, /уже идёт/);
  assert.ok(existsSync(join(target, '.lock')));
});

test('a failed installation releases the lock and can be repeated', () => {
  const target = join(dir, 'again');
  for (let attempt = 0; attempt < 2; attempt++) {
    const result = install(target);
    assert.equal(result.status, 97, result.stderr); // the stand-in for npm
    assert.deepEqual(readdirSync(target).filter((name) => name.startsWith('.')), [MARKER]);
  }
});

test('temporary folders left by a killed installation are removed', () => {
  const target = join(dir, 'killed');
  mkdirSync(join(target, '.tmp.abc123'), { recursive: true });
  writeFileSync(join(target, MARKER), '');
  install(target);
  assert.deepEqual(readdirSync(target).filter((name) => name.startsWith('.')), [MARKER]);
});

test('a search path for cd does not send a relative folder elsewhere', () => {
  const elsewhere = join(dir, 'other');
  const here = join(dir, 'here');
  const spy = join(dir, 'spy');
  for (const folder of [join(elsewhere, 'stt'), here, spy]) mkdirSync(folder, { recursive: true });
  writeFileSync(join(spy, 'npm'), '#!/bin/sh\npwd >&2\nexit 97\n');
  chmodSync(join(spy, 'npm'), 0o755);
  writeFileSync(join(spy, 'curl'), '#!/bin/sh\nexit 97\n');
  chmodSync(join(spy, 'curl'), 0o755);
  const result = spawnSync('bash', [installer], {
    cwd: here,
    encoding: 'utf8',
    env: { ...process.env, CDPATH: elsewhere, GIGAAM_HOME: 'stt', PATH: `${spy}:${process.env.PATH}` },
  });
  assert.match(result.stderr, /here\/stt$/m);
});
