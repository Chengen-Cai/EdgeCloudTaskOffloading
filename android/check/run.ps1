param([string]$Gson = "$env:ANDROID_HOME\cmdline-tools\12.0\lib\external\com\google\code\gson\gson\2.10\gson-2.10.jar")
$ErrorActionPreference="Stop"
Set-Location -LiteralPath (Resolve-Path "$PSScriptRoot\..\..").Path
$src="android\app\src\main\java\tw\group13\m0"
$out="android\build\jvm"
[void][IO.Directory]::CreateDirectory((Join-Path $PWD $out))
& "$env:JAVA_HOME\bin\javac.exe" -encoding UTF-8 -cp "$Gson" -d "$out" "$src\Protocol.java" "$src\Toy.java" "$src\PhonePolicy.java" android\check\FixtureCheck.java
if($LASTEXITCODE -ne 0){throw 'Java compilation failed'}
& "$env:JAVA_HOME\bin\java.exe" -cp "$out;$Gson" tw.group13.m0.FixtureCheck contracts "$out"
if($LASTEXITCODE -ne 0){throw 'JVM assertion failed'}
