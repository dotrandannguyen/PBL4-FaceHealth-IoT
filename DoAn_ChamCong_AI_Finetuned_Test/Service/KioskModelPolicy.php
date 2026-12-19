<?php
declare(strict_types=1);

require_once __DIR__ . '/../Security/LocalRequestGuard.php';

final class KioskModelPolicy
{
    public static function allowsAutomaticAttendance(?string $manifestPath = null): bool
    {
        if (getenv('KIOSK_AUTO_PILOT_ENABLED') !== '1') {
            return false;
        }
        $raw = @file_get_contents($manifestPath ?? __DIR__ . '/../models/model_profiles.json');
        $manifest = is_string($raw) ? json_decode($raw, true) : null;
        $status = $manifest['profiles']['finetuned']['threshold_status'] ?? '';
        if (($manifest['attendance_writes_enabled'] ?? false) === true
            && $status === 'AI_READY_FOR_ATTENDANCE') {
            return true;
        }

        // Operator opt-in for this local clone. Do not mark model validation as passed.
        return $status === 'PREVIEW_ONLY'
            && getenv('PBL4_LOCAL_CAMERA_ATTENDANCE') === '1'
            && getenv('APP_DB_WRITES_ENABLED') === '1'
            && getenv('FACE_MODEL') === 'finetuned'
            && getenv('MARIADB_HOST') === '127.0.0.1'
            && getenv('MARIADB_DATABASE') === 'doan_chamcong_ai_finetuned_test'
            && getenv('MARIADB_USER') === 'pbl4_finetuned_app'
            && LocalRequestGuard::isDirectLoopback();
    }
}
