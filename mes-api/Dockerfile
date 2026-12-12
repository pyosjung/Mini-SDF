FROM eclipse-temurin:21-jdk AS build
WORKDIR /src
COPY gradlew settings.gradle build.gradle ./
COPY gradle gradle
# 의존성만 먼저 받아 layer cache에 둔다 (code만 바뀌면 다시 받지 않음)
RUN ./gradlew --no-daemon -q dependencies > /dev/null
COPY src src
# test는 CI와 로컬 ./gradlew test에서 돈다 (Docker 안에는 Testcontainers용 Docker가 없다)
RUN ./gradlew --no-daemon -q bootJar

FROM eclipse-temurin:21-jre
WORKDIR /app
COPY --from=build /src/build/libs/mes-api.jar app.jar
ENV TZ=UTC
EXPOSE 8080
ENTRYPOINT ["java", "-jar", "app.jar"]
