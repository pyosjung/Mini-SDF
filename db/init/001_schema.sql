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
    -- 대기 이유: IDLE일 때만 값이 있다 (docs/spec.md §1 라인 흐름)
    idle_reason    TEXT        CHECK (idle_reason IN ('STARVED', 'BLOCKED', 'NO_ORDER')),
    -- 설비에 있는 차의 작업지시. FK 없음: 작업지시 없이 돈 차·MES 밖 ID도 받는다
    work_order_id  BIGINT,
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

-- ===== 실적 =====
-- unit 이벤트 1건 = 1행: 차 1대가 라인을 떠날 때 (GOOD: 마지막 설비, NG: 불량 판정 설비)
CREATE TABLE production_unit (
    id             BIGSERIAL PRIMARY KEY,
    ts             TIMESTAMPTZ NOT NULL,
    unit_id        TEXT        NOT NULL,
    work_order_id  BIGINT,  -- FK 없음 (telemetry.work_order_id와 같은 이유)
    vehicle_model  TEXT,
    equipment_code TEXT        NOT NULL REFERENCES equipment (code),
    result         TEXT        NOT NULL CHECK (result IN ('GOOD', 'NG'))
);
-- 고유 인덱스: QoS 1 재전송·spool 재저장의 중복을 막는다 (docs/spec.md §2 unit payload)
CREATE UNIQUE INDEX production_unit_unit_id_idx ON production_unit (unit_id);
CREATE INDEX production_unit_work_order_idx ON production_unit (work_order_id, result);

-- ===== MES (docs/spec.md §4·§6, mes-api가 쓴다) =====
-- 이 table들을 쓰는 것은 mes-api뿐이다. ingest·simulator·gateway는 쓰지 않는다.
-- 주의: mes-api는 MQTT message 하나를 transaction 하나로 처리하고, DB 오류가 나면 같은 message를 다시 받는다 (§6 장애).
-- 그래서 MQTT로 받은 시각에는 순서 검사(끝 >= 시작 등)를 두지 않는다. 걸리면 그 message가 영원히 실패해 뒤를 막는다.
-- 설비 code FK(equipment)는 둔다. mes-api가 모르는 설비 code를 DB에 넣기 전에 걸러야 한다.

-- 정지·손실 사유 code (D-23). category는 OEE 손실 분류
CREATE TABLE loss_reason (
    code     TEXT PRIMARY KEY,
    name     TEXT NOT NULL,
    category TEXT NOT NULL
             CHECK (category IN ('PLANNED', 'BREAKDOWN', 'SETUP', 'WAIT', 'SPEED', 'DEFECT', 'STARTUP'))
);

-- 기본 code (spec §4 seed). WAIT의 세 code는 telemetry.idle_reason과 같은 이름이다
INSERT INTO loss_reason (code, name, category) VALUES
    ('BREAK',                  '휴식',              'PLANNED'),
    ('PM',                     '예방정비',          'PLANNED'),
    ('BREAKDOWN_UNCLASSIFIED', '고장 (사유 미분류)', 'BREAKDOWN'),
    ('MODEL_CHANGE',           '차종 교체',         'SETUP'),
    ('STARVED',                '앞 공정 대기',      'WAIT'),
    ('BLOCKED',                '뒤 공정 막힘',      'WAIT'),
    ('NO_ORDER',               '작업지시 없음',     'WAIT'),
    ('SPEED_LOSS',             '속도 저하',         'SPEED'),
    ('PROCESS_DEFECT',         '공정 불량',         'DEFECT'),
    ('STARTUP_YIELD',          '초기 수율 손실',    'STARTUP');

CREATE TABLE production_plan (
    id            BIGSERIAL PRIMARY KEY,
    plan_date     DATE        NOT NULL,
    vehicle_model TEXT        NOT NULL,
    quantity      INT         NOT NULL CHECK (quantity > 0),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 작업지시는 line 단위다 (D-14). 차종은 계획을 따른다. quantity = 투입 대수 (D-25)
CREATE TABLE work_order (
    id           BIGSERIAL PRIMARY KEY,
    plan_id      BIGINT      NOT NULL REFERENCES production_plan (id),
    quantity     INT         NOT NULL CHECK (quantity > 0),
    status       TEXT        NOT NULL DEFAULT 'PLANNED'
                 CHECK (status IN ('PLANNED', 'RELEASED', 'IN_PROGRESS', 'DONE', 'CANCELLED')),
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    released_at  TIMESTAMPTZ,
    completed_at TIMESTAMPTZ
);
CREATE INDEX work_order_status_idx ON work_order (status);

-- 차 1대 = 1행. 투입 순서 하달(dispatch)의 원본 (D-21, spec §6)
CREATE TABLE vehicle_unit (
    unit_id             TEXT        PRIMARY KEY,  -- 'U' + seq_no 9자리
    seq_no              BIGINT      NOT NULL UNIQUE,  -- 전역 투입 순서
    work_order_id       BIGINT      NOT NULL REFERENCES work_order (id),
    vehicle_model       TEXT        NOT NULL,
    status              TEXT        NOT NULL DEFAULT 'QUEUED'
                        CHECK (status IN ('QUEUED', 'LAUNCHED', 'GOOD', 'NG', 'CANCELLED')),
    launched_at         TIMESTAMPTZ,
    launched_boot_id    TEXT,  -- 투입한 simulator 기동 (재시작 때 재공 판단)
    completed_at        TIMESTAMPTZ,
    completed_equipment TEXT        REFERENCES equipment (code),
    relaunch_count      INT         NOT NULL DEFAULT 0 CHECK (relaunch_count >= 0)
);
CREATE INDEX vehicle_unit_work_order_idx ON vehicle_unit (work_order_id, status);
-- dispatch 목록은 QUEUED 차만 본다
CREATE INDEX vehicle_unit_queued_idx ON vehicle_unit (seq_no) WHERE status = 'QUEUED';

-- NG 차 1대 = 1행. 사유는 운영자가 API로 분류한다
CREATE TABLE defect (
    id             BIGSERIAL PRIMARY KEY,
    ts             TIMESTAMPTZ NOT NULL DEFAULT now(),
    equipment_code TEXT        NOT NULL REFERENCES equipment (code),
    work_order_id  BIGINT      REFERENCES work_order (id),
    unit_id        TEXT        UNIQUE REFERENCES vehicle_unit (unit_id),
    defect_code    TEXT        NOT NULL DEFAULT 'UNCLASSIFIED',
    quantity       INT         NOT NULL DEFAULT 1 CHECK (quantity > 0),
    note           TEXT
);

-- 비가동: 설비가 DOWN에 들어가서 나올 때까지 1구간 = 1행 (spec §6 비가동)
CREATE TABLE downtime (
    id             BIGSERIAL PRIMARY KEY,
    equipment_code TEXT        NOT NULL REFERENCES equipment (code),
    started_at     TIMESTAMPTZ NOT NULL,
    ended_at       TIMESTAMPTZ,  -- null = 아직 정지 중
    work_order_id  BIGINT,  -- FK 없음 (telemetry.work_order_id와 같은 이유)
    reason_code    TEXT        NOT NULL DEFAULT 'BREAKDOWN_UNCLASSIFIED' REFERENCES loss_reason (code),
    end_estimated  BOOLEAN     NOT NULL DEFAULT FALSE,  -- 끝을 관측하지 못하고 simulator 재시작 시각으로 닫음
    note           TEXT
);
-- 설비당 열린 구간은 하나 (재연결로 다시 온 DOWN이 구간을 또 열지 못하게)
CREATE UNIQUE INDEX downtime_open_idx ON downtime (equipment_code) WHERE ended_at IS NULL;
CREATE INDEX downtime_started_idx ON downtime (started_at);

-- mes-api가 마지막으로 처리한 simulator 기동. mes-api가 재시작해도 dispatch boot_id를 이어 쓴다
CREATE TABLE line_state (
    line_code   TEXT        PRIMARY KEY,
    sim_boot_id TEXT,  -- null = 아직 simulator를 본 적 없음
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
INSERT INTO line_state (line_code) VALUES ('line1');

-- 근무조 (D-23). 공장 현지 시각으로 정의하고 계산할 때 UTC로 바꾼다
CREATE TABLE shift (
    code        TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    start_local TIME NOT NULL,
    end_local   TIME NOT NULL,  -- '24:00' = 그날 자정
    tz          TEXT NOT NULL DEFAULT 'Asia/Seoul'
);
INSERT INTO shift (code, name, start_local, end_local) VALUES
    ('DAY',   '주간', '06:00', '15:00'),
    ('NIGHT', '야간', '15:00', '24:00');

-- 매일 반복되는 휴식 (계획 정지)
CREATE TABLE shift_break (
    id          BIGSERIAL PRIMARY KEY,
    shift_code  TEXT NOT NULL REFERENCES shift (code),
    start_local TIME NOT NULL,
    end_local   TIME NOT NULL,
    reason_code TEXT NOT NULL DEFAULT 'BREAK' REFERENCES loss_reason (code),
    CHECK (end_local > start_local)
);
INSERT INTO shift_break (shift_code, start_local, end_local) VALUES
    ('DAY',   '12:00', '13:00'),
    ('NIGHT', '18:00', '19:00');

-- 날짜가 정해진 계획 정지 (예방정비 등). 운영자가 입력한다
CREATE TABLE planned_stop (
    id             BIGSERIAL PRIMARY KEY,
    equipment_code TEXT        REFERENCES equipment (code),  -- null = line 전체
    started_at     TIMESTAMPTZ NOT NULL,
    ended_at       TIMESTAMPTZ NOT NULL,
    reason_code    TEXT        NOT NULL REFERENCES loss_reason (code),
    note           TEXT,
    CHECK (ended_at > started_at)
);
