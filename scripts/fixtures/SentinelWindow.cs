using System;
using System.IO;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Threading;
using System.Runtime.InteropServices;
using System.Windows.Interop;

// Two disposable real windows; only the first is authorized by acceptance.
class SentinelWindow {
    [DllImport("user32.dll")]
    static extern void NotifyWinEvent(uint eventId, IntPtr hwnd, int objectId, int childId);
    [STAThread]
    static void Main(string[] args) {
        var app = new Application();
        var status = new TextBlock { Text = "Pendiente: lote 17", FontSize = 22, Margin = new Thickness(24) };
        var source = new Window { Title = "AXX Sentinel acceptance source", Width = 600, Height = 240,
            ShowActivated = false, Content = status };
        if (args.Length == 2 && args[1] == "--protected") {
            var panel = new StackPanel();
            var protectedField = new PasswordBox();
            System.Windows.Automation.AutomationProperties.SetName(protectedField, "PROTECTED_TEST_LABEL");
            source.Content = null;
            panel.Children.Add(status);
            panel.Children.Add(protectedField);
            source.Content = panel;
        }
        var excluded = new Window { Title = "AXX Sentinel excluded fixture", Width = 360, Height = 180,
            ShowActivated = false, Content = new TextBlock { Text = "EXCLUDED_9F07_SECRET", Margin = new Thickness(20) } };
        var timer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(100) };
        timer.Tick += (s, e) => {
            if (args.Length >= 1 && File.Exists(args[0])) {
                try {
                    string text = File.ReadAllText(args[0]);
                    if (status.Text != text) {
                        status.Text = text;
                        // Explicit optional accessibility instrumentation in this
                        // owned fixture. Does not imply ordinary WPF/MSAA support.
                        if (args.Length == 2 && args[1] == "--emit-events")
                            NotifyWinEvent(0x800E, new WindowInteropHelper(source).Handle, -4, 0);
                    }
                } catch (IOException) { }
            }
        };
        timer.Start();
        source.Closed += (s, e) => app.Shutdown();
        excluded.Show();
        app.Run(source);
    }
}
