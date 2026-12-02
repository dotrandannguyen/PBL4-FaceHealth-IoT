<?php
declare(strict_types=1);
require_once __DIR__ . '/DAO/EmployeeDAO.php';
if (!class_exists('EmployeeModel', false)) { class_alias(EmployeeDAO::class, 'EmployeeModel'); }

