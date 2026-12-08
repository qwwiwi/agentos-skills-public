# Действия и условия ChatPlace (Telegram)

Справочник по субдействиям action-блока и условиям condition-блока. Источник – ответы
методов `automations_reference_actions` и `automations_reference_conditions` (вызывать
**без** `botId`). Набор полей ChatPlace может менять: перед сборкой сложной воронки
перечитай эти методы своим ключом, они – первоисточник.

Действия с пометкой **PRO** требуют платного тарифа ChatPlace, остальные работают сразу.

Как передавать: `automations_actions_setup {messageId, subActions: [...]}`, где каждый
элемент – `{"actionLabel": "<имя>", "fields": {...}}`. Метки (`add_tag`, `remove_tag`)
передаются полем `tagIds` на уровне субдействия, а не внутри `fields`.

`automations_actions_setup` **заменяет набор целиком** – при правке передавай все старые
субдействия и поля заново.

## Действия

### `delay`
Пауза до продолжения цепочки.

- `type` (обязательное) – 1 секунды, 2 минуты, 3 часы, 4 дни, 5 точная дата (ISO),
  6 сегодня в указанное время, 7 завтра в указанное время
- `delay` – число для типов 1–4, ISO-дата для типа 5
- `time` – `HH:MM`, для типов 6 и 7
- `chosenDays` – дни недели (0 воскресенье … 6 суббота), только для типов 6 и 7

Пример: `{"type": 2, "delay": "30"}` – подождать 30 минут.

### `add_tag` / `remove_tag`
Поставить или снять метки подписчика.

```json
{"actionLabel": "add_tag", "tagIds": ["<tag-uuid>"], "fields": {}}
```

UUID меток – из `tags_list`.

### `change_step`
Перевести подписчика на другой шаг той же автоматизации.

- `automationStepId` (обязательное) – UUID шага из `automations_get_detail`

### `user_response`
Ждать ответа человека, проверить формат и сохранить в переменную. Это одна из двух точек,
где цепочка останавливается и ждёт.

- `typeId` (обязательное) – 1 телефон, 2 почта, 3 любой текст, 4 реф-код, 5 картинка,
  6 видео, 7 аудио, 8 документ
- `isSave` (обязательное) – сохранять ли ответ
- `saveToVariable` – UUID переменной (обязателен при `isSave: true`), из `variables_list`
- `validationMessage` – текст при неверном формате (для телефона и почты)
- `responseRetryType` – 1 переспрашивать до верного ответа, 2 пропустить и идти дальше
- `responseTimeValue` + `responseTimeValueType` (1 сек, 2 мин, 3 ч, 4 дни) – таймаут
- `responseFallbackMessage` – текст, если человек промолчал до таймаута

Пример – почта с проверкой:

```json
{"typeId": 2, "isSave": true, "saveToVariable": "<variable-uuid>",
 "validationMessage": "Похоже, в адресе опечатка – пришли почту ещё раз",
 "responseRetryType": 1}
```

### `request_phone`
Нативная кнопка Telegram «поделиться номером» – человек ничего не печатает. Вторая точка
ожидания цепочки.

- `requestPhoneText` (обязательное) – текст над кнопкой
- `requestPhoneButtonName` (обязательное) – надпись на кнопке

### `set_variable`
- `setVariable` (обязательное) – UUID переменной
- `setVariableValue` (обязательное) – значение, всегда строкой
- `setVariableType` (обязательное) – 1 присвоить, 2 прибавить, 3 вычесть

### `save_message_to_variable`
Сохранить последнее сообщение человека в переменную без проверки формата.

- `saveMessageToVariable` (обязательное) – UUID переменной

### `run_automation`
Запустить другую автоматизацию для этого подписчика – так кнопка меню запускает отдельную
воронку.

- `runAutomationId` (обязательное) – UUID из `automations_list`
- `runAutomationReferer` – запустить для того, кто пригласил подписчика

### `update_message` (только Telegram)
Изменить последнее сообщение бота: `updateType: 1` – убрать инлайн-кнопки (текст
остаётся), `0` – удалить сообщение целиком. Удобно после тапа, чтобы кнопку не нажали
повторно.

### `telegram_chat_action` (только Telegram)
Показать «печатает…» и подобные статусы перед сообщением.

- `telegramChatAction` – `typing`, `upload_photo`, `record_video`, `upload_video`,
  `record_voice`, `upload_voice`, `upload_document`, `find_location`,
  `record_video_note`, `upload_video_note`

### `set_reaction`
Реакция на сообщение подписчика: `reactionType` – `like`, `fire`, `class`, `love`, `glass`.

### `telegram_notifications` · PRO
Уведомление сотрудникам компании в Telegram («новый лид»), не подписчику.

- `notificationMessage` (обязательное) – текст, поддерживает `{{ переменная }}`
- `notificationReceivers` (обязательное) – UUID сотрудников из
  `automations_reference_notification_receivers`

### `http_request` · PRO
Запрос во внешний API – выгрузка лида в CRM, вебхук.

- `httpRequestMethod` (обязательное) – GET, POST, PUT, DELETE
- `httpRequestUrl` (обязательное) – поддерживает `{{переменная}}`
- `httpRequestHeaders` – объект заголовков, значения поддерживают `{{переменная}}`
- `httpRequestJson` – тело JSON-строкой
- `httpRequestBodyFormat` – `json` (по умолчанию), `url_encoded`, `form_data`
- `httpRequestMapping` – `[{"path": "$.data.id", "variableId": "<uuid>"}]`, ответ в переменные
- `httpRequestTags` – метки, которые ставятся, если запрос упал (ответ не 2xx)

Ключи своей CRM в заголовки клади через переменные ChatPlace, а не открытым текстом в
описании воронки, которое видят все редакторы аккаунта.

### `make_conversion` · PRO
Отметить конверсию для аналитики. `conversionId` – UUID конверсии или пусто.

### `referral_link` · PRO
Выдать подписчику его личную реферальную ссылку в переменную.

- `referralLinkAutomationId` (обязательное) – воронка, которая стартует по ссылке
- `referralLinkVariableId` (обязательное) – переменная для ссылки

### `random_value` · PRO
Случайное целое в переменную – для A/B-тестов и розыгрышей.

- `randomValueFrom`, `randomValueTo`, `randomValueVariableId` (все обязательные)

### `change_gamification_scores` · PRO
Начислить или списать баллы подписчику и пригласившему.

- `changeGameScores`, `changeGameScoresType` (1 прибавить, 2 вычесть, 3 установить)
- `changeGameScoresReferral`, `changeGameScoresTypeReferral` – то же для пригласившего

### `ai_generation` · PRO
Сгенерировать текст, картинку или видео и сохранить результат в переменную; показать его
человеку – следующим блоком-сообщением с этой переменной. Тратит AI-кредиты ChatPlace.
Список моделей и провайдеров меняется – смотри актуальный в
`automations_reference_actions`.

## Условия

Условие – отдельный блок `actionType: "condition"`. Как у твоего аккаунта устроены ветки
«выполнено / не выполнено», смотри в `automations_get_detail` собранного блока и проверяй
живым заходом.

### `check_subscription`
Подписан ли человек на канал или чат.

- `chatId` – массив ID каналов (`-100…`), человек должен быть во **всех**. Бот должен быть
  админом канала. Список доступных каналов – `automations_triggers_list_telegram_channels`.

### `has_tags`
Есть ли у человека метки. `tagIds` на уровне подусловия, `fulfilledType`: `all` – все
метки, `one_or_more` – хотя бы одна.

```json
{"conditionLabel": "has_tags", "tagIds": ["<tag-uuid>"], "fulfilledType": "all", "fields": {}}
```

### `check_variable`
Сравнить переменную со значением.

- `variableId` (обязательное) – UUID своей переменной или числовой id системной
- `variableCheckType` (обязательное) – `equals`, `not_equals`, `contains`, `not_contains`,
  `starts_with`, `ends_with`, `greater`, `greater_or_equal`, `less`, `less_or_equal`,
  `is_set`, `is_not_set`
- `variableCheckValue` – с чем сравнивать (не нужно для `is_set` / `is_not_set`)
- `variableCheckRegister` – учитывать регистр (по умолчанию нет)

### `check_time`
Время суток: `timeType` 1 до `timeBefore`, 2 после `timeAfter`, 3 между ними; формат `HH:MM`.

### `check_date_time`
Дата и время: `timeType` как выше, границы `timestampAfter` / `timestampBefore` в формате
`Y-m-d H:i:s`. Подходит для акций с дедлайном.

### `check_days`
День недели: `days` – массив 0 (воскресенье) … 6 (суббота).

### `check_payment` · PRO
Была ли оплата: `paymentCheckFulfillmentType` (1 все критерии, 2 хотя бы один),
`paymentCheckPrice`, `paymentCheckDate` (`Y-m-d`), `paymentCheckPaidProductId`,
`paymentCheckLastPaidProductId` (UUID из `products_list`).

### `check_referral_count` · PRO
Пригласил ли человек не меньше `referralCount` людей.

### `check_gamification_points` · PRO
Баллов не меньше `gamificationPoints`.

### `check_boost` · PRO (только Telegram)
Бустил ли человек канал `chatId`.

### `check_client_data` · PRO
Заполнено ли поле профиля: `clientDataType` 1 имя, 2 фамилия, 3 username, 4 аватар,
5 живой человек (не бот), 6 ограничения аккаунта.
