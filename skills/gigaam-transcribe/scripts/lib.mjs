// Pure logic of the transcriber: arguments, platform, memory parsing, name fixes.
// No model and no native library here, so the tests run without them.
import { extname, isAbsolute, join } from 'node:path';

export const SAMPLE_RATE = 16000;
export const NODE_MIN_MAJOR = 22; // what transcribe-cpp 0.6.0 declares
export const MIN_FREE_MB = 1200;
export const LONG_SECONDS = 240;
export const MAX_SECONDS = 30 * 60; // the sound is held in memory, so it has a ceiling
export const EXTENSIONS = ['.ogg', '.oga', '.mp3', '.m4a', '.wav', '.mp4'];
// The ffmpeg demuxers behind these extensions. Anything else is refused, whatever
// the file is called: a "concat" playlist could pull in other local files.
export const DEMUXERS = 'ogg,mp3,mov,wav,aac,matroska';
export const USAGE = `Использование: node transcribe.mjs <файл> [--out <файл> [--force]] [--track <N>]
                                      [--threads <N>] [--no-names]
              node transcribe.mjs --check

  <файл>       одна запись: ${EXTENSIONS.map((ext) => ext.slice(1)).join(', ')}
  --out        записать текст в файл вместо вывода на экран
  --force      заменить файл --out, если он уже есть
  --track      какую звуковую дорожку расшифровать (по умолчанию 1)
  --threads    сколько ядер занять (по умолчанию 2)
  --no-names   не заменять названия, написанные кириллицей
  --check      проверить установку и выйти`;

// How the model may spell a name -> how people write it. Only add what cannot be
// anything else: "кодекс" or "курсор" are words, and "клауд код" may be Cloud Code.
export const NAMES = [
  ['клод[ -]?код|клод коуд', 'Claude Code'],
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

// The one folder of the installation, the same as in install.sh.
export function installDir(userHome = process.env.HOME) {
  if (!userHome || !isAbsolute(userHome)) {
    throw new UserError('Переменная HOME пуста или не является абсолютным путём.');
  }
  // The same refusal as in install.sh: .. after a symlink would mean another folder there.
  if (userHome.split('/').includes('..')) {
    throw new UserError('В переменной HOME есть «..». Укажите полный путь без него.');
  }
  return join(userHome, '.local', 'share', 'gigaam-transcribe');
}

// The library ships native builds for these only, the Linux ones against glibc.
export function checkPlatform(
  platform = process.platform,
  arch = process.arch,
  glibc = platform === 'linux' ? process.report.getReport().header.glibcVersionRuntime : null,
) {
  const built = ['x64', 'arm64'].includes(arch) && (platform === 'darwin' || (platform === 'linux' && glibc));
  if (!built) {
    throw new UserError(`Эта система не поддерживается (${platform} ${arch}${platform === 'linux' && !glibc ? ', без glibc' : ''}). `
      + 'Нужен macOS (arm64 или x64) либо Linux с glibc (x64 или arm64).');
  }
}

export function parseArgs(argv) {
  const options = {
    input: null, out: null, force: false, track: 1, threads: 2, names: true, check: false, help: false,
  };
  const usage = (message) => new UserError(`${message}\n\n${USAGE}`, 2);
  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];
    if (arg === '--help' || arg === '-h') options.help = true;
    else if (arg === '--check') options.check = true;
    else if (arg === '--no-names') options.names = false;
    else if (arg === '--force') options.force = true;
    else if (arg === '--out' || arg === '--threads' || arg === '--track') {
      const value = argv[++i];
      if (value === undefined || value.startsWith('--')) throw usage(`После ${arg} нужно значение.`);
      if (arg === '--out') options.out = value;
      else if (/^[1-9]\d?$/.test(value)) options[arg.slice(2)] = Number(value);
      else throw usage(`${arg}: нужно число от 1 до 99, получено «${value}».`);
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
