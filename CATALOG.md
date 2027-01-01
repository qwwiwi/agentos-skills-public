# Каталог скиллов

Production-tested скиллы для Claude Code. Здесь — sanitize-версия наших внутренних скиллов: вычищены приватные токены, IP-адреса, личные пути, упоминания закрытых чатов.

> Каталог-витрина с подробным описанием каждого скилла живёт в кабинете интенсива: [vibe.edgelab.space](https://vibe.edgelab.space).

---

## Ресерч и сбор данных

| Скилл | Что делает | Статус |
|-------|------------|--------|
| `perplexity-research` | Web research через Sonar API с источниками | available |
| `twitter` | Чтение X/Twitter через FxTwitter + SocialData | available |
| `markdown-new` | Чистое извлечение текста из URL в markdown | available |
| `transcript` | Транскрипт YouTube-ролика по ссылке через [Loore](https://loore.ai) (`yt_transcript`, публичные субтитры) | available |
| `groq-voice` | Расшифровка голосовых сообщений (.ogg) через Groq Whisper | available |
| `gigaam-transcribe` | Расшифровка голосовых и коротких записей на русском на своём компьютере: [GigaAM-Dev](https://huggingface.co/alesha-pro/GigaAM-Dev-GGUF) вместо Whisper, только процессор, аудио никуда не отправляется. Нужны Node.js 22+ и ffmpeg | available |
| `chat-archive` | Анализ архивов Telegram-чатов | available |
| `telegram-chip` | Telegram user-аккаунт (Telethon): чтение, отправка и экспорт чатов через единый HTTP API | available |
| `topic-monitor` | Регулярный мониторинг темы | available |
| `yt-research` | YouTube-ресерч: поиск по нише, velocity, скан каналов-конкурентов, Shorts в тренде, комментарии, транскрипты; данные – [Loore](https://loore.ai), опционально официальный YouTube Data API v3 | available |
| `reel-radar` | Контент-разведка Instagram под съёмку: подписки эталонного аккаунта, залетевшие рилсы за неделю, транскрипты, дашборд с 25 референсами и 15 ТЗ на съёмку; данные Instagram – [Loore](https://docs.loore.ai) | available |

## Кодинг и разработка

| Скилл | Что делает | Статус |
|-------|------------|--------|
| `loop-coding` | 7-фазный пайплайн больших задач кода | available |
| `fast-loop-coding` | Облегчённая версия для средних задач | available |
| `mcp-builder` | Создание MCP-серверов (Python/Node) | available |
| `mcp-api-build` | Дизайн REST API + конвертация в MCP | available |
| `senior-brainstorm` | Разбор архитектуры и выбор стека под проект: что строить, на чём, что покупать вместо разработки | available |
| `cross-review` | Двойное ревью Opus + Codex | available |
| `dev-pipeline` | Оркестрация разработки на сервере | available |
| `server-doctor` | Аудит и починка Linux/macOS | available |
| `agent-browser` | Управление настоящим браузером из агента: открыть, кликнуть, заполнить форму, скриншот, вытащить данные, проверить веб-приложение. Обёртка над CLI agent-browser (vercel-labs, Apache-2.0) | available |
| `remote-agent-desktop` | Рабочий стол Ubuntu на сервере под управлением агента: XFCE + xrdp + Chrome, accessibility и agent-desktop (vercel-labs), цикл snapshot → действие → snapshot из Codex по SSH или Hermes на сервере | available |
| `security-audit` | Мульти-агентный аудит безопасности исходного кода от Cloudflare (MIT), 6 фаз: разведка, охота за уязвимостями, валидация кандидатов, `findings.json`, независимая проверка, отчёты. Подходит перед релизом и для кода с платежами, вебхуками, ботами. Проверяет только исходники: живые серверы и эндпоинты не трогает. Для валидаторов нужен Node. Дорогой: запускает много агентов, начни с профиля `quick` и одного репозитория. Триггеры: «security audit», «аудит безопасности», «найди уязвимости», «pen test». Установка: скопировать папку или `npx skills add https://github.com/cloudflare/security-audit-skill --skill security-audit`. Источник и версия: `NOTICE.md` | available |

## Контент и копирайтинг

| Скилл | Что делает | Статус |
|-------|------------|--------|
| `content-engine` | Tone-of-voice aware двигатель контента | available |
| `present` | HTML-презентации в стиле EdgeLab | available |
| `seo-tune` | SEO/AEO/GEO-аудит и настройка существующего сайта: robots, sitemap, canonical, meta/OG, JSON-LD, llms.txt, IndexNow — под твой домен и ключи | available |

## Соцсети — Instagram, Reels, YouTube, Threads

Источник данных Instagram во всех скиллах – [Loore](https://docs.loore.ai): один ключ `LOORE_API_KEY`, MCP и REST.
Данные YouTube – только через [Loore](https://loore.ai) (документация – https://docs.loore.ai) или официальный YouTube Data API v3 (`YOUTUBE_API_KEY`). Скрапинг YouTube со своего IP (yt-dlp, innertube, oEmbed, сайты транскриптов) – только для скачивания самого видеофайла.

| Скилл | Что делает | Статус |
|-------|------------|--------|
| `instagram-superpower` | Аналитика аккаунта и конкурентов через [Loore](https://docs.loore.ai) и скачивание рилсов, постов и сторис – всё одним ключом Loore | available |
| `carousel-instagram` | Карусели для Instagram: слайды 1080×1350 из текста и фото, HTML/CSS + Playwright-рендер | available |
| `reels` | Сценарии Reels – 5 форматов. Устарел: для разбора рилсов берите `reel-radar` | deprecated |
| `youtube-producer` | YouTube long-form | available |
| `youtube-thumbnail` | YouTube-обложки 1920×1080: лицо из кадров + gpt-image + наложение текста/шрифта | available |
| `threads-content` | Контент для Threads | available |
| `reels-analytics-for-brokers` | Радар восходящих офферов в Instagram: пул конкурентов, ранжирование рилсов по всплеску, разбор хуков, динамика между срезами. Данные – [Loore](https://docs.loore.ai). Образец под свою нишу | available |

## Рассылки и воронки в Telegram

| Скилл | Что делает | Статус |
|-------|------------|--------|
| `chatplace-telegram-broadcast` | Рассылки и воронки в Telegram-боте через [ChatPlace](https://chatplace.io) API: рассылки по меткам с отложенной отправкой, цепочки с картинками и кнопками, регистрация со сбором телефона и почты, start-ссылки с UTM, тест себе перед боевой отправкой, срез воронки по переписке. Свой ключ `CHATPLACE_API_KEY` | available |

## AI-генерация изображений и видео

| Скилл | Что делает | Статус |
|-------|------------|--------|
| `codex-image` | Картинки, обложки и баннеры через gpt-image-2 по подписке Codex/ChatGPT — без API-ключа, до 5 референсов | available |
| `higgsfield-generate` | Генерация в Higgsfield | available |
| `higgsfield-soul-id` | Свой персонаж через Soul ID | available |
| `higgsfield-product-photoshoot` | Продуктовая съёмка | available |
| `higgsfield-marketplace-cards` | Карточки для маркетплейсов | available |

## Сайты и приложения

| Скилл | Что делает | Статус |
|-------|------------|--------|
| `workshop` | Универсальный скилл для воркшопов | available |
| `agentos-content` | Контент для платформ типа AgentOS | available |

## Визуализация

| Скилл | Что делает | Статус |
|-------|------------|--------|
| `excalidraw` | Диаграммы Excalidraw | available |
| `miro-board` | Доски Miro через API | available |
| `datawrapper` | Графики и инфографика | available |

## Системные и память

| Скилл | Что делает | Статус |
|-------|------------|--------|
| `learnings` | Система самообучения (Episodes → Rules) | available |
| `memory-audit` | Аудит файлов памяти | available |
| `agent-introspection` | Самодиагностика агента | available |

---

## Готовятся к публикации

Эти скиллы пока в работе — sanitize требует переработки или скилл специфичен под конкретный кейс.

- `landing-page-copywriter` — копирайтинг лендингов
- `plf-walker` — Product Launch Formula прогрев
- `crm-workflow`, `qualification`, `objection-handling`, `follow-up` — продажный блок

---

## Условные обозначения

- **available** — скилл доступен в `skills/<name>/`
- **pending** — скилл в очереди на публикацию (sanitize → review → push)
- **deprecated** — скилл устарел, использовать альтернативу

## Как ставить

### Весь каталог

```bash
cd ~/.claude/skills
git clone https://github.com/qwwiwi/agentos-skills-public.git agentos
```

### Отдельный скилл

```bash
cp -r ~/.claude/skills/agentos/skills/<name> ~/.claude/skills/
```

После установки запусти Claude Code и проверь триггер.

## Как читать SKILL.md

Каждый скилл — самодостаточная папка:

```
<skill-name>/
├── SKILL.md         # frontmatter (name + description) + методика
├── references/      # доп. справочники (по необходимости)
├── scripts/         # вспомогательные скрипты (по необходимости)
└── templates/       # шаблоны (по необходимости)
```

В `SKILL.md` сверху YAML-блок:

```yaml
---
name: skill-name
description: "Что делает + триггеры активации"
---
```

Description — главный механизм триггеринга. Claude Code загружает все frontmatter'ы скиллов в контекст и подбирает по релевантности.

## Sanitize

Все приватные данные вычищены:
- API-ключи и токены → placeholder'ы `<YOUR_API_KEY>`
- IP-адреса наших серверов → `<your-server-ip>`
- Домены EdgeLab/наших проектов → `<your-domain>`
- Личные пути из `~/.claude-lab/` → `~/.claude/skills/`
- Telegram ID и handles → `<your-telegram-id>`
- Имена внутренних агентов → generic роли (coordinator-agent, coder-agent и т.д.)

Если найдёте остаточную утечку — откройте issue.
