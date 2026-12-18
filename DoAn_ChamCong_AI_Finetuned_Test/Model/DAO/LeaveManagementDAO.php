<?php
declare(strict_types=1);

require_once __DIR__ . '/../Database/Database.php';

final class LeaveManagementDAO
{
    public function __construct(private PDO $db) {}

    private function isMySQL(): bool
    {
        return $this->db->getAttribute(PDO::ATTR_DRIVER_NAME) === 'mysql';
    }

    private function select(string $sql, array $values = []): array
    {
        $q = $this->db->prepare($sql);
        $q->execute($values);
        return $q->fetchAll(PDO::FETCH_ASSOC);
    }

    private function execute(string $sql, array $values): int
    {
        $q = $this->db->prepare($sql);
        $q->execute($values);
        return $q->rowCount();
    }

    public function available(): bool
    {
        try {
            foreach (['lichnghichung', 'phepnam', 'yeucaunhanvien'] as $table) {
                if ($this->db->query("SELECT 1 FROM $table WHERE 1=0") === false) {
                    return false;
                }
            }
            return true;
        } catch (PDOException) {
            return false;
        }
    }

    public function lockNamespace(): string
    {
        return $this->isMySQL() ? (string)($this->select('SELECT DATABASE() AS db')[0]['db'] ?? '') : 'sqlite';
    }

    public function acquireLock(string $key): bool
    {
        return !$this->isMySQL() || (int)($this->select('SELECT GET_LOCK(?,5) AS acquired', [$key])[0]['acquired'] ?? 0) === 1;
    }

    public function releaseLock(string $key): void
    {
        if (!$this->isMySQL()) {
            return;
        }
        try {
            $this->select('SELECT RELEASE_LOCK(?)', [$key]);
        } catch (PDOException) {
            // Closing the connection releases its remaining locks.
        }
    }

    public function employees(?int $employeeId): array
    {
        $active = Database::activeEmployeePredicate('NV', $this->db);
        $sql = "SELECT NV.MaNV,NV.HoTen FROM NhanVien NV WHERE $active";
        if ($employeeId !== null) {
            $sql .= ' AND NV.MaNV=?';
        }
        return $this->select($sql . ' ORDER BY NV.HoTen,NV.MaNV', $employeeId === null ? [] : [$employeeId]);
    }

    public function holidays(string $from, string $to): array
    {
        return $this->select('SELECT Ngay,Ten FROM lichnghichung WHERE Ngay BETWEEN ? AND ? ORDER BY Ngay', [$from,$to]);
    }

    /** Year zero is reserved for the employee's immutable registration date, not a quota. */
    public function recordEmployeeStart(int $employeeId, DateTimeImmutable $at): void
    {
        $this->execute('INSERT INTO phepnam (MaNV,Nam,ChinhSach,CapNhatBoi,CapNhatLuc) VALUES (?,0,?,0,?)', [
            $employeeId, json_encode(['hired_on'=>$at->format('Y-m-d')], JSON_THROW_ON_ERROR), $at->format('Y-m-d H:i:s'),
        ]);
    }

    public function employeeStartDates(?int $employeeId): array
    {
        $where = $employeeId === null ? '' : ' WHERE MaNV=?';
        $dates = [];
        foreach ($this->select('SELECT MaNV,Nam,ChinhSach FROM phepnam' . $where . ' ORDER BY Nam ASC',
                 $employeeId === null ? [] : [$employeeId]) as $row) {
            $id = (int)$row['MaNV'];
            $policy = json_decode($row['ChinhSach'], true, 512, JSON_THROW_ON_ERROR);
            $date = $policy['hired_on'] ?? null;
            if (is_string($date) && preg_match('/^\d{4}-\d{2}-\d{2}$/D', $date)) $dates[$id] ??= $date;
        }
        return $dates;
    }

    public function hasRecordedQuota(int $employeeId): bool
    {
        return $this->select('SELECT 1 FROM phepnam WHERE MaNV=? AND Nam<>0 LIMIT 1', [$employeeId]) !== [];
    }

    public function deleteEmployeeStart(int $employeeId): void
    {
        $this->execute('DELETE FROM phepnam WHERE MaNV=? AND Nam=0', [$employeeId]);
    }

    public function annualPolicies(int $year, ?int $employeeId): array
    {
        $sql = 'SELECT MaNV,ChinhSach FROM phepnam WHERE Nam=?';
        $parameters = [$year];
        if ($employeeId !== null) {
            $sql .= ' AND MaNV=?';
            $parameters[] = $employeeId;
        }
        return $this->select($sql, $parameters);
    }

    public function requests(string $from, string $to, ?int $employeeId): array
    {
        $sql = 'SELECT MaYeuCau,MaNV,Loai,TrangThai,TuNgay,DenNgay,DuLieu FROM yeucaunhanvien WHERE TuNgay<=? AND DenNgay>=?';
        $parameters = [$to,$from];
        if ($employeeId !== null) {
            $sql .= ' AND MaNV=?';
            $parameters[] = $employeeId;
        }
        return $this->select($sql . ' ORDER BY MaYeuCau', $parameters);
    }

    public function approvedLeave(string $from, string $to, ?int $employeeId): array
    {
        $sql = "SELECT MaNV,DuLieu FROM yeucaunhanvien WHERE Loai='leave' AND TrangThai='approved' AND TuNgay<=? AND DenNgay>=?";
        $parameters = [$to,$from];
        if ($employeeId !== null) {
            $sql .= ' AND MaNV=?';
            $parameters[] = $employeeId;
        }
        return $this->select($sql, $parameters);
    }

    public function requestOwnerAndDate(int $id): ?array
    {
        return $this->select('SELECT MaNV,TuNgay FROM yeucaunhanvien WHERE MaYeuCau=?', [$id])[0] ?? null;
    }

    public function assignmentDate(int $id, int $employeeId): ?string
    {
        $r = $this->select('SELECT NgayLamViec FROM PhanCaNhanVien WHERE MaPhanCa=? AND MaNV=?', [$id,$employeeId])[0] ?? null;
        return $r === null ? null : (string)$r['NgayLamViec'];
    }

    public function attendanceSessions(int $employeeId, string $from, string $to): array
    {
        return $this->select('SELECT MaPhien,DuKienVao,GioVao,GioRa FROM PhienChamCong WHERE MaNV=? AND ((DuKienVao>=? AND DuKienVao<?) OR (GioVao>=? AND GioVao<?))',
            [$employeeId,$from,$to,$from,$to]);
    }

    public function legacyPunches(int $employeeId, string $from, string $to): array
    {
        return $this->select('SELECT GioVao,GioRa FROM ChamCong WHERE MaNV=? AND GioVao>=? AND GioVao<?', [$employeeId,$from,$to]);
    }

    public function saveHoliday(string $date, string $name, int $actor, string $when): void
    {
        $this->upsert('lichnghichung', ['Ngay'=>$date,'Ten'=>$name,'CapNhatBoi'=>$actor,'CapNhatLuc'=>$when], ['Ngay']);
    }

    public function deleteHoliday(string $date): void
    {
        $this->execute('DELETE FROM lichnghichung WHERE Ngay=?', [$date]);
    }

    public function savePolicy(int $employeeId, int $year, string $data, int $actor, string $when): void
    {
        $this->upsert('phepnam', ['MaNV'=>$employeeId,'Nam'=>$year,'ChinhSach'=>$data,'CapNhatBoi'=>$actor,'CapNhatLuc'=>$when], ['MaNV','Nam']);
    }

    public function insertRequest(int $employeeId, string $type, string $status, string $from, string $to, string $data, int $actor, string $when): void
    {
        $this->execute('INSERT INTO yeucaunhanvien (MaNV,Loai,TrangThai,TuNgay,DenNgay,DuLieu,TaoBoi,TaoLuc) VALUES (?,?,?,?,?,?,?,?)',
            [$employeeId,$type,$status,$from,$to,$data,$actor,$when]);
    }

    public function resolvePendingRequest(int $id, string $status, string $data, int $actor, string $when): bool
    {
        return $this->execute("UPDATE yeucaunhanvien SET TrangThai=?,DuLieu=?,XuLyBoi=?,XuLyLuc=? WHERE MaYeuCau=? AND TrangThai='pending'",
            [$status,$data,$actor,$when,$id]) === 1;
    }

    private function upsert(string $table, array $row, array $keys): void
    {
        $columns = array_keys($row);
        $updates = array_values(array_diff($columns, $keys));
        $insert = 'INSERT INTO ' . $table . ' (' . implode(',', $columns) . ') VALUES (' . implode(',', array_fill(0, count($columns), '?')) . ')';
        $sql = $this->isMySQL()
            ? $insert . ' ON DUPLICATE KEY UPDATE ' . implode(',', array_map(static fn(string $key): string => "$key=VALUES($key)", $updates))
            : $insert . ' ON CONFLICT(' . implode(',', $keys) . ') DO UPDATE SET ' . implode(',', array_map(static fn(string $key): string => "$key=excluded.$key", $updates));
        $this->execute($sql, array_values($row));
    }
}
