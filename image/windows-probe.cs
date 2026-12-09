// The test program of the Windows layer of Personal OS.
//
// It is a .NET program, so it can only run where the layer's .NET runtime
// (Wine Mono) is installed. It asks that runtime, and Wine, for the things
// Windows programs commonly need, and says what it got. Every check prints
// one line, "PROBE-<WHAT> <result>"; the checks do not depend on each other,
// and one that fails is told in its line and does not stop the others.
//
//   probe.exe               the checks that need no window: .NET itself, sound, Direct3D
//   probe.exe --net         only the .NET check
//   probe.exe --tone MS     only the sound check, with a quiet tone of MS milliseconds
//   probe.exe --window SEC  a window of .NET's own windowing library, closed after SEC seconds
//   probe.exe --web         a web page inside a window of .NET's own windowing library
//
// A program opened with a double-click gets no arguments, so the file's own
// name can choose as well: probe-net.exe, probe-tone.exe, probe-window.exe and
// probe-web.exe do what --net, --tone, --window and --web do.
//
// The test builds it with the C# compiler of the test computer (not shipped):
//   mcs -target:exe -out:probe.exe -r:System.Windows.Forms.dll -r:System.Drawing.dll windows-probe.cs

using System;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Windows.Forms;

static class Probe
{
    static void Say(string what, string result)
    {
        Console.WriteLine("PROBE-" + what + " " + result);
        Console.Out.Flush();
    }

    static string Short(Exception e)
    {
        return e.GetType().Name + ": " + e.Message.Replace('\r', ' ').Replace('\n', ' ');
    }

    // ---- .NET itself: the library, files, the version ------------------------------

    static void CheckNet()
    {
        try
        {
            long sum = Enumerable.Range(1, 100).Select(i => (long)i * i).Sum();
            string path = Path.Combine(Path.GetTempPath(), "personal-os-probe.txt");
            File.WriteAllText(path, "one\ntwo\nthree");
            bool file = File.ReadAllLines(path).Length == 3;
            File.Delete(path);
            string runtime = "";
            Type mono = Type.GetType("Mono.Runtime");
            if (mono != null)
            {
                MethodInfo name = mono.GetMethod("GetDisplayName", BindingFlags.NonPublic | BindingFlags.Static);
                if (name != null) runtime = " runtime=\"" + name.Invoke(null, null) + "\"";
            }
            Say("NET", (sum == 338350 && file ? "ok" : "wrong") + " version=" + Environment.Version +
                " bits=" + (IntPtr.Size * 8) + " sum=" + sum + " file=" + (file ? "ok" : "failed") + runtime);
        }
        catch (Exception e) { Say("NET", "failed " + Short(e)); }
    }

    // ---- sound: winmm, the way Windows programs play a sound -----------------------

    [StructLayout(LayoutKind.Sequential, Pack = 1)]
    struct WAVEFORMATEX
    {
        public ushort wFormatTag;
        public ushort nChannels;
        public uint nSamplesPerSec;
        public uint nAvgBytesPerSec;
        public ushort nBlockAlign;
        public ushort wBitsPerSample;
        public ushort cbSize;
    }

    [StructLayout(LayoutKind.Sequential, Pack = 1)]
    struct WAVEHDR
    {
        public IntPtr lpData;
        public uint dwBufferLength;
        public uint dwBytesRecorded;
        public IntPtr dwUser;
        public uint dwFlags;
        public uint dwLoops;
        public IntPtr lpNext;
        public IntPtr reserved;
    }

    [DllImport("winmm.dll")] static extern uint waveOutGetNumDevs();
    [DllImport("winmm.dll")] static extern uint waveOutOpen(out IntPtr handle, uint device, ref WAVEFORMATEX format, IntPtr callback, IntPtr instance, uint flags);
    [DllImport("winmm.dll")] static extern uint waveOutPrepareHeader(IntPtr handle, IntPtr header, uint size);
    [DllImport("winmm.dll")] static extern uint waveOutWrite(IntPtr handle, IntPtr header, uint size);
    [DllImport("winmm.dll")] static extern uint waveOutUnprepareHeader(IntPtr handle, IntPtr header, uint size);
    [DllImport("winmm.dll")] static extern uint waveOutReset(IntPtr handle);
    [DllImport("winmm.dll")] static extern uint waveOutClose(IntPtr handle);

    static void CheckSound(int milliseconds)
    {
        try
        {
            uint devices = waveOutGetNumDevs();
            if (devices == 0) { Say("SOUND", "devices=0 played=no"); return; }
            const int rate = 22050;
            int samples = rate * milliseconds / 1000;
            byte[] data = new byte[samples * 2];
            for (int i = 0; i < samples; i++)
            {
                short v = (short)(Math.Sin(2 * Math.PI * 440 * i / rate) * 3000);   // a quiet 440 Hz tone
                data[2 * i] = (byte)(v & 0xff);
                data[2 * i + 1] = (byte)((v >> 8) & 0xff);
            }
            WAVEFORMATEX format = new WAVEFORMATEX();
            format.wFormatTag = 1;                       // plain PCM
            format.nChannels = 1;
            format.nSamplesPerSec = rate;
            format.wBitsPerSample = 16;
            format.nBlockAlign = 2;
            format.nAvgBytesPerSec = rate * 2;
            IntPtr handle;
            uint opened = waveOutOpen(out handle, 0xFFFFFFFF, ref format, IntPtr.Zero, IntPtr.Zero, 0);   // the default device, no callback
            if (opened != 0) { Say("SOUND", "devices=" + devices + " open=" + opened + " played=no"); return; }
            IntPtr buffer = Marshal.AllocHGlobal(data.Length);
            Marshal.Copy(data, 0, buffer, data.Length);
            WAVEHDR header = new WAVEHDR();
            header.lpData = buffer;
            header.dwBufferLength = (uint)data.Length;
            int size = Marshal.SizeOf(typeof(WAVEHDR));
            IntPtr pointer = Marshal.AllocHGlobal(size);
            Marshal.StructureToPtr(header, pointer, false);
            int flagsAt = (int)Marshal.OffsetOf(typeof(WAVEHDR), "dwFlags");
            uint prepared = waveOutPrepareHeader(handle, pointer, (uint)size);
            uint written = prepared == 0 ? waveOutWrite(handle, pointer, (uint)size) : prepared;
            DateTime start = DateTime.UtcNow;
            bool done = false;
            while (written == 0 && (DateTime.UtcNow - start).TotalMilliseconds < milliseconds + 5000)
            {
                if ((Marshal.ReadInt32(pointer, flagsAt) & 1) != 0) { done = true; break; }   // WHDR_DONE: the sound has been played
                System.Threading.Thread.Sleep(20);
            }
            int took = (int)(DateTime.UtcNow - start).TotalMilliseconds;
            waveOutReset(handle);
            waveOutUnprepareHeader(handle, pointer, (uint)size);
            waveOutClose(handle);
            Marshal.FreeHGlobal(pointer);
            Marshal.FreeHGlobal(buffer);
            Say("SOUND", "devices=" + devices + " open=" + opened + " prepare=" + prepared + " write=" + written +
                " played=" + (done ? "yes" : "no") + " asked_ms=" + milliseconds + " took_ms=" + took);
        }
        catch (Exception e) { Say("SOUND", "failed " + Short(e)); }
    }

    // ---- Direct3D 9: does Wine give a Windows game a graphics adapter? -------------

    [DllImport("d3d9.dll")] static extern IntPtr Direct3DCreate9(uint version);

    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate uint GetAdapterCountFn(IntPtr self);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate int GetAdapterIdentifierFn(IntPtr self, uint adapter, uint flags, IntPtr identifier);
    [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate uint ReleaseFn(IntPtr self);

    static Delegate Method(IntPtr table, int index, Type type)
    {
        return Marshal.GetDelegateForFunctionPointer(Marshal.ReadIntPtr(table, index * IntPtr.Size), type);
    }

    static void CheckDirect3D()
    {
        try
        {
            IntPtr d3d = Direct3DCreate9(32);            // the version number of the Direct3D 9 SDK
            if (d3d == IntPtr.Zero) { Say("D3D", "adapters=none"); return; }
            IntPtr table = Marshal.ReadIntPtr(d3d);      // the interface's list of methods
            GetAdapterCountFn count = (GetAdapterCountFn)Method(table, 4, typeof(GetAdapterCountFn));
            GetAdapterIdentifierFn identify = (GetAdapterIdentifierFn)Method(table, 5, typeof(GetAdapterIdentifierFn));
            ReleaseFn release = (ReleaseFn)Method(table, 2, typeof(ReleaseFn));
            uint adapters = count(d3d);
            string name = "";
            if (adapters > 0)
            {
                IntPtr identifier = Marshal.AllocHGlobal(2048);
                for (int i = 0; i < 2048; i += 8) Marshal.WriteInt64(identifier, i, 0);
                if (identify(d3d, 0, 0, identifier) == 0)
                    name = Marshal.PtrToStringAnsi(new IntPtr(identifier.ToInt64() + 512));   // the adapter's description
                Marshal.FreeHGlobal(identifier);
            }
            release(d3d);
            Say("D3D", "adapters=" + adapters + " first=\"" + name + "\"");
        }
        catch (Exception e) { Say("D3D", "failed " + Short(e)); }
    }

    // ---- a window of .NET's own windowing library ----------------------------------

    // ---- the web page engine: a web page inside a .NET window -----------------------
    //
    // The way many Windows programs show a built-in web page (help, a start
    // page, a licence text): .NET's web browser control, which uses the web
    // page engine of Windows. In the Windows layer that is Wine's own web page
    // engine, from the files that the layer puts on the disk.

    static void CheckWeb()
    {
        string text = "";
        string problem = "";
        try
        {
            Form form = new Form();
            form.ClientSize = new Size(320, 120);
            form.StartPosition = FormStartPosition.CenterScreen;
            WebBrowser browser = new WebBrowser();
            browser.Dock = DockStyle.Fill;
            bool done = false;
            browser.DocumentCompleted += delegate { done = true; };
            form.Controls.Add(browser);
            form.Show();
            browser.DocumentText = "<html><body><p id=x>web page engine ok</p></body></html>";
            DateTime stop = DateTime.UtcNow.AddSeconds(90);
            while (!done && DateTime.UtcNow < stop)
            {
                Application.DoEvents();
                System.Threading.Thread.Sleep(50);
            }
            if (!done) problem = "the page was not finished in 90 seconds";
            else if (browser.Document == null) problem = "no page document";
            else
            {
                HtmlElement element = browser.Document.GetElementById("x");
                if (element == null) problem = "the paragraph was not found";
                else text = element.InnerText;
            }
            form.Close();
        }
        catch (Exception e) { problem = Short(e); }
        Say("HTML", text.Length > 0 ? "ok text=" + text : "failed " + problem);
    }

    static void ShowWindow(int seconds)
    {
        try
        {
            Application.EnableVisualStyles();
            Form form = new Form();
            form.Text = "A .NET program on Personal OS";
            form.ClientSize = new Size(440, 160);
            form.StartPosition = FormStartPosition.CenterScreen;
            Label label = new Label();
            label.Dock = DockStyle.Fill;
            label.TextAlign = ContentAlignment.MiddleCenter;
            label.Font = new Font("Arial", 12);
            label.Text = "This window belongs to a program written in .NET.\n.NET " + Environment.Version + ", " + (IntPtr.Size * 8) + "-bit.";
            form.Controls.Add(label);
            System.Windows.Forms.Timer timer = new System.Windows.Forms.Timer();
            timer.Interval = seconds * 1000;
            timer.Tick += delegate { form.Close(); };
            form.Shown += delegate { Say("WINDOW", "shown"); timer.Start(); };
            Application.Run(form);
            Say("WINDOW", "closed");
        }
        catch (Exception e) { Say("WINDOW", "failed " + Short(e)); }
    }

    // A program opened with a double-click cannot be given arguments, so the
    // test also lets the file's own name choose: "...-window.exe", "...-tone.exe"
    // or "...-net.exe" does what "--window", "--tone" or "--net" does.
    static string ModeFromName()
    {
        try
        {
            string path = Environment.GetCommandLineArgs()[0];
            string name = System.IO.Path.GetFileNameWithoutExtension(path).ToLowerInvariant();
            if (name.EndsWith("-window")) return "--window";
            if (name.EndsWith("-tone")) return "--tone";
            if (name.EndsWith("-net")) return "--net";
            if (name.EndsWith("-web")) return "--web";
        }
        catch (Exception) { }
        return "";
    }

    [STAThread]
    static int Main(string[] args)
    {
        string mode = args.Length > 0 ? args[0] : ModeFromName();
        int number = 0;
        if (args.Length > 1) int.TryParse(args[1], out number);
        if (args.Length == 0 && mode == "--window") number = 16;
        if (args.Length == 0 && mode == "--tone") number = 8000;
        if (mode == "--window") { ShowWindow(number > 0 ? number : 20); return 0; }
        if (mode == "--tone") { CheckSound(number > 0 ? number : 600); return 0; }
        if (mode == "--net") { CheckNet(); return 0; }
        if (mode == "--web") { CheckWeb(); return 0; }
        CheckNet();
        CheckSound(600);
        CheckDirect3D();
        return 0;
    }
}
