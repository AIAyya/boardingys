# BOARDLOG на общей ВМ в Яндекс Облаке

Инструкция для локального Codex на Windows. Уточните внешний IPv4, логин и путь к ключу у владельца или в его сообщении. Приватный ключ остаётся на ноутбуке. Не включайте его, данные входа и реальные значения переменных окружения в Git, вывод команд или отчёт.

Схема для временного доступа по IP

| Назначение | Адрес или имя |
|---|---|
| Существующий сайт Miniwork | `https://<IP>/` на порту 443 |
| BOARDLOG | `https://<IP>:8443/` через тот же Nginx |
| Gunicorn | `127.0.0.1:3100` на хосте, порт 3000 контейнера |
| Compose | проект `boardlog`, сеть `boardlog_default`, том `boardlog_boardlog-data` |
| Состояние | SQLite и случайный ключ Django под `/data` в томе |

Используйте **только** [deploy/compose.vm.yaml](deploy/compose.vm.yaml) для этой ВМ. Включены автозапуск, ограничение размера логов, HTTPS за прокси и отдельные имена cookies. Разные порты одного IP разделяют cookies браузера. Приложения должны быть взаимно доверенными. Для более строгой изоляции позже выделите BOARDLOG собственное имя хоста.

## 1. Проверьте доступ и ресурсы

В PowerShell из корня проверенного клона задайте переменные с фактическими значениями.

```powershell
$ip = '<публичный IPv4>'
$login = '<логин SSH>'
$key = '<путь к приватному ключу на ноутбуке>'
$target = "$login@$ip"
$sshOptions = @('-o','IdentitiesOnly=yes','-o','StrictHostKeyChecking=yes','-i',$key)
ssh @sshOptions $target 'id -un && sudo -n true'
curl.exe -fsS --connect-timeout 8 -o NUL -w '%{http_code}' "https://$ip/"
```

Проверьте код возврата каждой команды. Если компьютер ещё не знает хост, предварительно сверьте отпечаток ключа сервера с доверенным источником. При отказе SSH проверьте доступ с текущего внешнего IP ноутбука и правила TCP 22. Не открывайте SSH всему интернету. При необходимости используйте интерактивный sudo на ноутбуке.

На ВМ выполните проверки без изменения сервисов.

```bash
nproc
uptime
free -h
df -h /opt /var/lib/docker
sudo docker version
sudo docker compose version
sudo docker compose ls -a
sudo docker ps -a --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}'
sudo docker stats --no-stream
sudo docker volume ls
sudo docker network ls
sudo ss -ltnp
sudo systemctl is-active docker nginx
sudo systemctl is-enabled docker nginx
sudo nginx -t
sudo nginx -T 2>/dev/null | grep -E '^ *include .*(conf\.d|sites-enabled)|^ *listen '
```

Сравните доступные RAM, CPU и диск с нагрузкой Miniwork, учтите пиковые расходы сборки и миграций. При нехватке ресурсов остановитесь и сообщите измерения. При первой установке убедитесь, что оба порта 3100 и 8443, каталог `/opt/boardlog`, имена проекта, тома и сети свободны. Проверьте также Docker-публикации и правила локального файрвола. Не меняйте ресурсы ВМ, конфиги Miniwork или чужие контейнеры.

## 2. Передайте зафиксированную версию

В PowerShell проверьте исходники перед отправкой. Для архива используется только указанный список путей из коммита. На ВМ попадут код и ресурсы приложения без рабочего дерева, локальных данных, настроек Codex и зависимостей.

```powershell
$ErrorActionPreference = 'Stop'
if (git status --porcelain) { throw 'Use a clean checkout' }
$rev = git rev-parse --verify HEAD
if ($LASTEXITCODE -ne 0 -or $rev -notmatch '^[a-f0-9]{40}$') { throw 'Check Git HEAD' }
$paths = @('.dockerignore','Dockerfile','docker-entrypoint.py','requirements.txt','manage.py',
           'dashboard.py','accounts','config','journal','progression','trips','static','templates',
           'deploy/compose.vm.yaml','deploy/nginx.sh')
$files = git ls-tree -r --name-only $rev -- @paths
if ($LASTEXITCODE -ne 0 -or !$files -or ($files -match '(^|/)(\.env[^/]*|node_modules|__pycache__|id_rsa|id_ed25519)(/|$)|\.(pem|key|pfx|db|sqlite3?|pyc)$')) { throw 'Inspect archive contents' }
$bundle = Join-Path $env:TEMP ("boardlog-" + [guid]::NewGuid().ToString('N') + ".tar.gz")
git -c core.autocrlf=false archive --format=tar.gz --output=$bundle $rev -- @paths
if ($LASTEXITCODE -ne 0) { throw 'Archive failed' }
$stage = ssh @sshOptions $target 'umask 077; mktemp -d /tmp/boardlog.XXXXXXXXXXXX'
if ($LASTEXITCODE -ne 0 -or $stage -notmatch '^/tmp/boardlog\.[a-zA-Z0-9]{12}$') { throw 'Unexpected staging path' }
scp @sshOptions $bundle "${target}:$stage/app.tar.gz"
if ($LASTEXITCODE -ne 0) { throw 'Transfer failed' }
Write-Host "stage=$stage rev=$rev"
(Get-FileHash -Algorithm SHA256 $bundle).Hash
```

## 3. Проверьте TLS и запустите приложение

Дальше нужны Bash на сервере и права администратора. Войдите по SSH и выполните `sudo -i`. Подставьте значения из предыдущего шага и сверьте SHA-256 с выводом PowerShell. Используйте отдельную сессию для команд с `set -e`.

```bash
set -euo pipefail
umask 077
ip='<публичный IPv4>'
rev='<полный хеш коммита>'
stage='<каталог mktemp>'
sha256sum "$stage/app.tar.gz"
```

После сверки выполните следующие команды. При повторном деплое используйте существующий каталог только после проверки, что он принадлежит этой установке BOARDLOG. Перед обновлением сделайте резервную копию по разделу 6 в отдельной сессии.

```bash
[[ $rev =~ ^[0-9a-f]{40}$ ]]
base=/opt/boardlog
mkdir -p "$base/releases"
release=$(mktemp -d "$base/releases/$rev.XXXXXXXX")
cd "$release"
tar -xzf "$stage/app.tar.gz" --no-same-owner
bash deploy/nginx.sh "$ip" > "$release/boardlog.conf"
if [[ -e "$base/.env" || -L "$base/.env" ]]; then
    [[ -f "$base/.env" && ! -L "$base/.env" ]]
    grep -Fxq "BOARDLOG_IP=$ip" "$base/.env"
else
    printf 'BOARDLOG_IP=%s\n' "$ip" > "$base/.env"
fi
dc() { docker compose -p boardlog --env-file "$base/.env" -f "$release/deploy/compose.vm.yaml" "$@"; }
dc config --quiet
dc build web
```

[deploy/nginx.sh](deploy/nginx.sh) проверяет текущий сайт через loopback, доверенную цепочку и IP в сертификате, сверяет сертификат с конфигурацией Nginx и ищет автопродление Certbot. Он выводит проект отдельного сайта. Сертификаты и конфигурацию сервера скрипт не меняет. При ошибке выясните причину. Если есть предупреждение об автопродлении, проверьте реальное расписание и reload после продления, особенно для короткоживущего IP-сертификата. Не отключайте проверку TLS и не заменяйте действующий сертификат Miniwork.

Запустите собранный образ и проверьте состояние.

```bash
dc up -d --wait --wait-timeout 120 web
dc ps
dc exec -T web python manage.py check
dc exec -T web python manage.py migrate --check
dc exec -T web python manage.py shell -c "from django.db import connection; print(connection.cursor().execute('PRAGMA quick_check').fetchall())"
dc exec -T web python manage.py test accounts.tests.AccountTests.test_login_checks_origin_port_and_leaves_other_apps_cookies_alone
dc exec -T -e APP_ORIGIN=http://localhost:3000 web python manage.py test accounts.tests.AccountTests.test_registration_assessment_and_return_to_invitation
curl -fsS http://127.0.0.1:3100/healthz/
```

Ожидаются `healthy`, `ok` и успешные тесты на временной БД. Для второго теста HTTP задан только процессу тестирования, поскольку тестовый клиент имитирует локальные HTTP-запросы. Контейнер создаёт секрет Django при первом старте с правами 0600. Не генерируйте его заново при обновлении.

## 4. Подключите общий Nginx

Убедитесь, что в блоке `http` есть `include /etc/nginx/conf.d/*.conf`. При другой структуре используйте существующий механизм подключения сайтов. Проверьте сгенерированный файл и отсутствие конфликтов. Только при первой установке создайте новый файл без перезаписи существующих. При обновлении сравните через `cmp` и пропустите этот блок, если конфигурация совпадает. Различия изучите отдельно.

```bash
site=/etc/nginx/conf.d/boardlog.conf
test ! -e "$site" && test ! -L "$site" || exit 1
ln -sT "$release/boardlog.conf" "$site"
if ! nginx -t || ! systemctl reload nginx; then
    if [[ $(readlink "$site") == "$release/boardlog.conf" ]]; then unlink "$site"; fi
    nginx -t && systemctl reload nginx
    exit 1
fi
```

Не удаляйте каталог релиза, на который ссылается Nginx. Передача `Host` вместе с портом нужна для CSRF. Приложение использует WSGI, WebSocket ему не требуется.

```bash
curl -fsS --noproxy "$ip" --connect-to "$ip:8443:127.0.0.1:8443" "https://$ip:8443/healthz/"
curl -fsS --noproxy "$ip" --connect-to "$ip:8443:127.0.0.1:8443" "https://$ip:8443/accounts/login/" | grep 'Вход в Boardlog' >/dev/null
curl -fsS --noproxy "$ip" --connect-to "$ip:443:127.0.0.1:443" -o /dev/null -w '%{http_code}\n' "https://$ip/"
if [[ -e "$base/current" || -L "$base/current" ]]; then
    [[ -L "$base/current" && $(readlink "$base/current") == "$base/releases/"* ]]
fi
ln -sfnT "$release" "$base/current"
dc logs --tail 60 web
docker stats --no-stream "$(dc ps -q web)"
free -h
df -h /opt
```

## 5. Проверьте с ноутбука

```powershell
curl.exe -fsS --connect-timeout 8 "https://${ip}:8443/healthz/"
curl.exe -fsS --connect-timeout 8 -o NUL -w '%{http_code}' "https://$ip/"
```

Если изнутри ВМ всё работает, а с ноутбука соединение зависает, проверьте локальный файрвол ВМ и правила Yandex Cloud. В консоли откройте **Compute Cloud → Виртуальные машины → нужная ВМ → Сеть → сетевой интерфейс → назначенная группа безопасности**. В её настройках выберите **Изменить → Входящий трафик → Добавить правило**. Протокол TCP, порт 8443, источник CIDR, внешний IPv4 ноутбука с маской `/32`. Сохраните правило и группу. Учитывайте остальные ВМ, если они используют ту же группу. Устройства из другой сети потребуют отдельных разрешённых адресов. Доступ со всего интернета через `0.0.0.0/0` открывайте только по явной просьбе владельца. Порты 22, 443 и 3100 оставьте без изменений.

В браузере проверьте стартовую страницу, регистрацию, анкету Бадди, выход и повторный вход по логину и паролю. При первой установке перезапустите только `web`, дождитесь `healthy` и убедитесь, что профиль сохранился. Проверьте Miniwork ещё раз. Микрофон требует HTTPS, разрешения браузера и поддержки распознавания речи. На IP поддержка WebAuthn ограничена. При смене хоста потребуется повторная регистрация ключей доступа.

## 6. Обслуживание

На ВМ под `sudo -i` задайте функцию в новой сессии.

```bash
base=/opt/boardlog
dc() { docker compose -p boardlog --env-file "$base/.env" -f "$base/current/deploy/compose.vm.yaml" "$@"; }
dc ps
dc logs --tail 100 -f web
```

После выхода из просмотра логов через Ctrl+C при необходимости перезапустите только BOARDLOG.

```bash
dc restart web
dc up -d --wait --wait-timeout 120 web
docker stats --no-stream "$(dc ps -q web)"
```

Перед обновлением сделайте защищённую резервную копию SQLite и ключа на ВМ. Проверьте место заранее. Доступ к архиву равнозначен доступу к данным приложения.

```bash
set -euo pipefail
umask 077
mkdir -p "$base/backups"
backup=$(mktemp -d "$base/backups/backup.XXXXXXXX")
dc exec -T web python -c '
import sqlite3, sys, tempfile
with tempfile.TemporaryDirectory() as tmp:
    source = sqlite3.connect("file:/data/boardingys.sqlite3?mode=ro", uri=True)
    target = sqlite3.connect(tmp + "/copy.db")
    source.backup(target)
    target.close()
    with open(tmp + "/copy.db", "rb") as copy:
        import shutil
        shutil.copyfileobj(copy, sys.stdout.buffer)
' > "$backup/boardingys.sqlite3"
docker cp "$(dc ps -q web):/data/.django-secret-key" "$backup/.django-secret-key"
test -s "$backup/boardingys.sqlite3"
test -s "$backup/.django-secret-key"
```

Для обновления выполните `git pull --ff-only` в проверенной ветке на ноутбуке, повторите упаковку и запуск нового релиза из разделов 2–4 с тем же IP, проектом и томом. Сохраняйте предыдущий релиз и резервную копию. При ошибках проверьте совместимость схемы до отката. Не восстанавливайте старую БД поверх новых данных без согласования. Не применяйте `down -v`, `docker system prune` или команды остановки других приложений.

В отчёте укажите проверенные внешние адреса, вход, состояние сертификата, результаты перезапуска и проверки Miniwork, свободные RAM и диск, CPU и память контейнера. Если какая-то проверка невозможна, укажите её явно.
