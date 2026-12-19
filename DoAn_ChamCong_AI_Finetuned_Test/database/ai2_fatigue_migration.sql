-- AI2: reference labels and per-employee classification history.
-- Run only in the selected PBL4 MariaDB database after the base schema.
SET NAMES utf8mb4;

CREATE TABLE IF NOT EXISTS `danhmucbieuhien` (
  `MaBieuHien` int(11) NOT NULL AUTO_INCREMENT,
  `TenBieuHien` varchar(100) DEFAULT NULL,
  `MoTa` varchar(255) DEFAULT NULL,
  PRIMARY KEY (`MaBieuHien`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

-- HealthBO maps Normal to 1 and Fatigue to 2. Keep labels already in legacy databases.
INSERT INTO `danhmucbieuhien` (`MaBieuHien`, `TenBieuHien`, `MoTa`)
SELECT 1, 'Bình thường', 'Không phát hiện dấu hiệu mệt mỏi'
WHERE NOT EXISTS (SELECT 1 FROM `danhmucbieuhien` WHERE `MaBieuHien` = 1);

INSERT INTO `danhmucbieuhien` (`MaBieuHien`, `TenBieuHien`, `MoTa`)
SELECT 2, 'Mệt mỏi', 'AI2 phát hiện dấu hiệu mệt mỏi'
WHERE NOT EXISTS (SELECT 1 FROM `danhmucbieuhien` WHERE `MaBieuHien` = 2);

CREATE TABLE IF NOT EXISTS `lichsutrangthai` (
  `MaTT` int(11) NOT NULL AUTO_INCREMENT,
  `MaNV` int(11) DEFAULT NULL,
  `MaBieuHien` int(11) DEFAULT NULL,
  `ThoiGian` datetime(3) DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (`MaTT`),
  KEY `IX_LichSuTrangThai_BieuHien` (`MaBieuHien`),
  KEY `IX_LichSuTrangThai_NhanVien_ThoiGian` (`MaNV`, `ThoiGian`, `MaTT`),
  CONSTRAINT `FK_LichSuTrangThai_BieuHien` FOREIGN KEY (`MaBieuHien`) REFERENCES `danhmucbieuhien` (`MaBieuHien`),
  CONSTRAINT `FK_LichSuTrangThai_NhanVien` FOREIGN KEY (`MaNV`) REFERENCES `nhanvien` (`MaNV`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

-- Add the lookup index on upgrades too, without touching any legacy rows.
CREATE INDEX IF NOT EXISTS `IX_LichSuTrangThai_NhanVien_ThoiGian`
  ON `lichsutrangthai` (`MaNV`, `ThoiGian`, `MaTT`);
