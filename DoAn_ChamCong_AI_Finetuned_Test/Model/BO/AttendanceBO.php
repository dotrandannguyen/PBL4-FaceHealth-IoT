<?php
declare(strict_types=1);
require_once __DIR__ . '/DataBO.php';
require_once __DIR__ . '/../DAO/AttendanceDAO.php';
require_once __DIR__ . '/../AttendanceModel.php';
final class AttendanceBO extends DataBO { protected static function daoClass(): string { return AttendanceDAO::class; } }

