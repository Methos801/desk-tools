<#
.SYNOPSIS
  No-loss reconciliation for the corpus-inventory workflow (PowerShell port of reconcile.py).

.DESCRIPTION
  Reads the frozen census and the append-only record files in the inventory
  workspace, applies "latest line per ID wins", and reports every artifact and
  directory that is not yet in a terminal accounted state.

  Exit codes: 0 = fully reconciled (or -Batch complete); 1 = incomplete;
  2 = record errors (bad JSON, unknown IDs, path mismatch, invalid status, or a
  latest record that lacks the evidence its status needs). Records are UTF-8, or
  UTF-16 with a byte-order mark.
  Output matches reconcile.py. Works on Windows PowerShell 5.1 and PowerShell 7+.

.EXAMPLE
  ./reconcile.ps1 -Out .inventory-manifest -Batch B00012
#>
[CmdletBinding()]
param(
    [string]$Out = '.inventory-manifest',
    [string]$Batch,
    [int]$Limit = 50,
    [switch]$Write
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Stop'
$Utf8NoBom = New-Object System.Text.UTF8Encoding($false)
# A damaged workspace is reported as an error, never passed off as "incomplete" (exit 1).
trap { [Console]::Error.WriteLine("ERROR: cannot reconcile: $($_.Exception.Message)"); exit 2 }

function New-Set([string[]]$items) {
    $s = New-Object 'System.Collections.Generic.HashSet[string]' ([System.StringComparer]::Ordinal)
    foreach ($i in $items) { [void]$s.Add($i) }
    return , $s
}
$ArtifactStatuses = New-Set @('UNSEEN', 'QUEUED', 'PARTIAL', 'REVIEWED', 'METADATA_ONLY', 'EXCLUDED_BY_RULE', 'FAILED', 'INACCESSIBLE', 'NEEDS_REVIEW')
$ArtifactTerminal = New-Set @('REVIEWED', 'METADATA_ONLY', 'EXCLUDED_BY_RULE', 'FAILED', 'INACCESSIBLE', 'NEEDS_REVIEW')
$DirectoryStatuses = New-Set @('UNSEEN', 'ACTIVE', 'PARTIAL', 'COMPLETE', 'EXCLUDED_BY_RULE', 'INACCESSIBLE')
$DirectoryTerminal = New-Set @('COMPLETE', 'EXCLUDED_BY_RULE', 'INACCESSIBLE')

function Write-Stdout([string]$text) {
    $bytes = $Utf8NoBom.GetBytes($text)
    $stdout = [Console]::OpenStandardOutput()
    $stdout.Write($bytes, 0, $bytes.Length)
    $stdout.Flush()
}

function Get-JsonString([string]$s) {
    if ($s -notmatch '[\x00-\x1f"\\]') { return '"' + $s + '"' }
    $sb = New-Object System.Text.StringBuilder
    [void]$sb.Append('"')
    foreach ($ch in $s.ToCharArray()) {
        $code = [int]$ch
        switch ($code) {
            34 { [void]$sb.Append('\"'); continue }
            92 { [void]$sb.Append('\\'); continue }
            10 { [void]$sb.Append('\n'); continue }
            13 { [void]$sb.Append('\r'); continue }
            9 { [void]$sb.Append('\t'); continue }
            8 { [void]$sb.Append('\b'); continue }
            12 { [void]$sb.Append('\f'); continue }
            default {
                if ($code -lt 32) { [void]$sb.Append('\u' + $code.ToString('x4')) }
                else { [void]$sb.Append($ch) }
            }
        }
    }
    [void]$sb.Append('"')
    return $sb.ToString()
}

# Serialize like Python json.dumps(ensure_ascii=False): compact or indent=2.
function ConvertTo-PyJson($Value, [int]$Indent = -1, [int]$Level = 0) {
    if ($null -eq $Value) { return 'null' }
    if ($Value -is [bool]) { if ($Value) { return 'true' } else { return 'false' } }
    if ($Value -is [string]) { return (Get-JsonString $Value) }
    if ($Value -is [int] -or $Value -is [long] -or $Value -is [decimal] -or $Value -is [double]) {
        return $Value.ToString([System.Globalization.CultureInfo]::InvariantCulture)
    }
    $nl = ''; $pad = ''; $padIn = ''; $colon = ':'
    if ($Indent -ge 0) {
        $nl = "`n"; $pad = ' ' * ($Indent * $Level); $padIn = ' ' * ($Indent * ($Level + 1)); $colon = ': '
    }
    if ($Value -is [System.Collections.IDictionary]) {
        if ($Value.Count -eq 0) { return '{}' }
        $parts = New-Object System.Collections.Generic.List[string]
        foreach ($k in $Value.Keys) {
            $parts.Add($padIn + (Get-JsonString ([string]$k)) + $colon + (ConvertTo-PyJson $Value[$k] $Indent ($Level + 1)))
        }
        return '{' + $nl + ($parts -join (',' + $nl)) + $nl + $pad + '}'
    }
    if ($Value -is [System.Management.Automation.PSCustomObject]) {
        $props = @($Value.PSObject.Properties)
        if ($props.Count -eq 0) { return '{}' }
        $parts = New-Object System.Collections.Generic.List[string]
        foreach ($p in $props) {
            $parts.Add($padIn + (Get-JsonString $p.Name) + $colon + (ConvertTo-PyJson $p.Value $Indent ($Level + 1)))
        }
        return '{' + $nl + ($parts -join (',' + $nl)) + $nl + $pad + '}'
    }
    if ($Value -is [System.Collections.IEnumerable]) {
        $parts = New-Object System.Collections.Generic.List[string]
        foreach ($item in $Value) { $parts.Add($padIn + (ConvertTo-PyJson $item $Indent ($Level + 1))) }
        if ($parts.Count -eq 0) { return '[]' }
        return '[' + $nl + ($parts -join (',' + $nl)) + $nl + $pad + ']'
    }
    return (Get-JsonString ([string]$Value))
}

# Field names are case-sensitive, as in reconcile.py.
function Find-Prop($obj, [string]$name) {
    $p = $obj.PSObject.Properties[$name]
    if ($null -eq $p -or $p.Name -cne $name) { return $null }
    return $p
}
function Get-Prop($obj, [string]$name) {
    $p = Find-Prop $obj $name
    if ($null -eq $p) { return $null }
    return $p.Value
}
# The value exactly as written. Get-Prop unrolls lists, so ["REVIEWED"] would arrive as "REVIEWED".
function Get-Raw($obj, [string]$name) {
    $p = Find-Prop $obj $name
    if ($null -eq $p) { return $null }
    return , $p.Value
}
function Test-Prop($obj, [string]$name) { return ($null -ne (Find-Prop $obj $name)) }

# ConvertFrom-Json accepts much that is not JSON (bare words, trailing commas, comments), so the
# grammar is checked here first. Returns 'object', 'other' (valid, not an object) or 'bad'.
$JsonToken = [regex]'\G[ \t\r\n]*(?:(?<p>[{}\[\]:,])|(?<s>"(?>[^"\\\x00-\x1f]+|\\["\\/bfnrt]|\\u[0-9a-fA-F]{4})*")|(?<w>-?(?>0|[1-9][0-9]*)(?>\.[0-9]+)?(?>[eE][+-]?[0-9]+)?|true|false|null))'
function Get-JsonKind([string]$line) {
    $stack = New-Object System.Collections.Generic.Stack[object]  # keys seen per open object; $null per open array
    $state = 'value'
    $first = ''
    $pos = 0
    while ($true) {
        $m = $JsonToken.Match($line, $pos)
        if (-not $m.Success) { break }
        $pos = $m.Index + $m.Length
        if ($m.Groups['p'].Success) { $t = $m.Groups['p'].Value } elseif ($m.Groups['s'].Success) { $t = 's' } else { $t = 'w' }
        if (-not $first) { $first = $t }
        $closed = $false
        if ($state -ceq 'value' -or $state -ceq 'first-item') {
            if ($t -ceq '{') { $stack.Push((New-Object 'System.Collections.Generic.Dictionary[string,string]' ([System.StringComparer]::OrdinalIgnoreCase))); $state = 'first-key' }
            elseif ($t -ceq '[') { $stack.Push($null); $state = 'first-item' }
            elseif ($t -ceq 's' -or $t -ceq 'w') { $closed = $true }
            elseif ($t -ceq ']' -and $state -ceq 'first-item') { [void]$stack.Pop(); $closed = $true }
            else { return 'bad' }
        } elseif ($state -ceq 'key' -or $state -ceq 'first-key') {
            if ($t -ceq 's') {
                $token = $m.Groups['s'].Value
                $key = $token.Substring(1, $token.Length - 2)
                if ($key.Contains('\')) { $key = [string]('{"k":' + $token + '}' | ConvertFrom-Json).k }
                if ($key.Length -eq 0) { return 'bad' }  # PowerShell cannot hold an empty key
                $keys = $stack.Peek()
                if (-not $keys.ContainsKey($key)) { $keys.Add($key, $key) }
                elseif (-not [string]::Equals($keys[$key], $key, [System.StringComparison]::Ordinal)) { return 'bad' }
                $state = 'colon'
            } elseif ($t -ceq '}' -and $state -ceq 'first-key') { [void]$stack.Pop(); $closed = $true }
            else { return 'bad' }
        } elseif ($state -ceq 'colon') {
            if ($t -ceq ':') { $state = 'value' } else { return 'bad' }
        } elseif ($state -ceq 'next') {
            $inArray = $null -eq $stack.Peek()
            if ($t -ceq ',') { if ($inArray) { $state = 'value' } else { $state = 'key' } }
            elseif (($t -ceq ']' -and $inArray) -or ($t -ceq '}' -and -not $inArray)) { [void]$stack.Pop(); $closed = $true }
            else { return 'bad' }
        } else { return 'bad' }
        if ($closed) { if ($stack.Count -gt 0) { $state = 'next' } else { $state = 'end' } }
    }
    if ($state -cne 'end' -or $line.Substring($pos) -cnotmatch '\A[ \t\r\n]*\z') { return 'bad' }
    if ($first -ceq '{') { return 'object' }
    return 'other'
}

function Read-Jsonl([string]$path, $errors, [string]$label) {
    $items = New-Object System.Collections.Generic.List[object]
    if (-not [System.IO.File]::Exists($path)) { return , $items }
    $lines = [System.IO.File]::ReadAllLines($path, $Utf8NoBom)
    for ($i = 0; $i -lt $lines.Length; $i++) {
        $n = $i + 1
        $line = $lines[$i]
        if ($line -notmatch '[^\s\x1c-\x1f]') { continue }  # blank, as Python's strip() sees it
        if ($line.IndexOf([char]0) -ge 0) { $errors.Add("${label}:${n}: invalid JSON"); continue }  # usually UTF-16 appended to UTF-8
        $kind = Get-JsonKind $line
        if ($kind -ceq 'bad') { $errors.Add("${label}:${n}: invalid JSON"); continue }
        if ($kind -ceq 'other') { $errors.Add("${label}:${n}: not a JSON object"); continue }
        try { $obj = $line | ConvertFrom-Json } catch { $errors.Add("${label}:${n}: invalid JSON"); continue }
        $items.Add(@($n, $obj))
    }
    return , $items
}

# Blank means what Python's strip() removes. PowerShell 7 turns a date-only string into a DateTime.
# Echo a value only when both languages will print it the same way.
function Format-Shown($value) {
    if ($null -eq $value) { return 'null' }
    if (($value -is [string]) -and $value -cmatch '\A[A-Za-z][A-Za-z0-9_-]{0,39}\z') { return '"' + $value + '"' }
    return '(not a valid value)'
}
function Test-IdList($value) {
    if ($value -isnot [System.Array]) { return $false }
    foreach ($x in $value) { if ($x -isnot [string]) { return $false } }
    return $true
}
function Test-HasText($value) { return (($value -is [datetime]) -or (($value -is [string]) -and ($value -match '[^\s\x1c-\x1f]'))) }
function Test-WholeNumber($value) { return ($value -is [int] -or $value -is [long]) }

function Test-EverySegment($record) {
    $total = Get-Raw $record 'segments_total'
    $done = Get-Raw $record 'segments_done'
    if (-not (Test-WholeNumber $total) -or $total -lt 1 -or $done -isnot [System.Array] -or $done.Count -lt $total) { return $false }
    $numbers = New-Object 'System.Collections.Generic.HashSet[long]'
    foreach ($k in $done) { if (Test-WholeNumber $k) { [void]$numbers.Add([long]$k) } }
    for ($k = 1; $k -le $total; $k++) { if (-not $numbers.Contains([long]$k)) { return $false } }
    return $true
}

function Get-Sorted($items) {
    $a = [string[]]@($items)
    [System.Array]::Sort($a, [System.StringComparer]::Ordinal)
    $l = New-Object System.Collections.Generic.List[object]
    foreach ($x in $a) { $l.Add($x) }
    return , $l
}
function Get-First($list, [int]$n) {
    $l = New-Object System.Collections.Generic.List[object]
    for ($i = 0; $i -lt [Math]::Min($n, $list.Count); $i++) { $l.Add($list[$i]) }
    return , $l
}
function Get-Counted($dict) {
    $sorted = [ordered]@{}
    foreach ($k in (Get-Sorted $dict.Keys)) { $sorted[$k] = $dict[$k] }
    return $sorted
}

$outFull = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Out)
$censusPath = [System.IO.Path]::Combine($outFull, 'CORPUS_CENSUS.csv')
if (-not [System.IO.File]::Exists($censusPath)) { [Console]::Error.WriteLine("ERROR: no census at $censusPath"); exit 2 }

$errors = New-Object System.Collections.Generic.List[string]
$artifacts = New-Object 'System.Collections.Generic.Dictionary[string,object]' ([System.StringComparer]::Ordinal)
$censusDirectories = New-Set @()
$header = @()
foreach ($line in [System.IO.File]::ReadLines($censusPath)) { $header = @($line.Split(',') | ForEach-Object { $_.Trim('"') }); break }
if (@(@('item_id', 'item_type', 'path', 'census_status') | Where-Object { $header -cnotcontains $_ }).Count -gt 0) {
    $errors.Add('CORPUS_CENSUS.csv: missing header')
} else {
    foreach ($row in (Import-Csv -LiteralPath $censusPath -Encoding UTF8)) {
        if ($row.item_type -ne 'DIRECTORY') { $artifacts[$row.item_id] = @{ path = $row.path; status = $row.census_status; census = $row.census_status } }
        else { [void]$censusDirectories.Add($row.item_id) }
    }
}

$directories = New-Object 'System.Collections.Generic.Dictionary[string,object]' ([System.StringComparer]::Ordinal)
$dirOrder = New-Object System.Collections.Generic.List[string]
$ledgerPath = [System.IO.Path]::Combine($outFull, 'DIRECTORY_LEDGER.jsonl')
if (-not [System.IO.File]::Exists($ledgerPath)) { $errors.Add('DIRECTORY_LEDGER.jsonl: missing') }
foreach ($pair in (Read-Jsonl $ledgerPath $errors 'DIRECTORY_LEDGER.jsonl')) {
    $n = $pair[0]; $obj = $pair[1]
    $did = Get-Raw $obj 'directory_id'
    if ($did -isnot [string]) { $errors.Add("DIRECTORY_LEDGER.jsonl:${n}: missing directory_id"); continue }
    $status = Get-Raw $obj 'status'
    if ($null -ne $status -and $status -isnot [string]) { $errors.Add("DIRECTORY_LEDGER.jsonl:${n}: invalid status $(Format-Shown $status) for $did"); continue }
    if (-not $directories.ContainsKey($did)) {
        if (-not (Test-Prop $obj 'direct_artifact_ids')) { $errors.Add("DIRECTORY_LEDGER.jsonl:${n}: unknown directory_id $did"); continue }
        $p = Get-Prop $obj 'path'; if ($null -eq $p) { $p = '' }
        $directories[$did] = @{ path = $p; direct = @(Get-Prop $obj 'direct_artifact_ids'); children = @(Get-Prop $obj 'child_directory_ids'); status = $status }
        $dirOrder.Add($did)
    } elseif ($null -ne $status) {
        if ((Test-Prop $obj 'path') -and ((Get-Prop $obj 'path') -cne $directories[$did].path)) { $errors.Add("DIRECTORY_LEDGER.jsonl:${n}: path mismatch for $did") }
        $directories[$did].status = $status
    }
    if ($null -ne $status -and -not (($status -is [string]) -and $DirectoryStatuses.Contains($status))) {
        $errors.Add("DIRECTORY_LEDGER.jsonl:${n}: invalid status $(Format-Shown $status) for $did")
    }
}

$lost = Get-Sorted @($censusDirectories | Where-Object { -not $directories.ContainsKey($_) })
if ($lost.Count -gt 0 -and [System.IO.File]::Exists($ledgerPath)) {
    $errors.Add("DIRECTORY_LEDGER.jsonl: census directories missing: $($lost.Count), first $($lost[0])")
}

$latest = New-Object 'System.Collections.Generic.Dictionary[string,object]' ([System.StringComparer]::Ordinal)
foreach ($pair in (Read-Jsonl ([System.IO.Path]::Combine($outFull, 'ARTIFACT_RECORDS.jsonl')) $errors 'ARTIFACT_RECORDS.jsonl')) {
    $n = $pair[0]; $obj = $pair[1]
    $iid = Get-Raw $obj 'item_id'
    if (($iid -isnot [string]) -or -not $artifacts.ContainsKey($iid)) { $errors.Add("ARTIFACT_RECORDS.jsonl:${n}: unknown item_id $(Format-Shown $iid)"); continue }
    if ((Test-Prop $obj 'path') -and ((Get-Prop $obj 'path') -cne $artifacts[$iid].path)) { $errors.Add("ARTIFACT_RECORDS.jsonl:${n}: path mismatch for $iid") }
    $status = Get-Raw $obj 'status'
    if (-not (($status -is [string]) -and $ArtifactStatuses.Contains($status))) {
        $errors.Add("ARTIFACT_RECORDS.jsonl:${n}: invalid status $(Format-Shown $status) for $iid"); continue
    }
    $artifacts[$iid].status = $status
    $latest[$iid] = @($n, $obj)
}

$found = $null
$oversized = New-Set @()
$queued = New-Set @()
$queuePath = [System.IO.Path]::Combine($outFull, 'QUEUE.jsonl')
if (-not [System.IO.File]::Exists($queuePath)) { $errors.Add('QUEUE.jsonl: missing') }
foreach ($pair in (Read-Jsonl $queuePath $errors 'QUEUE.jsonl')) {
    $n = $pair[0]
    if ($Batch -and ((Get-Prop $pair[1] 'batch_id') -ceq $Batch)) { $found = $pair[1] }
    $members = Get-Raw $pair[1] 'item_ids'
    if (-not (Test-IdList $members)) { $errors.Add("QUEUE.jsonl:${n}: item_ids is not a list of IDs"); continue }
    $big = Get-Raw $pair[1] 'oversized'
    foreach ($x in $members) {
        [void]$queued.Add($x)
        if ($big -is [bool] -and $big) { [void]$oversized.Add($x) }
    }
}
$unqueued = Get-Sorted @($artifacts.Keys | Where-Object { $artifacts[$_].census -ceq 'UNSEEN' -and -not $queued.Contains($_) })
if ($unqueued.Count -gt 0 -and [System.IO.File]::Exists($queuePath)) {
    $errors.Add("QUEUE.jsonl: census items missing from every batch: $($unqueued.Count), first $($unqueued[0])")
}

# What each item's latest record must show for the status it claims.
foreach ($iid in (Get-Sorted $latest.Keys)) {
    $n = $latest[$iid][0]; $record = $latest[$iid][1]
    $status = Get-Prop $record 'status'
    $where = "ARTIFACT_RECORDS.jsonl:${n}:"
    $census = $artifacts[$iid].census
    if ($census -ceq 'EXCLUDED_BY_RULE' -and ($status -ceq 'REVIEWED' -or $status -ceq 'PARTIAL')) {
        $errors.Add("$where $iid was excluded by rule and must not be reviewed"); continue
    }
    if ($census -ceq 'UNSEEN' -and $status -ceq 'EXCLUDED_BY_RULE') {
        $errors.Add("$where $iid was not excluded by the census; use METADATA_ONLY with a reason in notes"); continue
    }
    $unread = $census -ceq 'UNSEEN' -and ($status -ceq 'METADATA_ONLY' -or $status -ceq 'INACCESSIBLE')
    if ($status -ceq 'REVIEWED') {
        if (-not (Test-HasText (Get-Raw $record 'summary'))) { $errors.Add("$where REVIEWED needs a summary for $iid") }
        if ($oversized.Contains($iid) -and -not (Test-EverySegment $record)) { $errors.Add("$where REVIEWED needs every segment for oversized $iid") }
    } elseif (($unread -or $status -ceq 'FAILED' -or $status -ceq 'NEEDS_REVIEW') -and -not (Test-HasText (Get-Raw $record 'notes'))) {
        $errors.Add("$where $status needs a reason in notes for $iid")
    }
}

function Test-ArtifactTerminal([string]$id) {
    if (-not $artifacts.ContainsKey($id)) { return $false }
    $s = $artifacts[$id].status
    return (($s -is [string]) -and $ArtifactTerminal.Contains($s))
}
function Test-DirTerminal([string]$id) {
    if (-not $directories.ContainsKey($id)) { return $false }
    $s = $directories[$id].status
    return (($s -is [string]) -and $DirectoryTerminal.Contains($s))
}

if ($Batch) {
    $ids = @()
    if ($null -eq $found) { $errors.Add("QUEUE.jsonl: batch $Batch not found") }
    else { $v = Get-Raw $found 'item_ids'; if (Test-IdList $v) { $ids = @($v) } }
    $pending = Get-Sorted @($ids | Where-Object { -not (Test-ArtifactTerminal $_) })
    if ($errors.Count -gt 0) { $result = 'ERRORS' } elseif ($pending.Count -eq 0) { $result = 'BATCH_COMPLETE' } else { $result = 'BATCH_INCOMPLETE' }
    $report = [ordered]@{
        mode = 'batch'
        batch_id = $Batch
        expected = $ids.Count
        terminal = $ids.Count - $pending.Count
        pending_count = $pending.Count
        pending_ids = (Get-First $pending $Limit)
        errors = (Get-First $errors $Limit)
        error_count = $errors.Count
        result = $result
    }
} else {
    $aStatus = @{}; $dStatus = @{}
    foreach ($a in $artifacts.Values) { $k = [string]$a.status; if ($aStatus.ContainsKey($k)) { $aStatus[$k]++ } else { $aStatus[$k] = 1 } }
    foreach ($d in $directories.Values) { $k = [string]$d.status; if ($dStatus.ContainsKey($k)) { $dStatus[$k]++ } else { $dStatus[$k] = 1 } }
    $unA = Get-Sorted @($artifacts.Keys | Where-Object { -not (Test-ArtifactTerminal $_) })
    $unD = Get-Sorted @($directories.Keys | Where-Object { -not (Test-DirTerminal $_) })
    $premature = New-Object System.Collections.Generic.List[object]
    foreach ($did in (Get-Sorted $directories.Keys)) {
        $d = $directories[$did]
        if ($d.status -cne 'COMPLETE') { continue }
        $openA = @($d.direct | Where-Object { -not (Test-ArtifactTerminal $_) })
        $openD = @($d.children | Where-Object { -not (Test-DirTerminal $_) })
        if ($openA.Count -gt 0 -or $openD.Count -gt 0) { $premature.Add($did) }
    }
    $ok = ($errors.Count -eq 0) -and ($unA.Count -eq 0) -and ($unD.Count -eq 0) -and ($premature.Count -eq 0)
    if ($errors.Count -gt 0) { $result = 'ERRORS' } elseif ($ok) { $result = 'RECONCILED' } else { $result = 'INCOMPLETE' }
    $report = [ordered]@{
        mode = 'full'
        artifacts = $artifacts.Count
        directories = $directories.Count
        artifacts_by_status = (Get-Counted $aStatus)
        directories_by_status = (Get-Counted $dStatus)
        unaccounted_artifact_count = $unA.Count
        unaccounted_artifact_ids = (Get-First $unA $Limit)
        unaccounted_directory_count = $unD.Count
        unaccounted_directory_ids = (Get-First $unD $Limit)
        premature_complete_count = $premature.Count
        premature_complete_ids = (Get-First $premature $Limit)
        error_count = $errors.Count
        errors = (Get-First $errors $Limit)
        result = $result
    }
}

$text = ConvertTo-PyJson $report 2
if ($Write) { [System.IO.File]::WriteAllText([System.IO.Path]::Combine($outFull, 'RECONCILE_REPORT.json'), $text + "`n", $Utf8NoBom) }
Write-Stdout ($text + "`n")
if ($report.result -eq 'ERRORS') { exit 2 }
if ($report.result -eq 'RECONCILED' -or $report.result -eq 'BATCH_COMPLETE') { exit 0 }
exit 1
