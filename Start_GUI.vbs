Option Explicit

Dim fso, shell, folder, rtPyW, pyCmd, appPath, quote, cmd
Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
folder = fso.GetParentFolderName(WScript.ScriptFullName)
shell.CurrentDirectory = folder

appPath = fso.BuildPath(folder, "app.py")
If Not fso.FileExists(appPath) Then
    MsgBox "app.py not found: " & appPath, vbCritical, "Subtitle Editing"
    WScript.Quit 1
End If

shell.Environment("PROCESS")("PYTHONUTF8") = "1"
rtPyW = fso.BuildPath(folder, "runtime\python\pythonw.exe")
If fso.FileExists(rtPyW) Then
    shell.Environment("PROCESS")("PYTHONNOUSERSITE") = "1"
    pyCmd = rtPyW
Else
    pyCmd = "pythonw.exe"
End If

quote = Chr(34)
cmd = quote & pyCmd & quote & " " & quote & appPath & quote
shell.Run cmd, 0, False
WScript.Quit 0
