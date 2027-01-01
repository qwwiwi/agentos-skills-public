// Pure logic of the transcriber: arguments, audio cutting, memory parsing, name fixes.
// No model and no native library here, so the tests run without them.
import { extname } from 'node:path';

export const SAMPLE_RATE = 16000;
export const NODE_MIN_MAJOR = 22; // what transcribe-cpp 0.6.0 declares
export const MIN_FREE_MB = 1200;
export const LONG_SECONDS = 240;
export const EXTENSIONS = ['.ogg', '.oga', '.mp3', '.m4a', '.wav', '.mp4'];
export const USAGE = `Использование: node transcribe.mjs <файл> [--out <файл>] [--threads <N>] [--no-names]
              node transcribe.mjs --check

  <файл>       одна запись: ${EXTENSIONS.map((ext) => ext.slice(1)).join(', ')}
  --out        записать текст в файл вместо вывода на экран
  --threads    сколько ядер занять (по умолчанию 2)
  --no-names   не заменять названия, написанные кириллицей
  --check      проверить установку и выйти`;

const PIECE = 24 * SAMPLE_RATE; // the model is made for short pieces
const SEARCH = 6 * SAMPLE_RATE; // where the cut is looked for: the end of a piece
const WINDOW = SAMPLE_RATE / 5; // 0.2 s of quiet is what counts as a pause
const STEP = WINDOW / 2;

// How the model may spell a name -> how people write it. Only add what cannot be
// an ordinary word: "кодекс" or "курсор" are words, so they are not here.
export const NAMES = [
  ['(?:клод|клоуд|клауд)[ -]?код|клод коуд', 'Claude Code'],
  ['гит[ -]?хаб', 'GitHub'],
  ['телеграм', 'Telegram'],
];

export class UserError extends Error {
  constructor(message, exitCode = 1) {
    super(message);
    this.exitCode = exitCode;
  }
}

export function checkNodeVersion(version) {
  if (Number(version.split('.')[0]) < NODE_MIN_MAJOR) {
    throw new UserError(`Нужен Node.js ${NODE_MIN_MAJOR} или новее, у вас ${version}. Обновите Node.js.`);
  }
}

export function parseArgs(argv) {
  const options = { input: null, out: null, threads: 2, names: true, check: false, help: false };
  const usage = (message) => new UserError(`${message}\n\n${USAGE}`, 2);
  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];
    if (arg === '--help' || arg === '-h') options.help = true;
    else if (arg === '--check') options.check = true;
    else if (arg === '--no-names') options.names = false;
    else if (arg === '--out' || arg === '--threads') {
      const value = argv[++i];
      if (value === undefined || value.startsWith('--')) throw usage(`После ${arg} нужно значение.`);
      if (arg === '--out') options.out = value;
      else if (/^[1-9]\d?$/.test(value)) options.threads = Number(value);
      else throw usage(`--threads: нужно число от 1 до 99, получено «${value}».`);
    } else if (arg.startsWith('-')) throw usage(`Неизвестный параметр ${arg}.`);
    else if (options.input !== null) throw usage('За один запуск – один файл.');
    else options.input = arg;
  }
  if (options.help || options.check) return options;
  if (options.input === null) throw usage('Не указан файл с записью.');
  if (!EXTENSIONS.includes(extname(options.input).toLowerCase())) {
    throw usage(`Неподдерживаемый формат: ${extname(options.input) || 'без расширения'}.`);
  }
  return options;
}

// Where the piece that starts at `from` ends: the middle of the quietest 0.2 s
// within the last 6 s of a 24 s piece, or the end of the recording.
export function cutPoint(pcm, from) {
  if (pcm.length - from <= PIECE) return pcm.length;
  let best = from + PIECE;
  let least = Infinity;
  for (let at = from + PIECE - SEARCH; at + WINDOW <= from + PIECE; at += STEP) {
    let energy = 0;
    for (let i = at; i < at + WINDOW; i++) energy += pcm[i] * pcm[i];
    if (energy < least) {
      least = energy;
      best = at + STEP;
    }
  }
  return best;
}

export function pieces(pcm) {
  const result = [];
  for (let from = 0; from < pcm.length;) {
    const to = cutPoint(pcm, from);
    result.push([from, to]);
    from = to;
  }
  return result;
}

export function fixNames(text) {
  return NAMES.reduce(
    (all, [heard, name]) =>
      all.replace(new RegExp(`(?<![\\p{L}\\p{N}])(?:${heard})(?![\\p{L}\\p{N}])`, 'giu'), name),
    text,
  );
}

// Linux: MemAvailable of /proc/meminfo, in megabytes, or null.
export function parseMeminfo(text) {
  const match = /^MemAvailable:\s+(\d+) kB$/m.exec(text);
  return match ? Math.floor(Number(match[1]) / 1024) : null;
}

// macOS: free + inactive + speculative pages of vm_stat, in megabytes, or null.
// os.freemem() counts only the free ones and would refuse on a healthy Mac.
export function parseVmStat(text) {
  const size = /page size of (\d+) bytes/.exec(text);
  if (!size) return null;
  let total = 0;
  for (const kind of ['free', 'inactive', 'speculative']) {
    const match = new RegExp(`^Pages ${kind}:\\s+(\\d+)\\.`, 'm').exec(text);
    if (!match) return null;
    total += Number(match[1]);
  }
  return Math.floor((total * Number(size[1])) / 1024 / 1024);
}
