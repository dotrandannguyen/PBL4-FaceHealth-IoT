<?php
declare(strict_types=1);
require_once __DIR__ . '/DAO/AttendanceDAO.php';
if (!class_exists('AttendanceModel', false)) { class_alias(AttendanceDAO::class, 'AttendanceModel'); }

