#!/usr/bin/env node
// Speech to text on this machine with GigaAM: one recording in, text out.
// The recording is never sent anywhere. Install first: bash install.sh
import { execFileSync, spawn } from 'node:child_process';
import { existsSync, readFileSync, realpathSync, statSync, writeFileSync } from 'node:fs';
import { homedir, freemem } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

import {
  LONG_SECONDS, MIN_FREE_MB, SAMPLE_RATE, USAGE, UserError,
  checkNodeVersion, fixNames, parseArgs, parseMeminfo, parseVmStat, pieces,
} from './lib.mjs';

const MODEL_FILE = 'GigaAM-Dev-Q8_0.gguf';
const home = process.env.GIGAAM_HOME || join(homedir(), '.local', 'share', 'gigaam-transcribe');
const library = join(home, 'node_modules', 'transcribe-cpp', 'dist', 'index.js');
const model = join(home, MODEL_FILE);

const note = (message) => process.stderr.write(`[gigaam] ${message}\n`);

function availableMb() {
  try {
    if (process.platform === 'linux') {
      const found = parseMeminfo(readFileSync('/proc/meminfo', 'utf8'));
      if (found !== null) return found;
    }
    if (process.platform === 'darwin') {
      const found = parseVmStat(execFileSync('vm_stat', { encoding: 'utf8' }));
      if (found !== null) return found;
    }
  } catch {
    // fall through to the Node figure
  }
  return Math.floor(freemem() / 1024 / 1024);
}

function checkMemory() {
  const need = Number(process.env.GIGAAM_MIN_FREE_MB ?? MIN_FREE_MB);
  const free = availableMb();
  if (free < need) {
    throw new UserError(`Мало свободной памяти: ${free} МБ, нужно около ${need} МБ. Закройте лишние программы и повторите.`);
  }
}

// Whatever the container is, ffmpeg gives 16 kHz mono floats. Only local files
// may be opened: a crafted mp4 must not make ffmpeg go to the network.
function decode(file) {
  return new Promise((done, fail) => {
    const ffmpeg = spawn('ffmpeg', [
      '-nostdin', '-v', 'error', '-protocol_whitelist', 'file,pipe', '-i', file,
      '-vn', '-ac', '1', '-ar', String(SAMPLE_RATE), '-f', 'f32le', '-',
    ]);
    const sound = [];
    let errors = '';
    ffmpeg.stdout.on('data', (chunk) => sound.push(chunk));
    ffmpeg.stderr.on('data', (chunk) => { errors = (errors + chunk).slice(-500); });
    ffmpeg.on('error', (error) => fail(new UserError(error.code === 'ENOENT'
      ? 'Не найден ffmpeg. Установите: brew install ffmpeg (Mac) или sudo apt install ffmpeg (Linux).'
      : `Не удалось запустить ffmpeg: ${error.message}`)));
    ffmpeg.on('close', (code) => {
      if (code !== 0) {
        fail(new UserError(`ffmpeg не смог прочитать запись: файл повреждён или это не аудио.\n${errors.trim()}`));
        return;
      }
      // A damaged file can still end with code 0: the text may then be incomplete.
      if (errors.trim()) note(`ffmpeg сообщил об ошибках, часть записи могла потеряться:\n${errors.trim()}`);
      const bytes = Buffer.concat(sound);
      // A copy, because a Buffer may start at an offset a Float32Array cannot use.
      done(new Float32Array(new Uint8Array(bytes).buffer, 0, Math.floor(bytes.length / 4)));
    });
  });
}

async function loadLibrary() {
  if (!existsSync(library) || !existsSync(model)) {
    throw new UserError(`Не установлено (искал в ${home}). Запустите: bash install.sh из папки scripts этого скилла.`);
  }
  return import(pathToFileURL(library).href);
}

async function recognise(pcm, threads) {
  const { TranscribeModel } = await loadLibrary();
  const loaded = await TranscribeModel.load(model, { backend: 'cpu' });
  // model.transcribe() drops the thread count, so the session is opened by hand.
  const session = loaded.createSession({ nThreads: threads });
  try {
    const said = [];
    for (const [from, to] of pieces(pcm)) {
      const { text } = await session.run(pcm.slice(from, to));
      if (text.trim()) said.push(text.trim());
    }
    return said.join(' ');
  } finally {
    session.dispose();
    loaded.dispose();
  }
}

async function main() {
  checkNodeVersion(process.versions.node);
  const options = parseArgs(process.argv.slice(2));
  if (options.help) {
    process.stdout.write(`${USAGE}\n`);
    return;
  }
  if (options.check) {
    const { TranscribeModel } = await loadLibrary();
    (await TranscribeModel.load(model, { backend: 'cpu', metadataOnly: true })).dispose();
    note('установка в порядке: библиотека загружается, модель читается.');
    return;
  }
  const input = resolve(options.input);
  if (!existsSync(input) || !statSync(input).isFile()) throw new UserError(`Файл не найден: ${options.input}`);
  const out = options.out === null ? null : resolve(options.out);
  if (out !== null && existsSync(out) && realpathSync(out) === realpathSync(input)) {
    throw new UserError('--out указывает на саму запись: она была бы затёрта.', 2);
  }
  // Checked now: failing after the recognition would lose the work.
  if (out !== null && !existsSync(dirname(out))) throw new UserError(`Нет папки для --out: ${dirname(out)}`, 2);
  if (out !== null && existsSync(out) && statSync(out).isDirectory()) {
    throw new UserError(`--out должен быть файлом, а это папка: ${out}`, 2);
  }
  await loadLibrary();
  checkMemory();
  const pcm = await decode(input);
  const seconds = pcm.length / SAMPLE_RATE;
  if (seconds < 0.1) throw new UserError('В записи нет звука: распознавать нечего.');
  if (seconds > LONG_SECONDS) {
    note(`запись длиннее ${LONG_SECONDS / 60} минут: на слабой машине (2 ядра) такую лучше отдать в облако. Продолжаю здесь.`);
  }
  const heard = await recognise(pcm, options.threads);
  if (!heard) throw new UserError('Модель не услышала слов (пустой текст). Проверьте запись или расшифруйте её другим сервисом.');
  const text = `${options.names ? fixNames(heard) : heard}\n`;
  if (out === null) {
    process.stdout.write(text);
    return;
  }
  try {
    writeFileSync(out, text);
  } catch (error) {
    process.stdout.write(text); // the recognition is not thrown away
    throw new UserError(`Не удалось записать ${out}: ${error.message}\nТекст выведен на экран.`);
  }
}

main().catch((error) => {
  note(error instanceof UserError ? error.message : `Сбой распознавания: ${error?.message ?? error}`);
  process.exitCode = error instanceof UserError ? error.exitCode : 1;
});
