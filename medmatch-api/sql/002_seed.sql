INSERT INTO riders (name, phone, hub_zone)
VALUES
    ('Synthetic Rider 1', 'TEST-RIDER-01', 'Demo Hub A'),
    ('Synthetic Rider 2', 'TEST-RIDER-02', 'Demo Hub B')
ON CONFLICT (name) DO UPDATE
SET phone = EXCLUDED.phone,
    hub_zone = EXCLUDED.hub_zone;

INSERT INTO orders (
    tracking_code,
    merchant_name,
    merchant_phone,
    customer_name,
    raw_address,
    product_amount,
    delivery_charge,
    advance_paid_amount,
    cod_expected_amount,
    status,
    assigned_rider_id
)
SELECT
    seed.tracking_code,
    'Synthetic Demo Merchant',
    'TEST-MERCHANT',
    'Synthetic Test Customer',
    'Demo address, Dhaka',
    seed.product_amount,
    seed.delivery_charge,
    seed.advance_paid_amount,
    seed.cod_expected_amount,
    'DELIVERED',
    riders.id
FROM (
    VALUES
        ('402', 1780, 70, 0, 1850, 'Synthetic Rider 1'),
        ('403', 2320, 80, 0, 2400, 'Synthetic Rider 2'),
        ('404', 1200, 70, 0, 1270, 'Synthetic Rider 1'),
        ('405', 1420, 80, 0, 1500, 'Synthetic Rider 2'),
        ('601', 2450, 0, 0, 2450, 'Synthetic Rider 1'),
        ('602', 1890, 0, 0, 1890, 'Synthetic Rider 2'),
        ('603', 3200, 0, 0, 3200, 'Synthetic Rider 1'),
        ('604', 1275, 0, 0, 1275, 'Synthetic Rider 2'),
        ('605', 5600, 0, 0, 5600, 'Synthetic Rider 1'),
        ('606', 899, 0, 0, 899, 'Synthetic Rider 2'),
        ('607', 2750, 0, 0, 2750, 'Synthetic Rider 1'),
        ('608', 1450, 0, 0, 1450, 'Synthetic Rider 2')
) AS seed(
    tracking_code,
    product_amount,
    delivery_charge,
    advance_paid_amount,
    cod_expected_amount,
    rider_name
)
JOIN riders ON riders.name = seed.rider_name
ON CONFLICT (tracking_code) DO UPDATE
SET merchant_name = EXCLUDED.merchant_name,
    merchant_phone = EXCLUDED.merchant_phone,
    customer_name = EXCLUDED.customer_name,
    raw_address = EXCLUDED.raw_address,
    product_amount = EXCLUDED.product_amount,
    delivery_charge = EXCLUDED.delivery_charge,
    advance_paid_amount = EXCLUDED.advance_paid_amount,
    cod_expected_amount = EXCLUDED.cod_expected_amount,
    status = EXCLUDED.status,
    assigned_rider_id = EXCLUDED.assigned_rider_id;
