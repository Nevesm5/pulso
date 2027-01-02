using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text.Json;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Threading;
using LibreHardwareMonitor.Hardware;

class Config
{
    public bool Fps { get; set; } = true;
    public bool Ms { get; set; } = true;
    public bool Cpu { get; set; } = true;
    public bool Gpu { get; set; } = true;
    public bool Vram { get; set; } = true;
    public bool Ram { get; set; } = true;
    public bool Temps { get; set; } = true;
    public bool Names { get; set; } = true;
    public bool Visible { get; set; } = true;
    public bool Right { get; set; }
    public bool Bottom { get; set; }
    public double Opacity { get; set; } = 80;
    public int Layout { get; set; }
    public Key Key { get; set; } = Key.F10;
    public Key NextKey { get; set; } = Key.F9;
    public bool Preview { get; set; }
}

static class Program
{
    [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out int pid);
    [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr h, out RECT r);
    [DllImport("user32.dll")] static extern int GetSystemMetrics(int i);
    [DllImport("user32.dll")] static extern int GetWindowLong(IntPtr h, int i);
    [DllImport("user32.dll")] static extern int SetWindowLong(IntPtr h, int i, int v);
    [DllImport("user32.dll")] static extern bool RegisterHotKey(IntPtr h, int id, uint mod, uint vk);
    [DllImport("user32.dll")] static extern bool UnregisterHotKey(IntPtr h, int id);
    struct RECT { public int L, T, R, B; }

    static readonly string File_ = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "Pulso.json");
    static Config cfg = new();
    static readonly Dictionary<int, List<(DateTime at, double ms)>> frames = new();
    static readonly string[] Layouts =
        { "Cartão", "Barra horizontal", "Mínimo", "Clássico (sem fundo)", "Grande", "Vertical", "Terminal" };

    static void Save() => File.WriteAllText(File_, JsonSerializer.Serialize(cfg));

    // O PresentMon vai embutido no .exe e é extraído em Arquivos de Programas,
    // onde só um administrador grava (o Pulso roda como administrador)
    static string ExtractPresentMon()
    {
        var dir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "Pulso");
        Directory.CreateDirectory(dir);
        var path = Path.Combine(dir, "PresentMon.exe");
        try
        {
            using var source = typeof(Program).Assembly.GetManifestResourceStream("PresentMon.exe")!;
            using var target = File.Create(path);
            source.CopyTo(target);
        }
        catch (IOException) when (File.Exists(path)) { } // já está em uso
        return path;
    }

    static Process StartPresentMon()
    {
        var info = new ProcessStartInfo(ExtractPresentMon(),
            "--output_stdout --v1_metrics --stop_existing_session --session_name Pulso")
        { UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true };
        var p = Process.Start(info)!;
        int pidColumn = -1, msColumn = -1;
        p.OutputDataReceived += (_, e) =>
        {
            var c = e.Data?.Split(',');
            if (c == null) return;
            if (pidColumn < 0)
            {
                pidColumn = Array.FindIndex(c, x => x.Equals("ProcessID", StringComparison.OrdinalIgnoreCase));
                msColumn = Array.FindIndex(c, x => x.Equals("msBetweenPresents", StringComparison.OrdinalIgnoreCase));
                return;
            }
            if (msColumn < 0 || c.Length <= Math.Max(pidColumn, msColumn)) return;
            if (!int.TryParse(c[pidColumn], out var pid) ||
                !double.TryParse(c[msColumn], NumberStyles.Float, CultureInfo.InvariantCulture, out var ms)) return;
            lock (frames)
            {
                if (!frames.TryGetValue(pid, out var list)) frames[pid] = list = new();
                list.Add((DateTime.UtcNow, ms));
                list.RemoveAll(f => (DateTime.UtcNow - f.at).TotalSeconds > 1);
            }
        };
        p.BeginOutputReadLine();
        return p;
    }

    // Só há "jogo" se a janela em foco cobre a tela e está gerando quadros
    static (double fps, double ms, double peak)? Game()
    {
        var h = GetForegroundWindow();
        if (!GetWindowRect(h, out var r) || r.R - r.L < GetSystemMetrics(0) || r.B - r.T < GetSystemMetrics(1))
            return null;
        GetWindowThreadProcessId(h, out var pid);
        try { if (Process.GetProcessById(pid).ProcessName is "explorer" or "Pulso") return null; }
        catch (ArgumentException) { return null; }
        lock (frames)
        {
            if (!frames.TryGetValue(pid, out var list)) return null;
            var recent = list.Where(f => (DateTime.UtcNow - f.at).TotalSeconds <= 1).Select(f => f.ms).ToList();
            if (recent.Count < 5) return null;
            var avg = recent.Average();
            return (1000 / avg, avg, recent.Max());
        }
    }

    static float? Sensor(IHardware? hw, SensorType type, params string[] names)
    {
        var all = hw?.Sensors.Where(s => s.SensorType == type && s.Value > 0).ToList();
        if (all == null) return null;
        foreach (var n in names)
            if (all.FirstOrDefault(s => s.Name.Contains(n)) is { } found) return found.Value;
        return null;
    }

    static List<string> Lines(Computer pc, (double fps, double ms, double peak) g)
    {
        var cpu = pc.Hardware.FirstOrDefault(h => h.HardwareType == HardwareType.Cpu);
        var gpu = pc.Hardware.Where(h => h.HardwareType.ToString().StartsWith("Gpu"))
            .OrderBy(h => h.HardwareType == HardwareType.GpuIntel).FirstOrDefault();
        var ram = pc.Hardware.FirstOrDefault(h => h.HardwareType == HardwareType.Memory && !h.Name.Contains("Virtual"));
        string Temp(float? t) => cfg.Temps && t != null ? $"  {t:0} °C" : "";
        var head = (cfg.Fps ? $"{g.fps:0} FPS" : "") +
                   (cfg.Ms ? $"  {g.ms:0.0} ms" + (cfg.Layout is 0 or 3 ? $" (pico {g.peak:0.0})" : "") : "");
        var lines = new List<string> { head };
        var cpuTemp = Temp(Sensor(cpu, SensorType.Temperature, "Tctl", "Package", "Core"));
        var gpuTemp = Temp(Sensor(gpu, SensorType.Temperature, "GPU Core"));
        if (cfg.Layout == 4) return lines;
        if (cfg.Layout == 2)
        {
            lines.Add((cfg.Cpu ? "CPU" + cpuTemp : "") + (cfg.Gpu ? "   GPU" + gpuTemp : ""));
            return lines;
        }
        if (cfg.Names && cpu != null) lines.Add(cpu.Name);
        if (cfg.Cpu) lines.Add($"CPU  {Sensor(cpu, SensorType.Load, "Total") ?? 0:0}%{cpuTemp}");
        if (cfg.Names && gpu != null) lines.Add(gpu.Name);
        if (cfg.Gpu) lines.Add($"GPU  {Sensor(gpu, SensorType.Load, "GPU Core") ?? 0:0}%{gpuTemp}");
        if (cfg.Vram) lines.Add($"VRAM  {(Sensor(gpu, SensorType.SmallData, "GPU Memory Used", "D3D Dedicated Memory Used") ?? 0) / 1024:0.0} GB");
        if (cfg.Ram) lines.Add($"RAM  {Sensor(ram, SensorType.Data, "Memory Used") ?? 0:0.0} GB");
        return lines;
    }

    [STAThread]
    static void Main()
    {
        using var single = new System.Threading.Mutex(true, "PulsoOverlay", out var first);
        if (!first) return;
        try { cfg = JsonSerializer.Deserialize<Config>(File.ReadAllText(File_)) ?? new(); }
        catch (Exception e) when (e is IOException or JsonException) { }

        var app = new Application { ShutdownMode = ShutdownMode.OnMainWindowClose };
        var pc = new Computer { IsCpuEnabled = true, IsGpuEnabled = true, IsMemoryEnabled = true };
        pc.Open();
        var monitor = StartPresentMon();

        var text = new TextBlock { Foreground = Brushes.White, FontSize = 14 };
        var graph = new System.Windows.Shapes.Polyline { Stroke = new SolidColorBrush(Color.FromRgb(255, 181, 71)), StrokeThickness = 1.5, Height = 30, Width = 220 };
        var history = new Queue<double>();
        var stack = new StackPanel();
        stack.Children.Add(graph);
        stack.Children.Add(text);
        var card = new Border { Child = stack, Padding = new Thickness(12), CornerRadius = new CornerRadius(10) };
        var overlay = new Window
        {
            WindowStyle = WindowStyle.None, AllowsTransparency = true, Background = Brushes.Transparent,
            Topmost = true, ShowInTaskbar = false, ShowActivated = false,
            SizeToContent = SizeToContent.WidthAndHeight, Content = card
        };
        overlay.SourceInitialized += (_, _) =>
        {
            var h = new WindowInteropHelper(overlay).Handle;
            // cliques atravessam e a janela nunca rouba o foco
            SetWindowLong(h, -20, GetWindowLong(h, -20) | 0x20 | 0x80 | 0x08000000);
        };

        var options = new StackPanel { Margin = new Thickness(18), Width = 300 };
        var window = new Window
        {
            Title = "Pulso", Content = options, ResizeMode = ResizeMode.CanMinimize,
            SizeToContent = SizeToContent.WidthAndHeight
        };
        foreach (var (name, label) in new[] {
            ("Visible", "Overlay ativado"), ("Fps", "FPS"), ("Ms", "Tempo de quadro (ms)"), ("Cpu", "CPU"),
            ("Gpu", "GPU"), ("Vram", "VRAM"), ("Ram", "RAM"), ("Temps", "Temperaturas"),
            ("Names", "Nome do processador e da placa"), ("Right", "Canto direito"), ("Bottom", "Parte de baixo"), ("Preview", "Prévia (FPS de exemplo, sem jogo)") })
        {
            var property = typeof(Config).GetProperty(name)!;
            var box = new CheckBox { Content = label, IsChecked = (bool)property.GetValue(cfg)! };
            box.Click += (_, _) => { property.SetValue(cfg, box.IsChecked == true); Save(); };
            options.Children.Add(box);
        }
        var layout = new ComboBox { ItemsSource = Layouts, SelectedIndex = cfg.Layout };
        layout.SelectionChanged += (_, _) => { cfg.Layout = layout.SelectedIndex; Save(); };
        var slider = new Slider { Maximum = 100, Value = cfg.Opacity };
        slider.ValueChanged += (_, _) => { cfg.Opacity = slider.Value; Save(); };
        var key = new Button { Content = $"Atalho: {cfg.Key} (clique para trocar)" };
        options.Children.Add(layout);
        options.Children.Add(new TextBlock { Text = "Intensidade do fundo" });
        options.Children.Add(slider);
        options.Children.Add(key);
        var next = new Button { Content = $"Trocar layout: {cfg.NextKey} (clique para mudar)" };
        options.Children.Add(next);

        IntPtr handle = IntPtr.Zero;
        var waiting = 0; // 1 = ligar/desligar, 2 = trocar layout
        void Label()
        {
            key.Content = $"Atalho: {cfg.Key} (clique para trocar)";
            next.Content = $"Trocar layout: {cfg.NextKey} (clique para mudar)";
        }
        void Register()
        {
            Label();
            foreach (var (id, k, button) in new[] { (1, cfg.Key, key), (2, cfg.NextKey, next) })
            {
                UnregisterHotKey(handle, id);
                if (!RegisterHotKey(handle, id, 0, (uint)KeyInterop.VirtualKeyFromKey(k)))
                    button.Content = $"{k} já está em uso, escolha outra";
            }
        }
        void Wait(int which, Button button)
        {
            Label();
            waiting = which;
            button.Content = "Pressione F1 a F11";
            UnregisterHotKey(handle, 1);
            UnregisterHotKey(handle, 2);
        }
        key.Click += (_, _) => Wait(1, key);
        next.Click += (_, _) => Wait(2, next);
        window.PreviewKeyDown += (_, e) =>
        {
            var pressed = e.Key == Key.System ? e.SystemKey : e.Key;
            if (waiting == 0 || pressed < Key.F1 || pressed > Key.F11) return;
            e.Handled = true;
            if (pressed == (waiting == 1 ? cfg.NextKey : cfg.Key)) return;
            if (waiting == 1) cfg.Key = pressed; else cfg.NextKey = pressed;
            waiting = 0; Save(); Register();
        };
        window.SourceInitialized += (_, _) =>
        {
            handle = new WindowInteropHelper(window).Handle;
            HwndSource.FromHwnd(handle).AddHook((IntPtr h, int msg, IntPtr w, IntPtr l, ref bool done) =>
            {
                if (msg != 0x0312) return IntPtr.Zero;
                if (w.ToInt32() == 2) layout.SelectedIndex = (layout.SelectedIndex + 1) % Layouts.Length;
                else { cfg.Visible = !cfg.Visible; Save(); ((CheckBox)options.Children[0]).IsChecked = cfg.Visible; }
                return IntPtr.Zero;
            });
            Register();
        };

        var timer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(500) };
        timer.Tick += async (_, _) =>
        {
            timer.Stop();
            var game = Game();
            if (cfg.Preview) game ??= (144, 6.9, 9.8); // FPS de exemplo para testar o visual
            if (game == null || !cfg.Visible) overlay.Hide();
            else
            {
                await Task.Run(() => { foreach (var h in pc.Hardware) h.Update(); });
                history.Enqueue(game.Value.fps);
                if (history.Count > 60) history.Dequeue();
                var top = Math.Max(history.Max(), 60);
                graph.Points = new PointCollection(history.Select((v, i) => new Point(i * 220 / 59.0, 29 - v / top * 28)));
                graph.Visibility = cfg.Layout == 0 && cfg.Fps ? Visibility.Visible : Visibility.Collapsed;
                var joined = string.Join(cfg.Layout == 1 ? "     " : "\n", Lines(pc, game.Value));
                var bare = cfg.Layout is 3;
                card.Background = new SolidColorBrush(Color.FromArgb((byte)(bare ? 0 : cfg.Opacity * 2.55), 24, 20, 44));
                text.FontFamily = new FontFamily(cfg.Layout is 3 or 6 ? "Consolas" : "Segoe UI");
                text.FontSize = cfg.Layout == 4 ? 34 : cfg.Layout == 5 ? 12 : 14;
                text.Foreground = cfg.Layout is 3 or 4 ? new SolidColorBrush(Color.FromRgb(255, 181, 71))
                    : cfg.Layout == 6 ? new SolidColorBrush(Color.FromRgb(127, 224, 195)) : Brushes.White;
                text.Inlines.Clear();
                foreach (var part in System.Text.RegularExpressions.Regex.Split(joined, @"(\d+ °C)"))
                {
                    var run = new System.Windows.Documents.Run(part);
                    if (part.EndsWith("°C") && int.TryParse(part.Split(' ')[0], out var t))
                        run.Foreground = new SolidColorBrush(t < 65 ? Color.FromRgb(127, 224, 195)
                            : t < 82 ? Color.FromRgb(255, 181, 71) : Color.FromRgb(255, 93, 115));
                    text.Inlines.Add(run);
                }
                overlay.Show();
                var area = SystemParameters.PrimaryScreenWidth;
                overlay.Left = cfg.Right ? area - overlay.ActualWidth - 16 : 16;
                overlay.Top = cfg.Bottom ? SystemParameters.PrimaryScreenHeight - overlay.ActualHeight - 16 : 16;
            }
            timer.Start();
        };
        timer.Start();

        app.Run(window);
        if (!monitor.HasExited) monitor.Kill();
        pc.Close();
    }
}
