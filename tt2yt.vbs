Set WshShell = CreateObject("WScript.Shell")
Set FSO = CreateObject("Scripting.FileSystemObject")
Folder = FSO.GetParentFolderName(WScript.ScriptFullName)
WshShell.CurrentDirectory = Folder
WshShell.Run Chr(34) & FSO.BuildPath(Folder, "tt2yt.bat") & Chr(34), 0, False
