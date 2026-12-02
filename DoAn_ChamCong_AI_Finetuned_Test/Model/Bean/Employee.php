<?php
declare(strict_types=1);

final class Employee
{
    private function __construct(private array $attributes) {}

    public static function fromRow(array $row): self
    {
        if (!array_key_exists('MaNV', $row) || !array_key_exists('HoTen', $row)) {
            throw new InvalidArgumentException('Employee row must contain MaNV and HoTen.');
        }
        return new self($row);
    }

    public function id(): int { return (int)$this->attributes['MaNV']; }
    public function name(): string { return (string)$this->attributes['HoTen']; }
    public function toArray(): array { return $this->attributes; }
}