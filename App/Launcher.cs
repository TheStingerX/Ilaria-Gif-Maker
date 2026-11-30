using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Threading;
using System.Windows.Forms;

internal static class Launcher
{
    private static string QuoteArg(string arg)
    {
        if (string.IsNullOrEmpty(arg))
        {
            return "\"\"";
        }
        if (arg.IndexOfAny(new[] { ' ', '\t', '"', '\n', '\r' }) < 0)
        {
            return arg;
        }
        return "\"" + arg.Replace("\\", "\\\\").Replace("\"", "\\\"") + "\"";
    }

    [STAThread]
    private static void Main(string[] args)
    {
        bool first;
        using (var instance = new Mutex(true, @"Local\IlariaGifMaker", out first))
        {
            if (!first)
            {
                MessageBox.Show("Ilaria Gif Maker is already running.", "Ilaria Gif Maker",
                    MessageBoxButtons.OK, MessageBoxIcon.Information);
                return;
            }

            string root = AppDomain.CurrentDomain.BaseDirectory;
            string appDir = Path.Combine(root, "App");
            string runtimePythonw = Path.Combine(appDir, @"runtime\pythonw.exe");
            string venvPythonw = Path.Combine(appDir, @".venv\Scripts\pythonw.exe");
            string pythonw = File.Exists(runtimePythonw) ? runtimePythonw : venvPythonw;
            string script = Path.Combine(appDir, "studio.py");

            if (!File.Exists(pythonw))
            {
                MessageBox.Show(
                    "Python runtime missing (checked App\\runtime and App\\.venv).\nRun App\\Setup.cmd before starting Ilaria Gif Maker.",
                    "Ilaria Gif Maker — Missing Environment",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Warning);
                return;
            }

            var argParts = new List<string> { "\"" + script + "\"" };
            if (args != null)
            {
                foreach (string a in args)
                {
                    if (!string.IsNullOrWhiteSpace(a))
                    {
                        argParts.Add(QuoteArg(a));
                    }
                }
            }

            var start = new ProcessStartInfo(pythonw, string.Join(" ", argParts));
            start.WorkingDirectory = appDir;
            start.UseShellExecute = false;
            start.CreateNoWindow = true;

            try
            {
                using (var child = Process.Start(start))
                {
                    child.WaitForExit();
                    if (child.ExitCode != 0)
                    {
                        MessageBox.Show(
                            "Ilaria Gif Maker exited with an error (code " + child.ExitCode + ").\nCheck App\\logs\\studio.log for details.",
                            "Ilaria Gif Maker — Startup Error",
                            MessageBoxButtons.OK,
                            MessageBoxIcon.Error);
                    }
                }
            }
            catch (Exception error)
            {
                MessageBox.Show(
                    "Unable to start the Python runtime for Ilaria Gif Maker.\n" + error.Message,
                    "Ilaria Gif Maker — Startup Error",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Error);
            }
        }
    }
}
