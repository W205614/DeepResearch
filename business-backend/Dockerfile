FROM maven:3.9.11-eclipse-temurin-21 AS build
WORKDIR /workspace
COPY business-backend/pom.xml .
COPY business-backend/src src
COPY business-backend/maven-container-settings.xml /tmp/maven-container-settings.xml
RUN (sha256sum pom.xml; find src/main -type f -print0 | sort -z | xargs -0 sha256sum) > /workspace/source-fingerprint.txt
RUN --mount=type=cache,target=/root/.m2 \
    for attempt in 1 2 3; do \
      mvn -B -Dmaven.artifact.threads=2 --strict-checksums --settings /tmp/maven-container-settings.xml -DskipTests -Dmaven.wagon.http.retryHandler.count=5 package && exit 0; \
      find /root/.m2 -name '*.lastUpdated' -delete; \
      sleep $((attempt * 3)); \
    done; exit 1

# The prior release carries exact upstream and statically linked dependency sources.
FROM ghcr.io/wangjinyangx/deepresearch-backend@sha256:fe346ee5898f918e94de0a4aa6ea7e0935966bf7c6af8478dc17c65b2d89bdf8 AS retained-busybox

FROM alpine:3.24.3@sha256:be2656061b536c1883c4034790e21d0a09c5aaaf51968b89368a3c0371ea2c9a AS backend-busybox-fix
RUN apk add --no-cache build-base linux-headers openssl-dev pkgconf python3 utmps-dev utmps-static skalibs-dev skalibs-static
COPY --from=retained-busybox /usr/share/deepresearch/backend-busybox/corresponding-source/*.tar.* /recipe/
COPY --from=retained-busybox /usr/share/deepresearch/backend-busybox/licenses/ /out/licenses/
COPY deployment/vendors/grafana-20261110/busybox/ /recipe/
COPY deployment/vendors/backend-busybox-r34/ /recipe/r34/
RUN --network=none sh /recipe/r34/build.sh
COPY business-backend/runtime/backend_busybox_benign.py /backend_busybox_benign.py
RUN --network=none python3 /backend_busybox_benign.py > /out/metadata/backend-benign-regression.json
COPY business-backend/Dockerfile /out/corresponding-source/backend-integration/Dockerfile
COPY business-backend/maven-container-settings.xml /out/corresponding-source/backend-integration/maven-container-settings.xml
COPY business-backend/runtime/backend_busybox_benign.py /out/corresponding-source/backend-integration/backend_busybox_benign.py

FROM alpine:3.24.3 AS temurin-tools
RUN for attempt in 1 2 3; do \
      apk add --no-cache ca-certificates curl gnupg tar libstdc++ zlib && exit 0; \
      sleep "$attempt"; \
    done; exit 1

FROM temurin-tools AS temurin-assets
# A local build context can supply the same four files when the builder cannot reach GitHub.
RUN curl --fail --location --connect-timeout 20 --max-time 180 --retry 2 --retry-max-time 180 --retry-all-errors --header 'Accept: application/octet-stream' https://github.com/adoptium/temurin21-binaries/releases/download/jdk-21.0.13.1%2B2/OpenJDK21U-jre_x64_alpine-linux_hotspot_21.0.13.1_2.tar.gz --output /jre.tar.gz
RUN curl --fail --location --connect-timeout 20 --max-time 180 --retry 2 --retry-max-time 180 --retry-all-errors --header 'Accept: application/octet-stream' https://github.com/adoptium/temurin21-binaries/releases/download/jdk-21.0.13.1%2B2/OpenJDK21U-jre_x64_alpine-linux_hotspot_21.0.13.1_2.tar.gz.sig --output /jre.tar.gz.sig
RUN curl --fail --location --connect-timeout 20 --max-time 180 --retry 2 --retry-max-time 180 --retry-all-errors --header 'Accept: application/octet-stream' https://github.com/adoptium/temurin21-binaries/releases/download/jdk-21.0.13.1%2B2/OpenJDK21U-sbom_x64_alpine-linux_hotspot_21.0.13.1_2.json --output /temurin-sbom.json
RUN curl --fail --location --connect-timeout 20 --max-time 180 --retry 2 --retry-max-time 180 --retry-all-errors --header 'Accept: application/octet-stream' https://github.com/adoptium/temurin21-binaries/releases/download/jdk-21.0.13.1%2B2/OpenJDK21U-sbom_x64_alpine-linux_hotspot_21.0.13.1_2.json.sig --output /temurin-sbom.json.sig

FROM temurin-tools AS jre-security-update
COPY business-backend/runtime/adoptium-public.asc /tmp/adoptium-public.asc
COPY --from=temurin-assets /jre.tar.gz /jre.tar.gz.sig /temurin-sbom.json /temurin-sbom.json.sig /tmp/
RUN set -eu; \
    echo 'a46d5d3ab75c3c86dddf1bfd2957a067a24b1c6b2d2ed2bc69294bf970c5160b  /tmp/adoptium-public.asc' | sha256sum -c -; \
    echo 'd73c449baf36d2a6fc252dfe34232109f7323917755836951eea20c21c8881f9  /tmp/jre.tar.gz.sig' | sha256sum -c -; \
    echo '7a21d29a455756e5b7427a4f6f53944884e719c2e7f47d3076f44676b80dcb34  /tmp/temurin-sbom.json.sig' | sha256sum -c -; \
    gpg --batch --import /tmp/adoptium-public.asc; \
    gpg --batch --with-colons --fingerprint | grep -F ':3B04D753C9050D9A5D343F39843C48A565F8F04B:'; \
    echo '72835f41a468ae949fc058f8ec6a73d303ca3e5ea165621e08aacb36bb537bba  /tmp/jre.tar.gz' | sha256sum -c -; \
    gpg --batch --verify /tmp/jre.tar.gz.sig /tmp/jre.tar.gz; \
    echo '8bb99c7be70225217f2e7b72e92aed1f36bc047f05796cb48353ade727fa7078  /tmp/temurin-sbom.json' | sha256sum -c -; \
    gpg --batch --verify /tmp/temurin-sbom.json.sig /tmp/temurin-sbom.json; \
    mkdir -p /opt/verified-java; \
    tar -xzf /tmp/jre.tar.gz -C /opt/verified-java --strip-components=1; \
    /opt/verified-java/bin/java --version

FROM eclipse-temurin:21-jre-alpine@sha256:b48e02e0ea88d7bfb305335df94923bdef394905f4147dccd52e873cf17b1088
# Java uses JSSE. Keep the signed CA bundle without native TLS and package-management tools.
RUN apk add --no-cache --upgrade 'busybox=1.37.0-r34' 'busybox-binsh=1.37.0-r34' 'libexpat>=2.10.0-r0' 'brotli-libs>=1.2.1-r0' 'zlib=1.4-r0' \
      'libfontenc>=1.1.10-r0' ca-certificates-bundle \
    && apk del --no-network gnupg coreutils apk-tools ssl_client openssl libapk libssl3 libcrypto3 ca-certificates \
    && test -r /etc/ssl/certs/ca-certificates.crt \
    && rm -rf /opt/java/openjdk \
    && addgroup -S app && adduser -S -G app app
COPY --from=jre-security-update /opt/verified-java /opt/java/openjdk
COPY --from=jre-security-update /tmp/temurin-sbom.json /opt/java/temurin-sbom.json
COPY --from=backend-busybox-fix /out/busybox /bin/busybox
COPY --from=backend-busybox-fix /out/metadata/ /usr/share/deepresearch/backend-busybox/metadata/
COPY --from=backend-busybox-fix /out/licenses/ /usr/share/deepresearch/backend-busybox/licenses/
COPY --from=backend-busybox-fix /out/corresponding-source/ /usr/share/deepresearch/backend-busybox/corresponding-source/
WORKDIR /app
COPY --from=build /workspace/target/business-backend-0.1.0.jar app.jar
COPY --from=build /workspace/source-fingerprint.txt /app/source-fingerprint.txt
USER app
EXPOSE 8080
ENTRYPOINT ["java", "-XX:MaxRAMPercentage=75", "-jar", "/app/app.jar"]
