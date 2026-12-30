# MedMatch — design notes

## Problem

Hospital procurement receives supplier invoices as PDFs and photos in many
layouts. Before payment, someone has to compare each one with what was ordered
(PO) and what actually arrived (GRN): rates, quantities, bonus strips, VAT,
discounts, batch expiry and repeat billing.

## Principles

- AI transcribes and words; it never decides or calculates.
- Money and quantities are `Decimal` / `NUMERIC(12,2)`.
- Unreadable values are flagged, never guessed.
- Every submission leaves an audit row.
- No patient or PHI data.

## Not covered yet

- Cumulative billing: two different invoice refs against one GRN are not summed.
- Partial deliveries across several GRNs need `grn_number` per invoice; a PO line
  is compared with that one GRN only.
- Authentication, roles, and an editor for vendors, POs and GRNs.
- Regenerating a supplier draft after Prompt 2 has failed.
