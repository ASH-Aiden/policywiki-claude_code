param([string]$File, [string]$OutDir, [int]$Shots = 20)
if (-not (Test-Path $OutDir)) { New-Item -ItemType Directory -Path $OutDir -Force | Out-Null }   # 2026-11-05: OutDir 없으면 Save 가 GDI+ 일반 오류
$ErrorActionPreference = "Continue"
Add-Type -AssemblyName System.Drawing
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
Add-Type -ReferencedAssemblies System.Drawing @"
using System; using System.Runtime.InteropServices; using System.Text; using System.Collections.Generic;
public class W2 {
  public delegate bool EnumProc(IntPtr h, IntPtr l);
  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc f, IntPtr l);
  [DllImport("user32.dll")] public static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int cmd);
  [DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr h, IntPtr after, int x, int y, int cx, int cy, uint flags);
  [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr h, IntPtr hdc, uint flags);
  [DllImport("user32.dll")] public static extern IntPtr ChildWindowFromPointEx(IntPtr h, POINT p, uint flags);
  [DllImport("user32.dll")] public static extern bool PostMessage(IntPtr h, uint msg, IntPtr w, IntPtr l);
  [DllImport("user32.dll")] public static extern bool ScreenToClient(IntPtr h, ref POINT p);
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int L, T, R, B; }
  [StructLayout(LayoutKind.Sequential)] public struct POINT { public int X, Y; }
  public static List<string> List(uint pid) { var o = new List<string>(); EnumWindows((h,l)=>{ uint p; GetWindowThreadProcessId(h,out p); if(p==pid && IsWindowVisible(h)){ var t=new StringBuilder(512); GetWindowText(h,t,512); RECT r; GetWindowRect(h,out r); o.Add(h.ToInt64()+"|"+t+"|"+r.L+"|"+r.T+"|"+(r.R-r.L)+"|"+(r.B-r.T));} return true; }, IntPtr.Zero); return o; }
  public static System.Drawing.Bitmap Shot(IntPtr h) {
    RECT r; GetWindowRect(h, out r); var bmp = new System.Drawing.Bitmap(r.R - r.L, r.B - r.T);
    using (var g = System.Drawing.Graphics.FromImage(bmp)) { IntPtr hdc = g.GetHdc(); PrintWindow(h, hdc, 2); g.ReleaseHdc(hdc); }
    return bmp; }
}
"@
function Esc($s) { $sb = New-Object System.Text.StringBuilder; foreach ($ch in $s.ToCharArray()) { if ([int]$ch -lt 128) { [void]$sb.Append($ch) } else { [void]$sb.AppendFormat("\u{0:X4}", [int]$ch) } }; $sb.ToString() }
$exe = "C:\Program Files (x86)\Hnc\Office 2020\HOffice110\Bin\Hwp.exe"
$before = @(Get-Process Hwp -ErrorAction SilentlyContinue | ForEach-Object { $_.Id })
$p = Start-Process -FilePath $exe -ArgumentList ('"' + $File + '"') -PassThru
$main = $null; $pid2 = 0
for ($t = 0; $t -lt 25; $t++) {
  Start-Sleep -Seconds 1
  $procs = @(Get-Process Hwp -ErrorAction SilentlyContinue | Where-Object { $before -notcontains $_.Id })
  foreach ($q in $procs) { foreach ($w in [W2]::List([uint32]$q.Id)) { $a = $w.Split("|"); if ([int]$a[4] -ge 1200 -and [int]$a[5] -ge 600 -and $a[1].EndsWith(([string][char]0xD55C + [string][char]0xAE00))) { $main = $w; $pid2 = $q.Id } } }
  if ($main) { break }
}
if (-not $main) { Write-Output "no main window"; exit }
$mh = [IntPtr][int64]$main.Split("|")[0]
Write-Output ("main: " + (Esc $main))
Start-Sleep -Seconds 2
# 1) version notice dialog -> invoke its button via UI Automation (no keyboard injection)
$dlgs = [W2]::List([uint32]$pid2) | Where-Object { $a = $_.Split("|"); ($a[1].Length -gt 0) -and ([int]$a[4] -lt 1200) -and ([int]$a[5] -gt 60) -and ([int]$a[5] -lt 700) }
foreach ($d in $dlgs) {
  $dh = [IntPtr][int64]$d.Split("|")[0]
  Write-Output ("dialog: " + (Esc $d))
  try {
    $ae = [System.Windows.Automation.AutomationElement]::FromHandle($dh)
    $cond = New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::ControlTypeProperty, [System.Windows.Automation.ControlType]::Button)
    $btns = $ae.FindAll([System.Windows.Automation.TreeScope]::Descendants, $cond)
    foreach ($b in $btns) { Write-Output ("  button: " + (Esc $b.Current.Name)) }
    if ($btns.Count -gt 0) { $btns.Item(0).GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke(); Write-Output "  invoked" }
  } catch { Write-Output ("  UIA error: " + $_.Exception.Message) }
}
Start-Sleep -Seconds 2
# 2) restore + move to the left monitor without activating
[W2]::ShowWindow($mh, 4) | Out-Null     # SW_SHOWNOACTIVATE
[W2]::SetWindowPos($mh, [IntPtr]::Zero, 0, 0, 1920, 1040, 0x0014) | Out-Null  # SWP_NOZORDER|SWP_NOACTIVATE
Start-Sleep -Seconds 2
# 3) locate a scrollable element (UIA ScrollPattern) under the main window
$root = [System.Windows.Automation.AutomationElement]::FromHandle($mh)
$sc = New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::IsScrollPatternAvailableProperty, $true)
$scrollables = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants, $sc)
$best = $null; $bestArea = 0
foreach ($s in $scrollables) { $r = $s.Current.BoundingRectangle; $area = $r.Width * $r.Height; Write-Output ("scrollable: " + (Esc $s.Current.Name) + " " + $s.Current.ControlType.ProgrammaticName + " " + [int]$r.Width + "x" + [int]$r.Height); if ($area -gt $bestArea) { $best = $s; $bestArea = $area } }
$sp = $null
if ($best) { try { $sp = $best.GetCurrentPattern([System.Windows.Automation.ScrollPattern]::Pattern) } catch { Write-Output ("scroll pattern error: " + $_.Exception.Message) } }
# fallback target for WM_MOUSEWHEEL: deepest child window at the page centre
[W2+RECT]$rr = New-Object W2+RECT; [W2]::GetWindowRect($mh, [ref]$rr) | Out-Null
$pt = New-Object W2+POINT; $pt.X = [int](($rr.L + $rr.R) / 2); $pt.Y = [int](($rr.T + $rr.B) / 2 + 100)
$cp = New-Object W2+POINT; $cp.X = $pt.X; $cp.Y = $pt.Y; [W2]::ScreenToClient($mh, [ref]$cp) | Out-Null
$child = [W2]::ChildWindowFromPointEx($mh, $cp, 0x0001)
Write-Output ("wheel target child: " + $child + " (main " + $mh + ")")
for ($i = 1; $i -le $Shots; $i++) {
  $bmp = [W2]::Shot($mh); $bmp.Save((Join-Path $OutDir ("shot{0:d2}.png" -f $i)), [System.Drawing.Imaging.ImageFormat]::Png); $bmp.Dispose()
  if ($sp) {
    try { $sp.ScrollVertical([System.Windows.Automation.ScrollAmount]::LargeIncrement); if ($i -eq 1) { Write-Output "scrolled via UIA" } }
    catch { Write-Output ("UIA scroll failed: " + $_.Exception.Message); $sp = $null }
  }
  if (-not $sp) {
    $w = [IntPtr]([int64](((-120 * 8) -band 0xFFFF) * 65536)); $l = [IntPtr]([int64]($pt.X -bor ($pt.Y * 65536)))
    [W2]::PostMessage($child, 0x020A, $w, $l) | Out-Null
    if ($i -eq 1) { Write-Output "scrolled via WM_MOUSEWHEEL" }
  }
  Start-Sleep -Milliseconds 1200
}
foreach ($q in (Get-Process Hwp -ErrorAction SilentlyContinue | Where-Object { $before -notcontains $_.Id })) { Stop-Process -Id $q.Id -Force -Confirm:$false -ErrorAction SilentlyContinue }
Write-Output "done"
