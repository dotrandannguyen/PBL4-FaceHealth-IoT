<?php
declare(strict_types=1);
require_once __DIR__ . '/DAO/DeviceDAO.php';
if (!class_exists('DeviceModel', false)) { class_alias(DeviceDAO::class, 'DeviceModel'); }

