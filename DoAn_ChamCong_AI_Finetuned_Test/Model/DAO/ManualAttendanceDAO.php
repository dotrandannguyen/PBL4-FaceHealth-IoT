<?php
declare(strict_types=1);
require_once __DIR__ . '/WorkSessionDAO.php';

final class ManualAttendanceDAO
{
    public function __construct(private PDO $db) {}
    private function run(string $sql,array $values=[]): PDOStatement {
        $q=$this->db->prepare($sql);
        $q->execute($values);
        return $q;
    }
    public function isMysql(): bool { return $this->db->getAttribute(PDO::ATTR_DRIVER_NAME)==='mysql'; }
    private function lockRows(): string { return $this->isMysql()?' FOR UPDATE':''; }
    public function hasAuditColumns(): bool {
        if (!WorkSessionDAO::schemaAvailable($this->db)) return false;
        if ($this->db->getAttribute(PDO::ATTR_DRIVER_NAME)==='sqlite') {
            $names=array_column($this->run('PRAGMA table_info(PhienChamCong)')->fetchAll(PDO::FETCH_ASSOC),'name');
            return in_array('BoSungVao',$names,true) && in_array('BoSungRa',$names,true);
        }
        return (int)$this->run("SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND LOWER(TABLE_NAME)='phienchamcong' AND COLUMN_NAME IN ('BoSungVao','BoSungRa')")->fetchColumn()===2;
    }
    public function acquireEmployeeLock(string $lock): bool {
        return (int)$this->run('SELECT GET_LOCK(?,5)',[$lock])->fetchColumn()===1;
    }
    public function releaseEmployeeLock(string $lock): void {
        $this->run('SELECT RELEASE_LOCK(?)',[$lock]);
    }
    public function planHasAttendance(int $employee,string $plannedStart,string $from,string $to,array $assignmentIds): bool {
        $slots=implode(',',array_fill(0,count($assignmentIds),'?'));
        return $this->run("SELECT P.MaPhien FROM PhienChamCong P WHERE P.MaNV=? AND
            (P.DuKienVao=? OR (P.GioVao<? AND P.GioVao>=?)
            OR (P.GioVao<? AND P.GioRa>?) OR EXISTS(SELECT 1 FROM PhienChamCongPhanCa L WHERE L.MaPhien=P.MaPhien AND L.MaPhanCa IN ($slots)))
            LIMIT 1".$this->lockRows(),[$employee,$plannedStart,$to,$from,$to,$from,...$assignmentIds])->fetchColumn()!==false;
    }
    public function hasLegacyCheckIn(int $employee,string $from,string $to): bool {
        return $this->run('SELECT MaCC FROM ChamCong WHERE MaNV=? AND GioVao>=? AND GioVao<? LIMIT 1'.$this->lockRows(),[$employee,$from,$to])->fetchColumn()!==false;
    }
    public function insertCheckIn(int $employee,string $plannedStart,string $plannedEnd,string $stamp,string $status,string $audit,array $assignmentIds): int {
        $this->run('INSERT INTO PhienChamCong (MaNV,DuKienVao,DuKienRa,GioVao,TrangThai,BoSungVao) VALUES (?,?,?,?,?,?)',[$employee,$plannedStart,$plannedEnd,$stamp,$status,$audit]);
        $id=(int)$this->db->lastInsertId();
        $link=$this->db->prepare('INSERT INTO PhienChamCongPhanCa (MaPhien,MaPhanCa) VALUES (?,?)');
        foreach ($assignmentIds as $key) $link->execute([$id,$key]);
        $this->run('INSERT INTO PhienChamCongDot (MaPhien,GioVao) VALUES (?,?)',[$id,$stamp]);
        return $id;
    }
    public function lockOwnedSession(int $id,int $employee): ?array {
        $row=$this->run('SELECT DuKienVao,DuKienRa,GioVao,GioRa,TrangThai FROM PhienChamCong WHERE MaPhien=? AND MaNV=?'.$this->lockRows(),[$id,$employee])->fetch(PDO::FETCH_ASSOC);
        return $row===false?null:$row;
    }
    public function hasLaterCheckInBefore(int $employee,int $id,string $from,string $stamp): bool {
        return $this->run('SELECT MaPhien FROM PhienChamCong WHERE MaNV=? AND MaPhien<>? AND GioVao>? AND GioVao<? LIMIT 1'.$this->lockRows(),[$employee,$id,$from,$stamp])->fetchColumn()!==false;
    }
    public function closeOpenSegment(int $id,string $stamp): int {
        return $this->run('UPDATE PhienChamCongDot SET GioRa=? WHERE MaPhien=? AND GioRa IS NULL AND GioVao<?',[$stamp,$id,$stamp])->rowCount();
    }
    public function closeSessionWithAudit(int $id,string $stamp,string $audit): int {
        return $this->run("UPDATE PhienChamCong SET GioRa=?,TrangThai='CLOSED',BoSungRa=? WHERE MaPhien=? AND GioRa IS NULL AND BoSungRa IS NULL AND DuKienRa <= ?",[$stamp,$audit,$id,$stamp])->rowCount();
    }
    public function auditRows(array $ids): array {
        if ($ids===[]) return [];
        $slots=implode(',',array_fill(0,count($ids),'?'));
        return $this->run("SELECT MaPhien,BoSungVao,BoSungRa FROM PhienChamCong WHERE MaPhien IN ($slots)",$ids)->fetchAll(PDO::FETCH_ASSOC);
    }
}
