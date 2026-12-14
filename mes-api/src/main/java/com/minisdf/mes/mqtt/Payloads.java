package com.minisdf.mes.mqtt;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.minisdf.mes.domain.EquipmentStatus;
import com.minisdf.mes.domain.Events;
import com.minisdf.mes.domain.UnitStatus;
import com.minisdf.mes.service.DispatchQuery.PlannedUnit;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.time.format.DateTimeFormatter;
import java.time.format.DateTimeParseException;
import java.util.List;
import java.util.Optional;

/**
 * MQTT payload 읽기·만들기 (형식은 spec §2). I/O 없는 계산만 한다.
 *
 * <p>읽기는 필요한 field만 보고 나머지는 무시한다. 형식이 틀리면 {@link BadPayloadException}.
 * 시각은 offset이 있는 ISO 8601만 받는다 (timezone 없는 시각은 UTC인지 알 수 없다).
 */
public final class Payloads {

    private static final ObjectMapper JSON = new ObjectMapper();
    /** spec §2 예시와 같은 형식: {@code 2026-12-08T09:00:00.000+00:00}. */
    private static final DateTimeFormatter TS = DateTimeFormatter.ofPattern("yyyy-MM-dd'T'HH:mm:ss.SSSxxx");

    private Payloads() {
    }

    // ----- 읽기 -----

    /** launch payload. {@code boot_id}는 없을 수 있다. */
    public static Events.Launch launch(byte[] payload) throws BadPayloadException {
        JsonNode n = object(payload);
        return build(() -> new Events.Launch(ts(n), text(n, "unit_id"), optText(n, "boot_id")));
    }

    /** unit payload. {@code equipment}는 그대로 둔다 (설비 code 확인은 DB를 보는 쪽이 한다). */
    public static Events.UnitDone unit(byte[] payload) throws BadPayloadException {
        JsonNode n = object(payload);
        UnitStatus result = enumOf(UnitStatus.class, n, "result");
        if (!result.isFinished()) {
            throw new BadPayloadException("result must be GOOD or NG: " + result);
        }
        return build(() -> new Events.UnitDone(ts(n), text(n, "unit_id"), text(n, "equipment"), result));
    }

    /** status payload. {@code work_order_id}는 null일 수 있다. */
    public static Events.Status status(byte[] payload) throws BadPayloadException {
        JsonNode n = object(payload);
        EquipmentStatus status = enumOf(EquipmentStatus.class, n, "status");
        JsonNode wo = n.get("work_order_id");
        Long workOrderId;
        if (wo == null || wo.isNull()) {
            workOrderId = null;
        } else if (wo.isIntegralNumber()) {
            workOrderId = wo.asLong();
        } else {
            throw new BadPayloadException("work_order_id is not an integer: " + wo);
        }
        return build(() -> new Events.Status(ts(n), text(n, "equipment"), status, workOrderId));
    }

    /**
     * {@code sys/connection/simulator}. {@code online: true}면 그 event, {@code false}면 empty
     * (offline은 MES가 할 일이 없다. 재공 정리는 다음 online에서 한다).
     */
    public static Optional<Events.SimulatorOnline> simulatorConnection(byte[] payload) throws BadPayloadException {
        JsonNode n = object(payload);
        JsonNode online = n.get("online");
        if (online == null || !online.isBoolean()) {
            throw new BadPayloadException("online is missing or not a boolean");
        }
        if (!online.booleanValue()) {
            return Optional.empty();
        }
        return Optional.of(build(() -> new Events.SimulatorOnline(ts(n), optText(n, "boot_id"))));
    }

    // ----- 만들기 -----

    /** dispatch payload: 다음에 투입할 차 목록 (spec §2 dispatch). {@code bootId}가 null이면 JSON null. */
    public static String dispatch(Instant now, String bootId, List<PlannedUnit> units) {
        ObjectNode root = JSON.createObjectNode();
        root.put("ts", format(now));
        root.put("boot_id", bootId);
        ArrayNode list = root.putArray("units");
        for (PlannedUnit u : units) {
            list.addObject()
                    .put("unit_id", u.unitId())
                    .put("work_order_id", u.workOrderId())
                    .put("vehicle_model", u.vehicleModel());
        }
        return root.toString();
    }

    /** connection payload (spec §2): {@code {"client", "online", "ts"}}. */
    public static String connection(String client, boolean online, Instant ts) {
        ObjectNode root = JSON.createObjectNode();
        root.put("client", client);
        root.put("online", online);
        root.put("ts", format(ts));
        return root.toString();
    }

    static String format(Instant ts) {
        return TS.format(OffsetDateTime.ofInstant(ts, ZoneOffset.UTC));
    }

    // ----- 내부 -----

    private static JsonNode object(byte[] payload) throws BadPayloadException {
        JsonNode n;
        try {
            n = JSON.readTree(new String(payload, StandardCharsets.UTF_8));
        } catch (JsonProcessingException e) {
            throw new BadPayloadException("not JSON", e);
        }
        if (n == null || !n.isObject()) {
            throw new BadPayloadException("not a JSON object");
        }
        return n;
    }

    private static Instant ts(JsonNode n) {
        String raw = text(n, "ts");
        try {
            return OffsetDateTime.parse(raw).toInstant();
        } catch (DateTimeParseException e) {
            throw new IllegalArgumentException("ts is not ISO 8601 with offset: " + raw, e);
        }
    }

    private static String text(JsonNode n, String field) {
        String v = optText(n, field);
        if (v == null || v.isEmpty()) {
            throw new IllegalArgumentException(field + " is missing");
        }
        return v;
    }

    private static String optText(JsonNode n, String field) {
        JsonNode v = n.get(field);
        if (v == null || v.isNull()) {
            return null;
        }
        if (!v.isTextual()) {
            throw new IllegalArgumentException(field + " is not a string: " + v);
        }
        return v.textValue();
    }

    private static <E extends Enum<E>> E enumOf(Class<E> type, JsonNode n, String field) throws BadPayloadException {
        try {
            return Enum.valueOf(type, text(n, field));
        } catch (IllegalArgumentException e) {
            throw new BadPayloadException(field + ": " + e.getMessage(), e);
        }
    }

    private interface Builder<T> {
        T build();
    }

    /** field 읽기와 record 생성의 검사 실패(IllegalArgumentException, NullPointerException)를 잘못된 payload로 바꾼다. */
    private static <T> T build(Builder<T> builder) throws BadPayloadException {
        try {
            return builder.build();
        } catch (IllegalArgumentException | NullPointerException e) {
            throw new BadPayloadException(e.getMessage(), e);
        }
    }
}
