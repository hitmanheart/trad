// File: G:\gp\trad\tools\windows\run_hidden_task.js
// Purpose: Run scheduled task commands without a visible console and preserve the child exit code.
var shell = new ActiveXObject("WScript.Shell");
var args = WScript.Arguments;

if (args.length < 2) {
    WScript.Quit(87);
}

var exe = args.Item(0);
var parts = [];
for (var i = 1; i < args.length; i++) {
    parts.push(args.Item(i));
}
var command = '"' + exe + '" ' + parts.join(' ');
var exitCode = shell.Run(command, 0, true);
WScript.Quit(exitCode);
