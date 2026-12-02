<?php
declare(strict_types=1);
require_once __DIR__ . '/DAO/AccountDAO.php';
if (!class_exists('AccountModel', false)) { class_alias(AccountDAO::class, 'AccountModel'); }

