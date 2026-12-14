/*M!999999\- enable the sandbox mode */
-- MariaDB dump 10.19  Distrib 10.11.19-MariaDB, for Win64 (AMD64)
--
-- Host: 127.0.0.1    Database: doan_chamcong_ai_finetuned_test
-- ------------------------------------------------------
-- Server version	10.11.19-MariaDB

/*!40101 SET @OLD_CHARACTER_SET_CLIENT=@@CHARACTER_SET_CLIENT */;
/*!40101 SET @OLD_CHARACTER_SET_RESULTS=@@CHARACTER_SET_RESULTS */;
/*!40101 SET @OLD_COLLATION_CONNECTION=@@COLLATION_CONNECTION */;
/*!40101 SET NAMES utf8mb4 */;
/*!40103 SET @OLD_TIME_ZONE=@@TIME_ZONE */;
/*!40103 SET TIME_ZONE='+00:00' */;
/*!40014 SET @OLD_UNIQUE_CHECKS=@@UNIQUE_CHECKS, UNIQUE_CHECKS=0 */;
/*!40014 SET @OLD_FOREIGN_KEY_CHECKS=@@FOREIGN_KEY_CHECKS, FOREIGN_KEY_CHECKS=0 */;
/*!40101 SET @OLD_SQL_MODE=@@SQL_MODE, SQL_MODE='NO_AUTO_VALUE_ON_ZERO' */;
/*!40111 SET @OLD_SQL_NOTES=@@SQL_NOTES, SQL_NOTES=0 */;

--
-- Current Database: `doan_chamcong_ai_finetuned_test`
--

CREATE DATABASE /*!32312 IF NOT EXISTS*/ `doan_chamcong_ai_finetuned_test` /*!40100 DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci */;

USE `doan_chamcong_ai_finetuned_test`;

--
-- Table structure for table `calamviec`
--

DROP TABLE IF EXISTS `calamviec`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `calamviec` (
  `MaCa` int(11) NOT NULL AUTO_INCREMENT,
  `TenCa` varchar(100) NOT NULL,
  `GioBatDau` time NOT NULL,
  `GioKetThuc` time NOT NULL,
  `LoaiCa` varchar(16) NOT NULL DEFAULT 'THUONG',
  `TrangThai` tinyint(1) NOT NULL DEFAULT 1,
  PRIMARY KEY (`MaCa`)
) ENGINE=InnoDB AUTO_INCREMENT=79 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `canhbao`
--

DROP TABLE IF EXISTS `canhbao`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `canhbao` (
  `MaCB` int(11) NOT NULL AUTO_INCREMENT,
  `MaNV` int(11) DEFAULT NULL,
  `MaLoaiCB` int(11) DEFAULT NULL,
  `NoiDung` varchar(255) DEFAULT NULL,
  `ThoiGian` datetime(3) DEFAULT current_timestamp(3),
  `MaTT` int(11) DEFAULT NULL,
  `MaTB` int(11) DEFAULT NULL,
  PRIMARY KEY (`MaCB`),
  KEY `FK__CanhBao__MaLoaiC__4F7CD00D` (`MaLoaiCB`),
  KEY `FK__CanhBao__MaNV__5070F446` (`MaNV`),
  KEY `FK__CanhBao__MaTB__5165187F` (`MaTB`),
  KEY `FK__CanhBao__MaTT__52593CB8` (`MaTT`),
  CONSTRAINT `FK__CanhBao__MaLoaiC__4F7CD00D` FOREIGN KEY (`MaLoaiCB`) REFERENCES `loaicanhbao` (`MaLoaiCB`),
  CONSTRAINT `FK__CanhBao__MaNV__5070F446` FOREIGN KEY (`MaNV`) REFERENCES `nhanvien` (`MaNV`),
  CONSTRAINT `FK__CanhBao__MaTB__5165187F` FOREIGN KEY (`MaTB`) REFERENCES `thietbi` (`MaTB`),
  CONSTRAINT `FK__CanhBao__MaTT__52593CB8` FOREIGN KEY (`MaTT`) REFERENCES `lichsutrangthai` (`MaTT`)
) ENGINE=InnoDB AUTO_INCREMENT=2 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `cauhinhchamcong`
--

DROP TABLE IF EXISTS `cauhinhchamcong`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `cauhinhchamcong` (
  `MaCauHinh` varchar(64) NOT NULL,
  `GiaTri` varchar(255) NOT NULL,
  `CapNhatLuc` datetime NOT NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  PRIMARY KEY (`MaCauHinh`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `chamcong`
--

DROP TABLE IF EXISTS `chamcong`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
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
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `danhmucbieuhien`
--

DROP TABLE IF EXISTS `danhmucbieuhien`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `danhmucbieuhien` (
  `MaBieuHien` int(11) NOT NULL AUTO_INCREMENT,
  `TenBieuHien` varchar(100) DEFAULT NULL,
  `MoTa` varchar(255) DEFAULT NULL,
  PRIMARY KEY (`MaBieuHien`)
) ENGINE=InnoDB AUTO_INCREMENT=5 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `deviceintegrationtest`
--

DROP TABLE IF EXISTS `deviceintegrationtest`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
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
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `faceembedding`
--

DROP TABLE IF EXISTS `faceembedding`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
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
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `faceembedding_finetuned`
--

DROP TABLE IF EXISTS `faceembedding_finetuned`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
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
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `lichsuquet`
--

DROP TABLE IF EXISTS `lichsuquet`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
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
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `lichsusuckhoe`
--

DROP TABLE IF EXISTS `lichsusuckhoe`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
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
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `lichsutrangthai`
--

DROP TABLE IF EXISTS `lichsutrangthai`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `lichsutrangthai` (
  `MaTT` int(11) NOT NULL AUTO_INCREMENT,
  `MaNV` int(11) DEFAULT NULL,
  `MaBieuHien` int(11) DEFAULT NULL,
  `ThoiGian` datetime(3) DEFAULT current_timestamp(3),
  PRIMARY KEY (`MaTT`),
  KEY `FK__LichSuTra__MaBie__5629CD9C` (`MaBieuHien`),
  KEY `FK__LichSuTran__MaNV__571DF1D5` (`MaNV`),
  CONSTRAINT `FK__LichSuTra__MaBie__5629CD9C` FOREIGN KEY (`MaBieuHien`) REFERENCES `danhmucbieuhien` (`MaBieuHien`),
  CONSTRAINT `FK__LichSuTran__MaNV__571DF1D5` FOREIGN KEY (`MaNV`) REFERENCES `nhanvien` (`MaNV`)
) ENGINE=InnoDB AUTO_INCREMENT=2 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `loaicanhbao`
--

DROP TABLE IF EXISTS `loaicanhbao`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `loaicanhbao` (
  `MaLoaiCB` int(11) NOT NULL AUTO_INCREMENT,
  `TenLoaiCB` varchar(100) DEFAULT NULL,
  PRIMARY KEY (`MaLoaiCB`)
) ENGINE=InnoDB AUTO_INCREMENT=3 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `loailydoquet`
--

DROP TABLE IF EXISTS `loailydoquet`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `loailydoquet` (
  `MaLyDo` int(11) NOT NULL AUTO_INCREMENT,
  `MaCode` varchar(50) NOT NULL,
  `TenLyDo` varchar(100) NOT NULL,
  `MoTa` varchar(255) DEFAULT NULL,
  `TrangThai` tinyint(1) NOT NULL DEFAULT 1,
  PRIMARY KEY (`MaLyDo`),
  UNIQUE KEY `UQ_LoaiLyDoQuet_MaCode` (`MaCode`)
) ENGINE=InnoDB AUTO_INCREMENT=6 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `nhanvien`
--

DROP TABLE IF EXISTS `nhanvien`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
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
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `phancanhanvien`
--

DROP TABLE IF EXISTS `phancanhanvien`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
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
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `phienchamcong`
--

DROP TABLE IF EXISTS `phienchamcong`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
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
  PRIMARY KEY (`MaPhien`),
  UNIQUE KEY `UQ_PhienChamCong_MaCCGoc` (`MaCCGoc`),
  KEY `IX_PhienChamCong_MaNV_GioVao` (`MaNV`,`GioVao`),
  KEY `IX_PhienChamCong_Open` (`MaNV`,`TrangThai`,`GioVao`),
  KEY `FK_PhienChamCong_ThietBi` (`MaTB`),
  CONSTRAINT `FK_PhienChamCong_NhanVien` FOREIGN KEY (`MaNV`) REFERENCES `nhanvien` (`MaNV`),
  CONSTRAINT `FK_PhienChamCong_ThietBi` FOREIGN KEY (`MaTB`) REFERENCES `thietbi` (`MaTB`)
) ENGINE=InnoDB AUTO_INCREMENT=17 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `phienchamcongdot`
--

DROP TABLE IF EXISTS `phienchamcongdot`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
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
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `phienchamcongphanca`
--

DROP TABLE IF EXISTS `phienchamcongphanca`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `phienchamcongphanca` (
  `MaPhien` bigint(20) unsigned NOT NULL,
  `MaPhanCa` int(11) NOT NULL,
  PRIMARY KEY (`MaPhien`,`MaPhanCa`),
  KEY `FK_PCCPC_PhanCa` (`MaPhanCa`),
  CONSTRAINT `FK_PCCPC_PhanCa` FOREIGN KEY (`MaPhanCa`) REFERENCES `phancanhanvien` (`MaPhanCa`),
  CONSTRAINT `FK_PCCPC_Phien` FOREIGN KEY (`MaPhien`) REFERENCES `phienchamcong` (`MaPhien`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `taikhoan`
--

DROP TABLE IF EXISTS `taikhoan`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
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
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `thietbi`
--

DROP TABLE IF EXISTS `thietbi`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `thietbi` (
  `MaTB` int(11) NOT NULL AUTO_INCREMENT,
  `LoaiTB` varchar(50) DEFAULT NULL,
  `TrangThai` varchar(50) DEFAULT NULL,
  PRIMARY KEY (`MaTB`)
) ENGINE=InnoDB AUTO_INCREMENT=19 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `vaitro`
--

DROP TABLE IF EXISTS `vaitro`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!40101 SET character_set_client = utf8mb4 */;
CREATE TABLE `vaitro` (
  `MaVaiTro` int(11) NOT NULL AUTO_INCREMENT,
  `TenVaiTro` varchar(50) DEFAULT NULL,
  PRIMARY KEY (`MaVaiTro`)
) ENGINE=InnoDB AUTO_INCREMENT=3 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping events for database 'doan_chamcong_ai_finetuned_test'
--

--
-- Dumping routines for database 'doan_chamcong_ai_finetuned_test'
--
/*!40103 SET TIME_ZONE=@OLD_TIME_ZONE */;

/*!40101 SET SQL_MODE=@OLD_SQL_MODE */;
/*!40014 SET FOREIGN_KEY_CHECKS=@OLD_FOREIGN_KEY_CHECKS */;
/*!40014 SET UNIQUE_CHECKS=@OLD_UNIQUE_CHECKS */;
/*!40101 SET CHARACTER_SET_CLIENT=@OLD_CHARACTER_SET_CLIENT */;
/*!40101 SET CHARACTER_SET_RESULTS=@OLD_CHARACTER_SET_RESULTS */;
/*!40101 SET COLLATION_CONNECTION=@OLD_COLLATION_CONNECTION */;
/*!40111 SET SQL_NOTES=@OLD_SQL_NOTES */;

-- Dump completed on 2026-12-14 18:23:10
