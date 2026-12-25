-- B039: Purchase Order weight-based cost allocation fields
ALTER TABLE purchase_orders ADD COLUMN IF NOT EXISTS freight_cost NUMERIC(15,2) NOT NULL DEFAULT 0;
ALTER TABLE purchase_orders ADD COLUMN IF NOT EXISTS misc_cost NUMERIC(15,2) NOT NULL DEFAULT 0;
ALTER TABLE purchase_orders ADD COLUMN IF NOT EXISTS allocated_cost_total NUMERIC(15,2) NOT NULL DEFAULT 0;
ALTER TABLE purchase_orders ADD COLUMN IF NOT EXISTS allocation_basis VARCHAR(32);
ALTER TABLE purchase_orders ADD COLUMN IF NOT EXISTS cost_allocated_at TIMESTAMP;
ALTER TABLE purchase_orders ADD COLUMN IF NOT EXISTS cost_allocated_by BIGINT;

ALTER TABLE purchase_order_items ADD COLUMN IF NOT EXISTS allocation_weight_kg NUMERIC(15,4);
ALTER TABLE purchase_order_items ADD COLUMN IF NOT EXISTS allocated_freight_cost NUMERIC(15,2);
ALTER TABLE purchase_order_items ADD COLUMN IF NOT EXISTS allocated_misc_cost NUMERIC(15,2);
ALTER TABLE purchase_order_items ADD COLUMN IF NOT EXISTS allocated_cost_total NUMERIC(15,2);
ALTER TABLE purchase_order_items ADD COLUMN IF NOT EXISTS landed_unit_cost NUMERIC(15,4);
