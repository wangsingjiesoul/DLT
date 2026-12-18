FROM maven:3.9-eclipse-temurin-21 AS build
WORKDIR /src
COPY backend/pom.xml ./pom.xml
RUN mvn -q dependency:go-offline
COPY backend/src ./src
RUN mvn -q -DskipTests package

FROM eclipse-temurin:21-jre
WORKDIR /app
RUN groupadd --gid 10002 fluxword && useradd --uid 10002 --gid fluxword --no-create-home fluxword \
    && mkdir /app/data && chown fluxword:fluxword /app/data
COPY --from=build /src/target/fluxword-backend-1.0.0.jar /app/fluxword-backend.jar
COPY source-manifest.json /app/source-manifest.json
USER fluxword
ENV SPRING_PROFILES_ACTIVE=standalone JAVA_TOOL_OPTIONS="-XX:MaxRAMPercentage=70"
EXPOSE 8080
ENTRYPOINT ["java", "-jar", "/app/fluxword-backend.jar"]
