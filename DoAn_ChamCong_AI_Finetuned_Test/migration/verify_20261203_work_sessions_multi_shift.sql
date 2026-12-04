-- Read-only post-migration checks. Run only after selecting/importing on the clone.
USE doan_chamcong_ai_finetuned_test;

-- Must return doan_chamcong_ai_finetuned_test.
SELECT DATABASE() AS selected_database;

-- Expected: 4 ledger/config tables, one LoaiCa column, new assignment key = 1,
-- old one-shift key = 0.
SELECT COUNT(*) AS work_session_tables
FROM information_schema.TABLES
WHERE TABLE_SCHEMA = DATABASE()
  AND TABLE_NAME IN ('CauHinhChamCong','PhienChamCong','PhienChamCongDot','PhienChamCongPhanCa');

SELECT COUNT(*) AS shift_type_column
FROM information_schema.COLUMNS
WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'CaLamViec' AND COLUMN_NAME = 'LoaiCa';

SELECT
  SUM(INDEX_NAME = 'UQ_PCN_MaNV_MaCa_Ngay') AS new_assignment_unique_key,
  SUM(INDEX_NAME = 'UQ_PhanCaNhanVien_MaNV_NgayLamViec') AS old_single_shift_key
FROM information_schema.STATISTICS
WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'PhanCaNhanVien'
  AND INDEX_NAME IN ('UQ_PCN_MaNV_MaCa_Ngay','UQ_PhanCaNhanVien_MaNV_NgayLamViec');

-- Legacy ChamCong is retained. These two counts should match for rows migrated
-- by MaCCGoc; the old table itself must also match the pre-migration backup.
SELECT
  (SELECT COUNT(*) FROM ChamCong WHERE GioVao IS NOT NULL) AS legacy_checkins,
  (SELECT COUNT(*) FROM PhienChamCong WHERE MaCCGoc IS NOT NULL) AS mirrored_sessions;

-- A non-zero result signals broken references in the one-time legacy mirror.
SELECT COUNT(*) AS broken_legacy_session_links
FROM PhienChamCong P
LEFT JOIN ChamCong CC ON CC.MaCC = P.MaCCGoc
WHERE P.MaCCGoc IS NOT NULL AND CC.MaCC IS NULL;

-- These are informational counts; compare ChamCong with the verified backup.
SELECT
  (SELECT COUNT(*) FROM PhienChamCong) AS total_sessions,
  (SELECT COUNT(*) FROM PhienChamCongDot) AS session_segments,
  (SELECT COUNT(*) FROM PhienChamCongPhanCa) AS linked_assignments,
  (SELECT COUNT(*) FROM PhanCaNhanVien) AS scheduled_assignments,
  (SELECT COUNT(*) FROM ChamCong) AS legacy_attendance_rows;
