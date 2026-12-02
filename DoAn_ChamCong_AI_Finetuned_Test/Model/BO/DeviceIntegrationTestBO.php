<?php
declare(strict_types=1);
require_once __DIR__ . '/DataBO.php';
require_once __DIR__ . '/../DAO/DeviceIntegrationTestDAO.php';
require_once __DIR__ . '/../DeviceIntegrationTestModel.php';
final class DeviceIntegrationTestBO extends DataBO { protected static function daoClass(): string { return DeviceIntegrationTestDAO::class; } }

