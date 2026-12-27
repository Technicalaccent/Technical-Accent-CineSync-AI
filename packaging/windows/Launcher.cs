using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Windows.Forms;
[assembly: AssemblyProduct("Technical Accent - CineSync AI")]
[assembly: AssemblyTitle("Technical Accent - CineSync AI")]
[assembly: AssemblyCompany("Technical Accent")]
[assembly: AssemblyVersion("2.0.0.0")]
[assembly: AssemblyInformationalVersion("2.0")]
class Launcher {
 [STAThread] static int Main(string[] args) {
  string root=AppDomain.CurrentDomain.BaseDirectory;
  try {
   if (!File.Exists(Path.Combine(root,@"local-2\python\pythonw.exe"))) {MessageBox.Show("Run Install dependencies.cmd once in this folder. See INSTALLATION_GUIDE.md.","Technical Accent - CineSync AI v2.0"); return 2;}
   var info=new ProcessStartInfo(Path.Combine(root,@"local-2\python\pythonw.exe"),"-I -B desktop.py"+(args.Length==1 && args[0]=="--smoke-test"?" --smoke-test":""));
   info.UseShellExecute=false;
   info.WorkingDirectory=root;
   using(var child=Process.Start(info)){child.WaitForExit();return child.ExitCode;}
  } catch(Exception e) {MessageBox.Show(e.Message+"\nExtract the complete package before launching.","Technical Accent - CineSync AI");return 1;}
 }
}

