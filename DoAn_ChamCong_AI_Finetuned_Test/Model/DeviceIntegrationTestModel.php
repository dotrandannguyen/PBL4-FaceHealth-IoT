<?php
declare(strict_types=1);
require_once __DIR__ . '/DAO/DeviceIntegrationTestDAO.php';
if (!class_exists('DeviceIntegrationTestModel', false)) { class_alias(DeviceIntegrationTestDAO::class, 'DeviceIntegrationTestModel'); }

