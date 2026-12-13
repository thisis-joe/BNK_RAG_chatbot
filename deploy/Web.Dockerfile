FROM eclipse-temurin:21-jre-jammy
WORKDIR /app
COPY build/libs/finance-rag-*.jar app.jar
ENTRYPOINT ["java", "-Xmx256m", "-XX:ActiveProcessorCount=2", "-jar", "/app/app.jar"]
