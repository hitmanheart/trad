' 文件路径：G:\gp\trad\tools\windows\run_hidden_task.vbs
' 文件名：run_hidden_task.vbs
' 文件职责：在隐藏窗口中运行计划任务命令，并等待其完成以保留任务的单实例语义和退出码。
Option Explicit

Dim shell, args, command, exitCode
Set shell = CreateObject("WScript.Shell")
Set args = WScript.Arguments

If args.Count <> 2 Then
    WScript.Quit 87
End If

command = Chr(34) & args(0) & Chr(34) & " " & args(1)
exitCode = shell.Run(command, 0, True)
WScript.Quit exitCode
