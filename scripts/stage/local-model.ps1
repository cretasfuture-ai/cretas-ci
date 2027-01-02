# Windows Stage owns the llama.cpp process. No shared proxy credentials or remote fallback.
function Assert-StageListener($Entry, [int]$Port) {
    $process = Get-StageProcess $Entry
    if (!$process) { throw "Stage process for port $Port exited" }
    $listeners = @(Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue)
    if ($listeners.Count -ne 1 -or $listeners[0].LocalAddress -ne '127.0.0.1' -or
        $listeners[0].OwningProcess -ne $process.Id) {
        throw "Stage does not own loopback listener $Port"
    }
}

function Wait-StageListener($Entry, [int]$Port) {
    $deadline = [DateTime]::UtcNow.AddSeconds(150)
    while (!(Test-StagePort $Port)) {
        if (!(Get-StageProcess $Entry) -or [DateTime]::UtcNow -ge $deadline) {
            throw "Stage process failed to start on $Port. See its stderr log."
        }
        Start-Sleep -Milliseconds 500
    }
    Assert-StageListener $Entry $Port
}

function Test-StageQwen($State, $Key) {
    Assert-StageListener $State.processes.qwen 18431
    $options = @{ NoProxy = $true; MaximumRedirection = 0; TimeoutSec = 5
        Headers = @{ Authorization = "Bearer $Key" } }
    try {
        $health = Invoke-RestMethod @options -Uri 'http://127.0.0.1:18431/health'
        if ($health.status -cne 'ok') { return $false }
        $models = Invoke-RestMethod @options -Uri 'http://127.0.0.1:18431/v1/models'
    } catch { return $false }
    if (@($models.data).Count -ne 1 -or $models.data[0].id -cne 'qwen4:35b-a3b') {
        throw 'Stage Qwen model identity mismatch'
    }
    return $true
}

function Start-StageQwen($State, $Run, $Environment) {
    $pinnedServer = 'B:/AIModels/llama.cpp/b13810/llama-server.exe'
    $server = (Get-StageSetting CRETAS_STAGE_LLAMA_SERVER) ?? $pinnedServer
    $folder = (Get-StageSetting CRETAS_STAGE_QWEN_DIR) ?? 'B:/AIModels/W8-Qwen4-35B-A3B-IQ2XS'
    $prefix = Join-Path $folder 'Qwen4-35B-A3B-UD-IQ2_XS'
    $model = "$prefix-00001-of-00002.gguf"
    if (!(Test-Path -LiteralPath $server -PathType Leaf) -or
        (Get-Item -LiteralPath $model -ErrorAction Stop).Length -ne 12999819360 -or
        (Get-Item -LiteralPath "$prefix-00002-of-00002.gguf" -ErrorAction Stop).Length -ne 11520258240 -or
        (Get-ChildItem -LiteralPath $folder -Filter '*.aria2')) {
        throw 'Stage requires llama.cpp and both complete Qwen4 35B IQ2_XS shards'
    }
    if (Test-StagePort 18431) { throw 'Stage Qwen port 18431 is already occupied' }
    $key = Get-StageSecret 'stage-qwen'
    # The pinned 35B MoE can keep attention on the GPU while the first
    # 32 expert banks stay in RAM. Never assume custom servers support this flag.
    $placement = @('-ngl', '18')
    if ($server -eq $pinnedServer -and ((Get-StageSetting CRETAS_STAGE_MOE_SPLIT) ?? '1') -ceq '1') {
        $placement = @('-ngl', '40', '--n-cpu-moe', '32')
    }
    $arguments = @('-m', $model, '--host', '127.0.0.1', '--port', '18431', '--alias', 'qwen4:35b-a3b',
        '--parallel', '1', '--temp', '0', '--seed', '1234', '--threads', '12', '--threads-batch', '16',
        '--ctx-size', '12288') + $placement + @('-ub', '256', '-b', '512', '--fit', 'off',
        '--no-cache-prompt', '--cache-ram', '0', '--ctx-checkpoints', '0', '--jinja',
        '--reasoning', 'off', '--reasoning-budget', '0', '--no-webui', '--no-slots')
    Start-StageProcess qwen $server $arguments (Split-Path -Parent $server) $Run $State @{ LLAMA_API_KEY = $key }
    Wait-StageListener $State.processes.qwen 18431
    $deadline = [DateTime]::UtcNow.AddSeconds(150)
    while (!(Test-StageQwen $State $key)) {
        if ([DateTime]::UtcNow -ge $deadline) { throw 'Stage Qwen failed readiness check' }
        Start-Sleep -Seconds 2
    }
    # Load the model pages before timed acceptance requests reach the router.
    $body = @{model='qwen4:35b-a3b'; messages=@(@{role='user'; content='Reply A.'})
        max_tokens=1; temperature=0; logprobs=$true; top_logprobs=5} | ConvertTo-Json -Depth 5 -Compress
    $reply = Invoke-RestMethod -NoProxy -MaximumRedirection 0 -TimeoutSec 90 -Method Post `
        -Uri 'http://127.0.0.1:18431/v1/chat/completions' -Headers @{Authorization="Bearer $key"} `
        -Body $body -ContentType 'application/json'
    if (!$reply.choices[0].logprobs.content[0].top_logprobs) { throw 'Stage Qwen logprobs warmup failed' }
    # local_canada is the Python router's existing provider name. Set its URL, key and
    # primary model together. The optional 27B pair must stay unset.
    $Environment.LLM_LOCAL_CANADA_API_KEY = $key
    $Environment.LLM_LOCAL_CANADA_BASE_URL = 'http://127.0.0.1:18431/v1'
    $Environment.LLM_LOCAL_CANADA_MODEL = 'qwen4:35b-a3b'
    $Environment.AI_LOCAL_COMPACT_CHOICE = (Get-StageSetting CRETAS_STAGE_COMPACT_CHOICE) ?? '1'
    $Environment.AI_DECISION_TIMEOUT_S = '27'
    $Environment.AI_DECISION_FALLBACK_QWEN_TIMEOUT_S = '18'
    $Environment.LLM_LOCAL_ATTEMPT_TIMEOUT_S = '27'
    $Environment.LLM_LOCAL_MAX_INFLIGHT = '2'
    $Environment.LLM_LOCAL_BUSY_WAIT_S = '14'
    $State.localModel = $Environment.LLM_LOCAL_CANADA_MODEL
    Write-Host "Stage local model=$($State.localModel) loopback=18431 pid=$($State.processes.qwen.pid)"
}

function Get-StageEmbeddingPaths {
    $jar = (Get-StageSetting CRETAS_STAGE_EMBEDDING_JAR) ?? "$HOME/cretas-eval-models/embedding-service-1.0.0.jar"
    $model = (Get-StageSetting CRETAS_STAGE_EMBEDDING_DIR) ?? "$HOME/cretas-eval-models/bge-base-zh-v1.5-onnx-cls"
    foreach ($file in $jar, "$model/model.onnx", "$model/tokenizer.json") {
        if (!(Test-Path -LiteralPath $file -PathType Leaf)) { throw "Missing local embedding dependency: $file" }
    }
    @{ jar=$jar; model=$model }
}

function Start-StageEmbedding($State, $Run, $Java) {
    if (Test-StagePort 9090) { throw 'Stage embedding port 9090 is already occupied' }
    $paths = Get-StageEmbeddingPaths
    $arguments = @('-Xmx512m', '-XX:ActiveProcessorCount=4', '-jar', $paths.jar,
        '--grpc.server.address=127.0.0.1', '--grpc.server.port=9090', "--embedding.model-path=$($paths.model)",
        '--embedding.intra-op-threads=4', '--embedding.inter-op-threads=1')
    Start-StageProcess embedding $Java $arguments $Run $Run $State @{ DJL_OFFLINE = 'true' }
    Wait-StageListener $State.processes.embedding 9090
}

function Get-StageRerankDirectory {
    (Get-StageSetting CRETAS_STAGE_RERANK_DIR) ?? 'B:/AIModels/rerank-models-20261007/model'
}

function Start-StageReranker($State, $Run, $Environment, $Python, $Source) {
    $folder = Get-StageRerankDirectory
    if (Test-StagePort 18191) { throw 'Stage reranker port 18191 is already occupied' }
    if ((Test-Path "$source/.env") -or !(Test-Path "$folder/model.safetensors")) {
        throw 'Stage needs an isolated reranker without dotenv and a local model directory'
    }
    $key = Get-StageSecret 'stage-rerank'
    Start-StageProcess reranker $Python @('-B','-m','uvicorn','app:app','--host','127.0.0.1',
        '--port','18191','--no-access-log') $source $Run $State @{
        RERANK_PACKED_XLMR = (Get-StageSetting CRETAS_STAGE_RERANK_PACKED) ?? '1'
        RERANK_KEY = $key; MODEL_DIR = $folder; HF_HUB_OFFLINE = '1'; TRANSFORMERS_OFFLINE = '1'
    }
    Wait-StageListener $State.processes.reranker 18191
    $url = 'http://127.0.0.1:18191/rerank'
    $body = @{query='inventory';documents=@('stock','date')} | ConvertTo-Json -Compress
    $probe = Invoke-RestMethod -NoProxy -Uri $url -Method Post -MaximumRedirection 0 -TimeoutSec 20 `
        -Headers @{ 'X-Rerank-Key' = $key } -Body $body -ContentType 'application/json'
    if (@($probe.scores).Count -ne 2) { throw 'Stage reranker probe failed' }
    $Environment.AI_RERANK_URL = $url
    $Environment.AI_RERANK_KEY = $key
    $Environment.AI_RERANK_TIMEOUT_MS = '5000'
}
