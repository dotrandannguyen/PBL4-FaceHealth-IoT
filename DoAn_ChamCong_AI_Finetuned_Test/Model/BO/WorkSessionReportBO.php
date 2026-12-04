<?php
declare(strict_types=1);

require_once __DIR__ . '/../../Model/Database/Database.php';
require_once __DIR__ . '/../DAO/WorkSessionDAO.php';
require_once __DIR__ . '/../../Service/WorkSessionReportService.php';

/** Application boundary for session-ledger history and summary queries. */
final class WorkSessionReportBO
{
    private ?PDO $connection;
    public function __construct(?PDO $connection=null){$this->connection=$connection;}
    private function pdo():PDO{return $this->connection??Database::getConnection();}
    public function isLedgerAvailable():bool{return WorkSessionDAO::schemaAvailable($this->pdo());}
    public function page(string $fromDate,string $toDate,?int $employeeId,?string $keyword,?string $status,int $limit,int $offset):array
    {
        return (new WorkSessionReportService($this->pdo()))->page($fromDate,$toDate,$employeeId,$keyword,$status,$limit,$offset);
    }
}
