#!/usr/bin/env node
// Speech to text on this machine with GigaAM: one recording in, text out.
// The recording is never sent anywhere. Install first: bash install.sh
import { execFileSync, spawn } from 'node:child_process';
import { existsSync, mkdtempSync, readFileSync, rmSync, statSync, writeFileSync } from 'node:fs';
import { homedir, freemem, tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

import {
  DEMUXERS, LONG_SECONDS, MAX_SECONDS, MIN_FREE_MB, SAMPLE_RATE, USAGE, UserError,
  checkNodeVersion, fixNames, parseArgs, parseMeminfo, parseVmStat,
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

// Only local files and only the declared containers may be opened: a crafted
// file must not make ffmpeg go to the network or read another recording.
const INPUT_LIMITS = ['-protocol_whitelist', 'file,pipe', '-format_whitelist', DEMUXERS];
const NO_FFMPEG = 'Не найден ffmpeg (нужны команды ffmpeg и ffprobe). Установите: brew install ffmpeg (Mac) или sudo apt install ffmpeg (Linux).';
const UNREADABLE = 'ffmpeg не смог прочитать запись: файл повреждён или это не аудио.';

function countTracks(file) {
  let listed;
  try {
    listed = execFileSync('ffprobe', [
      '-v', 'error', ...INPUT_LIMITS, '-select_streams', 'a',
      '-show_entries', 'stream=index', '-of', 'csv=p=0', file,
    ], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] });
  } catch (error) {
    if (error.code === 'ENOENT') throw new UserError(NO_FFMPEG);
    throw new UserError(`${UNREADABLE}\n${String(error.stderr ?? error.message).trim().slice(-500)}`);
  }
  return listed.split('\n').filter((line) => line.trim()).length;
}

// Whatever the container is, ffmpeg gives 16 kHz mono floats. `damage` is what
// it reported on the way: then a part of the sound may be missing.
function decode(file, track) {
  return new Promise((done, fail) => {
    const ffmpeg = spawn('ffmpeg', [
      '-nostdin', '-v', 'error', ...INPUT_LIMITS, '-i', file, '-map', `0:a:${track - 1}`,
      '-ac', '1', '-ar', String(SAMPLE_RATE), '-f', 'f32le', '-',
    ]);
    // One buffer for the longest recording allowed, so the sound is never copied.
    // The system gives it real memory only as it is filled.
    const store = Buffer.allocUnsafe(MAX_SECONDS * SAMPLE_RATE * 4);
    let size = 0;
    let errors = '';
    ffmpeg.stdout.on('data', (chunk) => {
      if (size + chunk.length > store.length) {
        ffmpeg.kill('SIGKILL');
        fail(new UserError(`Запись длиннее ${MAX_SECONDS / 60} минут: разрежьте её на части и расшифруйте по одной.`));
        return;
      }
      size += chunk.copy(store, size);
    });
    ffmpeg.stderr.on('data', (chunk) => { errors = (errors + chunk).slice(-500); });
    ffmpeg.on('error', (error) => fail(new UserError(error.code === 'ENOENT'
      ? NO_FFMPEG
      : `Не удалось запустить ffmpeg: ${error.message}`)));
    ffmpeg.on('close', (code) => {
      if (code !== 0) fail(new UserError(`${UNREADABLE}\n${errors.trim()}`));
      else done({ pcm: new Float32Array(store.buffer, store.byteOffset, Math.floor(size / 4)), damage: errors.trim() });
    });
  });
}

async function loadLibrary() {
  if (!existsSync(library) || !existsSync(model)) {
    throw new UserError(`Не установлено (искал в ${home}). Запустите: bash install.sh из папки scripts этого скилла.`);
  }
  // Read by the native library when it starts: a GPU driver is never touched.
  process.env.TRANSCRIBE_BACKENDS = 'cpu';
  return import(pathToFileURL(library).href);
}

// The library splits long recordings itself, so the sound goes in whole.
async function recognise(pcm, threads) {
  const { TranscribeModel } = await loadLibrary();
  const loaded = await TranscribeModel.load(model, { backend: 'cpu' });
  // model.transcribe() drops the thread count, so the session is opened by hand.
  const session = loaded.createSession({ nThreads: threads });
  try {
    const { text } = await session.run(pcm);
    return text.trim();
  } finally {
    session.dispose();
    loaded.dispose();
  }
}

// The whole path on one second of silence: ffprobe, ffmpeg, the weights, the CPU.
async function selfCheck(threads) {
  await loadLibrary();
  const folder = mkdtempSync(join(tmpdir(), 'gigaam-check-'));
  try {
    const file = join(folder, 'silence.wav');
    const wav = Buffer.alloc(44 + SAMPLE_RATE * 2);
    wav.write('RIFF');
    wav.writeUInt32LE(wav.length - 8, 4);
    wav.write('WAVEfmt ', 8);
    [[16, 4], [1, 2], [1, 2], [SAMPLE_RATE, 4], [SAMPLE_RATE * 2, 4], [2, 2], [16, 2]]
      .reduce((at, [value, bytes]) => { wav.writeUIntLE(value, at, bytes); return at + bytes; }, 16);
    wav.write('data', 36);
    wav.writeUInt32LE(SAMPLE_RATE * 2, 40);
    writeFileSync(file, wav);
    countTracks(file);
    await recognise((await decode(file, 1)).pcm, threads);
  } finally {
    rmSync(folder, { recursive: true, force: true });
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
    await selfCheck(options.threads);
    note('установка в порядке: ffmpeg работает, модель распознаёт на процессоре.');
    return;
  }
  const input = resolve(options.input);
  if (!existsSync(input) || !statSync(input).isFile()) throw new UserError(`Файл не найден: ${options.input}`);
  const out = options.out === null ? null : resolve(options.out);
  if (out !== null && existsSync(out)) {
    // Device and inode: the same file under another name or a hard link.
    const [target, source] = [out, input].map((path) => statSync(path, { bigint: true }));
    if (target.dev === source.dev && target.ino === source.ino) {
      throw new UserError('--out указывает на саму запись: она была бы затёрта.', 2);
    }
    if (target.isDirectory()) throw new UserError(`--out должен быть файлом, а это папка: ${out}`, 2);
    if (!options.force) throw new UserError(`Файл уже есть: ${out}. Чтобы заменить его, добавьте --force.`, 2);
  }
  // Checked now: failing after the recognition would lose the work.
  if (out !== null && !existsSync(dirname(out))) throw new UserError(`Нет папки для --out: ${dirname(out)}`, 2);
  await loadLibrary();
  checkMemory();
  const tracks = countTracks(input);
  if (tracks === 0) throw new UserError('В записи нет звука: распознавать нечего.');
  if (options.track > tracks) throw new UserError(`--track ${options.track}: звуковых дорожек в записи ${tracks}.`, 2);
  if (tracks > 1) {
    note(`звуковых дорожек: ${tracks}. Расшифровываю дорожку ${options.track}; другую можно выбрать параметром --track.`);
  }
  const { pcm, damage } = await decode(input, options.track);
  const seconds = pcm.length / SAMPLE_RATE;
  if (seconds < 0.1) throw new UserError('В записи нет звука: распознавать нечего.');
  if (seconds > LONG_SECONDS) {
    note(`запись длиннее ${LONG_SECONDS / 60} минут: на слабой машине (2 ядра) такую лучше отдать в облако. Продолжаю здесь.`);
  }
  const heard = await recognise(pcm, options.threads);
  if (damage) {
    note(`расшифрована не вся запись: ffmpeg сообщил об ошибках, часть звука могла потеряться.\n${damage}`);
    process.exitCode = 3;
  }
  if (!heard) throw new UserError('Модель не услышала слов (пустой текст). Проверьте запись или расшифруйте её другим сервисом.');
  const text = `${options.names ? fixNames(heard) : heard}\n`;
  if (out === null) {
    process.stdout.write(text);
    return;
  }
  try {
    writeFileSync(out, text, { flag: options.force ? 'w' : 'wx' });
  } catch (error) {
    process.stdout.write(text); // the recognition is not thrown away
    throw new UserError(`Не удалось записать ${out}: ${error.message}\nТекст выведен на экран.`);
  }
}

main().catch((error) => {
  note(error instanceof UserError ? error.message : `Сбой распознавания: ${error?.message ?? error}`);
  process.exitCode = error instanceof UserError ? error.exitCode : 1;
});
