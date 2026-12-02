<?php
declare(strict_types=1);
require_once __DIR__ . '/DAO/ShiftDAO.php';
if (!class_exists('ShiftModel', false)) { class_alias(ShiftDAO::class, 'ShiftModel'); }

