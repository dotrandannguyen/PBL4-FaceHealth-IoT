# PBL4 Fine-tuned clone

This folder contains the current source snapshot from `C:\DoAn_ChamCong_AI_Finetuned_Test`, added without replacing the repository's existing projects or Git history. The production project and source database were not changed.

## Run locally

1. Install XAMPP MySQL/MariaDB, PHP extensions, and the Python packages listed in `requirements-ai1-clone.txt`.
2. Copy `.env.example` to `.env`, set local credentials, and keep `.env` out of Git.
3. Create/restore `doan_chamcong_ai_finetuned_test` as described in `database/README.md`.
4. Fetch Git LFS assets so the Buffalo-L and Fine-tuned ONNX files under `models/` are available.
5. Start with `scripts/start_test_clone.ps1 -ModelProfile finetuned` from PowerShell.

Local endpoints: web 8081, camera relay 5100, AI1 5101, XAMPP MySQL 3306. The kiosk attendance-write control remains separately configured.