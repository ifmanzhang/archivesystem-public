param(
    [switch]$Full,
    [string]$EnvName = "archivesystem",
    [ValidateSet("runtime", "dev")]
    [string]$DependencyProfile = "dev",
    [switch]$InsideConda
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
$env:PYTHONNOUSERSITE = "1"

if ($DependencyProfile -ne "dev") {
    throw "Repository verification requires the dev dependency profile. Run setup.ps1 -Dev for the target environment first."
}

$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "../..")).Path
$expectedPythonVersion = (Get-Content -LiteralPath (Join-Path $repoRoot ".python-version") -Raw).Trim()
$expectedNodeVersion = (Get-Content -LiteralPath (Join-Path $repoRoot ".node-version") -Raw).Trim()
$frontendPackage = Get-Content -LiteralPath (Join-Path $repoRoot "frontend/package.json") -Raw | ConvertFrom-Json
if ($frontendPackage.packageManager -notmatch "^npm@(.+)$") {
    throw "frontend/package.json must declare an exact npm packageManager version."
}
$expectedNpmVersion = $Matches[1]
$rustToolchain = Get-Content -LiteralPath (Join-Path $repoRoot "rust-toolchain.toml") -Raw
$rustChannelMatch = [regex]::Match($rustToolchain, '(?m)^\s*channel\s*=\s*"([^"]+)"\s*$')
if (!$rustChannelMatch.Success) {
    throw "rust-toolchain.toml must declare an exact channel."
}
$expectedRustVersion = $rustChannelMatch.Groups[1].Value

if (!$InsideConda -and $env:CONDA_DEFAULT_ENV -ne $EnvName) {
    if (!(Get-Command conda -ErrorAction SilentlyContinue)) {
        throw "Conda is not available. Activate '$EnvName' first or add conda to PATH."
    }
    $forwarded = @(
        "run",
        "--no-capture-output",
        "-n",
        $EnvName,
        "powershell.exe",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        $PSCommandPath,
        "-InsideConda",
        "-EnvName",
        $EnvName,
        "-DependencyProfile",
        $DependencyProfile
    )
    if ($Full) {
        $forwarded += "-Full"
    }
    & conda @forwarded
    if ($LASTEXITCODE -ne 0) {
        throw "Verification in conda environment '$EnvName' failed with exit code $LASTEXITCODE"
    }
    return
}

if (!(Get-Command conda -ErrorAction SilentlyContinue)) {
    throw "Conda is required to verify the target environment prefix."
}
$environmentListJson = conda env list --json
if ($LASTEXITCODE -ne 0) {
    throw "Listing Conda environments failed with exit code $LASTEXITCODE"
}
$matchingEnvironmentPaths = @(
    ($environmentListJson | ConvertFrom-Json).envs |
        Where-Object { (Split-Path -Leaf ([string]$_)) -eq $EnvName }
)
if ($matchingEnvironmentPaths.Count -ne 1) {
    throw "Expected exactly one Conda environment named '$EnvName', found $($matchingEnvironmentPaths.Count)."
}
$expectedEnvironmentPrefix = [IO.Path]::GetFullPath([string]$matchingEnvironmentPaths[0]).TrimEnd(
    [IO.Path]::DirectorySeparatorChar,
    [IO.Path]::AltDirectorySeparatorChar
)
$actualEnvironmentPrefix = (& python -c "import sys; print(sys.prefix)").Trim()
if ($LASTEXITCODE -ne 0) {
    throw "Inspecting the active Python prefix failed with exit code $LASTEXITCODE"
}
$actualEnvironmentPrefix = [IO.Path]::GetFullPath($actualEnvironmentPrefix).TrimEnd(
    [IO.Path]::DirectorySeparatorChar,
    [IO.Path]::AltDirectorySeparatorChar
)
if (!$actualEnvironmentPrefix.Equals($expectedEnvironmentPrefix, [StringComparison]::OrdinalIgnoreCase)) {
    throw "Verification is running in '$actualEnvironmentPrefix', not target environment '$expectedEnvironmentPrefix'."
}

function Invoke-VerificationStep {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Name,
        [Parameter(Mandatory = $true)]
        [scriptblock]$Command
    )

    Write-Host "`n==> $Name" -ForegroundColor Cyan
    & $Command
    if ($LASTEXITCODE -ne 0) {
        throw "$Name failed with exit code $LASTEXITCODE"
    }
}

Push-Location $repoRoot
try {
    Write-Host "Using conda environment: $env:CONDA_DEFAULT_ENV" -ForegroundColor DarkGray
    Invoke-VerificationStep "Check pinned Python toolchain" {
        python -c "import platform, sys; expected=sys.argv[1]; actual=platform.python_version(); print('python', actual); raise SystemExit(0 if actual == expected else f'Expected Python {expected}, received {actual}')" $expectedPythonVersion
    }
    Invoke-VerificationStep "Check pinned Node.js toolchain" {
        node -e "const expected=process.argv[1]; const actual=process.versions.node; console.log('node', actual); if(actual!==expected){console.error('Expected Node.js '+expected+', received '+actual); process.exit(1)}" $expectedNodeVersion
    }
    Invoke-VerificationStep "Check pinned npm toolchain" {
        $actualNpmVersion = (& npm --version).Trim()
        if ($LASTEXITCODE -ne 0) {
            throw "npm --version failed with exit code $LASTEXITCODE"
        }
        Write-Host "npm $actualNpmVersion"
        if ($actualNpmVersion -ne $expectedNpmVersion) {
            throw "Expected npm $expectedNpmVersion, received $actualNpmVersion"
        }
    }
    Invoke-VerificationStep "Check pinned Rust toolchain" {
        $rustcVersion = (& rustc --version).Trim()
        if ($LASTEXITCODE -ne 0) {
            throw "rustc --version failed with exit code $LASTEXITCODE"
        }
        $cargoVersion = (& cargo --version).Trim()
        if ($LASTEXITCODE -ne 0) {
            throw "cargo --version failed with exit code $LASTEXITCODE"
        }
        Write-Host $rustcVersion
        Write-Host $cargoVersion
        $escapedVersion = [regex]::Escape($expectedRustVersion)
        if ($rustcVersion -notmatch "^rustc $escapedVersion(\s|$)") {
            throw "Expected rustc $expectedRustVersion, received $rustcVersion"
        }
        if ($cargoVersion -notmatch "^cargo $escapedVersion(\s|$)") {
            throw "Expected cargo $expectedRustVersion, received $cargoVersion"
        }
    }
    Invoke-VerificationStep "Check dependency lock integrity" {
        python scripts/check_dependency_locks.py
    }
    Invoke-VerificationStep "Check installed dependency locks" {
        python scripts/check_dependency_locks.py --installed --profile $DependencyProfile
    }
    Invoke-VerificationStep "Check Python dependency consistency" {
        python -m pip check
    }
    Invoke-VerificationStep "Compile Python sources" {
        python -m compileall -q backend/app scripts tests
    }
    Invoke-VerificationStep "Lint Python correctness" {
        ruff check backend/app scripts tests
    }
    Invoke-VerificationStep "Check repository text format" {
        node scripts/check_repo_format.mjs
    }
    Invoke-VerificationStep "Check API contracts" {
        python scripts/check_api_contracts.py
    }
    Invoke-VerificationStep "Check generated OpenAPI frontend types" {
        npm --prefix frontend run api:types:check
    }
    Invoke-VerificationStep "Run Python tests" {
        python -W error::ResourceWarning -m unittest discover -s tests
    }
    Invoke-VerificationStep "Lint and type-check frontend" {
        npm --prefix frontend run lint
    }
    Invoke-VerificationStep "Run frontend component tests" {
        npm --prefix frontend run test:components
    }
    Invoke-VerificationStep "Check Rust backend" {
        cargo check --locked --manifest-path src-tauri/Cargo.toml
    }

    if ($Full) {
        Invoke-VerificationStep "Check Rust formatting" {
            cargo fmt --manifest-path src-tauri/Cargo.toml -- --check
        }
        Invoke-VerificationStep "Run Rust tests" {
            cargo test --locked --manifest-path src-tauri/Cargo.toml
        }
        Invoke-VerificationStep "Build frontend and check bundle budget" {
            npm --prefix frontend run build
        }
        Invoke-VerificationStep "Check Playwright browser" {
            node scripts/check_playwright_browser.mjs
        }
        Invoke-VerificationStep "Run frontend interaction tests" {
            npm --prefix frontend run test:interactions
        }
    }

    Write-Host "`nAll verification steps passed." -ForegroundColor Green
}
finally {
    Pop-Location
}
