CREATE TABLE control_entity (
    entity_id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    entity_role        VARCHAR(20)  NOT NULL CHECK (entity_role IN ('dimension','fact')),
    source_system      VARCHAR(50)  NOT NULL,          
    connection_id      VARCHAR(100),
    source_table       VARCHAR(200) NOT NULL,
    target_table       VARCHAR(200) NOT NULL,
    layer              VARCHAR(10)  NOT NULL CHECK (layer IN ('bronze','silver','gold')),
    load_type          VARCHAR(20)  NOT NULL CHECK (load_type IN ('full','incremental')),
    watermark_column   VARCHAR(100),
    key_columns        TEXT[],                          -- clave de negocio
    natural_key        TEXT[],                          -- clave interna plataforma
    partition_columns  TEXT[],
    transform_ruleset  VARCHAR(100),
    quality_ruleset    VARCHAR(100),
    processing_notebook VARCHAR(200),                   
    source_priority    SMALLINT     DEFAULT 1,
    load_order         SMALLINT     DEFAULT 100,
    depends_on         UUID[],                          -- entity_ids previos
    is_active          BOOLEAN      NOT NULL DEFAULT TRUE,
    created_at         TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at         TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT uq_entity_source_layer UNIQUE (source_system, source_table, layer),
    CONSTRAINT ck_incremental_wm CHECK (load_type = 'full' OR watermark_column IS NOT NULL)
);

CREATE TABLE control_run_log (
    run_id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    entity_id        UUID NOT NULL REFERENCES control_entity(entity_id),
    batch_id         VARCHAR(100),
    status           VARCHAR(20) NOT NULL CHECK (status IN ('running','success','failed','skipped')),
    watermark_from   TEXT,
    watermark_to     TEXT,
    rows_read        BIGINT,
    rows_written     BIGINT,
    rows_rejected    BIGINT,
    error_msg        TEXT,
    started_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at      TIMESTAMPTZ
);