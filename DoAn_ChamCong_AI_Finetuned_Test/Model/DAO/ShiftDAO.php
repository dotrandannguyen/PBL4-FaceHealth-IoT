<?php
declare(strict_types=1);

require_once __DIR__ . '/../Database/Database.php';
require_once __DIR__ . '/WorkSessionDAO.php';

final class ShiftDAO
{
    private ?PDO $connection;

    public function __construct(?PDO $connection = null)
    {
        $this->connection = $connection;
    }

    /** Lấy toàn bộ danh mục ca cùng trạng thái và số lượt sử dụng. */
    public function findAll(): array
    {
        $pdo=$this->connection();$type=$this->shiftTypeExpression($pdo);
        $ledgerAvailable = WorkSessionDAO::schemaAvailable($pdo);
        $legacyAttendance = '(SELECT COUNT(*) FROM ChamCong CC WHERE CC.MaCa = CLV.MaCa)';
        if ($ledgerAvailable) {
            $sessionAttendance = '(SELECT COUNT(DISTINCT P.MaPhien) FROM PhienChamCong P '
                . 'JOIN PhienChamCongPhanCa L ON L.MaPhien=P.MaPhien '
                . 'JOIN PhanCaNhanVien PCN ON PCN.MaPhanCa=L.MaPhanCa WHERE PCN.MaCa=CLV.MaCa)';
            $combine = $pdo->getAttribute(PDO::ATTR_DRIVER_NAME) === 'sqlite' ? 'MAX' : 'GREATEST';
            $attendanceCount = "{$combine}({$legacyAttendance},{$sessionAttendance})";
        } else {
            $attendanceCount = $legacyAttendance;
        }
        return $pdo->query(<<<SQL
            SELECT
                CLV.MaCa,
                CLV.TenCa,
                CLV.GioBatDau,
                CLV.GioKetThuc,
                {$type} AS LoaiCa,
                CLV.TrangThai,
                (SELECT COUNT(*) FROM PhanCaNhanVien PCN WHERE PCN.MaCa = CLV.MaCa) AS SoPhanCa,
                {$attendanceCount} AS SoChamCong
            FROM CaLamViec CLV
            ORDER BY CLV.GioBatDau, CLV.MaCa
            SQL)->fetchAll();
    }

    /** Lấy riêng các ca đang sử dụng để phân ca mới hoặc đổi ca. */
    public function findActive(): array
    {
        $pdo=$this->connection();$type=$this->shiftTypeExpression($pdo);
        return $pdo->query(<<<SQL
            SELECT MaCa, TenCa, GioBatDau, GioKetThuc, {$type} AS LoaiCa
            FROM CaLamViec
            WHERE TrangThai = 1
            ORDER BY GioBatDau, MaCa
            SQL)->fetchAll();
    }

    /** Tìm một ca theo mã, không loại ca đã ngừng sử dụng khỏi lịch sử. */
    public function findById(int $shiftId): ?array
    {
        $pdo=$this->connection();$type=$this->shiftTypeExpression($pdo);
        $statement = $pdo->prepare(<<<SQL
            SELECT MaCa, TenCa, GioBatDau, GioKetThuc, {$type} AS LoaiCa, TrangThai
            FROM CaLamViec
            WHERE MaCa = :shift_id
            LIMIT 1
            SQL);
        $statement->execute(['shift_id' => $shiftId]);
        $shift = $statement->fetch();

        return $shift === false ? null : $shift;
    }

    public function findEmployees(): array
    {
        $pdo = $this->connection();
        $activeEmployee = Database::activeEmployeePredicate('', $pdo);
        return $pdo->query(<<<SQL
            SELECT MaNV, HoTen
            FROM NhanVien
            WHERE {$activeEmployee}
            ORDER BY MaNV
            SQL)->fetchAll();
    }

    /** Lấy các phân ca trong một ngày, kèm tên nhân viên và thông tin ca. */
    public function findAssignmentsByDate(string $date): array
    {
        $pdo = $this->connection();
        $activeEmployee = Database::activeEmployeePredicate('NV', $pdo); $type=$this->shiftTypeExpression($pdo);
        $statement = $pdo->prepare(<<<SQL
            SELECT
                PCN.MaPhanCa,
                PCN.MaNV,
                NV.HoTen,
                PCN.MaCa,
                CLV.TenCa,
                CLV.GioBatDau,
                CLV.GioKetThuc,
                {$type} AS LoaiCa,
                PCN.NgayLamViec
            FROM PhanCaNhanVien PCN
            INNER JOIN NhanVien NV ON NV.MaNV = PCN.MaNV
            INNER JOIN CaLamViec CLV ON CLV.MaCa = PCN.MaCa
            WHERE PCN.NgayLamViec = :work_date AND {$activeEmployee}
            ORDER BY NV.MaNV
            SQL);
        $statement->execute(['work_date' => $date]);

        return $statement->fetchAll();
    }

    public function findAssignmentById(int $assignmentId): ?array
    {
        $pdo = $this->connection();
        $activeEmployee = Database::activeEmployeePredicate('NV', $pdo); $type=$this->shiftTypeExpression($pdo);
        $statement = $pdo->prepare(<<<SQL
            SELECT
                PCN.MaPhanCa,
                PCN.MaNV,
                NV.HoTen,
                PCN.MaCa,
                CLV.TenCa,
                CLV.GioBatDau,
                CLV.GioKetThuc,
                {$type} AS LoaiCa,
                PCN.NgayLamViec
            FROM PhanCaNhanVien PCN
            INNER JOIN NhanVien NV ON NV.MaNV = PCN.MaNV
            INNER JOIN CaLamViec CLV ON CLV.MaCa = PCN.MaCa
            WHERE PCN.MaPhanCa = :assignment_id AND {$activeEmployee}
            LIMIT 1
            SQL);
        $statement->execute(['assignment_id' => $assignmentId]);
        $assignment = $statement->fetch();

        return $assignment === false ? null : $assignment;
    }

    public function employeeExists(int $employeeId): bool
    {
        $pdo = $this->connection();
        $activeEmployee = Database::activeEmployeePredicate('', $pdo);
        $statement = $pdo->prepare(
            'SELECT 1 FROM NhanVien WHERE MaNV = :id AND ' . $activeEmployee . ' LIMIT 1'
        );
        $statement->execute(['id' => $employeeId]);

        return $statement->fetchColumn() !== false;
    }

    public function shiftExists(int $shiftId): bool
    {
        return $this->exists('CaLamViec', 'MaCa', $shiftId);
    }

    /** Xác nhận ca còn được phép dùng cho phân ca mới. */
    public function isActiveShift(int $shiftId): bool
    {
        $statement = $this->connection()->prepare(<<<'SQL'
            SELECT 1
            FROM CaLamViec
            WHERE MaCa = :shift_id AND TrangThai = 1
            LIMIT 1
            SQL);
        $statement->execute(['shift_id' => $shiftId]);

        return $statement->fetchColumn() !== false;
    }

    /** Kiểm tra tổ hợp tên và giờ đã tồn tại, có thể bỏ qua một mã khi sửa. */
    public function duplicateShiftExists(string $name,string $startTime,string $endTime,?int $excludeShiftId=null,string $shiftType='THUONG'):bool
    {
        $pdo=$this->connection();$sql='SELECT 1 FROM CaLamViec WHERE TenCa=:name AND GioBatDau=:start_time AND GioKetThuc=:end_time AND (:exclude_null IS NULL OR MaCa<>:exclude_id)';
        $params=['name'=>$name,'start_time'=>$startTime,'end_time'=>$endTime,'exclude_null'=>$excludeShiftId,'exclude_id'=>$excludeShiftId];
        if($this->hasShiftTypeColumn($pdo)){$sql.=' AND LoaiCa=:shift_type';$params['shift_type']=$shiftType;}
        $q=$pdo->prepare($sql.' LIMIT 1');$q->execute($params);return $q->fetchColumn()!==false;
    }

    /** Tạo ca mới nếu tổ hợp tên và giờ chưa có trong danh mục. */
    public function createShift(string $name,string $startTime,string $endTime,string $shiftType='THUONG'):bool
    {
        $shiftType=strtoupper($shiftType);if(!in_array($shiftType,['THUONG','TANG_CA'],true))throw new InvalidArgumentException('Loại ca không hợp lệ.');
        $pdo=$this->connection();$hasType=$this->hasShiftTypeColumn($pdo);
        if(!$hasType&&$shiftType!=='THUONG')throw new InvalidArgumentException('Cần áp dụng migration loại ca trước khi tạo ca tăng ca.');
        if($this->duplicateShiftExists($name,$startTime,$endTime,null,$shiftType))return false;
        if($hasType){$q=$pdo->prepare('INSERT INTO CaLamViec(TenCa,GioBatDau,GioKetThuc,LoaiCa,TrangThai) VALUES(:name,:start,:end,:type,1)');$q->execute(['name'=>$name,'start'=>$startTime,'end'=>$endTime,'type'=>$shiftType]);}
        else{$q=$pdo->prepare('INSERT INTO CaLamViec(TenCa,GioBatDau,GioKetThuc,TrangThai) VALUES(:name,:start,:end,1)');$q->execute(['name'=>$name,'start'=>$startTime,'end'=>$endTime]);}
        return true;
    }

    /**
     * Cập nhật ca; nếu đã có chấm công thì chỉ cho đổi tên, giữ nguyên giờ.
     *
     * @return string updated, duplicate, time_locked, or not_found
     */
    public function updateShift(int $shiftId, string $name, string $startTime, string $endTime,string $shiftType='THUONG'): string
    {
        $pdo = $this->connection();
        $shiftType=strtoupper($shiftType);if(!in_array($shiftType,['THUONG','TANG_CA'],true))throw new InvalidArgumentException('Loại ca không hợp lệ.');
        $hasType=$this->hasShiftTypeColumn($pdo);if(!$hasType&&$shiftType!=='THUONG')throw new InvalidArgumentException('Cần áp dụng migration loại ca trước khi đặt tăng ca.');
        $pdo->beginTransaction();

        try {
            $lockSuffix=$pdo->getAttribute(PDO::ATTR_DRIVER_NAME)==='mysql'?' FOR UPDATE':'';
            $lock = $pdo->prepare('SELECT GioBatDau, GioKetThuc FROM CaLamViec WHERE MaCa = :id'.$lockSuffix);
            $lock->execute(['id' => $shiftId]);
            $current = $lock->fetch();
            if ($current === false) {
                $pdo->rollBack();
                return 'not_found';
            }

            if ($this->duplicateShiftExists($name, $startTime, $endTime, $shiftId, $shiftType)) {
                $pdo->rollBack();
                return 'duplicate';
            }

            $timesChanged = substr((string)$current['GioBatDau'], 0, 8) !== $startTime
                || substr((string)$current['GioKetThuc'], 0, 8) !== $endTime;
            if ($timesChanged && $this->hasAttendance($shiftId)) {
                $pdo->rollBack();
                return 'time_locked';
            }

            if($hasType){
                $update=$pdo->prepare('UPDATE CaLamViec SET TenCa=:name,GioBatDau=:start_time,GioKetThuc=:end_time,LoaiCa=:shift_type WHERE MaCa=:shift_id');
                $update->execute(['name'=>$name,'start_time'=>$startTime,'end_time'=>$endTime,'shift_type'=>$shiftType,'shift_id'=>$shiftId]);
            }else{
                $update=$pdo->prepare('UPDATE CaLamViec SET TenCa=:name,GioBatDau=:start_time,GioKetThuc=:end_time WHERE MaCa=:shift_id');
                $update->execute(['name'=>$name,'start_time'=>$startTime,'end_time'=>$endTime,'shift_id'=>$shiftId]);
            }
            $pdo->commit();

            return 'updated';
        } catch (Throwable $exception) {
            if ($pdo->inTransaction()) {
                $pdo->rollBack();
            }
            throw $exception;
        }
    }

    /** Xóa ca chỉ khi không còn phân ca hoặc chấm công tham chiếu đến ca đó. */
    public function deleteShift(int $shiftId): string
    {
        $pdo = $this->connection();
        $pdo->beginTransaction();

        try {
            $lockSuffix = $pdo->getAttribute(PDO::ATTR_DRIVER_NAME) === 'mysql' ? ' FOR UPDATE' : '';
            $lock = $pdo->prepare('SELECT MaCa FROM CaLamViec WHERE MaCa = :id' . $lockSuffix);
            $lock->execute(['id' => $shiftId]);
            if ($lock->fetchColumn() === false) {
                $pdo->rollBack();
                return 'not_found';
            }

            if ($this->hasAssignments($shiftId) || $this->hasAttendance($shiftId)) {
                $pdo->commit();
                return 'used';
            }

            $delete = $pdo->prepare('DELETE FROM CaLamViec WHERE MaCa = :id');
            $delete->execute(['id' => $shiftId]);
            $pdo->commit();

            return 'deleted';
        } catch (Throwable $exception) {
            if ($pdo->inTransaction()) {
                $pdo->rollBack();
            }
            throw $exception;
        }
    }

    /** Ngừng sử dụng ca mà không xóa các tham chiếu lịch sử. */
    public function disableShift(int $shiftId): bool
    {
        return $this->setShiftStatus($shiftId, 0);
    }

    /** Kích hoạt lại ca hiện có, không tạo bản ghi mới. */
    public function enableShift(int $shiftId): bool
    {
        return $this->setShiftStatus($shiftId, 1);
    }

    /** Kiểm tra ca có phân công lịch sử hay không. */
    public function hasAssignments(int $shiftId): bool
    {
        return $this->countUsage($shiftId)['assignments'] > 0;
    }

    /** Kiểm tra ca có dữ liệu chấm công tham chiếu hay không. */
    public function hasAttendance(int $shiftId): bool
    {
        return $this->countUsage($shiftId)['attendance'] > 0;
    }

    /** Đếm riêng số phân ca và số lượt chấm công đang tham chiếu tới ca. */
    public function countUsage(int $shiftId): array
    {
        $pdo = $this->connection();
        $ledgerAvailable = WorkSessionDAO::schemaAvailable($pdo);
        $sessionCount = '(SELECT COUNT(DISTINCT P.MaPhien) FROM PhienChamCong P '
            . 'JOIN PhienChamCongPhanCa L ON L.MaPhien=P.MaPhien '
            . 'JOIN PhanCaNhanVien PCN ON PCN.MaPhanCa=L.MaPhanCa WHERE PCN.MaCa=:session_shift_id)';
        $legacyCount = '(SELECT COUNT(*) FROM ChamCong WHERE MaCa = :attendance_shift_id)';
        if ($ledgerAvailable) {
            $combine = $pdo->getAttribute(PDO::ATTR_DRIVER_NAME) === 'sqlite' ? 'MAX' : 'GREATEST';
            $attendanceCount = "{$combine}({$legacyCount},{$sessionCount})";
        } else {
            $attendanceCount = $legacyCount;
        }
        $statement = $pdo->prepare("SELECT
                (SELECT COUNT(*) FROM PhanCaNhanVien WHERE MaCa = :assignment_shift_id) AS assignments,
                {$attendanceCount} AS attendance");
        $params = ['assignment_shift_id' => $shiftId, 'attendance_shift_id' => $shiftId];
        if ($ledgerAvailable) {
            $params['session_shift_id'] = $shiftId;
        }
        $statement->execute($params);
        $counts = $statement->fetch();

        return [
            'assignments' => (int)$counts['assignments'],
            'attendance' => (int)$counts['attendance'],
        ];
    }

    /** Thêm ca mới cho ngày; lặp lại đúng ca đã có thì giữ nguyên, không thay ca khác. */
    public function saveAssignment(int $employeeId, int $shiftId, string $date): void
    {
        $pdo=$this->connection(); $owns=!$pdo->inTransaction(); if($owns)$pdo->beginTransaction();
        try {
            $lock=$pdo->getAttribute(PDO::ATTR_DRIVER_NAME)==='mysql'?' FOR UPDATE':'';
            $active=Database::activeEmployeePredicate('', $pdo);
            $e=$pdo->prepare('SELECT 1 FROM NhanVien WHERE MaNV=:id AND '.$active.$lock); $e->execute(['id'=>$employeeId]);
            if($e->fetchColumn()===false) throw new InvalidArgumentException('Không thể phân ca cho nhân viên đã xóa hoặc không tồn tại.');
            $type=$this->shiftTypeExpression($pdo); $q=$pdo->prepare("SELECT MaCa,GioBatDau,GioKetThuc,{$type} AS LoaiCa FROM CaLamViec WHERE MaCa=:id AND TrangThai=1".$lock); $q->execute(['id'=>$shiftId]); $shift=$q->fetch();
            if(!$shift) throw new InvalidArgumentException('Ca làm việc không tồn tại hoặc đã ngừng sử dụng.');
            $dup=$pdo->prepare('SELECT MaPhanCa FROM PhanCaNhanVien WHERE MaNV=:employee_id AND MaCa=:shift_id AND NgayLamViec=:work_date'.$lock);
            $dup->execute(['employee_id'=>$employeeId,'shift_id'=>$shiftId,'work_date'=>$date]);
            if($dup->fetchColumn()!==false){if($owns)$pdo->commit();return;}
            $this->requireMultiShiftSchema($pdo);
            $extendOpenSession=$this->assertCanAddShift($pdo,$employeeId,$shift,$date);
            $this->assertNoScheduleOverlap($pdo,$employeeId,$shift,$date);
            $i=$pdo->prepare('INSERT INTO PhanCaNhanVien(MaNV,MaCa,NgayLamViec) VALUES(:employee_id,:shift_id,:work_date)');
            $i->execute(['employee_id'=>$employeeId,'shift_id'=>$shiftId,'work_date'=>$date]);
            if($extendOpenSession&&!$this->extendOpenWorkSession($pdo,$employeeId,(int)$pdo->lastInsertId()))throw new InvalidArgumentException('Không thể gộp ca tăng ca vào phiên đang mở; lịch không nối tiếp hoặc vượt khoảng nghỉ cho phép.');
            if($owns)$pdo->commit();
        } catch(Throwable $x){if($owns&&$pdo->inTransaction())$pdo->rollBack();throw $x;}
    }

    public function bulkAssign(array $employeeIds, int $shiftId, string $startDate, string $endDate, array $weekdays): array
    {
        $employeeIds=array_values(array_unique(array_map('intval',$employeeIds))); sort($employeeIds);
        $weekdays=array_values(array_unique(array_map('intval',$weekdays))); $pdo=$this->connection(); $pdo->beginTransaction();
        try {
            $this->requireActiveShiftForUpdate($pdo,$shiftId); $this->requireEmployees($pdo,$employeeIds);
            $type=$this->shiftTypeExpression($pdo); $q=$pdo->prepare("SELECT MaCa,GioBatDau,GioKetThuc,{$type} AS LoaiCa FROM CaLamViec WHERE MaCa=:id AND TrangThai=1"); $q->execute(['id'=>$shiftId]); $shift=$q->fetch();
            if(!$shift) throw new InvalidArgumentException('Ca làm việc không tồn tại hoặc đã ngừng sử dụng.');
            $r=['processed'=>0,'created'=>0,'updated'=>0,'skipped'=>0];
            $lockSuffix=$pdo->getAttribute(PDO::ATTR_DRIVER_NAME)==='mysql'?' FOR UPDATE':'';
            $find=$pdo->prepare('SELECT MaPhanCa FROM PhanCaNhanVien WHERE MaNV=:employee_id AND MaCa=:shift_id AND NgayLamViec=:work_date'.$lockSuffix);
            $ins=$pdo->prepare('INSERT INTO PhanCaNhanVien(MaNV,MaCa,NgayLamViec) VALUES(:employee_id,:shift_id,:work_date)');
            for($d=new DateTimeImmutable($startDate),$end=new DateTimeImmutable($endDate);$d<=$end;$d=$d->modify('+1 day')) {
                if(!in_array((int)$d->format('N'),$weekdays,true)) continue;
                $date=$d->format('Y-m-d');
                foreach($employeeIds as $employee) {
                    $r['processed']++; $find->execute(['employee_id'=>$employee,'shift_id'=>$shiftId,'work_date'=>$date]);
                    if($find->fetchColumn()!==false){$r['skipped']++;continue;}
                    $this->requireMultiShiftSchema($pdo);
                    $extendOpenSession=$this->assertCanAddShift($pdo,$employee,$shift,$date);
                    $this->assertNoScheduleOverlap($pdo,$employee,$shift,$date);
                    $ins->execute(['employee_id'=>$employee,'shift_id'=>$shiftId,'work_date'=>$date]);
                    if($extendOpenSession&&!$this->extendOpenWorkSession($pdo,$employee,(int)$pdo->lastInsertId()))throw new InvalidArgumentException('Không thể gộp ca tăng ca vào phiên đang mở; toàn bộ phân ca hàng loạt được hủy.');
                    $r['created']++;
                }
            }
            $pdo->commit(); return $r;
        } catch(Throwable $x){if($pdo->inTransaction())$pdo->rollBack();throw $x;}
    }

    public function copyWeek(string $sourceWeek, string $targetWeek): array
    {
        $pdo=$this->connection(); $active=Database::activeEmployeePredicate('NV',$pdo); $lockSuffix=$pdo->getAttribute(PDO::ATTR_DRIVER_NAME)==='mysql'?' FOR UPDATE':''; $pdo->beginTransaction();
        try {
            $sourceEnd=(new DateTimeImmutable($sourceWeek))->modify('+6 days')->format('Y-m-d');
            $q=$pdo->prepare("SELECT PCN.MaNV,PCN.MaCa,PCN.NgayLamViec FROM PhanCaNhanVien PCN JOIN NhanVien NV ON NV.MaNV=PCN.MaNV AND {$active} WHERE PCN.NgayLamViec BETWEEN :start_date AND :end_date ORDER BY PCN.NgayLamViec,PCN.MaNV,PCN.MaCa".$lockSuffix);
            $q->execute(['start_date'=>$sourceWeek,'end_date'=>$sourceEnd]); $rows=$q->fetchAll();
            if(!$rows){$pdo->commit();return ['processed'=>0,'created'=>0,'updated'=>0,'skipped'=>0];}
            $ids=array_values(array_unique(array_map(static fn($r)=>(int)$r['MaCa'],$rows))); $this->requireActiveShifts($pdo,$ids);
            $employees=array_values(array_unique(array_map(static fn($r)=>(int)$r['MaNV'],$rows))); $this->requireEmployees($pdo,$employees);
            $find=$pdo->prepare('SELECT MaPhanCa FROM PhanCaNhanVien WHERE MaNV=:employee_id AND MaCa=:shift_id AND NgayLamViec=:work_date'.$lockSuffix);
            $type=$this->shiftTypeExpression($pdo); $getShift=$pdo->prepare("SELECT MaCa,GioBatDau,GioKetThuc,{$type} AS LoaiCa FROM CaLamViec WHERE MaCa=:id");
            $insert=$pdo->prepare('INSERT INTO PhanCaNhanVien(MaNV,MaCa,NgayLamViec) VALUES(:employee_id,:shift_id,:work_date)');
            $r=['processed'=>0,'created'=>0,'updated'=>0,'skipped'=>0];
            foreach($rows as $row) {
                $offset=(int)(new DateTimeImmutable($sourceWeek))->diff(new DateTimeImmutable((string)$row['NgayLamViec']))->days;
                $date=(new DateTimeImmutable($targetWeek))->modify('+'.$offset.' days')->format('Y-m-d'); $employee=(int)$row['MaNV']; $shiftId=(int)$row['MaCa']; $r['processed']++;
                $find->execute(['employee_id'=>$employee,'shift_id'=>$shiftId,'work_date'=>$date]);
                if($find->fetchColumn()!==false){$r['skipped']++;continue;}
                $this->requireMultiShiftSchema($pdo);
                $getShift->execute(['id'=>$shiftId]); $shift=$getShift->fetch();
                if(!$shift) throw new InvalidArgumentException('Không tìm thấy ca nguồn để sao chép.');
                $extendOpenSession=$this->assertCanAddShift($pdo,$employee,$shift,$date); $this->assertNoScheduleOverlap($pdo,$employee,$shift,$date);
                $insert->execute(['employee_id'=>$employee,'shift_id'=>$shiftId,'work_date'=>$date]);
                if($extendOpenSession&&!$this->extendOpenWorkSession($pdo,$employee,(int)$pdo->lastInsertId()))throw new InvalidArgumentException('Không thể gộp ca tăng ca vào phiên đang mở; thao tác copy tuần đã được rollback.');
                $r['created']++;
            }
            $pdo->commit(); return $r;
        } catch(Throwable $x){if($pdo->inTransaction())$pdo->rollBack();throw $x;}
    }

        private function hasShiftTypeColumn(PDO $pdo): bool
    {
        if($pdo->getAttribute(PDO::ATTR_DRIVER_NAME)==='sqlite'){
            foreach($pdo->query('PRAGMA table_info(CaLamViec)')->fetchAll(PDO::FETCH_ASSOC) as $column)if(strcasecmp((string)$column['name'],'LoaiCa')===0)return true;
            return false;
        }
        $q=$pdo->prepare("SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='CaLamViec' AND COLUMN_NAME='LoaiCa' LIMIT 1");$q->execute();return $q->fetchColumn()!==false;
    }
    private function requireMultiShiftSchema(PDO $pdo): void
    {
        if($pdo->getAttribute(PDO::ATTR_DRIVER_NAME)==='sqlite')return;
        $q=$pdo->prepare("SELECT COUNT(*) FROM information_schema.STATISTICS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='PhanCaNhanVien' AND INDEX_NAME='UQ_PhanCaNhanVien_MaNV_NgayLamViec'");$q->execute();
        if((int)$q->fetchColumn()>0)throw new InvalidArgumentException('Cần áp dụng migration nhiều ca/ngày trước khi phân ca thêm.');
        $q=$pdo->prepare("SELECT COUNT(*) FROM information_schema.STATISTICS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='PhanCaNhanVien' AND INDEX_NAME='UQ_PCN_MaNV_MaCa_Ngay'");$q->execute();
        if((int)$q->fetchColumn()===0)throw new InvalidArgumentException('Schema nhiều ca/ngày chưa hoàn tất migration; chưa thể ghi lịch mới.');
    }

    private function shiftTypeExpression(PDO $pdo): string
    {
        if ($pdo->getAttribute(PDO::ATTR_DRIVER_NAME) === 'sqlite') {
            foreach ($pdo->query('PRAGMA table_info(CaLamViec)')->fetchAll(PDO::FETCH_ASSOC) as $column) {
                if (strcasecmp((string)$column['name'], 'LoaiCa') === 0) return 'LoaiCa';
            }
            return "'THUONG'";
        }
        $q=$pdo->prepare("SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='CaLamViec' AND COLUMN_NAME='LoaiCa' LIMIT 1");
        $q->execute();
        return $q->fetchColumn() !== false ? 'LoaiCa' : "'THUONG'";
    }

    /** Regular shifts cannot be retroactively changed after a punch; a future overtime assignment may extend an open workday. */
    private function assertCanAddShift(PDO $pdo,int $employeeId,array $shift,string $date):bool
    {
        if(WorkSessionDAO::schemaAvailable($pdo)){
            $sessionLock=$pdo->getAttribute(PDO::ATTR_DRIVER_NAME)==='mysql'?' FOR UPDATE':'';
            $query=$pdo->prepare("SELECT MaPhien,GioRa,TrangThai FROM PhienChamCong WHERE MaNV=:employee_id AND (TrangThai='OPEN' OR DATE(COALESCE(DuKienVao,GioVao))=:work_date OR DATE(GioVao)=:work_date_again) ORDER BY CASE WHEN TrangThai='OPEN' THEN 0 ELSE 1 END,GioVao DESC,MaPhien DESC LIMIT 1".$sessionLock);
            $query->execute(['employee_id'=>$employeeId,'work_date'=>$date,'work_date_again'=>$date]);$session=$query->fetch(PDO::FETCH_ASSOC);
            if($session!==false){
                if(strtoupper((string)($shift['LoaiCa']??'THUONG'))==='TANG_CA'&&$session['GioRa']===null&&$session['TrangThai']==='OPEN'){
                    if((new WorkSessionDAO($pdo))->canExtendOpenSessionForShift($employeeId,$shift,$date))return true;
                }
                throw new InvalidArgumentException('Không thể thêm phân ca: phiên chấm công của ngày này đã bắt đầu hoặc hoàn tất.');
            }
        }
        $dayEnd=(new DateTimeImmutable($date))->modify('+1 day')->format('Y-m-d').' 00:00:00';
        $lock=$pdo->getAttribute(PDO::ATTR_DRIVER_NAME)==='mysql'?' FOR UPDATE':'';
        $q=$pdo->prepare('SELECT MaCC,GioVao,GioRa FROM ChamCong WHERE MaNV=:employee_id AND GioVao>=:day_start AND GioVao<:day_end ORDER BY GioVao DESC LIMIT 1'.$lock);
        $q->execute(['employee_id'=>$employeeId,'day_start'=>$date.' 00:00:00','day_end'=>$dayEnd]);$attendance=$q->fetch();
        if($attendance===false)return false;
        throw new InvalidArgumentException('Không thể thêm phân ca: nhân viên đã chấm công trong ngày này.');
    }

    private function extendOpenWorkSession(PDO $pdo,int $employeeId,int $assignmentId):bool
    {
        return (new WorkSessionDAO($pdo))->extendOpenSessionForAssignment($employeeId,$assignmentId);
    }

    /** Compare absolute schedule intervals over adjacent dates, including overnight shifts. */
    private function assertNoScheduleOverlap(PDO $pdo,int $employeeId,array $candidate,string $date,?int $excludeAssignmentId=null):void
    {
        $day=new DateTimeImmutable($date);
        $params=['employee_id'=>$employeeId,'date_from'=>$day->modify('-1 day')->format('Y-m-d'),'date_to'=>$day->modify('+1 day')->format('Y-m-d')];
        $sql='SELECT PCN.MaPhanCa,PCN.NgayLamViec,CLV.GioBatDau,CLV.GioKetThuc FROM PhanCaNhanVien PCN JOIN CaLamViec CLV ON CLV.MaCa=PCN.MaCa WHERE PCN.MaNV=:employee_id AND PCN.NgayLamViec BETWEEN :date_from AND :date_to';
        if($excludeAssignmentId!==null){$sql.=' AND PCN.MaPhanCa<>:excluded';$params['excluded']=$excludeAssignmentId;}
        $q=$pdo->prepare($sql);$q->execute($params);
        [$a,$b]=$this->shiftInterval($date,(string)$candidate['GioBatDau'],(string)$candidate['GioKetThuc']);
        foreach($q->fetchAll() as $row){[$c,$d]=$this->shiftInterval((string)$row['NgayLamViec'],(string)$row['GioBatDau'],(string)$row['GioKetThuc']);if($a<$d&&$c<$b)throw new InvalidArgumentException('Ca bị chồng lấn với lịch đã phân cho nhân viên trong cùng khoảng thời gian.');}
    }
    private function shiftInterval(string $date,string $start,string $end):array
    {
        $tz=new DateTimeZone('Asia/Ho_Chi_Minh');$a=DateTimeImmutable::createFromFormat('!Y-m-d H:i:s',$date.' '.substr($start,0,8),$tz);$b=DateTimeImmutable::createFromFormat('!Y-m-d H:i:s',$date.' '.substr($end,0,8),$tz);
        if(!$a||!$b)throw new RuntimeException('Giờ ca không hợp lệ.');if($b<=$a)$b=$b->modify('+1 day');return [$a,$b];
    }
private function requireActiveShiftForUpdate(PDO $pdo, int $shiftId): void
    {
        $lockSuffix = $pdo->getAttribute(PDO::ATTR_DRIVER_NAME) === 'mysql' ? ' FOR UPDATE' : '';
        $statement = $pdo->prepare('SELECT 1 FROM CaLamViec WHERE MaCa = :shift_id AND TrangThai = 1' . $lockSuffix);
        $statement->execute(['shift_id' => $shiftId]);
        if ($statement->fetchColumn() === false) {
            throw new InvalidArgumentException('Ca làm việc không tồn tại hoặc đã ngừng sử dụng.');
        }
    }

    private function requireActiveShifts(PDO $pdo, array $shiftIds): void
    {
        $placeholders = implode(',', array_fill(0, count($shiftIds), '?'));
        $lockSuffix = $pdo->getAttribute(PDO::ATTR_DRIVER_NAME) === 'mysql' ? ' FOR UPDATE' : '';
        $statement = $pdo->prepare("SELECT MaCa FROM CaLamViec WHERE TrangThai = 1 AND MaCa IN ({$placeholders}){$lockSuffix}");
        $statement->execute($shiftIds);
        if (count($statement->fetchAll(PDO::FETCH_COLUMN)) !== count($shiftIds)) {
            throw new InvalidArgumentException('Tuần nguồn có ca đã ngừng sử dụng; không thể sao chép lịch này.');
        }
    }

    private function requireEmployees(PDO $pdo, array $employeeIds): void
    {
        if ($employeeIds === []) {
            throw new InvalidArgumentException('Không có nhân viên hợp lệ để phân ca.');
        }
        $placeholders = implode(',', array_fill(0, count($employeeIds), '?'));
        $lockSuffix = $pdo->getAttribute(PDO::ATTR_DRIVER_NAME) === 'mysql' ? ' FOR UPDATE' : '';
        $activeEmployee = Database::activeEmployeePredicate('', $pdo);
        $statement = $pdo->prepare(
            "SELECT MaNV FROM NhanVien WHERE {$activeEmployee} AND MaNV IN ({$placeholders}){$lockSuffix}"
        );
        $statement->execute($employeeIds);
        if (count($statement->fetchAll(PDO::FETCH_COLUMN)) !== count($employeeIds)) {
            throw new InvalidArgumentException('Danh sách có nhân viên không còn tồn tại.');
        }
    }

    /** Đổi ca của bản phân công đã tồn tại mà không thay nhân viên/ngày. */
    public function updateAssignmentShift(int $assignmentId, int $shiftId): void
    {
        $pdo = $this->connection();
        $ownsTransaction = !$pdo->inTransaction();
        if ($ownsTransaction) {
            $pdo->beginTransaction();
        }
        try {
            $lockSuffix = $pdo->getAttribute(PDO::ATTR_DRIVER_NAME) === 'mysql' ? ' FOR UPDATE' : '';
            $activeEmployee = Database::activeEmployeePredicate('', $pdo);
            $assignment = $pdo->prepare('SELECT MaNV, MaCa, NgayLamViec FROM PhanCaNhanVien WHERE MaPhanCa = :assignment_id' . $lockSuffix);
            $assignment->execute(['assignment_id' => $assignmentId]);
            $assignmentRow = $assignment->fetch();
            if ($assignmentRow === false) {
                throw new InvalidArgumentException('Không tìm thấy phân ca cần đổi.');
            }
            $employeeId = (int)$assignmentRow['MaNV'];

            $employee = $pdo->prepare(
                'SELECT 1 FROM NhanVien WHERE MaNV = :employee_id AND ' . $activeEmployee . $lockSuffix
            );
            $employee->execute(['employee_id' => (int)$employeeId]);
            if ($employee->fetchColumn() === false) {
                throw new InvalidArgumentException('Không thể đổi ca cho nhân viên đã xóa.');
            }

            $shift = $pdo->prepare('SELECT 1 FROM CaLamViec WHERE MaCa = :shift_id AND TrangThai = 1' . $lockSuffix);
            $shift->execute(['shift_id' => $shiftId]);
            if ($shift->fetchColumn() === false) {
                throw new InvalidArgumentException('Ca làm việc không tồn tại hoặc đã ngừng sử dụng.');
            }

            if ((int)$assignmentRow['MaCa'] === $shiftId) {
                if ($ownsTransaction) {
                    $pdo->commit();
                }
                return;
            }
            $this->assertNoAttendanceForWorkday($pdo, $employeeId, (string)$assignmentRow['NgayLamViec']);
            $newShift=$pdo->prepare('SELECT MaCa,GioBatDau,GioKetThuc,LoaiCa FROM CaLamViec WHERE MaCa=:shift_id');
            $newShift->execute(['shift_id'=>$shiftId]);$newShiftRow=$newShift->fetch();
            if($newShiftRow===false)throw new InvalidArgumentException('Ca làm việc không tồn tại.');
            $this->assertNoScheduleOverlap($pdo,$employeeId,$newShiftRow,(string)$assignmentRow['NgayLamViec'],$assignmentId);

            $statement = $pdo->prepare(<<<'SQL'
            UPDATE PhanCaNhanVien
            SET MaCa = :shift_id
            WHERE MaPhanCa = :assignment_id
                AND EXISTS (
                    SELECT 1 FROM CaLamViec
                    WHERE MaCa = :active_shift_id AND TrangThai = 1
                )
            SQL);
            $statement->execute([
                'shift_id' => $shiftId,
                'assignment_id' => $assignmentId,
                'active_shift_id' => $shiftId,
            ]);
            if ($statement->rowCount() !== 1) {
                throw new RuntimeException('Shift assignment update did not affect one row.');
            }
            if ($ownsTransaction) {
                $pdo->commit();
            }
        } catch (Throwable $exception) {
            if ($ownsTransaction && $pdo->inTransaction()) {
                $pdo->rollBack();
            }
            throw $exception;
        }
    }

    /** Hủy phân ca nguyên tử; giữ phân công nếu đã phát sinh chấm công trong ngày đó. */
    public function unassignAssignment(int $assignmentId): array
    {
        $pdo = $this->connection();
        $pdo->beginTransaction();
        try {
            $lockSuffix = $pdo->getAttribute(PDO::ATTR_DRIVER_NAME) === 'mysql' ? ' FOR UPDATE' : '';
            $statement = $pdo->prepare(
                'SELECT MaNV, NgayLamViec FROM PhanCaNhanVien WHERE MaPhanCa = :assignment_id' . $lockSuffix
            );
            $statement->execute(['assignment_id' => $assignmentId]);
            $assignment = $statement->fetch();
            if ($assignment === false) {
                $pdo->rollBack();
                return ['status' => 'not_found', 'date' => null];
            }

            $workDate = (string)$assignment['NgayLamViec'];
            $dayStart = $workDate . ' 00:00:00';
            $dayEnd = (new DateTimeImmutable($workDate))->modify('+1 day')->format('Y-m-d') . ' 00:00:00';
            $attendance = $pdo->prepare(<<<'SQL'
                SELECT 1
                FROM ChamCong
                WHERE MaNV = :employee_id
                    AND GioVao >= :day_start
                    AND GioVao < :day_end
                LIMIT 1
                SQL);
            $attendance->execute([
                'employee_id' => (int)$assignment['MaNV'],
                'day_start' => $dayStart,
                'day_end' => $dayEnd,
            ]);
            if ($attendance->fetchColumn() !== false) {
                $pdo->commit();
                return ['status' => 'attendance_exists', 'date' => $workDate];
            }
            if(WorkSessionDAO::schemaAvailable($pdo)){
                $sessionLock = $pdo->getAttribute(PDO::ATTR_DRIVER_NAME) === 'mysql' ? ' FOR UPDATE' : '';
                $sessionUse=$pdo->prepare('SELECT 1 FROM PhienChamCongPhanCa WHERE MaPhanCa=:id LIMIT 1'.$sessionLock);$sessionUse->execute(['id'=>$assignmentId]);
                if($sessionUse->fetchColumn()!==false){$pdo->commit();return ['status'=>'attendance_exists','date'=>$workDate];}
            }

            $delete = $pdo->prepare(
                'DELETE FROM PhanCaNhanVien WHERE MaPhanCa = :assignment_id'
            );
            $delete->execute(['assignment_id' => $assignmentId]);
            $pdo->commit();

            return ['status' => 'deleted', 'date' => $workDate];
        } catch (Throwable $exception) {
            if ($pdo->inTransaction()) {
                $pdo->rollBack();
            }
            throw $exception;
        }
    }

    /** Preserve the shift recorded for an employee who has already checked in on this workday. */
    private function assertNoAttendanceForWorkday(PDO $pdo, int $employeeId, string $date): void
    {
        if(WorkSessionDAO::schemaAvailable($pdo)){
            $sessionLock = $pdo->getAttribute(PDO::ATTR_DRIVER_NAME) === 'mysql' ? ' FOR UPDATE' : '';
            $session=$pdo->prepare('SELECT 1 FROM PhienChamCong P JOIN PhienChamCongPhanCa L ON L.MaPhien=P.MaPhien JOIN PhanCaNhanVien PCN ON PCN.MaPhanCa=L.MaPhanCa WHERE P.MaNV=:employee_id AND PCN.NgayLamViec=:work_date AND P.GioVao IS NOT NULL LIMIT 1'.$sessionLock);
            $session->execute(['employee_id'=>$employeeId,'work_date'=>$date]);
            if($session->fetchColumn()!==false)throw new InvalidArgumentException('Không thể sửa/hủy phân ca ngày '.$date.' vì phiên làm việc đã được ghi nhận.');
        }
        $dayEnd = (new DateTimeImmutable($date))->modify('+1 day')->format('Y-m-d') . ' 00:00:00';
        $lockSuffix = $pdo->getAttribute(PDO::ATTR_DRIVER_NAME) === 'mysql' ? ' FOR UPDATE' : '';
        $attendance = $pdo->prepare(
            'SELECT MaCC FROM ChamCong WHERE MaNV = :employee_id AND GioVao >= :day_start AND GioVao < :day_end LIMIT 1' . $lockSuffix
        );
        $attendance->execute([
            'employee_id' => $employeeId,
            'day_start' => $date . ' 00:00:00',
            'day_end' => $dayEnd,
        ]);
        if ($attendance->fetchColumn() !== false) {
            throw new InvalidArgumentException('Không thể tạo hoặc đổi phân ca ngày ' . $date . ' vì nhân viên đã chấm công.');
        }
    }

    private function exists(string $table, string $column, int $id): bool
    {
        $statement = $this->connection()->prepare(
            "SELECT 1 FROM {$table} WHERE {$column} = :id LIMIT 1"
        );
        $statement->execute(['id' => $id]);

        return $statement->fetchColumn() !== false;
    }

    public function getWorkSessionMergeGapMinutes(): int
    {
        $pdo = $this->connection();
        try {
            $driver = (string)$pdo->getAttribute(PDO::ATTR_DRIVER_NAME);
            if ($driver === 'sqlite') {
                $exists = (bool)$pdo->query("SELECT 1 FROM sqlite_master WHERE type='table' AND name='CauHinhChamCong'")->fetchColumn();
            } else {
                $stmt = $pdo->prepare("SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'CauHinhChamCong'");
                $stmt->execute();
                $exists = (bool)$stmt->fetchColumn();
            }
            if (!$exists) return 30;
            $stmt = $pdo->prepare('SELECT GiaTri FROM CauHinhChamCong WHERE MaCauHinh = :key');
            $stmt->execute(['key' => 'WORK_SESSION_MERGE_GAP_MINUTES']);
            $value = $stmt->fetchColumn();
            return $value !== false && ctype_digit((string)$value) && (int)$value <= 1440 ? (int)$value : 30;
        } catch (PDOException $e) {
            throw new RuntimeException('Không thể đọc cấu hình gộp phiên chấm công.', 0, $e);
        }
    }

    public function saveWorkSessionMergeGapMinutes(int $minutes): void
    {
        if ($minutes < 0 || $minutes > 1440) throw new InvalidArgumentException('Khoảng cách gộp phải từ 0 đến 1440 phút.');
        $pdo = $this->connection();
        try {
            $stmt = $pdo->prepare('UPDATE CauHinhChamCong SET GiaTri = :value WHERE MaCauHinh = :key');
            $stmt->execute(['value' => (string)$minutes, 'key' => 'WORK_SESSION_MERGE_GAP_MINUTES']);
            if ($stmt->rowCount() === 0) {
                $check = $pdo->prepare('SELECT 1 FROM CauHinhChamCong WHERE MaCauHinh = :key');
                $check->execute(['key' => 'WORK_SESSION_MERGE_GAP_MINUTES']);
                if (!$check->fetchColumn()) {
                    $insert = $pdo->prepare('INSERT INTO CauHinhChamCong(MaCauHinh,GiaTri) VALUES(:key,:value)');
                    $insert->execute(['key' => 'WORK_SESSION_MERGE_GAP_MINUTES', 'value' => (string)$minutes]);
                }
            }
        } catch (PDOException $e) {
            throw new RuntimeException('Chưa có bảng cấu hình phiên. Hãy chạy migration multi-shift trước khi lưu.', 0, $e);
        }
    }

    private function connection(): PDO
    {
        return $this->connection ?? Database::getConnection();
    }

    private function setShiftStatus(int $shiftId, int $status): bool
    {
        $statement = $this->connection()->prepare(
            'UPDATE CaLamViec SET TrangThai = :status WHERE MaCa = :shift_id'
        );
        $statement->execute(['status' => $status, 'shift_id' => $shiftId]);

        return $statement->rowCount() > 0 || $this->shiftExists($shiftId);
    }
}

