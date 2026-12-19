-- PBL4 AI2 demo: 22 tables and AI2 reference labels. No employee data, credentials, or DROP statements.
-- Import into a NEW EMPTY scratch database selected separately.
-- Not a full deployment seed; no accounts or sample histories are included.
-- Keeps device test, original/Fine-tuned galleries, and both attendance models.
SET NAMES utf8mb4;
SET @PBL4_PREV_FK_CHECKS = @@SESSION.FOREIGN_KEY_CHECKS;
SET SESSION FOREIGN_KEY_CHECKS = 0;

CREATE TABLE `calamviec` (
  `MaCa` int(11) NOT NULL AUTO_INCREMENT,
  `TenCa` varchar(100) NOT NULL,
  `GioBatDau` time NOT NULL,
  `GioKetThuc` time NOT NULL,
  `LoaiCa` varchar(16) NOT NULL DEFAULT 'THUONG',
  `TrangThai` tinyint(1) NOT NULL DEFAULT 1,
  PRIMARY KEY (`MaCa`)
) ENGINE=InnoDB AUTO_INCREMENT=79 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

CREATE TABLE `cauhinhchamcong` (
  `MaCauHinh` varchar(64) NOT NULL,
  `GiaTri` varchar(255) NOT NULL,
  `CapNhatLuc` datetime NOT NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  PRIMARY KEY (`MaCauHinh`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

CREATE TABLE `chamcong` (
  `MaCC` int(11) NOT NULL AUTO_INCREMENT,
  `MaNV` int(11) DEFAULT NULL,
  `GioVao` datetime(3) DEFAULT NULL,
  `GioRa` datetime(3) DEFAULT NULL,
  `MaTB` int(11) DEFAULT NULL,
  `MaCa` int(11) DEFAULT NULL,
  `AnhVao` longblob DEFAULT NULL,
  `AnhRa` longblob DEFAULT NULL,
  PRIMARY KEY (`MaCC`),
  KEY `IX_ChamCong_MaNV_GioVao` (`MaNV`,`GioVao`),
  KEY `FK__ChamCong__MaTB__5441852A` (`MaTB`),
  KEY `FK_ChamCong_CaLamViec` (`MaCa`),
  CONSTRAINT `FK_ChamCong_CaLamViec` FOREIGN KEY (`MaCa`) REFERENCES `calamviec` (`MaCa`),
  CONSTRAINT `FK__ChamCong__MaNV__534D60F1` FOREIGN KEY (`MaNV`) REFERENCES `nhanvien` (`MaNV`),
  CONSTRAINT `FK__ChamCong__MaTB__5441852A` FOREIGN KEY (`MaTB`) REFERENCES `thietbi` (`MaTB`)
) ENGINE=InnoDB AUTO_INCREMENT=85 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

CREATE TABLE `deviceintegrationtest` (
  `MaTest` int(11) NOT NULL AUTO_INCREMENT,
  `LoaiDuLieu` varchar(20) NOT NULL,
  `MaNV` int(11) DEFAULT NULL,
  `TenFile` varchar(255) DEFAULT NULL,
  `Anh` longblob DEFAULT NULL,
  `NhipTim` int(11) DEFAULT NULL,
  `SpO2` double DEFAULT NULL,
  `ThoiGian` datetime(3) NOT NULL DEFAULT current_timestamp(3),
  PRIMARY KEY (`MaTest`)
) ENGINE=InnoDB AUTO_INCREMENT=17 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

CREATE TABLE `faceembedding` (
  `MaEmbedding` int(11) NOT NULL AUTO_INCREMENT,
  `MaNV` int(11) NOT NULL,
  `VectorData` longblob NOT NULL,
  `AnhKhuonMat` longblob DEFAULT NULL,
  `SoChieu` int(11) NOT NULL DEFAULT 512,
  `ThoiGianTao` datetime(3) DEFAULT current_timestamp(3),
  PRIMARY KEY (`MaEmbedding`),
  KEY `FK_FaceEmbedding_NhanVien` (`MaNV`),
  CONSTRAINT `FK_FaceEmbedding_NhanVien` FOREIGN KEY (`MaNV`) REFERENCES `nhanvien` (`MaNV`)
) ENGINE=InnoDB AUTO_INCREMENT=1052 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

CREATE TABLE `faceembedding_finetuned` (
  `MaEmbedding` int(11) NOT NULL AUTO_INCREMENT,
  `MaNV` int(11) NOT NULL,
  `VectorData` longblob NOT NULL,
  `AnhKhuonMat` longblob DEFAULT NULL,
  `SoChieu` int(11) NOT NULL DEFAULT 512,
  `ThoiGianTao` datetime(3) DEFAULT current_timestamp(3),
  PRIMARY KEY (`MaEmbedding`),
  KEY `FK_FaceEmbedding_NhanVien` (`MaNV`),
  CONSTRAINT `FK_FaceEmbedding_Finetuned_NhanVien` FOREIGN KEY (`MaNV`) REFERENCES `nhanvien` (`MaNV`)
) ENGINE=InnoDB AUTO_INCREMENT=12 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

CREATE TABLE `lichsuquet` (
  `MaLanQuet` int(11) NOT NULL AUTO_INCREMENT,
  `MaNV` int(11) DEFAULT NULL,
  `MaTB` int(11) DEFAULT NULL,
  `MaCa` int(11) DEFAULT NULL,
  `MaLyDo` int(11) NOT NULL,
  `ThoiGianQuet` datetime NOT NULL DEFAULT current_timestamp(),
  `AnhQuet` longblob NOT NULL,
  `SoKhuonMat` tinyint(3) unsigned DEFAULT NULL,
  `DoTinCay` decimal(5,4) DEFAULT NULL,
  `ChiTiet` varchar(255) DEFAULT NULL,
  PRIMARY KEY (`MaLanQuet`),
  KEY `IX_LichSuQuet_ThoiGian` (`ThoiGianQuet`),
  KEY `IX_LichSuQuet_NhanVien_ThoiGian` (`MaNV`,`ThoiGianQuet`),
  KEY `FK_LichSuQuet_CaLamViec` (`MaCa`),
  KEY `IX_LichSuQuet_MaLyDo` (`MaLyDo`),
  KEY `IX_LichSuQuet_ThietBi_MaLyDo_ThoiGian` (`MaTB`,`MaLyDo`,`ThoiGianQuet`),
  CONSTRAINT `FK_LichSuQuet_CaLamViec` FOREIGN KEY (`MaCa`) REFERENCES `calamviec` (`MaCa`),
  CONSTRAINT `FK_LichSuQuet_LoaiLyDoQuet` FOREIGN KEY (`MaLyDo`) REFERENCES `loailydoquet` (`MaLyDo`),
  CONSTRAINT `FK_LichSuQuet_NhanVien` FOREIGN KEY (`MaNV`) REFERENCES `nhanvien` (`MaNV`),
  CONSTRAINT `FK_LichSuQuet_ThietBi` FOREIGN KEY (`MaTB`) REFERENCES `thietbi` (`MaTB`)
) ENGINE=InnoDB AUTO_INCREMENT=107 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

CREATE TABLE `lichsusuckhoe` (
  `MaSK` int(11) NOT NULL AUTO_INCREMENT,
  `MaNV` int(11) DEFAULT NULL,
  `NhipTim` int(11) DEFAULT NULL,
  `SpO2` double DEFAULT NULL,
  `ThoiGian` datetime(3) DEFAULT current_timestamp(3),
  PRIMARY KEY (`MaSK`),
  KEY `FK__LichSuSucK__MaNV__5535A963` (`MaNV`),
  CONSTRAINT `FK__LichSuSucK__MaNV__5535A963` FOREIGN KEY (`MaNV`) REFERENCES `nhanvien` (`MaNV`)
) ENGINE=InnoDB AUTO_INCREMENT=19 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

CREATE TABLE `loailydoquet` (
  `MaLyDo` int(11) NOT NULL AUTO_INCREMENT,
  `MaCode` varchar(50) NOT NULL,
  `TenLyDo` varchar(100) NOT NULL,
  `MoTa` varchar(255) DEFAULT NULL,
  `TrangThai` tinyint(1) NOT NULL DEFAULT 1,
  PRIMARY KEY (`MaLyDo`),
  UNIQUE KEY `UQ_LoaiLyDoQuet_MaCode` (`MaCode`)
) ENGINE=InnoDB AUTO_INCREMENT=6 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

CREATE TABLE `nhanvien` (
  `MaNV` int(11) NOT NULL AUTO_INCREMENT,
  `HoTen` varchar(100) DEFAULT NULL,
  `AnhKhuonMat` longtext DEFAULT NULL,
  `MaVaiTro` int(11) DEFAULT NULL,
  `DaXoa` tinyint(1) NOT NULL DEFAULT 0,
  PRIMARY KEY (`MaNV`),
  KEY `FK__NhanVien__MaVaiT__5812160E` (`MaVaiTro`),
  CONSTRAINT `FK__NhanVien__MaVaiT__5812160E` FOREIGN KEY (`MaVaiTro`) REFERENCES `vaitro` (`MaVaiTro`)
) ENGINE=InnoDB AUTO_INCREMENT=58 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

CREATE TABLE `phancanhanvien` (
  `MaPhanCa` int(11) NOT NULL AUTO_INCREMENT,
  `MaNV` int(11) NOT NULL,
  `MaCa` int(11) NOT NULL,
  `NgayLamViec` date NOT NULL,
  PRIMARY KEY (`MaPhanCa`),
  UNIQUE KEY `UQ_PCN_MaNV_MaCa_Ngay` (`MaNV`,`MaCa`,`NgayLamViec`),
  KEY `IX_PhanCaNhanVien_NgayLamViec` (`NgayLamViec`,`MaNV`,`MaCa`),
  KEY `FK_PhanCaNhanVien_CaLamViec` (`MaCa`),
  CONSTRAINT `FK_PhanCaNhanVien_CaLamViec` FOREIGN KEY (`MaCa`) REFERENCES `calamviec` (`MaCa`),
  CONSTRAINT `FK_PhanCaNhanVien_NhanVien` FOREIGN KEY (`MaNV`) REFERENCES `nhanvien` (`MaNV`)
) ENGINE=InnoDB AUTO_INCREMENT=140 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

CREATE TABLE `phienchamcong` (
  `MaPhien` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `MaNV` int(11) NOT NULL,
  `MaTB` int(11) DEFAULT NULL,
  `DuKienVao` datetime DEFAULT NULL,
  `DuKienRa` datetime DEFAULT NULL,
  `GioVao` datetime DEFAULT NULL,
  `GioRa` datetime DEFAULT NULL,
  `AnhVao` longblob DEFAULT NULL,
  `AnhRa` longblob DEFAULT NULL,
  `TrangThai` varchar(24) NOT NULL DEFAULT 'OPEN',
  `MaCCGoc` int(11) DEFAULT NULL,
  `TaoLuc` datetime NOT NULL DEFAULT current_timestamp(),
  `CapNhatLuc` datetime NOT NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  `BoSungVao` JSON DEFAULT NULL,
  `BoSungRa` JSON DEFAULT NULL,
  PRIMARY KEY (`MaPhien`),
  UNIQUE KEY `UQ_PhienChamCong_MaCCGoc` (`MaCCGoc`),
  KEY `IX_PhienChamCong_MaNV_GioVao` (`MaNV`,`GioVao`),
  KEY `IX_PhienChamCong_Open` (`MaNV`,`TrangThai`,`GioVao`),
  KEY `FK_PhienChamCong_ThietBi` (`MaTB`),
  CONSTRAINT `FK_PhienChamCong_NhanVien` FOREIGN KEY (`MaNV`) REFERENCES `nhanvien` (`MaNV`),
  CONSTRAINT `FK_PhienChamCong_ThietBi` FOREIGN KEY (`MaTB`) REFERENCES `thietbi` (`MaTB`)
) ENGINE=InnoDB AUTO_INCREMENT=17 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

CREATE TABLE `phienchamcongdot` (
  `MaDot` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `MaPhien` bigint(20) unsigned NOT NULL,
  `GioVao` datetime NOT NULL,
  `GioRa` datetime DEFAULT NULL,
  `AnhVao` longblob DEFAULT NULL,
  `AnhRa` longblob DEFAULT NULL,
  `TaoLuc` datetime NOT NULL DEFAULT current_timestamp(),
  `CapNhatLuc` datetime NOT NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  PRIMARY KEY (`MaDot`),
  KEY `IX_PCCDot_Phien_ThoiGian` (`MaPhien`,`GioVao`),
  CONSTRAINT `FK_PCCDot_Phien` FOREIGN KEY (`MaPhien`) REFERENCES `phienchamcong` (`MaPhien`) ON DELETE CASCADE
) ENGINE=InnoDB AUTO_INCREMENT=17 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

CREATE TABLE `phienchamcongphanca` (
  `MaPhien` bigint(20) unsigned NOT NULL,
  `MaPhanCa` int(11) NOT NULL,
  PRIMARY KEY (`MaPhien`,`MaPhanCa`),
  KEY `FK_PCCPC_PhanCa` (`MaPhanCa`),
  CONSTRAINT `FK_PCCPC_PhanCa` FOREIGN KEY (`MaPhanCa`) REFERENCES `phancanhanvien` (`MaPhanCa`),
  CONSTRAINT `FK_PCCPC_Phien` FOREIGN KEY (`MaPhien`) REFERENCES `phienchamcong` (`MaPhien`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

CREATE TABLE `taikhoan` (
  `MaTK` int(11) NOT NULL AUTO_INCREMENT,
  `MaNV` int(11) DEFAULT NULL,
  `TenDangNhap` varchar(50) DEFAULT NULL,
  `MatKhau` varchar(255) DEFAULT NULL,
  PRIMARY KEY (`MaTK`),
  UNIQUE KEY `UQ__TaiKhoan__55F68FC0A7B628E6` (`TenDangNhap`),
  KEY `FK__TaiKhoan__MaNV__59063A47` (`MaNV`),
  CONSTRAINT `FK__TaiKhoan__MaNV__59063A47` FOREIGN KEY (`MaNV`) REFERENCES `nhanvien` (`MaNV`)
) ENGINE=InnoDB AUTO_INCREMENT=38 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

CREATE TABLE `thietbi` (
  `MaTB` int(11) NOT NULL AUTO_INCREMENT,
  `LoaiTB` varchar(50) DEFAULT NULL,
  `TrangThai` varchar(50) DEFAULT NULL,
  PRIMARY KEY (`MaTB`)
) ENGINE=InnoDB AUTO_INCREMENT=19 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

CREATE TABLE `vaitro` (
  `MaVaiTro` int(11) NOT NULL AUTO_INCREMENT,
  `TenVaiTro` varchar(50) DEFAULT NULL,
  PRIMARY KEY (`MaVaiTro`)
) ENGINE=InnoDB AUTO_INCREMENT=3 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;

SET SESSION FOREIGN_KEY_CHECKS = @PBL4_PREV_FK_CHECKS;

-- Apply to the already selected PBL4 database after the existing base schema.
-- Actor columns store the authenticated account ID (the standalone admin may be
-- stored in a separate account table). No data rows are seeded or replaced.
CREATE TABLE IF NOT EXISTS lichnghichung (
  Ngay DATE NOT NULL,
  Ten VARCHAR(120) NOT NULL,
  CapNhatBoi INT NOT NULL,
  CapNhatLuc DATETIME NOT NULL,
  PRIMARY KEY (Ngay)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS phepnam (
  MaNV INT NOT NULL,
  Nam SMALLINT UNSIGNED NOT NULL,
  ChinhSach JSON NOT NULL,
  CapNhatBoi INT NOT NULL,
  CapNhatLuc DATETIME NOT NULL,
  PRIMARY KEY (MaNV,Nam),
  KEY IX_PhepNam_Nam (Nam),
  CONSTRAINT FK_PhepNam_NhanVien FOREIGN KEY (MaNV) REFERENCES nhanvien (MaNV)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS yeucaunhanvien (
  MaYeuCau BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  MaNV INT NOT NULL,
  Loai ENUM('leave','correction') NOT NULL,
  TrangThai ENUM('pending','approved','rejected','cancelled') NOT NULL,
  TuNgay DATE NOT NULL,
  DenNgay DATE NOT NULL,
  DuLieu JSON NOT NULL,
  TaoBoi INT NOT NULL,
  TaoLuc DATETIME NOT NULL,
  XuLyBoi INT NULL,
  XuLyLuc DATETIME NULL,
  PRIMARY KEY (MaYeuCau),
  KEY IX_YeuCau_NhanVien_Ngay (MaNV,TuNgay,DenNgay),
  KEY IX_YeuCau_Loai_TrangThai_Ngay (Loai,TrangThai,TuNgay,DenNgay),
  CONSTRAINT FK_YeuCau_NhanVien FOREIGN KEY (MaNV) REFERENCES nhanvien (MaNV),
  CONSTRAINT CK_YeuCau_KhoangNgay CHECK (TuNgay <= DenNgay)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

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
