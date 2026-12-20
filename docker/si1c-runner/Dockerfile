# Durable recipe: self-hosted GitHub Actions runner `si1c-docker` (container `si1c-ci`).
#
# Кто/когда/что/почему/основание — агент №1 (Windows), 26.11.2026:
#   задача Lavren73/SI-MCP#640 §5 «закрепить в образе»; правило #40 (кто/когда/что/почему/основание);
#   O-22 — только PR, не мержить.
#   Почему: до этого рецепта образ `si1c-runner:local` существовал только как КОНТЕЙНЕР с ручными
#   правками (docker commit после сборки 2026-11-10). Пересоздание контейнера теряло jdk17, maven,
#   шимы в /usr/local/bin и gh. Теперь всё это воспроизводится из текста.
#
# Состав снят С ЖИВОГО контейнера 26.11.2026 — [ИЗМЕРЕНО] (docker history + инвентарь):
#   Ubuntu 22.04.5 · python 3.10.12 · python3-pytest 6.2.5 · python3-pip 22.0.2 ·
#   build-essential 12.9ubuntu3 · xvfb 2:21.1.4 · libwebkit2gtk-4.0-37 2.50.4
#   Temurin JDK 17.0.21.1 (/home/runner/jdk17, 319M) · Maven 3.9.9 (/home/runner/maven, 11M)
#   /opt/apache-maven-3.9.9 -> /home/runner/maven (жёстко ждёт «сервер-тесты.yml»)
#   gh 2.106.0 (/usr/local/bin/gh — доустановлен в проходе №1, §3)
#   actions-runner 2.338.2 (agentName si1c-docker, agentId 22; _work ~5.6G)
#   /opt/si-edt 7.6G (EDT 2026.2 + Axiom JDK 25) · /opt/1cv8 2.7G (1С 8.3.27.2342)
#   /home/runner/.m2 1.3G — кэш, в образ НЕ входит (регенерируется первым прогоном)
#
# [НЕ ПРОВЕРЕНО]: образ по этому рецепту ещё НЕ собирался. Для сборки в контексте нужны
#   edt.tar.gz (~3.8G) и platform.zip (~1.6G) — они лежат в живом контейнере, но НЕ в git.
#   Забрать их ДО чистки контейнера: см. README.md, раздел «Забрать архивы ПЕРЕД чисткой».
#
# Сборка:
#   cd docker/si1c-runner && docker build -t si1c-runner:local .
#
# Пины и checksums — агент №13, 20.12.2026 (перенос блокеров статического ревью №14
# от 01.12.2026, задача Lavren73/SI-MCP#640, вердикт A1-0548):
#   (1) JDK зафиксирована на эталонной 17.0.21.1+2 (плавающий latest/17 убран);
#   (2) base-image закреплён digest'ом, все apt-пакеты слоя 1 — точными deb-версиями;
#   (3) у всех скачиваемых артефактов проверяется sha256/sha512;
#   (4) installdependencies.sh заменён теми же пакетами из пинованного слоя 1
#       (скрипт ставит libkrb5-3 zlib1g liblttng-ust* libssl* libicu* libcurl* libxml2*
#       libunwind8 — весь набор уже в слое 1; сам скрипт был непинованным apt-источником).
#   Версии пинов сняты с архива Ubuntu 20.12.2026 и совпадают с эталоном #640 §1
#   (webkит→webkit 2.50.4, pytest 6.2.5, pip 22.0.2, xvfb 2:21.1.4, build-essential 12.9ubuntu3).
#   Обновлять пины осознанно: если Ubuntu удалит старый deb из -updates/-security,
#   сборка упадёт громко — это и есть защита от немого дрейфа.

FROM ubuntu:22.04@sha256:f8094bc50f643efc04935a4bc01e4050c7e117cfaefc6653c8215aa876f7762f

# Версии зафиксированы по замеру; менять осознанно — от них зависят эталоны CI.
ARG RUNNER_VERSION=2.338.2
ARG MAVEN_VERSION=3.9.9
ARG GH_VERSION=2.106.0

ENV DEBIAN_FRONTEND=noninteractive

# ── Слой 1: базовые пакеты (пины deb-версий) ─────────────────────────────────────────────
# Первая часть списка — ровно тот apt-слой, что виден в `docker history si1c-runner:local`.
# python3-pytest / python3-pip / build-essential доустановлены позже руками (§1 задачи #640),
# поэтому здесь они в том же слое — так дешевле и воспроизводимо.
# Версии зафиксированы `=` (сняты с архива Ubuntu jammy/jammy-updates/jammy-security
# 20.12.2026; pocket указан в комментарии строки). Снимок фактически установленных версий
# пишется в /etc/si1c-runner-versions.txt — мерка сверки с эталоном #640 §1.
RUN apt-get update && apt-get install -y --no-install-recommends \
      ca-certificates=20261130ubuntu0.22.04.1 \
      curl=7.81.0-1ubuntu1.32 \
      git=1:2.34.1-1ubuntu1.20 \
      tar=1.34+dfsg-1ubuntu0.1.22.04.7 \
      gzip=1.10-4ubuntu4.2 \
      unzip=6.0-26ubuntu3.2 \
      python3=3.10.6-1~22.04.1 \
      gosu=1.14-1ubuntu0.1 \
      procps=2:3.3.17-6ubuntu2.1 \
      python3-pip=22.0.2+dfsg-1ubuntu0.7 \
      python3-pytest=6.2.5-1ubuntu2 \
      build-essential=12.9ubuntu3 \
      libicu70=70.1-2ubuntu1.2 \
      libssl3=3.0.2-0ubuntu1.31 \
      libkrb5-3=1.19.2-2ubuntu0.12 \
      zlib1g=1:1.2.11.dfsg-2ubuntu9.2 \
      liblttng-ust1=2.13.1-1ubuntu1 \
      libxml2=2.9.13+dfsg-1ubuntu0.14 \
      libunwind8=1.3.2-2build2.1 \
      libcurl4=7.81.0-1ubuntu1.32 \
      libgtk-3-0=3.24.33-1ubuntu2.2 \
      libwebkit2gtk-4.0-37=2.50.4-0ubuntu0.22.04.1 \
      libglu1-mesa=9.0.2-1 \
      libnss3=2:3.98-0ubuntu0.22.04.5 \
      libxss1=1:1.2.3-1build2 \
      libasound2=1.2.6.1-1ubuntu1.4 \
      libgbm1=23.2.1-1ubuntu3.1~22.04.4 \
      libsecret-1-0=0.20.5-2 \
      xvfb=2:21.1.4-2ubuntu1.7~22.04.16 \
      xauth=1:1.1-1build2 \
      x11vnc=0.9.16-8 \
      fluxbox=1.3.5-2.1 \
      dbus-x11=1.12.20-2ubuntu4.3 \
      fonts-dejavu-core=2.37-2build1 \
 && rm -rf /var/lib/apt/lists/* \
 && useradd -m -s /bin/bash runner \
 && { dpkg-query -W -f='${Package}=${Version}\n' > /etc/si1c-runner-versions.txt; }

# ── Слой 2: Temurin JDK 17.0.21.1+2 (эталон CI, Tycho release=17) ────────────────────────
# Зафиксировано на точной версии эталона #640 §1 (17.0.21.1) — версионный URL вместо
# плавающего latest/17/ga (блокер ревью №14 от 01.12.2026), + sha256 из артефакта Adoptium.
# Ставить именно 17, не 25: Tycho/OSGi-сборка SI-MCP собрана под JavaSE-17.
RUN curl -fsSL -o /tmp/jdk.tgz \
      "https://api.adoptium.net/v3/binary/version/jdk-17.0.21.1%2B2/linux/x64/jdk/hotspot/normal/eclipse" \
 && echo "0b0ac5eab6db6abaec68c9913bcddb31321e5da411c45073d520d9c125e6f7b4  /tmp/jdk.tgz" | sha256sum -c - \
 && mkdir -p /home/runner/jdk17 \
 && tar xzf /tmp/jdk.tgz -C /home/runner/jdk17 --strip-components=1 \
 && rm -f /tmp/jdk.tgz \
 && chown -R runner:runner /home/runner/jdk17

# ── Слой 3: Maven 3.9.9 + путь /opt/apache-maven-3.9.9 ───────────────────────────────────
# Не косметика: workflow `сервер-тесты.yml` жёстко вызывает /opt/apache-maven-3.9.9/bin/mvn.
RUN curl -fsSL -o /tmp/mvn.tgz \
      "https://archive.apache.org/dist/maven/maven-3/${MAVEN_VERSION}/binaries/apache-maven-${MAVEN_VERSION}-bin.tar.gz" \
 && echo "a555254d6b53d267965a3404ecb14e53c3827c09c3b94b5678835887ab404556bfaf78dcfe03ba76fa2508649dca8531c74bca4d5846513522404d48e8c4ac8b  /tmp/mvn.tgz" | sha512sum -c - \
 && mkdir -p /home/runner/maven \
 && tar xzf /tmp/mvn.tgz -C /home/runner/maven --strip-components=1 \
 && rm -f /tmp/mvn.tgz \
 && ln -sfn /home/runner/maven /opt/apache-maven-3.9.9 \
 && chown -R runner:runner /home/runner/maven

# ── Слой 4: gh CLI ───────────────────────────────────────────────────────────────────────
# Нужен релизному `снимок.yml` (`gh release`); на живом раннере отсутствовал (§3).
RUN curl -fsSL -o /tmp/gh.tgz \
      "https://github.com/cli/cli/releases/download/v${GH_VERSION}/gh_${GH_VERSION}_linux_amd64.tar.gz" \
 && echo "a476449fa9625413c54a3734eded62e9e480e49f421ff08e7f3b3879c059a033  /tmp/gh.tgz" | sha256sum -c - \
 && tar xzf /tmp/gh.tgz -C /tmp \
 && install -m 0755 "/tmp/gh_${GH_VERSION}_linux_amd64/bin/gh" /usr/local/bin/gh \
 && rm -rf "/tmp/gh_${GH_VERSION}_linux_amd64" /tmp/gh.tgz

# ── Слой 5: шимы /usr/local/bin (то же содержимое, что на живом раннере) ─────────────────
COPY bin/mvn      /usr/local/bin/mvn
COPY bin/pytest   /usr/local/bin/pytest
RUN chmod 0755 /usr/local/bin/mvn /usr/local/bin/pytest \
 && ln -sfn /home/runner/jdk17/bin/java  /usr/local/bin/java \
 && ln -sfn /home/runner/jdk17/bin/javac /usr/local/bin/javac \
 && ln -sfn /usr/bin/pip3               /usr/local/bin/pip3

# ── Слой 6: actions-runner 2.338.2 ───────────────────────────────────────────────────────
# Регистрация (.runner/.credentials) в образ НЕ входит — это секрет. Она монтируется из хоста,
# см. README.md. Без неё entrypoint уходит в `sleep infinity` (тот же контракт, что у текущего образа).
# installdependencies.sh НЕ вызываем: он ставит непинованные apt-пакеты (блокер ревью №14 от
# 01.12.2026), а весь его набор (libkrb5-3 zlib1g liblttng-ust* libssl* libicu* libcurl* libxml2*
# libunwind8) уже стоит пинованными версиями в слое 1.
RUN mkdir -p /home/runner/actions-runner \
 && curl -fsSL -o /tmp/runner.tgz \
      "https://github.com/actions/runner/releases/download/v${RUNNER_VERSION}/actions-runner-linux-x64-${RUNNER_VERSION}.tar.gz" \
 && echo "baebf204307bac6193480852732f0aba2ae97b6c5597c244f4d5558390147c40  /tmp/runner.tgz" | sha256sum -c - \
 && tar xzf /tmp/runner.tgz -C /home/runner/actions-runner \
 && rm -f /tmp/runner.tgz \
 && chown -R runner:runner /home/runner/actions-runner

# ── Слой 7: 1С:EDT и платформа (большие/лицензионные — только из локального контекста) ────
# В контейнере лежат УСТАНОВЛЕННЫЕ деревья, а не установщики: /opt/si-edt (components, products,
# common) и /opt/1cv8 (conf, x86_64). Замер 26.11.2026: то, что осталось в /home/runner от сборки
# (edt.tar.gz, platform.zip), — это ОФФЛАЙН-УСТАНОВЩИКИ (.dar/.car и setup-full-*.run), а не готовые
# каталоги; поэтому в образ кладём снимки установленных деревьев, а не установщики — так сборка
# детерминирована и не зависит от недокументированных ключей .run.
# Архивы НЕ в git (.gitignore), снимаются с живого контейнера ДО его чистки — см. README.md.
#   si-edt.tar.gz = содержимое /opt/si-edt     · 1cv8.tar.gz = содержимое /opt/1cv8
ADD si-edt.tar.gz /opt/si-edt/
ADD 1cv8.tar.gz   /opt/1cv8/
RUN chmod -R a+rX /opt/si-edt /opt/1cv8

# ── Слой 8: точка входа ──────────────────────────────────────────────────────────────────
COPY bin/si1c-entrypoint /usr/local/bin/si1c-entrypoint
RUN chmod 0755 /usr/local/bin/si1c-entrypoint

ENTRYPOINT ["/usr/local/bin/si1c-entrypoint"]
CMD ["/bin/bash"]