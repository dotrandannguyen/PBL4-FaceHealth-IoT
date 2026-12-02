<?php
declare(strict_types=1);
require_once __DIR__ . '/DataBO.php';
require_once __DIR__ . '/../DAO/HealthDAO.php';
require_once __DIR__ . '/../HealthModel.php';
final class HealthBO extends DataBO { protected static function daoClass(): string { return HealthDAO::class; } }

