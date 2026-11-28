# Розбір dev-відповідей: промпт v1

**Прогін:** `results/2026_11_28_15_47_48_gpt-4o-mini_v1_deterministic.jsonl`
(gpt-4o-mini, prompt v1 `61110418`, deterministic: T=0, top_p=1).

**Що розбирали:** лише 18 dev-оголошень (`data/dev/`). Розмітки для dev немає: відповіді
звірено з правилами розмітки (`REPORT.md`, розділ 2). Тестові відповіді для підбору правил не розглядались.

**Валідність:** 18/18 відповідей пройшли схему з першої спроби. Нижче — лише змістові розбіжності.

**Без розбіжностей:** 1921_02_190, 1921_02_244, 1921_02_259.

## Розбіжності по оголошеннях

| ad_id | поле | модель (v1) | за правилами | тип |
|---|---|---|---|---|
| 1920_12_799 | author_attributes | `widower`, `good time`; немає `warrant officer` | `widawer`, `food of good time`, `warrant officer` | T3, T2 |
| 1920_12_822 | relationship_goal | `correspondence` | `acquaintance` (`meet during leave`) | T1 |
| 1920_12_822 | author / partner attributes | автору: `respectable`, `working-class`; партнерці: `[]` | це атрибути партнерки (`respectable working-class girl`) | T4 |
| 1920_12_882 | partner.location | `anywhere` | `null` (немає обмеження) | T5 |
| 1920_12_882 | author_attributes | `officer`, `mercantile marine` | заголовок однією фразою: `officer, mercantile marine` | T2 |
| 1921_02_192 | relationship_goal | `unspecified` | `acquaintance` (`wants companionship`) | T1 |
| 1921_02_192 | author_age | `30` (з `thirties`) | `null`; `thirties` — в атрибути (N1) | N1 |
| 1921_02_192 | author_attributes | немає `happy bachelor` | `happy bachelor` | T2 |
| 1921_02_202 | relationship_goal | `correspondence` | `acquaintance` (`View meeting when on leave`) | T1 |
| 1921_02_202 | author_attributes | немає `bachelor` | `bachelor` | T2 |
| 1921_02_207 | author_gender / partner.gender | female / male | male / female: автор — `journaliste Anglais`, шукає `une jeune et gentille Francaise` (оголошення — запитання) | T4 * |
| 1921_02_207 | author / partner attributes | автору `young`, `kind`; партнеру `serious`, `distinguished`, `not fluent in French` | мовою оригіналу й навпаки: автору `serieux`, `distingue`, …; партнерці `jeune`, `gentille`, … | T3, T4 * |
| 1921_02_207 | partner.location | `England` | `London` (`en Londres` — про партнерку); `England` виведено з національності `Anglais` | T5 * |
| 1921_02_212 | relationship_goal | `correspondence` | `acquaintance` (`chum … warm friendship`) | T1 |
| 1921_02_221 | author_attributes | немає `lonely widow` | `lonely widow` | T2 |
| 1921_02_222B | relationship_goal | `unspecified` | `acquaintance` (`wishes meet man`) | T1 |
| 1921_02_223 | relationship_goal | `correspondence` | `acquaintance` (`view companionship`) | T1 |
| 1921_02_223 | author_age | `40` (з `forties`) | `null`; `forties` — в атрибути (N1) | N1 |
| 1921_02_223 | author_attributes | немає `genuine` (заголовок) | `genuine` | T2 |
| 1921_02_227B | relationship_goal | `unspecified` | `acquaintance` (`companion, for walks`) | T1 |
| 1921_02_227B | author_attributes | немає `book-keeper` | `book-keeper` | T2 |
| 1921_02_236 | author_attributes | `educated` (і немає `bachelor girl`) | `educated` — про партнера (`educated man`); `bachelor girl` — автору | T4, T2 |
| 1921_02_241 | relationship_goal | `correspondence` | `acquaintance` (`meet … View to friendship`) | T1 |
| 1921_02_241 | genders | автор male, партнер male | неоднозначно: `others`, але `chaps would be welcomed` | N2 |
| 1921_02_278 | relationship_goal | `correspondence` | `acquaintance` (`friendship of or letters`) | T1 |
| 1921_02_278 | author_gender / partner.gender | male / female | `unknown` / `unknown` (`opposite sex`, стать автора не названа) | T6 |
| 1921_02_283 | partner.gender | male | `unknown` (`Ladies also welcomed` — обидві статі) | T6 |

## Типи помилок

| Тип | Опис | Оголошення | К-сть |
|---|---|---|---|
| T1 | Мета: згадку про зустріч / дружбу / `chum` / `companionship` пропущено → `correspondence` або `unspecified` | 822, 192, 202, 212, 222B, 223, 227B, 241, 278 | 9 |
| T2 | Статус / професію / рису із заголовка не перенесено в атрибути (або розбито) | 799, 882, 192, 202, 221, 223, 227B, 236 | 8 |
| T3 | Значення не як у тексті: виправлено друк або перекладено | 799, 207 | 2 |
| T4 | Атрибут приписано не тій людині (у 207 — переплутано автора й партнера повністю *) | 822, 236, 207 | 3 |
| T5 | Місцевість, якої в тексті немає як місця | 882, 207 | 2 |
| T6 | Стать «за замовчуванням» без підстав у тексті | 278, 283 | 2 |
| N1 | Вік десятиліттям (`thirties`, `forties`) перетворено на число | 192, 223 | 2 |
| N2 | Неоднозначна стать (`others` + `chaps`) | 241 | 1 |

Одиничне, без правила: 1921_02_221 — `gentleman` записано як атрибут партнера (це лише стать).

## Рішення для v2

| Правило | Закриває |
|---|---|
| R1. Визначення `correspondence` / `acquaintance` / `unspecified` | T1 |
| R2. Заголовок: статус / професія / риса → атрибути автора однією фразою, як написано; ім'я, ініціали, псевдонім, просте позначення статі — ні | T2 |
| R3. Значення як у тексті: без виправлення орфографії, без перекладу | T3 |
| R4. Атрибут належить тому, кого описує іменник, до якого він відноситься | T4 |
| R5. Місце не виводити з національності чи мови; `anywhere` → `null` | T5 |
| R6. Порядок визначення статі; кілька статей партнера → `unknown` | T6 |
| R7. Вік десятиліттям → `author_age = null`, десятиліття — в атрибути автора дослівно | N1 |

**Без правила:** N2 (`1921_02_241`) — справді неоднозначний одиничний випадок.

**Свідомо не додаємо** правила розмітки, для яких на dev не було помилок (`about thirty`,
`over N`, `Near preferred.`, оцінка в кінці оголошення, вік словом): v2 змінюється лише під
помилки, побачені на dev.

## * Виправлення (2026-11-28, під час розбору v2)

Рядки 1921_02_207 спершу було розібрано неправильно: французький текст прочитано так, ніби
авторка — француженка, яка шукає англійського журналіста. Насправді оголошення — запитання
(«Чи є в Лондоні молода мила француженка, щоб листуватися з англійським журналістом, серйозним,
поважним, який погано говорить французькою?»): автор — журналіст (male), партнерка — француженка
(female) у Лондоні. Отже, v1 переплутав автора й партнера (T4), а не лише переклав атрибути.
Помилку розбору помічено, коли v2 відповів інакше. Правила v2 (R1–R7) від цього не змінюються:
R3 (без перекладу) і R5 (місце не з національності) стосуються 207 так само, а R4 (атрибут — за
іменником) тепер покриває і цей випадок.
