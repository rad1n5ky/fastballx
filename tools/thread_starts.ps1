# thread_starts.ps1 [-Name mlb26] [-Seconds 10] [-Top 15]: the process's busiest threads over an interval, with
# their start address named as module+offset. Finds threads that a stack sampler cannot attribute (a driver
# thread whose stack does not unwind). Read-only: it only queries the process.
param([string]$Name = "mlb26", [int]$Seconds = 10, [int]$Top = 15)

Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public static class ThreadStart {
    [DllImport("kernel32.dll", SetLastError = true)]
    static extern IntPtr OpenThread(uint access, bool inherit, uint tid);
    [DllImport("kernel32.dll")]
    static extern bool CloseHandle(IntPtr handle);
    [DllImport("ntdll.dll")]
    static extern int NtQueryInformationThread(IntPtr thread, int infoClass, out IntPtr info, int size, IntPtr ret);
    // ThreadQuerySetWin32StartAddress (9): the start routine passed to CreateThread.
    public static long Get(uint tid) {
        IntPtr h = OpenThread(0x0040 /* THREAD_QUERY_INFORMATION */, false, tid);
        if (h == IntPtr.Zero) return 0;
        IntPtr address;
        int status = NtQueryInformationThread(h, 9, out address, IntPtr.Size, IntPtr.Zero);
        CloseHandle(h);
        return status == 0 ? address.ToInt64() : 0;
    }
    [DllImport("kernel32.dll")]
    static extern int GetThreadDescription(IntPtr thread, out IntPtr description);
    [DllImport("kernel32.dll")]
    static extern IntPtr LocalFree(IntPtr memory);
    public static string Name(uint tid) {
        IntPtr h = OpenThread(0x0800 /* THREAD_QUERY_LIMITED_INFORMATION */, false, tid);
        if (h == IntPtr.Zero) return "";
        IntPtr text;
        string name = "";
        if (GetThreadDescription(h, out text) >= 0 && text != IntPtr.Zero) {
            name = Marshal.PtrToStringUni(text);
            LocalFree(text);
        }
        CloseHandle(h);
        return name;
    }
}
"@

$proc = Get-Process -Name $Name -ErrorAction Stop | Select-Object -First 1
$modules = $proc.Modules | Sort-Object { $_.BaseAddress.ToInt64() }

function Get-ModuleOffset([long]$address) {
    foreach ($m in $modules) {
        $base = $m.BaseAddress.ToInt64()
        if ($address -ge $base -and $address -lt $base + $m.ModuleMemorySize) {
            return "{0}+0x{1:x}" -f $m.ModuleName, ($address - $base)
        }
    }
    return "0x{0:x}" -f $address
}

$before = @{}
foreach ($t in $proc.Threads) {
    try { $before[$t.Id] = $t.TotalProcessorTime.TotalMilliseconds } catch {}
}
Start-Sleep -Seconds $Seconds
$proc.Refresh()
$rows = foreach ($t in $proc.Threads) {
    try {
        $ms = $t.TotalProcessorTime.TotalMilliseconds
        $start = [ThreadStart]::Get([uint32]$t.Id)
        $delta = if ($before.ContainsKey($t.Id)) { $ms - $before[$t.Id] } else { $ms }
        [pscustomobject]@{
            Tid      = $t.Id
            CpuShare = "{0,5:N1}%" -f (100.0 * $delta / ($Seconds * 1000.0))
            CpuMs    = [long]$delta
            Start    = Get-ModuleOffset $start
            Name     = [ThreadStart]::Name([uint32]$t.Id)
        }
    } catch {}
}
$rows | Sort-Object CpuMs -Descending | Select-Object -First $Top | Format-Table -AutoSize
