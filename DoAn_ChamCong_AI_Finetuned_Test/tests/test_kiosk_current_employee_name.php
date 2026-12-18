<?php
declare(strict_types=1);

require_once __DIR__ . '/../Controller/KioskController.php';
$pdo = new PDO('sqlite::memory:');
$pdo->setAttribute(PDO::ATTR_ERRMODE, PDO::ERRMODE_EXCEPTION);
$pdo->exec("CREATE TABLE VaiTro (MaVaiTro INTEGER, TenVaiTro TEXT);
    CREATE TABLE NhanVien (MaNV INTEGER, HoTen TEXT, MaVaiTro INTEGER, DaXoa INTEGER DEFAULT 0);
    CREATE TABLE TaiKhoan (MaTK INTEGER, MaNV INTEGER, TenDangNhap TEXT);
    INSERT INTO VaiTro VALUES (2, 'Nhân viên');
    INSERT INTO NhanVien VALUES (23, 'Tên cũ', 2, 0);");
$kiosk = new KioskController(employees: new EmployeeBO($pdo));
$lookup = new ReflectionMethod($kiosk, 'currentEmployeeName');
if ($lookup->invoke($kiosk, 23) !== 'Tên cũ') throw new RuntimeException('Initial employee lookup');
$pdo->exec("UPDATE NhanVien SET HoTen='Tên mới' WHERE MaNV=23");
if ($lookup->invoke($kiosk, 23) !== 'Tên mới') throw new RuntimeException('A rename must show immediately without a new face sample');
if ($lookup->invoke($kiosk, 999) !== null) throw new RuntimeException('Unknown IDs cannot return a stale name');
echo "Kiosk current employee name: 3 checks passed.
";
