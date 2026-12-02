param([string]$FileList, [int]$MaxWait = 25, [string]$SnapDir = "", [int]$Pages = 0)
$Files = $FileList -split ";"
$ErrorActionPreference = "Continue"
Add-Type -AssemblyName System.Drawing
Add-Type -AssemblyName System.Windows.Forms
Add-Type @"
using System; using System.Runtime.InteropServices; using System.Text; using System.Collections.Generic;
public class W {
  public delegate bool EnumProc(IntPtr h, IntPtr l);
  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc f, IntPtr l);
  [DllImport("user32.dll")] public static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll")] public static extern int GetClassName(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int cmd);
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int L, T, R, B; }
  public static List<string> List(uint pid) { var o = new List<string>(); EnumWindows((h,l)=>{ uint p; GetWindowThreadProcessId(h,out p); if(p==pid && IsWindowVisible(h)){ var t=new StringBuilder(512); GetWindowText(h,t,512); var c=new StringBuilder(256); GetClassName(h,c,256); RECT r; GetWindowRect(h,out r); o.Add(h.ToInt64()+"|"+t+"|"+r.L+"|"+r.T+"|"+(r.R-r.L)+"|"+(r.B-r.T));} return true; }, IntPtr.Zero); return o; }
}
"@
function Esc($s) { $sb = New-Object System.Text.StringBuilder; foreach ($ch in $s.ToCharArray()) { if ([int]$ch -lt 128) { [void]$sb.Append($ch) } else { [void]$sb.AppendFormat("\u{0:X4}", [int]$ch) } }; $sb.ToString() }
function SnapRect($path, $x, $y, $w, $h) {
  $bmp = New-Object System.Drawing.Bitmap $w, $h; $g = [System.Drawing.Graphics]::FromImage($bmp)
  $g.CopyFromScreen($x, $y, 0, 0, $bmp.Size); $bmp.Save($path, [System.Drawing.Imaging.ImageFormat]::Png); $g.Dispose(); $bmp.Dispose()
}
$blank = [string][char]0xBE48          # "빈"
$exe = "C:\Program Files (x86)\Hnc\Office 2020\HOffice110\Bin\Hwp.exe"
foreach ($f in $Files) {
 try {
  $leaf = Split-Path $f -Leaf
  $before = @(Get-Process Hwp -ErrorAction SilentlyContinue | ForEach-Object { $_.Id })
  $p = Start-Process -FilePath $exe -ArgumentList ('"' + $f + '"') -PassThru
  $status = "UNKNOWN"; $detail = ""; $dlg = $null; $main = $null
  for ($t = 0; $t -lt $MaxWait; $t++) {
    Start-Sleep -Seconds 1
    $procs = @(Get-Process Hwp -ErrorAction SilentlyContinue | Where-Object { $before -notcontains $_.Id })
    $wins = @(); foreach ($q in $procs) { $wins += [W]::List([uint32]$q.Id) }
    $dlg = $wins | Where-Object { $a = $_.Split("|"); ($a[1].Length -gt 0) -and ([int]$a[4] -lt 1200) -and ([int]$a[5] -gt 60) -and ([int]$a[5] -lt 700) } | Select-Object -First 1
    $main = $wins | Where-Object { $a = $_.Split("|"); ([int]$a[4] -ge 1200) -and ([int]$a[5] -ge 600) } | Select-Object -First 1
    if ($dlg -and $t -ge 1) { Start-Sleep -Milliseconds 800; $status = "DIALOG"; break }
    if ($main -and -not ($main.Split("|")[1].StartsWith($blank))) { $status = "OK"; break }
  }
  $mt = ""; if ($main) { $mt = $main.Split("|")[1] }
  $dt = ""; if ($dlg) { $dt = $dlg.Split("|")[1] }
  if ($dlg -and $SnapDir) { $a = $dlg.Split("|"); SnapRect (Join-Path $SnapDir ($leaf + "_dialog.png")) ([int]$a[2]) ([int]$a[3]) ([int]$a[4]) ([int]$a[5]) }
  if ($status -eq "OK" -and $SnapDir -and $Pages -gt 0) {
    $a = $main.Split("|"); [W]::SetForegroundWindow([IntPtr][int64]$a[0]) | Out-Null; Start-Sleep -Seconds 2
    for ($i = 1; $i -le $Pages; $i++) {
      if ($i -gt 1) { [System.Windows.Forms.SendKeys]::SendWait("%{PGDN}"); Start-Sleep -Milliseconds 1500 }
      SnapRect (Join-Path $SnapDir ($leaf + ("_p{0:d2}.png" -f $i))) ([int]$a[2]) ([int]$a[3]) ([int]$a[4]) ([int]$a[5])
    }
  }
  Write-Output ("[" + $status + "] " + $leaf + "  t=" + $t + "s  main=[" + (Esc $mt) + "]  dialog=[" + (Esc $dt) + "]")
  foreach ($q in (Get-Process Hwp -ErrorAction SilentlyContinue | Where-Object { $before -notcontains $_.Id })) { Stop-Process -Id $q.Id -Force -Confirm:$false -ErrorAction SilentlyContinue }
  Start-Sleep -Seconds 2
 } catch { Write-Output ("ERR " + $_.Exception.Message + " @ " + $_.InvocationInfo.ScriptLineNumber) }
}
