<?php
declare(strict_types=1);
require_once __DIR__ . '/DataBO.php';
require_once __DIR__ . '/../DAO/MyDAO.php';
require_once __DIR__ . '/../MyModel.php';
final class MyBO extends DataBO { protected static function daoClass(): string { return MyDAO::class; } }

