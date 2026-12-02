# Windows PowerShell child module path repair

The existing Echo maintenance runner inherited PowerShell 7's `PSModulePath` while invoking Windows PowerShell 5.1. Its read-only `Get-Acl` operation could not load `Microsoft.PowerShell.Security`. This patch omits that one key from the runner's filtered child environment; Windows settings, modules, credentials and file permissions stay unchanged.

This is a source-only repair, not a live installer or authorization to repeat maintenance. The previous Echo source window rolled back to its healthy original. A fresh approved runtime window must bind its exact source, gateway generation and rollback before application.

The zero-context patch targets only an operator-selected copy named `echo_guidance_runner.py`; applying it requires `git apply --unidiff-zero`. Do not import or execute a maintenance runner to test it. Set `ECHO_GUIDANCE_RUNNER_SOURCE` to the reviewed source path and run the supplied unittest; it executes only the selected environment AST against synthetic dictionaries.

Independent results: nine corrected fixture tests pass; the original runner fails one assertion; the actual Windows 5.1 read-only `Get-Acl` check passes with the candidate environment. Every other runner byte is unchanged. QFN authored the one-line source fix; Nims corrected two defects in its test fixture after a repeated test-edit cycle reached the 24-call guard. The original attempt and failing fixture remain in local evidence. No tool cap increase, model retry, cloud fallback or live source update is included.
