<?php
declare(strict_types=1);

final class IoTHealthSessionStore
{
    private const PENDING_TTL = 180;
    private const COMPLETED_TTL = 600;
    private string $directory;
    private string $statePath;
    private string $lockPath;

    public function __construct(?string $directory = null)
    {
        if ($directory === null) {
            $base = getenv('LOCALAPPDATA') ?: sys_get_temp_dir();
            $directory = rtrim($base, '\\/') . DIRECTORY_SEPARATOR . 'PBL4_Finetuned_IoT_Sessions';
        }
        $this->directory = rtrim($directory, '\\/');
        if ($this->directory === '' || (!is_dir($this->directory) && !mkdir($this->directory, 0700, true) && !is_dir($this->directory))) {
            throw new RuntimeException('IoT session storage is unavailable.');
        }
        $this->statePath = $this->directory . DIRECTORY_SEPARATOR . 'sessions.json';
        $this->lockPath = $this->directory . DIRECTORY_SEPARATOR . 'sessions.lock';
    }

    public function issue(int $employeeId, string $deviceFingerprint): string
    {
        if ($employeeId < 1 || !preg_match('/^[a-f0-9]{64}$/D', $deviceFingerprint)) {
            throw new InvalidArgumentException('Invalid server identity or device credential.');
        }
        return $this->locked(function (array &$state) use ($employeeId, $deviceFingerprint): string {
            do {
                $id = bin2hex(random_bytes(16));
                $key = hash('sha256', $id);
            } while (isset($state[$key]));
            $state[$key] = [
                'employee_id' => $employeeId,
                'device_fingerprint' => $deviceFingerprint,
                'created_at' => time(),
                'status' => 'pending',
                'reading_id' => null,
            ];
            return $id;
        });
    }

    public function recordOnce(string $id, string $deviceFingerprint, callable $persist): array
    {
        if (!preg_match('/^[a-f0-9]{32}$/D', $id) || !preg_match('/^[a-f0-9]{64}$/D', $deviceFingerprint)) {
            throw new InvalidArgumentException('Invalid IoT session.');
        }
        $key = hash('sha256', $id);
        return $this->locked(function (array &$state) use ($key, $deviceFingerprint, $persist): array {
            $entry = $state[$key] ?? null;
            if (!is_array($entry)) {
                throw new DomainException('Recognition session was not found or expired.');
            }
            if (!is_string($entry['device_fingerprint'] ?? null) || !hash_equals($entry['device_fingerprint'], $deviceFingerprint)) {
                throw new DomainException('Recognition session belongs to another device.');
            }
            if (($entry['status'] ?? '') === 'completed') {
                $rowId = filter_var($entry['reading_id'] ?? null, FILTER_VALIDATE_INT, ['options' => ['min_range' => 1]]);
                if (!is_int($rowId)) throw new RuntimeException('Saved IoT session result is invalid.');
                return ['duplicate' => true, 'reading_id' => $rowId, 'employee_id' => (int)$entry['employee_id']];
            }
            if (($entry['status'] ?? '') !== 'pending') throw new DomainException('Recognition session is no longer active.');
            $rowId = $persist((int)$entry['employee_id']);
            if (!is_int($rowId) || $rowId < 1) throw new RuntimeException('Health reading was not persisted.');
            $entry['status'] = 'completed';
            $entry['reading_id'] = $rowId;
            $entry['completed_at'] = time();
            $state[$key] = $entry;
            return ['duplicate' => false, 'reading_id' => $rowId, 'employee_id' => (int)$entry['employee_id']];
        });
    }

    public function abort(string $id, string $deviceFingerprint): array
    {
        if (!preg_match('/^[a-f0-9]{32}$/D', $id) || !preg_match('/^[a-f0-9]{64}$/D', $deviceFingerprint)) {
            throw new InvalidArgumentException('Invalid IoT session.');
        }
        $key = hash('sha256', $id);
        return $this->locked(function (array &$state) use ($key, $deviceFingerprint): array {
            $entry = $state[$key] ?? null;
            if (!is_array($entry)) return ['state' => 'NOT_FOUND'];
            if (!is_string($entry['device_fingerprint'] ?? null) || !hash_equals($entry['device_fingerprint'], $deviceFingerprint)) {
                return ['state' => 'FORBIDDEN'];
            }
            if (($entry['status'] ?? '') === 'completed') return ['state' => 'ALREADY_SAVED', 'reading_id' => (int)$entry['reading_id']];
            unset($state[$key]);
            return ['state' => 'ABORTED'];
        });
    }

    private function locked(callable $operation): mixed
    {
        $lock = @fopen($this->lockPath, 'c+b');
        if ($lock === false || !flock($lock, LOCK_EX)) {
            if (is_resource($lock)) fclose($lock);
            throw new RuntimeException('IoT session storage lock is unavailable.');
        }
        try {
            $state = $this->read();
            $now = time();
            foreach ($state as $key => $entry) {
                if (!is_array($entry)) { unset($state[$key]); continue; }
                $created = filter_var($entry['created_at'] ?? null, FILTER_VALIDATE_INT);
                $ttl = ($entry['status'] ?? '') === 'completed' ? self::COMPLETED_TTL : self::PENDING_TTL;
                if (!is_int($created) || $created < $now - $ttl) unset($state[$key]);
            }
            $result = $operation($state);
            $this->write($state);
            return $result;
        } finally {
            flock($lock, LOCK_UN);
            fclose($lock);
        }
    }

    private function read(): array
    {
        if (!is_file($this->statePath)) return [];
        $raw = @file_get_contents($this->statePath);
        if (!is_string($raw) || $raw === '' || strlen($raw) > 1048576) throw new RuntimeException('IoT session state is unreadable.');
        $value = json_decode($raw, true);
        if (!is_array($value)) throw new RuntimeException('IoT session state is corrupt; refusing persistence.');
        return $value;
    }

    private function write(array $state): void
    {
        $raw = json_encode($state, JSON_THROW_ON_ERROR | JSON_UNESCAPED_SLASHES);
        $temporary = $this->statePath . '.' . bin2hex(random_bytes(6)) . '.tmp';
        if (file_put_contents($temporary, $raw, LOCK_EX) !== strlen($raw)) {
            @unlink($temporary);
            throw new RuntimeException('IoT session state could not be written.');
        }
        if (is_file($this->statePath) && !@unlink($this->statePath)) {
            @unlink($temporary);
            throw new RuntimeException('IoT session state could not be replaced.');
        }
        if (!@rename($temporary, $this->statePath)) {
            @unlink($temporary);
            throw new RuntimeException('IoT session state could not be committed.');
        }
    }
}
