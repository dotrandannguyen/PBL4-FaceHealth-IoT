<?php
declare(strict_types=1);

final class Account
{
    private function __construct(private array $attributes) {}

    public static function fromRow(array $row): self
    {
        $hasStoredAccount = array_key_exists('MaNV', $row) && array_key_exists('TenDangNhap', $row);
        $hasAuthenticatedAccount = array_key_exists('user_id', $row)
            && array_key_exists('username', $row)
            && array_key_exists('is_admin', $row);
        if (!$hasStoredAccount && !$hasAuthenticatedAccount) {
            throw new InvalidArgumentException('Account row must contain account identity fields.');
        }
        return new self($row);
    }

    public function employeeId(): int { return (int)($this->attributes['MaNV'] ?? $this->attributes['ma_nv'] ?? 0); }
    public function username(): string { return (string)($this->attributes['TenDangNhap'] ?? $this->attributes['username'] ?? ''); }
    public function toArray(): array { return $this->attributes; }
}
