# Structured Extraction Service — оголошення *The Link* (1920–1921)

ДЗ 1 курсу AI Engineering. Сервіс перетворює «брудні» тексти оголошень про знайомства з британського
журналу *The Link* (1920–1921) на JSON за Pydantic-схемою, порівнює дві моделі (gpt-4o-mini через
OpenRouter і локальну llama3.2:3b через Ollama), три версії промпту і дві конфігурації семплінгу
та обирає конфігурацію для продакшну.

<p>
  <img src="docs/the_link_1921_04_cover.jpg" alt="Обкладинка The Link, квітень 1921" height="300">
  <img src="docs/the_link_1920_09_adverts.jpg" alt="Сторінка оголошень The Link, вересень 1920" height="300">
</p>

Приклад титульної сторінки *The Link* (квітень 1921) і сторінки з оголошеннями (вересень 1920).
The National Archives, MEPO 3/283. Contains public sector information licensed under the
Open Government Licence v3.0. Джерело:
[«Queer classified adverts and love letters in the 1920s»](https://www.nationalarchives.gov.uk/explore-the-collection/stories/queer-classified-adverts-and-love-letters-in-the-1920s/).

## Що потрібно встановити

| Що | Навіщо | Примітка |
|---|---|---|
| **Python 3.11+** | увесь код | перевірено на 3.15; потрібні `tomllib` і `StrEnum` з 3.11 |
| **Ключ OpenRouter** | модель gpt-4o-mini | [openrouter.ai](https://openrouter.ai/), повний прогін ≈ $0.05 |
| **Ollama** + модель `llama3.2:3b` | локальна модель | [ollama.com](https://ollama.com/), модель ≈ 2 ГБ; без Ollama можна запускати лише gpt-4o-mini (див. нижче) |

Python-пакети (`pydantic`, `openai`, `python-dotenv`) — у [`requirements.txt`](requirements.txt).

## Встановлення

**Windows (PowerShell):**

```powershell
git clone https://github.com/AndriiOzhho/ai-eng-course-hw1.git
cd ai-eng-course-hw1
python -m venv .venv                 # необов'язково: окреме середовище
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env               # і вписати OPENROUTER_API_KEY у .env
ollama pull llama3.2:3b              # локальна модель (Ollama має бути встановлена й запущена)
```

**Linux / macOS:**

```bash
git clone https://github.com/AndriiOzhho/ai-eng-course-hw1.git
cd ai-eng-course-hw1
python3 -m venv .venv && source .venv/bin/activate   # необов'язково
pip install -r requirements.txt
cp .env.example .env                                 # і вписати OPENROUTER_API_KEY у .env
ollama pull llama3.2:3b
```

`.env` закритий `.gitignore` і в репозиторій не потрапляє.

## Повний запуск (одна команда)

```
python main.py
```

Проганяє повну матрицю з [`config.toml`](config.toml): 2 моделі × 3 версії промпту × 2 семплінги =
12 прогонів по 38 текстів, потім рахує метрики. На нашому ноутбуці (GTX 1060 3 ГБ, i5-7300HQ): частина
gpt-4o-mini — ~8 хв і ≈ $0.05, частина llama3.2:3b — ~30 хв (модель частково на CPU).

Що з'явиться:

- `results/<дата_час>_<модель>_<промпт>_<семплінг>.jsonl` — 12 нових файлів, один рядок на оголошення
  (вихід моделі, статус, модель, версія промпту, семплінг, latency, токени). Наші прогони не перезаписуються;
- `results/metrics.md` — таблиці метрик за останнім повним прогоном кожної комбінації (тобто вже за вашими);
- те саме в консолі.

## Результати і документація

- **Результати, розбір помилок і вибір для продакшну** — [`REPORT.md`](REPORT.md).
- **Метрики, згенеровані кодом** — [`results/metrics.md`](results/metrics.md).
- **Версії промпту і причини змін** — [`prompts/CHANGELOG.md`](prompts/CHANGELOG.md), розбори dev-набору — [`prompts/reviews/`](prompts/reviews/).

## Інші варіанти запуску

| Команда | Що робить | Ключ / Ollama |
|---|---|---|
| `python main.py --metrics-only` | лише метрики за збереженими прогонами → `results/metrics.md`; без запитів до моделей | не потрібні |
| `python main.py --model gpt-4o-mini` | матриця лише для gpt-4o-mini (6 прогонів, ~8 хв, ≈ $0.05) | ключ |
| `python main.py --model llama3.2-3b` | матриця лише для llama (6 прогонів, ~30 хв, безкоштовно) | Ollama |
| `python main.py --split dev --limit 3` | швидка перевірка: перші 3 dev-тексти для кожної комбінації (такі прогони не потрапляють у метрики) | ключ + Ollama |
| `python main.py --model gpt-4o-mini --prompt v3 --sampling deterministic` | одна конфігурація; `--model`, `--prompt`, `--sampling` можна повторювати | ключ |
| `python main.py --skip-done` | пропустити комбінації, для яких у `results/` уже є повний прогін (зручно продовжити перерваний запуск) | за потреби |
| `python -m src.metrics results/<файл>.jsonl …` | метрики саме для вказаних прогонів (наприклад, порівняти ваш прогін із нашим) | не потрібні |
| `python -m src.metrics --update-report` | перерахувати метрики й оновити таблиці в `REPORT.md` з `results/metrics.md` (текст звіту не змінюється) | не потрібні |

Якщо Ollama не запущена, прогін llama одразу зупиняється з поясненням, без десятків помилок поспіль.

## Відтворюваність

Числа в [`REPORT.md`](REPORT.md) побудовано на прогонах, перелічених у його розділі «Відтворення»
(`results/…`). Ваш прогін рахується тим самим кодом метрик. Навіть при T = 0 відповіді API можуть зрідка
відрізнятися між запусками — якщо ваші цифри помітно розійдуться з нашими, це варто вважати знахідкою.

## Структура репозиторію

```
main.py              одна команда: прогони + метрики
config.toml          моделі, семплінг, матриця прогонів
src/                 схема (schema.py), дані й нормалізація (data.py), клієнт моделей (llm.py),
                     прогін і repair (runner.py), метрики (metrics.py)
prompts/             v1–v3/system.txt, CHANGELOG.md, reviews/ (розбори dev-набору)
data/test/           20 текстів + golden set (ручна розмітка)
data/dev/            18 текстів для покращення промпту (без розмітки)
results/             виходи моделей (*.jsonl) і metrics.md
docs/                ілюстрації
REPORT.md            звіт-порівняння
```

## Джерела даних

Тексти оголошень транскрибовано вручну зі сканів *The Link* (лютий 1921, с. 6 і 12; грудень 1920, с. 7),
доступних у British Newspaper Archive; самі скани в репозиторій не додаються. Прізвищ в оголошеннях
немає (листування йшло через редакцію за номером оголошення), текстам понад 100 років.

Історичний контекст журналу (хто його видавав, як працювали оголошення, справа 1921 року) — у статті
The National Archives: [«Queer classified adverts and love letters in the 1920s»](https://www.nationalarchives.gov.uk/explore-the-collection/stories/queer-classified-adverts-and-love-letters-in-the-1920s/)
(Vicky Iglikowski-Broad), звідки й ілюстрації вгорі.
