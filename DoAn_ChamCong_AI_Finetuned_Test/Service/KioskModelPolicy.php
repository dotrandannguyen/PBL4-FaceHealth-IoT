<?php
declare(strict_types=1);

/** Automatic attendance remains locked until the Fine-tuned profile is explicitly ready. */
final class KioskModelPolicy
{
    public static function allowsAutomaticAttendance(?string $manifestPath = null): bool
    {
        if (getenv('KIOSK_AUTO_PILOT_ENABLED') !== '1') {
            return false;
        }
        $raw = @file_get_contents($manifestPath ?? __DIR__ . '/../models/model_profiles.json');
        $manifest = is_string($raw) ? json_decode($raw, true) : null;
        return ($manifest['attendance_writes_enabled'] ?? false) === true
            && ($manifest['profiles']['finetuned']['threshold_status'] ?? '') === 'AI_READY_FOR_ATTENDANCE';
    }
}
