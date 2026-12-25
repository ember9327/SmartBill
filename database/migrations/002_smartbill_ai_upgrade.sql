-- ============================================================================
-- Migration 002: Safe additive upgrade marker for SmartBill v1 -> SmartBill AI
-- Run via: python -m database.db_setup --migrate
-- ============================================================================
-- Note: database/db_setup.py inspects existing tables/columns before executing
-- ALTER statements so existing v1 data is preserved safely without error.
SELECT 1;
