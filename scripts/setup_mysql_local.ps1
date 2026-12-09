param(
    [string]$DatabaseName = "marketplace_componentes_dev",
    [string]$MysqlHost = "127.0.0.1",
    [int]$MysqlPort = 3306
)

$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
$mysqlExe = "C:\Program Files\MySQL\MySQL Server 8.0\bin\mysql.exe"
$pythonExe = Join-Path $projectRoot ".venv\Scripts\python.exe"
$envPath = Join-Path $projectRoot ".env"
$testDatabaseName = "test_$DatabaseName"
$adminPassword = $null
$appPassword = $null
$credentialPath = Join-Path $env:TEMP ("mc-mysql-{0}.cnf" -f [guid]::NewGuid().ToString("N"))
$secureBuffer = [IntPtr]::Zero

try {
    if (-not (Test-Path -LiteralPath $mysqlExe)) {
        throw "No se encontró mysql.exe en la instalación de MySQL 8.0."
    }
    if (-not (Test-Path -LiteralPath $pythonExe)) {
        throw "No se encontró el entorno virtual del proyecto (.venv)."
    }
    if ($DatabaseName -notmatch '^[A-Za-z0-9_]{1,48}$') {
        throw "El nombre de base solo puede usar letras, números y guion bajo."
    }
    if ($MysqlHost -notmatch '^[A-Za-z0-9_.:-]{1,255}$' -or $MysqlPort -lt 1 -or $MysqlPort -gt 65535) {
        throw "El host o el puerto de MySQL no es válido."
    }

    $service = Get-Service -Name "MySQL80" -ErrorAction SilentlyContinue
    if (-not $service -or $service.Status -ne "Running") {
        throw "El servicio MySQL80 no está iniciado. Inícialo y vuelve a ejecutar este script."
    }

    $adminUser = Read-Host "Usuario administrador de MySQL [root]"
    if ([string]::IsNullOrWhiteSpace($adminUser)) { $adminUser = "root" }
    if ($adminUser -notmatch '^[A-Za-z0-9_.-]{1,32}$') {
        throw "El nombre de usuario MySQL contiene caracteres no admitidos por este asistente."
    }
    $securePassword = Read-Host "Contraseña de ese usuario (no se mostrará)" -AsSecureString
    $secureBuffer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($securePassword)
    $adminPassword = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($secureBuffer)

    # El archivo temporal guarda la credencial administrativa con acceso solo a esta cuenta de Windows.
    [System.IO.File]::WriteAllText($credentialPath, "")
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $acl = New-Object System.Security.AccessControl.FileSecurity
    $acl.SetAccessRuleProtection($true, $false)
    $acl.SetOwner($identity.User)
    $rule = New-Object System.Security.AccessControl.FileSystemAccessRule(
        $identity.Name,
        [Security.AccessControl.FileSystemRights]::FullControl,
        [Security.AccessControl.AccessControlType]::Allow
    )
    $acl.AddAccessRule($rule)
    Set-Acl -LiteralPath $credentialPath -AclObject $acl

    $escapedPassword = $adminPassword.Replace('\', '\\').Replace('"', '\"')
    $utf8 = New-Object System.Text.UTF8Encoding($false)
    $optionFile = "[client]`r`nuser=$adminUser`r`npassword=`"$escapedPassword`"`r`nhost=$MysqlHost`r`nport=$MysqlPort`r`nprotocol=TCP`r`n"
    [System.IO.File]::WriteAllText($credentialPath, $optionFile, $utf8)
    $adminPassword = $null
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($secureBuffer)
    $secureBuffer = [IntPtr]::Zero

    # La opción de credenciales debe ser el primer argumento de mysql.exe.
    $mysqlArgs = @("--defaults-extra-file=$credentialPath", "--batch", "--skip-column-names", "--raw", "--connect-timeout=5")
    $probe = & $mysqlExe @mysqlArgs -e "SELECT 1;"
    if ($LASTEXITCODE -ne 0) {
        throw "MySQL no aceptó esas credenciales. No se creó ni modificó la base de datos."
    }

    $state = & $mysqlExe @mysqlArgs -e "SELECT EXISTS(SELECT 1 FROM information_schema.schemata WHERE schema_name='$DatabaseName'), (SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='$DatabaseName');"
    if ($LASTEXITCODE -ne 0) { throw "No se pudo revisar el estado de la base solicitada." }
    $parts = ([string]$state).Trim() -split "`t"
    $schemaExists = $parts.Count -gt 0 -and $parts[0] -eq "1"
    $tableCount = if ($parts.Count -gt 1) { [int]$parts[1] } else { 0 }
    if ($schemaExists -and $tableCount -gt 0) {
        throw "Ya existe '$DatabaseName' con tablas. Se detuvo aquí para conservar sus datos; no se alteró la base ni la configuración del proyecto."
    }

    $appUser = "mc_app_" + [guid]::NewGuid().ToString("N").Substring(0, 10)
    $generated = & $mysqlExe @mysqlArgs -e "CREATE USER '$appUser'@'$MysqlHost' IDENTIFIED BY RANDOM PASSWORD;"
    if ($LASTEXITCODE -ne 0) {
        throw "MySQL no pudo crear el usuario local de la aplicación. La contraseña administrativa no se guardó."
    }
    $generatedRow = @($generated | Where-Object { -not [string]::IsNullOrWhiteSpace([string]$_) } | Select-Object -Last 1)
    $columns = if ($generatedRow.Count) { ([string]$generatedRow[0]) -split "`t" } else { @() }
    if ($columns.Count -lt 3 -or [string]::IsNullOrWhiteSpace($columns[2])) {
        throw "MySQL no devolvió la contraseña aleatoria del usuario. Se detuvo sin guardarla en pantalla."
    }
    $appPassword = $columns[2]

    $setupSql = @"
CREATE DATABASE IF NOT EXISTS ``$DatabaseName`` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
GRANT ALL PRIVILEGES ON ``$DatabaseName``.* TO '$appUser'@'$MysqlHost';
GRANT ALL PRIVILEGES ON ``$testDatabaseName``.* TO '$appUser'@'$MysqlHost';
"@
    $setupSql | & $mysqlExe @mysqlArgs
    if ($LASTEXITCODE -ne 0) {
        throw "No se pudieron aplicar los permisos locales de la aplicación."
    }

    # Actualiza únicamente los campos MySQL de .env y conserva los demás valores locales.
    $envValues = [ordered]@{
        DJANGO_DB_ENGINE = "mysql"
        MYSQL_DB_NAME = $DatabaseName
        MYSQL_DB_USER = $appUser
        MYSQL_DB_PASSWORD = $appPassword
        MYSQL_DB_HOST = $MysqlHost
        MYSQL_DB_PORT = [string]$MysqlPort
    }
    $lines = if (Test-Path -LiteralPath $envPath) { @(Get-Content -LiteralPath $envPath) } else { @() }
    $updated = @{}
    $newLines = New-Object System.Collections.Generic.List[string]
    foreach ($line in $lines) {
        if ($line -match '^\s*([A-Za-z_][A-Za-z0-9_]*)=') {
            $key = $Matches[1]
            if ($envValues.Contains($key)) {
                if (-not $updated.ContainsKey($key)) {
                    $newLines.Add("$key=$($envValues[$key])")
                    $updated[$key] = $true
                }
                continue
            }
        }
        $newLines.Add($line)
    }
    foreach ($key in $envValues.Keys) {
        if (-not $updated.ContainsKey($key)) { $newLines.Add("$key=$($envValues[$key])") }
    }
    [System.IO.File]::WriteAllText($envPath, ($newLines -join "`r`n") + "`r`n", $utf8)

    # Las variables del proceso garantizan que migrate use la configuración recién guardada.
    foreach ($key in $envValues.Keys) { [Environment]::SetEnvironmentVariable($key, [string]$envValues[$key], "Process") }
    $managePy = Join-Path $projectRoot "manage.py"
    & $pythonExe $managePy migrate
    if ($LASTEXITCODE -ne 0) {
        throw "La base quedó creada y la conexión está guardada en .env, pero migrate no terminó. Revisa el error y luego ejecuta: .\.venv\Scripts\python.exe manage.py migrate"
    }

    $categorySetup = "from apps.catalog.models import Category; categories=[('Procesadores','CPU'),('Tarjetas madre','MB'),('Memoria RAM','RAM'),('Tarjetas gráficas','GPU'),('Almacenamiento','SSD'),('Fuentes de poder','PSU'),('Gabinetes','CASE'),('Refrigeración','COOL'),('Monitores','MON'),('Periféricos','PERI'),('Accesorios','ACC')]; [Category.objects.get_or_create(name=name, defaults={'icon': icon}) for name, icon in categories]; print('Categorías base listas.')"
    & $pythonExe $managePy shell -c $categorySetup
    if ($LASTEXITCODE -ne 0) {
        throw "Las tablas se crearon, pero no se pudieron preparar las categorías iniciales. Ejecuta: .\.venv\Scripts\python.exe manage.py shell"
    }

    Write-Host "Base MySQL lista: $DatabaseName (utf8mb4)."
    Write-Host "Tablas del proyecto creadas; la SQLite local se conservó sin copiar sus cuentas."
    Write-Host "La contraseña de la app se guardó en .env y no se mostró."
    Write-Host "Siguiente paso: .\.venv\Scripts\python.exe manage.py createsuperuser"
}
catch {
    Write-Error $_.Exception.Message
    exit 1
}
finally {
    if ($secureBuffer -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($secureBuffer) }
    $securePassword = $null
    $adminPassword = $null
    $appPassword = $null
    if (Test-Path -LiteralPath $credentialPath) { Remove-Item -LiteralPath $credentialPath -Force -ErrorAction SilentlyContinue }
}
