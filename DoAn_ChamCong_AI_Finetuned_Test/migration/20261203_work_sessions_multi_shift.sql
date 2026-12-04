-- PBL4 work-session/multi-shift migration for MariaDB 10.4+
-- Selects the clone explicitly; never run this against the source database.
-- Run only after a verified backup and with an authorized DDL account.
-- Preserves all legacy ChamCong rows and copies them into a legacy-linked session ledger.
USE doan_chamcong_ai_finetuned_test;
SET @db = DATABASE();
SET @ddl = IF(
  (SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=@db AND TABLE_NAME='CaLamViec' AND COLUMN_NAME='LoaiCa')=0,
  'ALTER TABLE CaLamViec ADD COLUMN LoaiCa VARCHAR(16) NOT NULL DEFAULT ''THUONG'' AFTER GioKetThuc',
  'SELECT 1'
);
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- Create the replacement key before dropping the old key. MariaDB binds the
-- employee foreign-key support index to the existing unique index otherwise.
SET @ddl = IF(
  (SELECT COUNT(*) FROM information_schema.STATISTICS WHERE TABLE_SCHEMA=@db AND TABLE_NAME='PhanCaNhanVien' AND INDEX_NAME='UQ_PCN_MaNV_MaCa_Ngay')=0,
  'ALTER TABLE PhanCaNhanVien ADD UNIQUE KEY UQ_PCN_MaNV_MaCa_Ngay (MaNV,MaCa,NgayLamViec)',
  'SELECT 1'
);
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;
SET @ddl = IF(
  (SELECT COUNT(*) FROM information_schema.STATISTICS WHERE TABLE_SCHEMA=@db AND TABLE_NAME='PhanCaNhanVien' AND INDEX_NAME='UQ_PhanCaNhanVien_MaNV_NgayLamViec')>0,
  'ALTER TABLE PhanCaNhanVien DROP INDEX UQ_PhanCaNhanVien_MaNV_NgayLamViec',
  'SELECT 1'
);
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;

CREATE TABLE IF NOT EXISTS CauHinhChamCong (
  MaCauHinh VARCHAR(64) NOT NULL PRIMARY KEY,
  GiaTri VARCHAR(255) NOT NULL,
  CapNhatLuc DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
INSERT INTO CauHinhChamCong(MaCauHinh,GiaTri) VALUES('WORK_SESSION_MERGE_GAP_MINUTES','30')
ON DUPLICATE KEY UPDATE GiaTri=GiaTri;

CREATE TABLE IF NOT EXISTS PhienChamCong (
  MaPhien BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  MaNV INT NOT NULL,
  MaTB INT NULL,
  DuKienVao DATETIME NULL,
  DuKienRa DATETIME NULL,
  GioVao DATETIME NULL,
  GioRa DATETIME NULL,
  AnhVao LONGBLOB NULL,
  AnhRa LONGBLOB NULL,
  TrangThai VARCHAR(24) NOT NULL DEFAULT 'OPEN',
  MaCCGoc INT NULL,
  TaoLuc DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CapNhatLuc DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  UNIQUE KEY UQ_PhienChamCong_MaCCGoc(MaCCGoc),
  KEY IX_PhienChamCong_MaNV_GioVao(MaNV,GioVao),
  KEY IX_PhienChamCong_Open(MaNV,TrangThai,GioVao),
  CONSTRAINT FK_PhienChamCong_NhanVien FOREIGN KEY(MaNV) REFERENCES NhanVien(MaNV),
  CONSTRAINT FK_PhienChamCong_ThietBi FOREIGN KEY(MaTB) REFERENCES ThietBi(MaTB)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

SET @ddl = IF((SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=@db AND TABLE_NAME='PhienChamCong' AND COLUMN_NAME='DuKienVao')=0, 'ALTER TABLE PhienChamCong ADD COLUMN DuKienVao DATETIME NULL AFTER MaTB', 'SELECT 1');
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;
SET @ddl = IF((SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=@db AND TABLE_NAME='PhienChamCong' AND COLUMN_NAME='DuKienRa')=0, 'ALTER TABLE PhienChamCong ADD COLUMN DuKienRa DATETIME NULL AFTER DuKienVao', 'SELECT 1');
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;

CREATE TABLE IF NOT EXISTS PhienChamCongDot (
  MaDot BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  MaPhien BIGINT UNSIGNED NOT NULL,
  GioVao DATETIME NOT NULL,
  GioRa DATETIME NULL,
  AnhVao LONGBLOB NULL,
  AnhRa LONGBLOB NULL,
  TaoLuc DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CapNhatLuc DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  KEY IX_PCCDot_Phien_ThoiGian(MaPhien,GioVao),
  CONSTRAINT FK_PCCDot_Phien FOREIGN KEY(MaPhien) REFERENCES PhienChamCong(MaPhien) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS PhienChamCongPhanCa (
  MaPhien BIGINT UNSIGNED NOT NULL,
  MaPhanCa INT NOT NULL,
  PRIMARY KEY(MaPhien,MaPhanCa),
  CONSTRAINT FK_PCCPC_Phien FOREIGN KEY(MaPhien) REFERENCES PhienChamCong(MaPhien) ON DELETE CASCADE,
  CONSTRAINT FK_PCCPC_PhanCa FOREIGN KEY(MaPhanCa) REFERENCES PhanCaNhanVien(MaPhanCa)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Keep the old ledger untouched; this is an additive one-time mirror, keyed by MaCCGoc.
INSERT IGNORE INTO PhienChamCong(MaNV,MaTB,GioVao,GioRa,AnhVao,AnhRa,TrangThai,MaCCGoc)
SELECT MaNV,MaTB,GioVao,GioRa,AnhVao,AnhRa,
       CASE WHEN GioVao IS NULL THEN 'MISSING_IN' WHEN GioRa IS NULL THEN 'MISSING_OUT' ELSE 'CLOSED' END,
       MaCC
FROM ChamCong
WHERE GioVao IS NOT NULL;

INSERT INTO PhienChamCongDot(MaPhien,GioVao,GioRa,AnhVao,AnhRa)
SELECT P.MaPhien,P.GioVao,P.GioRa,P.AnhVao,P.AnhRa
FROM PhienChamCong P
WHERE P.GioVao IS NOT NULL
  AND NOT EXISTS (SELECT 1 FROM PhienChamCongDot D WHERE D.MaPhien=P.MaPhien);

INSERT IGNORE INTO PhienChamCongPhanCa(MaPhien,MaPhanCa)
SELECT P.MaPhien, PCN.MaPhanCa
FROM PhienChamCong P
JOIN ChamCong CC ON CC.MaCC=P.MaCCGoc
JOIN PhanCaNhanVien PCN ON PCN.MaNV=CC.MaNV AND PCN.MaCa=CC.MaCa
JOIN CaLamViec CLV ON CLV.MaCa=PCN.MaCa
WHERE DATE(PCN.NgayLamViec)=DATE(CC.GioVao)
   OR (CLV.GioKetThuc<=CLV.GioBatDau AND DATE(PCN.NgayLamViec)=DATE_SUB(DATE(CC.GioVao),INTERVAL 1 DAY)
       AND TIME(CC.GioVao)<=CLV.GioKetThuc);

-- No legacy table or attendance data is deleted or rewritten by this migration.
