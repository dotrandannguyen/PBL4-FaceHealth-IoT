<?php
declare(strict_types=1);

require_once __DIR__ . '/../Database/Database.php';
require_once __DIR__ . '/WorkSessionDAO.php';

final class AttendanceDAO
{
    private ?PDO $connection;

    public function __construct(?PDO $connection = null)
    {
        $this->connection = $connection;
    }

    public function findEmployees(): array
    {
        $connection = $this->connection ?? Database::getConnection();
        $activeEmployee = Database::activeEmployeePredicate('', $connection);
        return $connection->query(<<<SQL
            SELECT MaNV, HoTen
            FROM NhanVien
            WHERE {$activeEmployee}
            ORDER BY MaNV
            SQL)->fetchAll();
    }

    /** Đọc các lượt vào/ra gần nhất để màn hình giám sát cập nhật chỉ đọc. */
    public function findRecentPunches(int $limit = 6): array
    {
        $connection = $this->connection ?? Database::getConnection();
        $activeEmployee = Database::activeEmployeePredicate('NV', $connection);
        $statement = $connection->prepare(<<<SQL
            SELECT MaCC, MaNV, HoTen, MaCa, TenCa, EventTime, PunchType
            FROM (
                SELECT
                    CC.MaCC,
                    CC.MaNV,
                    NV.HoTen,
                    CC.MaCa,
                    CLV.TenCa,
                    CC.GioVao AS EventTime,
                    'IN' AS PunchType
                FROM ChamCong CC
                INNER JOIN NhanVien NV ON NV.MaNV = CC.MaNV
                LEFT JOIN CaLamViec CLV ON CLV.MaCa = CC.MaCa
                WHERE CC.GioVao IS NOT NULL AND {$activeEmployee}

                UNION ALL

                SELECT
                    CC.MaCC,
                    CC.MaNV,
                    NV.HoTen,
                    CC.MaCa,
                    CLV.TenCa,
                    CC.GioRa AS EventTime,
                    'OUT' AS PunchType
                FROM ChamCong CC
                INNER JOIN NhanVien NV ON NV.MaNV = CC.MaNV
                LEFT JOIN CaLamViec CLV ON CLV.MaCa = CC.MaCa
                WHERE CC.GioRa IS NOT NULL AND {$activeEmployee}
            ) AS PunchEvents
            ORDER BY EventTime DESC, MaCC DESC, PunchType DESC
            LIMIT :limit
            SQL);
        $statement->bindValue(':limit', max(1, min(50, $limit)), PDO::PARAM_INT);
        $statement->execute();

        return $statement->fetchAll(PDO::FETCH_ASSOC) ?: [];
    }

    /** Lấy trạng thái từng nhân viên trong ngày, gồm ca và cờ có ảnh bằng chứng. */
    public function findDaily(
        string $date,
        ?int $employeeId = null,
        ?string $keyword = null,
        ?int $limit = null,
        int $offset = 0,
        ?string $status = null
    ): array {
        $connection = $this->connection ?? Database::getConnection();
        [$filter, $params] = $this->employeeFilters($employeeId, $keyword, 'NV');
        $activeEmployee = Database::activeEmployeePredicate('NV', $connection);
        $anomalyOrder = $this->anomalyOrderExpression();
        $filter .= ' AND ' . $activeEmployee;
        $filter .= $this->statusFilter($status, true);
        $start = $date . ' 00:00:00';
        $end = (new DateTimeImmutable($date))->modify('+1 day')->format('Y-m-d') . ' 00:00:00';
        $sql = <<<SQL
            SELECT
                NV.MaNV,
                NV.HoTen,
                CLV.TenCa,
                CLV.GioBatDau,
                CLV.GioKetThuc,
                CC.MaCC,
                CC.GioVao,
                CC.GioRa,
                CASE WHEN COALESCE(OCTET_LENGTH(CC.AnhVao), 0) > 0 THEN 1 ELSE 0 END AS HasImageIn,
                CASE WHEN COALESCE(OCTET_LENGTH(CC.AnhRa), 0) > 0 THEN 1 ELSE 0 END AS HasImageOut
            FROM NhanVien NV
            LEFT JOIN PhanCaNhanVien PCN
                ON PCN.MaNV = NV.MaNV AND PCN.NgayLamViec = :work_date
            LEFT JOIN CaLamViec CLV ON CLV.MaCa = PCN.MaCa
            LEFT JOIN ChamCong CC ON CC.MaCC = (
                SELECT CC2.MaCC
                FROM ChamCong CC2
                WHERE CC2.MaNV = NV.MaNV
                    AND CC2.GioVao >= :attendance_start
                    AND CC2.GioVao < :attendance_end
                ORDER BY CC2.GioVao ASC, CC2.MaCC ASC
                LIMIT 1
            )
            WHERE 1 = 1 {$filter}
            ORDER BY {$anomalyOrder} DESC, NV.MaNV
            SQL;
        $params += [
            'work_date' => $date,
            'attendance_start' => $start,
            'attendance_end' => $end,
        ];

        return $this->fetchPage($sql, $params, $limit, $offset);
    }

    public function countDaily(
        string $date,
        ?int $employeeId = null,
        ?string $keyword = null,
        ?string $status = null
    ): int
    {
        $connection = $this->connection ?? Database::getConnection();
        [$filter, $params] = $this->employeeFilters($employeeId, $keyword, 'NV');
        $activeEmployee = Database::activeEmployeePredicate('NV', $connection);
        $filter .= ' AND ' . $activeEmployee;
        $filter .= $this->statusFilter($status, true);
        $start = $date . ' 00:00:00';
        $end = (new DateTimeImmutable($date))->modify('+1 day')->format('Y-m-d') . ' 00:00:00';
        $params += [
            'work_date' => $date,
            'attendance_start' => $start,
            'attendance_end' => $end,
        ];
        $statement = $connection->prepare(<<<SQL
            SELECT COUNT(*)
            FROM NhanVien NV
            LEFT JOIN PhanCaNhanVien PCN
                ON PCN.MaNV = NV.MaNV AND PCN.NgayLamViec = :work_date
            LEFT JOIN CaLamViec CLV ON CLV.MaCa = PCN.MaCa
            LEFT JOIN ChamCong CC ON CC.MaCC = (
                SELECT CC2.MaCC
                FROM ChamCong CC2
                WHERE CC2.MaNV = NV.MaNV
                    AND CC2.GioVao >= :attendance_start
                    AND CC2.GioVao < :attendance_end
                ORDER BY CC2.GioVao ASC, CC2.MaCC ASC
                LIMIT 1
            )
            WHERE 1 = 1 {$filter}
            SQL);
        $statement->execute($params);

        return (int)$statement->fetchColumn();
    }

    /** Tìm lịch sử trong khoảng ngày và phân trang trực tiếp tại MariaDB. */
    public function findHistory(
        string $fromDate,
        string $toDate,
        ?int $employeeId = null,
        ?string $keyword = null,
        ?int $limit = null,
        int $offset = 0,
        ?string $status = null
    ): array {
        $connection = $this->connection ?? Database::getConnection();
        [$filter, $params] = $this->attendanceFilters($employeeId, $keyword);
        $activeEmployee = Database::activeEmployeePredicate('NV', $connection);
        $anomalyOrder = $this->anomalyOrderExpression();
        $filter .= $this->statusFilter($status);
        $endExclusive = (new DateTimeImmutable($toDate))->modify('+1 day')->format('Y-m-d') . ' 00:00:00';
        $sql = <<<SQL
            SELECT
                CC.MaCC,
                CC.MaNV,
                NV.HoTen,
                CC.MaCa,
                CLV.TenCa,
                CLV.GioBatDau,
                CLV.GioKetThuc,
                CC.GioVao,
                CC.GioRa,
                DATE_FORMAT(CC.GioVao, '%Y-%m-%d') AS Ngay,
                CASE WHEN COALESCE(OCTET_LENGTH(CC.AnhVao), 0) > 0 THEN 1 ELSE 0 END AS HasImageIn,
                CASE WHEN COALESCE(OCTET_LENGTH(CC.AnhRa), 0) > 0 THEN 1 ELSE 0 END AS HasImageOut
            FROM ChamCong CC
            INNER JOIN NhanVien NV ON NV.MaNV = CC.MaNV
            LEFT JOIN CaLamViec CLV ON CLV.MaCa = CC.MaCa
            WHERE CC.GioVao >= :from_date
                AND CC.GioVao < :to_date
                AND {$activeEmployee}
                {$filter}
            ORDER BY {$anomalyOrder} DESC, CC.GioVao DESC, CC.MaCC DESC
            SQL;
        $params += [
            'from_date' => $fromDate . ' 00:00:00',
            'to_date' => $endExclusive,
        ];

        return $this->fetchPage($sql, $params, $limit, $offset);
    }

    public function countHistory(
        string $fromDate,
        string $toDate,
        ?int $employeeId = null,
        ?string $keyword = null,
        ?string $status = null
    ): int {
        $connection = $this->connection ?? Database::getConnection();
        [$filter, $params] = $this->attendanceFilters($employeeId, $keyword);
        $activeEmployee = Database::activeEmployeePredicate('NV', $connection);
        $filter .= $this->statusFilter($status);
        $endExclusive = (new DateTimeImmutable($toDate))->modify('+1 day')->format('Y-m-d') . ' 00:00:00';
        $params += [
            'from_date' => $fromDate . ' 00:00:00',
            'to_date' => $endExclusive,
        ];
        $statement = $connection->prepare(<<<SQL
            SELECT COUNT(*)
            FROM ChamCong CC
            INNER JOIN NhanVien NV ON NV.MaNV = CC.MaNV
            LEFT JOIN CaLamViec CLV ON CLV.MaCa = CC.MaCa
            WHERE CC.GioVao >= :from_date
                AND CC.GioVao < :to_date
                AND {$activeEmployee}
                {$filter}
            SQL);
        $statement->execute($params);

        return (int)$statement->fetchColumn();
    }

    /** Lấy blob ảnh vào/ra; loại không hợp lệ hoặc ảnh NULL trả null. */
    public function findEvidence(int $attendanceId, string $type, bool $sessionLedger = false): ?string
    {
        if($sessionLedger)return (new WorkSessionDAO($this->connection ?? Database::getConnection()))->findSessionEvidence($attendanceId,$type);
        $column = match ($type) {
            'in' => 'AnhVao',
            'out' => 'AnhRa',
            default => null,
        };
        if ($column === null) {
            return null;
        }

        $statement = Database::getConnection()->prepare(
            "SELECT {$column} FROM ChamCong WHERE MaCC = :attendance_id"
        );
        $statement->execute(['attendance_id' => $attendanceId]);
        $image = $statement->fetchColumn();

        return is_string($image) && $image !== '' ? $image : null;
    }

    public function employeeExists(int $employeeId): bool
    {
        $connection = $this->connection ?? Database::getConnection();
        $lockSuffix = $connection->getAttribute(PDO::ATTR_DRIVER_NAME) === 'mysql' ? ' FOR UPDATE' : '';
        $activeEmployee = Database::activeEmployeePredicate('', $connection);
        $statement = $connection->prepare(
            'SELECT 1 FROM NhanVien WHERE MaNV = :employee_id AND ' . $activeEmployee . ' LIMIT 1' . $lockSuffix
        );
        $statement->execute(['employee_id' => $employeeId]);

        return $statement->fetchColumn() !== false;
    }

    public function findEmployeeShift(int $employeeId, string $date): ?array
    {
        $connection = $this->connection ?? Database::getConnection();
        $statement = $connection->prepare(<<<'SQL'
            SELECT PCN.MaCa, CLV.TenCa, CLV.GioBatDau, CLV.GioKetThuc
            FROM PhanCaNhanVien PCN
            INNER JOIN CaLamViec CLV ON CLV.MaCa = PCN.MaCa
            WHERE PCN.MaNV = :employee_id AND PCN.NgayLamViec = :work_date
            LIMIT 1
            SQL);
        $statement->execute([
            'employee_id' => $employeeId,
            'work_date' => $date,
        ]);
        $shift = $statement->fetch();

        return $shift === false ? null : $shift;
    }

    /** Find the attendance row belonging to a scheduled shift, including overnight punches after midnight and legacy same-date anomalies. */
    public function findRecordForShift(int $employeeId, int $shiftId, string $shiftDate, string $shiftStart, string $shiftEnd): ?array
    {
        $connection = $this->connection ?? Database::getConnection();
        $lockSuffix = $connection->getAttribute(PDO::ATTR_DRIVER_NAME) === 'mysql' ? ' FOR UPDATE' : '';
        $statement = $connection->prepare(<<<'SQL'
            SELECT MaCC, GioVao, GioRa, MaCa
            FROM ChamCong
            WHERE MaNV = :employee_id AND MaCa = :shift_id
              AND (DATE(GioVao) = :work_date OR (GioVao >= :shift_start AND GioVao < :shift_end))
            ORDER BY GioVao DESC, MaCC DESC
            LIMIT 1
            SQL . $lockSuffix);
        $statement->execute([
            'employee_id' => $employeeId,
            'shift_id' => $shiftId,
            'work_date' => $shiftDate,
            'shift_start' => $shiftStart,
            'shift_end' => $shiftEnd,
        ]);
        $record = $statement->fetch();
        return $record === false ? null : $record;
    }

    public function findTodayRecord(int $employeeId, string $date): ?array
    {
        $connection = $this->connection ?? Database::getConnection();
        $lockSuffix = $connection->getAttribute(PDO::ATTR_DRIVER_NAME) === 'mysql' ? ' FOR UPDATE' : '';
        $statement = $connection->prepare(<<<'SQL'
            SELECT MaCC, GioVao, GioRa, MaCa
            FROM ChamCong
            WHERE MaNV = :employee_id AND DATE(GioVao) = :work_date
            LIMIT 1
            SQL . $lockSuffix);
        $statement->execute([
            'employee_id' => $employeeId,
            'work_date' => $date,
        ]);
        $record = $statement->fetch();

        return $record === false ? null : $record;
    }

    /** Find an unfinished attendance from a previous overnight shift date. */
    public function findOpenOvernightRecord(int $employeeId, string $shiftDate): ?array
    {
        $connection = $this->connection ?? Database::getConnection();
        $lockSuffix = $connection->getAttribute(PDO::ATTR_DRIVER_NAME) === 'mysql' ? ' FOR UPDATE' : '';
        $statement = $connection->prepare(<<<'SQL'
            SELECT CC.MaCC, CC.GioVao, CC.GioRa, CC.MaCa, CLV.TenCa,
                   CLV.GioBatDau, CLV.GioKetThuc
            FROM ChamCong CC
            INNER JOIN PhanCaNhanVien PCN
                ON PCN.MaNV = CC.MaNV AND PCN.MaCa = CC.MaCa
            INNER JOIN CaLamViec CLV ON CLV.MaCa = CC.MaCa
            WHERE CC.MaNV = :employee_id
              AND PCN.NgayLamViec = :shift_date
              AND CC.GioVao >= TIMESTAMP(PCN.NgayLamViec, CLV.GioBatDau)
              AND CC.GioVao < TIMESTAMP(DATE_ADD(PCN.NgayLamViec, INTERVAL 1 DAY), CLV.GioKetThuc)
              AND CC.GioRa IS NULL
              AND CLV.GioKetThuc <= CLV.GioBatDau
            ORDER BY CC.GioVao DESC
            LIMIT 1
            SQL . $lockSuffix);
        $statement->execute(['employee_id' => $employeeId, 'shift_date' => $shiftDate]);
        $record = $statement->fetch();

        return $record === false ? null : $record;
    }

    /** Tạo bản ghi check-in và trả MaCC mới; ảnh JPEG được lưu dạng LOB nếu có. */
    public function insertCheckin(int $employeeId, int $deviceId, int $shiftId, ?string $image, ?string $occurredAt = null): int
    {
        $statement = Database::getConnection()->prepare(<<<'SQL'
            INSERT INTO ChamCong (MaNV, GioVao, GioRa, MaTB, MaCa, AnhVao)
            VALUES (:employee_id, :occurred_at, NULL, :device_id, :shift_id, :image)
            SQL);
        $statement->bindValue(':employee_id', $employeeId, PDO::PARAM_INT);
        $statement->bindValue(':device_id', $deviceId, PDO::PARAM_INT);
        $statement->bindValue(':shift_id', $shiftId, PDO::PARAM_INT);
        $statement->bindValue(':occurred_at', $occurredAt ?? (new DateTimeImmutable('now', new DateTimeZone('Asia/Ho_Chi_Minh')))->format('Y-m-d H:i:s'));
        $statement->bindValue(':image', $image, $image === null ? PDO::PARAM_NULL : PDO::PARAM_LOB);
        $statement->execute();

        return (int)Database::getConnection()->lastInsertId();
    }

    /** Ghi giờ checkout và ảnh ra cho đúng MaCC. */
    public function updateCheckout(int $attendanceId, ?string $image, ?string $occurredAt = null): void
    {
        $statement = Database::getConnection()->prepare(<<<'SQL'
            UPDATE ChamCong
            SET GioRa = :occurred_at, AnhRa = :image
            WHERE MaCC = :attendance_id
            SQL);
        $statement->bindValue(':image', $image, $image === null ? PDO::PARAM_NULL : PDO::PARAM_LOB);
        $statement->bindValue(':attendance_id', $attendanceId, PDO::PARAM_INT);
        $statement->bindValue(':occurred_at', $occurredAt ?? (new DateTimeImmutable('now', new DateTimeZone('Asia/Ho_Chi_Minh')))->format('Y-m-d H:i:s'));
        $statement->execute();
    }

    private function employeeFilters(?int $employeeId, ?string $keyword, string $alias): array
    {
        $filters = '';
        $params = [];
        if ($employeeId !== null) {
            $filters .= " AND {$alias}.MaNV = :employee_id";
            $params['employee_id'] = $employeeId;
        }
        if ($keyword !== null && trim($keyword) !== '') {
            $filters .= " AND (CAST({$alias}.MaNV AS CHAR) LIKE :keyword_id OR {$alias}.HoTen LIKE :keyword_name)";
            $term = '%' . trim($keyword) . '%';
            $params['keyword_id'] = $term;
            $params['keyword_name'] = $term;
        }

        return [$filters, $params];
    }

    private function attendanceFilters(?int $employeeId, ?string $keyword): array
    {
        $filters = '';
        $params = [];
        if ($employeeId !== null) {
            $filters .= ' AND CC.MaNV = :employee_id';
            $params['employee_id'] = $employeeId;
        }
        if ($keyword !== null && trim($keyword) !== '') {
            $filters .= ' AND (CAST(CC.MaNV AS CHAR) LIKE :keyword_id OR NV.HoTen LIKE :keyword_name)';
            $term = '%' . trim($keyword) . '%';
            $params['keyword_id'] = $term;
            $params['keyword_name'] = $term;
        }

        return [$filters, $params];
    }

    /** SQL expression matching AttendanceTimePolicy, including overnight and post-midnight punches. */
    private function anomalyCondition(): string
    {
        $early = max(0, min(180, (int)(getenv('ATTENDANCE_EARLY_CHECKIN_MINUTES') ?: 15)));
        $latest = max(1, min(720, (int)(getenv('ATTENDANCE_LATEST_CHECKIN_MINUTES_AFTER_START') ?: 720)));
        $start = 'TIME_TO_SEC(CLV.GioBatDau)';
        $end = 'TIME_TO_SEC(CLV.GioKetThuc)';
        $in = 'TIME_TO_SEC(TIME(CC.GioVao))';
        return 'CLV.GioBatDau IS NULL OR CLV.GioKetThuc IS NULL OR ('
            . 'CASE '
            . "WHEN {$end} <= {$start} AND {$in} < {$end} THEN (86400 - {$start} + {$in}) > " . ($latest * 60) . ' '
            . "WHEN {$in} < {$start} THEN ({$start} - {$in}) > " . ($early * 60) . ' '
            . "WHEN {$end} > {$start} AND {$in} >= {$end} THEN 1 "
            . "WHEN {$end} <= {$start} AND {$in} >= {$end} AND {$in} < {$start} THEN ({$start} - {$in}) > " . ($early * 60) . ' '
            . "ELSE ({$in} - {$start}) > " . ($latest * 60) . ' END)';
    }

    private function anomalyOrderExpression(): string
    {
        return 'CASE WHEN CC.GioVao IS NOT NULL AND (' . $this->anomalyCondition() . ') THEN 1 ELSE 0 END';
    }

    /** Filter the derived attendance state in SQL so totals and pages agree. */
    private function statusFilter(?string $status, bool $daily = false): string
    {
        if ($status === null || $status === '') return '';
        $anomaly = $this->anomalyCondition();
        $start = 'TIME_TO_SEC(CLV.GioBatDau)';
        $end = 'TIME_TO_SEC(CLV.GioKetThuc)';
        $in = 'TIME_TO_SEC(TIME(CC.GioVao))';
        $out = 'TIME_TO_SEC(TIME(CC.GioRa))';
        return match ($status) {
            'not_checked' => $daily
                ? ' AND CC.GioVao IS NULL AND PCN.MaCa IS NOT NULL AND '
                    . '(PCN.NgayLamViec < CURRENT_DATE OR (PCN.NgayLamViec = CURRENT_DATE AND CURRENT_TIME >= CLV.GioBatDau))'
                : ' AND 1 = 0',
            'anomalous' => ' AND CC.GioVao IS NOT NULL AND (' . $anomaly . ')',
            'on_time_in' => ' AND CC.GioVao IS NOT NULL AND CLV.GioBatDau IS NOT NULL AND NOT (' . $anomaly . ')'
                . ' AND NOT ((' . $end . ' <= ' . $start . ') AND (' . $in . ' < ' . $end . ')) AND ' . $in . ' <= ' . $start,
            'working' => ' AND CC.GioVao IS NOT NULL AND CC.GioRa IS NULL AND NOT (' . $anomaly . ')',
            'late' => ' AND CC.GioVao IS NOT NULL AND CLV.GioBatDau IS NOT NULL AND NOT (' . $anomaly . ')'
                . ' AND (((' . $end . ' <= ' . $start . ') AND (' . $in . ' < ' . $end . ')) OR ' . $in . ' > ' . $start . ')',
            'on_time_out' => ' AND CC.GioRa IS NOT NULL AND CLV.GioKetThuc IS NOT NULL AND NOT (' . $anomaly . ')'
                . ' AND ' . $out . ' >= ' . $end,
            'early' => ' AND CC.GioRa IS NOT NULL AND CLV.GioKetThuc IS NOT NULL AND NOT (' . $anomaly . ')'
                . ' AND ' . $out . ' < ' . $end,
            'completed' => ' AND CC.GioVao IS NOT NULL AND CC.GioRa IS NOT NULL',
            default => throw new InvalidArgumentException('Invalid attendance status filter.'),
        };
    }

    private function fetchPage(string $sql, array $params, ?int $limit, int $offset): array
    {
        if ($limit !== null) {
            $sql .= ' LIMIT :limit OFFSET :offset';
        }
        $connection = $this->connection ?? Database::getConnection();
        $statement = $connection->prepare($sql);
        foreach ($params as $key => $value) {
            $statement->bindValue(':' . $key, $value, is_int($value) ? PDO::PARAM_INT : PDO::PARAM_STR);
        }
        if ($limit !== null) {
            $statement->bindValue(':limit', $limit, PDO::PARAM_INT);
            $statement->bindValue(':offset', max(0, $offset), PDO::PARAM_INT);
        }
        $statement->execute();

        return $statement->fetchAll();
    }
}

