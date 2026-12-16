<?php
declare(strict_types=1);

$root=dirname(__DIR__);
$files=[$root.'/index.php',$root.'/iot_api_router.php'];
foreach (['Controller','View','Service'] as $directory) {
    foreach (new RecursiveIteratorIterator(new RecursiveDirectoryIterator($root.'/'.$directory, FilesystemIterator::SKIP_DOTS)) as $file) {
        if ($file->isFile() && $file->getExtension()==='php') {
            $files[]=$file->getPathname();
        }
    }
}
$problems=[];
foreach ($files as $file) {
    $source=file_get_contents($file);
    if ($source===false) throw new RuntimeException('Cannot read '.$file);
    $tokens=token_get_all($source);
    $code='';
    foreach ($tokens as $token) {
        if (is_array($token)) {
            [$type,$value,$line]=$token;
            if (in_array($type,[T_CONSTANT_ENCAPSED_STRING,T_ENCAPSED_AND_WHITESPACE],true)
                && preg_match('/^\s*[\x27"]?\s*(?:SELECT\s+(?:[\w\x60*]|\d)|INSERT\s+INTO\b|UPDATE\s+[\w\x60]+\s+SET\b|DELETE\s+FROM\b|ALTER\s+TABLE\b|CREATE\s+TABLE\b)/i',$value)) {
                $problems[]=substr($file,strlen($root)+1).':'.$line.' SQL belongs in Model/DAO';
            }
            $code.=in_array($type,[T_COMMENT,T_DOC_COMMENT,T_INLINE_HTML,T_CONSTANT_ENCAPSED_STRING,T_ENCAPSED_AND_WHITESPACE],true) ? ' ' : $value;
        } else {
            $code.=$token;
        }
    }
    if (preg_match('/(?:->\s*prepare\s*\(|\bnew\s+\\\\?PDO\s*\(|\bmysqli_(?:prepare|query|connect)\s*\()/i',$code)) {
        $problems[]=substr($file,strlen($root)+1).' direct DB access outside Model';
    }
    if (str_starts_with(str_replace('\\','/',substr($file,strlen($root)+1)),'View/')
        && preg_match('/\b(?:file_put_contents|file_get_contents|unlink|mkdir|glob)\s*\(|(?:DAO|Database)\s*::/i',$code)) {
        $problems[]=substr($file,strlen($root)+1).' direct persistence in View';
    }
}
if ($problems!==[]) {
    fwrite(STDERR,implode(PHP_EOL,$problems).PHP_EOL);
    exit(1);
}
echo 'PASS MVC: checked '.count($files)." active route, Controller, View and Service PHP files.\n";
