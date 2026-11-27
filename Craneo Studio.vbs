' Craneo Studio - lanzador silencioso para Windows.
' Abre la aplicacion con pythonw.exe (sin ventana de consola) desde la raiz
' del proyecto, de modo que funciona con doble clic o desde un acceso directo.

Option Explicit

Dim fso, shell, base, pythonw, script, icon
Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")

base = fso.GetParentFolderName(WScript.ScriptFullName)
pythonw = base & "\.venv\Scripts\pythonw.exe"
script = base & "\main.py"
icon = base & "\assets\icon.ico"

If Not fso.FileExists(script) Then
    MsgBox "No se encontro main.py en:" & vbCrLf & base, vbExclamation, "Craneo Studio"
    WScript.Quit 1
End If

If Not fso.FileExists(pythonw) Then
    MsgBox "Falta el entorno virtual (.venv)." & vbCrLf & vbCrLf & _
           "Ejecuta en la carpeta del proyecto:" & vbCrLf & _
           "python -m venv .venv" & vbCrLf & _
           ".venv\Scripts\pip install -r requirements.txt", vbExclamation, "Craneo Studio"
    WScript.Quit 1
End If

' Directorio de trabajo en la raiz del proyecto para imports y recursos.
shell.CurrentDirectory = base

' 0 = ventana oculta, False = no esperar a que termine.
shell.Run """" & pythonw & """ """ & script & """", 0, False

Set shell = Nothing
Set fso = Nothing
