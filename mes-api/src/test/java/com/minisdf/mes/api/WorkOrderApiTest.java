package com.minisdf.mes.api;

import static org.assertj.core.api.Assertions.assertThat;

import com.minisdf.mes.DbTestSupport;
import com.minisdf.mes.service.DispatchSignal;
import java.util.Map;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.client.TestRestTemplate;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.test.context.bean.override.mockito.MockitoBean;

/** 생성·하달·취소 API의 형식과 오류 응답 (spec §6 REST API, D-28). */
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT)
class WorkOrderApiTest extends DbTestSupport {

    @Autowired
    TestRestTemplate rest;
    @Autowired
    JdbcClient jdbc;
    @MockitoBean
    DispatchSignal signal;

    @BeforeEach
    @AfterEach
    void clean() {
        clearMesData(jdbc);
    }

    @SuppressWarnings("rawtypes")
    ResponseEntity<Map> post(String path, Object body) {
        return rest.postForEntity(path, body, Map.class);
    }

    long plan() {
        return ((Number) post("/api/plans",
                Map.of("plan_date", "2026-12-14", "vehicle_model", "AVANTE", "quantity", 10)).getBody().get("id"))
                .longValue();
    }

    @Test
    void createPlanReturns201WithSnakeCaseFields() {
        ResponseEntity<Map> res = post("/api/plans",
                Map.of("plan_date", "2026-12-14", "vehicle_model", "AVANTE", "quantity", 10));

        assertThat(res.getStatusCode()).isEqualTo(HttpStatus.CREATED);
        assertThat(res.getBody()).containsKeys("id", "plan_date", "vehicle_model", "quantity", "created_at")
                .containsEntry("plan_date", "2026-12-14").containsEntry("vehicle_model", "AVANTE");
        // UTC ISO 8601, DB와 같은 microsecond 정밀도 (응답 값과 DB 값이 같다)
        String createdAt = (String) res.getBody().get("created_at");
        assertThat(createdAt).endsWith("Z");
        long id = ((Number) res.getBody().get("id")).longValue();
        assertThat(jdbc.sql("SELECT created_at FROM production_plan WHERE id = :id").param("id", id)
                .query(java.time.OffsetDateTime.class).single().toInstant())
                .isEqualTo(java.time.Instant.parse(createdAt));
    }

    @Test
    void createReleaseCancelFlow() {
        long planId = plan();
        ResponseEntity<Map> created = post("/api/work-orders", Map.of("plan_id", planId, "quantity", 3));
        assertThat(created.getStatusCode()).isEqualTo(HttpStatus.CREATED);
        assertThat(created.getBody())
                .containsEntry("status", "PLANNED").containsEntry("vehicle_model", "AVANTE")
                .containsEntry("quantity", 3).containsEntry("released_at", null).containsEntry("completed_at", null)
                .containsKeys("id", "plan_id", "created_at");
        long id = ((Number) created.getBody().get("id")).longValue();

        ResponseEntity<Map> released = post("/api/work-orders/" + id + "/release", null);
        assertThat(released.getStatusCode()).isEqualTo(HttpStatus.OK);
        assertThat(released.getBody()).containsEntry("status", "RELEASED");
        assertThat(released.getBody().get("released_at")).isNotNull();

        ResponseEntity<Map> cancelled = post("/api/work-orders/" + id + "/cancel", null);
        assertThat(cancelled.getStatusCode()).isEqualTo(HttpStatus.OK);
        assertThat(cancelled.getBody()).containsEntry("status", "CANCELLED");
        assertThat(cancelled.getBody().get("completed_at")).isNotNull();
    }

    @Test
    void wrongStateIs409ProblemDetails() {
        long id = ((Number) post("/api/work-orders", Map.of("plan_id", plan(), "quantity", 1)).getBody().get("id"))
                .longValue();
        post("/api/work-orders/" + id + "/release", null);

        ResponseEntity<Map> again = post("/api/work-orders/" + id + "/release", null);

        assertThat(again.getStatusCode()).isEqualTo(HttpStatus.CONFLICT);
        assertThat(again.getHeaders().getContentType()).isEqualTo(MediaType.APPLICATION_PROBLEM_JSON);
        assertThat(again.getBody()).containsEntry("status", 409);
        assertThat((String) again.getBody().get("detail")).contains("only PLANNED can be released");
    }

    @Test
    void unknownIdsAre404() {
        assertThat(post("/api/work-orders/999/release", null).getStatusCode()).isEqualTo(HttpStatus.NOT_FOUND);
        assertThat(post("/api/work-orders/999/cancel", null).getStatusCode()).isEqualTo(HttpStatus.NOT_FOUND);
        ResponseEntity<Map> res = post("/api/work-orders", Map.of("plan_id", 999, "quantity", 1));
        assertThat(res.getStatusCode()).isEqualTo(HttpStatus.NOT_FOUND);
        assertThat(res.getHeaders().getContentType()).isEqualTo(MediaType.APPLICATION_PROBLEM_JSON);
    }

    @Test
    void badBodyIs400() {
        long planId = plan();
        assertThat(post("/api/work-orders", Map.of("plan_id", planId, "quantity", 0)).getStatusCode())
                .isEqualTo(HttpStatus.BAD_REQUEST);
        assertThat(post("/api/work-orders", Map.of("quantity", 1)).getStatusCode())
                .isEqualTo(HttpStatus.BAD_REQUEST);
        ResponseEntity<Map> res = post("/api/plans", Map.of("plan_date", "not-a-date", "vehicle_model", "A", "quantity", 1));
        assertThat(res.getStatusCode()).isEqualTo(HttpStatus.BAD_REQUEST);
        assertThat(res.getHeaders().getContentType()).isEqualTo(MediaType.APPLICATION_PROBLEM_JSON);
        assertThat(post("/api/plans", Map.of("plan_date", "2026-12-14", "vehicle_model", " ", "quantity", 1))
                .getStatusCode()).isEqualTo(HttpStatus.BAD_REQUEST);
    }
}
