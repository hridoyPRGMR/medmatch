CREATE TABLE riders (
    id SERIAL PRIMARY KEY,
    name VARCHAR(100) NOT NULL UNIQUE,
    phone VARCHAR(20) NOT NULL,
    hub_zone VARCHAR(80) NOT NULL
);

CREATE TABLE orders (
    id SERIAL PRIMARY KEY,
    tracking_code VARCHAR(32) UNIQUE NOT NULL,
    merchant_name VARCHAR(120) NOT NULL,
    merchant_phone VARCHAR(20) NOT NULL,
    customer_name VARCHAR(120) NOT NULL,
    raw_address TEXT NOT NULL,
    product_amount NUMERIC(12, 2) NOT NULL,
    delivery_charge NUMERIC(12, 2) NOT NULL DEFAULT 0,
    advance_paid_amount NUMERIC(12, 2) NOT NULL DEFAULT 0,
    cod_expected_amount NUMERIC(12, 2) NOT NULL,
    status VARCHAR(30) NOT NULL DEFAULT 'OUT_FOR_DELIVERY',
    assigned_rider_id INT REFERENCES riders(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT orders_cod_amount_check CHECK (
        cod_expected_amount =
        product_amount + delivery_charge - advance_paid_amount
    )
);

CREATE TABLE intake_records (
    id SERIAL PRIMARY KEY,
    order_id INT REFERENCES orders(id),
    raw_message TEXT,
    slip_image_path TEXT,
    slip_image_mime_type VARCHAR(100),
    slip_image_data BYTEA,
    slip_type VARCHAR(40) NOT NULL DEFAULT 'UNKNOWN',
    has_handwritten_edit BOOLEAN,
    printed_amount_on_slip NUMERIC(12, 2),
    collected_amount_on_slip NUMERIC(12, 2),
    claimed_advance_amount NUMERIC(12, 2),
    claimed_adjustment_reason VARCHAR(40) NOT NULL DEFAULT 'NONE',
    handwritten_note TEXT,
    extracted_txn_ref VARCHAR(64),
    extracted_json JSONB NOT NULL,
    ocr_confidence NUMERIC(4, 2),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT intake_ocr_confidence_check CHECK (
        ocr_confidence IS NULL OR ocr_confidence BETWEEN 0 AND 1
    )
);

CREATE INDEX idx_intake_txn_ref
    ON intake_records (UPPER(extracted_txn_ref))
    WHERE extracted_txn_ref IS NOT NULL;

CREATE TABLE reconciliation_cases (
    id SERIAL PRIMARY KEY,
    order_id INT REFERENCES orders(id),
    intake_id INT NOT NULL UNIQUE REFERENCES intake_records(id),
    tracking_code VARCHAR(32) NOT NULL,
    slip_type VARCHAR(40) NOT NULL DEFAULT 'UNKNOWN',
    expected_amount NUMERIC(12, 2),
    slip_amount NUMERIC(12, 2),
    discrepancy_amount NUMERIC(12, 2),
    claimed_adjustment_reason VARCHAR(40) NOT NULL DEFAULT 'NONE',
    claimed_matches_gap BOOLEAN,
    has_handwritten_edit BOOLEAN,
    duplicate_of_intake_id INT REFERENCES intake_records(id),
    mismatch_type VARCHAR(40) NOT NULL,
    status VARCHAR(24) NOT NULL DEFAULT 'OPEN',
    adjustment_verified BOOLEAN NOT NULL DEFAULT FALSE,
    verified_adjustment_amount NUMERIC(12, 2) NOT NULL DEFAULT 0,
    ai_headline_bn TEXT,
    ai_reason_bn TEXT,
    merchant_followup_bn TEXT,
    rider_followup_bn TEXT,
    resolution_note TEXT,
    resolved_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT reconciliation_status_check CHECK (
        status IN ('OPEN', 'FOLLOWUP_SENT', 'RESOLVED')
    )
);

CREATE INDEX idx_reconciliation_cases_status
    ON reconciliation_cases (status, created_at DESC);
