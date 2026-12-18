<?php
declare(strict_types=1);
require __DIR__ . '/../Service/KioskModelPolicy.php';

foreach ([
    'KIOSK_AUTO_PILOT_ENABLED=0', 'APP_DB_WRITES_ENABLED=1', 'FACE_MODEL=finetuned',
    'MARIADB_HOST=127.0.0.1', 'MARIADB_DATABASE=doan_chamcong_ai_finetuned_test',
    'MARIADB_USER=pbl4_finetuned_app', 'PBL4_LOCAL_CAMERA_ATTENDANCE=0',
] as $setting) putenv($setting);

function expectMode(bool $allowed, string $case): void
{
    if (KioskModelPolicy::allowsAutomaticAttendance() !== $allowed) {
        throw new RuntimeException($case);
    }
}

$_SERVER['REMOTE_ADDR'] = '127.0.0.1';
expectMode(false, 'Sample must not write');
putenv('PBL4_LOCAL_CAMERA_ATTENDANCE=1');
expectMode(false, 'Kiosk master switch remains mandatory');
putenv('KIOSK_AUTO_PILOT_ENABLED=1');
expectMode(true, 'Explicit local opt-in');
$_SERVER['REMOTE_ADDR'] = '192.0.2.1';
expectMode(false, 'Remote requests cannot use the local opt-in');
$_SERVER['REMOTE_ADDR'] = '::1';
expectMode(true, 'IPv6 loopback');
putenv('FACE_MODEL=original');
expectMode(false, 'Only Fine-tuned profile');
putenv('FACE_MODEL=finetuned');
putenv('MARIADB_DATABASE=other_schema');
expectMode(false, 'Only the test database');
putenv('MARIADB_DATABASE=doan_chamcong_ai_finetuned_test');
putenv('APP_DB_WRITES_ENABLED=0');
expectMode(false, 'Do not override read-only mode');
echo "8 kiosk model policy checks passed.\n";
