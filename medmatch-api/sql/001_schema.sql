-- MedMatch schema. Hospital procurement data only: no patient or PHI columns.

CREATE TABLE vendors (
    id SERIAL PRIMARY KEY,
    vendor_code VARCHAR(32) NOT NULL UNIQUE,
    name VARCHAR(160) NOT NULL,
    email VARCHAR(160)
);

CREATE TABLE purchase_orders (
    id SERIAL PRIMARY KEY,
    po_number VARCHAR(40) NOT NULL UNIQUE,
    vendor_id INT NOT NULL REFERENCES vendors(id),
    order_date DATE NOT NULL
);

CREATE TABLE purchase_order_lines (
    id SERIAL PRIMARY KEY,
    po_id INT NOT NULL REFERENCES purchase_orders(id),
    sku VARCHAR(40) NOT NULL,
    item_name VARCHAR(160) NOT NULL,
    ordered_qty NUMERIC(12, 2) NOT NULL CHECK (ordered_qty > 0),
    bonus_qty NUMERIC(12, 2) NOT NULL DEFAULT 0 CHECK (bonus_qty >= 0),
    unit_rate NUMERIC(12, 2) NOT NULL CHECK (unit_rate >= 0),
    vat_percent NUMERIC(5, 2) NOT NULL DEFAULT 0 CHECK (vat_percent >= 0),
    discount_percent NUMERIC(5, 2) NOT NULL DEFAULT 0
        CHECK (discount_percent BETWEEN 0 AND 100),
    min_expiry_months INT NOT NULL DEFAULT 0 CHECK (min_expiry_months >= 0),
    UNIQUE (po_id, sku)
);

CREATE TABLE goods_received_notes (
    id SERIAL PRIMARY KEY,
    grn_number VARCHAR(40) NOT NULL UNIQUE,
    po_id INT NOT NULL REFERENCES purchase_orders(id),
    received_date DATE NOT NULL
);

CREATE INDEX idx_grn_po ON goods_received_notes (po_id);

CREATE TABLE grn_lines (
    id SERIAL PRIMARY KEY,
    grn_id INT NOT NULL REFERENCES goods_received_notes(id),
    sku VARCHAR(40) NOT NULL,
    received_qty NUMERIC(12, 2) NOT NULL CHECK (received_qty >= 0),
    received_bonus_qty NUMERIC(12, 2) NOT NULL DEFAULT 0
        CHECK (received_bonus_qty >= 0),
    batch_no VARCHAR(60),
    expiry_date DATE
);

CREATE INDEX idx_grn_lines_grn ON grn_lines (grn_id);

-- One audit row per submission, duplicates included, so no unique lookup index.
CREATE TABLE vendor_invoices (
    id SERIAL PRIMARY KEY,
    vendor_scope VARCHAR(120) NOT NULL,
    vendor_id INT REFERENCES vendors(id),
    po_id INT REFERENCES purchase_orders(id),
    grn_id INT REFERENCES goods_received_notes(id),
    po_number_hint VARCHAR(40),
    grn_number_hint VARCHAR(40),
    storage_key TEXT,
    file_sha256 CHAR(64) NOT NULL,
    mime_type VARCHAR(100),
    raw_invoice_ref VARCHAR(200),
    normalized_invoice_ref VARCHAR(200),
    extracted_json JSONB,
    ocr_confidence NUMERIC(4, 2)
        CHECK (ocr_confidence IS NULL OR ocr_confidence BETWEEN 0 AND 1),
    extraction_status VARCHAR(24) NOT NULL DEFAULT 'PENDING_EXTRACTION'
        CHECK (extraction_status IN (
            'PENDING_EXTRACTION', 'EXTRACTED', 'EXTRACTION_FAILED'
        )),
    extraction_error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_vendor_invoices_sha
    ON vendor_invoices (vendor_scope, file_sha256);
CREATE INDEX idx_vendor_invoices_ref
    ON vendor_invoices (vendor_id, normalized_invoice_ref);

CREATE TABLE invoice_blobs (
    vendor_scope VARCHAR(120) NOT NULL,
    file_sha256 CHAR(64) NOT NULL,
    canonical_invoice_id INT NOT NULL REFERENCES vendor_invoices(id),
    extracted_json JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (vendor_scope, file_sha256)
);

CREATE TABLE claimed_invoice_refs (
    vendor_scope VARCHAR(120) NOT NULL,
    normalized_invoice_ref VARCHAR(200) NOT NULL,
    canonical_invoice_id INT NOT NULL REFERENCES vendor_invoices(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (vendor_scope, normalized_invoice_ref)
);

CREATE TABLE match_jobs (
    id UUID PRIMARY KEY,
    invoice_id INT NOT NULL UNIQUE REFERENCES vendor_invoices(id),
    status VARCHAR(20) NOT NULL DEFAULT 'queued'
        CHECK (status IN (
            'queued', 'processing', 'completed', 'needs_review', 'failed'
        )),
    attempts INT NOT NULL DEFAULT 0,
    max_attempts INT NOT NULL DEFAULT 5,
    next_run_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_error TEXT,
    result_json JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (attempts >= 0 AND max_attempts > 0 AND attempts <= max_attempts)
);

CREATE INDEX idx_match_jobs_ready
    ON match_jobs (next_run_at, created_at)
    WHERE status IN ('queued', 'processing');

CREATE TABLE invoice_idempotency (
    vendor_scope VARCHAR(120) NOT NULL,
    idempotency_key VARCHAR(200) NOT NULL,
    request_sha256 CHAR(64) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'in_progress'
        CHECK (status IN ('in_progress', 'completed')),
    invoice_id INT REFERENCES vendor_invoices(id),
    job_id UUID REFERENCES match_jobs(id),
    response_json JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (vendor_scope, idempotency_key)
);

CREATE TABLE reconciliation_cases (
    id SERIAL PRIMARY KEY,
    vendor_invoice_id INT NOT NULL UNIQUE REFERENCES vendor_invoices(id),
    po_id INT REFERENCES purchase_orders(id),
    grn_id INT REFERENCES goods_received_notes(id),
    duplicate_of_invoice_id INT REFERENCES vendor_invoices(id),
    mismatch_type VARCHAR(40) NOT NULL,
    review_flags TEXT[] NOT NULL DEFAULT '{}',
    findings JSONB NOT NULL DEFAULT '[]'::jsonb,
    line_variances JSONB NOT NULL DEFAULT '[]'::jsonb,
    expected_total NUMERIC(12, 2),
    invoiced_total NUMERIC(12, 2),
    total_variance NUMERIC(12, 2),
    status VARCHAR(24) NOT NULL DEFAULT 'OPEN'
        CHECK (status IN ('OPEN', 'FOLLOWUP_SENT', 'RESOLVED')),
    manager_summary TEXT,
    dispute_email_subject TEXT,
    dispute_email_body TEXT,
    resolution_note TEXT,
    resolved_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_reconciliation_cases_status
    ON reconciliation_cases (status, created_at DESC);
