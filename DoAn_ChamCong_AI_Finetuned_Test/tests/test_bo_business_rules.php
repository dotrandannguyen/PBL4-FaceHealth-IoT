<?php
declare(strict_types=1);

require_once __DIR__ . '/../Model/BO/EmployeeBO.php';
require_once __DIR__ . '/../Model/BO/AccountBO.php';
require_once __DIR__ . '/../Model/BO/ShiftBO.php';
require_once __DIR__ . '/../Model/BO/FaceEmbeddingBO.php';

final class BusinessRuleDaoSpy
{
    public array $calls = [];
    public function __call(string $name, array $arguments): mixed
    {
        $this->calls[] = [$name, $arguments];
        return match ($name) {
            'createEmployee' => 17,
            'createEmployeeWithAccount' => 18,
            'bulkAssign', 'copyWeek' => ['processed' => 0, 'created' => 0, 'updated' => 0, 'skipped' => 0],
            'createShift' => true,
            'replaceByEmployee' => ['success' => true],
            'authenticate' => ['user_id' => 2, 'username' => 'staff', 'is_admin' => false, 'ma_nv' => 17],
            default => null,
        };
    }
}

$assertions = 0;
$assert = static function (bool $condition, string $message) use (&$assertions): void {
    $assertions++;
    if (!$condition) { throw new RuntimeException($message); }
};
$throws = static function (callable $operation, string $message) use ($assert): void {
    try { $operation(); } catch (InvalidArgumentException) { $assert(true, $message); return; }
    $assert(false, $message);
};

$employeeDao = new BusinessRuleDaoSpy();
$employee = new EmployeeBO($employeeDao);
$assert($employee->createEmployee('  Nhân viên thử  ') === 17, 'Employee BO delegates a normalized valid name.');
$throws(static fn() => $employee->createEmployee('  '), 'Employee BO rejects an empty name before persistence.');
$throws(static fn() => $employee->restore(0), 'Employee BO rejects invalid IDs before persistence.');
$assert(count($employeeDao->calls) === 1, 'Invalid employee commands do not reach DAO.');

$shiftDao = new BusinessRuleDaoSpy();
$shift = new ShiftBO($shiftDao);
$shift->createShift(' Ca sáng ', '08:00', '17:00');
$shift->bulkAssign([5, '5', 3], 1, '2026-12-07', '2026-12-13', [1, 2, 3, 4, 5]);
$throws(static fn() => $shift->bulkAssign([1], 1, '2026-12-14', '2026-12-07', [1]), 'Shift BO rejects reversed date ranges.');
$throws(static fn() => $shift->copyWeek('2026-12-08', '2026-12-15'), 'Shift BO requires Monday week anchors.');
$assert($shift->createShift('Ca đêm', '23:00', '06:00'), 'Shift BO accepts a valid overnight shift.');
$throws(static fn() => $shift->createShift('Ca rỗng', '23:00', '23:00'), 'Shift BO rejects a zero-duration shift.');
$assert(count($shiftDao->calls) === 3, 'Invalid shift commands do not reach DAO.');

$faceDao = new BusinessRuleDaoSpy();
$faces = new FaceEmbeddingBO($faceDao);
$throws(static fn() => $faces->replaceByEmployee(1, [], str_repeat('a', 64)), 'Face BO rejects incomplete five-pose enrollment before persistence.');
$assert($faceDao->calls === [], 'Invalid enrollment does not reach DAO.');

$accountDao = new BusinessRuleDaoSpy();
$account = new AccountBO($accountDao);
$user = $account->authenticate(' staff ', 'secret');
$assert(($user['username'] ?? null) === 'staff' && ($user['user_id'] ?? null) === 2, 'Account Bean accepts the authentication projection.');
$assert($account->authenticate('', 'secret') === null, 'Account BO rejects empty usernames.');
$assert(count($accountDao->calls) === 1, 'Invalid login input does not reach DAO.');

echo "PASS: {$assertions} BO business-rule assertions.\n";
