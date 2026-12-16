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
