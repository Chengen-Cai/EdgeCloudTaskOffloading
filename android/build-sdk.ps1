# Offline SDK lab build. Its classpath deliberately excludes src/okhttp.
$ErrorActionPreference="Stop"
Set-Location -LiteralPath $PSScriptRoot
$jdk = $env:JAVA_HOME
$tools = Join-Path $env:ANDROID_HOME "build-tools\35.0.0"
$lib = Join-Path $env:ANDROID_HOME "platforms\android-34\android.jar"
$gson = Join-Path $env:ANDROID_HOME "cmdline-tools\12.0\lib\external\com\google\code\gson\gson\2.10\gson-2.10.jar"
if ($env:M0_GSON) {$gson=$env:M0_GSON}
function Invoke-BuildStep {
    param([string]$Program,[string[]]$ParamsList)
    & $Program @ParamsList
    if($LASTEXITCODE -ne 0){throw "Build failure at $Program"}
}
$buildRoot=Join-Path $PWD "build"
$work=Join-Path $buildRoot ([guid]::NewGuid().ToString("N").Substring(0,8))
foreach($d in "classes","dex","assets"){[void][IO.Directory]::CreateDirectory((Join-Path $work $d))}
$manifest=Get-Content -Raw -Encoding UTF8 -LiteralPath "app\src\main\AndroidManifest.xml"
$manifest=$manifest.Replace('<manifest ','<manifest package="tw.group13.m0" android:versionCode="1" android:versionName="0.1-sdk" ')
$manifest=$manifest.Replace('<application ','<uses-sdk android:minSdkVersion="28" android:targetSdkVersion="34"/><application ')
[IO.File]::WriteAllText("$work\AndroidManifest.xml",$manifest,[Text.UTF8Encoding]::new($false))
Copy-Item -LiteralPath "..\contracts\toy.json","..\contracts\tiles.png","..\contracts\zero.png" -Destination "$work\assets"
$files=Get-ChildItem "app\src\main\java","app\src\sdk\java" -File -Recurse -Filter "*.java" | Select-Object -ExpandProperty FullName
Invoke-BuildStep "$jdk\bin\javac.exe" (@("-encoding","UTF-8","--release","8","-cp","$lib;$gson","-d","$work\classes")+$files)
Invoke-BuildStep "$jdk\bin\jar.exe" @("cf","$work\code.jar","-C","$work\classes",".")
Invoke-BuildStep "$jdk\bin\java.exe" @("-cp","$tools\lib\d8.jar","com.android.tools.r8.D8","--lib",$lib,"--min-api","28","--output","$work\dex","$work\code.jar",$gson)
Push-Location -LiteralPath $work
try { Invoke-BuildStep "$tools\aapt2.exe" @("link","-I",$lib,"--manifest","AndroidManifest.xml","-A","assets","-o","base.apk") } finally {Pop-Location}
Push-Location -LiteralPath "$work\dex"
try {Invoke-BuildStep "$tools\aapt.exe" @("add","..\base.apk","classes.dex")} finally {Pop-Location}
Push-Location -LiteralPath $work
try { Invoke-BuildStep "$tools\zipalign.exe" @("-f","4","base.apk","aligned.apk") } finally {Pop-Location}
$keyFile=Join-Path $env:TEMP ("m0-"+[guid]::NewGuid().ToString("N")+".p12")
$env:M0_TEMP_SIGN=[Guid]::NewGuid().ToString("N")
try{
    Invoke-BuildStep "$jdk\bin\keytool.exe" @("-genkeypair","-alias","lab","-keystore",$keyFile,"-storetype","PKCS12","-storepass:env","M0_TEMP_SIGN","-keyalg","RSA","-keysize","2048","-validity","365","-dname","CN=Group13 Lab Debug")
    Invoke-BuildStep "$jdk\bin\java.exe" @("-jar","$tools\lib\apksigner.jar","sign","--ks",$keyFile,"--ks-pass","env:M0_TEMP_SIGN","--out","$work\Group13-M0-Lab.apk","$work\aligned.apk")
} finally {
    if(Test-Path -LiteralPath $keyFile){Remove-Item -LiteralPath $keyFile}
    Remove-Item -LiteralPath Env:M0_TEMP_SIGN
}
Invoke-BuildStep "$jdk\bin\java.exe" @("-jar","$tools\lib\apksigner.jar","verify","--verbose","$work\Group13-M0-Lab.apk")
Copy-Item -LiteralPath "$work\Group13-M0-Lab.apk" -Destination "$buildRoot\Group13-M0-Lab.apk" -Force
Get-FileHash -LiteralPath "$buildRoot\Group13-M0-Lab.apk" | Format-List Hash
