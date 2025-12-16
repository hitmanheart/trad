# Release Notes

## 2025-11-22
- Removed legacy path `strategies.moe.moe_training_engine_impl`; single source of truth is `strategies.moe.moe_training_engine`.
- If any external scripts imported the old module path, update imports to use `strategies.moe.moe_training_engine`.
