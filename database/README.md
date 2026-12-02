# Database artifacts

- `pbl4_finetuned_schema.sql` is the only SQL artifact committed from this database. It contains DDL for 17 tables and no row data.
- A current full plaintext SQL snapshot is retained in a private local backup outside this repository because the destination repository is public. It contains employee/account data and password hashes, so it must not be copied to a public repository. Share it only through an approved private channel and only with authorized recipients.

The snapshot source was `127.0.0.1:3306`, schema `doan_chamcong_ai_finetuned_test` (MariaDB 10.4.32): 17 tables, 161 rows, including 30 Buffalo and 5 Fine-tuned face-vector rows. Face photos, enrollment source photos, attendance photos, and camera snapshots were omitted. The SQL was restored into a newly created temporary schema and verified at 17 tables/161 rows/35 embeddings; only that temporary schema was removed afterward.