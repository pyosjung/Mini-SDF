package com.minisdf.mes;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.stream.Stream;
import org.springframework.boot.testcontainers.service.connection.ServiceConnection;
import org.testcontainers.containers.PostgreSQLContainer;
import org.testcontainers.utility.DockerImageName;
import org.testcontainers.utility.MountableFile;

/**
 * DB가 필요한 test의 공통 기반. docker-compose.yml과 같은 TimescaleDB image에 저장소의 db/init/*.sql을
 * container 최초 기동 때처럼 적용한다. container 하나를 모든 test class가 같이 쓴다.
 */
abstract class DbTestSupport {

    static final DockerImageName IMAGE = DockerImageName.parse("timescale/timescaledb:latest-pg16")
            .asCompatibleSubstituteFor("postgres");

    @ServiceConnection
    static final PostgreSQLContainer<?> DB = createContainer();

    static {
        DB.start();
    }

    private static PostgreSQLContainer<?> createContainer() {
        PostgreSQLContainer<?> container = new PostgreSQLContainer<>(IMAGE)
                .withDatabaseName("sdf")
                .withUsername("sdf")
                .withPassword("test-only");
        Path initDir = Path.of(System.getProperty("msdf.dbInitDir", "../db/init"));
        try (Stream<Path> files = Files.list(initDir)) {
            files.filter(p -> p.toString().endsWith(".sql"))
                    .sorted()
                    .forEach(p -> container.withCopyFileToContainer(
                            MountableFile.forHostPath(p), "/docker-entrypoint-initdb.d/" + p.getFileName()));
        } catch (IOException e) {
            throw new IllegalStateException("db/init을 읽지 못했다: " + initDir.toAbsolutePath(), e);
        }
        return container;
    }
}
