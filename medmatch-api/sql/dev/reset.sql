-- DESTRUCTIVE: drops every MedMatch table and its data, then rebuilds and reseeds.
-- Run from the medmatch-api directory against the medmatch database only:
--   psql "postgresql://postgres:postgres@localhost:5432/medmatch" -f sql/dev/reset.sql
\set ON_ERROR_STOP on

DROP TABLE IF EXISTS
    reconciliation_cases, invoice_idempotency, match_jobs, claimed_invoice_refs,
    invoice_blobs, vendor_invoices, grn_lines, goods_received_notes,
    purchase_order_lines, purchase_orders, vendors
CASCADE;

\ir ../001_schema.sql
\ir ../002_seed.sql
