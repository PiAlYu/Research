# Воспроизведение

## Таблицы и графики из чистого клона

Нужны Git и Python 3.12. Из корня репозитория:

```bash
git clone https://github.com/PiAlYu/Research.git
cd Research
python -m pip install -r requirements.txt
python polus/diagnostics/verify_data.py
python polus/plotting/plot.py
python polus/plotting/plot_publication.py
```

В Windows вместо `python` можно использовать `py -3`. Подключение к кластеру
и компиляторы POWER8 для построения графиков не нужны.

Первый скрипт проверяет контрольные суммы и числа строк опубликованного
снимка. Второй строит полные графики всех операций и пересчитывает
`polus/data/summary`. Третий строит устойчивый график Scale для обзора и
диагностические графики шести повторов perf. Все графики сохраняются в PNG.
В [GitHub Actions](../.github/workflows/reproduce.yml) выполняются те же команды.

Текущая публикация содержит исходные таблицы и готовые отчёты.
Генераторы презентаций и файлов Word в неё не включены.

## Новые измерения на «Полюсе» через WSL

Нужны доступ к «Полюсу», GCC 9.3.1 и IBM XL C/C++ 13.1.6, OpenMP, Python 3,
`numactl`, `perf`, `objdump` и планировщик LSF. Скрипт запуска совместим с
Python 3.4 вычислительного узла. Скрипты построения графиков выполняются локально.

Замените `YOUR_LOGIN` своей учётной записью. Во всех командах подключения
и передачи файлов указан ключ:

```bash
REMOTE=YOUR_LOGIN@polus.cs.msu.ru
KEY="$HOME/.ssh/id_rsa_hpc"
ssh -i "$KEY" -o IdentitiesOnly=yes "$REMOTE" 'mkdir -p ~/stream-research/lsf ~/stream-research/diagnostics ~/stream-research/data/published'
scp -i "$KEY" -o IdentitiesOnly=yes polus/run.py polus/profiles.py polus/stream.cpp "$REMOTE:~/stream-research/"
scp -i "$KEY" -o IdentitiesOnly=yes polus/lsf/*.lsf polus/lsf/enable_gcc.sh "$REMOTE:~/stream-research/lsf/"
scp -i "$KEY" -o IdentitiesOnly=yes polus/diagnostics/check_affinity.cpp polus/diagnostics/run_checks.py "$REMOTE:~/stream-research/diagnostics/"
scp -r -i "$KEY" -o IdentitiesOnly=yes polus/data/published/compilation "$REMOTE:~/stream-research/data/published/"
ssh -i "$KEY" -o IdentitiesOnly=yes "$REMOTE"
```

На «Полюсе», каждую строку отдельно:

```bash
cd ~/stream-research
sed -i 's/\r$//' run.py profiles.py stream.cpp diagnostics/*.py diagnostics/*.cpp lsf/*.lsf lsf/enable_gcc.sh
chmod +x data/published/compilation/gcc/stream data/published/compilation/xl/stream
source lsf/enable_gcc.sh
g++ --version
```

В `enable_gcc.sh` по умолчанию используется прежняя копия toolset в
`~/stream-polus-gcc/gcc9`. Она должна существовать на вычислительном узле.
Для другого размещения перед подключением задайте `export GCC_ROOT=/path/to/gcc9`.
Проверка версии на входном узле не подтверждает доступность пути на вычислительном.
Системный старый GCC не соответствует опубликованной сборке.

В LSF-файлах указан использованный узел `polus-c4-ib.bmc.hpc.cs.msu.ru`,
20 слотов, один хост и исключительное выделение. При смене кластера нужно
изменить параметры планировщика и профили логических процессоров.

### Полная серия

```bash
unset STREAM_PROFILE_INDEX
bsub < lsf/run_gcc.lsf
unset STREAM_PROFILE_INDEX
bsub < lsf/run_xl.lsf
bjobs -a
```

Каждый старт создаёт цепочку из 49 последовательных профильных заданий,
индексы 0–48. **Это не короткая проверка:** два компилятора дают 98 заданий
и 70 560 запусков программы; выполнение занимает несколько суток плюс очередь.
Внутри одного профиля 40 размеров × 2 политики × 3 повтора × 3 режима = 720 процессов.
Завершённый профиль помечается `manifest.json` со `status=complete`.

### Контрольный опыт perf и привязки

```bash
bsub < lsf/check_runtime.lsf
bjobs -a
```

Это одно самостоятельное задание, без цепочки. Оно использует две
опубликованные бинарные сборки для сравнения скоростей и трассировки,
отдельно компилирует диагностическую программу проверки привязки.
Необходим также `strace`. Результат — `data/perf_experiments/run_JOBID`.
Завершение подтверждается `complete.json` и статусом DONE в LSF.
Скорости под strace для сравнения производительности не используются.

## Скачивание и обновление снимка

На «Полюсе», из `~/stream-research`:

```bash
find data/campaigns -name manifest.json -printf '%p\n%h/measurements.csv\n%h/counters.csv\n%h/compilation\n' > "$HOME/stream_completed.list"
tar -czf "$HOME/stream_completed.tar.gz" -T "$HOME/stream_completed.list"
```

Нужно дождаться завершения tar и возврата приглашения оболочки.
В WSL из каталога репозитория:

```bash
scp -i "$KEY" -o IdentitiesOnly=yes "$REMOTE:~/stream_completed.tar.gz" ./stream_completed.tar.gz
tar -xzf stream_completed.tar.gz -C polus
python3 polus/diagnostics/export_data.py
python3 polus/diagnostics/verify_data.py
python3 polus/plotting/plot.py
python3 polus/plotting/plot_publication.py
```

Экспорт текущей публикации также ожидает скачанный контрольный опыт
`run_1625038` и две исходные сборки `run_1618407` и `run_1618415`.
При создании новой публикации нужно обновить эти явно указанные идентификаторы
и её версию в `export_data.py`; сохранённый снимок не заменяется автоматически.

## Локальная версия Windows

`my_stream` и `official_stream` содержат отдельные версии собственной и
официальной реализации. Нужны Visual Studio с C++, OpenMP и процессор с AVX2.
Перед запуском проверьте `VCVARS` и список CPU в соответствующем `run.py`:
они заданы для исходного компьютера и не являются универсальными.

```powershell
py -3 my_stream/run.py
py -3 official_stream/run.py
py -3 plot.py
```

Полученные на другом компьютере скорости не следует смешивать с результатами
POWER8. Оригинальные уведомления и условия STREAM сохранены в исходниках.
