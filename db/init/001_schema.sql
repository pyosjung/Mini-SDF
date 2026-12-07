-- Mini-SDF schema. Runs once when the db container is first created.
-- 명세: docs/spec.md

CREATE EXTENSION IF NOT EXISTS timescaledb;

-- ===== 기준정보 =====
CREATE TABLE process (
    code TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    seq  INT  NOT NULL
);

CREATE TABLE equipment (
    code            TEXT PRIMARY KEY,
    process_code    TEXT NOT NULL REFERENCES process (code),
    name            TEXT NOT NULL,
    nominal_cycle_s REAL NOT NULL
);

INSERT INTO process (code, name, seq) VALUES
    ('BODY',  '차체', 1),
    ('PAINT', '도장', 2),
    ('ASSY',  '의장', 3);

-- simulator/simulator/config.py 와 같이 유지할 것
INSERT INTO equipment (code, process_code, name, nominal_cycle_s) VALUES
    ('BODY-01',  'BODY',  '차체 용접로봇 #1',   50),
    ('BODY-02',  'BODY',  '차체 용접로봇 #2',   50),
    ('BODY-03',  'BODY',  '실러 도포 로봇',     45),
    ('PAINT-01', 'PAINT', '도장 로봇 #1',       55),
    ('PAINT-02', 'PAINT', '도장 로봇 #2',       55),
    ('ASSY-01',  'ASSY',  '체결 공구 스테이션', 48),
    ('ASSY-02',  'ASSY',  '도어 장착 로봇',     52),
    ('ASSY-03',  'ASSY',  '액 주입기',          40);

-- ===== 시계열 =====
CREATE TABLE telemetry (
    ts             TIMESTAMPTZ NOT NULL,
    equipment_code TEXT        NOT NULL,
    status         TEXT        NOT NULL CHECK (status IN ('RUN', 'IDLE', 'DOWN')),
    cycle_time_s   REAL,
    vibration_mm_s REAL,
    current_a      REAL,
    temperature_c  REAL,
    good_total     INT,
    ng_total       INT
);
SELECT create_hypertable('telemetry', 'ts');
-- 고유 인덱스: ingest가 spool을 다시 저장할 때 중복을 막는다 (docs/spec.md §3)
CREATE UNIQUE INDEX telemetry_equipment_ts_idx ON telemetry (equipment_code, ts DESC);

-- ===== 이벤트 =====
CREATE TABLE alarm (
    id             BIGSERIAL PRIMARY KEY,
    ts             TIMESTAMPTZ NOT NULL,
    equipment_code TEXT        NOT NULL REFERENCES equipment (code),
    level          TEXT        NOT NULL CHECK (level IN ('WARN', 'CRITICAL')),
    rule           TEXT        NOT NULL,
    message        TEXT        NOT NULL,
    value          DOUBLE PRECISION,
    acknowledged   BOOLEAN     NOT NULL DEFAULT FALSE
);
CREATE INDEX alarm_ts_idx ON alarm (ts DESC);
CREATE UNIQUE INDEX alarm_equipment_rule_ts_idx ON alarm (equipment_code, rule, ts);

-- ===== MES (2주차에 API 구현) =====
CREATE TABLE production_plan (
    id            BIGSERIAL PRIMARY KEY,
    plan_date     DATE        NOT NULL,
    vehicle_model TEXT        NOT NULL,
    quantity      INT         NOT NULL CHECK (quantity > 0),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE work_order (
    id           BIGSERIAL PRIMARY KEY,
    plan_id      BIGINT NOT NULL REFERENCES production_plan (id),
    process_code TEXT   NOT NULL REFERENCES process (code),
    quantity     INT    NOT NULL CHECK (quantity > 0),
    status       TEXT   NOT NULL DEFAULT 'PLANNED'
                 CHECK (status IN ('PLANNED', 'RELEASED', 'IN_PROGRESS', 'DONE')),
    released_at  TIMESTAMPTZ,
    completed_at TIMESTAMPTZ
);

CREATE TABLE defect (
    id             BIGSERIAL PRIMARY KEY,
    ts             TIMESTAMPTZ NOT NULL DEFAULT now(),
    equipment_code TEXT        NOT NULL REFERENCES equipment (code),
    work_order_id  BIGINT REFERENCES work_order (id),
    defect_code    TEXT        NOT NULL,
    quantity       INT         NOT NULL DEFAULT 1 CHECK (quantity > 0),
    note           TEXT
);

CREATE TABLE downtime (
    id             BIGSERIAL PRIMARY KEY,
    equipment_code TEXT        NOT NULL REFERENCES equipment (code),
    started_at     TIMESTAMPTZ NOT NULL,
    ended_at       TIMESTAMPTZ,
    reason_code    TEXT,
    note           TEXT
);
