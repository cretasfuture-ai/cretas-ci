$ErrorActionPreference = 'Stop'
. "$PSScriptRoot/local-model.ps1"
# Isolate the real launchers' environment wiring from PostgreSQL, Java and GPU side effects.
$stage = Get-Content -Raw "$PSScriptRoot/stage-up.ps1"
$follow = Get-Content -Raw "$PSScriptRoot/up.ps1"
$control = Get-Content -Raw "$PSScriptRoot/common.ps1"
function Assert-Model($Condition, $Message) { if (!$Condition) { throw $Message } }
function Get-StageSetting($Name) { $settings[$Name] }
function Get-StageSecret($Name) {
    if ($Name -cne 'stage-qwen') { throw 'Unexpected credential' }
    'fixture'
}
function Test-Path { $true }
function Get-ChildItem { }
function Get-Item($LiteralPath) {
    @{ Length = if ($LiteralPath -like '*00001-of*') { 12999819360L } else { $secondSize } }
}
function Test-StagePort($Port) { $occupied -or $state.processes.ContainsKey('qwen') }
function Get-StageProcess($Entry) { if ($Entry.pid -eq 1000) { @{ Id = 1000 } } }
function Get-NetTCPConnection { @{ LocalAddress=$bind; OwningProcess=$owner } }
function Start-StageProcess($Name, $Exe, $Arguments, $Working, $Run, $State, $Environment) {
    $gpu = $Arguments[$Arguments.IndexOf('-ngl') + 1]
    if ($expectSplit) {
        Assert-Model ($gpu -eq '40' -and $Arguments -contains '--n-cpu-moe' -and
            $Arguments[$Arguments.IndexOf('--n-cpu-moe') + 1] -eq '32') 'Incorrect expert placement'
    } else {
        Assert-Model ($gpu -eq '18' -and $Arguments -notcontains '--n-cpu-moe') 'Unexpected MoE option'
    }
    if ($Name -ne 'qwen' -or $Environment.LLAMA_API_KEY -ne 'fixture' -or
        $Arguments -contains 'fixture' -or $Arguments -notcontains '127.0.0.1' -or
        $Arguments[$Arguments.IndexOf('--ctx-size') + 1] -ne '12288' -or
        $Arguments -notcontains '18431' -or $Arguments -notcontains 'qwen4:35b-a3b') { throw 'Bad launch' }
    $State.processes.qwen = @{pid=1000}
}
function Invoke-RestMethod($Uri, $Headers, [switch]$NoProxy, $MaximumRedirection, $TimeoutSec) {
    $script:probes++
    if ($Headers.Authorization -cne 'Bearer fixture' -or !$NoProxy -or $MaximumRedirection -ne 0) { throw 'Unsafe probe' }
    if ($Uri -ceq 'http://127.0.0.1:18431/health') { return @{status='ok'} }
    if ($Uri -ceq 'http://127.0.0.1:18431/v1/models') { return @{data=@(@{id=$available})} }
    if ($Uri -ceq 'http://127.0.0.1:18431/v1/chat/completions') {
        return @{choices=@(@{logprobs=@{content=@(@{top_logprobs=@('A')})}})}
    }
    throw 'Unexpected endpoint'
}
$settings = @{ LLM_LOCAL_CANADA_API_KEY='old'; LLM_LOCAL_CANADA_BASE_URL='http://127.0.0.1:11437/v1'
    LLM_LOCAL_27B_MODEL='old'; LLM_ALIYUN_C_API_KEY='old'; CRETAS_STAGE_LLAMA_SERVER="$PSScriptRoot/server.exe"
    CRETAS_STAGE_QWEN_DIR=$PSScriptRoot }
$bind='127.0.0.1'; $owner=1000; $available='qwen4:35b-a3b'; $secondSize=11520258240L
$expectSplit=$false; $occupied=$false; $probes=0; $run=$PSScriptRoot
$env:LLM_ALIYUN_ENABLED=$env:LLM_ALIYUN_DECISION_ENABLED=$null
$state=@{processes=@{}}; $decisionEnvironment=@{}; $manifest=@{}
$stageScripts=$PSScriptRoot
$counter = Join-Path $PSScriptRoot 'missing-test-counter.sqlite3'
$StageControl=$PSScriptRoot; $pythonExe=(Get-Command python).Source
$decisionCheck = Join-Path $PSScriptRoot 'decision-check.py'
function Get-StageRetrievalEnvironment { @{AI_EMBEDDING_GRPC_ENDPOINT='127.0.0.1:9090'} }
function Measure-StageRetrieval { @{embedding=@{dimensions=768};rerank=@{status='ready'}} }
function Get-StageRetrievalExit { 0 }
function Start-StageReranker($State, $Run, $Environment, $Python, $Source) { $State.rerankSource = $Source }
function Assert-Settings {
    Assert-Model ($pythonEnvironment.AI_LOCAL_COMPACT_CHOICE -ceq '1') 'Missing compact local prompts'
    Assert-Model ($pythonEnvironment.LLM_LOCAL_CANADA_API_KEY -ceq 'fixture' -and
        $pythonEnvironment.LLM_LOCAL_CANADA_BASE_URL -ceq 'http://127.0.0.1:18431/v1' -and
        $pythonEnvironment.LLM_LOCAL_CANADA_MODEL -ceq $available -and
        !$pythonEnvironment.LLM_LOCAL_27B_MODEL -and !$pythonEnvironment.LLM_ALIYUN_C_API_KEY -and
        $pythonEnvironment.LLM_ALIYUN_ENABLED -eq '0' -and $pythonEnvironment.LLM_ALIYUN_DECISION_ENABLED -eq '0'
    ) 'Stage must select only local Qwen by default'
}
$start = $stage.IndexOf('$pythonEnvironment = @{')
$end = $stage.IndexOf('Start-StageProcess python ', $start)
. ([scriptblock]::Create($stage.Substring($start, $end - $start).Replace('$PSScriptRoot', '$stageScripts')))
Assert-Settings
Assert-Model ($state.rerankSource -like '*rerank-service') 'Pinned reranker not started'
Assert-Model ($follow.Contains('Start-StageReranker') -and !$follow.Contains('Open-StageRetrievalTunnel 18191')) 'Shared reranker'
Assert-Model ($stage.Contains('Get-StageSetting CRETAS_STAGE_ALLOW_GLM_DECISION')) 'GLM requires explicit opt-in'
$state=@{processes=@{}}; $pythonEnvironment=@{}
$start = $follow.IndexOf('$ask = Get-Content')
$end = $follow.IndexOf('$pythonSource = Join-Path', $start)
. ([scriptblock]::Create($follow.Substring($start, $end - $start).Replace('$PSScriptRoot', '$stageScripts')))
Assert-Settings
Assert-Model ($probes -eq 6 -and $manifest.llmConfigured) 'Missing probes or local readiness'
Assert-Model ($stage.Contains('Start-StageEmbedding') -and $follow.Contains('Start-StageEmbedding') -and
    !$follow.Contains('Open-StageRetrievalTunnel')) 'Retrieval must run locally'
Assert-Model ($control.Contains("'java', 'qwen', 'reranker', 'embedding'")) 'Missing cleanup'
& {
    $settings = @{}
    $expectSplit = $true
    Start-StageQwen @{processes=@{}} $run @{}
    $expectSplit = $false
    $settings = @{CRETAS_STAGE_MOE_SPLIT='0'; CRETAS_STAGE_COMPACT_CHOICE='0'}
    $localEnv = @{}
    Start-StageQwen @{processes=@{}} $run $localEnv
    Assert-Model ($localEnv.AI_LOCAL_COMPACT_CHOICE -ceq '0') 'Ignored compact prompt rollback'
}
foreach ($case in 'foreign','public','busy','wrong','incomplete') {
    $state=@{processes=@{}}; $pythonEnvironment=@{}; $probes=0; $occupied=$false
    $owner=1000; $bind='127.0.0.1'; $available='qwen4:35b-a3b'
    switch ($case) {
        foreign { $owner=2000 }
        public { $bind='0.0.0.0' }
        busy { $occupied=$true }
        wrong { $available='qwen3:8b' }
        incomplete { $secondSize=1 }
    }
    $failed=$false
    try { Start-StageQwen $state $run $pythonEnvironment } catch { $failed=$true }
    Assert-Model ($failed -and !$pythonEnvironment.Count) "Did not fail closed for $case"
    if ($case -ne 'wrong') { Assert-Model (!$probes) "Sent key to untrusted endpoint for $case" }
}
'PASS Qwen pinned and follow-main, loopback ownership, wrong model, incomplete file, occupied port'

# Exercise the real reranker launcher's environment separately from the Qwen mocks.
& {
    . "$PSScriptRoot/local-model.ps1"
    function Test-StagePort { $false }
    function Test-Path($Path) { $Path -like '*/model.safetensors' }
    function Get-StageSecret { 'fixture' }
    function Wait-StageListener { }
    function Invoke-RestMethod { @{ scores = @(1, 0) } }
    function Start-StageProcess($Name, $Exe, $Arguments, $Working, $Run, $State, $Environment) {
        Assert-Model ($Name -eq 'reranker' -and $Environment.RERANK_PACKED_XLMR -ceq $expected) 'Packed mode'
        $State.processes.reranker = @{ pid = 1 }
    }
    foreach ($expected in '1', '0') {
        $settings = @{}
        if ($expected -eq '0') { $settings.CRETAS_STAGE_RERANK_PACKED = '0' }
        $state = @{ processes = @{} }
        Start-StageReranker $state $run @{} python 'rerank-service'
        Assert-Model ($state.processes.reranker.pid -eq 1) 'Reranker not launched'
    }
}
'PASS packed reranker default and rollback'
