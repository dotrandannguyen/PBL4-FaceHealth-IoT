<?php
declare(strict_types=1);
require_once __DIR__ . '/DataBO.php';
require_once __DIR__ . '/../DAO/DashboardDAO.php';
require_once __DIR__ . '/../DashboardModel.php';
final class DashboardBO extends DataBO { protected static function daoClass(): string { return DashboardDAO::class; } }

