<?php
declare(strict_types=1);
require_once __DIR__ . '/DataBO.php';
require_once __DIR__ . '/../DAO/DeviceDAO.php';
require_once __DIR__ . '/../DeviceModel.php';
final class DeviceBO extends DataBO { protected static function daoClass(): string { return DeviceDAO::class; } }

