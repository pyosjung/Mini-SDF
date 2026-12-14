package com.minisdf.mes.mqtt;

import java.util.List;

/** mes-api가 구독·발행하는 topic (spec §2, §6 MQTT 연결). */
public final class Topics {

    public static final String UNIT = "msdf/plant1/+/line1/+/unit";
    public static final String LAUNCH = "msdf/plant1/body/line1/BODY-01/launch";
    public static final String STATUS = "msdf/plant1/+/line1/+/status";
    public static final String SIMULATOR_CONNECTION = "msdf/plant1/sys/connection/simulator";

    public static final String DISPATCH = "msdf/plant1/mes/dispatch";
    public static final String OWN_CONNECTION = "msdf/plant1/sys/connection/mes-api";

    /** 구독 목록 (모두 QoS 1). */
    public static final List<String> SUBSCRIPTIONS = List.of(UNIT, LAUNCH, STATUS, SIMULATOR_CONNECTION);

    /** 받은 message의 종류. topic은 routing에만 쓰고 값은 payload에서 읽는다 (spec §2). */
    public enum Kind { UNIT, LAUNCH, STATUS, SIMULATOR_CONNECTION, OTHER }

    private Topics() {
    }

    public static Kind kindOf(String topic) {
        if (topic.equals(SIMULATOR_CONNECTION)) {
            return Kind.SIMULATOR_CONNECTION;
        }
        if (!topic.startsWith("msdf/plant1/")) {
            return Kind.OTHER;
        }
        String[] parts = topic.split("/");
        // msdf / plant1 / {area} / line1 / {equipment} / {message}
        if (parts.length != 6 || !parts[3].equals("line1")) {
            return Kind.OTHER;
        }
        return switch (parts[5]) {
            case "unit" -> Kind.UNIT;
            case "launch" -> Kind.LAUNCH;
            case "status" -> Kind.STATUS;
            default -> Kind.OTHER;
        };
    }
}
