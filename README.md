# ai-year-review

Скил для агента, который собирает итоги вашего года работы с ИИ: вертикальный ролик 1080×1920 для соцсетей или набор карточек PNG. От сообщества [Hakku](https://hakku.ai).

Работает с любым агентом, который умеет запускать команды в терминале: Claude Code, Codex, Gemini CLI, Cursor, OpenCode, Qwen Code, Antigravity и другими. Агент читает ваши сообщения агентам, коммиты и заметки, помогает выбрать 3–14 эпизодов и собирает историю: что вы делали сами, что поручали агентам, как проверяли и что дошло до людей. Цитаты в кадре — только ваши дословные сообщения, у каждой сцены есть источник.

![Пример карточек на вымышленных данных](docs/example_cards.jpg)

## Ролик или карточки

Формат выбираете вы. Объём подстраивается под данные:

| Данных | Что получится |
|---|---|
| 6+ эпизодов из 4+ месяцев | ролик 60–90 с, 8–12 сцен |
| 3–5 эпизодов | короткий ролик, 40–60 с |
| 2–4 эпизода или нет цитат | 4–8 карточек |
| меньше | 2–3 карточки и честная строка «данных пока мало» |

Пустоту скил не заполняет: без выдуманных эпизодов, номинаций и оценок сэкономленных часов.

## Что нужно

- агент, который читает SKILL.md и запускает команды (или вы запускаете их сами);
- Python 3.9+, ffmpeg, Node 18+;
- для ролика и PNG — [HyperFrames](https://www.npmjs.com/package/hyperframes) через `npx` и GSAP (`npm i gsap` в рабочей папке).

## Установка

**Любой агент одной командой** — открытый установщик [skills](https://github.com/vercel-labs/skills) спросит, в какие агенты поставить:
```
npx skills add Hakku-ai/ai-year-review
```

**Claude Code:**
```
/plugin marketplace add Hakku-ai/ai-year-review
/plugin install ai-year-review@hakku-year-review
```

**Codex:** `codex plugin marketplace add Hakku-ai/ai-year-review`, перезапустить Codex, в Plugins включить `ai-year-review`.

**Gemini CLI:**
```
gemini skills install https://github.com/Hakku-ai/ai-year-review.git --path skills/ai-year-review
```

**Копией папки** — `git clone https://github.com/Hakku-ai/ai-year-review` и скопировать `skills/ai-year-review` туда, где ваш агент ищет скилы:

| Агент | Папка |
|---|---|
| Claude Code | `~/.claude/skills/` |
| Codex | `~/.codex/skills/` или `~/.agents/skills/` |
| Gemini CLI | `~/.gemini/skills/` или `~/.agents/skills/` |
| Cursor | `~/.cursor/skills/` |
| OpenCode | `~/.config/opencode/skills/` |
| Hermes | `~/.hermes/skills/` |

**Агент без скилов** (веб-чат, старая версия) — склонируйте репозиторий, откройте агента в его папке и напишите: «Прочитай skills/ai-year-review/SKILL.md и собери мои итоги года». Подсказка для агента лежит в `AGENTS.md`.

## Чью историю читает

`collect.py` сам находит историю Claude Code, Codex, Gemini CLI, Qwen Code, Antigravity CLI, OpenCode и агента Cursor. Экспорт ChatGPT (`conversations.json`) и любой другой агент подаются через `--import`: по строке `{"source", "time", "text", "project"}` на сообщение. Подробности и ограничения — [references/sources.md](skills/ai-year-review/references/sources.md).

## Как пользоваться

Создайте пустую рабочую папку, откройте в ней агента и напишите: «Собери мои итоги года с ИИ, используй ai-year-review». Агент спросит формат, период, ваши адреса в git, где лежат репозитории и заметки, что скрыть и нужна ли музыка. Дальше шаги из [SKILL.md](skills/ai-year-review/SKILL.md): сбор, эпизоды, сценарий `story.json`, проверка, сборка.

Попробовать без своих данных:
```
SKILL=~/ai-year-review/skills/ai-year-review   # где лежит скил
mkdir year-test && cd year-test && npm i gsap
python3 $SKILL/scripts/check.py --story $SKILL/examples/story.example.json --prompts $SKILL/examples/prompts.example.jsonl
python3 $SKILL/scripts/build.py --story $SKILL/examples/story.example.json --out cards --mode cards
npx hyperframes snapshot cards -o cards/png --at $(cat cards/cards_at.txt) --no-end --describe false
```
Получится девять карточек в `cards/png/`, как на картинке выше.

## Приватность

Всё работает на вашем компьютере, данные никуда не отправляются. Файл `work/data/prompts.jsonl` содержит вашу переписку с агентами: не коммитьте и не публикуйте его. `scripts/check.py` ищет в сценарии почту, телефоны, IP, токены, ключи и слова из вашего списка запрещённых. Скриншоты проверяйте глазами: [references/privacy.md](skills/ai-year-review/references/privacy.md).

## Музыка

Ролик понятен без звука. Музыку ставьте только с правом на такое использование: [references/music.md](skills/ai-year-review/references/music.md).

## Лицензии

Код и тексты скила — Apache License 2.0 (`LICENSE`). Шрифты Manrope и Tektur — SIL Open Font License 1.1, тексты лицензий лежат рядом со шрифтами в `skills/ai-year-review/assets/fonts/`. Пример в `examples/` — вымышленный человек и вымышленные события.
