# Code MindAI — шпаргалка для защиты

Команда: Ibrakhim Razyyev, Mukhitdin Yerbolat и Narikbay Azamat. Подготовлено для совместного изучения. Доли личного вклада нужно заполнить по фактически выполненной работе. Codex помогал с кодом, разметкой, экспериментами и материалами. Оценки ответов с помощью ИИ нужно отличать от независимой оценки студентов.

## 1. Проект за минуту

Code MindAI помогает исследовать код репозитория. Разработчик загружает публичный GitHub-проект, изучает дерево и карту связей, задаёт вопрос и открывает строки, использованные для ответа. Проект сочетает статический анализ кода, поиск фрагментов и готовую языковую модель. Для некоторых вопросов система отдельно оценивает, достаточно ли доказательств.

Мы обучили классификаторы на признаках поиска. Qwen и MiniLM использовались с готовыми весами. Эксперименты показывают качество поиска и компромисс между отказами и неподтверждёнными ответами.

Пример целиком. Вопрос «Как `place_order` использует payments?» приводит поиск к коду `orders` и, если выбран графовый поиск и связь найдена, к связанному обработчику `payments`. Человек открывает строки и проверяет, какие поля передаются в запросе. При проверке одного сервиса классификатор оценивает отдельно его Dense-выдачу. Вопрос о политике Redis, которой в демонстрационном коде нет, помогает показать возможный отказ. Прогноз зависит от доступного снимка и не гарантирует правильного решения.

## 2. Путь пользователя и данных

1. Пользователь запускает FastAPI и открывает карту. Он вставляет ссылку на публичный репозиторий. Для межсервисной карты можно добавить до восьми репозиториев и указать имена хостов.
2. Загрузчик получает зафиксированный снимок кода, применяет ограничения и формирует список файлов. Приложение анализирует исходники без запуска кода репозитория. Дерево показывает файлы, прошедшие фильтры.
3. Python AST помогает найти импорты, функции, маршруты FastAPI и некоторые вызовы. Приложение сопоставляет HTTP-метод, путь и известный хост с маршрутом другого сервиса. Нажатие на связь открывает вызывающий и принимающий код. Неоднозначные и динамические связи могут отсутствовать или быть ошибочными.
4. Walkthrough показывает последовательность найденных связей, а Change impact ищет потенциальных вызывающих клиентов. Это статический анализ, он не показывает фактическую последовательность исполнения.
5. Для вопросов код делится на chunks — фрагменты с путями и номерами строк. Поисковые методы ранжируют их по вопросу. Подключённая LLM получает выбранные фрагменты и формулирует ответ с метками источников. Пользователь проверяет сами строки. Без LLM доступен демонстрационный режим с выдержкой кода.
6. Evidence check отдельно оценивает наличие ответа и покрытие источников. Require evidence пропускает генерацию, если хотя бы одна проверка отрицательная. Проверка относится к одному выбранному репозиторию и к Dense top-5. GraphRAG использует отдельный поиск по графу.

## 3. Поиск и модели

**Tokenization.** Вопрос и код разбиваются на слова и части идентификаторов. Например, `get_user` можно сопоставить с `user`. Реализации поиска используют свои представления текста.

**TF-IDF.** Term Frequency — Inverse Document Frequency измеряет важность слова для фрагмента. Слово получает больший вес, если часто встречается в данном фрагменте и редко в остальных. Получив векторы вопроса и фрагментов, система сравнивает их. Метод полезен для точных имён, но не обязан понимать близкие по смыслу формулировки.

**BM25.** Лексический алгоритм ранжирования также учитывает совпадения терминов и их редкость. Дополнительно он учитывает длину фрагмента и не увеличивает вес бесконечно при повторении слова. Это отдельный алгоритм поиска, используемый в том числе для начальных результатов GraphRAG.

**MiniLM.** Готовая модель превращает вопрос и фрагменты в числовые векторы — embeddings. Идея в том, что близкие по смыслу тексты могут иметь близкие векторы даже при разных словах. В проекте используются фиксированные веса `all-MiniLM-L6-v2`, длина вектора 384. Мы не обучали MiniLM на пяти репозиториях.

**FAISS.** Библиотека для поиска ближайших векторов. У нас `IndexFlatIP` выполняет точный поиск по скалярному произведению. Поскольку векторы нормализованы до единичной длины, скалярное произведение равно cosine similarity. В этом проекте поиск FAISS работает на CPU.

**Hybrid и RRF.** BM25 и Dense возвращают собственные списки. Reciprocal Rank Fusion объединяет их по позициям в списках. Высокий ранг в одном или обоих списках добавляет баллы. В исследовании использовались первые 30 результатов каждого метода и константа 60. Объединение не гарантирует улучшения — хороший результат одного метода может быть вытеснен.

**Qwen и Ollama.** Qwen2.5-Coder 1.5B — готовая языковая модель, которая формирует ответ по вопросу и найденным фрагментам. Ollama локально предоставляет доступ к ней. Можно подключить совместимый API. Ссылки на строки помогают проверке, но существование ссылки не доказывает правильность каждого утверждения.

**GraphRAG в проекте.** В режиме карты поиск выбирает начальные фрагменты BM25 и может добавить связанные участки графа. Связи помогают найти соседний код. Это конкретная реализация graph-assisted retrieval, а не гарантия, что все связи системы найдены. В отдельном сравнении на RealWorld прирост был небольшим.

## 4. Что такое разметка и обучение

Разметка — подготовка эталонов для оценки. Для каждого вопроса записаны текст, ожидаемый ответ, метка `answerable` и, если ответ есть, диапазоны строк, которые помогают его обосновать. Например, для вопроса о времени жизни токена указываются файл и строки с константой и её использованием. Для вопроса о конкретной настройке production, отсутствующей в снимке, ставится отрицательная метка. Codex помогал составлять вопросы и проверять исходники. Существование строк проверено автоматически, а смысл разметки и отсутствие ответа ещё требуют независимой проверки людьми.

Всего 200 вопросов по пяти открытым Python-репозиториям. RealWorld — 50, Flask — 38, Requests — 38, Click — 37 и Starlette — 37. Из них 130 ответимых и 70 неответимых. Репозитории — источники кода и группировка примеров. Объекты обучения классификатора — признаки поиска по вопросу, а цель — известная метка.

Признаков 16. Для Dense и BM25 берутся верхняя оценка, разница с соседней оценкой, средняя оценка, совпадения слов и символов и число файлов. Два дополнительных признака показывают пересечение найденных файлов и фрагментов. Эталонные ответы и имена репозиториев модели не передаются.

Две задачи классификации. `answerable` оценивает, есть ли в снимке ответ. `covered` оценивает, пересеклись ли первые пять Dense-фрагментов со всеми размеченными диапазонами. Для совпадения достаточно одной общей строки, поэтому метрика не гарантирует полноту контекста.

**Logistic regression** учит веса признаков и выдаёт оценку для двух классов. **Random Forest** объединяет решения множества деревьев. Они обучались на подготовленных примерах. Значения оценки не откалиброваны как надёжные вероятности.

**Как не допустить смешивания проектов.** В оценке leave-one-repository-out четыре проекта используются для обучения и настройки, пятый целиком остаётся для проверки. Роль проверочного проекта меняется пять раз. Внутри обучающих проектов выполняется отдельная настройка параметров. После оценки две рабочие логистические модели переобучены на всех пяти проектах и 200 вопросах. Поэтому их ответы на этих вопросах нельзя использовать как независимую оценку. На новых проектах качество ещё требуется проверить.

## 5. Метрики простыми словами

- **Top-K** — сколько первых найденных фрагментов рассматриваем. K=5 означает пять фрагментов.
- **Hit rate** — доля вопросов, для которых найден хотя бы один размеченный диапазон. В старом эксперименте Dense нашёл хотя бы один диапазон у 29 из 30 вопросов, или 96,7%. Это не точность готового ответа.
- **Span recall** — доля всех размеченных диапазонов, найденных для вопроса, затем усреднённая по вопросам. Dense при K=5 достиг 83,9% на 30 вопросах RealWorld, BM25 — 57,8%.
- **MRR** — среднее обратного ранга первого попадания. Если первое попадание на позиции 1, вклад равен 1, на позиции 2 — 1/2, при отсутствии попадания — 0. Метрика показывает, насколько высоко оказывается первое найденное доказательство.
- **Precision классификатора** — среди положительных прогнозов какая доля действительно положительна по разметке.
- **Recall классификатора** — среди действительно положительных примеров какую долю модель обнаружила.
- **Specificity** — среди отрицательных примеров какую долю модель верно отклонила.
- **Balanced accuracy** — среднее recall положительного и отрицательного классов. Помогает, когда классов разное количество.
- **False positive** — ошибочное положительное решение. Для coverage это прогноз достаточного покрытия, хотя по разметке его нет. **False negative** — ошибательный отказ при положительной разметке.
- **Unsupported share** — доля показанных ответов, в которых оценщик нашёл хотя бы одно важное утверждение без поддержки в данных модели фрагментах. Утверждение может быть верным в другом месте репозитория.

## 6. Эксперименты

### 6.1. Четыре метода поиска

На 30 ответимых тестовых вопросах RealWorld сравнили TF-IDF, BM25, Dense и Hybrid при K=5. Dense получил hit rate 96,7% и span recall 83,9%. BM25 — 76,7% и 57,8%. Hybrid получил recall 78,9%. Это результат на одном проекте и конкретной разметке. Модель ответа на этой стадии не оценивали.

### 6.2. Размер и границы фрагментов

Сравнили простые окна одинакового размера и фрагменты с границами AST. При пяти фрагментах окна дали recall 91,7%, AST с именами — 83,9%, но окна содержали больше текста. При ограничении примерно 2000 символами AST дал 88,3%, окна — 77,8%. Лимит выбрали после изучения результатов, а интервал разницы включает ноль. Вывод — объём контекста влияет на сравнение, общую победу AST эксперимент не доказывает.

### 6.3. Граф и поиск

На 30 вопросах RealWorld сравнили поиск по тексту и добавление соседей графа. Span recall изменился с 70,56% до 71,11%, hit rate снизился с 25/30 до 24/30. На отдельных вопросах граф помог, на одном вытеснил нужный фрагмент. Межсервисную точность на этой выборке не измеряли.

### 6.4. Архивная генерация

На 38 тестовых вопросах RealWorld выполнили 266 попыток в семи условиях, включая ответ без поиска и RAG с разными K. В 34 попытках возникла ошибка разбора JSON. Оценки содержательности готовились с помощью ИИ. Этот архив — отдельный эксперимент, его нельзя называть 200 новыми вопросами.

### 6.5. Классификаторы

На 200 вопросах с разделением по проектам логистическая регрессия дала balanced accuracy 77,4% для answerability и 74,8% для coverage. Простой порог Dense дал для coverage 63,1%. Это разница 11,7 процентного пункта. Контроль только по тексту вопроса получил 79,7% для answerability. Например, все 12 вопросов со словом `production` оказались отрицательными. Такая подсказка в формулировках — возможный перекос датасета.

### 6.6. RAG и строгий классификатор

Каждый из 200 вопросов один раз передали Qwen с Dense top-5. Затем на тех же ответах воспроизвели решения классификаторов, обученных без тестового проекта. Без фильтра показано 163 ответа, из них ИИ-оценщик отметил 99 неподтверждённых и 53 подтверждённых, ещё 11 неясны. При двух обязательных проверках осталось 62 ответа, из них 30 неподтверждённых, 29 подтверждённых и 3 неясны. Доля неподтверждённых среди показанных уменьшилась с 60,7% до 48,4%, но 24 подтверждённых ответа скрыты. Это предварительная оценка ИИ, а не измеренное человеком универсальное снижение галлюцинаций.

### 6.7. Проверки ответа сокомандника

Отдельный replay на 194 разобранных архивных RAG-ответах RealWorld изучал текстовые и grounding-проверки. После добавления grounding отказов на неответимых вопросах стало 9/46 вместо 5/46. Одновременно блокировались и частично правильные ответы. Это анализ старого архива, его показатели нельзя объединять с экспериментом на 200 вопросах. Скрипту нужна правильная локальная версия исходников для воспроизведения.

## 7. Вопросы профессора

**Это своя LLM?** Нет. Qwen и MiniLM — готовые модели. Мы обучали классификаторы и построили систему поиска, анализа кода и эксперименты.

**Почему не просто спросить ChatGPT?** Code MindAI показывает дерево, найденные статические связи и конкретные строки, а также оценивает признаки достаточности контекста. Эксперимента, доказывающего превосходство над ChatGPT или Copilot, пока нет.

**Как пять проектов использовались при обучении?** В каждом контрольном запуске один проект исключался из обучения. Затем для рабочего приложения модель переобучили на всех пяти. Веса Qwen и MiniLM при этом не менялись.

**Почему нельзя доверять классификатору полностью?** Он ошибается, а оценки не откалиброваны. Строгий фильтр может скрыть хороший ответ. Датасет мал, содержит возможные подсказки в вопросах и пока не проверен независимо людьми целиком.

**Что с участием ИИ?** Codex помогал реализовывать код, готовить разметку, выполнять эксперименты и оформлять материалы. Команда предложила направление проекта и должна указать проверяемый личный вклад каждого. Студенты отвечают за понимание представляемой работы.

**Что проверить перед защитой?** Трём участникам независимо оценить согласованные ответы в `output/review/Code_MindAI_Review.html`, скачать свои JSON и обсудить расхождения. Указать фактический вклад каждого. Проверить демо и уложиться в 10–12 минут.

---

# Code MindAI — defense study guide

Team members are Ibrakhim Razyyev, Mukhitdin Yerbolat and Narikbay Azamat. Record each person's actual contribution after confirmation. Codex assisted with implementation, annotation, experiments and defense materials. AI-assisted assessments and independent student assessments must be reported separately.

## 1. The project in one minute

Code MindAI helps developers explore a repository through a file tree, a static dependency map, source-linked explanations and questions. It combines code analysis, retrieval and a pretrained language model. It also estimates whether source evidence is available and sufficiently covered. We trained classifiers on search features. Qwen and MiniLM retained pretrained weights.

For example, a question about how `place_order` uses payments can lead retrieval to the `orders` code and, with graph search and a detected connection, to the related `payments` handler. The user opens the lines to inspect the request fields. The single-service classifier instead assesses that service's Dense results. A question about an absent Redis policy illustrates a possible refusal. Its prediction is not guaranteed to be correct.

## 2. What happens when a developer uses it

1. The developer starts FastAPI and enters a public GitHub URL. The map accepts up to eight repositories and host mappings.
2. The loader reads a pinned snapshot, filters files and builds a tree. It analyzes source without executing repository code.
3. Python AST identifies imports, functions, FastAPI routes and supported call patterns. HTTP methods, paths and configured hosts can link a caller to a route. Clicking an edge opens the underlying source. Dynamic and ambiguous relationships can be missing or incorrect.
4. Walkthrough follows discovered links. Change impact shows potential callers. Both rely on static analysis rather than runtime traces.
5. Source code is split into chunks carrying paths and line numbers. A retriever ranks them for the question. A connected LLM receives the question and retrieved evidence, then produces an answer with source labels. Users still need to inspect the cited lines.
6. Evidence check estimates repository answerability and coverage. Require evidence skips generation when either prediction is negative. The classifier applies to one selected repository and Dense top-five retrieval. The workspace GraphRAG path uses a separate graph-assisted search.

## 3. Retrieval and models

**Tokenization** splits text and identifiers into searchable terms.

**TF-IDF** weights terms by frequency in a chunk and rarity across chunks. Questions and chunks are compared as vectors. It is useful for exact terms and identifiers.

**BM25** is another lexical ranking method. It considers term rarity, term frequency and chunk length, with diminishing benefit from repeated words.

**MiniLM** is a pretrained encoder that turns questions and chunks into 384-dimensional embeddings. Semantically related text can have nearby vectors. Its weights were not trained on our five repositories.

**FAISS** searches those vectors. This implementation uses exact `IndexFlatIP` search on normalized embeddings. Inner product then equals cosine similarity. FAISS runs on CPU.

**Hybrid retrieval and RRF** combine BM25 and dense result rankings using reciprocal rank contributions. The study used the top 30 from each list and a constant of 60. Fusion can also displace a useful result.

**Qwen and Ollama** provide the pretrained generator and its local serving environment. The generator receives retrieved source and returns an answer with evidence labels. A valid citation does not prove each claim is supported.

**GraphRAG here** starts with lexical retrieval and can add connected graph neighbors. The graph gives navigable candidate relationships. Our RealWorld experiment did not establish a general retrieval advantage.

## 4. Annotation and training

Annotation means preparing reference labels. Each example contains a question, expected answer, answerability label and, where applicable, relevant source line ranges. Codex assisted with questions and source checking. Automated checks validate file availability and line bounds, while independent semantic review remains necessary.

The benchmark contains 200 questions from five open-source Python repositories. RealWorld contributes 50, Flask 38, Requests 38, Click 37 and Starlette 37. There are 130 answerable and 70 unanswerable questions. The repositories supply source and group the examples. Classifier inputs are features computed for each question and its search results.

The system extracts 16 features from Dense and BM25 scores, score gaps, term and symbol overlap, distinct files, and agreement between retrievers. Reference answers and repository identifiers are excluded from the classifier inputs.

The `answerable` target asks whether the snapshot contains the answer. The `covered` target asks whether the first five dense results overlap every annotated range. One matching line counts as overlap, so this target does not establish that the context is sufficient or that the generated answer is correct.

Logistic regression learns feature weights for a binary decision. Random Forest combines decision trees. The scores are not calibrated probabilities. During evaluation, one whole repository is held out while the other four support training and inner validation. This is repeated for all five repositories. The two deployed logistic models are then refitted on all 200 questions, so their predictions on those same questions are not independent test results. Qwen and MiniLM remain frozen.

## 5. Metrics

- **Top-K** is the number of highest-ranked chunks examined.
- **Hit rate** is the fraction of questions with at least one annotated range hit. Dense reached 29/30, or 96.7%, on the original RealWorld test. This is not answer accuracy.
- **Span recall** is the fraction of annotated ranges found, averaged over answerable questions. At K=5, Dense scored 83.9% and BM25 57.8% on those 30 questions.
- **MRR** averages the reciprocal rank of the first hit. A hit at rank one contributes 1, rank two contributes 1/2, and no hit contributes 0.
- **Precision** measures how many positive predictions are correct. **Recall** measures how many actual positives are found. **Specificity** measures how many actual negatives are rejected.
- **Balanced accuracy** averages sensitivity and specificity so both classes receive equal weight.
- **False positive** means an incorrect positive prediction. For coverage it is an unjustified prediction that all reference ranges were covered. **False negative** means an actual positive was rejected.
- **Unsupported share** is the fraction of displayed replies with at least one material claim unsupported by the excerpts shown to the generator. A claim could be true elsewhere in the repository.

## 6. Experiments and findings

1. **Retrieval comparison.** On 30 answerable RealWorld test questions at K=5, Dense reached 83.9% span recall, Hybrid 78.9% and BM25 57.8%. This concerns one repository and does not measure generated-answer accuracy.
2. **Chunking.** At five chunks, fixed windows reached 91.7% recall and AST chunks with symbols reached 83.9%, with fixed windows returning more text. Under an approximately 2,000-character budget, AST reached 88.3% and fixed windows 77.8%. The budget was selected after inspection and the uncertainty interval includes zero.
3. **Graph expansion.** On the same 30 RealWorld questions, span recall moved from 70.56% to 71.11%, while hits fell from 25/30 to 24/30. Some queries improved and another lost evidence. Cross-service accuracy was not measured here.
4. **Archived generation.** The earlier RealWorld study ran 266 attempts over 38 test questions and seven conditions. Thirty-four attempts failed JSON parsing. Content judgments were AI-assisted. This is separate from the later 200-question study.
5. **Classifiers.** On held-out projects, logistic regression achieved 77.4% balanced accuracy for answerability and 74.8% for coverage. A Dense threshold achieved 63.1% for coverage. Question text alone reached 79.7% on answerability, suggesting possible wording bias. All 12 questions containing `production` were negative.
6. **Paired RAG replay.** Qwen generated one Dense top-five response per question. Held-out classifier decisions were replayed on the same outputs. Baseline RAG displayed 163 replies, with 53 supported, 99 unsupported and 11 unclear under AI-assisted grading. Requiring both checks displayed 62 replies, with 29 supported, 30 unsupported and 3 unclear. Unsupported share among displayed replies fell from 60.7% to 48.4%, while 24 supported replies were hidden. Independent human review is pending.
7. **Teammate's reliability checks.** A separate replay of 194 parsed archived RealWorld RAG responses examined text and grounding checks. Unanswerable refusals rose from 5/46 to 9/46 after grounding, but some partly correct answers were also blocked. The replay requires the correct local source snapshot and should not be mixed with the 200-question results.

## 7. Questions for the defense

**Did we train an LLM?** No. Qwen and MiniLM were pretrained and frozen. We trained classifiers and built the retrieval, analysis and evaluation pipeline.

**Why use Code MindAI?** It provides source navigation, candidate dependency links and evidence estimates in one workflow. We have not established superiority over ChatGPT or GitHub Copilot.

**Were all five repositories used for training?** In each evaluation fold, one project was excluded from training and tuning. The final deployed classifier was then refitted on all five.

**Can the classifier be trusted completely?** No. It can reject correct answers or pass unsupported ones. The dataset is small, may contain wording bias, and needs independent human annotation review.

**How was AI used?** Codex assisted with implementation, annotations, experiments and materials. The team proposed the direction and should document each person's actual work and independent verification.

**What remains?** Independently review the same selected answers using `output/review/Code_MindAI_Review.html`, export separate JSON files, compare disagreements, record actual contributions and rehearse the demo within 10–12 minutes.

## Источники / Sources

- [Протокол классификаторов / Classifier study](answerability.md)
- [Сравнение RAG / Paired RAG study](paired_rag.md)
- [Поиск и граф / Retrieval and graph experiments](evaluation.md)
- [Разметка и настройки / Dataset and configuration](../results/answerability/manifest.json)
- [Результаты проверок / Reliability checks](../results/tables/checks_summary.csv)
- [Роли и раскрытие использования ИИ / Team and AI assistance](team_responsibilities.md)
