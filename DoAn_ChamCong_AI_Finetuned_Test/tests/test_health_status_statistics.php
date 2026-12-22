<?php
declare(strict_types=1);

require_once __DIR__ . '/../Model/BO/HealthBO.php';

function verify(bool $condition, string $message): void
{
    if (!$condition) {
        throw new RuntimeException($message);
    }
}

// Self-contained fixture: never connects to the application's database.
$pdo = new PDO('sqlite::memory:', null, null, [
    PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION,
    PDO::ATTR_DEFAULT_FETCH_MODE => PDO::FETCH_ASSOC,
]);
$pdo->exec("CREATE TABLE VaiTro (MaVaiTro INTEGER PRIMARY KEY, TenVaiTro TEXT);
    INSERT INTO VaiTro VALUES (1,'Nhân viên'),(2,'Quản trị viên');
    CREATE TABLE NhanVien (MaNV INTEGER PRIMARY KEY, HoTen TEXT, MaVaiTro INTEGER, DaXoa INTEGER);
    INSERT INTO NhanVien VALUES (1,'An',1,0),(2,'Bình',1,0),(3,'Chưa đo',1,0),(4,'Đã xóa',1,1),(5,'Admin',2,0);
    CREATE TABLE TaiKhoan (MaTK INTEGER PRIMARY KEY, MaNV INTEGER, TenDangNhap TEXT);
    INSERT INTO TaiKhoan VALUES (10,1,'an'),(20,2,'binh');
    CREATE TABLE LichSuTrangThai (MaTT INTEGER PRIMARY KEY, MaNV INTEGER, MaBieuHien INTEGER, ThoiGian TEXT);
    INSERT INTO LichSuTrangThai VALUES
        (1,1,1,'2026-12-03 00:00:00.000'), (2,1,1,'2026-12-03 17:00:00.000'),
        (3,1,2,'2026-12-22 23:59:59.999'), (4,1,1,'2026-12-02 23:59:59.999'),
        (5,1,2,'2026-12-23 00:00:00.000'), (6,1,3,'2026-12-15 10:00:00.000'),
        (7,1,NULL,'2026-12-15 10:00:01.000'), (8,2,2,'2026-12-10 08:00:00.000'),
        (9,4,1,'2026-12-10 08:00:00.000'), (10,5,2,'2026-12-10 08:00:00.000'),
        (11,3,1,NULL);");
$bo = new HealthBO($pdo);
$from = '2026-12-03';
$to = '2026-12-22';
$own = $bo->statusStatistics(1, $from, $to);
verify($own['TotalCount'] === 3 && $own['RecordedDays'] === 2, 'Count valid classifications, distinct days, inclusive endpoints');
verify($own['NormalCount'] === 2 && $own['FatigueCount'] === 1, 'Exclude unknown and out of range');
verify($own['NormalPercent'] === 66.7 && $own['FatiguePercent'] === 33.3, 'Valid denominator and percentage rounding');
$other = $bo->statusStatistics(2, $from, $to);
verify($other['TotalCount'] === 1 && $other['NormalPercent'] === 0.0 && $other['FatiguePercent'] === 100.0, 'All fatigue; no cross-employee inclusion');
$empty = $bo->statusStatistics(3, $from, $to);
verify($empty['TotalCount'] === 0 && $empty['NormalPercent'] === null && $empty['FatiguePercent'] === null, 'Empty classification is not 0%');
verify($bo->statusStatistics(4,$from,$to)['TotalCount'] === 0, 'Deleted employee excluded');
verify($bo->statusStatistics(5,$from,$to)['TotalCount'] === 0, 'Admin excluded');
verify($bo->statusStatistics(1,'','')['TotalCount'] === 5 && $bo->statusStatistics(3,'','')['TotalCount'] === 0, 'Open range still excludes null timestamps');
$now = new DateTimeImmutable('2026-12-21 18:00:00', new DateTimeZone('UTC'));
verify(HealthBO::recentRange(10,$now) === ['2026-12-13','2026-12-22'], '10 days inclusive in local timezone');
verify(HealthBO::recentRange(20,$now) === ['2026-12-03','2026-12-22'], '20 days inclusive in local timezone');

// Invoke the real employee controller and view, with SQLite for authentication and new aggregation.
// Stub only pre-existing attendance/history reads which use MySQL-specific expressions.
require_once __DIR__ . '/../Controller/MyController.php';
$db = new ReflectionProperty(Database::class, 'connection');
$db->setValue(null, $pdo);
$controller = new MyController();
$readFixture = new class {
    public function findProfile(int $id): array { return ['MaNV' => $id, 'HoTen' => 'An']; }
    public function findToday(int $id, string $date): array { return ['shift'=>null,'attendance'=>null]; }
    public function findHealth(int $id): array { return []; }
};
$my = new ReflectionProperty(MyController::class, 'my');
$my->setValue($controller, new MyBO($readFixture));
$_SESSION = ['user_id'=>10, 'ma_nv'=>1, 'is_admin'=>false];
$_GET = ['action'=>'my','tab'=>'monitoring','from_date'=>$from,'to_date'=>$to,'employee_id'=>2];
ob_start();
http_response_code(200);
$controller->index();
$html=(string)ob_get_clean();
verify(http_response_code() === 200, 'Employee controller responds successfully');
verify(str_contains($html,'10 ngày') && str_contains($html,'20 ngày'), 'Presets rendered');
verify(str_contains($html,'2 (66,7%)') && str_contains($html,'1 (33,3%)') && !str_contains($html,'1 (100,0%)'), 'Uses authenticated employee and ignores tampered employee_id');
verify(str_contains($html,'Lịch sử sức khỏe') && str_contains($html,'Thống kê trạng thái'), 'Original history remains separate');
$_GET = ['action'=>'my','tab'=>'monitoring','from_date'=>$to,'to_date'=>$from];
ob_start();
$controller->index();
$html=(string)ob_get_clean();
verify(str_contains($html,'Ngày bắt đầu không được sau ngày kết thúc') && !str_contains($html,'2 (66,7%)'), 'Invalid date range does not expose misleading result');
$_GET = ['action'=>'my','tab'=>'monitoring','from_date'=>'2026-01-01','to_date'=>'2026-01-02'];
ob_start();
$controller->index();
$html=(string)ob_get_clean();
verify(str_contains($html,'—') && !str_contains($html,'0 (0,0%)'), 'No data is not shown as a percentage');
// Verify administrator aggregation with actual SQLite SQL, plus the existing MVC entry point.
$pdo->sqliteCreateFunction('CONCAT', static fn(...$parts): string => implode('', $parts));
$pdo->sqliteCreateFunction('LPAD', static fn($value, $length, $pad): string => str_pad((string)$value, (int)$length, $pad, STR_PAD_LEFT));
$pdo->exec("INSERT INTO TaiKhoan VALUES (50,5,'admin')");
$adminFilters = ['from_date'=>$from,'to_date'=>$to,'employee_id'=>null,'keyword'=>''];
$adminRows = $bo->adminStatusStatistics($adminFilters);
verify(count($adminRows) === 3, 'Admin includes only active employees with or without results');
verify($adminRows[0]['MaNV'] === 1 && $adminRows[0]['NormalPercent'] === 66.7 && $adminRows[1]['FatiguePercent'] === 100.0, 'Separate per-employee denominators');
verify($adminRows[2]['TotalCount'] === 0 && $adminRows[2]['NormalPercent'] === null, 'Admin no data marker');
verify(count($bo->adminStatusStatistics(array_replace($adminFilters,['employee_id'=>1]))) === 1, 'Admin exact employee filter');
verify($bo->adminStatusStatistics(array_replace($adminFilters,['keyword'=>'NV002']))[0]['MaNV'] === 2, 'Admin formatted employee code filter');
verify($bo->adminStatusStatistics(array_replace($adminFilters,['keyword'=>'Bình']))[0]['MaNV'] === 2, 'Admin name filter');
verify($bo->adminStatusStatistics(array_replace($adminFilters,['keyword'=>"' OR 1=1 --"])) === [], 'Bound keyword prevents SQL injection');

require_once __DIR__ . '/../Controller/MonitoringController.php';
$adminController = new MonitoringController();
$fakeHistory = new class($pdo) {
    public function __construct(private PDO $pdo) {}
    public function findEmployees(): array {
        return $this->pdo->query('SELECT MaNV, HoTen FROM NhanVien WHERE DaXoa=0 AND MaVaiTro=1 ORDER BY MaNV')->fetchAll();
    }
    public function findHistory(array $filters,int $page,int $size): array { return ['total'=>0,'records'=>[]]; }
    public function findAdminStatusStatistics(array $filters): array {
        return (new HealthDAO($this->pdo))->findAdminStatusStatistics($filters);
    }
};
$adminHealth = new ReflectionProperty(MonitoringController::class, 'health');
$adminHealth->setValue($adminController, new HealthBO($fakeHistory));
$_SESSION = ['user_id'=>50,'is_admin'=>true];
$_GET = ['action'=>'monitoring','from_date'=>$from,'to_date'=>$to];
ob_start();
http_response_code(200);
$adminController->index();
$html=(string)ob_get_clean();
verify(http_response_code() === 200, 'Admin controller responds successfully');
verify(str_contains($html,'Thống kê trạng thái theo nhân viên') && str_contains($html,'10 ngày') && str_contains($html,'20 ngày'), 'Admin statistics and presets rendered');
verify(str_contains($html,'NV001') && str_contains($html,'2 (66,7%)') && str_contains($html,'1 (100,0%)') && str_contains($html,'—'), 'Admin table shows both employees and undefined rate');
$_GET = ['action'=>'monitoring','from_date'=>$from,'to_date'=>$to,'employee_id'=>1];
ob_start();
$adminController->index();
$html=(string)ob_get_clean();
verify(str_contains($html,'2 (66,7%)') && !str_contains($html,'1 (100,0%)'), 'Admin selected employee excludes other rates');
$_GET = ['action'=>'monitoring','from_date'=>$to,'to_date'=>$from];
ob_start();
$adminController->index();
$html=(string)ob_get_clean();
verify(str_contains($html,'Ngày bắt đầu không được sau ngày kết thúc') && !str_contains($html,'2 (66,7%)'), 'Invalid administrator range does not show a misleading rate');

echo "PASS: health statistics, 28 assertions (employee + admin counts, filters, permissions, controllers and views).\n";
