<?php
declare(strict_types=1);
require_once __DIR__ . '/DAO/DashboardDAO.php';
if (!class_exists('DashboardModel', false)) { class_alias(DashboardDAO::class, 'DashboardModel'); }

