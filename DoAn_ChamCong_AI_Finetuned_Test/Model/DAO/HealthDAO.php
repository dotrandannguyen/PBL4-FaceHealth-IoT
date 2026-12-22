<?php
declare(strict_types=1);

require_once __DIR__ . '/../Database/Database.php';

final class HealthDAO
{
    /** Match the nearest status by employee and time; SK is the health-reading alias. */
    public const STATUS_PROJECTION_SQL = <<<'SQL'
        (
            SELECT TT.MaBieuHien
            FROM LichSuTrangThai TT
            WHERE TT.MaNV = SK.MaNV
              AND ABS(TIMESTAMPDIFF(SECOND, TT.ThoiGian, SK.ThoiGian)) <= 90
            ORDER BY ABS(TIMESTAMPDIFF(SECOND, TT.ThoiGian, SK.ThoiGian)) ASC, TT.MaTT DESC
            LIMIT 1
        ) AS MaBieuHien
        SQL;

    public function __construct(private ?PDO $statisticsConnection = null) {}

    /** Count persisted classifications directly, once per status (never via the nearest-reading join). */
    public function findStatusStatistics(int $employeeId, string $fromDate, string $toDate): array
    {
        return $this->statusStatisticsRows($employeeId, $fromDate, $toDate, '')[0] ?? [];
    }

    /** Admin uses the same valid-result denominator, optionally filtered by employee and name. */
    public function findAdminStatusStatistics(array $filters): array
    {
        return $this->statusStatisticsRows(
            $filters['employee_id'], $filters['from_date'], $filters['to_date'], $filters['keyword']
        );
    }

    private function statusStatisticsRows(?int $employeeId, string $fromDate, string $toDate, string $keyword): array
    {
        $pdo = $this->statisticsConnection ?? Database::getConnection();
        $join = ['TT.MaNV = NV.MaNV', 'TT.MaBieuHien IN (1, 2)', 'TT.ThoiGian IS NOT NULL'];
        $where = [Database::activeEmployeePredicate('NV', $pdo)];
        $params = [];
        if ($fromDate !== '') {
            $join[] = 'TT.ThoiGian >= :from_date';
            $params['from_date'] = $fromDate . ' 00:00:00';
        }
        if ($toDate !== '') {
            $join[] = 'TT.ThoiGian < :to_exclusive';
            $params['to_exclusive'] = (new DateTimeImmutable($toDate))->modify('+1 day')->format('Y-m-d') . ' 00:00:00';
        }
        if ($employeeId !== null) {
            $where[] = 'NV.MaNV = :employee_id';
            $params['employee_id'] = $employeeId;
        }
        if ($keyword !== '') {
            $where[] = "(CAST(NV.MaNV AS CHAR) LIKE :employee_code
                OR CONCAT('NV', LPAD(NV.MaNV, 3, '0')) LIKE :formatted_employee_code
                OR NV.HoTen LIKE :employee_name)";
            $pattern = '%' . $keyword . '%';
            $params['employee_code'] = $pattern;
            $params['formatted_employee_code'] = $pattern;
            $params['employee_name'] = $pattern;
        }

        $statement = $pdo->prepare(
            'SELECT NV.MaNV, NV.HoTen,
                COUNT(CASE WHEN TT.MaBieuHien = 1 THEN 1 END) AS NormalCount,
                COUNT(CASE WHEN TT.MaBieuHien = 2 THEN 1 END) AS FatigueCount,
                COUNT(DISTINCT DATE(TT.ThoiGian)) AS RecordedDays
            FROM NhanVien NV
            LEFT JOIN LichSuTrangThai TT ON ' . implode(' AND ', $join) .
            ' WHERE ' . implode(' AND ', $where) .
            ' GROUP BY NV.MaNV, NV.HoTen ORDER BY NV.MaNV'
        );
        $statement->execute($params);
        return $statement->fetchAll(PDO::FETCH_ASSOC);
    }

    /** Check the employee foreign-key target before accepting a device test reading. */
    public function employeeExists(int $employeeId): bool
    {
        $pdo = Database::getConnection();
        $activeEmployee = Database::activeEmployeePredicate('', $pdo);
        $statement = $pdo->prepare(
            'SELECT 1 FROM NhanVien WHERE MaNV = :employee_id AND ' . $activeEmployee . ' LIMIT 1'
        );
        $statement->execute(['employee_id' => $employeeId]);

        return $statement->fetchColumn() !== false;
    }

    /** Insert a validated operational sensor reading using the database server clock. */
    public function insertDeviceReading(int $employeeId, int $heartRate, float $spo2): int
    {
        $pdo = Database::getConnection();
        $statement = $pdo->prepare(<<<'SQL'
            INSERT INTO LichSuSucKhoe (MaNV, NhipTim, SpO2, ThoiGian)
            VALUES (:employee_id, :heart_rate, :spo2, CURRENT_TIMESTAMP(3))
            SQL);
        $statement->execute([
            'employee_id' => $employeeId,
            'heart_rate' => $heartRate,
            'spo2' => $spo2,
        ]);

        return (int)$pdo->lastInsertId();
    }

    /** Persist one AI2 fatigue/expression classification into LichSuTrangThai. */
    public function insertFatigueStatus(int $employeeId, int $expressionId): int
    {
        $pdo = Database::getConnection();
        $statement = $pdo->prepare(<<<'SQL'
            INSERT INTO LichSuTrangThai (MaNV, MaBieuHien, ThoiGian)
            VALUES (:employee_id, :expression_id, CURRENT_TIMESTAMP(3))
            SQL);
        $statement->execute([
            'employee_id' => $employeeId,
            'expression_id' => $expressionId,
        ]);

        return (int)$pdo->lastInsertId();
    }

    /** @deprecated Use insertDeviceReading for operational sensor data. */
    public function insertDeviceTestReading(int $employeeId, int $heartRate, float $spo2): int
    {
        return $this->insertDeviceReading($employeeId, $heartRate, $spo2);
    }

    public function findEmployees(): array
    {
        $pdo = Database::getConnection();
        $activeEmployee = Database::activeEmployeePredicate('', $pdo);
        return $pdo->query(<<<SQL
            SELECT MaNV, HoTen
            FROM NhanVien
            WHERE {$activeEmployee}
            ORDER BY MaNV
            SQL)->fetchAll();
    }

    /** Truy vấn lịch sử sức khỏe theo filter và phân trang bằng SQL. */
    public function findHistory(array $filters, int $page, int $pageSize): array
    {
        $fromSql = <<<'SQL'
            FROM LichSuSucKhoe SK
            INNER JOIN NhanVien NV ON NV.MaNV = SK.MaNV
            SQL;
        [$whereSql, $params] = $this->historyFilterSql($filters);
        $pdo = Database::getConnection();

        $count = $pdo->prepare('SELECT COUNT(*) ' . $fromSql . $whereSql);
        $count->execute($params);
        $totalRows = (int)$count->fetchColumn();

        $offset = ($page - 1) * $pageSize;
        $statusProjection = self::STATUS_PROJECTION_SQL;
        $statement = $pdo->prepare(<<<SQL
            SELECT SK.MaSK, SK.MaNV, NV.HoTen, SK.NhipTim, SK.SpO2, SK.ThoiGian,
                   {$statusProjection}
            {$fromSql}
            {$whereSql}
            ORDER BY SK.ThoiGian DESC, SK.MaSK DESC
            LIMIT :limit OFFSET :offset
            SQL);
        foreach ($params as $name => $value) {
            $statement->bindValue(':' . $name, $value);
        }
        $statement->bindValue(':limit', $pageSize, PDO::PARAM_INT);
        $statement->bindValue(':offset', $offset, PDO::PARAM_INT);
        $statement->execute();

        return ['records' => $statement->fetchAll(), 'total' => $totalRows];
    }

    /** Lấy chuỗi dữ liệu sức khỏe giới hạn để vẽ biểu đồ Monitoring. */
    public function findChartData(array $filters, int $limit = 20): array
    {
        [$whereSql, $params] = $this->historyFilterSql($filters);
        $statement = Database::getConnection()->prepare(<<<SQL
            SELECT NV.HoTen, SK.NhipTim, SK.ThoiGian
            FROM LichSuSucKhoe SK
            INNER JOIN NhanVien NV ON NV.MaNV = SK.MaNV
            {$whereSql}
            ORDER BY SK.ThoiGian DESC, SK.MaSK DESC
            LIMIT :limit
            SQL);
        foreach ($params as $name => $value) {
            $statement->bindValue(':' . $name, $value);
        }
        $statement->bindValue(':limit', $limit, PDO::PARAM_INT);
        $statement->execute();

        return array_reverse($statement->fetchAll());
    }

    private function historyFilterSql(array $filters): array
    {
        $where = [Database::activeEmployeePredicate('NV')];
        $params = [];
        if ($filters['from_date'] !== '') {
            $where[] = 'SK.ThoiGian >= :from_date';
            $params['from_date'] = $filters['from_date'] . ' 00:00:00';
        }
        if ($filters['to_date'] !== '') {
            $where[] = 'SK.ThoiGian < DATE_ADD(:to_date, INTERVAL 1 DAY)';
            $params['to_date'] = $filters['to_date'] . ' 00:00:00';
        }
        if ($filters['employee_id'] !== null) {
            $where[] = 'SK.MaNV = :employee_id';
            $params['employee_id'] = $filters['employee_id'];
        }
        if ($filters['keyword'] !== '') {
            $where[] = "(
                CAST(SK.MaNV AS CHAR) LIKE :employee_code
                OR CONCAT('NV', LPAD(SK.MaNV, 3, '0')) LIKE :formatted_employee_code
                OR NV.HoTen LIKE :employee_name
            )";
            $pattern = '%' . $filters['keyword'] . '%';
            $params['employee_code'] = $pattern;
            $params['formatted_employee_code'] = $pattern;
            $params['employee_name'] = $pattern;
        }

        return [$where === [] ? '' : ' WHERE ' . implode(' AND ', $where), $params];
    }
}

