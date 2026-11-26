<?php
declare(strict_types=1);

require_once __DIR__ . '/Database.php';

final class AttendanceModel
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
        int $offset = 0
    ): array {
        [$filter, $params] = $this->employeeFilters($employeeId, $keyword, 'NV');
        $activeEmployee = Database::activeEmployeePredicate('NV');
        $filter .= ' AND ' . $activeEmployee;
        $start = $date . ' 00:00:00';
        $end = (new DateTimeImmutable($date))->modify('+1 day')->format('Y-m-d') . ' 00:00:00';
        $sql = <<<SQL
            SELECT
                NV.MaNV,
                NV.HoTen,
                COALESCE(RecordedCLV.TenCa, AssignedCLV.TenCa) AS TenCa,
                COALESCE(RecordedCLV.GioBatDau, AssignedCLV.GioBatDau) AS GioBatDau,
                COALESCE(RecordedCLV.GioKetThuc, AssignedCLV.GioKetThuc) AS GioKetThuc,
                CC.MaCC,
                CC.GioVao,
                CC.GioRa,
                COALESCE(CC.TheTrangVao, CC.TheTrang, 'Chưa đánh giá') AS TheTrangVao,
                CC.TheTrangRa,
                CASE WHEN COALESCE(OCTET_LENGTH(CC.AnhVao), 0) > 0 THEN 1 ELSE 0 END AS HasImageIn,
                CASE WHEN COALESCE(OCTET_LENGTH(CC.AnhRa), 0) > 0 THEN 1 ELSE 0 END AS HasImageOut
            FROM NhanVien NV
            LEFT JOIN PhanCaNhanVien PCN
                ON PCN.MaNV = NV.MaNV AND PCN.NgayLamViec = :work_date
            LEFT JOIN CaLamViec AssignedCLV
                ON AssignedCLV.MaCa = PCN.MaCa AND AssignedCLV.TrangThai = 1
            LEFT JOIN ChamCong CC ON CC.MaCC = (
                SELECT CC2.MaCC
                FROM ChamCong CC2
                WHERE CC2.MaNV = NV.MaNV
                    AND CC2.GioVao >= :attendance_start
                    AND CC2.GioVao < :attendance_end
                ORDER BY CC2.GioVao DESC, CC2.MaCC DESC
                LIMIT 1
            )
            LEFT JOIN CaLamViec RecordedCLV ON RecordedCLV.MaCa = CC.MaCa
            WHERE 1 = 1 {$filter}
            ORDER BY NV.MaNV
            SQL;
        $params += [
            'work_date' => $date,
            'attendance_start' => $start,
            'attendance_end' => $end,
        ];

        return $this->fetchPage($sql, $params, $limit, $offset);
    }

    public function countDaily(string $date, ?int $employeeId = null, ?string $keyword = null): int
    {
        [$filter, $params] = $this->employeeFilters($employeeId, $keyword, 'NV');
        $activeEmployee = Database::activeEmployeePredicate('NV');
        $filter .= ' AND ' . $activeEmployee;
        $statement = Database::getConnection()->prepare(
            "SELECT COUNT(*) FROM NhanVien NV WHERE 1 = 1 {$filter}"
        );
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
        int $offset = 0
    ): array {
        [$filter, $params] = $this->attendanceFilters($employeeId, $keyword);
        $activeEmployee = Database::activeEmployeePredicate('NV');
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
            ORDER BY CC.GioVao DESC, CC.MaCC DESC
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
        ?string $keyword = null
    ): int {
        [$filter, $params] = $this->attendanceFilters($employeeId, $keyword);
        $activeEmployee = Database::activeEmployeePredicate('NV');
        $endExclusive = (new DateTimeImmutable($toDate))->modify('+1 day')->format('Y-m-d') . ' 00:00:00';
        $params += [
            'from_date' => $fromDate . ' 00:00:00',
            'to_date' => $endExclusive,
        ];
        $statement = Database::getConnection()->prepare(<<<SQL
            SELECT COUNT(*)
            FROM ChamCong CC
            INNER JOIN NhanVien NV ON NV.MaNV = CC.MaNV
            WHERE CC.GioVao >= :from_date
                AND CC.GioVao < :to_date
                AND {$activeEmployee}
                {$filter}
            SQL);
        $statement->execute($params);

        return (int)$statement->fetchColumn();
    }

    /** Lấy blob ảnh vào/ra; loại không hợp lệ hoặc ảnh NULL trả null. */
    public function findEvidence(int $attendanceId, string $type): ?string
    {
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

    /** Return the first active default shift when an employee has no assignment. */
    public function findDefaultActiveShift(): ?array
    {
        $connection = $this->connection ?? Database::getConnection();
        $statement = $connection->query(<<<'SQL'
            SELECT MaCa, TenCa, GioBatDau, GioKetThuc
            FROM CaLamViec
            WHERE TrangThai = 1
            ORDER BY MaCa ASC
            LIMIT 1
            SQL);
        $shift = $statement->fetch(PDO::FETCH_ASSOC);

        return $shift === false ? null : $shift;
    }

    /** Resolve the shift already saved on an attendance row, even if deactivated. */
    public function findRecordedShift(int $shiftId): ?array
    {
        $connection = $this->connection ?? Database::getConnection();
        $statement = $connection->prepare(
            'SELECT MaCa, TenCa, GioBatDau, GioKetThuc FROM CaLamViec WHERE MaCa = :id'
        );
        $statement->execute(['id' => $shiftId]);
        $shift = $statement->fetch(PDO::FETCH_ASSOC);

        return $shift === false ? null : $shift;
    }

    public function findTodayRecord(int $employeeId, string $date): ?array
    {
        $statement = Database::getConnection()->prepare(<<<'SQL'
            SELECT MaCC, GioVao, GioRa, MaCa
            FROM ChamCong
            WHERE MaNV = :employee_id AND DATE(GioVao) = :work_date
            LIMIT 1
            SQL);
        $statement->execute([
            'employee_id' => $employeeId,
            'work_date' => $date,
        ]);
        $record = $statement->fetch();

        return $record === false ? null : $record;
    }

    /** Tạo bản ghi check-in và trả MaCC mới; ảnh JPEG được lưu dạng LOB nếu có. */
    public function insertCheckin(
        int $employeeId,
        int $deviceId,
        int $shiftId,
        ?string $image,
        string $theTrang = 'Chưa đánh giá',
        ?string $occurredAt = null
    ): int
    {
        $connection = $this->connection ?? Database::getConnection();
        $statement = $connection->prepare(<<<'SQL'
            INSERT INTO ChamCong (
                MaNV, GioVao, GioRa, MaTB, MaCa, AnhVao, TheTrangVao, TheTrang
            )
            VALUES (
                :employee_id, :occurred_at, NULL, :device_id, :shift_id,
                :image, :the_trang_vao, :the_trang
            )
            SQL);
        $statement->bindValue(':employee_id', $employeeId, PDO::PARAM_INT);
        $statement->bindValue(':device_id', $deviceId, PDO::PARAM_INT);
        $statement->bindValue(':shift_id', $shiftId, PDO::PARAM_INT);
        $statement->bindValue(':image', $image, $image === null ? PDO::PARAM_NULL : PDO::PARAM_LOB);
        $statement->bindValue(':occurred_at', $occurredAt ?? date('Y-m-d H:i:s'));
        $statement->bindValue(':the_trang_vao', $theTrang);
        $statement->bindValue(':the_trang', $theTrang);
        $statement->execute();

        return (int)$connection->lastInsertId();
    }

    /** Ghi giờ checkout và ảnh ra cho đúng MaCC. */
    public function updateCheckout(
        int $attendanceId,
        ?string $image,
        ?string $theTrang = null,
        ?string $occurredAt = null
    ): void
    {
        $connection = $this->connection ?? Database::getConnection();
        $sql = 'UPDATE ChamCong SET GioRa = :occurred_at, AnhRa = :image';
        if ($theTrang !== null) {
            $sql .= ', TheTrangRa = :the_trang_ra, TheTrang = :the_trang';
        }
        $sql .= ' WHERE MaCC = :attendance_id';
        $statement = $connection->prepare($sql);
        $statement->bindValue(':image', $image, $image === null ? PDO::PARAM_NULL : PDO::PARAM_LOB);
        if ($theTrang !== null) {
            $statement->bindValue(':the_trang_ra', $theTrang);
            $statement->bindValue(':the_trang', $theTrang);
        }
        $statement->bindValue(':attendance_id', $attendanceId, PDO::PARAM_INT);
        $statement->bindValue(':occurred_at', $occurredAt ?? date('Y-m-d H:i:s'));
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

    private function fetchPage(string $sql, array $params, ?int $limit, int $offset): array
    {
        if ($limit !== null) {
            $sql .= ' LIMIT :limit OFFSET :offset';
        }
        $statement = Database::getConnection()->prepare($sql);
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
