param(
    [Parameter(Mandatory=$true)][string]$Python,
    [Parameter(Mandatory=$true)][string]$ResourceDirectory,
    [ValidateSet('cpu','cu126')][string]$Backend = 'cpu',
    [switch]$DownloadModel
)
$ErrorActionPreference = 'Stop'
$repo = Split-Path $PSScriptRoot -Parent
$location = (New-Item -ItemType Directory -Path $ResourceDirectory -Force).FullName
$runtime = Join-Path $location 'runtime'
$env:TEMP = (New-Item -ItemType Directory -Path (Join-Path $location 'temp') -Force).FullName
$env:TMP = $env:TEMP
$env:PIP_CACHE_DIR = Join-Path $location 'cache/pip'
$env:HF_HOME = Join-Path $location 'cache/huggingface'
& $Python -m venv $runtime
if ($LASTEXITCODE) { throw 'Virtual environment setup failed.' }
$pythonExe = Join-Path $runtime 'Scripts/python.exe'
& $pythonExe -m pip install 'torch==2.14.1' --index-url "https://download.pytorch.org/whl/$Backend"
if ($LASTEXITCODE) { throw 'PyTorch installation failed.' }
& $pythonExe -m pip install -r (Join-Path $repo 'requirements.txt') -r (Join-Path $repo 'requirements-ai.txt')
if ($LASTEXITCODE) { throw 'Inference setup failed.' }
Write-Output "Configure COLORBOOK_PYTHON to use $pythonExe"
if ($DownloadModel) {
    $model = Join-Path $location 'sd15'
    $files = @('model_index.json','scheduler/*.json','tokenizer/*.json','tokenizer/*.txt',
        'feature_extractor/*.json','unet/config.json','vae/config.json','text_encoder/config.json',
        'safety_checker/config.json','unet/diffusion_pytorch_model.safetensors',
        'vae/diffusion_pytorch_model.safetensors','text_encoder/model.safetensors',
        'safety_checker/model.safetensors')
    $hf = Join-Path $runtime 'Scripts/hf.exe'
    & $hf download stable-diffusion-v1-5/stable-diffusion-v1-5 --local-dir $model --include @files
    if ($LASTEXITCODE) { throw 'Model download failed. Retry to resume verified downloads.' }
    Write-Output "Model directory for Settings: $model"
}
