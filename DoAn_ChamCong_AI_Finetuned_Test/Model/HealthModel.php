<?php
declare(strict_types=1);
require_once __DIR__ . '/DAO/HealthDAO.php';
if (!class_exists('HealthModel', false)) { class_alias(HealthDAO::class, 'HealthModel'); }

