<?php
declare(strict_types=1);

final class OperationalLogger
{
    private const MAX_BYTES = 2097152;
    private const MAX_BACKUPS = 4;

    public static function record(
        string $service,
        string $level,
        string $message,
        ?string $cooldownKey = null,
        int $cooldownSeconds = 0
    ): void {
        $service = strtoupper(preg_replace('/[^A-Z0-9_-]/i', '', $service) ?? 'WEB');
        $level = strtoupper($level);
        if (!in_array($level, ['INFO', 'WARN', 'ERROR'], true)) {
            $level = 'INFO';
        }
        $message = preg_replace('/[\r\n\t]+/', ' ', trim($message)) ?? '';
        $message = preg_replace('/(?i)\b(password|token|secret|authorization)\b\s*[:=]\s*\S+/', '$1=[redacted]', $message) ?? '';
        $message = preg_replace('/(?i)\bMaNV\b\s*[:=]\s*\S+/', 'MaNV=[redacted]', $message) ?? '';
        $message = preg_replace('/\bNV\d{2,}\b/i', '[employee]', $message) ?? '';
        $message = preg_replace('/\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b/i', '[email]', $message) ?? '';
        $message = preg_replace('/\b0\d{9,10}\b/', '[phone]', $message) ?? '';
        $message = function_exists('mb_substr') ? mb_substr($message, 0, 240, 'UTF-8') : substr($message, 0, 480);

        try {
            $directory = dirname(__DIR__) . DIRECTORY_SEPARATOR . 'runtime' . DIRECTORY_SEPARATOR . 'logs';
            if (!is_dir($directory) && !@mkdir($directory, 0770, true) && !is_dir($directory)) {
                return;
            }
            $path = $directory . DIRECTORY_SEPARATOR . strtolower($service) . '-events.jsonl';

            if ($cooldownKey !== null && $cooldownSeconds > 0) {
                $ratePath = $path . '.' . hash('sha256', $cooldownKey) . '.rate';
                $rate = @fopen($ratePath, 'c+');
                if (is_resource($rate)) {
                    if (flock($rate, LOCK_EX)) {
                        $previous = trim((string)stream_get_contents($rate));
                        $now = microtime(true);
                        if (is_numeric($previous) && ($now - (float)$previous) < $cooldownSeconds) {
                            flock($rate, LOCK_UN);
                            fclose($rate);
                            return;
                        }
                        ftruncate($rate, 0);
                        rewind($rate);
                        fwrite($rate, (string)$now);
                        fflush($rate);
                        flock($rate, LOCK_UN);
                    }
                    fclose($rate);
                }
            }

            $guard = @fopen($path . '.lock', 'c');
            if (!is_resource($guard) || !flock($guard, LOCK_EX)) {
                if (is_resource($guard)) {
                    fclose($guard);
                }
                return;
            }
            self::rotate($path);
            $entry = [
                'timestamp' => (new DateTimeImmutable('now', new DateTimeZone('Asia/Ho_Chi_Minh')))->format('Y-m-d\TH:i:s.vP'),
                'service' => $service,
                'level' => $level,
                'message' => $message,
            ];
            @file_put_contents(
                $path,
                json_encode($entry, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES | JSON_INVALID_UTF8_SUBSTITUTE) . "\n",
                FILE_APPEND
            );
            flock($guard, LOCK_UN);
            fclose($guard);
        } catch (Throwable) {
            // Logging must never block or fail an application operation.
        }
    }

    private static function rotate(string $path): void
    {
        clearstatcache(true, $path);
        if (!is_file($path) || (int)@filesize($path) < self::MAX_BYTES) {
            return;
        }
        for ($index = self::MAX_BACKUPS; $index >= 1; $index--) {
            $source = $index === 1 ? $path : $path . '.' . ($index - 1);
            $target = $path . '.' . $index;
            if (is_file($target)) {
                @unlink($target);
            }
            if (is_file($source)) {
                @rename($source, $target);
            }
        }
    }
}