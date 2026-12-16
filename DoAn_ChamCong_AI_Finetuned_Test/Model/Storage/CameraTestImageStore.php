<?php
declare(strict_types=1);

/** Filesystem adapter for the device-connectivity test, not attendance evidence. */
final class CameraTestImageStore
{
    private const CREATE_ERROR = 'Cannot create test-image storage.';
    private const SAVE_ERROR = 'Cannot save JPEG test image.';
    private const READ_ERROR = 'Latest test image is unavailable.';

    public function __construct(private readonly ?string $appRoot = null) {}

    public function save(string $image): string
    {
        $directory = $this->directory(true);
        $filename = 'esp32cam_'
            . (new DateTimeImmutable('now', new DateTimeZone('Asia/Ho_Chi_Minh')))->format('Ymd_His_v')
            . '.jpg';
        $path = $directory . DIRECTORY_SEPARATOR . $filename;
        if (is_link($path) || (file_exists($path) && !$this->isLocalFile($path))
            || @file_put_contents($path, $image, LOCK_EX) !== strlen($image)) {
            throw new RuntimeException(self::SAVE_ERROR);
        }
        return $filename;
    }

    public function remove(string $filename): void
    {
        if (!preg_match('/\Aesp32cam_\d{8}_\d{6}_\d{3}\.jpg\z/D', $filename)) {
            return;
        }
        try {
            $directory = $this->directory(false);
        } catch (RuntimeException) {
            return;
        }
        if ($directory === null) {
            return;
        }
        $path = $directory . DIRECTORY_SEPARATOR . $filename;
        if ($this->isLocalFile($path)) {
            @unlink($path);
        }
    }

    public function latest(): ?string
    {
        $directory = $this->directory(false);
        if ($directory === null) {
            return null;
        }
        // DirectoryIterator avoids treating literal '[' in the checkout path as a glob wildcard.
        try {
            $files = [];
            foreach (new DirectoryIterator($directory) as $entry) {
                if (preg_match('/\Aesp32cam_.*\.jpg\z/D', $entry->getFilename())
                    && $this->isLocalFile($entry->getPathname())) {
                    $files[$entry->getFilename()] = $entry->getMTime();
                }
            }
        } catch (RuntimeException) {
            throw new RuntimeException(self::READ_ERROR);
        }
        if ($files === []) {
            return null;
        }

        // Match the old default glob order for files with the same mtime.
        ksort($files, SORT_STRING);
        arsort($files, SORT_NUMERIC);
        $path = $directory . DIRECTORY_SEPARATOR . array_key_first($files);
        if (!$this->isLocalFile($path) || ($bytes = @file_get_contents($path)) === false) {
            throw new RuntimeException(self::READ_ERROR);
        }
        return $bytes;
    }

    private function directory(bool $create): ?string
    {
        $root = realpath($this->appRoot ?? dirname(__DIR__, 2));
        $failure = $create ? self::CREATE_ERROR : self::READ_ERROR;
        if ($root === false) {
            throw new RuntimeException($failure);
        }

        $current = $root;
        foreach (['storage', 'device_test'] as $part) {
            $current .= DIRECTORY_SEPARATOR . $part;
            if (is_link($current)) {
                throw new RuntimeException($failure);
            }
            if (!is_dir($current)) {
                if (!$create && !file_exists($current)) {
                    return null;
                }
                if (!$create || (!@mkdir($current, 0775) && !is_dir($current))) {
                    throw new RuntimeException($failure);
                }
            }
            // Never read, write, or delete outside the real application tree (including junctions).
            clearstatcache(true, $current);
            $resolved = realpath($current);
            if ($resolved === false || !$this->samePath($current, $resolved)) {
                throw new RuntimeException($failure);
            }
        }
        return $current;
    }

    private function isLocalFile(string $path): bool
    {
        clearstatcache(true, $path);
        $resolved = realpath($path);
        return $resolved !== false && !is_link($path) && is_file($path)
            && $this->samePath($path, $resolved);
    }

    private function samePath(string $expected, string $actual): bool
    {
        return PHP_OS_FAMILY === 'Windows'
            ? strcasecmp(str_replace('/', '\\', $expected), str_replace('/', '\\', $actual)) === 0
            : $expected === $actual;
    }
}
