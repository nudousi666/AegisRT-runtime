# Evidence path redaction

Historical evidence commands and environment records originally contained local
absolute paths such as the Windows project directory, user home, and temporary
Python executable location.

Those path strings were replaced with `<PROJECT_ROOT>`, `<USER_HOME>`, and
`<PYTHON311>` for submission. Test counts, timestamps, return codes, process
IDs, experiment metrics, and pass/fail decisions were not changed.
