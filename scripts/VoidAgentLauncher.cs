using System;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Threading;
using System.Windows.Forms;

internal static class VoidAgentLauncher
{
    private static string root, data, log;

    [STAThread]
    private static void Main()
    {
        root = AppDomain.CurrentDomain.BaseDirectory.TrimEnd(Path.DirectorySeparatorChar);
        data = Path.Combine(root, "data");
        log = Path.Combine(root, "logs", "startup.log");
        try
        {
            Directory.CreateDirectory(data);
            Directory.CreateDirectory(Path.GetDirectoryName(log));
            string python = Path.Combine(root, ".venv", "Scripts", "pythonw.exe");
            if (!File.Exists(python)) throw new FileNotFoundException("VoidAgent's Python environment is missing. Recreate .venv before launching.", python);
            string ready = Path.Combine(data, "window-ready.json");
            string request = Path.Combine(data, "show-window.request");
            string ack = Path.Combine(data, "show-window.ack");
            if (Fresh(ready, 3))
            {
                string token = Guid.NewGuid().ToString("N");
                File.WriteAllText(request, token);
                for (int i = 0; i < 40; i++)
                {
                    Thread.Sleep(250);
                    if (File.Exists(ack) && File.ReadAllText(ack) == token) return;
                }
                throw new Exception("The running VoidAgent did not restore its window. Check logs\\startup.log and logs\\native-render.log.");
            }
            var info = new ProcessStartInfo(python, "-m voidagent.desktop_app");
            info.WorkingDirectory = root;
            info.UseShellExecute = false;
            info.CreateNoWindow = true;
            info.RedirectStandardError = true;
            info.RedirectStandardOutput = true;
            info.EnvironmentVariables["VOIDAGENT_HOME"] = root;
            var process = new Process();
            process.StartInfo = info;
            process.ErrorDataReceived += (sender, e) => { if (e.Data != null) Log(e.Data); };
            process.OutputDataReceived += (sender, e) => { if (e.Data != null) Log(e.Data); };
            if (!process.Start()) throw new Exception("Python could not start.");
            process.BeginErrorReadLine();
            process.BeginOutputReadLine();
            DateTime launched = DateTime.UtcNow;
            for (int i = 0; i < 100; i++)
            {
                Thread.Sleep(200);
                if (File.Exists(ready) && File.GetLastWriteTimeUtc(ready) >= launched.AddSeconds(-1)) return;
                if (process.HasExited) throw new Exception("The native application exited during startup (code " + process.ExitCode + "). Check logs\\startup.log.");
            }
            throw new Exception("The native window did not open within 20 seconds. Check logs\\startup.log and logs\\native-render.log.");
        }
        catch (Exception ex)
        {
            Log("Launcher failed: " + ex);
            MessageBox.Show(ex.Message + "\n\nDetails: " + log, "VoidAgent startup failed", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }

    private static bool Fresh(string file, int seconds)
    {
        return File.Exists(file) && DateTime.UtcNow - File.GetLastWriteTimeUtc(file) < TimeSpan.FromSeconds(seconds);
    }

    private static void Log(string message)
    {
        try { File.AppendAllText(log, DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss") + " " + message + Environment.NewLine, Encoding.UTF8); }
        catch { }
    }
}
