using System;
using System.IO;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Threading;

// Two disposable real windows; only the first is authorized by acceptance.
class SentinelWindow {
    [STAThread]
    static void Main(string[] args) {
        var app = new Application();
        var status = new TextBlock { Text = "Pendiente: lote 17", FontSize = 22, Margin = new Thickness(24) };
        var source = new Window { Title = "AXX Sentinel acceptance source", Width = 600, Height = 240,
            ShowActivated = false, Content = status };
        var excluded = new Window { Title = "AXX Sentinel excluded fixture", Width = 360, Height = 180,
            ShowActivated = false, Content = new TextBlock { Text = "EXCLUDED_9F07_SECRET", Margin = new Thickness(20) } };
        var timer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(100) };
        timer.Tick += (s, e) => {
            if (args.Length == 1 && File.Exists(args[0])) {
                try { status.Text = File.ReadAllText(args[0]); } catch (IOException) { }
            }
        };
        timer.Start();
        source.Closed += (s, e) => app.Shutdown();
        excluded.Show();
        app.Run(source);
    }
}
