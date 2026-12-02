Option Explicit

Dim shell, files, project, cmdLauncher, pythonExe

Set shell = CreateObject("WScript.Shell")
Set files = CreateObject("Scripting.FileSystemObject")

project = files.GetParentFolderName(WScript.ScriptFullName)
shell.CurrentDirectory = project

cmdLauncher = project & "\VoidAgent.cmd"
pythonExe = project & "\.venv\Scripts\python.exe"

If Not files.FileExists(cmdLauncher) Then
    MsgBox "VoidAgent launcher script was not found:" & vbCrLf & cmdLauncher, vbCritical, "VoidAgent Startup Error"
    WScript.Quit 1
End If

If Not files.FileExists(pythonExe) Then
    MsgBox "VoidAgent Python environment is missing." & vbCrLf & "Expected: " & pythonExe & vbCrLf & vbCrLf & "Please check logs\startup.log.", vbCritical, "VoidAgent Startup Error"
    WScript.Quit 1
End If

' Launch VoidAgent via CMD launcher in background mode (0 = hidden window, False = non-blocking)
shell.Run Chr(34) & cmdLauncher & Chr(34) & " --background", 0, False
