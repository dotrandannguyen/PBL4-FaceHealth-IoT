<?php
declare(strict_types=1);

abstract class DataBO
{
    protected object $dao;
    abstract protected static function daoClass(): string;

    public function __construct(mixed $connection = null, mixed ...$dependencies)
    {
        $class = static::daoClass();
        if (is_object($connection) && !$connection instanceof PDO) {
            $this->dao = $connection;
            return;
        }
        $reflection = new ReflectionClass($class);
        $constructor = $reflection->getConstructor();
        if ($constructor === null || $constructor->getNumberOfParameters() === 0) {
            $this->dao = $reflection->newInstance();
            return;
        }
        $arguments = [$connection, ...$dependencies];
        $this->dao = $reflection->newInstanceArgs(array_slice($arguments, 0, $constructor->getNumberOfParameters()));
    }

    public function __call(string $method, array $arguments): mixed
    {
        if (!is_callable([$this->dao, $method])) {
            throw new BadMethodCallException(static::class . ' does not provide ' . $method . '().');
        }
        return $this->dao->{$method}(...$arguments);
    }
}