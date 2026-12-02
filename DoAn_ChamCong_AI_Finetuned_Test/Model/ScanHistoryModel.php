<?php
declare(strict_types=1);
require_once __DIR__ . '/DAO/ScanHistoryDAO.php';
if (!class_exists('ScanHistoryModel', false)) { class_alias(ScanHistoryDAO::class, 'ScanHistoryModel'); }

