package com.minisdf.mes;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.stream.Stream;
import org.springframework.boot.testcontainers.service.connection.ServiceConnection;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.test.context.TestPropertySource;
import org.testcontainers.containers.PostgreSQLContainer;
import org.testcontainers.utility.DockerImageName;
import org.testcontainers.utility.MountableFile;

/**
 * DB가 필요한 test의 공통 기반. docker-compose.yml과 같은 TimescaleDB image에 저장소의 db/init/*.sql을
 * container 최초 기동 때처럼 적용한다. container 하나를 모든 test class가 같이 쓴다.
 * MQTT는 기본으로 끈다 (broker가 필요한 test는 따로 켠다).
 */
@TestPropertySource(properties = "msdf.mqtt.enabled=false")
public abstract class DbTestSupport {

    static final DockerImageName IMAGE = DockerImageName.parse("timescale/timescaledb:latest-pg16")
            .asCompatibleSubstituteFor("postgres");

    @ServiceConnection
    public static final PostgreSQLContainer<?> DB = createContainer();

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

    /**
     * commit까지 하는 test가 남긴 MES data를 지운다. container를 모든 test class가 같이 쓰므로
     * 시작과 끝에 모두 불러 다른 class(예: 빈 table을 가정하는 SchemaTest)에 남기지 않는다.
     */
    public static void clearMesData(JdbcClient jdbc) {
        jdbc.sql("TRUNCATE defect, vehicle_unit, work_order, production_plan, downtime, production_unit CASCADE")
                .update();
        jdbc.sql("UPDATE line_state SET sim_boot_id = NULL").update();
    }
}
